from pydantic import BaseModel

from atendimento_tecidos.services.openrouter_service import StructuredResult


class FakeLLM:
    """Test double for OpenRouterService: returns a predefined result per schema."""

    def __init__(self, results: dict[type[BaseModel], StructuredResult]) -> None:
        self.results = results
        self.calls: list[tuple[str, str, type[BaseModel]]] = []

    async def generate_structured(
        self, system_prompt: str, user_prompt: str, schema: type[BaseModel]
    ) -> StructuredResult:
        self.calls.append((system_prompt, user_prompt, schema))
        if schema in self.results:
            return self.results[schema]
        # schemas montados a cada versão do conteúdo (ex.: IntentSchema) casam pelo nome
        return next(r for s, r in self.results.items() if s.__name__ == schema.__name__)


    async def generate_structured_with_images(
        self, system_prompt: str, user_prompt: str, images: list[bytes], schema: type[BaseModel]
    ) -> StructuredResult:
        self.calls.append((system_prompt, user_prompt, schema))
        self.images = getattr(self, "images", []) + [images]
        return self.results[schema]


class FakeWhatsApp:
    """Test double for WhatsAppClient: records what would be sent."""

    def __init__(self, fail_template: bool = False) -> None:
        self.texts: list[tuple[str, str]] = []
        self.templates: list[tuple[str, str, list[str]]] = []
        self.fail_template = fail_template

    async def send_text(self, to: str, body: str) -> None:
        self.texts.append((to, body))

    async def send_template(self, to: str, name: str, params: list[str]) -> None:
        if self.fail_template:
            from atendimento_tecidos.services.whatsapp_client import WhatsAppError

            raise WhatsAppError("WhatsApp API 400: template not found")
        self.templates.append((to, name, params))


def wa_payload(*messages: dict, contacts: list[dict] | None = None, statuses: list[dict] | None = None) -> dict:
    """Corpo de webhook da WhatsApp Cloud API com as mensagens dadas."""
    value: dict = {"messaging_product": "whatsapp", "metadata": {"phone_number_id": "123"}}
    if messages:
        value["messages"] = list(messages)
    if contacts is not None:
        value["contacts"] = contacts
    if statuses is not None:
        value["statuses"] = statuses
    return {"object": "whatsapp_business_account",
            "entry": [{"id": "waba", "changes": [{"field": "messages", "value": value}]}]}


def wa_text(body: str, msg_id: str = "wamid.1", wa_id: str = "5511988887777") -> dict:
    return {"from": wa_id, "id": msg_id, "timestamp": "1765713600", "type": "text", "text": {"body": body}}
