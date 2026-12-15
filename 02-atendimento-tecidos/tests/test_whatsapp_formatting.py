from atendimento_tecidos.whatsapp.formatting import MAX_LENGTH, mask_phone, to_whatsapp


def test_formatting_sanitizes_markdown():
    """Negrito duplo vira simples e links markdown viram 'texto: link'."""
    [out] = to_whatsapp("**Linho** em [Shopee](https://shopee.com.br/x)\n### Dicas")
    assert out == "*Linho* em Shopee: https://shopee.com.br/x\n*Dicas*"


def test_short_message_single_part():
    """Mensagem curta segue inteira."""
    assert to_whatsapp("Olá! Posso ajudar?") == ["Olá! Posso ajudar?"]


def test_long_message_split_on_paragraphs():
    """Mensagem acima de 4096 caracteres é dividida em partes, quebrando entre parágrafos."""
    para = "x" * 3000
    parts = to_whatsapp(f"{para}\n\n{para}\n\n{para}")
    assert parts == [para, para, para]
    assert all(len(p) <= MAX_LENGTH for p in parts)


def test_huge_line_hard_split():
    """Uma linha gigante sem quebras é cortada sem perder texto."""
    text = "a" * 9000
    parts = to_whatsapp(text)
    assert "".join(parts) == text
    assert all(len(p) <= MAX_LENGTH for p in parts)


def test_empty_message_has_no_parts():
    """Mensagem vazia não gera envio."""
    assert to_whatsapp("   ") == []


def test_mask_phone():
    """Telefone nos logs mostra só os 4 últimos dígitos."""
    assert mask_phone("5511988887777") == "***7777"
    assert mask_phone("12") == "***"
