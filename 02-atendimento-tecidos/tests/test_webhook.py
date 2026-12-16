import asyncio
import hashlib
import hmac
import json
import logging

import pytest
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage
from langgraph.checkpoint.memory import InMemorySaver

from atendimento_tecidos.config import Settings, WhatsAppConfig
from atendimento_tecidos.graph.graph import build_conversation_graph
from atendimento_tecidos.prompts.v1.identify_intent import IntentSchema
from atendimento_tecidos.prompts.v1.message_generator import MessageSchema
from atendimento_tecidos.server import create_app
from atendimento_tecidos.services.catalog_service import CatalogService
from atendimento_tecidos.services.faq_service import FaqService
from atendimento_tecidos.services.openrouter_service import StructuredResult
from atendimento_tecidos.services.social_media_service import SocialMediaService
from atendimento_tecidos.services.support_service import SupportService
from atendimento_tecidos.storage import Store
from atendimento_tecidos.texts import GENERIC_ERROR_MESSAGE, NON_TEXT_MESSAGE, RATE_LIMIT_MESSAGE
from atendimento_tecidos.whatsapp.handler import MessageHandler
from atendimento_tecidos.whatsapp.parsing import IncomingMessage
from tests.fakes import FakeLLM, FakeWhatsApp, wa_payload, wa_text

CONFIG = WhatsAppConfig(
    token="t", phone_number_id="999", app_secret="segredo", verify_token="frase-secreta",
    api_version="v23.0", template_lang="pt_BR",
)
TEAM = [{"nome": "Mariana Souza", "telefone": "5511977776666"}]
REPLY = "Olá! Posso ajudar com tecidos."
CUSTOMER = "5511988887777"


def _llm(intent: IntentSchema | None = None, reply: str = REPLY) -> FakeLLM:
    return FakeLLM({
        IntentSchema: StructuredResult(success=True, data=intent or IntentSchema(reasoning="r", intent="unknown")),
        MessageSchema: StructuredResult(success=True, data=MessageSchema(message=reply)),
    })


@pytest.fixture
async def store(tmp_path):
    s = await Store.open(tmp_path / "app.db")
    yield s
    await s.close()


def _handler(store, graph=None, llm=None, whatsapp=None, settings=None) -> tuple[MessageHandler, FakeWhatsApp]:
    whatsapp = whatsapp or FakeWhatsApp()
    if graph is None:
        graph = build_conversation_graph(
            llm or _llm(), CatalogService(), FaqService(), SocialMediaService(),
            SupportService(store=store, staff=TEAM), checkpointer=InMemorySaver(),
        )
    return MessageHandler(graph, store, whatsapp, TEAM, settings or Settings()), whatsapp


def _text(body: str, msg_id: str = "wamid.1", wa_id: str = CUSTOMER) -> IncomingMessage:
    return IncomingMessage(id=msg_id, wa_id=wa_id, profile_name="Ana", kind="text", text=body)


def _sign(raw: bytes) -> str:
    return "sha256=" + hmac.new(b"segredo", raw, hashlib.sha256).hexdigest()


def _post(client: TestClient, payload: dict, signature: str | None = "auto"):
    raw = json.dumps(payload).encode()
    headers = {"Content-Type": "application/json"}
    if signature == "auto":
        headers["X-Hub-Signature-256"] = _sign(raw)
    elif signature is not None:
        headers["X-Hub-Signature-256"] = signature
    return client.post("/webhook", content=raw, headers=headers)


def _app(handler) -> TestClient:
    return TestClient(create_app(graph=object(), handler=handler, whatsapp_config=CONFIG))


async def test_get_webhook_returns_challenge(store):
    """A verificação da Meta devolve o hub.challenge quando o token bate."""
    handler, _ = _handler(store)
    res = _app(handler).get("/webhook", params={
        "hub.mode": "subscribe", "hub.verify_token": "frase-secreta", "hub.challenge": "12345",
    })
    assert res.status_code == 200
    assert res.text == "12345"


@pytest.mark.parametrize("params", [
    {"hub.mode": "subscribe", "hub.verify_token": "errado", "hub.challenge": "1"},
    {"hub.mode": "unsubscribe", "hub.verify_token": "frase-secreta", "hub.challenge": "1"},
    {},
])
async def test_get_webhook_wrong_token_403(store, params):
    """Token errado, modo errado ou parâmetros ausentes devolvem 403."""
    handler, _ = _handler(store)
    assert _app(handler).get("/webhook", params=params).status_code == 403


@pytest.mark.parametrize("signature", [None, "sha256=deadbeef"])
async def test_post_webhook_bad_signature_403(store, signature):
    """Sem assinatura válida, o webhook recusa e não responde ninguém."""
    handler, whatsapp = _handler(store)
    res = _post(_app(handler), wa_payload(wa_text("oi")), signature=signature)
    assert res.status_code == 403
    assert whatsapp.texts == []


