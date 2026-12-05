from atendimento_tecidos.utils.text import normalize

PRODUCTS: list[dict] = [
    {"id": 1, "name": "Tricoline Floral Azul", "fabricType": "tricoline", "color": "Azul",
     "usages": ["vestidos", "camisas", "patchwork"], "pricePerMeter": 18.9,
     "marketplace": "mercado_livre", "url": "https://www.mercadolivre.com.br/exemplo/tricoline-floral-azul"},
    {"id": 2, "name": "Linho Misto Natural", "fabricType": "linho", "color": "Bege",
     "usages": ["decoração", "cortinas", "toalhas de mesa"], "pricePerMeter": 49.9,
     "marketplace": "shopee", "url": "https://shopee.com.br/exemplo/linho-misto-natural"},
    {"id": 3, "name": "Viscose Lisa Verde Esmeralda", "fabricType": "viscose", "color": "Verde",
     "usages": ["vestidos", "blusas"], "pricePerMeter": 27.5,
     "marketplace": "mercado_livre", "url": "https://www.mercadolivre.com.br/exemplo/viscose-lisa-verde"},
    {"id": 4, "name": "Malha Algodão Mescla", "fabricType": "malha", "color": "Cinza",
     "usages": ["roupas infantis", "camisetas", "uniformes"], "pricePerMeter": 34.0,
     "marketplace": "shopee", "url": "https://shopee.com.br/exemplo/malha-algodao-mescla"},
    {"id": 5, "name": "Jeans Stretch Azul Escuro", "fabricType": "jeans", "color": "Azul",
     "usages": ["calças", "jaquetas"], "pricePerMeter": 42.9,
     "marketplace": "mercado_livre", "url": "https://www.mercadolivre.com.br/exemplo/jeans-stretch-azul-escuro"},
    {"id": 6, "name": "Cetim Liso Vermelho", "fabricType": "cetim", "color": "Vermelho",
     "usages": ["vestidos", "artesanato", "decoração"], "pricePerMeter": 23.9,
     "marketplace": "shopee", "url": "https://shopee.com.br/exemplo/cetim-liso-vermelho"},
    {"id": 7, "name": "Oxford Liso Branco", "fabricType": "oxford", "color": "Branco",
     "usages": ["toalhas de mesa", "uniformes", "camisas"], "pricePerMeter": 21.5,
     "marketplace": "mercado_livre", "url": "https://www.mercadolivre.com.br/exemplo/oxford-liso-branco"},
    {"id": 8, "name": "Algodão Cru Natural", "fabricType": "algodão cru", "color": "Cru",
     "usages": ["artesanato", "decoração", "patchwork"], "pricePerMeter": 12.9,
     "marketplace": "shopee", "url": "https://shopee.com.br/exemplo/algodao-cru-natural"},
    {"id": 9, "name": "Tricoline Xadrez Rosa", "fabricType": "tricoline", "color": "Rosa",
     "usages": ["roupas infantis", "camisas", "patchwork"], "pricePerMeter": 19.9,
     "marketplace": "shopee", "url": "https://shopee.com.br/exemplo/tricoline-xadrez-rosa"},
    {"id": 10, "name": "Linho Rústico Mostarda", "fabricType": "linho", "color": "Amarelo",
     "usages": ["cortinas", "almofadas", "decoração"], "pricePerMeter": 56.0,
     "marketplace": "mercado_livre", "url": "https://www.mercadolivre.com.br/exemplo/linho-rustico-mostarda"},
    {"id": 11, "name": "Crepe Liso Preto", "fabricType": "crepe", "color": "Preto",
     "usages": ["vestidos", "uniformes", "saias"], "pricePerMeter": 29.9,
     "marketplace": "shopee", "url": "https://shopee.com.br/exemplo/crepe-liso-preto"},
    {"id": 12, "name": "Veludo Molhado Marsala", "fabricType": "veludo", "color": "Vinho",
     "usages": ["decoração", "almofadas", "estofados"], "pricePerMeter": 89.9,
     "marketplace": "mercado_livre", "url": "https://www.mercadolivre.com.br/exemplo/veludo-molhado-marsala"},
]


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
