"""Chollos de Amazon publicados a mano con /amazon en el bot (Cloudflare Worker).

Sin la Creators API no se pueden leer precios de Amazon de forma automática, así
que la web muestra lo que el equipo publica con /amazon <enlace> <precio> <antes>
<título>. El Worker los guarda 3 días y los sirve en /amazon.json. Ya se han
publicado en Telegram, así que el motor no los vuelve a mandar al canal.
"""
import requests

from motor import config
from motor.fuentes.tradedoubler import PLAT_TITULO
from motor.modelo import Producto


def leer() -> list[Producto]:
    r = requests.get(f"{config.BOT_URL}/amazon.json", timeout=30)
    r.raise_for_status()
    productos = []
    for a in r.json():
        titulo = (a.get("titulo") or "").strip()
        if not titulo or not a.get("precio") or not a.get("url"):
            continue
        productos.append(Producto(
            tienda="Amazon",
            id_tienda=a["asin"],
            titulo=titulo,
            precio=float(a["precio"]),
            precio_antes=float(a["antes"]) if a.get("antes") else None,
            url_afiliado=a["url"],
            plataforma=next((pl for pl, rx in PLAT_TITULO if rx.search(titulo)), ""),
        ))
    print(f"[amazon] {len(productos)} publicados con /amazon")
    return productos