async def test_text_message_gets_reply(store):
    """Mensagem de texto assinada recebe 200 e a resposta do grafo no WhatsApp."""
    handler, whatsapp = _handler(store)
    res = _post(_app(handler), wa_payload(wa_text("oi")))
    assert res.status_code == 200
    assert whatsapp.texts == [(CUSTOMER, REPLY)]


async def test_invalid_json_with_valid_signature_is_ignored(store):
    """Corpo assinado mas que não é JSON devolve 200 e não faz nada."""
    handler, whatsapp = _handler(store)
    raw = b"nao-e-json"
    res = _app(handler).post("/webhook", content=raw, headers={"X-Hub-Signature-256": _sign(raw)})
    assert res.status_code == 200
    assert whatsapp.texts == []


async def test_status_events_ignored(store):
    """Eventos de entrega/leitura devolvem 200 sem enviar nada."""
    handler, whatsapp = _handler(store)
    res = _post(_app(handler), wa_payload(statuses=[{"id": "x", "status": "delivered"}]))
    assert res.status_code == 200
    assert whatsapp.texts == []


async def test_duplicate_message_replied_once(store):
    """A Meta reenviando a mesma mensagem (inclusive em paralelo) gera uma resposta só."""
    handler, whatsapp = _handler(store)
    msg = _text("oi")
    await asyncio.gather(handler.handle(msg), handler.handle(msg))
    await handler.handle(msg)
    assert whatsapp.texts == [(CUSTOMER, REPLY)]


async def test_two_messages_same_phone_in_order(store):
    """Duas mensagens do mesmo cliente são processadas uma de cada vez, na ordem de chegada."""
    events: list[str] = []

    class SlowGraph:
        async def ainvoke(self, state, config):
            text = state["messages"][0].content
            events.append(f"start {text}")
            await asyncio.sleep(0.05 if text == "primeira" else 0)
            events.append(f"end {text}")
            return {"messages": [AIMessage(f"resposta {text}")]}

    handler, whatsapp = _handler(store, graph=SlowGraph())
    await asyncio.gather(handler.handle(_text("primeira", "w1")), handler.handle(_text("segunda", "w2")))
    assert events == ["start primeira", "end primeira", "start segunda", "end segunda"]
    assert [t for _, t in whatsapp.texts] == ["resposta primeira", "resposta segunda"]


async def test_second_message_uses_same_session(store):
    """Mensagens seguidas do mesmo cliente caem na mesma sessão do grafo."""
    configs = []

    class RecordingGraph:
        async def ainvoke(self, state, config):
            configs.append((config["configurable"]["thread_id"], state["customerPhone"], state["profileName"]))
            return {"messages": [AIMessage("ok, resposta")]}

    handler, _ = _handler(store, graph=RecordingGraph())
    await handler.handle(_text("quero linho", "w1"))
    await handler.handle(_text("até 50 reais", "w2"))
    assert configs[0] == configs[1]
    assert configs[0][0].startswith(f"{CUSTOMER}:") and configs[0][1:] == (CUSTOMER, "Ana")


async def test_non_text_gets_fixed_reply_and_no_llm_call(store):
    """Áudio recebe o texto fixo pedindo texto e não chama o modelo."""
    llm = _llm()
    handler, whatsapp = _handler(store, llm=llm)
    await handler.handle(IncomingMessage(id="w1", wa_id=CUSTOMER, profile_name=None, kind="other", text=None))
    assert whatsapp.texts == [(CUSTOMER, NON_TEXT_MESSAGE)]
    assert llm.calls == []


async def test_rate_limit_message_once_per_hour(store):
    """Acima do limite, o cliente recebe um aviso uma vez e o modelo não é chamado."""
    llm = _llm()
    handler, whatsapp = _handler(store, llm=llm, settings=Settings(rate_limit_per_hour=2))
    for i in range(5):
        await handler.handle(_text(f"msg {i}", f"w{i}"))
    bodies = [t for _, t in whatsapp.texts]
    assert bodies == [REPLY, REPLY, RATE_LIMIT_MESSAGE]
    assert len([c for c in llm.calls if c[2] is IntentSchema]) == 2


async def test_reply_goes_to_wa_id_unchanged(store):
    """A resposta vai para o wa_id como chegou, mesmo sem o 9º dígito."""
    handler, whatsapp = _handler(store)
    await handler.handle(_text("oi", wa_id="551188887777"))
    assert whatsapp.texts == [("551188887777", REPLY)]


