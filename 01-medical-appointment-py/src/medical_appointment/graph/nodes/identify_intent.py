import logging

from medical_appointment.graph.state import GraphState
from medical_appointment.prompts.v1.identify_intent import (
    IntentSchema,
    get_system_prompt,
    get_user_prompt_template,
)
from medical_appointment.services.appointment_service import PROFESSIONALS

logger = logging.getLogger(__name__)


def create_identify_intent_node(llm):
    async def identify_intent(state: GraphState) -> dict:
        logger.info("🔍 Identifying intent...")
        try:
            question = state["messages"][-1].text
            result = await llm.generate_structured(
                get_system_prompt(PROFESSIONALS),
                get_user_prompt_template(question),
                IntentSchema,
            )
            if not result.success:
                logger.info("⚠️  Intent identification failed: %s", result.error)
                return {"intent": "unknown", "error": result.error}
            intent_data = result.data.model_dump(exclude_none=True)
            logger.info("✅ Intent identified: %s", intent_data.get("intent"))
            return intent_data
        except Exception as exc:  # noqa: BLE001
            logger.error("❌ Error in identifyIntent node: %s", exc)
            return {"intent": "unknown", "error": str(exc) or "Intent identification failed"}

    return identify_intent
