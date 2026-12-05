# Página de demo — Plano

**Spec:** `docs/specs/2026-12-05-pagina-demo-design.md`. Projeto `02-atendimento-tecidos/`.

## Restrições globais
- Textos da página em português; sem dependências de frontend externas; nada roda pytest a partir do servidor.
- `reports/` ignorado pelo git; `.env` nunca impresso nem commitado.
- uv: `"C:/Users/Juliano Gomes/.local/bin/uv.exe"` com `UV_SYSTEM_CERTS=1 PYTHONUTF8=1`.

### Task 1: Relatório de testes e endpoints
- `atendimento_tecidos/scenarios.py`: `DEMO_SCENARIOS: list[dict]` `{"id", "title", "question", "expectedIntent", "checks": [{"label", "path", "op", "value"}]}` para os 5 cenários (mesmas perguntas/asserções do e2e); o e2e passa a ser parametrizado por eles e grava `reports/e2e-scenarios.json` (pergunta, status, corpo, checks avaliados, duração).
- `atendimento_tecidos/report.py` (`python -m atendimento_tecidos.report`): roda `pytest --junitxml`, junta com as docstrings dos testes e com `e2e-scenarios.json`, grava `reports/test-report.json` `{generatedAt, totals{total,passed,failed,skipped,durationSeconds}, groups:[{area, tests:[{name, description, status, durationSeconds, message?}]}], scenarios:[...]}`.
- Docstring de uma linha em português em todos os testes.
- `server.py`: `GET /` → index.html; `GET /api/test-report`; `GET /api/scenarios`; `/chat` inalterado.
- Testes: endpoints (200/404), avaliação de checks, parse de junit de exemplo.

### Task 2: Página
- `static/index.html`: layout de apresentação (cabeçalho Tecidos Aurora, abas ou seções "Demo ao vivo" e "Testes"), chat + painel "Por dentro", KPIs, grupos de testes, cenários e2e, botão de cenários ao vivo com checks avaliados no navegador. Responsivo, acessível, estados de carregamento/erro.
- Validação no navegador (servidor local): conversar pelos chips, rodar cenários ao vivo, conferir a aba de testes com o relatório gerado.
