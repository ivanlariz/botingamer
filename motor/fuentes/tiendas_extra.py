"""Más tiendas para el canal (petición del usuario, 8-dic-2026: «son todos MediaMarkt y Xtralife»).

  - Amazon: búsquedas de Videojuegos con el filtro de Amazon «20 % de descuento o más». El «antes» es el
    precio tachado que muestra la propia Amazon («Recomendado» o «Mediano»). Enlace con nuestra etiqueta.
  - Carrefour: la categoría de videojuegos y las ofertas de consolas; solo lo que vende Carrefour (no el
    marketplace) y con precio tachado. Aún sin afiliación: enlace normal y sin #publi.
  - TodoConsolas: su página de «bajadas de precio» (PrestaShop), con PVP tachado y EAN. Afiliación por Awin (22-dic-2026).

Estas páginas se leen con el proxy residencial (las IP de GitHub están bloqueadas) y pesan ~1 MB cada una,
así que solo se descargan cada CADA_MINUTOS; entre medias se reutiliza la última lectura (datos/tiendas_extra.json).
"""
import html
import re
from datetime import datetime, timedelta, timezone
from urllib.parse import quote_plus

from motor import config, detector
from motor.fuentes.stock_web import CON_PROXY, NAVEGADOR, PROXY, cffi
from motor.fuentes.tradedoubler import GAMING, PLAT_TITULO
from motor.modelo import Producto

import random
import time

import requests

CACHE = config.DATOS / "tiendas_extra.json"
CADA_MINUTOS = 115

# Amazon: nodo Videojuegos (599382031) + filtro p_8 (% de descuento), lo más vendido primero
AMAZON = [
    "https://www.amazon.es/s?i=videogames&rh=n%3A599382031%2Cp_8%3A20-99&s=popularity-rank&page={p}",
] + [f"https://www.amazon.es/s?k={quote_plus(k)}&i=videogames&rh=n%3A599382031%2Cp_8%3A20-99&page={{p}}"
     for k in ["nintendo switch 2", "ps5", "mando", "auriculares gaming",
               # 14-dic-2026: más búsquedas para que haya chollos de Amazon en la cola (salían ~8 frente a
               # 1.700 de Xtralife) y lleguemos a las 3 ventas de la Creators API
               "juegos ps5", "juegos nintendo switch", "xbox series", "steam deck", "volante",
               "teclado gaming", "raton gaming", "tarjeta regalo playstation"]]
AMAZON_PAGINAS = {0: 5, 1: 2, 2: 2}   # la búsqueda general, 5 páginas; Switch 2 y PS5, 2; las demás, 1
CARREFOUR = [
    "https://www.carrefour.es/gaming/videojuegos/cat6480002/c",
    "https://www.carrefour.es/gaming/videojuegos/cat6480002/c?offset=24",
    "https://www.carrefour.es/gaming/videojuegos/cat6480002/c?offset=48",
    "https://www.carrefour.es/gaming/consolas/oferta-consolas-ps5/cat33130256/c",
    "https://www.carrefour.es/gaming/consolas/oferta-consolas-switch/cat33130344/c",
]
TODOCONSOLAS = "https://www.todoconsolas.com/index.php?controller=prices-drop&page={p}"
TODOCONSOLAS_PAGINAS = 6

CONSOLA = re.compile(r"\bconsola\b", re.I)
ACCESORIO = re.compile(r"mando|auricular|cascos|rat[oó]n|teclado|funda|cargador|cable|volante|soporte|base de carga|"
                       r"tarjeta|micro ?sd|alfombrilla|silla|webcam|micr[oó]fono|joy-?con|protector", re.I)
NO_VALE = re.compile(r"tarjeta regalo|gift card|psn|eshop|recarga|suscripci[oó]n|reacondicionad", re.I)


def _num(txt) -> float | None:
    if not txt:
        return None
    m = re.search(r"\d[\d.]*,\d+|\d+", str(txt))
    return float(m.group(0).replace(".", "").replace(",", ".")) if m else None


