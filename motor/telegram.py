"""Publica chollos en el canal de Telegram con el bot @BotinGamerBot."""
import html

import requests

from motor import config


def destino() -> str | None:
    if config.MODO == "produccion":
        return config.CANAL
    if config.MODO == "pruebas":
        return config.CANAL_PRUEBAS or None
    return None


def euros(valor: float) -> str:
    return f"{valor:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".") + "€"


def texto_post(c: dict) -> str:
    t = html.escape(c["titulo"])
    lineas = [f"✅ <b>{t}</b> #Publicidad", ""]
    lineas.append(f"🟢 AHORA: <b>{euros(c['precio'])}</b> (-{c['descuento']}%)")
    if c.get("tienda_ref"):
        lineas.append(f"🆚 En {html.escape(c['tienda_ref'])}: {euros(c['precio_ref'])}")
    else:
        lineas.append(f"❌ ANTES: {euros(c['precio_ref'])}")
    if c.get("minimo_historico"):
        lineas.append("📉 Mínimo histórico")
    lineas.append(f"🏬 {html.escape(c['tienda'])}")
    lineas.append("")
    lineas.append(f"🔗 {config.DOMINIO}/c/{c['slug']}/")
    return "\n".join(lineas)


def publicar(c: dict) -> bool:
    chat = destino()
    if not chat or not config.TOKEN:
        print(f"[telegram] sin destino (MODO={config.MODO}); no se publica: {c['titulo']}")
        return False
    base = f"https://api.telegram.org/bot{config.TOKEN}"
    texto = texto_post(c)
    if c.get("imagen") and len(texto) <= 1024:
        r = requests.post(f"{base}/sendPhoto", data={
            "chat_id": chat, "photo": c["imagen"], "caption": texto, "parse_mode": "HTML"}, timeout=30)
        if r.ok:
            return True
        print(f"[telegram] sendPhoto falló ({r.status_code}), pruebo solo texto")
    r = requests.post(f"{base}/sendMessage", data={
        "chat_id": chat, "text": texto, "parse_mode": "HTML",
        "link_preview_options": '{"is_disabled": false}'}, timeout=30)
    if not r.ok:
        print(f"[telegram] error {r.status_code}: {r.text[:200]}")
    return r.ok
