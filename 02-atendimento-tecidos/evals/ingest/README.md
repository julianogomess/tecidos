# Avaliação do agente de entrada do portal

Roda o agente de verdade (OpenRouter) sobre arquivos e textos reais da loja e confere:

- **o que era esperado foi encontrado:** produtos com preço, unidade, canal e modo; trechos de texto em perguntas e notas;
- **nenhum preço inventado:** todo preço dos rascunhos precisa estar escrito no material (no texto ou na transcrição da imagem). Essa conta precisa dar zero;
- **o que falta:** os rascunhos marcados com campos faltando (o esperado quando o material não diz).

## Como usar

1. Coloque os arquivos em `evals/ingest/arquivos/` (fotos de tabela, planilhas, PDFs). Essa pasta não vai para o git: pode ter dados reais.
2. Descreva cada caso em `evals/ingest/casos.json`, com `arquivo` (nome dentro de `arquivos/`) ou `texto`, e o que espera em `espera`:
   - `produtos`: `[{"nome": "parte do nome", "preco": 89, "unidade": "quilo", "canal": "loja", "modo": "atacado"}]` (só `nome` é obrigatório);
   - `textos`: trechos que precisam aparecer em alguma pergunta, nota ou dado da loja;
   - `sem_precos`: preços que **não** podem aparecer (ex.: o de uma instrução maliciosa no arquivo).
3. Rode na pasta `02-atendimento-tecidos`, com `OPENROUTER_API_KEY` no `.env`:

   ```bash
   uv run python evals/run_ingest_eval.py
   uv run python evals/run_ingest_eval.py --modelo google/gemini-4-hydrogen --modelo-imagem google/gemini-4-hydrogen
   ```

O resultado vai para `reports/ingest-eval-<modelo>.json`. Compare modelos pelo número de acertos e de preços inventados, e escolha `MODELO_PORTAL` e `MODELO_LEITURA_IMAGEM`.
