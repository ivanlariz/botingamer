"""Correcciones puntuales de mensajes ya publicados: edita sin volver a publicar ni avisar a nadie.

datos/corregir_telegram.json = [{"canal": "@…", "msg": 1, "filas": [[{text,url}]], "texto": "…" | null, "foto": true}]
Cada mensaje corregido sale de la lista; los que fallan se reintentan (3 veces como mucho).
"""
import json
import time

import requests

from . import config, detector

RUTA = "corregir_telegram.json"


def pasar() -> int:
    ruta = config.DATOS / RUTA
    lista = detector.cargar(ruta, [])
    if not lista or config.MODO != "produccion" or not config.TOKEN:
        return 0
    base, quedan, n = f"https://api.telegram.org/bot{config.TOKEN}", [], 0
    for m in lista:
        d = {"chat_id": m["canal"], "message_id": m["msg"], "reply_markup": json.dumps({"inline_keyboard": m["filas"]})}
        if m.get("texto"):
            metodo = "editMessageCaption" if m["foto"] else "editMessageText"
            d |= {"parse_mode": "HTML", "caption" if m["foto"] else "text": m["texto"]}
            if not m["foto"]:
                d["link_preview_options"] = '{"is_disabled": true}'
        else:
            metodo = "editMessageReplyMarkup"
        try:
            r = requests.post(f"{base}/{metodo}", data=d, timeout=30)
            ok, error = r.ok or "message is not modified" in r.text, r.text[:150]
        except requests.RequestException as e:
            ok, error = False, type(e).__name__
        if ok:
            n += 1
        else:
            print(f"[corregir] {m['canal']}/{m['msg']}: {error}")
            m["fallos"] = m.get("fallos", 0) + 1
            if m["fallos"] < 3:
                quedan.append(m)
        time.sleep(1)
    detector.guardar(ruta, quedan)
    print(f"[corregir] {n} mensajes corregidos, {len(quedan)} pendientes")
    return n
