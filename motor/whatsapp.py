"""Aviso de stock de PS5 por WhatsApp, solo para el dueño del canal (CallMeBot, uso personal).

Necesita dos secretos en GitHub: WHATSAPP_TELEFONO (con prefijo, p. ej. +34600111222) y
WHATSAPP_APIKEY (la clave que manda CallMeBot al activarlo). Sin ellos, no hace nada.
"""
import os

import requests


def _texto(avisos: list[dict]) -> str:
    lineas = ["*¡HAY STOCK DE PS5!*"]
    for a in avisos:
        precio = f"{a['precio']:.2f}".replace(".", ",")
        lineas.append(f"\n{a['modelo']} en {a['tienda']}: *{precio} €*")
        lineas.append(a.get("url_afiliado") or a.get("url") or "")
    lineas.append("\nbotingamer.es/stock-ps5/")
    return "\n".join(lineas)


def avisar_stock(avisos: list[dict]) -> None:
    telefono, clave = os.environ.get("WHATSAPP_TELEFONO"), os.environ.get("WHATSAPP_APIKEY")
    if not (telefono and clave and avisos):
        return
    try:
        r = requests.get("https://api.callmebot.com/whatsapp.php",
                         params={"phone": telefono, "text": _texto(avisos), "apikey": clave}, timeout=30)
        print(f"[whatsapp] aviso de stock enviado: {r.status_code}")
    except requests.RequestException as e:
        print(f"[whatsapp] no se ha podido enviar: {type(e).__name__}")
