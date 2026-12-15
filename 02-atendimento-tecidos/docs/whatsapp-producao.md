# Colocar o atendimento no WhatsApp: guia passo a passo

Este guia leva o atendimento da Tecidos Aurora do computador até o número comercial no WhatsApp. Ele cobre as etapas que só o dono da loja pode fazer (contas, painéis, conteúdo) e o roteiro de testes.

> Os nomes de menus da Meta e do Railway mudam com frequência. Se um item não estiver exatamente onde o guia diz, procure pelo nome parecido.
>
> **Nunca cole tokens, senhas ou chaves em chats, e-mails ou no código.** Eles vão só no arquivo `.env` do seu computador (que não vai para o Git) e nas variáveis do Railway.

## Visão geral

| Etapa | O que você faz | Resultado |
|---|---|---|
| 0 | Link de testes para as donas da loja | Atendimento aprovado antes do WhatsApp |
| 1 | Conta empresarial e app na Meta | Número de teste funcionando |
| 2 | Token permanente e segredos | `.env` preenchido |
| 3 | Template `novo_chamado` | Aviso aos funcionários aprovado |
| 4 | Equipe | `EQUIPE_JSON` preenchido |
| 5 | Conteúdo real da loja | Pasta `conteudo/` validada |
| 6 | Teste no seu computador (ngrok) | Bot respondendo no seu celular |
| 7 | Publicação no Railway | Bot no ar 24h |
| 8 | Número real e publicação do app | Clientes atendidos |

---

## 0. Link de testes para a loja (antes do WhatsApp)

Antes de mexer na conta do WhatsApp, publique uma página protegida por senha onde as donas da loja conversam com o atendente virtual como se fossem clientes. A página usa exatamente o mesmo fluxo do WhatsApp: memória da conversa, perfil da cliente, resumo, abertura de chamado e pausa do robô durante o atendimento humano. **Nada é enviado pelo WhatsApp**: o aviso que iria para o atendente aparece na própria conversa.

O que dá para fazer na página (`https://<seu-app>.up.railway.app/teste`):
- criar várias conversas, cada uma é uma cliente diferente (com nome opcional);
- mandar mensagens e ver as respostas formatadas como no WhatsApp;
- marcar cada resposta como **👍 Boa resposta** ou **👎 Tem problema**, com uma anotação;
- ver todas as anotações na aba **Anotações** (salvas no servidor, visíveis para todos com a senha);
- quando um chamado é aberto, simular o atendente encerrando (`#fim`) e ver o robô voltar.

As conversas ficam salvas no aparelho de quem testa; as anotações ficam no servidor e são apagadas após 90 dias.

### Publicar o link

1. Siga os passos 1 a 4 da etapa **7. Publicação no Railway** (conta, projeto, pasta `02-atendimento-tecidos`, domínio, volume em `/data`).
2. Em **Variables**, cadastre só estas:

   | Variável | Valor |
   |---|---|
   | `OPENROUTER_API_KEY` | chave do OpenRouter |
   | `TESTE_SENHA` | uma senha de pelo menos 8 caracteres para as donas da loja |
   | `CONTENT_DIR` | `/app/conteudo`, se o conteúdo real já estiver pronto (etapa 5); sem ela, o bot usa o catálogo de exemplo |
   | `EQUIPE_JSON` | opcional: a lista da equipe (etapa 4), para os chamados mostrarem os nomes reais |

   Não cadastre as variáveis `WHATSAPP_*` ainda.
3. Faça o deploy e abra `https://<seu-app>.up.railway.app/teste`. Entre com a senha e mande uma mensagem.
4. Mande para as donas da loja o link e, **por outro canal**, a senha (por exemplo, o link por mensagem e a senha falada ou em outra conversa).

### Sugestão de roteiro para as donas da loja

- Perguntar por tecidos do jeito que as clientes perguntam (tipo, cor, preço, uso: "quero um linho pra cortina até 50 reais").
- Fazer perguntas de frete, prazo, pagamento, troca e cuidados.
- Pedir para falar com uma atendente e conferir a mensagem de protocolo.
- Conversar em várias mensagens seguidas ("quero linho" → "até 50" → "tem azul?") para ver se o atendente lembra do que foi dito.
- Anotar tudo o que estiver errado, faltando ou com tom estranho.

### Depois dos testes

