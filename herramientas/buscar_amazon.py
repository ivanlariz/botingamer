"""Busca ofertas de videojuegos en Amazon.es (sin API) para proponerlas a mano en datos/propuestos.json.

Uso: python -m herramientas.buscar_amazon [descuento_minimo]
Saca ASIN, título, precio, precio anterior (el que muestra Amazon: «Recomendado» o tachado) y %.
"""
import html
import re
import sys

from curl_cffi import requests

NODOS = {  # categorías de Videojuegos en amazon.es
    "PS5": "20929006031", "Switch": "12925279031", "Switch 2": "", "Xbox Series": "20929007031",
    "PC": "665498031", "Accesorios": "", "Todo": "599382031",
}
BUSQUEDAS = ["ps5 juego", "nintendo switch juego", "switch 2", "xbox series juego", "mando ps5",
             "auriculares gaming", "dualsense", "amiibo", "ps5 accesorios", "lego videojuego"]


def _num(t: str) -> float:
    return float(t.replace("\xa0", "").replace("€", "").replace(".", "").replace(",", ".").strip())


def buscar(minimo: int = 25) -> list[dict]:
    s = requests.Session(impersonate="chrome")
    vistos, salida = set(), []
    for q in BUSQUEDAS:
        url = f"https://www.amazon.es/s?k={q.replace(' ', '+')}&i=videogames&rh=p_n_pct-off-with-tax%3A{minimo}-"
        t = s.get(url, headers={"Accept-Language": "es-ES,es;q=0.9"}, timeout=30).text
        for b in re.findall(r'<div role="listitem" data-asin="(\w{10})"(.*?)(?=<div role="listitem" data-asin=|$)', t, re.S):
            asin, bloque = b
            if asin in vistos or "patrocinado" in bloque.lower():
                continue
            tit = re.search(r'<h2[^>]*aria-label="([^"]+)"', bloque) or re.search(r'<h2.*?<span[^>]*>([^<]+)</span>', bloque, re.S)
            ahora = re.search(r'<span class="a-price"[^>]*>\s*<span class="a-offscreen">([^<]+)</span>', bloque)
            antes = re.search(r'a-text-price"[^>]*>\s*<span class="a-offscreen">([^<]+)</span>', bloque)
            if not (tit and ahora and antes):
                continue
            try:
                p, a = _num(ahora.group(1)), _num(re.sub(r"^[^\d]*", "", antes.group(1)))
            except ValueError:
                continue
            if a <= p:
                continue
            d = round((1 - p / a) * 100)
            estrellas = re.search(r'(\d,\d) de 5 estrellas', bloque)
            opiniones = re.search(r'aria-label="([\d.]+) valoraciones', bloque)
            vistos.add(asin)
            salida.append({"asin": asin, "titulo": html.unescape(tit.group(1)).strip(), "precio": p, "antes": a,
                           "descuento": d, "busqueda": q, "estrellas": estrellas.group(1) if estrellas else "",
                           "opiniones": opiniones.group(1) if opiniones else ""})
    return sorted(salida, key=lambda x: -x["descuento"])


if __name__ == "__main__":
    for x in buscar(int(sys.argv[1]) if len(sys.argv) > 1 else 25):
        print(f"{x['asin']} -{x['descuento']:>2}% {x['precio']:>7.2f} (antes {x['antes']:.2f}) ★{x['estrellas']} "
              f"({x['opiniones']}) {x['titulo'][:85]}")
