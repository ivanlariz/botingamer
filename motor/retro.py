"""Vigilante retro para @BotinGamerRetro: Evercade y compañía, al estilo de los canales de coleccionistas.

Avisa de tres cosas (petición del usuario, 6-dic-2026):
  - reservas: un producto nuevo que sale en preventa («NOVEDAD YA DISPONIBLE PARA RESERVA»);
  - de nuevo en stock: algo que estaba agotado (o descatalogado) vuelve a estar disponible;
  - bajadas: el precio cae bastante por debajo del PVP.
Cada post compara tiendas: ❌ PVP y ✅ el precio de cada tienda donde lo hemos visto (mismo EAN).

La base es el buscador de TodoConsolas (PrestaShop): el listado da nombre, precio, PVPR, imagen y el EAN
al final de la URL; la ficha da la disponibilidad (schema.org PreOrder/InStock/OutOfStock) y la fecha de
salida («RESERVA dd/mm/aa»). Para no gastar proxy, se revisa una vez por hora: el listado entero, la
ficha de lo nuevo y unas pocas fichas de lo agotado o en reserva (por turnos).
Estado en datos/retro.json; la primera vez solo se apunta lo que hay (sin avisos), salvo las reservas
abiertas, que se van publicando poco a poco.
"""
import html
import json
import re
import time
from datetime import datetime, timedelta, timezone

import requests

from motor import config, detector
from motor.fuentes.stock_web import CON_PROXY, PROXY, cffi

ESTADO = config.DATOS / "retro.json"
PENDIENTES = config.DATOS / "retro_pendientes.json"

BUSQUEDAS = ["evercade"]                 # búsquedas en TodoConsolas (se pueden añadir más marcas)
NO_VALE = re.compile(r"reacondicionad|funda|protector|set \d+ fundas", re.I)
CADA_MINUTOS = 55                        # una revisión por hora
FICHAS_POR_PASADA = 6                    # fichas de lo agotado / en reserva que se releen cada vez
NUEVAS_POR_PASADA = 12                   # fichas de productos nuevos (la tienda corta con 429 si se piden muchas)
PAUSA = 4.0                              # segundos entre fichas
REBAJA_MINIMA = 20                       # % bajo el PVP para avisar de bajada
DIAS_SIN_REPETIR = 7
MAX_PENDIENTES = 20

ESTADOS = {"PreOrder": "reserva", "InStock": "stock", "OutOfStock": "agotado",
           "SoldOut": "agotado", "Discontinued": "agotado", "LimitedAvailability": "stock"}


def _ahora() -> datetime:
    return datetime.now(timezone.utc)


def _sesion():
    return cffi.Session(impersonate="chrome") if cffi else requests.Session()


class Frenado(Exception):
    """La tienda pide que bajemos el ritmo (HTTP 429): se deja para la siguiente pasada."""


def _get(s, url: str) -> str | None:
    proxies = {"http": PROXY, "https": PROXY} if PROXY and "TodoConsolas" in CON_PROXY else None
    try:
        r = s.get(url, headers={"Accept-Language": "es-ES,es;q=0.9"}, timeout=40, proxies=proxies)
    except Exception as e:
        print(f"[retro] sin respuesta de {url[:60]}: {type(e).__name__}")
        return None
    if r.status_code == 429:
        raise Frenado()
    if r.status_code != 200:
        print(f"[retro] HTTP {r.status_code} en {url[:60]}")
        return None
    return r.text


def _num(txt: str | None) -> float | None:
    if not txt:
        return None
    m = re.search(r"\d[\d.]*,\d+|\d+", txt)
    return float(m.group(0).replace(".", "").replace(",", ".")) if m else None


