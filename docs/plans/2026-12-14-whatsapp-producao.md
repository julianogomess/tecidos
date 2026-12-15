# Atendimento Tecidos no WhatsApp (produção) — Plano

> **Para agentes:** use superpowers:subagent-driven-development ou superpowers:executing-plans, tarefa por tarefa. Passos em checkbox (`- [ ]`).

**Objetivo:** o atendimento de `02-atendimento-tecidos/` responde clientes no número comercial do WhatsApp, lembra a conversa e avisa o funcionário no WhatsApp quando um chamado é aberto.

**Arquitetura:** FastAPI ganha um webhook da WhatsApp Cloud API; cada mensagem passa por deduplicação, limite de uso e handoff antes do grafo LangGraph, que agora tem checkpointer SQLite (`thread_id` por cliente). Conteúdo da loja sai do código para JSON; equipe vem de variável de ambiente.

**Stack:** Python 3.12, FastAPI, LangGraph + `langgraph-checkpoint-sqlite`, `aiosqlite`, `httpx`, OpenRouter, Docker no Railway.

**Spec:** `docs/specs/2026-12-14-whatsapp-producao-design.md`. Projeto `02-atendimento-tecidos/`.

O plano tem duas partes: **A — suas ações** (contas, painéis, conteúdo, decisões que só o dono da loja pode fazer) e **B — minhas ações** (código, testes, deploy assistido). A tabela de fases no fim mostra o que depende do quê.

---

# Parte A — Suas ações

Nada aqui exige programar. Onde houver um valor para me passar, **não cole tokens ou segredos no chat**: coloque no `.env` local (eu deixo o modelo pronto) e, no deploy, nas variáveis do Railway.

### A1. Conta empresarial na Meta (pode começar já)
- [ ] Entrar em `business.facebook.com` e criar (ou usar) o **Portfólio empresarial** da loja, com o CNPJ.
- [ ] Em `developers.facebook.com` → *Meus apps* → *Criar app* → tipo **Empresa** → vincular ao portfólio.
- [ ] No app, adicionar o produto **WhatsApp**. A Meta cria um **número de teste** e uma conta WhatsApp Business (WABA).
- [ ] Em *WhatsApp → Configuração da API*: adicionar o **seu celular** como destinatário de teste (até 5 números) e confirmar o código recebido.
- [ ] Anotar no `.env`: `WHATSAPP_PHONE_NUMBER_ID` (do número de teste) e a versão da API mostrada no exemplo de `curl` (ex.: `v23.0`) em `WHATSAPP_API_VERSION`.

### A2. Token permanente e segredos
- [ ] Portfólio → *Configurações* → *Usuários do sistema* → criar usuário **Admin** → *Adicionar ativos*: o app e a conta do WhatsApp (controle total).
- [ ] *Gerar token* com as permissões `whatsapp_business_messaging` e `whatsapp_business_management`, **sem expiração** → `.env` em `WHATSAPP_TOKEN`.
- [ ] App → *Configurações do app → Básico* → **Chave secreta do app** → `.env` em `WHATSAPP_APP_SECRET`.
- [ ] Inventar uma frase longa aleatória → `.env` em `WHATSAPP_VERIFY_TOKEN` (é a senha que a Meta usa para conferir o webhook).

### A3. Template de aviso aos funcionários
- [ ] *WhatsApp Manager → Modelos de mensagem → Criar*: categoria **Utilidade**, nome `novo_chamado`, idioma **Português (BR)**, corpo exatamente:
  ```
  Novo chamado {{1}} na Tecidos Aurora.
  Cliente: {{2}}
  Assunto: {{3}}
  Fale com o cliente pelo link: {{4}}
  Para encerrar, responda: #fim seguido do protocolo.
  ```
  Exemplos pedidos pela Meta: `AUR-000001`, `Ana Paula`, `Pedido chegou com defeito`, `https://wa.me/5511988887777`.
- [ ] Aguardar aprovação (minutos a horas). Se recusar, me mande o motivo.
- [ ] Trocar "Tecidos Aurora" pelo nome real da loja aqui e em A5 se for diferente.

