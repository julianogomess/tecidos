import datetime as dt

from fastapi.testclient import TestClient

from atendimento_tecidos.graph.graph import build_appointment_graph, route_by_intent
from atendimento_tecidos.prompts.v1.identify_intent import IntentSchema
from atendimento_tecidos.prompts.v1.message_generator import MessageSchema
from atendimento_tecidos.server import create_app
from atendimento_tecidos.services.appointment_service import AppointmentService
from atendimento_tecidos.services.openrouter_service import StructuredResult
from tests.fakes import FakeLLM


def _future_iso() -> str:
    d = dt.datetime.now(dt.timezone.utc) + dt.timedelta(days=10)
    return d.replace(hour=10, minute=0, second=0, microsecond=0).isoformat()


def _client(llm: FakeLLM) -> TestClient:
    graph = build_appointment_graph(llm, AppointmentService())
    return TestClient(create_app(graph))


def test_route_by_intent():
    assert route_by_intent({"intent": "schedule"}) == "schedule"
    assert route_by_intent({"intent": "cancel"}) == "cancel"
    assert route_by_intent({"intent": "unknown"}) == "message"
    assert route_by_intent({"intent": "schedule", "error": "x"}) == "message"
    assert route_by_intent({}) == "message"


def test_short_question_returns_422():
    llm = FakeLLM({})
    res = _client(llm).post("/chat", json={"question": "curto"})
    assert res.status_code == 422
    assert llm.calls == []


def test_chat_schedule_flow_returns_success():
    intent = IntentSchema(
        intent="schedule", professionalId=3, professionalName="Dra. Carol Gomes",
        datetime=_future_iso(), patientName="Maria", reason="consulta",
    )
    llm = FakeLLM({
        IntentSchema: StructuredResult(success=True, data=intent),
        MessageSchema: StructuredResult(success=True, data=MessageSchema(message="Consulta agendada com sucesso!")),
    })
    res = _client(llm).post("/chat", json={"question": "Quero agendar com a Dra. Carol"})
    assert res.status_code == 200
    body = res.json()
    assert body["intent"] == "schedule"
    assert body["actionSuccess"] is True
    assert body["appointmentData"]
    assert body["messages"][0]["type"] == "human"
    assert body["messages"][-1] == {"type": "ai", "content": "Consulta agendada com sucesso!"}


def test_chat_llm_down_returns_200_with_fallback():
    llm = FakeLLM({
        IntentSchema: StructuredResult(success=False, error="down"),
        MessageSchema: StructuredResult(success=False, error="down"),
    })
    res = _client(llm).post("/chat", json={"question": "Quero agendar uma consulta"})
    assert res.status_code == 200
    body = res.json()
    assert body["intent"] == "unknown"
    assert body["error"]
    assert body["messages"][-1]["content"] == "Desculpe, errei!"


def test_graph_exception_returns_500():
    class Boom:
        async def ainvoke(self, *_a, **_k):
            raise RuntimeError("x")

    res = TestClient(create_app(Boom())).post("/chat", json={"question": "Quero agendar uma consulta"})
    assert res.status_code == 500
    assert res.json() == {"error": "An error occurred while processing your request."}
