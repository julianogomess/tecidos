from pydantic import BaseModel

from medical_appointment.services.openrouter_service import StructuredResult


class FakeLLM:
    """Test double for OpenRouterService: returns a predefined result per schema."""

    def __init__(self, results: dict[type[BaseModel], StructuredResult]) -> None:
        self.results = results
        self.calls: list[tuple[str, str, type[BaseModel]]] = []

    async def generate_structured(
        self, system_prompt: str, user_prompt: str, schema: type[BaseModel]
    ) -> StructuredResult:
        self.calls.append((system_prompt, user_prompt, schema))
        return self.results[schema]
