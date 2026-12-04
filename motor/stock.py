"""Aviso de stock: cuando una PS5 vuelve a estar disponible en una tienda.

Cada pasada (15 min) los feeds traen solo lo que está en stock. Si una consola
vigilada falta durante un rato y reaparece (o aparece un pack nuevo), es un aviso:
sale en el canal al momento y el Worker lo manda por privado a quien hizo /stock
(lo lee de botingamer.es/datos/stock.json).
"""
import re
from datetime import datetime, timedelta, timezone

from motor import config, consolas, detector

ESTADO = config.DATOS / "stock.json"            # clave -> {tienda, titulo, modelo, fuera, aviso}
AVISOS = config.DATOS / "stock_avisos.json"     # historial de avisos (la web publica los recientes)
PENDIENTES = config.DATOS / "stock_pendientes.json"  # avisos aún sin publicar en el canal

VIGILAR = ("ps5", "ps5-pro")           # modelos de motor/consolas.py
AUSENTE_MIN = timedelta(hours=2)       # cuánto tiene que faltar para que la vuelta cuente (evita fallos del feed)
REPOSO = timedelta(hours=12)           # como mucho un aviso por producto cada 12 h


def _iso(t: str | None) -> datetime | None:
    return datetime.fromisoformat(t) if t else None


def revisar(productos, otras_leidas=()) -> list[dict]:
    ahora = detector.ahora()
    estado = detector.cargar(ESTADO, {})
    primera = not estado  # la primera pasada solo toma nota de lo que hay
    tiendas_leidas = {p.tienda for p in productos} | set(otras_leidas)

    vistos = {}
    for slug, nombre, patron, minimo, _ in consolas.MODELOS:
        if slug not in VIGILAR:
            continue
        rx = re.compile(patron, re.I)
        for p in productos:
            if consolas.es_consola(p, rx, minimo):
                vistos.setdefault(p.clave, (nombre, p))

    avisos = []
    for clave, (nombre, p) in vistos.items():
        e = estado.get(clave)
        if e is None:
            volvio = not primera
        else:
            fuera = _iso(e.get("fuera"))
            volvio = fuera is not None and ahora - fuera >= AUSENTE_MIN
        ultimo = _iso((e or {}).get("aviso"))
        if volvio and (ultimo is None or ahora - ultimo >= REPOSO):
            d = p.a_dict()
            d["modelo"] = nombre
            d["cuando"] = ahora.isoformat()
            avisos.append(d)
            ultimo = ahora
        estado[clave] = {"tienda": p.tienda, "titulo": p.titulo, "modelo": nombre, "fuera": None,
                         "aviso": ultimo.isoformat() if ultimo else None}

    # lo que no ha venido (de tiendas que sí se han leído) se queda sin stock desde ahora
    limite = ahora - timedelta(days=30)
    for clave in list(estado):
        e = estado[clave]
        if clave in vistos or e["tienda"] not in tiendas_leidas:
            continue
        if not e.get("fuera"):
            e["fuera"] = ahora.isoformat()
        elif _iso(e["fuera"]) < limite:
            del estado[clave]

    detector.guardar(ESTADO, estado)
    if avisos:
        detector.guardar(PENDIENTES, detector.cargar(PENDIENTES, []) + avisos)
        detector.guardar(AVISOS, (detector.cargar(AVISOS, []) + avisos)[-100:])
        print(f"[stock] ¡vuelve el stock! {[(a['tienda'], a['titulo']) for a in avisos]}")
    else:
        print(f"[stock] {len(vistos)} consolas vigiladas en stock, sin novedades")
    return avisos


def recientes(horas: int = 48) -> list[dict]:
    """Para la web (datos/stock.json): lo que el Worker manda por privado."""
    limite = datetime.now(timezone.utc) - timedelta(hours=horas)
    campos = ("clave", "modelo", "tienda", "titulo", "precio", "url_afiliado", "slug", "cuando")
    return [{k: a.get(k) for k in campos} for a in detector.cargar(AVISOS, []) if _iso(a["cuando"]) > limite]
