import logging

from atendimento_tecidos.graph.nodes.action_result import failure_from_exception
from atendimento_tecidos.graph.nodes.validation import missing_required_fields
from atendimento_tecidos.graph.state import GraphState

logger = logging.getLogger(__name__)

REQUIRED_FIELDS = [
    ("customerName", "Nome do cliente é obrigatório"),
    ("subject", "Assunto é obrigatório"),
]


def create_human_support_node(service):
    async def human_support(state: GraphState) -> dict:
        logger.info("🎧 Opening human support ticket...")
        saved = (state.get("customerProfile") or {}).get("name")
        name = next(
            (n.strip() for n in (state.get("customerName"), saved, state.get("profileName")) if n and n.strip()),
            "",
        )
        errors = missing_required_fields({**state, "customerName": name}, REQUIRED_FIELDS)
        if errors:
            message = ", ".join(errors)
            logger.info("⚠️  Validation failed: %s", message)
            return {"actionSuccess": False, "actionError": message}
        try:
            ticket = await service.open_ticket(
                name, state["subject"].strip(), state.get("customerPhone")
            )
            logger.info("✅ Ticket opened")
            return {"actionSuccess": True, "actionData": ticket}
        except Exception as exc:  # noqa: BLE001
            return failure_from_exception(exc, logger)

    return human_support
