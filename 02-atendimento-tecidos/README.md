# Tecidos Aurora - Atendimento

Demo de um chat de atendimento para a loja fictícia **Tecidos Aurora**, feita com LangGraph e FastAPI. O cliente manda uma pergunta em texto livre; um modelo (via OpenRouter) identifica a intenção e o grafo encaminha para um dos 4 atendimentos. Todos os dados (catálogo, FAQ, redes, atendentes) ficam fixos no código; não há integração real com marketplaces, CRM ou WhatsApp. Cada `POST /chat` é independente (sem memória entre mensagens).

## Fluxo

```
POST /chat
   |
identifyIntent  (LLM extrai intenção e dados)
   |
   +-- human_support ----------+
   +-- faq ---------------------+
   +-- social_media -------------+--> message (LLM escreve a resposta) --> fim
   +-- product_recommendation ---+
   +-- unknown / erro -----------+   (resposta com o menu de atendimentos)
```

## Os 4 atendimentos

| Intenção | Exemplo de pergunta |
|---|---|
| `human_support`: abre chamado (exige nome e assunto) e devolve protocolo `AUR-...`, atendente, horário e WhatsApp | "Meu nome é Ana Paula e quero falar com um atendente sobre um pedido que chegou com defeito" |
| `faq`: responde dúvidas gerais | "Vocês cobram frete? Qual o valor mínimo para frete grátis?" |
| `social_media`: links das redes da loja | "Qual é o Instagram de vocês?" |
| `product_recommendation`: até 3 produtos do catálogo (Mercado Livre e Shopee), mais baratos primeiro | "Quero um tecido de linho para fazer cortinas, até 60 reais o metro" |

Mensagens sem intenção clara (ex.: "oi") recebem o menu com os 4 atendimentos.

Perguntas com "metro" são desambiguadas no prompt: "Vocês vendem por metro? Qual a quantidade mínima?" vai para `faq` (`venda_por_metro`); "Quanto custa o metro do linho?" vai para `product_recommendation`. A busca por tipo de tecido também compara com o nome do produto (ex.: "algodão" encontra "Malha Algodão Mescla").

## Erros e textos de contingência

- Falha do provedor de IA ao identificar a intenção: o erro bruto vai só para o log; a resposta traz `error: "Serviço de IA indisponível no momento"` e o cenário `system_error` (pedido de desculpas, tentar de novo em instantes e o menu).
- Falha ao gerar a mensagem: `"Desculpe, errei!"`.
- Exceção no grafo ou na geração da mensagem (HTTP 500 / mensagem de contingência): `"Desculpe, ocorreu um erro ao processar sua mensagem. Tente novamente em instantes."` (constante `GENERIC_ERROR_MESSAGE` em `texts.py`).
- Como cada `POST /chat` é independente, as mensagens de erro pedem ao cliente que envie tudo numa única mensagem completa, com um exemplo.

## Onde ficam os dados

Para mudar o conteúdo, edite as constantes em `src/atendimento_tecidos/services/`:

- `catalog_service.py`: `PRODUCTS` (produtos, preços, marketplace, links)
- `faq_service.py`: `FAQ` (perguntas e respostas)
- `social_media_service.py`: `SOCIAL_MEDIA` (redes e links)
- `support_service.py`: `ATTENDANTS`, `BUSINESS_HOURS`, `SUPPORT_WHATSAPP`

O nome da loja está em `src/atendimento_tecidos/company.py`. Os prompts ficam em `src/atendimento_tecidos/prompts/v1/`.

## Pré-requisitos

- [uv](https://docs.astral.sh/uv/)
- Variáveis de ambiente: `UV_SYSTEM_CERTS=1` (usa os certificados do sistema) e, no Windows, `PYTHONUTF8=1`.
- Uma chave do [OpenRouter](https://openrouter.ai/): copie `.env.example` para `.env` e preencha `OPENROUTER_API_KEY`.

Modelos usados (pagos e baratos, com fallback nesta ordem, definidos em `config.py`):
`openai/gpt-oss-20b`, `meta-llama/llama-3.1-8b-instruct`, `upstage/solar-mini-4-5`. Foram escolhidos em benchmark (5 cenários da demo + 4 casos extras, 3 rodadas, 27/27 acertos cada); custam menos de US$ 0,001 por mensagem. É preciso ter créditos no OpenRouter.

## Rodar o servidor

```bash
uv run python -m atendimento_tecidos.main
```

O servidor sobe em `http://localhost:3000`. Uma pergunta vazia (ou só espaços) retorna 422.

curl:

```bash
curl -X POST -H 'Content-type: application/json' \
  --data '{"question": "Qual o prazo de entrega dos tecidos?"}' \
  localhost:3000/chat
```

PowerShell (enviando o corpo em UTF-8, para preservar acentos):

```powershell
$body = '{"question": "Quero um tecido de linho para fazer cortinas, até 60 reais o metro"}'
Invoke-RestMethod -Uri http://localhost:3000/chat -Method Post `
  -ContentType 'application/json; charset=utf-8' `
  -Body ([System.Text.Encoding]::UTF8.GetBytes($body))
```

A resposta traz `intent`, `actionSuccess`, `actionData` e a lista `messages`; a última mensagem (`type: "ai"`) é o texto para o cliente.

## Testes

```bash
uv run pytest                 # tudo (os e2e são pulados sem OPENROUTER_API_KEY)
uv run pytest -m "not e2e"    # só unitários, com LLM falso
uv run pytest -m e2e -s       # e2e com o OpenRouter de verdade (um por atendimento + saudação)
```

## Página de demonstração

Com o servidor rodando, abra `http://localhost:3000/`. A página tem duas seções:

- **Demo ao vivo**: chat com perguntas sugeridas e, ao lado de cada resposta, o painel "Por dentro" (intenção, caminho no grafo, dados extraídos, resultado da ação com produtos/protocolo/FAQ/redes e tempo de resposta).
- **Testes**: resumo do último relatório do pytest, testes por área, cenários com o modelo real e o botão "Rodar cenários ao vivo" (roda os cenários de `/api/scenarios` contra `/chat` e confere as verificações no navegador).

Para gerar (ou atualizar) o relatório mostrado na seção Testes:

```bash
uv run python -m atendimento_tecidos.report              # inclui os e2e se houver OPENROUTER_API_KEY
uv run python -m atendimento_tecidos.report -m "not e2e" # só unitários
```

O relatório fica em `reports/test-report.json` (fora do git).

Sem cota no OpenRouter, abra `http://localhost:3000/?mock=1`: o chat e os cenários ao vivo usam respostas simuladas, montadas com os dados da loja, e a página mostra o aviso "Modo demonstração (respostas simuladas)".

## LangGraph Studio / dev server

```bash
uv run langgraph dev
```

O grafo `atendimento_tecidos` é exposto por `langgraph.json` (`graph/factory.py:graph`).
