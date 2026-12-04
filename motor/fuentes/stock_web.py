"""Stock de PS5 leyendo las páginas de las tiendas que no tienen feed (GAME, PcComponentes,
Amazon, El Corte Inglés, Fnac, Carrefour, Worten...).

Solo para el aviso de stock (motor/stock.py), no para chollos. Devuelve únicamente lo que
está DISPONIBLE y vendido por la propia tienda. Muchas tiendas bloquean a los programas
(403 de su antibots): esa tienda simplemente no cuenta en esa pasada y no se insiste
más allá de una petición normal. El log de Actions dice qué tienda responde y cuál no.
"""
import html as H
import json
import re

import requests

from motor.modelo import Producto

AMAZON_TAG = "botingamer-21"
NAVEGADOR = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
                           "Chrome/131.0 Safari/537.36",
             "Accept-Language": "es-ES,es;q=0.9",
             "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"}

# (tienda, página de búsqueda o categoría, lector)
PAGINAS = [
    ("GAME", "https://www.game.es/buscar/consola-ps5", "game"),
    ("GAME", "https://www.game.es/buscar/ps5-pro", "game"),
    ("PcComponentes", "https://www.pccomponentes.com/buscar/?query=consola%20ps5", "ldjson"),
    ("PcComponentes", "https://www.pccomponentes.com/buscar/?query=ps5%20pro", "ldjson"),
    ("Amazon", "https://www.amazon.es/s?k=consola+ps5&rh=p_6%3AA1AT7YVPFBWXBL", "amazon"),  # vendido por Amazon
    ("El Corte Inglés", "https://www.elcorteingles.es/videojuegos/consolas/ps5/", "ldjson"),
    ("Fnac", "https://www.fnac.es/n127487/Consolas-y-Videojuegos/Consolas-PS5", "ldjson"),
    ("Carrefour", "https://www.carrefour.es/videojuegos/ps5/consolas/cat20470001/c", "ldjson"),
    ("Worten", "https://www.worten.es/gaming/playstation/consolas-ps5", "ldjson"),
]

# solo la consola (los packs con mando extra sí valen; con >= 300 € no cuela un mando suelto)
NO_CONSOLA = re.compile(r"disco|drive|ssd|unidad de|portal|vr ?2|soporte|funda|base de carga|cargador|"
                        r"auricular|monitor|televisor|\btv\b|cable|cover|skin|licencia oficial|reacondicionad", re.I)
ES_PS5 = re.compile(r"playstation ?5|\bps5\b", re.I)

AGOTADO = re.compile(r"sold|outofstock|out_of_stock|agotad|unavailable|notavailable|discontinued|soon|preorder", re.I)


def _precio(v) -> float | None:
    try:
        return float(str(v).replace("€", "").replace(".", "").replace(",", ".")) if isinstance(v, str) and "," in v \
            else float(v)
    except (TypeError, ValueError):
        return None


def _game(texto: str, base: str) -> list[dict]:
    t = texto.replace('\\"', '"')
    items = []
    for m in re.finditer(r'\{"id":"(\d+)","title":"([^"]+)","url":"([^"]+)","src":"([^"]*)".*?"pricing":\{"current":([\d.]+)'
                         r'.*?"availability":"(\w+)"', t):
        id_, titulo, url, img, precio, disp = m.groups()
        items.append({"id": id_, "titulo": titulo, "url": "https://www.game.es" + url, "imagen": img,
                      "precio": float(precio), "disponible": not AGOTADO.search(disp), "estado": disp})
    return items


def _ldjson(texto: str, base: str) -> list[dict]:
    items = []

    def recorrer(n):
        if isinstance(n, list):
            for x in n:
                recorrer(x)
        elif isinstance(n, dict):
            if n.get("@type") == "Product" and n.get("offers"):
                o = n["offers"]
                o = o[0] if isinstance(o, list) else o
                vendedor = ((o.get("seller") or {}).get("name") or "") if isinstance(o.get("seller"), dict) else ""
                disp = str(o.get("availability") or "")
                img = n.get("image")
                items.append({"id": str(n.get("sku") or n.get("productID") or n.get("url") or n.get("name")),
                              "titulo": n.get("name") or "", "url": n.get("url") or o.get("url") or base,
                              "imagen": img[0] if isinstance(img, list) else (img or ""),
                              "precio": _precio(o.get("price") or o.get("lowPrice")),
                              "disponible": "InStock" in disp, "estado": disp.rsplit("/", 1)[-1], "vendedor": vendedor})
            for v in n.values():
                if isinstance(v, (dict, list)):
                    recorrer(v)

    for bloque in re.findall(r'<script[^>]*application/ld\+json[^>]*>(.*?)</script>', texto, re.S):
        try:
            recorrer(json.loads(bloque))
        except ValueError:
            continue
    return items


