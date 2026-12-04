"""Configuración del motor de Botín Gamer.

Los secretos (token del bot, feeds) llegan por variables de entorno desde
GitHub Secrets; nunca se escriben en el repositorio.
"""
import os
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
DATOS = RAIZ / "datos"
SITIO = RAIZ / "sitio"
ESTATICO = RAIZ / "estatico"

DOMINIO = "https://botingamer.es"
MARCA = "Botín Gamer"

# --- Telegram ---
TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "")
CANAL = os.environ.get("TELEGRAM_CANAL", "@BotinGamer")
CANAL_PRUEBAS = os.environ.get("TELEGRAM_CANAL_PRUEBAS", "")
# "pruebas" publica en el canal privado; "produccion" en el público; "off" no publica.
MODO = os.environ.get("MODO", "pruebas").strip().lower()

# --- Fuentes ---
TRADEDOUBLER_TOKEN = os.environ.get("TRADEDOUBLER_TOKEN", "")
# id del sitio Botín Gamer en TradeDoubler (vacío = el del feed, RetrodelNorte 3510234)
TRADEDOUBLER_SITE = os.environ.get("TRADEDOUBLER_SITE", "")
TRADEDOUBLER_FEEDS = {
    106116: "Xtralife",
}

# --- Reglas de publicación ---
ZONA = "Europe/Madrid"
HORA_INICIO = 9      # primera hora en la que se publica
HORA_FIN = 23        # a partir de esta hora no se publica
MAX_POR_PASADA = 2   # la pasada es cada 15 min -> hasta 8 posts/hora
DESCUENTO_MINIMO = 15        # % de rebaja respecto al precio de referencia
DESCUENTO_MAXIMO = 90        # por encima, casi siempre es un error del feed
PRECIO_MINIMO = 5.0          # descarta baratijas
DIAS_SIN_REPETIR = 7         # no repetir producto salvo que baje más
CADUCIDAD_COLA_HORAS = 12    # un chollo en cola más viejo que esto se descarta
MAX_EN_WEB = 600             # chollos vigentes que se muestran en la web