def listado(s) -> dict[str, dict]:
    """EAN -> producto, de todas las páginas del buscador."""
    vistos = {}
    for q in BUSQUEDAS:
        for pag in range(1, 11):
            t = _get(s, f"https://www.todoconsolas.com/busqueda?s={q}&page={pag}")
            if not t:
                break
            bloques = re.split(r"<article[^>]*js-product-miniature", t)[1:]
            if not bloques:
                break
            for b in bloques:
                u = re.search(r'href="(https://www\.todoconsolas\.com/[^"]+-(\d{8,14})\.html)"', b)
                n = re.search(r'itemprop="name">([^<]+)', b)
                pr = re.search(r'itemprop="price"[^>]*content="([^"]+)"', b)
                if not (u and n and pr):
                    continue
                nombre = html.unescape(n.group(1)).strip()
                if NO_VALE.search(nombre):
                    continue
                img = re.search(r'data-full-size-image-url\s*=\s*"([^"]+)"', b) or re.search(r'<img src\s*=\s*"([^"]+)"', b)
                pvp = re.search(r'striketh[^>]*>([^<]+)', b)
                vistos[u.group(2)] = {"nombre": nombre, "url": u.group(1), "precio": _num(pr.group(1)),
                                      "pvp": _num(pvp.group(1)) if pvp else None, "imagen": img.group(1) if img else ""}
            if len(bloques) < 24:
                break
    return vistos


def ficha(s, url: str) -> dict | None:
    """Disponibilidad y fecha de salida de la ficha de TodoConsolas."""
    t = _get(s, url)
    if not t:
        return None
    m = re.search(r'itemprop="availability"\s+(?:href|content)="[^"]*/(\w+)"', t)
    if not m:
        return None
    fecha = re.search(r"RESERVA\s*(\d{1,2}/\d{1,2}/\d{2,4})", t)
    return {"estado": ESTADOS.get(m.group(1), "agotado"), "salida": fecha.group(1) if fecha else ""}


def amazon(s, ean: str, nombre: str) -> dict | None:
    """Precio en Amazon buscando el EAN (solo resultados no patrocinados con palabras del nombre)."""
    t = _get(s, f"https://www.amazon.es/s?k={ean}")
    if not t:
        return None
    clave = {w for w in re.findall(r"[a-z0-9]{4,}", nombre.lower()) if w != "evercade"}
    pos = [m.start() for m in re.finditer(r'data-component-type="s-search-result"', t)][:5]
    for i, inicio in enumerate(pos):
        b = t[max(0, inicio - 600): pos[i + 1] if i + 1 < len(pos) else inicio + 20000]
        asin = re.search(r'data-asin="([A-Z0-9]{10})"', b)
        tit = re.search(r'<h2[^>]*aria-label="([^"]+)"', b) or re.search(r"<h2.*?<span[^>]*>([^<]+)", b, re.S)
        precio = re.search(r'class="a-offscreen">([^<]+)', b)
        if not (asin and tit and precio) or "patrocinado" in tit.group(1).lower():
            continue
        palabras = set(re.findall(r"[a-z0-9]{4,}", html.unescape(tit.group(1)).lower()))
        if clave and len(clave & palabras) < min(2, len(clave)):
            continue
        return {"tienda": "Amazon", "precio": _num(precio.group(1)),
                "url": f"https://www.amazon.es/dp/{asin.group(1)}?tag={config.AMAZON_TAG}"}
    return None


def _otras_tiendas(productos, ean: str) -> list[dict]:
    """El mismo EAN en los feeds de la pasada (Xtralife, MediaMarkt...): sin peticiones extra."""
    mejor = {}
    for p in productos or []:
        if p.ean and p.ean.lstrip("0") == ean.lstrip("0") and p.precio:
            if p.tienda not in mejor or p.precio < mejor[p.tienda]["precio"]:
                mejor[p.tienda] = {"tienda": p.tienda, "precio": p.precio, "url": p.url_afiliado}
    return list(mejor.values())


def _aviso(tipo: str, ean: str, e: dict, s, productos) -> dict:
    from motor.blog import enlace_afiliado
    tiendas = [{"tienda": "TodoConsolas", "precio": e["precio"], "url": enlace_afiliado(e["url"])[0]}]
    tiendas += _otras_tiendas(productos, ean)
    try:
        a = amazon(s, ean, e["nombre"])
        if a and a["precio"]:
            tiendas.append(a)
    except Exception as ex:
        print(f"[retro] Amazon falló: {type(ex).__name__}")
    tiendas.sort(key=lambda x: x["precio"])
    return {"tipo": tipo, "ean": ean, "nombre": e["nombre"], "pvp": e.get("pvp"), "imagen": e.get("imagen", ""),
            "salida": e.get("salida", ""), "tiendas": tiendas, "detectado": _ahora().isoformat()}


