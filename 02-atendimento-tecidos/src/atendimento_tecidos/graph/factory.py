from atendimento_tecidos.config import load_config
from atendimento_tecidos.graph.graph import build_conversation_graph
from atendimento_tecidos.services.catalog_service import CatalogService
from atendimento_tecidos.services.faq_service import FaqService
from atendimento_tecidos.services.openrouter_service import OpenRouterService
from atendimento_tecidos.services.social_media_service import SocialMediaService
from atendimento_tecidos.services.support_service import SupportService


def _new_services(store=None, staff: list[dict] | None = None) -> tuple:
    return CatalogService(), FaqService(), SocialMediaService(), SupportService(store=store, staff=staff)


def build_graph(checkpointer=None, store=None, staff: list[dict] | None = None):
    llm_client = OpenRouterService(load_config())
    return build_conversation_graph(
        llm_client, *_new_services(store, staff), checkpointer=checkpointer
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
    return build_conversation_graph(OpenRouterService(load_config()), *_get_shared_services())
