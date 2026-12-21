"""Genera la web estática de botingamer.es (Cloudflare Pages publica la carpeta sitio/).

Páginas:
  /                         portada: destacados + todos los chollos con filtros
  /plataforma/<slug>/       chollos de PS5, Switch 2, Xbox...
  /categoria/<slug>/        juegos, consolas, accesorios...
  /c/<slug>/                ficha de cada chollo (los posts de Telegram enlazan aquí)
  /alertas/                 cómo funcionan las alertas
  /ir/<clave>               302 al enlace de afiliado (fichero _redirects), siempre tras un clic

Datos:
  datos/actuales.json   chollos vigentes (lo escribe main.preparar)
  datos/chollos.json    chollos publicados en Telegram (su ficha se mantiene aunque caduquen)
"""
import hashlib
import html
import json
import re
import shutil
import unicodedata
from datetime import date
from urllib.parse import quote

from motor import config, gratis
from motor.detector import cargar, guardar
from motor.telegram import euros

CHOLLOS = config.DATOS / "chollos.json"
ACTUALES = config.DATOS / "actuales.json"
DISPONIBLES = config.DATOS / "disponibles.json"   # lo que las tiendas venden ahora (aunque ya no sea chollo)
CONSOLAS = config.DATOS / "consolas.json"
ARCHIVO_JUEGOS = config.DATOS / "juegos.json"   # juegos con página fija (no se borran nunca)
ARCHIVO_SECCIONES = config.DATOS / "secciones.json"  # últimos botines de cada plataforma/categoría
ARCHIVO_FICHAS = config.DATOS / "fichas.json"   # slug de cada ficha que ha existido -> adónde redirige
CAMPOS_ARCHIVO = ("clave", "slug", "titulo", "tienda", "plataforma", "precio", "descuento", "imagen", "visto")
MESES_LARGOS = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto",
                "septiembre", "octubre", "noviembre", "diciembre"]
MAX_CHOLLOS = 600
E = html.escape
BOT = "BotinGamerBot"
CANAL = "BotinGamer"
REDES = [("Instagram", "https://www.instagram.com/botingamer/"),
         ("TikTok", "https://www.tiktok.com/@botingamer.es"),
         ("YouTube", "https://www.youtube.com/channel/UCz1lVz67t2X3bef5luyKoxA"),
         ("Facebook", "https://www.facebook.com/profile.php?id=61596941713357")]
ICONOS = {  # trazos sencillos en currentColor
    "Instagram": '<svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="2"><rect x="3" y="3" width="18" height="18" rx="5"/><circle cx="12" cy="12" r="4"/><circle cx="17.5" cy="6.5" r="1" fill="currentColor"/></svg>',
    "TikTok": '<svg viewBox="0 0 24 24" width="20" height="20" fill="currentColor"><path d="M16.5 3c.4 2.3 1.8 3.8 4 4v3.2c-1.5 0-2.8-.4-4-1.2v6.3a5.8 5.8 0 1 1-5.8-5.8c.3 0 .6 0 .9.1v3.3a2.6 2.6 0 1 0 1.7 2.4V3h3.2z"/></svg>',
    "YouTube": '<svg viewBox="0 0 24 24" width="20" height="20" fill="currentColor"><path d="M22 8.2c-.2-1.6-1-2.6-2.6-2.8C17.2 5.1 12 5.1 12 5.1s-5.2 0-7.4.3C3 5.6 2.2 6.6 2 8.2 1.8 9.6 1.8 12 1.8 12s0 2.4.2 3.8c.2 1.6 1 2.6 2.6 2.8 2.2.3 7.4.3 7.4.3s5.2 0 7.4-.3c1.6-.2 2.4-1.2 2.6-2.8.2-1.4.2-3.8.2-3.8s0-2.4-.2-3.8zM10 15.2V8.8l5.4 3.2L10 15.2z"/></svg>',
    "Facebook": '<svg viewBox="0 0 24 24" width="20" height="20" fill="currentColor"><path d="M14 8.5V6.8c0-.8.5-1 1-1h2.3V2.1L14.1 2C10.8 2 10 4.5 10 6.1v2.4H7.6v3.8H10V22h4v-9.7h3l.4-3.8H14z"/></svg>',
}
REDES_ICONOS = "".join(f'<a class="red" href="{u}" rel="noopener" target="_blank" aria-label="Botín Gamer en {n}" title="{n}">{ICONOS[n]}</a>' for n, u in REDES)
REDES_HTML = " · ".join(f'<a href="{u}" rel="noopener" target="_blank">{n}</a>' for n, u in REDES)

PLATAFORMAS = [  # (slug, nombre corto, nombre largo)
    ("ps5", "PS5", "PlayStation 5"),
    ("ps4", "PS4", "PlayStation 4"),
    ("switch-2", "Switch 2", "Nintendo Switch 2"),
    ("switch", "Switch", "Nintendo Switch"),
    ("xbox", "Xbox", "Xbox Series y Xbox One"),
    ("pc", "PC", "PC"),
    ("retro", "Retro", "consolas y juegos retro"),
]
CATEGORIAS = [  # (slug, nombre, texto)
    ("juegos", "Juegos", "videojuegos en formato físico"),
    ("consolas", "Consolas", "consolas y packs"),
    ("accesorios", "Accesorios", "mandos, auriculares, volantes y más"),
    ("merchandising", "Merchandising", "figuras, ropa y coleccionables"),
    ("juegos-de-mesa", "Juegos de mesa", "juegos de mesa y cartas"),
]
MESES = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"]


# ---------- datos ----------

def registrar(chollo: dict):
    """Guarda un chollo publicado en Telegram para que su ficha no desaparezca."""
    lista = [c for c in cargar(CHOLLOS, []) if c["clave"] != chollo["clave"]]
    from motor.detector import ahora
    from zoneinfo import ZoneInfo
    d = {k: v for k, v in chollo.items() if k != "historial"}
    d.setdefault("publicado", ahora().astimezone(ZoneInfo(config.ZONA)).isoformat())
    lista.insert(0, d)
    guardar(CHOLLOS, lista[:MAX_CHOLLOS])


# Retro: lo que no trae plataforma moderna pero suena a clásico (My Arcade, Atari, mandos de N64…)
RETRO_TITULO = re.compile(
    r"\b(retro|suparetron|retron|anbernic|miyoo|retroid|powkiddy|trimui|8bitdo|retrotink|euroconector|scart|"
    r"nes|snes|super nintendo|famicom|mega ?drive|sega genesis|master system|game ?boy|game gear|nintendo 64|n64|"
    r"atari|neo ?geo|dreamcast|sega saturn|psx|ps1|playstation classic|mini consola|commodore|c64|amiga|"
    r"zx spectrum|the spectrum|amstrad|evercade|polymega|analogue pocket|my arcade|recreativa|bartop)\b", re.I)
NO_RETRO = re.compile(r"bolso|mochila|ri[ñn]onera|libro|lego|camiseta|sudadera|taza|peluche|retroilumin", re.I)


def plat_slug(c: dict) -> str:
    p = (c.get("plataforma") or "").lower()
    if p.startswith("xbox"):
        return "xbox"
    s = {"ps5": "ps5", "ps4": "ps4", "switch 2": "switch-2", "switch": "switch", "pc": "pc", "retro": "retro"}.get(p, "")
    if not s and RETRO_TITULO.search(c.get("titulo", "")) and not NO_RETRO.search(c.get("titulo", "")):
        return "retro"
    return s


# Subpáginas de Retro: /plataforma/retro/<sub>/
_PORTATIL = re.compile(r"port[aá]til|pocket|anbernic|miyoo|retroid|powkiddy|trimui|handheld|\brg ?\d|game ?boy", re.I)
_MANDO = re.compile(r"mando|8bitdo|controller|joystick|arcade stick|cable|euroconector|scart|adaptador|retrotink|hdmi|cargador|funda", re.I)


def retro_tipo(c: dict) -> str:
    t = c.get("titulo", "")
    if cat_slug(c) == "juegos" or re.search(r"cartucho", t, re.I):
        return "juegos"
    if _PORTATIL.search(t):
        return "portatiles"
    if (_MANDO.search(t) and not re.search(r"consola", t, re.I)) or cat_slug(c) == "accesorios":
        return "mandos"
    return "mini-consolas"


def cat_slug(c: dict) -> str:
    cat = (c.get("categoria") or "").lower()
    if cat.startswith("juegos de mesa"):
        return "juegos-de-mesa"
    if cat.startswith("juego"):
        return "juegos"
    if cat.startswith("consola"):
        return "consolas"
    if cat.startswith("accesorio"):
        return "accesorios"
    if cat.startswith("catálogo") or "merchand" in cat or "figura" in cat:
        return "merchandising"
    return ""


def nombre_plat(slug):
    return next((n for s, n, _ in PLATAFORMAS if s == slug), "")


def nombre_cat(slug):
    return next((n for s, n, _ in CATEGORIAS if s == slug), "")


def ld_json(datos) -> str:
    return f'<script type="application/ld+json">{json.dumps(datos, ensure_ascii=False)}</script>'


def migas_ld(pasos: list[tuple[str, str]]) -> str:
    """Migas de pan para Google: [(nombre, ruta), ...] empezando por Inicio."""
    return ld_json({"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
        {"@type": "ListItem", "position": i + 1, "name": n, "item": config.DOMINIO + r} for i, (n, r) in enumerate(pasos)]})


def faq_ld(preguntas: list[tuple[str, str]]) -> str:
    return ld_json({"@context": "https://schema.org", "@type": "FAQPage", "mainEntity": [
        {"@type": "Question", "name": p, "acceptedAnswer": {"@type": "Answer", "text": r}} for p, r in preguntas]})


def faq_html(preguntas: list[tuple[str, str]]) -> str:
    items = "".join(f"<details><summary>{E(p)}</summary><p>{E(r)}</p></details>" for p, r in preguntas)
    return f'<section class="faq texto"><h2>Preguntas frecuentes</h2>{items}</section>{faq_ld(preguntas)}'


def titulo_unico(c: dict) -> str:
    """Título de la ficha con plataforma y tienda, para que dos fichas del mismo juego no se pisen en Google."""
    t, plat = c["titulo"], (c.get("plataforma") or "").strip()
    if plat and plat.lower().split()[0] not in t.lower():
        t += f" {plat}"
    return f"{t} en {c['tienda']} a {euros(c['precio'])} (-{c['descuento']}%)"


# ---------- juegos: una página por juego que junta todas sus ofertas ----------
_RUIDO = re.compile(
    r"\((?:[^)]*)\)|\[(?:[^\]]*)\]|\b(?:nintendo switch 2|nintendo switch|switch 2|switch|ps5|ps4|playstation ?[45]"
    r"|xbox series x\|s|xbox series x|xbox series|xbox one|xbox|pc|mac|steam|epic games|ea app|ubisoft connect"
    r"|rockstar|gog|microsoft store|playstation store|nintendo eshop|c[oó]digo de descarga)\b", re.I)
# un trozo tras « - » que solo dice región («Europe & US & Canada») también es ruido
_REGION = re.compile(r"\b(?:europe|eu|us|uk|canada|world|global|row)\b", re.I)


# ediciones y packs van a la página del juego base (lo que la gente busca en Google)
_EDICION = re.compile(r"\s*\+.*$|[\s:\-–]*\b(?:edici[oó]n|edition|deluxe|ultimate|goty|game of the year|gold|complete|completa"
                      r"|coleccionista|collector'?s|limitada|day one|launch|cross-gen|season pass|pase de temporada)\b.*$", re.I)


def nombre_juego(titulo: str) -> str:
    """«Grand Theft Auto VI - XBOX Series X|S» -> «Grand Theft Auto VI»."""
    partes = [p for p in re.split(r"\s+[-–|]\s+", titulo) if p.strip()]
    base = partes[0]
    # lo que va tras « - » solo se queda si no es plataforma/tienda (p. ej. «Destiny 2: La Forma Final»)
    for p in partes[1:]:
        if _REGION.sub("", _RUIDO.sub("", p)).strip(" &,+/"):
            base += " - " + p
        else:
            break
    base = _RUIDO.sub("", base)
    base = _EDICION.sub("", base)
    base = re.sub(r"\s{2,}", " ", base).strip(" -–:,&+/")
    return base


def slug_juego(nombre: str) -> str:
    t = unicodedata.normalize("NFKD", nombre).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", t.lower()).strip("-")[:70]


_NO_ES_JUEGO = re.compile(r"consola|port[aá]til|anbernic|trimui|retroid|miyoo|powkiddy|8bitdo|mando|controlador|"
                          r"funda|carcasa|protector|clip|pantalla|bater[ií]a|cable|adaptador|soporte|estuche|bolsa|"
                          r"auricular|cargador|tarjeta|memoria", re.I)


def es_juego(c: dict) -> bool:
    return cat_slug(c) == "juegos" or c.get("tienda") == "Instant Gaming"


def fecha_corta(dia: str) -> str:
    d = date.fromisoformat(dia[:10])
    return f"{d.day} {MESES[d.month - 1]}"


# ---------- plantilla ----------

def menu() -> str:
    plats = "".join(f'<a href="/plataforma/{s}/">{n}</a>' for s, n, _ in PLATAFORMAS)
    return f"""<header class="cab"><div class="ancho cab-fila">
<a class="logo" href="/" aria-label="Botín Gamer, inicio"><img class="logo-img" src="/img/logo.svg" alt="" width="38" height="38">Botín<b>Gamer</b></a>
<form class="buscador" action="/" method="get" role="search"><input type="search" name="q" placeholder="Busca un juego, consola o accesorio…" aria-label="Buscar"></form>
<nav class="cab-acciones"><span class="redes-cab">{REDES_ICONOS}</span><a class="btn-alerta" href="/alertas/">🔔 Alertas</a><a class="btn-tg" href="https://t.me/{CANAL}">Telegram</a></nav>
</div><nav class="ancho plataformas" aria-label="Menú">{plats}<span class="sep"></span><a class="menu-stock" href="/stock-ps5/">📦 Stock PS5</a><a href="/precios/">Precios hoy</a><a href="/mejores-chollos-semana/">Top semana</a><a href="/juegos-gratis/">Gratis</a><a class="menu-oro" href="/blog/">Blog</a></nav></header>"""


def pie() -> str:
    plats = "".join(f'<li><a href="/plataforma/{s}/">Chollos {n}</a></li>' for s, n, _ in PLATAFORMAS)
    cats = "".join(f'<li><a href="/categoria/{s}/">{n}</a></li>' for s, n, _ in CATEGORIAS)
    return f"""<footer class="pie"><div class="ancho pie-cols">
<div><a class="logo" href="/"><img class="logo-img" src="/img/logo.svg" alt="" width="38" height="38">Botín<b>Gamer</b></a>
<p>Cazamos ofertas de videojuegos, consolas y accesorios en tiendas españolas y las revisamos cada 15 minutos.</p>
<p><a class="btn-tg" href="https://t.me/{CANAL}">Únete al canal de Telegram</a></p>
<p class="redes">Síguenos:</p><p class="redes-pie">{REDES_ICONOS}</p></div>
<div><h3>Plataformas</h3><ul>{plats}</ul></div>
<div><h3>Categorías</h3><ul>{cats}</ul></div>
<div><h3>Botín Gamer</h3><ul><li><a href="/alertas/">Alertas de precio</a></li><li><a href="/precios/">Precio de consolas hoy</a></li><li><a href="/stock-ps5/">¿Hay stock de PS5?</a></li><li><a href="/juegos-gratis/">Juegos gratis hoy</a></li><li><a href="/mejores-chollos-semana/">Mejores chollos de la semana</a></li><li><a href="/blog/">Blog</a></li><li><a href="https://t.me/{CANAL}">Canal de Telegram</a></li>
<li><a href="https://t.me/BotinGamerRetro">Canal retro</a></li><li><a href="https://t.me/BotinGamerSwitch">Canal Switch</a></li><li><a href="https://t.me/BotinGamerPC">Canal PC</a></li><li><a href="/afiliacion/">Cómo nos financiamos</a></li></ul></div>
</div><div class="ancho pie-legal">Los enlaces son de afiliado: si compras a través de ellos podemos recibir una comisión, sin coste extra para ti. Los precios pueden cambiar en cualquier momento; manda el de la tienda.<br><a href="/aviso-legal/">Aviso legal</a> · <a href="/privacidad/">Privacidad</a> · <a href="/terminos/">Términos</a> · <a href="/cookies/">Cookies</a></div></footer>"""


def _version(nombre: str) -> str:
    """Huella corta del fichero estático: si cambia, el navegador descarga la versión nueva."""
    return hashlib.sha1((config.ESTATICO / nombre).read_bytes()).hexdigest()[:8]


def pagina(titulo, cuerpo, desc="", canonica="/", extra_head="", imagen="") -> str:
    desc = desc or "Chollos de videojuegos, consolas y accesorios gaming revisados cada 15 minutos. Mínimos históricos, alertas de precio y canal de Telegram."
    og_img = f'<meta property="og:image" content="{E(imagen or config.DOMINIO + "/img/logo-512.png")}">'
    return f"""<!DOCTYPE html>
<html lang="es"><head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="verification" content="fc161bc869868a50b45303498f113a66">
<title>{E(titulo)}</title>
<meta name="description" content="{E(desc)}">
<link rel="canonical" href="{config.DOMINIO}{canonica}">
<meta property="og:title" content="{E(titulo)}"><meta property="og:description" content="{E(desc)}">
<meta property="og:url" content="{config.DOMINIO}{canonica}"><meta property="og:site_name" content="{config.MARCA}">{og_img}
<link rel="icon" href="/favicon.svg" type="image/svg+xml">
<link rel="icon" href="/img/favicon-32.png" sizes="32x32" type="image/png">
<link rel="apple-touch-icon" href="/img/apple-touch-icon.png">
<link rel="stylesheet" href="/estilo.css?v={_version("estilo.css")}">{extra_head}
</head><body>
{menu()}
<main>{cuerpo}</main>
{pie()}
<script>var BG_ENL={json.dumps(getattr(config, "ENLACES_TG", {}))};</script>
<script src="/app.js?v={_version("app.js")}" defer></script>
</body></html>
"""