- Leia a aba **Anotações**: respostas com problema geralmente se resolvem ajustando o conteúdo (`conteudo/*.json`, etapa 5) ou os textos do atendimento. Corrija e faça um novo deploy; as donas podem testar de novo no mesmo link.
- Aprovado o atendimento, siga as etapas 1 a 8 no **mesmo serviço do Railway**: é só acrescentar as variáveis `WHATSAPP_*`.
- Quando o WhatsApp estiver no ar, apague a variável `TESTE_SENHA` para desligar a página de testes (ou troque a senha, se quiser continuar usando).
- A página gasta créditos do OpenRouter como o atendimento de verdade; deixe o alerta de saldo ligado.

## 1. Conta empresarial e app na Meta

1. Entre em **business.facebook.com** e crie (ou use) o **portfólio empresarial** da loja, com o CNPJ.
2. Entre em **developers.facebook.com** → **Meus apps** → **Criar app** → tipo **Empresa** → vincule ao portfólio da loja.
3. No painel do app, adicione o produto **WhatsApp**. A Meta cria um **número de teste** e uma **conta do WhatsApp Business (WABA)**.
4. Em **WhatsApp → Configuração da API** (ou "API Setup"):
   - Em **Para**, adicione o **seu celular** como destinatário de teste e confirme com o código recebido. No número de teste, só esses números (até 5) recebem mensagens.
   - Anote o **ID do número de telefone** (Phone number ID).
   - Veja a versão da API no exemplo de `curl` da página (ex.: `v23.0`).
5. No `.env` do projeto (copie de `.env.example` se ainda não existir):
   ```
   WHATSAPP_PHONE_NUMBER_ID=<ID do número de telefone>
   WHATSAPP_API_VERSION=<versão, ex.: v23.0>
   ```

## 2. Token permanente e segredos

O token temporário da página de API expira em 24h. Para produção, use um **usuário do sistema**:

1. **Portfólio empresarial → Configurações → Usuários → Usuários do sistema → Adicionar**: crie um usuário com função **Admin**.
2. No usuário criado → **Atribuir ativos**: marque o **app** e a **conta do WhatsApp** com controle total.
3. **Gerar novo token** → escolha o app → permissões `whatsapp_business_messaging` e `whatsapp_business_management` → validade **Nunca**.
4. Copie o token direto para o `.env` em `WHATSAPP_TOKEN=`.
5. No app → **Configurações do app → Básico** → **Chave secreta do app** → **Mostrar** → copie para `WHATSAPP_APP_SECRET=`.
6. Invente uma frase longa e aleatória (ex.: gere uma senha de 30+ caracteres no seu gerenciador de senhas) e coloque em `WHATSAPP_VERIFY_TOKEN=`. Ela será usada no passo 6.

## 3. Template de aviso aos funcionários

Os funcionários recebem o aviso de chamado por um **modelo de mensagem** aprovado pela Meta (fora da janela de 24h, só modelos podem ser enviados).

1. **WhatsApp Manager** (business.facebook.com → **Contas do WhatsApp**) → **Modelos de mensagem** → **Criar modelo**.
2. Categoria **Utilidade**, nome **`novo_chamado`** (exatamente assim), idioma **Português (BR)**.
3. Corpo, exatamente:
   ```
   Novo chamado {{1}} na Tecidos Aurora.
   Cliente: {{2}}
   Assunto: {{3}}
   Fale com o cliente pelo link: {{4}}
   Para encerrar, responda: #fim seguido do protocolo.
   ```
   Troque "Tecidos Aurora" pelo nome real da loja, se for outro.
4. Exemplos das variáveis: `AUR-000001`, `Ana Paula`, `Pedido chegou com defeito`, `https://wa.me/5511988887777`.
5. Envie para análise e aguarde (minutos a algumas horas). Se for recusado, anote o motivo exibido.

## 4. Equipe

1. Liste quem vai receber chamados: nome e celular no formato **55 + DDD + número, só dígitos** (ex.: `5511988887777`).
2. Avise cada pessoa e peça o **ok para receber mensagens do número da loja** (exigência da Meta).
3. Enquanto estiver no número de teste, cadastre esses celulares também como destinatários de teste (passo 1.4).
4. No `.env`, numa linha só:
   ```
   EQUIPE_JSON=[{"nome": "Mariana", "telefone": "5511988887777"}, {"nome": "Carlos", "telefone": "5511977776666"}]
   ```
   Os chamados são distribuídos em rodízio, na ordem da lista. Um telefone fora do formato impede o servidor de subir e mostra qual está errado.

## 5. Conteúdo real da loja

1. Copie a pasta `src/atendimento_tecidos/content_default/` para `conteudo/` (na raiz de `02-atendimento-tecidos/`).
2. Edite os 4 arquivos (o formato de cada campo está no README, seção "Conteúdo da loja"):
   - `loja.json`: nome, horário, link e número do WhatsApp da loja e, se quiser, o e-mail para assuntos de privacidade (aparece na página `/privacidade`; sem ele, a página indica o WhatsApp).
   - `catalogo.json`: produtos com links reais do Mercado Livre e da Shopee.
   - `faq.json` e `redes.json`.
