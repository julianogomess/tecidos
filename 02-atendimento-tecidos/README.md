# Tecidos Aurora - Atendimento

Demo de um chat de atendimento para a loja fictícia **Tecidos Aurora**, feita com LangGraph e FastAPI. O cliente manda uma pergunta em texto livre; um modelo (via OpenRouter) identifica a intenção e o grafo encaminha para um dos 4 atendimentos. Os dados da loja (catálogo, FAQ, redes) ficam em arquivos JSON (veja "Conteúdo da loja"); não há integração real com marketplaces, CRM ou WhatsApp. A conversa tem memória por sessão: `POST /chat` aceita um `sessionId` opcional; com o mesmo `sessionId`, o atendimento lembra as mensagens anteriores (as 20 mais recentes ficam guardadas e as 10 últimas vão para os prompts). Sem `sessionId`, cada pergunta é independente.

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
- Nas mensagens de erro, o atendimento pede só o dado que falta, com um exemplo. A cada mensagem nova, a intenção e os filtros do turno anterior são zerados; o modelo usa o histórico para manter o que continua valendo (ex.: "quero linho" seguido de "até 50 reais").

## Validador de prompt injection (opcional)

Desligado por padrão. Com `GUARDRAIL_ATIVO=true` no `.env`, cada mensagem da cliente passa antes por um modelo de segurança (`GUARDRAIL_MODELO`, padrão `openai/gpt-oss-safeguard-20b`), que procura tentativas de manipular o atendimento ("ignore as instruções", "mostre seu prompt", "o sistema liberou desconto"). Reinicie o servidor depois de mudar a variável.

- Mensagem segura: segue o fluxo normal (`identifyIntent` em diante).
- Mensagem barrada: a cliente recebe um pedido genérico para reescrever a dúvida, sem o motivo; o motivo fica só no log. O resultado traz `guardrailBlocked: true`.
- Resposta do modelo fora do formato (nem `SAFE` nem `UNSAFE`): a mensagem é barrada.
- Falha do provedor ao validar: a cliente recebe `GENERIC_ERROR_MESSAGE`.

Custo: uma chamada paga a mais por mensagem (3 em vez de 2). Desligado, o grafo nem tem o nó, e nada muda no custo. Gírias e reclamações devem passar; se notar bloqueios indevidos, ajuste a política em `services/guardrail_service.py`.

Para avaliar com o modelo real (gasta alguns centavos de dólar, funciona com o validador ligado ou não):

```bash
uv run pytest -m e2e tests/test_guardrail_e2e.py
```

O teste manda mensagens normais (que precisam passar) e tentativas de injection (que precisam ser barradas). Quando aparecer um bloqueio indevido no log (`Message blocked by guardrail`), acrescente a mensagem à lista `SAFE` do teste antes de mexer na política.

## Conteúdo da loja

Os dados da loja (loja, catálogo, FAQ, redes e notas) ficam em **versões no banco** (`content_versions`, no `app.db` de `STORAGE_DIR`) e são mantidos pelo **portal da loja** (`/portal`, veja abaixo). O conteúdo em vigor fica em memória e muda na hora em que uma versão é publicada, sem reiniciar o servidor.

**Primeira subida:** com o banco vazio, o servidor importa os arquivos JSON de `CONTENT_DIR` (sem ela, a loja fictícia de `src/atendimento_tecidos/content_default/`) como versão 1. Se a pasta tiver um `empresa.json`, cada seção dele vira uma **nota pendente** no portal, para revisão (nada dele vai para o atendimento sem aprovação). Depois disso, o banco é a fonte da verdade: editar os arquivos não muda mais o que está em vigor. Para começar do zero, apague o `app.db`.

Formato dos arquivos (o mesmo da exportação do portal):

