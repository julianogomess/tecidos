import logging

from atendimento_tecidos.graph.nodes.action_result import clean_text, failure_from_exception
from atendimento_tecidos.graph.state import GraphState
from atendimento_tecidos.services.social_media_service import social_links

logger = logging.getLogger(__name__)


def create_social_media_node(service):
    async def social_media(state: GraphState) -> dict:
        logger.info("📱 Fetching social media links...")
        try:
            links = service.get_links(clean_text(state.get("socialNetwork")))
            logger.info("✅ Found %d link(s)", len(links))
            return {"actionSuccess": True, "actionData": links}
        except ValueError as exc:
            logger.info("❌ Social network lookup failed: %s", exc)
            return {
                "actionSuccess": False,
                "actionError": str(exc),
                "actionData": {"availableNetworks": [s["network"] for s in social_links()]},
            }
        except Exception as exc:  # noqa: BLE001
            return failure_from_exception(exc, logger)

    return social_media
