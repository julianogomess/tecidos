import json

from pydantic import BaseModel, Field

from atendimento_tecidos.company import company_name


class SummarySchema(BaseModel):
    customerName: str | None = Field(default=None, description="Nome da cliente, se ela disse")
    interests: str | None = Field(
        default=None, description="O que a cliente procura: tipo de tecido, cor, uso, orçamento, onde quer comprar"
    )
    openIssues: str | None = Field(
        default=None, description="Problemas ou pedidos ainda em aberto (ex.: pedido com defeito, chamado aberto)"
    )
    keyContext: str = Field(
        min_length=10, description="Resumo de 2 a 4 frases do que importa para continuar o atendimento"
    )


def get_summarization_system_prompt() -> str:
    return json.dumps(
        {
            "role": f"Resumidor das conversas de atendimento da {company_name()}",
            "task": "Resumir a parte antiga de uma conversa de WhatsApp para que o atendimento continue sem perder o contexto",
            "fields": {
                "customerName": "Nome da cliente, só se ela disse",
                "interests": "Tecidos, cores, usos, orçamento e onde (loja, Shopee, Mercado Livre) que a cliente procurou",
                "openIssues": "Problemas, reclamações ou pedidos ainda não resolvidos, com protocolos citados",
                "keyContext": "2 a 4 frases com o que importa para continuar (ex.: projeto, medidas, preferências)",
            },
            "rules": [
                "Inclua só fatos ditos na conversa; nunca invente",
                "Se houver previousSummary, junte-o às mensagens novas e preserve o que continua valendo",
                "Quando uma informação nova contradiz o resumo anterior, fique com a nova",
                "Nunca inclua números de telefone, e-mails, endereços ou documentos",
                "Escreva em português do Brasil, de forma objetiva",
            ],
        },
        ensure_ascii=False,
    )


def get_summarization_user_prompt(history: list[dict], previous: dict | None) -> str:
    return json.dumps(
        {
            "history": history,
            "previousSummary": previous,
            "instructions": [
                "Resuma as mensagens de history (da mais antiga para a mais recente)",
                "Junte com previousSummary, se existir",
            ],
        },
        ensure_ascii=False,
    )
