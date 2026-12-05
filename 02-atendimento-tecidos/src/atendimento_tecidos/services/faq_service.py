FAQ: list[dict] = [
    {"id": "frete", "question": "Como funciona o frete?",
     "answer": "O frete é calculado pelo CEP no momento da compra. Pedidos acima de R$ 299 têm frete grátis para todo o Brasil."},
    {"id": "pagamento", "question": "Quais são as formas de pagamento?",
     "answer": "Aceitamos Pix, cartão de crédito em até 6x sem juros e boleto bancário. Os pagamentos são processados pelo marketplace onde você compra."},
    {"id": "prazo_entrega", "question": "Qual é o prazo de entrega?",
     "answer": "O prazo é de 2 a 7 dias úteis após a postagem, dependendo da sua região. Você recebe o código de rastreio assim que o pedido é enviado."},
    {"id": "trocas_devolucoes", "question": "Como funcionam trocas e devoluções?",
     "answer": "Você pode solicitar troca ou devolução em até 7 dias após o recebimento. O tecido precisa estar sem corte e sem lavagem."},
    {"id": "venda_por_metro", "question": "Como é a venda por metro?",
     "answer": "Vendemos a partir de 0,5 m, em múltiplos de 0,5 m. Se comprar mais de um metro, o tecido é enviado em peça única, sem emendas."},
    {"id": "cuidados_lavagem", "question": "Como devo lavar o tecido?",
     "answer": "Recomendamos lavar à mão ou em ciclo delicado, com água fria e sabão neutro. Evite alvejante e seque à sombra para preservar cor e caimento."},
]

FAQ_TOPICS: list[str] = [item["id"] for item in FAQ]


class FaqService:
    def get_answer(self, topic_id: str) -> dict:
        for item in FAQ:
            if item["id"] == topic_id:
                return dict(item)
        raise ValueError("Não encontrei uma resposta para essa dúvida")
