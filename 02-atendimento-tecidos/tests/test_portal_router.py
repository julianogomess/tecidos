import asyncio

import pytest
from fastapi.testclient import TestClient

from atendimento_tecidos.config import Settings
from atendimento_tecidos.content import DEFAULT_CONTENT_DIR, get_content, load_content
from atendimento_tecidos.portal.publisher import Publisher
from atendimento_tecidos.portal.repository import PortalRepository
from atendimento_tecidos.server import create_app

SENHA = "senha-do-portal"

PRODUCT = {
    "name": "Crepe Amanda", "category": "Crepe", "fabricType": "crepe", "colors": ["preto"], "usages": ["vestidos"],
    "attributes": {"largura": "1,50 m"},
    "offers": [{"channel": "loja", "price": 70.0, "unit": "quilo", "mode": "atacado", "minQuantity": "rolo fechado"}],
}


@pytest.fixture
def client(tmp_path):
    loop = asyncio.new_event_loop()
    repo = loop.run_until_complete(PortalRepository.open(tmp_path / "app.db"))
    publisher = Publisher(repo)
    loop.run_until_complete(publisher.ensure_initial(load_content(DEFAULT_CONTENT_DIR)))
    loop.run_until_complete(publisher.load_current())
    app = create_app(graph=object(), settings=Settings(portal_password=SENHA), publisher=publisher)
    with TestClient(app) as c:
        yield c
    loop.run_until_complete(repo.close())
    loop.close()


def _login(client, nome="Ana"):
    res = client.post("/portal/api/entrar", json={"senha": SENHA, "nome": nome})
    assert res.status_code == 204


def test_portal_off_without_password():
    """Sem PORTAL_SENHA, o portal não existe."""
    assert TestClient(create_app(graph=object())).get("/portal").status_code == 404


def test_login_and_lockout(client):
    """Senha errada dá 401; depois de 10 erros, 429; sem cookie, a API recusa."""
    assert client.get("/portal").status_code == 200
    assert client.get("/portal/api/resumo").status_code == 401
    for _ in range(10):
        assert client.post("/portal/api/entrar", json={"senha": "x", "nome": "Ana"}).status_code == 401
    assert client.post("/portal/api/entrar", json={"senha": SENHA, "nome": "Ana"}).status_code == 429


def test_session_returns_name(client):
    _login(client, "Ana Paula")
    assert client.get("/portal/api/sessao").json() == {"nome": "Ana Paula"}


def test_save_and_publish_new_product(client):
    """Um produto novo salvo e publicado entra no conteúdo em vigor na hora."""
    _login(client)
    res = client.post("/portal/api/rascunhos", json={"type": "produto", "action": "novo", "item": PRODUCT, "publicar": True})
    assert res.status_code == 200, res.text
    assert res.json()["version"] == 2
    catalog = client.get("/portal/api/conteudo").json()["conteudo"]["catalogo"]
    assert catalog[-1]["name"] == "Crepe Amanda" and catalog[-1]["offers"][0]["channel"] == "loja"
    assert get_content().products[-1]["name"] == "Crepe Amanda"
    assert client.get("/portal/api/versoes").json()["versoes"][0]["publishedBy"] == "Ana"


def test_edit_existing_records_only_changes(client):
    """Editar um item guarda só o que mudou e o valor de antes."""
    _login(client)
    faq = client.get("/portal/api/conteudo").json()["conteudo"]["faq"][0]
    res = client.post("/portal/api/rascunhos", json={
        "type": "pergunta", "action": "altera", "targetKey": faq["id"], "item": {**faq, "answer": "Nova resposta"},
    })
    draft = next(d for d in client.get("/portal/api/rascunhos?status=pendente").json() if d["id"] == res.json()["id"])
    assert draft["payload"] == {"changes": {"answer": "Nova resposta"}, "before": {"answer": faq["answer"]}}
    assert draft["result"]["answer"] == "Nova resposta" and draft["current"]["answer"] == faq["answer"]


def test_incomplete_draft_cannot_be_approved(client):
    """Rascunho com campo faltando não pode ser aprovado nem publicado."""
    _login(client)
    no_price = {**PRODUCT, "offers": [{"channel": "shopee", "unit": "metro"}]}
    res = client.post("/portal/api/rascunhos", json={"type": "produto", "action": "novo", "item": no_price})
    assert res.json()["missing"] == ["preço", "link"]
    assert client.post(f"/portal/api/rascunhos/{res.json()['id']}/aprovar").status_code == 422
    res = client.post("/portal/api/rascunhos", json={"type": "produto", "action": "novo", "item": no_price, "publicar": True})
    assert res.status_code == 422


