from atendimento_tecidos.content import get_content
from atendimento_tecidos.utils.text import normalize

SOCIAL_MEDIA: list[dict] = get_content().social


class SocialMediaService:
    def get_links(self, network: str | None = None) -> list[dict]:
        if network is None:
            return [dict(s) for s in SOCIAL_MEDIA]
        wanted = normalize(network).strip()
        found = [dict(s) for s in SOCIAL_MEDIA if s["network"] == wanted]
        if not found:
            raise ValueError("Rede social não encontrada")
        return found
