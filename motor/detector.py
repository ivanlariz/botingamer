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
import unicodedata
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


# Palabras de relleno que AliExpress mete delante del nombre del producto
_RELLENO = {"consola", "consolas", "de", "del", "la", "el", "los", "las", "para", "con", "y", "en", "juego", "juegos",
            "videojuegos", "video", "portatil", "retro", "nueva", "nuevo", "original", "oficial", "handheld", "game",
            "games", "console", "the", "new", "mini", "pulgadas", "inch"}


def modelo(c) -> str:
    """Nombre normalizado del producto (3 primeras palabras con significado) para no repetir el mismo
    artículo publicado desde anuncios distintos de AliExpress (p. ej. la Trimui Smart Pro salió 3 veces)."""
    tienda = c["tienda"] if isinstance(c, dict) else c.tienda
    titulo = c["titulo"] if isinstance(c, dict) else c.titulo
    if tienda != "AliExpress":
        return ""
    t = unicodedata.normalize("NFKD", titulo.lower()).encode("ascii", "ignore").decode()
    palabras = [w for w in re.findall(r"[a-z0-9]+", t) if w not in _RELLENO and not re.fullmatch(r"20\d\d|\d+", w)]
    # con una sola palabra solo si es un código de modelo (R36S, RG35XX...): «Consola» sola no vale
    vale = len(palabras) >= 2 or (palabras and re.search(r"[a-z]\d|\d[a-z]", palabras[0]))
    return "m:" + " ".join(palabras[:3]) if vale else ""


def modelo_repetido(c, publicados=None) -> bool:
    m = modelo(c)
    if not m:
        return False
    previo = (publicados if publicados is not None else cargar(PUBLICADOS, {})).get(m)
    return bool(previo) and ahora() - datetime.fromisoformat(previo["cuando"]) < timedelta(days=config.DIAS_SIN_REPETIR)


