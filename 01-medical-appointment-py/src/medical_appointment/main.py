import logging

import uvicorn

from medical_appointment.server import create_app

# curl \
#  -X POST \
#  -H 'Content-type: application/json' \
#  --data '{"question": "Quero agendar uma consulta com o Dr. Alicio da Silva amanhã às 10h, me chamo Maria"}' \
#  localhost:3000/chat


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    app = create_app()
    logging.getLogger(__name__).info("Server is running on http://0.0.0.0:3000")
    uvicorn.run(app, host="0.0.0.0", port=3000)


if __name__ == "__main__":
    main()
