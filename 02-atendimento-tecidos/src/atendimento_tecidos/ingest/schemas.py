"""Saída estruturada do agente de entrada (o que o modelo devolve para cada envio)."""

from typing import Literal

from pydantic import BaseModel, Field

from atendimento_tecidos.content import CHANNELS, MODES, UNITS

KINDS = ("produto", "pergunta", "dado_loja", "rede", "nota")


class Transcription(BaseModel):
    text: str = Field(
        description=(
            "Tudo o que está escrito na imagem, fiel ao original. Tabelas viram linhas 'coluna | coluna'. "
            "Comece com uma linha 'Contexto:' dizendo o que a imagem parece ser (ex.: tabela de preços de balcão)"
        )
    )


class OfferDraft(BaseModel):
    channel: Literal[CHANNELS] | None = Field(
        default=None, description="Onde esse preço vale; null se o material não deixa claro"
    )
    price: float | None = Field(default=None, description="Preço em reais escrito no material; null se não houver")
    unit: Literal[UNITS] | None = Field(default=None, description="Unidade do preço; null se não estiver escrita")
    mode: Literal[MODES] = Field(default="varejo", description="atacado só se o material disser")
    minQuantity: str | None = Field(default=None, description="Quantidade mínima escrita (ex.: 'rolo fechado')")
    url: str | None = Field(default=None, description="Link do anúncio, só para shopee e mercado_livre")


class Attribute(BaseModel):
    name: str
    value: str


class ProductDraft(BaseModel):
    name: str | None = None
    category: str | None = Field(default=None, description="Categoria da loja; prefira uma das existentes")
    fabricType: str | None = Field(default=None, description="Tipo do tecido ou da peça, minúsculo (ex.: linho)")
    colors: list[str] = Field(default_factory=list)
    usages: list[str] = Field(default_factory=list)
    attributes: list[Attribute] = Field(default_factory=list, description="Largura, composição, gramatura...")
    notes: str | None = None
    offers: list[OfferDraft] = Field(default_factory=list)


class FaqDraft(BaseModel):
    question: str
    answer: str


class StoreDraft(BaseModel):
    nome: str | None = None
    horario: str | None = None
    whatsappLink: str | None = None
    whatsappExibicao: str | None = None


class SocialDraft(BaseModel):
    network: str
    handle: str | None = None
    url: str | None = None
    description: str | None = None


class NoteDraft(BaseModel):
    title: str
    text: str


class DraftItem(BaseModel):
    kind: Literal[KINDS]
    title: str = Field(description="Título curto para a revisão (ex.: nome do produto)")
    reason: str = Field(description="De onde veio no material e por que virou este item, em uma frase")
    existingKey: str | None = Field(
        default=None,
        description="id do produto, da pergunta ou da nota, ou a rede, que este item ATUALIZA; null se for novo",
    )
    produto: ProductDraft | None = None
    pergunta: FaqDraft | None = None
    loja: StoreDraft | None = None
    rede: SocialDraft | None = None
    nota: NoteDraft | None = None


class IngestResult(BaseModel):
    items: list[DraftItem] = Field(default_factory=list)
