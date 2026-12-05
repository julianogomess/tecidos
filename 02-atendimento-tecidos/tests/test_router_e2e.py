"""E2E real: chama o OpenRouter de verdade. Pulado sem OPENROUTER_API_KEY."""

import os

import pytest
from dotenv import dotenv_values, load_dotenv
from fastapi.testclient import TestClient

from atendimento_tecidos.server import create_app

pytestmark = [
    pytest.mark.e2e,
    pytest.mark.skipif(
        not (os.environ.get("OPENROUTER_API_KEY") or dotenv_values().get("OPENROUTER_API_KEY")),
        reason="OPENROUTER_API_KEY não definida",
    ),
]


@pytest.fixture(scope="module")
def client():
    # .env só é carregado durante os testes e2e (load_dotenv muta os.environ,
    # inclusive via load_config); o ambiente é restaurado ao final do módulo.
    saved = dict(os.environ)
    load_dotenv()
    try:
        # O "with" mantém um único event loop durante o módulo; sem ele cada requisição
        # roda num loop novo e o cliente HTTP assíncrono do LLM quebra ("Event loop is closed").
        with TestClient(create_app()) as test_client:
            yield test_client
    finally:
        os.environ.clear()
        os.environ.update(saved)


def ask(client: TestClient, question: str) -> dict:
    response = client.post("/chat", json={"question": question})
    print(f"\n[{question}] -> {response.status_code} {response.text}")
    assert response.status_code == 200
    return response.json()


def test_human_support(client):
    body = ask(
        client,
        "Meu nome é Ana Paula e quero falar com um atendente sobre um pedido que chegou com defeito",
    )
    assert body["intent"] == "human_support"
    assert body["actionSuccess"] is True
    assert body["actionData"]["protocol"].startswith("AUR-")


def test_faq(client):
    body = ask(client, "Vocês cobram frete? Qual o valor mínimo para frete grátis?")
    assert body["intent"] == "faq"
    assert body["actionSuccess"] is True
    assert body["actionData"]["id"] == "frete"


def test_social_media(client):
    body = ask(client, "Qual é o Instagram de vocês?")
    assert body["intent"] == "social_media"
    assert body["actionSuccess"] is True


def test_product_recommendation(client):
    body = ask(client, "Quero um tecido de linho para fazer cortinas, até 60 reais o metro")
    assert body["intent"] == "product_recommendation"
    assert body["actionSuccess"] is True
    assert body["actionData"]
    assert all(p["pricePerMeter"] <= 60 for p in body["actionData"])


def test_greeting_returns_menu(client):
    body = ask(client, "oi")
    assert body["intent"] == "unknown"
    last = body["messages"][-1]
    assert last["type"] == "ai"
    assert last["content"].strip()
    content = last["content"].casefold()
    assert any(t in content for t in ("atendente", "tecido", "redes", "dúvida", "duvida"))
