"""Persistência do portal (SQLite, no mesmo app.db): versões do conteúdo, envios, rascunhos e índice."""

import asyncio
import datetime as dt
import json
from collections.abc import Callable
from pathlib import Path

import aiosqlite

_SCHEMA = """
-- uma linha por publicação; snapshot = conteúdo inteiro ({loja, catalogo, faq, redes, notas})
CREATE TABLE IF NOT EXISTS content_versions (
    id INTEGER PRIMARY KEY AUTOINCREMENT, snapshot TEXT NOT NULL, published_by TEXT NOT NULL,
    published_at TEXT NOT NULL, summary TEXT NOT NULL
);
-- o que as donas enviaram (arquivo, texto ou formulário); o arquivo fica em disco, fora de static/
CREATE TABLE IF NOT EXISTS portal_sources (
    id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT NOT NULL, filename TEXT, mime TEXT, size INTEGER,
    sha256 TEXT, path TEXT, status TEXT NOT NULL, error TEXT, extracted_text TEXT, author TEXT NOT NULL,
    created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS portal_sources_sha ON portal_sources (sha256);
CREATE TABLE IF NOT EXISTS portal_drafts (
    id INTEGER PRIMARY KEY AUTOINCREMENT, source_id INTEGER, type TEXT NOT NULL, action TEXT NOT NULL,
    target_key TEXT, title TEXT NOT NULL DEFAULT '', reason TEXT NOT NULL DEFAULT '', payload TEXT NOT NULL,
    missing TEXT NOT NULL DEFAULT '[]', status TEXT NOT NULL, conflict INTEGER NOT NULL DEFAULT 0,
    base_version INTEGER, created_at TEXT NOT NULL, decided_by TEXT, decided_at TEXT
);
CREATE INDEX IF NOT EXISTS portal_drafts_status ON portal_drafts (status);
-- índice de conhecimento: pedaços das notas aprovadas
CREATE TABLE IF NOT EXISTS knowledge_chunks (
    id INTEGER PRIMARY KEY AUTOINCREMENT, note_id TEXT NOT NULL, position INTEGER NOT NULL,
    title TEXT NOT NULL, summary TEXT NOT NULL, keywords TEXT NOT NULL, text TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS knowledge_chunks_note ON knowledge_chunks (note_id);
CREATE VIRTUAL TABLE IF NOT EXISTS knowledge_fts USING fts5(
    title, summary, keywords, text, content='knowledge_chunks', content_rowid='id',
    tokenize='unicode61 remove_diacritics 2'
);
"""

DRAFT_STATUSES = ("pendente", "aprovado", "recusado", "publicado")
SOURCE_DONE = ("pronta", "falhou")


def _utcnow() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def _iso(value: dt.datetime) -> str:
    return value.astimezone(dt.timezone.utc).isoformat()


_DRAFT_COLUMNS = (
    "id", "source_id", "type", "action", "target_key", "title", "reason", "payload", "missing", "status",
    "conflict", "base_version", "created_at", "decided_by", "decided_at",
)
_SOURCE_COLUMNS = (
    "id", "kind", "filename", "mime", "size", "sha256", "path", "status", "error", "author", "created_at",
    "updated_at",
)


def _draft(row) -> dict:
    draft = dict(zip(_DRAFT_COLUMNS, row))
    draft["payload"] = json.loads(draft["payload"])
    draft["missing"] = json.loads(draft["missing"])
    draft["conflict"] = bool(draft["conflict"])
    return draft


