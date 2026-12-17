import json

from langchain_core.messages import HumanMessage

from atendimento_tecidos.company import company_name
from atendimento_tecidos.graph.nodes.identify_intent import create_identify_intent_node
from atendimento_tecidos.prompts.v1.identify_intent import INTENTS, IntentSchema, get_system_prompt
from atendimento_tecidos.services.catalog_service import CatalogService, products
from atendimento_tecidos.services.faq_service import faq_topics
from atendimento_tecidos.services.openrouter_service import StructuredResult
from atendimento_tecidos.services.social_media_service import social_links
from tests.fakes import FakeLLM


async def test_identify_maps_product_filters():
    """Identificação de intenção repassa os filtros de produto ao estado."""
    data = IntentSchema(
        reasoning="busca de linho com filtros",
        intent="product_recommendation", fabricType="linho", usage="cortinas",
        maxPrice=60.0, channel="shopee", unit="metro",
    )
    llm = FakeLLM({IntentSchema: StructuredResult(success=True, data=data)})
    out = await create_identify_intent_node(llm)(
        {"messages": [HumanMessage("quero linho para cortinas até 60 reais na shopee")]}
    )
    assert {k: v for k, v in out.items() if v is not None} == {
        "intent": "product_recommendation", "fabricType": "linho", "usage": "cortinas",
        "maxPrice": 60.0, "channel": "shopee", "unit": "metro",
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
    assert company_name() in raw
    for topic in faq_topics():
        assert topic in raw
    for item in social_links():
        assert item["network"] in prompt["social_networks"]
    for fabric in {p["fabricType"] for p in products()}:
        assert fabric in prompt["catalog"]["fabricTypes"]
    assert sorted(prompt["catalog"]["categories"]) == sorted({p["category"] for p in products()})
    assert len(prompt["examples"]) >= 6
    assert set(prompt["intents"]) == set(INTENTS)


def _without_reasoning(output: dict) -> dict:
    return {k: v for k, v in output.items() if k != "reasoning"}


def test_metro_rule_and_contrasting_examples():
    """O prompt traz a regra do metro e exemplos contrastantes."""
    prompt = json.loads(get_system_prompt())
    raw = json.dumps(prompt, ensure_ascii=False)
    assert "venda_por_metro" in raw
    inputs = {e["input"]: _without_reasoning(e["output"]) for e in prompt["examples"]}
    assert inputs["Vocês vendem por metro? Qual a quantidade mínima?"] == {
        "intent": "faq", "faqTopic": "venda_por_metro"
    }
    assert inputs["Quanto custa o metro do linho?"] == {
        "intent": "product_recommendation", "fabricType": "linho"
    }


def test_prompt_decides_by_criteria_not_keywords():
    """O prompt descreve quando escalar (o que o bot não consegue fazer), sem listas de palavras-chave."""
    prompt = json.loads(get_system_prompt())
    assert "keywords" not in json.dumps(prompt["intents"])
    assert prompt["bot_capabilities"]["can"] and prompt["bot_capabilities"]["cannot"]
    assert prompt["decision_process"]
    for intent in INTENTS:
        assert prompt["intents"][intent]["when"]


def test_examples_cover_every_intent_and_contrast_human_with_faq():
    """Os exemplos cobrem todas as intenções e contrastam caso concreto (humano) com regra geral (FAQ)."""
    prompt = json.loads(get_system_prompt())
    outputs = [e["output"] for e in prompt["examples"]]
    assert {o["intent"] for o in outputs} == set(INTENTS)
    assert all(o["reasoning"] for o in outputs)
    humans = [o for o in outputs if o["intent"] == "human_support"]
    assert all(o.get("subject") for o in humans)
    assert any(o.get("faqTopic") == "trocas_devolucoes" for o in outputs)


async def test_reasoning_is_logged_but_not_stored():
    """O raciocínio do modelo não vai para o estado do grafo."""
    data = IntentSchema(reasoning="dúvida sobre horário", intent="store_question", subject="horário de sábado")
    llm = FakeLLM({IntentSchema: StructuredResult(success=True, data=data)})
    out = await create_identify_intent_node(llm)({"messages": [HumanMessage("vcs abrem sabado?")]})
    assert "reasoning" not in out
    assert out["intent"] == "store_question" and out["subject"] == "horário de sábado"


def test_schema_puts_reasoning_first_and_requires_it():
    """reasoning é o primeiro campo e é obrigatório: o modelo pensa antes de rotular."""
    import pytest
    from pydantic import ValidationError

    schema = IntentSchema.model_json_schema()
    assert list(schema["properties"])[0] == "reasoning"
    assert "reasoning" in schema["required"]
    with pytest.raises(ValidationError):
        IntentSchema(intent="unknown")


def test_intent_schema_enums_are_literal():
    """Os campos enumerados do schema de intenção são Literal válidos."""
    import pytest
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        IntentSchema(reasoning="r", intent="faq", faqTopic="inexistente")
    with pytest.raises(ValidationError):
        IntentSchema(reasoning="r", intent="product_recommendation", channel="amazon")
    with pytest.raises(ValidationError):
        IntentSchema(reasoning="r", intent="product_recommendation", unit="caixa")
    assert IntentSchema(reasoning="r", intent="social_media", socialNetwork="facebook").socialNetwork == "facebook"
    props = IntentSchema.model_json_schema()["properties"]
    assert "enum" in json.dumps(props["faqTopic"])
    assert "enum" in json.dumps(props["channel"])
    assert "enum" in json.dumps(props["unit"])


def test_prompt_examples_are_valid_and_resolvable():
    """Os exemplos do prompt são válidos e resolvem contra os dados reais."""
    prompt = json.loads(get_system_prompt())
    catalog = CatalogService()
    for example in prompt["examples"]:
        data = IntentSchema.model_validate(example["output"])
        if data.intent == "product_recommendation":
            found = catalog.search(
                fabric_type=data.fabricType, color=data.color, usage=data.usage,
                max_price=data.maxPrice, channel=data.channel, unit=data.unit,
            )
            assert len(found) >= 1, example
        if data.intent == "faq":
            assert data.faqTopic in faq_topics(), example


async def test_identify_sends_previous_turn_and_shown_products():
    """O prompt recebe o que foi extraído no turno anterior e os produtos mostrados."""
    llm = FakeLLM({IntentSchema: StructuredResult(success=True, data=IntentSchema(reasoning="r", intent="unknown"))})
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
    llm = FakeLLM({IntentSchema: StructuredResult(success=True, data=IntentSchema(reasoning="r", intent="unknown"))})
    await create_identify_intent_node(llm)({"messages": [HumanMessage("oi")]})
    user = json.loads(llm.calls[0][1])
    assert user["previousTurn"] is None and user["lastShownProducts"] == []


def test_conversation_examples_are_valid_and_resolvable():
    """Os exemplos com contexto cobrem continuação, troca, remoção, mudança de assunto, escalonamento e referência."""
    prompt = json.loads(get_system_prompt())
    examples = prompt["conversation_examples"]
    assert len(examples) == 7
    catalog = CatalogService()
    for example in examples:
        IntentSchema.model_validate({"reasoning": "r", **example["previousTurn"]})
        data = IntentSchema.model_validate(example["output"])
        if data.productId is not None:
            assert data.productId in {p["id"] for p in example["lastShownProducts"]}
            catalog.get(data.productId)
        elif data.intent == "product_recommendation":
            assert catalog.search(
                fabric_type=data.fabricType, color=data.color, usage=data.usage,
                max_price=data.maxPrice, channel=data.channel, unit=data.unit,
            ), example
        if data.intent == "faq":
            assert data.faqTopic in faq_topics()
    removal = next(e for e in examples if "Remoção" in e["situation"])
    assert "maxPrice" in removal["previousTurn"] and "maxPrice" not in removal["output"]


def test_product_id_text_is_coerced():
    """productId escrito como texto pelo modelo vira número; texto sem número vira None."""
    assert IntentSchema(reasoning="r", intent="product_recommendation", productId="2").productId == 2
    assert IntentSchema(reasoning="r", intent="product_recommendation", productId="null").productId is None
    assert IntentSchema(reasoning="r", intent="product_recommendation", productId=3).productId == 3


def test_intent_schema_follows_published_content():
    """Depois de publicar uma categoria e um tópico de FAQ novos, o schema aceita os valores novos."""
    from atendimento_tecidos.content import content_from_dict, content_to_dict, get_content, reset_content, set_content
    from atendimento_tecidos.prompts.v1.identify_intent import intent_schema

    snapshot = content_to_dict(get_content())
    snapshot["loja"]["nome"] = "Loja Nova"
    snapshot["faq"].append({"id": "estacionamento", "question": "Tem estacionamento?", "answer": "Sim."})
    snapshot["catalogo"][0]["category"] = "Categoria Nova"
    content, errors = content_from_dict(snapshot)
    assert errors == []
    set_content(content, 7)
    try:
        schema = intent_schema()
        data = schema(reasoning="r", intent="faq", faqTopic="estacionamento", category="Categoria Nova")
        assert data.faqTopic == "estacionamento"
        assert "Loja Nova" in get_system_prompt()
    finally:
        reset_content()
    import pytest
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        intent_schema()(reasoning="r", intent="faq", faqTopic="estacionamento")
