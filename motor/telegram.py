"""Publica chollos en el canal de Telegram con el bot @BotinGamerBot."""
import html
import io
import json
import re

import requests

from motor import config, tarjeta

BOT = "BotinGamerBot"


def destino() -> str | None:
    if config.MODO == "produccion":
        return config.CANAL
    if config.MODO == "pruebas":
        return config.CANAL_PRUEBAS or None
    return None


def euros(valor: float) -> str:
    return f"{valor:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".") + "€"


def grito(descuento: int, minimo: bool = False) -> str:
    """Cabecera pirata según lo gordo que sea el botín (igual que en el Worker: bot/src/index.js)."""
    if descuento >= 50 or (minimo and descuento >= 35):
        return "🏴‍☠️ <b>¡TESORO A LA VISTA!</b>"
    if descuento >= 30:
        return "💰 <b>¡BOTÍN JUGOSO!</b>"
    return "🔭 <b>¡BOTÍN AVISTADO!</b>"


def texto_post(c: dict) -> str:
    t = html.escape(c["titulo"])
    if c["tienda"] == "Play-Asia" and not c.get("descuento"):  # novedad de importación, sin rebaja
        cabecera = "🆕 <b>¡NOVEDAD DE IMPORTACIÓN!</b>"
    else:
        cabecera = grito(c["descuento"], c.get("minimo_historico"))
    lineas = [cabecera, "", f"<b>{t}</b>", ""]
    rebaja = f" (-{c['descuento']}%)" if c.get("descuento") else ""
    lineas.append(f"💰 AHORA: <b>{euros(c['precio'])}</b>{rebaja}")
    otras = c.get("otras") or ([[c["tienda_ref"], c["precio_ref"]]] if c.get("tienda_ref") else [])
    if not c.get("tienda_ref") and c["precio_ref"] > c["precio"]:
        lineas.append(f"❌ ANTES: <s>{euros(c['precio_ref'])}</s>")
    if c.get("minimo_historico"):
        lineas.append("📜 El precio más bajo jamás visto")
    lineas.append(f"⚓ Puerto: {html.escape(c['tienda'])}")
    if otras:  # el mismo producto en otras tiendas, más caro
        lineas += ["", "🆚 <b>Compara:</b>"]
        lineas += [f"❌ {html.escape(t)}: {euros(pr)}" for t, pr in otras]
        lineas.append(f"✅ {html.escape(c['tienda'])}: <b>{euros(c['precio'])}</b>")
    if c.get("envio_espana"):
        lineas.append("🇪🇸 Envío desde España: sin aduanas y llega en pocos días")
    elif c.get("envio_rapido"):
        lineas.append("🚚 Envío rápido: llega en 5 días o menos")
    if c.get("cupon"):
        lineas.append(f"🗝️ Llave del cofre (cupón): <code>{html.escape(c['cupon'])}</code>  <i>(toca para copiar)</i>")
        if c.get("precio_sin_cupon"):
            lineas.append(f"   ↳ Precio con el código ya aplicado (sin código: {euros(c['precio_sin_cupon'])})")
    lineas.append("")
    if c.get("con_ficha", True):
        lineas.append(f"🗺️ <b>Mapa del tesoro:</b> {config.DOMINIO}/c/{c['slug']}/")
    else:  # publicado a mano sin ficha en la web: enlace directo a la tienda
        lineas.append(f"🏴‍☠️ <b><a href=\"{html.escape(c['url_afiliado'])}\">¡Al abordaje en {html.escape(c['tienda'])}!</a></b> 👈")
    if c["tienda"] not in config.SIN_AFILIACION:   # sin enlace de afiliado no es publicidad
        lineas += ["", "#publi"]
    return "\n".join(lineas).rstrip()


def teclado(c: dict) -> dict:
    """Botones bajo el post: votos «¡Botín!» / «Saqueado» (los atiende el Worker), alerta de un toque y ficha."""
    if not c.get("con_ficha", True):  # manual sin ficha: botón directo a la tienda
        return {"inline_keyboard": [
            [{"text": "💰 ¡Botín!", "callback_data": f"f:{c['clave']}"},
             {"text": "💀 Saqueado", "callback_data": f"x:{c['clave']}"}],
            [{"text": f"🛒 Ir a {c['tienda']}", "url": c["url_afiliado"]}],
        ]}
    return {"inline_keyboard": [
        [{"text": "💰 ¡Botín!", "callback_data": f"f:{c['clave']}"},
         {"text": "💀 Saqueado", "callback_data": f"x:{c['clave']}"}],
        [{"text": "🔔 Avísame si baja", "url": f"https://t.me/{BOT}?start=a_{c['clave']}"},
         {"text": "📈 Ver ficha", "url": f"{config.DOMINIO}/c/{c['slug']}/"}],
    ]}