class PortalRepository:
    def __init__(self, db: aiosqlite.Connection, now: Callable[[], dt.datetime]) -> None:
        self.db = db
        self._now = now
        self.lock = asyncio.Lock()

    @classmethod
    async def open(cls, path: Path, now: Callable[[], dt.datetime] | None = None) -> "PortalRepository":
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        db = await aiosqlite.connect(path)
        await db.execute("PRAGMA journal_mode=WAL")
        await db.executescript(_SCHEMA)
        await db.commit()
        return cls(db, now or _utcnow)

    def now(self) -> dt.datetime:
        return self._now()

    async def close(self) -> None:
        await self.db.close()

    # ---------- versões ----------

    async def add_version(self, snapshot: dict, by: str, summary: str) -> int:
        cur = await self.db.execute(
            "INSERT INTO content_versions (snapshot, published_by, published_at, summary) VALUES (?, ?, ?, ?)",
            (json.dumps(snapshot, ensure_ascii=False), by, _iso(self._now()), summary),
        )
        await self.db.commit()
        return cur.lastrowid

    async def _version(self, sql: str, args=()) -> dict | None:
        async with self.db.execute(sql, args) as cur:
            row = await cur.fetchone()
        if row is None:
            return None
        return {
            "id": row[0], "snapshot": json.loads(row[1]), "publishedBy": row[2], "publishedAt": row[3],
            "summary": row[4],
        }

    async def latest_version(self) -> dict | None:
        return await self._version(
            "SELECT id, snapshot, published_by, published_at, summary FROM content_versions ORDER BY id DESC LIMIT 1"
        )

    async def get_version(self, version_id: int) -> dict | None:
        return await self._version(
            "SELECT id, snapshot, published_by, published_at, summary FROM content_versions WHERE id = ?",
            (version_id,),
        )

    async def list_versions(self, limit: int = 50) -> list[dict]:
        async with self.db.execute(
            "SELECT id, published_by, published_at, summary FROM content_versions ORDER BY id DESC LIMIT ?",
            (limit,),
        ) as cur:
            rows = await cur.fetchall()
        return [{"id": r[0], "publishedBy": r[1], "publishedAt": r[2], "summary": r[3]} for r in rows]

    # ---------- envios ----------

    async def add_source(
        self, kind: str, author: str, *, filename: str | None = None, mime: str | None = None,
        size: int | None = None, sha256: str | None = None, path: str | None = None,
        extracted_text: str | None = None, status: str = "recebida",
    ) -> int:
        now = _iso(self._now())
        cur = await self.db.execute(
            "INSERT INTO portal_sources (kind, filename, mime, size, sha256, path, status, extracted_text, author, "
            "created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (kind, filename, mime, size, sha256, path, status, extracted_text, author, now, now),
        )
        await self.db.commit()
        return cur.lastrowid

    async def get_source(self, source_id: int, *, with_text: bool = False) -> dict | None:
        columns = ", ".join(_SOURCE_COLUMNS) + (", extracted_text" if with_text else "")
        async with self.db.execute(f"SELECT {columns} FROM portal_sources WHERE id = ?", (source_id,)) as cur:
            row = await cur.fetchone()
        if row is None:
            return None
        source = dict(zip(_SOURCE_COLUMNS, row))
        if with_text:
            source["extracted_text"] = row[-1]
        return source

    async def find_source_by_sha(self, sha256: str) -> dict | None:
        async with self.db.execute(
            f"SELECT {', '.join(_SOURCE_COLUMNS)} FROM portal_sources WHERE sha256 = ? ORDER BY id LIMIT 1",
            (sha256,),
        ) as cur:
            row = await cur.fetchone()
        return dict(zip(_SOURCE_COLUMNS, row)) if row else None

    async def list_sources(self, limit: int = 30) -> list[dict]:
        async with self.db.execute(
            f"SELECT {', '.join(_SOURCE_COLUMNS)} FROM portal_sources ORDER BY id DESC LIMIT ?", (limit,)
        ) as cur:
            rows = await cur.fetchall()
        return [dict(zip(_SOURCE_COLUMNS, r)) for r in rows]

    async def update_source(self, source_id: int, **fields) -> None:
        allowed = {"status", "error", "extracted_text", "path"}
        assert set(fields) <= allowed, fields
        fields["updated_at"] = _iso(self._now())
        sets = ", ".join(f"{k} = ?" for k in fields)
        await self.db.execute(f"UPDATE portal_sources SET {sets} WHERE id = ?", (*fields.values(), source_id))
        await self.db.commit()

    async def pending_sources(self) -> list[int]:
        """Envios que não terminaram (ex.: o servidor reiniciou no meio): voltam para a fila."""
        async with self.db.execute(
            "SELECT id FROM portal_sources WHERE status NOT IN (?, ?) AND kind != 'formulario' ORDER BY id",
            SOURCE_DONE,
        ) as cur:
            return [r[0] for r in await cur.fetchall()]

    async def old_source_files(self, days: int) -> list[tuple[int, str]]:
        cutoff = _iso(self._now() - dt.timedelta(days=days))
        async with self.db.execute(
            "SELECT id, path FROM portal_sources WHERE path IS NOT NULL AND status IN (?, ?) AND updated_at < ?",
            (*SOURCE_DONE, cutoff),
        ) as cur:
            return [(r[0], r[1]) for r in await cur.fetchall()]

    # ---------- rascunhos ----------

    async def add_draft(
        self, *, source_id: int | None, type: str, action: str, target_key: str | None, payload: dict,
        missing: list[str] | None = None, base_version: int | None = None, title: str = "", reason: str = "",
    ) -> int:
        cur = await self.db.execute(
            "INSERT INTO portal_drafts (source_id, type, action, target_key, title, reason, payload, missing, status, "
            "base_version, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'pendente', ?, ?)",
            (
                source_id, type, action, target_key, title, reason, json.dumps(payload, ensure_ascii=False),
                json.dumps(missing or [], ensure_ascii=False), base_version, _iso(self._now()),
            ),
        )
        await self.db.commit()
        return cur.lastrowid

    async def get_draft(self, draft_id: int) -> dict | None:
        async with self.db.execute(
            f"SELECT {', '.join(_DRAFT_COLUMNS)} FROM portal_drafts WHERE id = ?", (draft_id,)
        ) as cur:
            row = await cur.fetchone()
        return _draft(row) if row else None

    async def list_drafts(self, status: str | None = None, source_id: int | None = None) -> list[dict]:
        where, args = [], []
        if status is not None:
            where.append("status = ?")
            args.append(status)
        if source_id is not None:
            where.append("source_id = ?")
            args.append(source_id)
        sql = f"SELECT {', '.join(_DRAFT_COLUMNS)} FROM portal_drafts"
        if where:
            sql += " WHERE " + " AND ".join(where)
        async with self.db.execute(sql + " ORDER BY id", args) as cur:
            return [_draft(r) for r in await cur.fetchall()]

    async def update_draft(self, draft_id: int, **fields) -> None:
        allowed = {"payload", "missing", "status", "conflict", "decided_by", "base_version", "title", "target_key"}
        assert set(fields) <= allowed, fields
        if "payload" in fields:
            fields["payload"] = json.dumps(fields["payload"], ensure_ascii=False)
        if "missing" in fields:
            fields["missing"] = json.dumps(fields["missing"], ensure_ascii=False)
        if "conflict" in fields:
            fields["conflict"] = int(bool(fields["conflict"]))
        if "status" in fields and fields["status"] != "pendente":
            fields["decided_at"] = _iso(self._now())
        sets = ", ".join(f"{k} = ?" for k in fields)
        await self.db.execute(f"UPDATE portal_drafts SET {sets} WHERE id = ?", (*fields.values(), draft_id))
        await self.db.commit()

    async def count_drafts(self, status: str) -> int:
        async with self.db.execute("SELECT COUNT(*) FROM portal_drafts WHERE status = ?", (status,)) as cur:
            return (await cur.fetchone())[0]
