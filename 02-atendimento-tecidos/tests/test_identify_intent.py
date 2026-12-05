import json

from langchain_core.messages import HumanMessage

from atendimento_tecidos.company import COMPANY_NAME
from atendimento_tecidos.graph.nodes.identify_intent import create_identify_intent_node
from atendimento_tecidos.prompts.v1.identify_intent import IntentSchema, get_system_prompt
from atendimento_tecidos.services.catalog_service import PRODUCTS
from atendimento_tecidos.services.faq_service import FAQ_TOPICS
from atendimento_tecidos.services.openrouter_service import StructuredResult
from atendimento_tecidos.services.social_media_service import SOCIAL_MEDIA
from tests.fakes import FakeLLM


async def test_identify_maps_product_filters():
    data = IntentSchema(
        intent="product_recommendation", fabricType="linho", usage="cortinas",
        maxPrice=60.0, marketplace="shopee",
    )
    llm = FakeLLM({IntentSchema: StructuredResult(success=True, data=data)})
    out = await create_identify_intent_node(llm)(
        {"messages": [HumanMessage("quero linho para cortinas até 60 reais na shopee")]}
    )
    assert out == {
        "intent": "product_recommendation", "fabricType": "linho", "usage": "cortinas",
        "maxPrice": 60.0, "marketplace": "shopee",
    }
    assert "linho para cortinas" in llm.calls[0][1]


async def test_identify_llm_failure_sets_unknown():
    llm = FakeLLM({IntentSchema: StructuredResult(success=False, error="boom")})
    out = await create_identify_intent_node(llm)({"messages": [HumanMessage("oi")]})
    assert out == {"intent": "unknown", "error": "boom"}


def test_system_prompt_lists_catalog_and_topics():
    prompt = json.loads(get_system_prompt())
    raw = json.dumps(prompt, ensure_ascii=False)
    assert COMPANY_NAME in raw
    for topic in FAQ_TOPICS:
        assert topic in raw
    for item in SOCIAL_MEDIA:
        assert item["network"] in prompt["social_networks"]
    for fabric in {p["fabricType"] for p in PRODUCTS}:
        assert fabric in prompt["catalog"]["fabricTypes"]
    assert len(prompt["examples"]) >= 6
    assert set(prompt["rules"]) == {
        "human_support", "faq", "social_media", "product_recommendation", "unknown"
    }
