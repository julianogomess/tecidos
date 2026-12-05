import unicodedata


def normalize(text: str) -> str:
    """Accent- and case-insensitive form of text, for 'contains' matching."""
    decomposed = unicodedata.normalize("NFKD", text)
    stripped = "".join(c for c in decomposed if not unicodedata.combining(c))
    return stripped.casefold()
