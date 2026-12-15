import datetime as dt
import json
from typing import Literal

from pydantic import BaseModel, Field

from atendimento_tecidos.company import COMPANY_NAME
from atendimento_tecidos.services.catalog_service import CATEGORIES, PRODUCTS
from atendimento_tecidos.services.faq_service import FAQ, FAQ_TOPICS
from atendimento_tecidos.services.social_media_service import SOCIAL_MEDIA
from atendimento_tecidos.utils.dates import to_js_iso


class IntentSchema(BaseModel):
    intent: Literal["human_support", "faq", "social_media", "product_recommendation", "unknown"] = Field(
        description="Intenção do cliente"
    )
    customerName: str | None = Field(default=None, description="Nome do cliente, se informado")
    subject: str | None = Field(
        default=None, description="Assunto resumido do atendimento humano (ex.: problema com pedido)"
    )
    faqTopic: Literal[tuple(FAQ_TOPICS)] | None = Field(
        default=None, description="ID do tópico de perguntas frequentes que responde à dúvida"
    )
    socialNetwork: str | None = Field(
        default=None, description="Rede social mencionada, em minúsculas (ex.: instagram)"
    )
    category: Literal[tuple(CATEGORIES)] | None = Field(
        default=None, description="Categoria do catálogo, só quando a cliente pede uma categoria inteira"
    )
    fabricType: str | None = Field(default=None, description="Tipo de tecido ou de peça desejado (ex.: linho, colete)")
    color: str | None = Field(default=None, description="Cor desejada do tecido")
    usage: str | None = Field(default=None, description="Uso pretendido do tecido (ex.: cortinas)")
    maxPrice: float | None = Field(
        default=None, description="Preço máximo em reais, como número (por metro nos tecidos, por peça nas peças prontas)"
    )
    marketplace: Literal["mercado_livre", "shopee"] | None = Field(
        default=None, description="Marketplace desejado: mercado_livre ou shopee"
    )


def _catalog_summary() -> dict:
    return {
        "categories": list(CATEGORIES),
        "fabricTypes": sorted({p["fabricType"] for p in PRODUCTS}),
        "colors": sorted({p["color"] for p in PRODUCTS}),
        "usages": sorted({u for p in PRODUCTS for u in p["usages"]}),
        "marketplaces": sorted({p["marketplace"] for p in PRODUCTS}),
    }


