from atendimento_tecidos.config import load_config
from atendimento_tecidos.graph.graph import build_appointment_graph
from atendimento_tecidos.services.appointment_service import AppointmentService
from atendimento_tecidos.services.openrouter_service import OpenRouterService


def build_graph():
    llm_client = OpenRouterService(load_config())
    return build_appointment_graph(llm_client, AppointmentService())


_shared_service: AppointmentService | None = None


def _get_shared_service() -> AppointmentService:
    global _shared_service
    if _shared_service is None:
        _shared_service = AppointmentService()
    return _shared_service


def graph():
    """Entry point for langgraph.json: a factory, so importing builds nothing.

    The dev server calls this on every run; all runs share one AppointmentService
    so bookings persist between runs (like the module-level list in the original).
    """
    return build_appointment_graph(OpenRouterService(load_config()), _get_shared_service())