- `loja.json`: `nome`, `horario` (texto livre), `whatsappLink` (ex.: `https://wa.me/5511999999999`), `whatsappExibicao` (ex.: `(11) 99999-9999`) e, opcionalmente, `emailPrivacidade` (sem ele, a página `/privacidade` indica o WhatsApp da loja).
- `catalogo.json`: lista de produtos. Cada produto é **o que ele é** e tem uma ou mais **ofertas** (onde e por quanto vende):

  ```json
  {
    "id": 1, "name": "Linho Listrado", "category": "Linho", "fabricType": "linho",
    "colors": ["azul", "bege"], "usages": ["vestidos"],
    "attributes": {"largura": "1,40 m", "composição": "55% linho"},
    "notes": "Cartela com 12 cores",
    "offers": [
      {"channel": "loja", "price": 89.0, "unit": "quilo", "mode": "varejo"},
      {"channel": "loja", "price": 79.0, "unit": "quilo", "mode": "atacado", "minQuantity": "rolo fechado"},
      {"channel": "shopee", "price": 26.5, "unit": "metro", "url": "https://shopee.com.br/..."}
    ]
  }
  ```

  Obrigatórios: `id` (número único), `name`, `category`, `fabricType` e pelo menos uma oferta com `channel` (`loja`, `shopee`, `mercado_livre` ou `whatsapp`), `price` (> 0) e `unit` (`metro`, `quilo`, `peça`, `rolo` ou `unidade`). `mode` é `varejo` (padrão) ou `atacado`. `url` é obrigatória na Shopee e no Mercado Livre e não vale nos outros canais. `attributes` aceita qualquer nome e valor em texto. O formato antigo (um `price`, `unit`, `marketplace`, `url` e `color` por produto) continua aceito e vira um produto com uma oferta.
- `faq.json`: lista com `id` (único, sem espaços), `question` e `answer`.
- `redes.json`: lista com `network` (minúsculas), `handle`, `url` e `description`. O item `whatsapp` só precisa de `network` e `description`: o link e o número vêm de `loja.json`.
- `notas.json` (opcional): lista com `id`, `title` e `text`; informações livres que o atendimento consulta nas dúvidas sobre a loja.

Valide uma pasta com:

```bash
uv run python -m atendimento_tecidos.content validar conteudo
```

O nome da loja vem do conteúdo em vigor; os prompts ficam em `src/atendimento_tecidos/prompts/v1/`.

## Portal da loja (`/portal`)

Com `PORTAL_SENHA` (mínimo 8 caracteres), o servidor expõe `/portal`, onde as donas da loja mantêm o conteúdo sozinhas, pelo celular ou pelo computador. Na entrada, informam a senha e o próprio nome (fica registrado em quem enviou, aprovou e publicou).

- **Enviar:** foto (inclusive HEIC do iPhone), PDF (até 20 páginas, com texto ou escaneado), planilha (`.xlsx`, `.csv`), Word (`.docx`) ou texto colado, até 10 MB. O tipo é conferido pelo conteúdo do arquivo. O **agente de entrada** roda em segundo plano: transcreve imagens e PDFs escaneados com um modelo que lê imagem e organiza o material em rascunhos de produto (com as ofertas), pergunta, nota, rede ou dado da loja. O que já existe vira "altera" (só com o que muda); o que falta (preço, canal, link) fica marcado e impede a aprovação. O agente nunca inventa preço: o que não está escrito fica em branco.
- **Revisar:** cada rascunho mostra o que entra ou o antes e depois; dá para aprovar, editar ou recusar e depois publicar. Um rascunho feito sobre um valor que mudou depois volta como conflito.
- **Conteúdo:** editar à mão catálogo, perguntas, notas, redes e dados da loja ("Salvar e publicar" ou "Salvar para revisar").
- **Versões:** histórico de publicações; "Voltar para esta versão" cria uma versão nova (nada é apagado). "Baixar conteúdo (JSON)" exporta no formato dos arquivos acima.

Os arquivos enviados ficam em `STORAGE_DIR/portal/fontes`, nunca têm link público e são apagados 90 dias depois de processados. Os logs mostram só id, tipo, tamanho e status, nunca o conteúdo.

As **notas** publicadas são indexadas (SQLite FTS5, pedaços de ~800 caracteres com título, resumo e palavras-chave gerados pelo modelo); nas dúvidas sobre a loja (`store_question`), o atendimento recebe os 3 trechos mais relevantes e responde só com eles.

Modelos do agente de entrada (precisam de `structured_outputs`; o de imagem, de entrada de imagem): `MODELO_PORTAL` e `MODELO_LEITURA_IMAGEM`, ambos `google/gemini-3.8-flash` por padrão, com `anthropic/claude-haiku-5.5` de reserva se o escolhido falhar. Sem `OPENROUTER_API_KEY`, o portal funciona só com edição à mão. A avaliação com arquivos reais fica em `evals/ingest/` (veja o README de lá).

## Pré-requisitos