def get_system_prompt() -> str:
    networks = [s["network"] for s in SOCIAL_MEDIA]
    return json.dumps(
        {
            "role": f"Classificador de intenções do atendimento da {COMPANY_NAME}",
            "task": "Identificar a intenção do cliente e extrair os detalhes relevantes da mensagem",
            "company": COMPANY_NAME,
            "current_date": to_js_iso(dt.datetime.now(dt.timezone.utc)),
            "catalog": _catalog_summary(),
            "faq_topics": [{"id": f["id"], "question": f["question"]} for f in FAQ],
            "social_networks": networks,
            "rules": {
                "human_support": {
                    "description": "Cliente quer falar com um atendente humano ou registrar um problema/reclamação",
                    "keywords": ["atendente", "falar com humano", "pessoa", "reclamação", "problema com pedido", "suporte"],
                    "required_fields": ["customerName", "subject"],
                },
                "faq": {
                    "description": "Dúvida geral sobre frete, pagamento, prazo, trocas, venda por metro ou lavagem",
                    "keywords": ["frete", "pagamento", "prazo", "entrega", "troca", "devolução", "lavar", "venda por metro", "quantidade mínima"],
                    "required_fields": ["faqTopic"],
                    "disambiguation": "Perguntas sobre COMO funciona a venda por metro ou a quantidade mínima -> faq (venda_por_metro). Preço ou disponibilidade de um tecido específico -> product_recommendation, mesmo que mencione 'metro'.",
                },
                "social_media": {
                    "description": "Cliente quer saber ou receber as redes sociais/contatos da loja",
                    "keywords": ["instagram", "tiktok", "youtube", "pinterest", "whatsapp", "redes sociais", "perfil"],
                    "required_fields": [],
                    "optional_fields": ["socialNetwork"],
                },
                "product_recommendation": {
                    "description": "Cliente quer sugestão ou busca de produtos do catálogo: tecidos vendidos por metro ou peças prontas vendidas por unidade",
                    "keywords": ["tecido", "recomenda", "indica", "quero comprar", "procuro", "preço de um tecido", "colete", "peça pronta"],
                    "required_fields": [],
                    "optional_fields": ["category", "fabricType", "color", "usage", "maxPrice", "marketplace"],
                },
                "unknown": {
                    "description": "Saudações, conversa fiada ou qualquer assunto fora do atendimento da loja",
                    "examples": ["oi", "bom dia", "perguntas sobre clima", "assuntos não relacionados"],
                },
            },
            "extraction_instructions": {
                "customerName": "Nome do cliente, se ele se identificar",
                "subject": "Resumo curto do motivo do contato com atendente humano",
                "faqTopic": "Escolha exatamente um dos ids de faq_topics que melhor responde à dúvida",
                "socialNetwork": "Nome da rede em minúsculas, exatamente como em social_networks; deixe null se pedir todas",
                "category": "Use exatamente um valor de catalog.categories, só quando a cliente pede a categoria toda (ex.: 'o que vocês têm de alfaiataria?'); para um tecido ou peça específica use fabricType",
                "fabricType": "Use o termo do cliente em minúsculas (ex.: 'linho', 'algodão'); a busca compara com o tipo e com o nome do produto, então 'algodão' encontra qualquer tecido de algodão",
                "color": "Mapeie para os valores de catalog.colors",
                "usage": "Mapeie para os valores de catalog.usages",
                "maxPrice": "Preço máximo em reais, como número (ex.: 'até 30 reais' -> 30); vale por metro nos tecidos e por peça nas peças prontas",
                "marketplace": "Use 'mercado_livre' ou 'shopee' (ex.: 'Mercado Livre' -> 'mercado_livre')",
                "geral": "Deixe null qualquer campo não mencionado; nunca use strings vazias",
            },
            "examples": [
                {
                    "input": "Quero falar com um atendente, meu nome é Carla e meu pedido não chegou",
                    "output": {"intent": "human_support", "customerName": "Carla", "subject": "pedido não chegou"},
                },
                {
                    "input": "Como funciona o frete?",
                    "output": {"intent": "faq", "faqTopic": "frete"},
                },
                {
                    "input": "Qual o Instagram de vocês?",
                    "output": {"intent": "social_media", "socialNetwork": "instagram"},
                },
                {
                    "input": "Quero um linho para cortinas até 60 reais na Shopee",
                    "output": {
                        "intent": "product_recommendation", "fabricType": "linho",
                        "usage": "cortinas", "maxPrice": 60, "marketplace": "shopee",
                    },
                },
                {
                    "input": "Procuro tecido azul para fazer vestidos",
                    "output": {"intent": "product_recommendation", "color": "Azul", "usage": "vestidos"},
                },
                {
                    "input": "Vocês vendem por metro? Qual a quantidade mínima?",
                    "output": {"intent": "faq", "faqTopic": "venda_por_metro"},
                },
                {
                    "input": "Quanto custa o metro do linho?",
                    "output": {"intent": "product_recommendation", "fabricType": "linho"},
                },
                {"input": "oi", "output": {"intent": "unknown"}},
                {"input": "Qual a previsão do tempo para amanhã?", "output": {"intent": "unknown"}},
            ],
        },
        ensure_ascii=False,
    )


def get_user_prompt_template(
    question: str,
    history: list[dict] | None = None,
    profile: dict | None = None,
    summary: dict | None = None,
) -> str:
    return json.dumps(
        {
            "question": question,
            "history": history or [],
            "conversationSummary": summary,
            "customerProfile": profile,
            "instructions": [
                "Analise a mensagem atual (question) para determinar a intenção do cliente",
                "Use history (mensagens anteriores da conversa, da mais antiga para a mais recente) para entender respostas curtas e continuações: se o cliente está completando um pedido anterior (ex.: 'até 50 reais' depois de 'quero linho'), mantenha a intenção e repita os detalhes que continuam valendo",
                "Se a mensagem atual muda de assunto, ignore os detalhes anteriores",
                "conversationSummary resume a parte antiga desta conversa e customerProfile traz o que já sabemos da cliente de conversas anteriores; use-os só para entender continuações, nunca para inventar um pedido que a mensagem atual não faz",
                "Extraia apenas os detalhes presentes na mensagem atual ou que continuam valendo da conversa",
                "Use somente valores existentes no catálogo, nos tópicos de FAQ e nas redes sociais",
                "Deixe null os campos não mencionados",
            ],
        },
        ensure_ascii=False,
    )
