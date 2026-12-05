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
        x_title="Tecidos Aurora - Atendimento",
        models=[
            # Modelos pagos e baratos com structured_outputs, escolhidos em benchmark
            # (5 cenários da demo + 4 casos extras, 3 rodadas, 27/27 acertos cada).
            # Custo aproximado: menos de US$ 0,001 por mensagem do chat.
            # O OpenRouter usa os seguintes como fallback se o primeiro falhar.
            "openai/gpt-oss-20b",
            "meta-llama/llama-3.1-8b-instruct",
            "upstage/solar-mini-4-5",
        ],
        provider={"sort": {"by": "throughput", "partition": "none"}},
        temperature=0.7,
    )
