import datetime as dt

import pytest

from atendimento_tecidos.storage import Store
from atendimento_tecidos.utils.profile import interest_from_turn

PHONE = "5511988887777"


class Clock:
    def __init__(self) -> None:
        self.now = dt.datetime(2026, 12, 14, 12, 0, tzinfo=dt.timezone.utc)

    def __call__(self):
        return self.now


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
async def store(tmp_path, clock):
    s = await Store.open(tmp_path / "app.db", now=clock)
    yield s
    await s.close()


async def test_profile_absent_returns_none(store):
    """Telefone sem perfil devolve None."""
    assert await store.get_profile(PHONE) is None


async def test_profile_merge_and_limits(store):
    """Campos None não apagam; interesses entram no topo, sem repetir, até 5."""
    await store.update_profile(PHONE, name="Ana Paula", interest="linho")
    await store.update_profile(PHONE, notes="Reformando a sala")
    for item in ["viscose", "LINHO", "cetim", "malha", "jeans", "crepe"]:
        await store.update_profile(PHONE, interest=item)
    profile = await store.get_profile(PHONE)
    assert profile["name"] == "Ana Paula"
    assert profile["notes"] == "Reformando a sala"
    assert profile["interests"] == ["crepe", "jeans", "malha", "cetim", "LINHO"]
    assert profile["recentTickets"] == []


async def test_profile_blank_values_ignored(store):
    """Textos em branco não sobrescrevem o perfil."""
    await store.update_profile(PHONE, name="Ana")
    await store.update_profile(PHONE, name="  ", interest="", notes=" ")
    profile = await store.get_profile(PHONE)
    assert profile["name"] == "Ana" and profile["interests"] == [] and profile["notes"] is None


async def test_profile_recent_tickets(store):
    """O perfil traz os 3 últimos protocolos do cliente, mais recentes primeiro."""
    await store.update_profile(PHONE, name="Ana")
    for _ in range(4):
        await store.next_ticket("Ana", "x", PHONE, ["Mariana"])
    await store.next_ticket("Bia", "x", "5511900000000", ["Mariana"])
    profile = await store.get_profile(PHONE)
    assert profile["recentTickets"] == ["AUR-000004", "AUR-000003", "AUR-000002"]


async def test_profile_purged_after_90_days(store, clock):
    """Perfis sem atualização há mais de 90 dias são apagados."""
    await store.update_profile(PHONE, name="Ana")
    clock.now += dt.timedelta(days=91)
    await store.update_profile("5511900000000", name="Bia")
    await store.purge_older_than(days=90)
    assert await store.get_profile(PHONE) is None
    assert (await store.get_profile("5511900000000"))["name"] == "Bia"


@pytest.mark.parametrize("state, expected", [
    ({"intent": "product_recommendation", "fabricType": "linho", "maxPrice": 50.0, "usage": "cortinas"},
     "linho, até R$ 50, para cortinas"),
    ({"intent": "product_recommendation", "color": "Azul", "channel": "shopee", "maxPrice": 39.9},
     "cor Azul, até R$ 39,90, na Shopee"),
    ({"intent": "product_recommendation", "fabricType": "crepe", "channel": "loja", "unit": "quilo", "maxPrice": 80},
     "crepe, até R$ 80 o quilo, na loja"),
    ({"intent": "product_recommendation", "category": "Peças prontas"}, "Peças prontas"),
    ({"intent": "product_recommendation"}, None),
    ({"intent": "faq", "fabricType": "linho"}, None),
    ({}, None),
])
def test_interest_from_turn(state, expected):
    """O interesse vem dos filtros de uma busca de produto, em português."""
    assert interest_from_turn(state) == expected


PROFILE = {"name": "Ana Salva", "interests": ["linho, para cortinas"], "notes": "Reformando a sala", "recentTickets": ["AUR-000007"]}
SUMMARY = {"customerName": "Ana", "interests": "linho até R$ 50", "openIssues": None, "keyContext": "Quer cortinas para a sala."}


async def test_prompts_get_summary_and_profile():
    """Os dois prompts recebem o perfil salvo e o resumo da conversa."""
    import json

    from langchain_core.messages import HumanMessage

    from atendimento_tecidos.graph.graph import build_conversation_graph
    from atendimento_tecidos.prompts.v1.identify_intent import IntentSchema
    from atendimento_tecidos.prompts.v1.message_generator import MessageSchema
    from atendimento_tecidos.services.catalog_service import CatalogService
    from atendimento_tecidos.services.faq_service import FaqService
    from atendimento_tecidos.services.openrouter_service import StructuredResult
    from atendimento_tecidos.services.social_media_service import SocialMediaService
    from atendimento_tecidos.services.support_service import SupportService
    from tests.fakes import FakeLLM

    llm = FakeLLM({
        IntentSchema: StructuredResult(success=True, data=IntentSchema(reasoning="r", intent="unknown")),
        MessageSchema: StructuredResult(success=True, data=MessageSchema(message="Olá de novo, Ana!")),
    })
    graph = build_conversation_graph(llm, CatalogService(), FaqService(), SocialMediaService(), SupportService())
    await graph.ainvoke({
        "messages": [HumanMessage("oi")], "customerProfile": PROFILE, "conversationSummary": SUMMARY,
        "customerPhone": PHONE,
    })
    for _, user_prompt, _ in llm.calls:
        data = json.loads(user_prompt)
        assert data["customerProfile"] == PROFILE
        assert data["conversationSummary"] == SUMMARY
        assert PHONE not in user_prompt
    system = json.loads([c for c in llm.calls if c[2] is MessageSchema][0][0])
    assert "customerProfile" in system["guidelines"]["memory"]


async def test_prompts_without_profile_send_none():
    """Sem perfil nem resumo, os prompts recebem null nesses campos."""
    import json

    from atendimento_tecidos.prompts.v1 import identify_intent, message_generator

    assert json.loads(identify_intent.get_user_prompt_template("oi", []))["customerProfile"] is None
    data = json.loads(message_generator.get_user_prompt_template({"scenario": "unknown", "details": {}}))
    assert data["conversationSummary"] is None


async def test_profile_name_used_for_ticket():
    """Sem nome na mensagem, o chamado usa o nome do perfil salvo antes do nome do WhatsApp."""
    from atendimento_tecidos.graph.nodes.human_support import create_human_support_node
    from atendimento_tecidos.services.support_service import SupportService

    node = create_human_support_node(SupportService())
    out = await node({"subject": "troca", "profileName": "Ana WA", "customerProfile": PROFILE})
    assert out["actionData"]["customerName"] == "Ana Salva"
    out = await node({"subject": "troca", "profileName": "Ana WA", "customerProfile": {"name": None}})
    assert out["actionData"]["customerName"] == "Ana WA"


def test_greeting_scenario_uses_profile():
    """Na saudação, se houver perfil, o atendimento lembra o interesse da cliente."""
    import json

    from atendimento_tecidos.prompts.v1.message_generator import get_system_prompt

    unknown = json.loads(get_system_prompt())["scenarios"]["unknown"]
    assert "customerProfile" in unknown
