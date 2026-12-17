import logging

from atendimento_tecidos.graph.nodes.action_result import clean_text, failure_from_exception
from atendimento_tecidos.graph.state import GraphState

logger = logging.getLogger(__name__)


def _clean_price(value) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return value if value > 0 else None


# o que o identifyIntent precisa para entender "quero o segundo" / "esse da Shopee"
_SHOWN_FIELDS = ("id", "name", "fabricType", "colors")
_SHOWN_OFFER_FIELDS = ("channel", "price", "unit", "mode")


def shown(products: list[dict]) -> list[dict]:
    return [
        {
            **{k: p.get(k) for k in _SHOWN_FIELDS},
            "offers": [{k: o.get(k) for k in _SHOWN_OFFER_FIELDS} for o in p.get("offers", [])],
        }
        for p in products
    ]


def create_product_recommendation_node(service):
    async def product_recommendation(state: GraphState) -> dict:
        logger.info("🧵 Searching catalog recommendations...")
        try:
            product_id = state.get("productId")
            if isinstance(product_id, int) and not isinstance(product_id, bool):
                products = [service.get(product_id)]
                logger.info("✅ Product %s selected", product_id)
                return {"actionSuccess": True, "actionData": products, "lastShownProducts": shown(products)}
            products = service.search(
                fabric_type=clean_text(state.get("fabricType")),
                color=clean_text(state.get("color")),
                usage=clean_text(state.get("usage")),
                max_price=_clean_price(state.get("maxPrice")),
                channel=clean_text(state.get("channel")),
                unit=clean_text(state.get("unit")),
                category=clean_text(state.get("category")),
            )
            logger.info("✅ Found %d product(s)", len(products))
            return {"actionSuccess": True, "actionData": products, "lastShownProducts": shown(products)}
        except Exception as exc:  # noqa: BLE001
            return failure_from_exception(exc, logger)

    return product_recommendation
