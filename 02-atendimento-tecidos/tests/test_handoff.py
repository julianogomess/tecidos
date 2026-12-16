import datetime as dt
import json
import logging

import pytest
from langgraph.checkpoint.memory import InMemorySaver

from atendimento_tecidos.config import Settings
from atendimento_tecidos.graph.graph import build_conversation_graph
from atendimento_tecidos.prompts.v1.identify_intent import IntentSchema
from atendimento_tecidos.prompts.v1.message_generator import MessageSchema
from atendimento_tecidos.services.catalog_service import CatalogService
from atendimento_tecidos.services.faq_service import FaqService
from atendimento_tecidos.services.openrouter_service import StructuredResult
from atendimento_tecidos.services.social_media_service import SocialMediaService
from atendimento_tecidos.services.support_service import SupportService
from atendimento_tecidos.storage import Store
from atendimento_tecidos.texts import STAFF_HELP, handoff_notice, staff_closed, staff_not_found
from atendimento_tecidos.whatsapp.handler import MessageHandler
from atendimento_tecidos.whatsapp.parsing import IncomingMessage
from atendimento_tecidos.whatsapp.staff import parse_staff_command, same_phone, template_param
from tests.fakes import FakeLLM, FakeWhatsApp

TEAM = [{"nome": "Mariana Souza", "telefone": "5511977776666"}]
CUSTOMER = "5511988887777"
CONFIRMATION = "Ana Paula, abri seu atendimento! Protocolo AUR-000001."


class Clock:
    def __init__(self) -> None:
        self.now = dt.datetime(2026, 12, 14, 12, 0, tzinfo=dt.timezone.utc)

    def __call__(self):
        return self.now


def _llm(subject: str = "pedido com defeito") -> FakeLLM:
    return FakeLLM({
        IntentSchema: StructuredResult(
            success=True, data=IntentSchema(reasoning="r", intent="human_support", customerName="Ana Paula", subject=subject)
        ),
        MessageSchema: StructuredResult(success=True, data=MessageSchema(message=CONFIRMATION)),
    })


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
async def store(tmp_path, clock):
    s = await Store.open(tmp_path / "app.db", now=clock)
    yield s
    await s.close()


def _handler(store, llm=None, whatsapp=None, team=TEAM):
    whatsapp = whatsapp or FakeWhatsApp()
    llm = llm or _llm()
    graph = build_conversation_graph(
        llm, CatalogService(), FaqService(), SocialMediaService(),
        SupportService(store=store, staff=team), checkpointer=InMemorySaver(),
    )
    return MessageHandler(graph, store, whatsapp, team, Settings()), whatsapp, llm


def _msg(text, msg_id, wa_id=CUSTOMER, kind="text"):
    return IncomingMessage(id=msg_id, wa_id=wa_id, profile_name="Ana", kind=kind, text=text)


def _intent_calls(llm):
    return [c for c in llm.calls if c[2] is IntentSchema]


async def test_ticket_notifies_attendant_with_template(store):
    """Chamado aberto avisa o atendente pelo template com protocolo, cliente, assunto e link."""
    handler, whatsapp, _ = _handler(store)
    await handler.handle(_msg("quero um atendente", "w1"))
    assert whatsapp.texts == [(CUSTOMER, CONFIRMATION)]
    assert whatsapp.templates == [(
        "5511977776666", "novo_chamado",
        ["AUR-000001", "Ana Paula", "pedido com defeito", f"https://wa.me/{CUSTOMER}"],
    )]
    assert (await store.get_ticket("AUR-000001"))["notified"] is True


async def test_template_param_single_line_200(store):
    """Assunto com quebras de linha e muito longo vai numa linha só, com até 200 caracteres."""
    subject = "linha 1\nlinha 2\t\tcom     espaços " + "x" * 300
    handler, whatsapp, _ = _handler(store, llm=_llm(subject=subject))
    await handler.handle(_msg("quero um atendente", "w1"))
    sent = whatsapp.templates[0][2][2]
    assert "\n" not in sent and "\t" not in sent and "     " not in sent
    assert len(sent) <= 200 and sent.endswith("…")
    assert sent.startswith("linha 1 linha 2 com espaços")