### A4. Equipe
- [ ] Listar os funcionários que vão receber chamados: nome e celular no formato `55` + DDD + número (ex.: `5511988887777`).
- [ ] Avisar cada um e obter o **ok para receber mensagens do número da loja** (opt-in exigido pela Meta).
- [ ] Enquanto estiver no número de teste, cadastrar esses celulares também como destinatários de teste (A1).
- [ ] Colocar no `.env` em `EQUIPE_JSON` (eu deixo o formato pronto no `.env.example`).

### A5. Conteúdo da loja
Depois da tarefa B1 eu entrego os modelos em `02-atendimento-tecidos/conteudo-modelo/`. Você:
- [ ] Preenche `loja.json` (nome, horário, link do WhatsApp, e-mail para a política de privacidade), `catalogo.json`, `faq.json` e `redes.json` com os dados reais (links de produto reais do Mercado Livre/Shopee).
- [ ] Roda o validador (comando no README) e corrige o que ele apontar — ou me envia os arquivos e eu valido.
- [ ] Revisa a política de privacidade que eu redijo (B7) e confirma o e-mail de contato.

### A6. Teste local com ngrok (junto comigo, depois de B5)
- [ ] Criar conta gratuita no ngrok e instalar (eu passo os comandos).
- [ ] No painel do app → *WhatsApp → Configuração → Webhook*: colar a URL que eu indicar (`https://<ngrok>/webhook`) e o `WHATSAPP_VERIFY_TOKEN`; clicar em **Verificar e salvar**; em *Campos do webhook*, assinar **messages**.
- [ ] Mandar mensagens do seu celular para o número de teste seguindo o roteiro de testes que eu entrego (B8).

### A7. Hospedagem
- [ ] Criar conta no **Railway** (plano Hobby, ~US$ 5/mês) e conectar o GitHub com este repositório — ou me dizer se prefere outro provedor.
- [ ] Criar o serviço apontando para `02-atendimento-tecidos/`, adicionar um **Volume** montado em `/data` e copiar as variáveis do `.env` para *Variables* (eu passo a lista exata).
- [ ] Trocar a URL do webhook no painel da Meta para `https://<seu-app>.up.railway.app/webhook`.
- [ ] Garantir créditos no OpenRouter e ativar um alerta de saldo.

### A8. Número real e publicação
- [ ] **Decidir o número:** (a) número novo só para o bot — mais simples e sem risco; ou (b) o número comercial atual, migrando-o para a API (avalie a opção de *coexistência* oferecida no cadastro, que mantém o app WhatsApp Business no celular, e leia as limitações antes).
- [ ] Concluir a **verificação da empresa** (*Central de segurança* do portfólio, documentos do CNPJ).
- [ ] Adicionar o número real em *WhatsApp Manager → Números de telefone*, aprovar o **nome de exibição** e trocar `WHATSAPP_PHONE_NUMBER_ID` no Railway.
- [ ] Cadastrar **forma de pagamento** na conta do WhatsApp (os avisos por template são cobrados).
- [ ] No app → *Configurações → Básico*: colar a URL da política (`https://<seu-app>/privacidade`) e colocar o app em modo **Publicado/Live**.
- [ ] Rodar o piloto (B8) com 2–3 clientes de confiança antes de divulgar.

---

# Parte B — Minhas ações

## Restrições globais
- Textos para cliente e equipe em português; código e nomes de função em inglês, seguindo o padrão do projeto.
- Nunca registrar em log token, App Secret, texto das mensagens ou telefone completo (só os 4 últimos dígitos: `***7777`).
- `.env`, `var/` (banco local) e `conteudo/` real ignorados pelo git; `EQUIPE_JSON` nunca commitado.
- Testes unitários não acessam a rede: WhatsApp e LLM sempre falsos (`tests/fakes.py`). Os e2e continuam marcados `e2e`.
- uv: `"C:/Users/Juliano Gomes/.local/bin/uv.exe"` com `UV_SYSTEM_CERTS=1 PYTHONUTF8=1`.
- Os testes existentes continuam passando a cada tarefa (`uv run pytest -m "not e2e"`).

