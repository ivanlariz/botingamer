"""Lector de los feeds de producto de TradeDoubler (Products API).

Solo hace falta el token del panel (Gestión de anuncios > Feed de Producto),
que va en el secret TRADEDOUBLER_TOKEN. Los feeds que se leen están en
config.TRADEDOUBLER_FEEDS (id del feed -> nombre de la tienda).

Formato real (Xtralife, dic-2026): products[].offers[0].priceHistory[0].price.value
es el precio actual; si hay rebaja, fields trae PreviousPrice (precio tachado).
"""
import io
import json
import re
import zipfile

import requests

from motor import config
from motor.modelo import Producto

API = "https://api.tradedoubler.com/1.0/productsUnlimited.json;compress=zip;fid={fid}?token={token}"

PLATAFORMAS = ["Switch 2", "Switch", "PS5", "PS4", "Xbox Series", "Xbox One", "PC", "Retro"]


def _num(valor) -> float | None:
    if valor in (None, ""):
        return None
    try:
        return float(str(valor).replace("€", "").replace(",", ".").strip())
    except ValueError:
        return None


def _producto(p: dict, tienda: str) -> Producto | None:
    ofertas = p.get("offers") or []
    if not ofertas:
        return None
    o = ofertas[0]
    if o.get("availability") not in (None, "in stock"):
        return None
    historial = o.get("priceHistory") or []
    precio = _num(historial[0]["price"]["value"]) if historial else None
    url = o.get("productUrl", "")
    if precio is None or not url:
        return None

    campos = {}
    valores = []
    for f in p.get("fields") or []:
        if "value" in f:
            campos.setdefault(f["name"], f["value"])
            valores.append(f["value"])
    plataforma = next((pl for pl in PLATAFORMAS if pl in valores), "")

    if config.TRADEDOUBLER_SITE:  # tracking del sitio Botín Gamer en vez del de la cuenta del feed
        url = re.sub(r"a\(\d+\)", f"a({config.TRADEDOUBLER_SITE})", url, count=1)

    return Producto(
        tienda=tienda or o.get("programName", "TradeDoubler"),
        id_tienda=str(o.get("sourceProductId") or campos.get("ProductID") or o.get("id")),
        titulo=(p.get("name") or "").strip(),
        precio=precio,
        precio_antes=_num(campos.get("PreviousPrice")),
        url_afiliado=url,
        imagen=(p.get("productImage") or {}).get("url", ""),
        categoria=((p.get("categories") or [{}])[0]).get("name", ""),
        plataforma=plataforma,
        ean=campos.get("ean", ""),
    )


def leer_feed(fid: int, tienda: str, token: str) -> list[Producto]:
    r = requests.get(API.format(fid=fid, token=token), timeout=180)
    r.raise_for_status()
    if r.status_code == 202:  # TradeDoubler aún está generando el fichero completo
        print(f"[tradedoubler] {tienda}: fichero en preparación, se reintenta en la próxima pasada")
        return []
    contenido = r.content
    if contenido[:2] == b"PK":
        with zipfile.ZipFile(io.BytesIO(contenido)) as z:
            contenido = z.read(z.namelist()[0])
    datos = json.loads(contenido.decode("utf-8-sig"))
    productos = [x for x in (_producto(p, tienda) for p in datos.get("products", [])) if x]
    return productos


def leer() -> list[Producto]:
    if not config.TRADEDOUBLER_TOKEN:
        return []
    productos = []
    for fid, tienda in config.TRADEDOUBLER_FEEDS.items():
        try:
            leidos = leer_feed(fid, tienda, config.TRADEDOUBLER_TOKEN)
            print(f"[tradedoubler] {tienda}: {len(leidos)} productos")
            productos += leidos
        except Exception as e:  # un feed caído no para los demás
            print(f"[tradedoubler] {tienda} falló: {type(e).__name__}")
    return productos
