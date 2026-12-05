# Medical Appointment (Python)

Port em Python do app `03-medical-appointment-z` (TypeScript): um grafo LangGraph que recebe uma pergunta em linguagem natural, identifica a intenção (agendar, cancelar ou desconhecida), executa a ação num serviço de agendamentos em memória e gera a mensagem de resposta. O LLM é acessado via OpenRouter.

## Fluxo do grafo

```
START -> identifyIntent --+--> schedule --+
                          |               |
                          +--> cancel ----+--> message --> END
                          |               |
                          +---------------+
                  (unknown ou erro vai direto para message)
```

## Estrutura

```
src/medical_appointment/
  config.py            # configuração (OpenRouter, modelo)
  main.py              # sobe o servidor em 0.0.0.0:3000
  server.py            # FastAPI: POST /chat
  prompts/v1/          # prompts e schemas Pydantic
  services/            # AppointmentService (em memória), OpenRouterService
  graph/               # state, nós (identify_intent, scheduler, canceller, message_generator), graph, factory
tests/                 # unitários + e2e real
langgraph.json         # usado pelo `langgraph dev`
```

## Pré-requisitos

- [uv](https://docs.astral.sh/uv/) (gerencia o Python 3.12 e as dependências; não use pip).
- Chave do OpenRouter.
- Nesta máquina, se um certificado corporativo/antivírus quebrar o TLS, rode o uv com `UV_SYSTEM_CERTS=1`
  (bash: `UV_SYSTEM_CERTS=1 uv sync`; PowerShell: `$env:UV_SYSTEM_CERTS=1`).
- No Windows, defina `PYTHONUTF8=1` se os emojis dos logs aparecerem como `\U0001f50d` ou ocorrer `UnicodeEncodeError` (cp1252).

## Configuração

```bash
uv sync
cp .env.example .env   # e preencha OPENROUTER_API_KEY
```

## Rodar o servidor

```bash
uv run python -m medical_appointment.main
```

Exemplo (a pergunta precisa ter pelo menos 10 caracteres, senão a resposta é 422):

```bash
curl -X POST -H 'Content-Type: application/json' \
  --data '{"question": "Quero agendar uma consulta com o Dr. Alicio da Silva amanhã às 10h, me chamo Maria"}' \
  localhost:3000/chat
```

PowerShell:

```powershell
Invoke-RestMethod -Method Post -Uri http://localhost:3000/chat -ContentType 'application/json; charset=utf-8' `
  -Body '{"question": "Quero agendar uma consulta com o Dr. Alicio da Silva amanhã às 10h, me chamo Maria"}'
```

Se o LLM falhar (ex.: sem chave), a resposta é 200 com `intent: "unknown"` e a mensagem "Desculpe, errei!".

## Testes

```bash
uv run pytest                 # tudo (e2e é pulado sem OPENROUTER_API_KEY)
uv run pytest -m "not e2e"    # só unitários
uv run pytest -m e2e -v       # só e2e (chama o OpenRouter de verdade; lê o .env)
```

O teste e2e de agendar está com `skip`, como no original.

## LangGraph Studio / dev server

```bash
uv run langgraph dev
```

Usa o `langgraph.json`; o grafo é construído sob demanda por `graph()` em `graph/factory.py`.

## Diferenças em relação ao original

- FastAPI + Pydantic + `with_structured_output` no lugar de Fastify + Zod + `providerStrategy`.
- `generate_structured` retorna `success: False` em caso de erro (o original retornava `True`).
- As mensagens na resposta são serializadas como `{type, content}`.
- README reescrito (o do original descrevia outro projeto).
- Construção preguiçosa: importar o módulo do grafo não cria o cliente LLM nem exige chave.
