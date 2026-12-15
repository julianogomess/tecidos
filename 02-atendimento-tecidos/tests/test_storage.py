import asyncio
import datetime as dt

import pytest

from atendimento_tecidos.storage import Store

T0 = dt.datetime(2026, 12, 14, 12, 0, tzinfo=dt.timezone.utc)


class Clock:
    def __init__(self) -> None:
        self.now = T0

    def __call__(self) -> dt.datetime:
        return self.now

    def advance(self, **kwargs) -> None:
        self.now += dt.timedelta(**kwargs)


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
async def store(tmp_path, clock):
    s = await Store.open(tmp_path / "app.db", now=clock)
    yield s
    await s.close()


async def test_mark_message_seen_once(store):
    """O mesmo id de mensagem só é aceito na primeira vez, mesmo em paralelo."""
    assert await store.mark_message_seen("wamid.1") is True
    assert await store.mark_message_seen("wamid.1") is False
    results = await asyncio.gather(store.mark_message_seen("wamid.2"), store.mark_message_seen("wamid.2"))
    assert sorted(results) == [False, True]


async def test_ticket_counter_survives_reopen(tmp_path, clock):
    """O contador de protocolos continua depois de fechar e reabrir o banco."""
    s = await Store.open(tmp_path / "app.db", now=clock)
    first = await s.next_ticket("Ana", "Pedido", "5511988887777", ["Mariana"])
    await s.close()
    s = await Store.open(tmp_path / "app.db", now=clock)
    second = await s.next_ticket("Bia", "Troca", None, ["Mariana"])
    await s.close()
    assert first == {"protocol": "AUR-000001", "attendant": "Mariana"}
    assert second["protocol"] == "AUR-000002"


async def test_round_robin_persists(tmp_path, clock):
    """A distribuição entre atendentes continua de onde parou após reinício."""
    team = ["Mariana", "Carlos", "Fernanda"]
    s = await Store.open(tmp_path / "app.db", now=clock)
    names = [(await s.next_ticket("Ana", "x", None, team))["attendant"] for _ in range(2)]
    await s.close()
    s = await Store.open(tmp_path / "app.db", now=clock)
    names += [(await s.next_ticket("Ana", "x", None, team))["attendant"] for _ in range(2)]
    await s.close()
    assert names == ["Mariana", "Carlos", "Fernanda", "Mariana"]


async def test_ticket_notified_flag(store):
    """O chamado nasce sem aviso e pode ser marcado como avisado."""
    t = await store.next_ticket("Ana", "Pedido", None, ["Mariana"])
    assert (await store.get_ticket(t["protocol"]))["notified"] is False
    await store.set_ticket_notified(t["protocol"], True)
    ticket = await store.get_ticket(t["protocol"])
    assert ticket["notified"] is True
    assert ticket["customerName"] == "Ana" and ticket["subject"] == "Pedido"


async def test_handoff_expires(store, clock):
    """O handoff fica ativo até o prazo e depois some."""
    await store.start_handoff("5511988887777", "AUR-000001", "Mariana", hours=24)
    active = await store.active_handoff("5511988887777")
    assert active == {"protocol": "AUR-000001", "attendant": "Mariana", "lastNoticeAt": None}
    clock.advance(hours=23, minutes=59)
    assert await store.active_handoff("5511988887777") is not None
    clock.advance(minutes=2)
    assert await store.active_handoff("5511988887777") is None


async def test_touch_handoff_notice(store, clock):
    """Registrar o aviso de handoff guarda o horário."""
    await store.start_handoff("5511988887777", "AUR-000001", "Mariana", hours=24)
    await store.touch_handoff_notice("5511988887777")
    assert (await store.active_handoff("5511988887777"))["lastNoticeAt"] == T0


async def test_end_handoff_by_protocol(store):
    """Encerrar pelo protocolo desativa o handoff; protocolo desconhecido devolve False."""
    await store.start_handoff("5511988887777", "AUR-000001", "Mariana", hours=24)
    assert await store.end_handoff("AUR-000999") is False
    assert await store.end_handoff("AUR-000001") is True
    assert await store.active_handoff("5511988887777") is None
    assert await store.end_handoff("AUR-000001") is False


async def test_session_rotates_after_timeout(store, clock):
    """A sessão continua dentro do prazo e muda depois de 12h sem mensagens."""
    first = await store.session_thread("5511988887777", timeout_hours=12)
    assert first.startswith("5511988887777:")
    clock.advance(hours=11)
    assert await store.session_thread("5511988887777", timeout_hours=12) == first
    clock.advance(hours=13)
    second = await store.session_thread("5511988887777", timeout_hours=12)
    assert second.startswith("5511988887777:") and second != first
    assert await store.session_thread("5511988887777", timeout_hours=12) == second
    other = await store.session_thread("5511900000000", timeout_hours=12)
    assert other.startswith("5511900000000:")


async def test_thread_id_never_reused_after_purge(store, clock):
    """Depois da limpeza de 90 dias, a cliente que volta ganha uma sessão nova, nunca a antiga."""
    old = await store.session_thread("5511988887777", timeout_hours=12)
    clock.advance(days=91)
    expired = await store.purge_older_than(days=90)
    assert expired == [old]
    assert await store.session_thread("5511988887777", timeout_hours=12) != old


async def test_rate_limit_after_30(store, clock):
    """Passa do limite na 31ª mensagem da hora e libera depois de uma hora."""
    results = [await store.hit_rate_limit("5511988887777", limit=30) for _ in range(31)]
    assert results[:30] == [False] * 30
    assert results[30] is True
    assert await store.hit_rate_limit("5511900000000", limit=30) is False
    clock.advance(hours=1, seconds=1)
    assert await store.hit_rate_limit("5511988887777", limit=30) is False


async def test_flag_once_per_window(store, clock):
    """Um aviso marcado só volta a ser liberado depois da janela."""
    assert await store.once_per("rate:5511988887777", minutes=60) is True
    assert await store.once_per("rate:5511988887777", minutes=60) is False
    clock.advance(minutes=61)
    assert await store.once_per("rate:5511988887777", minutes=60) is True


async def test_purge_older_than(store, clock):
    """Dados com mais de 90 dias são apagados; os recentes ficam."""
    await store.mark_message_seen("wamid.old")
    await store.session_thread("5511988887777", timeout_hours=12)
    clock.advance(days=91)
    await store.mark_message_seen("wamid.new")
    await store.purge_older_than(days=90)
    assert await store.mark_message_seen("wamid.old") is True
    assert await store.mark_message_seen("wamid.new") is False
