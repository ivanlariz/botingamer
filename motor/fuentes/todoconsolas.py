"""Catálogo de TodoConsolas por Awin (feed 101515, ~23.600 productos; la tienda lo renueva una vez al día).

Sustituye desde el 22-dic-2026 a leer su web con el proxy de pago. Lo usan los chollos (leer), la segunda
mano (motor/segunda.py), el canal retro (motor/retro.py) y RetrodelNorte (motor/externos.py). La copia se
guarda en cache/ (no se versiona: la conserva actions/cache) y se renueva cada HORAS.

OJO con el «antes»: el rrp_price del feed es el PVP recomendado, más alto que el precio que tacha la propia
tienda (The Cat in the Hat: 39,99 frente a 33,95). No se usa como rebaja. Un producto es chollo si baja del
mínimo de 30 días que le hemos visto o si está bastante más barato que en las demás tiendas (motor/detector.py).
datos/todoconsolas_antes.json guarda lo que tachaba la web el último día que se leyó: vale mientras no cambie
el precio y hasta ANTES_HASTA.
"""
import csv
import gzip
import html
import io
import re
import time

import requests

from motor import config, detector
from motor.fuentes.tradedoubler import PLAT_TITULO
from motor.modelo import Producto

FEED = 101515
HORAS = 6
CADUCA_HORAS = 48          # sin poder renovar la copia más tiempo que esto, no se usa
MINIMO = 10000             # menos filas = catálogo a medias
COPIA = config.COPIA_TD.parent / "todoconsolas.csv.gz"
CUANDO = config.COPIA_TD.parent / "todoconsolas.json"
ANTES = config.DATOS / "todoconsolas_antes.json"
ANTES_HASTA = "2027-01-21"
COLUMNAS = ("aw_product_id,aw_deep_link,merchant_deep_link,merchant_image_url,merchant_category,product_type,ean,"
            "product_name,search_price,rrp_price,in_stock,pre_order,condition,merchant_product_id")

CATEGORIAS = {"Videojuego", "Consola", "Accesorio", "Auricular"}
NO_VALE = re.compile(r"tarjeta regalo|gift card|psn|eshop|recarga|suscripci[oó]n|reacondicionad", re.I)
# el tipo del feed («Gaming PS5», «Gaming Xbox Series»…) es más fiable que el título
TIPOS = [("Switch 2", "Switch 2"), ("Switch", "Switch"), ("PS5", "PS5"), ("PS4", "PS4"),
         ("Xbox Series", "Xbox Series"), ("Xbox One", "Xbox One"), ("PC", "PC"), ("Retro", "Retro")]
_memoria: dict = {}        # {"filas": [...], "cuando": ts} de esta ejecución


def _parsear(crudo: bytes) -> list[dict]:
    datos = gzip.decompress(crudo) if crudo[:2] == b"\x1f\x8b" else crudo
    return list(csv.DictReader(io.StringIO(datos.decode("utf-8-sig", "replace"))))


def filas(horas: float = HORAS) -> list[dict]:
    """Todas las filas del catálogo, con la copia si tiene menos de `horas`. [] si no hay nada fiable."""
    from motor.fuentes import awin
    ahora = time.time()
    if not _memoria and COPIA.exists():
        try:
            _memoria.update(filas=_parsear(COPIA.read_bytes()), cuando=detector.cargar(CUANDO, {}).get("cuando", 0))
        except Exception as e:   # copia rota: se baja de nuevo
            print(f"[todoconsolas] copia ilegible: {type(e).__name__}")
            _memoria.clear()
    edad = ahora - _memoria.get("cuando", 0)
    if edad > horas * 3600 and config.AWIN_FEED_KEY and ahora - _memoria.get("fallo", 0) > 600:
        try:
            url = awin.URL.replace(awin.COLUMNAS.replace(",", "%2C"), COLUMNAS.replace(",", "%2C"))
            r = requests.get(url.format(clave=config.AWIN_FEED_KEY, fid=FEED), timeout=180)
            r.raise_for_status()
            nuevas = _parsear(r.content)
            if len(nuevas) < MINIMO:
                raise ValueError(f"solo {len(nuevas)} filas")
            _memoria.clear()
            _memoria.update(filas=nuevas, cuando=ahora)
            COPIA.parent.mkdir(parents=True, exist_ok=True)
            COPIA.write_bytes(r.content if r.content[:2] == b"\x1f\x8b" else gzip.compress(r.content))
            detector.guardar(CUANDO, {"cuando": ahora})
            print(f"[todoconsolas] catálogo nuevo: {len(nuevas)} productos")
            edad = 0
        except Exception as e:   # sin el texto: podría llevar la URL con la clave
            _memoria["fallo"] = ahora
            estado = getattr(getattr(e, "response", None), "status_code", "")
            print(f"[todoconsolas] no se pudo bajar el catálogo: {type(e).__name__} {estado}")
    return _memoria.get("filas", []) if edad < CADUCA_HORAS * 3600 else []


def cuando() -> float:
    """Momento en que se bajó la copia que se está usando."""
    return _memoria.get("cuando", 0)


def ean(f: dict) -> str:
    return (f.get("ean") or "").strip().lstrip("0")


def _num(v) -> float | None:
    from motor.fuentes import awin
    return awin._num(v)


def leer() -> list[Producto]:
    """Lo nuevo y en stock de videojuegos, consolas y accesorios (la segunda mano va por motor/segunda.py)."""
    from motor.fuentes.tiendas_extra import _categoria
    antes = detector.cargar(ANTES, {}) if detector.ahora().strftime("%Y-%m-%d") <= ANTES_HASTA else {}
    salida = []
    for f in filas():
        if f["condition"] != "new" or f["in_stock"] != "1" or f.get("pre_order") == "1" \
                or f["merchant_category"] not in CATEGORIAS:
            continue
        titulo, precio = html.unescape(f["product_name"] or "").strip(), _num(f["search_price"])
        if not titulo or not precio or not f["aw_deep_link"] or NO_VALE.search(titulo):
            continue
        # el mismo id que cuando se leía la web (el EAN de la URL): conserva historial y publicados
        e = ean(f)
        visto = antes.get(e)
        salida.append(Producto(
            tienda="TodoConsolas", id_tienda=e or f["merchant_product_id"], titulo=titulo, precio=precio,
            precio_antes=visto[1] if visto and visto[0] == precio else None,
            ean=e.zfill(13) if 8 <= len(e) <= 13 else "", url_afiliado=f["aw_deep_link"],
            imagen=f["merchant_image_url"], categoria=_categoria(titulo),
            plataforma=next((pl for pl, rx in PLAT_TITULO if rx.search(titulo)), "")
            or next((pl for t, pl in TIPOS if t in (f["product_type"] or "")), "")))
    print(f"[todoconsolas] {len(salida)} productos nuevos en stock")
    return salida
