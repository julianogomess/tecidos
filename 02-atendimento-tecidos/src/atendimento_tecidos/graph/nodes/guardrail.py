import logging

from atendimento_tecidos.graph.nodes.identify_intent import reset_turn
from atendimento_tecidos.graph.nodes.message_generator import reply
from atendimento_tecidos.graph.state import GraphState
from atendimento_tecidos.texts import GENERIC_ERROR_MESSAGE, GUARDRAIL_BLOCKED_MESSAGE

logger = logging.getLogger(__name__)


def create_guardrail_node(guardrail):
    """Confere a mensagem atual; se bloquear, já responde e o grafo termina."""

    async def guardrail_check(state: GraphState) -> dict:
        messages = state.get("messages", [])
        result = await guardrail.check(messages[-1].text if messages else "")
        if result.safe:
            return {"guardrailBlocked": False}
        if result.error:
            text = GENERIC_ERROR_MESSAGE
        else:
            # a análise fica só no log: mostrar à cliente ensinaria a contornar
            logger.warning("🛡️  Message blocked by guardrail: %s", result.reason)
            text = GUARDRAIL_BLOCKED_MESSAGE
        return {**reset_turn(intent="unknown"), **reply(state, text), "guardrailBlocked": True}

    return guardrail_check


def route_after_guardrail(state: GraphState) -> str:
    return "end" if state.get("guardrailBlocked") else "identifyIntent"