# ---------- textos SEO de plataformas y categorías: intro + preguntas frecuentes ----------
TEXTOS = {
    "ps5": ("Juegos de PS5, mandos DualSense, auriculares y la propia consola con descuento en tiendas españolas como Xtralife, MediaMarkt o Instant Gaming. Solo publicamos rebajas reales: comparamos con el precio anterior y con otras tiendas.", [
        ("¿Cuándo bajan de precio los juegos de PS5?", "Los mayores descuentos llegan en Black Friday, en las rebajas de enero y verano y en las Days of Play de junio. Muchos juegos bajan además a los pocos meses de salir. Con una alerta de precio te avisamos en cuanto bajen."),
        ("¿Es mejor comprar el juego en físico o en digital?", "El formato físico se puede revender y suele bajar antes de precio en tiendas como Xtralife o MediaMarkt. Las claves digitales de tiendas como Instant Gaming a veces son aún más baratas, pero no se pueden revender."),
        ("¿Cómo sé si una oferta de PS5 es buena?", "En cada ficha ves el precio anterior, cuánto ahorras y, si lo seguimos desde hace tiempo, el historial de precio con su mínimo."),
    ]),
    "ps4": ("Ofertas de juegos y accesorios de PS4, muchos de ellos también compatibles con PS5. Revisamos los precios cada 15 minutos.", [
        ("¿Los juegos de PS4 funcionan en PS5?", "Casi todos los juegos de PS4 funcionan en PS5, y muchos tienen actualización gratuita a la versión de PS5. Revisa la ficha de cada juego en la tienda."),
        ("¿Dónde están los juegos de PS4 más baratos?", "Las versiones físicas de PS4 suelen ser de los juegos más baratos del mercado. Aquí publicamos los que bajan de precio en tiendas españolas."),
    ]),
    "switch-2": ("Chollos de Nintendo Switch 2: juegos, mandos, fundas y la consola. Los juegos de Nintendo bajan poco, así que avisamos en cuanto aparece una rebaja de verdad.", [
        ("¿Bajan de precio los juegos de Switch 2?", "Los juegos de Nintendo bajan menos y más despacio que los de otras plataformas, por eso merece la pena aprovechar cada rebaja. Crea una alerta y te avisamos."),
        ("¿Los juegos de Switch funcionan en Switch 2?", "La mayoría de juegos de Switch funcionan en Switch 2, y algunos tienen mejoras o ediciones Nintendo Switch 2 Edition."),
    ]),
    "switch": ("Ofertas de Nintendo Switch: juegos físicos, mandos Pro, Joy-Con, amiibo y accesorios con descuento real en tiendas españolas.", [
        ("¿Cuándo hay ofertas de juegos de Nintendo Switch?", "Las mejores suelen llegar en Black Friday, Navidad y rebajas. Los juegos físicos de terceros bajan bastante más que los de Nintendo."),
        ("¿Sirven los juegos de Switch en Switch 2?", "Sí, la gran mayoría de juegos de Nintendo Switch funcionan también en Switch 2."),
    ]),
    "xbox": ("Chollos de Xbox Series X|S y Xbox One: juegos físicos, claves digitales, mandos y accesorios. Revisamos los precios cada 15 minutos.", [
        ("¿Funcionan los juegos de Xbox One en Xbox Series?", "Sí, Xbox Series X|S es compatible con casi todo el catálogo de Xbox One, y muchos juegos tienen versión mejorada gratis (Smart Delivery)."),
        ("¿Son fiables las claves de Xbox de Instant Gaming?", "Instant Gaming es una tienda europea que vende claves oficiales. Fíjate en la región de la clave en la ficha de la tienda antes de comprar."),
    ]),
    "pc": ("Ofertas de juegos de PC (claves de Steam, EA App, Ubisoft y más) y periféricos gaming: ratones, teclados, auriculares y monitores.", [
        ("¿Dónde comprar juegos de PC más baratos?", "Las tiendas de claves como Instant Gaming suelen vender por debajo del precio de Steam. Aquí publicamos las rebajas más fuertes de cada día."),
        ("¿Qué es una clave de Steam?", "Es un código que activas en tu cuenta de Steam para añadir el juego a tu biblioteca, igual que si lo compraras en Steam."),
    ]),
    "retro": ("Consolas retro portátiles (Anbernic, Miyoo, Retroid…), mandos 8BitDo, mini consolas y accesorios para jugar a lo clásico.", [
        ("¿Qué consola retro portátil comprar?", "Depende de hasta qué sistemas quieras emular: las de gama de entrada van bien hasta PlayStation 1, y las más potentes llegan a PSP, Dreamcast o incluso GameCube."),
        ("¿Dónde están más baratas las consolas retro?", "AliExpress suele tener los mejores precios en portátiles retro, sobre todo con cupones. Publicamos los que vemos con descuento."),
    ]),
    "juegos": ("Videojuegos con descuento para PS5, PS4, Switch, Xbox y PC, en formato físico y digital. Publicamos solo las rebajas reales.", [
        ("¿Cómo sé si un juego está a su precio más bajo?", "En cada ficha ves el historial de precio desde que lo seguimos, y en la página de cada juego el precio más bajo que hemos visto en todas las tiendas."),
    ]),
    "consolas": ("Consolas y packs con descuento: PS5, Nintendo Switch 2, Xbox Series y Steam Deck. Mira también el comparador de precios de consolas.", [
        ("¿Cuándo es mejor comprar una consola?", "Las bajadas más fuertes llegan en Black Friday y en los packs de Navidad. Puedes crear una alerta para la consola que buscas."),
    ]),
    "accesorios": ("Mandos, auriculares, volantes, cargadores, fundas y todo tipo de accesorios gaming con descuento.", []),
    "merchandising": ("Figuras, ropa, peluches y coleccionables de tus juegos favoritos, con descuento.", []),
    "juegos-de-mesa": ("Juegos de mesa y de cartas con descuento en tiendas españolas.", []),
}

# ---------- SEO a fondo de las páginas principales (título, H1, guía y FAQ propias) ----------
SEO = {
    "ps5": {
        "title": "Ofertas PS5 hoy: juegos, mandos DualSense y consola rebajados | Botín Gamer",
        "h1": "Ofertas PS5: juegos, mandos y consola con descuento",
        "desc": "Chollos de PS5 revisados cada 15 minutos: juegos físicos y digitales, mandos DualSense, auriculares y la consola con rebaja real en Xtralife, MediaMarkt, Instant Gaming y más.",
        "guia": """<h2>Cómo ahorrar en juegos de PS5</h2>
<p>Los juegos de PS5 de lanzamiento salen a unos 70-80 €, pero la mayoría baja a 30-40 € en pocos meses. Las versiones físicas de tiendas como Xtralife, MediaMarkt o PCbox suelen ser las primeras en bajar, y además se pueden revender o prestar. Las claves digitales de tiendas como Instant Gaming dan a veces el precio más bajo, sobre todo en juegos con algunos años.</p>
<h2>Mandos, auriculares y accesorios</h2>
<p>El DualSense baja con frecuencia de su precio oficial, sobre todo en colores especiales y en packs. En auriculares, el Pulse 3D y los modelos de otras marcas compatibles con el audio 3D de PS5 son los que más rebajas tienen. Mira también las bases de carga, los SSD compatibles para ampliar memoria y los volantes.</p>
<h2>Cuándo comprar</h2>
<p>Las rebajas más fuertes llegan en el Black Friday, las Days of Play de junio, las rebajas de enero y verano y la vuelta al cole. Si buscas algo concreto, <a href="/alertas/">crea una alerta</a> y el bot te avisa por Telegram en cuanto baje; en cada ficha tienes además el historial de precio para saber si es buen momento.</p>""",
    },
    "ps4": {
        "title": "Ofertas PS4 hoy: juegos baratos y accesorios | Botín Gamer",
        "h1": "Ofertas PS4: juegos y accesorios con descuento",
        "desc": "Juegos de PS4 a precio de saldo y accesorios con descuento real, revisados cada 15 minutos. Muchos funcionan también en PS5.",
        "guia": """<h2>Por qué merece la pena comprar juegos de PS4</h2>
<p>El catálogo de PS4 es enorme y está en su mejor momento de precio: muchos juegos físicos se encuentran por menos de 20 €. Casi todos funcionan en PS5, y bastantes tienen actualización gratuita a la versión de PS5, así que pueden ser la forma más barata de jugar a un título en la consola nueva.</p>
<h2>Qué revisar antes de comprar</h2>
<p>Comprueba si el juego tiene actualización gratuita a PS5 o si la versión de PS5 se vende aparte. En las ediciones de importación, mira el idioma: la ficha de la tienda indica si trae textos en castellano.</p>""",
    },
    "switch-2": {
        "title": "Ofertas Nintendo Switch 2 hoy: juegos, mandos y consola | Botín Gamer",
        "h1": "Ofertas Nintendo Switch 2: juegos, mandos y accesorios",
        "desc": "Chollos de Nintendo Switch 2: juegos con descuento, mandos Pro, Joy-Con 2, fundas y la consola en packs. Avisamos en cuanto aparece una rebaja de verdad.",
        "guia": """<h2>Cómo encontrar juegos de Switch 2 baratos</h2>
<p>Los juegos de Nintendo bajan menos y más despacio que en otras plataformas, por eso cada rebaja cuenta. Los juegos de otras compañías y las ediciones físicas de tiendas españolas son los que primero bajan. La mayoría de juegos de Switch funcionan en Switch 2, así que muchos chollos de <a href="/plataforma/switch/">Switch</a> te sirven también.</p>
<h2>Accesorios imprescindibles</h2>
<p>Una funda rígida, un protector de pantalla, una tarjeta microSD Express para ampliar memoria y un mando Pro son las compras más habituales. Revisa siempre que el accesorio sea compatible con Switch 2, porque algunos de Switch no encajan.</p>
<p>Todos los chollos de Switch y Switch 2, sin nada más, en nuestro canal <a href="https://t.me/BotinGamerSwitch">@BotinGamerSwitch</a>.</p>""",
    },
    "switch": {
        "title": "Ofertas Nintendo Switch hoy: juegos, Joy-Con y amiibo | Botín Gamer",
        "h1": "Ofertas Nintendo Switch: juegos, mandos y accesorios",
        "desc": "Chollos de Nintendo Switch revisados cada 15 minutos: juegos físicos, mandos Pro, Joy-Con, amiibo y accesorios con descuento real.",
        "guia": """<h2>Los mejores momentos para comprar juegos de Switch</h2>
<p>Los juegos de Nintendo rara vez bajan mucho, pero en Black Friday, Navidad y rebajas aparecen descuentos del 15-30 %. Los de otras compañías bajan bastante más. Los juegos físicos se pueden revender y siguen funcionando en <a href="/plataforma/switch-2/">Switch 2</a>, así que comprar en físico es una buena inversión.</p>
<h2>Accesorios y amiibo</h2>
<p>Los Joy-Con y el mando Pro bajan en packs y colores especiales. Los amiibo y las fundas tienen descuentos frecuentes en tiendas como Xtralife y ToysRus.</p>
<p>¿Solo te interesa Nintendo? Tenemos un canal solo de Switch y Switch 2: <a href="https://t.me/BotinGamerSwitch">@BotinGamerSwitch</a>.</p>""",
    },
    "xbox": {
        "title": "Ofertas Xbox Series X|S y Xbox One hoy: juegos y mandos | Botín Gamer",
        "h1": "Ofertas Xbox: juegos, claves y mandos con descuento",
        "desc": "Chollos de Xbox Series X|S y Xbox One: juegos físicos, claves digitales, mandos y accesorios con rebaja real, revisados cada 15 minutos.",
        "guia": """<h2>Juegos de Xbox más baratos</h2>
<p>En Xbox las claves digitales son muy competitivas: tiendas como Instant Gaming venden muchos juegos muy por debajo de la tienda oficial. Xbox Series X|S ejecuta casi todo el catálogo de Xbox One, y con Smart Delivery muchos juegos se actualizan gratis a la versión nueva.</p>
<h2>Qué mirar en una clave</h2>
<p>Comprueba la región de la clave (Europa o global) y si es para Xbox One, Series X|S o ambas, y también PC si es «Play Anywhere». La ficha de cada tienda lo indica.</p>""",
    },
    "pc": {
        "title": "Ofertas juegos PC hoy: claves de Steam baratas y periféricos | Botín Gamer",
        "h1": "Ofertas PC: claves de juegos y periféricos gaming",
        "desc": "Claves de Steam, EA App y Ubisoft baratas y periféricos gaming (ratones, teclados, auriculares) con descuento real, revisados cada 15 minutos.",
        "guia": """<h2>Claves de PC baratas</h2>
<p>Las tiendas de claves como Instant Gaming venden juegos de PC muy por debajo de su precio en Steam, sobre todo lanzamientos recientes y juegos de algunos años. La clave se activa en tu cuenta de Steam, EA App o Ubisoft Connect, y el juego queda en tu biblioteca para siempre.</p>
<h2>Periféricos gaming</h2>
<p>Ratones, teclados mecánicos, auriculares y alfombrillas tienen rebajas constantes. Antes de comprar, fíjate en el tipo de interruptor del teclado, el peso y el sensor del ratón y si los auriculares son inalámbricos.</p>
<p>Solo PC, periféricos y juegos digitales en nuestro canal <a href="https://t.me/BotinGamerPC">@BotinGamerPC</a>.</p>""",
    },
    "juegos": {
        "title": "Videojuegos en oferta hoy: PS5, Switch, Xbox y PC | Botín Gamer",
        "h1": "Videojuegos en oferta: físico y digital",
        "desc": "Videojuegos con descuento para PS5, PS4, Switch, Switch 2, Xbox y PC. Juegos físicos y claves digitales con rebaja real y precio más bajo visto.",
    },
    "consolas": {
        "title": "Consolas en oferta hoy: PS5, Switch 2, Xbox y retro | Botín Gamer",
        "h1": "Consolas en oferta",
        "desc": "Consolas y packs con descuento: PS5, Nintendo Switch 2, Xbox Series y consolas retro. Compara además el precio de cada consola en las tiendas españolas.",
    },
    "accesorios": {
        "title": "Accesorios gaming en oferta: mandos, auriculares y más | Botín Gamer",
        "h1": "Accesorios gaming en oferta",
        "desc": "Mandos, auriculares, volantes, fundas, cargadores y accesorios gaming con descuento real para PS5, Switch, Xbox y PC.",
        "faq": [
            ("¿Qué accesorios de consola bajan más de precio?", "Los mandos en colores especiales, los auriculares y las fundas son los que más descuentos tienen. Los mandos oficiales bajan sobre todo en Black Friday y en packs."),
            ("¿Son fiables los mandos de otras marcas?", "Marcas conocidas como 8BitDo, PowerA, Nacon o Hori fabrican mandos con licencia oficial que funcionan bien y suelen costar menos que los oficiales."),
        ],
    },
    "merchandising": {
        "title": "Merchandising gamer en oferta: figuras, ropa y coleccionables | Botín Gamer",
        "h1": "Merchandising gamer en oferta",
        "desc": "Figuras, Funko Pop, ropa, peluches y coleccionables de tus videojuegos favoritos con descuento.",
        "faq": [
            ("¿Dónde comprar merchandising de videojuegos barato?", "Tiendas como Xtralife y La Tienda de las Licencias tienen rebajas frecuentes en figuras, Funko y ropa. Publicamos las que bajan de verdad."),
        ],
    },
    "retro": {
        "title": "Consolas retro en oferta: portátiles, mini consolas y mandos | Botín Gamer",
        "h1": "Consolas retro en oferta: portátiles, mini consolas y mandos",
        "desc": "Ofertas de consolas retro portátiles (Anbernic, Miyoo, Retroid), mini consolas Atari y My Arcade, mandos 8BitDo y juegos clásicos. Precios revisados cada 15 minutos.",
        "texto": "Consolas retro portátiles como Anbernic, Miyoo o Retroid, mini consolas de Atari, My Arcade o Sega, mandos 8BitDo y juegos clásicos con descuento en tiendas españolas y en AliExpress. Revisamos los precios cada 15 minutos y solo publicamos rebajas de verdad.",
        "guia": """<h2>Cómo elegir una consola retro</h2>
<p>Hay tres grandes tipos de consola retro, y cada una encaja con un tipo de jugador:</p>
<ul>
<li><b>Portátiles de emulación</b> (Anbernic, Miyoo, Retroid, TrimUI, Powkiddy): pantalla y batería propias. Las de entrada mueven bien hasta PlayStation 1; las de gama media llegan a PSP, Nintendo DS y Dreamcast, y las más potentes, con Android, se atreven con GameCube o PS2. Son las que más bajan de precio en AliExpress, sobre todo con cupón.</li>
<li><b>Mini consolas y consolas «plug &amp; play»</b> (Atari 2600+, My Arcade, The Spectrum, Evercade…): se conectan a la tele o traen pantalla y llevan juegos oficiales incluidos. Son el regalo retro clásico y bajan mucho en Black Friday y rebajas.</li>
<li><b>Hardware para tus consolas originales</b>: mandos 8BitDo, réplicas de mandos de Nintendo 64 o Super Nintendo, cables euroconector RGB y escaladores para conectar la consola de siempre a una tele moderna.</li>
</ul>
<h2>Qué mirar antes de comprar</h2>
<ul>
<li><b>Hasta qué sistema emula.</b> Es lo que más marca el precio: no pagues de más por potencia que no vas a usar si solo juegas a 8 y 16 bits.</li>
<li><b>Pantalla.</b> Las 4:3 son ideales para consolas clásicas; las panorámicas, para PSP y sistemas posteriores.</li>
<li><b>Controles.</b> Si vas a jugar a PlayStation o Nintendo 64 te harán falta dos palancas analógicas.</li>
<li><b>Juegos.</b> Las mini consolas oficiales traen juegos con licencia. En las portátiles de emulación debes usar copias de seguridad de juegos que tengas.</li>
</ul>
<h2>Cuándo bajan de precio</h2>
<p>Las portátiles retro de AliExpress caen sobre todo en el 11.11, el Black Friday y las campañas de aniversario de marzo, casi siempre con cupones que se suman al descuento. Las mini consolas de tiendas españolas bajan en Black Friday, Navidad y rebajas de enero. Si buscas un modelo concreto, <a href="/alertas/">crea una alerta</a> y te avisamos por Telegram en cuanto baje. También tenemos un canal solo de retro: <a href="https://t.me/BotinGamerRetro">@BotinGamerRetro</a>.</p>""",
        "faq": [
            ("¿Qué consola retro portátil comprar?", "Depende de hasta qué sistemas quieras emular: las de gama de entrada (Miyoo Mini, Anbernic RG35XX) van bien hasta PlayStation 1; las de gama media llegan a PSP y Dreamcast, y las más potentes, con Android (Retroid Pocket, Anbernic de gama alta), llegan a GameCube o PS2."),
            ("¿Dónde están más baratas las consolas retro?", "Las portátiles de emulación suelen estar más baratas en AliExpress, sobre todo con cupones en el 11.11 y en Black Friday. Las mini consolas oficiales (Atari, My Arcade, The Spectrum) se encuentran a buen precio en tiendas españolas como MediaMarkt o Xtralife."),
            ("¿Es legal una consola retro?", "Sí, las consolas son legales. Las mini consolas oficiales traen juegos con licencia; en las portátiles de emulación lo legal es usar copias de seguridad de juegos que ya tienes."),
            ("¿Qué mando sirve para jugar a juegos retro?", "Los mandos 8BitDo son los más populares: imitan a los de NES, Super Nintendo o Mega Drive y funcionan en PC, Switch, móvil y muchas portátiles retro."),
            ("¿Cómo conecto una consola antigua a una tele moderna?", "Lo más sencillo es un cable HDMI específico para tu consola; para la mejor imagen, un cable euroconector RGB con un escalador como RetroTINK."),
            ("¿Cada cuánto se actualizan estas ofertas?", "Revisamos los precios cada 15 minutos. Las ofertas que caducan desaparecen de la lista, pero abajo dejamos las últimas que hemos visto como referencia de precio."),
        ],
    },
}

