import pytest

from atendimento_tecidos.config import MAX_MODELS, PAID_MODELS, build_models, load_config


def test_sem_modelo_gratis_usa_so_os_pagos():
    assert build_models("") == PAID_MODELS
    assert build_models("   ") == PAID_MODELS


def test_modelo_gratis_vem_primeiro_e_cabe_no_limite_do_openrouter():
    models = build_models(" meta/muse-ember-1.1:free ")
    assert models[0] == "meta/muse-ember-1.1:free"
    assert models[1:] == PAID_MODELS[: MAX_MODELS - 1]
    assert len(models) == MAX_MODELS


def test_modelo_gratis_sem_sufixo_free_e_recusado():
    with pytest.raises(ValueError, match=":free"):
        build_models("openai/gpt-oss-20b")


def test_load_config_le_modelo_gratis_do_ambiente(monkeypatch):
    # sem ler o .env de verdade (load_dotenv mudaria os.environ para os outros testes)
    monkeypatch.setattr("atendimento_tecidos.config.load_dotenv", lambda: None)
    monkeypatch.setenv("OPENROUTER_API_KEY", "x")
    monkeypatch.setenv("MODELO_GRATIS", "meta/muse-ember-1.1:free")
    assert load_config().models[0] == "meta/muse-ember-1.1:free"
    monkeypatch.setenv("MODELO_GRATIS", "")
    assert load_config().models == PAID_MODELS