def _categoria(titulo: str) -> str:
    if CONSOLA.search(titulo):
        return "Consolas"
    if ACCESORIO.search(titulo):
        return "Accesorios"
    return "Videojuegos"


def _plataforma(titulo: str) -> str:
    return next((pl for pl, rx in PLAT_TITULO if rx.search(titulo)), "")


def _sesion():
    return cffi.Session(impersonate="chrome") if cffi else requests.Session()


def _get(s, tienda: str, url: str) -> str | None:
    proxies = {"http": PROXY, "https": PROXY} if PROXY and tienda in CON_PROXY else None
    try:
        r = s.get(url, headers=NAVEGADOR, timeout=45, proxies=proxies)
    except Exception as e:
        print(f"[{tienda}] sin respuesta: {type(e).__name__}")
        return None
    if r.status_code != 200:
        print(f"[{tienda}] HTTP {r.status_code} en {url[:70]}")
        return None
    return r.text


def amazon(s) -> list[Producto]:
    productos, vistos, fallos = [], set(), 0
    for i, plantilla in enumerate(AMAZON):
        for p in range(1, AMAZON_PAGINAS.get(i, 1) + 1):
            if i or p > 1:
                time.sleep(random.uniform(4, 8))   # seguidas, Amazon responde 503
            t = _get(s, "Amazon", plantilla.format(p=p))
            if t is None and fallos < 1:   # un 503: se espera y se reintenta una vez
                fallos += 1
                time.sleep(25)
                t = _get(s, "Amazon", plantilla.format(p=p))
            if not t:
                break
            for c in re.split(r'(?=<div role="listitem" data-asin=")', t)[1:]:
                asin = re.search(r'data-asin="(\w{10})"', c)
                if not asin or asin.group(1) in vistos or "patrocinado" in c[:4000].lower():
                    continue
                tit = re.search(r'<h2[^>]*aria-label="([^"]+)"', c) or re.search(r"<h2[^>]*>\s*<span[^>]*>([^<]+)", c)
                pr = re.search(r'<span class="a-price"[^>]*><span class="a-offscreen">([^<]+)', c)
                antes = re.search(r'data-a-strike="true"[^>]*><span class="a-offscreen">([^<]+)', c)
                if not (tit and pr and antes):
                    continue
                titulo = html.unescape(tit.group(1)).strip()
                if NO_VALE.search(titulo) or not (GAMING.search(titulo) or _plataforma(titulo)):
                    continue   # el nodo Videojuegos de Amazon también trae juegos de mesa, cables...
                img = re.search(r'<img class="s-image" src="([^"]+)"', c)
                vistos.add(asin.group(1))
                productos.append(Producto(
                    tienda="Amazon", id_tienda=asin.group(1), titulo=titulo,
                    precio=_num(pr.group(1)), precio_antes=_num(antes.group(1)),
                    url_afiliado=f"https://www.amazon.es/dp/{asin.group(1)}?tag={config.AMAZON_TAG}",
                    imagen=img.group(1) if img else "", categoria=_categoria(titulo), plataforma=_plataforma(titulo),
                ))
    return productos


def carrefour(s) -> list[Producto]:
    from motor.blog import enlace_afiliado
    productos, vistos = [], set()
    for url in CARREFOUR:
        t = _get(s, "Carrefour", url)
        if not t:
            continue
        for c in t.split('<li class="product-card-list__item"')[1:]:
            u = re.search(r'href="(/[^"]+/([A-Z0-9]+-\d+)/p)"', c)
            tit = re.search(r'class="product-card__title-link"[^>]*>\s*([^<]+?)\s*</a>', c)
            ahora = re.search(r'prices__price--current"[^>]*>\s*([^<]+)', c)
            antes = re.search(r'prices__price--strikethrough"[^>]*>\s*([^<]+)', c)
            vendedor = re.search(r'feature-seller__name"[^>]*>\s*([^<]+?)\s*<', c)
            if not (u and tit and ahora and antes) or u.group(2) in vistos:
                continue
            if vendedor and vendedor.group(1).strip().lower() != "carrefour":
                continue   # marketplace: no es Carrefour quien lo vende
            titulo = html.unescape(tit.group(1)).strip()
            if NO_VALE.search(titulo):
                continue
            img = re.search(r'<img src="([^"]+)"', c)
            vistos.add(u.group(2))
            productos.append(Producto(
                tienda="Carrefour", id_tienda=u.group(2), titulo=titulo,
                precio=_num(ahora.group(1)), precio_antes=_num(antes.group(1)),
                url_afiliado=enlace_afiliado("https://www.carrefour.es" + u.group(1))[0],   # Awin (aprobado 10-dic)
                imagen=img.group(1) if img else "", categoria=_categoria(titulo), plataforma=_plataforma(titulo),
            ))
    return productos


