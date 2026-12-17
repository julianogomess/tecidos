import pytest

from atendimento_tecidos.content import reset_content


@pytest.fixture(autouse=True)
def _content_back_to_files():
    """Cada teste começa e termina com o conteúdo lido dos arquivos (nenhuma versão publicada em memória)."""
    reset_content()
    yield
    reset_content()