def revisar(productos=None, forzar: bool = False):
    """Una vez por hora: lee TodoConsolas, compara con lo visto y deja los avisos en retro_pendientes.json."""
    estado = detector.cargar(ESTADO, {})
    ultima = estado.get("_ultima")
    if not forzar and ultima and _ahora() - datetime.fromisoformat(ultima) < timedelta(minutes=CADA_MINUTOS):
        return
    s = _sesion()
    try:
        actual = listado(s)
    except Frenado:
        print("[retro] TodoConsolas pide calma (429) en el listado: se deja para la próxima pasada")
        return
    if not actual:
        print("[retro] TodoConsolas no devolvió nada")
        return
    primera = not estado.get("_base")   # hasta tener la ficha de todo, solo se avisa de reservas
    avisos = []

    # 1) fichas a leer: lo nuevo (o sin ficha aún) + unas pocas de lo ya visto, por turnos
    nuevos = [ean for ean in actual if not estado.get(ean, {}).get("estado")][:NUEVAS_POR_PASADA]
    viejos = sorted((ean for ean in actual if ean in estado), key=lambda k: estado[k].get("revisado", ""))
    # sobre todo lo agotado (puede volver) y lo que está en reserva; y algo de lo que está en stock (puede agotarse)
    turno = [k for k in viejos if estado[k].get("estado") in ("agotado", "reserva")][:FICHAS_POR_PASADA - 2]
    turno += [k for k in viejos if k not in turno][:FICHAS_POR_PASADA - len(turno)]
    leidas = 0
    try:
        for ean in nuevos + turno:
            if leidas:
                time.sleep(PAUSA)
            f = ficha(s, actual[ean]["url"])
            leidas += 1
            if f:
                actual[ean].update(f)
                actual[ean]["revisado"] = _ahora().isoformat()
    except Frenado:
        print(f"[retro] TodoConsolas pide calma (429) tras {leidas} fichas: el resto, en la próxima pasada")

    for ean, e in actual.items():
        previo = estado.get(ean, {})
        e.setdefault("estado", previo.get("estado", ""))
        e.setdefault("salida", previo.get("salida", ""))
        e.setdefault("revisado", previo.get("revisado", ""))
        e["avisado"] = previo.get("avisado", {})
        if not e["estado"]:
            estado[ean] = e
            continue
        tipo = None
        if not previo.get("estado"):
            # nuevo en la tienda: si sale en reserva es la novedad que esperan los coleccionistas
            if e["estado"] == "reserva":
                tipo = "reserva"
        elif previo.get("estado") == "agotado" and e["estado"] in ("stock", "reserva"):
            tipo = "stock"
        elif e["pvp"] and e["precio"] and e["estado"] != "agotado":
            rebaja = round((1 - e["precio"] / e["pvp"]) * 100)
            antes = previo.get("precio") or e["precio"]
            if rebaja >= REBAJA_MINIMA and e["precio"] < antes:
                tipo = "bajada"
        if primera and tipo != "reserva":
            tipo = None   # primera pasada: solo se apunta lo que hay
        if tipo:
            hace = e["avisado"].get(tipo)
            if hace and _ahora() - datetime.fromisoformat(hace) < timedelta(days=DIAS_SIN_REPETIR):
                tipo = None
        if tipo:
            avisos.append(_aviso(tipo, ean, e, s, productos))
            e["avisado"][tipo] = _ahora().isoformat()
        estado[ean] = e

    estado["_ultima"] = _ahora().isoformat()
    if not estado.get("_base") and all(e.get("estado") for e in actual.values()):
        estado["_base"] = _ahora().isoformat()   # ya conocemos todo: desde ahora se avisa de todo
    detector.guardar(ESTADO, estado)
    if avisos:
        pend = detector.cargar(PENDIENTES, []) + avisos
        detector.guardar(PENDIENTES, pend[-MAX_PENDIENTES:])
    cuenta = {k: sum(1 for e in actual.values() if e.get("estado") == k) for k in ("reserva", "stock", "agotado")}
    print(f"[retro] {len(actual)} productos ({cuenta}), {len(nuevos)} nuevos, "
          f"{len(turno)} fichas por turno, {len(avisos)} avisos")


# ---------- Telegram ----------

