import json
import shutil
from pathlib import Path

import pytest

from atendimento_tecidos import content
from atendimento_tecidos.content import DEFAULT_CONTENT_DIR, get_content, load_content, validate_content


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
    get_content.cache_clear()
    try:
        assert get_content().store["nome"] == "Loja Teste"
    finally:
        monkeypatch.delenv("CONTENT_DIR")
        get_content.cache_clear()


def test_invalid_content_dir_fails_loudly(tmp_path, monkeypatch):
    """Conteúdo inválido impede a inicialização com a lista de erros."""
    d = _copy_default(tmp_path)
    _edit(d, "catalogo.json", lambda items: items[0].pop("name"))
    monkeypatch.setenv("CONTENT_DIR", str(d))
    get_content.cache_clear()
    try:
        with pytest.raises(ValueError, match="falta name"):
            get_content()
    finally:
        monkeypatch.delenv("CONTENT_DIR")
        get_content.cache_clear()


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
        "from atendimento_tecidos.company import COMPANY_NAME;"
        "from atendimento_tecidos.services.catalog_service import PRODUCTS;"
        "from atendimento_tecidos.services.faq_service import FAQ_TOPICS;"
        "from atendimento_tecidos.services.social_media_service import SOCIAL_MEDIA;"
        "from atendimento_tecidos.services.support_service import BUSINESS_HOURS, SUPPORT_WHATSAPP;"
        "wa = [s['url'] for s in SOCIAL_MEDIA if s['network'] == 'whatsapp'][0];"
        "print(COMPANY_NAME, PRODUCTS[0]['name'], 'novo' in FAQ_TOPICS, BUSINESS_HOURS, SUPPORT_WHATSAPP == wa, sep='|')"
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


def test_products_get_unit_metro_by_default():
    """Sem unit, o produto é vendido por metro; unit aceita metro ou peça."""
    data = load_content(DEFAULT_CONTENT_DIR)
    assert all(p["unit"] == "metro" for p in data.products)
    assert all(p["category"] for p in data.products)


def test_validate_accepts_ready_made_piece(tmp_path):
    """Uma peça pronta (unit=peça) é válida e mantém o preço da peça."""
    d = _copy_default(tmp_path)
    _edit(d, "catalogo.json", lambda items: items[0].update(unit="peça", category="Peças prontas", price=69.9))
    assert validate_content(d) == []
    first = load_content(d).products[0]
    assert (first["unit"], first["price"]) == ("peça", 69.9)


def test_validate_rejects_bad_unit_and_missing_category(tmp_path):
    """unit só aceita metro ou peça; category é obrigatória."""
    d = _copy_default(tmp_path)
    _edit(d, "catalogo.json", lambda items: (items[0].update(unit="caixa"), items[1].pop("category")))
    errors = validate_content(d)
    assert any("item 1" in e and "unit" in e for e in errors)
    assert "catalogo.json, item 2: falta category" in errors
