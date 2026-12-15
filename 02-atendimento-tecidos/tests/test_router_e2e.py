"""E2E real: chama o OpenRouter de verdade. Pulado sem OPENROUTER_API_KEY."""

import json
import os
import time
from pathlib import Path

import pytest
from dotenv import dotenv_values, load_dotenv
from fastapi.testclient import TestClient

from atendimento_tecidos.scenarios import DEMO_SCENARIOS, evaluate_checks
from atendimento_tecidos.config import Settings
from atendimento_tecidos.server import create_app

pytestmark = [
    pytest.mark.e2e,
    pytest.mark.skipif(
        not (os.environ.get("OPENROUTER_API_KEY") or dotenv_values().get("OPENROUTER_API_KEY")),
        reason="OPENROUTER_API_KEY não definida",
    ),
]


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    # .env só é carregado durante os testes e2e (load_dotenv muta os.environ,
    # inclusive via load_config); o ambiente é restaurado ao final do módulo.
    saved = dict(os.environ)
    load_dotenv()
    try:
        # O "with" mantém um único event loop durante o módulo; sem ele cada requisição
        # roda num loop novo e o cliente HTTP assíncrono do LLM quebra ("Event loop is closed").
        # /chat é rota de demonstração: ligada explicitamente; banco numa pasta temporária
        settings = Settings(enable_demo=True, storage_dir=str(tmp_path_factory.mktemp("e2e-data")))
        with TestClient(create_app(settings=settings)) as test_client:
            yield test_client
    finally:
        os.environ.clear()
        os.environ.update(saved)


def ask(client: TestClient, question: str) -> dict:
    response = client.post("/chat", json={"question": question})
    print(f"\n[{question}] -> {response.status_code} {response.text}")
    assert response.status_code == 200
    return response.json()


RESULTS: list[dict] = []
REPORT_FILE = Path(__file__).resolve().parents[1] / "reports" / "e2e-scenarios.json"


@pytest.fixture(scope="module", autouse=True)
def _write_scenario_results():
    """Grava reports/e2e-scenarios.json uma vez, ao final do módulo."""
    yield
    if RESULTS:
        REPORT_FILE.parent.mkdir(exist_ok=True)
        REPORT_FILE.write_text(json.dumps(RESULTS, ensure_ascii=False, indent=2), encoding="utf-8")


@pytest.mark.parametrize("scenario", DEMO_SCENARIOS, ids=[s["id"] for s in DEMO_SCENARIOS])
def test_scenario(client, scenario):
    """Cenário de demonstração com o modelo real: todos os checks declarados passam."""
    started = time.perf_counter()
    response = client.post("/chat", json={"question": scenario["question"]})
    duration = time.perf_counter() - started
    print(f"\n[{scenario['question']}] -> {response.status_code} {response.text}")
    body = response.json() if response.status_code == 200 else {}
    checks = evaluate_checks(scenario, body)
    messages = body.get("messages") or []
    RESULTS.append(
        {
            "id": scenario["id"],
            "title": scenario["title"],
            "question": scenario["question"],
            "statusCode": response.status_code,
            "intent": body.get("intent"),
            "actionSuccess": body.get("actionSuccess"),
            "actionData": body.get("actionData"),
            "lastMessage": messages[-1]["content"] if messages else None,
            "checks": checks,
            "durationSeconds": round(duration, 3),
        }
    )
    assert response.status_code == 200
    failed = [c for c in checks if not c["passed"]]
    assert not failed, failed
