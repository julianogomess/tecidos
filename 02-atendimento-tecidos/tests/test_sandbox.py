"""Página de testes (/teste): as donas da loja conversam com o bot antes de ligar o WhatsApp."""

import datetime as dt

import pytest
from fastapi.testclient import TestClient
from langgraph.checkpoint.memory import InMemorySaver

from atendimento_tecidos.config import Settings, load_settings
from atendimento_tecidos.graph.graph import build_conversation_graph
from atendimento_tecidos.prompts.v1.identify_intent import IntentSchema
from atendimento_tecidos.prompts.v1.message_generator import MessageSchema
from atendimento_tecidos.sandbox import Sandbox, chat_phone
from atendimento_tecidos.server import create_app
from atendimento_tecidos.services.catalog_service import CatalogService
from atendimento_tecidos.services.faq_service import FaqService
from atendimento_tecidos.services.openrouter_service import StructuredResult
from atendimento_tecidos.services.social_media_service import SocialMediaService
from atendimento_tecidos.services.support_service import SupportService
from atendimento_tecidos.storage import Store
from atendimento_tecidos.texts import handoff_notice, staff_closed
from tests.fakes import FakeLLM

PASSWORD = "senha-teste-123"
TEAM = [{"nome": "Mariana Souza", "telefone": "5511977776666"}]
CONFIRMATION = "Ana Paula, abri seu atendimento! Protocolo AUR-000001."


def _llm(intent: str = "human_support", reply: str = CONFIRMATION) -> FakeLLM:
    return FakeLLM({
        IntentSchema: StructuredResult(
            success=True, data=IntentSchema(reasoning="r", intent=intent, customerName="Ana Paula", subject="pedido com defeito")
        ),
        MessageSchema: StructuredResult(success=True, data=MessageSchema(message=reply)),
    })


@pytest.fixture
async def store(tmp_path):
    s = await Store.open(tmp_path / "app.db")
    yield s
    await s.close()


def _client(store, llm=None, password=PASSWORD) -> TestClient:
    llm = llm or _llm()
    graph = build_conversation_graph(
        llm, CatalogService(), FaqService(), SocialMediaService(),
        SupportService(store=store, staff=TEAM), checkpointer=InMemorySaver(),
    )
    settings = Settings(test_password=password)
    sandbox = Sandbox.build(graph, store, TEAM, settings)
    return TestClient(create_app(graph=graph, settings=settings, sandbox=sandbox))


def _login(client: TestClient) -> None:
    assert client.post("/teste/api/entrar", json={"senha": PASSWORD}).status_code == 204


def _say(client: TestClient, text: str, chat: str = "chat-ana-1") -> dict:
    r = client.post("/teste/api/mensagem", json={"chatId": chat, "texto": text, "nome": "Ana"})
    assert r.status_code == 200, r.text
    return r.json()


def test_sandbox_off_without_password():
    """Sem TESTE_SENHA a página de testes não existe."""
    client = TestClient(create_app(graph=object(), settings=Settings()))
    assert client.get("/teste").status_code == 404
    assert client.post("/teste/api/mensagem", json={}).status_code == 404


async def test_page_is_served(store):
    r = _client(store).get("/teste")
    assert r.status_code == 200
    assert "text/html" in r.headers["content-type"]
    assert "Tecidos Aurora" in r.text


async def test_api_requires_login(store):
    client = _client(store)
    assert client.get("/teste/api/sessao").status_code == 401
    r = client.post("/teste/api/mensagem", json={"chatId": "chat-ana-1", "texto": "oi"})
    assert r.status_code == 401


async def test_login_with_wrong_and_right_password(store):
    client = _client(store)
    assert client.post("/teste/api/entrar", json={"senha": "errada"}).status_code == 401
    assert client.get("/teste/api/sessao").status_code == 401
    _login(client)
    assert client.get("/teste/api/sessao").status_code == 200


async def test_forged_cookie_rejected(store):
    client = _client(store)
    client.cookies.set("teste_sessao", "qualquer-coisa")
    assert client.get("/teste/api/sessao").status_code == 401


async def test_login_blocked_after_many_failures(store):
    """Depois de 10 senhas erradas, nem a certa entra por um tempo (contra tentativa e erro)."""
    client = _client(store)
    for _ in range(10):
        client.post("/teste/api/entrar", json={"senha": "errada"})
    assert client.post("/teste/api/entrar", json={"senha": PASSWORD}).status_code == 429


