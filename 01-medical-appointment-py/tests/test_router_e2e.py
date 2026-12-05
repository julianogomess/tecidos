"""E2E real: chama o OpenRouter de verdade. Pulado sem OPENROUTER_API_KEY."""

import os

import pytest
from dotenv import dotenv_values, load_dotenv
from fastapi.testclient import TestClient

from medical_appointment.server import create_app  # noqa: E402
from medical_appointment.services.appointment_service import PROFESSIONALS  # noqa: E402

pytestmark = [
    pytest.mark.e2e,
    pytest.mark.skipif(
        not (os.environ.get("OPENROUTER_API_KEY") or dotenv_values().get("OPENROUTER_API_KEY")),
        reason="OPENROUTER_API_KEY não definida",
    ),
]


@pytest.fixture(scope="module")
def client():
    # .env só é carregado durante os testes e2e (load_dotenv muta os.environ,
    # inclusive via load_config); o ambiente é restaurado ao final do módulo.
    saved = dict(os.environ)
    load_dotenv()
    try:
        # um único app => um único AppointmentService compartilhado entre requisições.
        # O "with" mantém um único event loop durante o módulo; sem ele cada requisição
        # roda num loop novo e o cliente HTTP assíncrono do LLM quebra ("Event loop is closed").
        with TestClient(create_app()) as test_client:
            yield test_client
    finally:
        os.environ.clear()
        os.environ.update(saved)


def make_a_request(client: TestClient, question: str):
    return client.post("/chat", json={"question": question})


@pytest.mark.skip(reason="skip no original (it.skip)")
def test_schedule_appointment_success(client):
    response = make_a_request(
        client,
        f"Olá, sou Maria Santos e quero agendar uma consulta com {PROFESSIONALS[0]['name']} "
        "para amanhã às 16h para um check-up regular",
    )
    print("Schedule Success Response:", response.text)

    assert response.status_code == 200
    body = response.json()
    assert body["intent"] == "schedule"
    assert body["actionSuccess"] is True


def test_cancel_appointment_success(client):
    make_a_request(
        client,
        f"Sou Joao da Silva e quero agendar uma consulta com {PROFESSIONALS[1]['name']} para hoje às 14h",
    )

    response = make_a_request(
        client,
        f"Cancele minha consulta com {PROFESSIONALS[1]['name']} que tenho hoje às 14h, me chamo Joao da Silva",
    )
    print("Cancel Success Response:", response.text)

    assert response.status_code == 200
    body = response.json()
    assert body["intent"] == "cancel"
    assert body["actionSuccess"] is True
