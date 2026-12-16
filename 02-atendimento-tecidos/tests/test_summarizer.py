import json
import logging

import pytest
from langchain_core.messages import HumanMessage
from langgraph.checkpoint.memory import InMemorySaver

from atendimento_tecidos.graph.graph import build_conversation_graph
from atendimento_tecidos.prompts.v1.identify_intent import IntentSchema
from atendimento_tecidos.prompts.v1.message_generator import MessageSchema
from atendimento_tecidos.prompts.v1.summarization import SummarySchema
from atendimento_tecidos.services.catalog_service import CatalogService
from atendimento_tecidos.services.faq_service import FaqService
from atendimento_tecidos.services.openrouter_service import StructuredResult
from atendimento_tecidos.services.social_media_service import SocialMediaService
from atendimento_tecidos.services.summarizer import ConversationSummarizer
from atendimento_tecidos.services.support_service import SupportService
from atendimento_tecidos.storage import Store
from tests.fakes import FakeLLM

PHONE = "5511988887777"
THREAD = f"{PHONE}:1"
CONFIG = {"configurable": {"thread_id": THREAD}}
SUMMARY = SummarySchema(
    customerName="Ana", interests="linho até R$ 50 para cortinas", openIssues=None,
    keyContext="Ana está reformando a sala e quer cortinas de linho.",
)


def _llm(summary: StructuredResult | None = None) -> FakeLLM:
    return FakeLLM({
        IntentSchema: StructuredResult(success=True, data=IntentSchema(reasoning="r", intent="unknown")),
        MessageSchema: StructuredResult(success=True, data=MessageSchema(message="Resposta do atendimento.")),
        SummarySchema: summary or StructuredResult(success=True, data=SUMMARY),
    })


@pytest.fixture
async def store(tmp_path):
    s = await Store.open(tmp_path / "app.db")
    yield s
    await s.close()


async def _graph_with_turns(llm, turns: int):
    graph = build_conversation_graph(
        llm, CatalogService(), FaqService(), SocialMediaService(), SupportService(), checkpointer=InMemorySaver(),
    )
    for i in range(turns):
        await graph.ainvoke({"messages": [HumanMessage(f"mensagem {i}")]}, CONFIG)
    return graph


def _summary_prompts(llm) -> list[dict]:
    return [json.loads(c[1]) for c in llm.calls if c[2] is SummarySchema]


async def test_summarizes_after_trigger_and_keeps_last_4(store):
    """Passando de 12 mensagens, as antigas viram resumo e ficam só as 4 mais recentes."""
    llm = _llm()
    graph = await _graph_with_turns(llm, 7)  # 14 mensagens
    assert await ConversationSummarizer(llm, store).maybe_summarize(graph, THREAD, PHONE) is True
    values = (await graph.aget_state(CONFIG)).values
    assert [m.text for m in values["messages"]] == [
        "mensagem 5", "Resposta do atendimento.", "mensagem 6", "Resposta do atendimento.",
    ]
    assert values["conversationSummary"] == SUMMARY.model_dump()
    [prompt] = _summary_prompts(llm)
    assert prompt["history"][0] == {"role": "cliente", "text": "mensagem 0"}
    assert len(prompt["history"]) == 10
    assert prompt["previousSummary"] is None


async def test_next_turn_after_summary_uses_it(store):
    """Depois do resumo, a próxima mensagem roda normalmente e o resumo vai para os prompts."""
    llm = _llm()
    graph = await _graph_with_turns(llm, 7)
    await ConversationSummarizer(llm, store).maybe_summarize(graph, THREAD, PHONE)
    out = await graph.ainvoke({"messages": [HumanMessage("e agora?")]}, CONFIG)
    assert out["messages"][-1].text == "Resposta do atendimento."
    last_intent = json.loads([c for c in llm.calls if c[2] is IntentSchema][-1][1])
    assert last_intent["conversationSummary"]["keyContext"] == SUMMARY.keyContext


async def test_summary_merges_previous(store):
    """Um novo resumo recebe o resumo anterior para juntar as informações."""
    llm = _llm()
    graph = await _graph_with_turns(llm, 7)
    summarizer = ConversationSummarizer(llm, store)
    await summarizer.maybe_summarize(graph, THREAD, PHONE)
    for i in range(5):
        await graph.ainvoke({"messages": [HumanMessage(f"nova {i}")]}, CONFIG)
    assert await summarizer.maybe_summarize(graph, THREAD, PHONE) is True
    assert _summary_prompts(llm)[1]["previousSummary"] == SUMMARY.model_dump()


async def test_no_summary_below_trigger(store):
    """Com até 12 mensagens, nada é resumido e o modelo não é chamado."""
    llm = _llm()
    graph = await _graph_with_turns(llm, 6)  # 12 mensagens
    assert await ConversationSummarizer(llm, store).maybe_summarize(graph, THREAD, PHONE) is False
    assert _summary_prompts(llm) == []
    assert len((await graph.aget_state(CONFIG)).values["messages"]) == 12


async def test_summary_failure_changes_nothing(store, caplog):
    """Se o modelo falhar no resumo, a conversa fica intacta e o erro vai ao log."""
    llm = _llm(StructuredResult(success=False, error="provider down"))
    graph = await _graph_with_turns(llm, 7)
    with caplog.at_level(logging.WARNING):
        assert await ConversationSummarizer(llm, store).maybe_summarize(graph, THREAD, PHONE) is False
    values = (await graph.aget_state(CONFIG)).values
    assert len(values["messages"]) == 14
    assert values.get("conversationSummary") is None
    assert "summar" in caplog.text.lower()
    assert await store.get_profile(PHONE) is None


async def test_summary_exception_returns_false(store):
    """Exceção inesperada no resumo não se propaga."""
    class Boom:
        async def aget_state(self, *_a, **_k):
            raise RuntimeError("x")

    assert await ConversationSummarizer(_llm(), store).maybe_summarize(Boom(), THREAD, PHONE) is False


async def test_summary_updates_profile_notes(store):
    """O resumo atualiza o nome e as observações do perfil da cliente."""
    llm = _llm()
    graph = await _graph_with_turns(llm, 7)
    await ConversationSummarizer(llm, store).maybe_summarize(graph, THREAD, PHONE)
    profile = await store.get_profile(PHONE)
    assert profile["name"] == "Ana"
    assert profile["notes"] == SUMMARY.keyContext


def test_summary_prompt_rules():
    """O prompt de resumo pede só fatos ditos e preserva o resumo anterior."""
    from atendimento_tecidos.prompts.v1.summarization import get_summarization_system_prompt

    raw = get_summarization_system_prompt()
    assert "preserv" in raw.lower()
    assert "telefone" in raw.lower()
