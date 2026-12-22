"""Lector de los feeds de producto de TradeDoubler (Products API).

Solo hace falta el token del panel (Gestión de anuncios > Feed de Producto),
que va en el secret TRADEDOUBLER_TOKEN. Los feeds que se leen están en
config.TRADEDOUBLER_FEEDS (id del feed -> nombre de la tienda).

Formato real (Xtralife, dic-2026): products[].offers[0].priceHistory[0].price.value
es el precio actual; si hay rebaja, fields trae PreviousPrice (precio tachado).

Cuota: TradeDoubler deja bajar cada versión de un fichero 3 veces en 24 h; después contesta 429 hasta
que la tienda publica otra versión (nos cortó los 6 feeds el 22-dic-2026 por bajarlos en cada pasada).
Por eso se pregunta antes por lastUpdated y solo se baja si ha cambiado; si no, vale la copia de
config.COPIA_TD, que el workflow conserva entre pasadas con actions/cache.
"""
import gzip
import io
import json
import re
import time
import zipfile
from collections import Counter
from dataclasses import asdict

import requests

from motor import config
from motor.modelo import Producto

API = "https://api.tradedoubler.com/1.0/productsUnlimited.json;compress=zip;fid={fid}?token={token}"
API_VERSION = "https://api.tradedoubler.com/1.0/productsUnlimited/lastUpdated.json;{formato}fid={fid}?token={token}"
REVISAR = 25 * 60          # cada cuánto se pregunta si hay versión nueva
SIN_VERSION = 9 * 3600     # si no dicen la versión, se baja cada 9 h (menos de 3 veces al día)
REINTENTO = 3 * 3600       # espera tras un fallo con la misma versión
CADUCA = 24 * 3600         # una copia sin confirmar más tiempo que esto no se usa: los precios ya no serían de fiar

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


def leer_feed(fid: int, tienda: str, token: str, solo_gaming: bool = False) -> list[Producto] | None:
    """Baja el catálogo. None = TradeDoubler aún lo está generando."""
    r = requests.get(API.format(fid=fid, token=token), timeout=180)
    r.raise_for_status()
    if r.status_code == 202:  # TradeDoubler aún está generando el fichero completo
        print(f"[tradedoubler] {tienda}: fichero en preparación, se reintenta en la próxima pasada")
        return None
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


def _version(fid: int, token: str) -> str:
    """Fecha de la última versión del catálogo (no gasta cuota de descargas)."""
    for formato in ("compress=zip;", ""):   # la fecha va por formato de fichero: primero el que bajamos
        r = requests.get(API_VERSION.format(formato=formato, fid=fid, token=token), timeout=30)
        if r.status_code != 404:
            break
    r.raise_for_status()
    v = json.loads(r.content.decode("utf-8-sig")).get("lastUpdatedTime")
    if not v:
        raise ValueError("respuesta sin lastUpdatedTime")
    return str(v)


def _motivo(e: Exception, token: str) -> str:
    """El porqué del fallo, sin la URL ni el token."""
    r = getattr(e, "response", None)
    extra = f" {r.status_code} {r.text[:160]!r}" if r is not None else ""
    return f"{type(e).__name__}{extra}".replace(token, "***")


def _cargar_copia() -> dict:
    try:
        return json.loads(gzip.decompress(config.COPIA_TD.read_bytes()))
    except Exception:   # no hay copia o está rota: se empieza de cero
        return {}


def _guardar_copia(copia: dict) -> None:
    config.COPIA_TD.parent.mkdir(parents=True, exist_ok=True)
    config.COPIA_TD.write_bytes(gzip.compress(json.dumps(copia, ensure_ascii=False).encode(), 6))


def _poner_al_dia(c: dict, fid: int, tienda: str, token: str, solo_gaming: bool, ahora: float) -> None:
    """Actualiza la copia c de un feed: pregunta la versión y baja el catálogo solo si es otra.

    c = {version, productos, confirmado: cuándo se supo por última vez que la copia era la vigente,
         revisado, fallo: cuándo falló la descarga, fallo_version}"""
    if ahora - c.get("revisado", 0) < REVISAR:
        return
    try:
        version = _version(fid, token)
    except Exception as e:
        print(f"[tradedoubler] {tienda}: no dice si hay versión nueva: {_motivo(e, token)}")
        if "productos" in c and ahora - c["confirmado"] < SIN_VERSION:
            c["revisado"] = ahora
            return
        version = ""
    c["revisado"] = ahora
    if version and "productos" in c and version == c.get("version"):
        c["confirmado"] = ahora
        return
    if version == c.get("fallo_version") and ahora - c.get("fallo", 0) < REINTENTO:
        return
    try:
        leidos = leer_feed(fid, tienda, token, solo_gaming)
    except Exception as e:
        c.update(fallo=ahora, fallo_version=version)
        print(f"[tradedoubler] {tienda} falló (versión {version or '?'}): {_motivo(e, token)}")
        return
    if leidos is None:
        c["revisado"] = 0   # en preparación: se vuelve a mirar en la próxima pasada
        return
    c.update(version=version, confirmado=ahora, productos=[asdict(p) for p in leidos])
    c.pop("fallo", None)
    c.pop("fallo_version", None)


def leer() -> list[Producto]:
    token = config.TRADEDOUBLER_TOKEN
    if not token:
        return []
    copia = _cargar_copia()
    productos, ahora = [], time.time()
    for fid, (tienda, solo_gaming) in config.TRADEDOUBLER_FEEDS.items():
        c = copia.setdefault(str(fid), {})
        try:  # un feed caído no para los demás
            _poner_al_dia(c, fid, tienda, token, solo_gaming, ahora)
            if "productos" not in c:
                print(f"[tradedoubler] {tienda}: sin catálogo todavía")
            elif ahora - c["confirmado"] > CADUCA:
                print(f"[tradedoubler] {tienda}: copia caducada (versión {c['version']}), no se usa")
            else:
                productos += [Producto(**p) for p in c["productos"]]
                print(f"[tradedoubler] {tienda}: {len(c['productos'])} productos, versión {c['version'] or '?'}")
        except Exception as e:
            print(f"[tradedoubler] {tienda} falló: {_motivo(e, token)}")
    _guardar_copia(copia)
    return productos
