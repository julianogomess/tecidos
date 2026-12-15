import logging
import os

import uvicorn

from atendimento_tecidos.server import create_app

# curl \
#  -X POST \
#  -H 'Content-type: application/json' \
#  --data '{"question": "Qual o prazo de entrega dos tecidos?"}' \
#  localhost:3000/chat


def configure_logging() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    # o DEBUG do aiosqlite mostra os parâmetros SQL (telefones); nunca deixar abaixo de WARNING
    logging.getLogger("aiosqlite").setLevel(logging.WARNING)


def main() -> None:
    configure_logging()
    app = create_app()
    port = int(os.environ.get("PORT", "3000"))
    logging.getLogger(__name__).info("Server is running on http://0.0.0.0:%d", port)
    uvicorn.run(app, host="0.0.0.0", port=port)


if __name__ == "__main__":
    main()
