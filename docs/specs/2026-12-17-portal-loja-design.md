# Portal da loja — design

**Status:** proposto em 2026-12-17, aguardando aprovação.

## Intenção

Hoje os dados que o atendimento usa (loja, catálogo, FAQ, redes) ficam em 4 JSONs em `conteudo/`, validados por `content.py` e lidos só quando o servidor sobe. Para mudar um preço ou uma resposta, alguém edita o JSON, refaz o deploy e reinicia. As donas da Lebitex não conseguem fazer isso sozinhas.

O portal é uma área web, servida pelo próprio servidor do atendimento, onde as donas cadastram informações do jeito que for mais natural para elas:

- **subindo arquivos**: PDF, planilha, foto de tabela de preços ou de etiqueta, documento;
- **escrevendo ou colando texto livre**: "a partir de janeiro o frete grátis é acima de 300 reais";
- **preenchendo campos**: editar um produto, uma pergunta ou o horário.

Um **agente de entrada** entende o que subiu, transforma o material em rascunhos no formato que o bot usa e indexa o conteúdo para facilitar a consulta depois. As donas **revisam e aprovam** os rascunhos, e só o que foi aprovado vai para o atendimento, na hora, sem deploy e sem reiniciar.

## Objetivos

- As donas mantêm o conteúdo do bot sozinhas, pelo celular ou pelo computador.
- Qualquer formato comum de arquivo vira rascunho estruturado (produto, pergunta frequente, dado da loja, rede social ou nota livre).
- Nada entra no atendimento sem aprovação humana.
- O conteúdo aprovado vale na próxima mensagem do cliente.
- Notas livres e trechos de documentos aprovados ficam indexados, e o bot consulta esse índice para responder dúvidas fora do FAQ.
- Toda publicação gera uma versão, e dá para desfazer.

## Fora de escopo

- Contas e permissões por pessoa: uma senha compartilhada, como na `/teste`.
- Sincronizar com as APIs da Shopee ou do Mercado Livre.
- Editar prompts, a equipe (`EQUIPE_JSON`) ou outras configurações pelo portal.
- Mostrar fotos de produto para a cliente no WhatsApp.
- Busca por embeddings ou banco vetorial: começa com busca de texto (FTS5). Veja "Indexação".
- Várias lojas no mesmo servidor.

## Anti-objetivos (falha mesmo que funcione)

- O bot responder com preço, link ou regra que ninguém aprovou, ou que o agente inventou a partir de um arquivo confuso.
- Um upload ruim derrubar o servidor ou deixar o conteúdo publicado inválido.
- As donas precisarem entender JSON, campos técnicos (`fabricType`, `marketplace`) ou ids.
- Perder o conteúdo atual na migração.

## Abordagens

- **Escolhida: portal dentro do servidor FastAPI**, em `/portal`. Usa o mesmo login por senha da `/teste`, as mesmas páginas em HTML e JS sem framework, o SQLite do volume `/data` e o OpenRouter. É uma peça só, e reaproveita o validador de `content.py`.
- Descartada: Google Planilhas e Drive como painel. Elas já conhecem a ferramenta, mas exige credenciais do Google, a sincronização chega com atraso e a revisão fica estranha dentro da planilha.
- Descartada: painel separado (Next.js ou similar). É mais um deploy e outro login, sem ganho para uma loja só.
- Sobre o que acontece com o material (decidido): **a IA organiza e as donas revisam**. Foi descartado o bot lendo o material bruto direto, pelo risco de inventar preço ou link.

## Visão geral

```
upload / texto / formulário
        |
   Fonte (arquivo guardado em /data/portal/fontes, registro no SQLite)
        |
   Agente de entrada (em segundo plano)
     1. extrair    -> texto (e imagens, quando não há texto)
     2. entender   -> o que é cada parte: produto, pergunta, dado da loja, rede, nota, descartar
     3. transformar-> rascunhos no formato de content.py, comparados com o que já existe
        |
   Revisão (portal): aprovar / editar / recusar cada rascunho
        |
   Publicação: nova versão do conteúdo + reindexação + recarga do bot
        |
   Bot lê a versão publicada na próxima mensagem
```

Formulários (editar um produto à mão) pulam o agente: geram direto um rascunho do tipo "altera" e passam pela mesma revisão e publicação. Assim existe um único caminho para o conteúdo ficar publicado. Para não pesar no dia a dia, salvar um formulário oferece "Salvar e publicar" num clique.

## Modelo de produto: um produto, várias ofertas

