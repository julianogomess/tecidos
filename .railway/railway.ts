/**
 * Infraestrutura do atendimento automático da loja no Railway (Infrastructure as Code).
 *
 * Aplicar (na raiz do repositório, com a CLI do Railway logada e o projeto vinculado):
 *   railway config plan    # mostra o que vai mudar, sem mudar nada
 *   railway config apply   # aplica depois de confirmar
 *
 * Segredos (chave do OpenRouter, senha da página de testes, telefones da equipe e, depois,
 * os do WhatsApp) NUNCA ficam aqui: são cadastrados na aba Variables do serviço e este
 * arquivo só pede para mantê-los (preserve()).
 *
 * Atenção: este arquivo descreve o projeto inteiro. Um serviço ou volume do projeto
 * vinculado que não esteja aqui aparece no plano como "destroy".
 */
import { defineRailway, github, preserve, project, service, volume } from "railway/iac";

const APP_DIR = "02-atendimento-tecidos";

export default defineRailway(() => {
  // banco SQLite: chamados, sessões, memória das conversas e anotações da página de testes
  // nome e tamanho iguais aos do volume criado no Railway: mudar o nome faria o plano recriá-lo (vazio)
  const data = volume("tecidos-volume", { sizeMB: 500, region: "iad" });

  const atendimento = service("tecidos", {
    source: github("julianogomess/tecidos", { branch: "main", rootDirectory: APP_DIR }),
    build: {
      builder: "DOCKERFILE",
      // só publica de novo quando algo do atendimento muda
      watchPatterns: [`/${APP_DIR}/**`],
    },
    healthcheck: "/health",
    healthcheckTimeout: 60,
    volumeMounts: { "/data": data },
    env: {
      PORT: "8080",
      STORAGE_DIR: "/data",
      CONTENT_DIR: "/app/conteudo",

      // segredos e dados pessoais: cadastrar em Variables (o valor fica só no Railway)
      OPENROUTER_API_KEY: preserve(),
      TESTE_SENHA: preserve(), // liga a página /teste; apague quando o WhatsApp estiver no ar
      // portal da loja (/portal): cadastre PORTAL_SENHA em Variables e descomente
      // PORTAL_SENHA: preserve(),
      EQUIPE_JSON: preserve(),

      // quando os testes forem aprovados, cadastre em Variables e descomente:
      // WHATSAPP_TOKEN: preserve(),
      // WHATSAPP_PHONE_NUMBER_ID: preserve(),
      // WHATSAPP_APP_SECRET: preserve(),
      // WHATSAPP_VERIFY_TOKEN: preserve(),
    },
  });

  return project("Tecidos", { resources: [atendimento, data] });
});