3. Valide:
   ```powershell
   uv run python -m atendimento_tecidos.content validar conteudo
   ```
4. No `.env`: `CONTENT_DIR=conteudo`.
5. A pasta `conteudo/` vai para o Git (é informação pública da loja) e é usada no deploy. Os telefones da equipe **não** ficam nela, só em `EQUIPE_JSON`.

## 6. Teste no seu computador com ngrok

A Meta precisa de um endereço HTTPS público para entregar as mensagens. O ngrok cria um túnel para o seu computador.

1. Crie uma conta gratuita em ngrok.com e instale:
   ```powershell
   winget install ngrok.ngrok
   ```
2. Configure o seu authtoken do ngrok (copie o comando do painel do ngrok e rode no terminal).
3. Suba o servidor (em um terminal, dentro de `02-atendimento-tecidos`):
   ```powershell
   uv run python -m atendimento_tecidos.main
   ```
4. Em outro terminal:
   ```powershell
   ngrok http 3000
   ```
   Copie o endereço `https://....ngrok-free.app` que aparecer.
5. No app da Meta → **WhatsApp → Configuração** → **Webhook** → **Editar**:
   - URL de callback: `https://....ngrok-free.app/webhook`
   - Token de verificação: o mesmo `WHATSAPP_VERIFY_TOKEN` do `.env`
   - **Verificar e salvar**. Se der erro, veja "Problemas comuns".
6. Ainda em **Webhook**, em **Campos do webhook**, assine **messages**.
7. Do seu celular (cadastrado no passo 1.4), mande "oi" para o número de teste e siga o **roteiro de testes** abaixo.

O endereço do ngrok muda a cada vez que você o inicia no plano gratuito; nesse caso, atualize a URL no painel da Meta.

## 7. Publicação no Railway

> **Atalho (infraestrutura como código):** o repositório tem `.railway/railway.ts`, que cria o serviço, a pasta do projeto, o Dockerfile, o healthcheck, o volume em `/data` e as variáveis que não são segredo. Com a CLI do Railway, rode `railway config plan` e `railway config apply` (veja `.railway/README.md`). Depois disso, só faltam no painel o domínio (porta 8080) e os segredos em **Variables**. Os passos abaixo são o caminho manual, pelo painel.

1. Crie uma conta em railway.com (plano **Hobby**) e conecte o GitHub.
2. **New Project → Deploy from GitHub repo** → escolha este repositório.
3. No serviço criado → **Settings**:
   - **Root Directory**: `02-atendimento-tecidos` (o Railway usa o `Dockerfile` dessa pasta).
   - **Networking → Generate Domain**: anote o endereço `https://<seu-app>.up.railway.app`.
   - **Healthcheck Path**: `/health`.
4. **Volume**: no serviço → **Add Volume** (ou clique com o botão direito no serviço) → montado em **`/data`**. É ali que ficam protocolos, sessões e a memória das conversas; sem volume, tudo se perde a cada deploy.
5. **Variables**: cadastre (os valores vêm do seu `.env`):

   | Variável | Valor |
   |---|---|
   | `OPENROUTER_API_KEY` | chave do OpenRouter |
   | `WHATSAPP_TOKEN` | token permanente (passo 2) |
   | `WHATSAPP_PHONE_NUMBER_ID` | ID do número |
   | `WHATSAPP_APP_SECRET` | chave secreta do app |
   | `WHATSAPP_VERIFY_TOKEN` | sua frase de verificação |
   | `WHATSAPP_API_VERSION` | ex.: `v23.0` |
   | `EQUIPE_JSON` | lista da equipe (passo 4) |
   | `CONTENT_DIR` | `/app/conteudo` |
   | `STORAGE_DIR` | `/data` (já é o padrão da imagem) |

   Opcionais: `SESSION_TIMEOUT_HOURS` (12), `HANDOFF_HOURS` (24), `RATE_LIMIT_PER_HOUR` (30) e `MODELO_GRATIS` (ex.: `meta/muse-ember-1.1:free`, que usa um modelo gratuito antes dos pagos; veja os cuidados no README). **Não** defina `ENABLE_DEMO` em produção: a página de demonstração e o `/chat` ficam desligados.
6. Faça o deploy e abra `https://<seu-app>.up.railway.app/health`: deve mostrar `{"status":"ok"}`.
7. No painel da Meta, troque a URL do webhook para `https://<seu-app>.up.railway.app/webhook` e verifique de novo.
8. No OpenRouter, confira se há créditos e ative um alerta de saldo.

