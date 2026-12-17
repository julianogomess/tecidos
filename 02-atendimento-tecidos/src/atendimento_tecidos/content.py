"""Conteúdo da loja (dados, catálogo, FAQ, redes e notas).

Na primeira subida, o conteúdo vem dos arquivos JSON de CONTENT_DIR (sem ela, de `content_default/`,
a loja fictícia); depois disso a fonte da verdade são as versões publicadas pelo portal, guardadas no
banco. O conteúdo atual fica em memória: `get_content()` devolve a versão vigente e `set_content()`
troca o objeto inteiro de uma vez (quem já pegou a versão anterior continua com ela até o fim do turno).

Valide uma pasta com: python -m atendimento_tecidos.content validar <pasta>
"""

import json
import os
import sys
from dataclasses import dataclass, field
from pathlib import Path

DEFAULT_CONTENT_DIR = Path(__file__).resolve().parent / "content_default"

# onde o produto é vendido; os canais online exigem link
CHANNELS = ("loja", "shopee", "mercado_livre", "whatsapp")
ONLINE_CHANNELS = ("shopee", "mercado_livre")
CHANNEL_NAMES = {"loja": "Loja física", "shopee": "Shopee", "mercado_livre": "Mercado Livre", "whatsapp": "WhatsApp"}
# como o preço é cobrado
UNITS = ("metro", "quilo", "peça", "rolo", "unidade")
MODES = ("varejo", "atacado")
# formato antigo do catálogo: uma oferta só, com marketplace (aceito na leitura e convertido)
MARKETPLACES = ("mercado_livre", "shopee")

FILES = {"loja": "loja.json", "catalogo": "catalogo.json", "faq": "faq.json", "redes": "redes.json"}
NOTES_FILE = "notas.json"  # opcional

# emailPrivacidade é opcional: sem ele, a página de privacidade indica o WhatsApp
_STORE_FIELDS = ("nome", "horario", "whatsappLink", "whatsappExibicao")
_PRODUCT_FIELDS = ("id", "name", "category", "fabricType")
_LEGACY_PRODUCT_FIELDS = ("id", "name", "category", "fabricType", "color", "usages", "price", "marketplace", "url")
_OFFER_FIELDS = ("channel", "price", "unit")
_FAQ_FIELDS = ("id", "question", "answer")
_SOCIAL_FIELDS = ("network", "handle", "url", "description")
_NOTE_FIELDS = ("id", "title", "text")


@dataclass(frozen=True)
class Content:
    store: dict
    products: list[dict]
    faq: list[dict]
    social: list[dict]
    notes: list[dict] = field(default_factory=list)


def is_legacy_product(product: dict) -> bool:
    return isinstance(product, dict) and "offers" not in product


def normalize_product(product: dict) -> dict:
    """Produto no formato com ofertas; o formato antigo (price/unit/marketplace/url/color) vira uma oferta."""
    if not is_legacy_product(product):
        return {
            "colors": [], "usages": [], "attributes": {}, "notes": "",
            **product,
            "offers": [{"mode": "varejo", **o} if isinstance(o, dict) else o for o in product.get("offers") or []],
        }
    legacy = dict(product)
    offer = {
        "channel": legacy.pop("marketplace", None),
        "price": legacy.pop("price", None),
        "unit": legacy.pop("unit", "metro"),
        "mode": "varejo",
        "url": legacy.pop("url", None),
    }
    color = legacy.pop("color", None)
    return {
        "attributes": {}, "notes": "",
        **legacy,
        "colors": [color] if color else [],
        "usages": legacy.get("usages") or [],
        "offers": [offer],
    }


def _blank(value) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def _missing(filename: str, label: str, item, fields, errors: list[str]) -> bool:
    if not isinstance(item, dict):
        errors.append(f"{filename}, {label}: deveria ser um objeto")
        return False
    for name in fields:
        if _blank(item.get(name)):
            errors.append(f"{filename}, {label}: falta {name}")
    return True


def _list(filename: str, data, errors: list[str], *, allow_empty: bool = False) -> list:
    if data is None:
        return []
    if not isinstance(data, list) or (not data and not allow_empty):
        errors.append(f"{filename}: deveria ser uma lista com pelo menos um item")
        return []
    return data


def _duplicates(filename: str, items: list, key: str, errors: list[str]) -> None:
    seen = set()
    for item in items:
        value = item.get(key) if isinstance(item, dict) else None
        if value is None:
            continue
        if value in seen:
            errors.append(f"{filename}: {key} repetido ({value})")
        seen.add(value)


