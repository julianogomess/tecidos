# Railway: infraestrutura como código

`railway.ts` descreve o projeto do atendimento no Railway: o serviço `atendimento` (pasta `02-atendimento-tecidos`, Dockerfile, healthcheck `/health`), o volume em `/data` e as variáveis que não são segredo. Os segredos só são cadastrados na aba **Variables** do serviço; aqui eles aparecem como `preserve()` ("mantenha o valor que já está no Railway").

## Aplicar

Na raiz do repositório:

```powershell
npm install -g @railway/cli
railway login
railway link
npm ci --prefix .railway
railway config plan
railway config apply
```

- `railway link`: escolha o projeto do atendimento. O arquivo descreve o projeto **inteiro**: qualquer serviço ou volume desse projeto que não esteja em `railway.ts` aparece no plano como `destroy`. Leia o plano antes de confirmar.
- `railway config plan` só mostra as mudanças; `railway config apply` pede confirmação.
- No primeiro `apply` o serviço ainda não tem os segredos. Se o plano recusar os `preserve()` de variáveis que ainda não existem, comente essas linhas, aplique, cadastre os valores em Variables e descomente.
- O primeiro deploy pode falhar até a `OPENROUTER_API_KEY` ser cadastrada; depois de cadastrar, clique em **Redeploy**.
- Mudanças em `railway.ts` não são aplicadas sozinhas no push: rode `plan` e `apply` de novo.

## O que fica no painel do Railway

- **Domínio:** Settings → Networking → Generate Domain, porta **8080** (domínios gerados não entram no `railway.ts`).
- **Segredos** em Variables: `OPENROUTER_API_KEY`, `TESTE_SENHA`, `EQUIPE_JSON` e, depois, os `WHATSAPP_*`.

## Conferir o arquivo sem logar

```powershell
npm ci --prefix .railway
npm run check --prefix .railway
```

Roda o TypeScript com os tipos oficiais do pacote `railway`: um campo com nome errado é acusado.