async def test_long_reply_sent_in_parts(store):
    """Resposta longa é enviada em várias mensagens, já no formato do WhatsApp."""
    long_reply = ("**Linho** " + "x" * 3000 + "\n\n") * 2
    handler, whatsapp = _handler(store, llm=_llm(reply=long_reply))
    await handler.handle(_text("oi"))
    assert len(whatsapp.texts) == 2
    assert all(body.startswith("*Linho* ") for _, body in whatsapp.texts)


async def test_graph_error_sends_generic_message(store):
    """Erro inesperado no grafo vira a mensagem genérica de erro para o cliente."""
    class Boom:
        async def ainvoke(self, *_a, **_k):
            raise RuntimeError("detalhe interno")

    handler, whatsapp = _handler(store, graph=Boom())
    await handler.handle(_text("oi"))
    assert whatsapp.texts == [(CUSTOMER, GENERIC_ERROR_MESSAGE)]


async def test_send_failure_does_not_raise(store, caplog):
    """Falha ao enviar pelo WhatsApp fica no log e não derruba o processamento."""
    from atendimento_tecidos.services.whatsapp_client import WhatsAppError

    class Broken(FakeWhatsApp):
        async def send_text(self, to, body):
            raise WhatsAppError("WhatsApp API 500: erro")

    handler, _ = _handler(store, whatsapp=Broken())
    with caplog.at_level(logging.ERROR):
        await handler.handle(_text("oi"))
    assert "WhatsApp API 500" in caplog.text


async def test_logs_mask_phone(store, caplog):
    """Os logs não trazem o telefone completo nem o texto do cliente ou da resposta."""
    handler, _ = _handler(store, llm=_llm(intent=IntentSchema(reasoning="r", intent="product_recommendation", fabricType="linho")))
    # nível de produção: INFO (o main deixa o aiosqlite em WARNING, pois o DEBUG dele mostra parâmetros SQL)
    with caplog.at_level(logging.INFO):
        await handler.handle(_text("quero linho para minha cortina secreta"))
    assert caplog.text
    assert CUSTOMER not in caplog.text
    assert "***7777" in caplog.text
    assert "cortina secreta" not in caplog.text
    assert REPLY not in caplog.text


def test_main_silences_sql_debug_logs():
    """O main deixa o aiosqlite em WARNING para o telefone não vazar pelos parâmetros SQL."""
    from atendimento_tecidos.main import configure_logging

    configure_logging()
    assert logging.getLogger("aiosqlite").getEffectiveLevel() >= logging.WARNING


def test_production_app_from_env(tmp_path, monkeypatch):
    """Sem grafo, o app lê o ambiente, abre o banco em STORAGE_DIR e expõe o webhook."""
    for key, value in {
        "STORAGE_DIR": str(tmp_path / "data"), "OPENROUTER_API_KEY": "x",
        "WHATSAPP_TOKEN": "t", "WHATSAPP_PHONE_NUMBER_ID": "999",
        "WHATSAPP_APP_SECRET": "segredo", "WHATSAPP_VERIFY_TOKEN": "frase-secreta",
    }.items():
        monkeypatch.setenv(key, value)
    with TestClient(create_app()) as client:
        res = client.get("/webhook", params={
            "hub.mode": "subscribe", "hub.verify_token": "frase-secreta", "hub.challenge": "ok",
        })
        assert res.text == "ok"
        assert client.app.state.handler is not None
    assert (tmp_path / "data" / "app.db").exists()
    assert (tmp_path / "data" / "checkpoints.db").exists()


