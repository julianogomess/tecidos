import logging
from typing import Literal

from langgraph.graph import END, START, StateGraph

from medical_appointment.graph.nodes.canceller import create_canceller_node
from medical_appointment.graph.nodes.identify_intent import create_identify_intent_node
from medical_appointment.graph.nodes.message_generator import create_message_generator_node
from medical_appointment.graph.nodes.scheduler import create_scheduler_node
from medical_appointment.graph.state import GraphState

logger = logging.getLogger(__name__)


def route_by_intent(state: GraphState) -> Literal["schedule", "cancel", "message"]:
    intent = state.get("intent")
    if state.get("error") or not intent or intent == "unknown":
        return "message"
    logger.info("➡️  Routing based on intent: %s", intent)
    return intent  # type: ignore[return-value]


def build_appointment_graph(llm_client, appointment_service):
    workflow = (
        StateGraph(GraphState)
        .add_node("identifyIntent", create_identify_intent_node(llm_client))
        .add_node("schedule", create_scheduler_node(appointment_service))
        .add_node("cancel", create_canceller_node(appointment_service))
        .add_node("message", create_message_generator_node(llm_client))
        .add_edge(START, "identifyIntent")
        .add_conditional_edges(
            "identifyIntent",
            route_by_intent,
            {"schedule": "schedule", "cancel": "cancel", "message": "message"},
        )
        .add_edge("schedule", "message")
        .add_edge("cancel", "message")
        .add_edge("message", END)
    )
    return workflow.compile()
