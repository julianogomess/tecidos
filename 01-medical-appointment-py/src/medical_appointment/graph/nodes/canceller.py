import logging

from medical_appointment.graph.nodes.validation import missing_field_errors
from medical_appointment.graph.state import GraphState
from medical_appointment.services.appointment_service import parse_datetime

logger = logging.getLogger(__name__)


def create_canceller_node(service):
    async def canceller(state: GraphState) -> dict:
        logger.info("❌ Cancelling appointment...")
        errors = missing_field_errors(state)
        if errors:
            message = ", ".join(errors)
            logger.info("⚠️  Validation failed: %s", message)
            return {"actionSuccess": False, "actionError": message}
        try:
            service.cancel_appointment(
                state["professionalId"],
                state["patientName"],
                parse_datetime(state["datetime"]),
            )
            return {"actionSuccess": True}
        except Exception as exc:  # noqa: BLE001
            logger.info("❌ Cancellation failed: %s", exc)
            return {"actionSuccess": False, "actionError": str(exc) or "Cancellation failed"}

    return canceller
