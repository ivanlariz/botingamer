"""Correcciones puntuales de mensajes ya publicados: edita sin volver a publicar ni avisar a nadie.

datos/corregir_telegram.json = [{"canal": "@…", "msg": 1, "filas": [[{text,url}]], "texto": "…" | null, "foto": true}]
Con "chollo": {…} en vez de "filas"/"texto" se rehace la tarjeta (foto, texto y botones) de un chollo ya publicado.
Cada mensaje corregido sale de la lista; los que fallan se reintentan (3 veces como mucho).
"""
import json
import time

import requests

from . import config, detector, tarjeta, telegram

RUTA = "corregir_telegram.json"


def _tarjeta(base: str, m: dict) -> bool:
    c = m["chollo"]
    png = tarjeta.generar(c)   # sin foto lanza SinFoto y se queda como está
    media = {"type": "photo", "media": "attach://foto", "caption": telegram.texto_post(c), "parse_mode": "HTML"}
    r = requests.post(f"{base}/editMessageMedia", data={
        "chat_id": m["canal"], "message_id": m["msg"], "media": json.dumps(media),
        "reply_markup": json.dumps({"inline_keyboard": m["filas"]} if m.get("filas") else telegram.teclado(c))},
        files={"foto": ("chollo.png", png, "image/png")}, timeout=60)
    if not r.ok:
        print(f"[corregir] {r.status_code}: {r.text[:150]}")
    return r.ok


def pasar() -> int:
    ruta = config.DATOS / RUTA
    lista = detector.cargar(ruta, [])
    if not lista or config.MODO != "produccion" or not config.TOKEN:
        return 0
    base, quedan, n = f"https://api.telegram.org/bot{config.TOKEN}", [], 0
    for m in lista:
        if m.get("chollo"):
            try:
                ok, error = _tarjeta(base, m), "Telegram no la acepta"
            except Exception as e:
                ok, error = False, type(e).__name__
            n += ok
            if not ok:
                print(f"[corregir] {m['canal']}/{m['msg']}: {error}")
                m["fallos"] = m.get("fallos", 0) + 1
                if m["fallos"] < 3:
                    quedan.append(m)
            continue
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
