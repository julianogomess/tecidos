import json

import httpx
import pytest

from atendimento_tecidos.config import WhatsAppConfig
from atendimento_tecidos.services.whatsapp_client import WhatsAppClient, WhatsAppError

CONFIG = WhatsAppConfig(
    token="TOKEN-SECRETO", phone_number_id="999", app_secret="s", verify_token="v",
    api_version="v23.0", template_lang="pt_BR",
)


def _client(handler) -> tuple[WhatsAppClient, list[httpx.Request]]:
    seen: list[httpx.Request] = []

    def record(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return handler(request)

    http = httpx.AsyncClient(transport=httpx.MockTransport(record))
    return WhatsAppClient(CONFIG, http=http), seen


async def test_send_text_payload():
    """send_text chama a Graph API com o token e o corpo de mensagem de texto."""
    client, seen = _client(lambda r: httpx.Response(200, json={"messages": [{"id": "wamid.out"}]}))
    await client.send_text("551188887777", "Olá!")
    [req] = seen
    assert str(req.url) == "https://graph.facebook.com/v23.0/999/messages"
    assert req.headers["Authorization"] == "Bearer TOKEN-SECRETO"
    assert json.loads(req.content) == {
        "messaging_product": "whatsapp", "recipient_type": "individual", "to": "551188887777",
        "type": "text", "text": {"preview_url": True, "body": "Olá!"},
    }


async def test_send_template_payload():
    """send_template manda nome, idioma e as variáveis do corpo em ordem."""
    client, seen = _client(lambda r: httpx.Response(200, json={}))
    await client.send_template("5511977776666", "novo_chamado", ["AUR-000001", "Ana"])
    body = json.loads(seen[0].content)
    assert body["type"] == "template"
    assert body["template"] == {
        "name": "novo_chamado", "language": {"code": "pt_BR"},
        "components": [{"type": "body", "parameters": [
            {"type": "text", "text": "AUR-000001"}, {"type": "text", "text": "Ana"},
        ]}],
    }


async def test_http_error_raises_without_token():
    """Erro da API vira WhatsAppError com a mensagem da Meta, sem o token."""
    client, _ = _client(lambda r: httpx.Response(401, json={"error": {"message": "Invalid OAuth access token", "code": 190}}))
    with pytest.raises(WhatsAppError) as info:
        await client.send_text("5511", "oi")
    assert "401" in str(info.value) and "Invalid OAuth" in str(info.value)
    assert "TOKEN-SECRETO" not in str(info.value)


async def test_network_error_raises_whatsapp_error():
    """Falha de rede também vira WhatsAppError."""
    def boom(request):
        raise httpx.ConnectError("sem rede")

    client, _ = _client(boom)
    with pytest.raises(WhatsAppError):
        await client.send_text("5511", "oi")