def test_review_flow_edit_approve_publish(client):
    """Revisão: editar completa o rascunho, aprovar e publicar."""
    _login(client)
    res = client.post("/portal/api/rascunhos", json={"type": "nota", "action": "novo", "item": {"title": "Corte"}})
    draft_id = res.json()["id"]
    edited = client.put(f"/portal/api/rascunhos/{draft_id}", json={"item": {"title": "Corte", "text": "Mínimo de 50 cm."}})
    assert edited.json()["missing"] == []
    assert client.post("/portal/api/rascunhos/aprovar-completos").json() == {"aprovados": 1}
    assert client.post("/portal/api/publicar").json()["summary"] == "1 nota nova"
    assert get_content().notes[0]["text"] == "Mínimo de 50 cm."


def test_refuse_and_restore(client):
    """Recusar tira da fila; voltar para a versão 1 cria a versão 3."""
    _login(client)
    client.post("/portal/api/rascunhos", json={"type": "produto", "action": "novo", "item": PRODUCT, "publicar": True})
    res = client.post("/portal/api/rascunhos", json={"type": "nota", "action": "novo", "item": {"title": "x", "text": "y"}})
    assert client.post(f"/portal/api/rascunhos/{res.json()['id']}/recusar").status_code == 200
    assert client.get("/portal/api/rascunhos?status=pendente").json() == []
    assert client.post("/portal/api/versoes/1/restaurar").json() == {"versao": 3}
    assert len(get_content().products) == 12
    assert client.post("/portal/api/versoes/99/restaurar").status_code == 404


def test_remove_product(client):
    _login(client)
    res = client.post("/portal/api/rascunhos", json={"type": "produto", "action": "remove", "targetKey": "1", "publicar": True})
    assert res.status_code == 200, res.text
    assert 1 not in [p["id"] for p in get_content().products]


def test_store_data_only_changes(client):
    _login(client)
    res = client.post("/portal/api/rascunhos", json={"type": "dado_loja", "action": "novo", "item": {"nome": "X"}})
    assert res.status_code == 422
    loja = client.get("/portal/api/conteudo").json()["conteudo"]["loja"]
    res = client.post("/portal/api/rascunhos", json={
        "type": "dado_loja", "action": "altera", "targetKey": "loja", "item": {**loja, "horario": "todo dia"}, "publicar": True,
    })
    assert res.status_code == 200, res.text
    assert get_content().store["horario"] == "todo dia"


def test_export_has_all_sections(client):
    _login(client)
    res = client.get("/portal/api/exportar")
    assert "attachment" in res.headers["content-disposition"]
    assert set(res.json()) == {"loja", "catalogo", "faq", "redes", "notas"}


def test_upload_without_reader_is_503_and_too_big_is_413(client):
    """Sem o agente de leitura configurado, o envio avisa; arquivo grande demais é recusado."""
    _login(client)
    res = client.post("/portal/api/fontes", data={"texto": "frete grátis acima de 300"})
    assert res.status_code == 503


def test_page_has_store_name(client):
    assert "Tecidos Aurora" in client.get("/portal").text


class FakeIngest:
    def __init__(self):
        self.files, self.texts = [], []

    async def submit_file(self, data, filename, author):
        from atendimento_tecidos.ingest.extract import sniff

        sniff(data, filename)
        self.files.append((filename, author))
        return {"id": 1, "duplicate": None}

    async def submit_text(self, text, author):
        self.texts.append((text, author))
        return {"id": 2, "duplicate": None}


def test_upload_routes(client):
    """Arquivo grande demais dá 413, tipo desconhecido dá 422; texto e arquivo válidos vão para a fila com o autor."""
    _login(client, "Bia")
    fake = FakeIngest()
    client.app.state.ingest = fake
    big = b"x" * (10 * 1024 * 1024 + 1)
    assert client.post("/portal/api/fontes", files={"arquivo": ("a.txt", big)}).status_code == 413
    bad = client.post("/portal/api/fontes", files={"arquivo": ("a.pdf", b"MZ\x90\x00\x03" * 200 + b"\x00")})
    assert bad.status_code == 422 and "reconheci" in bad.json()["detail"]
    assert client.post("/portal/api/fontes", files={"arquivo": ("t.csv", b"linho;89")}).json()["id"] == 1
    assert client.post("/portal/api/fontes", data={"texto": "  frete grátis acima de 300  "}).json()["id"] == 2
    assert fake.files == [("t.csv", "Bia")] and fake.texts == [("frete grátis acima de 300", "Bia")]
    assert client.post("/portal/api/fontes", data={"texto": "   "}).status_code == 422
