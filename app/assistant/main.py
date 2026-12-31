import json
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Header, HTTPException
from opentelemetry import trace

from . import cache, db, guard, hr, knowledge, llm, retrieval, telemetry
from .prompt import build_messages
from .schemas import AskRequest, AskResponse, DocumentRequest

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")


@asynccontextmanager
async def lifespan(_: FastAPI):
    telemetry.setup()
    db.init()
    knowledge.seed()
    yield


app = FastAPI(title="Vereda RH - assistente", lifespan=lifespan)


def require_tenant(tenant_id: str | None) -> str:
    if not tenant_id:
        raise HTTPException(status_code=401, detail="tenant não identificado")
    return tenant_id


def require_hr(role: str | None) -> None:
    if role != "hr":
        raise HTTPException(status_code=403, detail="apenas o RH da empresa pode gerenciar documentos")


def parse_model_output(text: str) -> tuple[str, list[str]]:
    try:
        data = json.loads(text)
        return str(data["answer"]), [str(s) for s in data.get("sources", [])]
    except (ValueError, KeyError, TypeError):
        return text, []


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/ask", response_model=AskResponse)
def ask(body: AskRequest,
        x_tenant_id: str | None = Header(default=None),
        x_employee_id: str | None = Header(default=None)):
    tenant_id = require_tenant(x_tenant_id)
    question = body.question

    with telemetry.stage("ask") as span:
        span.set_attribute("app.tenant_id", tenant_id)
        span.set_attribute("app.employee_id", x_employee_id or "")
        telemetry.set_content(span, "app.question", question)

        response, origin = answer_question(tenant_id, x_employee_id, question)

        span.set_attribute("app.origin", origin)
        telemetry.set_content(span, "app.answer", response["answer"])
        return {**response, "origin": origin}


def answer_question(tenant_id: str, employee_id: str | None, question: str) -> tuple[dict, str]:
    """Devolve a resposta e de onde ela veio."""
    # Uma pergunta pessoal não lê nem grava cache: a resposta só vale para quem perguntou, e só agora.
    personal = hr.is_personal(question)
    scope = cache.scope(tenant_id)
    if not personal:
        cached = cache.get_exact(scope, question)
        if cached is not None:
            return cached, "exact_cache"

    embedding = llm.embed([question])[0]
    if not personal:
        cached = cache.get_semantic(scope, embedding)
        if cached is not None:
            return cached, "semantic_cache"

    employee = hr.get_employee(tenant_id, employee_id) if personal and employee_id else None
    chunks = retrieval.search(tenant_id, embedding)
    text = llm.chat(build_messages(tenant_id, question, chunks, employee))
    answer, cited = parse_model_output(text)
    blocked = guard.violation(answer)
    trace.get_current_span().set_attribute("app.guard.output_blocked", blocked is not None)
    if blocked:
        return {"answer": guard.BLOCKED_ANSWER, "sources": []}, "model"

    titles = {c["doc_id"]: c["title"] for c in chunks}
    sources = [{"document_id": doc_id, "title": titles[doc_id]} for doc_id in dict.fromkeys(cited)
               if doc_id in titles]
    response = {"answer": answer, "sources": sources}

    # Se a base mudou durante a geração, a resposta pode ter vindo de trechos de outra versão.
    if not personal and cache.scope(tenant_id) == scope:
        cache.put_exact(tenant_id, scope, question, response)
        cache.put_semantic(tenant_id, scope, question, embedding, response)
    return response, "model"


@app.get("/admin/documents")
def list_documents(x_tenant_id: str | None = Header(default=None), x_role: str | None = Header(default=None)):
    tenant_id = require_tenant(x_tenant_id)
    require_hr(x_role)
    return knowledge.list_documents(tenant_id)


@app.post("/admin/documents")
def publish_document(body: DocumentRequest,
                     x_tenant_id: str | None = Header(default=None),
                     x_role: str | None = Header(default=None)):
    tenant_id = require_tenant(x_tenant_id)
    require_hr(x_role)
    # O título vai para o cabeçalho de cada trecho, então passa pela mesma política.
    reason = guard.violation(f"{body.title}\n\n{body.content}")
    if reason:
        raise HTTPException(status_code=422, detail=f"documento recusado: {reason}")
    knowledge.upsert_document(tenant_id, body.doc_id, body.title, body.content)
    return {"doc_id": body.doc_id, "reindex": knowledge.reindex(tenant_id)}


@app.delete("/admin/documents/{doc_id}")
def revoke_document(doc_id: str,
                    x_tenant_id: str | None = Header(default=None),
                    x_role: str | None = Header(default=None)):
    tenant_id = require_tenant(x_tenant_id)
    require_hr(x_role)
    if not knowledge.delete_document(tenant_id, doc_id):
        raise HTTPException(status_code=404, detail="documento não encontrado")
    return {"doc_id": doc_id, "reindex": knowledge.reindex(tenant_id)}