# Canales temáticos: cada chollo sale en @BotinGamer y, además, en el canal de su nicho (6-dic-2026).
_PC = re.compile(r"\b(teclado|rat[oó]n|monitor|gr[aá]fica|rtx|radeon|ssd|nvme|port[aá]til gaming|pc gaming|"
                 r"alfombrilla|webcam|micr[oó]fono|silla gaming|torre|placa base|procesador|ryzen|intel core|steam deck|"
                 r"fuente( de)? alimentaci[oó]n|refrigeraci[oó]n|disipador|ventilador(es)?|socket|am4|am5|lga ?\d{4}|"
                 r"ddr[45]|memoria ram|disco duro|hdd|caja atx|semitorre|router|wifi 7|tarjeta de red)\b", re.I)

CHOLLAZO_PC = 50  # % de descuento a partir del cual la informática sí sale también en el canal principal


# Retro: consolitas y emuladores portátiles, mini consolas y todo lo de los 2000 para atrás (petición 6-dic-2026)
_RETRO = re.compile(r"\b(retro|evercade|anbernic|miyoo|retroid|trimui|powkiddy|8bitdo|consolita|mini ?consola|"
                    r"consola (port[aá]til )?(retro|cl[aá]sica)|emulador(es)?|arcade|recalbox|retropie|"
                    r"nes|snes|super nintendo|nintendo 64|n64|gamecube|game ?boy|gba|"
                    r"mega ?drive|master system|dreamcast|saturn|neo ?geo|atari|commodore|amiga|spectrum|"
                    r"ps1|psone|playstation (1|one|classic|2)|ps2)\b", re.I)


def es_retro(c: dict) -> bool:
    from motor.web import plat_slug
    return plat_slug(c) == "retro" or bool(_RETRO.search(c.get("titulo", "")))


def nichos(c: dict) -> list[str]:
    """Canales temáticos donde también va este chollo (solo en producción)."""
    if config.MODO != "produccion":
        return []
    from motor.web import plat_slug
    p = plat_slug(c)
    fuera = []
    if es_retro(c) and config.CANAL_RETRO:
        fuera.append(config.CANAL_RETRO)
    if p in ("switch", "switch-2") and config.CANAL_SWITCH:
        fuera.append(config.CANAL_SWITCH)
    if (p == "pc" or (not p and _PC.search(c.get("titulo", "")))) and config.CANAL_PC:
        fuera.append(config.CANAL_PC)
    return fuera


# Lo que, aunque suene a PC, interesa también a los de consola: juegos, Steam Deck y auriculares
_NO_SOLO_PC = re.compile(r"\b(juego|steam deck|key|clave|steam|auriculares|cascos|headset)\b", re.I)


def solo_pc(c: dict) -> bool:
    """Informática (teclados, monitores, SSD, gráficas…): va solo a @BotinGamerPC, no al canal principal,
    salvo que sea un chollazo (petición 8-dic-2026: «no metas tanto de informática»)."""
    if config.MODO != "produccion" or not config.CANAL_PC or es_retro(c):
        return False
    from motor.web import plat_slug
    p = plat_slug(c)
    if p not in ("", "pc"):
        return False
    titulo = c.get("titulo", "")
    # Juegos y claves de PC (Steam, EA App, puntos…) también solo al canal de PC (petición 9-dic-2026:
    # «no me metas tanto de pc en el principal»). Steam Deck sigue en el principal.
    if p == "pc" and not re.search(r"steam deck", titulo, re.I):
        return True
    if not _PC.search(titulo) or _NO_SOLO_PC.search(titulo):
        return False
    return (c.get("descuento") or 0) < CHOLLAZO_PC


def publicar(c: dict) -> bool:
    if solo_pc(c):
        return enviar(c, config.CANAL_PC)
    chat = destino()
    if not chat or not config.TOKEN:
        print(f"[telegram] sin destino (MODO={config.MODO}); no se publica: {c['titulo']}")
        return False
    ok = enviar(c, chat)
    if ok:
        for extra in nichos(c):
            try:
                if not enviar(c, extra):
                    print(f"[telegram] no salió en {extra}")
            except Exception as e:
                print(f"[telegram] {extra}: {type(e).__name__}")
    return ok


