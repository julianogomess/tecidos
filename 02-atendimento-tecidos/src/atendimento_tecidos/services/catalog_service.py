import copy

from atendimento_tecidos.content import CHANNELS, UNITS, get_content
from atendimento_tecidos.utils.text import normalize

MAX_OFFERS_SHOWN = 3


def products() -> list[dict]:
    return get_content().products


def categories() -> tuple[str, ...]:
    """Categorias na ordem em que aparecem no catálogo."""
    return tuple(dict.fromkeys(p["category"] for p in products()))


def _norm(text: str) -> str:
    return normalize(text).replace("_", " ")


def _contains(field: str, wanted: str) -> bool:
    return _norm(wanted).strip() in _norm(field)


def _match_choice(value: str | None, choices: tuple[str, ...]) -> str | None:
    """'Mercado Livre' -> 'mercado_livre', 'kg' fica de fora (o classificador já normaliza)."""
    if not value:
        return None
    wanted = _norm(value).strip()
    for choice in choices:
        if _norm(choice) == wanted:
            return choice
    return value


def _with_min_price(product: dict, offers: list[dict]) -> dict:
    ordered = sorted(offers, key=lambda o: o["price"])
    result = copy.deepcopy(product)
    result["offers"] = copy.deepcopy(ordered[:MAX_OFFERS_SHOWN])
    result["minPrice"] = ordered[0]["price"]
    return result


class CatalogService:
    def get(self, product_id: int) -> dict:
        for product in products():
            if product["id"] == product_id:
                result = _with_min_price(product, product["offers"])
                result["offers"] = copy.deepcopy(sorted(product["offers"], key=lambda o: o["price"]))
                return result
        raise ValueError("Produto não encontrado no catálogo")

    def search(
        self,
        fabric_type: str | None = None,
        color: str | None = None,
        usage: str | None = None,
        max_price: float | None = None,
        channel: str | None = None,
        unit: str | None = None,
        category: str | None = None,
        limit: int = 3,
    ) -> list[dict]:
        channel = _match_choice(channel, CHANNELS)
        unit = _match_choice(unit, UNITS)
        found = []
        for product in products():
            if fabric_type and not (
                _contains(product["fabricType"], fabric_type) or _contains(product["name"], fabric_type)
            ):
                continue
            if color and not any(_contains(c, color) for c in product["colors"]):
                continue
            if usage and not any(_contains(u, usage) for u in product["usages"]):
                continue
            if category and _norm(category).strip() != _norm(product["category"]):
                continue
            offers = [
                o for o in product["offers"]
                if (not channel or o["channel"] == channel)
                and (not unit or o["unit"] == unit)
                # preço máximo sem unidade vale para qualquer oferta; com unidade, só para as daquela
                # unidade (nunca compara preço por quilo com preço por metro)
                and (max_price is None or max_price <= 0 or o["price"] <= max_price)
            ]
            if offers:
                found.append(_with_min_price(product, offers))
        if not found:
            raise ValueError("Nenhum produto encontrado com esses critérios")
        found.sort(key=lambda p: p["minPrice"])
        return found[:limit]
