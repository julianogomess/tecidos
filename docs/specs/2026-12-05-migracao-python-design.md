# Migração do medical-appointment-z para Python — design (curto)

**Status:** aprovado em 2026-12-05.

## Intenção
Portar `modulo02-integracao-apis-llms/03-medical-appointment-z` (TypeScript) para Python mantendo o comportamento, como base para um futuro chat de atendimento de uma empresa de tecidos (etapa 2, fora deste design).

## Objetivos
- Mesmo contrato HTTP: `POST /chat` com `{"question": str (min 10)}` retornando o estado final do grafo.
- Mesmo grafo: `identifyIntent` → (`schedule` | `cancel` | `message`) → `message` → END.
- Mesmos prompts, profissionais e agendamentos em memória.

## Fora de escopo
- Memória de conversa entre requisições (o original é sem estado) — tratar na etapa 2.
- Qualquer adaptação para o domínio de tecidos.

## Abordagens
- **Escolhida:** FastAPI + LangGraph Python + langchain-openai (OpenRouter) + Pydantic, com `with_structured_output`. Equivalente direto da stack original.
- Descartadas: SDK OpenAI cru sem LangGraph (perde o propósito didático do grafo); Flask (sem validação de schema nativa como o Fastify).

## Decisões
- Python 3.12 gerenciado por `uv` (máquina tem só 3.9; LangGraph exige >= 3.10).
- Pasta do projeto: `01-medical-appointment-py/`.
- Testes e2e com pytest + `TestClient`, chamando o OpenRouter real (precisa `OPENROUTER_API_KEY`).
- Correções intencionais: `generate_structured` retorna `success: False` em erro (o original retornava `True`); README reescrito (o original descrevia outro projeto).
- `langgraph.json` para Python mantido (`langgraph dev`).
