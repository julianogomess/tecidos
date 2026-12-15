"""Conteúdo da loja (dados, catálogo, FAQ e redes) lido de arquivos JSON.

A pasta vem de CONTENT_DIR; sem ela, usa `content_default/` (a loja fictícia).
Valide uma pasta com: python -m atendimento_tecidos.content validar <pasta>
"""

import json
import os
import sys
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

DEFAULT_CONTENT_DIR = Path(__file__).resolve().parent / "content_default"
MARKETPLACES = ("mercado_livre", "shopee")
# tecido vendido por metro ou peça pronta vendida por unidade
UNITS = ("metro", "peça")

# emailPrivacidade é opcional: sem ele, a página de privacidade indica o WhatsApp
_STORE_FIELDS = ("nome", "horario", "whatsappLink", "whatsappExibicao")
_PRODUCT_FIELDS = ("id", "name", "category", "fabricType", "color", "usages", "price", "marketplace", "url")
_FAQ_FIELDS = ("id", "question", "answer")
_SOCIAL_FIELDS = ("network", "handle", "url", "description")


@dataclass(frozen=True)
class Content:
    store: dict
    products: list[dict]
    faq: list[dict]
    social: list[dict]


def _read(directory: Path, filename: str, errors: list[str]):
    path = directory / filename
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        errors.append(f"{filename}: arquivo não encontrado em {directory}")
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        errors.append(f"{filename}: JSON inválido ({exc})")
    return None


def _missing(filename: str, label: str, item, fields, errors: list[str]) -> None:
    if not isinstance(item, dict):
        errors.append(f"{filename}, {label}: deveria ser um objeto")
        return
    for field in fields:
        value = item.get(field)
        if value is None or (isinstance(value, str) and not value.strip()):
            errors.append(f"{filename}, {label}: falta {field}")


def _list(filename: str, data, errors: list[str]) -> list:
    if data is None:
        return []
    if not isinstance(data, list) or not data:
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


def _check(directory: Path) -> tuple[Content | None, list[str]]:
    errors: list[str] = []
    store = _read(directory, "loja.json", errors)
    products = _list("catalogo.json", _read(directory, "catalogo.json", errors), errors)
    faq = _list("faq.json", _read(directory, "faq.json", errors), errors)
    social = _list("redes.json", _read(directory, "redes.json", errors), errors)

    if store is not None:
        _missing("loja.json", "loja", store, _STORE_FIELDS, errors)
        email = store.get("emailPrivacidade") if isinstance(store, dict) else None
        if email is not None and not isinstance(email, str):
            errors.append("loja.json, loja: emailPrivacidade deve ser um texto")

    for i, p in enumerate(products, start=1):
        label = f"item {i}"
        _missing("catalogo.json", label, p, _PRODUCT_FIELDS, errors)
        if not isinstance(p, dict):
            continue
        price = p.get("price")
        if price is not None and (not isinstance(price, (int, float)) or isinstance(price, bool) or price <= 0):
            errors.append(f"catalogo.json, {label}: price deve ser um número maior que zero")
        if p.get("unit", "metro") not in UNITS:
            errors.append(f"catalogo.json, {label}: unit deve ser metro ou peça")
        if p.get("marketplace") is not None and p.get("marketplace") not in MARKETPLACES:
            errors.append(f"catalogo.json, {label}: marketplace deve ser mercado_livre ou shopee")
        usages = p.get("usages")
        if usages is not None and (not isinstance(usages, list) or not all(isinstance(u, str) for u in usages)):
            errors.append(f"catalogo.json, {label}: usages deve ser uma lista de textos")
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

    if errors:
        return None, errors
    social = [
        {**s, "handle": store["whatsappExibicao"], "url": store["whatsappLink"]}
        if s["network"] == "whatsapp" else dict(s)
        for s in social
    ]
    store = {**store, "emailPrivacidade": (store.get("emailPrivacidade") or "").strip()}
    products = [{"unit": "metro", **p} for p in products]
    return Content(store=store, products=products, faq=faq, social=social), []


def validate_content(directory: Path) -> list[str]:
    return _check(Path(directory))[1]


def load_content(directory: Path) -> Content:
    data, errors = _check(Path(directory))
    if errors:
        raise ValueError("Conteúdo da loja inválido:\n- " + "\n- ".join(errors))
    return data  # type: ignore[return-value]


@lru_cache(maxsize=1)
def get_content() -> Content:
    directory = os.environ.get("CONTENT_DIR")
    return load_content(Path(directory) if directory else DEFAULT_CONTENT_DIR)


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
    print("Conteúdo válido.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