def test_template_param_rules():
    """template_param limpa espaços e nunca devolve vazio."""
    assert template_param("  a \n\n b  ") == "a b"
    assert template_param("   ") == "-"
    assert template_param("abcdef", limit=4) == "abc…"


async def test_notify_failure_still_confirms_customer(store, caplog):
    """Se o aviso falhar, o cliente recebe a confirmação, o chamado fica sem aviso e o erro vai ao log."""
    handler, whatsapp, _ = _handler(store, whatsapp=FakeWhatsApp(fail_template=True))
    with caplog.at_level(logging.ERROR):
        await handler.handle(_msg("quero um atendente", "w1"))
    assert whatsapp.texts == [(CUSTOMER, CONFIRMATION)]
    assert (await store.get_ticket("AUR-000001"))["notified"] is False
    assert "AUR-000001" in caplog.text and "template not found" in caplog.text
    assert await store.active_handoff(CUSTOMER) is not None


async def test_attendant_without_phone_is_not_notified(store):
    """Equipe sem telefone (demo) não recebe template, e nada quebra."""
    team = [{"nome": "Mariana Souza", "telefone": None}]
    handler, whatsapp, _ = _handler(store, team=team)
    await handler.handle(_msg("quero um atendente", "w1"))
    assert whatsapp.templates == []
    assert whatsapp.texts == [(CUSTOMER, CONFIRMATION)]


async def test_handoff_blocks_graph_and_sends_notice_once_per_30min(store, clock):
    """Com chamado aberto, o bot não chama o modelo e manda o aviso no máximo a cada 30 minutos."""
    handler, whatsapp, llm = _handler(store)
    await handler.handle(_msg("quero um atendente", "w1"))
    await handler.handle(_msg("oi? alguém?", "w2"))
    clock.now += dt.timedelta(minutes=10)
    await handler.handle(_msg("e aí?", "w3"))
    clock.now += dt.timedelta(minutes=25)
    await handler.handle(_msg("olá", "w4"))
    notice = handoff_notice("AUR-000001", "Mariana Souza")
    assert [t for _, t in whatsapp.texts] == [CONFIRMATION, notice, notice]
    assert len(_intent_calls(llm)) == 1


async def test_handoff_expires_after_hours(store, clock):
    """Depois de HANDOFF_HOURS, o bot volta a atender normalmente."""
    handler, whatsapp, llm = _handler(store)
    await handler.handle(_msg("quero um atendente", "w1"))
    clock.now += dt.timedelta(hours=24, minutes=1)
    await handler.handle(_msg("quero outro atendimento", "w2"))
    assert len(_intent_calls(llm)) == 2


async def test_staff_fim_closes_handoff(store):
    """O atendente manda '#fim AUR-000001' e o bot volta a atender o cliente."""
    handler, whatsapp, llm = _handler(store)
    await handler.handle(_msg("quero um atendente", "w1"))
    await handler.handle(_msg("#fim aur-000001", "w2", wa_id="5511977776666"))
    assert whatsapp.texts[-1] == ("5511977776666", staff_closed("AUR-000001"))
    assert await store.active_handoff(CUSTOMER) is None
    await handler.handle(_msg("voltei", "w3"))
    assert len(_intent_calls(llm)) == 2


async def test_staff_fim_unknown_protocol(store):
    """Protocolo inexistente ou já encerrado recebe aviso de não encontrado."""
    handler, whatsapp, _ = _handler(store)
    await handler.handle(_msg("#fim AUR-000999", "w1", wa_id="5511977776666"))
    assert whatsapp.texts == [("5511977776666", staff_not_found("AUR-000999"))]


async def test_staff_without_ninth_digit_recognized(store):
    """O wa_id da equipe sem o 9º dígito ainda é reconhecido como equipe."""
    handler, whatsapp, llm = _handler(store)
    await handler.handle(_msg("bom dia", "w1", wa_id="551177776666"))
    assert whatsapp.texts == [("551177776666", STAFF_HELP)]
    assert llm.calls == []