def todoconsolas(s) -> list[Producto]:
    from motor.blog import enlace_afiliado
    productos, vistos = [], set()
    for p in range(1, TODOCONSOLAS_PAGINAS + 1):
        t = _get(s, "TodoConsolas", TODOCONSOLAS.format(p=p))
        if not t:
            break
        bloques = re.split(r"<(?:article|div)[^>]*js-product-miniature", t)[1:]
        for b in bloques:
            u = re.search(r'href="(https://www\.todoconsolas\.com/[^"]+?-(\d{8,14})\.html)"', b)
            n = re.search(r'itemprop="name"[^>]*>(?:<a[^>]*>)?([^<]+)', b)
            pr = re.search(r'itemprop="price"[^>]*content="([^"]+)"', b) or re.search(r'class="price"[^>]*>([^<]+)', b)
            pvp = re.search(r"striketh[^>]*>([^<]+)", b) or re.search(r"regular-price[^>]*>([^<]+)", b)
            if not (u and n and pr and pvp) or u.group(2) in vistos:
                continue
            titulo = html.unescape(n.group(1)).strip()
            if NO_VALE.search(titulo):
                continue
            img = re.search(r'data-full-size-image-url\s*=\s*"([^"]+)"', b) or re.search(r'<img src\s*=\s*"([^"]+)"', b)
            vistos.add(u.group(2))
            productos.append(Producto(
                tienda="TodoConsolas", id_tienda=u.group(2), titulo=titulo,
                precio=_num(pr.group(1)), precio_antes=_num(pvp.group(1)), ean=u.group(2).zfill(13),
                url_afiliado=enlace_afiliado(u.group(1))[0], imagen=img.group(1) if img else "",
                categoria=_categoria(titulo), plataforma=_plataforma(titulo),
            ))
        if len(bloques) < 24:
            break
    return productos


def leer(forzar: bool = False) -> list[Producto]:
    cache = detector.cargar(CACHE, {})
    ahora = datetime.now(timezone.utc)
    if not forzar and cache.get("cuando") and \
            ahora - datetime.fromisoformat(cache["cuando"]) < timedelta(minutes=CADA_MINUTOS):
        productos = [Producto(**p) for p in cache["productos"]]
        print(f"[tiendas extra] {len(productos)} productos de la última lectura ({cache['cuando'][11:16]} UTC)")
        return productos
    s = _sesion()
    productos, cuenta = [], {}
    for nombre, leer_tienda in [("Amazon", amazon), ("Carrefour", carrefour), ("TodoConsolas", todoconsolas)]:
        try:
            lista = [p for p in leer_tienda(s) if p.precio]
        except Exception as e:   # una tienda caída no para las demás
            print(f"[{nombre}] falló: {type(e).__name__}: {e}")
            lista = []
        if not lista:   # bloqueada o caída: se mantiene lo de la última lectura
            lista = [Producto(**p) for p in cache.get("productos", []) if p["tienda"] == nombre]
        cuenta[nombre] = len(lista)
        productos += lista
    detector.guardar(CACHE, {"cuando": ahora.isoformat(),
                             "productos": [{k: v for k, v in p.a_dict().items() if k not in ("clave", "slug")}
                                           for p in productos]})
    print(f"[tiendas extra] leídos: {cuenta}")
    return productos
