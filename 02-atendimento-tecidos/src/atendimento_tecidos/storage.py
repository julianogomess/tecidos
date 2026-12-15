"""Persistência em SQLite: chamados, sessões, deduplicação, handoff e limites."""

import asyncio
import datetime as dt
import json
import secrets
from collections.abc import Callable
from pathlib import Path

import aiosqlite

from atendimento_tecidos.utils.text import normalize

MAX_INTERESTS = 5

_SCHEMA = """
CREATE TABLE IF NOT EXISTS seen_messages (id TEXT PRIMARY KEY, at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS counters (name TEXT PRIMARY KEY, value INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS tickets (
    protocol TEXT PRIMARY KEY, customer_name TEXT NOT NULL, subject TEXT NOT NULL,
    customer_phone TEXT, attendant TEXT NOT NULL, notified INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS handoffs (
    phone TEXT PRIMARY KEY, protocol TEXT NOT NULL, attendant TEXT NOT NULL,
    expires_at TEXT NOT NULL, last_notice_at TEXT
);
-- uma linha por sessão de conversa; o id nunca é reaproveitado (o histórico fica no checkpointer)
CREATE TABLE IF NOT EXISTS conversation_threads (thread_id TEXT PRIMARY KEY, phone TEXT NOT NULL, last_seen TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS conversation_threads_phone ON conversation_threads (phone, last_seen);
CREATE TABLE IF NOT EXISTS rate_events (phone TEXT NOT NULL, at TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS rate_events_phone_at ON rate_events (phone, at);
CREATE TABLE IF NOT EXISTS flags (key TEXT PRIMARY KEY, at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS customer_profiles (
    phone TEXT PRIMARY KEY, name TEXT, interests TEXT NOT NULL DEFAULT '[]', notes TEXT,
    updated_at TEXT NOT NULL
);
-- anotações das donas da loja na página de testes (/teste)
CREATE TABLE IF NOT EXISTS test_feedback (
    id INTEGER PRIMARY KEY AUTOINCREMENT, chat_id TEXT NOT NULL, question TEXT NOT NULL,
    answer TEXT NOT NULL, rating TEXT NOT NULL, comment TEXT NOT NULL, created_at TEXT NOT NULL
);
"""


def _utcnow() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def _iso(value: dt.datetime) -> str:
    return value.astimezone(dt.timezone.utc).isoformat()


def _parse(value: str | None) -> dt.datetime | None:
    return dt.datetime.fromisoformat(value) if value else None


