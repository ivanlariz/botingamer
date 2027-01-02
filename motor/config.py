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
BOT_URL = "https://botingamer-bot.dosmediabilbao.workers.dev"  # Worker del bot (alertas y /amazon)
MARCA = "Botín Gamer"
PIXEL_META = "1195574399487349"  # conjunto de datos «Botín Gamer web»; solo en /telegram/ y con consentimiento

# Titular de la web para el aviso legal y la privacidad (LSSI art. 10).
# Datos tal como los publica Dosmedia en https://www.dosmedia.com/aviso-legal/
TITULAR = {
    "nombre": "D.M. Green 3415, S.L. (nombre comercial: Dosmedia)",
    "nif": "B48582969",
    "domicilio": "C/ Juan Garaigorta, 2, 1.º C, 48480 Arrigorriaga (Bizkaia)",
    "email": "ivan@dosmedia.com",
    "registro": "Registro Mercantil de Bizkaia, tomo BI-781, folio 176, hoja BI-10725-B",
}
LEGAL_FECHA = "6 de diciembre de 2026"

# Sorteo en curso (bases en /sorteo/). None = no hay sorteo y la página no se publica.
SORTEO = {
    "publicar": True,    # 21-dic-2026: sorteo de Navidad por invitaciones en Telegram (lógica en bot/src/index.js)
    "premio": "una tarjeta regalo digital de 50 € de Amazon.es, PlayStation Store o Nintendo eShop, a elegir por el ganador (código digital para la tienda de España)",
    "premio_corto": "tarjeta regalo de 50 € (Amazon, PlayStation o Nintendo)",
    "inicio": "21 de diciembre de 2026",
    "fin": "31 de diciembre de 2026 a las 23:59 (hora peninsular)",
    "sorteo": "1 de enero de 2027",
    "instagram": "botingamer",
    "telegram": "BotinGamer",
    "bot": "BotinGamerBot",
    "max_amigos": 10,
}

# --- Telegram ---
TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "")
CANAL = os.environ.get("TELEGRAM_CANAL", "@BotinGamer")
CANAL_PRUEBAS = os.environ.get("TELEGRAM_CANAL_PRUEBAS", "")
# canales temáticos (vacío = no se usa). El bot tiene que ser admin con permiso de publicar.
# enlaces de invitación al canal por origen (los crea el bot, ver /enlaces): /telegram/?o=<origen>
# cambia los botones «Unirme» por ese enlace para contar las altas de cada anuncio
ENLACES_TG = {"meta": "https://t.me/+eDf7Oe4Lc0dkZjY8", "google": "https://t.me/+51UePtFGjfU5NWU0"}   # «Meta ads», creado el 14-dic-2026
CANAL_RETRO = os.environ.get("TELEGRAM_CANAL_RETRO", "@BotinGamerRetro")
CANAL_SWITCH = os.environ.get("TELEGRAM_CANAL_SWITCH", "@BotinGamerSwitch")
CANAL_PC = os.environ.get("TELEGRAM_CANAL_PC", "@BotinGamerPC")
# "pruebas" publica en el canal privado; "produccion" en el público; "off" no publica.
MODO = os.environ.get("MODO", "pruebas").strip().lower()
# el workflow pone DESPLEGAR=1 cuando toca publicar la web (cada ~2 h)
DESPLEGAR = os.environ.get("DESPLEGAR", "1") == "1"

# --- Fuentes ---
TRADEDOUBLER_TOKEN = os.environ.get("TRADEDOUBLER_TOKEN", "")
# id del sitio Botín Gamer en TradeDoubler (vacío = el del feed, RetrodelNorte 3510234)
TRADEDOUBLER_SITE = os.environ.get("TRADEDOUBLER_SITE", "")
# id del feed -> (tienda, solo_gaming). Las generalistas pasan por el filtro gaming.
# Todos aceptados en TradeDoubler (dic-2026). laTostadora (ropa) no se lee.
TRADEDOUBLER_FEEDS = {
    106116: ("Xtralife", False),
    49575: ("MediaMarkt", True),
    50247: ("PCbox", True),
    51903: ("Beep", True),
    21529: ("ToysRus", True),
    258932: ("La Tienda de las Licencias", True),
}
# copia de los catálogos ya bajados (no se versiona: la conserva actions/cache entre pasadas)
COPIA_TD = RAIZ / "cache" / "tradedoubler.json.gz"
# Awin: clave de Crea-un-feed (secret AWIN_FEED_KEY) y feeds de las tiendas aprobadas (id del feed -> tienda)
AWIN_FEED_KEY = os.environ.get("AWIN_FEED_KEY", "")
AWIN_FEEDS = {
    39575: "Wakkap",   # aprobado 9-dic-2026
}

# eBay Developers (Browse API): precio y venta de las piezas de eBay de RetrodelNorte. Sin claves no se leen.
EBAY_APP_ID = os.environ.get("EBAY_APP_ID", "").strip()
EBAY_CERT_ID = os.environ.get("EBAY_CERT_ID", "").strip()

