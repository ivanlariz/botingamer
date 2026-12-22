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
    if "#publi" in t:
        t = t.replace("#publi", "Aviso al momento en Telegram: t.me/BotinGamer\n\n#publi")
    else:   # tienda sin afiliación: sin #publi
        t += "\n\nAviso al momento en Telegram: t.me/BotinGamer"
    return re.sub(r"\n{3,}", "\n\n", t).strip()


IG_HORA = 20          # a partir de esta hora (Madrid) salen en Instagram los mejores del día
IG_N = 8             # chollos del carrusel del día (portada + una tarjeta por chollo; máx. 10 fotos)
IG_DIA = config.DATOS / "instagram_dia.json"        # {"dia": ..., "hecho": bool}
IG_PENDIENTES = config.DATOS / "instagram_pendientes.json"
NO_IG = re.compile(r"funko|figura|peluche|camiseta|taza|llavero", re.I)


def _activo() -> bool:
    return bool(os.environ.get("MAKE_WEBHOOK")) and config.MODO == "produccion"


def _texto_ig(c: dict) -> str:
    """En Instagram los enlaces del texto no se pueden pulsar: se manda a la bio y a Telegram."""
    t = re.sub(r"Aviso al momento en Telegram: t\.me/BotinGamer(\n\n#publi)?", "", _texto(c)).strip()
    publi = "" if c["tienda"] in config.SIN_AFILIACION else " #publi"
    return (t + "\n\n🔗 Enlace en la bio (botingamer.es) y avisos al momento en Telegram: t.me/BotinGamer"
            "\n\n#chollos #videojuegos #ofertas #gaming #botingamer" + publi)


def _texto_resumen(elegidos: list[dict]) -> str:
    """Texto de la foto resumen: la lista de chollos (en Instagram los enlaces no se pueden pulsar)."""
    from motor.tarjeta import _euros
    lineas = [f"🔥 Los {len(elegidos)} chollos gaming de hoy", ""]
    for i, c in enumerate(elegidos, 1):
        lineas.append(f"{i}. {c['titulo']} · {_euros(c['precio'])} (-{c['descuento']}%) en {c['tienda']}")
    lineas += ["", "Los precios pueden cambiar en cualquier momento.",
               "🔗 Todos en la web (enlace en la bio) y al momento en Telegram: t.me/BotinGamer",
               "", "#chollos #videojuegos #ofertas #gaming #botingamer #publi"]
    return "\n".join(lineas)


def preparar_instagram() -> None:
    """Una vez al día, desde las IG_HORA: UN carrusel con los IG_N mejores chollos publicados hoy
    (los chollos sueltos ya van a Telegram), en JPG dentro de la web que se va a desplegar
    (Instagram pide una foto pública)."""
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
    # los mejores, primero uno por tienda (variedad) y, si faltan, se completa con el resto
    orden = sorted(de_hoy, key=lambda c: -c.get("puntos", 0))
    elegidos, tiendas = [], set()
    for c in orden:
        if c["tienda"] not in tiendas:
            elegidos.append(c)
            tiendas.add(c["tienda"])
    elegidos = elegidos[:IG_N]
    elegidos += [c for c in orden if c not in elegidos][:IG_N - len(elegidos)]
    elegidos.sort(key=lambda c: -c.get("puntos", 0))
    pendientes = []
    if len(elegidos) >= 3:   # con menos no merece una publicación
        try:
            carpeta = config.SITIO / "img" / "t"
            carpeta.mkdir(parents=True, exist_ok=True)
            (config.DATOS / "tarjetas_ig").mkdir(exist_ok=True)
            fotos, con_foto = [], []
            for c in elegidos:
                jpg = io.BytesIO()
                try:
                    Image.open(io.BytesIO(tarjeta.generar(c))).convert("RGB").save(jpg, "JPEG", quality=88)
                except tarjeta.SinFoto:   # sin foto no entra en el carrusel
                    print(f"[instagram] sin foto, fuera del carrusel: {c['titulo'][:50]}")
                    continue
                fotos.append((f"{c['slug']}.jpg", jpg.getvalue()))
                con_foto.append(c)
            elegidos = con_foto
            if len(elegidos) < 3:
                raise tarjeta.SinFoto("menos de 3 chollos con foto")
            fotos.insert(0, (f"carrusel-{hoy}.jpg", tarjeta.portada_carrusel(elegidos, ahora.date())))
            for nombre, datos in fotos:
                (carpeta / nombre).write_bytes(datos)
                # copia en datos/ (con la fecha delante) para que la web la siga sirviendo unos días
                (config.DATOS / "tarjetas_ig" / f"{hoy}__{nombre}").write_bytes(datos)
            pendientes.append({"red": "carrusel",
                               # mismo formato que pide «Create a carousel post» de Make (campo Files mapeado)
                               "imagenes": [{"media_type": "IMAGE", "image_url": f"{config.DOMINIO}/img/t/{n}"}
                                            for n, _ in fotos],
                               "mensaje": _texto_resumen(elegidos), "titulo": f"Los {len(elegidos)} chollos de hoy"})
        except Exception as e:
            print(f"[instagram] carrusel: {type(e).__name__}: {e}")
    detector.guardar(IG_PENDIENTES, pendientes)
    detector.guardar(IG_DIA, {"dia": hoy})
    print(f"[instagram] {len(pendientes)} mejores del día preparados")


def _esperar_fotos(urls: list[str]) -> None:
    """Instagram falla con «Media ID is not available» si alguna foto tarda en servirse (recién
    desplegada): antes de avisar a Make se comprueba que todas cargan, y se deja un margen."""
    for url in urls:
        for _ in range(12):
            try:
                r = requests.get(url, timeout=20)
                if r.ok and r.headers.get("content-type", "").startswith("image/"):
                    break
            except requests.RequestException:
                pass
            time.sleep(10)
        else:
            print(f"[instagram] la foto no carga: {url}")
    if urls:
        time.sleep(20)


def publicar_instagram() -> None:
    """Manda a Make los preparados (la web con sus tarjetas ya está desplegada)."""
    pendientes = detector.cargar(IG_PENDIENTES, [])
    if not pendientes or not _activo():
        return
    for i, d in enumerate(pendientes):
        _esperar_fotos([x["image_url"] for x in d.get("imagenes", [])] + ([d["tarjeta"]] if d.get("tarjeta") else []))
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


# Meta pide verificar la identidad para publicar en la página (error 368, 9-dic-2026; tardan hasta 48 h).
# Mientras, los chollos no van a Facebook (fallarían todos). Instagram, reels y YouTube siguen igual.
# Quitar la pausa (False) cuando Meta confirme la verificación.
PAUSA_FACEBOOK = False  # probando de nuevo tras la verificación (9-dic)


def publicar(c: dict) -> bool:
    url = os.environ.get("MAKE_WEBHOOK")
    if not url or config.MODO != "produccion" or not c.get("con_ficha", True) or PAUSA_FACEBOOK:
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
