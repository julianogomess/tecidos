import json
import shutil
from pathlib import Path

import pytest

from atendimento_tecidos import content
from atendimento_tecidos.content import (
    DEFAULT_CONTENT_DIR,
    content_from_dict,
    content_to_dict,
    get_content,
    load_content,
    reset_content,
    validate_content,
)


def _copy_default(tmp_path: Path) -> Path:
    target = tmp_path / "conteudo"
    shutil.copytree(DEFAULT_CONTENT_DIR, target)
    return target


def _edit(directory: Path, filename: str, change) -> None:
    path = directory / filename
    data = json.loads(path.read_text(encoding="utf-8"))
    change(data)
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def test_default_content_matches_current_data():
    """O conteúdo padrão traz os 12 produtos, 6 FAQs, 5 redes e o nome da loja."""
    data = load_content(DEFAULT_CONTENT_DIR)
    assert len(data.products) == 12
    assert len(data.faq) == 6
    assert len(data.social) == 5
    assert data.store["nome"] == "Tecidos Aurora"
    assert validate_content(DEFAULT_CONTENT_DIR) == []


def test_validate_reports_missing_field(tmp_path):
    """Produto sem preço é apontado com arquivo, posição e campo."""
    d = _copy_default(tmp_path)
    _edit(d, "catalogo.json", lambda items: items[2].pop("price"))
    assert "catalogo.json, item 3: falta price" in validate_content(d)


def test_validate_rejects_bad_marketplace(tmp_path):
    """Só mercado_livre e shopee são marketplaces aceitos."""
    d = _copy_default(tmp_path)
    _edit(d, "catalogo.json", lambda items: items[0].update(marketplace="amazon"))
    errors = validate_content(d)
    assert any("item 1" in e and "marketplace" in e for e in errors)


def test_validate_rejects_duplicate_faq_id(tmp_path):
    """IDs de FAQ repetidos são rejeitados."""
    d = _copy_default(tmp_path)
    _edit(d, "faq.json", lambda items: items[1].update(id=items[0]["id"]))
    assert any("faq.json" in e and "repetido" in e for e in validate_content(d))


def test_validate_reports_missing_file(tmp_path):
    """Arquivo ausente ou JSON inválido vira erro legível, sem exceção."""
    d = _copy_default(tmp_path)
    (d / "redes.json").unlink()
    (d / "faq.json").write_text("{ruim", encoding="utf-8")
    errors = validate_content(d)
    assert any("redes.json" in e for e in errors)
    assert any("faq.json" in e for e in errors)


def test_content_dir_env_overrides_default(tmp_path, monkeypatch):
    """CONTENT_DIR aponta para outra pasta de conteúdo."""
    d = _copy_default(tmp_path)
    _edit(d, "loja.json", lambda store: store.update(nome="Loja Teste"))
    monkeypatch.setenv("CONTENT_DIR", str(d))
    reset_content()
    try:
        assert get_content().store["nome"] == "Loja Teste"
    finally:
        monkeypatch.delenv("CONTENT_DIR")
        reset_content()


def test_invalid_content_dir_fails_loudly(tmp_path, monkeypatch):
    """Conteúdo inválido impede a inicialização com a lista de erros."""
    d = _copy_default(tmp_path)
    _edit(d, "catalogo.json", lambda items: items[0].pop("name"))
    monkeypatch.setenv("CONTENT_DIR", str(d))
    reset_content()
    try:
        with pytest.raises(ValueError, match="falta name"):
            get_content()
    finally:
        monkeypatch.delenv("CONTENT_DIR")
        reset_content()


def test_cli_validate(tmp_path, capsys):
    """O comando 'validar' devolve 0 com conteúdo válido e 1 com erros."""
    d = _copy_default(tmp_path)
    assert content.main(["validar", str(d)]) == 0
    _edit(d, "catalogo.json", lambda items: items[0].pop("url"))
    assert content.main(["validar", str(d)]) == 1
    assert "falta url" in capsys.readouterr().out


def test_services_use_content_dir(tmp_path):
    """Com CONTENT_DIR, nome da loja, catálogo, FAQ, redes e horário vêm dos arquivos."""
    import os
    import subprocess
    import sys

    d = _copy_default(tmp_path)
    _edit(d, "loja.json", lambda s: s.update(nome="Loja Teste", horario="todo dia", whatsappLink="https://wa.me/5511000000000"))
    _edit(d, "catalogo.json", lambda items: items[0].update(name="Tecido Único"))
    _edit(d, "faq.json", lambda items: items.append({"id": "novo", "question": "Nova?", "answer": "Sim."}))
    code = (
        "from atendimento_tecidos.company import company_name;"
        "from atendimento_tecidos.services.catalog_service import products;"
        "from atendimento_tecidos.services.faq_service import faq_topics;"
        "from atendimento_tecidos.services.social_media_service import social_links;"
        "from atendimento_tecidos.services.support_service import business_hours, support_whatsapp;"
        "wa = [s['url'] for s in social_links() if s['network'] == 'whatsapp'][0];"
        "print(company_name(), products()[0]['name'], 'novo' in faq_topics(), business_hours(), support_whatsapp() == wa, sep='|')"
    )
    env = {**os.environ, "CONTENT_DIR": str(d), "PYTHONUTF8": "1"}
    out = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, encoding="utf-8")
    assert out.returncode == 0, out.stderr
    assert out.stdout.strip() == "Loja Teste|Tecido Único|True|todo dia|True"