def mandar_foto(datos: dict, urls: list[str], texto: str) -> bool:
    """Post con la foto de la tienda: primero la coge Telegram (entra donde a GitHub le dan 403) y, si no
    puede, la bajamos y la subimos. Sin foto no se manda nada (petición 22-dic-2026)."""
    base = f"https://api.telegram.org/bot{config.TOKEN}"
    datos = {**datos, "caption": texto, "parse_mode": "HTML"}
    if datos.get("chat_id") == config.CANAL:  # en el principal, sin sonido salvo que quien llama diga otra cosa
        datos.setdefault("disable_notification", "true")
    for u in urls:
        r = requests.post(f"{base}/sendPhoto", data={**datos, "photo": u}, timeout=40)
        if r.ok:
            return True
        print(f"[telegram] Telegram no coge la foto ({r.status_code}): {r.text[:150]}")
        img = tarjeta._foto(u)
        if img:
            jpg = io.BytesIO()
            img.save(jpg, "JPEG", quality=90)
            r = requests.post(f"{base}/sendPhoto", data=datos,
                              files={"photo": ("foto.jpg", jpg.getvalue(), "image/jpeg")}, timeout=60)
            if r.ok:
                return True
            print(f"[telegram] foto subida rechazada ({r.status_code}): {r.text[:150]}")
    return False


def sin_sonido(c: dict, chat: str) -> bool:
    """En el canal principal solo suenan los chollos con mucha rebaja y los que manda el equipo a mano."""
    return chat == config.CANAL and not c.get("manual") and (c.get("descuento") or 0) < config.DESCUENTO_CON_SONIDO


def enviar(c: dict, chat: str) -> bool:
    base = f"https://api.telegram.org/bot{config.TOKEN}"
    texto = texto_post(c)
    datos = {"chat_id": chat, "reply_markup": json.dumps(teclado(c)),
             "disable_notification": "true" if sin_sonido(c, chat) else "false"}
    try:  # tarjeta generada: logo, foto, tienda y precio
        png = tarjeta.generar(c)
        r = requests.post(f"{base}/sendPhoto", data={**datos, "caption": texto, "parse_mode": "HTML"},
                          files={"photo": ("chollo.png", png, "image/png")}, timeout=60)
        if r.ok:
            return True
        print(f"[telegram] tarjeta rechazada ({r.status_code}): {r.text[:150]}")
    except tarjeta.SinFoto:
        print("[telegram] sin foto para la tarjeta, pruebo la foto de la tienda")
    except Exception as e:
        print(f"[telegram] no pude generar la tarjeta: {type(e).__name__}: {e}")
    if mandar_foto(datos, tarjeta.urls_foto(c), texto):
        return True
    print(f"[telegram] SIN FOTO, no se publica: {c['titulo'][:60]}")
    return False


def texto_gratis(j: dict) -> str:
    from motor.web import fecha_hora
    lineas = ["🎁 <b>¡JUEGO GRATIS PARA SIEMPRE!</b>", "", f"<b>{html.escape(j['titulo'])}</b>", ""]
    lineas.append("💰 AHORA: <b>GRATIS</b>" + (f" (vale {euros(j['valor'])})" if j.get("valor") else ""))
    lineas.append(f"⚓ Puerto: {html.escape(j['tienda'])} · {html.escape(j['plataforma'])}")
    if j.get("hasta"):
        lineas.append(f"⏳ Hasta el {fecha_hora(j['hasta'])}")
    lineas += ["", "Inicia sesión, pulsa «Obtener» y es tuyo para siempre.", "",
               f"🗺️ Todos los gratis de hoy: {config.DOMINIO}/juegos-gratis/"]
    return "\n".join(lineas)


def publicar_gratis(j: dict) -> bool:
    chat = destino()
    if not chat or not config.TOKEN:
        print(f"[telegram] sin destino (MODO={config.MODO}); no se publica el gratis: {j['titulo']}")
        return False
    botones = json.dumps({"inline_keyboard": [
        [{"text": "🎁 Conseguir gratis", "url": j["url"]}],
        [{"text": "🗺️ Todos los juegos gratis", "url": f"{config.DOMINIO}/juegos-gratis/"}]]})
    return mandar_foto({"chat_id": chat, "reply_markup": botones, "disable_notification": "false"}, [j["imagen"]] if j.get("imagen") else [], texto_gratis(j))