# Subpáginas: plataforma -> (función que da el tipo, [(slug, nombre, seo)])
SUBPAGINAS = {
    "retro": (retro_tipo, [
        ("portatiles", "Consolas retro portátiles", {
            "title": "Consolas retro portátiles en oferta: Anbernic, Miyoo, Retroid | Botín Gamer",
            "h1": "Consolas retro portátiles en oferta",
            "desc": "Ofertas de consolas retro portátiles Anbernic, Miyoo, Retroid, TrimUI y My Arcade. Te avisamos cuando bajan de precio.",
            "texto": "Portátiles de emulación como Anbernic, Miyoo Mini, Retroid Pocket o TrimUI, y portátiles con juegos incluidos de My Arcade, con descuento. Revisamos los precios cada 15 minutos.",
            "faq": [
                ("¿Cuál es la mejor consola retro portátil calidad-precio?", "Para empezar, las Miyoo Mini y las Anbernic RG35XX son las más recomendadas: baratas y muy capaces hasta PlayStation 1. Si quieres PSP, Dreamcast o GameCube, mira las Retroid Pocket o las Anbernic con Android."),
                ("¿Cuándo bajan de precio las Anbernic y Miyoo?", "Sobre todo en el 11.11 y el Black Friday de AliExpress, con cupones que se suman al descuento. Crea una alerta y te avisamos."),
            ]}),
        ("mini-consolas", "Mini consolas retro", {
            "title": "Mini consolas retro en oferta: Atari, My Arcade, Spectrum | Botín Gamer",
            "h1": "Mini consolas retro en oferta",
            "desc": "Mini consolas y consolas retro plug & play con juegos incluidos (Atari, My Arcade, The Spectrum, Evercade) con descuento real.",
            "texto": "Mini consolas y consolas plug & play con juegos clásicos incluidos: Atari 2600+, My Arcade, The Spectrum, Evercade y más, con descuento en tiendas españolas.",
            "faq": [
                ("¿Qué mini consola retro regalar?", "Si quien la recibe jugó en los 80, una Atari o una The Spectrum; para arcade, las My Arcade con licencias como Pac-Man o Street Fighter; y si quieres ampliar con cartuchos, Evercade."),
                ("¿Las mini consolas se conectan a la tele?", "La mayoría sí, por HDMI. Las My Arcade «Micro Player» o «Pocket Player» traen su propia pantalla."),
            ]}),
        ("mandos", "Mandos y accesorios retro", {
            "title": "Mandos retro y accesorios en oferta: 8BitDo, N64, cables RGB | Botín Gamer",
            "h1": "Mandos y accesorios retro en oferta",
            "desc": "Ofertas en mandos 8BitDo, réplicas de mandos de Nintendo 64 y Super Nintendo, cables euroconector RGB y adaptadores para consolas antiguas.",
            "texto": "Mandos 8BitDo, réplicas de mandos clásicos, cables euroconector RGB, escaladores y adaptadores para jugar con tus consolas de siempre en una tele moderna.",
            "faq": [
                ("¿Qué mando retro comprar para PC o Switch?", "Los 8BitDo SN30 Pro y Ultimate son los más versátiles: funcionan en PC, Switch, móvil y muchas portátiles retro."),
                ("¿Hay mandos inalámbricos para Nintendo 64?", "Sí, hay réplicas inalámbricas como los Hyperkin Admiral o los 8BitDo 64 que funcionan en la consola original con su receptor o en Switch y PC."),
            ]}),
        ("juegos", "Juegos retro", {
            "title": "Juegos retro en oferta: recopilatorios y clásicos | Botín Gamer",
            "h1": "Juegos retro y recopilatorios en oferta",
            "desc": "Juegos retro, recopilatorios clásicos y cartuchos con descuento: NES, Atari, Neo Geo y más.",
            "texto": "Recopilatorios de clásicos, cartuchos nuevos para consolas antiguas y juegos de estilo retro con descuento.",
            "faq": [
                ("¿Se siguen haciendo juegos para consolas antiguas?", "Sí, hay editoras que lanzan cartuchos nuevos para NES, Super Nintendo o Mega Drive, y muchos recopilatorios de clásicos para consolas actuales."),
            ]}),
    ]),
}


def _subs_plataforma(n: str, largo: str, con_consola: bool):
    """Subpáginas de una plataforma moderna por tipo: juegos, mandos y accesorios, consolas."""
    partes = [
        ("juegos", f"Juegos de {n}", {
            "title": f"Juegos de {n} en oferta hoy: los más baratos | {config.MARCA}",
            "h1": f"Juegos de {n} en oferta",
            "desc": f"Juegos de {largo} con descuento real en físico y digital, revisados cada 15 minutos. Precio más bajo visto e historial en cada ficha.",
            "texto": f"Los juegos de {largo} más rebajados de hoy en tiendas españolas, en formato físico y digital. Solo publicamos bajadas de precio reales.",
            "faq": [
                (f"¿Dónde comprar juegos de {n} baratos?", f"Comparamos cada 15 minutos tiendas como Xtralife, MediaMarkt, PCbox e Instant Gaming y publicamos los juegos de {n} que bajan de verdad."),
                (f"¿Cuándo bajan de precio los juegos de {n}?", "En Black Friday, Navidad, rebajas de enero y verano, y a los pocos meses de salir. Crea una alerta y te avisamos en cuanto baje el que buscas."),
            ]}),
        ("accesorios", f"Mandos y accesorios {n}", {
            "title": f"Mandos y accesorios {n} en oferta | {config.MARCA}",
            "h1": f"Mandos y accesorios para {n} en oferta",
            "desc": f"Mandos, auriculares, fundas, cargadores y accesorios para {largo} con descuento real.",
            "texto": f"Mandos, auriculares, fundas, cargadores y más accesorios para {largo} con descuento en tiendas españolas.",
            "faq": [
                (f"¿Qué accesorios de {n} merecen la pena?", "Un segundo mando, unos buenos auriculares y una base de carga son las compras más útiles. Los mandos oficiales bajan sobre todo en packs y en Black Friday."),
            ]}),
    ]
    if con_consola:
        partes.append(("consolas", f"Consola {n}", {
            "title": f"Consola {n} en oferta: packs y precio más bajo | {config.MARCA}",
            "h1": f"Consola {n} en oferta",
            "desc": f"Ofertas de la consola {largo} y sus packs en tiendas españolas. Mira también el comparador de precios de consolas.",
            "texto": f"La consola {largo} y sus packs con descuento. Para ver su precio en todas las tiendas, usa el comparador de precios de consolas.",
            "faq": [
                (f"¿Cuándo baja de precio la {n}?", "Las bajadas más fuertes llegan en Black Friday y en los packs de Navidad. Crea una alerta y te avisamos."),
            ]}))
    return (cat_slug, partes)


for _s, _n, _largo in PLATAFORMAS:
    if _s not in SUBPAGINAS:
        SUBPAGINAS[_s] = _subs_plataforma(_n, _largo, _s != "pc")


# ---------- piezas ----------

def precio_ref(c: dict) -> str:
    """Precio tachado (rebaja de la tienda o de nuestro historial) o, si el chollo es por comparar tiendas, lo que cuesta en la otra."""
    if c.get("tienda_ref"):
        return f'<span class="ref-otra">{euros(c["precio_ref"])} en {E(c["tienda_ref"])}</span>'
    return f"<s>{euros(c['precio_ref'])}</s>"


def cupon_html(c: dict) -> str:
    if not c.get("cupon"):
        return ""
    return f'<p class="cupon">🎟️ Cupón: <code>{E(c["cupon"])}</code> <button class="copiar" data-url="{E(c["cupon"])}">Copiar</button></p>'


def antes_txt(c: dict) -> str:
    if c.get("tienda_ref"):
        return f"en {c['tienda_ref']} costaba {euros(c['precio_ref'])}"
    return f"antes {euros(c['precio_ref'])}"


def tarjeta(c: dict) -> str:
    ps, cs = plat_slug(c), cat_slug(c)
    img = f'<img src="{E(c["imagen"])}" alt="" loading="lazy" referrerpolicy="no-referrer" onerror="this.remove()">' if c.get("imagen") else ""
    chapas = ""
    if ps:
        chapas += f'<span class="chapa chapa-{ps}">{nombre_plat(ps)}</span>'
    if c.get("minimo_historico") and len(c.get("historial") or []) > 1:
        chapas += '<span class="chapa chapa-min">Mínimo</span>'
    return f"""<article class="tarjeta" data-p="{ps}" data-c="{cs}" data-precio="{c['precio']}" data-dto="{c['descuento']}" data-ahorro="{c.get('ahorro', 0)}" data-pts="{c.get('puntos', 0)}" data-t="{E(c['titulo'].lower())}">
<a class="t-img" href="/c/{c['slug']}/">{img}<span class="t-dto">-{c['descuento']}%</span></a>
<div class="t-cuerpo"><div class="t-meta"><span class="tienda">{E(c['tienda'])}</span>{chapas}{'<span class="chapa chapa-cupon">Cupón</span>' if c.get('cupon') else ''}</div>
<h3><a href="/c/{c['slug']}/">{E(c['titulo'])}</a></h3>
<div class="t-precio"><b>{euros(c['precio'])}</b>{precio_ref(c)}</div>
<div class="t-pie"><span class="ahorro">Ahorras {euros(c.get('ahorro') or c['precio_ref'] - c['precio'])}</span>
<a class="t-ir" href="/ir/{c['clave']}" rel="sponsored nofollow noopener" target="_blank">Ver oferta</a></div></div></article>"""


def filtros(plat_fija="", cat_fija="") -> str:
    chips = '<button class="chip activo" data-f="">Todas</button>' + "".join(
        f'<button class="chip" data-f="{s}">{n}</button>' for s, n, _ in PLATAFORMAS)
    chips_html = "" if plat_fija else f'<div class="chips" role="group" aria-label="Plataforma">{chips}</div>'
    cats = '<option value="">Todo tipo</option>' + "".join(f'<option value="{s}">{n}</option>' for s, n, _ in CATEGORIAS)
    sel_cat = "" if cat_fija else f'<select id="f-cat" aria-label="Tipo">{cats}</select>'
    return f"""<div class="filtros" data-plat="{plat_fija}" data-cat="{cat_fija}">{chips_html}
<div class="filtros-fila"><input id="f-q" type="search" placeholder="Filtrar por nombre…" aria-label="Filtrar por nombre">{sel_cat}
<select id="f-max" aria-label="Precio máximo"><option value="">Cualquier precio</option><option value="20">Hasta 20 €</option><option value="40">Hasta 40 €</option><option value="70">Hasta 70 €</option><option value="150">Hasta 150 €</option></select>
<select id="f-orden" aria-label="Ordenar"><option value="pts">Mejores chollos</option><option value="dto">Más descuento</option><option value="ahorro">Más ahorro en €</option><option value="barato">Más baratos</option></select></div>
<p class="contador"><span id="f-n"></span></p></div>"""


def tarjeta_joya(j: dict, plat="") -> str:
    """Producto en stock sin descuento (joyas de Wakkap): rellena la rejilla para que no quede a medias."""
    img = f'<img src="{E(j["imagen"])}" alt="" loading="lazy" referrerpolicy="no-referrer" onerror="this.remove()">' if j.get("imagen") else ""
    ir = f'href="{E(j["url"])}" rel="sponsored nofollow noopener" target="_blank"'
    return (f'<article class="tarjeta t-joya" data-p="{plat}" data-c="" data-precio="{j["precio"]}" data-dto="0" data-ahorro="0" data-pts="0" data-t="{E(j["nombre"].lower())}">'
            f'<a class="t-img" {ir}>{img}<span class="t-dto t-stock">En stock</span></a>'
            f'<div class="t-cuerpo"><div class="t-meta"><span class="tienda">Wakkap</span>'
            + "".join(f'<span class="chapa">{E(e)}</span>' for e in (j.get("etiquetas") or [])[:1])
            + f'</div><h3><a {ir}>{E(j["nombre"])}</a></h3><div class="t-precio"><b>{euros(j["precio"])}</b></div>'
            f'<div class="t-pie"><span class="ahorro">Joya en stock</span><a class="t-ir" {ir}>Ver oferta</a></div></div></article>')


def relleno(n_lista: int, joyas: list, plat="") -> str:
    """Las joyas justas para que la rejilla tenga al menos 8 tarjetas y filas completas de 4."""
    falta = max(8 - n_lista, (-n_lista) % 4) if n_lista < 8 else (-n_lista) % 4
    return "".join(tarjeta_joya(j, plat) for j in joyas[:falta])


def rejilla(lista, extra="") -> str:
    return '<div class="rejilla" id="rejilla">' + "\n".join(tarjeta(c) for c in lista) + extra + '</div><p class="mas"><button id="ver-mas" class="btn-sec">Ver más chollos</button></p><p class="vacio" id="vacio" hidden>No hay chollos con esos filtros ahora mismo. Prueba con otros o <a href="/alertas/">crea una alerta</a>.</p>'


def banda_alertas() -> str:
    return f"""<section class="banda"><div><h2>🔔 Que el chollo te encuentre a ti</h2>
<p>Dinos qué buscas y nuestro bot de Telegram te escribe cuando baje de precio. Sin registro y sin email.</p></div>
<a class="btn-oro" href="/alertas/">Crear una alerta</a></section>"""


def grafico(historial: list, precio_actual: float) -> str:
    puntos = [(date.fromisoformat(d), p) for d, p in historial]
    if len(puntos) < 2:
        return ""
    x0, x1 = puntos[0][0].toordinal(), max(puntos[-1][0].toordinal(), puntos[0][0].toordinal() + 1)
    pmin, pmax = min(p for _, p in puntos), max(p for _, p in puntos)
    pmax = pmax if pmax > pmin else pmin + 1
    W, H, M = 600, 160, 24
    fx = lambda d: M + (d.toordinal() - x0) / (x1 - x0) * (W - 2 * M)
    fy = lambda p: H - M - (p - pmin) / (pmax - pmin) * (H - 2 * M)
    camino = f"M{fx(puntos[0][0]):.1f},{fy(puntos[0][1]):.1f}"
    for (d, p), (_, pprev) in zip(puntos[1:], puntos):
        camino += f" H{fx(d):.1f} V{fy(p):.1f}"
    camino += f" H{W - M}"  # el último precio sigue vigente hasta hoy
    return f"""<section class="historial"><h2>Historial de precio</h2>
<svg viewBox="0 0 {W} {H}" role="img" aria-label="Evolución del precio: mínimo {euros(pmin)}, máximo {euros(pmax)}">
<line x1="{M}" x2="{W - M}" y1="{fy(pmin):.1f}" y2="{fy(pmin):.1f}" class="g-min"/><path d="{camino}" class="g-linea"/>
<text x="{W - M}" y="{fy(pmin) - 6:.1f}" text-anchor="end" class="g-txt">mín. {euros(pmin)}</text>
<text x="{M}" y="{fy(pmax) - 6:.1f}" class="g-txt">{euros(pmax)}</text></svg>
<p class="nota">Desde que lo seguimos ({fecha_corta(historial[0][0])}).</p></section>"""


def ficha(c: dict, relacionados: list, vigente: bool, juego: tuple | None = None,
          a_la_venta: float | None = None) -> str:
    """a_la_venta: precio de ahora si ya no es chollo pero la tienda lo sigue vendiendo (leído en la pasada)."""
    ps, cs = plat_slug(c), cat_slug(c)
    url = f"{config.DOMINIO}/c/{c['slug']}/"
    migas = '<a href="/">Inicio</a>'
    pasos = [("Inicio", "/")]
    if ps:
        migas += f' › <a href="/plataforma/{ps}/">{nombre_plat(ps)}</a>'
        pasos.append((f"Chollos {nombre_plat(ps)}", f"/plataforma/{ps}/"))
    elif cs:
        migas += f' › <a href="/categoria/{cs}/">{nombre_cat(cs)}</a>'
        pasos.append((f"Ofertas en {nombre_cat(cs).lower()}", f"/categoria/{cs}/"))
    if juego:
        migas += f' › <a href="/juego/{juego[0]}/">{E(juego[1])}</a>'
        pasos.append((juego[1], f"/juego/{juego[0]}/"))
    pasos.append((c["titulo"], f"/c/{c['slug']}/"))
    enlace_juego = (f'<p class="ver-juego"><a href="/juego/{juego[0]}/">📊 Todas las ofertas y el precio más bajo de {E(juego[1])}</a></p>'
                    if juego else "")
    img = f'<img src="{E(c["imagen"])}" alt="{E(c["titulo"])}" referrerpolicy="no-referrer">' if c.get("imagen") else '<span class="sinimg">🎮</span>'
    chapas = "".join(x for x in [
        f'<a class="chapa chapa-{ps}" href="/plataforma/{ps}/">{nombre_plat(ps)}</a>' if ps else "",
        f'<a class="chapa" href="/categoria/{cs}/">{nombre_cat(cs)}</a>' if cs else "",
        '<span class="chapa chapa-min">Mínimo histórico</span>' if vigente and c.get("minimo_historico") and len(c.get("historial") or []) > 1 else ""])
    texto_tg = quote(f"{c['titulo']} a {euros(c['precio'])} (-{c['descuento']}%) {url}")
    alerta = f"https://t.me/{BOT}?start=a_{c['clave']}"
    if vigente:
        compra = f"""<div class="caja-precio"><div class="cp-fila"><b>{euros(c['precio'])}</b>{precio_ref(c)}<span class="t-dto en-linea">-{c['descuento']}%</span></div>
<p class="ahorro">Ahorras {euros(c.get('ahorro') or c['precio_ref'] - c['precio'])} · precio visto desde el {fecha_corta(c.get('desde') or c['visto'])}</p>
{cupon_html(c)}<a class="btn-comprar" href="/ir/{c['clave']}" rel="sponsored nofollow noopener" target="_blank">Ver oferta en {E(c['tienda'])}</a>
<a class="btn-sec ancho-total" href="{alerta}">🔔 Avísame si baja más</a></div>"""
    elif a_la_venta:
        # 14-dic-2026: un usado de Wakkap seguía en stock pero salía «terminado» porque la comparación
        # con Xtralife ya no valía. Primero la tienda donde se puede comprar; la comparación, en segundo plano.
        compra = f"""<div class="caja-precio"><p class="aviso-sigue">Sigue a la venta en <b>{E(c['tienda'])}</b></p>
<div class="cp-fila"><b>{euros(a_la_venta)}</b></div>
<a class="btn-comprar" href="/ir/{c['clave']}" rel="sponsored nofollow noopener" target="_blank">Ver oferta en {E(c['tienda'])}</a>
<a class="btn-sec ancho-total" href="{alerta}">🔔 Avísame si baja más</a>
<p class="nota">Ya no lo contamos como chollo: cuando lo publicamos estaba a {euros(c['precio'])} ({antes_txt(c)}) y esa comparación ya no vale.</p></div>"""
    else:
        compra = f"""<div class="caja-precio terminado"><p class="aviso-fin">Esta oferta ha terminado o ha cambiado de precio.</p>
<p>La vimos a <b>{euros(c['precio'])}</b> ({antes_txt(c)}).</p>
<a class="btn-sec ancho-total" href="{alerta}">🔔 Avísame si vuelve a bajar</a>
<a class="btn-sec ancho-total" href="/ir/{c['clave']}" rel="sponsored nofollow noopener" target="_blank">Ver precio actual en {E(c['tienda'])}</a></div>"""
    rel = ""
    if relacionados:
        rel = f'<section><h2 class="titulo-sec">Más chollos {("de " + nombre_plat(ps)) if ps else "parecidos"}</h2><div class="rejilla">{"".join(tarjeta(r) for r in relacionados)}</div></section>'
    ld = {"@context": "https://schema.org", "@type": "Product", "name": c["titulo"], "image": c.get("imagen") or None,
          "sku": c.get("id_tienda"), "gtin13": c.get("ean") or None,
          "offers": {"@type": "Offer", "price": f"{(c['precio'] if vigente or not a_la_venta else a_la_venta):.2f}", "priceCurrency": "EUR", "url": url,
                     "availability": "https://schema.org/InStock" if vigente or a_la_venta else "https://schema.org/OutOfStock",
                     "seller": {"@type": "Organization", "name": c["tienda"]}}}
    ld = {k: v for k, v in ld.items() if v}
    cuerpo = f"""<div class="ancho"><nav class="migas" aria-label="Ruta">{migas}</nav>
<article class="ficha"><div class="ficha-img">{img}</div><div class="ficha-info">
<div class="t-meta">{chapas}</div><h1>{E(c['titulo'])}</h1><p class="tienda-txt">Vendido por <b>{E(c['tienda'])}</b></p>
{compra}{enlace_juego}
<div class="compartir"><span>Compartir:</span><a href="https://t.me/share/url?url={quote(url)}&text={texto_tg}">Telegram</a><a href="https://wa.me/?text={texto_tg}">WhatsApp</a><button class="copiar" data-url="{url}">Copiar enlace</button></div>
<p class="nota">#publi · El precio lo comprueba un robot cada 15 minutos y puede cambiar en cualquier momento: manda el de la tienda al pagar.</p>
</div></article>
{grafico(c.get('historial') or [], c['precio']) if vigente else ''}
{rel}
{banda_alertas()}</div>
{ld_json(ld)}{migas_ld(pasos)}"""
    desc = f"{c['titulo']} a {euros(c['precio'])} (-{c['descuento']}%) en {c['tienda']}. {antes_txt(c)[0].upper() + antes_txt(c)[1:]}."
    return pagina(f"{titulo_unico(c)} | {config.MARCA}", cuerpo, desc, f"/c/{c['slug']}/", imagen=c.get("imagen", ""))


