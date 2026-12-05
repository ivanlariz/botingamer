"""Chollos a la página de Facebook «Botín Gamer» y a Instagram @botingamer, a través de Make.com.

El motor manda cada chollo publicado en el canal a un webhook de Make (secreto MAKE_WEBHOOK)
y el escenario de Make lo publica en la página con el enlace a la ficha (Facebook saca la
vista previa con la foto). A Instagram solo van los 3 mejores del día (por la tarde) con la tarjeta
en JPG, que se guarda en la web (sitio/img/t/<slug>.jpg) al preparar, antes de desplegar; y el vídeo
diario como Reel (lo manda motor/video.py). Sin el secreto no hace nada.

Como mucho MAX_DIA posts al día: el plan gratis de Make da 1.000 operaciones al mes y cada
post gasta 2 (webhook + publicar). Además, en Facebook más de eso cansa.
"""
import html
import os
import shutil
import time
import re
from datetime import datetime
from zoneinfo import ZoneInfo

import requests

from motor import config, detector

MAX_DIA = 8
CUENTA = config.DATOS / "facebook_dia.json"   # {"dia": "AAAA-MM-DD", "n": posts enviados ese día}


def _texto(c: dict) -> str:
    from motor.telegram import texto_post
    t = texto_post(c)
    t = re.sub(r"<s>(.*?)</s>", r"\1", t)          # en Facebook no hay tachado
    t = re.sub(r"<[^>]+>", "", t)
    t = html.unescape(t)
    t = re.sub(r"🗺️ Mapa del tesoro: \S+\n?", "", t)  # el enlace va aparte (vista previa)
    t = t.replace("#publi", "Aviso al momento en Telegram: t.me/BotinGamer\n\n#publi")
    return re.sub(r"\n{3,}", "\n\n", t).strip()


IG_HORA = 20          # a partir de esta hora (Madrid) salen en Instagram los mejores del día
IG_N = 3
IG_DIA = config.DATOS / "instagram_dia.json"        # {"dia": ..., "hecho": bool}
IG_PENDIENTES = config.DATOS / "instagram_pendientes.json"
NO_IG = re.compile(r"funko|figura|peluche|camiseta|taza|llavero", re.I)


def _activo() -> bool:
    return bool(os.environ.get("MAKE_WEBHOOK")) and config.MODO == "produccion"


def _texto_ig(c: dict) -> str:
    """En Instagram los enlaces del texto no se pueden pulsar: se manda a la bio y a Telegram."""
    t = _texto(c).replace("Aviso al momento en Telegram: t.me/BotinGamer\n\n#publi", "").strip()
    return (t + "\n\n🔗 Enlace en la bio (botingamer.es) y avisos al momento en Telegram: t.me/BotinGamer"
            "\n\n#chollos #videojuegos #ofertas #gaming #botingamer #publi")


def preparar_instagram() -> None:
    """Una vez al día, desde las IG_HORA: los IG_N mejores chollos publicados hoy, con su tarjeta en
    JPG dentro de la web que se va a desplegar (Instagram pide una foto pública)."""
    if not _activo() or not config.DESPLEGAR:
        return
    ahora = datetime.now(ZoneInfo(config.ZONA))
    hoy = ahora.date().isoformat()
    estado = detector.cargar(IG_DIA, {})
    if ahora.hour < IG_HORA or estado.get("dia") == hoy:
        return
    import io
    import json
    from PIL import Image
    from motor import tarjeta
    chollos = json.loads((config.DATOS / "chollos.json").read_text(encoding="utf-8"))
    de_hoy = [c for c in chollos if (c.get("publicado") or c.get("visto") or "")[:10] == hoy
              and not NO_IG.search(c["titulo"])]
    elegidos, tiendas = [], set()
    for c in sorted(de_hoy, key=lambda c: -c.get("puntos", 0)):
        if c["tienda"] in tiendas and len(de_hoy) > IG_N:
            continue  # variedad de tiendas
        elegidos.append(c)
        tiendas.add(c["tienda"])
        if len(elegidos) == IG_N:
            break
    carpeta = config.SITIO / "img" / "t"
    carpeta.mkdir(parents=True, exist_ok=True)
    pendientes = []
    for c in elegidos:
        try:
            png = tarjeta.generar(c)
            Image.open(io.BytesIO(png)).convert("RGB").save(carpeta / f"{c['slug']}.jpg", quality=88)
            # copia en datos/ (con la fecha delante) para que la web la siga sirviendo unos días
            (config.DATOS / "tarjetas_ig").mkdir(exist_ok=True)
            shutil.copy2(carpeta / f"{c['slug']}.jpg", config.DATOS / "tarjetas_ig" / f"{hoy}__{c['slug']}.jpg")
            pendientes.append({"red": "instagram", "tarjeta": f"{config.DOMINIO}/img/t/{c['slug']}.jpg",
                               "mensaje": _texto_ig(c), "titulo": c["titulo"]})
        except Exception as e:
            print(f"[instagram] tarjeta de {c.get('slug')}: {type(e).__name__}: {e}")
    detector.guardar(IG_PENDIENTES, pendientes)
    detector.guardar(IG_DIA, {"dia": hoy})
    print(f"[instagram] {len(pendientes)} mejores del día preparados")


def publicar_instagram() -> None:
    """Manda a Make los preparados (la web con sus tarjetas ya está desplegada)."""
    pendientes = detector.cargar(IG_PENDIENTES, [])
    if not pendientes or not _activo():
        return
    for i, d in enumerate(pendientes):
        if i:
            # Instagram tarda en procesar cada foto: si llegan varias a la vez falla con
            # «Media ID is not available» y Make desactiva el escenario (5-dic-2026)
            time.sleep(45)
        try:
            r = requests.post(os.environ["MAKE_WEBHOOK"], json=d, timeout=30)
            print(f"[instagram] {d['titulo'][:40]} → Make: {r.status_code}")
        except requests.RequestException as e:
            print(f"[instagram] Make no responde: {type(e).__name__}")
    detector.guardar(IG_PENDIENTES, [])


def publicar(c: dict) -> bool:
    url = os.environ.get("MAKE_WEBHOOK")
    if not url or config.MODO != "produccion" or not c.get("con_ficha", True):
        return False
    hoy = datetime.now(ZoneInfo(config.ZONA)).date().isoformat()
    cuenta = detector.cargar(CUENTA, {})
    if cuenta.get("dia") != hoy:
        cuenta = {"dia": hoy, "n": 0}
    if cuenta["n"] >= MAX_DIA:
        return False
    try:
        r = requests.post(url, json={"mensaje": _texto(c), "enlace": f"{config.DOMINIO}/c/{c['slug']}/",
                                     "imagen": c.get("imagen", ""), "titulo": c["titulo"]}, timeout=30)
    except requests.RequestException as e:
        print(f"[facebook] Make no responde: {type(e).__name__}")
        return False
    if r.ok:
        cuenta["n"] += 1
        detector.guardar(CUENTA, cuenta)
    print(f"[facebook] {c['titulo'][:40]} → Make: {r.status_code}")
    return r.ok
