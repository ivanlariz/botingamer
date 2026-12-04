"""Comparador «Precio de <consola> hoy»: el precio de cada consola en todas las tiendas.

Se calcula con el catálogo completo de cada pasada (no solo los chollos) y se
guarda en datos/consolas.json, que la web convierte en /precio/<modelo>/.
"""
import re

from motor import config, detector

CONSOLAS = config.DATOS / "consolas.json"

# (slug, nombre, regex del título, precio mínimo para descartar accesorios, texto)
MODELOS = [
    ("ps5", "PS5", r"(ps5|playstation ?5)(?! pro)", 300,
     "la PlayStation 5 (Slim estándar y Digital, solas o en pack)"),
    ("ps5-pro", "PS5 Pro", r"(ps5|playstation ?5) pro", 600, "la PlayStation 5 Pro"),
    ("switch-2", "Nintendo Switch 2", r"switch 2", 350, "la Nintendo Switch 2, sola o en pack con juego"),
    ("switch-oled", "Nintendo Switch OLED", r"switch.*oled", 250, "la Nintendo Switch modelo OLED"),
    ("xbox-series-x", "Xbox Series X", r"xbox series x", 350, "la Xbox Series X"),
    ("xbox-series-s", "Xbox Series S", r"xbox series s", 200, "la Xbox Series S"),
    ("steam-deck", "Steam Deck", r"steam deck", 300, "la Steam Deck OLED"),
]
# lo que no es la consola aunque la nombre
NO_CONSOLA = re.compile(r"mando|funda|carcasa|soporte|base de carga|cargador|cable|protector|"
                        r"auricular|volante|skin|vinilo|juego para|compatible|estuche|bolsa|maleta|"
                        r"reacondicionad|segunda mano|usad", re.I)


def es_consola(p, rx, minimo) -> bool:
    t = p.titulo
    return (p.precio >= minimo and rx.search(t) is not None and not NO_CONSOLA.search(t)
            and ("consola" in t.lower() or "consola" in (p.categoria or "").lower()))


def calcular(productos) -> dict:
    salida = {}
    for slug, nombre, patron, minimo, texto in MODELOS:
        rx = re.compile(patron, re.I)
        ofertas = [p for p in productos if es_consola(p, rx, minimo)]
        ofertas.sort(key=lambda p: p.precio)
        # una fila por tienda y producto, las 12 más baratas
        salida[slug] = {
            "nombre": nombre, "texto": texto,
            "ofertas": [{**p.a_dict()} for p in ofertas[:12]],
        }
    return salida


def guardar(productos):
    datos = calcular(productos)
    detector.guardar(CONSOLAS, datos)
    print("[consolas] " + ", ".join(f"{d['nombre']}: {len(d['ofertas'])}" for d in datos.values()))
