"""Registro diario de crecimiento: seguidores en cada red y visitas reales a la web.

Lo lanza el workflow «Métricas» una vez al día y añade una fila a datos/metricas.csv.
Lo que no se puede leer ese día queda vacío (no se inventa). Instagram y Facebook no
se leen solos: Meta exige una clave de su API; se apuntan a mano si hace falta.

Web: visitas de la analítica sin cookies de Cloudflare (Web Analytics), sin bots, del día
anterior completo. Solo si existe el secreto CLOUDFLARE_API_TOKEN (permiso «Account
Analytics: Read»); sin él la columna queda vacía.
"""
import csv
import datetime as dt
import os
import re

import requests

from motor import config

CSV = config.DATOS / "metricas.csv"
CAMPOS = ["fecha", "telegram", "telegram_retro", "tiktok", "youtube",
          "web_visitas", "web_visitas_es", "web_paginas"]
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                    "(KHTML, like Gecko) Chrome/140.0 Safari/537.36", "Accept-Language": "es-ES,es"}
CF_CUENTA = "9a44ec76b2cd6498ccc8032489541bc0"
CF_HOST = "botingamer.es"


def telegram(canal: str):
    if config.TOKEN:
        try:
            r = requests.get(f"https://api.telegram.org/bot{config.TOKEN}/getChatMemberCount",
                             params={"chat_id": canal}, timeout=20).json()
            if r.get("ok"):
                return r["result"]
        except requests.RequestException:
            pass
    try:  # sin token o si el bot no está en el canal: la ficha pública
        h = requests.get(f"https://t.me/{canal.lstrip('@')}", headers=UA, timeout=20).text
        m = re.search(r'tgme_page_extra">([\d\s ]+) (?:subscribers|suscriptores)', h)
        return int(re.sub(r"\D", "", m.group(1))) if m else None
    except requests.RequestException:
        return None


def tiktok():
    try:
        h = requests.get("https://www.tiktok.com/@botingamer.es", headers=UA, timeout=20).text
        m = re.search(r'"followerCount":(\d+)', h)
        return int(m.group(1)) if m else None
    except requests.RequestException:
        return None


def youtube():
    try:
        h = requests.get("https://www.youtube.com/channel/UCz1lVz67t2X3bef5luyKoxA/about",
                         headers=UA, timeout=20).text
        m = re.search(r'"subscriberCountText":"([\d.,]+)\s*(mil)?', h) or \
            re.search(r'([\d.,]+)\s*(mil)?\s*suscriptor', h)
        if not m:
            return None
        n = float(m.group(1).replace(".", "").replace(",", "."))
        return int(n * 1000) if m.group(2) else int(n)
    except requests.RequestException:
        return None


def web(dia: dt.date):
    """(visitas, visitas desde España, páginas vistas) del día, sin bots. None si no hay token."""
    token = os.environ.get("CLOUDFLARE_API_TOKEN", "")
    if not token:
        return None, None, None
    desde, hasta = f"{dia}T00:00:00Z", f"{dia + dt.timedelta(days=1)}T00:00:00Z"
    q = """query($c:String!,$f:AccountRumPageloadEventsAdaptiveGroupsFilter_InputObject!){
      viewer{accounts(filter:{accountTag:$c}){
        total:rumPageloadEventsAdaptiveGroups(limit:1,filter:$f){count sum{visits}}
        paises:rumPageloadEventsAdaptiveGroups(limit:50,filter:$f){sum{visits} dimensions{countryName}}}}}"""
    f = {"datetime_geq": desde, "datetime_lt": hasta, "requestHost": CF_HOST, "bot": 0}
    try:
        r = requests.post("https://api.cloudflare.com/client/v4/graphql", timeout=30,
                          headers={"Authorization": f"Bearer {token}"},
                          json={"query": q, "variables": {"c": CF_CUENTA, "f": f}}).json()
        cuenta = r["data"]["viewer"]["accounts"][0]
        tot = cuenta["total"][0] if cuenta["total"] else {"count": 0, "sum": {"visits": 0}}
        es = sum(p["sum"]["visits"] for p in cuenta["paises"] if p["dimensions"]["countryName"] == "ES")
        return tot["sum"]["visits"], es, tot["count"]
    except (requests.RequestException, KeyError, IndexError, TypeError) as e:
        print(f"[metricas] Cloudflare: {e} {str(r)[:300] if 'r' in locals() else ''}")
        return None, None, None


def registrar() -> None:
    hoy = dt.datetime.now(dt.timezone.utc).date()
    visitas, visitas_es, paginas = web(hoy - dt.timedelta(days=1))
    fila = {"fecha": hoy.isoformat(), "telegram": telegram(config.CANAL),
            "telegram_retro": telegram("@BotinGamerRetro"), "tiktok": tiktok(), "youtube": youtube(),
            "web_visitas": visitas, "web_visitas_es": visitas_es, "web_paginas": paginas}
    filas = []
    if CSV.exists():
        with open(CSV, encoding="utf-8", newline="") as f:
            filas = [x for x in csv.DictReader(f) if x["fecha"] != fila["fecha"]]
    filas.append({k: ("" if v is None else v) for k, v in fila.items()})
    with open(CSV, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=CAMPOS)
        w.writeheader()
        w.writerows(filas)
    print("[metricas]", fila)


if __name__ == "__main__":
    registrar()
