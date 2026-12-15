import hashlib
import hmac

from atendimento_tecidos.whatsapp.parsing import IncomingMessage, parse_webhook, verify_signature
from tests.fakes import wa_payload, wa_text

SECRET = "segredo-do-app"


def _sign(raw: bytes, secret: str = SECRET) -> str:
    return "sha256=" + hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()


def test_parse_text_message_with_profile_name():
    """Mensagem de texto vira IncomingMessage com wa_id, nome do perfil e texto."""
    payload = wa_payload(
        wa_text("quero linho"),
        contacts=[{"wa_id": "5511988887777", "profile": {"name": "Ana Paula"}}],
    )
    assert parse_webhook(payload) == [
        IncomingMessage(id="wamid.1", wa_id="5511988887777", profile_name="Ana Paula", kind="text", text="quero linho")
    ]


def test_parse_non_text_message():
    """Áudio, imagem e figurinha viram kind='other' sem texto."""
    audio = {"from": "5511988887777", "id": "wamid.2", "type": "audio", "audio": {"id": "m1"}}
    [msg] = parse_webhook(wa_payload(audio))
    assert (msg.kind, msg.text, msg.profile_name) == ("other", None, None)


def test_status_events_ignored():
    """Eventos de status (entregue/lido) não geram mensagens."""
    payload = wa_payload(statuses=[{"id": "wamid.x", "status": "read", "recipient_id": "5511988887777"}])
    assert parse_webhook(payload) == []


def test_parse_keeps_wa_id_unchanged():
    """O número vem exatamente como a Meta mandou (sem o 9º dígito, se faltar)."""
    [msg] = parse_webhook(wa_payload(wa_text("oi", wa_id="551188887777")))
    assert msg.wa_id == "551188887777"


def test_parse_malformed_payload_returns_empty():
    """Corpo fora do formato esperado não levanta erro."""
    assert parse_webhook({}) == []
    assert parse_webhook({"entry": [{"changes": [{"value": {"messages": [{"type": "text"}]}}]}]}) == []
    assert parse_webhook({"entry": "x"}) == []


def test_verify_signature():
    """Assinatura válida passa; ausente, errada ou de outro segredo falha."""
    raw = b'{"a": 1}'
    assert verify_signature(raw, _sign(raw), SECRET) is True
    assert verify_signature(raw, None, SECRET) is False
    assert verify_signature(raw, "sha256=00", SECRET) is False
    assert verify_signature(raw, _sign(raw, "outro"), SECRET) is False
    assert verify_signature(raw + b" ", _sign(raw), SECRET) is False
