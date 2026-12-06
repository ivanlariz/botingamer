"""Guarda el historial de precios y decide qué es chollo.

Un producto es chollo si su precio actual:
  - está al menos DESCUENTO_MINIMO % por debajo del precio de referencia, y
  - no es más caro que el mínimo que hemos visto.
El precio de referencia es el PVP de la tienda si lo da, y si no la mediana
de nuestro propio historial (hace falta haber visto el producto antes).
Si no hay rebaja propia, también es chollo lo que cuesta al menos
DESCUENTO_ENTRE_TIENDAS % menos que en la tienda más barata de las demás
(mismo EAN); entonces el chollo lleva tienda_ref.
"""
import json
import re
import math
import statistics
from datetime import datetime, timedelta, timezone

from motor import config
from motor.modelo import Producto

HISTORIAL = config.DATOS / "historial.json"
PUBLICADOS = config.DATOS / "publicados.json"
MAX_PUNTOS = 60  # puntos de precio guardados por producto


def cargar(ruta, defecto):
    if ruta.exists():
        return json.loads(ruta.read_text(encoding="utf-8"))
    return defecto


def guardar(ruta, datos):
    ruta.parent.mkdir(parents=True, exist_ok=True)
    ruta.write_text(json.dumps(datos, ensure_ascii=False, indent=1), encoding="utf-8")


def ahora() -> datetime:
    return datetime.now(timezone.utc)


def excluido(tienda: str, titulo: str) -> bool:
    patrones = [config.EXCLUIR.get(tienda), config.EXCLUIR.get("*")]
    return any(p and re.search(p, titulo, re.I) for p in patrones)


def analizar(productos: list[Producto]) -> list[dict]:
    """Actualiza el historial y devuelve los chollos nuevos (dicts listos para publicar)."""
    historial = cargar(HISTORIAL, {})
    publicados = cargar(PUBLICADOS, {})
    hoy = ahora().strftime("%Y-%m-%d")
    chollos = []
    # precio más bajo de cada producto (por EAN) en cada tienda, para comparar entre tiendas
    por_ean = {}
    for p in productos:
        if p.ean and p.precio >= config.PRECIO_MINIMO:
            tiendas = por_ean.setdefault(p.ean, {})
            tiendas[p.tienda] = min(p.precio, tiendas.get(p.tienda, p.precio))

    for p in productos:
        if p.precio < config.PRECIO_MINIMO or not p.titulo:
            continue
        if excluido(p.tienda, p.titulo):
            continue
        # historial compacto: clave -> [[fecha, precio], ...], solo cuando el precio cambia
        h = historial.setdefault(p.clave, [])
        precios = [x[1] for x in h]
        minimo_visto = min(precios) if precios else None
        if not h or h[-1][1] != p.precio:
            h.append([hoy, p.precio])
            historial[p.clave] = h[-MAX_PUNTOS:]

        referencia = p.precio_antes if p.precio_antes and p.precio_antes > p.precio else None
        if referencia is None and len(precios) >= 3:
            referencia = statistics.median(precios)
        descuento = round((1 - p.precio / referencia) * 100) if referencia else 0
        tienda_ref = None
        if not (config.DESCUENTO_MINIMO <= descuento <= config.DESCUENTO_MAXIMO):
            # sin rebaja propia: chollo si es bastante más barato que en todas las demás tiendas
            otras = {t: pr for t, pr in por_ean.get(p.ean, {}).items() if t != p.tienda} if p.ean else {}
            if not otras:
                continue
            tienda_ref, referencia = min(otras.items(), key=lambda x: x[1])
            descuento = round((1 - p.precio / referencia) * 100)
            if not (config.DESCUENTO_ENTRE_TIENDAS <= descuento <= 80):
                continue  # >90 % suele ser un error del feed o un producto distinto con el mismo EAN
        if minimo_visto is not None and p.precio > minimo_visto:
            continue

        # ya publicado hace poco y sin bajar más: sigue siendo chollo (la web lo mantiene vigente),
        # pero no vuelve a la cola de Telegram
        previo = publicados.get(p.clave)
        repetido = False
        if previo:
            hace = ahora() - datetime.fromisoformat(previo["cuando"])
            repetido = hace < timedelta(days=config.DIAS_SIN_REPETIR) and p.precio >= previo["precio"]

        d = p.a_dict()
        if repetido:
            d["repetido"] = True
        d["precio_ref"] = round(referencia, 2)
        d["descuento"] = descuento
        if tienda_ref:
            d["tienda_ref"] = tienda_ref   # precio_ref es lo que cuesta en esa tienda, no un «antes»
        # mismo producto (EAN) en otras tiendas, más caro: para el «compara» del post (las 2 más baratas)
        caras = sorted((pr, t) for t, pr in (por_ean.get(p.ean, {}) if p.ean else {}).items()
                       if t != p.tienda and pr > p.precio)
        if caras:
            d["otras"] = [[t, round(pr, 2)] for pr, t in caras[:2]]
        # solo es «mínimo histórico» si lo hemos visto más caro antes (un producto recién visto no lo es)
        d["minimo_historico"] = bool(precios) and p.precio <= minimo_visto and max(precios) > p.precio
        d["visto"] = ahora().isoformat()
        d["desde"] = historial[p.clave][-1][0]          # día en que apareció este precio (estable entre pasadas)
        d["historial"] = historial[p.clave]
        d["ahorro"] = round(referencia - p.precio, 2)
        # puntuación: rebaja % ponderada por el ahorro en euros (prima un juego a -40 % sobre una funda a -75 %)
        d["puntos"] = round(descuento * math.log1p(referencia - p.precio), 1)
        if d.get("envio_rapido"):
            d["puntos"] = round(d["puntos"] * 1.3, 1)  # prioridad a lo que se envía desde España/UE
        chollos.append(d)

    guardar(HISTORIAL, historial)
    return sorted(chollos, key=lambda c: c["puntos"], reverse=True)


def marcar_publicado(chollo: dict):
    publicados = cargar(PUBLICADOS, {})
    publicados[chollo["clave"]] = {"cuando": ahora().isoformat(), "precio": chollo["precio"]}
    guardar(PUBLICADOS, publicados)
