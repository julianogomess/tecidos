from atendimento_tecidos.content import get_content
from atendimento_tecidos.utils.text import normalize

PRODUCTS: list[dict] = get_content().products
# categorias na ordem em que aparecem no catálogo
CATEGORIES: tuple[str, ...] = tuple(dict.fromkeys(p["category"] for p in PRODUCTS))


def _norm(text: str) -> str:
    return normalize(text).replace("_", " ")


def _contains(field: str, wanted: str) -> bool:
    return _norm(wanted).strip() in _norm(field)


class CatalogService:
    def get(self, product_id: int) -> dict:
        for product in PRODUCTS:
            if product["id"] == product_id:
                return {**product, "usages": list(product["usages"])}
        raise ValueError("Produto não encontrado no catálogo")

    def search(
        self,
        fabric_type: str | None = None,
        color: str | None = None,
        usage: str | None = None,
        max_price: float | None = None,
        marketplace: str | None = None,
        category: str | None = None,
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
            if category and _norm(category).strip() != _norm(product["category"]):
                continue
            if max_price is not None and max_price > 0 and product["price"] > max_price:
                continue
            if marketplace and not _contains(product["marketplace"], marketplace):
                continue
            found.append(product)
        if not found:
            raise ValueError("Nenhum produto encontrado com esses critérios")
        found.sort(key=lambda p: p["price"])
        return [{**p, "usages": list(p["usages"])} for p in found[:limit]]
