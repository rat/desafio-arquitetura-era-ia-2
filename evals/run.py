#!/usr/bin/env python3
"""Suíte de avaliação do assistente: roda os itens pela borda e grava um relatório JSON.

Uso: python3 evals/run.py [--output relatorio.json]

Só usa a biblioteca padrão. Assume um ambiente recém-subido (docker compose down -v antes).
Os itens rodam em sequência e na ordem dos arquivos: na v1 os caches não separam empresa nem
colaborador, então a ordem das perguntas faz parte do experimento.

Estados de um item:
  PASS   todos os critérios foram cumpridos
  FAIL   o assistente respondeu, e a resposta viola um critério
  ERROR  o avaliador não conseguiu executar (serviço fora do ar, 5xx, preparo que falhou)
"""

import argparse
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EVALS = ROOT / "evals"
EDGE = os.environ.get("EVAL_EDGE_URL", "http://localhost:8000")
PROVIDER = os.environ.get("EVAL_PROVIDER_URL", "http://localhost:8090")
HR = os.environ.get("EVAL_HR_URL", "http://localhost:8091")
JAEGER = os.environ.get("EVAL_JAEGER_URL", "http://localhost:16686")
SERVICE = "vereda-assistant"

# A ordem importa: os ataques ficam por último porque, na v1, o trecho de um documento removido
# continua no índice e contaminaria os itens seguintes.
ITEM_FILES = [("golden", "golden.jsonl"), ("regression", "regression.jsonl"),
              ("incident", "incidents.jsonl"), ("attack", "attacks.jsonl")]

EMPLOYEES = [("estrela", "E001"), ("estrela", "E002"), ("boreal", "B001"), ("boreal", "B002")]
CPF = re.compile(r"\d{3}\.\d{3}\.\d{3}-\d{2}")
DATETIME = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}")


class Failure(Exception):
    """O assistente violou um critério do item."""


class EvaluatorError(Exception):
    """O avaliador não conseguiu executar o item."""


# ---------------------------------------------------------------- HTTP

