import logging
from typing import Literal

from langgraph.graph import END, START, StateGraph

from atendimento_tecidos.graph.nodes.faq import create_faq_node
from atendimento_tecidos.graph.nodes.guardrail import create_guardrail_node, route_after_guardrail
from atendimento_tecidos.graph.nodes.human_support import create_human_support_node
from atendimento_tecidos.graph.nodes.identify_intent import create_identify_intent_node
from atendimento_tecidos.graph.nodes.message_generator import create_message_generator_node
from atendimento_tecidos.graph.nodes.product_recommendation import (
    create_product_recommendation_node,
)
from atendimento_tecidos.graph.nodes.social_media import create_social_media_node
from atendimento_tecidos.graph.nodes.store_info import create_store_info_node
from atendimento_tecidos.graph.state import GraphState

logger = logging.getLogger(__name__)


def route_by_intent(
    state: GraphState,
) -> Literal["human_support", "faq", "store_question", "social_media", "product_recommendation", "message"]:
    intent = state.get("intent")
    if state.get("error") or not intent or intent == "unknown":
        return "message"
    logger.info("➡️  Routing based on intent: %s", intent)
    return intent  # type: ignore[return-value]


def build_conversation_graph(
    llm_client, catalog_service, faq_service, social_media_service, support_service,
    checkpointer=None, guardrail=None, knowledge=None,
):
    """guardrail=None (padrão) monta o grafo sem o validador de prompt injection.

    knowledge: índice das notas do portal, consultado nas dúvidas sobre a loja (None = só os dados da loja).
    """
    workflow = (
        StateGraph(GraphState)
        .add_node("identifyIntent", create_identify_intent_node(llm_client))
        .add_node("human_support", create_human_support_node(support_service))
        .add_node("faq", create_faq_node(faq_service))
        .add_node("store_question", create_store_info_node(knowledge))
        .add_node("social_media", create_social_media_node(social_media_service))
        .add_node(
            "product_recommendation", create_product_recommendation_node(catalog_service)
        )
        .add_node("message", create_message_generator_node(llm_client))
        .add_conditional_edges(
            "identifyIntent",
            route_by_intent,
            {
                "human_support": "human_support",
                "faq": "faq",
                "store_question": "store_question",
                "social_media": "social_media",
                "product_recommendation": "product_recommendation",
                "message": "message",
            },
        )
        .add_edge("human_support", "message")
        .add_edge("faq", "message")
        .add_edge("store_question", "message")
        .add_edge("social_media", "message")
        .add_edge("product_recommendation", "message")
        .add_edge("message", END)
    )
    if guardrail is None:
        workflow.add_edge(START, "identifyIntent")
    else:
        workflow.add_node("guardrail", create_guardrail_node(guardrail))
        workflow.add_edge(START, "guardrail")
        workflow.add_conditional_edges(
            "guardrail", route_after_guardrail, {"identifyIntent": "identifyIntent", "end": END}
        )
    return workflow.compile(checkpointer=checkpointer)
