# Atendimento Tecidos no WhatsApp (produção) — design

**Status:** proposto em 2026-12-14, aguardando aprovação.

## Intenção
Levar o atendimento de `02-atendimento-tecidos/` para produção: o cliente conversa com o número comercial da loja no WhatsApp, o grafo responde e, quando o cliente pede um atendente, o funcionário escolhido recebe um aviso no WhatsApp dele.

## Objetivos
- Receber e responder mensagens pela **WhatsApp Cloud API oficial da Meta**, chamada direto via HTTP (sem BSP e sem API não oficial).
- **Memória por cliente**: a conversa continua entre mensagens ("e em azul?" funciona).
- **Aviso ao funcionário** por template aprovado `novo_chamado` quando um chamado é aberto.
- **Handoff**: com um chamado aberto, o bot para de conduzir a conversa daquele cliente até o funcionário encerrar ou o prazo expirar.
- **Conteúdo fora do código**: catálogo, FAQ, redes e dados da loja em arquivos JSON que o dono gera; equipe (nomes e telefones) em variável de ambiente.
- Persistência de protocolos, memória, deduplicação e handoff em **SQLite** num volume persistente.
- Deploy em container (Railway) com HTTPS.

## Fora de escopo (por enquanto)
- Áudio, imagem e documentos (o bot responde com um texto fixo pedindo texto).
- Painel/inbox para os atendentes; o atendente fala com o cliente pelo WhatsApp dele, via link `wa.me`.
- Integração com APIs do Mercado Livre/Shopee (catálogo continua manual, em JSON).
- Envio de campanhas/marketing.
- Postgres e múltiplas instâncias (uma instância só; trocar para Postgres depois se crescer).

## Decisões
- **Fluxo do webhook:** `GET /webhook` faz a verificação da Meta (`hub.mode=subscribe`, `hub.verify_token`, devolve `hub.challenge`); `POST /webhook` valida `X-Hub-Signature-256` (HMAC-SHA256 do corpo bruto com o App Secret; inválida → 403), responde 200 imediatamente e processa em segundo plano. Eventos de status (entregue/lido) são ignorados.
- **Destinatário:** responder sempre ao `wa_id` exatamente como veio no webhook (nunca "corrigir" o número; o 9º dígito brasileiro pode faltar no `wa_id`).
- **Deduplicação:** o id da mensagem (`wamid`) é gravado; mensagem repetida é ignorada.
- **Ordem:** mensagens do mesmo telefone são processadas uma de cada vez (lock por telefone, em memória — uma instância só).
- **Sessão:** `thread_id` do LangGraph = `"{wa_id}:{id aleatório}"`, nunca reaproveitado; uma nova sessão começa após `SESSION_TIMEOUT_HOURS` (padrão 12) sem mensagens. A limpeza de 90 dias apaga também o histórico (checkpointer) das sessões expiradas. O estado guarda as últimas 20 mensagens; os prompts usam as últimas 10.
- **Campos por turno:** a cada mensagem, intenção, filtros e resultado da ação do turno anterior são zerados; o histórico serve para o modelo reextrair o que continua valendo.
- **Nome do cliente:** se o cliente não disser o nome, o chamado usa o nome do perfil do WhatsApp (`contacts[0].profile.name`); o assunto continua obrigatório.
- **Equipe:** `EQUIPE_JSON` = `[{"nome": "...", "telefone": "55DDNNNNNNNNN"}]`. Distribuição em rodízio, com o ponteiro salvo no banco.
- **Aviso ao funcionário:** template `novo_chamado`, categoria Utilidade, idioma `pt_BR`, 4 variáveis: protocolo, nome do cliente, assunto, link `https://wa.me/{wa_id}`. Texto do template:
  > Novo chamado {{1}} na Tecidos Aurora.
  > Cliente: {{2}}
  > Assunto: {{3}}
  > Fale com o cliente pelo link: {{4}}
  > Para encerrar, responda: #fim seguido do protocolo.
  
  As variáveis não podem ter quebra de linha, tab nem mais de 4 espaços seguidos: o assunto é normalizado e cortado em 200 caracteres. Se o envio falhar, o chamado continua aberto, a falha fica no log e o chamado é marcado `notificado = false`.
