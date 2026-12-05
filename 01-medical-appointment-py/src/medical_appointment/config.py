import os
import warnings
from dataclasses import dataclass, field

from dotenv import load_dotenv


@dataclass
class Config:
    api_key: str
    http_referer: str
    x_title: str
    models: list[str]
    provider: dict = field(default_factory=dict)
    temperature: float = 0.7


def load_config() -> Config:
    load_dotenv()
    api_key = os.environ.get("OPENROUTER_API_KEY")
    if not api_key:
        warnings.warn("OPENROUTER_API_KEY is not set in environment variables")
    return Config(
        api_key=api_key or "",
        http_referer="",
        x_title="IA Devs - Prompt Chaining Article Generator",
        models=["arcee-ai/trinity-large-preview:free"],
        provider={"sort": {"by": "throughput", "partition": "none"}},
        temperature=0.7,
    )
