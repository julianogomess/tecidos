import logging

from atendimento_tecidos.graph.nodes.action_result import failure_from_exception
from atendimento_tecidos.graph.nodes.validation import missing_required_fields
from atendimento_tecidos.graph.state import GraphState

logger = logging.getLogger(__name__)

REQUIRED_FIELDS = [("faqTopic", "Tema da dúvida é obrigatório")]


def create_faq_node(service):
    async def faq(state: GraphState) -> dict:
        logger.info("❓ Looking up FAQ answer...")
        errors = missing_required_fields(state, REQUIRED_FIELDS)
        if errors:
            message = ", ".join(errors)
            logger.info("⚠️  Validation failed: %s", message)
            return {"actionSuccess": False, "actionError": message}
        try:
            item = service.get_answer(state["faqTopic"].strip())
            logger.info("✅ FAQ answer found")
            return {"actionSuccess": True, "actionData": item}
        except Exception as exc:  # noqa: BLE001
            return failure_from_exception(exc, logger)

    return faq
