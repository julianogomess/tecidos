"""Publicação: rascunhos aprovados + última versão -> nova versão validada, em vigor na hora."""

import logging

from atendimento_tecidos.content import Content, content_from_dict, content_to_dict, set_content
from atendimento_tecidos.portal.drafts import apply_drafts
from atendimento_tecidos.portal.repository import PortalRepository

logger = logging.getLogger(__name__)

INITIAL_AUTHOR = "carga inicial"

# títulos das seções de empresa.json (as que não estão aqui viram o nome da chave)
_EMPRESA_TITLES = {
    "resumo": "Sobre a loja", "segmento": "Segmento", "marcas": "Marcas", "publico": "Para quem vendemos",
    "diferenciais": "Diferenciais", "tecidosEmDestaque": "Tecidos em destaque",
    "outrosTecidosCitados": "Outros tecidos", "lojas": "Lojas físicas", "contatos": "Contatos",
    "canais": "Canais de venda", "shopee": "Shopee", "categoriasDoCatalogo": "Categorias do catálogo",
}
# seções internas, que não servem para responder clientes
_EMPRESA_SKIP = {"nome", "identidadeVisual", "fontes", "pendencias", "redesNumeros"}


def _as_text(value, indent: str = "") -> str:
    if isinstance(value, dict):
        return "\n".join(
            f"{indent}- {k}: {_as_text(v, indent + '  ').strip()}" if not isinstance(v, (dict, list))
            else f"{indent}- {k}:\n{_as_text(v, indent + '  ')}"
            for k, v in value.items()
        )
    if isinstance(value, list):
        return "\n".join(
            f"{indent}- {_as_text(v, indent + '  ').strip()}" if not isinstance(v, (dict, list))
            else f"{indent}-\n{_as_text(v, indent + '  ')}"
            for v in value
        )
    return f"{indent}{value}"


def empresa_notes(empresa: dict) -> list[dict]:
    """Uma nota por seção de empresa.json (para revisão: nada disso é publicado sozinho)."""
    notes = []
    for key, value in empresa.items():
        if key in _EMPRESA_SKIP or value in (None, "", [], {}):
            continue
        notes.append({"title": _EMPRESA_TITLES.get(key, key), "text": _as_text(value).strip()})
    return notes


class Publisher:
    def __init__(self, repo: PortalRepository, indexer=None) -> None:
        self.repo = repo
        self.indexer = indexer

    async def ensure_initial(self, content: Content, empresa: dict | None = None) -> bool:
        """Sem nenhuma versão no banco, grava o conteúdo dos arquivos como versão 1.

        Devolve True quando fez a carga inicial. As seções de empresa.json viram rascunhos de nota pendentes.
        """
        async with self.repo.lock:
            if await self.repo.latest_version() is not None:
                return False
            await self.repo.add_version(content_to_dict(content), INITIAL_AUTHOR, "Conteúdo inicial (arquivos)")
            for note in empresa_notes(empresa or {}):
                await self.repo.add_draft(
                    source_id=None, type="nota", action="novo", target_key=None, payload=note,
                    title=note["title"], reason="Veio do arquivo empresa.json; confira antes de publicar.",
                )
            logger.info("📦 Initial content version stored")
            return True

    async def load_current(self) -> int:
        """Coloca em vigor a última versão publicada; devolve o número dela."""
        latest = await self.repo.latest_version()
        if latest is None:
            raise RuntimeError("Nenhuma versão de conteúdo no banco")
        content, errors = content_from_dict(latest["snapshot"])
        if errors:
            raise ValueError("Versão publicada inválida:\n- " + "\n- ".join(errors))
        set_content(content, latest["id"])
        return latest["id"]

    async def _put_in_force(self, old_snapshot: dict, content: Content, version_id: int) -> None:
        set_content(content, version_id)
        if self.indexer is not None:
            try:
                await self.indexer.sync(old_snapshot.get("notas") or [], content.notes)
            except Exception as exc:  # noqa: BLE001
                # o conteúdo já vale; o índice se refaz na próxima publicação ou subida
                logger.error("❌ Knowledge index sync failed: %s", exc)

    async def publish(self, by: str, only_ids: list[int] | None = None) -> dict:
        """Publica os rascunhos aprovados (ou só `only_ids`).

        Devolve {"version", "summary", "conflicts"} ou {"errors": [...]} sem gravar nada.
        """
        async with self.repo.lock:
            approved = await self.repo.list_drafts(status="aprovado")
            if only_ids is not None:
                approved = [d for d in approved if d["id"] in only_ids]
            if not approved:
                return {"errors": ["Nenhum rascunho aprovado para publicar."]}
            latest = await self.repo.latest_version()
            snapshot, conflicts, summary = apply_drafts(latest["snapshot"], approved)
            applied = [d for d in approved if d["id"] not in conflicts]
            for draft_id in conflicts:
                await self.repo.update_draft(draft_id, status="pendente", conflict=True)
            if not applied:
                return {"version": None, "summary": summary, "conflicts": conflicts}
            content, errors = content_from_dict(snapshot)
            if errors:
                return {"errors": errors, "conflicts": conflicts}
            version_id = await self.repo.add_version(content_to_dict(content), by, summary)
            for draft in applied:
                await self.repo.update_draft(draft["id"], status="publicado", decided_by=by)
            await self._put_in_force(latest["snapshot"], content, version_id)
            logger.info("🚀 Content version %d published (%s)", version_id, summary)
            return {"version": version_id, "summary": summary, "conflicts": conflicts}

    async def restore(self, version_id: int, by: str) -> int:
        """Volta para uma versão antiga criando uma versão nova com a mesma foto (o histórico fica)."""
        async with self.repo.lock:
            old = await self.repo.get_version(version_id)
            if old is None:
                raise KeyError(version_id)
            latest = await self.repo.latest_version()
            content, errors = content_from_dict(old["snapshot"])
            if errors:
                raise ValueError("Versão antiga inválida:\n- " + "\n- ".join(errors))
            new_id = await self.repo.add_version(
                content_to_dict(content), by, f"Voltou para a versão {version_id}"
            )
            await self._put_in_force(latest["snapshot"], content, new_id)
            return new_id