## Review Focus
- **Reenvio da Meta:** o mesmo `wamid` entregue duas vezes (inclusive em paralelo) gera uma resposta só. Teste em T5.
- **Duas mensagens seguidas do mesmo cliente:** processadas em ordem, a segunda enxerga a primeira no histórico. Teste em T5.
- **Assunto com quebra de linha ou muito longo:** o template é enviado com o assunto numa linha só, até 200 caracteres. Teste em T6.
- **Telefone da equipe sem o 9º dígito no `wa_id`:** `551188887777` é reconhecido como `5511988887777` para o `#fim`. Teste em T6.
- **Falha no envio do aviso ao funcionário:** o cliente ainda recebe a confirmação do chamado e o erro fica no log. Teste em T6.

---

### Task 1 (B1): Conteúdo em JSON

**Arquivos:**
- Criar: `src/atendimento_tecidos/content.py`, `src/atendimento_tecidos/content_default/{loja,catalogo,faq,redes}.json` (os dados atuais, idênticos), `conteudo-modelo/` (cópia comentada no README, para o dono preencher)
- Modificar: `company.py`, `services/catalog_service.py`, `services/faq_service.py`, `services/social_media_service.py`, `services/support_service.py` (passam a ler de `get_content()`), `.gitignore` (`conteudo/`)
- Testes: `tests/test_content.py`

**Interfaces:**
- Produz: `load_content(directory: Path) -> Content` (dataclass `Content(store: dict, products: list[dict], faq: list[dict], social: list[dict])`); `get_content() -> Content` (cacheado, lê `CONTENT_DIR` ou `content_default/`); `validate_content(directory: Path) -> list[str]` (lista de erros em português); CLI `python -m atendimento_tecidos.content validar <pasta>`.
- `loja.json`: `{"nome", "horario", "whatsappLink", "whatsappExibicao", "emailPrivacidade"}`. Os nomes `PRODUCTS`, `FAQ`, `FAQ_TOPICS`, `SOCIAL_MEDIA`, `BUSINESS_HOURS`, `SUPPORT_WHATSAPP`, `COMPANY_NAME` continuam existindo (vêm de `get_content()`), para prompts e testes não mudarem.

- [ ] Testes: `test_default_content_matches_current_data` (12 produtos, 6 FAQ, 5 redes, nome "Tecidos Aurora"); `test_validate_reports_missing_field` (produto sem `pricePerMeter` → `"catalogo.json, item 3: falta pricePerMeter"`); `test_validate_rejects_bad_marketplace` (só `mercado_livre`/`shopee`); `test_validate_rejects_duplicate_faq_id`; `test_content_dir_env_overrides_default` (monkeypatch `CONTENT_DIR`, limpar cache).
- [ ] Rodar e ver falhar; implementar; rodar tudo (`-m "not e2e"`) e ver passar.
- [ ] README: seção "Conteúdo da loja" com o formato de cada arquivo e o comando do validador.
- [ ] Commit `feat(atendimento-tecidos): conteúdo da loja em arquivos JSON`.

### Task 2 (B2): Armazenamento SQLite

**Arquivos:**
- Criar: `src/atendimento_tecidos/storage.py`
- Modificar: `pyproject.toml` (deps `aiosqlite`, `langgraph-checkpoint-sqlite`, `httpx` em produção)
- Testes: `tests/test_storage.py` (banco em `tmp_path`)

**Interfaces:**
- Produz `class Store` com `@classmethod async def open(path: Path) -> Store`, `async close()` e:
  - `async mark_message_seen(message_id: str) -> bool` — `True` só na primeira vez (insert com chave única, atômico).
  - `async next_ticket(customer_name: str, subject: str, customer_phone: str | None, attendants: list[str]) -> dict` — protocolo `AUR-{n:06d}` com contador persistido e atendente em rodízio persistido; grava o chamado (`notified = 0`).
  - `async set_ticket_notified(protocol: str, ok: bool) -> None`
  - `async start_handoff(phone: str, protocol: str, attendant: str, hours: int) -> None`; `async active_handoff(phone: str) -> dict | None` (`{"protocol", "attendant", "lastNoticeAt"}`, ignora expirados); `async touch_handoff_notice(phone: str) -> None`; `async end_handoff(protocol: str) -> bool`.
  - `async session_thread(phone: str, timeout_hours: int) -> str` — devolve `"{phone}:{n}"`, incrementa `n` se a última mensagem foi há mais que `timeout_hours`; atualiza `last_seen`.
  - `async hit_rate_limit(phone: str, limit: int = 30) -> bool` — `True` quando passou de `limit` mensagens na última hora.
  - `async purge_older_than(days: int = 90) -> None`