def hoy_largo() -> str:
    d = date.today()
    return f"{d.day} de {MESES_LARGOS[d.month - 1]} de {d.year}"


def itemlist_ld(lista) -> str:
    return ld_json({"@context": "https://schema.org", "@type": "ItemList", "itemListElement": [
        {"@type": "ListItem", "position": i, "url": f"{config.DOMINIO}/c/{c['slug']}/", "name": c["titulo"]}
        for i, c in enumerate(lista[:30], 1)]})


def mini(o: dict, vivas=frozenset(), juego_de=None, etiqueta="Terminada") -> str:
    """Tarjeta pequeña de una oferta que ya no está activa: imagen, nombre y el precio al que la vimos."""
    img = (f'<img src="{E(o["imagen"])}" alt="" loading="lazy" referrerpolicy="no-referrer" onerror="this.remove()">'
           if o.get("imagen") else "")
    if o.get("slug") in vivas:
        href = f'/c/{o["slug"]}/'
    elif juego_de and o.get("clave") in juego_de:
        href = f'/juego/{juego_de[o["clave"]][0]}/'
    else:
        href = ""
    fecha = fecha_corta(o["visto"][:10]) if o.get("visto") else ""
    dto = f' <small>-{o["descuento"]}%</small>' if o.get("descuento") else ""
    dentro = (f'<span class="m-img">{img}<span class="m-fin">{etiqueta}{" · " + fecha if fecha else ""}</span></span>'
              f'<span class="m-cuerpo"><span class="tienda">{E(o.get("tienda") or "")}</span>'
              f'<b class="m-tit">{E(o["titulo"])}</b><span class="m-precio">{euros(o["precio"])}{dto}</span></span>')
    return f'<a class="mini" href="{href}">{dentro}</a>' if href else f'<div class="mini">{dentro}</div>'


def vistos_html(vistos, vivas, juego_de, nombre) -> str:
    """Botines de esta sección que ya caducaron: así la página nunca se queda vacía."""
    if not vistos:
        return ""
    return ('<section class="vistos"><h2>Ofertas que ya han terminado</h2>'
            '<p class="sub">Los precios a los que las vimos: así sabes qué es un buen precio si vuelven. '
            '<a href="/alertas/">Crea una alerta</a> y te avisamos.</p>'
            '<div class="minis">' + "".join(mini(o, vivas, juego_de) for o in vistos[:12]) + "</div></section>")


def listado(titulo, intro, lista, canonica, plat="", cat="", seo=None, migas=(), subs=(),
            vistos=(), vivas=frozenset(), juego_de=None, juegos=(), joyas=()) -> str:
    """Página de plataforma, categoría o subcategoría.

    seo: dict opcional con title, h1, desc, texto, faq y guia (HTML con <h2>) para afinar la página.
    migas: pasos intermedios [(nombre, ruta)] entre Inicio y esta página.
    subs: [(nombre, ruta, n)] subpáginas; vistos: ofertas ya caducadas; juegos: [(nombre, slug, imagen)].
    """
    texto, preguntas = TEXTOS.get(plat or cat, (intro, []))
    seo = seo or {}
    texto, preguntas = seo.get("texto", texto), seo.get("faq", preguntas)
    h1 = seo.get("h1", titulo)
    pasos = [("Inicio", "/"), *migas, (titulo, canonica)]
    migas_html = " › ".join(f'<a href="{r}">{E(n)}</a>' for n, r in pasos[:-1]) + f" › {E(titulo)}"
    subs_html = ""
    if subs:
        subs_html = '<nav class="subs" aria-label="Secciones">' + "".join(
            f'<a href="{r}">{E(n)}{f" <small>{k}</small>" if k else ""}</a>' for n, r, k in subs) + "</nav>"
    n = len(lista)
    estado = (f'<p class="actualizado">{n} oferta{"s" if n != 1 else ""} activa{"s" if n != 1 else ""} · actualizado el {hoy_largo()}</p>' if n else
              f'<p class="actualizado">Ahora mismo no hay ofertas activas aquí (actualizado el {hoy_largo()}). '
              f'Abajo tienes los últimos botines que hemos visto; <a href="/alertas/">crea una alerta</a> y te avisamos del próximo.</p>')
    juegos_html = ""
    # solo juegos de verdad y con nombre corto: nada de consolas, mandos o fundas con título de Amazon
    juegos = [j for j in juegos if len(j[0]) <= 45 and not _NO_ES_JUEGO.search(j[0])][:12]
    if len(juegos) >= 3:
        juegos_html = ('<section class="juegos-rel"><h2>Juegos que seguimos</h2>'
                       '<p class="sub">Su precio más bajo, tienda por tienda.</p><div class="juegos">' + "".join(
            f'<a class="juego" href="/juego/{s}/"><span class="j-img">'
            + (f'<img src="{E(img)}" alt="" loading="lazy" referrerpolicy="no-referrer" onerror="this.remove()">' if img else "")
            + f'</span><b>{E(nj)}</b></a>' for nj, s, img in juegos) + "</div></section>")
    guia = (f'<details class="guia"><summary>📘 Guía de compra y consejos</summary><div class="guia-texto">{seo["guia"]}</div></details>'
            if seo.get("guia") else "")
    cuerpo = f"""<div class="ancho"><nav class="migas">{migas_html}</nav>
<section class="cabecera-lista"><h1>{E(h1)}</h1><p>{E(texto)}</p>{estado}</section>
{subs_html}{filtros(plat, cat)}{rejilla(lista, relleno(len(lista), list(joyas), plat))}{vistos_html(vistos, vivas, juego_de or {}, titulo)}{juegos_html}{banda_alertas()}{guia}{faq_html(preguntas) if preguntas else ""}</div>
{migas_ld(pasos)}{itemlist_ld(lista) if lista else ""}"""
    return pagina(seo.get("title", f"{titulo}: ofertas de hoy | {config.MARCA}"), cuerpo, seo.get("desc", intro), canonica)


def franja_stock_ps5() -> str:
    """Franja de portada con el estado del stock de PS5 ahora mismo y el aviso por Telegram."""
    try:
        from motor import stock
        from motor.fuentes.stock_web import MODELOS
        r = stock.resumen_web()
        hay = {}
        for m in MODELOS:
            ok = [e for e in r["filas"].get(m, []) if e["disponible"] and stock.a_precio_de_tienda(e)]
            if ok:
                hay[m] = ok[0]
    except Exception as e:  # sin datos de stock la franja sale igual, sin estado
        print(f"[web] franja stock PS5: {type(e).__name__}: {e}")
        hay = None
    if hay:
        estado = ('<span class="fs-luz fs-si"></span><b>Hay stock ahora:</b> ' + " · ".join(
            f'{E(m)} en {E(e["tienda"])} ({euros(e["precio"])})' for m, e in hay.items()))
    elif hay == {}:
        estado = '<span class="fs-luz fs-no"></span><b>Agotada ahora</b> en todas las tiendas que vigilamos'
    if hay is not None:  # cuenta atrás a la próxima búsqueda (el motor pasa cada 15 min; la mueve app.js)
        import time
        estado += (f'<span class="fs-cuenta" data-ultima="{int(time.time())}"> · Nueva búsqueda en '
                   f'<b>15 min</b></span>')
    else:
        estado = "Lo vigilamos cada 30 segundos en PlayStation Direct y GAME"
    # mientras no hay stock, píldora naranja que palpita: se ve que lo estamos vigilando en directo
    buscando = ('' if hay else '<span class="fs-buscando"><i></i>Buscando stock<span class="fs-puntos">'
                '<b>.</b><b>.</b><b>.</b></span></span>')
    return (f'<section class="franja-stock"><div class="fs-txt"><p class="fs-tit">📦 ¿Hay stock de PS5? {buscando}</p>'
            f'<p class="fs-estado">{estado}</p></div><div class="fs-cta">'
            f'<a class="btn-oro" href="https://t.me/BotinGamerBot?start=stock_web">🔔 Avísame cuando haya</a>'
            f'<a class="btn-claro" href="/stock-ps5/">Ver tiendas</a></div></section>')


def portada(lista) -> str:
    n = len(lista)
    ahorro_medio = round(sum(c["descuento"] for c in lista) / n) if n else 0
    destacado = lista[0] if lista else None
    dest_html = ""
    if destacado:
        d = destacado
        img = f'<img src="{E(d["imagen"])}" alt="" referrerpolicy="no-referrer">' if d.get("imagen") else ""
        dest_html = f"""<a class="destacado" href="/c/{d['slug']}/"><span class="etiqueta">★ Chollo destacado</span>{img}
<div><h2>{E(d['titulo'])}</h2><p class="t-precio"><b>{euros(d['precio'])}</b>{precio_ref(d)}<span class="t-dto en-linea">-{d['descuento']}%</span></p><p class="tienda-txt">{E(d['tienda'])}</p></div></a>"""
    plats = "".join(
        f'<a class="acceso" href="/plataforma/{s}/"><b>{n_}</b><span>{sum(1 for c in lista if plat_slug(c) == s)} chollos</span></a>'
        for s, n_, _ in PLATAFORMAS)
    top = "".join(tarjeta(c) for c in lista[1:9])
    cuerpo = f"""<section class="heroe"><div class="ancho heroe-fila"><div>
<p class="sobretitulo">● Revisado cada 15 minutos</p>
<h1>Los mejores chollos gaming, <span>sin perder el tiempo</span></h1>
<p class="lead">Juegos, consolas y accesorios con descuento de verdad en tiendas españolas. Comparamos con el precio anterior y te avisamos de los mínimos históricos.</p>
<p class="heroe-cta"><a class="btn-oro" href="#chollos">Ver chollos</a><a class="btn-claro" href="https://t.me/{CANAL}">Canal de Telegram</a><a class="btn-claro" href="/alertas/">🔔 Crear alerta</a></p>
<div class="stats"><div><b>{n}</b><span>chollos activos</span></div><div><b>{ahorro_medio}%</b><span>descuento medio</span></div><div><b>15 min</b><span>entre revisiones</span></div></div>
</div>{dest_html}</div></section>
<div class="ancho">{franja_stock_ps5()}<section class="accesos">{plats}</section>
<section><h2 class="titulo-sec">🔥 Top chollos ahora</h2><div class="rejilla">{top}</div></section>
{banda_alertas()}
<section id="chollos"><h2 class="titulo-sec">Todos los chollos</h2>{filtros()}{rejilla(lista)}</section></div>
{ld_json({"@context": "https://schema.org", "@graph": [
    {"@type": "Organization", "@id": config.DOMINIO + "/#marca", "name": config.MARCA, "url": config.DOMINIO + "/",
     "logo": config.DOMINIO + "/img/logo-512.png", "sameAs": [f"https://t.me/{CANAL}"] + [u for _, u in REDES]},
    {"@type": "WebSite", "name": config.MARCA, "url": config.DOMINIO + "/", "inLanguage": "es-ES", "publisher": {"@id": config.DOMINIO + "/#marca"},
     "potentialAction": {"@type": "SearchAction", "target": config.DOMINIO + "/?q={search_term_string}", "query-input": "required name=search_term_string"}}]})}"""
    return pagina(f"{config.MARCA} · Chollos de videojuegos, consolas y accesorios", cuerpo)


def pagina_alertas() -> str:
    plats = "".join(f'<li><code>/alerta {n.lower()}</code> — cualquier chollo de {l}</li>' for s, n, l in PLATAFORMAS[:5])
    preguntas = [
        ("¿Qué diferencia hay entre el canal y las alertas?",
         "El canal de Telegram es igual para todos: publicamos los mejores chollos del día de cualquier plataforma. "
         "Las alertas son personales: el bot te escribe por privado solo cuando aparece lo que tú le has pedido, por ejemplo solo Switch 2."),
        ("Solo quiero chollos de una consola, ¿qué hago?",
         "Crea una alerta con esa plataforma, por ejemplo «/alerta switch 2», y si no quieres el resto silencia el canal o sal de él. "
         "Así solo te llegan los avisos privados de Switch 2, incluidas ofertas que no salen en el canal."),
        ("¿Dónde escribo /alerta?",
         f"En el chat privado con el bot, «Botín Gamer Bot 🔔 Alertas» (@{BOT}). En el canal no funciona."),
        ("¿Hay alertas por WhatsApp o por email?",
         "No. Las alertas y el canal son solo por Telegram, que es gratis y permite avisos automáticos al momento."),
        ("¿Cuánto cuesta?", "Nada. Las alertas son gratis, sin registro y sin email."),
        ("¿Cómo borro una alerta?", "Escribe /misalertas para ver la lista numerada y /borrar 2 para quitar la número 2. Con /borrar todo eliminas todas tus alertas y tus datos."),
    ]
    cuerpo = f"""<div class="ancho estrecho"><nav class="migas"><a href="/">Inicio</a> › Alertas</nav>
<section class="cabecera-lista"><h1>🔔 Alertas de precio: que el chollo te encuentre a ti</h1>
<p>Dinos qué buscas (un juego, una consola o una plataforma entera) y te escribimos por Telegram en cuanto aparezca a buen precio. Gratis, sin registro y sin email.</p></section>

<section class="texto"><h2>Dos formas de seguir Botín Gamer</h2>
<table class="comparador"><thead><tr><th></th><th>Qué recibes</th><th>Para quién</th></tr></thead><tbody>
<tr><td><b>📢 Canal de Telegram</b><br><a href="https://t.me/{CANAL}">@{CANAL}</a></td><td>Los mejores chollos de todo tipo, uno cada 15 minutos de 9:00 a 0:00. Igual para todos.</td><td>Quien quiere verlo todo.</td></tr>
<tr><td><b>🔔 Alertas personales</b><br><a href="https://t.me/{BOT}">@{BOT}</a></td><td>Solo lo que tú pides, por privado en Telegram: por ejemplo, solo Switch 2 o solo el DualSense por menos de 50 €.</td><td>Quien busca algo concreto.</td></tr>
</tbody></table>
<p>Puedes combinarlas: seguir el canal y además tener alertas. Si solo quieres tus alertas, silencia el canal (en Telegram: abre el canal › los tres puntos › <em>Silenciar</em>).</p></section>

<h2>Cómo crear una alerta, paso a paso</h2>
<div class="pasos"><div><b>1</b><h3>Abre el bot</h3><p>Pulsa el botón de abajo o busca en Telegram <b>«Botín Gamer Bot 🔔 Alertas»</b> (@{BOT}, con el logo del cofre) y pulsa <em>Iniciar</em>.</p></div>
<div><b>2</b><h3>Escríbele qué buscas</h3><p>En ese chat privado escribe <code>/alerta</code> y lo que quieras, por ejemplo <code>/alerta switch 2</code>. El bot te confirma la alerta.</p></div>
<div><b>3</b><h3>Recibe el aviso</h3><p>Cuando aparezca un chollo que encaje, el bot te escribe por privado con el precio y el enlace.</p></div></div>
<p class="centro"><a class="btn-oro" href="https://t.me/{BOT}?start=alertas">Abrir el bot y crear mi alerta</a></p>
<p class="nota">⚠️ Escribe <code>/alerta</code> en el chat privado con el bot, no en el canal: ahí no funciona.</p>

<section class="texto"><h2>Ejemplos de alertas</h2><ul>{plats}
<li><code>/alerta switch 2 mario</code> — solo juegos de Mario para Switch 2</li>
<li><code>/alerta ps5 consola 450</code> — la consola PS5 por 450 € o menos</li>
<li><code>/alerta zelda</code> — cualquier oferta con «zelda» en el nombre, en cualquier plataforma</li>
<li><code>/alerta dualsense 50</code> — mandos DualSense por 50 € o menos</li></ul>
<p>Si pones un número al final, es el precio máximo en euros. Puedes tener hasta 10 alertas.</p>
<h2>Gestionar tus alertas</h2><ul>
<li><code>/misalertas</code> — ver tus alertas numeradas</li>
<li><code>/borrar 2</code> — quitar la alerta número 2</li>
<li><code>/borrar todo</code> — borrar todas tus alertas y tus datos</li></ul>
<h2>Desde cualquier ficha</h2><p>En cada chollo de la web y en cada post del canal tienes el botón <b>«🔔 Avísame si baja»</b>: abre el bot con ese producto ya elegido y te avisamos si baja todavía más.</p>
<h2>Tus datos</h2><p>Solo guardamos tu identificador de Telegram y lo que nos pides vigilar, para poder escribirte. Puedes borrarlo todo cuando quieras con <code>/borrar todo</code>.</p></section>
{faq_html(preguntas)}
<section class="banda"><div><h2>¿Prefieres verlo todo?</h2><p>En el canal publicamos los mejores chollos del día, de 9:00 a 0:00.</p></div><a class="btn-oro" href="https://t.me/{CANAL}">Unirme en Telegram</a></section></div>
{migas_ld([("Inicio", "/"), ("Alertas", "/alertas/")])}"""
    return pagina(f"Alertas de precio de videojuegos y consolas en Telegram | {config.MARCA}", cuerpo,
                  "Crea alertas de precio gratis en Telegram: solo Switch 2, solo PS5 o el juego que buscas. Te avisamos por privado cuando baje.", "/alertas/")


def _registro_tg() -> str:
    """Últimos avisos de stock de PS5 en /telegram/: prueba de que la encontramos y de que vuela en minutos."""
    try:
        from motor import stock
        return _registro_stock_html(stock.registro()[:3])
    except Exception as e:  # sin registro la página sale igual
        print(f"[web] registro en /telegram/: {type(e).__name__}: {e}")
        return ""


