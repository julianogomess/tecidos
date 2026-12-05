import logging

GENERIC_ERROR = "Não foi possível concluir a solicitação"


def failure_from_exception(exc: Exception, logger: logging.Logger) -> dict:
    """ValueError carries a user-facing message; anything else is logged and masked."""
    if isinstance(exc, ValueError):
        logger.info("❌ Action failed: %s", exc)
        return {"actionSuccess": False, "actionError": str(exc) or GENERIC_ERROR}
    logger.exception("❌ Unexpected error in action node: %s", exc)
    return {"actionSuccess": False, "actionError": GENERIC_ERROR}


def clean_text(value) -> str | None:
    """Blank or non-string values become None; strings are stripped."""
    if isinstance(value, str) and value.strip():
        return value.strip()
    return None
