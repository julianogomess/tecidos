# Migração medical-appointment-z → Python — Plano de implementação

> **Para agentes:** use superpowers:executing-plans (ou subagent-driven-development) tarefa a tarefa. Passos em checkbox (`- [ ]`).

**Objetivo:** portar o projeto TypeScript para Python com o mesmo comportamento.

**Arquitetura:** FastAPI expõe `POST /chat`; o handler invoca um `StateGraph` do LangGraph com os nós `identify_intent` → (`schedule` | `cancel` | `message`) → `message`. Saída estruturada do LLM via `ChatOpenAI.with_structured_output(<Pydantic>)` apontado para o OpenRouter. Dependências injetadas por factory, como no original.

**Stack:** Python 3.12 (uv), FastAPI, uvicorn, langgraph, langchain-openai, pydantic v2, python-dotenv, pytest, pytest-asyncio, httpx.

**Spec:** `docs/specs/2026-12-05-migracao-python-design.md`
**Fonte original:** `referencia/03-medical-appointment-z/` (cópia do repositório).

## Restrições globais
- `requires-python = ">=3.12"`; projeto em `01-medical-appointment-py/`, pacote `src/medical_appointment/`.
- Contrato: `POST /chat` body `{"question": str}` com `min_length=10` (422 se menor); resposta 200 = estado final do grafo em JSON; 500 com `{"error": "An error occurred while processing your request."}` em exceção.
- Prompts, profissionais, agendamentos-semente e mensagens de erro copiados literalmente do original (textos em PT-BR mantidos).
- Modelo: `arcee-ai/trinity-large-preview:free`, provider `{"sort": {"by": "throughput", "partition": "none"}}`, temperature 0.7, x_title `IA Devs - Prompt Chaining Article Generator`, base_url `https://openrouter.ai/api/v1`.
- Repositório git local na branch `feat/migracao-python`: cada tarefa termina com um commit.

## Foco de revisão
1. LLM devolve `datetime` com offset (`2026-12-06T13:00:00-03:00`) em vez de `Z` → deve casar com o mesmo instante UTC (Task 2).
2. `question` com menos de 10 caracteres → 422, sem chamar o LLM (Task 4).
3. Falha do OpenRouter (sem chave/rede) → `intent: "unknown"`, `error` preenchido e resposta 200 com mensagem de fallback, nunca 500 (Task 3).
4. Agendar sem nome do paciente → `actionSuccess: false` e `actionError` citando o campo ausente (Task 3).
5. Cancelar agendamento inexistente → `actionSuccess: false`, `actionError: "Agendamento não encontrado para cancelamento"` (Task 3).

---

### Task 1: Ambiente e esqueleto do projeto

**Files:** Create `pyproject.toml`, `.env.example`, `.gitignore`, `langgraph.json`, `src/medical_appointment/__init__.py`, `src/medical_appointment/config.py`.

**Produces:**
- `Config` (dataclass): `api_key: str, http_referer: str, x_title: str, models: list[str], provider: dict, temperature: float`.
- `load_config() -> Config` — lê `OPENROUTER_API_KEY` via dotenv; avisa (warning, não falha) se ausente, como o `console.assert` original.

- [ ] Instalar uv: `py -m pip install --user uv`; `uv python install 3.12`.
- [ ] `uv init`/`pyproject.toml` com as deps da stack; `uv sync` → sucesso.
- [ ] `.env.example` igual ao original; `langgraph.json`: `{"dependencies": ["."], "graphs": {"medical_appointments": "./src/medical_appointment/graph/factory.py:graph"}, "env": ".env"}`.
- [ ] Verificar: `uv run python -c "from medical_appointment.config import load_config; print(load_config().models)"` imprime a lista de modelos.

### Task 2: AppointmentService

**Files:** Create `src/medical_appointment/services/appointment_service.py`; Test `tests/test_appointment_service.py`.

**Produces:**
- `PROFESSIONALS: list[dict]` (`id`, `name`, `specialty`) — os 3 do original.
- `AppointmentService()` — cada instância com cópia própria da semente (Joao da Silva hoje 11:00 UTC com prof. 1; Luana Costa amanhã 14:00 UTC com prof. 2).
- `parse_datetime(value: str) -> datetime` — ISO, aceita `Z` e offsets, retorna aware em UTC.
- `get_appointment(professional_id: int, date: datetime, patient_name: str | None = None) -> dict | None`
- `check_availability(professional_id: int, date: datetime) -> bool`
- `book_appointment(professional_id: int, date: datetime, patient_name: str, reason: str) -> dict` — `ValueError("Horário indisponível para este profissional")`.
- `cancel_appointment(professional_id: int, patient_name: str, date: datetime) -> None` — `ValueError("Agendamento não encontrado para cancelamento")`.