def pagina_telegram(actuales) -> str:
    """/telegram/: página de llegada de los anuncios de Meta. Enseña lo que da el canal y lleva a unirse.
    El píxel de Meta solo se carga si la persona acepta las cookies en el aviso de esta página (LSSI art. 22.2);
    al pulsar «Unirme» o «Activar aviso» se manda el evento Lead para que Meta optimice por gente que se une."""
    # mezcla de plataformas en los ejemplos: que no salgan seis juegos de PS5 seguidos
    vistos, ejemplos_l = set(), []
    for c in actuales:
        if plat_slug(c) not in vistos:
            vistos.add(plat_slug(c)); ejemplos_l.append(c)
        if len(ejemplos_l) == 6:
            break
    ejemplos_l += [c for c in actuales if c not in ejemplos_l][:6 - len(ejemplos_l)]
    ejemplos = "".join(tarjeta(c) for c in ejemplos_l)
    ejemplos_html = (f'<section><h2 class="titulo-sec">🔥 Chollos que hemos encontrado hoy</h2><div class="rejilla">{ejemplos}</div></section>'
                     if ejemplos else "")
    canal, bot = f"https://t.me/{CANAL}", f"https://t.me/{BOT}?start=alertas"
    # en el móvil se abre la app directamente (tg://): el navegador interno de Instagram/Facebook
    # a menudo se queda en la página web de t.me y la gente no llega a unirse
    canal_tg, bot_tg = f"tg://resolve?domain={CANAL}", f"tg://resolve?domain={BOT}&start=alertas"
    cuerpo = f"""<section class="heroe tg-heroe"><div class="ancho">
<p class="sobretitulo">● Gratis · sin registro · sin email</p>
<h1>Chollos gaming de verdad, <span>al momento en tu móvil.</span></h1>
<p class="lead">Juegos, consolas y accesorios con rebaja real en tiendas españolas como Xtralife, MediaMarkt o Instant Gaming. Revisamos los precios cada 15 minutos, los comparamos con el precio anterior y te llegan por Telegram en cuanto aparecen. Y si buscas una PS5, te avisamos en cuanto repone.</p>
<p class="tg-cta"><a class="btn-oro tg-unir" data-evento="canal" data-tg="{canal_tg}" href="{canal}">📲 Unirme al canal gratis</a>
<a class="btn-claro" data-evento="bot" data-tg="{bot_tg}" href="{bot}">🔔 Crear una alerta de lo que busco</a></p>
<p class="tg-noticias">📱 ¿Telegram te muestra <b>«Añadir a Noticias»</b> en vez de «Unirse»? Tócalo: ya estás dentro. Para que los avisos te lleguen al momento, toca otra vez ese botón de abajo y pásalo a tus <b>Chats</b>.</p>
<ul class="tg-ventajas"><li>✅ Solo rebajas de verdad, sin spam</li><li>🔕 Lo silencias o lo dejas cuando quieras</li><li>🔒 No vemos tu teléfono</li></ul>
</div></section>
<div class="ancho tg-pagina">
<section class="tg-que"><h2 class="titulo-sec">Qué te llega al canal</h2><div class="tg-que-rej">
<div><b>🎮 Juegos rebajados</b><span>PS5, PS4, Switch 2, Switch, Xbox y PC, en físico y en clave digital</span></div>
<div><b>🕹️ Consolas y accesorios</b><span>Mandos, auriculares, consolas retro portátiles y más, solo cuando bajan de verdad</span></div>
<div><b>📉 Mínimos históricos</b><span>Te avisamos cuando algo marca su precio más bajo</span></div>
<div><b>📦 Stock de PS5</b><span>En cuanto repone en alguna tienda, al precio oficial</span></div>
<div><b>🎁 Juegos gratis</b><span>Los que regalan esta semana en Epic, Steam y otras tiendas</span></div>
</div></section>
{ejemplos_html}
{franja_stock_ps5()}
{_registro_tg()}
<section class="texto tg-sin"><h2>¿No tienes Telegram?</h2>
<p>Es una app de mensajería gratuita, como WhatsApp. Instálala desde <a href="https://apps.apple.com/es/app/telegram-messenger/id686449807" rel="nofollow">App Store</a> o <a href="https://play.google.com/store/apps/details?id=org.telegram.messenger" rel="nofollow">Google Play</a>, vuelve a esta página y pulsa «Unirme al canal».</p>
<p>Si al abrir el canal ves «Añadir a Noticias» (las versiones nuevas de Telegram lo ponen en lugar de «Unirse»), pulsa ese botón: te suscribe igual. Luego puedes moverlo a tus Chats desde ese mismo botón para que te lleguen las notificaciones.</p>
<p>¿Prefieres no instalar nada? Todos los chollos están también en la web: <a href="/">ver los chollos de hoy</a> · <a href="/stock-ps5/">ver el stock de PS5</a>.</p>
<p class="centro"><a class="btn-oro tg-unir" data-evento="canal" data-tg="{canal_tg}" href="{canal}">📲 Unirme al canal gratis</a></p></section></div>
<div class="tg-cookies" id="tg-cookies" hidden><p>Usamos la cookie de Meta (Facebook e Instagram) solo para medir si nuestros anuncios traen gente al canal. <a href="/cookies/">Más información</a></p>
<p><button type="button" class="btn-claro" data-ck="no">Rechazar</button><button type="button" class="btn-claro" data-ck="si">Aceptar</button></p></div>
<p class="centro tg-pref"><button type="button" class="enlace" id="tg-ck-cambiar">Cambiar mi elección de cookies</button></p>
<script>
(function(){{
var K="bg_ck_meta",P="{config.PIXEL_META}",caja=document.getElementById("tg-cookies"),cargado=false;
function cargar(){{if(cargado)return;cargado=true;
!function(f,b,e,v,n,t,s){{if(f.fbq)return;n=f.fbq=function(){{n.callMethod?n.callMethod.apply(n,arguments):n.queue.push(arguments)}};if(!f._fbq)f._fbq=n;n.push=n;n.loaded=!0;n.version="2.0";n.queue=[];t=b.createElement(e);t.async=!0;t.src=v;s=b.getElementsByTagName(e)[0];s.parentNode.insertBefore(t,s)}}(window,document,"script","https://connect.facebook.net/en_US/fbevents.js");
fbq("init",P);fbq("track","PageView");}}
var v=null;try{{v=localStorage.getItem(K)}}catch(e){{}}
if(v==="si")cargar();else if(v!=="no")caja.hidden=false;
caja.addEventListener("click",function(e){{var b=e.target.closest("[data-ck]");if(!b)return;
try{{localStorage.setItem(K,b.dataset.ck)}}catch(_){{}}caja.hidden=true;if(b.dataset.ck==="si")cargar();}});
document.getElementById("tg-ck-cambiar").addEventListener("click",function(){{
try{{localStorage.removeItem(K)}}catch(_){{}}if(cargado){{location.reload();return}}caja.hidden=false;}});
// enlace de invitación propio por origen (?o=meta en el anuncio): Telegram cuenta las altas de cada enlace
var ENL={json.dumps(getattr(config, "ENLACES_TG", {}))},o=new URLSearchParams(location.search).get("o");
try{{if(o)localStorage.setItem("bg_o",o);else o=localStorage.getItem("bg_o")}}catch(_){{}}
if(o&&ENL[o])document.querySelectorAll('[data-evento="canal"]').forEach(function(a){{
a.href=ENL[o];a.dataset.tg="tg://join?invite="+ENL[o].split("/+")[1];}});
var movil=/Android|iPhone|iPad|iPod/i.test(navigator.userAgent);
function ir(a){{
if(!movil||!a.dataset.tg){{location.href=a.href;return}}
// app de Telegram directamente; si en 1,5 s la página sigue a la vista (no hay app o el navegador no deja), t.me
var t=setTimeout(function(){{if(!document.hidden)location.href=a.href}},1500);
document.addEventListener("visibilitychange",function(){{if(document.hidden)clearTimeout(t)}},{{once:true}});
location.href=a.dataset.tg;}}
document.querySelectorAll("[data-evento]").forEach(function(a){{a.addEventListener("click",function(e){{
var lead=cargado&&window.fbq;
if(!lead&&!movil)return;
e.preventDefault();
if(lead)fbq("track","Lead",{{content_name:a.dataset.evento==="bot"?"bot_alertas":"canal_telegram"}});
setTimeout(function(){{ir(a)}},lead?350:0);}});}});
}})();
</script>"""
    estilo = """<meta name="robots" content="noindex,follow"><style>
.tg-heroe .ancho{max-width:760px;text-align:center}.tg-heroe h1 span{color:var(--oro)}
.tg-heroe .lead{max-width:640px;margin-left:auto;margin-right:auto}
.tg-cta{display:flex;flex-direction:column;gap:12px;align-items:center;margin:22px 0 10px}
.tg-cta .tg-unir{font-size:1.25rem;padding:16px 30px}
.tg-noticias{max-width:560px;margin:6px auto 14px;font-size:.9rem;opacity:.85;text-align:center}
.tg-ventajas{list-style:none;padding:0;display:flex;flex-wrap:wrap;gap:8px 18px;justify-content:center;color:#dfe6ef}
.tg-sin{max-width:760px;margin:30px auto}
.tg-pagina{padding-top:26px}.tg-pagina .franja-stock{margin:30px 0 10px}
.tg-que-rej{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:14px}
.tg-que-rej div{background:#fff;border:1px solid #e3e8ef;border-top:4px solid var(--oro);border-radius:12px;padding:14px 16px}
.tg-que-rej b{display:block;color:var(--azul-osc);margin-bottom:4px}.tg-que-rej span{font-size:.92rem;color:#4a5568}
.tg-cookies{position:fixed;left:12px;right:12px;bottom:12px;z-index:50;max-width:560px;margin:0 auto;background:var(--azul-osc);color:#fff;border:2px solid var(--oro);border-radius:14px;padding:14px 16px;box-shadow:0 6px 24px rgba(0,0,0,.35)}
.tg-cookies a{color:var(--oro-claro)}.tg-cookies p{margin:0 0 10px}.tg-cookies p:last-child{display:flex;gap:10px;margin:0}
.tg-cookies button{flex:1;cursor:pointer}
.tg-pref .enlace{background:none;border:0;color:var(--azul);text-decoration:underline;cursor:pointer;font-size:.9rem}
</style>"""
    return pagina(f"Únete al canal de {config.MARCA}: stock de PS5 y chollos al momento", cuerpo,
                  "Te avisamos por Telegram, gratis y al momento, del stock de PS5 y de los chollos gaming de tiendas españolas.",
                  "/telegram/", extra_head=estilo)


def pagina_afiliacion() -> str:
    cuerpo = f"""<div class="ancho estrecho"><nav class="migas"><a href="/">Inicio</a> › Cómo nos financiamos</nav>
<section class="texto"><h1>Cómo nos financiamos</h1>
<p>Botín Gamer publica ofertas de videojuegos, consolas y productos gaming. Muchos enlaces son <b>enlaces de afiliado</b>: si compras a través de ellos, la tienda nos paga una pequeña comisión. Tú pagas exactamente lo mismo.</p>
<p>Por eso cada publicación lleva la etiqueta <b>#publi</b> (publicidad). Ninguna tienda paga por aparecer ni decide qué publicamos: lo elige un robot según la rebaja real.</p>
<p>Como Afiliado de Amazon, obtenemos ingresos por las compras adscritas que cumplen los requisitos aplicables.</p>
<p>Los precios se comprueban de forma automática cada 15 minutos y pueden cambiar en cualquier momento. El precio válido es siempre el que muestra la tienda al pagar.</p></section></div>"""
    return pagina(f"Cómo nos financiamos | {config.MARCA}", cuerpo, "Botín Gamer se financia con enlaces de afiliado sin coste extra para ti.", "/afiliacion/")


# ---------- páginas legales (datos del titular en config.TITULAR) ----------
def _legal(slug: str, titulo: str, html_texto: str, desc: str) -> str:
    cuerpo = f"""<div class="ancho estrecho"><nav class="migas"><a href="/">Inicio</a> › {E(titulo)}</nav>
<section class="texto"><h1>{E(titulo)}</h1>{html_texto}
<p><small>Última actualización: {config.LEGAL_FECHA}.</small></p></section></div>"""
    return pagina(f"{titulo} | {config.MARCA}", cuerpo, desc, f"/{slug}/")


def _titular() -> str:
    t = config.TITULAR
    return (f"<ul><li><b>Titular:</b> {E(t['nombre'])}</li><li><b>NIF:</b> {E(t['nif'])}</li>"
            f"<li><b>Domicilio:</b> {E(t['domicilio'])}</li><li><b>Email:</b> {E(t['email'])}</li>"
            f"<li><b>Inscripción:</b> {E(t['registro'])}</li>"
            f"<li><b>Sitio web:</b> {config.DOMINIO.replace('https://', '')}</li></ul>")


def pagina_aviso_legal() -> str:
    t = config.TITULAR
    texto = f"""<p>En cumplimiento de la Ley 34/2002, de servicios de la sociedad de la información y de comercio electrónico (LSSI), estos son los datos del responsable de {config.MARCA}:</p>
{_titular()}
<h2>Qué es {config.MARCA}</h2>
<p>{config.MARCA} es una web y un canal de Telegram que recopilan ofertas de videojuegos, consolas y accesorios de tiendas online. No vendemos nada: los productos se compran en la tienda correspondiente, que es la única responsable de la venta, el envío, la garantía y las devoluciones.</p>
<h2>Enlaces de afiliado</h2>
<p>Muchos enlaces son de afiliado: si compras a través de ellos, la tienda nos paga una comisión sin que a ti te cueste nada más. Por eso las publicaciones llevan la etiqueta <b>#publi</b>. Más detalles en <a href="/afiliacion/">Cómo nos financiamos</a>. Como Afiliado de Amazon, obtenemos ingresos por las compras adscritas que cumplen los requisitos aplicables.</p>
<h2>Precios y disponibilidad</h2>
<p>Los precios se comprueban de forma automática y pueden cambiar o agotarse en cualquier momento. Hacemos lo posible por que sean correctos, pero el precio válido es siempre el que muestra la tienda al pagar. No respondemos de errores en los datos que facilitan las tiendas.</p>
<h2>Propiedad intelectual</h2>
<p>El diseño, los textos propios y el logotipo de {config.MARCA} pertenecen a {E(t['nombre'])}. Los nombres de productos, marcas e imágenes pertenecen a sus respectivos dueños y se muestran solo para identificar las ofertas.</p>
<h2>Enlaces a otras webs</h2>
<p>No controlamos el contenido de las tiendas ni de otras webs enlazadas y no somos responsables de él.</p>
<h2>Legislación aplicable</h2>
<p>Este aviso se rige por la legislación española. Para cualquier conflicto serán competentes los juzgados y tribunales que correspondan según la normativa de consumidores.</p>"""
    return _legal("aviso-legal", "Aviso legal", texto, f"Datos del titular y condiciones de uso de {config.MARCA}.")


def pagina_sorteo() -> str:
    t, so = config.TITULAR, config.SORTEO
    bot = f"https://t.me/{so['bot']}?start=sorteo"
    texto = f"""<p style="text-align:center"><a class="btn-tg" href="{bot}">🎁 Participar en el sorteo (Telegram)</a></p>
<p>Estas son las bases del sorteo de <b>{E(so['premio'])}</b> que organiza {config.MARCA}.</p>
<h2>1. Organizador</h2>
{_titular()}
<h2>2. Fechas</h2>
<p>Se puede participar desde el {E(so['inicio'])} hasta el {E(so['fin'])}. El sorteo se hace el {E(so['sorteo'])} y el resultado se publica ese mismo día en el canal de Telegram <a href="https://t.me/{so['telegram']}">@{so['telegram']}</a>.</p>
<h2>3. Quién puede participar</h2>
<p>Personas mayores de 18 años con residencia en España y cuenta de Telegram. No pueden participar los trabajadores del organizador ni sus familiares directos. Participar es gratis y no exige comprar nada.</p>
<h2>4. Cómo participar</h2>
<ol><li>Unirse al canal de Telegram <a href="https://t.me/{so['telegram']}">t.me/{so['telegram']}</a>.</li>
<li>Abrir nuestro bot <a href="{bot}">@{so['bot']}</a> y pulsar «Iniciar» (o escribir /sorteo). El bot comprueba que estás en el canal, te apunta y te da tu enlace personal de invitación.</li></ol>
<h2>5. Papeletas</h2>
<ul><li><b>1 papeleta</b> por estar apuntado y en el canal @{so['telegram']}.</li>
<li><b>+1 papeleta por cada amigo</b> que entre al canal por primera vez con tu enlace personal, hasta un máximo de {so['max_amigos']}. Cada persona cuenta una sola vez y solo para quien la invitó primero.</li>
<li><b>+1 papeleta por cada canal temático</b> en el que estés: @BotinGamerRetro, @BotinGamerSwitch y @BotinGamerPC.</li></ul>
<p>Puedes ver tus papeletas cuando quieras escribiendo /papeletas al bot. Solo cuentan quienes sigan en el canal al cierre: si un amigo invitado se va del canal antes, esa papeleta se pierde y no se recupera aunque vuelva. No valen las cuentas falsas o creadas solo para sumar papeletas: el organizador puede anularlas.</p>
<h2>6. Sorteo y ganador</h2>
<p>Al cierre, el bot numera todas las papeletas válidas por orden de inscripción (por ejemplo, si eres el primero en apuntarte y tienes 3 papeletas, tienes la 1, la 2 y la 3). Antes del sorteo publicamos en el canal la lista completa numerada, con el nombre de pila de cada participante y las tres últimas cifras de su identificador de Telegram, y el bot te dice tus números si le escribes /papeletas.</p>
<p>El {E(so['sorteo'])} hacemos el sorteo en un vídeo grabado sin cortes y lo publicamos en el canal: en <a href="https://www.random.org/">random.org</a> (un generador de números aleatorios público) sacamos un número entre 1 y el total de papeletas, y el dueño de esa papeleta en la lista es el ganador. Después sacamos dos números más para los dos suplentes; si sale una papeleta de alguien que ya ha salido, se vuelve a tirar.</p>
<p>Escribimos al ganador por mensaje privado de Telegram. Si no responde en 7 días, o no cumple los requisitos, el premio pasa al primer suplente, y así sucesivamente. Si nadie lo cumple, el sorteo queda desierto.</p>
<h2>7. Premio</h2>
<p>{E(so['premio'][0].upper() + so['premio'][1:])}. Es un código digital que se entrega por mensaje privado de Telegram o por correo electrónico, no una tarjeta física. No se puede cambiar por dinero ni por otro premio, y su uso está sujeto a las condiciones de Amazon, Sony o Nintendo. Al no superar los 300 €, el premio no está sujeto a retención ni ingreso a cuenta del IRPF; el ganador debe declararlo, si procede, en su declaración de la renta.</p>
<h2>8. Datos personales</h2>
<p>Para gestionar el sorteo guardamos tu identificador, nombre y usuario de Telegram, tu enlace de invitación y qué cuentas han entrado con él. En la lista pública de papeletas solo aparecen tu nombre de pila y las tres últimas cifras de tu identificador; del ganador publicamos además su nombre de usuario. Base legal: tu participación voluntaria (art. 6.1.b RGPD). Los borramos cuando termina el sorteo y se entrega el premio. Puedes ejercer tus derechos escribiendo a {E(t['email'])}; más información en la <a href="/privacidad/">política de privacidad</a>.</p>
<h2>9. Plataformas</h2>
<p>Telegram, Instagram, Meta, Amazon, Sony y Nintendo no patrocinan, avalan ni administran este sorteo, ni tienen relación con él.</p>
<h2>10. Otras condiciones</h2>
<p>Participar supone aceptar estas bases. El organizador puede excluir a quien haga trampas y cambiar las fechas si hay una causa justificada, avisándolo en el canal. Estas bases se rigen por la legislación española.</p>"""
    return _legal("sorteo", f"Sorteo de Navidad: {so['premio_corto']}", texto, f"Bases del sorteo de {so['premio_corto']} de {config.MARCA}.")


