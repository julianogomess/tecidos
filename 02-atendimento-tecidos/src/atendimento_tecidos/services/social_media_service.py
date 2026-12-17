from atendimento_tecidos.content import get_content
from atendimento_tecidos.utils.text import normalize


def social_links() -> list[dict]:
    return get_content().social


class SocialMediaService:
    def get_links(self, network: str | None = None) -> list[dict]:
        links = social_links()
        if network is None:
            return [dict(s) for s in links]
        wanted = normalize(network).strip()
        found = [dict(s) for s in links if s["network"] == wanted]
        if not found:
            raise ValueError("Rede social não encontrada")
        return found