def publicar_semana(lista: list[dict]) -> bool:
    """Domingo: los 10 botines de la semana en un solo mensaje, con enlace a la página."""
    chat = destino()
    if not chat or not config.TOKEN or not lista:
        return False
    nums = ["1️⃣", "2️⃣", "3️⃣", "4️⃣", "5️⃣", "6️⃣", "7️⃣", "8️⃣", "9️⃣", "🔟"]
    items = [f"{nums[i]} <a href=\"{config.DOMINIO}/c/{c['slug']}/\">{html.escape(c['titulo'][:70])}</a>\n"
             f"     💰 <b>{euros(c['precio'])}</b> (-{c['descuento']}%) · {html.escape(c['tienda'])}" for i, c in enumerate(lista)]
    texto = ("🏆 <b>LOS 10 BOTINES DE LA SEMANA</b>\n\nLo más gordo de los últimos 7 días que sigue activo:\n\n"
             + "\n\n".join(items) + "\n\n#publi")
    botones = json.dumps({"inline_keyboard": [[{"text": "🏆 Ver el top de la semana", "url": f"{config.DOMINIO}/mejores-chollos-semana/"}]]})
    r = requests.post(f"https://api.telegram.org/bot{config.TOKEN}/sendMessage", data={
        "chat_id": chat, "text": texto, "parse_mode": "HTML", "reply_markup": botones,
        "link_preview_options": '{"is_disabled": true}'}, timeout=30)
    if not r.ok:
        print(f"[telegram] error semana {r.status_code}: {r.text[:200]}")
    return r.ok


def texto_stock(avisos: list[dict]) -> str:
    modelos = " y ".join(dict.fromkeys(a["modelo"] for a in avisos))
    lineas = [f"🚨 <b>¡HAY STOCK DE {html.escape(modelos.upper())}!</b>", ""]
    for a in avisos[:6]:
        lineas.append(f"🎮 <b>{html.escape(a['titulo'][:90])}</b>")
        lineas.append(f"💰 {euros(a['precio'])} · ⚓ {html.escape(a['tienda'])}" + ("*" if a.get("marketplace") else ""))
        if a.get("marketplace"):
            lineas.append(f"<i>* Marketplace: lo vende {html.escape(a['marketplace'])}, no {html.escape(a['tienda'])}</i>")
        lineas.append(f"👉 <a href=\"{html.escape(a['url_afiliado'])}\">Comprar ahora</a>")
        lineas.append("")
    lineas += ["⚡ Estas unidades vuelan: si la quieres, entra ya.",
               f"📦 Stock en todas las tiendas: {config.DOMINIO}/stock-ps5/",
               f"🔔 Aviso por privado la próxima vez: t.me/{BOT}?start=stock_canal", "", "#stockPS5 #publi"]
    return "\n".join(lineas)


def texto_segunda_mano(nuevas: list[dict]) -> str:
    lineas = ["♻️ <b>PS5 DE SEGUNDA MANO A BUEN PRECIO</b>", ""]
    for n in nuevas[:4]:
        nota = f" · ⭐ {n['nota']}" if n.get("nota") else ""
        lineas.append(f"🎮 <b>{html.escape(n['titulo'][:90])}</b>")
        lineas.append(f"💰 {euros(n['precio'])} en Wallapop · 📦 con envío")
        lineas.append(f"👤 Vendedor con {n['valoraciones']} valoraciones y {n['ventas']} ventas{nota}")
        lineas.append(f"👉 <a href=\"{html.escape(n['url'])}\">Ver el anuncio</a>")
        lineas.append("")
    lineas += ["🛡️ Paga siempre con el envío de Wallapop, nunca por fuera (Bizum, transferencia...).",
               "⚠️ Anuncio de un particular: Botín Gamer no intermedia ni se hace responsable de la compra.",
               f"📦 Stock nuevo y segunda mano: {config.DOMINIO}/stock-ps5/", "", "#segundamano #PS5"]
    return "\n".join(lineas)