# AliExpress Affiliates (Open Platform). Sin claves, la fuente no se lee.
ALIEXPRESS_APP_KEY = os.environ.get("ALIEXPRESS_APP_KEY", "")
ALIEXPRESS_APP_SECRET = os.environ.get("ALIEXPRESS_APP_SECRET", "")
ALIEXPRESS_TRACKING_ID = os.environ.get("ALIEXPRESS_TRACKING_ID", "") or "default"
# Códigos de campaña de AliExpress (públicos, se suman a nuestro enlace de afiliado). Se sacan de la
# página de la campaña en AliExpress Portals → Centro de anuncios → Anuncio de campaña («for EU»).
# Fechas en UTC (la campaña va en hora del Pacífico). Al caducar dejan de usarse solos.
CUPONES_ALIEXPRESS = [
    # Christmas Sale 7-13 dic 2026 PT
    {"codigo": "ESCS14", "descuento": 14, "minimo": 130, "desde": "2026-12-07T08:00+00:00", "hasta": "2026-12-14T08:00+00:00"},
    {"codigo": "ESCS28", "descuento": 28, "minimo": 225, "desde": "2026-12-07T08:00+00:00", "hasta": "2026-12-14T08:00+00:00"},
    {"codigo": "ESCS50", "descuento": 50, "minimo": 460, "desde": "2026-12-07T08:00+00:00", "hasta": "2026-12-14T08:00+00:00"},
]

# Instant Gaming: código de afiliado (?igr=), el mismo que usa /ig en el bot
INSTANT_GAMING_REF = "gamer-88710b"

# Enlaces de afiliado del blog ({{ir:url|texto}}): dominio de la tienda -> programa.
# TradeDoubler (sitio 3510234, todos aceptados dic-2026)
AFILIADOS_TD = {
    "xtralife.com": 360200, "mediamarkt.es": 336358, "pcbox.com": 341632, "toysrus.es": 211811,
    "beep.es": 347347, "latiendadelaslicencias.com": 402535, "latostadora.com": 229716,
}
TD_SITIO = 3510234
# Awin (publisher 1306523): True = aprobado. Al aprobar una tienda, pásala a True y todos los
# enlaces del blog a esa tienda se convierten solos en enlaces de afiliado.
AWIN_ID = 1306523
AFILIADOS_AWIN = {
    "game.es": (131155, False), "carrefour.es": (25399, True), "todoconsolas.com": (106903, True),
    "pccomponentes.com": (20982, False), "wakkap.com": (17091, True),
}
AMAZON_TAG = "botingamer-21"

# --- Reglas de publicación ---
ZONA = "Europe/Madrid"
HORA_INICIO = 9      # primera hora en la que se publica
HORA_FIN = 24        # se publica hasta medianoche; de 0 a 9 descansa
MAX_POR_PASADA = 1   # la pasada es cada 15 min -> hasta 4 posts/hora (~56 al día)
CHOLLOS_DIA = 20     # chollos al día en el canal principal (antes 42; 2-ene-2027: muchas bajas y la mitad de vistas por post)
DESCUENTO_CON_SONIDO = 65   # en el principal, los chollos con menos rebaja llegan sin sonido (2-ene-2027)
DESCUENTO_MINIMO = 15        # % de rebaja respecto al precio de referencia
# AliExpress mide la rebaja contra su mínimo de 30 días (el «antes» legal), que rara vez baja un 15 %:
# con un 10 % entran más (14-dic-2026: es la tienda que mejor convierte)
DESCUENTO_MINIMO_ALIEXPRESS = 10
DESCUENTO_ENTRE_TIENDAS = 10  # % más barato que la tienda más barata de las demás (mismo EAN)
DESCUENTO_MAXIMO = 90        # por encima, casi siempre es un error del feed
PRECIO_MINIMO = 5.0          # descarta baratijas
# productos que no se publican (ni canal ni web): tienda -> regex del título («*» = todas las tiendas)
# tiendas que salen sin enlace de afiliado (aún no aprobadas): su post no lleva #publi
SIN_AFILIACION = set()   # aprobadas en Awin: Carrefour (10-dic-2026) y TodoConsolas (22-dic-2026)
# Orden entre tiendas (petición 10-dic-2026): primero Carrefour (afiliado ya aprobado) y al final las
# que aún no nos han aceptado en Awin. Al aprobar una, sácala de TIENDAS_SIN_APROBAR.
TIENDAS_PRIORITARIAS = {"Carrefour"}
TIENDAS_SIN_APROBAR = {"GAME", "PcComponentes"}   # Fnac nos rechazó (14-dic-2026)


def rango_tienda(tienda: str) -> int:
    """0 = prioritaria, 1 = normal, 2 = aún sin afiliación aprobada (para ordenar de menor a mayor)."""
    return 0 if tienda in TIENDAS_PRIORITARIAS else 2 if tienda in TIENDAS_SIN_APROBAR else 1
# las que más chollos dan: en el canal, como mucho 2 seguidos entre las dos si hay de otras tiendas
TIENDAS_GRANDES = {"Xtralife", "MediaMarkt"}
EXCLUIR = {"*": r"funko"}   # el usuario no quiere Funko de ninguna tienda (6-dic-2026)
DIAS_SIN_REPETIR = 7         # no repetir producto salvo que baje más
# Proxy de pago (DataImpulse): apagado el 22-dic-2026 («Déjalo sin proxy»; se acabó el saldo y piden 50 $ de
# mínimo). Las tiendas que lo usaban se intentan leer directas. Para volver a usarlo: recargar y poner True.
USAR_PROXY = False
CADUCIDAD_COLA_HORAS = 12    # un chollo en cola más viejo que esto se descarta
MAX_EN_WEB = 600             # chollos vigentes que se muestran en la web
