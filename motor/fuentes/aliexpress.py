"""AliExpress Affiliates (Open Platform): búsquedas gaming con enlace de afiliado.

Necesita una app «Affiliates API» en openservice.aliexpress.com. Su App Key y
App Secret van en los secrets ALIEXPRESS_APP_KEY / ALIEXPRESS_APP_SECRET; el
tracking id del portal de afiliados en la variable ALIEXPRESS_TRACKING_ID.

Método aliexpress.affiliate.product.query: devuelve precio de venta, precio
original y promotion_link (ya es el enlace de afiliado, no hay que montarlo).
"""
import hashlib
import hmac
import re
import time

import requests

from motor import config
from motor.fuentes.tradedoubler import PLAT_TITULO
from motor.modelo import Producto

API = "https://api-sg.aliexpress.com/sync"

# lo que se busca en cada pasada (títulos en español, envío a España)
BUSQUEDAS = [
    "anbernic", "miyoo mini", "retroid pocket", "trimui", "consola retro portatil",
    "8bitdo", "mando ps5", "mando nintendo switch", "mando xbox", "mando pc gaming",
    "auriculares gaming", "teclado mecanico gaming", "raton gaming", "alfombrilla gaming",
    "dock nintendo switch", "funda nintendo switch", "accesorios steam deck",
    "retrotink", "cable euroconector rgb", "amiibo", "evercade",
    # 14-dic-2026: más consolas retro (7 % de comisión) y periféricos con salida
    "rg35xx", "rg40xx", "powkiddy", "game stick 4k", "consola retro hdmi", "gamesir", "flydigi",
    "mando steam deck", "volante gaming", "auriculares inalambricos gaming",
]
RETRO = re.compile(r"evercade|anbernic|miyoo|retroid|powkiddy|trimui|retro|euroconector|scart", re.I)
VENTAS_MINIMAS = 30  # productos con algo de historial de ventas


def _firma(params: dict, secreto: str) -> str:
    cadena = "".join(f"{k}{params[k]}" for k in sorted(params))
    return hmac.new(secreto.encode(), cadena.encode(), hashlib.sha256).hexdigest().upper()


def _llamar(metodo: str, **negocio) -> dict:
    params = {
        "app_key": config.ALIEXPRESS_APP_KEY,
        "method": metodo,
        "sign_method": "sha256",
        "timestamp": str(int(time.time() * 1000)),
        **{k: str(v) for k, v in negocio.items()},
    }
    params["sign"] = _firma(params, config.ALIEXPRESS_APP_SECRET)
    r = requests.post(API, data=params, timeout=60)
    r.raise_for_status()
    return r.json()


def _num(v) -> float | None:
    try:
        return float(str(v).replace(",", "."))
    except (TypeError, ValueError):
        return None


def _producto(p: dict, rapido: bool = False) -> Producto | None:
    precio = _num(p.get("target_sale_price") or p.get("sale_price"))
    antes = _num(p.get("target_original_price") or p.get("original_price"))
    url = p.get("promotion_link")
    titulo = (p.get("product_title") or "").strip()
    if not precio or not url or not titulo:
        return None
    if int(p.get("lastest_volume") or 0) < VENTAS_MINIMAS:
        return None
    plataforma = next((pl for pl, rx in PLAT_TITULO if rx.search(titulo)), "")
    if not plataforma and RETRO.search(titulo):
        plataforma = "Retro"
    return Producto(
        tienda="AliExpress",
        id_tienda=str(p.get("product_id")),
        titulo=titulo,
        precio=precio,
        # el «original» de AliExpress está inflado (de ahí los «-50 %» falsos): no se usa como «antes».
        # La rebaja se mide con nuestro propio historial o comparando con otras tiendas (motor/detector.py)
        precio_antes=None,
        url_afiliado=url,
        imagen=p.get("product_main_image_url", ""),
        categoria=p.get("second_level_category_name") or p.get("first_level_category_name") or "Accesorios",
        plataforma=plataforma,
        envio_rapido=rapido,
    )


def buscar(palabras: str, rapido: bool = False) -> list[dict]:
    extra = {"delivery_days": "5"} if rapido else {}  # 5 días o menos: almacenes de España/UE
    datos = _llamar(
        "aliexpress.affiliate.product.query",
        keywords=palabras, page_no=1, page_size=50,
        target_currency="EUR", target_language="ES", ship_to_country="ES",
        sort="LAST_VOLUME_DESC", tracking_id=config.ALIEXPRESS_TRACKING_ID, **extra,
    )
    if "error_response" in datos:
        raise RuntimeError(datos["error_response"].get("code", "error"))
    res = datos.get("aliexpress_affiliate_product_query_response", {}).get("resp_result", {})
    return ((res.get("result") or {}).get("products") or {}).get("product") or []


def leer() -> list[Producto]:
    if not (config.ALIEXPRESS_APP_KEY and config.ALIEXPRESS_APP_SECRET):
        return []
    vistos, productos = set(), []
    # primero lo que llega rápido (envío desde España/UE): tiene prioridad y se marca como tal
    for palabras, rapido in [(b, True) for b in BUSQUEDAS] + [(b, False) for b in BUSQUEDAS]:
        try:
            for p in buscar(palabras, rapido):
                prod = _producto(p, rapido)
                if prod and prod.id_tienda not in vistos:
                    vistos.add(prod.id_tienda)
                    productos.append(prod)
        except Exception as e:  # una búsqueda fallida no para las demás
            print(f"[aliexpress] «{palabras}» falló: {type(e).__name__} {e}")
    rebajas = sum(1 for p in productos if p.precio_antes)
    rapidos = sum(1 for p in productos if p.envio_rapido)
    print(f"[aliexpress] {len(productos)} productos ({rapidos} con envío rápido), {rebajas} con precio tachado")
    return productos
