"""Fila do agente de entrada: recebe envios do portal e os processa um de cada vez, em segundo plano.

Status do envio: recebida -> lendo -> organizando -> pronta | falhou. Envios parados no meio (o
servidor reiniciou) voltam para a fila na subida. Os logs mostram só id, tipo, tamanho e status.
"""

import asyncio
import contextlib
import hashlib
import logging
from pathlib import Path

from atendimento_tecidos.content import content_version
from atendimento_tecidos.ingest.extract import MIME, UnsupportedFile, extract, sniff
from atendimento_tecidos.ingest.graph import IngestError
from atendimento_tecidos.portal.repository import PortalRepository

logger = logging.getLogger(__name__)

FILE_RETENTION_DAYS = 90
CLEANUP_EVERY_SECONDS = 24 * 60 * 60
GENERIC_FAILURE = "Não consegui ler esse envio agora. Tente de novo mais tarde ou edite à mão."


class IngestService:
    def __init__(self, repo: PortalRepository, graph, files_dir: Path) -> None:
        self.repo = repo
        self.graph = graph
        self.files_dir = Path(files_dir)
        self.files_dir.mkdir(parents=True, exist_ok=True)
        self.queue: asyncio.Queue[int] = asyncio.Queue()
        self._tasks: list[asyncio.Task] = []

    async def start(self) -> None:
        for source_id in await self.repo.pending_sources():
            await self.repo.update_source(source_id, status="recebida")
            self.queue.put_nowait(source_id)
        self._tasks = [asyncio.create_task(self._worker()), asyncio.create_task(self._cleanup_daily())]

    async def stop(self) -> None:
        for task in self._tasks:
            task.cancel()
        for task in self._tasks:
            with contextlib.suppress(asyncio.CancelledError):
                await task

    async def submit_file(self, data: bytes, filename: str, author: str) -> dict:
        kind = sniff(data, filename)  # UnsupportedFile vira 422 no portal
        digest = hashlib.sha256(data).hexdigest()
        duplicate = await self.repo.find_source_by_sha(digest)
        safe_name = Path(filename or "arquivo").name[:120]
        source_id = await self.repo.add_source(
            "arquivo", author, filename=safe_name, mime=MIME[kind], size=len(data), sha256=digest,
        )
        path = self.files_dir / str(source_id)
        await asyncio.to_thread(path.write_bytes, data)
        await self.repo.update_source(source_id, path=str(path))
        self.queue.put_nowait(source_id)
        logger.info("📥 Source %d received (%s, %d bytes)", source_id, kind, len(data))
        return {"id": source_id, "duplicate": duplicate}

    async def submit_text(self, text: str, author: str) -> dict:
        source_id = await self.repo.add_source("texto", author, extracted_text=text, size=len(text))
        self.queue.put_nowait(source_id)
        logger.info("📥 Source %d received (texto, %d chars)", source_id, len(text))
        return {"id": source_id, "duplicate": None}

    async def _worker(self) -> None:
        while True:
            source_id = await self.queue.get()
            try:
                await self.process(source_id)
            except Exception:  # noqa: BLE001
                logger.exception("❌ Ingest worker failed on source %d", source_id)
            finally:
                self.queue.task_done()

    async def process(self, source_id: int) -> None:
        source = await self.repo.get_source(source_id, with_text=True)
        if source is None:
            return
        try:
            await self.repo.update_source(source_id, status="lendo", error=None)
            text, images = source.get("extracted_text") or "", []
            if source["kind"] == "arquivo":
                data = await asyncio.to_thread(Path(source["path"]).read_bytes)
                kind = sniff(data, source["filename"] or "")
                extracted = await asyncio.to_thread(extract, data, kind)
                text, images = extracted.text, extracted.images
            await self.repo.update_source(source_id, status="organizando")
            result = await self.graph.ainvoke({"filename": source["filename"] or "texto", "text": text, "images": images})
            await self.repo.update_source(source_id, extracted_text=result.get("text") or text)
            version = content_version()
            for draft in result.get("drafts") or []:
                await self.repo.add_draft(
                    source_id=source_id, type=draft["type"], action=draft["action"], target_key=draft["target_key"],
                    payload=draft["payload"], missing=draft["missing"], base_version=version,
                    title=draft["title"], reason=draft["reason"],
                )
            count = len(result.get("drafts") or [])
            await self.repo.update_source(
                source_id, status="pronta",
                error=None if count else "Não encontrei nada novo para o atendimento nesse envio.",
            )
            logger.info("✅ Source %d ready (%d draft(s))", source_id, count)
        except (UnsupportedFile, IngestError) as exc:
            await self.repo.update_source(source_id, status="falhou", error=str(exc))
            logger.warning("⚠️  Source %d failed: %s", source_id, type(exc).__name__)
        except Exception as exc:  # noqa: BLE001
            await self.repo.update_source(source_id, status="falhou", error=GENERIC_FAILURE)
            logger.error("❌ Source %d failed: %s", source_id, type(exc).__name__)

    async def purge_old_files(self) -> int:
        removed = 0
        for source_id, path in await self.repo.old_source_files(FILE_RETENTION_DAYS):
            with contextlib.suppress(FileNotFoundError):
                Path(path).unlink()
            await self.repo.update_source(source_id, path=None)
            removed += 1
        return removed

    async def _cleanup_daily(self) -> None:
        while True:
            try:
                removed = await self.purge_old_files()
                if removed:
                    logger.info("🧹 %d old portal file(s) removed", removed)
            except Exception as exc:  # noqa: BLE001
                logger.error("❌ Portal file cleanup failed: %s", exc)
            await asyncio.sleep(CLEANUP_EVERY_SECONDS)
