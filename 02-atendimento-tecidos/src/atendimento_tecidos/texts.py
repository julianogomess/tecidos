"""Textos fixos voltados ao cliente (sempre em português)."""

GENERIC_ERROR_MESSAGE = (
    "Desculpe, ocorreu um erro ao processar sua mensagem. Tente novamente em instantes."
)
# resposta do validador de prompt injection: genérica, sem dizer o que foi detectado
GUARDRAIL_BLOCKED_MESSAGE = (
    "Não consegui entender sua mensagem. Pode me escrever de novo sua dúvida sobre tecidos, "
    "pedidos ou a loja?"
)
AI_UNAVAILABLE_MESSAGE ="Serviço de IA indisponível no momento"
NON_TEXT_MESSAGE = "Por enquanto consigo ler só mensagens de texto. Pode me escrever sua dúvida?"
RATE_LIMIT_MESSAGE = (
    "Recebi muitas mensagens em pouco tempo. Aguarde um pouco e me escreva de novo, por favor."
)

TEMPLATE_NEW_TICKET = "novo_chamado"
STAFF_HELP = (
    "Este é o número de atendimento automático da loja. "
    "Para encerrar um chamado e devolver o cliente ao atendimento automático, envie: #fim AUR-000123"
)


def handoff_notice(protocol: str, attendant: str) -> str:
    return (
        f"Seu chamado {protocol} está com {attendant}, que vai falar com você pelo WhatsApp em breve. "
        "Obrigado pela paciência!"
    )


def staff_closed(protocol: str) -> str:
    return f"Chamado {protocol} encerrado. O cliente volta a ser atendido pelo atendimento automático."


def staff_not_found(protocol: str) -> str:
    return f"Não encontrei um chamado aberto com o protocolo {protocol}. Confira o número e tente de novo."
