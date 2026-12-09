"""Lector de los feeds de producto de Awin (Crea-un-feed).

La clave de descarga va en el secret AWIN_FEED_KEY: es el código de 32 caracteres que sale en
Awin > Herramientas > Crea-un-feed > «Descargar lista» (…/publisher/1306523/<CLAVE>/1/feedList).
Los feeds que se leen están en config.AWIN_FEEDS (id del feed -> tienda).

Wakkap (aprobado el 9-dic-2026): feed 39575, ~16.000 productos (juegos, cómic, manga, merch).
"""
import csv
import gzip
import io
import re
from collections import Counter

import requests

from motor import config
from motor.fuentes.tradedoubler import GAMING, PLAT_TITULO
from motor.modelo import Producto

COLUMNAS = ("aw_product_id,aw_deep_link,aw_image_url,merchant_image_url,category_name,merchant_category,product_type,"
            "ean,product_name,search_price,rrp_price,store_price,in_stock,condition,merchant_product_id,"
            "custom_1,custom_2,custom_3,is_for_sale,stock_quantity,valid_from,launch_date,product_short_description")
URL = ("https://productdata.awin.com/datafeed/download/apikey/{clave}/fid/{fid}/format/csv/language/es/"
       "delimiter/%2C/compression/gzip/columns/" + COLUMNAS.replace(",", "%2C") + "/")


def _num(v) -> float | None:
    try:
        n = float(str(v).replace(",", ".").strip())
        return n if n > 0 else None
    except ValueError:
        return None


def _producto(f: dict, tienda: str) -> Producto | None:
    if str(f.get("in_stock", "1")).strip() in ("0", "false", "no"):
        return None
    precio = _num(f.get("search_price")) or _num(f.get("store_price"))
    url = f.get("aw_deep_link", "")
    titulo = (f.get("product_name") or "").strip()
    if not precio or not url or not titulo:
        return None
    categoria = f.get("merchant_category") or f.get("category_name") or ""
    plataforma = next((pl for pl, rx in PLAT_TITULO if rx.search(f"{titulo} {categoria}")), "")
    if not plataforma and not GAMING.search(f"{titulo} {categoria}"):
        return None  # Wakkap también vende cómic y manga: solo lo gamer
    if (f.get("condition") or "").strip().lower() in ("used", "refurbished", "usado", "segunda mano"):
        titulo += " (segunda mano)"
    # El rrp_price de Wakkap es el PVP de lanzamiento (FC 24 «antes 69,90»), no un precio que haya tenido:
    # no vale como «antes» (ley: el más bajo de 30 días). Wakkap es chollo solo frente a otras tiendas
    # (mismo EAN) o frente a nuestro propio historial.
    antes = None if tienda == "Wakkap" else _num(f.get("rrp_price"))
    cifras = "".join(ch for ch in (f.get("ean") or "") if ch.isdigit())
    return Producto(
        tienda=tienda,
        id_tienda=str(f.get("merchant_product_id") or f.get("aw_product_id")),
        titulo=titulo,
        precio=precio,
        precio_antes=antes if antes and antes > precio else None,
        url_afiliado=url,
        imagen=f.get("merchant_image_url") or f.get("aw_image_url") or "",
        categoria=categoria,
        plataforma=plataforma,
        ean=cifras.zfill(13)[-13:] if 8 <= len(cifras) <= 14 and set(cifras) != {"0"} else "",
    )


def leer_feed(fid: int, tienda: str, clave: str) -> list[Producto]:
    r = requests.get(URL.format(clave=clave, fid=fid), timeout=180)
    r.raise_for_status()
    datos = r.content
    if datos[:2] == b"\x1f\x8b":
        datos = gzip.decompress(datos)
    filas = list(csv.DictReader(io.StringIO(datos.decode("utf-8-sig", "replace"))))
    productos = [p for p in (_producto(f, tienda) for f in filas) if p]
    # resumen en el log de Actions para afinar filtros sin tocar la clave
    print(f"[awin] {tienda}: {len(productos)}/{len(filas)} productos gamer, "
          f"{sum(1 for p in productos if p.precio_antes)} con PVP más alto, {sum(1 for p in productos if p.ean)} con EAN; "
          f"estado: {Counter((f.get('condition') or '?') for f in filas).most_common(4)}; "
          f"categorías: {Counter(p.categoria for p in productos).most_common(6)}")
    _muestras(filas)  # TEMPORAL (9-dic): ver reservas, importación y ediciones limitadas
    return productos


_ESPECIAL = re.compile(r"limited run|strictly limited|super rare|red art|special reserve|signature edition|"
                       r"play-?asia|import|asia|jap[oó]n|\bjp\b|\busa\b|reserva|preventa|pre-?order|"
                       r"coleccionista|collector|limitada|limited", re.I)


def _muestras(filas: list[dict]) -> None:
    hits = Counter()
    ejemplos = {}
    for f in filas:
        texto = f"{f.get('product_name', '')} | {f.get('merchant_category', '')} | {f.get('category_name', '')}"
        for m in {m.lower() for m in _ESPECIAL.findall(texto)}:
            hits[m] += 1
            ejemplos.setdefault(m, []).append(f"{f.get('product_name', '')[:70]} | {f.get('search_price')}€ | "
                                              f"{f.get('in_stock')} | {f.get('merchant_category', '')[:30]}")
    print(f"[awin] especiales: {hits.most_common(25)}")
    for m, ej in ejemplos.items():
        print(f"[awin] ej {m}: {ej[:6]}")
    print(f"[awin] columnas: {list(filas[0].keys()) if filas else []}")


def leer() -> list[Producto]:
    clave = config.AWIN_FEED_KEY
    if not clave:
        return []
    productos = []
    for fid, tienda in config.AWIN_FEEDS.items():
        try:
            productos += leer_feed(fid, tienda, clave)
        except Exception as e:  # un feed caído no para los demás (sin imprimir la URL: lleva la clave)
            print(f"[awin] {tienda} falló: {type(e).__name__}")
    return productos