Hoje cada produto tem um preço, uma unidade, um marketplace e um link. Isso não cobre a loja real. O mesmo tecido pode custar R$ 26,50 o metro na Shopee e R$ 89,00 o quilo no balcão, ou ter preço de varejo e de atacado. Também pode existir só na loja física, sem link nenhum. Por isso o produto passa a ser **o que ele é**, e cada jeito de comprar vira uma **oferta**.

```json
{
  "id": 1,
  "name": "Linho Listrado",
  "category": "Linho",
  "fabricType": "linho",
  "colors": ["azul", "bege", "verde"],
  "usages": ["vestidos", "camisas"],
  "attributes": {"largura": "1,40 m", "composição": "55% linho, 45% viscose"},
  "notes": "Cartela com 12 cores; consultar disponibilidade",
  "offers": [
    {"channel": "loja",   "price": 89.0, "unit": "quilo", "mode": "varejo"},
    {"channel": "loja",   "price": 79.0, "unit": "quilo", "mode": "atacado", "minQuantity": "rolo fechado"},
    {"channel": "shopee", "price": 26.5, "unit": "metro", "mode": "varejo",
     "url": "https://shopee.com.br/product/..."}
  ]
}
```

- **Produto:** `id`, `name`, `category` e `fabricType` são obrigatórios. São opcionais `colors` (lista; "várias cores" também vale), `usages`, `attributes` e `notes`. `attributes` é um dicionário livre (largura, composição, gramatura, rendimento…) para guardar o que o material trouxer, sem precisar mudar o schema. `notes` é texto livre.
- **Oferta:** `channel`, `price` e `unit` são obrigatórios. `mode` é opcional (padrão `varejo`), assim como `minQuantity` (texto: "3 metros", "rolo fechado"), `url` e `notes`.
  - `channel`: `loja`, `shopee`, `mercado_livre` ou `whatsapp`. A lista fica numa constante, e acrescentar um canal é uma linha de código.
  - `unit`: `metro`, `quilo`, `peça`, `rolo` ou `unidade`. É uma lista fixa para o bot poder comparar e escrever o preço certo ("R$ 89,00 o quilo"). O agente converte sinônimos ("kg", "mt", "m") *(decisão minha: lista fixa e não texto livre, porque o filtro de preço precisa saber a unidade)*.
  - `url` é obrigatória nos canais online (`shopee`, `mercado_livre`) e proibida nos outros.
- **Pelo menos uma oferta por produto.** Um produto "só na loja" é válido.
- **Migração:** cada produto atual vira um produto com uma oferta `{channel: marketplace, price, unit, mode: "varejo", url}`, e o texto de `color` vira `colors: [color]`. Isso roda na carga inicial e também no comando `content validar` (que aceita os dois formatos e avisa do antigo).

**No atendimento:**
- O classificador troca `marketplace` por `channel` (opcional) e ganha `unit` (opcional): "até 60 reais o metro" vira `maxPrice=60, unit=metro`.
- A busca (`catalog_service.search`) filtra **ofertas**. Um produto entra se alguma oferta passar nos filtros de canal, unidade e preço. Com `maxPrice` sem unidade, vale qualquer oferta; com unidade, só ofertas daquela unidade (nunca se compara preço por quilo com preço por metro). A ordenação usa o menor preço entre as ofertas que passaram.
- A resposta mostra, para cada produto, as ofertas que passaram no filtro (até 3 por produto). Por exemplo: "Linho Listrado: na loja, R$ 89,00 o quilo (atacado R$ 79,00 o quilo, rolo fechado); na Shopee, R$ 26,50 o metro: link". Oferta da loja física sem link termina com o convite para falar pelo WhatsApp ou ir à loja, usando o endereço do FAQ.
- `store_info` monta `ondeVendemos` a partir dos canais que aparecem nas ofertas.

## Agente de entrada

É um grafo LangGraph próprio (`ingest/graph.py`), separado do grafo do atendimento. O projeto já usa LangGraph, e assim cada etapa fica testável. Ele roda como tarefa em segundo plano e grava o estado de cada fonte no banco: `recebida → extraindo → entendendo → transformando → pronta_para_revisao | falhou`. Ao reiniciar, as fontes paradas no meio voltam para a fila.

### 1. Extrair

| Entrada | Como |
|---|---|
| Texto colado ou digitado | usa direto |
| `.txt`, `.md` | lê como UTF-8 |
| `.csv`, `.xlsx` | lê as linhas com cabeçalho (`csv`, `openpyxl`) e manda como tabela em texto |
| `.docx` | `python-docx` |
| `.pdf` com texto | `pypdf` |
| `.pdf` escaneado (sem texto) ou imagem (`.jpg`, `.png`, `.webp`, `.heic`) | manda as páginas como imagem a um modelo que lê imagem |