def test_production_app_without_whatsapp_has_no_webhook(tmp_path, monkeypatch):
    """Sem as variáveis do WhatsApp, não existe rota /webhook."""
    monkeypatch.setenv("STORAGE_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("OPENROUTER_API_KEY", "x")
    for key in ("WHATSAPP_TOKEN", "WHATSAPP_PHONE_NUMBER_ID", "WHATSAPP_APP_SECRET", "WHATSAPP_VERIFY_TOKEN"):
        monkeypatch.setenv(key, "")
    with TestClient(create_app()) as client:
        assert client.get("/webhook").status_code == 404


def test_incomplete_whatsapp_config_fails(monkeypatch):
    """Configuração parcial do WhatsApp impede a inicialização dizendo o que falta."""
    from atendimento_tecidos.config import load_whatsapp_config

    monkeypatch.setenv("WHATSAPP_TOKEN", "t")
    for key in ("WHATSAPP_PHONE_NUMBER_ID", "WHATSAPP_APP_SECRET", "WHATSAPP_VERIFY_TOKEN"):
        monkeypatch.setenv(key, "")
    with pytest.raises(ValueError, match="WHATSAPP_APP_SECRET"):
        load_whatsapp_config()


async def test_handler_loads_profile_and_updates_interest(store):
    """O perfil salvo vai para o grafo e a busca de produto vira interesse no perfil."""
    seen = []

    class RecordingGraph:
        async def ainvoke(self, state, config):
            seen.append(state.get("customerProfile"))
            return {"messages": [AIMessage("Separei linhos.")], "intent": "product_recommendation",
                    "fabricType": "linho", "maxPrice": 50.0, "customerName": "Ana Paula"}

    await store.update_profile(CUSTOMER, name="Ana", notes="Reformando a sala")
    handler, _ = _handler(store, graph=RecordingGraph())
    await handler.handle(_text("quero linho até 50"))
    assert seen[0]["name"] == "Ana" and seen[0]["notes"] == "Reformando a sala"
    profile = await store.get_profile(CUSTOMER)
    assert profile["interests"] == ["linho, até R$ 50"]
    assert profile["name"] == "Ana Paula"


async def test_handler_summarizes_after_reply(store):
    """O resumo roda depois de a resposta ser enviada, com a sessão e o telefone da cliente."""
    events = []

    class SpySummarizer:
        async def maybe_summarize(self, graph, thread_id, phone):
            events.append(("summarize", thread_id, phone, len(whatsapp.texts)))
            return True

    whatsapp = FakeWhatsApp()
    handler, _ = _handler(store, whatsapp=whatsapp)
    handler._summarizer = SpySummarizer()
    await handler.handle(_text("oi"))
    [(name, thread_id, phone, sent)] = events
    assert (name, phone, sent) == ("summarize", CUSTOMER, 1) and thread_id.startswith(f"{CUSTOMER}:")


async def test_profile_failure_does_not_block_reply(store):
    """Erro ao ler ou salvar o perfil não impede a resposta."""
    class BrokenProfileStore:
        def __init__(self, inner):
            self._inner = inner

        def __getattr__(self, name):
            return getattr(self._inner, name)

        async def get_profile(self, phone):
            raise RuntimeError("db")

        async def update_profile(self, phone, **kw):
            raise RuntimeError("db")

    handler, whatsapp = _handler(BrokenProfileStore(store))
    await handler.handle(_text("oi"))
    assert whatsapp.texts == [(CUSTOMER, REPLY)]


async def test_three_quick_messages_never_overlap(store):
    """Três mensagens rápidas do mesmo cliente: a terceira, chegando durante a segunda, espera a vez."""
    events: list[str] = []
    release = {t: asyncio.Event() for t in ("1", "2", "3")}
    started = {t: asyncio.Event() for t in ("1", "2", "3")}

    class ControlledGraph:
        async def ainvoke(self, state, config):
            text = state["messages"][0].content
            events.append(f"start {text}")
            started[text].set()
            await release[text].wait()
            events.append(f"end {text}")
            return {"messages": [AIMessage(f"resposta {text}")]}

    handler, whatsapp = _handler(store, graph=ControlledGraph())
    t1 = asyncio.create_task(handler.handle(_text("1", "w1")))
    await started["1"].wait()
    t2 = asyncio.create_task(handler.handle(_text("2", "w2")))
    await asyncio.sleep(0.05)  # a 2 está na fila da trava
    release["1"].set()
    await started["2"].wait()  # a 1 terminou; a 2 está rodando
    t3 = asyncio.create_task(handler.handle(_text("3", "w3")))
    await asyncio.sleep(0.05)
    assert "start 3" not in events, events  # a 3 não pode começar enquanto a 2 roda
    release["2"].set()
    release["3"].set()
    await asyncio.gather(t1, t2, t3)
    assert events == ["start 1", "end 1", "start 2", "end 2", "start 3", "end 3"]
    assert [t for _, t in whatsapp.texts] == ["resposta 1", "resposta 2", "resposta 3"]
    assert handler._locks == {}


async def test_partial_send_failure_does_not_send_generic(store, caplog):
    """Se a 2ª parte de uma resposta longa falhar, não chega uma mensagem de erro depois da 1ª."""
    from atendimento_tecidos.services.whatsapp_client import WhatsAppError

    class FailsSecond(FakeWhatsApp):
        """Falha só na 2ª parte da resposta; qualquer outra mensagem é entregue."""

        async def send_text(self, to, body):
            if body.startswith("x") and self.texts:
                raise WhatsAppError("WhatsApp API 500: erro")
            await super().send_text(to, body)

    long_reply = ("x" * 3000 + "\n\n") * 2
    handler, whatsapp = _handler(store, llm=_llm(reply=long_reply), whatsapp=FailsSecond())
    with caplog.at_level(logging.ERROR):
        await handler.handle(_text("oi"))
    assert len(whatsapp.texts) == 1
    assert GENERIC_ERROR_MESSAGE not in [t for _, t in whatsapp.texts]
    assert "WhatsApp API 500" in caplog.text
