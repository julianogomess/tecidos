# Página de demo e apresentação de testes — design

**Status:** aprovado em 2026-12-05.

## Intenção
Uma página local (`http://localhost:3000/`) para apresentar o chat da Tecidos Aurora: conversar ao vivo e mostrar, de forma visual, os testes que validam a demo.

## Objetivos
- **Demo ao vivo:** chat com chips de perguntas sugeridas (atendente, frete, Instagram, linho para cortinas, "oi") e entrada livre; ao lado de cada resposta, painel "Por dentro" com intenção, nó executado, actionSuccess, dados da ação (produtos em cards com preço/marketplace/link, protocolo, FAQ, links das redes) e tempo de resposta.
- **Testes:** KPIs (total, aprovados, falhas, pulados, duração); testes agrupados por área (Dados, Intenção, Nós de ação, Mensagem, Servidor, Modelo real) com descrição em português; cenários e2e com pergunta → intenção → ação → resposta real e checks.
- **Botão "Rodar cenários ao vivo"** executa os 5 cenários via `/chat` no navegador e mostra ✅/❌ por verificação.

## Fora de escopo
- Executar pytest pelo servidor (lento e expõe execução de comandos).
- Build de frontend, frameworks JS, CDN externa (a página funciona offline exceto pelo LLM).

## Decisões
- `GET /` serve `src/atendimento_tecidos/static/index.html` (arquivo único, HTML+CSS+JS puro).
- `uv run python -m atendimento_tecidos.report` roda o pytest (junit XML) e grava `reports/test-report.json`; `GET /api/test-report` devolve esse JSON (404 amigável se não existir).
- Descrições legíveis vêm das docstrings dos testes (primeira linha, em português).
- O e2e grava pergunta/resposta de cada cenário em `reports/e2e-scenarios.json`, incluído no relatório.
- Os cenários do botão ao vivo vêm de `GET /api/scenarios` (mesma fonte que o e2e usa), para não duplicar perguntas e checks.
