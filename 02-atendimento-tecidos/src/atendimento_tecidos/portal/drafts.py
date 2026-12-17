"""Rascunhos: o que muda no conteúdo, aplicados sobre um snapshot na hora de publicar.

Tipos: produto, pergunta, dado_loja, rede, nota. Ações: novo, altera, remove.
- novo: payload = o item completo (o id é gerado).
- altera: payload = {"changes": {campo: novo}, "before": {campo: valor quando o rascunho foi feito}}.
  Se algum campo de `before` não bate mais com o conteúdo atual, o rascunho vira conflito.
- remove: payload = {"before": item} (só para mostrar o que sai).
"""

import copy
import json
import re

from atendimento_tecidos.content import ONLINE_CHANNELS
from atendimento_tecidos.utils.text import normalize

TYPES = ("produto", "pergunta", "dado_loja", "rede", "nota")
ACTIONS = ("novo", "altera", "remove")

# onde cada tipo fica no snapshot e qual campo identifica o item
_PLACES = {"produto": ("catalogo", "id"), "pergunta": ("faq", "id"), "rede": ("redes", "network"), "nota": ("notas", "id")}

_LABELS = {
    "produto": ("produto novo", "produtos novos", "produto alterado", "produtos alterados", "produto removido", "produtos removidos"),
    "pergunta": ("pergunta nova", "perguntas novas", "pergunta alterada", "perguntas alteradas", "pergunta removida", "perguntas removidas"),
    "rede": ("rede nova", "redes novas", "rede alterada", "redes alteradas", "rede removida", "redes removidas"),
    "nota": ("nota nova", "notas novas", "nota alterada", "notas alteradas", "nota removida", "notas removidas"),
    "dado_loja": ("", "", "dado da loja alterado", "dados da loja alterados", "", ""),
}


def slug(text: str, limit: int = 40) -> str:
    value = re.sub(r"[^a-z0-9]+", "_", normalize(text or "")).strip("_")
    return value[:limit].strip("_") or "item"


def _same(a, b) -> bool:
    return json.dumps(a, sort_keys=True, ensure_ascii=False) == json.dumps(b, sort_keys=True, ensure_ascii=False)


def _blank(value) -> bool:
    return value is None or (isinstance(value, str) and not value.strip()) or value == []


def find_item(snapshot: dict, type: str, key: str | None) -> dict | None:
    if type == "dado_loja":
        return snapshot.get("loja")
    place, field = _PLACES[type]
    for item in snapshot.get(place) or []:
        if str(item.get(field)) == str(key):
            return item
    return None


def merged_item(snapshot: dict, draft: dict) -> dict | None:
    """Como o item fica depois do rascunho (para conferir o que falta e mostrar na revisão)."""
    action, payload = draft["action"], draft["payload"]
    if action == "novo":
        return dict(payload)
    if action == "remove":
        return None
    current = find_item(snapshot, draft["type"], draft.get("target_key")) or {}
    return {**current, **(payload.get("changes") or {})}


def missing_fields(type: str, item: dict | None) -> list[str]:
    """O que falta para o item poder entrar no conteúdo, em palavras do dia a dia."""
    if item is None:
        return []
    missing: list[str] = []

    def need(field: str, label: str) -> None:
        if _blank(item.get(field)):
            missing.append(label)

    if type == "produto":
        need("name", "nome")
        need("category", "categoria")
        need("fabricType", "tipo do tecido")
        offers = item.get("offers")
        if not offers:
            missing.append("onde e por quanto vende")
        for i, offer in enumerate(offers or [], start=1):
            label = f" (oferta {i})" if len(offers) > 1 else ""
            if _blank(offer.get("channel")):
                missing.append(f"onde vende{label}")
            price = offer.get("price")
            if not isinstance(price, (int, float)) or isinstance(price, bool) or price <= 0:
                missing.append(f"preço{label}")
            if _blank(offer.get("unit")):
                missing.append(f"vendido por (metro, quilo...){label}")
            if offer.get("channel") in ONLINE_CHANNELS and _blank(offer.get("url")):
                missing.append(f"link{label}")
    elif type == "pergunta":
        need("question", "pergunta")
        need("answer", "resposta")
    elif type == "nota":
        need("title", "título")
        need("text", "texto")
    elif type == "rede":
        need("network", "rede")
        if item.get("network") != "whatsapp":
            need("handle", "perfil")
            need("url", "link")
        need("description", "descrição")
    elif type == "dado_loja":
        for field, label in (("nome", "nome"), ("horario", "horário"), ("whatsappLink", "link do WhatsApp"),
                             ("whatsappExibicao", "número do WhatsApp")):
            need(field, label)
    return missing


def _new_key(type: str, items: list[dict], payload: dict):
    if type == "produto":
        return max((i["id"] for i in items if isinstance(i.get("id"), int)), default=0) + 1
    if type == "rede":
        return normalize(payload.get("network") or "").strip()
    base = slug(payload.get("question") if type == "pergunta" else payload.get("title"))
    taken = {str(i.get("id")) for i in items}
    key, n = base, 2
    while key in taken:
        key, n = f"{base}_{n}", n + 1
    return key


def _conflicts(current: dict | None, before: dict) -> bool:
    if current is None:
        return True
    return any(not _same(current.get(field), value) for field, value in before.items())


def apply_drafts(snapshot: dict, drafts: list[dict]) -> tuple[dict, list[int], str]:
    """Aplica os rascunhos em ordem. Devolve (novo snapshot, ids em conflito, resumo do que mudou)."""
    result = copy.deepcopy(snapshot)
    result.setdefault("notas", [])
    conflicts: list[int] = []
    counts: dict[tuple[str, str], int] = {}
    for draft in drafts:
        type, action, payload = draft["type"], draft["action"], draft["payload"]
        key = draft.get("target_key")
        if type == "dado_loja":
            if action != "altera" or _conflicts(result.get("loja"), payload.get("before") or {}):
                conflicts.append(draft["id"])
                continue
            result["loja"] = {**result["loja"], **(payload.get("changes") or {})}
        else:
            place, field = _PLACES[type]
            items = result.setdefault(place, [])
            if action == "novo":
                item = copy.deepcopy(payload)
                item[field] = _new_key(type, items, payload)
                if type == "rede" and any(i.get("network") == item["network"] for i in items):
                    conflicts.append(draft["id"])
                    continue
                items.append(item)
            else:
                current = find_item(result, type, key)
                if action == "altera":
                    if _conflicts(current, payload.get("before") or {}):
                        conflicts.append(draft["id"])
                        continue
                    current.update(copy.deepcopy(payload.get("changes") or {}))
                elif action == "remove":
                    if current is None:
                        conflicts.append(draft["id"])
                        continue
                    items.remove(current)
        counts[(type, action)] = counts.get((type, action), 0) + 1
    return result, conflicts, summarize(counts)


def summarize(counts: dict[tuple[str, str], int]) -> str:
    parts = []
    for (type, action), n in counts.items():
        labels = _LABELS[type]
        offset = {"novo": 0, "altera": 2, "remove": 4}[action]
        label = labels[offset] if n == 1 else labels[offset + 1]
        parts.append(f"{n} {label}")
    return ", ".join(parts) or "nenhuma mudança"
