from atendimento_tecidos.config import Config, load_config
from atendimento_tecidos.graph.graph import build_conversation_graph
from atendimento_tecidos.services.catalog_service import CatalogService
from atendimento_tecidos.services.faq_service import FaqService
from atendimento_tecidos.services.guardrail_service import GuardrailService
from atendimento_tecidos.services.openrouter_service import OpenRouterService
from atendimento_tecidos.services.social_media_service import SocialMediaService
from atendimento_tecidos.services.support_service import SupportService


def _new_services(store=None, staff: list[dict] | None = None) -> tuple:
    return CatalogService(), FaqService(), SocialMediaService(), SupportService(store=store, staff=staff)


def _guardrail(config: Config) -> GuardrailService | None:
    """Validador de prompt injection só existe com GUARDRAIL_ATIVO ligado."""
    return GuardrailService(config) if config.guardrail_enabled else None


def build_graph(checkpointer=None, store=None, staff: list[dict] | None = None, knowledge=None):
    config = load_config()
    return build_conversation_graph(
        OpenRouterService(config), *_new_services(store, staff),
        checkpointer=checkpointer, guardrail=_guardrail(config), knowledge=knowledge,
    )


_shared_services: tuple | None = None


def _get_shared_services() -> tuple:
    global _shared_services
    if _shared_services is None:
        _shared_services = _new_services()
    return _shared_services


def graph():
    """Entry point for langgraph.json: a factory, so importing builds nothing.

    The dev server calls this on every run; all runs share one set of services
    so the support protocol counter keeps advancing between runs.
    """
    config = load_config()
    return build_conversation_graph(
        OpenRouterService(config), *_get_shared_services(), guardrail=_guardrail(config)
    )
