import os
import warnings
from dataclasses import dataclass, field

import truststore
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
    # Usa os certificados do sistema operacional (ex.: CA corporativa/antivírus)
    # em vez do bundle do certifi, sem desligar a verificação TLS.
    truststore.inject_into_ssl()
    load_dotenv()
    api_key = os.environ.get("OPENROUTER_API_KEY")
    if not api_key:
        warnings.warn("OPENROUTER_API_KEY is not set in environment variables")
    return Config(
        api_key=api_key or "",
        http_referer="",
        x_title="IA Devs - Prompt Chaining Article Generator",
        models=[
            # https://openrouter.ai/models?fmt=cards&max_price=0&supported_parameters=structured_outputs
            # o OpenRouter usa os seguintes como fallback se o primeiro falhar
            "baidu/ernie-5.5-flash-preview:free",
            "nvidia/nemotron-3.5-super-vl:free",
            "particle-ai/particle-1:free",
        ],
        provider={"sort": {"by": "throughput", "partition": "none"}},
        temperature=0.7,
    )
