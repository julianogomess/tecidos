import datetime as dt
import json
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from atendimento_tecidos.company import COMPANY_NAME
from atendimento_tecidos.services.catalog_service import CATEGORIES, PRODUCTS, CatalogService
from atendimento_tecidos.services.faq_service import FAQ, FAQ_TOPICS
from atendimento_tecidos.services.social_media_service import SOCIAL_MEDIA
from atendimento_tecidos.utils.dates import to_js_iso

INTENTS = ("human_support", "faq", "store_question", "social_media", "product_recommendation", "unknown")


class IntentSchema(BaseModel):
    # vem primeiro de propósito: o modelo pensa antes de escolher o rótulo
    reasoning: str = Field(
        description=(
            "Uma ou duas frases, antes de decidir: o que a cliente quer e se o atendimento virtual "
            "resolve com o que tem (FAQ, catálogo, redes, dados da loja) ou se precisa de uma pessoa"
        )
    )
    intent: Literal[INTENTS] = Field(description="Intenção do cliente")
    customerName: str | None = Field(default=None, description="Nome do cliente, se informado")
    subject: str | None = Field(
        default=None,
        description="Resumo curto do caso para o atendente ou da dúvida sobre a loja (ex.: pedido não chegou)",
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
    # aceita texto no schema porque alguns modelos escrevem "2" ou "null" e o provedor rejeita a
    # resposta inteira; o validador converte para int (ou None) antes de chegar ao grafo
    productId: int | str | None = Field(
        default=None, description="id de um produto de lastShownProducts que a cliente apontou (ex.: 'o segundo')"
    )

    @field_validator("productId")
    @classmethod
    def _product_id_as_int(cls, value: int | str | None) -> int | None:
        if isinstance(value, str):
            value = value.strip()
            return int(value) if value.isdigit() else None
        return value


def _catalog_summary() -> dict:
    return {
        "categories": list(CATEGORIES),
        "fabricTypes": sorted({p["fabricType"] for p in PRODUCTS}),
        "colors": sorted({p["color"] for p in PRODUCTS}),
        "usages": sorted({u for p in PRODUCTS for u in p["usages"]}),
        "marketplaces": sorted({p["marketplace"] for p in PRODUCTS}),
    }


def _example(reasoning: str, intent: str, **fields) -> dict:
    return {"reasoning": reasoning, "intent": intent, **fields}


def _examples() -> list[dict]:
    """Exemplos de fronteira: pares parecidos que caem em intenções diferentes."""
    return [
        {
            "input": "meu pedido ta demorando dmais, ja faz 2 semanas",
            "output": _example(
                "Fala de um pedido específico já feito; consultar pedido só uma pessoa faz.",
                "human_support", subject="pedido atrasado há 2 semanas",
            ),
        },
        {
            "input": "quanto tempo demora pra chegar?",
            "output": _example(
                "Dúvida geral sobre prazo, sem pedido específico; o FAQ responde.",
                "faq", faqTopic="prazo_entrega",
            ),
        },
        {
            "input": "o tecido que comprei veio manchado, quero trocar",
            "output": _example(
                "Problema com uma compra concreta; precisa de uma pessoa para resolver a troca.",
                "human_support", subject="tecido veio manchado, quer trocar",
            ),
        },
        {
            "input": "se eu não gostar posso devolver?",
            "output": _example(
                "Pergunta como funciona a devolução, sem caso concreto; o FAQ responde.",
                "faq", faqTopic="trocas_devolucoes",
            ),
        },
        {
            "input": "consigo desconto se levar 50 metros?",
            "output": _example(
                "Negociação de preço; o atendimento virtual não pode dar desconto.",
                "human_support", subject="desconto para compra de 50 metros",
            ),
        },
        {
            "input": "vcs abrem sabado?",
            "output": _example(
                "Dúvida sobre a loja sem tópico no FAQ; o horário está nos dados da loja.",
                "store_question", subject="horário de sábado",
            ),
        },
        {
            "input": "vocês fazem corte sob medida?",
            "output": _example(
                "Dúvida sobre a loja que nenhum tópico do FAQ cobre; tento responder antes de chamar alguém.",
                "store_question", subject="corte sob medida",
            ),
        },
        {
            "input": "Vocês vendem por metro? Qual a quantidade mínima?",
            "output": _example(
                "Como funciona a venda por metro; o FAQ responde.", "faq", faqTopic="venda_por_metro",
            ),
        },
        {
            "input": "Quanto custa o metro do linho?",
            "output": _example(
                "Preço de um tecido específico; busco no catálogo.", "product_recommendation", fabricType="linho",
            ),
        },
        {
            "input": "to fazendo um vestido de festa, o que vc indica?",
            "output": _example(
                "Quer sugestão de tecido para um projeto; busco no catálogo.",
                "product_recommendation", usage="vestidos",
            ),
        },
        {
            "input": "Quero um linho para cortinas até 60 reais na Shopee",
            "output": _example(
                "Busca de tecido com filtros; catálogo.", "product_recommendation",
                fabricType="linho", usage="cortinas", maxPrice=60, marketplace="shopee",
            ),
        },
        {
            "input": "cade o insta de vcs",
            "output": _example("Quer o Instagram da loja.", "social_media", socialNetwork="instagram"),
        },
        {
            "input": "Quero falar com um atendente, meu nome é Carla e meu pedido não chegou",
            "output": _example(
                "Pede uma pessoa e fala de um pedido específico.", "human_support",
                customerName="Carla", subject="pedido não chegou",
            ),
        },
        {"input": "obrigada!!", "output": _example("Agradecimento, sem pedido.", "unknown")},
        {"input": "quem ganhou o jogo ontem?", "output": _example("Assunto fora da loja.", "unknown")},
    ]


def _conversation_examples() -> list[dict]:
    """Exemplos com contexto: como usar previousTurn e lastShownProducts."""
    shown = [
        {k: p[k] for k in ("id", "name", "fabricType", "color", "price", "unit", "marketplace")}
        for p in CatalogService().search(limit=3)
    ]
    linho = {"intent": "product_recommendation", "fabricType": "linho", "usage": "cortinas"}
    examples = [
        {
            "situation": "Continuação: a cliente completa o pedido anterior",
            "previousTurn": linho,
            "input": "e até 50 reais?",
            "output": _example("Continua a busca de linho, agora com preço máximo.", **linho, maxPrice=50),
        },
        {
            "situation": "Troca de um filtro: mantém os outros",
            "previousTurn": {"intent": "product_recommendation", "fabricType": "tricoline", "color": "Azul"},
            "input": "tem em rosa?",
            "output": _example(
                "Mesma busca, trocando a cor.", "product_recommendation", fabricType="tricoline", color="Rosa",
            ),
        },
        {
            "situation": "Remoção de um filtro: a cliente abre mão dele",
            "previousTurn": {"intent": "product_recommendation", "fabricType": "linho", "maxPrice": 30},
            "input": "pode ser de qualquer preço",
            "output": _example("Mesma busca, sem limite de preço.", "product_recommendation", fabricType="linho"),
        },
        {
            "situation": "Mudança de assunto: descarta os filtros anteriores",
            "previousTurn": linho,
            "input": "e o frete, como funciona?",
            "output": _example("Mudou de assunto para frete; o FAQ responde.", "faq", faqTopic="frete"),
        },
        {
            "situation": "A cliente aceita falar com uma pessoa depois de uma dúvida sem resposta",
            "previousTurn": {"intent": "store_question", "subject": "corte sob medida"},
            "input": "pode sim, me chamo Ana",
            "output": _example(
                "Aceitou a oferta de atendimento humano sobre a dúvida anterior.", "human_support",
                customerName="Ana", subject="corte sob medida",
            ),
        },
        {
            "situation": "A resposta do FAQ não resolveu o caso concreto da cliente",
            "previousTurn": {"intent": "faq", "faqTopic": "trocas_devolucoes"},
            "input": "isso não resolve, o meu veio com defeito",
            "output": _example(
                "Tem um caso concreto que a regra geral não resolve; precisa de uma pessoa.",
                "human_support", subject="produto com defeito, quer troca",
            ),
        },
    ]
    if len(shown) >= 2:  # o catálogo é editável: só cita "o segundo" se ele existir
        examples.append({
            "situation": "Referência a um produto já mostrado",
            "previousTurn": {"intent": "product_recommendation"},
            "lastShownProducts": shown,
            "input": "gostei do segundo, onde compro?",
            "output": _example(
                "Apontou o segundo produto mostrado.", "product_recommendation", productId=shown[1]["id"],
            ),
        })
    return examples


def get_system_prompt() -> str:
    networks = [s["network"] for s in SOCIAL_MEDIA]
    return json.dumps(
        {
            "role": f"Classificador de intenções do atendimento da {COMPANY_NAME}",
            "task": (
                "Entender o que a cliente quer, decidir se o atendimento virtual resolve sozinho ou se "
                "precisa de uma pessoa da equipe, e extrair os detalhes relevantes da mensagem"
            ),
            "company": COMPANY_NAME,
            "current_date": to_js_iso(dt.datetime.now(dt.timezone.utc)),
            "catalog": _catalog_summary(),
            "faq_topics": [{"id": f["id"], "question": f["question"]} for f in FAQ],
            "social_networks": networks,
            "bot_capabilities": {
                "can": [
                    "Responder as perguntas de faq_topics",
                    "Informar horário de atendimento e dados gerais da loja",
                    "Buscar e recomendar produtos do catálogo, com preço e link do marketplace",
                    "Passar as redes sociais da loja",
                ],
                "cannot": [
                    "Consultar, alterar ou cancelar um pedido (status, atraso, rastreio, nota fiscal, cobrança)",
                    "Resolver problema com produto recebido (defeito, cor ou item errado, avaria)",
                    "Aprovar troca ou devolução de uma compra específica",
                    "Negociar preço, dar desconto, fazer atacado ou encomenda especial",
                ],
            },
            "decision_process": [
                "1. Entenda o pedido pelo sentido, não por palavras-chave: a cliente pode usar gírias, abreviações, erros de digitação ou frases indiretas",
                "2. Pergunte: o que está em bot_capabilities.can resolve isso? Se sim, use a intenção correspondente",
                "3. Escolha human_support só quando resolver exige algo de bot_capabilities.cannot, quando a cliente pede uma pessoa, demonstra frustração com o atendimento ou aceita a oferta de falar com alguém",
                "4. Dúvida geral sobre uma regra (como funciona troca, prazo, frete) é faq; um caso concreto da cliente com essa regra (o pedido dela, a compra dela) é human_support",
                "5. Dúvida sobre a loja que nenhum faq_topic responde é store_question: o atendimento tenta responder e só oferece uma pessoa se não souber",
                "6. Se a mensagem traz mais de um pedido, escolha o que precisa de ação; um problema real com pedido vence",
                "7. Escreva o reasoning antes de decidir",
            ],
            "intents": {
                "human_support": {
                    "when": "Algo que só uma pessoa resolve (bot_capabilities.cannot), pedido explícito por uma pessoa, frustração com o atendimento, ou a cliente aceitou falar com alguém",
                    "not_when": "Dúvida geral sobre como algo funciona, sem caso concreto (use faq ou store_question)",
                    "fields": "subject obrigatório (resumo do caso para o atendente); customerName se ela disser o nome",
                },
                "faq": {
                    "when": "Dúvida geral respondida por um item de faq_topics, mesmo com outras palavras",
                    "not_when": "Caso concreto de um pedido ou compra da cliente (use human_support)",
                    "fields": "faqTopic obrigatório",
                    "disambiguation": "COMO funciona a venda por metro ou a quantidade mínima -> faq (venda_por_metro). Preço ou disponibilidade de um tecido específico -> product_recommendation, mesmo que mencione 'metro'",
                },
                "store_question": {
                    "when": "Dúvida sobre a loja, seus serviços ou seu funcionamento que nenhum faq_topic responde (horário, loja física, origem dos tecidos, serviços que talvez não existam)",
                    "not_when": "Busca de produto (product_recommendation) ou caso concreto de pedido (human_support)",
                    "fields": "subject com o resumo da dúvida",
                },
                "social_media": {
                    "when": "Quer as redes sociais ou acompanhar a loja",
                    "fields": "socialNetwork opcional",
                },
                "product_recommendation": {
                    "when": "Quer sugestão, busca, preço ou disponibilidade de produtos do catálogo: tecidos vendidos por metro ou peças prontas vendidas por unidade",
                    "fields": "category, fabricType, color, usage, maxPrice, marketplace e productId opcionais",
                },
                "unknown": {
                    "when": "Saudação, agradecimento, despedida, risada ou assunto fora da loja",
                },
            },
            "extraction_instructions": {
                "customerName": "Nome do cliente, se ele se identificar",
                "subject": "Resumo curto do caso (human_support) ou da dúvida (store_question); em human_support que continua uma conversa, resuma o caso usando history e previousTurn",
                "faqTopic": "Escolha exatamente um dos ids de faq_topics que melhor responde à dúvida",
                "socialNetwork": "Nome da rede em minúsculas, exatamente como em social_networks; deixe null se pedir todas",
                "category": "Use exatamente um valor de catalog.categories, só quando a cliente pede a categoria toda (ex.: 'o que vocês têm de alfaiataria?'); para um tecido ou peça específica use fabricType",
                "fabricType": "Use o termo do cliente em minúsculas (ex.: 'linho', 'algodão'); a busca compara com o tipo e com o nome do produto, então 'algodão' encontra qualquer tecido de algodão",
                "color": "Mapeie para os valores de catalog.colors",
                "usage": "Mapeie para os valores de catalog.usages",
                "maxPrice": "Preço máximo em reais, como número (ex.: 'até 30 reais' -> 30); vale por metro nos tecidos e por peça nas peças prontas",
                "marketplace": "Use 'mercado_livre' ou 'shopee' (ex.: 'Mercado Livre' -> 'mercado_livre')",
                "productId": "Só quando a cliente aponta um produto já mostrado (ex.: 'o segundo', 'esse da Shopee', 'o de linho'): use o id (número) dele em lastShownProducts; os outros filtros ficam null",
                "geral": "Deixe null qualquer campo não mencionado; nunca use strings vazias",
            },
            "examples": _examples(),
            "conversation_examples": _conversation_examples(),
        },
        ensure_ascii=False,
    )


def get_user_prompt_template(
    question: str,
    history: list[dict] | None = None,
    profile: dict | None = None,
    summary: dict | None = None,
    previous_turn: dict | None = None,
    last_shown_products: list[dict] | None = None,
) -> str:
    return json.dumps(
        {
            "question": question,
            "history": history or [],
            "previousTurn": previous_turn,
            "lastShownProducts": last_shown_products or [],
            "conversationSummary": summary,
            "customerProfile": profile,
            "instructions": [
                "Siga decision_process do system prompt para a mensagem atual (question) e escreva o reasoning antes da intenção",
                "previousTurn é o que você extraiu na mensagem anterior. Se a mensagem atual continua o mesmo pedido (resposta curta, 'e em azul?', 'até 50 reais', 'pode sim'), mantenha o contexto e repita os campos de previousTurn que continuam valendo, trocando só o que a cliente mudou",
                "Se a cliente abre mão de um filtro ('qualquer cor', 'sem limite de preço'), deixe esse campo null",
                "Se a mensagem atual muda de assunto, ignore previousTurn e os detalhes anteriores",
                "lastShownProducts são os produtos mostrados por último, na ordem em que apareceram. Se a cliente aponta um deles ('o segundo', 'esse da Shopee', 'o mais barato'), preencha productId com o id dele",
                "Use history (mensagens anteriores da conversa, da mais antiga para a mais recente) para entender o que previousTurn não explica, inclusive se o atendimento ofereceu chamar uma pessoa",
                "conversationSummary resume a parte antiga desta conversa e customerProfile traz o que já sabemos da cliente de conversas anteriores; use-os só para entender continuações, nunca para inventar um pedido que a mensagem atual não faz",
                "Use somente valores existentes no catálogo, nos tópicos de FAQ e nas redes sociais",
                "Deixe null os campos não mencionados",
            ],
        },
        ensure_ascii=False,
    )