class Store:
    def __init__(self, db: aiosqlite.Connection, now: Callable[[], dt.datetime]) -> None:
        self._db = db
        self._now = now
        self._lock = asyncio.Lock()

    @classmethod
    async def open(cls, path: Path, now: Callable[[], dt.datetime] | None = None) -> "Store":
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        db = await aiosqlite.connect(path)
        await db.execute("PRAGMA journal_mode=WAL")
        await db.executescript(_SCHEMA)
        await db.commit()
        return cls(db, now or _utcnow)

    def now(self) -> dt.datetime:
        return self._now()

    async def close(self) -> None:
        await self._db.close()

    async def _next_counter(self, name: str) -> int:
        await self._db.execute(
            "INSERT INTO counters (name, value) VALUES (?, 1) "
            "ON CONFLICT(name) DO UPDATE SET value = value + 1",
            (name,),
        )
        async with self._db.execute("SELECT value FROM counters WHERE name = ?", (name,)) as cur:
            return (await cur.fetchone())[0]

    async def mark_message_seen(self, message_id: str) -> bool:
        async with self._lock:
            cur = await self._db.execute(
                "INSERT OR IGNORE INTO seen_messages (id, at) VALUES (?, ?)",
                (message_id, _iso(self._now())),
            )
            await self._db.commit()
            return cur.rowcount == 1

    async def next_ticket(
        self, customer_name: str, subject: str, customer_phone: str | None, attendants: list[str]
    ) -> dict:
        if not attendants:
            raise ValueError("Nenhum atendente cadastrado")
        async with self._lock:
            number = await self._next_counter("ticket")
            turn = await self._next_counter("attendant")
            attendant = attendants[(turn - 1) % len(attendants)]
            protocol = f"AUR-{number:06d}"
            await self._db.execute(
                "INSERT INTO tickets (protocol, customer_name, subject, customer_phone, attendant, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (protocol, customer_name, subject, customer_phone, attendant, _iso(self._now())),
            )
            await self._db.commit()
            return {"protocol": protocol, "attendant": attendant}

    async def get_ticket(self, protocol: str) -> dict | None:
        async with self._db.execute(
            "SELECT protocol, customer_name, subject, customer_phone, attendant, notified, created_at "
            "FROM tickets WHERE protocol = ?",
            (protocol,),
        ) as cur:
            row = await cur.fetchone()
        if row is None:
            return None
        keys = ("protocol", "customerName", "subject", "customerPhone", "attendant", "notified", "createdAt")
        ticket = dict(zip(keys, row))
        ticket["notified"] = bool(ticket["notified"])
        return ticket

    async def set_ticket_notified(self, protocol: str, ok: bool) -> None:
        async with self._lock:
            await self._db.execute("UPDATE tickets SET notified = ? WHERE protocol = ?", (int(ok), protocol))
            await self._db.commit()

    async def start_handoff(self, phone: str, protocol: str, attendant: str, hours: int) -> None:
        expires = self._now() + dt.timedelta(hours=hours)
        async with self._lock:
            await self._db.execute(
                "INSERT OR REPLACE INTO handoffs (phone, protocol, attendant, expires_at, last_notice_at) "
                "VALUES (?, ?, ?, ?, NULL)",
                (phone, protocol, attendant, _iso(expires)),
            )
            await self._db.commit()

    async def active_handoff(self, phone: str) -> dict | None:
        async with self._db.execute(
            "SELECT protocol, attendant, expires_at, last_notice_at FROM handoffs WHERE phone = ?", (phone,)
        ) as cur:
            row = await cur.fetchone()
        if row is None or _parse(row[2]) <= self._now():
            return None
        return {"protocol": row[0], "attendant": row[1], "lastNoticeAt": _parse(row[3])}

    async def touch_handoff_notice(self, phone: str) -> None:
        async with self._lock:
            await self._db.execute(
                "UPDATE handoffs SET last_notice_at = ? WHERE phone = ?", (_iso(self._now()), phone)
            )
            await self._db.commit()

    async def end_handoff(self, protocol: str) -> bool:
        async with self._lock:
            cur = await self._db.execute(
                "DELETE FROM handoffs WHERE protocol = ? AND expires_at > ?", (protocol, _iso(self._now()))
            )
            await self._db.commit()
            return cur.rowcount > 0

    async def session_thread(self, phone: str, timeout_hours: int) -> str:
        """Sessão atual da cliente; uma nova (id inédito) após `timeout_hours` sem mensagens."""
        now = self._now()
        async with self._lock:
            async with self._db.execute(
                "SELECT thread_id, last_seen FROM conversation_threads WHERE phone = ? "
                "ORDER BY last_seen DESC LIMIT 1",
                (phone,),
            ) as cur:
                row = await cur.fetchone()
            if row is None or now - _parse(row[1]) > dt.timedelta(hours=timeout_hours):
                thread_id = f"{phone}:{secrets.token_hex(6)}"
            else:
                thread_id = row[0]
            await self._db.execute(
                "INSERT OR REPLACE INTO conversation_threads (thread_id, phone, last_seen) VALUES (?, ?, ?)",
                (thread_id, phone, _iso(now)),
            )
            await self._db.commit()
            return thread_id

    async def hit_rate_limit(self, phone: str, limit: int = 30) -> bool:
        now = self._now()
        since = _iso(now - dt.timedelta(hours=1))
        async with self._lock:
            await self._db.execute("DELETE FROM rate_events WHERE phone = ? AND at <= ?", (phone, since))
            async with self._db.execute("SELECT COUNT(*) FROM rate_events WHERE phone = ?", (phone,)) as cur:
                count = (await cur.fetchone())[0]
            await self._db.execute("INSERT INTO rate_events (phone, at) VALUES (?, ?)", (phone, _iso(now)))
            await self._db.commit()
            return count >= limit

    async def once_per(self, key: str, minutes: int) -> bool:
        """True (e registra) se `key` não foi marcado nos últimos `minutes` minutos."""
        now = self._now()
        async with self._lock:
            async with self._db.execute("SELECT at FROM flags WHERE key = ?", (key,)) as cur:
                row = await cur.fetchone()
            if row is not None and now - _parse(row[0]) < dt.timedelta(minutes=minutes):
                return False
            await self._db.execute("INSERT OR REPLACE INTO flags (key, at) VALUES (?, ?)", (key, _iso(now)))
            await self._db.commit()
            return True

    async def add_feedback(self, chat_id: str, question: str, answer: str, rating: str, comment: str) -> None:
        async with self._lock:
            await self._db.execute(
                "INSERT INTO test_feedback (chat_id, question, answer, rating, comment, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (chat_id, question, answer, rating, comment, _iso(self._now())),
            )
            await self._db.commit()

    async def list_feedback(self, limit: int = 500) -> list[dict]:
        """Anotações mais recentes primeiro."""
        async with self._db.execute(
            "SELECT chat_id, question, answer, rating, comment, created_at FROM test_feedback "
            "ORDER BY id DESC LIMIT ?",
            (limit,),
        ) as cur:
            rows = await cur.fetchall()
        keys = ("chatId", "pergunta", "resposta", "avaliacao", "comentario", "criadaEm")
        return [dict(zip(keys, row)) for row in rows]

    async def get_profile(self, phone: str) -> dict | None:
        async with self._db.execute(
            "SELECT name, interests, notes FROM customer_profiles WHERE phone = ?", (phone,)
        ) as cur:
            row = await cur.fetchone()
        if row is None:
            return None
        async with self._db.execute(
            "SELECT protocol FROM tickets WHERE customer_phone = ? ORDER BY rowid DESC LIMIT 3", (phone,)
        ) as cur:
            tickets = [r[0] for r in await cur.fetchall()]
        return {"name": row[0], "interests": json.loads(row[1]), "notes": row[2], "recentTickets": tickets}

    async def update_profile(
        self, phone: str, *, name: str | None = None, interest: str | None = None, notes: str | None = None
    ) -> None:
        """Junta dados ao perfil: valores vazios não apagam; interesses mais recentes primeiro."""
        name, interest, notes = (v.strip() if isinstance(v, str) and v.strip() else None for v in (name, interest, notes))
        async with self._lock:
            async with self._db.execute(
                "SELECT name, interests, notes FROM customer_profiles WHERE phone = ?", (phone,)
            ) as cur:
                row = await cur.fetchone()
            old_name, interests, old_notes = (row[0], json.loads(row[1]), row[2]) if row else (None, [], None)
            if interest:
                key = normalize(interest)
                interests = [interest, *[i for i in interests if normalize(i) != key]][:MAX_INTERESTS]
            await self._db.execute(
                "INSERT OR REPLACE INTO customer_profiles (phone, name, interests, notes, updated_at) "
                "VALUES (?, ?, ?, ?, ?)",
                (phone, name or old_name, json.dumps(interests, ensure_ascii=False), notes or old_notes,
                 _iso(self._now())),
            )
            await self._db.commit()

    async def purge_older_than(self, days: int = 90) -> list[str]:
        """Apaga dados antigos; devolve os ids das sessões expiradas (para apagar o histórico delas)."""
        cutoff = _iso(self._now() - dt.timedelta(days=days))
        async with self._lock:
            async with self._db.execute(
                "SELECT thread_id FROM conversation_threads WHERE last_seen < ?", (cutoff,)
            ) as cur:
                expired = [r[0] for r in await cur.fetchall()]
            for table, column in (
                ("seen_messages", "at"), ("conversation_threads", "last_seen"), ("rate_events", "at"),
                ("flags", "at"), ("tickets", "created_at"), ("handoffs", "expires_at"),
                ("customer_profiles", "updated_at"), ("test_feedback", "created_at"),
            ):
                await self._db.execute(f"DELETE FROM {table} WHERE {column} < ?", (cutoff,))
            await self._db.commit()
        return expired
