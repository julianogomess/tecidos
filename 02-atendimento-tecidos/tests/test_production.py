import datetime as dt
import json
import shutil

import pytest
from fastapi.testclient import TestClient

from atendimento_tecidos.config import Settings, load_settings
from atendimento_tecidos.content import DEFAULT_CONTENT_DIR, get_content, reset_content
from atendimento_tecidos.server import create_app
from atendimento_tecidos.storage import Store

DEMO_ROUTES = [("get", "/"), ("get", "/api/scenarios"), ("get", "/api/test-report"), ("post", "/chat")]


@pytest.fixture
def prod_env(tmp_path, monkeypatch):
    monkeypatch.setenv("STORAGE_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("OPENROUTER_API_KEY", "x")
    for key in ("WHATSAPP_TOKEN", "WHATSAPP_PHONE_NUMBER_ID", "WHATSAPP_APP_SECRET", "WHATSAPP_VERIFY_TOKEN", "ENABLE_DEMO", "TESTE_SENHA"):
        monkeypatch.setenv(key, "")
    return tmp_path / "data"


def _call(client, method, path):
    return client.post(path, json={"question": "oi"}) if method == "post" else client.get(path)


def test_demo_routes_hidden_by_default(prod_env):
    """Em produção, sem ENABLE_DEMO, a página de demo, a API de testes e /chat não existem."""
    with TestClient(create_app()) as client:
        for method, path in DEMO_ROUTES:
            assert _call(client, method, path).status_code == 404, path


def test_demo_routes_with_enable_demo(prod_env, monkeypatch):
    """ENABLE_DEMO=true liga a página de demo e o /chat."""
    monkeypatch.setenv("ENABLE_DEMO", "true")
    with TestClient(create_app()) as client:
        assert client.get("/").status_code == 200
        assert client.get("/api/scenarios").status_code == 200


def test_demo_hidden_when_settings_say_so():
    """Com settings explícitas sem demo, as rotas de demo somem também no modo de teste."""
    client = TestClient(create_app(graph=object(), settings=Settings(enable_demo=False)))
    assert client.get("/").status_code == 404


@pytest.mark.parametrize("raw, expected", [("true", True), ("1", True), ("sim", True), ("false", False), ("", False)])
def test_enable_demo_parsing(monkeypatch, raw, expected):
    """ENABLE_DEMO aceita true/1/sim (qualquer caixa); o resto desliga."""
    monkeypatch.setenv("ENABLE_DEMO", raw.upper())
    assert load_settings().enable_demo is expected


def test_health(prod_env):
    """/health responde ok, para o monitoramento do provedor."""
    with TestClient(create_app()) as client:
        res = client.get("/health")
    assert res.status_code == 200
    assert res.json() == {"status": "ok"}


def test_privacy_page_uses_store_name_and_email():
    """/privacidade mostra a política com o nome e o e-mail de loja.json, escapados."""
    res = TestClient(create_app(graph=object())).get("/privacidade")
    assert res.status_code == 200
    assert res.headers["content-type"].startswith("text/html")
    html = res.text
    assert "Tecidos Aurora" in html
    assert "privacidade@tecidosaurora.com.br" in html
    assert "90 dias" in html
    assert "{{" not in html


def test_privacy_page_without_email_uses_whatsapp(tmp_path, monkeypatch):
    """Sem emailPrivacidade, /privacidade indica o WhatsApp da loja como contato."""
    d = tmp_path / "conteudo"
    shutil.copytree(DEFAULT_CONTENT_DIR, d)
    loja = json.loads((d / "loja.json").read_text(encoding="utf-8"))
    loja["emailPrivacidade"] = ""
    (d / "loja.json").write_text(json.dumps(loja, ensure_ascii=False), encoding="utf-8")
    monkeypatch.setenv("CONTENT_DIR", str(d))
    reset_content()
    try:
        html = TestClient(create_app(graph=object())).get("/privacidade").text
    finally:
        monkeypatch.delenv("CONTENT_DIR")
        reset_content()
    assert "mailto:" not in html
    assert loja["whatsappLink"] in html
    assert loja["whatsappExibicao"] in html
    assert "{{" not in html


async def test_startup_purges_old_data(prod_env):
    """Ao subir, o servidor apaga dados com mais de 90 dias."""
    old = dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=100)
    store = await Store.open(prod_env / "app.db", now=lambda: old)
    await store.mark_message_seen("wamid.antiga")
    await store.mark_message_seen("wamid.nova_sem_relogio")
    await store.close()
    store = await Store.open(prod_env / "app.db")
    await store.mark_message_seen("wamid.recente")
    await store.close()

    with TestClient(create_app()):
        pass

    store = await Store.open(prod_env / "app.db")
    try:
        assert await store.mark_message_seen("wamid.antiga") is True
        assert await store.mark_message_seen("wamid.recente") is False
    finally:
        await store.close()