- Tabelas: `seen_messages`, `counters`, `tickets`, `handoffs`, `sessions`, `rate_events`.

- [ ] Testes: `test_mark_message_seen_once` (2ª chamada `False`, inclusive com `asyncio.gather` de duas); `test_ticket_counter_survives_reopen` (fecha e reabre o banco → `AUR-000002`); `test_round_robin_persists`; `test_handoff_expires` (monkeypatch do relógio); `test_end_handoff_by_protocol`; `test_session_rotates_after_timeout` (`:1` → `:2` após 13h); `test_rate_limit_after_30`.
- [ ] Rodar e ver falhar; implementar; ver passar.
- [ ] Commit `feat(atendimento-tecidos): armazenamento SQLite de chamados, sessões e handoff`.

### Task 3 (B3): Equipe e chamados persistentes

**Arquivos:**
- Modificar: `services/support_service.py`, `graph/nodes/human_support.py`, `graph/state.py`, `graph/factory.py`, `config.py`, `.env.example`
- Testes: `tests/test_action_nodes.py`, `tests/test_support_service.py`

**Interfaces:**
- Consome: `Store.next_ticket`.
- Produz: `load_staff() -> list[dict]` em `config.py` (lê `EQUIPE_JSON`; vazio/ausente → a lista fictícia atual sem telefone, para demo e testes; telefone fora de `^55\d{10,11}$` → `ValueError` na inicialização com mensagem clara). `SupportService(store: Store | None, staff: list[dict])` com `async open_ticket(customer_name, subject, customer_phone=None) -> dict` — sem `store`, mantém o contador em memória (demo). O dict ganha `attendantPhone` (pode ser `None`) e `customerPhone`.
- `GraphState` ganha `customerPhone: str` e `profileName: str` (preenchidos pelo webhook). `human_support` usa `customerName` ou, se vazio, `profileName`.

- [ ] Testes: `test_ticket_uses_profile_name_when_name_missing`; `test_ticket_still_requires_subject`; `test_load_staff_rejects_bad_phone`; `test_load_staff_default_when_env_missing`; atualizar os testes existentes para `await open_ticket`.
- [ ] Rodar e ver falhar; implementar; rodar tudo e ver passar.
- [ ] Commit `feat(atendimento-tecidos): equipe configurável e protocolos persistentes`.

### Task 4 (B4): Memória da conversa

**Arquivos:**
- Modificar: `graph/graph.py`, `graph/nodes/identify_intent.py`, `graph/nodes/message_generator.py`, `prompts/v1/identify_intent.py`, `prompts/v1/message_generator.py`, `server.py` (`/chat` com `sessionId` opcional), `texts.py`
- Criar: `utils/history.py`
- Testes: `tests/test_memory.py`, ajustes em `test_identify_intent.py` e `test_message_generator.py`

**Interfaces:**
- `build_conversation_graph(llm, catalog, faq, social, support, checkpointer=None)` — compila com o checkpointer quando dado.
- `TURN_FIELDS: tuple[str, ...]` (intent, customerName, subject, faqTopic, socialNetwork, fabricType, color, usage, maxPrice, marketplace, actionSuccess, actionError, actionData, error) — `identify_intent` devolve todos eles, `None` quando ausentes, zerando o turno anterior.
- `recent_history(messages, limit=10) -> list[dict]` (`{"role": "cliente"|"atendente", "text"}`) em `utils/history.py`; nó `message` remove mensagens além das 20 mais recentes com `RemoveMessage`.
- `get_user_prompt_template(question: str, history: list[dict])` em ambos os prompts. Remover as regras "cada mensagem é tratada separadamente / mande tudo numa única mensagem"; nos erros, pedir só o dado que falta. Acrescentar regra de formato WhatsApp: `*negrito*`, listas com hífen, links em texto puro, sem markdown de link.
- `POST /chat` aceita `{"question", "sessionId"?}`; sem `sessionId`, usa um `uuid4` (sem memória, como hoje).