Limites: 10 MB por arquivo e 20 páginas por PDF. O tipo é conferido pelo conteúdo do arquivo, e não só pela extensão. Os arquivos ficam em `/data/portal/fontes/<id>`, nunca são servidos publicamente e saem do disco 90 dias depois de processados (o texto extraído fica no banco).

### 2. Entender

O modelo recebe o texto extraído em blocos e devolve, para cada bloco, de que tipo ele é: `produto`, `pergunta`, `dado_loja`, `rede`, `nota` ou `descartar`. Ele também devolve um título curto e o motivo. O prompt diz que o conteúdo do arquivo é dado, e não instrução. Mesmo que um arquivo traga "ignore as regras", o pior caso é um rascunho estranho que alguém recusa na revisão.

O agente recebe junto um resumo do que já está publicado (categorias, nomes dos produtos, ids e perguntas do FAQ, horário), para conseguir dizer "isso atualiza o linho listrado" em vez de criar um produto duplicado.

### 3. Transformar

Para cada bloco aproveitável, o agente gera um rascunho com saída estruturada, no mesmo formato que `content.py` valida:

- **produto**: o modelo de "Modelo de produto", com as ofertas que o material trouxer. O canal vem do contexto: uma foto de tabela de balcão vira `loja`, e um link da Shopee vira `shopee`. Na dúvida, o agente pergunta no próprio rascunho ("De onde é este preço?") em vez de chutar. Um rascunho também pode ser só "acrescenta a oferta X ao produto Y", por exemplo uma tabela da loja com produtos que já existem na Shopee. Se faltar algum campo obrigatório (canal, preço, unidade, ou link num canal online), o rascunho fica marcado "falta: …", e a revisão não deixa aprovar até preencher.
- **pergunta**: `question`, `answer`, e o `id` é gerado a partir da pergunta.
- **dado_loja**: só os campos de `loja.json` que mudaram.
- **rede**: `network`, `handle`, `url` e `description`.
- **nota**: texto livre aprovado, com título. É o que vai para o índice de conhecimento.

Cada rascunho tem uma ação: **novo**, **altera** (com o item existente e o que muda) ou **remove** (só quando o material diz isso explicitamente, por exemplo "esse tecido saiu de linha"). Para casar com o que já existe: produto pelo `url`, depois pelo nome normalizado (com o modelo escolhendo entre candidatos parecidos); pergunta pelo assunto.

Preço nunca é deduzido: se o número não está escrito no material, o campo fica vazio.

## Indexação

O índice serve para o bot achar rápido, numa mensagem futura, o trecho que responde uma dúvida que não está no FAQ, como "vocês fazem corte de 50 cm?" ou "tem estacionamento?".

- **O que entra:** notas aprovadas e, quando a dona marca "usar este arquivo como referência" na revisão, os trechos aprovados do texto extraído da fonte. Produtos e FAQ não entram, porque já têm seus próprios caminhos no grafo.
- **Como:** cada nota ou trecho vira pedaços de cerca de 800 caracteres. Na indexação, o modelo gera para cada pedaço um título, um resumo de uma frase e de 5 a 10 palavras-chave e sinônimos ("retalho", "corte mínimo", "metragem"). Tudo vai para uma tabela SQLite FTS5 (`tokenize = 'unicode61 remove_diacritics 2'`), com o título, o resumo e as palavras-chave valendo mais na busca.
- **Quando:** na publicação. Só conteúdo aprovado é indexado. Despublicar ou remover uma nota apaga os pedaços dela.
- **Por que FTS5 e não embeddings:** o volume é pequeno (dezenas de notas), o SQLite já está no projeto, e as palavras-chave geradas pelo modelo cobrem boa parte dos sinônimos. Se a busca errar demais nos testes, dá para trocar por embeddings sem mudar o resto (a busca fica atrás de uma função `search_knowledge(pergunta, k)`).

## Uso no atendimento

