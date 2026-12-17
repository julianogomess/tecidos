import json
import os
import re
import warnings
from dataclasses import dataclass, field

import truststore
from dotenv import load_dotenv

# Modelo do validador de prompt injection (GUARDRAIL_MODELO troca).
DEFAULT_GUARDRAIL_MODEL = "openai/gpt-oss-safeguard-20b"
_TRUE_VALUES = ("true", "1", "sim")


def _env_flag(name: str) -> bool:
    return os.environ.get(name, "").strip().lower() in _TRUE_VALUES


@dataclass
class Config:
    api_key: str
    http_referer: str
    x_title: str
    models: list[str]
    provider: dict = field(default_factory=dict)
    temperature: float = 0.7
    # validador de prompt injection: desligado por padrão (GUARDRAIL_ATIVO liga)
    guardrail_enabled: bool = False
    guardrail_model: str = DEFAULT_GUARDRAIL_MODEL


# Modelos pagos e baratos com structured_outputs, escolhidos em benchmark
# (5 cenários da demo + 4 casos extras, 3 rodadas, 27/27 acertos cada).
# Custo aproximado: menos de US$ 0,001 por mensagem do chat.
# O OpenRouter usa os seguintes como fallback se o primeiro falhar.
PAID_MODELS = [
    "openai/gpt-oss-20b",
    "meta-llama/llama-3.1-8b-instruct",
    "upstage/solar-mini-4-5",
]
# O OpenRouter recusa a lista `models` com mais de 3 itens.
MAX_MODELS = 3


def build_models(free_model: str) -> list[str]:
    """Lista de fallback: o modelo gratuito (se houver) primeiro, depois os pagos.

    Quando o gratuito estoura o limite (429) ou falha, o OpenRouter passa sozinho
    para o próximo da lista, que é pago.
    """
    free_model = free_model.strip()
    if not free_model:
        return list(PAID_MODELS)
    if not free_model.endswith(":free"):
        raise ValueError(
            f"MODELO_GRATIS deve ser um modelo gratuito do OpenRouter, terminado em ':free' "
            f"(recebi {free_model!r}). Exemplo: z-ai/glm-5.3:free"
        )
    return [free_model, *PAID_MODELS][:MAX_MODELS]


# Agente de entrada do portal (lê arquivos e organiza em rascunhos): aqui a precisão vale mais que o
# custo e as chamadas são raras. Os dois precisam de structured_outputs; o de imagem, de entrada de
# imagem. Escolha com a avaliação de evals/ingest e troque por MODELO_PORTAL / MODELO_LEITURA_IMAGEM.
DEFAULT_PORTAL_MODEL = "google/gemini-3.8-flash"
DEFAULT_VISION_MODEL = "google/gemini-3.8-flash"
# usado pelo OpenRouter se o escolhido falhar ou sair do ar (também lê imagem)
PORTAL_FALLBACK_MODEL = "anthropic/claude-haiku-5.5"


def load_portal_configs() -> tuple[Config, Config] | None:
    """(texto, imagem) para o agente de entrada; None sem OPENROUTER_API_KEY (o portal edita só à mão)."""
    base = load_config()
    if not base.api_key:
        return None

    def with_model(env: str, default: str) -> Config:
        model = os.environ.get(env, "").strip() or default
        return Config(
            api_key=base.api_key, http_referer=base.http_referer, x_title=base.x_title,
            models=list(dict.fromkeys([model, PORTAL_FALLBACK_MODEL])), provider={}, temperature=0.1,
        )

    return with_model("MODELO_PORTAL", DEFAULT_PORTAL_MODEL), with_model("MODELO_LEITURA_IMAGEM", DEFAULT_VISION_MODEL)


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
        models=build_models(os.environ.get("MODELO_GRATIS", "")),
        provider={"sort": {"by": "throughput", "partition": "none"}},
        temperature=0.7,
        guardrail_enabled=_env_flag("GUARDRAIL_ATIVO"),
        guardrail_model=os.environ.get("GUARDRAIL_MODELO", "").strip() or DEFAULT_GUARDRAIL_MODEL,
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


@dataclass(frozen=True)
class WhatsAppConfig:
    token: str
    phone_number_id: str
    app_secret: str
    verify_token: str
    api_version: str = "v23.0"
    template_lang: str = "pt_BR"


def load_whatsapp_config() -> WhatsAppConfig | None:
    """Configuração da WhatsApp Cloud API; None se nada estiver configurado."""
    load_dotenv()
    values = {
        "token": os.environ.get("WHATSAPP_TOKEN", "").strip(),
        "phone_number_id": os.environ.get("WHATSAPP_PHONE_NUMBER_ID", "").strip(),
        "app_secret": os.environ.get("WHATSAPP_APP_SECRET", "").strip(),
        "verify_token": os.environ.get("WHATSAPP_VERIFY_TOKEN", "").strip(),
    }
    if not any(values.values()):
        return None
    missing = [f"WHATSAPP_{k.upper()}" for k, v in values.items() if not v]
    if missing:
        raise ValueError(f"Configuração do WhatsApp incompleta; falta: {', '.join(missing)}")
    return WhatsAppConfig(
        **values,
        api_version=os.environ.get("WHATSAPP_API_VERSION", "v23.0").strip() or "v23.0",
        template_lang=os.environ.get("WHATSAPP_TEMPLATE_LANG", "pt_BR").strip() or "pt_BR",
    )


@dataclass(frozen=True)
class Settings:
    session_timeout_hours: int = 12
    handoff_hours: int = 24
    rate_limit_per_hour: int = 30
    storage_dir: str = "var"
    enable_demo: bool = False
    test_password: str = ""  # TESTE_SENHA: liga a página de testes /teste
    portal_password: str = ""  # PORTAL_SENHA: liga o portal da loja /portal


def _int_env(name: str, default: int) -> int:
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError as exc:
        raise ValueError(f"{name} deve ser um número inteiro (recebi {raw!r})") from exc
    if value <= 0:
        raise ValueError(f"{name} deve ser maior que zero")
    return value


MIN_TEST_PASSWORD = 8


def load_settings() -> Settings:
    load_dotenv()
    test_password = os.environ.get("TESTE_SENHA", "").strip()
    if test_password and len(test_password) < MIN_TEST_PASSWORD:
        raise ValueError(f"TESTE_SENHA precisa de pelo menos {MIN_TEST_PASSWORD} caracteres")
    portal_password = os.environ.get("PORTAL_SENHA", "").strip()
    if portal_password and len(portal_password) < MIN_TEST_PASSWORD:
        raise ValueError(f"PORTAL_SENHA precisa de pelo menos {MIN_TEST_PASSWORD} caracteres")
    return Settings(
        test_password=test_password,
        portal_password=portal_password,
        session_timeout_hours=_int_env("SESSION_TIMEOUT_HOURS", 12),
        handoff_hours=_int_env("HANDOFF_HOURS", 24),
        rate_limit_per_hour=_int_env("RATE_LIMIT_PER_HOUR", 30),
        storage_dir=os.environ.get("STORAGE_DIR", "").strip() or "var",
        enable_demo=_env_flag("ENABLE_DEMO"),
    )
