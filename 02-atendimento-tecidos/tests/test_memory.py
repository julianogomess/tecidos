import json

from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage, HumanMessage
from langgraph.checkpoint.memory import InMemorySaver

from atendimento_tecidos.graph.graph import build_conversation_graph
from atendimento_tecidos.graph.nodes.identify_intent import TURN_FIELDS
from atendimento_tecidos.prompts.v1 import identify_intent as intent_prompt
from atendimento_tecidos.prompts.v1 import message_generator as message_prompt
from atendimento_tecidos.prompts.v1.identify_intent import IntentSchema
from atendimento_tecidos.prompts.v1.message_generator import MessageSchema
from atendimento_tecidos.server import create_app
from atendimento_tecidos.services.catalog_service import CatalogService
from atendimento_tecidos.services.faq_service import FaqService
from atendimento_tecidos.services.openrouter_service import StructuredResult
from atendimento_tecidos.services.social_media_service import SocialMediaService
from atendimento_tecidos.services.support_service import SupportService
from atendimento_tecidos.utils.history import recent_history
from tests.fakes import FakeLLM


class ScriptedLLM(FakeLLM):
    """FakeLLM que devolve, em ordem, uma intenção diferente a cada turno."""

    def __init__(self, intents: list[IntentSchema]) -> None:
        super().__init__({
            MessageSchema: StructuredResult(success=True, data=MessageSchema(message="Resposta do atendimento.")),
        })
        self._intents = list(intents)

    async def generate_structured(self, system_prompt, user_prompt, schema):
        if schema is IntentSchema:
            self.calls.append((system_prompt, user_prompt, schema))
            return StructuredResult(success=True, data=self._intents.pop(0))
        return await super().generate_structured(system_prompt, user_prompt, schema)


def _graph(llm, checkpointer=None):
    return build_conversation_graph(
        llm, CatalogService(), FaqService(), SocialMediaService(), SupportService(),
        checkpointer=checkpointer,
    )


def _intent_prompts(llm) -> list[dict]:
    return [json.loads(c[1]) for c in llm.calls if c[2] is IntentSchema]


async def test_second_turn_sees_first_in_prompt():
    """Na segunda mensagem, o prompt de intenção traz a primeira pergunta e a resposta."""
    llm = ScriptedLLM([
        IntentSchema(reasoning="r", intent="product_recommendation", fabricType="linho"),
        IntentSchema(reasoning="r", intent="product_recommendation", fabricType="linho", maxPrice=50),
    ])
    graph = _graph(llm, InMemorySaver())
    config = {"configurable": {"thread_id": "5511988887777:1"}}
    await graph.ainvoke({"messages": [HumanMessage("quero linho")]}, config)
    await graph.ainvoke({"messages": [HumanMessage("até 50 reais")]}, config)
    second = _intent_prompts(llm)[1]
    assert second["question"] == "até 50 reais"
    assert second["history"] == [
        {"role": "cliente", "text": "quero linho"},
        {"role": "atendente", "text": "Resposta do atendimento."},
    ]
    message_user = json.loads([c for c in llm.calls if c[2] is MessageSchema][1][1])
    assert message_user["question"] == "até 50 reais"
    assert message_user["history"][0] == {"role": "cliente", "text": "quero linho"}


async def test_turn_fields_reset():
    """Filtros e resultado do turno anterior não vazam para o turno seguinte."""
    llm = ScriptedLLM([
        IntentSchema(reasoning="r", intent="product_recommendation", color="Azul"),
        IntentSchema(reasoning="r", intent="faq", faqTopic="frete"),
    ])
    graph = _graph(llm, InMemorySaver())
    config = {"configurable": {"thread_id": "t"}}
    await graph.ainvoke({"messages": [HumanMessage("tecido azul")]}, config)
    out = await graph.ainvoke({"messages": [HumanMessage("e o frete?")]}, config)
    assert out["intent"] == "faq"
    assert out.get("color") is None
    assert out["actionData"]["id"] == "frete"
    assert set(TURN_FIELDS) >= {"intent", "color", "actionData", "actionError", "error"}