async def test_message_runs_whatsapp_flow_and_shows_staff_notice(store):
    """A mensagem passa pelo mesmo fluxo do WhatsApp; o aviso ao atendente aparece, mas não é enviado."""
    client = _client(store)
    _login(client)
    body = _say(client, "quero falar com um atendente")
    assert body["events"] == [
        {"type": "reply", "text": CONFIRMATION},
        {
            "type": "notice",
            "attendant": "Mariana Souza",
            "protocol": "AUR-000001",
            "customerName": "Ana Paula",
            "subject": "pedido com defeito",
        },
    ]
    assert body["handoff"] == {"protocol": "AUR-000001", "attendant": "Mariana Souza"}


async def test_during_handoff_bot_pauses_and_attendant_can_end(store):
    llm = _llm()
    client = _client(store, llm)
    _login(client)
    _say(client, "quero falar com um atendente")
    calls = len(llm.calls)
    paused = _say(client, "oi? alguém aí?")
    assert paused["events"] == [{"type": "reply", "text": handoff_notice("AUR-000001", "Mariana Souza")}]
    assert len(llm.calls) == calls  # bot não responde durante o atendimento humano

    r = client.post("/teste/api/encerrar", json={"chatId": "chat-ana-1"})
    assert r.status_code == 200
    assert r.json()["events"] == [
        {"type": "staff", "attendant": "Mariana Souza", "text": staff_closed("AUR-000001")}
    ]
    assert r.json()["handoff"] is None
    assert len(llm.calls) == calls


async def test_end_without_handoff_is_404(store):
    client = _client(store)
    _login(client)
    assert client.post("/teste/api/encerrar", json={"chatId": "chat-ana-1"}).status_code == 404


async def test_each_chat_is_a_different_customer(store):
    client = _client(store)
    _login(client)
    _say(client, "quero falar com um atendente", chat="chat-ana-1")
    other = _say(client, "quero falar com um atendente", chat="chat-bia-2")
    assert other["handoff"]["protocol"] == "AUR-000002"
    assert chat_phone("chat-ana-1") != chat_phone("chat-bia-2")
    assert chat_phone("chat-ana-1") == chat_phone("chat-ana-1")
    assert chat_phone("chat-ana-1").startswith("55000")


@pytest.mark.parametrize("chat", ["", "a b", "x" * 65, "../etc"])
async def test_invalid_chat_id_rejected(store, chat):
    client = _client(store)
    _login(client)
    r = client.post("/teste/api/mensagem", json={"chatId": chat, "texto": "oi"})
    assert r.status_code == 422


async def test_empty_or_huge_text_rejected(store):
    client = _client(store)
    _login(client)
    for text in ("   ", "x" * 2001):
        assert client.post("/teste/api/mensagem", json={"chatId": "chat-ana-1", "texto": text}).status_code == 422


async def test_feedback_saved_and_listed(store):
    client = _client(store)
    _login(client)
    r = client.post("/teste/api/anotacao", json={
        "chatId": "chat-ana-1", "pergunta": "tem linho?", "resposta": "Temos sim",
        "avaliacao": "problema", "comentario": "faltou o preço",
    })
    assert r.status_code == 204
    notes = client.get("/teste/api/anotacoes").json()
    assert len(notes) == 1
    assert notes[0]["avaliacao"] == "problema" and notes[0]["comentario"] == "faltou o preço"
    assert notes[0]["pergunta"] == "tem linho?" and notes[0]["resposta"] == "Temos sim"


async def test_feedback_rating_validated(store):
    client = _client(store)
    _login(client)
    r = client.post("/teste/api/anotacao", json={
        "chatId": "chat-ana-1", "pergunta": "a", "resposta": "b", "avaliacao": "talvez",
    })
    assert r.status_code == 422


async def test_feedback_purged_after_90_days(tmp_path):
    now = [dt.datetime(2026, 12, 14, tzinfo=dt.timezone.utc)]
    store = await Store.open(tmp_path / "app.db", now=lambda: now[0])
    await store.add_feedback("chat-ana-1", "p", "r", "ok", "")
    now[0] += dt.timedelta(days=91)
    await store.purge_older_than(90)
    assert await store.list_feedback() == []
    await store.close()


def test_short_test_password_rejected(monkeypatch):
    monkeypatch.setenv("TESTE_SENHA", "curta")
    with pytest.raises(ValueError, match="TESTE_SENHA"):
        load_settings()


async def test_page_shows_store_name_from_content(store, monkeypatch):
    """A página usa o nome da loja de loja.json, não um nome fixo."""
    from pathlib import Path

    from atendimento_tecidos.content import get_content

    monkeypatch.setenv("CONTENT_DIR", str(Path(__file__).resolve().parents[1] / "conteudo"))
    get_content.cache_clear()
    try:
        page = _client(store).get("/teste").text
    finally:
        get_content.cache_clear()
    assert "Lebitex Tecidos" in page
    assert "Tecidos Aurora" not in page
    assert "{{NOME}}" not in page
