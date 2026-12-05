import logging

from medical_appointment.graph.state import GraphState
from medical_appointment.services.appointment_service import parse_datetime

logger = logging.getLogger(__name__)

REQUIRED_FIELDS = (
    ("professionalId", "Professional ID is required"),
    ("datetime", "Appointment datetime is required"),
    ("patientName", "Patient name is required"),
)


def missing_field_errors(state: GraphState) -> list[str]:
    return [msg for key, msg in REQUIRED_FIELDS if state.get(key) is None]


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
