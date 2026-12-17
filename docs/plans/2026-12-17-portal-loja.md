# Portal da loja: plano de implementação

> **Para agentes:** execute tarefa por tarefa (superpowers:executing-plans). Passos com `- [ ]`.

**Objetivo:** as donas mantêm o conteúdo do bot por um portal web (`/portal`): editam à mão ou enviam arquivos e textos. Um agente transforma o que foi enviado em rascunhos, elas aprovam, e a publicação vale na hora, com o índice de notas consultado pelo bot.

**Arquitetura:** o conteúdo passa a viver em versões no SQLite (`content_versions`) e é mantido em memória por `content.py`. A publicação troca a versão em memória, e os serviços, os prompts e o schema do classificador leem a versão atual a cada uso. O portal é um router FastAPI com uma página HTML e JS. O agente de entrada é um grafo LangGraph com fila em segundo plano. O índice é SQLite FTS5.

**Stack:** Python 3.12, FastAPI, LangGraph, aiosqlite, OpenRouter (langchain-openai), pypdf, pypdfium2, openpyxl, python-docx, pillow, pillow-heif, python-multipart.

**Spec:** `docs/specs/2026-12-17-portal-loja-design.md`

Todos os caminhos de código abaixo são relativos a `02-atendimento-tecidos/`. Os testes rodam com `uv run pytest -q -m "not e2e"` (linha de base: 273 passando).

## Restrições globais

- Canais: `loja`, `shopee`, `mercado_livre`, `whatsapp`. Canais online (com `url` obrigatória): `shopee`, `mercado_livre`. Os outros canais não podem ter `url`.
- Unidades: `metro`, `quilo`, `peça`, `rolo`, `unidade`. Modos: `varejo` (padrão), `atacado`.
- Pelo menos uma oferta por produto, e preço > 0.
- O formato antigo do produto (`price`/`unit`/`marketplace`/`url`/`color`) continua aceito na leitura e vira uma oferta `varejo`, com `colors: [color]`.
- `PORTAL_SENHA` com pelo menos 8 caracteres. Sem ela, nenhuma rota `/portal` existe.
- Limites de upload: 10 MB por arquivo e 20 páginas por PDF. Arquivos ficam em `<STORAGE_DIR>/portal/fontes/<id>` e são apagados 90 dias depois.
- Os logs nunca mostram o conteúdo de arquivos nem o texto extraído.
- Nada publicado sem aprovação. Rascunho com `missing` não aprovável. Busca: até 3 trechos, pedaços de cerca de 800 caracteres.

## Foco da revisão (riscos que nenhum teste de tarefa cobre por acaso)

1. `maxPrice` com unidade diferente da oferta: nunca comparar preço por quilo com preço por metro (teste na Tarefa 1).
2. Publicar com um rascunho que deixa o conteúdo inválido (produto sem oferta): nada é gravado e os erros voltam em português (Tarefa 4).
3. Rascunho "altera" criado antes de outra publicação no mesmo campo: vira conflito e não sobrescreve (Tarefa 4).
4. Arquivo com extensão falsa (um `.pdf` que é um executável ou um texto): é recusado ou tratado pelo tipo real (Tarefa 6).
5. Mensagem chegando durante uma publicação: o turno usa uma versão inteira e consistente (Tarefa 3: `get_content()` troca o objeto inteiro de uma vez).

---

### Tarefa 1: produto com ofertas (etapa 0)

**Arquivos:** `content.py`, `services/catalog_service.py`, `graph/state.py`, `graph/nodes/product_recommendation.py`, `graph/nodes/store_info.py`, `graph/nodes/identify_intent.py`, `prompts/v1/identify_intent.py`, `prompts/v1/message_generator.py`, e os testes `test_content.py`, `test_data_services.py`, `test_action_nodes.py` e `test_identify_intent.py`.