def publicar_segunda_mano(nuevas: list[dict]) -> bool:
    """Sin foto: las del anuncio son del vendedor. Solo texto y el botón al anuncio."""
    chat = destino()
    if not chat or not config.TOKEN or not nuevas:
        print(f"[telegram] sin destino (MODO={config.MODO}); segunda mano sin publicar: {len(nuevas)}")
        return False
    botones = json.dumps({"inline_keyboard": [[{"text": "♻️ Ver en Wallapop", "url": nuevas[0]["url"]}],
                                              [{"text": "📦 Stock de PS5", "url": f"{config.DOMINIO}/stock-ps5/"}]]})
    r = requests.post(f"https://api.telegram.org/bot{config.TOKEN}/sendMessage",
                      data={"chat_id": chat, "parse_mode": "HTML", "text": texto_segunda_mano(nuevas),
                            "reply_markup": botones, "link_preview_options": '{"is_disabled": true}'}, timeout=30)
    if not r.ok:
        print(f"[telegram] error segunda mano {r.status_code}: {r.text[:200]}")
    return r.ok


def publicar_stock(avisos: list[dict], silencioso: bool = False) -> dict | None:
    """Devuelve el post enviado ({msg, foto, texto}) para poder marcarlo como agotado después."""
    chat = destino()
    if not chat or not config.TOKEN or not avisos:
        print(f"[telegram] sin destino (MODO={config.MODO}); stock sin publicar: {len(avisos)}")
        return None
    base = f"https://api.telegram.org/bot{config.TOKEN}"
    a = avisos[0]
    botones = json.dumps({"inline_keyboard": [
        [{"text": f"🛒 Comprar en {a['tienda']}", "url": a["url_afiliado"]}],
        [{"text": "🔔 Avísame por privado", "url": f"https://t.me/{BOT}?start=stock_canal"}]]})
    texto = texto_stock(avisos)
    comun = {"chat_id": chat, "parse_mode": "HTML", "reply_markup": botones,
             "disable_notification": "true" if silencioso else "false"}
    if len(texto) <= 1024:
        try:  # la misma tarjeta que los chollos, con «STOCK» en la cabecera
            png = tarjeta.generar({**a, "precio_ref": a.get("precio_antes") or a["precio"],
                                   "descuento": 0, "etiqueta": "STOCK", "minimo_historico": False})
            r = requests.post(f"{base}/sendPhoto", data={**comun, "caption": texto},
                              files={"photo": ("stock.png", png, "image/png")}, timeout=60)
            if r.ok:
                return {"msg": r.json()["result"]["message_id"], "foto": True, "texto": texto}
            print(f"[telegram] tarjeta de stock rechazada ({r.status_code}): {r.text[:150]}")
        except Exception as e:
            print(f"[telegram] no pude generar la tarjeta de stock: {type(e).__name__}: {e}")
    r = requests.post(f"{base}/sendMessage", data={**comun, "text": texto,
                                                   "link_preview_options": '{"is_disabled": true}'}, timeout=30)
    if not r.ok:
        print(f"[telegram] error stock {r.status_code}: {r.text[:200]}")
        return None
    return {"msg": r.json()["result"]["message_id"], "foto": False, "texto": texto}


def marcar_agotado(post: dict, minutos: int) -> bool:
    """Edita un aviso de stock ya publicado: «AGOTADO» arriba y fuera el botón de comprar
    (la tienda redirige la ficha agotada a otra consola más cara: el enlace ya no sirve)."""
    chat = destino()
    if not chat or not config.TOKEN:
        return False
    dura = f"menos de {minutos} min" if minutos < 90 else f"unas {round(minutos / 60)} h"
    cab = f"❌ <b>AGOTADO</b> · duró {dura}. Te avisamos de la próxima: t.me/{BOT}?start=stock_canal\n\n"
    texto = cab + post["texto"].replace("🚨 ", "", 1)
    limite = 1024 if post.get("foto") else 4096
    if len(texto) > limite:
        texto = cab.rstrip()
    botones = json.dumps({"inline_keyboard": [[{"text": "🔔 Avísame la próxima vez", "url": f"https://t.me/{BOT}?start=stock_canal"}]]})
    base = f"https://api.telegram.org/bot{config.TOKEN}"
    datos = {"chat_id": chat, "message_id": post["msg"], "parse_mode": "HTML", "reply_markup": botones}
    if post.get("foto"):
        r = requests.post(f"{base}/editMessageCaption", data={**datos, "caption": texto}, timeout=30)
    else:
        r = requests.post(f"{base}/editMessageText", data={**datos, "text": texto,
                          "link_preview_options": '{"is_disabled": true}'}, timeout=30)
    if not r.ok:
        print(f"[telegram] no pude marcar agotado el {post['msg']}: {r.status_code} {r.text[:150]}")
    return r.ok
