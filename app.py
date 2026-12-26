"""WSGI and local development entrypoint."""
import os

from minishop import create_app

app = create_app()

if __name__ == "__main__":
    port = int(os.getenv("PORT") or 5000)
    host = "0.0.0.0" if os.getenv("PORT") else "127.0.0.1"
    app.run(host=host, debug=os.getenv("FLASK_DEBUG") == "1", port=port)
