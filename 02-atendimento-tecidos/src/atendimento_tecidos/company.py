from atendimento_tecidos.content import get_content


def company_name() -> str:
    """Nome da loja na versão de conteúdo em vigor."""
    return get_content().store["nome"]