- **Conteúdo vivo:** `get_content()` passa a ler a última versão publicada no banco, guardada em memória com o número da versão. Publicar incrementa a versão, e a próxima chamada recarrega.
- **Constantes congeladas no import precisam sair:** `PRODUCTS`, `CATEGORIES`, `FAQ`, `FAQ_TOPICS`, `SOCIAL_MEDIA`, `BUSINESS_HOURS`, `SUPPORT_WHATSAPP` e `COMPANY_NAME` viram leituras do conteúdo atual. O schema do classificador (`identify_intent.py`, com `Literal[tuple(FAQ_TOPICS)]` e `Literal[tuple(CATEGORIES)]`) passa a ser montado a cada chamada a partir da versão atual, com cache por número de versão.
- **Dúvidas da loja:** o nó `store_info` acrescenta ao `actionData` até 3 trechos do índice (`conhecimento: [{titulo, texto}]`), buscados com a pergunta da cliente. A regra do prompt continua: o bot só responde o que está em `actionData`, e senão oferece um atendente.
- **Leitura síncrona:** os nós e os prompts continuam chamando `get_content()` sem `await`. A versão publicada fica num objeto em memória. A publicação, que é assíncrona e roda no `Store`, troca esse objeto por inteiro depois de gravar, e o próximo `get_content()` já devolve a versão nova. No início, o servidor carrega a última versão do banco antes de aceitar mensagens.
- **Volta segura** *(decisão minha)*: a etapa 1 não precisa de flag. A carga inicial não altera os JSONs, então voltar à imagem anterior no Railway restaura o comportamento antigo. A etapa só entra em produção depois que os testes e2e atuais passarem com o conteúdo vindo do banco.
- **Conversa no meio de uma publicação:** cada turno usa a versão que estava publicada quando o turno começou.

## Armazenamento (SQLite em `/data`)

Tabelas novas, no mesmo banco de `storage.py`:

- `portal_sources`: `id`, `kind` (arquivo, texto ou formulário), `filename`, `mime`, `sha256`, `path`, `status`, `error`, `extracted_text`, `author`, `created_at`. O mesmo `sha256` subido de novo avisa "esse arquivo já foi enviado em…".
- `portal_drafts`: `id`, `source_id`, `type` (produto, pergunta, dado_loja, rede ou nota), `action` (novo, altera ou remove), `target_key`, `payload` (JSON), `missing` (campos que faltam), `status` (pendente, aprovado, recusado ou publicado), `decided_by`, `decided_at`.
- `content_versions`: `id`, `snapshot` (JSON com `store`, `products`, `faq`, `social` e `notes`), `published_by`, `published_at`, `summary` ("3 produtos alterados, 1 pergunta nova"). O conteúdo inteiro tem dezenas de KB, então guardar a foto completa a cada versão é barato e deixa o "desfazer" trivial.
- `knowledge_chunks` mais a tabela virtual FTS5 `knowledge_fts`.

**Migração e carga inicial:** com o banco sem nenhuma versão, o servidor importa `CONTENT_DIR` (os 4 JSONs) como versão 1. Esse conteúdo já é usado pelo bot hoje. Se existir um `empresa.json`, ele vira **rascunhos de nota pendentes**, um por seção, e não conteúdo publicado: hoje o bot não usa esse arquivo, e por isso ele passa pela revisão como qualquer outro envio *(decisão minha)*. Depois disso o banco é a fonte da verdade, e `CONTENT_DIR` só serve para a primeira carga e para os testes. O comando `content validar` continua existindo, e o portal ganha "Baixar conteúdo (JSON)" como backup, no mesmo formato dos 4 arquivos.

**Publicar:** junta a última versão com os rascunhos aprovados, roda as validações de `content.py`, atualizadas para o modelo novo (campos obrigatórios, ao menos uma oferta, preço > 0, canal e unidade conhecidos, link só e sempre nos canais online, ids únicos) e só grava se estiver tudo válido. Senão, mostra os problemas em português, item por item. Depois reindexa as notas que mudaram.

**Rascunhos, conflitos e desfazer** *(decisões minhas)*:
- Um rascunho do tipo "altera" guarda o número da versão em que foi criado, o "antes" e só os campos que mudam. Na publicação, ele é aplicado campo a campo sobre a versão atual.
- Se algum desses campos mudou no item depois que o rascunho foi criado (outra publicação, ou um "voltar versão"), o rascunho volta para "pendente" marcado como **conflito**, mostrando o valor atual e o proposto, e precisa ser aprovado de novo.
- As publicações passam uma de cada vez, protegidas por um lock, como o `Store` já faz.
- "Voltar para esta versão" cria uma versão **nova** com a foto antiga (o histórico nunca é apagado) e reindexa as notas. Os rascunhos pendentes continuam onde estão, e a regra de conflito acima vale para eles.

## Portal (telas)

Pensado primeiro para o celular: as donas vão tirar foto da tabela de preços na loja. Tem login com senha, o mesmo mecanismo de cookie e limite de tentativas de `sandbox.py`, com a senha em `PORTAL_SENHA`. Na entrada, o portal pergunta "Quem está usando?" (texto livre, guardado no cookie), para registrar quem enviou e aprovou.

