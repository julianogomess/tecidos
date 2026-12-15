import json

from langchain_core.messages import HumanMessage

from atendimento_tecidos.company import COMPANY_NAME
from atendimento_tecidos.graph.nodes.identify_intent import create_identify_intent_node
from atendimento_tecidos.prompts.v1.identify_intent import IntentSchema, get_system_prompt
from atendimento_tecidos.services.catalog_service import PRODUCTS, CatalogService
from atendimento_tecidos.services.faq_service import FAQ_TOPICS
from atendimento_tecidos.services.openrouter_service import StructuredResult
from atendimento_tecidos.services.social_media_service import SOCIAL_MEDIA
from tests.fakes import FakeLLM


async def test_identify_maps_product_filters():
    """Identificação de intenção repassa os filtros de produto ao estado."""
    data = IntentSchema(
        intent="product_recommendation", fabricType="linho", usage="cortinas",
        maxPrice=60.0, marketplace="shopee",
    )
    llm = FakeLLM({IntentSchema: StructuredResult(success=True, data=data)})
    out = await create_identify_intent_node(llm)(
        {"messages": [HumanMessage("quero linho para cortinas até 60 reais na shopee")]}
    )
    assert {k: v for k, v in out.items() if v is not None} == {
        "intent": "product_recommendation", "fabricType": "linho", "usage": "cortinas",
        "maxPrice": 60.0, "marketplace": "shopee",
    }
    assert out["color"] is None and out["actionData"] is None  # turno anterior zerado
    assert "linho para cortinas" in llm.calls[0][1]


async def test_identify_llm_failure_sets_unknown():
    """Falha do LLM na identificação resulta em intenção 'unknown'."""
    llm = FakeLLM({IntentSchema: StructuredResult(success=False, error="boom user_id=1")})
    out = await create_identify_intent_node(llm)({"messages": [HumanMessage("oi")]})
    assert {k: v for k, v in out.items() if v is not None} == {"intent": "unknown", "error": "Serviço de IA indisponível no momento"}


async def test_identify_exception_is_sanitized():
    """Exceção na identificação é sanitizada, sem expor detalhes internos."""
    class Boom:
        async def generate_structured(self, *_a):
            raise RuntimeError("secret provider detail")

    out = await create_identify_intent_node(Boom())({"messages": [HumanMessage("oi")]})
    assert {k: v for k, v in out.items() if v is not None} == {"intent": "unknown", "error": "Serviço de IA indisponível no momento"}


def test_system_prompt_lists_catalog_and_topics():
    """O prompt de identificação lista os tecidos do catálogo e os tópicos de FAQ."""
    prompt = json.loads(get_system_prompt())
    raw = json.dumps(prompt, ensure_ascii=False)
    assert COMPANY_NAME in raw
    for topic in FAQ_TOPICS:
        assert topic in raw
    for item in SOCIAL_MEDIA:
        assert item["network"] in prompt["social_networks"]
    for fabric in {p["fabricType"] for p in PRODUCTS}:
        assert fabric in prompt["catalog"]["fabricTypes"]
    assert sorted(prompt["catalog"]["categories"]) == sorted({p["category"] for p in PRODUCTS})
    assert len(prompt["examples"]) >= 6
    assert set(prompt["rules"]) == {
        "human_support", "faq", "social_media", "product_recommendation", "unknown"
    }


def test_metro_rule_and_contrasting_examples():
    """O prompt traz a regra do metro e exemplos contrastantes."""
    prompt = json.loads(get_system_prompt())
    raw = json.dumps(prompt, ensure_ascii=False)
    assert "venda_por_metro" in raw
    assert "metro" not in prompt["rules"]["faq"]["keywords"]
    assert "metro" not in prompt["rules"]["product_recommendation"]["keywords"]
    inputs = {e["input"]: e["output"] for e in prompt["examples"]}
    assert inputs["Vocês vendem por metro? Qual a quantidade mínima?"] == {
        "intent": "faq", "faqTopic": "venda_por_metro"
    }
    assert inputs["Quanto custa o metro do linho?"] == {
        "intent": "product_recommendation", "fabricType": "linho"
    }


def test_intent_schema_enums_are_literal():
    """Os campos enumerados do schema de intenção são Literal válidos."""
    import pytest
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        IntentSchema(intent="faq", faqTopic="inexistente")
    with pytest.raises(ValidationError):
        IntentSchema(intent="product_recommendation", marketplace="amazon")
    assert IntentSchema(intent="social_media", socialNetwork="facebook").socialNetwork == "facebook"
    props = IntentSchema.model_json_schema()["properties"]
    assert "enum" in json.dumps(props["faqTopic"])
    assert "enum" in json.dumps(props["marketplace"])


def test_prompt_examples_are_valid_and_resolvable():
    """Os exemplos do prompt são válidos e resolvem contra os dados reais."""
    prompt = json.loads(get_system_prompt())
    catalog = CatalogService()
    for example in prompt["examples"]:
        data = IntentSchema.model_validate(example["output"])
        if data.intent == "product_recommendation":
            found = catalog.search(
                fabric_type=data.fabricType, color=data.color, usage=data.usage,
                max_price=data.maxPrice, marketplace=data.marketplace,
            )
            assert len(found) >= 1, example
        if data.intent == "faq":
            assert data.faqTopic in FAQ_TOPICS, example


async def test_identify_sends_previous_turn_and_shown_products():
    """O prompt recebe o que foi extraído no turno anterior e os produtos mostrados."""
    llm = FakeLLM({IntentSchema: StructuredResult(success=True, data=IntentSchema(intent="unknown"))})
    shown = [{"id": 2, "name": "Linho Misto Natural"}]
    await create_identify_intent_node(llm)({
        "messages": [HumanMessage("quero linho"), HumanMessage("e até 50?")],
        "intent": "product_recommendation", "fabricType": "linho", "color": None,
        "actionData": [{"id": 2}], "lastShownProducts": shown,
    })
    user = json.loads(llm.calls[0][1])
    assert user["previousTurn"] == {"intent": "product_recommendation", "fabricType": "linho"}
    assert user["lastShownProducts"] == shown


async def test_identify_first_turn_has_no_previous_turn():
    """Na primeira mensagem não há previousTurn nem produtos mostrados."""
    llm = FakeLLM({IntentSchema: StructuredResult(success=True, data=IntentSchema(intent="unknown"))})
    await create_identify_intent_node(llm)({"messages": [HumanMessage("oi")]})
    user = json.loads(llm.calls[0][1])
    assert user["previousTurn"] is None and user["lastShownProducts"] == []


def test_conversation_examples_are_valid_and_resolvable():
    """Os exemplos com contexto cobrem continuação, troca, remoção, mudança de assunto e referência."""
    prompt = json.loads(get_system_prompt())
    examples = prompt["conversation_examples"]
    assert len(examples) == 5
    catalog = CatalogService()
    for example in examples:
        IntentSchema.model_validate(example["previousTurn"])
        data = IntentSchema.model_validate(example["output"])
        if data.productId is not None:
            assert data.productId in {p["id"] for p in example["lastShownProducts"]}
            catalog.get(data.productId)
        elif data.intent == "product_recommendation":
            assert catalog.search(
                fabric_type=data.fabricType, color=data.color, usage=data.usage,
                max_price=data.maxPrice, marketplace=data.marketplace,
            ), example
        if data.intent == "faq":
            assert data.faqTopic in FAQ_TOPICS
    removal = next(e for e in examples if "Remoção" in e["situation"])
    assert "maxPrice" in removal["previousTurn"] and "maxPrice" not in removal["output"]
