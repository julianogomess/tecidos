from atendimento_tecidos.services.support_service import SUPPORT_WHATSAPP
from atendimento_tecidos.utils.text import normalize

SOCIAL_MEDIA: list[dict] = [
    {"network": "instagram", "handle": "@tecidosaurora",
     "url": "https://www.instagram.com/tecidosaurora",
     "description": "Novidades da coleção, inspirações de costura e bastidores da loja."},
    {"network": "tiktok", "handle": "@tecidosaurora",
     "url": "https://www.tiktok.com/@tecidosaurora",
     "description": "Vídeos curtos com dicas de tecidos, caimento e ideias de projetos."},
    {"network": "youtube", "handle": "@tecidosaurora",
     "url": "https://www.youtube.com/@tecidosaurora",
     "description": "Tutoriais de costura, como escolher tecido e passo a passo de peças."},
    {"network": "pinterest", "handle": "@tecidosaurora",
     "url": "https://br.pinterest.com/tecidosaurora",
     "description": "Murais de inspiração para moda, decoração e artesanato."},
    {"network": "whatsapp", "handle": "(11) 99999-9999",
     "url": SUPPORT_WHATSAPP,
     "description": "Atendimento direto com nossa equipe para tirar dúvidas e acompanhar pedidos."},
]


class SocialMediaService:
    def get_links(self, network: str | None = None) -> list[dict]:
        if network is None:
            return [dict(s) for s in SOCIAL_MEDIA]
        wanted = normalize(network).strip()
        found = [dict(s) for s in SOCIAL_MEDIA if s["network"] == wanted]
        if not found:
            raise ValueError("Rede social não encontrada")
        return found
