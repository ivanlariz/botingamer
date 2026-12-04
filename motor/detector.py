"""Guarda el historial de precios y decide qué es chollo.

Un producto es chollo si su precio actual:
  - está al menos DESCUENTO_MINIMO % por debajo del precio de referencia, y
  - no es más caro que el mínimo que hemos visto.
El precio de referencia es el PVP de la tienda si lo da, y si no la mediana
de nuestro propio historial (hace falta haber visto el producto antes).
"""
import json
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
        h = historial.setdefault(p.clave, {"titulo": p.titulo, "precios": []})
        precios = [x["p"] for x in h["precios"]]
        minimo_visto = min(precios) if precios else None

        if h["precios"] and h["precios"][-1]["d"] == hoy:
            h["precios"][-1]["p"] = min(h["precios"][-1]["p"], p.precio)
        else:
            h["precios"].append({"d": hoy, "p": p.precio})
        h["precios"] = h["precios"][-MAX_PUNTOS:]

        referencia = p.precio_antes if p.precio_antes and p.precio_antes > p.precio else None
        if referencia is None and len(precios) >= 3:
            referencia = statistics.median(precios)
        if not referencia:
            continue

        descuento = round((1 - p.precio / referencia) * 100)
        if descuento < config.DESCUENTO_MINIMO:
            continue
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
        chollos.append(d)

    guardar(HISTORIAL, historial)
    return sorted(chollos, key=lambda c: c["descuento"], reverse=True)


def marcar_publicado(chollo: dict):
    publicados = cargar(PUBLICADOS, {})
    publicados[chollo["clave"]] = {"cuando": ahora().isoformat(), "precio": chollo["precio"]}
    guardar(PUBLICADOS, publicados)
