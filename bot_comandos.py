import os
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

RAIZ_PROJETO = os.path.dirname(os.path.abspath(__file__))
if RAIZ_PROJETO not in sys.path:
    sys.path.insert(0, RAIZ_PROJETO)

from src.discord.commands import bot


class HealthHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"OK")


def iniciar_servidor_web():
    porta = int(os.environ.get("PORT", 10000))
    HTTPServer(("0.0.0.0", porta), HealthHandler).serve_forever()


if __name__ == "__main__":
    threading.Thread(target=iniciar_servidor_web, daemon=True).start()
    bot.run(os.environ.get("DISCORD_BOT_TOKEN"))