def _is_number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _check_offer(label: str, offer, errors: list[str]) -> None:
    f = "catalogo.json"
    if not _missing(f, label, offer, _OFFER_FIELDS, errors):
        return
    price = offer.get("price")
    if price is not None and (not _is_number(price) or price <= 0):
        errors.append(f"{f}, {label}: price deve ser um número maior que zero")
    channel = offer.get("channel")
    if channel is not None and channel not in CHANNELS:
        errors.append(f"{f}, {label}: channel deve ser um destes: {', '.join(CHANNELS)}")
    if offer.get("unit") is not None and offer.get("unit") not in UNITS:
        errors.append(f"{f}, {label}: unit deve ser um destes: {', '.join(UNITS)}")
    if offer.get("mode", "varejo") not in MODES:
        errors.append(f"{f}, {label}: mode deve ser varejo ou atacado")
    url = offer.get("url")
    if channel in ONLINE_CHANNELS and _blank(url):
        errors.append(f"{f}, {label}: falta url")
    if channel in CHANNELS and channel not in ONLINE_CHANNELS and not _blank(url):
        errors.append(f"{f}, {label}: url só vale para Shopee e Mercado Livre")
    for optional in ("minQuantity", "notes"):
        if offer.get(optional) is not None and not isinstance(offer.get(optional), str):
            errors.append(f"{f}, {label}: {optional} deve ser um texto")


def _check_product(i: int, product, errors: list[str]) -> None:
    f, label = "catalogo.json", f"item {i}"
    legacy = is_legacy_product(product)
    if not _missing(f, label, product, _LEGACY_PRODUCT_FIELDS if legacy else _PRODUCT_FIELDS, errors):
        return
    if legacy:
        # mensagens do formato antigo continuam falando dos campos antigos
        price = product.get("price")
        if price is not None and (not _is_number(price) or price <= 0):
            errors.append(f"{f}, {label}: price deve ser um número maior que zero")
        if product.get("unit", "metro") not in UNITS:
            errors.append(f"{f}, {label}: unit deve ser um destes: {', '.join(UNITS)}")
        if product.get("marketplace") is not None and product.get("marketplace") not in MARKETPLACES:
            errors.append(f"{f}, {label}: marketplace deve ser mercado_livre ou shopee")
    else:
        offers = product.get("offers")
        if not isinstance(offers, list) or not offers:
            errors.append(f"{f}, {label}: precisa de pelo menos uma oferta (onde e por quanto vende)")
        else:
            for j, offer in enumerate(offers, start=1):
                _check_offer(f"{label}, oferta {j}", offer, errors)
        colors = product.get("colors")
        if colors is not None and (not isinstance(colors, list) or not all(isinstance(c, str) for c in colors)):
            errors.append(f"{f}, {label}: colors deve ser uma lista de textos")
        attributes = product.get("attributes")
        if attributes is not None and (
            not isinstance(attributes, dict) or not all(isinstance(v, str) for v in attributes.values())
        ):
            errors.append(f"{f}, {label}: attributes deve ter nomes e valores em texto")
    usages = product.get("usages")
    if usages is not None and (not isinstance(usages, list) or not all(isinstance(u, str) for u in usages)):
        errors.append(f"{f}, {label}: usages deve ser uma lista de textos")
    pid = product.get("id")
    if pid is not None and (not isinstance(pid, int) or isinstance(pid, bool)):
        errors.append(f"{f}, {label}: id deve ser um número inteiro")


def content_from_dict(data: dict) -> tuple[Content | None, list[str]]:
    """Valida e monta o conteúdo a partir de um snapshot {loja, catalogo, faq, redes, notas}."""
    errors: list[str] = []
    if not isinstance(data, dict):
        return None, ["conteúdo deveria ser um objeto"]
    store = data.get("loja")
    products = _list("catalogo.json", data.get("catalogo"), errors)
    faq = _list("faq.json", data.get("faq"), errors)
    social = _list("redes.json", data.get("redes"), errors)
    notes = _list(NOTES_FILE, data.get("notas"), errors, allow_empty=True)

    if store is not None:
        _missing("loja.json", "loja", store, _STORE_FIELDS, errors)
        email = store.get("emailPrivacidade") if isinstance(store, dict) else None
        if email is not None and not isinstance(email, str):
            errors.append("loja.json, loja: emailPrivacidade deve ser um texto")
    else:
        errors.append("loja.json: faltam os dados da loja")

    for i, p in enumerate(products, start=1):
        _check_product(i, p, errors)
    _duplicates("catalogo.json", products, "id", errors)

    for i, f in enumerate(faq, start=1):
        _missing("faq.json", f"item {i}", f, _FAQ_FIELDS, errors)
    _duplicates("faq.json", faq, "id", errors)

    for i, s in enumerate(social, start=1):
        # o WhatsApp usa o link e o número de loja.json (fonte única)
        is_whatsapp = isinstance(s, dict) and s.get("network") == "whatsapp"
        fields = ("network", "description") if is_whatsapp else _SOCIAL_FIELDS
        _missing("redes.json", f"item {i}", s, fields, errors)
    _duplicates("redes.json", social, "network", errors)

    for i, n in enumerate(notes, start=1):
        _missing(NOTES_FILE, f"item {i}", n, _NOTE_FIELDS, errors)
    _duplicates(NOTES_FILE, notes, "id", errors)

    if errors:
        return None, errors
    social = [
        {**s, "handle": store["whatsappExibicao"], "url": store["whatsappLink"]}
        if s["network"] == "whatsapp" else dict(s)
        for s in social
    ]
    store = {**store, "emailPrivacidade": (store.get("emailPrivacidade") or "").strip()}
    products = [normalize_product(p) for p in products]
    return Content(
        store=store, products=products, faq=[dict(f) for f in faq], social=social,
        notes=[dict(n) for n in notes],
    ), []


