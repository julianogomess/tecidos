"""Portal da loja (/portal): as donas editam o conteúdo, enviam arquivos e textos, revisam e publicam.

Login por senha (PORTAL_SENHA), como a página de testes: cookie httponly só para /portal e limite de
tentativas. Quem está usando informa o nome, guardado em outro cookie, para registrar quem aprovou.
"""

import hashlib
import hmac
import html
import json
import logging
import time
from pathlib import Path
from typing import Annotated, Any, Literal
from urllib.parse import quote, unquote

from fastapi import APIRouter, File, Form, HTTPException, Request, Response, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from pydantic import BaseModel, StringConstraints

from atendimento_tecidos.content import (
    CHANNEL_NAMES,
    CHANNELS,
    MODES,
    UNITS,
    content_to_dict,
    content_version,
    get_content,
)
from atendimento_tecidos.portal.drafts import ACTIONS, TYPES, find_item, merged_item, missing_fields

logger = logging.getLogger(__name__)

PAGE_PATH = Path(__file__).resolve().parent.parent / "static" / "portal.html"
COOKIE = "portal_sessao"
NAME_COOKIE = "portal_nome"
COOKIE_MAX_AGE = 30 * 24 * 60 * 60
MAX_FAILURES = 10
FAILURE_WINDOW_SECONDS = 15 * 60
MAX_UPLOAD_BYTES = 10 * 1024 * 1024
MAX_TEXT_CHARS = 50_000

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]


class LoginRequest(BaseModel):
    senha: str
    nome: Name


class DraftRequest(BaseModel):
    type: Literal[TYPES]
    action: Literal[ACTIONS]
    targetKey: str | None = None
    item: dict[str, Any] | None = None
    publicar: bool = False


class DraftEdit(BaseModel):
    item: dict[str, Any]


def _session_token(password: str) -> str:
    return hmac.new(password.encode(), b"tecidos-portal-v1", hashlib.sha256).hexdigest()


def _clean(value):
    """Tira espaços das pontas dos textos e descarta campos vazios opcionais."""
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, list):
        return [_clean(v) for v in value if not (isinstance(v, str) and not v.strip())]
    if isinstance(value, dict):
        return {k: _clean(v) for k, v in value.items() if not (k in ("url", "minQuantity", "notes") and not v)}
    return value


def _payload(type: str, action: str, item: dict | None, current: dict | None) -> dict:
    if action == "novo":
        return _clean(item or {})
    if action == "remove":
        return {"before": current or {}}
    item = _clean(item or {})
    key_field = {"produto": "id", "pergunta": "id", "rede": "network", "nota": "id"}.get(type)
    changes = {
        k: v for k, v in item.items()
        if k != key_field and json.dumps(v, sort_keys=True) != json.dumps((current or {}).get(k), sort_keys=True)
    }
    return {"changes": changes, "before": {k: (current or {}).get(k) for k in changes}}


def _describe(draft: dict, snapshot: dict) -> dict:
    """Rascunho com o item atual e como ele fica, para a tela de revisão."""
    current = find_item(snapshot, draft["type"], draft.get("target_key")) if draft["action"] != "novo" else None
    return {
        "id": draft["id"], "sourceId": draft["source_id"], "type": draft["type"], "action": draft["action"],
        "targetKey": draft["target_key"], "title": draft["title"], "reason": draft["reason"],
        "status": draft["status"], "conflict": draft["conflict"], "missing": draft["missing"],
        "payload": draft["payload"], "current": current, "result": merged_item(snapshot, draft),
        "createdAt": draft["created_at"], "decidedBy": draft["decided_by"],
    }


def _title(type: str, item: dict | None, current: dict | None) -> str:
    source = item or current or {}
    return str(source.get("name") or source.get("question") or source.get("title") or source.get("network")
               or ("Dados da loja" if type == "dado_loja" else ""))[:120]