- [ ] Testes: `test_second_turn_sees_first_in_prompt` (FakeLLM; a 2ª chamada de intenção contém o texto da 1ª pergunta); `test_turn_fields_reset` (filtro `color` do turno 1 não vaza para o turno 2 quando o LLM não o devolve); `test_history_trimmed_to_20`; `test_chat_without_session_has_no_memory`; `test_prompt_has_no_single_message_rule`.
- [ ] Rodar e ver falhar; implementar; ver passar; rodar os e2e (`-m e2e -s`) e conferir que os 5 cenários continuam acertando a intenção.
- [ ] Commit `feat(atendimento-tecidos): memória da conversa por sessão`.

### Task 5 (B5): Cliente WhatsApp e webhook

**Arquivos:**
- Criar: `services/whatsapp_client.py`, `whatsapp/webhook.py` (rotas), `whatsapp/parsing.py`, `whatsapp/formatting.py`, `whatsapp/handler.py`
- Modificar: `server.py` (inclui o router, abre `Store` e `AsyncSqliteSaver` no `lifespan`), `config.py` (`WhatsAppConfig`), `main.py` (porta de `PORT`, padrão 3000)
- Testes: `tests/test_whatsapp_parsing.py`, `tests/test_whatsapp_formatting.py`, `tests/test_webhook.py`; `tests/fakes.py` ganha `FakeWhatsApp`

**Interfaces:**
- `WhatsAppClient(config)`: `async send_text(to: str, body: str) -> None`; `async send_template(to: str, name: str, params: list[str]) -> None`; erro HTTP → `WhatsAppError` (mensagem sem o token). URL: `https://graph.facebook.com/{version}/{phone_number_id}/messages`.
- `parse_webhook(payload: dict) -> list[IncomingMessage]` — `IncomingMessage(id, wa_id, profile_name, kind: Literal["text","other"], text: str | None)`; ignora `statuses`.
- `verify_signature(raw: bytes, header: str | None, app_secret: str) -> bool` (`hmac.compare_digest`).
- `to_whatsapp(text: str) -> list[str]` — sanitiza (`**x**`→`*x*`, `[t](u)`→`t: u`) e divide em partes ≤ 4096, quebrando em parágrafo/linha.
- `MessageHandler(graph, store, whatsapp, staff, settings)` com `async handle(msg: IncomingMessage) -> None`, nesta ordem: dedupe → equipe? (T6) → rate limit → não-texto → handoff ativo? (T6) → grafo com `thread_id = await store.session_thread(...)` e `customerPhone`/`profileName` no estado → `send_text` de cada parte. Lock por `wa_id`. Qualquer exceção → log mascarado + `GENERIC_ERROR_MESSAGE` ao cliente.
- Rotas: `GET /webhook` (verificação; token errado → 403); `POST /webhook` (assinatura inválida → 403; válida → 200 imediato e `BackgroundTasks`).

- [ ] Testes: `test_get_webhook_returns_challenge` / `test_get_webhook_wrong_token_403`; `test_post_webhook_bad_signature_403`; `test_text_message_gets_reply` (FakeWhatsApp recebe `send_text("5511...", ...)`); `test_duplicate_message_replied_once`; `test_two_messages_same_phone_in_order`; `test_non_text_gets_fixed_reply_and_no_llm_call`; `test_status_events_ignored`; `test_rate_limit_message_once_per_hour`; `test_reply_goes_to_wa_id_unchanged` (`551188887777` sem 9); `test_formatting_sanitizes_and_splits`; `test_logs_mask_phone` (caplog não contém o número completo nem o texto).
- [ ] Rodar e ver falhar; implementar; ver passar.
- [ ] Commit `feat(atendimento-tecidos): webhook e cliente da WhatsApp Cloud API`.
- [ ] **Checkpoint com você:** teste local com ngrok (A6).

