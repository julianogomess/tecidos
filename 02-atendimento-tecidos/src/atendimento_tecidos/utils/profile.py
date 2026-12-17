_CHANNELS = {"mercado_livre": "no Mercado Livre", "shopee": "na Shopee", "loja": "na loja", "whatsapp": "pelo WhatsApp"}
_UNITS = {"metro": "o metro", "quilo": "o quilo", "peça": "a peça", "rolo": "o rolo", "unidade": "a unidade"}


def _price(value: float) -> str:
    if float(value).is_integer():
        return f"R$ {int(value)}"
    return "R$ " + f"{value:.2f}".replace(".", ",")


def interest_from_turn(state: dict) -> str | None:
    """Resumo curto do que a cliente buscou neste turno (só em buscas de produto)."""
    if state.get("intent") != "product_recommendation":
        return None
    parts = []
    if state.get("category"):
        parts.append(state["category"])
    if state.get("fabricType"):
        parts.append(state["fabricType"])
    if state.get("color"):
        parts.append(f"cor {state['color']}")
    if state.get("maxPrice"):
        unit = _UNITS.get(state.get("unit"))
        parts.append(f"até {_price(state['maxPrice'])}" + (f" {unit}" if unit else ""))
    if state.get("usage"):
        parts.append(f"para {state['usage']}")
    if state.get("channel") in _CHANNELS:
        parts.append(_CHANNELS[state["channel"]])
    return ", ".join(parts) or None
