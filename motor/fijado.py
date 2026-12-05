"""Mensaje fijado del canal: explica las alertas y lleva un botón «Crear mi alerta» al bot.

Se lanza a mano (workflow «Mensaje fijado»): publica la foto con el texto y el botón en el canal y la fija
sin notificar. Los botones solo los puede poner un bot, por eso va por la API y no desde la app.
"""
import json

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
    "Gratis y sin spam: solo lo que tú pidas. 🏴‍☠️"
)
BOTON = {"inline_keyboard": [[{"text": "🔔 Crear mi alerta", "url": "https://t.me/BotinGamerBot?start=alertas"}]]}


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


if __name__ == "__main__":
    publicar()
