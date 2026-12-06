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


if __name__ == "__main__":
    cambiar_imagen() if "--cambiar-imagen" in sys.argv else publicar()