def pagina_privacidad() -> str:
    t = config.TITULAR
    texto = f"""<p>Esta política explica qué datos personales trata {config.MARCA} y cómo, conforme al Reglamento (UE) 2016/679 (RGPD) y la Ley Orgánica 3/2018 (LOPDGDD).</p>
<h2>Responsable</h2>
{_titular()}
<h2>La web no te pide datos</h2>
<p>Para usar botingamer.es no hace falta registrarse ni rellenar ningún formulario, y no usamos herramientas de analítica ni publicidad que te sigan, salvo en la página <a href="/telegram/">/telegram/</a> y solo si lo aceptas: ahí, con tu consentimiento (art. 6.1.a RGPD), el píxel de Meta envía a Meta Platforms Ireland Ltd. que visitaste la página y si pulsaste «Unirme al canal», para medir nuestros anuncios. Detalles en la <a href="/cookies/">política de cookies</a>. Nuestro proveedor de alojamiento y red (Cloudflare) registra datos técnicos de las visitas, como la dirección IP, para servir la web y protegerla de ataques.</p>
<h2>Canal y bot de Telegram</h2>
<p>Si usas nuestro bot de Telegram para crear alertas de precio o votas en los botones de las publicaciones, guardamos tu identificador numérico de Telegram junto con tus alertas o tu voto. No vemos tu teléfono. Usamos esos datos solo para avisarte de las ofertas que has pedido y contar los votos.</p>
<ul><li><b>Base legal:</b> tu consentimiento al usar el bot (art. 6.1.a RGPD).</li>
<li><b>Conservación:</b> las alertas, hasta que las borres con /borrar; los votos, 14 días.</li>
<li><b>Dónde se guardan:</b> en los servidores de Cloudflare, que cumple el RGPD y las cláusulas contractuales tipo de la Comisión Europea para transferencias fuera de la UE. Telegram trata tus datos según su propia política de privacidad.</li></ul>
<h2>Publicación en TikTok</h2>
<p>Publicamos nuestros propios vídeos en nuestra cuenta de TikTok con la API oficial de TikTok (Content Posting API). La aplicación solo accede a la cuenta de {config.MARCA}: guarda el permiso de acceso que da TikTok en Cloudflare para poder subir los vídeos y no recoge datos de otros usuarios de TikTok.</p>
<h2>Compras en las tiendas</h2>
<p>Cuando pulsas un enlace y compras, la compra la gestiona la tienda: no recibimos tus datos personales ni de pago. La tienda o la red de afiliados solo nos informa de que hubo una venta y de la comisión.</p>
<h2>Tus derechos</h2>
<p>Puedes pedir acceso, rectificación, supresión, oposición, limitación y portabilidad de tus datos escribiendo a {E(t['email'])}. En el bot también puedes borrar tus alertas tú mismo con /borrar todo. Si crees que no hemos atendido bien tu petición, puedes reclamar ante la Agencia Española de Protección de Datos (aepd.es).</p>
<p>No vendemos ni cedemos tus datos a nadie, salvo obligación legal.</p>"""
    return _legal("privacidad", "Política de privacidad", texto, f"Qué datos trata {config.MARCA} y cómo ejercer tus derechos.")


def pagina_terminos() -> str:
    t = config.TITULAR
    texto = f"""<p>Estas condiciones regulan el uso de la web, el canal y el bot de Telegram y las cuentas en redes sociales de {config.MARCA}, cuyo titular es {E(t['nombre'])} (más datos en el <a href="/aviso-legal/">aviso legal</a>).</p>
<h2>El servicio</h2>
<p>{config.MARCA} recopila y publica ofertas de videojuegos, consolas y accesorios, avisos de stock y vídeos informativos hechos con nuestros propios datos. Es gratuito y no requiere registro. No vendemos productos: la compra se hace siempre en la tienda, que es la responsable de la venta.</p>
<h2>Uso permitido</h2>
<p>Puedes usar el contenido para informarte y compartir los enlaces. No está permitido copiar de forma masiva los datos de la web ni usar el bot para enviar spam o automatizar peticiones abusivas.</p>
<h2>Vídeos y redes sociales</h2>
<p>Los vídeos que publicamos en TikTok, Instagram y otras redes se generan de forma automática a partir de nuestros datos de precios y stock. Los que incluyen personajes creados con inteligencia artificial van etiquetados como tales. Publicamos solo en nuestras propias cuentas, a través de las herramientas oficiales de cada red.</p>
<h2>Exactitud de la información</h2>
<p>Los precios y el stock se comprueban automáticamente y pueden cambiar en cualquier momento. El dato válido es siempre el de la tienda. No respondemos de errores en los datos que facilitan las tiendas.</p>
<h2>Cambios y contacto</h2>
<p>Podemos actualizar estas condiciones; la versión vigente es siempre la publicada aquí. Para cualquier consulta escribe a {E(t['email'])}.</p>
<h2>Legislación aplicable</h2>
<p>Estas condiciones se rigen por la legislación española.</p>"""
    return _legal("terminos", "Términos y condiciones", texto, f"Condiciones de uso de {config.MARCA}.")


def pagina_cookies() -> str:
    texto = f"""<p>Las cookies son pequeños archivos que una web guarda en tu navegador.</p>
<h2>Qué cookies usa {config.MARCA}</h2>
<p><b>En casi toda la web no usamos cookies de analítica, publicidad ni redes sociales.</b> Por eso no te mostramos ningún aviso para aceptarlas.</p>
<h2>Única excepción: la página del canal de Telegram</h2>
<p>En <a href="/telegram/">botingamer.es/telegram</a>, la página a la que llevan nuestros anuncios de Facebook e Instagram, te preguntamos si aceptas el píxel de Meta. <b>Solo si pulsas «Aceptar»</b> se carga y guarda sus cookies (por ejemplo <code>_fbp</code>, hasta 90 días). Las usamos únicamente para medir si nuestros anuncios traen gente al canal: Meta Platforms Ireland Ltd. recibe que visitaste la página y si pulsaste «Unirme al canal». Si pulsas «Rechazar», no se carga nada. Puedes cambiar tu elección cuando quieras con el enlace «Cambiar mi elección de cookies» de esa página. Guardamos tu elección en tu propio navegador (almacenamiento local).</p>
<p>Nuestro proveedor de red, Cloudflare, puede poner cookies técnicas (por ejemplo <code>__cf_bm</code>) para distinguir personas de robots y proteger la web. Son necesarias para que la web funcione y, según el artículo 22.2 de la LSSI, no requieren consentimiento.</p>
<h2>Al salir a una tienda</h2>
<p>Cuando pulsas un enlace de una oferta vas a la web de la tienda, que puede usar sus propias cookies, incluida la de afiliación que le indica que llegaste desde {config.MARCA}. Esas cookies son de la tienda y se rigen por su política de cookies.</p>
<h2>Cómo borrarlas</h2>
<p>Puedes ver y borrar las cookies desde la configuración de tu navegador (Chrome, Firefox, Safari o Edge, en el apartado de privacidad).</p>"""
    return _legal("cookies", "Política de cookies", texto, f"Qué cookies usa {config.MARCA}.")


# ---------- generación ----------

# ---------- comparador de consolas ----------

def pagina_precio(slug: str, m: dict, otros: dict) -> str:
    hoy = date.today()
    fecha = f"{hoy.day} de {MESES_LARGOS[hoy.month - 1]} de {hoy.year}"
    ofertas = m["ofertas"]
    if ofertas:
        mejor = ofertas[0]
        resumen = (f'<p class="precio-hoy">El precio más bajo de <b>{E(m["nombre"])}</b> hoy es '
                   f'<b class="verde">{euros(mejor["precio"])}</b> en <b>{E(mejor["tienda"])}</b>.</p>')
        tabla = '<div class="rejilla">' + "".join(tarjeta_tienda(o, i == 0) for i, o in enumerate(ofertas)) + "</div>"
    else:
        resumen = f'<p class="precio-hoy">Ahora mismo no tenemos stock de {E(m["nombre"])} en las tiendas que seguimos. Crea una alerta y te avisamos.</p>'
        tabla = ""
    if m.get("foto"):
        resumen = (f'<div class="juego-cab"><span class="j-img"><img src="{E(m["foto"])}" alt="{E(m["nombre"])}" '
                   f'referrerpolicy="no-referrer" onerror="this.remove()"></span><div>{resumen}'
                   + (f'<p class="cab-btns"><a class="btn-oro" href="/stock-ps5/">📦 Ver stock de PS5 ahora</a></p>' if slug.startswith("ps5") and not ofertas else "")
                   + '</div></div>')
    enlaces = "".join(f'<a href="/precio/{s2}/">{E(o["nombre"])}</a>' for s2, o in otros.items() if s2 != slug)
    cuerpo = f"""<div class="ancho"><nav class="migas"><a href="/">Inicio</a> › <a href="/precios/">Precios hoy</a> › {E(m["nombre"])}</nav>
<h1>Precio de {E(m["nombre"])} hoy</h1>
<p class="sub">Comparamos el precio de {E(m["texto"])} en las tiendas españolas que seguimos. Actualizado el {fecha}; revisamos los precios cada 15 minutos.</p>
{resumen}{tabla}
{'<p class="precio-hoy">📦 ¿Está agotada? Mira <a href="/stock-ps5/">dónde hay stock de PS5 ahora mismo</a> y pide el aviso por Telegram.</p>' if slug.startswith("ps5") and (ofertas or not m.get("foto")) else ""}
<p><a class="btn-oro" href="https://t.me/BotinGamerBot?start=alertas">🔔 Avísame si baja de precio</a></p>
<p class="nota">Los enlaces son de afiliado: si compras a través de ellos podemos recibir una comisión, sin coste extra para ti. Manda el precio de la tienda.</p>
<h2>Otras consolas</h2><nav class="subs">{enlaces}</nav></div>"""
    titulo = f"Precio de {m['nombre']} hoy: dónde comprarla más barata"
    desc = f"Precio de {m['nombre']} hoy en tiendas españolas, de más barata a más cara. Actualizado cada 15 minutos."
    if ofertas:
        desc = f"{m['nombre']} desde {euros(ofertas[0]['precio'])} hoy en {ofertas[0]['tienda']}. Comparamos tiendas españolas cada 15 minutos."
    return pagina(titulo, cuerpo, desc, f"/precio/{slug}/")


# fotos de partida (luego se quedan las de las ofertas que vamos viendo)
FOTOS_CONSOLAS = {
    "ps5": "https://m.media-amazon.com/images/I/41yRAPi7UOL._AC_SL1100_.jpg",
    "ps5-pro": "https://m.media-amazon.com/images/I/51dfg52K-cL._AC_SL1500_.jpg",
}


def tarjeta_tienda(o: dict, mejor=False) -> str:
    """Una tienda que vende la consola (páginas /precio/): imagen, tienda, precio y botón."""
    img = (f'<img src="{E(o["imagen"])}" alt="" loading="lazy" referrerpolicy="no-referrer" onerror="this.remove()">'
           if o.get("imagen") else "")
    return (f'<article class="tarjeta{" t-mejor" if mejor else ""}"><a class="t-img" href="/ir/{o["clave"]}" rel="sponsored nofollow noopener" target="_blank">{img}'
            f'{"<span class=t-dto>Más barata</span>" if mejor else ""}</a>'
            f'<div class="t-cuerpo"><div class="t-meta"><span class="tienda">{E(o["tienda"])}</span></div>'
            f'<h3><a href="/ir/{o["clave"]}" rel="sponsored nofollow noopener" target="_blank">{E(o["titulo"])}</a></h3>'
            f'<div class="t-precio"><b>{euros(o["precio"])}</b></div>'
            f'<div class="t-pie"><span></span><a class="t-ir" href="/ir/{o["clave"]}" rel="sponsored nofollow noopener" target="_blank">Ver oferta</a></div></div></article>')


def pagina_precios(modelos: dict) -> str:
    def foto(m):
        img = m.get("foto") or next((o.get("imagen") for o in m["ofertas"] if o.get("imagen")), "")
        return (f'<img src="{E(img)}" alt="" loading="lazy" referrerpolicy="no-referrer" onerror="this.remove()">' if img
                else f'<span class="c-nombre">{E(m["nombre"])}</span>')
    filas = "".join(
        f'<a class="consola" href="/precio/{s}/"><span class="c-img">{foto(m)}</span><b>{E(m["nombre"])}</b>'
        f'<span class="{"c-desde" if m["ofertas"] else "c-sin"}">{"desde " + euros(m["ofertas"][0]["precio"]) if m["ofertas"] else "Sin stock ahora"}</span></a>'
        for s, m in modelos.items())
    cuerpo = f"""<div class="ancho"><nav class="migas"><a href="/">Inicio</a> › Precios hoy</nav>
<h1>Precio de las consolas hoy</h1>
<p class="sub">El precio más bajo de cada consola en las tiendas españolas que seguimos, revisado cada 15 minutos.</p>
<div class="consolas">{filas}</div></div>"""
    return pagina("Precio de las consolas hoy: PS5, Switch 2, Xbox y Steam Deck", cuerpo,
                  "Precio de PS5, Nintendo Switch 2, Xbox Series y Steam Deck hoy en tiendas españolas.", "/precios/")


def pagina_juego(slug: str, nombre: str, ofertas: list, vigentes: set, historial: dict, vivas: set = frozenset()) -> str:
    """Página fija de un juego: las ofertas vigentes de todas las tiendas y plataformas, y su mínimo."""
    hoy = [c for c in ofertas if c["clave"] in vigentes]
    hoy.sort(key=lambda c: c["precio"])
    pasadas = sorted((c for c in ofertas if c["clave"] not in vigentes), key=lambda c: c.get("visto", ""), reverse=True)
    vistos = [(p, c) for c in ofertas for _, p in (historial.get(c["clave"]) or [[None, c["precio"]]])]
    minimo, de = min(vistos, key=lambda x: x[0])
    plats = sorted({c.get("plataforma") for c in ofertas if c.get("plataforma")})
    plats_txt = ", ".join(plats)
    if hoy:
        m = hoy[0]
        resumen = (f'<p class="precio-hoy">El precio más bajo de <b>{E(nombre)}</b> hoy es <b class="verde">{euros(m["precio"])}</b> '
                   f'en <b>{E(m["tienda"])}</b>{" para " + E(m["plataforma"]) if m.get("plataforma") else ""} (-{m["descuento"]}%).</p>')
    else:
        resumen = (f'<p class="precio-hoy">Ahora mismo no hay ninguna oferta activa de <b>{E(nombre)}</b>. '
                   f'Crea una alerta y te avisamos en cuanto vuelva a bajar.</p>')

    def _fila_vieja(c, activa):
        viva = c["clave"] in vivas  # la ficha existe todavía (si no, no se enlaza: redirigiría aquí mismo)
        enlace = (f'<a class="t-ir" href="/ir/{c["clave"]}" rel="sponsored nofollow noopener" target="_blank">Ver</a>' if activa
                  else f'<a href="/c/{c["slug"]}/">Ficha</a>' if viva else (fecha_corta(c["visto"]) if c.get("visto") else ""))
        producto = f'<a href="/c/{c["slug"]}/">{E(c["titulo"])}</a>' if viva else E(c["titulo"])
        return (f'<tr><td>{E(c["tienda"])}</td><td>{E(c.get("plataforma") or "—")}</td>'
                f'<td>{producto}</td><td class="num">{euros(c["precio"])}</td><td>{enlace}</td></tr>')
    tabla = ""
    if hoy:
        tabla = '<h2>Ofertas activas</h2><div class="rejilla">' + "".join(tarjeta(c) for c in hoy) + '</div>'
    if pasadas:
        tabla += ('<h2>Ofertas anteriores</h2><div class="minis">'
                  + "".join(mini(c, vivas) for c in pasadas[:12]) + "</div>")
    portada_img = next((c.get("imagen") for c in hoy + pasadas if c.get("imagen")), "")
    if portada_img:
        resumen = (f'<div class="juego-cab"><span class="j-img"><img src="{E(portada_img)}" alt="{E(nombre)}" '
                   f'referrerpolicy="no-referrer" onerror="this.remove()"></span>{resumen}</div>')
    preguntas = [
        (f"¿Cuál es el precio más bajo de {nombre}?",
         f"El precio más bajo que hemos visto de {nombre} es {euros(minimo)} en {de['tienda']}"
         f"{' (' + de['plataforma'] + ')' if de.get('plataforma') else ''}."),
        (f"¿Dónde comprar {nombre} más barato?",
         (f"Hoy, en {hoy[0]['tienda']} por {euros(hoy[0]['precio'])}." if hoy else
          f"Ahora no hay ofertas activas. Crea una alerta en Telegram y te avisamos cuando baje.")
         + " Revisamos los precios de las tiendas españolas cada 15 minutos."),
    ]
    if plats_txt:
        preguntas.append((f"¿Para qué plataformas hemos visto ofertas de {nombre}?", f"Hemos visto ofertas de {nombre} para {plats_txt}."))
    alerta = f"https://t.me/{BOT}?start=" + (f"a_{hoy[0]['clave']}" if hoy else "alertas")
    cuerpo = f"""<div class="ancho"><nav class="migas"><a href="/">Inicio</a> › <a href="/categoria/juegos/">Juegos</a> › {E(nombre)}</nav>
<h1>{E(nombre)}: precio más barato hoy</h1>
<p class="sub">Todas las ofertas de {E(nombre)}{" para " + E(plats_txt) if plats_txt else ""} en las tiendas españolas que seguimos, revisadas cada 15 minutos. Mínimo visto: <b>{euros(minimo)}</b>.</p>
{resumen}{tabla}
<p><a class="btn-oro" href="{alerta}">🔔 Avísame si baja de precio</a></p>
{faq_html(preguntas)}
<p class="nota">#publi · Los enlaces son de afiliado: si compras a través de ellos podemos recibir una comisión, sin coste extra para ti. Manda el precio de la tienda.</p></div>
{migas_ld([("Inicio", "/"), ("Juegos", "/categoria/juegos/"), (nombre, f"/juego/{slug}/")])}"""
    titulo = (f"{nombre} al mejor precio: desde {euros(hoy[0]['precio'])} hoy" if hoy else f"{nombre}: precio más bajo y ofertas")
    desc = (f"{nombre} desde {euros(hoy[0]['precio'])} hoy en {hoy[0]['tienda']}. Mínimo visto: {euros(minimo)}. Comparamos tiendas españolas cada 15 minutos."
            if hoy else f"Ofertas de {nombre} y su precio más bajo visto ({euros(minimo)}). Te avisamos por Telegram cuando vuelva a bajar.")
    return pagina(f"{titulo} | {config.MARCA}", cuerpo, desc, f"/juego/{slug}/", imagen=(hoy or ofertas)[0].get("imagen", ""))


def mejores_semana(actuales: list[dict], n: int = 10, plat: str = "") -> list[dict]:
    """Los botines más gordos (por puntos) que siguen vigentes y aparecieron en los últimos 7 días.
    Sin repetir producto y con 4 como mucho de la misma tienda, para que haya variedad."""
    from datetime import timedelta
    desde = (date.today() - timedelta(days=7)).isoformat()
    elegidos, nombres, por_tienda = [], set(), {}
    for c in sorted(actuales, key=lambda c: c.get("puntos", 0), reverse=True):
        if (c.get("desde") or "") < desde or (plat and plat_slug(c) != plat):
            continue
        nombre = slug_juego(c["titulo"])[:40]
        if nombre in nombres or por_tienda.get(c["tienda"], 0) >= 4:
            continue
        nombres.add(nombre)
        por_tienda[c["tienda"]] = por_tienda.get(c["tienda"], 0) + 1
        elegidos.append(c)
        if len(elegidos) == n:
            break
    return elegidos


def pagina_semana(actuales: list[dict]) -> str:
    top = mejores_semana(actuales, 10)
    filas = "".join(
        f'<li><a href="/c/{c["slug"]}/"><b>{E(c["titulo"])}</b></a> — {euros(c["precio"])} '
        f'<span class="t-dto en-linea">-{c["descuento"]}%</span> en {E(c["tienda"])}</li>' for c in top)
    bloques = ""
    for s, n, _ in PLATAFORMAS:
        lista = mejores_semana(actuales, 4, s)
        if len(lista) >= 2:
            bloques += (f'<h2 class="titulo-sec">Lo mejor de la semana en {n}</h2><div class="rejilla">{"".join(tarjeta(c) for c in lista)}</div>'
                        f'<p class="mas"><a href="/plataforma/{s}/">Todos los chollos de {n} →</a></p>')
    preguntas = [
        ("¿Cómo elegís los mejores chollos de la semana?",
         "Un robot revisa los precios cada 15 minutos. De las rebajas que han aparecido en los últimos 7 días y siguen activas, "
         "elegimos las que combinan más descuento y más ahorro en euros, sin repetir producto."),
        ("¿Cada cuánto se actualiza esta lista?",
         "Cada vez que revisamos precios. Además, cada domingo publicamos el resumen de la semana en nuestro canal de Telegram."),
        ("¿Siguen disponibles estas ofertas?",
         "Solo mostramos ofertas que seguían activas en la última revisión, pero los precios pueden cambiar en cualquier momento: manda el de la tienda."),
    ]
    cuerpo = f"""<div class="ancho"><nav class="migas"><a href="/">Inicio</a> › Mejores chollos de la semana</nav>
<section class="cabecera-lista"><h1>🏆 Los mejores chollos gaming de la semana</h1>
<p>Los botines más gordos de los últimos 7 días que siguen activos: juegos, consolas y accesorios con rebaja de verdad en tiendas españolas. Actualizado el {hoy_largo()}.</p></section>
<h2 class="titulo-sec">Top 10 de la semana</h2>
<div class="rejilla top10">{"".join(tarjeta(c) for c in top)}</div>
{bloques}
{banda_alertas()}
{faq_html(preguntas)}
<p class="nota">#publi · Los enlaces son de afiliado: si compras a través de ellos podemos recibir una comisión, sin coste extra para ti.</p></div>
{itemlist_ld(top)}
{migas_ld([("Inicio", "/"), ("Mejores chollos de la semana", "/mejores-chollos-semana/")])}"""
    nombres = ", ".join(c["titulo"][:40] for c in top[:2])
    return pagina(f"Mejores chollos gaming de la semana ({hoy_largo()}) | {config.MARCA}", cuerpo,
                  f"Top 10 chollos de videojuegos y consolas de la semana: {nombres} y más. Rebajas reales que siguen activas.",
                  "/mejores-chollos-semana/", imagen=top[0].get("imagen", "") if top else "")


