from langchain_core.messages import AnyMessage

MAX_STORED_MESSAGES = 20
PROMPT_HISTORY = 10


def recent_history(messages: list[AnyMessage], limit: int = PROMPT_HISTORY) -> list[dict]:
    """As últimas `limit` mensagens antes da atual, no formato usado pelos prompts."""
    previous = messages[:-1][-limit:] if limit > 0 else []
    return [
        {"role": "cliente" if m.type == "human" else "atendente", "text": m.text}
        for m in previous
        if m.type in ("human", "ai")
    ]
