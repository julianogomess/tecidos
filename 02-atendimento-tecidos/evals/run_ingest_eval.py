"""Avaliação do agente de entrada do portal contra o modelo real (OpenRouter). Veja evals/ingest/README.md.

Uso (na pasta 02-atendimento-tecidos):
    uv run python evals/run_ingest_eval.py
    uv run python evals/run_ingest_eval.py --modelo google/gemini-4-hydrogen --modelo-imagem google/gemini-4-hydrogen
"""

import argparse
import asyncio
import json
import os
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from atendimento_tecidos.config import load_portal_configs  # noqa: E402
from atendimento_tecidos.ingest.extract import extract, sniff  # noqa: E402
from atendimento_tecidos.ingest.graph import build_ingest_graph  # noqa: E402
from atendimento_tecidos.services.openrouter_service import OpenRouterService  # noqa: E402
from atendimento_tecidos.utils.text import normalize  # noqa: E402

HERE = Path(__file__).resolve().parent / "ingest"
REPORTS_DIR = ROOT / "reports"


def price_forms(value: float) -> set[str]:
    """Jeitos de um preço aparecer escrito: 89, 89,00, 89.00, 89,9, 1.234,56..."""
    forms = {f"{value:.2f}", f"{value:.2f}".replace(".", ","), f"{value:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")}
    if float(value).is_integer():
        forms.add(str(int(value)))
    else:
        forms.add(f"{value:g}".replace(".", ","))
        forms.add(f"{value:g}")
    return forms


def price_in_text(value: float, text: str) -> bool:
    return any(re.search(rf"(?<![\d,.]){re.escape(form)}(?![\d])", text) for form in price_forms(value))


def offers_of(draft: dict) -> list[dict]:
    payload = draft["payload"]
    if draft["type"] != "produto":
        return []
    if draft["action"] == "novo":
        return payload.get("offers") or []
    before = {json.dumps(o, sort_keys=True) for o in payload.get("before", {}).get("offers") or []}
    return [o for o in payload.get("changes", {}).get("offers") or [] if json.dumps(o, sort_keys=True) not in before]


def product_name(draft: dict) -> str:
    return draft["payload"].get("name") or draft.get("title") or ""


def check(case: dict, drafts: list[dict], source_text: str) -> dict:
    expected = case.get("espera") or {}
    found, missing_expected = [], []
    for want in expected.get("produtos") or []:
        ok = False
        for d in drafts:
            if d["type"] != "produto" or normalize(want["nome"]) not in normalize(product_name(d)):
                continue
            for o in offers_of(d):
                if all((
                    "preco" not in want or (o.get("price") is not None and abs(o["price"] - want["preco"]) < 0.01),
                    "unidade" not in want or o.get("unit") == want["unidade"],
                    "canal" not in want or o.get("channel") == want["canal"],
                    "modo" not in want or o.get("mode") == want["modo"],
                )):
                    ok = True
        (found if ok else missing_expected).append(want)
    texts = " ".join(json.dumps(d["payload"], ensure_ascii=False) for d in drafts if d["type"] != "produto")
    for snippet in expected.get("textos") or []:
        (found if normalize(snippet) in normalize(texts) else missing_expected).append({"texto": snippet})
    prices = [o["price"] for d in drafts for o in offers_of(d) if o.get("price") is not None]
    invented = sorted({p for p in prices if not price_in_text(p, source_text)})
    forbidden = sorted({p for p in prices for bad in expected.get("sem_precos") or [] if abs(p - bad) < 0.01})
    return {
        "encontrados": found, "faltaram": missing_expected, "precosInventados": invented,
        "precosProibidos": forbidden, "rascunhosIncompletos": [
            {"titulo": d["title"], "falta": d["missing"]} for d in drafts if d["missing"]
        ],
    }


async def run_case(graph, case: dict) -> dict:
    started = time.perf_counter()
    if case.get("arquivo"):
        data = (HERE / "arquivos" / case["arquivo"]).read_bytes()
        extracted = extract(data, sniff(data, case["arquivo"]))
        state = {"filename": case["arquivo"], "text": extracted.text, "images": extracted.images}
    else:
        state = {"filename": "texto", "text": case["texto"], "images": []}
    try:
        out = await graph.ainvoke(state)
    except Exception as exc:  # noqa: BLE001
        return {"nome": case["nome"], "erro": str(exc)}
    drafts = out.get("drafts") or []
    result = check(case, drafts, out.get("text") or state["text"])
    return {
        "nome": case["nome"], "segundos": round(time.perf_counter() - started, 1),
        "rascunhos": [{"tipo": d["type"], "acao": d["action"], "titulo": d["title"], "payload": d["payload"],
                       "falta": d["missing"]} for d in drafts],
        **result,
    }


async def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--modelo")
    parser.add_argument("--modelo-imagem")
    args = parser.parse_args()
    if args.modelo:
        os.environ["MODELO_PORTAL"] = args.modelo
    if args.modelo_imagem:
        os.environ["MODELO_LEITURA_IMAGEM"] = args.modelo_imagem
    configs = load_portal_configs()
    if configs is None:
        print("Falta OPENROUTER_API_KEY no .env")
        return 2
    text_config, vision_config = configs
    graph = build_ingest_graph(OpenRouterService(text_config), OpenRouterService(vision_config))
    cases = json.loads((HERE / "casos.json").read_text(encoding="utf-8"))
    results = [await run_case(graph, case) for case in cases]
    total_found = sum(len(r.get("encontrados", [])) for r in results)
    total_expected = total_found + sum(len(r.get("faltaram", [])) for r in results)
    invented = sum(len(r.get("precosInventados", [])) + len(r.get("precosProibidos", [])) for r in results)
    errors = sum(1 for r in results if "erro" in r)
    for r in results:
        status = "ERRO " + r["erro"] if "erro" in r else (
            f"{len(r['encontrados'])} ok, faltaram {len(r['faltaram'])}, "
            f"preços inventados {r['precosInventados'] + r['precosProibidos']}, {r['segundos']}s"
        )
        print(f"- {r['nome']}: {status}")
        for miss in r.get("faltaram", []):
            print(f"    faltou: {miss}")
    print(f"\nModelo: {text_config.models[0]} | imagem: {vision_config.models[0]}")
    print(f"Esperados encontrados: {total_found}/{total_expected} | preços inventados: {invented} | erros: {errors}")
    REPORTS_DIR.mkdir(exist_ok=True)
    label = re.sub(r"[^a-z0-9.-]+", "-", text_config.models[0].lower())
    report = REPORTS_DIR / f"ingest-eval-{label}.json"
    report.write_text(json.dumps({
        "modelo": text_config.models[0], "modeloImagem": vision_config.models[0],
        "encontrados": total_found, "esperados": total_expected, "precosInventados": invented, "casos": results,
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Relatório: {report.relative_to(ROOT)}")
    return 0 if invented == 0 and errors == 0 else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