CABECERA = {
    "reserva": "🕹️ <b>¡NOVEDAD YA DISPONIBLE PARA RESERVA!</b>",
    "stock": "🔄 <b>¡DE NUEVO DISPONIBLE!</b>",
    "bajada": "📉 <b>¡BAJADA DE PRECIO!</b>",
}


def _euros(v: float) -> str:
    return f"{v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".") + " €"


def _fecha(txt: str) -> str:
    d, m, a = (txt.split("/") + ["", ""])[:3]
    return f"{int(d):02d}/{int(m):02d}/{a if len(a) == 4 else '20' + a}" if a else txt


def texto(a: dict) -> str:
    l = [CABECERA[a["tipo"]], "", f"<b>{html.escape(a['nombre'])}</b>"]
    if a.get("salida") and a["tipo"] == "reserva":
        l.append(f"📅 Salida: {_fecha(a['salida'])}")
    l.append("")
    mejor = a["tiendas"][0]["precio"]
    if a.get("pvp") and a["pvp"] > mejor:
        rebaja = round((1 - mejor / a["pvp"]) * 100)
        l.append(f"❌ PVP: <s>{_euros(a['pvp'])}</s>" + (f"  (-{rebaja}%)" if rebaja >= 5 else ""))
    for t in a["tiendas"][:4]:
        l.append(f"✅ {html.escape(t['tienda'])}: <b>{_euros(t['precio'])}</b>")
    l.append("")
    if a["tipo"] == "reserva":
        l.append("⚠️ Las tiradas de Evercade suelen agotarse: si lo quieres, resérvalo pronto.")
    elif a["tipo"] == "stock":
        l.append("⚠️ Estaba agotado: suele durar poco.")
    # #publi solo si algún botón lleva enlace de afiliado (TodoConsolas: aprobada en Awin el 22-dic-2026)
    afiliado = config.AFILIADOS_AWIN.get("todoconsolas.com", (0, False))[1]
    if afiliado or any(t["tienda"] != "TodoConsolas" for t in a["tiendas"][:3]):
        l += ["", "#publi #retro"]
    else:
        l += ["", "#retro"]
    return "\n".join(l)


def botones(a: dict) -> dict:
    filas = [[{"text": f"🛒 {t['tienda']} · {_euros(t['precio'])}", "url": t["url"]}] for t in a["tiendas"][:3]]
    filas.append([{"text": "📢 Todos los chollos: @BotinGamer", "url": "https://t.me/BotinGamer"}])
    return {"inline_keyboard": filas}


def destino() -> str | None:
    if config.MODO == "produccion":
        return config.CANAL_RETRO or None
    if config.MODO == "pruebas":
        return config.CANAL_PRUEBAS or None
    return None


def enviar(a: dict, chat: str) -> bool:
    base = f"https://api.telegram.org/bot{config.TOKEN}"
    datos = {"chat_id": chat, "parse_mode": "HTML", "reply_markup": json.dumps(botones(a))}
    if a.get("imagen"):
        r = requests.post(f"{base}/sendPhoto", data={**datos, "photo": a["imagen"], "caption": texto(a)}, timeout=40)
        if r.ok:
            return True
        print(f"[retro] foto rechazada ({r.status_code}), va solo texto")
    r = requests.post(f"{base}/sendMessage", data={**datos, "text": texto(a),
                                                   "link_preview_options": '{"is_disabled": true}'}, timeout=30)
    if not r.ok:
        print(f"[retro] error {r.status_code}: {r.text[:200]}")
    return r.ok


def publicar(en_horario: bool) -> int:
    """Uno por pasada, en horario: las reservas primero (es lo que más buscan)."""
    pend = detector.cargar(PENDIENTES, [])
    chat = destino()
    if not pend or not chat or not config.TOKEN or not en_horario:
        return 0
    pend.sort(key=lambda a: {"reserva": 0, "stock": 1, "bajada": 2}[a["tipo"]])
    a = pend.pop(0)
    ok = enviar(a, chat)
    if ok or len(pend) >= MAX_PENDIENTES:
        detector.guardar(PENDIENTES, pend)
    print(f"[retro] {a['tipo']} «{a['nombre']}» {'enviado' if ok else 'NO enviado'} a {chat}")
    return int(ok)