DIAS_SEMANA = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]


def fecha_hora(iso: str) -> str:
    """'2026-12-10T16:00:00.000Z' -> 'jueves 10 dic, 17:00' (hora de Madrid)."""
    from datetime import datetime
    from zoneinfo import ZoneInfo
    d = datetime.fromisoformat(iso.replace("Z", "+00:00")).astimezone(ZoneInfo(config.ZONA))
    return f"{DIAS_SEMANA[d.weekday()]} {d.day} {MESES[d.month - 1]}, {d:%H:%M}"


def tarjeta_gratis(j: dict) -> str:
    img = f'<img src="{E(j["imagen"])}" alt="" loading="lazy">' if j.get("imagen") else '<span class="sinimg">🎁</span>'
    if j["estado"] == "ahora":
        cuando = f'Gratis hasta el {fecha_hora(j["hasta"])}' if j.get("hasta") else "Gratis por tiempo limitado"
        boton = f'<a class="t-ir" href="{E(j["url"])}" rel="nofollow noopener" target="_blank">Conseguir gratis</a>'
    else:
        cuando = f'Gratis desde el {fecha_hora(j["desde"])}' if j.get("desde") else "Gratis muy pronto"
        boton = f'<a class="t-ir t-ir-sec" href="{E(j["url"])}" rel="nofollow noopener" target="_blank">Ver en la tienda</a>'
    valor = f'<s>{euros(j["valor"])}</s>' if j.get("valor") else ""
    desc = f'<p class="t-desc">{E(j["desc"])}</p>' if j.get("desc") else ""
    return f"""<article class="tarjeta gratis">
<a class="t-img" href="{E(j["url"])}" rel="nofollow noopener" target="_blank">{img}<span class="t-dto">{"GRATIS" if j["estado"] == "ahora" else "PRÓXIMO"}</span></a>
<div class="t-cuerpo"><div class="t-meta"><span class="tienda">{E(j["tienda"])}</span><span class="chapa">{E(j["plataforma"])}</span></div>
<h3>{E(j["titulo"])}</h3>{desc}
<div class="t-precio"><b>0 €</b>{valor}</div>
<div class="t-pie"><span class="ahorro">{cuando}</span>{boton}</div></div></article>"""


def pagina_gratis(juegos: list[dict]) -> str:
    ahora_ = [j for j in juegos if j["estado"] == "ahora"]
    pronto = [j for j in juegos if j["estado"] == "pronto"]
    total = sum(j.get("valor") or 0 for j in ahora_)
    resumen = (f"Ahora mismo hay <b>{len(ahora_)} juego{'s' if len(ahora_) != 1 else ''} gratis</b>"
               + (f", que valen {euros(total)} en total" if total else "") + "." if ahora_ else
               "Ahora mismo no hay juegos gratis para quedarse: vuelve en unos días o únete al canal y te avisamos.")
    bloque_ahora = f'<div class="rejilla rejilla-gratis">{"".join(tarjeta_gratis(j) for j in ahora_)}</div>' if ahora_ else ""
    bloque_pronto = (f'<h2 class="titulo-sec">⏳ Próximamente gratis</h2><div class="rejilla rejilla-gratis prox">{"".join(tarjeta_gratis(j) for j in pronto)}</div>'
                     if pronto else "")
    preguntas = [
        ("¿Los juegos gratis de Epic Games son para siempre?",
         "Sí. Si lo añades a tu biblioteca mientras está gratis, el juego es tuyo para siempre aunque luego vuelva a costar dinero. Solo necesitas una cuenta gratuita de Epic Games."),
        ("¿Cuándo da Epic Games juegos gratis?",
         "Cada jueves a las 17:00 (hora peninsular) Epic cambia los juegos gratis de la semana. En Navidad suele regalar un juego distinto cada día, los «juegos misteriosos»."),
        ("¿Hay juegos gratis en Steam o GOG?",
         "Sí, de vez en cuando Steam y GOG regalan juegos durante unos días. Los añadimos aquí en cuanto aparecen."),
        ("¿Tengo que pagar algo o dar mi tarjeta?",
         "No. Basta con iniciar sesión en la tienda y pulsar «Obtener» o «Añadir a la biblioteca». Si una tienda te pide la tarjeta para un juego gratis, desconfía."),
        ("¿Cómo me entero de los juegos gratis sin entrar cada día?",
         "Únete a nuestro canal de Telegram: publicamos los juegos gratis en cuanto salen, junto con los mejores chollos del día."),
    ]
    cuerpo = f"""<div class="ancho"><nav class="migas"><a href="/">Inicio</a> › Juegos gratis</nav>
<section class="cabecera-lista"><h1>🎁 Juegos gratis hoy para PC</h1>
<p>Juegos que puedes conseguir gratis y quedártelos para siempre en Epic Games Store, Steam, GOG y más. {resumen} Actualizado el {hoy_largo()}.</p></section>
{bloque_ahora}
{bloque_pronto}
<section class="texto"><h2>Cómo conseguir un juego gratis</h2><ol>
<li>Pulsa <b>«Conseguir gratis»</b> y entra en la tienda (Epic Games, Steam, GOG…).</li>
<li>Inicia sesión o crea una cuenta gratuita.</li>
<li>Pulsa <b>«Obtener»</b> o <b>«Añadir a la biblioteca»</b>. No hace falta tarjeta.</li>
<li>El juego queda en tu biblioteca para siempre: puedes descargarlo cuando quieras.</li></ol>
<p>Epic Games cambia sus juegos gratis cada jueves a las 17:00. Los de Steam, GOG y otras tiendas aparecen sin fecha fija y duran pocos días, así que lo mejor es <a href="https://t.me/{CANAL}">seguir el canal</a>.</p></section>
{faq_html(preguntas)}
<section class="banda"><div><h2>Que no se te escape ninguno</h2><p>Avisamos de los juegos gratis y de los mejores chollos en el canal de Telegram.</p></div><a class="btn-oro" href="https://t.me/{CANAL}">Unirme en Telegram</a></section>
<p class="nota">Datos de Epic Games Store y de <a href="https://www.gamerpower.com" rel="nofollow noopener">GamerPower</a>. Las fechas son en hora peninsular y las marca cada tienda.</p></div>
{migas_ld([("Inicio", "/"), ("Juegos gratis", "/juegos-gratis/")])}"""
    nombres = ", ".join(j["titulo"] for j in ahora_[:2])
    desc = (f"Juegos gratis hoy: {nombres}" + (" y más" if len(ahora_) > 2 else "") + ". Gratis para siempre en Epic Games, Steam y GOG. Actualizado cada día."
            if ahora_ else "Juegos gratis para PC en Epic Games, Steam y GOG para quedártelos para siempre. Actualizado cada día.")
    return pagina(f"Juegos gratis hoy: Epic Games, Steam y GOG | {config.MARCA}", cuerpo, desc, "/juegos-gratis/",
                  imagen=ahora_[0]["imagen"] if ahora_ else "")


def _segunda_mano_html(d: dict, descr: dict) -> str:
    """Bloque «PS5 de segunda mano» de /stock-ps5/: precio de mercado en Wallapop y los anuncios
    a buen precio de vendedores con valoraciones (sin nombre ni fotos del vendedor)."""
    from motor.fuentes.wallapop import BUEN_PRECIO
    from motor.fuentes.stock_web import MODELOS
    if not d.get("cuando"):
        return ""
    merc = d["mercado"]
    filas_m = "".join(f'<tr><td>{E(m)}</td><td class="num">{euros(merc[m]["mediana"])}</td>'
                      f'<td class="num">hasta {euros(BUEN_PRECIO[m])}</td></tr>' for m in MODELOS if m in merc)
    tabla_m = (f'<table class="comparador"><thead><tr><th>Modelo</th><th>Lo normal en Wallapop</th>'
               f'<th>Buen precio</th></tr></thead><tbody>{filas_m}</tbody></table>') if filas_m else ""
    items = []
    for a in d["anuncios"]:
        mediana = (merc.get(a["modelo"]) or {}).get("mediana")
        ahorro = (f'<span class="wp-ahorro">{euros(mediana - a["precio"])} menos que lo normal</span>'
                  if mediana and mediana > a["precio"] else "")
        nota = f' · ⭐ {a["nota"]:.1f}'.replace(".", ",") if a.get("nota") else ""
        ciudad = f'📍 {E(a["ciudad"])} · ' if a.get("ciudad") else ""
        items.append(
            f'<article class="wp-anuncio"><div class="wp-cab"><span class="wp-modelo">{E(a["modelo"])}</span>'
            f'<b class="wp-precio">{euros(a["precio"])}</b></div>'
            f'<p class="wp-titulo">{E(a["titulo"][:90])}</p>{ahorro}'
            f'<ul class="wp-datos"><li>✅ Con envío de Wallapop (pago protegido)</li>'
            f'<li>👤 Vendedor con {a["valoraciones"]} valoraciones · {a["ventas"]} ventas{nota}</li>'
            f'<li>{ciudad}visto {fecha_hora(a["detectado"])}</li></ul>'
            f'<a class="btn-oro wp-ver" href="{E(a["url"])}" rel="nofollow noopener" target="_blank">Ver anuncio en Wallapop</a>'
            f'</article>')
    if items:
        lista = f'<div class="wp-lista">{"".join(items)}</div>'
    else:
        lista = ('<p class="st-estado st-no">Ahora mismo no hay ninguna a buen precio. '
                 'Te avisamos en <a href="https://t.me/BotinGamer">@BotinGamer</a>.</p>')
    return (f'<section class="st-modelo"><h2>♻️ PS5 de segunda mano en Wallapop</h2>'
            f'<p class="sub">Anuncios reales de las últimas 48 h que siguen a la venta · revisado {fecha_hora(d["cuando"])}</p>'
            f'{lista}{tabla_m}'
            f'<p class="nota">Filtro: con envío, vendedor con 5+ valoraciones y sin señales de estafa. '
            'Paga siempre con el envío de Wallapop, nunca por Bizum ni transferencia.</p>'
            '<p class="nota"><b>Aviso:</b> son anuncios de particulares en Wallapop. Botín Gamer no vende ni '
            'intermedia en estas compras y no se hace responsable de ellas: el trato es entre comprador y vendedor.</p></section>')