## 8. Número real e publicação do app

1. **Escolha o número:**
   - **Número novo só para o atendimento** (mais simples e sem risco), ou
   - **o número comercial atual**, migrando-o para a API. No cadastro, a Meta pode oferecer a opção de **coexistência**, que mantém o app WhatsApp Business no celular junto com a API. Leia as limitações exibidas antes de confirmar.
2. **Verificação da empresa**: portfólio → **Central de segurança** → **Iniciar verificação** (documentos do CNPJ).
3. **WhatsApp Manager → Números de telefone → Adicionar**: cadastre o número, aprove o **nome de exibição** e copie o novo **ID do número de telefone** para `WHATSAPP_PHONE_NUMBER_ID` no Railway.
4. **Forma de pagamento** na conta do WhatsApp (os avisos por template são cobrados por envio).
5. App → **Configurações do app → Básico**: em **URL da Política de Privacidade**, coloque `https://<seu-app>.up.railway.app/privacidade`. Revise o texto dessa página antes.
6. Coloque o app em modo **Publicado** (Live).
7. Faça um **piloto** com 2–3 clientes de confiança antes de divulgar o número.

---

## Roteiro de testes

Faça do seu celular (cliente) e do celular de um funcionário cadastrado em `EQUIPE_JSON`.

| # | Quem | Envie | Esperado |
|---|---|---|---|
| 1 | Cliente | `oi` | Menu com os 4 atendimentos |
| 2 | Cliente | `quero um linho` e depois `até 50 reais` | Linhos; na segunda, só os de até R$ 50, sem repetir "linho" |
| 3 | Cliente | `qual o prazo de entrega?` | Resposta da FAQ |
| 4 | Cliente | `qual o instagram de vocês?` | Perfil e link |
| 5 | Cliente | `quero falar com um atendente, meu pedido veio com defeito` (sem dizer o nome) | Protocolo `AUR-...` com o nome do seu perfil e o nome do atendente |
| 6 | Funcionário | (nada) | Recebe o template `novo_chamado` com protocolo, nome, assunto e link do cliente |
| 7 | Cliente | `alguém vai me responder?` | Aviso de que o chamado está com o atendente (e nada mais por 30 min) |
| 8 | Funcionário | `#fim AUR-...` (o protocolo do passo 5) | "Chamado ... encerrado" |
| 9 | Cliente | `obrigado!` | O atendimento automático volta a responder |
| 10 | Cliente | um áudio ou foto | Pedido para escrever em texto |
| 11 | — | Reinicie o servidor (ou faça um redeploy) e repita o passo 5 | O protocolo seguinte continua a numeração (ex.: `AUR-000002`) |

## Problemas comuns

- **"Verificar e salvar" falha no webhook**: o servidor não está acessível (ngrok/Railway parado ou URL errada, sem `/webhook` no final) ou o token de verificação não é igual ao `WHATSAPP_VERIFY_TOKEN`.
- **A Meta entrega, mas o bot não responde**: veja os logs (terminal ou Railway → **Deployments → Logs**).
  - `Webhook with invalid signature refused`: `WHATSAPP_APP_SECRET` errado.
  - `WhatsApp API 401` / `code 190`: token inválido ou expirado; gere de novo (passo 2).
  - No número de teste, o destinatário precisa estar na lista de destinatários de teste.
- **O funcionário não recebe o aviso**: nos logs aparece `Could not notify attendant about AUR-...` com o motivo. Causas comuns: template ainda não aprovado, nome diferente de `novo_chamado`, idioma diferente de `pt_BR`, ou, no número de teste, o celular do funcionário não está na lista de destinatários.
- **O servidor não sobe**: a mensagem diz o motivo — conteúdo inválido (rode o validador), `EQUIPE_JSON` com telefone fora do formato, ou só parte das variáveis `WHATSAPP_*` preenchida.

## No dia a dia

- **Mudar produtos, FAQ ou redes**: edite `conteudo/`, rode o validador, faça commit e push; o Railway publica de novo sozinho.
- **Entrar ou sair alguém da equipe**: edite `EQUIPE_JSON` no Railway (o serviço reinicia).
- **Encerrar um chamado**: o atendente responde ao número da loja com `#fim AUR-...`. Sem isso, o chamado se encerra sozinho depois de `HANDOFF_HOURS` (24h).
- **Privacidade**: os logs mostram só os 4 últimos dígitos dos telefones e nunca o texto das mensagens. Dados com mais de 90 dias são apagados automaticamente.
