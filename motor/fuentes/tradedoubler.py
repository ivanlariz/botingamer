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
from collections import Counter

import requests

from motor import config
from motor.modelo import Producto

API = "https://api.tradedoubler.com/1.0/productsUnlimited.json;compress=zip;fid={fid}?token={token}"

PLATAFORMAS = ["Switch 2", "Switch", "PS5", "PS4", "Xbox Series", "Xbox One", "PC", "Retro"]

# tiendas generalistas: solo entra lo que suena a gaming (título + categoría)
GAMING = re.compile(
    r"\b(ps5|ps4|playstation|nintendo|xbox|videojuegos?|consolas?|gaming|gamer|dualsense|dualshock|"
    r"joy-?con|steam deck|amiibo|funko|pok[eé]mon|mario|zelda|lego (star wars|marvel|super mario)|"
    r"evercade|retro|atari|anbernic|miyoo|retroid|8bitdo|sega|mega ?drive|the spectrum|my arcade|retron|neo ?geo|game ?boy)\b", re.I)
# plataforma a partir del título cuando el feed no la trae en sus campos
PLAT_TITULO = [
    ("Switch 2", re.compile(r"nintendo switch 2", re.I)),
    ("Switch", re.compile(r"nintendo switch", re.I)),
    ("PS5", re.compile(r"\bps5\b|playstation ?5", re.I)),
    ("PS4", re.compile(r"\bps4\b|playstation ?4", re.I)),
    ("Xbox Series", re.compile(r"xbox series", re.I)),
    ("Xbox One", re.compile(r"\bxbox\b", re.I)),
]


def _num(valor) -> float | None:
    if valor in (None, ""):
        return None
    try:
        return float(str(valor).replace("€", "").replace(",", ".").strip())
    except ValueError:
        return None


def _producto(p: dict, tienda: str, solo_gaming: bool = False) -> Producto | None:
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
    titulo = (p.get("name") or "").replace("�", '"').strip()  # MediaMarkt trae las pulgadas rotas
    categoria = ((p.get("categories") or [{}])[0]).get("name", "")
    plataforma = next((pl for pl in PLATAFORMAS if pl in valores), "")
    if not plataforma:
        plataforma = next((pl for pl, rx in PLAT_TITULO if rx.search(titulo)), "")
    if solo_gaming and not plataforma and not GAMING.search(f"{titulo} {categoria}"):
        return None

    if config.TRADEDOUBLER_SITE:  # tracking del sitio Botín Gamer en vez del de la cuenta del feed
        url = re.sub(r"a\(\d+\)", f"a({config.TRADEDOUBLER_SITE})", url, count=1)

    return Producto(
        tienda=tienda or o.get("programName", "TradeDoubler"),
        id_tienda=str(o.get("sourceProductId") or campos.get("ProductID") or o.get("id")),
        titulo=titulo,
        precio=precio,
        precio_antes=_num(campos.get("PreviousPrice")),
        url_afiliado=url,
        imagen=(p.get("productImage") or {}).get("url", ""),
        categoria=categoria,
        plataforma=plataforma,
        ean=_ean(p, campos),
    )


def _ean(p: dict, campos: dict) -> str:
    """EAN de 13 cifras venga en el campo que venga (cada tienda lo llama distinto)."""
    ids = p.get("identifiers") or {}
    for v in (campos.get("ean"), campos.get("EAN"), campos.get("gtin"), campos.get("GTIN"),
              ids.get("ean"), ids.get("gtin")):
        cifras = re.sub(r"\D", "", str(v or ""))
        if 8 <= len(cifras) <= 14 and set(cifras) != {"0"}:
            return cifras.zfill(13)[-13:]
    return ""


def leer_feed(fid: int, tienda: str, token: str, solo_gaming: bool = False) -> list[Producto]:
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
    todos = datos.get("products", [])
    productos = [x for x in (_producto(p, tienda, solo_gaming) for p in todos) if x]
    # resumen en el log de Actions para afinar filtros sin tocar el token
    cats = Counter(x.categoria for x in productos).most_common(6)
    rebajas = sum(1 for x in productos if x.precio_antes)
    con_ean = sum(1 for x in productos if x.ean)
    print(f"[tradedoubler] {tienda}: {len(productos)}/{len(todos)} productos, {rebajas} con precio tachado, "
          f"{con_ean} con EAN; categorías: {cats}")
    if todos and not con_ean:  # para saber cómo llama esta tienda al EAN
        print(f"[tradedoubler] {tienda}: campos de ejemplo {[f.get('name') for f in todos[0].get('fields') or []][:25]} "
              f"identifiers={todos[0].get('identifiers')}")
    return productos


def leer() -> list[Producto]:
    if not config.TRADEDOUBLER_TOKEN:
        return []
    productos = []
    for fid, (tienda, solo_gaming) in config.TRADEDOUBLER_FEEDS.items():
        try:
            productos += leer_feed(fid, tienda, config.TRADEDOUBLER_TOKEN, solo_gaming)
        except Exception as e:  # un feed caído no para los demás
            r = getattr(e, "response", None)   # el motivo, sin la URL ni el token
            motivo = f" {r.status_code} {r.text[:160]!r}".replace(config.TRADEDOUBLER_TOKEN, "***") if r is not None else ""
            print(f"[tradedoubler] {tienda} falló: {type(e).__name__}{motivo}")
    return productos