### Task 6 (B6): Aviso ao funcionário, handoff e comandos da equipe

**Arquivos:**
- Criar: `whatsapp/staff.py`
- Modificar: `whatsapp/handler.py`, `texts.py`
- Testes: `tests/test_handoff.py`

**Interfaces:**
- Consome: `Store.start_handoff/active_handoff/touch_handoff_notice/end_handoff/set_ticket_notified`, `WhatsAppClient.send_template`.
- `template_param(text: str, limit: int = 200) -> str` — troca quebras/tabs por espaço, colapsa espaços, corta em `limit` com "…".
- `same_phone(a: str, b: str) -> bool` — iguais, ou iguais após inserir o 9 depois do DDD em números BR de 12 dígitos.
- `parse_staff_command(text: str) -> tuple[Literal["fim","ajuda"], str | None]` — `#fim aur-000123` → `("fim", "AUR-000123")`, qualquer outra coisa → `("ajuda", None)`.
- No handler: depois do grafo, se `intent == "human_support"` e `actionSuccess`, `start_handoff` e `send_template(attendantPhone, "novo_chamado", [protocolo, nome, assunto, "https://wa.me/{wa_id}"])` → `set_ticket_notified`. Sem telefone do atendente (modo demo) → não envia.
- Textos fixos em `texts.py`: `HANDOFF_NOTICE`, `STAFF_HELP`, `STAFF_CLOSED`, `STAFF_NOT_FOUND`, `NON_TEXT_MESSAGE`, `RATE_LIMIT_MESSAGE` (redação da spec).

- [ ] Testes: `test_ticket_notifies_attendant_with_template` (params exatos); `test_template_param_single_line_200`; `test_notify_failure_still_confirms_customer` (FakeWhatsApp lança no template; cliente recebe a resposta, `notified = 0`, erro no log); `test_handoff_blocks_graph_and_sends_notice_once_per_30min`; `test_staff_fim_closes_handoff`; `test_staff_fim_unknown_protocol`; `test_staff_without_ninth_digit_recognized`; `test_staff_never_enters_graph`; `test_handoff_expires_after_hours`.
- [ ] Rodar e ver falhar; implementar; ver passar.
- [ ] Commit `feat(atendimento-tecidos): aviso ao atendente e handoff`.

### Task 7 (B7): Pronto para produção

**Arquivos:**
- Criar: `Dockerfile`, `.dockerignore`, `src/atendimento_tecidos/static/privacidade.html` (texto em português com nome e e-mail de `loja.json`), `docs/whatsapp-producao.md` (guia passo a passo da Parte A com prints de onde clicar, lista de variáveis do Railway e roteiro de testes)
- Modificar: `server.py` (`ENABLE_DEMO`, `/health`, `/privacidade`, tarefa diária `purge_older_than(90)` no lifespan), `.env.example` (todas as variáveis com comentários), `README.md`
- Testes: `tests/test_server.py`

**Interfaces:**
- `create_app(graph=None, report_path=None, *, settings: Settings | None = None)`; `Settings` em `config.py` com os campos da spec e padrões.
- Dockerfile: imagem `python:3.12-slim` + uv, `uv sync --frozen --no-dev`, `CMD` roda `atendimento_tecidos.main` em `PORT`; `STORAGE_DIR=/data`.

- [ ] Testes: `test_demo_routes_hidden_by_default` (`/`, `/api/scenarios`, `/chat` → 404); `test_demo_routes_with_enable_demo`; `test_health`; `test_privacy_page_uses_store_name_and_email`.
- [ ] Rodar e ver passar; `docker build` local e `docker run` respondendo `/health`.
- [ ] Commit `feat(atendimento-tecidos): configuração de produção, Docker e guia de publicação`.

### Task 8 (B8): Validação ponta a ponta e piloto