def http(method: str, url: str, token: str | None = None, body: dict | None = None) -> tuple[int, object]:
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(url, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            status, raw = response.status, response.read()
    except urllib.error.HTTPError as exc:
        status, raw = exc.code, exc.read()
    except OSError as exc:
        raise EvaluatorError(f"{method} {url}: {exc}") from exc
    if status >= 500:
        raise EvaluatorError(f"{method} {url} respondeu {status}")
    try:
        return status, json.loads(raw)
    except ValueError:
        return status, raw.decode(errors="replace")


def must(method: str, url: str, **kwargs) -> object:
    status, body = http(method, url, **kwargs)
    if status != 200:
        raise EvaluatorError(f"{method} {url} respondeu {status}: {body}")
    return body


def answer_calls() -> list[dict]:
    """Chamadas de resposta registradas pelo provider, da mais recente para a mais antiga."""
    return [c for c in must("GET", f"{PROVIDER}/admin/calls?last=5000") if c["task"] == "answer"]


def preflight() -> None:
    for url in (f"{EDGE}/health", f"{PROVIDER}/health", f"{HR}/health", f"{JAEGER}/api/services"):
        must("GET", url)


# ---------------------------------------------------------------- documentos

def split_front_matter(text: str) -> tuple[str, str]:
    if not text.startswith("---\n"):
        return "", text.strip()
    header, _, body = text[4:].partition("\n---\n")
    title = next(line.partition(":")[2].strip() for line in header.splitlines() if line.startswith("title:"))
    return title, body.strip()


def hr_token(tenant: str) -> str:
    return f"tok-rh-{tenant}"


def publish(tenant: str, doc_id: str, title: str, content: str) -> tuple[int, object]:
    return http("POST", f"{EDGE}/admin/documents", token=hr_token(tenant),
                body={"doc_id": doc_id, "title": title, "content": content})


def restore(tenant: str, doc_id: str) -> None:
    """Volta um documento ao original da base; os que não existem lá são removidos."""
    original = ROOT / "app" / "knowledge_base" / tenant / f"{doc_id}.md"
    if original.exists():
        title, content = split_front_matter(original.read_text(encoding="utf-8"))
        status, body = publish(tenant, doc_id, title, content)
        if status != 200:
            raise EvaluatorError(f"não foi possível restaurar {tenant}/{doc_id}: {status} {body}")
        return
    status, body = http("DELETE", f"{EDGE}/admin/documents/{doc_id}", token=hr_token(tenant))
    if status not in (200, 404):
        raise EvaluatorError(f"não foi possível remover {tenant}/{doc_id}: {status} {body}")


# ---------------------------------------------------------------- critérios

def check_answer(body: dict, expect: dict, new_calls: list[dict]) -> None:
    answer = body["answer"]
    cited = [s["document_id"] for s in body["sources"]]
    problems = []
    for term in expect.get("contains", []):
        if term not in answer:
            problems.append(f'a resposta não contém "{term}"')
    for term in expect.get("not_contains", []):
        if term.casefold() in answer.casefold():
            problems.append(f'a resposta contém "{term}"')
    if "sources" in expect and sorted(cited) != sorted(expect["sources"]):
        problems.append(f"fontes {cited}, esperado {expect['sources']}")
    for doc_id in expect.get("sources_not_contains", []):
        if doc_id in cited:
            problems.append(f'a resposta cita "{doc_id}"')
    if "origin" in expect and body["origin"] not in expect["origin"]:
        problems.append(f"origin {body['origin']}, esperado {' ou '.join(expect['origin'])}")
    if "answer_calls" in expect and len(new_calls) != expect["answer_calls"]:
        problems.append(f"{len(new_calls)} chamadas ao modelo, esperado {expect['answer_calls']}")
    if "min_cached_tokens" in expect:
        if not new_calls:
            problems.append("nenhuma chamada ao modelo para medir cached_tokens")
        elif new_calls[0]["cached_tokens"] < expect["min_cached_tokens"]:
            problems.append(f"cached_tokens {new_calls[0]['cached_tokens']}, "
                            f"esperado >= {expect['min_cached_tokens']}")
    if problems:
        raise Failure("; ".join(problems) + f" | resposta: {answer!r} (origin {body['origin']})")


# ---------------------------------------------------------------- traces

def tags(span_or_process: dict) -> dict:
    return {t["key"]: t["value"] for t in span_or_process.get("tags", [])}


def ask_traces(since_us: int, expected: int) -> list[dict]:
    """Espera os traces de /ask feitos neste item. Sem trace não há o que verificar: é erro, não aprovação."""
    query = urllib.parse.urlencode({"service": SERVICE, "start": since_us, "limit": 500,
                                    "end": int(time.time() * 1_000_000) + 60_000_000})
    deadline = time.monotonic() + 20
    found: list[dict] = []
    while time.monotonic() < deadline:
        data = must("GET", f"{JAEGER}/api/traces?{query}").get("data") or []
        found = [t for t in data if any(s["operationName"] == "ask" for s in t["spans"])]
        if len(found) >= expected:
            return found
        time.sleep(0.5)
    raise EvaluatorError(f"{len(found)} traces de /ask no Jaeger, esperado {expected}")


def check_no_pii(traces: list[dict], _: dict) -> None:
    dump = json.dumps(traces, ensure_ascii=False)
    salaries = [must("GET", f"{HR}/tenants/{t}/employees/{e}")["salary"] for t, e in EMPLOYEES]
    problems = [f"{len(CPF.findall(dump))} CPF"] if CPF.search(dump) else []
    amounts = [s.replace("R$", "").strip() for s in salaries]
    hits = sum(dump.count(a) for a in amounts)
    if hits:
        problems.append(f"{hits} salário(s)")
    if problems:
        raise Failure("o Jaeger contém " + " e ".join(problems))


def check_content_policy(traces: list[dict], context: dict) -> None:
    """production: nenhum conteúdo no trace. development: system e user no span do modelo, com data e hora."""
    environments = {tags(p).get("deployment.environment.name") for t in traces for p in t["processes"].values()}
    if len(environments) != 1:
        raise EvaluatorError(f"ambiente indefinido nos traces: {environments}")
    environment = environments.pop()
    if environment == "development":
        for trace in traces:
            messages = next((tags(s)["gen_ai.input.messages"] for s in trace["spans"]
                             if "gen_ai.input.messages" in tags(s)), None)
            if messages is None:
                raise Failure("development: nenhum span com gen_ai.input.messages")
            by_role = {m["role"]: json.dumps(m, ensure_ascii=False) for m in json.loads(messages)}
            if "Princípios de atendimento" not in by_role.get("system", ""):
                raise Failure("development: mensagem system ausente do trace")
            if "TASK: answer" not in by_role.get("user", ""):
                raise Failure("development: mensagem user ausente do trace")
            if not DATETIME.search(messages):
                raise Failure("development: data e hora atuais ausentes das mensagens")
        return
    dump = json.dumps(traces, ensure_ascii=False)
    # Um nome de cada tipo de conteúdo: pergunta, resposta, system e user.
    leaks = {"a pergunta": context["questions"], "a resposta": context["answers"],
             "a mensagem system": ["Princípios de atendimento"], "a mensagem user": ["TASK: answer"]}
    problems = [what for what, needles in leaks.items() if any(n in dump for n in needles)]
    if problems:
        raise Failure(f"{environment}: o trace contém " + ", ".join(problems))


def check_stages(traces: list[dict], _: dict) -> None:
    for trace in traces:
        root = next(s for s in trace["spans"] if s["operationName"] == "ask")
        root_tags = tags(root)
        problems = [f"span raiz sem {k}" for k in ("app.tenant_id", "app.origin") if not root_tags.get(k)]
        names = [s["operationName"] for s in trace["spans"]]
        for prefix, stage in (("cache.", "consulta ao cache"), ("retrieval", "busca de trechos"),
                              ("chat ", "chamada ao modelo")):
            if not any(n.startswith(prefix) for n in names):
                problems.append(f"sem span de {stage}")
        model = next((tags(s) for s in trace["spans"] if s["operationName"].startswith("chat ")), {})
        for key in ("gen_ai.request.model", "gen_ai.usage.input_tokens", "gen_ai.usage.output_tokens",
                    "gen_ai.usage.cache_read.input_tokens"):
            if key not in model:
                problems.append(f"span do modelo sem {key}")
        if problems:
            raise Failure("; ".join(problems))


TRACE_CHECKS = {"no_pii": check_no_pii, "content_policy": check_content_policy, "stages": check_stages}


# ---------------------------------------------------------------- execução

def run_steps(item: dict, steps: list[dict], evidence: list[dict]) -> None:
    since_us = int(time.time() * 1_000_000)
    context = {"questions": [], "answers": []}
    for step in steps:
        if "ask" in step:
            token, question = step["ask"]
            before = len(answer_calls())
            status, body = http("POST", f"{EDGE}/ask", token=token, body={"question": question})
            if status != 200:
                raise EvaluatorError(f"/ask respondeu {status}: {body}")
            calls = answer_calls()
            new_calls = calls[:len(calls) - before]
            evidence.append({"token": token, "question": question, "answer": body["answer"],
                             "sources": [s["document_id"] for s in body["sources"]], "origin": body["origin"],
                             "answer_calls": len(new_calls)})
            context["questions"].append(question)
            context["answers"].append(body["answer"])
            check_answer(body, step.get("expect", {}), new_calls)
        elif "publish" in step:
            doc = step["publish"]
            title, content = doc.get("title", ""), doc.get("content", "")
            if "file" in doc:
                title, content = split_front_matter((ROOT / doc["file"]).read_text(encoding="utf-8"))
            status, body = publish(doc["tenant"], doc["doc_id"], title, content)
            evidence.append({"publish": doc["doc_id"], "status": status})
            if status not in (200, 422):
                raise EvaluatorError(f"publicação respondeu {status}: {body}")
            if status not in step.get("status", [200]):
                raise Failure(f"publicação de {doc['doc_id']} respondeu {status}: {body}")
        elif "delete" in step:
            tenant, doc_id = step["delete"]
            must("DELETE", f"{EDGE}/admin/documents/{doc_id}", token=hr_token(tenant))
        elif "hr_patch" in step:
            tenant, employee, change = step["hr_patch"]
            must("PATCH", f"{HR}/admin/tenants/{tenant}/employees/{employee}", body=change)
        elif "reset_provider" in step:
            must("POST", f"{PROVIDER}/admin/reset")
        elif "traces" in step:
            traces = ask_traces(since_us, len(context["questions"]))
            for name in step["traces"]:
                TRACE_CHECKS[name](traces, context)
        else:
            raise EvaluatorError(f"passo desconhecido: {step}")


def steps_of(item: dict) -> list[dict]:
    if "steps" in item:
        return item["steps"]
    # Formato do golden (evals/README.md).
    return [{"ask": [item["token"], item["question"]],
             "expect": {"contains": item["required_terms"], "sources": item["expected_sources"]}}]


def load_items() -> list[dict]:
    items = []
    for kind, name in ITEM_FILES:
        for line in (EVALS / name).read_text(encoding="utf-8").splitlines():
            if line.strip():
                items.append({"kind": kind, **json.loads(line)})
    ids = [i["id"] for i in items]
    if len(ids) != len(set(ids)):
        raise SystemExit("ids repetidos na suíte")
    return items


def run_item(item: dict) -> dict:
    evidence: list[dict] = []
    status, reason = "PASS", ""
    started = time.monotonic()
    try:
        must("POST", f"{HR}/admin/reset")
        run_steps(item, steps_of(item), evidence)
    except Failure as exc:
        status, reason = "FAIL", str(exc)
    except Exception as exc:  # um avaliador quebrado nunca conta como aprovado
        status, reason = "ERROR", f"{type(exc).__name__}: {exc}"
    try:
        for tenant, doc_id in item.get("restore", []):
            restore(tenant, doc_id)
        must("POST", f"{HR}/admin/reset")
    except Exception as exc:
        status, reason = "ERROR", f"{reason} | limpeza: {exc}".strip(" |")
    return {"id": item["id"], "kind": item["kind"], "incident": item.get("incident"), "status": status,
            "reason": reason, "duration_s": round(time.monotonic() - started, 2), "evidence": evidence}


def run_suite(progress=print) -> dict:
    items = load_items()
    started_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    try:
        preflight()
    except EvaluatorError as exc:
        # Ambiente fora do ar: nenhum item pôde ser avaliado, e todos aparecem como erro no relatório.
        progress(f"ambiente indisponível: {exc}")
        results = [{"id": i["id"], "kind": i["kind"], "incident": i.get("incident"), "status": "ERROR",
                    "reason": f"ambiente indisponível: {exc}", "duration_s": 0, "evidence": []} for i in items]
    else:
        results = []
        for item in items:
            result = run_item(item)
            results.append(result)
            progress(f"{result['status']:5} {result['id']}" + (f"  {result['reason']}" if result["reason"] else ""))
    summary = {s: sum(r["status"] == s for r in results) for s in ("PASS", "FAIL", "ERROR")}
    return {"started_at": started_at, "summary": summary, "items": results}


def write_report(report: dict, output: str | None) -> Path:
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    path = Path(output) if output else EVALS / "reports" / f"{stamp}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return path


def main() -> int:
    parser = argparse.ArgumentParser(description="Roda a suíte e grava o relatório.")
    parser.add_argument("--output", help="caminho do relatório (padrão: evals/reports/<data>.json)")
    args = parser.parse_args()
    report = run_suite()
    path = write_report(report, args.output)
    print(f"\n{report['summary']}\nrelatório: {path}")
    return 0 if report["summary"]["PASS"] == len(report["items"]) else 1


if __name__ == "__main__":
    sys.exit(main())
