import json

from langchain_core.messages import AIMessage, HumanMessage

from atendimento_tecidos.graph.nodes.message_generator import create_message_generator_node
from atendimento_tecidos.prompts.v1.message_generator import (
    MessageSchema,
    get_system_prompt,
)
from atendimento_tecidos.texts import GENERIC_ERROR_MESSAGE
from atendimento_tecidos.services.openrouter_service import StructuredResult
from tests.fakes import FakeLLM


def _ok_llm(text="Mensagem gerada com sucesso para o cliente."):
    return FakeLLM({MessageSchema: StructuredResult(success=True, data=MessageSchema(message=text))})


async def test_message_success_returns_ai_message():
    """Gerador de resposta devolve uma mensagem de IA quando o LLM funciona."""
    llm = _ok_llm()
    out = await create_message_generator_node(llm)(
        {"messages": [HumanMessage("oi")], "intent": "faq", "actionSuccess": True,
         "actionData": {"id": "frete", "answer": "Frete grátis acima de R$ 299."}}
    )
    assert isinstance(out["messages"][-1], AIMessage)
    user = json.loads(llm.calls[0][1])
    assert user["scenario"] == "faq_success"
    assert user["details"]["actionData"]["id"] == "frete"


async def test_message_includes_action_error_in_prompt():
    """O erro da ação é incluído no prompt do gerador de resposta."""
    llm = _ok_llm()
    await create_message_generator_node(llm)(
        {"messages": [HumanMessage("oi")], "intent": "human_support", "actionSuccess": False,
         "actionError": "Nome do cliente é obrigatório"}
    )
    user_prompt = llm.calls[0][1]
    assert "Nome do cliente é obrigatório" in user_prompt
    assert "human_support_error" in user_prompt


async def test_unknown_scenario_name():
    """Nome de cenário desconhecido cai num comportamento seguro."""
    llm = _ok_llm()
    await create_message_generator_node(llm)(
        {"messages": [HumanMessage("oi")], "intent": "unknown"}
    )
    assert json.loads(llm.calls[0][1])["scenario"] == "unknown"


async def test_scenario_system_error_when_identify_error_set():
    """Erro na identificação seleciona o cenário de erro de sistema."""
    llm = _ok_llm()
    await create_message_generator_node(llm)(
        {"messages": [HumanMessage("oi")], "error": "falha tecnica xyz"}
    )
    user = json.loads(llm.calls[0][1])
    assert user["scenario"] == "system_error"
    assert user["details"]["systemError"] is True
    assert "error" not in user["details"]
    assert "falha tecnica xyz" not in llm.calls[0][1]


async def test_system_prompt_mentions_company_and_scenarios():
    """O prompt do sistema cita a empresa e os cenários de resposta."""
    llm = _ok_llm()
    await create_message_generator_node(llm)({"messages": [], "intent": "unknown"})
    system = json.loads(llm.calls[0][0])
    assert "Tecidos Aurora" in system["role"]
    assert len(system["scenarios"]) == 12
    assert "system_error" in system["scenarios"]
    assert "peça só o dado que falta" in json.dumps(system, ensure_ascii=False)


async def test_message_fallback_on_llm_error():
    """Se o LLM falhar, o gerador devolve a mensagem de fallback."""
    llm = FakeLLM({MessageSchema: StructuredResult(success=False, error="x")})
    out = await create_message_generator_node(llm)(
        {"messages": [HumanMessage("oi")], "intent": "unknown"}
    )
    assert out["messages"][-1].content == "Desculpe, errei!"
    assert isinstance(out["messages"][-1], AIMessage)


async def test_message_exception_fallback_is_portuguese():
    """A mensagem de fallback por exceção está em português."""
    class Boom:
        async def generate_structured(self, *_a):
            raise RuntimeError("x")

    out = await create_message_generator_node(Boom())(
        {"messages": [HumanMessage("oi")], "intent": "unknown"}
    )
    assert out["messages"][-1].content == GENERIC_ERROR_MESSAGE


def test_error_scenarios_give_example_and_list_faq_from_content():
    """Cenários de erro trazem um exemplo concreto e a lista de FAQ vem do conteúdo."""
    from atendimento_tecidos.prompts.v1.message_generator import get_user_prompt_template
    from atendimento_tecidos.services.faq_service import faq_items

    system = json.loads(get_system_prompt())
    user = json.loads(get_user_prompt_template({"scenario": "faq_error", "details": {}}))
    for key in ("human_support_error", "product_recommendation_error",
                "social_media_error", "faq_error"):
        assert "exemplo" in system["scenarios"][key], key
        assert "exemplo" in user["examples"][key], key
    assert "Sou a Carla e meu pedido não chegou" in user["examples"]["human_support_error"]
    assert "system_error" in user["examples"]
    for item in faq_items():
        assert item["question"] in system["scenarios"]["faq_error"]
        assert item["question"] in user["examples"]["faq_error"]


def test_store_question_scenario_offers_a_person_when_unanswered():
    """No cenário store_question o bot responde com os dados da loja e, se não souber, oferece uma pessoa."""
    import json

    from atendimento_tecidos.prompts.v1.message_generator import get_system_prompt

    scenarios = json.loads(get_system_prompt())["scenarios"]
    assert "actionData" in scenarios["store_question_success"]
    assert "pessoa" in scenarios["store_question_success"]