@pytest.mark.parametrize("change", [lambda s: s.pop("emailPrivacidade"), lambda s: s.update(emailPrivacidade="")])
def test_privacy_email_is_optional(tmp_path, change):
    """emailPrivacidade pode faltar ou ficar vazio: o conteúdo continua válido."""
    d = _copy_default(tmp_path)
    _edit(d, "loja.json", change)
    assert validate_content(d) == []
    assert load_content(d).store["emailPrivacidade"] == ""


def test_legacy_products_become_one_offer():
    """O formato antigo vira um produto com uma oferta de varejo; sem unit, vale metro."""
    data = load_content(DEFAULT_CONTENT_DIR)
    assert all(p["category"] for p in data.products)
    for p in data.products:
        assert len(p["offers"]) == 1
        offer = p["offers"][0]
        assert offer["unit"] == "metro" and offer["mode"] == "varejo"
        assert offer["channel"] in ("shopee", "mercado_livre") and offer["url"]
        assert isinstance(p["colors"], list) and p["attributes"] == {}
        assert "price" not in p and "marketplace" not in p


def test_validate_accepts_ready_made_piece(tmp_path):
    """Uma peça pronta (unit=peça) é válida e mantém o preço da peça."""
    d = _copy_default(tmp_path)
    _edit(d, "catalogo.json", lambda items: items[0].update(unit="peça", category="Peças prontas", price=69.9))
    assert validate_content(d) == []
    offer = load_content(d).products[0]["offers"][0]
    assert (offer["unit"], offer["price"]) == ("peça", 69.9)


def test_validate_rejects_bad_unit_and_missing_category(tmp_path):
    """unit só aceita as unidades conhecidas; category é obrigatória."""
    d = _copy_default(tmp_path)
    _edit(d, "catalogo.json", lambda items: (items[0].update(unit="caixa"), items[1].pop("category")))
    errors = validate_content(d)
    assert any("item 1" in e and "unit" in e for e in errors)
    assert "catalogo.json, item 2: falta category" in errors


def _snapshot() -> dict:
    return content_to_dict(load_content(DEFAULT_CONTENT_DIR))


def _product(**changes) -> dict:
    product = {
        "id": 50, "name": "Linho Listrado", "category": "Linho", "fabricType": "linho",
        "attributes": {"largura": "1,40 m"},
        "offers": [{"channel": "loja", "price": 89.0, "unit": "quilo"}],
    }
    product.update(changes)
    return product


def test_snapshot_round_trip():
    """content_to_dict e content_from_dict preservam o conteúdo."""
    original = load_content(DEFAULT_CONTENT_DIR)
    again, errors = content_from_dict(content_to_dict(original))
    assert errors == []
    assert again == original


def test_store_only_product_is_valid():
    """Produto só na loja física, sem link, com várias ofertas e características, é válido."""
    data = _snapshot()
    data["catalogo"].append(_product(offers=[
        {"channel": "loja", "price": 89.0, "unit": "quilo"},
        {"channel": "loja", "price": 79.0, "unit": "quilo", "mode": "atacado", "minQuantity": "rolo fechado"},
        {"channel": "shopee", "price": 26.5, "unit": "metro", "url": "https://shopee.com.br/x"},
    ]))
    content, errors = content_from_dict(data)
    assert errors == []
    assert content.products[-1]["offers"][0]["mode"] == "varejo"


@pytest.mark.parametrize("product, message", [
    (_product(offers=[]), "precisa de pelo menos uma oferta"),
    (_product(offers=[{"channel": "amazon", "price": 1, "unit": "metro"}]), "channel deve ser"),
    (_product(offers=[{"channel": "loja", "price": 1, "unit": "caixa"}]), "unit deve ser"),
    (_product(offers=[{"channel": "loja", "price": 0, "unit": "metro"}]), "price deve ser um número maior que zero"),
    (_product(offers=[{"channel": "shopee", "price": 1, "unit": "metro"}]), "oferta 1: falta url"),
    (_product(offers=[{"channel": "loja", "price": 1, "unit": "metro", "url": "https://x"}]), "url só vale"),
    (_product(offers=[{"channel": "loja", "price": 1, "unit": "metro", "mode": "promo"}]), "mode deve ser"),
    (_product(attributes={"largura": 1.4}), "attributes"),
])
def test_offer_validation(product, message):
    """Cada problema de oferta vira um erro legível, com o item e a oferta."""
    data = _snapshot()
    data["catalogo"].append(product)
    content, errors = content_from_dict(data)
    assert content is None
    assert any(message in e for e in errors), errors


def test_invalid_snapshot_returns_errors_without_raising():
    """Snapshot inválido devolve a lista de erros, sem exceção."""
    content, errors = content_from_dict({"loja": {}, "catalogo": [], "faq": [], "redes": []})
    assert content is None and errors


def test_notes_are_optional_and_validated(tmp_path):
    """notas.json é opcional; quando existe, cada nota precisa de id, title e text."""
    d = _copy_default(tmp_path)
    assert load_content(d).notes == []
    (d / "notas.json").write_text(json.dumps([{"id": "n1", "title": "Estacionamento", "text": "Tem."}]), encoding="utf-8")
    assert load_content(d).notes[0]["title"] == "Estacionamento"
    (d / "notas.json").write_text(json.dumps([{"id": "n1", "title": "Sem texto"}]), encoding="utf-8")
    assert "notas.json, item 1: falta text" in validate_content(d)


def test_cli_warns_about_legacy_format(tmp_path, capsys):
    """O 'validar' aceita o formato antigo e avisa que cada produto vira uma oferta."""
    d = _copy_default(tmp_path)
    assert content.main(["validar", str(d)]) == 0
    assert "formato antigo" in capsys.readouterr().out
