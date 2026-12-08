"""Mensaje fijado del canal: explica las alertas y lleva un botón «Crear mi alerta» al bot.

Se lanza a mano (workflow «Mensaje fijado»): publica la foto con el texto y el botón en el canal y la fija
sin notificar. Los botones solo los puede poner un bot, por eso va por la API y no desde la app.
"""
import json
import sys

import requests

from motor import config

TEXTO = (
    "🔔 <b>¿Buscas una consola o un juego concreto?</b>\n\n"
    "Switch 2, PS5, Mario Kart, Zelda, un DualSense… Dile al bot qué quieres y te escribe por privado "
    "en cuanto aparezca un chollo que encaje, aunque no estés mirando el canal.\n\n"
    "1️⃣ Pulsa <b>Crear mi alerta</b>\n"
    "2️⃣ Escribe /alerta y lo que buscas. Por ejemplo:\n"
    "   <code>/alerta switch 2 mario</code>\n"
    "   <code>/alerta ps5 consola 450</code> (con precio máximo)\n"
    "3️⃣ Listo: te avisamos cuando baje.\n\n"
    "Gratis y sin spam: solo lo que tú pidas. 🏴‍☠️\n\n"
    "📢 <b>¿Solo te interesa una plataforma?</b> Tenemos canales por temas:\n"
    "🕹️ Retro: @BotinGamerRetro\n"
    "🔴 Switch y Switch 2: @BotinGamerSwitch\n"
    "🖥️ PC, periféricos y juegos digitales: @BotinGamerPC"
)
BOTON = {"inline_keyboard": [
    [{"text": "🔔 Crear mi alerta", "url": "https://t.me/BotinGamerBot?start=alertas"}],
    [{"text": "🕹️ Retro", "url": "https://t.me/BotinGamerRetro"},
     {"text": "🔴 Switch", "url": "https://t.me/BotinGamerSwitch"},
     {"text": "🖥️ PC", "url": "https://t.me/BotinGamerPC"}],
]}


def publicar() -> None:
    api = f"https://api.telegram.org/bot{config.TOKEN}"
    with open(config.RAIZ / "recursos" / "fijado-alertas.jpg", "rb") as f:
        r = requests.post(f"{api}/sendPhoto", data={
            "chat_id": config.CANAL, "caption": TEXTO, "parse_mode": "HTML",
            "reply_markup": json.dumps(BOTON)}, files={"photo": f}, timeout=60)
    r.raise_for_status()
    msg = r.json()["result"]["message_id"]
    p = requests.post(f"{api}/pinChatMessage", data={
        "chat_id": config.CANAL, "message_id": msg, "disable_notification": "true"}, timeout=30)
    print(f"[fijado] mensaje {msg} publicado; fijar: {p.status_code} {p.json().get('description', 'ok')}")


# segundo fijado: la lista de canales temáticos (como hace Chollo Consolas), 6-dic-2026
CANALES = (
    "📢 <b>NUESTROS CANALES</b>\n\n"
    "Aquí, en Botín Gamer, sale todo. Si solo te interesa una plataforma, tienes canales específicos:\n\n"
    "🔴 <b>Switch y Switch 2</b> → @BotinGamerSwitch\n"
    "🖥️ <b>PC</b>, periféricos y juegos digitales → @BotinGamerPC\n"
    "🕹️ <b>Retro</b>: Evercade, Anbernic, consolitas y clásicos → @BotinGamerRetro\n\n"
    "🔔 Alertas de stock de PS5 y de precio, por privado: @BotinGamerBot\n"
    "🌐 Stock de PS5 en directo: botingamer.es/stock-ps5"
)
BOTONES_CANALES = {"inline_keyboard": [
    [{"text": "🔴 Switch", "url": "https://t.me/BotinGamerSwitch"},
     {"text": "🖥️ PC", "url": "https://t.me/BotinGamerPC"},
     {"text": "🕹️ Retro", "url": "https://t.me/BotinGamerRetro"}],
    [{"text": "🔔 Mis alertas", "url": "https://t.me/BotinGamerBot?start=alertas"}],
]}


def canales() -> None:
    api = f"https://api.telegram.org/bot{config.TOKEN}"
    r = requests.post(f"{api}/sendMessage", data={
        "chat_id": config.CANAL, "text": CANALES, "parse_mode": "HTML", "disable_web_page_preview": "true",
        "disable_notification": "true", "reply_markup": json.dumps(BOTONES_CANALES)}, timeout=30)
    r.raise_for_status()
    msg = r.json()["result"]["message_id"]
    p = requests.post(f"{api}/pinChatMessage", data={
        "chat_id": config.CANAL, "message_id": msg, "disable_notification": "true"}, timeout=30)
    print(f"[fijado] canales: mensaje {msg}; fijar: {p.status_code} {p.json().get('description', 'ok')}")