- [ ] Testes: `test_book_free_slot_returns_appointment`, `test_book_taken_slot_raises` (prof 1, hoje 11:00Z), `test_cancel_existing_removes` (Joao da Silva), `test_cancel_missing_raises`, `test_offset_datetime_matches_same_instant` (`parse_datetime("...T08:00:00-03:00") == parse_datetime("...T11:00:00Z")` e encontra o agendamento semente).
- [ ] Rodar `uv run pytest tests/test_appointment_service.py -v` → FAIL; implementar; → PASS.

### Task 3: Prompts, OpenRouterService e nós

**Files:** Create `prompts/v1/identify_intent.py`, `prompts/v1/message_generator.py`, `services/openrouter_service.py`, `graph/state.py`, `graph/nodes/{identify_intent,scheduler,canceller,message_generator}.py` (todos sob `src/medical_appointment/`); Test `tests/test_nodes.py`.

**Consumes:** Task 1 `Config`; Task 2 `AppointmentService`, `PROFESSIONALS`, `parse_datetime`.

**Produces:**
- `IntentSchema(BaseModel)`: `intent: Literal["schedule","cancel","unknown"]`, opcionais `professionalId: int`, `professionalName`, `datetime`, `patientName`, `reason` (camelCase, mesmos `description`).
- `MessageSchema(BaseModel)`: `message: str` (`min_length=10`).
- `get_system_prompt(...) -> str` / `get_user_prompt_template(...) -> str` em cada módulo de prompt — `json.dumps(..., ensure_ascii=False)` do mesmo objeto do original; `current_date` = agora em ISO.
- `StructuredResult(BaseModel)`: `success: bool`, `data: Any | None = None`, `error: str | None = None`.
- `OpenRouterService(config: Config)`; `async generate_structured(system_prompt: str, user_prompt: str, schema: type[BaseModel]) -> StructuredResult` — `ChatOpenAI(..., extra_body={"models": ..., "provider": ...}, default_headers={...}).with_structured_output(schema)`; erro → `success=False` (correção intencional).
- `GraphState(TypedDict, total=False)`: `messages: Annotated[list[AnyMessage], add_messages]` + campos do original (`patientName`, `intent`, `professionalId`, `professionalName`, `datetime`, `reason`, `actionSuccess`, `actionError`, `appointmentData`, `error`).
- Fábricas `create_identify_intent_node(llm)`, `create_scheduler_node(service)`, `create_canceller_node(service)`, `create_message_generator_node(llm)` → `async (state) -> dict`. O nó de mensagem retorna apenas `{"messages": [AIMessage(...)]}` (o reducer anexa); fallback `"Desculpe, errei!"` quando `success` é falso. Validação de campos obrigatórios com mensagens `"Professional ID is required"`, `"Appointment datetime is required"`, `"Patient name is required"` unidas por `", "`.

- [ ] Testes com `FakeLLM` (retorna `StructuredResult` predefinido): `test_identify_intent_maps_fields`, `test_identify_intent_llm_failure_sets_unknown_and_error`, `test_scheduler_missing_patient_name`, `test_scheduler_success_sets_appointment_data`, `test_canceller_missing_appointment`, `test_message_fallback_on_llm_error` (última mensagem == `"Desculpe, errei!"`).
- [ ] FAIL → implementar → `uv run pytest tests/test_nodes.py -v` PASS.

### Task 4: Grafo, factory e servidor FastAPI

**Files:** Create `graph/graph.py`, `graph/factory.py`, `server.py`, `main.py`; Test `tests/test_server.py`.

**Consumes:** Task 3 (nós, `GraphState`, `OpenRouterService`), Task 2.

**Produces:**
- `route_by_intent(state: GraphState) -> Literal["schedule","cancel","message"]` — `error` ou intent ausente/`unknown` → `"message"`.
- `build_appointment_graph(llm_client, appointment_service) -> CompiledStateGraph`; `build_graph()` na factory; `graph` no nível de módulo para o `langgraph dev`.
- `create_app(graph=None) -> FastAPI`; resposta serializa `messages` como `[{"type": m.type, "content": m.content}]`.
- `main.py`: uvicorn em `0.0.0.0:3000`.

- [ ] Testes (grafo com `FakeLLM`): `test_route_by_intent` (4 casos), `test_short_question_returns_422`, `test_chat_schedule_flow_returns_success` (intent schedule + dados válidos → `actionSuccess` true, última mensagem AI), `test_chat_llm_down_returns_200_with_fallback`.
- [ ] FAIL → implementar → `uv run pytest tests/test_server.py -v` PASS.

### Task 5: E2E real, README e validação

**Files:** Create `tests/test_router_e2e.py`, `README.md`.

- [ ] Portar os 2 testes e2e do original (agendar marcado `skip` como no original; cancelar), com `pytest.mark.skipif` sem `OPENROUTER_API_KEY`.
- [ ] README: instalação com uv, `.env`, `uv run python -m medical_appointment.main`, exemplo `curl`, testes, `langgraph dev`, diferenças em relação ao original.
- [ ] `uv run pytest -v` → unitários PASS, e2e PASS ou SKIP (sem chave).
- [ ] Subir o servidor e fazer `POST /chat` com pergunta curta → 422.
