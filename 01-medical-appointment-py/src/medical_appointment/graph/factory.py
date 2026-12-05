from medical_appointment.config import load_config
from medical_appointment.graph.graph import build_appointment_graph
from medical_appointment.services.appointment_service import AppointmentService
from medical_appointment.services.openrouter_service import OpenRouterService


def build_graph():
    llm_client = OpenRouterService(load_config())
    return build_appointment_graph(llm_client, AppointmentService())


def graph():
    """Entry point for langgraph.json: a factory, so importing builds nothing."""
    return build_graph()