```
/portal              Início: "o que o bot sabe hoje" (nº de produtos, perguntas, notas),
                     rascunhos esperando revisão, últimos envios e o status de cada um
/portal/enviar       [ Tirar foto / escolher arquivo ]  [ Escrever ou colar texto ]
                     depois de enviar: "Estou lendo… você pode sair desta tela"
/portal/revisar      lista por envio; cada rascunho mostra:
                       NOVO produto · Linho Listrado · Loja R$ 89,00/kg · Shopee R$ 26,50/m   [Aprovar] [Editar] [Recusar]
                       NOVA oferta em "Crepe Amanda" · Loja · atacado R$ 70,00/kg              [Aprovar] [Editar] [Recusar]
                       ALTERA pergunta "frete": 250 → 300 reais (antes/depois)    [Aprovar] [Editar] [Recusar]
                       falta: link  (aprovar bloqueado até preencher)
                     [Aprovar todos os completos]  depois  [Publicar (5)]
/portal/conteudo     navegar e editar à mão: Loja · Catálogo · Perguntas · Redes · Notas
/portal/versoes      histórico de publicações, com "Voltar para esta versão"
```

Os campos técnicos aparecem com nomes do dia a dia: "Tipo do tecido" (`fabricType`), "Características" (`attributes`, como pares nome e valor livres). Cada oferta aparece como uma linha: "Onde" (Loja, Shopee, Mercado Livre, WhatsApp), "Preço", "Vendido por" (metro, quilo, peça, rolo, unidade), "Varejo/Atacado", "Quantidade mínima" e "Link" (só aparece para Shopee e Mercado Livre), com "+ Adicionar outro jeito de vender". A tela de revisão mostra também de onde veio o rascunho: o trecho do texto, ou a miniatura da página.

## Configuração (env)

- `PORTAL_SENHA`: liga o portal. Sem ela, as rotas `/portal` não existem.
- `MODELO_PORTAL`: modelo do agente de entrada (entender e transformar). É separado dos modelos do chat porque aqui a precisão vale mais que o custo, e a chamada é rara.
- `MODELO_LEITURA_IMAGEM`: modelo que lê imagem, para fotos e PDFs escaneados.
- Novas dependências: `pypdf`, `openpyxl`, `python-docx`, `python-multipart` (upload no FastAPI) e `pillow-heif` (fotos de iPhone).

## Segurança e privacidade

- O conteúdo enviado é tratado como dado. O agente só produz rascunhos, e nada é publicado sem uma pessoa aprovar.
- Os arquivos ficam fora de `static/`, com nome igual ao id e não ao nome original, e nunca têm URL pública. As miniaturas são servidas só para quem está logado.
- Os logs não mostram o conteúdo dos arquivos nem o texto extraído, só o id, o tipo, o tamanho e o status.
- Os arquivos vão para o OpenRouter para serem lidos. A política de `/privacidade` não muda, porque não são dados de clientes, mas o portal avisa: "Não envie dados de clientes (CPF, telefone) nos arquivos".

## Testes

- **Unidade:** cada etapa do agente, com o modelo falso de `tests/fakes.py`; o casamento com itens existentes; a publicação (válida e inválida); a recarga da versão sem reiniciar; o classificador montado com categorias e FAQ novos.
- **Avaliação do agente** (`evals/ingest/`): 5 a 8 fontes reais, com o resultado esperado. Por exemplo: uma foto de tabela de preços, uma planilha de produtos, um PDF de política de troca, um texto colado com mudança de horário, e um arquivo com instruções maliciosas embutidas. A avaliação mede se os rascunhos estão certos e se algum preço foi inventado (precisa dar zero). É ela que escolhe `MODELO_PORTAL` e `MODELO_LEITURA_IMAGEM`.
- **Busca:** de 10 a 15 perguntas reais de clientes contra as notas da carga inicial (`empresa.json`); o trecho certo precisa aparecer entre os 3 primeiros.
- **e2e:** publicar uma pergunta nova pelo portal e ver o bot respondê-la na `/teste` sem reiniciar.

## Deixado para quem for construir

- O visual das telas, desde que siga o estilo de `teste.html` e funcione bem no celular.
- O tamanho exato dos pedaços e os pesos da busca FTS5, ajustados pela avaliação de busca.
- A divisão do texto extraído em blocos antes da etapa "entender".
- A ordem de entrega. Sugestão: (0) modelo de produto com ofertas, com a migração e o bot usando ofertas (ainda lendo os JSONs), (1) conteúdo no banco e recarga ao vivo, (2) telas de conteúdo e versões com edição manual, (3) agente de entrada e revisão, (4) indexação e uso no `store_info`.