async def test_startup_purges_old_conversation_history(prod_env):
    """A limpeza de 90 dias também apaga o histórico da conversa guardado pelo checkpointer."""
    from langchain_core.messages import HumanMessage
    from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
    from langgraph.graph import START, MessagesState, StateGraph

    old = dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=100)
    store = await Store.open(prod_env / "app.db", now=lambda: old)
    old_thread = await store.session_thread("5511988887777", timeout_hours=12)
    await store.close()
    store = await Store.open(prod_env / "app.db")
    recent_thread = await store.session_thread("5511900000000", timeout_hours=12)
    await store.close()

    builder = StateGraph(MessagesState).add_node("noop", lambda s: {}).add_edge(START, "noop")
    async with AsyncSqliteSaver.from_conn_string(str(prod_env / "checkpoints.db")) as saver:
        graph = builder.compile(checkpointer=saver)
        for thread in (old_thread, recent_thread):
            await graph.ainvoke({"messages": [HumanMessage("texto da cliente")]}, {"configurable": {"thread_id": thread}})

    with TestClient(create_app()):
        pass

    async with AsyncSqliteSaver.from_conn_string(str(prod_env / "checkpoints.db")) as saver:
        assert await saver.aget_tuple({"configurable": {"thread_id": old_thread}}) is None
        assert await saver.aget_tuple({"configurable": {"thread_id": recent_thread}}) is not None


def test_test_page_off_by_default_in_production(prod_env):
    with TestClient(create_app()) as client:
        assert client.get("/teste").status_code == 404


def test_test_page_with_password_in_production(prod_env, monkeypatch):
    """Com TESTE_SENHA, a produção publica /teste com o fluxo do WhatsApp, mesmo sem as variáveis do WhatsApp."""
    monkeypatch.setenv("TESTE_SENHA", "senha-da-loja-123")
    with TestClient(create_app()) as client:
        assert client.get("/teste").status_code == 200
        assert client.app.state.sandbox is not None
        assert client.app.state.handler is None  # WhatsApp continua desligado
        assert client.post("/teste/api/entrar", json={"senha": "senha-da-loja-123"}).status_code == 204
        assert client.get("/teste/api/sessao").status_code == 200
        assert client.post("/webhook").status_code == 404


def test_startup_imports_files_once_then_uses_database(prod_env, tmp_path, monkeypatch):
    """Na primeira subida, os arquivos viram a versão 1 e empresa.json vira notas pendentes; depois o banco manda."""
    import asyncio

    from atendimento_tecidos.portal.repository import PortalRepository

    content_dir = tmp_path / "conteudo"
    shutil.copytree(DEFAULT_CONTENT_DIR, content_dir)
    (content_dir / "empresa.json").write_text(json.dumps({"resumo": "Loja do Brás."}), encoding="utf-8")
    monkeypatch.setenv("CONTENT_DIR", str(content_dir))
    with TestClient(create_app()):
        assert get_content().store["nome"] == "Tecidos Aurora"

    # editar os arquivos depois da primeira subida não muda o que está em vigor
    store = json.loads((content_dir / "loja.json").read_text(encoding="utf-8"))
    (content_dir / "loja.json").write_text(json.dumps({**store, "nome": "Outro Nome"}), encoding="utf-8")
    reset_content()
    with TestClient(create_app()):
        assert get_content().store["nome"] == "Tecidos Aurora"

    async def check():
        repo = await PortalRepository.open(prod_env / "app.db")
        try:
            assert [v["id"] for v in await repo.list_versions()] == [1]
            assert [d["title"] for d in await repo.list_drafts(status="pendente")] == ["Sobre a loja"]
        finally:
            await repo.close()

    asyncio.run(check())