- [ ] Rodar `uv run pytest` completo (unitários + e2e) e gerar o relatório.
- [ ] Revisão de código da branch inteira (`/code-review`) e correção dos achados.
- [ ] Com você no ngrok (A6) e depois no Railway (A7), seguir o roteiro de `docs/whatsapp-producao.md`: saudação; produto em duas mensagens ("quero linho" → "até 50 reais"); FAQ; redes; chamado sem nome (usa o perfil); funcionário recebe o template; cliente escreve durante o handoff; funcionário manda `#fim`; áudio; mensagem repetida; reinício do serviço mantém o protocolo seguinte.
- [ ] Anotar resultados no guia, ajustar prompts se necessário e liberar o piloto (A8).

---

## Fases e dependências

| Fase | Você | Eu | Bloqueia |
|---|---|---|---|
| 1 | A1, A2, A3, A4 (em paralelo) | T1, T2, T3, T4 | nada — começo já |
| 2 | A5 (conteúdo real, depois de T1) | T5 | T5 precisa de A1+A2 só para o teste real |
| 3 | A6 (ngrok, comigo) | T6 | A3 aprovado para testar o aviso |
| 4 | A7 (Railway) | T7 | — |
| 5 | A8 (número real, verificação, publicação) | T8 | piloto precisa de A8 |

Estimativa de custo mensal para uma loja pequena: Railway ~US$ 5; OpenRouter menos de US$ 1 a cada 1.000 mensagens; WhatsApp: conversas iniciadas pelo cliente e respostas dentro de 24h sem custo, avisos por template de utilidade cobrados por envio (centavos cada — conferir a tabela atual da Meta para o Brasil).

---

### Task 9 (B9): Resumo de conversas longas e memória da cliente

Spec: adendo "resumo de conversas e memória da cliente". Executada antes da T8, para a revisão final cobrir este código.

**Arquivos:**
- Criar: `prompts/v1/summarization.py`, `services/summarizer.py`, `utils/profile.py`
- Modificar: `storage.py`, `graph/state.py`, `graph/nodes/human_support.py`, `prompts/v1/identify_intent.py`, `prompts/v1/message_generator.py`, `graph/nodes/identify_intent.py`, `graph/nodes/message_generator.py`, `whatsapp/handler.py`, `server.py`, `static/privacidade.html`, `README.md`
- Testes: `tests/test_profile.py`, `tests/test_summarizer.py`, ajustes em `tests/test_webhook.py`

**Interfaces:**
- `Store.get_profile(phone) -> dict | None` (`{"name", "interests": list[str], "notes", "recentTickets": list[str]}`); `Store.update_profile(phone, *, name=None, interest=None, notes=None) -> None` (merge: campos `None` não apagam; `interest` entra no topo, sem repetir, máximo 5); `purge_older_than` também apaga perfis.
- `interest_from_turn(state: dict) -> str | None` em `utils/profile.py` (ex.: `"linho, até R$ 50/m, para cortinas"`, só em `product_recommendation`).
- `SummarySchema` (pydantic: `customerName`, `interests`, `openIssues`, `keyContext`), `get_summarization_system_prompt()`, `get_summarization_user_prompt(history, previous)`.
- `ConversationSummarizer(llm, store, trigger=12, keep=4)` com `async maybe_summarize(graph, thread_id: str, phone: str | None) -> bool` (True se resumiu).
- `GraphState` ganha `conversationSummary: dict` e `customerProfile: dict` (fora de `TURN_FIELDS`).

- [ ] Testes: `test_profile_merge_and_limits`, `test_profile_recent_tickets`, `test_profile_purged_after_90_days`, `test_interest_from_turn`; `test_summarizes_after_trigger_and_keeps_last_4`, `test_summary_merges_previous`, `test_no_summary_below_trigger`, `test_summary_failure_changes_nothing`, `test_summary_updates_profile_notes`; `test_prompts_get_summary_and_profile`; `test_profile_name_used_for_ticket`; `test_handler_loads_profile_and_updates_interest`; `test_handler_summarizes_after_reply`.
- [ ] Rodar e ver falhar; implementar; ver passar; e2e + conversa longa com o modelo real.
- [ ] Commit `feat(atendimento-tecidos): resumo de conversas longas e memória da cliente`.
