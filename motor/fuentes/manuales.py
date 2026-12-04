"""Chollos publicados a mano con /amazon y /ali en el bot (Cloudflare Worker).

Sin API no se pueden leer precios de Amazon (hasta tener la Creators API) ni de
AliExpress (hasta que aprueben la Affiliates API), así que la web muestra lo que
el equipo publica con el bot. El Worker los guarda 3 días y los sirve en
/manuales.json. Ya han salido en Telegram: el motor no los vuelve a mandar.
"""
import requests

from motor import config
from motor.fuentes.tradedoubler import PLAT_TITULO
from motor.modelo import Producto


def leer() -> list[Producto]:
    r = requests.get(f"{config.BOT_URL}/manuales.json", timeout=30)
    r.raise_for_status()
    productos = []
    for a in r.json():
        titulo = (a.get("titulo") or "").strip()
        if not titulo or not a.get("precio") or not a.get("url"):
            continue
        productos.append(Producto(
            tienda=a.get("tienda") or "Amazon",
            id_tienda=a["id"],
            titulo=titulo,
            precio=float(a["precio"]),
            precio_antes=float(a["antes"]) if a.get("antes") else None,
            url_afiliado=a["url"],
            plataforma=next((pl for pl, rx in PLAT_TITULO if rx.search(titulo)), ""),
            cupon=a.get("cupon") or "",
            manual=True,
        ))
    print(f"[manuales] {len(productos)} publicados con /amazon o /ali")
    return productos
