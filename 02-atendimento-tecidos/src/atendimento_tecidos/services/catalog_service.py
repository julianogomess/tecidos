from atendimento_tecidos.content import get_content
from atendimento_tecidos.utils.text import normalize

PRODUCTS: list[dict] = get_content().products


def _norm(text: str) -> str:
    return normalize(text).replace("_", " ")


def _contains(field: str, wanted: str) -> bool:
    return _norm(wanted).strip() in _norm(field)


class CatalogService:
    def search(
        self,
        fabric_type: str | None = None,
        color: str | None = None,
        usage: str | None = None,
        max_price: float | None = None,
        marketplace: str | None = None,
        limit: int = 3,
    ) -> list[dict]:
        found = []
        for product in PRODUCTS:
            if fabric_type and not (
                _contains(product["fabricType"], fabric_type)
                or _contains(product["name"], fabric_type)
            ):
                continue
            if color and not _contains(product["color"], color):
                continue
            if usage and not any(_contains(u, usage) for u in product["usages"]):
                continue
            if max_price is not None and max_price > 0 and product["pricePerMeter"] > max_price:
                continue
            if marketplace and not _contains(product["marketplace"], marketplace):
                continue
            found.append(product)
        if not found:
            raise ValueError("Nenhum produto encontrado com esses critérios")
        found.sort(key=lambda p: p["pricePerMeter"])
        return [{**p, "usages": list(p["usages"])} for p in found[:limit]]
