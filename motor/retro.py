"""Vigilante retro para @BotinGamerRetro: Evercade y compañía, al estilo de los canales de coleccionistas.

Avisa de tres cosas (petición del usuario, 6-dic-2026):
  - reservas: un producto nuevo que sale en preventa («NOVEDAD YA DISPONIBLE PARA RESERVA»);
  - de nuevo en stock: algo que estaba agotado (o descatalogado) vuelve a estar disponible;
  - bajadas: el precio cae bastante por debajo del PVP.
Cada post compara tiendas: ❌ PVP y ✅ el precio de cada tienda donde lo hemos visto (mismo EAN).

La base es el catálogo de TodoConsolas en Awin (motor/fuentes/todoconsolas.py), que se renueva una vez al
día; desde el 22-dic-2026 ya no se lee su web con el proxy, salvo la ficha de una reserva nueva para saber
la fecha de salida («RESERVA dd/mm/aa»): si no contesta, el aviso sale sin fecha.
Estado en datos/retro.json; la primera vez solo se apunta lo que hay (sin avisos), salvo las reservas
abiertas, que se van publicando poco a poco.
"""
import html
import json
import re
from datetime import datetime, timedelta, timezone

import requests

from motor import config, detector, telegram
from motor.fuentes import todoconsolas
from motor.fuentes.stock_web import CON_PROXY, PROXY, cffi

ESTADO = config.DATOS / "retro.json"
PENDIENTES = config.DATOS / "retro_pendientes.json"

BUSCADOS = re.compile(r"evercade|hyper mega tech|super pocket", re.I)
NO_VALE = re.compile(r"reacondicionad|funda|protector|set \d+ fundas", re.I)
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


def listado(filas: list[dict]) -> dict[str, dict]:
    """EAN -> producto nuevo del catálogo, con su estado: reserva, stock o agotado."""
    vistos = {}
    for f in filas:
        nombre = html.unescape(f["product_name"] or "").strip()
        precio, ean = todoconsolas._num(f["search_price"]), todoconsolas.ean(f)
        if f["condition"] != "new" or not ean or not precio or not BUSCADOS.search(nombre) or NO_VALE.search(nombre):
            continue
        vistos[ean] = {"nombre": nombre, "url": f["merchant_deep_link"], "precio": precio,
                       "pvp": todoconsolas._num(f["rrp_price"]), "imagen": f["merchant_image_url"],
                       "estado": "agotado" if f["in_stock"] != "1" else "reserva" if f.get("pre_order") == "1" else "stock"}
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
        if p.tienda != "TodoConsolas" and p.ean and p.ean.lstrip("0") == ean.lstrip("0") and p.precio:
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
    """Con cada copia nueva del catálogo: compara con lo visto y deja los avisos en retro_pendientes.json."""
    estado = detector.cargar(ESTADO, {})
    filas = todoconsolas.filas()
    if not filas or (not forzar and estado.get("_catalogo") == todoconsolas.cuando()):
        return
    actual = listado(filas)
    if len(actual) < 20:
        print(f"[retro] catálogo raro ({len(actual)} productos): se deja para la próxima")
        return
    claves = {k.lstrip("0"): k for k in estado if not k.startswith("_")}   # los EAN ya vistos, tal como estaban
    actual = {claves.get(k, k): e for k, e in actual.items()}
    s = _sesion()
    primera = not estado.get("_base")   # la primera vez solo se avisa de reservas
    avisos = []
    nuevos = [ean for ean in actual if not estado.get(ean, {}).get("estado")]
    for ean in nuevos:
        if actual[ean]["estado"] == "reserva":
            try:
                actual[ean]["salida"] = (ficha(s, actual[ean]["url"]) or {}).get("salida", "")
            except Frenado:
                pass
    for k, e in estado.items():   # lo que ya no viene en el catálogo está agotado
        if not k.startswith("_") and k not in actual and e.get("estado"):
            e["estado"] = "agotado"

    for ean, e in actual.items():
        previo = estado.get(ean, {})
        e.setdefault("salida", previo.get("salida", ""))
        e["avisado"] = previo.get("avisado", {})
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
    estado["_catalogo"] = todoconsolas.cuando()
    estado.setdefault("_base", _ahora().isoformat())
    detector.guardar(ESTADO, estado)
    if avisos:
        pend = detector.cargar(PENDIENTES, []) + avisos
        detector.guardar(PENDIENTES, pend[-MAX_PENDIENTES:])
    cuenta = {k: sum(1 for e in actual.values() if e.get("estado") == k) for k in ("reserva", "stock", "agotado")}
    print(f"[retro] {len(actual)} productos ({cuenta}), {len(nuevos)} nuevos, {len(avisos)} avisos")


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
    return telegram.mandar_foto({"chat_id": chat, "reply_markup": json.dumps(botones(a))},
                                [a["imagen"]] if a.get("imagen") else [], texto(a))


def publicar(en_horario: bool) -> int:
    """Uno por pasada, en horario: las reservas primero (es lo que más buscan)."""
    pend = detector.cargar(PENDIENTES, [])
    chat = destino()
    if not pend or not chat or not config.TOKEN or not en_horario:
        return 0
    pend.sort(key=lambda a: (a.get("fallos", 0), {"reserva": 0, "stock": 1, "bajada": 2}[a["tipo"]]))
    a = pend.pop(0)
    ok = enviar(a, chat)
    if not ok and a.get("fallos", 0) < 8:   # sin foto no sale: se reintenta detrás de los demás
        pend.append({**a, "fallos": a.get("fallos", 0) + 1})
    detector.guardar(PENDIENTES, pend[:MAX_PENDIENTES] if ok else pend)
    print(f"[retro] {a['tipo']} «{a['nombre']}» {'enviado' if ok else 'NO enviado'} a {chat}")
    return int(ok)