# post de reservas (vídeo «lo que sale este mes» + enlaces de afiliado de Xtralife), sin fijar. 6-dic-2026.
# Precios y fechas vistos en xtralife.com el 6-dic-2026.
_TD = "https://clk.tradedoubler.com/click?p=360200&a=3510234&url="
RESERVAS = (
    "🗓️ <b>LO QUE SALE ESTAS SEMANAS</b> #publi\n\n"
    "⚔️ <b>Attack on Titan 3</b> · 10 dic · PS5 y Switch 2\n"
    "💰 Reserva en Xtralife: <b>69,95 €</b> (señal desde 2 €)\n\n"
    "🛸 <b>Metroid Ravenous</b> · 28 ene · Switch 2\n"
    "💰 Reserva en Xtralife: <b>67,95 €</b> (señal de 2 €)\n\n"
    "También salen El Profesor Layton y el Nuevo Mundo a Vapor (9 dic) y Riders Republic en Switch 2 (9 dic).\n\n"
    "<i>Precios vistos el 6/12 en Xtralife; pueden cambiar.</i>"
)
BOTONES_RESERVAS = {"inline_keyboard": [
    [{"text": "⚔️ Attack on Titan 3 · PS5", "url": _TD + "https%3A%2F%2Fwww.xtralife.com%2Fproducto%2Fattack-on-titan-3-ps5-edicion-estandar%2F112663"},
     {"text": "⚔️ AoT 3 · Switch 2", "url": _TD + "https%3A%2F%2Fwww.xtralife.com%2Fproducto%2Fattack-on-titan-3-switch-2-edicion-estandar%2F112672"}],
    [{"text": "🛸 Reservar Metroid Ravenous", "url": _TD + "https%3A%2F%2Fwww.xtralife.com%2Fproducto%2Fmetroid-ravenous-switch-2-nintendo-switch-2-edition%2F113201"}],
]}


def reservas() -> None:
    api = f"https://api.telegram.org/bot{config.TOKEN}"
    with open(config.RAIZ / "recursos" / "reservas-dic.mp4", "rb") as f:
        r = requests.post(f"{api}/sendVideo", data={
            "chat_id": config.CANAL, "caption": RESERVAS, "parse_mode": "HTML", "supports_streaming": "true",
            "width": 1080, "height": 1920, "reply_markup": json.dumps(BOTONES_RESERVAS)}, files={"video": f}, timeout=120)
    print(f"[fijado] reservas: {r.status_code} {r.json().get('description', 'ok')}")
    r.raise_for_status()


def cambiar_imagen() -> None:
    """Sustituye la foto del fijado más reciente (el de las alertas) sin publicar otro mensaje."""
    api = f"https://api.telegram.org/bot{config.TOKEN}"
    fijado = requests.get(f"{api}/getChat", params={"chat_id": config.CANAL}, timeout=30).json()["result"].get("pinned_message")
    if not fijado or "Crear mi alerta" not in json.dumps(fijado.get("reply_markup", {}), ensure_ascii=False):
        sys.exit("[fijado] el último mensaje fijado no es el de las alertas; no toco nada")
    media = {"type": "photo", "media": "attach://foto", "caption": TEXTO, "parse_mode": "HTML"}
    with open(config.RAIZ / "recursos" / "fijado-alertas.jpg", "rb") as f:
        r = requests.post(f"{api}/editMessageMedia", data={
            "chat_id": config.CANAL, "message_id": fijado["message_id"], "media": json.dumps(media),
            "reply_markup": json.dumps(BOTON)}, files={"foto": f}, timeout=60)
    print(f"[fijado] imagen del mensaje {fijado['message_id']}: {r.status_code} {r.json().get('description', 'ok')}")
    r.raise_for_status()


# tercer fijado: aviso de stock de PS5 (campaña de stock, 8-dic-2026). Se fija el último, así sale arriba.
STOCK = (
    "🚨 <b>STOCK DE PS5: ACTIVA LAS NOTIFICACIONES</b>\n\n"
    "Cuando la PS5 vuelve a una tienda a precio normal suele agotarse en minutos. "
    "Vigilamos MediaMarkt, Xtralife, GAME, PS Direct y más cada pocos minutos, de día y de noche.\n\n"
    "1️⃣ Pulsa <b>Avisarme por privado</b>: el bot te escribe en cuanto vuelva.\n"
    "2️⃣ Y activa las notificaciones de este canal (🔔 arriba, en el nombre del canal).\n\n"
    "🌐 Stock en directo y cuánto ha durado cada reposición: botingamer.es/stock-ps5"
)
BOTONES_STOCK = {"inline_keyboard": [
    [{"text": "🔔 Avisarme por privado", "url": "https://t.me/BotinGamerBot?start=stock_fijado"}],
    [{"text": "📦 Ver el stock ahora", "url": "https://botingamer.es/stock-ps5/?utm_source=telegram&utm_medium=fijado"}],
]}


def stock() -> None:
    api = f"https://api.telegram.org/bot{config.TOKEN}"
    r = requests.post(f"{api}/sendMessage", data={
        "chat_id": config.CANAL, "text": STOCK, "parse_mode": "HTML", "disable_web_page_preview": "true",
        "disable_notification": "true", "reply_markup": json.dumps(BOTONES_STOCK)}, timeout=30)
    r.raise_for_status()
    msg = r.json()["result"]["message_id"]
    p = requests.post(f"{api}/pinChatMessage", data={
        "chat_id": config.CANAL, "message_id": msg, "disable_notification": "true"}, timeout=30)
    print(f"[fijado] stock: mensaje {msg}; fijar: {p.status_code} {p.json().get('description', 'ok')}")


if __name__ == "__main__":
    if "--cambiar-imagen" in sys.argv:
        cambiar_imagen()
    elif "--canales" in sys.argv:
        canales()
    elif "--reservas" in sys.argv:
        reservas()
    elif "--stock" in sys.argv:
        stock()
    else:
        publicar()
