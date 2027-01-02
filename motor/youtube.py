"""Cada vídeo nuevo del canal de YouTube de Botín Gamer sale también en el canal principal de Telegram.

Petición del usuario (8-dic-2026): «publica los vídeos de YouTube en el canal principal de Telegram
cada vez que salgan». Se lee el feed RSS público del canal (sin API ni clave): solo trae lo que ya es
público, así que los vídeos programados aparecen cuando se estrenan. Entran vídeos largos y Shorts.

Estado en datos/youtube.json (ids ya vistos). La primera vez solo se apuntan los que hay, sin avisar.
Uno por pasada y en horario, para no amontonar posts.
"""
import html
import json
import re
import xml.etree.ElementTree as ET

import requests

from motor import config, detector

CANAL_ID = "UCz1lVz67t2X3bef5luyKoxA"
FEED = f"https://www.youtube.com/feeds/videos.xml?channel_id={CANAL_ID}"
ESTADO = config.DATOS / "youtube.json"
NS = {"a": "http://www.w3.org/2005/Atom", "yt": "http://www.youtube.com/xml/schemas/2015",
      "media": "http://search.yahoo.com/mrss/"}


def leer_feed() -> list[dict]:
    r = requests.get(FEED, timeout=30, headers={"User-Agent": "Mozilla/5.0"})
    r.raise_for_status()
    raiz = ET.fromstring(r.content)
    videos = []
    for e in raiz.findall("a:entry", NS):
        vid = e.findtext("yt:videoId", namespaces=NS)
        enlace = e.find("a:link", NS).get("href")
        videos.append({
            "id": vid,
            "titulo": e.findtext("a:title", namespaces=NS) or "",
            "enlace": enlace,
            "short": "/shorts/" in enlace,
            "publicado": e.findtext("a:published", namespaces=NS),
        })
    videos.sort(key=lambda v: v["publicado"])   # del más antiguo al más nuevo
    return videos


def _titulo_limpio(t: str) -> str:
    return re.sub(r"\s*#shorts\b", "", t, flags=re.I).strip()


def texto(v: dict) -> str:
    cabecera = "📱 NUEVO SHORT EN YOUTUBE" if v["short"] else "🎬 NUEVO VÍDEO EN YOUTUBE"
    return (f"<b>{cabecera}</b>\n\n{html.escape(_titulo_limpio(v['titulo']))}\n\n"
            f"▶️ {v['enlace']}\n\n"
            "Si te gusta, suscríbete al canal: así nos ayudas a seguir cazando chollos 🏴‍☠️")


def destino() -> str | None:
    if config.MODO == "produccion":
        return config.CANAL or None
    if config.MODO == "pruebas":
        return config.CANAL_PRUEBAS or None
    return None


def enviar(v: dict, chat: str) -> bool:
    base = f"https://api.telegram.org/bot{config.TOKEN}"
    botones = {"inline_keyboard": [[{"text": "▶️ Ver en YouTube", "url": v["enlace"]}],
                                   [{"text": "🔔 Suscribirme", "url": f"https://www.youtube.com/channel/{CANAL_ID}?sub_confirmation=1"}]]}
    datos = {"chat_id": chat, "parse_mode": "HTML", "reply_markup": json.dumps(botones),
             "disable_notification": "true"}   # sin sonido (2-ene-2027)
    miniatura = f"https://i.ytimg.com/vi/{v['id']}/{'hqdefault' if v['short'] else 'maxresdefault'}.jpg"
    r = requests.post(f"{base}/sendPhoto", data={**datos, "photo": miniatura, "caption": texto(v)}, timeout=40)
    if r.ok:
        return True
    print(f"[youtube] foto rechazada ({r.status_code}), va solo texto")
    r = requests.post(f"{base}/sendMessage", data={**datos, "text": texto(v)}, timeout=30)
    if not r.ok:
        print(f"[youtube] error {r.status_code}: {r.text[:200]}")
    return r.ok


def publicar(en_horario: bool) -> int:
    try:
        videos = leer_feed()
    except Exception as e:
        print(f"[youtube] no se pudo leer el feed: {type(e).__name__}: {e}")
        return 0
    estado = detector.cargar(ESTADO, None)
    if estado is None:   # primera vez: apuntar lo que ya hay, sin avisar
        detector.guardar(ESTADO, {"vistos": [v["id"] for v in videos]})
        print(f"[youtube] estado inicial: {len(videos)} vídeos apuntados")
        return 0
    vistos = set(estado["vistos"])
    nuevos = [v for v in videos if v["id"] not in vistos]
    chat = destino()
    if not nuevos or not chat or not config.TOKEN or not en_horario:
        return 0
    v = nuevos[0]
    ok = enviar(v, chat)
    if ok:
        estado["vistos"] = (estado["vistos"] + [v["id"]])[-200:]
        detector.guardar(ESTADO, estado)
    print(f"[youtube] «{v['titulo']}» {'enviado' if ok else 'NO enviado'} a {chat}")
    return int(ok)