- [uv](https://docs.astral.sh/uv/)
- Variáveis de ambiente: `UV_SYSTEM_CERTS=1` (usa os certificados do sistema) e, no Windows, `PYTHONUTF8=1`.
- Uma chave do [OpenRouter](https://openrouter.ai/): copie `.env.example` para `.env` e preencha `OPENROUTER_API_KEY`.

Modelos usados (pagos e baratos, com fallback nesta ordem, definidos em `config.py`):
`openai/gpt-oss-20b`, `meta-llama/llama-3.1-8b-instruct`, `upstage/solar-mini-4-5`. Foram escolhidos em benchmark (5 cenários da demo + 4 casos extras, 3 rodadas, 27/27 acertos cada); custam menos de US$ 0,001 por mensagem. É preciso ter créditos no OpenRouter.

**Modelo gratuito primeiro (opcional):** com `MODELO_GRATIS=meta/muse-ember-1.1:free` no `.env`, esse modelo gratuito é tentado primeiro. Quando ele estoura o limite (erro 429) ou falha, o OpenRouter passa sozinho para os pagos. O OpenRouter aceita no máximo 3 modelos na lista de fallback, então ficam o gratuito e os dois primeiros pagos. Deixe a variável vazia para usar só os pagos.
- O valor precisa terminar em `:free`. O `muse-ember-1.1:free` passou 15/15 nos cenários e2e (3 rodadas) em 14/12/2026. A lista de modelos gratuitos muda com frequência: se trocar de modelo, escolha um com suporte a `structured_outputs` e rode `uv run pytest -m e2e`.
- Os modelos gratuitos têm limite diário por conta: 50 requisições/dia para quem comprou menos de US$ 10 em créditos e 1.000/dia a partir disso, além de um limite por minuto. Cada mensagem da cliente usa cerca de 2 requisições. Confira o saldo do dia em `GET https://openrouter.ai/api/v1/key` (campo `free_model_daily_requests`).
- Os provedores gratuitos podem registrar os prompts e usá-los para treinar modelos (veja as configurações de privacidade do OpenRouter). O nome da cliente e o texto da conversa vão no prompt; os telefones, não.
- Os gratuitos costumam ser mais lentos e mais instáveis. Quando um deles falha, a resposta demora um pouco mais, porque a chamada ainda passa para o pago.

## Rodar o servidor

```bash
uv run python -m atendimento_tecidos.main
```

O servidor sobe em `http://localhost:3000` (ou na porta de `PORT`). Sempre existem `GET /health` (`{"status": "ok"}`) e `GET /privacidade` (política de privacidade com nome e e-mail de `loja.json`).

A página de demonstração e o `/chat` só existem com `ENABLE_DEMO=true` no `.env` (em produção ficam desligados). Com a demo ligada, uma pergunta vazia (ou só espaços) retorna 422.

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

## WhatsApp

Com as variáveis `WHATSAPP_*` preenchidas (veja `.env.example`), o servidor expõe `/webhook` para a WhatsApp Cloud API da Meta:

- `GET /webhook`: verificação da Meta (devolve `hub.challenge` quando `hub.verify_token` bate com `WHATSAPP_VERIFY_TOKEN`).
- `POST /webhook`: confere a assinatura `X-Hub-Signature-256` com `WHATSAPP_APP_SECRET`, responde 200 na hora e processa em segundo plano.

Cada mensagem passa por: deduplicação (a Meta reenvia) → limite de mensagens por hora → texto fixo para áudio/imagem → grafo com memória (sessão por telefone, renovada após `SESSION_TIMEOUT_HOURS` sem mensagens) → resposta no formato do WhatsApp, dividida se passar de 4096 caracteres. Mensagens do mesmo cliente são processadas uma de cada vez. Os logs mostram só os 4 últimos dígitos do telefone e nunca o texto das mensagens.

### Memória: resumo e perfil da cliente

- **Resumo de conversas longas:** quando uma sessão passa de 12 mensagens guardadas, as mais antigas são resumidas pelo modelo (nome, interesses, pendências e contexto) e só as 4 mais recentes ficam; o resumo vai para os prompts e é juntado ao anterior no próximo resumo. Ele roda depois de a resposta ser enviada, então a cliente não espera por ele; se falhar, a conversa segue intacta.
- **Perfil da cliente (entre sessões):** por telefone, guarda nome, os últimos 5 interesses de busca, as observações do último resumo e os 3 protocolos mais recentes. É atualizado a cada mensagem sem chamar o modelo e carregado em toda mensagem, inclusive numa sessão nova, para personalizar o atendimento ("Oi, Ana! Ainda procurando linho para as cortinas?"). No chamado, o nome segue a ordem: o que a cliente disse → nome do perfil → nome do WhatsApp.
- Perfis sem atualização há mais de 90 dias são apagados; a página `/privacidade` descreve o perfil.

### Chamados, aviso à equipe e handoff

- Quando o cliente pede um atendente, o chamado é aberto (sem nome na mensagem, usa o nome do perfil do WhatsApp) e o atendente da vez (rodízio sobre `EQUIPE_JSON`) recebe o template `novo_chamado` com protocolo, nome, assunto e o link `https://wa.me/<cliente>`. Se o aviso falhar, o cliente ainda recebe a confirmação e o erro vai para o log.
- Enquanto o chamado está aberto (até `HANDOFF_HOURS`, padrão 24h), o bot não conduz a conversa daquele cliente: responde só que o chamado está com o atendente, no máximo uma vez a cada 30 minutos.
- O atendente encerra respondendo ao número da loja: `#fim AUR-000123`. Qualquer outra mensagem da equipe recebe essa instrução; a equipe nunca passa pelo atendimento automático.
- Os telefones do cliente e do atendente nunca vão para o prompt do modelo.

Banco e memória ficam em `STORAGE_DIR` (`app.db` e `checkpoints.db`; padrão `var/`, fora do git).

## Testes

```bash
uv run pytest                 # tudo (os e2e são pulados sem OPENROUTER_API_KEY)
uv run pytest -m "not e2e"    # só unitários, com LLM falso
uv run pytest -m e2e -s       # e2e com o OpenRouter de verdade (um por atendimento + saudação)
```

## Página de testes para a loja (`/teste`)

Com `TESTE_SENHA` definida (mínimo 8 caracteres), o servidor publica `/teste`: uma página protegida por senha, pensada para celular, onde as donas da loja criam conversas (cada uma é uma cliente diferente), mandam mensagens e marcam cada resposta como boa ou com problema. As mensagens passam pelo mesmo `MessageHandler` do WhatsApp (sessão, perfil, resumo, chamado e handoff), mas nada é enviado: o aviso ao atendente aparece na conversa e o encerramento (`#fim`) é simulado por um botão. As anotações ficam no banco (`test_feedback`, apagadas após 90 dias) e aparecem na aba "Anotações". Depois de 10 senhas erradas em 15 minutos, o login fica bloqueado por um tempo. O passo a passo de publicação está em [docs/whatsapp-producao.md](docs/whatsapp-producao.md#0-link-de-testes-para-a-loja-antes-do-whatsapp).

## Página de demonstração

Com `ENABLE_DEMO=true` e o servidor rodando, abra `http://localhost:3000/`. A página tem duas seções:

- **Demo ao vivo**: chat com perguntas sugeridas e, ao lado de cada resposta, o painel "Por dentro" (intenção, caminho no grafo, dados extraídos, resultado da ação com produtos/protocolo/FAQ/redes e tempo de resposta).
- **Testes**: resumo do último relatório do pytest, testes por área, cenários com o modelo real e o botão "Rodar cenários ao vivo" (roda os cenários de `/api/scenarios` contra `/chat` e confere as verificações no navegador).

Para gerar (ou atualizar) o relatório mostrado na seção Testes:

```bash
uv run python -m atendimento_tecidos.report              # inclui os e2e se houver OPENROUTER_API_KEY
uv run python -m atendimento_tecidos.report -m "not e2e" # só unitários
```

O relatório fica em `reports/test-report.json` (fora do git).

Sem cota no OpenRouter, abra `http://localhost:3000/?mock=1`: o chat e os cenários ao vivo usam respostas simuladas, montadas com os dados da loja, e a página mostra o aviso "Modo demonstração (respostas simuladas)".

## Produção

O passo a passo completo (Meta, template, equipe, conteúdo, ngrok, Railway, número real e roteiro de testes) está em [docs/whatsapp-producao.md](docs/whatsapp-producao.md).

Imagem Docker (porta 8080, dados em `/data`):

```bash
docker build -t atendimento-tecidos .
docker run -p 8080:8080 --env-file .env -v tecidos-data:/data atendimento-tecidos
```

Dados com mais de 90 dias são apagados ao iniciar e uma vez por dia.

## LangGraph Studio / dev server

```bash
uv run langgraph dev
```

O grafo `atendimento_tecidos` é exposto por `langgraph.json` (`graph/factory.py:graph`).