**Interfaces produzidas:**
- `content.CHANNELS`, `ONLINE_CHANNELS`, `UNITS`, `MODES`.
- `content.normalize_product(p: dict) -> dict`: do formato antigo para o novo (`colors`, `attributes={}`, `offers=[...]`). Um produto já no formato novo passa direto.
- `Content.products`: sempre no formato novo. `Content.notes: list[dict]` (`{id, title, text}`), vinda do `notas.json` opcional.
- `CatalogService.search(fabric_type, color, usage, max_price, channel, unit, category, limit=3) -> list[dict]`: cada produto traz `offers` (só as que passaram, ordenadas por preço, no máximo 3) e `minPrice`.
- O estado e o schema do classificador trocam `marketplace` por `channel` e ganham `unit`.

- [ ] Testes: o formato antigo é normalizado. Validação nova: sem oferta, canal ou unidade inválidos, `url` faltando em canal online, `url` em `loja`. Um produto "só loja" é válido. A busca por `channel`, por `unit` com `maxPrice` (uma oferta por quilo de R$ 10 não passa em "até 20 o metro"), e a ordenação por `minPrice`.
- [ ] Rodar e ver falhar. Implementar. Ajustar prompts, exemplos e testes existentes (`marketplace="shopee"` vira `channel="shopee"`). Rodar a suíte inteira e ver passar. Commit.

### Tarefa 2: conteúdo como snapshot (dict ↔ Content)

**Arquivos:** `content.py`, `test_content.py`.

**Interfaces:** `content_to_dict(c: Content) -> dict` (chaves `loja`, `catalogo`, `faq`, `redes`, `notas`). `content_from_dict(d: dict) -> tuple[Content | None, list[str]]` (mesmas validações de `_check`). `_check(directory)` passa a ler os arquivos e chamar `content_from_dict`.

- [ ] Testes: ida e volta preserva o conteúdo, e um dict inválido devolve erros sem levantar exceção. Implementar e commitar.

### Tarefa 3: conteúdo vivo (sem constantes congeladas)

**Arquivos:** `content.py`, `company.py`, `services/*.py`, `prompts/v1/*.py`, `graph/nodes/identify_intent.py`, `tests/fakes.py` e os testes que importam constantes.

**Interfaces:**
- `content.get_content() -> Content`: a versão atual em memória. Se não houver nenhuma, carrega `CONTENT_DIR` ou o default.
- `content.set_content(c: Content, version: int) -> None`, `content.content_version() -> int`, `content.reset_content() -> None` (substitui `get_content.cache_clear`).
- `company.company_name() -> str`. `faq_service.faq_items()`, `faq_topics()`. `catalog_service.products()`, `categories()`. `social_media_service.social_links()`. `support_service` lê o horário e o link na hora.
- `prompts.v1.identify_intent.intent_schema() -> type[BaseModel]`: criado com `create_model("IntentSchema", ...)`, com cache por `content_version()`. O `IntentSchema` do módulo vira `__getattr__` e devolve `intent_schema()`.
- `FakeLLM` casa o schema pela classe ou, se não achar, pelo `__name__`.

- [ ] Testes: depois de `set_content` com uma categoria e um tópico de FAQ novos, `intent_schema()` aceita os valores novos, `CatalogService().search()` encontra o produto novo, e o system prompt traz o nome novo da loja. Implementar, rodar a suíte inteira e commitar.

### Tarefa 4: repositório do portal, rascunhos e publicação

**Arquivos (novos):** `portal/__init__.py`, `portal/repository.py`, `portal/drafts.py`, `portal/publisher.py`, `tests/test_portal_drafts.py`, `tests/test_portal_publisher.py`.

**Interfaces:**
- `PortalRepository.open(path: Path) -> PortalRepository`. Ele abre a própria conexão com `app.db` e cria `content_versions`, `portal_sources`, `portal_drafts`, `knowledge_chunks` e `knowledge_fts`.
  - `latest_version() -> dict | None` (`{id, snapshot, published_by, published_at, summary}`), `add_version(snapshot, by, summary) -> int`, `list_versions(limit=50)` e `get_version(id)`.
  - `add_draft(source_id, type, action, target_key, payload, missing, base_version) -> int`, `get_draft(id)`, `list_drafts(status=None, source_id=None)`, `update_draft(id, **fields)`.
  - `add_source(...) -> int`, `get_source(id)`, `list_sources(limit)`, `update_source(id, **fields)` e `pending_sources()`.
