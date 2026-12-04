"""Instant Gaming: las «Ofertas del día» de su web, con nuestro código de afiliado.

Instant Gaming no da feed de productos a los afiliados (solo banners y un bot de
Discord), pero la página pública /es/ofertas-del-dia/ trae en el HTML unas 30
ofertas con título, foto, precio y descuento. Su robots.txt no la bloquea.

Para no pedirla en cada pasada (cada 15 min) se guarda en datos/instantgaming.json
y solo se vuelve a leer cada RELEER_HORAS. Entran las de rebaja fuerte.
"""
import html
import json
import re
from datetime import datetime, timedelta, timezone

import requests

from motor import config
from motor.fuentes.tradedoubler import PLAT_TITULO
from motor.modelo import Producto

URL = "https://www.instant-gaming.com/es/ofertas-del-dia/"
CACHE = config.DATOS / "instantgaming.json"
RELEER_HORAS = 3
DESCUENTO_MINIMO = 40   # solo botines gordos
CABECERAS = {
    "User-Agent": "Mozilla/5.0 (compatible; BotinGamerBot/1.0; +https://botingamer.es)",
    "Accept-Language": "es-ES,es;q=0.9",
}

ARTICULO = re.compile(r'<article\s+class="\s*item\s*"\s*>(.*?)</article>', re.S)
ENLACE = re.compile(r'href="(https://www\.instant-gaming\.com/es/(\d+)-[^"?]+)')
TITULO = re.compile(r'<span class="title" title="([^"]+)"')
IMAGEN = re.compile(r'data-src="([^"]+)"')
DESCUENTO = re.compile(r'class="discount">\s*-(\d+)%')
PRECIO = re.compile(r'class="\s*price\s*">\s*([\d.,]+)')
PLAT_IG = PLAT_TITULO + [
    ("Switch", re.compile(r"\bswitch\b", re.I)),
    ("Xbox Series", re.compile(r"xbox series|xbox one", re.I)),
    ("PC", re.compile(r"\bpc\b|steam|epic games|ubisoft connect|ea app|rockstar|\bgog\b", re.I)),
]


def _descargar() -> list[dict]:
    r = requests.get(URL, headers=CABECERAS, timeout=30)
    r.raise_for_status()
    ofertas = []
    for bloque in ARTICULO.findall(r.text):
        enlace, titulo, desc, precio = (ENLACE.search(bloque), TITULO.search(bloque),
                                        DESCUENTO.search(bloque), PRECIO.search(bloque))
        if not (enlace and titulo and desc and precio):
            continue
        img = IMAGEN.search(bloque)
        ofertas.append({
            "id": enlace.group(2),
            "url": enlace.group(1),
            "titulo": html.unescape(titulo.group(1)).strip(),
            "precio": float(precio.group(1).replace(",", "")),
            "descuento": int(desc.group(1)),
            # la portada grande (la del listado es 380x218)
            "imagen": img.group(1).replace("/380x218/", "/616x353/") if img else "",
        })
    return ofertas


def _ofertas() -> list[dict]:
    """Las ofertas guardadas si son recientes; si no, se vuelve a leer la página."""
    try:
        guardado = json.loads(CACHE.read_text(encoding="utf-8"))
        cuando = datetime.fromisoformat(guardado["cuando"])
        if datetime.now(timezone.utc) - cuando < timedelta(hours=RELEER_HORAS):
            return guardado["ofertas"]
    except (OSError, ValueError, KeyError):
        guardado = None
    try:
        ofertas = _descargar()
    except requests.RequestException as e:
        print(f"[instantgaming] no se pudo leer la página: {type(e).__name__}")
        return guardado["ofertas"] if guardado else []
    if ofertas:
        CACHE.write_text(json.dumps({"cuando": datetime.now(timezone.utc).isoformat(), "ofertas": ofertas},
                                    ensure_ascii=False, indent=1), encoding="utf-8")
    return ofertas


def leer() -> list[Producto]:
    productos = []
    for o in _ofertas():
        if o["descuento"] < DESCUENTO_MINIMO or o["descuento"] >= 100:
            continue
        titulo = o["titulo"]
        productos.append(Producto(
            tienda="Instant Gaming",
            id_tienda=o["id"],
            titulo=titulo,
            precio=o["precio"],
            # la página solo da el %: el precio de antes sale de ahí
            precio_antes=round(o["precio"] / (1 - o["descuento"] / 100), 2),
            url_afiliado=f"{o['url']}?igr={config.INSTANT_GAMING_REF}",
            imagen=o["imagen"],
            categoria="Juegos digitales",
            plataforma=next((pl for pl, rx in PLAT_IG if rx.search(titulo)), ""),
        ))
    print(f"[instantgaming] {len(productos)} ofertas de -{DESCUENTO_MINIMO}% o más")
    return productos
