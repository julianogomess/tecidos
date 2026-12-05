"""Cenários de demonstração (usados pelo teste e2e, pela API e pela página).

Cada cenário: {"id", "title", "question", "expectedIntent", "checks": [...]}.
Cada check: {"label": texto pt-BR, "path": ..., "op": ..., "value": ...}.

Caminhos (path) sobre o corpo da resposta de /chat:
  "intent", "actionSuccess", "actionData.protocol", "actionData.id" -> navegação por ".";
  "actionData[*].pricePerMeter" -> lista com o campo de cada item de actionData;
  "lastMessage" -> conteúdo da última mensagem de "messages".
Um caminho ausente resolve para None (o check reprova, nunca levanta erro).

Operações (op) mínimas — a página reimplementa o mesmo avaliador em JS:
  eq           actual == value
  startswith   actual é str e começa com value
  all_lte      actual é lista não vazia e todos os itens <= value
  nonempty     actual não é None, nem texto em branco, nem lista/dict vazio
  contains_any actual é str e contém (sem diferenciar maiúsculas) algum termo da lista value
"""

from __future__ import annotations

from typing import Any

DEMO_SCENARIOS: list[dict] = [
    {
        "id": "human_support",
        "title": "Atendimento humano",
        "question": "Meu nome é Ana Paula e quero falar com um atendente sobre um pedido que chegou com defeito",
        "expectedIntent": "human_support",
        "checks": [
            {"label": "Intenção identificada: atendimento humano", "path": "intent", "op": "eq", "value": "human_support"},
            {"label": "Ação concluída com sucesso", "path": "actionSuccess", "op": "eq", "value": True},
            {"label": "Protocolo gerado começa com AUR-", "path": "actionData.protocol", "op": "startswith", "value": "AUR-"},
        ],
    },
    {
        "id": "faq",
        "title": "Dúvida sobre frete",
        "question": "Vocês cobram frete? Qual o valor mínimo para frete grátis?",
        "expectedIntent": "faq",
        "checks": [
            {"label": "Intenção identificada: dúvida frequente", "path": "intent", "op": "eq", "value": "faq"},
            {"label": "Ação concluída com sucesso", "path": "actionSuccess", "op": "eq", "value": True},
            {"label": "Tópico encontrado: frete", "path": "actionData.id", "op": "eq", "value": "frete"},
        ],
    },
    {
        "id": "social_media",
        "title": "Redes sociais",
        "question": "Qual é o Instagram de vocês?",
        "expectedIntent": "social_media",
        "checks": [
            {"label": "Intenção identificada: redes sociais", "path": "intent", "op": "eq", "value": "social_media"},
            {"label": "Ação concluída com sucesso", "path": "actionSuccess", "op": "eq", "value": True},
        ],
    },
    {
        "id": "product_recommendation",
        "title": "Recomendação de tecido",
        "question": "Quero um tecido de linho para fazer cortinas, até 60 reais o metro",
        "expectedIntent": "product_recommendation",
        "checks": [
            {"label": "Intenção identificada: recomendação de produto", "path": "intent", "op": "eq", "value": "product_recommendation"},
            {"label": "Ação concluída com sucesso", "path": "actionSuccess", "op": "eq", "value": True},
            {"label": "Todos os tecidos custam até R$ 60 o metro", "path": "actionData[*].pricePerMeter", "op": "all_lte", "value": 60},
        ],
    },
    {
        "id": "greeting",
        "title": "Saudação e menu",
        "question": "oi",
        "expectedIntent": "unknown",
        "checks": [
            {"label": "Intenção não reconhecida (unknown)", "path": "intent", "op": "eq", "value": "unknown"},
            {"label": "Resposta não está vazia", "path": "lastMessage", "op": "nonempty"},
            {
                "label": "Resposta apresenta o menu de opções",
                "path": "lastMessage",
                "op": "contains_any",
                "value": ["atendente", "tecido", "redes", "dúvida", "duvida"],
            },
        ],
    },
]

_MISSING = object()


def resolve_path(body: dict, path: str) -> Any:
    """Resolve um caminho do corpo da resposta; devolve None se ausente."""
    if path == "lastMessage":
        messages = body.get("messages") or []
        return messages[-1].get("content") if messages else None
    parts = path.split(".")
    current: Any = body
    for index, part in enumerate(parts):
        if part.endswith("[*]"):
            key = part[:-3]
            items = current.get(key) if isinstance(current, dict) else None
            if not isinstance(items, list):
                return None
            rest = ".".join(parts[index + 1 :])
            return [resolve_path(item, rest) if rest else item for item in items]
        if not isinstance(current, dict):
            return None
        current = current.get(part, _MISSING)
        if current is _MISSING:
            return None
    return current


def _apply(op: str, actual: Any, value: Any) -> bool:
    if op == "eq":
        return actual == value
    if op == "startswith":
        return isinstance(actual, str) and actual.startswith(value)
    if op == "all_lte":
        return (
            isinstance(actual, list)
            and len(actual) > 0
            and all(isinstance(x, (int, float)) and not isinstance(x, bool) and x <= value for x in actual)
        )
    if op == "nonempty":
        if actual is None:
            return False
        if isinstance(actual, str):
            return bool(actual.strip())
        if isinstance(actual, (list, dict)):
            return len(actual) > 0
        return True
    if op == "contains_any":
        return isinstance(actual, str) and any(term.casefold() in actual.casefold() for term in value)
    raise ValueError(f"op desconhecida: {op}")


def evaluate_checks(scenario: dict, body: dict) -> list[dict]:
    """Avalia os checks do cenário contra o corpo de /chat: [{label, passed, actual}]."""
    results = []
    for check in scenario["checks"]:
        actual = resolve_path(body, check["path"])
        results.append(
            {
                "label": check["label"],
                "passed": bool(_apply(check["op"], actual, check.get("value"))),
                "actual": actual,
            }
        )
    return results