- `drafts.apply_drafts(snapshot: dict, drafts: list[dict]) -> tuple[dict, list[int], list[str]]`: devolve o novo snapshot, os ids em conflito e o resumo. Tipos: `produto`, `pergunta`, `dado_loja`, `rede` e `nota`. Ações: `novo`, `altera` (`payload = {"changes": {...}, "before": {...}}`) e `remove`. Chaves: o `id` do produto (como texto), o `id` da pergunta, o `network` da rede, o `id` da nota, e `"loja"`. O id de produto novo é o maior + 1. Os ids de pergunta e de nota novas são gerados a partir do texto, sem repetir.
- `Publisher(repo, indexer=None)`: `ensure_initial(content_from_files: Content, empresa: dict | None) -> None`, `publish(by: str) -> dict` (`{"version": n}` ou `{"errors": [...]}`, `{"conflicts": [...]}`), `restore(version_id, by) -> int` e `load_current() -> None` (chama `set_content`). As publicações usam um `asyncio.Lock`.

- [ ] Testes: novo, altera e remove para cada tipo. "Altera" com `before` diferente do atual vira conflito e volta para `pendente` com `conflict=1`. Publicar algo inválido não grava versão. Publicar algo válido grava, troca `get_content()` e marca os rascunhos como `publicado`. `restore` cria uma versão nova. `ensure_initial` grava a versão 1 e cria rascunhos `nota` pendentes, um por chave de `empresa.json`. Implementar e commitar.

### Tarefa 5: rotas e página do portal (edição manual e versões)

**Arquivos:** `config.py` (`Settings.portal_password` vindo de `PORTAL_SENHA`), `server.py` (o lifespan sempre abre o `PortalRepository`, roda `ensure_initial` e `load_current`, e inclui o router se houver senha), `portal/router.py`, `static/portal.html`, `tests/test_portal_router.py`.

**Rotas** (todas exigem o cookie `portal_sessao`, com `path=/portal`, exceto a página e o login):
`GET /portal` · `POST /portal/api/entrar {senha, nome}` · `GET /portal/api/sessao` · `GET /portal/api/resumo` · `GET /portal/api/conteudo` · `GET /portal/api/rascunhos?status=` · `POST /portal/api/rascunhos {type, action, targetKey, payload, publicar?}` · `PUT /portal/api/rascunhos/{id} {payload}` · `POST /portal/api/rascunhos/{id}/aprovar|recusar` · `POST /portal/api/rascunhos/aprovar-completos` · `POST /portal/api/publicar` · `GET /portal/api/versoes` · `POST /portal/api/versoes/{id}/restaurar` · `GET /portal/api/exportar`.

O login reaproveita a lógica da `/teste`: HMAC da senha, limite de 10 falhas a cada 15 minutos e cookie `httponly`, `samesite=strict`. O nome de quem usa fica num cookie à parte (`portal_nome`).

- [ ] Testes com `TestClient`: login (certo, errado, bloqueio). Uma rota sem cookie devolve 401. Um rascunho manual com `publicar: true` muda `/portal/api/conteudo`. Aprovar um rascunho com `missing` devolve 422. Versões e restauração. A exportação devolve as 5 chaves. Implementar a página (abas Início, Enviar, Revisar, Conteúdo e Versões, pensada para o celular, no estilo de `teste.html`). Commit.

### Tarefa 6: agente de entrada

**Arquivos:** `pyproject.toml` (dependências), `config.py` (`portal_models` vindo de `MODELO_PORTAL` e `MODELO_LEITURA_IMAGEM`), `services/openrouter_service.py` (`generate_structured_with_images(system, user, images: list[bytes], schema)`), `ingest/extract.py`, `ingest/schemas.py`, `ingest/graph.py`, `ingest/runner.py`, rotas `POST /portal/api/fontes` (multipart `arquivo` ou form `texto`), `GET /portal/api/fontes` e `GET /portal/api/fontes/{id}/arquivo`. Testes: `tests/test_ingest_extract.py` e `tests/test_ingest_graph.py`.