async def test_staff_never_enters_graph(store):
    """Mensagens da equipe (texto ou áudio) nunca chamam o modelo."""
    handler, whatsapp, llm = _handler(store)
    await handler.handle(_msg("quero linho", "w1", wa_id="5511977776666"))
    await handler.handle(_msg(None, "w2", wa_id="5511977776666", kind="other"))
    assert llm.calls == []
    assert [t for _, t in whatsapp.texts] == [STAFF_HELP, STAFF_HELP]


def test_same_phone():
    """Telefones iguais, ou iguais após inserir o 9 depois do DDD, são o mesmo número."""
    assert same_phone("5511977776666", "5511977776666")
    assert same_phone("551177776666", "5511977776666")
    assert same_phone("5511977776666", "551177776666")
    assert not same_phone("5511977776666", "5511977776667")
    assert not same_phone("5521977776666", "551177776666")


@pytest.mark.parametrize("text, expected", [
    ("#fim AUR-000123", ("fim", "AUR-000123")),
    ("  #FIM   aur-000123 ", ("fim", "AUR-000123")),
    ("#fim", ("ajuda", None)),
    ("fim AUR-000123", ("ajuda", None)),
    ("oi", ("ajuda", None)),
    (None, ("ajuda", None)),
])
def test_parse_staff_command(text, expected):
    """Só '#fim' seguido de um protocolo é comando; o resto pede ajuda."""
    assert parse_staff_command(text) == expected


async def test_llm_never_sees_phones(store):
    """Os telefones do cliente e do atendente não vão para o prompt do modelo."""
    handler, _, llm = _handler(store)
    await handler.handle(_msg("quero um atendente", "w1"))
    prompts = " ".join(c[1] for c in llm.calls)
    assert CUSTOMER not in prompts
    assert "5511977776666" not in prompts
    details = json.loads([c for c in llm.calls if c[2] is MessageSchema][0][1])["details"]
    assert "attendantPhone" not in details["actionData"]


def test_ticket_confirmation_has_no_links():
    """A confirmação do chamado diz que o atendente vai chamar no WhatsApp e não manda links."""
    from atendimento_tecidos.prompts.v1.message_generator import get_system_prompt, get_user_prompt_template

    scenario = json.loads(get_system_prompt())["scenarios"]["human_support_success"]
    example = json.loads(get_user_prompt_template({"scenario": "x", "details": {}}))["examples"]["human_support_success"]
    assert "link" not in scenario.lower() or "não envie links" in scenario.lower()
    assert "vai te chamar no WhatsApp" in scenario
    assert "wa.me" not in example and "https://" not in example


async def test_llm_does_not_get_store_whatsapp_link_for_ticket(store):
    """O link de WhatsApp da loja não vai no actionData do chamado para o modelo."""
    handler, _, llm = _handler(store)
    await handler.handle(_msg("quero um atendente", "w1"))
    details = json.loads([c for c in llm.calls if c[2] is MessageSchema][0][1])["details"]
    assert "whatsapp" not in details["actionData"]
    assert details["actionData"]["protocol"] == "AUR-000001"


async def test_error_after_reply_does_not_send_generic(store, caplog):
    """Erro no banco depois da confirmação não manda 'Desculpe, ocorreu um erro' por cima dela."""
    class FailingHandoffStore:
        def __init__(self, inner):
            self._inner = inner

        def __getattr__(self, name):
            return getattr(self._inner, name)

        async def start_handoff(self, *a, **k):
            raise RuntimeError("disk I/O error")

    handler, whatsapp, _ = _handler(FailingHandoffStore(store))
    with caplog.at_level(logging.ERROR):
        await handler.handle(_msg("quero um atendente", "w1"))
    assert whatsapp.texts == [(CUSTOMER, CONFIRMATION)]
    assert "disk I/O error" in caplog.text
