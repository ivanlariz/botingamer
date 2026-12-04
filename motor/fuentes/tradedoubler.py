"""Lector del feed de productos de TradeDoubler (Xtralife y otros anunciantes).

TRADEDOUBLER_FEED es la URL completa del feed (con su token) que da
TradeDoubler en «Productos > Feeds». Acepta JSON de la Products API o CSV.
El formato exacto se ajustará cuando tengamos el feed real de Xtralife.
"""
import csv
import io
import json

import requests

from motor.modelo import Producto


def _num(valor) -> float | None:
    if valor in (None, ""):
        return None
    try:
        return float(str(valor).replace("€", "").replace(",", ".").strip())
    except ValueError:
        return None


def _desde_json(datos: dict) -> list[Producto]:
    productos = []
    for p in datos.get("products", []):
        for oferta in p.get("offers", []) or [{}]:
            historial = oferta.get("priceHistory") or []
            precio = _num(historial[0]["price"]["value"]) if historial else None
            url = oferta.get("productUrl", "")
            if precio is None or not url:
                continue
            categorias = p.get("categories") or [{}]
            productos.append(Producto(
                tienda=oferta.get("programName") or "TradeDoubler",
                id_tienda=str(oferta.get("sourceProductId") or oferta.get("id") or p.get("name")),
                titulo=p.get("name", "").strip(),
                precio=precio,
                precio_antes=_num((oferta.get("fields") or {}).get("oldPrice")),
                url_afiliado=url,
                imagen=(p.get("productImage") or {}).get("url", ""),
                categoria=categorias[0].get("name", ""),
                ean=",".join(i.get("value", "") for i in (p.get("identifiers") or {}).get("ean", []) if isinstance(i, dict)),
            ))
    return productos


def _desde_csv(texto: str) -> list[Producto]:
    productos = []
    lector = csv.DictReader(io.StringIO(texto), delimiter=";" if texto.count(";") > texto.count(",") else ",")
    for fila in lector:
        f = {k.strip().lower(): (v or "").strip() for k, v in fila.items() if k}
        precio = _num(f.get("price") or f.get("precio"))
        url = f.get("producturl") or f.get("url") or f.get("deeplink")
        if precio is None or not url:
            continue
        productos.append(Producto(
            tienda=f.get("programname") or f.get("tienda") or "TradeDoubler",
            id_tienda=f.get("sku") or f.get("id") or f.get("tdproductid") or f.get("name"),
            titulo=f.get("name") or f.get("nombre"),
            precio=precio,
            precio_antes=_num(f.get("oldprice") or f.get("previousprice") or f.get("pvp")),
            url_afiliado=url,
            imagen=f.get("imageurl") or f.get("imagen", ""),
            categoria=f.get("merchantcategoryname") or f.get("categoria", ""),
            ean=f.get("ean", ""),
        ))
    return productos


def leer(url_feed: str) -> list[Producto]:
    if not url_feed:
        return []
    r = requests.get(url_feed, timeout=60)
    r.raise_for_status()
    texto = r.text.lstrip("﻿")
    if texto.lstrip().startswith("{"):
        return _desde_json(json.loads(texto))
    return _desde_csv(texto)