**Interfaces:**
- `extract.sniff(data: bytes, filename: str) -> str`, que devolve `pdf|png|jpeg|webp|heic|xlsx|docx|csv|text` ou levanta `UnsupportedFile`.
- `extract.extract(data: bytes, kind: str) -> Extracted(text: str, images: list[bytes])`: um PDF sem texto vira imagens, renderizadas com pypdfium2 (no máximo 20 páginas). HEIC e imagens viram JPEG com no máximo 1600 px.
- `schemas.IngestResult` (lista de `DraftItem` com `kind`, `title`, `reason`, `targetKey` e um sub-objeto por tipo: `produto`, `pergunta`, `loja`, `rede`, `nota`).
- `graph.build_ingest_graph(llm_text, llm_vision) -> CompiledGraph`, com os nós `read` (imagens viram texto transcrito pelo modelo de visão), `draft` (uma chamada estruturada que entende e transforma, juntando as etapas 2 e 3 da spec para gastar uma chamada só) e `match` (determinístico: casa pela `url`, depois pelo nome normalizado. Define `novo` ou `altera`, com `before`, e calcula `missing`).
- `runner.IngestRunner(repo, graph, files_dir)`: `submit(source_id)`, `start()` (enfileira as fontes pendentes de novo) e `stop()`. Status: `recebida → lendo → organizando → pronta | falhou`.

- [ ] Testes: o `sniff` de cada tipo; um `.pdf` falso é recusado; a extração de CSV e XLSX gerados no teste. Grafo com `FakeLLM`: um produto que já existe pela `url` vira `altera` com `before`, um produto sem preço tem `missing=["preço"]`, e uma nota vira rascunho `nota`. O upload acima de 10 MB devolve 413. Implementar e commitar.

### Tarefa 7: índice de notas e uso no atendimento

**Arquivos:** `portal/knowledge.py`, `graph/nodes/store_info.py`, `graph/graph.py` e `graph/factory.py` (passam a `knowledge`), e `prompts/v1/message_generator.py` (menciona `conhecimento`). Testes: `tests/test_knowledge.py`.

**Interfaces:**
- `knowledge.chunk(text: str, size=800) -> list[str]`, que quebra por parágrafo e depois por frase.
- `KnowledgeIndex(repo, llm=None)`: `index_note(note: dict)`, que gera título, resumo e palavras-chave para cada pedaço com o LLM, e indexa mesmo sem palavras-chave se o LLM falhar. Também `remove_note(note_id)`, `sync(old_notes, new_notes)`, `rebuild(notes)` e `search(question: str, k=3) -> list[dict]` (`{title, text}`). A busca usa FTS5 com `unicode61 remove_diacritics 2`, `bm25(knowledge_fts, 4.0, 3.0, 3.0, 1.0)` e termos normalizados com OR (sem palavras de 1 e 2 letras).
- `create_store_info_node(knowledge=None)`: com `knowledge`, acrescenta `conhecimento` ao `actionData`.
- O `Publisher` chama `indexer.sync` depois de cada publicação e restauração. Na subida do servidor, se o índice estiver vazio e houver notas, roda `rebuild`.

- [ ] Testes: o `chunk` respeita o tamanho; a busca acha "estacionamento" numa nota com "estacionar" nas palavras-chave e com acento diferente; remover a nota tira os resultados; o `store_info` traz `conhecimento`. Implementar e commitar.

### Tarefa 8: documentação e verificação

- [ ] README: seção "Portal da loja" (variáveis `PORTAL_SENHA`, `MODELO_PORTAL` e `MODELO_LEITURA_IMAGEM`; o banco passa a ser a fonte da verdade depois da primeira subida). `.env.example`. `railway.ts`: `preserve()` de `PORTAL_SENHA`.
- [ ] Rodar a suíte inteira. Subir o servidor localmente com `PORTAL_SENHA` e testar no navegador: login, editar um produto e publicar, enviar um texto (com chave real do OpenRouter, se houver), revisar e publicar, e ver o bot responder na `/teste`.
