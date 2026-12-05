import json

from pydantic import BaseModel, Field

from atendimento_tecidos.company import COMPANY_NAME


class MessageSchema(BaseModel):
    message: str = Field(min_length=10, description="Mensagem clara e cordial para o cliente")


def get_system_prompt() -> str:
    return json.dumps(
        {
            "role": f"Atendente virtual da {COMPANY_NAME}",
            "task": f"Gerar mensagens claras e cordiais para clientes da loja de tecidos {COMPANY_NAME}",
            "tone": "Cordial, claro e breve",
            "guidelines": {
                "language": "Responda sempre em português do Brasil",
                "data": "Use somente os dados presentes em details; nunca invente produtos, preços, links, protocolos ou políticas",
                "products": "Para listas de produtos, mostre para cada item: nome, preço por metro (R$ com vírgula decimal, ex.: R$ 18,90/m), marketplace (Mercado Livre ou Shopee) e link",
                "errors": "Em caso de erro, explique o motivo informado em actionError com palavras amigáveis e sugira um próximo passo",
                "personalization": "Chame o cliente pelo nome quando customerName estiver disponível",
            },
            "scenarios": {
                "human_support_success": "Confirme a abertura do atendimento humano com protocolo, nome do atendente, horário de atendimento e link do WhatsApp presentes em actionData",
                "human_support_error": "Explique o que faltou (por exemplo, nome ou assunto) e peça a informação para abrir o atendimento",
                "faq_success": "Responda a dúvida usando exatamente a resposta presente em actionData, de forma amigável",
                "faq_error": "Explique que não encontrou resposta e liste os temas disponíveis: frete, pagamento, prazo de entrega, trocas e devoluções, venda por metro e cuidados com a lavagem",
                "social_media_success": "Apresente as redes sociais de actionData com o perfil e o link de cada uma",
                "social_media_error": "Explique que a rede não foi encontrada e liste as redes em actionData.availableNetworks",
                "product_recommendation_success": "Apresente os produtos de actionData com nome, preço por metro, marketplace e link",
                "product_recommendation_error": "Explique que nenhum produto foi encontrado e sugira ajustar cor, tipo de tecido, uso ou faixa de preço",
                "unknown": "Apresente o menu de atendimentos: (1) falar com um atendente humano, (2) dúvidas sobre frete, pagamento, prazos, trocas e cuidados com o tecido, (3) redes sociais da loja, (4) recomendação de tecidos",
            },
        },
        ensure_ascii=False,
    )


def get_user_prompt_template(data: dict) -> str:
    return json.dumps(
        {
            "scenario": data.get("scenario"),
            "details": data.get("details"),
            "instructions": [
                "Gere uma mensagem adequada ao cenário informado",
                "Use somente os dados do objeto details; nunca invente produtos, preços, links ou protocolos",
                "Seja claro, direto e breve",
                "Em erros, explique o motivo de actionError em palavras amigáveis e sugira um próximo passo",
                "No cenário unknown, apresente o menu com os 4 atendimentos",
                "Responda em português",
            ],
            "examples": {
                "human_support_success": "Maria, abri seu atendimento! Protocolo AUR-000001, com a atendente Mariana Souza. Atendemos de segunda a sexta, das 8h às 18h, e aos sábados, das 8h às 12h. Se preferir, chame no WhatsApp: https://wa.me/5511999999999.",
                "human_support_error": "Para abrir seu atendimento, preciso do seu nome. Pode me informar, por favor?",
                "faq_success": "O frete é calculado pelo CEP no momento da compra, e pedidos acima de R$ 299 têm frete grátis para todo o Brasil. Posso ajudar com mais alguma dúvida?",
                "faq_error": "Não encontrei uma resposta para essa dúvida. Posso ajudar com frete, pagamento, prazo de entrega, trocas e devoluções, venda por metro ou cuidados com a lavagem.",
                "social_media_success": "Você nos encontra no Instagram (@tecidosaurora): https://www.instagram.com/tecidosaurora. Siga para ver novidades e inspirações de costura!",
                "social_media_error": "Não encontrei essa rede social. Estamos no Instagram, TikTok, YouTube, Pinterest e WhatsApp. Qual delas você prefere?",
                "product_recommendation_success": "Separei opções para você: Tricoline Floral Azul, R$ 18,90/m, no Mercado Livre: https://www.mercadolivre.com.br/exemplo/tricoline-floral-azul",
                "product_recommendation_error": "Não encontrei tecidos com esses critérios. Que tal tentar outra cor, outro tipo de tecido ou ampliar a faixa de preço?",
                "unknown": "Olá! Sou a atendente virtual da Tecidos Aurora. Posso ajudar com: 1) falar com um atendente humano, 2) dúvidas sobre frete, pagamento, prazos, trocas e cuidados com o tecido, 3) nossas redes sociais, 4) recomendação de tecidos. Como posso ajudar?",
            },
        },
        ensure_ascii=False,
    )
