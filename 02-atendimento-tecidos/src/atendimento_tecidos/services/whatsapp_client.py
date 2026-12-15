import httpx

from atendimento_tecidos.config import WhatsAppConfig


class WhatsAppError(Exception):
    """Falha ao enviar pela WhatsApp Cloud API (a mensagem nunca contém o token)."""


class WhatsAppClient:
    def __init__(self, config: WhatsAppConfig, http: httpx.AsyncClient | None = None) -> None:
        self._config = config
        self._http = http or httpx.AsyncClient(timeout=15)
        self._url = f"https://graph.facebook.com/{config.api_version}/{config.phone_number_id}/messages"

    async def aclose(self) -> None:
        await self._http.aclose()

    async def _post(self, payload: dict) -> None:
        try:
            response = await self._http.post(
                self._url, json=payload, headers={"Authorization": f"Bearer {self._config.token}"}
            )
        except httpx.HTTPError as exc:
            raise WhatsAppError(f"WhatsApp API: falha de rede ({type(exc).__name__})") from None
        if response.status_code >= 400:
            try:
                detail = response.json().get("error", {}).get("message", "")
            except ValueError:
                detail = ""
            raise WhatsAppError(f"WhatsApp API {response.status_code}: {detail}".rstrip(": "))

    async def send_text(self, to: str, body: str) -> None:
        await self._post({
            "messaging_product": "whatsapp", "recipient_type": "individual", "to": to,
            "type": "text", "text": {"preview_url": True, "body": body},
        })

    async def send_template(self, to: str, name: str, params: list[str]) -> None:
        await self._post({
            "messaging_product": "whatsapp", "recipient_type": "individual", "to": to,
            "type": "template",
            "template": {
                "name": name,
                "language": {"code": self._config.template_lang},
                "components": [{"type": "body", "parameters": [{"type": "text", "text": p} for p in params]}],
            },
        })
