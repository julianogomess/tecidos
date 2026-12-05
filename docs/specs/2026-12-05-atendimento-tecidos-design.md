# Chat de atendimento da Tecidos Aurora — design

**Status:** aprovado em 2026-12-05.

## Intenção
Demo de um chat inicial de atendimento para uma empresa de tecidos (fictícia: **Tecidos Aurora**), construída sobre a migração Python (`01-medical-appointment-py/`). O modelo identifica a intenção da mensagem e encaminha para um de 4 caminhos.

## Objetivos
- 4 caminhos: **atendimento humano** (abre chamado), **dúvidas gerais** (FAQ), **redes sociais** (links), **recomendação de produto** (catálogo com itens do Mercado Livre e Shopee).
- Todos os dados são constantes no código; nenhuma integração externa além do LLM (OpenRouter).
- Prompts e exemplos reescritos para o domínio, em português.
- A resposta final usa só os dados da ação (sem inventar preço/link) e conhece o motivo de uma falha.

## Fora de escopo
- Memória entre mensagens (cada `POST /chat` é independente).
- Integrações reais (APIs de marketplace, CRM, WhatsApp).

## Abordagens
- **Escolhida:** mesmo padrão do projeto base — `identifyIntent` → nó de ação → `message`, com LangGraph e saída estruturada.
- Descartadas: agente com tools (foge do padrão didático, menos testável); prompt único (sem validação por etapa).

## Decisões
- Projeto em `02-atendimento-tecidos/`, pacote `atendimento_tecidos`; `01-medical-appointment-py/` fica intacto.
- Intenções: `human_support`, `faq`, `social_media`, `product_recommendation`, `unknown`.
- `POST /chat`: `question` não pode ser vazia (sem mínimo de 10); "oi" cai em `unknown` e recebe o menu dos 4 atendimentos.
- Atendimento humano exige nome e assunto; devolve protocolo, atendente, horário e WhatsApp.
- Recomendação: filtros tipo de tecido, cor, uso, preço máximo por metro, marketplace; até 3 produtos, mais baratos primeiro; busca sem acento/maiúsculas.
- Testes: unitários com LLM falso; e2e com OpenRouter real para os 4 caminhos + saudação.
