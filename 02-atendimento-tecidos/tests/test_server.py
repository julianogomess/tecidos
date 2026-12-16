import pytest
from fastapi.testclient import TestClient

from atendimento_tecidos.graph.graph import build_conversation_graph, route_by_intent
from atendimento_tecidos.prompts.v1.identify_intent import IntentSchema
from atendimento_tecidos.prompts.v1.message_generator import MessageSchema
from atendimento_tecidos.server import create_app
from atendimento_tecidos.texts import GENERIC_ERROR_MESSAGE
from atendimento_tecidos.services.catalog_service import CatalogService
from atendimento_tecidos.services.faq_service import FaqService
from atendimento_tecidos.services.openrouter_service import StructuredResult
from atendimento_tecidos.services.social_media_service import SocialMediaService
from atendimento_tecidos.services.support_service import SupportService
from tests.fakes import FakeLLM

MENU = "Olá! Posso ajudar com: atendente humano, dúvidas, redes sociais ou recomendação de tecidos."


def _client(llm: FakeLLM) -> TestClient:
    graph = build_conversation_graph(
        llm, CatalogService(), FaqService(), SocialMediaService(), SupportService()
    )
    return TestClient(create_app(graph))


def test_route_by_intent():
    """O roteamento envia cada intenção ao nó certo e erros ao gerador de mensagem."""
    assert route_by_intent({"intent": "human_support"}) == "human_support"
    assert route_by_intent({"intent": "faq"}) == "faq"
    assert route_by_intent({"intent": "store_question"}) == "store_question"
    assert route_by_intent({"intent": "social_media"}) == "social_media"
    assert route_by_intent({"intent": "product_recommendation"}) == "product_recommendation"
    assert route_by_intent({"intent": "unknown"}) == "message"
    assert route_by_intent({"intent": "faq", "error": "x"}) == "message"
    assert route_by_intent({}) == "message"


def test_greeting_oi_returns_200_unknown():
    """Saudação 'oi' devolve 200 com intenção unknown e o menu."""
    llm = FakeLLM({
        IntentSchema: StructuredResult(success=True, data=IntentSchema(reasoning="r", intent="unknown")),
        MessageSchema: StructuredResult(success=True, data=MessageSchema(message=MENU)),
    })
    res = _client(llm).post("/chat", json={"question": "oi"})
    assert res.status_code == 200
    body = res.json()
    assert body["intent"] == "unknown"
    assert body["messages"][-1] == {"type": "ai", "content": MENU}


@pytest.mark.parametrize("question", ["", "   "])
def test_empty_question_returns_422(question):
    """Pergunta vazia ou em branco é rejeitada com 422."""
    llm = FakeLLM({})
    res = _client(llm).post("/chat", json={"question": question})
    assert res.status_code == 422
    assert llm.calls == []


def test_chat_product_flow():
    """Fluxo completo de recomendação de produto pelo endpoint /chat."""
    llm = FakeLLM({
        IntentSchema: StructuredResult(
            success=True,
            data=IntentSchema(reasoning="r", intent="product_recommendation", fabricType="tricoline"),
        ),
        MessageSchema: StructuredResult(
            success=True, data=MessageSchema(message="Encontrei tricolines para você!")
        ),
    })
    res = _client(llm).post("/chat", json={"question": "Quero tricoline"})
    assert res.status_code == 200
    body = res.json()
    assert body["intent"] == "product_recommendation"
    assert body["actionSuccess"] is True
    assert isinstance(body["actionData"], list) and body["actionData"]
    # os produtos chegam ao prompt da mensagem
    message_prompt = llm.calls[1][1]
    assert "Tricoline Floral Azul" in message_prompt
    assert "https://www.mercadolivre.com.br/exemplo/tricoline-floral-azul" in message_prompt


def test_chat_llm_down_returns_200_with_fallback():
    """Com o LLM fora do ar, /chat responde 200 com mensagem de fallback."""
    llm = FakeLLM({
        IntentSchema: StructuredResult(
            success=False, error="provider 401 for user_id=abc123 at https://openrouter.ai/x"
        ),
        MessageSchema: StructuredResult(success=False, error="down"),
    })
    res = _client(llm).post("/chat", json={"question": "Quero tricoline"})
    assert res.status_code == 200
    body = res.json()
    assert body["intent"] == "unknown"
    assert body["error"] == "Serviço de IA indisponível no momento"
    assert body["messages"][-1]["content"] == "Desculpe, errei!"
    raw = res.text
    assert "user_id" not in raw and "abc123" not in raw and "openrouter" not in raw


def test_graph_exception_returns_500():
    """Exceção no grafo vira 500 com mensagem genérica."""
    class Boom:
        async def ainvoke(self, *_a, **_k):
            raise RuntimeError("x")

    res = TestClient(create_app(Boom())).post("/chat", json={"question": "Quero tricoline"})
    assert res.status_code == 500
    assert res.json() == {"error": GENERIC_ERROR_MESSAGE}
    assert GENERIC_ERROR_MESSAGE == (
        "Desculpe, ocorreu um erro ao processar sua mensagem. Tente novamente em instantes."
    )


def test_index_serves_demo_page():
    """A página de demonstração é servida em / com a marca e as duas seções."""
    res = TestClient(create_app(graph=object())).get("/")
    assert res.status_code == 200
    assert res.headers["content-type"].startswith("text/html")
    html = res.text
    assert "Tecidos Aurora" in html
    assert "Demo ao vivo" in html
    assert "Testes" in html