def _registro_stock_html(avisos: list[dict]) -> str:
    """Bitácora de los últimos avisos: a qué hora apareció cada PS5, dónde, a qué precio y cuándo se agotó."""
    if not avisos:
        return ""
    from datetime import datetime
    from zoneinfo import ZoneInfo
    filas = []
    for a in avisos:
        if a.get("agotado"):
            ini, fin = (datetime.fromisoformat(x) for x in (a["cuando"], a["agotado"]))
            mins = max(1, int((fin - ini).total_seconds() // 60) + 1)
            dura = f"menos de {mins} min" if mins < 90 else f"unas {round(mins / 60)} h"
            estado = (f'<span class="st-no">Agotada a las {fin.astimezone(ZoneInfo(config.ZONA)):%H:%M}</span>'
                      f'<br><span class="sub">duró {dura}</span>')
        else:
            estado = '<span class="st-si">Sin agotar aún</span>'
        filas.append(f'<tr><td>{fecha_hora(a["cuando"])}</td><td>{E(a["tienda"])}<br><span class="sub">{E(a["modelo"])}</span></td>'
                     f'<td class="num">{euros(a["precio"])}</td><td>{estado}</td></tr>')
    return ('<h2>Últimos avisos de stock</h2><p>Cada vez que una PS5 vuelve a una tienda a precio normal lo avisamos al momento. '
            'Así de rápido se han agotado las últimas:</p>'
            '<table class="comparador"><thead><tr><th>Visto</th><th>Tienda</th><th>Precio</th><th>Agotada</th></tr></thead>'
            f'<tbody>{"".join(filas)}</tbody></table>')


def _contador_stock_html(avisos: list[dict]) -> str:
    """Franja de arriba de /stock-ps5/: botón grande al bot y cuántas veces ha vuelto hoy y en la semana."""
    from datetime import datetime
    from zoneinfo import ZoneInfo
    zona = ZoneInfo(config.ZONA)
    hoy = datetime.now(zona).date()
    de_hoy = [a for a in avisos if datetime.fromisoformat(a["cuando"]).astimezone(zona).date() == hoy]
    if de_hoy:
        dato = f'Hoy ha vuelto <b>{len(de_hoy)} {"vez" if len(de_hoy) == 1 else "veces"}</b>'
        duraciones = [(datetime.fromisoformat(a["agotado"]) - datetime.fromisoformat(a["cuando"])).total_seconds() // 60 + 1
                      for a in de_hoy if a.get("agotado")]
        if duraciones:
            dato += f' · la más corta duró <b>{int(min(duraciones))} min</b>'
    else:
        dato = "Hoy aún no ha vuelto"
    if avisos:
        dato += f' · {len(avisos)} {"vez" if len(avisos) == 1 else "veces"} en los últimos 7 días'
    return ('<section class="banda st-cta"><div><h2>🚨 Recibe el aviso en segundos por Telegram</h2>'
            f'<p>{dato}. Cuando vuelve, suele agotarse en minutos: con el aviso llegas a tiempo. Gratis y sin registro.</p></div>'
            '<a class="btn-oro" href="https://t.me/BotinGamerBot?start=stock_web">🔔 Avisarme por Telegram</a></section>')


def pagina_stock() -> str:
    """/stock-ps5/: si hay PS5 (Digital, con lector y Pro) en cada tienda ahora mismo y cuántos días ha habido."""
    from motor import stock
    from motor.fuentes.stock_web import MODELOS, PVP
    r = stock.resumen_web()
    rev = r["revision"].get("cuando")
    cuando = fecha_hora(rev) if rev else hoy_largo()
    descr = {"PS5 Digital": "Slim · 825 GB · sin lector de discos", "PS5 con lector": "Slim · 1 TB · con lector de discos",
             "PS5 Pro": "2 TB · sin lector (se puede añadir)"}
    con_stock = []
    tarjetas = []
    for m in MODELOS:
        filas = r["filas"].get(m, [])
        hay = [e for e in filas if e["disponible"] and stock.a_precio_de_tienda(e)]
        if hay:
            con_stock.append(m)
            cab = (f'<p class="st-estado st-si">✅ Hay stock en <b>{E(", ".join(sorted({e["tienda"] for e in hay})))}</b>'
                   f' desde {euros(hay[0]["precio"])}</p>')
        else:
            cab = '<p class="st-estado st-no">❌ Agotada en todas las tiendas que vigilamos</p>'
        lineas = []
        for e in filas:
            ok = e["disponible"] and stock.a_precio_de_tienda(e)
            estado = ('<span class="st-si">En stock</span>' if ok else
                      '<span class="st-no">Revendedor</span>' if e["disponible"] else '<span class="st-no">Agotada</span>')
            boton = (f'<a class="t-ir" href="{E(e["url"])}" rel="sponsored nofollow noopener" target="_blank">Comprar</a>' if ok
                     else f'<a class="st-ver" href="{E(e["url"])}" rel="sponsored nofollow noopener" target="_blank">Ver ficha</a>')
            mk = (f'<br><span class="sub">* Marketplace: {E(e["marketplace"])}</span>' if e.get("marketplace") else "")
            lineas.append(f'<tr{" class=mejor" if ok else ""}><td>{E(e["tienda"])}{"*" if mk else ""}{mk}</td><td>{estado}</td>'
                          f'<td class="num">{euros(e["precio"])}</td><td>{boton}</td></tr>')
        tabla = (f'<details class="plegable"{" open" if hay else ""}><summary>Ver las {len(lineas)} tiendas que vigilamos</summary>'
                 f'<table class="comparador"><thead><tr><th>Tienda</th><th>Stock</th><th>Precio</th><th></th></tr></thead>'
                 f'<tbody>{"".join(lineas)}</tbody></table></details>' if lineas else
                 '<p class="nota">Aún no tenemos datos de este modelo: los vamos recogiendo en cada pasada.</p>')
        foto = next((e["imagen"] for t in ("PlayStation Direct", "Amazon") for e in filas if e["tienda"] == t and e.get("imagen")),
                    next((e["imagen"] for e in filas if e.get("imagen")), ""))
        foto = (f'<span class="st-foto"><img src="{E(foto)}" alt="{E(m)}" loading="lazy" referrerpolicy="no-referrer" '
                f'onerror="this.remove()"></span>' if foto else "")
        tarjetas.append(f'<section class="st-modelo">{foto}<h2>{E(m)}</h2><p class="sub">{descr[m]} · precio oficial {euros(PVP[m])}</p>'
                        f'{cab}{tabla}<p><a class="btn-oro" href="https://t.me/BotinGamerBot?start=stock_web">🔔 Avísame cuando vuelva</a></p></section>')
    if con_stock:
        resumen = f'Hoy, {cuando}: <b>hay stock de {E(" y ".join(con_stock))}</b> a precio de tienda. Corre, que vuela.'
    else:
        resumen = f'Hoy, {cuando}: <b>la PS5 no tiene stock</b> a precio de tienda en ninguna de las tiendas que vigilamos.'
    dias, dt, ultima = r["dias"], r["dias_tienda"], r["ultima"]
    if dt:
        filas_h = "".join(f'<tr><td>{E(t)}</td><td class="num">{n} de {dias}</td><td>{fecha_corta(ultima[t])}</td></tr>'
                          for t, n in sorted(dt.items(), key=lambda x: -x[1]))
        historial = (f'<h2>¿Dónde vuelve más la PS5?</h2><p>Días con alguna PS5 en stock a precio de tienda en los últimos {dias} días que llevamos vigilando:</p>'
                     f'<table class="comparador"><thead><tr><th>Tienda</th><th>Días con stock</th><th>Última vez</th></tr></thead><tbody>{filas_h}</tbody></table>')
    else:
        historial = (f'<h2>¿Dónde vuelve más la PS5?</h2><p>Llevamos {dias or 1} día{"s" if dias != 1 else ""} vigilando y aún no ha vuelto a ninguna tienda. '
                     'Aquí verás cuántos días ha tenido stock cada una.</p>')
    segunda = _segunda_mano_html(stock.segunda_mano_web(), descr)
    registro = _registro_stock_html(stock.registro())
    tiendas = ", ".join(r["revision"].get("tiendas") or [])
    preguntas = [
        ("¿Dónde hay stock de PS5 hoy?",
         "Arriba tienes cada modelo (Digital, con lector y Pro) con el estado de cada tienda: PlayStation Direct y GAME las miramos cada 30 segundos, El Corte Inglés cada minuto y el resto cada 15 minutos. Si pone «En stock», puedes comprarla ya."),
        ("¿Cómo me entero cuando vuelva el stock de PS5?",
         "Escribe /stock a @BotinGamerBot en Telegram y te mandamos un mensaje privado en cuanto vuelva a alguna tienda. También lo publicamos al momento en el canal @BotinGamer."),
        ("¿Por qué no hay stock de PS5?",
         "Sony está mandando menos consolas a las tiendas porque la memoria escasea, y la salida de GTA 6 ha disparado la demanda. Cuando una tienda repone, las unidades suelen durar minutos."),
        ("¿Qué es «precio de tienda»?",
         "Solo contamos la consola nueva que vende la propia tienda a un precio normal. Si alguien la revende muy por encima del precio oficial, no lo damos como stock."),
        ("¿Merece la pena una PS5 de segunda mano?",
         "Sí, si está a buen precio y el vendedor tiene buenas valoraciones. Solo enseñamos anuncios de Wallapop con envío, por debajo del precio de mercado y de vendedores con al menos 5 valoraciones y sin señales de estafa. Paga siempre con el envío de Wallapop, nunca por Bizum o transferencia."),
        ("¿Cuál es el precio oficial de la PS5?",
         f"PS5 Digital, {euros(PVP['PS5 Digital'])}; PS5 con lector, {euros(PVP['PS5 con lector'])}; PS5 Pro, {euros(PVP['PS5 Pro'])}. Algunas tiendas la venden en pack con juegos o con seguro, por eso puede salir algo más cara."),
    ]
    cuerpo = f"""<div class="ancho estrecho"><nav class="migas"><a href="/">Inicio</a> › <a href="/precios/">Precios hoy</a> › Stock de PS5</nav>
<h1>¿Hay stock de PS5? Dónde comprarla hoy</h1>
<p class="precio-hoy">{resumen}</p>
{_contador_stock_html(stock.registro())}
<p class="sub">Vigilamos de día y de noche si la PS5 Digital, la PS5 con lector y la PS5 Pro están disponibles: PlayStation Direct y GAME cada 30 segundos, El Corte Inglés cada minuto y el resto de tiendas cada 15 minutos. Última revisión completa: {cuando}.</p>
{registro}
<div class="st-modelos">{"".join(tarjetas)}</div>
{segunda}
{historial}
<section class="texto"><h2>Cómo lo vigilamos</h2>
<p>Leemos la ficha de la PS5 (cada 30 segundos en PlayStation Direct y GAME, cada minuto en El Corte Inglés y cada 15 minutos en las demás) en las tiendas que nos dejan hacerlo y los catálogos de las que trabajan con nosotros{(" (en la última pasada: " + E(tiendas) + ")") if tiendas else ""}. Solo cuenta la consola nueva vendida por la propia tienda a precio normal: los revendedores se quedan fuera. Si una tienda no deja ver su stock, no aparece.</p>
<p>¿Buscas otra consola? Mira el <a href="/precios/">precio de las consolas hoy</a> o los <a href="/categoria/consolas/">chollos de consolas</a>.</p></section>
{faq_html(preguntas)}
<p class="nota">Algunos enlaces son de afiliado: si compras a través de ellos podemos recibir una comisión, sin coste extra para ti. El precio y el stock pueden cambiar en cualquier momento: manda lo que diga la tienda.</p></div>
{migas_ld([("Inicio", "/"), ("Precios hoy", "/precios/"), ("Stock de PS5", "/stock-ps5/")])}"""
    desc = (f"Stock de PS5 hoy: hay en {', '.join(con_stock)}. " if con_stock else "Stock de PS5 hoy: agotada en todas las tiendas que vigilamos. ") + \
        "Digital, con lector y Pro: PlayStation Direct y GAME revisadas cada 30 segundos. Aviso gratis por Telegram cuando vuelva."
    return pagina(f"¿Hay stock de PS5 hoy? Dónde comprarla | {config.MARCA}", cuerpo, desc, "/stock-ps5/")



def escribir(ruta: str, contenido: str):
    destino = config.SITIO / ruta.strip("/") / "index.html" if ruta.strip("/") else config.SITIO / "index.html"
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_text(contenido, encoding="utf-8")


def pagina_redirige(ruta: str) -> str:
    """Ficha que ya no existe: redirección inmediata (Google la trata como permanente) a una página fija."""
    url = E(config.DOMINIO + ruta)
    return (f'<!doctype html><html lang="es"><head><meta charset="utf-8"><link rel="canonical" href="{url}">'
            f'<meta http-equiv="refresh" content="0;url={url}"><title>Esta oferta ha terminado</title></head>'
            f'<body><p>Esta oferta ha terminado. <a href="{url}">Mira las ofertas de ahora</a>.</p>'
            f'<script>location.replace({json.dumps(config.DOMINIO + ruta)})</script></body></html>')


def pagina_ir(destino: str) -> str:
    d = E(destino)
    return (f'<!doctype html><html lang="es"><head><meta charset="utf-8"><meta name="robots" content="noindex,nofollow">'
            f'<meta http-equiv="refresh" content="0;url={d}"><title>Yendo a la tienda…</title></head>'
            f'<body><p>Te llevamos a la tienda… Si no pasa nada, <a href="{d}" rel="sponsored nofollow">pulsa aquí</a>.</p>'
            f'<script>location.replace({json.dumps(destino)})</script></body></html>')


def generar():
    actuales = cargar(ACTUALES, [])
    publicados = cargar(CHOLLOS, [])
    vigentes = {c["clave"] for c in actuales}
    disponibles = cargar(DISPONIBLES, {})   # clave -> precio de lo leído en la última pasada

    if config.SITIO.exists():
        shutil.rmtree(config.SITIO)
    shutil.copytree(config.ESTATICO, config.SITIO)
    # tarjetas de Instagram: se guardan en datos/ para que sigan en la web en las pasadas siguientes
    # (Instagram/Make pueden leerlas más tarde, p. ej. al reprocesar la cola); 3 días y fuera
    tarjetas = config.DATOS / "tarjetas_ig"
    if tarjetas.exists():
        from datetime import timedelta
        limite = (date.today() - timedelta(days=3)).isoformat()
        (config.SITIO / "img" / "t").mkdir(parents=True, exist_ok=True)
        for f in tarjetas.glob("*.jpg"):
            if f.name[:10] < limite:   # el nombre empieza por la fecha: «2026-12-05__slug.jpg»
                f.unlink()
            else:
                shutil.copy2(f, config.SITIO / "img" / "t" / f.name.split("__", 1)[-1])

    escribir("/", portada(actuales))
    escribir("/alertas/", pagina_alertas())
    escribir("/telegram/", pagina_telegram(actuales))  # llegada de anuncios: noindex, fuera del sitemap
    try:
        juegos_gratis = gratis.actuales()
    except Exception as e:  # sin la página de gratis la web se publica igual
        print(f"[gratis] falló: {type(e).__name__}")
        juegos_gratis = []
    escribir("/juegos-gratis/", pagina_gratis(juegos_gratis))
    escribir("/mejores-chollos-semana/", pagina_semana(actuales))
    try:
        escribir("/stock-ps5/", pagina_stock())
    except Exception as e:
        print(f"[web] /stock-ps5/ falló: {type(e).__name__}: {e}")
    try:
        from motor import blog
        rutas_blog = blog.generar(escribir)
    except Exception as e:  # sin blog la web se publica igual
        print(f"[web] blog falló: {type(e).__name__}: {e}")
        rutas_blog = []
    escribir("/afiliacion/", pagina_afiliacion())
    escribir("/aviso-legal/", pagina_aviso_legal())
    escribir("/privacidad/", pagina_privacidad())
    escribir("/terminos/", pagina_terminos())
    escribir("/cookies/", pagina_cookies())
    sorteo = (getattr(config, "SORTEO", None) or {}).get("publicar")
    if sorteo:
        escribir("/sorteo/", pagina_sorteo())
    urls = (["/sorteo/"] if sorteo else []) + ["/", "/alertas/", "/juegos-gratis/", "/stock-ps5/", "/mejores-chollos-semana/", "/afiliacion/", "/aviso-legal/", "/privacidad/", "/terminos/", "/cookies/"] + rutas_blog

    modelos = cargar(CONSOLAS, {})
    fotos = cargar(config.DATOS / "consolas_fotos.json", dict(FOTOS_CONSOLAS))
    for slug, m in modelos.items():
        img = next((o.get("imagen") for o in m.get("ofertas", []) if o.get("imagen")), "")
        if img:
            fotos[slug] = img
        m["foto"] = fotos.get(slug, "")
    if modelos:
        guardar(config.DATOS / "consolas_fotos.json", fotos)
        escribir("/precios/", pagina_precios(modelos))
        urls.append("/precios/")
        for slug, m in modelos.items():
            escribir(f"/precio/{slug}/", pagina_precio(slug, m, modelos))
            urls.append(f"/precio/{slug}/")

    todos = {c["clave"]: c for c in publicados}
    todos.update({c["clave"]: c for c in actuales})

    # Una página fija por juego que junta todas sus ofertas. El archivo datos/juegos.json la
    # mantiene para siempre aunque sus ofertas caduquen: estas son las páginas que posicionan.
    archivo = cargar(ARCHIVO_JUEGOS, {})
    juego_de = {}
    for c in todos.values():
        if es_juego(c):
            nombre = nombre_juego(c["titulo"])
            sj = slug_juego(nombre)
            if len(sj) >= 3:
                j = archivo.setdefault(sj, {"nombre": nombre, "ofertas": {}})
                j["ofertas"][c["clave"]] = {k: c.get(k) for k in CAMPOS_ARCHIVO}
                juego_de[c["clave"]] = (sj, j["nombre"])
    for j in archivo.values():  # solo las 15 ofertas más recientes de cada juego
        recientes = sorted(j["ofertas"].values(), key=lambda o: o.get("visto") or "", reverse=True)[:15]
        j["ofertas"] = {o["clave"]: o for o in recientes}
    guardar(ARCHIVO_JUEGOS, archivo)
    historial = cargar(config.DATOS / "historial.json", {})
    for sj, j in archivo.items():
        ofertas = [todos.get(k, o) for k, o in j["ofertas"].items()]
        escribir(f"/juego/{sj}/", pagina_juego(sj, j["nombre"], ofertas, vigentes, historial, set(todos)))
        urls.append(f"/juego/{sj}/")

    # Plataformas, categorías y subpáginas. datos/secciones.json guarda los últimos botines de cada
    # sección aunque caduquen, para que ninguna página se quede vacía (y Google vea contenido estable).
    vivas = {c["slug"] for c in todos.values()}
    secciones = cargar(ARCHIVO_SECCIONES, {})

    def seccion(clave, lista_todos):
        guardadas = secciones.setdefault(clave, {})
        for c in lista_todos:
            guardadas[c["clave"]] = {k: c.get(k) for k in CAMPOS_ARCHIVO}
        recientes = sorted(guardadas.values(), key=lambda o: o.get("visto") or "", reverse=True)[:30]
        secciones[clave] = {o["clave"]: o for o in recientes}
        return [o for o in recientes if o["clave"] not in vigentes][:15]

    def juegos_de(filtro):
        """[(nombre, slug, imagen)]: primero los que tienen portada y oferta más reciente."""
        sale = []
        for sj, j in archivo.items():
            os_ = [o for o in j["ofertas"].values() if filtro(o)]
            if os_:
                o = max(os_, key=lambda o: (bool(o.get("imagen")), o.get("visto") or ""))
                sale.append((j["nombre"], sj, o.get("imagen") or "", o.get("visto") or ""))
        sale.sort(key=lambda x: (not x[2], x[3]), reverse=False)
        sale.sort(key=lambda x: (bool(x[2]), x[3]), reverse=True)
        return [x[:3] for x in sale]

    escaparate = [j for j in cargar(config.DATOS / "joyas_escaparate.json", []) if j.get("stock") and j.get("url")]

    def joyas_de(plat, tipo=None):
        sale = []
        for j in escaparate:
            c = {"titulo": j["nombre"], "plataforma": "retro" if j.get("retro") else ""}
            if plat_slug(c) == plat and (tipo is None or tipo(c)):
                sale.append(j)
        return sale

    por_tipo = {}  # juegos/accesorios/consolas -> subpáginas creadas, para enlazarlas desde las categorías
    for s, n, largo in PLATAFORMAS:
        lista = [c for c in actuales if plat_slug(c) == s]
        ruta = f"/plataforma/{s}/"
        subs = []
        if s in SUBPAGINAS:
            tipo, partes = SUBPAGINAS[s]
            hechas_subs = []
            for ss, sn, sseo in partes:
                sub_lista = [c for c in lista if tipo(c) == ss]
                sruta = f"{ruta}{ss}/"
                sub_vistos = seccion(f"{s}/{ss}", [c for c in todos.values() if plat_slug(c) == s and tipo(c) == ss])
                if len(sub_lista) + len(sub_vistos) < 3:
                    continue  # página demasiado pobre: no se crea hasta que tenga algo que enseñar
                hechas_subs.append((ss, sn, sseo, sruta, sub_lista, sub_vistos))
            for ss, sn, sseo, sruta, sub_lista, sub_vistos in hechas_subs:
                escribir(sruta, listado(sn, sseo["texto"], sub_lista, sruta, plat=s, seo=sseo, migas=[(f"Chollos {n}", ruta)],
                                        subs=[(x[1], x[3], 0) for x in hechas_subs if x[0] != ss],
                                        vistos=sub_vistos, vivas=vivas, juego_de=juego_de,
                                        joyas=joyas_de(s, lambda c, ss=ss, tipo=tipo: tipo(c) == ss)))
                urls.append(sruta)
                subs.append((sn, sruta, len(sub_lista)))
                por_tipo.setdefault(ss, []).append((n, sruta, len(sub_lista)))
        escribir(ruta, listado(f"Chollos {n}", f"Ofertas de {largo} revisadas cada 15 minutos: juegos, consolas y accesorios con descuento.",
                               lista, ruta, plat=s, seo=SEO.get(s), subs=subs,
                               vistos=seccion(s, [c for c in todos.values() if plat_slug(c) == s]), vivas=vivas, juego_de=juego_de,
                               juegos=juegos_de(lambda o, s=s: plat_slug(o) == s), joyas=joyas_de(s)))
        urls.append(ruta)
    for s, n, txt in CATEGORIAS:
        lista = [c for c in actuales if cat_slug(c) == s]
        escribir(f"/categoria/{s}/", listado(f"Ofertas en {n.lower()}", f"Chollos en {txt}, revisados cada 15 minutos.", lista, f"/categoria/{s}/",
                                             cat=s, seo=SEO.get(s), subs=por_tipo.get(s, []), vistos=seccion("c/" + s, [c for c in todos.values() if cat_slug(c) == s]),
                                             vivas=vivas, juego_de=juego_de))
        urls.append(f"/categoria/{s}/")
    guardar(ARCHIVO_SECCIONES, secciones)

    # Fichas: las de ahora se generan; las que ya no existen redirigen a su juego, plataforma o
    # categoría (datos/fichas.json recuerda adónde), para no dejar un 404 en Google.
    destinos = cargar(ARCHIVO_FICHAS, {})
    redirecciones = []
    for c in todos.values():
        ps, cs = plat_slug(c), cat_slug(c)
        rel = [r for r in actuales if r["clave"] != c["clave"] and (plat_slug(r) == ps if ps else cat_slug(r) == cs)][:4]
        escribir(f"/c/{c['slug']}/", ficha(c, rel, c["clave"] in vigentes, juego_de.get(c["clave"]),
                                                 disponibles.get(c["clave"])))
        redirecciones.append(f"/ir/{c['clave']} {c['url_afiliado']} 302")
        urls.append(f"/c/{c['slug']}/")
        destinos[c["slug"]] = (f"/juego/{juego_de[c['clave']][0]}/" if c["clave"] in juego_de else
                               f"/plataforma/{ps}/" if ps else f"/categoria/{cs}/" if cs else "/")
    guardar(ARCHIVO_FICHAS, destinos)
    for slug, destino in destinos.items():
        if slug not in vivas:
            escribir(f"/c/{slug}/", pagina_redirige(destino))

    hechas = {c["clave"] for c in todos.values()}
    for m in modelos.values():
        for o in m["ofertas"]:
            if o["clave"] not in hechas:
                redirecciones.append(f"/ir/{o['clave']} {o['url_afiliado']} 302")
                hechas.add(o["clave"])
    # enlaces cortos propios para vídeos y redes (datos/enlaces_cortos.json: nombre -> url de afiliado)
    for nombre, url in cargar(config.RAIZ / "datos" / "enlaces_cortos.json", {}).items():
        if nombre not in hechas:
            redirecciones.append(f"/ir/{nombre} {url} 302")
    (config.SITIO / "_redirects").write_text("\n".join(redirecciones) + "\n", encoding="utf-8")
    # GitHub Pages no lee _redirects: cada /ir/<clave>/ es una página que salta a la tienda
    for linea in redirecciones:
        ruta, resto = linea.split(" ", 1)
        escribir(ruta + "/", pagina_ir(resto.rsplit(" ", 1)[0]))

    # chollos vigentes en JSON para el bot de alertas (Cloudflare Worker en bot/)
    (config.SITIO / "datos").mkdir(exist_ok=True)
    ligeros = [{
        "clave": c["clave"], "titulo": c["titulo"], "precio": c["precio"], "precio_ref": c["precio_ref"],
        "descuento": c["descuento"], "plataforma": plat_slug(c), "categoria": cat_slug(c),
        "tienda": c["tienda"], "tienda_ref": c.get("tienda_ref"), "url": f"{config.DOMINIO}/c/{c['slug']}/",
    } for c in actuales]
    (config.SITIO / "datos" / "chollos.json").write_text(json.dumps(ligeros, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    # índice para /precio del bot: todo lo que tiene ficha + las consolas tienda por tienda, con el
    # mínimo que hemos visto (historial.json) para decir si está bien de precio
    def minimo(clave, precio):
        ps = [p for _, p in (historial.get(clave) or []) if p]
        return min(ps + [precio])

    def dias(clave):  # cuántos días de historial tenemos: con menos de 3 no decimos «el más bajo»
        return len({d for d, _ in (historial.get(clave) or [])})
    indice = [{
        "t": c["titulo"], "ti": c["tienda"], "p": c["precio"], "m": minimo(c["clave"], c["precio"]), "n": dias(c["clave"]),
        "v": c["clave"] in vigentes, "pl": plat_slug(c), "u": f"{config.DOMINIO}/c/{c['slug']}/",
    } for c in todos.values() if c.get("precio")]
    for m in modelos.values():
        for o in m["ofertas"]:
            if o.get("precio"):
                indice.append({"t": o["titulo"], "ti": o["tienda"], "p": o["precio"], "m": minimo(o["clave"], o["precio"]), "n": dias(o["clave"]),
                               "v": True, "pl": "", "u": f"{config.DOMINIO}/ir/{o['clave']}/"})
    (config.SITIO / "datos" / "precios.json").write_text(json.dumps(indice, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    try:  # avisos de stock de PS5 de las últimas 48 h: el Worker los manda por privado a quien hizo /stock
        from motor import stock
        (config.SITIO / "datos" / "stock.json").write_text(json.dumps(stock.recientes(), ensure_ascii=False), encoding="utf-8")
    except Exception as e:
        print(f"[web] stock.json falló: {type(e).__name__}")
    mapa = "".join(f"<url><loc>{config.DOMINIO}{E(u)}</loc></url>" for u in urls)
    (config.SITIO / "sitemap.xml").write_text(
        f'<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{mapa}</urlset>',
        encoding="utf-8")
    print(f"[web] {len(actuales)} chollos vigentes, {len(todos)} fichas, {len(archivo)} juegos")
    return set(todos)
