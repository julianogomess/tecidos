import logging

from atendimento_tecidos.graph.nodes.action_result import clean_text, failure_from_exception
from atendimento_tecidos.graph.state import GraphState

logger = logging.getLogger(__name__)


def _clean_price(value) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return value if value > 0 else None


def create_product_recommendation_node(service):
    async def product_recommendation(state: GraphState) -> dict:
        logger.info("🧵 Searching catalog recommendations...")
        try:
            products = service.search(
                fabric_type=clean_text(state.get("fabricType")),
                color=clean_text(state.get("color")),
                usage=clean_text(state.get("usage")),
                max_price=_clean_price(state.get("maxPrice")),
                marketplace=clean_text(state.get("marketplace")),
                category=clean_text(state.get("category")),
            )
            logger.info("✅ Found %d product(s)", len(products))
            return {"actionSuccess": True, "actionData": products}
        except Exception as exc:  # noqa: BLE001
            return failure_from_exception(exc, logger)

    return product_recommendation