def cupon_aliexpress(precio: float) -> dict | None:
    """El código de campaña de AliExpress que más descuenta para este precio (None si no hay ninguno vigente)."""
    ya = ahora()
    validos = [c for c in config.CUPONES_ALIEXPRESS
               if precio >= c["minimo"] and datetime.fromisoformat(c["desde"]) <= ya < datetime.fromisoformat(c["hasta"])]
    return max(validos, key=lambda c: c["descuento"], default=None)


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
    fotos_ean = {}   # fotos de cada EAN por tienda: si la tienda del chollo no deja bajar la suya, vale la de otra
    for p in productos:
        if p.ean and p.imagen:
            fotos_ean.setdefault(p.ean, {}).setdefault(p.tienda, p.imagen)

    for p in productos:
        if p.precio < config.PRECIO_MINIMO or not p.titulo:
            continue
        if excluido(p.tienda, p.titulo):
            continue
        # historial compacto: clave -> [[fecha, precio], ...], solo cuando el precio cambia
        h = historial.setdefault(p.clave, [])
        precios = [x[1] for x in h]
        minimo_visto = min(precios) if precios else None
        # AliExpress: precios de los 30 días anteriores al precio actual (sin contar el tramo vigente)
        previos = h[:-1] if h and h[-1][1] == p.precio else h
        hace_30 = (ahora() - timedelta(days=30)).strftime("%Y-%m-%d")
        inicio_actual = h[-1][0] if h and h[-1][1] == p.precio else hoy   # desde cuándo está a este precio
        # 30 días antes de la bajada; un tramo cuenta si seguía vigente dentro de esa ventana
        ventana = (datetime.fromisoformat(inicio_actual) - timedelta(days=30)).strftime("%Y-%m-%d")
        previos_30 = [x[1] for i, x in enumerate(previos)
                      if x[0] >= ventana or i + 1 == len(previos) or previos[i + 1][0] >= ventana]
        if inicio_actual < hace_30:
            previos_30 = []   # la bajada fue hace más de 30 días: ya no es rebaja, es su precio
        if not h or h[-1][1] != p.precio:
            h.append([hoy, p.precio])
            historial[p.clave] = h[-MAX_PUNTOS:]

        # AliExpress en campaña: el mejor código vigente que encaje con el precio (precio final real)
        cup = cupon_aliexpress(p.precio) if p.tienda == "AliExpress" and not p.cupon else None
        precio = round(p.precio - cup["descuento"], 2) if cup else p.precio
        referencia = p.precio_antes if p.precio_antes and p.precio_antes > p.precio else None
        if referencia is None and p.tienda in ("AliExpress", "TodoConsolas") and previos_30:
            # ni AliExpress ni el catálogo de TodoConsolas dan un «antes» fiable: el más bajo que vimos en los 30 días anteriores (el «antes» legal)
            minimo_30 = min(previos_30)
            referencia = minimo_30 if minimo_30 > p.precio else None
        if referencia is None and len(precios) >= 3:
            referencia = statistics.median(precios)
        descuento = round((1 - precio / referencia) * 100) if referencia else 0
        tienda_ref = None
        minimo = config.DESCUENTO_MINIMO_ALIEXPRESS if p.tienda == "AliExpress" else config.DESCUENTO_MINIMO
        if not (minimo <= descuento <= config.DESCUENTO_MAXIMO):
            # sin rebaja propia: chollo si es bastante más barato que en todas las demás tiendas
            otras = {t: pr for t, pr in por_ean.get(p.ean, {}).items() if t != p.tienda} if p.ean else {}
            if not otras:
                continue
            tienda_ref, referencia = min(otras.items(), key=lambda x: x[1])
            descuento = round((1 - precio / referencia) * 100)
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
            repetido = hace < timedelta(days=config.DIAS_SIN_REPETIR) and precio >= previo["precio"]
        if not repetido and modelo_repetido(p, publicados):
            repetido = True   # el mismo producto, desde otro anuncio de AliExpress, ya salió esta semana

        d = p.a_dict()
        if cup:
            d["precio"], d["precio_sin_cupon"], d["cupon"] = precio, p.precio, cup["codigo"]
        if repetido:
            d["repetido"] = True
        fotos = [u for t, u in (fotos_ean.get(p.ean, {}) if p.ean else {}).items() if t != p.tienda][:2]
        if fotos:
            d["fotos"] = fotos
        d["precio_ref"] = round(referencia, 2)
        d["ref"] = "tienda" if tienda_ref else ("pvp" if p.precio_antes and referencia == p.precio_antes else "historial")
        d["descuento"] = descuento
        if tienda_ref:
            d["tienda_ref"] = tienda_ref   # precio_ref es lo que cuesta en esa tienda, no un «antes»
        # mismo producto (EAN) en otras tiendas, más caro: para el «compara» del post (las 2 más baratas)
        caras = sorted((pr, t) for t, pr in (por_ean.get(p.ean, {}) if p.ean else {}).items()
                       if t != p.tienda and pr > precio)
        if caras:
            d["otras"] = [[t, round(pr, 2)] for pr, t in caras[:2]]
        # solo es «mínimo histórico» si lo hemos visto más caro antes (un producto recién visto no lo es)
        d["minimo_historico"] = bool(precios) and p.precio <= minimo_visto and max(precios) > p.precio
        d["visto"] = ahora().isoformat()
        d["desde"] = historial[p.clave][-1][0]          # día en que apareció este precio (estable entre pasadas)
        d["historial"] = historial[p.clave]
        d["ahorro"] = round(referencia - precio, 2)
        # puntuación: rebaja % ponderada por el ahorro en euros (prima un juego a -40 % sobre una funda a -75 %)
        d["puntos"] = round(descuento * math.log1p(referencia - precio), 1)
        if d.get("envio_rapido"):
            d["puntos"] = round(d["puntos"] * 1.3, 1)  # prioridad a lo que se envía desde España/UE
        # Carrefour (afiliado aprobado) por delante de las tiendas que aún no nos han aceptado
        d["puntos"] = round(d["puntos"] * (1.3, 1, 0.8)[config.rango_tienda(p.tienda)], 1)
        chollos.append(d)

    guardar(HISTORIAL, historial)
    return sorted(chollos, key=lambda c: c["puntos"], reverse=True)


def marcar_publicado(chollo: dict):
    publicados = cargar(PUBLICADOS, {})
    publicados[chollo["clave"]] = {"cuando": ahora().isoformat(), "precio": chollo["precio"]}
    m = modelo(chollo)
    if m:
        publicados[m] = {"cuando": ahora().isoformat(), "precio": chollo["precio"]}
    guardar(PUBLICADOS, publicados)
