from atendimento_tecidos.content import get_content

FAQ: list[dict] = get_content().faq

FAQ_TOPICS: list[str] = [item["id"] for item in FAQ]


class FaqService:
    def get_answer(self, topic_id: str) -> dict:
        for item in FAQ:
            if item["id"] == topic_id:
                return dict(item)
        raise ValueError("Não encontrei uma resposta para essa dúvida")