def _amazon(texto: str, base: str) -> list[dict]:
    items = []
    for bloque in re.split(r'(?=<div[^>]+data-asin="[A-Z0-9]{10}")', texto)[1:]:
        asin = re.search(r'data-asin="([A-Z0-9]{10})"', bloque).group(1)
        titulo = re.search(r'<h2[^>]*>.*?<span[^>]*>([^<]+)</span>', bloque, re.S)
        precio = re.search(r'<span class="a-offscreen">([\d.,]+)\s*€', bloque)
        img = re.search(r'<img[^>]+class="s-image"[^>]+src="([^"]+)"', bloque)
        if titulo and precio:  # sin precio = no disponible
            items.append({"id": asin, "titulo": H.unescape(titulo.group(1)).strip(),
                          "url": f"https://www.amazon.es/dp/{asin}?tag={AMAZON_TAG}",
                          "imagen": img.group(1) if img else "", "precio": _precio(precio.group(1)),
                          "disponible": True, "estado": "con precio"})
    return items


LECTORES = {"game": _game, "ldjson": _ldjson, "amazon": _amazon}


resumen: dict[str, str] = {}  # tienda -> cómo ha ido (se guarda en datos/stock_tiendas.json)
leidas: set[str] = set()  # tiendas que han respondido en esta pasada (lo que no sale en ellas está agotado)


def leer() -> list[Producto]:
    productos, vistos = [], set()
    leidas.clear()
    resumen.clear()
    for tienda, url, lector in PAGINAS:
        try:
            r = requests.get(url, headers=NAVEGADOR, timeout=25)
            r.encoding = "utf-8"
        except requests.RequestException as e:
            print(f"[stock_web] {tienda}: sin respuesta ({type(e).__name__})")
            resumen.setdefault(tienda, f"sin respuesta ({type(e).__name__})")
            continue
        if r.status_code != 200 or len(r.text) < 20000:
            print(f"[stock_web] {tienda}: bloqueado o vacío (HTTP {r.status_code}, {len(r.text)} bytes)")
            resumen.setdefault(tienda, f"bloqueada (HTTP {r.status_code})")
            continue
        items = LECTORES[lector](r.text, url)
        if not items:
            print(f"[stock_web] {tienda}: la página ha cambiado, no encuentro productos")
            resumen.setdefault(tienda, "página cambiada")
            continue
        leidas.add(tienda)
        for i in items:  # Amazon escribe «PlayStation®5»
            i["titulo"] = re.sub(r"\s*[®™]\s*", " ", H.unescape(i["titulo"])).strip()
        disponibles = [i for i in items if i["disponible"] and i["precio"] and i["precio"] >= 300
                       and ES_PS5.search(i["titulo"]) and not NO_CONSOLA.search(i["titulo"])
                       and (not i.get("vendedor") or tienda.lower()[:5] in i["vendedor"].lower())]
        estados = sorted({i["estado"] for i in items})
        resumen[tienda] = f"ok: {len(items)} productos, {len(disponibles)} PS5 disponibles"
        print(f"[stock_web] {tienda}: {len(items)} productos, {len(disponibles)} disponibles; estados {estados[:6]}")
        for i in disponibles:
            if (tienda, i["id"]) in vistos:
                continue
            vistos.add((tienda, i["id"]))
            productos.append(Producto(tienda=tienda, id_tienda=i["id"], titulo=H.unescape(i["titulo"]),
                                      precio=i["precio"], url_afiliado=i["url"], imagen=i["imagen"],
                                      categoria="Consolas", plataforma="PS5"))
    return productos
