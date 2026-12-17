import base64
import logging
from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_openai import ChatOpenAI
from pydantic import BaseModel

from atendimento_tecidos.config import Config

logger = logging.getLogger(__name__)


class StructuredResult(BaseModel):
    success: bool
    data: Any | None = None
    error: str | None = None


class OpenRouterService:
    def __init__(self, config: Config) -> None:
        self.config = config
        self._client: ChatOpenAI | None = None

    def _get_client(self) -> ChatOpenAI:
        # Built lazily so constructing the service never fails without an API key.
        if self._client is None:
            cfg = self.config
            self._client = ChatOpenAI(
                model=cfg.models[0],
                api_key=cfg.api_key,
                base_url="https://openrouter.ai/api/v1",
                temperature=cfg.temperature,
                default_headers={"HTTP-Referer": cfg.http_referer, "X-Title": cfg.x_title},
                extra_body={"models": cfg.models, "provider": cfg.provider},
            )
        return self._client

    async def generate_structured(
        self, system_prompt: str, user_prompt: str, schema: type[BaseModel]
    ) -> StructuredResult:
        try:
            structured = self._get_client().with_structured_output(schema, method="json_schema")
            data = await structured.ainvoke(
                [SystemMessage(system_prompt), HumanMessage(user_prompt)]
            )
            return StructuredResult(success=True, data=data)
        except Exception as exc:  # noqa: BLE001
            logger.error("Error OpenRouterService: %s", exc)
            return StructuredResult(success=False, error=str(exc))

    async def generate_structured_with_images(
        self, system_prompt: str, user_prompt: str, images: list[bytes], schema: type[BaseModel]
    ) -> StructuredResult:
        """Como generate_structured, com imagens JPEG junto da mensagem (modelos que leem imagem)."""
        content: list[dict] = [{"type": "text", "text": user_prompt}]
        for image in images:
            encoded = base64.b64encode(image).decode("ascii")
            content.append({"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{encoded}"}})
        try:
            structured = self._get_client().with_structured_output(schema, method="json_schema")
            data = await structured.ainvoke([SystemMessage(system_prompt), HumanMessage(content=content)])
            return StructuredResult(success=True, data=data)
        except Exception as exc:  # noqa: BLE001
            logger.error("Error OpenRouterService (images): %s", exc)
            return StructuredResult(success=False, error=str(exc))
