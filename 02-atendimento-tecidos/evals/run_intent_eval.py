"""Avaliação do classificador de intenções contra o modelo real (OpenRouter).

Uso (na pasta 02-atendimento-tecidos):
    uv run python evals/run_intent_eval.py              # 1 rodada
    uv run python evals/run_intent_eval.py --rounds 3   # repete cada caso 3 vezes
    uv run python evals/run_intent_eval.py --label antes

Mede três coisas:
- acerto de intenção (e do faqTopic, quando o caso define um);
- escalonamento: a mensagem foi (ou não) para um funcionário quando devia;
- falsos alarmes: mensagens que o bot resolveria sozinho e foram para um funcionário.

Grava o resultado em reports/intent-eval-<label>.json.
"""

import argparse
import asyncio
import json
import logging
import sys
import time
from collections import Counter
from pathlib import Path

from langchain_core.messages import AIMessage, HumanMessage

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from atendimento_tecidos.config import load_config  # noqa: E402
from atendimento_tecidos.graph.nodes import identify_intent as node_module  # noqa: E402
from atendimento_tecidos.services.openrouter_service import OpenRouterService  # noqa: E402

CASES_FILE = Path(__file__).resolve().parent / "intent_cases.json"
REPORTS_DIR = ROOT / "reports"
HUMAN = "human_support"


def build_state(case: dict) -> dict:
    messages = [
        HumanMessage(m["content"]) if m["role"] == "user" else AIMessage(m["content"])
        for m in case.get("history", [])
    ]
    messages.append(HumanMessage(case["message"]))
    return {"messages": messages, **case.get("previousTurn", {})}


class CapturingLLM:
    """Repassa ao serviço real e guarda o reasoning (o nó o tira do estado)."""

    def __init__(self, inner):
        self.inner = inner
        self.last_reasoning: str | None = None

    async def generate_structured(self, system_prompt, user_prompt, schema):
        result = await self.inner.generate_structured(system_prompt, user_prompt, schema)
        if result.success:
            self.last_reasoning = getattr(result.data, "reasoning", None)
        return result


async def run_case(service, case: dict, semaphore: asyncio.Semaphore) -> dict:
    async with semaphore:
        llm = CapturingLLM(service)
        node = node_module.create_identify_intent_node(llm)
        out = await node(build_state(case))
    got = out.get("intent")
    ok_intent = got == case["expected"]
    ok_topic = "faqTopic" not in case or out.get("faqTopic") == case["faqTopic"]
    return {
        "id": case["id"],
        "message": case["message"],
        "expected": case["expected"],
        "got": got,
        "faqTopic": out.get("faqTopic"),
        "subject": out.get("subject"),
        "error": out.get("error"),
        "reasoning": llm.last_reasoning,
        "ok": ok_intent and ok_topic,
    }


def summarize(results: list[dict]) -> dict:
    valid = [r for r in results if not r["error"]]
    should = [r for r in valid if r["expected"] == HUMAN]
    should_not = [r for r in valid if r["expected"] != HUMAN]
    by_intent: dict[str, Counter] = {}
    for r in valid:
        by_intent.setdefault(r["expected"], Counter())["ok" if r["ok"] else "fail"] += 1
    return {
        "total": len(results),
        "llmErrors": len(results) - len(valid),
        "accuracy": round(sum(r["ok"] for r in valid) / len(valid), 3) if valid else None,
        "escalationRecall": round(sum(r["got"] == HUMAN for r in should) / len(should), 3) if should else None,
        "falseEscalations": sum(r["got"] == HUMAN for r in should_not),
        "byExpectedIntent": {k: f"{c['ok']}/{c['ok'] + c['fail']}" for k, c in sorted(by_intent.items())},
    }


async def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--rounds", type=int, default=1)
    parser.add_argument("--label", default="atual")
    parser.add_argument("--only", help="ids separados por vírgula")
    parser.add_argument("--concurrency", type=int, default=6)
    args = parser.parse_args()

    logging.basicConfig(level=logging.WARNING)
    cases = json.loads(CASES_FILE.read_text(encoding="utf-8"))
    if args.only:
        wanted = set(args.only.split(","))
        cases = [c for c in cases if c["id"] in wanted]

    config = load_config()
    if not config.api_key:
        print("OPENROUTER_API_KEY não definida (.env)")
        return 2
    service = OpenRouterService(config)
    semaphore = asyncio.Semaphore(args.concurrency)

    started = time.perf_counter()
    results = await asyncio.gather(
        *(run_case(service, c, semaphore) for _ in range(args.rounds) for c in cases)
    )
    elapsed = time.perf_counter() - started
    summary = summarize(results)

    print(f"\n== {args.label}: {len(cases)} casos x {args.rounds} rodada(s) em {elapsed:.0f}s ==")
    for key, value in summary.items():
        print(f"{key}: {value}")
    failures = [r for r in results if not r["ok"]]
    if failures:
        print("\nErros:")
    for r in sorted(failures, key=lambda r: r["id"]):
        topic = f" ({r['faqTopic']})" if r["faqTopic"] else ""
        print(f"- {r['id']} esperado={r['expected']} obtido={r['got']}{topic} | {r['message']}")
        if r["reasoning"]:
            print(f"    raciocínio: {r['reasoning']}")

    REPORTS_DIR.mkdir(exist_ok=True)
    out_file = REPORTS_DIR / f"intent-eval-{args.label}.json"
    out_file.write_text(
        json.dumps({"summary": summary, "results": results}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(f"\nResultado completo: {out_file}")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
