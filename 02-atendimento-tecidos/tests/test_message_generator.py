import json

from langchain_core.messages import AIMessage, HumanMessage

from atendimento_tecidos.graph.nodes.message_generator import create_message_generator_node
from atendimento_tecidos.prompts.v1.message_generator import MessageSchema
from atendimento_tecidos.services.openrouter_service import StructuredResult
from tests.fakes import FakeLLM


def _ok_llm(text="Mensagem gerada com sucesso para o cliente."):
    return FakeLLM({MessageSchema: StructuredResult(success=True, data=MessageSchema(message=text))})


async def test_message_success_returns_ai_message():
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
    llm = _ok_llm()
    await create_message_generator_node(llm)(
        {"messages": [HumanMessage("oi")], "intent": "human_support", "actionSuccess": False,
         "actionError": "Nome do cliente é obrigatório"}
    )
    user_prompt = llm.calls[0][1]
    assert "Nome do cliente é obrigatório" in user_prompt
    assert "human_support_error" in user_prompt


async def test_unknown_scenario_name():
    llm = _ok_llm()
    await create_message_generator_node(llm)(
        {"messages": [HumanMessage("oi")], "intent": "unknown"}
    )
    assert json.loads(llm.calls[0][1])["scenario"] == "unknown"


async def test_scenario_unknown_when_identify_error_set():
    llm = _ok_llm()
    await create_message_generator_node(llm)(
        {"messages": [HumanMessage("oi")], "error": "falha"}
    )
    user = json.loads(llm.calls[0][1])
    assert user["scenario"] == "unknown"
    assert user["details"]["error"] == "falha"


async def test_system_prompt_mentions_company_and_scenarios():
    llm = _ok_llm()
    await create_message_generator_node(llm)({"messages": [], "intent": "unknown"})
    system = json.loads(llm.calls[0][0])
    assert "Tecidos Aurora" in system["role"]
    assert len(system["scenarios"]) == 9


async def test_message_fallback_on_llm_error():
    llm = FakeLLM({MessageSchema: StructuredResult(success=False, error="x")})
    out = await create_message_generator_node(llm)(
        {"messages": [HumanMessage("oi")], "intent": "unknown"}
    )
    assert out["messages"][-1].content == "Desculpe, errei!"
    assert isinstance(out["messages"][-1], AIMessage)
