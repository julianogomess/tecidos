import json
import os
import re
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


DEFAULT_STAFF: list[dict] = [
    {"nome": "Mariana Souza", "telefone": None},
    {"nome": "Carlos Lima", "telefone": None},
    {"nome": "Fernanda Alves", "telefone": None},
]
_STAFF_PHONE = re.compile(r"^55\d{10,11}$")
_STAFF_EXAMPLE = '[{"nome": "Mariana", "telefone": "5511988887777"}]'


def load_staff() -> list[dict]:
    """Equipe de atendimento a partir de EQUIPE_JSON; sem ela, a equipe fictícia (sem telefones)."""
    raw = os.environ.get("EQUIPE_JSON", "").strip()
    if not raw:
        return [dict(m) for m in DEFAULT_STAFF]
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ValueError(f"EQUIPE_JSON não é um JSON válido ({exc}). Exemplo: {_STAFF_EXAMPLE}") from exc
    if not isinstance(data, list) or not data:
        raise ValueError(f"EQUIPE_JSON deve ser uma lista com pelo menos uma pessoa. Exemplo: {_STAFF_EXAMPLE}")
    staff = []
    for i, member in enumerate(data, start=1):
        name = member.get("nome") if isinstance(member, dict) else None
        if not isinstance(name, str) or not name.strip():
            raise ValueError(f"EQUIPE_JSON, pessoa {i}: falta nome. Exemplo: {_STAFF_EXAMPLE}")
        phone = member.get("telefone")
        if not isinstance(phone, str) or not _STAFF_PHONE.fullmatch(phone):
            raise ValueError(
                f"EQUIPE_JSON, {name}: telefone {phone!r} inválido; use 55 + DDD + número, "
                "só dígitos (ex.: 5511988887777)"
            )
        staff.append({"nome": name.strip(), "telefone": phone})
    return staff
