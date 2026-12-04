"""Guarda el historial de precios y decide qué es chollo.

Un producto es chollo si su precio actual:
  - está al menos DESCUENTO_MINIMO % por debajo del precio de referencia, y
  - no es más caro que el mínimo que hemos visto.
El precio de referencia es el PVP de la tienda si lo da, y si no la mediana
de nuestro propio historial (hace falta haber visto el producto antes).
"""
import json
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


def analizar(productos: list[Producto]) -> list[dict]:
    """Actualiza el historial y devuelve los chollos nuevos (dicts listos para publicar)."""
    historial = cargar(HISTORIAL, {})
    publicados = cargar(PUBLICADOS, {})
    hoy = ahora().strftime("%Y-%m-%d")
    chollos = []

    for p in productos:
        if p.precio < config.PRECIO_MINIMO or not p.titulo:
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
        if not referencia:
            continue

        descuento = round((1 - p.precio / referencia) * 100)
        if descuento < config.DESCUENTO_MINIMO or descuento > config.DESCUENTO_MAXIMO:
            continue  # >90 % suele ser un precio tachado erróneo en el feed
        if minimo_visto is not None and p.precio > minimo_visto:
            continue

        previo = publicados.get(p.clave)
        if previo:
            hace = ahora() - datetime.fromisoformat(previo["cuando"])
            if hace < timedelta(days=config.DIAS_SIN_REPETIR) and p.precio >= previo["precio"]:
                continue

        d = p.a_dict()
        d["precio_ref"] = round(referencia, 2)
        d["descuento"] = descuento
        d["minimo_historico"] = minimo_visto is None or p.precio <= minimo_visto
        d["visto"] = ahora().isoformat()
        d["desde"] = historial[p.clave][-1][0]          # día en que apareció este precio (estable entre pasadas)
        d["historial"] = historial[p.clave]
        d["ahorro"] = round(referencia - p.precio, 2)
        # puntuación: rebaja % ponderada por el ahorro en euros (prima un juego a -40 % sobre una funda a -75 %)
        d["puntos"] = round(descuento * math.log1p(referencia - p.precio), 1)
        chollos.append(d)

    guardar(HISTORIAL, historial)
    return sorted(chollos, key=lambda c: c["puntos"], reverse=True)


def marcar_publicado(chollo: dict):
    publicados = cargar(PUBLICADOS, {})
    publicados[chollo["clave"]] = {"cuando": ahora().isoformat(), "precio": chollo["precio"]}
    guardar(PUBLICADOS, publicados)