async def test_history_trimmed_to_20():
    """O estado guarda só as 20 mensagens mais recentes; o prompt usa as 10 últimas."""
    llm = ScriptedLLM([IntentSchema(reasoning="r", intent="unknown") for _ in range(12)])
    graph = _graph(llm, InMemorySaver())
    config = {"configurable": {"thread_id": "t"}}
    for i in range(12):
        out = await graph.ainvoke({"messages": [HumanMessage(f"mensagem {i}")]}, config)
    assert len(out["messages"]) == 20
    assert out["messages"][0].content == "mensagem 2"
    last_prompt = _intent_prompts(llm)[-1]
    assert len(last_prompt["history"]) == 10
    assert last_prompt["history"][-1] == {"role": "atendente", "text": "Resposta do atendimento."}


def test_recent_history_excludes_current_and_limits():
    """recent_history ignora a mensagem atual e devolve as últimas N anteriores."""
    msgs = [HumanMessage("a"), AIMessage("b"), HumanMessage("c"), AIMessage("d"), HumanMessage("atual")]
    assert recent_history(msgs, limit=3) == [
        {"role": "atendente", "text": "b"},
        {"role": "cliente", "text": "c"},
        {"role": "atendente", "text": "d"},
    ]
    assert recent_history([HumanMessage("só a atual")]) == []


def test_chat_session_memory():
    """/chat com o mesmo sessionId lembra a conversa; sem sessionId, não."""
    llm = ScriptedLLM([IntentSchema(reasoning="r", intent="unknown") for _ in range(4)])
    client = TestClient(create_app(_graph(llm, InMemorySaver())))
    assert client.post("/chat", json={"question": "primeira"}).status_code == 200
    client.post("/chat", json={"question": "segunda"})
    assert _intent_prompts(llm)[1]["history"] == []
    client.post("/chat", json={"question": "oi", "sessionId": "abc"})
    client.post("/chat", json={"question": "de novo", "sessionId": "abc"})
    assert _intent_prompts(llm)[3]["history"][0] == {"role": "cliente", "text": "oi"}


def test_prompt_has_no_single_message_rule():
    """Os prompts não pedem mais 'tudo numa única mensagem' e pedem formato de WhatsApp."""
    raw = message_prompt.get_system_prompt() + message_prompt.get_user_prompt_template({"scenario": "unknown", "details": {}})
    raw += intent_prompt.get_system_prompt() + intent_prompt.get_user_prompt_template("oi", [])
    assert "única mensagem" not in raw
    assert "separadamente" not in raw
    system = json.loads(message_prompt.get_system_prompt())
    assert "*negrito*" in system["guidelines"]["format"]
    assert "history" in system["guidelines"]["conversation"]


async def test_second_turn_gets_previous_turn_and_shown_products():
    """Depois de uma recomendação, o turno seguinte recebe os filtros e os produtos mostrados."""
    llm = ScriptedLLM([
        IntentSchema(reasoning="r", intent="product_recommendation", fabricType="linho"),
        IntentSchema(reasoning="r", intent="product_recommendation", productId=2),
        IntentSchema(reasoning="r", intent="faq", faqTopic="frete"),
    ])
    graph = _graph(llm, InMemorySaver())
    config = {"configurable": {"thread_id": "t"}}
    first = await graph.ainvoke({"messages": [HumanMessage("quero linho")]}, config)
    second = await graph.ainvoke({"messages": [HumanMessage("gostei do primeiro")]}, config)
    await graph.ainvoke({"messages": [HumanMessage("e o frete?")]}, config)
    prompts = _intent_prompts(llm)
    assert prompts[1]["previousTurn"] == {"intent": "product_recommendation", "fabricType": "linho"}
    assert [p["id"] for p in prompts[1]["lastShownProducts"]] == [p["id"] for p in first["actionData"]]
    assert [p["id"] for p in second["actionData"]] == [2]
    assert prompts[2]["previousTurn"] == {"intent": "product_recommendation", "productId": 2}
    assert [p["id"] for p in prompts[2]["lastShownProducts"]] == [2]