def create_portal_router(password: str) -> APIRouter:
    router = APIRouter()
    token = _session_token(password)
    failures: list[float] = []

    def require_login(request: Request) -> str:
        if not hmac.compare_digest(request.cookies.get(COOKIE, ""), token):
            raise HTTPException(status_code=401, detail="Entre com a senha do portal.")
        return unquote(request.cookies.get(NAME_COOKIE, "")) or "sem nome"

    def publisher(request: Request):
        p = getattr(request.app.state, "publisher", None)
        if p is None:
            raise HTTPException(status_code=503, detail="Portal ainda iniciando.")
        return p

    def ingest(request: Request):
        service = getattr(request.app.state, "ingest", None)
        if service is None:
            raise HTTPException(status_code=503, detail="A leitura de arquivos não está disponível agora.")
        return service

    @router.get("/portal")
    async def page():
        name = html.escape(get_content().store["nome"])
        return HTMLResponse(PAGE_PATH.read_text(encoding="utf-8").replace("{{NOME}}", name))

    @router.post("/portal/api/entrar", status_code=204)
    async def login(body: LoginRequest, request: Request, response: Response):
        now = time.monotonic()
        failures[:] = [t for t in failures if now - t < FAILURE_WINDOW_SECONDS]
        if len(failures) >= MAX_FAILURES:
            raise HTTPException(status_code=429, detail="Muitas tentativas. Espere 15 minutos.")
        if not hmac.compare_digest(body.senha.encode(), password.encode()):
            failures.append(now)
            logger.warning("🔒 Wrong portal password")
            raise HTTPException(status_code=401, detail="Senha incorreta.")
        https = request.headers.get("x-forwarded-proto", request.url.scheme) == "https"
        for key, value in ((COOKIE, token), (NAME_COOKIE, quote(body.nome))):
            response.set_cookie(
                key, value, max_age=COOKIE_MAX_AGE, httponly=True, samesite="strict", secure=https, path="/portal",
            )

    @router.get("/portal/api/sessao")
    async def session(request: Request):
        return {"nome": require_login(request)}

    @router.get("/portal/api/opcoes")
    async def options(request: Request):
        require_login(request)
        return {
            "channels": [{"value": c, "label": CHANNEL_NAMES[c]} for c in CHANNELS],
            "units": list(UNITS), "modes": list(MODES), "online": ["shopee", "mercado_livre"],
        }

    @router.get("/portal/api/resumo")
    async def summary(request: Request):
        require_login(request)
        repo = publisher(request).repo
        content = get_content()
        sources = await repo.list_sources(limit=10)
        return {
            "versao": content_version(),
            "produtos": len(content.products), "perguntas": len(content.faq),
            "redes": len(content.social), "notas": len(content.notes),
            "pendentes": await repo.count_drafts("pendente"), "aprovados": await repo.count_drafts("aprovado"),
            "envios": sources, "leituraDisponivel": getattr(request.app.state, "ingest", None) is not None,
        }

    @router.get("/portal/api/conteudo")
    async def content(request: Request):
        require_login(request)
        return {"versao": content_version(), "conteudo": content_to_dict(get_content())}

    @router.get("/portal/api/rascunhos")
    async def drafts(request: Request, status: str | None = None, fonte: int | None = None):
        require_login(request)
        snapshot = content_to_dict(get_content())
        items = await publisher(request).repo.list_drafts(status=status, source_id=fonte)
        return [_describe(d, snapshot) for d in items]

    @router.post("/portal/api/rascunhos")
    async def create_draft(body: DraftRequest, request: Request):
        who = require_login(request)
        pub = publisher(request)
        snapshot = content_to_dict(get_content())
        current = None
        if body.action != "novo" or body.type == "dado_loja":
            if body.type == "dado_loja" and body.action != "altera":
                raise HTTPException(status_code=422, detail="Os dados da loja só podem ser alterados.")
            current = find_item(snapshot, body.type, body.targetKey)
            if current is None:
                raise HTTPException(status_code=404, detail="Item não encontrado no conteúdo atual.")
        payload = _payload(body.type, body.action, body.item, current)
        if body.action == "altera" and not payload["changes"]:
            raise HTTPException(status_code=422, detail="Nada mudou.")
        draft = {"type": body.type, "action": body.action, "target_key": body.targetKey, "payload": payload}
        missing = missing_fields(body.type, merged_item(snapshot, draft))
        draft_id = await pub.repo.add_draft(
            source_id=None, type=body.type, action=body.action, target_key=body.targetKey, payload=payload,
            missing=missing, base_version=content_version(), title=_title(body.type, body.item, current),
            reason=f"Editado à mão por {who}",
        )
        if not body.publicar:
            return {"id": draft_id, "missing": missing}
        if missing:
            return JSONResponse(status_code=422, content={"id": draft_id, "detail": "Falta: " + ", ".join(missing)})
        await pub.repo.update_draft(draft_id, status="aprovado", decided_by=who)
        result = await pub.publish(who, only_ids=[draft_id])
        if result.get("errors"):
            return JSONResponse(status_code=422, content={"id": draft_id, "errors": result["errors"]})
        return {"id": draft_id, **result}

    async def _get_draft(request: Request, draft_id: int, *, editable: bool = True) -> dict:
        draft = await publisher(request).repo.get_draft(draft_id)
        if draft is None:
            raise HTTPException(status_code=404, detail="Rascunho não encontrado.")
        if editable and draft["status"] not in ("pendente", "aprovado"):
            raise HTTPException(status_code=409, detail="Este rascunho já foi publicado ou recusado.")
        return draft

    @router.put("/portal/api/rascunhos/{draft_id}")
    async def edit_draft(draft_id: int, body: DraftEdit, request: Request):
        """Editar um rascunho na revisão; num 'altera', o que muda é recalculado sobre o conteúdo atual."""
        require_login(request)
        repo = publisher(request).repo
        draft = await _get_draft(request, draft_id)
        snapshot = content_to_dict(get_content())
        current = find_item(snapshot, draft["type"], draft["target_key"]) if draft["action"] != "novo" else None
        if draft["action"] == "remove":
            raise HTTPException(status_code=422, detail="Um rascunho de remoção não tem o que editar.")
        if draft["action"] == "altera" and current is None:
            raise HTTPException(status_code=409, detail="O item não existe mais no conteúdo atual.")
        payload = _payload(draft["type"], draft["action"], body.item, current)
        missing = missing_fields(draft["type"], merged_item(snapshot, {**draft, "payload": payload}))
        await repo.update_draft(
            draft_id, payload=payload, missing=missing, conflict=False, status="pendente",
            base_version=content_version(), title=_title(draft["type"], body.item, current) or draft["title"],
        )
        return _describe(await repo.get_draft(draft_id), snapshot)

    @router.post("/portal/api/rascunhos/{draft_id}/aprovar")
    async def approve(draft_id: int, request: Request):
        who = require_login(request)
        repo = publisher(request).repo
        draft = await _get_draft(request, draft_id)
        if draft["missing"]:
            raise HTTPException(status_code=422, detail="Falta: " + ", ".join(draft["missing"]))
        if draft["conflict"]:
            raise HTTPException(
                status_code=409, detail="Este item mudou depois que o rascunho foi feito. Confira e salve de novo.",
            )
        await repo.update_draft(draft_id, status="aprovado", decided_by=who)
        return {"ok": True}

    @router.post("/portal/api/rascunhos/{draft_id}/recusar")
    async def refuse(draft_id: int, request: Request):
        who = require_login(request)
        await _get_draft(request, draft_id)
        await publisher(request).repo.update_draft(draft_id, status="recusado", decided_by=who)
        return {"ok": True}

    @router.post("/portal/api/rascunhos/aprovar-completos")
    async def approve_complete(request: Request):
        who = require_login(request)
        repo = publisher(request).repo
        approved = 0
        for draft in await repo.list_drafts(status="pendente"):
            if not draft["missing"] and not draft["conflict"]:
                await repo.update_draft(draft["id"], status="aprovado", decided_by=who)
                approved += 1
        return {"aprovados": approved}

    @router.post("/portal/api/publicar")
    async def publish(request: Request):
        who = require_login(request)
        result = await publisher(request).publish(who)
        if result.get("errors"):
            return JSONResponse(status_code=422, content=result)
        return result

    @router.get("/portal/api/versoes")
    async def versions(request: Request):
        require_login(request)
        return {"atual": content_version(), "versoes": await publisher(request).repo.list_versions()}

    @router.post("/portal/api/versoes/{version_id}/restaurar")
    async def restore(version_id: int, request: Request):
        who = require_login(request)
        try:
            new_id = await publisher(request).restore(version_id, who)
        except KeyError:
            raise HTTPException(status_code=404, detail="Versão não encontrada.") from None
        return {"versao": new_id}

    @router.get("/portal/api/exportar")
    async def export(request: Request):
        require_login(request)
        body = json.dumps(content_to_dict(get_content()), ensure_ascii=False, indent=2)
        return Response(
            body, media_type="application/json",
            headers={"Content-Disposition": f'attachment; filename="conteudo-v{content_version()}.json"'},
        )

    # ---------- envios (arquivo ou texto) para o agente de leitura ----------

    @router.post("/portal/api/fontes")
    async def send(request: Request, arquivo: UploadFile | None = File(None), texto: str | None = Form(None)):
        who = require_login(request)
        service = ingest(request)
        if arquivo is not None and arquivo.filename:
            data = await arquivo.read(MAX_UPLOAD_BYTES + 1)
            if len(data) > MAX_UPLOAD_BYTES:
                raise HTTPException(status_code=413, detail="Arquivo maior que 10 MB.")
            if not data:
                raise HTTPException(status_code=422, detail="O arquivo está vazio.")
            from atendimento_tecidos.ingest.extract import UnsupportedFile

            try:
                return await service.submit_file(data, arquivo.filename, who)
            except UnsupportedFile as exc:
                raise HTTPException(status_code=422, detail=str(exc)) from None
        if texto and texto.strip():
            if len(texto) > MAX_TEXT_CHARS:
                raise HTTPException(status_code=413, detail="Texto muito longo; divida em partes.")
            return await service.submit_text(texto.strip(), who)
        raise HTTPException(status_code=422, detail="Escolha um arquivo ou escreva um texto.")

    @router.get("/portal/api/fontes")
    async def sources(request: Request):
        require_login(request)
        return await publisher(request).repo.list_sources(limit=30)

    @router.get("/portal/api/fontes/{source_id}/arquivo")
    async def source_file(source_id: int, request: Request):
        require_login(request)
        source = await publisher(request).repo.get_source(source_id)
        if source is None or not source.get("path") or not Path(source["path"]).is_file():
            raise HTTPException(status_code=404, detail="Arquivo não disponível.")
        return FileResponse(
            source["path"], media_type=source.get("mime") or "application/octet-stream",
            headers={"Cache-Control": "private, max-age=3600", "Content-Disposition": "inline"},
        )

    return router
