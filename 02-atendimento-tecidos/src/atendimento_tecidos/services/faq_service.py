from atendimento_tecidos.content import get_content


def faq_items() -> list[dict]:
    return get_content().faq


def faq_topics() -> list[str]:
    return [item["id"] for item in faq_items()]


class FaqService:
    def get_answer(self, topic_id: str) -> dict:
        for item in faq_items():
            if item["id"] == topic_id:
                return dict(item)
        raise ValueError("Não encontrei uma resposta para essa dúvida")
