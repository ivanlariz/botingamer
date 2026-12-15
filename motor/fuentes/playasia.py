"""Novedades de Switch en Play-Asia (15-dic-2026).

Play-Asia paga afiliación (id de Retro del Norte) aunque no haya rebaja, así que no busca chollos:
cada día elige hasta NOVEDADES_DIA reservas nuevas de Switch (ediciones de importación, limitadas…)
y las deja en datos/propuestos.json. De ahí salen como los /playasia del bot: tarjeta en el canal y
3 días en la web (manuales._propuestos), con su cabecera de «novedad» (telegram.texto_post).

La lista sale de la misma llamada que usa su web (ajax/product_filter, categoría «Game Pre-orders»
de Switch). Va por el proxy residencial español si lo hay: desde GitHub (EE. UU.) Play-Asia daría
los precios en dólares y sin IVA.
"""
import html
import json
import re
from datetime import datetime, timedelta, timezone

from motor import config, detector
from motor.fuentes import stock_web

CATEGORIA = 3441   # Nintendo Switch › Game Pre-orders
REFERER = "https://www.play-asia.com/en/games/nintendo_switch/game_pre-orders/14/712nl"
AFILIADO = "6971125"
NOVEDADES_DIA = 2
HORAS = (10, 17)   # hora UTC a la que sale cada una (11:00 y 18:00 en Madrid)
VISTAS = config.DATOS / "playasia.json"   # pid -> día en que se propuso
PRECIO_MAX = 90    # las ediciones de coleccionista de 150 € no son para el canal


def _sesion():
    from curl_cffi import requests
    s = requests.Session(impersonate="chrome")
    if stock_web.PROXY:
        s.proxies = {"http": stock_web.PROXY, "https": stock_web.PROXY}
    return s


def leer() -> list[dict]:
    """Reservas de Switch de la primera página de Play-Asia: [{pid, titulo, precio, url, imagen}]."""
    s = _sesion()
    s.get(REFERER, timeout=30)
    cuerpo = (f"s=2&pf_s_q=&nsfw=0&pf_s_v=&pf_s_cat=0&pf_s_as=%22%22&hide_digital=1"
              f"&category={CATEGORIA}&ppage=36&start=0")
    r = s.post("https://www.play-asia.com/en/ajax/product_filter", data=cuerpo, timeout=30, headers={
        "X-Requested-With": "XMLHttpRequest", "Referer": REFERER,
        "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8"})
    h = json.loads(r.text).get("html", "")
    salida = []
    for bloque in h.split('class="pa-modern-product-item')[1:]:
        enlace = re.search(r'<h3 class="pa-modern-product-title"><a href="([^"]+/13/[0-9a-z]+)">(.*?)</a>', bloque, re.S)
        precio = re.search(r'<span>([^<]*)</span><span class="price_val">([\d.,]+)</span>', bloque)
        pid = re.search(r'data-pid="(\d+)"', bloque)
        foto = re.search(r'<img src="(//s\.pacn\.ws/1/p/[^"?]+)', bloque)
        if not (enlace and precio and pid):
            continue
        if "8364" not in precio.group(1) and "€" not in precio.group(1):
            print(f"[playasia] precio no está en euros ({html.unescape(precio.group(1))}): no se usa")
            return []
        titulo = re.sub(r"<span[^>]*>.*?</span>|<[^>]+>", " ", enlace.group(2), flags=re.S)
        titulo = re.sub(r"\((?:Cover|Multi)[^)]*\)", " ", html.unescape(titulo))
        titulo = re.sub(r"\s+", " ", titulo).strip()
        salida.append({
            "pid": pid.group(1), "titulo": titulo, "precio": float(precio.group(2).replace(",", "")),
            "url": f"https://www.play-asia.com{enlace.group(1)}?affiliate_id={AFILIADO}",
            "imagen": "https:" + foto.group(1) + "?width=600" if foto else "",
        })
    return salida


def planificar() -> int:
    """Deja en propuestos.json las novedades de hoy (hasta NOVEDADES_DIA). Devuelve cuántas añadió."""
    ahora = datetime.now(timezone.utc)
    hoy = ahora.date().isoformat()
    vistas = detector.cargar(VISTAS, {})
    hechas = sum(1 for d in vistas.values() if d == hoy)  # las «-fecha» son repetidas, no cuentan
    if hechas >= NOVEDADES_DIA or ahora.hour >= 21:
        return 0
    try:
        lista = leer()
    except Exception as e:
        print(f"[playasia] no se pudo leer: {type(e).__name__}: {e}")
        return 0
    def base(t):  # «Juego [Limited Edition]» y «Juego» son el mismo juego
        return re.sub(r"\[[^\]]*\]|[^a-z0-9]", "", t.lower())
    ya = {base(a["titulo"].split(" · ")[0]) for a in detector.cargar(config.DATOS / "propuestos.json", [])
          if a.get("tienda") == "Play-Asia"}
    nuevas = []
    for j in lista:
        if j["pid"] in vistas or j["precio"] > PRECIO_MAX or base(j["titulo"]) in ya:
            vistas.setdefault(j["pid"], "-" + hoy) if base(j["titulo"]) in ya else None
            continue
        ya.add(base(j["titulo"]))
        nuevas.append(j)
    if not nuevas:
        print(f"[playasia] {len(lista)} reservas leídas, ninguna nueva")
        return 0
    propuestos = detector.cargar(config.DATOS / "propuestos.json", [])
    n = 0
    for j in nuevas[: NOVEDADES_DIA - hechas]:
        hora = HORAS[min(hechas + n, len(HORAS) - 1)]
        salir = max(ahora + timedelta(hours=3 * n), ahora.replace(hour=hora, minute=0, second=0, microsecond=0))
        propuestos.append({
            "tienda": "Play-Asia", "id": j["pid"], "titulo": j["titulo"] if "switch" in j["titulo"].lower() else f"{j['titulo']} · Nintendo Switch",
            "precio": j["precio"], "url": j["url"], "imagen": j["imagen"],
            "salir": salir.isoformat(), "novedad": True,
        })
        vistas[j["pid"]] = hoy
        n += 1
        print(f"[playasia] novedad para las {salir:%H:%M} UTC: {j['titulo']} ({j['precio']} €)")
    # las que ya no están en la lista se olvidan a los 60 días
    limite = (ahora - timedelta(days=60)).date().isoformat()
    vistas = {k: v for k, v in vistas.items() if v.lstrip("-") >= limite}
    detector.guardar(VISTAS, vistas)
    detector.guardar(config.DATOS / "propuestos.json", propuestos)
    return n