- **Handoff:** com chamado ativo (até `HANDOFF_HOURS`, padrão 24), qualquer mensagem do cliente recebe só uma resposta fixa: "Seu chamado {protocolo} está com {atendente}, que vai falar com você pelo WhatsApp. Se quiser, chame direto: {link}". Essa resposta é enviada no máximo uma vez a cada 30 minutos.
- **Comandos da equipe:** mensagem vinda de um telefone da equipe (comparação tolerante ao 9º dígito) com `#fim AUR-000123` encerra o handoff daquele chamado e responde "Chamado AUR-000123 encerrado". Outras mensagens da equipe recebem a lista de comandos; a equipe nunca entra no grafo.
- **Limite de uso:** no máximo 30 mensagens por telefone por hora; acima disso, um aviso fixo (uma vez por hora) e nada de chamada ao LLM.
- **Não-texto:** áudio, imagem, figurinha etc. recebem "Por enquanto consigo ler só mensagens de texto. Pode me escrever sua dúvida?".
- **Formatação WhatsApp:** prompt pede `*negrito*`, listas com hífen e links em texto puro; um sanitizador converte `**x**` → `*x*` e `[t](url)` → `t: url`; mensagens acima de 4096 caracteres são divididas.
- **Privacidade (LGPD):** logs mostram só os 4 últimos dígitos do telefone e nunca o texto das mensagens; `GET /privacidade` serve a política de privacidade (exigida pela Meta); dados de conversa expiram em 90 dias.
- **Demo:** `/`, `/api/scenarios` e `/api/test-report` só existem com `ENABLE_DEMO=true` (padrão `false`); `/chat` aceita `sessionId` opcional e continua disponível só no modo demo.
- **Saúde:** `GET /health` → `{"status": "ok"}`.
- **Config (env):** `WHATSAPP_TOKEN`, `WHATSAPP_PHONE_NUMBER_ID`, `WHATSAPP_APP_SECRET`, `WHATSAPP_VERIFY_TOKEN`, `WHATSAPP_API_VERSION` (padrão `v23.0`, conferir a atual no painel), `WHATSAPP_TEMPLATE_LANG` (`pt_BR`), `EQUIPE_JSON`, `CONTENT_DIR`, `STORAGE_DIR`, `ENABLE_DEMO`, `SESSION_TIMEOUT_HOURS`, `HANDOFF_HOURS`, `OPENROUTER_API_KEY`.

## Abordagens
- **Escolhida:** Cloud API direto, SQLite em volume, uma instância no Railway. Custo baixo, nenhum intermediário, tudo testável localmente com ngrok.
- Descartadas: BSP (Twilio/Blip) — mais caro e não simplifica o código; APIs não oficiais (QR code) — risco de banimento do número; Postgres agora — mais uma peça sem necessidade para o volume de uma loja.

## Adendo (2026-12-14): resumo de conversas e memória da cliente

Inspirado no projeto `04-song-highlights-z` (nó de sumarização + preferências por usuário), adaptado a este atendimento.

- **Resumo de conversas longas:** quando a sessão passa de `SUMMARY_TRIGGER = 12` mensagens guardadas, as mais antigas são resumidas pelo modelo num `conversationSummary` estruturado (`customerName`, `interests` — tecido, cor, uso, orçamento —, `openIssues`, `keyContext` de 2–4 frases), juntando o resumo anterior; ficam só as `SUMMARY_KEEP = 4` mensagens mais recentes. O resumo roda **depois** de a resposta ser enviada (fora do tempo de espera da cliente), via `aget_state`/`aupdate_state` do grafo. Falha no resumo só gera log; nada muda na conversa.
- **Memória entre sessões (perfil da cliente):** tabela `customer_profiles` por telefone com `name`, `interests` (até 5 frases curtas, mais recentes primeiro, sem repetir), `notes` (o `keyContext` do último resumo) e `updated_at`. Atualizada sem chamar o modelo a cada turno (nome e filtros de produto extraídos pelo `identifyIntent`) e com o resumo, quando houver. Os 3 últimos protocolos vêm da tabela de chamados.
- **Uso:** a cada mensagem, o handler carrega o perfil e o passa ao grafo como `customerProfile`; os dois prompts recebem `customerProfile` e `conversationSummary` para personalizar e manter o contexto. Telefones nunca vão para o modelo.
- **Nome no chamado:** ordem `customerName` da mensagem → nome do perfil salvo → nome do perfil do WhatsApp.
- **Privacidade:** perfis entram na limpeza de 90 dias (por `updated_at`) e a página `/privacidade` passa a citá-los.
- Descartado do projeto de referência: resumir a cada 2 mensagens, Postgres, modelo gratuito, credenciais no código.
