"""Juegos gratis para quedártelos: Epic Games Store (los de esta semana y los de la siguiente)
y los regalos de Steam, GOG, Prime Gaming, Ubisoft… que recopila GamerPower (API pública).

Se guarda en datos/gratis.json y solo se vuelve a pedir cada RELEER_HORAS; si una fuente
falla se sigue usando lo último que trajo.
"""
import re
from datetime import datetime, timedelta, timezone

import requests

from motor import config
from motor.detector import cargar, guardar

CACHE = config.DATOS / "gratis.json"
RELEER_HORAS = 3
EPIC = "https://store-site-backend-static.ak.epicgames.com/freeGamesPromotions?locale=es-ES&country=ES&allowCountries=ES"
GAMERPOWER = "https://www.gamerpower.com/api/giveaways?type=game"
CABECERAS = {"User-Agent": "Mozilla/5.0 (compatible; BotinGamerBot/1.0; +https://botingamer.es)"}

# tiendas de GamerPower que nos interesan (las de itch.io o IndieGala sueltas son demasiado pequeñas)
TIENDAS_GP = [("Steam", "Steam"), ("GOG", "GOG"), ("Prime Gaming", "Prime Gaming"), ("Amazon", "Prime Gaming"),
              ("Ubisoft", "Ubisoft Connect"), ("EA", "EA App"), ("Battle.net", "Battle.net"),
              ("PlayStation", "PlayStation"), ("Xbox", "Xbox"), ("Nintendo", "Nintendo eShop")]


def ahora() -> datetime:
    return datetime.now(timezone.utc)


def _img_epic(e: dict) -> str:
    imgs = {k["type"]: k["url"] for k in e.get("keyImages") or [] if k.get("url", "").startswith("http")}
    for t in ("OfferImageWide", "DieselStoreFrontWide", "Thumbnail", "OfferImageTall"):
        if t in imgs:
            return imgs[t] + "?w=640&h=360&resize=1"
    return ""


def _slug_epic(e: dict) -> str:
    for m in (e.get("catalogNs") or {}).get("mappings") or []:
        if m.get("pageSlug"):
            return m["pageSlug"]
    for m in e.get("offerMappings") or []:
        if m.get("pageSlug"):
            return m["pageSlug"]
    s = e.get("productSlug") or ""
    return s.split("/")[0] if s and s != "[]" else ""


def leer_epic() -> list[dict]:
    datos = requests.get(EPIC, headers=CABECERAS, timeout=20).json()
    juegos = []
    for e in datos["data"]["Catalog"]["searchStore"]["elements"]:
        promos = e.get("promotions") or {}
        precio = (e.get("price") or {}).get("totalPrice") or {}
        for estado, bloque in (("ahora", promos.get("promotionalOffers")), ("pronto", promos.get("upcomingPromotionalOffers"))):
            for grupo in bloque or []:
                for o in grupo.get("promotionalOffers") or []:
                    gratis = (o.get("discountSetting") or {}).get("discountPercentage") == 0
                    if not gratis or (estado == "ahora" and precio.get("discountPrice") != 0):
                        continue
                    slug = _slug_epic(e)
                    misterio = "mystery" in e["title"].lower()
                    juegos.append({
                        "id": f"epic-{e['id']}",
                        "titulo": "Juego misterioso de Epic" if misterio else e["title"],
                        "tienda": "Epic Games Store", "plataforma": "PC",
                        "imagen": _img_epic(e),
                        "url": f"https://store.epicgames.com/es-ES/p/{slug}" if slug else "https://store.epicgames.com/es-ES/free-games",
                        "valor": round(precio.get("originalPrice", 0) / 100, 2) or None,
                        "desde": o.get("startDate"), "hasta": o.get("endDate"), "estado": estado,
                        "desc": "",
                    })
    return juegos


def _limpia_titulo(t: str) -> str:
    t = re.sub(r"\s*\((Steam|GOG|Epic Games|IndieGala|Prime Gaming|Ubisoft|Itch\.io)[^)]*\)", "", t, flags=re.I)
    return re.sub(r"(?:\s*\b(?:Giveaway|Free|Key)\b)+\s*$", "", t, flags=re.I).strip()


def leer_gamerpower() -> list[dict]:
    juegos = []
    for g in requests.get(GAMERPOWER, headers=CABECERAS, timeout=20).json():
        plats = g.get("platforms") or ""
        if "Epic" in plats or g.get("status") != "Active":
            continue  # los de Epic ya vienen de su propia API, en castellano
        tienda = next((n for k, n in TIENDAS_GP if k in plats), None)
        if not tienda:
            continue
        valor = re.sub(r"[^\d.]", "", g.get("worth") or "")
        hasta = g.get("end_date") or ""
        juegos.append({
            "id": f"gp-{g['id']}", "titulo": _limpia_titulo(g["title"]), "tienda": tienda,
            "plataforma": "PC" if "PC" in plats else plats.split(",")[0].strip(),
            "imagen": g.get("image") or g.get("thumbnail") or "",
            "url": g.get("open_giveaway_url") or g.get("gamerpower_url"),
            "valor": float(valor) if valor else None,
            "desde": (g.get("published_date") or "").replace(" ", "T") + "Z" if g.get("published_date") else None,
            "hasta": hasta.replace(" ", "T") + "Z" if hasta and hasta != "N/A" else None,
            "estado": "ahora", "desc": "",
        })
    return juegos


def actuales() -> list[dict]:
    """Juegos gratis vigentes y próximos, de la caché si es reciente."""
    cache = cargar(CACHE, {})
    leido = cache.get("leido")
    if not leido or ahora() - datetime.fromisoformat(leido) > timedelta(hours=RELEER_HORAS):
        for nombre, lector in (("epic", leer_epic), ("gamerpower", leer_gamerpower)):
            try:
                cache[nombre] = lector()
            except Exception as e:  # una fuente caída: seguimos con lo último que trajo
                print(f"[gratis] {nombre} falló: {type(e).__name__}")
        cache["leido"] = ahora().isoformat()
        guardar(CACHE, cache)
    juegos = cache.get("epic", []) + cache.get("gamerpower", [])
    vivos = []
    for j in juegos:
        if j.get("hasta") and datetime.fromisoformat(j["hasta"].replace("Z", "+00:00")) < ahora():
            continue
        if j["estado"] == "pronto" and j.get("desde") and datetime.fromisoformat(j["desde"].replace("Z", "+00:00")) <= ahora():
            j = {**j, "estado": "ahora"}
        vivos.append(j)
    # primero los de ahora que acaban antes; luego los próximos
    return sorted(vivos, key=lambda j: (j["estado"] != "ahora", j["tienda"] != "Epic Games Store", j.get("hasta") or "9999"))
