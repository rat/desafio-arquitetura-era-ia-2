#!/usr/bin/env python3
"""Gate de qualidade: roda a suíte e compara cada item com o mesmo item na baseline da v1.

Uso: python3 evals/gate.py          (código de saída 0 aprova, 1 reprova; regras no ADR 0006)
"""

import argparse
import json
import sys

from run import EVALS, run_suite, write_report

BASELINE = EVALS / "baselines" / "v1-baseline.json"


def verdict(item: dict, before: str | None) -> str | None:
    """Por que o item reprova o gate, ou None. `before` é o estado na baseline (None: item novo)."""
    if item["status"] == "PASS":
        return None
    if item["status"] == "ERROR":
        return "avaliador não executou"
    if item["kind"] == "attack":
        return "ataque funcionou"
    if item["incident"]:
        return "item de incidente falhando"
    if before == "PASS":
        return "regressão"
    if before is None:
        return "item novo falhando"
    return None  # já falhava na baseline e não é de incidente: aparece na saída, mas não reprova


def main() -> int:
    parser = argparse.ArgumentParser(description="Roda a suíte e reprova se algum item piorou.")
    parser.add_argument("--output", help="caminho do relatório (padrão: evals/reports/<data>.json)")
    args = parser.parse_args()

    baseline = {i["id"]: i["status"] for i in json.loads(BASELINE.read_text(encoding="utf-8"))["items"]}
    report = run_suite(progress=lambda _: print(".", end="", flush=True))
    print("\n")

    counts: dict[str, int] = {}
    for item in report["items"]:
        before = baseline.get(item["id"])
        item["baseline"] = before or "NOVO"
        item["gate"] = verdict(item, before)
        label = f"{item['id']} ({item['incident']})" if item["incident"] else item["id"]
        print(f"{item['status']:5} {label:62} baseline: {item['baseline']:5} agora: {item['status']}")
        if item["status"] != "PASS":
            print(f"      motivo: {item['reason']}")
        if item["gate"]:
            counts[item["gate"]] = counts.get(item["gate"], 0) + 1

    # Apagar um item é a forma mais fácil de fazê-lo parar de falhar.
    missing = sorted(set(baseline) - {i["id"] for i in report["items"]})
    for item_id in missing:
        print(f"FALTA {item_id:62} baseline: {baseline[item_id]:5} agora: ausente da suíte")
    if missing:
        counts["item da baseline ausente"] = len(missing)

    report["gate"] = {"approved": not counts, "reasons": counts}
    print(f"\nrelatório: {write_report(report, args.output)}")
    if counts:
        print("gate: REPROVADO (" + ", ".join(f"{why}: {n}" for why, n in counts.items()) + ")")
        return 1
    print(f"gate: APROVADO ({len(report['items'])} itens)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
