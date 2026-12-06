"""PS5 de segunda mano en Wallapop a buen precio, de vendedores de fiar.

Cada pasada busca las PS5 recién subidas (API pública de búsqueda de Wallapop, la misma que
usa el bot de alertas) y se queda con las que cumplen todo esto:
- es la consola (no un mando, un juego, una caja vacía o una avería), del modelo Slim Digital,
  Slim con lector o Pro;
- cuesta como mucho el «buen precio» de cada modelo: hasta un 10 % por encima del precio
  oficial de Sony (con la PS5 agotada en tiendas, al público le interesa aunque no sea precio
  de reventa);
- admite envío (así vale para cualquiera en España) y no está reservada;
- el vendedor tiene al menos VALORACIONES_MIN valoraciones, más de 30 días de cuenta y
  ninguna señal de estafa.

En la web y el canal no salen ni el nombre del vendedor ni sus fotos: título, precio,
valoraciones del vendedor y enlace al anuncio.
"""
import json
import re
import statistics
import time
import unicodedata
import urllib.parse

import requests

from motor.fuentes.stock_web import DIGITAL, LECTOR, PRO, PVP

API = "https://api.wallapop.com/api/v3"
CABECERAS = {"X-DeviceOS": "0", "Accept": "application/json", "User-Agent": "Mozilla/5.0"}
LAT, LON = 40.4168, -3.7038   # Wallapop exige coordenadas; solo entran anuncios con envío
CONSOLAS = 10088              # categoría «Consolas» de Wallapop
VALORACIONES_MIN = 5

# buen precio para el público (no para revender): hasta el oficial + 10 % (decisión del usuario, 5-dic-2026).
# El de reventa de la hoja de vigilancia era 547 / 566 / 900 €.
MARGEN_SOBRE_PVP = 1.10
BUEN_PRECIO = {m: round(PVP[m] * MARGEN_SOBRE_PVP, 2) for m in (DIGITAL, LECTOR, PRO)}
MINIMO = 250                  # por debajo, casi siempre es estafa, avería o solo una pieza

DESCARTE = re.compile(
    r" (replica|no funciona|no enciende|averia|averiad[ao]|para piezas|reparar|busco|compro|"
    r"solo caja|caja vacia|sin consola|solo mando|solo el mando|alquil|bloquead[ao]|baneada|defectuos[ao]|"
    r"no lee|no carga|se apaga|se cuelga|tal cual|sin probar|reservad[ao]|portal|psvr|"
    r"lector suelto|solo lector|solo la caja) ")
NO_EMPIEZA = re.compile(r" (mando|mandos|juego|juegos|caja|funda|cable|cargador|soporte|lector|unidad|disco|pack de juegos) ")


def nn(s: str) -> str:
    s = unicodedata.normalize("NFKD", (s or "").lower())
    s = "".join(c for c in s if not unicodedata.combining(c))
    return " " + " ".join(re.sub(r"[^a-z0-9]+", " ", s).split()) + " "


def _get(url: str):
    try:
        r = requests.get(url, headers=CABECERAS, timeout=20)
        return r.json() if r.ok else None
    except (requests.RequestException, ValueError):
        return None


# la PS5 tiene que ser de lo que va el anuncio: nombrada al principio del título («Vendo mi PS5…», «Sony PlayStation 5…»)
# y no «para PS5» o «cambio por PS5» (VR2, juegos, mini PC, coches RC… se colaban en la web)
PS5 = re.compile(r" (ps5|playstation 5|playstation5|play 5|play station 5) ")
ANTES_NO = {"para", "por", "compatible", "de", "juego", "juegos", "mando", "mandos", "funda", "soporte"}
NO_CONSOLA = re.compile(r" (vr|vr2|vr 2|psvr|psvr2|cambio|accesorio|collector|collectors|mini pc|pc) ")


def es_consola(t: str) -> bool:
    m = PS5.search(t)
    if not m or NO_CONSOLA.search(t):
        return False
    antes = t[:m.start()].split()
    return len(antes) <= 3 and not (antes and antes[-1] in ANTES_NO)


def modelo(titulo: str) -> str | None:
    t = nn(titulo)
    if not es_consola(t):
        return None
    if " pro " in t:
        return PRO
    # sin «digital» en el título, es la de lector (la original de 2020 o la Slim: misma consola por dentro)
    return DIGITAL if re.search(r" (digital|digita|dig) ", t) else LECTOR


