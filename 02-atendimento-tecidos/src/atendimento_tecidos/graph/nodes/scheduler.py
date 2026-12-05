import logging

from atendimento_tecidos.graph.nodes.validation import missing_field_errors
from atendimento_tecidos.graph.state import GraphState
from atendimento_tecidos.services.appointment_service import parse_datetime

logger = logging.getLogger(__name__)

def create_scheduler_node(service):
    async def scheduler(state: GraphState) -> dict:
        logger.info("📅 Scheduling appointment...")
        errors = missing_field_errors(state)
        if errors:
            message = ", ".join(errors)
            logger.info("⚠️  Validation failed: %s", message)
            return {"actionSuccess": False, "actionError": message}
        try:
            appointment = service.book_appointment(
                state["professionalId"],
                parse_datetime(state["datetime"]),
                state["patientName"],
                state.get("reason") or "general consultation",
            )
            logger.info("✅ Appointment scheduled successfully")
            return {"actionSuccess": True, "appointmentData": appointment}
        except Exception as exc:  # noqa: BLE001
            logger.info("❌ Scheduling failed: %s", exc)
            return {"actionSuccess": False, "actionError": str(exc) or "Scheduling failed"}

    return scheduler
