"""Casa o que o agente leu com o conteúdo publicado: novo ou altera, o que muda e o que falta.

Determinístico (sem modelo): o agente sugere `existingKey`, mas o casamento confere pelo link e pelo
nome, e um "altera" só leva os campos que de fato mudam (com o valor de antes, para detectar conflito).
"""

import json

from atendimento_tecidos.content import ONLINE_CHANNELS
from atendimento_tecidos.ingest.schemas import DraftItem
from atendimento_tecidos.portal.drafts import find_item, merged_item, missing_fields
from atendimento_tecidos.utils.text import normalize


def _norm(text: str | None) -> str:
    return " ".join(normalize(text or "").split())


def _same(a, b) -> bool:
    return json.dumps(a, sort_keys=True, ensure_ascii=False) == json.dumps(b, sort_keys=True, ensure_ascii=False)


def _offer(o) -> dict:
    offer = {"channel": o.channel, "price": o.price, "unit": o.unit, "mode": o.mode or "varejo"}
    if o.minQuantity and o.minQuantity.strip():
        offer["minQuantity"] = o.minQuantity.strip()
    if o.channel in ONLINE_CHANNELS and o.url and o.url.strip():
        offer["url"] = o.url.strip()
    return offer


def _product_payload(item: DraftItem) -> dict:
    p = item.produto
    return {
        "name": (p.name or item.title or "").strip(),
        "category": (p.category or "").strip(),
        "fabricType": (p.fabricType or "").strip().lower(),
        "colors": [c.strip() for c in p.colors if c.strip()],
        "usages": [u.strip() for u in p.usages if u.strip()],
        "attributes": {a.name.strip(): a.value.strip() for a in p.attributes if a.name.strip() and a.value.strip()},
        "notes": (p.notes or "").strip(),
        "offers": [_offer(o) for o in p.offers],
    }


def _find_product(snapshot: dict, item: DraftItem, payload: dict) -> dict | None:
    products = snapshot.get("catalogo") or []
    if item.existingKey and str(item.existingKey).strip().isdigit():
        found = find_item(snapshot, "produto", str(int(item.existingKey)))
        if found is not None:
            return found
    urls = {o["url"] for o in payload["offers"] if o.get("url")}
    for product in products:
        if urls & {o.get("url") for o in product.get("offers", []) if o.get("url")}:
            return product
    name = _norm(payload["name"])
    if name:
        for product in products:
            if _norm(product["name"]) == name:
                return product
    return None


def merge_offers(current: list[dict], new: list[dict]) -> list[dict]:
    """Oferta do mesmo canal, unidade e modo é substituída; as outras são acrescentadas."""
    merged = [dict(o) for o in current]
    for offer in new:
        same = next(
            (i for i, o in enumerate(merged)
             if (o.get("channel"), o.get("unit"), o.get("mode", "varejo")) == (offer.get("channel"), offer.get("unit"), offer.get("mode", "varejo"))
             and offer.get("channel") is not None),
            None,
        )
        if same is None:
            merged.append(offer)
        else:
            # mantém o que a oferta atual tem e o material não trouxe (ex.: o link)
            merged[same] = {**merged[same], **{k: v for k, v in offer.items() if v is not None}}
    return merged


def _changes(current: dict, proposed: dict) -> dict:
    return {k: v for k, v in proposed.items() if not _same(current.get(k), v)}


def _product_draft(snapshot: dict, item: DraftItem) -> dict | None:
    payload = _product_payload(item)
    current = _find_product(snapshot, item, payload)
    if current is None:
        return {"type": "produto", "action": "novo", "target_key": None, "payload": payload}
    proposed = {
        "offers": merge_offers(current.get("offers", []), payload["offers"]),
        "colors": list(dict.fromkeys([*current.get("colors", []), *payload["colors"]])),
        "usages": list(dict.fromkeys([*current.get("usages", []), *payload["usages"]])),
        "attributes": {**current.get("attributes", {}), **payload["attributes"]},
    }
    if payload["notes"]:
        proposed["notes"] = payload["notes"]
    for field in ("category", "fabricType"):
        if payload[field] and not current.get(field):
            proposed[field] = payload[field]
    changes = _changes(current, proposed)
    if not changes:
        return None
    return {
        "type": "produto", "action": "altera", "target_key": str(current["id"]),
        "payload": {"changes": changes, "before": {k: current.get(k) for k in changes}},
    }


def _keyed_draft(snapshot: dict, type: str, key: str | None, proposed: dict, match_field: str, match_value: str) -> dict | None:
    current = find_item(snapshot, type, key) if key else None
    if current is None:
        place = {"pergunta": "faq", "nota": "notas", "rede": "redes"}[type]
        current = next(
            (i for i in snapshot.get(place) or [] if _norm(i.get(match_field)) == _norm(match_value)), None,
        )
    if current is None:
        return {"type": type, "action": "novo", "target_key": None, "payload": proposed}
    changes = _changes(current, {k: v for k, v in proposed.items() if v})
    if not changes:
        return None
    target = current["network"] if type == "rede" else str(current["id"])
    return {
        "type": type, "action": "altera", "target_key": target,
        "payload": {"changes": changes, "before": {k: current.get(k) for k in changes}},
    }


def to_draft(snapshot: dict, item: DraftItem) -> dict | None:
    """Rascunho para o item lido, ou None quando ele não muda nada (ou veio vazio)."""
    if item.kind == "produto" and item.produto:
        draft = _product_draft(snapshot, item)
    elif item.kind == "pergunta" and item.pergunta:
        proposed = {"question": item.pergunta.question.strip(), "answer": item.pergunta.answer.strip()}
        draft = _keyed_draft(snapshot, "pergunta", item.existingKey, proposed, "question", proposed["question"])
    elif item.kind == "nota" and item.nota:
        proposed = {"title": item.nota.title.strip(), "text": item.nota.text.strip()}
        draft = _keyed_draft(snapshot, "nota", item.existingKey, proposed, "title", proposed["title"])
    elif item.kind == "rede" and item.rede:
        r = item.rede
        proposed = {
            "network": _norm(r.network), "handle": (r.handle or "").strip(), "url": (r.url or "").strip(),
            "description": (r.description or "").strip(),
        }
        draft = _keyed_draft(snapshot, "rede", proposed["network"], proposed, "network", proposed["network"])
    elif item.kind == "dado_loja" and item.loja:
        store = snapshot.get("loja") or {}
        proposed = {k: v.strip() for k, v in item.loja.model_dump().items() if isinstance(v, str) and v.strip()}
        changes = _changes(store, proposed)
        if not changes:
            return None
        draft = {
            "type": "dado_loja", "action": "altera", "target_key": "loja",
            "payload": {"changes": changes, "before": {k: store.get(k) for k in changes}},
        }
    else:
        return None
    if draft is None:
        return None
    draft["missing"] = missing_fields(draft["type"], merged_item(snapshot, draft))
    draft["title"] = (item.title or "").strip()[:120]
    draft["reason"] = (item.reason or "").strip()[:300]
    return draft
