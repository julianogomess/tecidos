"""Grafo do agente de entrada: read (imagens -> texto) -> draft (texto -> itens) -> match (itens -> rascunhos).

As etapas "entender" e "transformar" da spec acontecem numa chamada só (draft), com saída estruturada:
o modelo decide o tipo de cada informação e já preenche os campos, o que gasta uma chamada por parte.
"""

import logging
from typing import TypedDict

from langgraph.graph import END, START, StateGraph

from atendimento_tecidos.content import content_to_dict, get_content
from atendimento_tecidos.ingest.match import to_draft
from atendimento_tecidos.ingest.prompts import (
    draft_system_prompt,
    draft_user_prompt,
    vision_system_prompt,
    vision_user_prompt,
)
from atendimento_tecidos.ingest.schemas import IngestResult, Transcription

logger = logging.getLogger(__name__)

# o material vai ao modelo em partes deste tamanho (caracteres), quebradas em linhas
PART_CHARS = 12_000
IMAGES_PER_CALL = 4


class IngestState(TypedDict, total=False):
    filename: str
    text: str
    images: list[bytes]
    items: list
    drafts: list[dict]


class IngestError(RuntimeError):
    """Falha que vira o status 'falhou' do envio, com uma mensagem para a dona da loja."""


def split_parts(text: str, size: int = PART_CHARS) -> list[str]:
    parts, current = [], ""
    for line in text.splitlines(keepends=True):
        while len(line) > size:  # linha gigante (ex.: texto sem quebras)
            if current:
                parts.append(current)
                current = ""
            parts.append(line[:size])
            line = line[size:]
        if len(current) + len(line) > size and current:
            parts.append(current)
            current = ""
        current += line
    if current.strip():
        parts.append(current)
    return parts


def build_ingest_graph(llm_text, llm_vision):
    async def read(state: IngestState) -> dict:
        images = state.get("images") or []
        if not images:
            return {}
        texts = []
        for start in range(0, len(images), IMAGES_PER_CALL):
            result = await llm_vision.generate_structured_with_images(
                vision_system_prompt(), vision_user_prompt(state.get("filename") or "imagem"),
                images[start:start + IMAGES_PER_CALL], Transcription,
            )
            if not result.success:
                raise IngestError("Não consegui ler a imagem agora. Tente de novo em alguns minutos.")
            texts.append(result.data.text)
        joined = "\n\n".join(t for t in [state.get("text") or "", *texts] if t.strip())
        return {"text": joined}

    async def draft(state: IngestState) -> dict:
        text = (state.get("text") or "").strip()
        if not text:
            raise IngestError("Não encontrei texto nesse envio.")
        content = get_content()
        system = draft_system_prompt(content)
        parts = split_parts(text)
        items = []
        for i, part in enumerate(parts, start=1):
            result = await llm_text.generate_structured(
                system, draft_user_prompt(state.get("filename") or "texto", part, i, len(parts)), IngestResult,
            )
            if not result.success:
                raise IngestError("Não consegui organizar esse envio agora. Tente de novo em alguns minutos.")
            items.extend(result.data.items)
        logger.info("🧩 Ingest found %d item(s) in %d part(s)", len(items), len(parts))
        return {"items": items}

    async def match(state: IngestState) -> dict:
        snapshot = content_to_dict(get_content())
        drafts = [d for d in (to_draft(snapshot, item) for item in state.get("items") or []) if d is not None]
        return {"drafts": drafts}

    graph = StateGraph(IngestState)
    graph.add_node("read", read)
    graph.add_node("draft", draft)
    graph.add_node("match", match)
    graph.add_edge(START, "read")
    graph.add_edge("read", "draft")
    graph.add_edge("draft", "match")
    graph.add_edge("match", END)
    return graph.compile()