def _vendedor(uid: str, cache: dict) -> dict | None:
    if uid in cache:
        return cache[uid]
    u = _get(f"{API}/users/{uid}")
    st = _get(f"{API}/users/{uid}/stats") or {}
    cnt = {c.get("type"): c.get("value") for c in st.get("counters", [])}
    reg = (u or {}).get("register_date")
    v = None if u is None else {
        "dias": int((time.time() * 1000 - reg) / 86400000) if reg else 0,
        "valoraciones": cnt.get("reviews") or 0, "ventas": cnt.get("sells") or 0,
        "denuncias": cnt.get("reports_received") or 0,
        "nota": round((u.get("scoring_stars") or 0) / 20, 1) if u.get("scoring_stars") else None}
    cache[uid] = v
    return v


def de_fiar(v: dict | None) -> bool:
    return bool(v) and v["valoraciones"] >= VALORACIONES_MIN and v["dias"] >= 30 \
        and v["denuncias"] <= max(5, v["valoraciones"] / 2) and (v["nota"] is None or v["nota"] >= 4)
    # «reports_received» sube también en vendedores serios con cientos de ventas: solo pesa si es
    # mucho para las valoraciones que tienen


def sigue_disponible(a: dict) -> bool | None:
    """¿El anuncio sigue a la venta, sin reservar y a buen precio? None si Wallapop no responde."""
    try:
        r = requests.get(f"{API}/items/{a['id']}", headers=CABECERAS, timeout=20)
    except requests.RequestException:
        return None
    if r.status_code in (404, 410):
        return False  # vendido o borrado
    if not r.ok:
        return None
    try:
        it = r.json()
    except ValueError:
        return None
    precio = _precio(it)
    if not precio:
        return None  # formato desconocido: mejor no dar por retirado un anuncio que sigue ahí
    return not _reservado(it) and precio <= BUEN_PRECIO.get(a["modelo"], 0)


def _precio(it: dict) -> float:
    """Precio del anuncio: la búsqueda lo da en price.amount y la ficha en price.cash.amount (dic-2026)."""
    p = it.get("price") or {}
    if not isinstance(p, dict):
        return float(p or 0)
    return float(p.get("amount") or (p.get("cash") or {}).get("amount") or 0)


def _reservado(it: dict) -> bool:
    return bool((it.get("reserved") or {}).get("flag") or (it.get("flags") or {}).get("reserved"))


def buscar(cache_vendedores: dict | None = None) -> tuple[list[dict], dict]:
    """Las PS5 de segunda mano que merecen aviso ahora mismo (las más nuevas primero) y el
    precio mediano de lo que se anuncia de cada modelo (para la web)."""
    cache = {} if cache_vendedores is None else cache_vendedores
    q = {"keywords": "ps5", "latitude": LAT, "longitude": LON, "order_by": "newest", "category_ids": CONSOLAS,
         "min_sale_price": MINIMO, "max_sale_price": 1300, "source": "search_box"}
    d = _get(f"{API}/search?" + urllib.parse.urlencode(q))
    items = []
    for _ in range(3):  # 3 páginas = unas 120 PS5 recién subidas
        if not d:
            break
        items += (((d.get("data") or {}).get("section") or {}).get("payload") or {}).get("items") or []
        nxt = (d.get("meta") or {}).get("next_page")
        if not nxt:
            break
        time.sleep(0.5)
        d = _get(f"{API}/search?" + urllib.parse.urlencode({"next_page": nxt}))
    if not items:
        print("[wallapop] la búsqueda no ha devuelto nada")
        return [], {}

    buenas, precios = [], {}
    for it in items:
        m = modelo(it.get("title", ""))
        precio = _precio(it)
        t, td = nn(it.get("title")), nn(f"{it.get('title')} {it.get('description') or ''}")
        if not m or NO_EMPIEZA.match(t) or DESCARTE.search(td):
            continue
        precios.setdefault(m, []).append(precio)
        if (precio > BUEN_PRECIO[m] or _reservado(it)
                or not (it.get("shipping") or {}).get("user_allows_shipping")):
            continue
        v = _vendedor(it.get("user_id", ""), cache)
        if not de_fiar(v):
            continue
        buenas.append({"tienda": "Wallapop", "modelo": m, "id": it["id"], "titulo": it["title"].strip(),
                       "precio": float(precio), "url": f"https://es.wallapop.com/item/{it.get('web_slug') or it['id']}",
                       "ciudad": ((it.get("location") or {}).get("city") or "").strip(),
                       "valoraciones": v["valoraciones"], "ventas": v["ventas"], "nota": v["nota"],
                       "subido": it.get("created_at"), "segunda_mano": True})
    mercado = {m: {"mediana": round(statistics.median(v)), "anuncios": len(v)} for m, v in precios.items() if len(v) >= 3}
    print(f"[wallapop] {len(items)} anuncios, {len(buenas)} a buen precio y de vendedor de fiar; mercado {mercado}")
    return buenas, mercado


if __name__ == "__main__":
    buenas, mercado = buscar()
    for b in buenas:
        print(json.dumps(b, ensure_ascii=False))
