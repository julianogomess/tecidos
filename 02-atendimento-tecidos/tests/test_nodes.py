import datetime as dt

from langchain_core.messages import AIMessage, HumanMessage

from atendimento_tecidos.graph.nodes.canceller import create_canceller_node
from atendimento_tecidos.graph.nodes.message_generator import create_message_generator_node
from atendimento_tecidos.graph.nodes.scheduler import create_scheduler_node
from atendimento_tecidos.prompts.v1.message_generator import MessageSchema
from atendimento_tecidos.services.appointment_service import AppointmentService
from atendimento_tecidos.services.openrouter_service import StructuredResult
from tests.fakes import FakeLLM


def _future_iso() -> str:
    d = dt.datetime.now(dt.timezone.utc) + dt.timedelta(days=5)
    return d.replace(hour=9, minute=0, second=0, microsecond=0).isoformat()


async def test_scheduler_missing_patient_name():
    node = create_scheduler_node(AppointmentService())
    out = await node({"professionalId": 1, "datetime": _future_iso()})
    assert out == {"actionSuccess": False, "actionError": "Patient name is required"}


async def test_scheduler_success_sets_appointment_data():
    node = create_scheduler_node(AppointmentService())
    out = await node({"professionalId": 1, "datetime": _future_iso(), "patientName": "Maria"})
    assert out["actionSuccess"] is True
    assert out["appointmentData"]["patientName"] == "Maria"


async def test_canceller_missing_appointment():
    node = create_canceller_node(AppointmentService())
    out = await node({"professionalId": 1, "datetime": _future_iso(), "patientName": "Ninguem"})
    assert out == {
        "actionSuccess": False,
        "actionError": "Agendamento não encontrado para cancelamento",
    }


async def test_message_fallback_on_llm_error():
    llm = FakeLLM({MessageSchema: StructuredResult(success=False, error="x")})
    out = await create_message_generator_node(llm)({"messages": [HumanMessage("oi")], "intent": "unknown"})
    assert out["messages"][-1].content == "Desculpe, errei!"
    assert isinstance(out["messages"][-1], AIMessage)


import pytest  # noqa: E402


@pytest.mark.parametrize("blank", ["", "   "])
async def test_scheduler_blank_patient_name_is_missing(blank):
    node = create_scheduler_node(AppointmentService())
    out = await node({"professionalId": 1, "datetime": _future_iso(), "patientName": blank})
    assert out["actionSuccess"] is False
    assert "Patient name is required" in out["actionError"]


@pytest.mark.parametrize("blank", ["", "   "])
async def test_canceller_blank_patient_name_is_missing(blank):
    node = create_canceller_node(AppointmentService())
    out = await node({"professionalId": 1, "datetime": _future_iso(), "patientName": blank})
    assert out["actionSuccess"] is False
    assert "Patient name is required" in out["actionError"]
