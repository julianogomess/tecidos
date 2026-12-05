# Chat de atendimento Tecidos Aurora — Plano de implementação

> **Para agentes:** use superpowers:subagent-driven-development tarefa a tarefa. Passos em checkbox (`- [ ]`).

**Objetivo:** transformar a migração Python num chat de atendimento com 4 caminhos para a Tecidos Aurora.

**Arquitetura:** FastAPI `POST /chat` → LangGraph: `identifyIntent` → (`human_support` | `faq` | `social_media` | `product_recommendation` | `message`) → `message` → END. Saída estruturada via `OpenRouterService.generate_structured`. Dados em serviços com constantes.

**Stack:** igual à migração (Python 3.12/uv, FastAPI, LangGraph, langchain-openai, Pydantic, truststore, pytest).

**Spec:** `docs/specs/2026-12-05-atendimento-tecidos-design.md`
**Base:** `01-medical-appointment-py/` (não modificar).

## Restrições globais
- Projeto `02-atendimento-tecidos/`, pacote `src/atendimento_tecidos/`; nada em `01-medical-appointment-py/` muda.
- uv em `"C:/Users/Juliano Gomes/.local/bin/uv.exe"` sempre com `UV_SYSTEM_CERTS=1`; `PYTHONUTF8=1` ao rodar no Windows.
- Empresa: `COMPANY_NAME = "Tecidos Aurora"` em `atendimento_tecidos/company.py` (único lugar).
- Modelos/provider/temperature/truststore do `config.py` da migração mantidos; `x_title = "Tecidos Aurora - Atendimento"`.
- Textos para o cliente e mensagens de erro em português; identificadores de código em inglês; campos do schema/estado em camelCase como na base.
- Links de produto são exemplos fictícios (`https://www.mercadolivre.com.br/exemplo/...`, `https://shopee.com.br/exemplo/...`).
- Commit ao fim de cada tarefa, mensagem terminando com `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.

## Foco de revisão
1. Saudação "oi" → 200, `intent: "unknown"`, resposta com o menu dos 4 atendimentos (nunca 422) — Task 5.
2. Busca ignora acento e maiúsculas ("algodao" acha "Algodão", "AZUL" acha "azul") — Task 2.
3. Busca sem resultado → `actionSuccess: false`, `actionError: "Nenhum produto encontrado com esses critérios"`; o prompt de resposta proíbe inventar produtos — Tasks 2 e 4.
4. Rede social inexistente ("facebook") → `actionSuccess: false`, `actionError: "Rede social não encontrada"`, `actionData` com as redes disponíveis — Task 4.
5. Atendimento humano sem nome → `actionSuccess: false`, `actionError` contém "Nome do cliente é obrigatório"; nome em branco conta como ausente — Task 4.

---

### Task 1: Projeto 02 a partir da migração

**Files:** copiar `01-medical-appointment-py/` (sem `.venv`, `.env`, caches) para `02-atendimento-tecidos/`; renomear pacote `medical_appointment` → `atendimento_tecidos` em código, testes, `pyproject.toml` (name `atendimento-tecidos`), `langgraph.json` (grafo `atendimento_tecidos`); criar `src/atendimento_tecidos/company.py`; `x_title` novo.

- [ ] Copiar, renomear, `uv sync`.
- [ ] `uv run pytest -m "not e2e" -q` → todos os testes da base passam com o novo nome.
- [ ] Commit.

### Task 2: Serviços de dados

**Files:** Create `services/catalog_service.py`, `services/faq_service.py`, `services/social_media_service.py`, `services/support_service.py`; Test `tests/test_data_services.py`.

**Produces:**
- `PRODUCTS: list[dict]` (12 itens) `{"id": int, "name": str, "fabricType": str, "color": str, "usages": list[str], "pricePerMeter": float, "marketplace": "mercado_livre"|"shopee", "url": str}` — tipos: tricoline, linho, viscose, malha, jeans, cetim, oxford, algodão cru, entre outros; os dois marketplaces representados.
- `CatalogService().search(fabric_type: str|None=None, color: str|None=None, usage: str|None=None, max_price: float|None=None, marketplace: str|None=None, limit: int = 3) -> list[dict]` — filtros opcionais combinados; texto comparado sem acento/maiúsculas por "contém"; `max_price <= 0` ignorado; ordena por `pricePerMeter`; vazio → `ValueError("Nenhum produto encontrado com esses critérios")`.
- `FAQ: list[dict]` `{"id", "question", "answer"}` com ids `frete`, `pagamento`, `prazo_entrega`, `trocas_devolucoes`, `venda_por_metro`, `cuidados_lavagem`; `FAQ_TOPICS: list[str]`; `FaqService().get_answer(topic_id: str) -> dict` → `ValueError("Não encontrei uma resposta para essa dúvida")`.
- `SOCIAL_MEDIA: list[dict]` `{"network", "handle", "url", "description"}` para instagram, tiktok, youtube, pinterest, whatsapp; `SocialMediaService().get_links(network: str|None=None) -> list[dict]` (None → todas; comparação sem maiúsculas) → `ValueError("Rede social não encontrada")`.
- `ATTENDANTS: list[str]`, `BUSINESS_HOURS = "segunda a sexta, das 8h às 18h; sábado, das 8h às 12h"`, `SUPPORT_WHATSAPP: str`; `SupportService().open_ticket(customer_name: str, subject: str) -> dict` `{"protocol": "AUR-000001" (sequencial por instância), "attendant" (rodízio), "customerName", "subject", "businessHours", "whatsapp"}`.

- [ ] Testes: `test_search_by_fabric_ignores_accents`, `test_search_by_color_ignores_case`, `test_search_combined_filters_sorted_by_price`, `test_search_limit_3`, `test_search_no_match_raises`, `test_search_non_positive_max_price_ignored`, `test_faq_known_topic`, `test_faq_unknown_topic_raises`, `test_social_all_and_single`, `test_social_unknown_raises`, `test_open_ticket_sequential_protocol_and_round_robin`.
- [ ] RED → implementar → GREEN; commit.

### Task 3: Prompts, schema e identificação de intenção

**Files:** Replace `prompts/v1/identify_intent.py`, `graph/state.py`; adapt `graph/nodes/identify_intent.py`; Test `tests/test_identify_intent.py`. (Remover prompts/nós médicos fica para a Task 5.)

**Consumes:** Task 2 constantes (`PRODUCTS` para listar tipos/cores/usos, `FAQ_TOPICS`, redes de `SOCIAL_MEDIA`), `COMPANY_NAME`.

**Produces:**
- `IntentSchema`: `intent: Literal["human_support","faq","social_media","product_recommendation","unknown"]`; opcionais `customerName`, `subject`, `faqTopic`, `socialNetwork`, `fabricType`, `color`, `usage`, `marketplace` (str) e `maxPrice` (float), com `description` em português.
- `get_system_prompt() -> str` (mesmo formato JSON da base: role, task, company, current_date via `to_js_iso`, catálogo resumido: tipos/cores/usos/marketplaces disponíveis, `faq_topics`, `social_networks`, regras por intenção com keywords/required_fields, `extraction_instructions`, ≥5 exemplos em português — um por intenção + saudação "oi" → unknown); `get_user_prompt_template(question: str) -> str`.
- `GraphState`: `messages` (add_messages) + `intent` + todos os campos do schema + `actionSuccess`, `actionError`, `actionData`, `error`.
- `create_identify_intent_node(llm)` com o mesmo contrato da base.

- [ ] Testes com `FakeLLM`: `test_identify_maps_product_filters`, `test_identify_llm_failure_sets_unknown`, `test_system_prompt_lists_catalog_and_topics` (o JSON contém todos os `FAQ_TOPICS`, as 5 redes e "Tecidos Aurora").
- [ ] RED → GREEN; commit.

### Task 4: Nós de ação e gerador de resposta

**Files:** Create `graph/nodes/human_support.py`, `faq.py`, `social_media.py`, `product_recommendation.py`; replace `prompts/v1/message_generator.py`, adapt `graph/nodes/message_generator.py`, `graph/nodes/validation.py`; Test `tests/test_action_nodes.py`, `tests/test_message_generator.py`.

**Consumes:** Task 2 serviços; Task 3 `GraphState`, `IntentSchema`.

**Produces:**
- `create_human_support_node(service)`, `create_faq_node(service)`, `create_social_media_node(service)`, `create_product_recommendation_node(service)` → `async (state) -> dict`. Sucesso: `{"actionSuccess": True, "actionData": <dados>}` (ticket dict; item do FAQ; lista de redes; lista de produtos). Falha: `{"actionSuccess": False, "actionError": <msg>}`; rede inexistente inclui `actionData={"availableNetworks": [...]}`.
- `missing_field_errors(state, required: list[tuple[str, str]]) -> list[str]` em `validation.py` (blank = ausente), mensagens: `customerName` → "Nome do cliente é obrigatório", `subject` → "Assunto é obrigatório", `faqTopic` → "Tema da dúvida é obrigatório"; juntadas por ", ".
- Message generator: cenário `f"{intent}_{'success'|'error'}"`, e `"unknown"` quando intent ausente/unknown; `details = {customerName, actionData, actionError, error}`; prompt (JSON, português) com papel "atendente virtual da Tecidos Aurora", cenários para os 9 casos, regra "use somente os dados de details; nunca invente produtos, preços, links ou protocolos", menu dos 4 atendimentos no `unknown`, exemplos por cenário. Fallbacks iguais à base ("Desculpe, errei!" / erro genérico).

- [ ] Testes: um sucesso e uma falha por nó (incluindo os focos 3, 4 e 5 e nome em branco); `test_message_includes_action_error_in_prompt`, `test_unknown_scenario_name`, `test_message_fallback_on_llm_error`.
- [ ] RED → GREEN; commit.

### Task 5: Grafo, servidor, limpeza, e2e e README

**Files:** Replace `graph/graph.py`, `graph/factory.py`; modify `server.py` (`question: str` com strip e `min_length=1`), `main.py` (exemplo curl); delete módulos médicos (appointment_service, scheduler, canceller, prompts/testes médicos) e ajustar `tests/fakes.py`/`conftest`; Test `tests/test_server.py`, `tests/test_factory.py`, `tests/test_router_e2e.py`; Create `README.md`.

**Consumes:** Tasks 2–4.

**Produces:** `route_by_intent(state) -> Literal["human_support","faq","social_media","product_recommendation","message"]`; `build_conversation_graph(llm, catalog, faq, social, support)`; `build_graph()`; `graph()` (serviços de módulo compartilhados, como na base); `create_app(graph=None)`.

- [ ] Testes: `test_route_by_intent` (6 casos), `test_greeting_oi_returns_200_unknown` (foco 1), `test_empty_question_returns_422` (`""` e `"   "`), `test_chat_product_flow`, `test_chat_llm_down_returns_200_with_fallback`, `test_graph_exception_returns_500`, factory compartilha serviços.
- [ ] e2e (`-m e2e`, pula sem chave, `with TestClient(...)`): uma pergunta real por intenção afirmando `intent` e `actionSuccess` True, mais "oi" → `unknown`.
- [ ] README em português: o que é, fluxo, dados de exemplo, rodar, exemplos de perguntas para cada caminho (curl e PowerShell), testes.
- [ ] `uv run pytest -q` (com chave: tudo passa); servidor no ar responde aos 4 caminhos; commit.