def content_to_dict(content: Content) -> dict:
    """Snapshot do conteúdo, no formato guardado nas versões e exportado pelo portal."""
    social = [
        {k: v for k, v in s.items() if k in ("network", "description")} if s["network"] == "whatsapp" else dict(s)
        for s in content.social
    ]
    return json.loads(json.dumps({
        "loja": content.store,
        "catalogo": content.products,
        "faq": content.faq,
        "redes": social,
        "notas": content.notes,
    }, ensure_ascii=False))


def _read(directory: Path, filename: str, errors: list[str], *, optional: bool = False):
    path = directory / filename
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        if not optional:
            errors.append(f"{filename}: arquivo não encontrado em {directory}")
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        errors.append(f"{filename}: JSON inválido ({exc})")
    return None


def _check(directory: Path) -> tuple[Content | None, list[str]]:
    errors: list[str] = []
    data = {key: _read(directory, filename, errors) for key, filename in FILES.items()}
    data["notas"] = _read(directory, NOTES_FILE, errors, optional=True)
    content, more = content_from_dict(data)
    errors.extend(e for e in more if e != "loja.json: faltam os dados da loja")
    if errors:
        return None, errors
    return content, []


def validate_content(directory: Path) -> list[str]:
    return _check(Path(directory))[1]


def legacy_products(directory: Path) -> int:
    """Quantos produtos de catalogo.json ainda estão no formato antigo (uma oferta só)."""
    data = _read(Path(directory), FILES["catalogo"], [])
    return sum(1 for p in data if is_legacy_product(p)) if isinstance(data, list) else 0


def load_content(directory: Path) -> Content:
    data, errors = _check(Path(directory))
    if errors:
        raise ValueError("Conteúdo da loja inválido:\n- " + "\n- ".join(errors))
    return data  # type: ignore[return-value]


def content_dir() -> Path:
    directory = os.environ.get("CONTENT_DIR")
    return Path(directory) if directory else DEFAULT_CONTENT_DIR


_current: Content | None = None
_version = 0
# muda sempre que o objeto em memória muda (inclusive em testes): chave para caches derivados
_generation = 0


def get_content() -> Content:
    """A versão do conteúdo em vigor; sem nenhuma publicada, lê os arquivos de CONTENT_DIR."""
    global _current, _generation
    if _current is None:
        _current = load_content(content_dir())
        _generation += 1
    return _current


def set_content(content: Content, version: int) -> None:
    """Troca o conteúdo em vigor (o objeto inteiro de uma vez)."""
    global _current, _version, _generation
    _current = content
    _version = version
    _generation += 1


def content_version() -> int:
    """Número da versão em vigor (0 = lida dos arquivos); muda a cada set_content."""
    get_content()
    return _version


def content_generation() -> int:
    """Identifica o objeto de conteúdo em memória: muda a cada troca (para invalidar caches)."""
    get_content()
    return _generation


def reset_content() -> None:
    """Esquece o conteúdo em memória: o próximo get_content() relê os arquivos (usado nos testes)."""
    global _current, _version
    _current = None
    _version = 0


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 2 or args[0] != "validar":
        print("Uso: python -m atendimento_tecidos.content validar <pasta>")
        return 2
    errors = validate_content(Path(args[1]))
    if errors:
        print("Encontrei problemas no conteúdo:")
        for error in errors:
            print(f"- {error}")
        return 1
    legacy = legacy_products(Path(args[1]))
    if legacy:
        print(
            f"Aviso: {legacy} produto(s) no formato antigo (price/marketplace/url); "
            "cada um vira um produto com uma oferta."
        )
    print("Conteúdo válido.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
