"""Segunda mano de TodoConsolas (petición 22-dic-2026, al aprobarnos en Awin): a menudo en @BotinGamerRetro
y de vez en cuando en el canal principal, solo cuando hay oferta.

La base es su catálogo oficial de Awin (feed 101515, ~23.600 productos, se renueva una vez al día). Los
usados no traen «antes», así que solo salen con una referencia comprobable:
  - «bajada»: cuesta al menos un 15 % menos que lo más barato que le habíamos visto;
  - «nuevo»: cuesta al menos un 30 % menos que el mismo juego (mismo EAN) nuevo, hoy, en la tienda más barata;
  - «reac»: reacondicionado con al menos un 25 % de descuento marcado por la tienda.
Además, tres veces al día en el canal retro, una selección de juegos retro por menos de 10 € (sin hablar de rebaja).
Antes de publicar se abre la ficha: si ya se ha vendido o tiene taras no sale, y se dice si está completo
o es solo el juego. Estado en datos/segunda.json; cola en datos/segunda_pendientes.json.
"""
import csv
import gzip
import hashlib
import html
import io
import json
import re
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import requests

from motor import config, detector, telegram
from motor.fuentes import awin

FEED = 101515
ESTADO = config.DATOS / "segunda.json"
PENDIENTES = config.DATOS / "segunda_pendientes.json"
CADA_HORAS = 6
FILAS: list[dict] = []   # última lectura del catálogo en esta pasada (la usa motor/externos.py)
COLUMNAS = ("aw_product_id,aw_deep_link,merchant_deep_link,merchant_image_url,merchant_category,product_type,ean,"
            "product_name,search_price,rrp_price,in_stock,pre_order,condition,merchant_product_id")

BAJADA, FRENTE_A_NUEVO, REACONDICIONADO = 15, 30, 25   # % mínimo de cada tipo
AHORRO_MINIMO = 5.0
PRECIO_MINIMO = 5.0
LISTA_MAXIMO = 10.0            # «retro por menos de 10 €»
DIAS_SIN_REPETIR = 30
MAX_DIA = {"retro": 6, "principal": 2}
HORAS_ENTRE = {"retro": 2, "principal": 5}
MAX_COLA = {"retro": 40, "principal": 20}
HORAS_LISTA = (11, 16, 20)     # a partir de estas horas sale cada selección

CATEGORIAS = {"Videojuego", "Consola", "Accesorio", "AIO"}
# los deportivos de años pasados no los quiere nadie; pegatinas, tapas y cosas con taras tampoco
NO_VALE = re.compile(r"\b(fifa|pes|pro evolution|nba|nhl|madden|wwe|f1|motogp|football manager|singstar|buzz|"
                     r"sports champions|top spin|just dance)\b|pegatina|\btara\b|funda|protector|skylander|solo caja|"
                     r"sin juego|manual|carcasa|infantil", re.I)
# generaciones pasadas -> canal retro. El resto (Switch, PS4, PS5, Xbox One/Series, PC) -> principal
RETRO = re.compile(r"Retro|Gaming (Wii U|Wii|DS|3DS|PSP|PSVita|PS3|Xbox360)$")
MODERNO = re.compile(r"Gaming (Switch 2|Switch|PS4|PS5|Xbox One|Xbox Series)$")
EDICION = {"SP": "española", "UK": "inglesa", "USA": "americana", "JP": "japonesa", "FR": "francesa", "DE": "alemana",
           "IT": "italiana", "PT": "portuguesa", "EU": "europea"}


def _limpio(nombre: str) -> tuple[str, str]:
    """(nombre sin códigos, edición): «Alundra PSX (SP)» -> («Alundra PSX», «española»)."""
    nombre = re.sub(r"^Reacondicionado:\s*", "", html.unescape(nombre)).strip()
    m = re.search(r"\s*\((SP|UK|USA|JP|FR|DE|IT|PT|EU)\)\s*$", nombre)
    return (nombre[: m.start()], EDICION[m.group(1)]) if m else (nombre, "")


def descargar() -> list[dict]:
    url = awin.URL.replace(awin.COLUMNAS.replace(",", "%2C"), COLUMNAS.replace(",", "%2C"))
    r = requests.get(url.format(clave=config.AWIN_FEED_KEY, fid=FEED), timeout=180)
    r.raise_for_status()
    datos = gzip.decompress(r.content) if r.content[:2] == b"\x1f\x8b" else r.content
    return list(csv.DictReader(io.StringIO(datos.decode("utf-8-sig", "replace"))))


def _ean(txt: str) -> str:
    return (txt or "").strip().lstrip("0")


def nuevos_por_ean(filas: list[dict], productos) -> dict[str, float]:
    """EAN -> lo más barato que cuesta NUEVO hoy, en TodoConsolas o en las demás tiendas."""
    out: dict[str, float] = {}

    def apunta(ean, precio):
        if len(ean) >= 7 and precio and precio < out.get(ean, 9e9):
            out[ean] = precio

    for f in filas:
        if f["condition"] == "new" and f["in_stock"] == "1" and f.get("pre_order") != "1":
            apunta(_ean(f["ean"]), awin._num(f["search_price"]))
    for p in productos or []:
        if p.ean and "segunda mano" not in p.titulo.lower() and p.tienda != "AliExpress":
            apunta(_ean(p.ean), p.precio)
    return out


def analizar(filas: list[dict], estado: dict, productos=None) -> tuple[list[dict], list[dict]]:
    """(ofertas, retro barato). Actualiza en `estado` el mínimo que le hemos visto a cada usado."""
    minimos, avisados = estado.setdefault("min", {}), estado.setdefault("avisado", {})
    limite = (detector.ahora() - timedelta(days=DIAS_SIN_REPETIR)).strftime("%Y-%m-%d")
    for k in [k for k, v in avisados.items() if v < limite]:
        del avisados[k]
    nuevos = nuevos_por_ean(filas, productos)
    ofertas, baratos = [], []
    for f in filas:
        cond, precio, pid = f["condition"], awin._num(f["search_price"]), f["merchant_product_id"]
        if cond not in ("used", "refurbished") or f["merchant_category"] not in CATEGORIAS or not precio:
            continue
        plataforma = f["product_type"]
        canal = "retro" if RETRO.search(plataforma) else "principal" if MODERNO.search(plataforma) else None
        if not canal or f["in_stock"] != "1" or f.get("pre_order") == "1":
            continue
        previo = minimos.get(pid)
        minimos[pid] = min(precio, previo or precio)
        if NO_VALE.search(f["product_name"]) or not f["merchant_image_url"] or not f["aw_deep_link"] or pid in avisados:
            continue
        nombre, edicion = _limpio(f["product_name"])
        d = {"id": pid, "nombre": nombre, "edicion": edicion, "precio": precio, "canal": canal,
             "plataforma": re.sub(r"^Gaming (Retro )?", "", plataforma), "url": f["aw_deep_link"],
             "ficha": f["merchant_deep_link"], "imagen": f["merchant_image_url"], "categoria": f["merchant_category"]}
        candidatos = []
        if previo:
            candidatos.append(("bajada", previo, BAJADA))
        if cond == "used" and _ean(f["ean"]) in nuevos:
            candidatos.append(("nuevo", nuevos[_ean(f["ean"])], FRENTE_A_NUEVO))
        if cond == "refurbished" and awin._num(f["rrp_price"]):
            pvp = awin._num(f["rrp_price"])
            candidatos.append(("reac", min(pvp, nuevos.get(_ean(f["ean"]), pvp)), REACONDICIONADO))
        validos = [(round((1 - precio / ref) * 100), tipo, ref) for tipo, ref, minimo in candidatos
                   if precio >= PRECIO_MINIMO and ref - precio >= AHORRO_MINIMO and (1 - precio / ref) * 100 >= minimo]
        if validos:
            rebaja, tipo, ref = max(validos)
            ofertas.append({**d, "tipo": tipo, "ref": ref, "rebaja": rebaja, "usado": cond == "used"})
        elif canal == "retro" and "Retro" in plataforma and cond == "used" and f["merchant_category"] == "Videojuego" \
                and PRECIO_MINIMO <= precio < LISTA_MAXIMO:
            baratos.append(d)
    # lo primero, lo que más dinero ahorra
    ofertas.sort(key=lambda a: a["ref"] - a["precio"], reverse=True)
    return ofertas, baratos


def listas_del_dia(baratos: list[dict], dia: str) -> list[dict]:
    """Tres selecciones de 8 juegos, distintas cada día: una consola, mezcla de consolas y otra consola."""
    def azar(x):
        return hashlib.sha1(f"{dia}{x}".encode()).hexdigest()

    por_consola: dict[str, list[dict]] = {}
    vistos = set()
    for d in sorted(baratos, key=lambda d: azar(d["id"])):
        if d["nombre"].lower() in vistos:   # el mismo juego en dos estados o ediciones
            continue
        vistos.add(d["nombre"].lower())
        por_consola.setdefault(d["plataforma"], []).append(d)
    consolas = sorted(por_consola, key=azar)
    mezcla = {"titulo": "RETRO", "juegos": [por_consola[c][0] for c in consolas][:8]}
    una = [{"titulo": c.upper(), "juegos": por_consola[c][1:9]} for c in consolas if len(por_consola[c]) >= 12][:2]
    return [x for x in una[:1] + [mezcla] + una[1:] if len(x["juegos"]) >= 5]


def revisar(productos=None, forzar: bool = False) -> None:
    """Cada 6 h baja el catálogo y rehace la cola con las ofertas de hoy."""
    if not config.AWIN_FEED_KEY:
        return
    estado = detector.cargar(ESTADO, {})
    ultima = estado.get("ultima")
    if not forzar and ultima and detector.ahora() - datetime.fromisoformat(ultima) < timedelta(hours=CADA_HORAS):
        return
    filas = descargar()
    if len(filas) < 1000:
        print(f"[segunda] catálogo raro ({len(filas)} filas): se deja para la próxima")
        return
    FILAS[:] = filas
    # las bajadas solo se ven el día que ocurren: las que siguen en la cola al mismo precio se conservan
    precios = {f["merchant_product_id"]: awin._num(f["search_price"]) for f in filas if f["in_stock"] == "1"}
    ofertas, baratos = analizar(filas, estado, productos)
    ids = {a["id"] for a in ofertas}
    antes = [a for a in detector.cargar(PENDIENTES, {}).get("ofertas", [])
             if a["tipo"] == "bajada" and a["id"] not in ids and precios.get(a["id"]) == a["precio"]
             and a["id"] not in estado["avisado"]]
    ofertas = sorted(ofertas + antes, key=lambda a: (a["tipo"] != "bajada", a["precio"] - a["ref"]))
    cola = [a for canal, n in MAX_COLA.items() for a in [o for o in ofertas if o["canal"] == canal][:n]]
    detector.guardar(PENDIENTES, {"ofertas": cola, "listas": listas_del_dia(baratos, detector.ahora().strftime("%Y-%m-%d"))})
    # solo lo que sigue en el catálogo, para que el archivo no crezca sin fin
    todos = {f["merchant_product_id"] for f in filas}
    estado["min"] = {k: v for k, v in estado["min"].items() if k in todos}
    estado["ultima"] = detector.ahora().isoformat()
    detector.guardar(ESTADO, estado)
    cuenta = {c: sum(o["canal"] == c for o in ofertas) for c in MAX_COLA}
    print(f"[segunda] {len(filas)} productos, ofertas de segunda mano: {cuenta}, retro barato: {len(baratos)}")


# ---------- Telegram ----------

def ficha(url: str) -> dict | None:
    """{'vendido': bool, 'estado': 'Completo' | 'Sólo Juego' | 'Tara'...}; None si la tienda no contesta."""
    from motor import retro
    try:
        t = retro._get(retro._sesion(), url)
    except retro.Frenado:
        return None
    m = re.search(r'itemprop="availability"\s+(?:href|content)="[^"]*/(\w+)"', t or "")
    if not m:
        return None
    principal = t[: t.find("js-product-miniature")] if "js-product-miniature" in t else t
    marcas = [html.unescape(x).strip() for x in re.findall(r"condition-label[^>]*>([^<]+)", principal)]
    marcas = [x for x in marcas if x and x.lower() not in ("segunda mano", "nuevo", "reacondicionado")]
    return {"vendido": m.group(1) not in ("InStock", "LimitedAvailability"), "estado": marcas[0] if marcas else ""}


ESTADOS = {"completo": "completo", "sólo juego": "solo el juego (sin caja ni manual)",
           "solo juego": "solo el juego (sin caja ni manual)"}
CABECERA = {"bajada": "📉 <b>BAJA DE PRECIO · SEGUNDA MANO</b>", "nuevo": "♻️ <b>CHOLLO DE SEGUNDA MANO</b>",
            "reac": "♻️ <b>REACONDICIONADO REBAJADO</b>"}
REFERENCIA = {"bajada": "Lo más barato que lo habíamos visto", "nuevo": "Nuevo, hoy", "reac": "Precio nuevo"}


def texto(a: dict, estado: str = "") -> str:
    l = [CABECERA[a["tipo"]], "", f"<b>{html.escape(a['nombre'])}</b>"]
    detalles = [x for x in (f"Edición {a['edicion']}" if a["edicion"] else "",
                            f"Estado: {html.escape(ESTADOS.get(estado.lower(), estado))}" if estado else "") if x]
    if detalles:
        l.append("🏷️ " + " · ".join(detalles))
    l += ["", f"💰 <b>{telegram.euros(a['precio'])}</b> en TodoConsolas",
          f"📊 {REFERENCIA[a['tipo']]}: {telegram.euros(a['ref'])} (-{a['rebaja']}%)", ""]
    l.append("⚠️ Suele haber muy pocas unidades. Mira el estado en la ficha antes de comprar.")
    l += ["", "#publi #segundamano" + (" #retro" if a["canal"] == "retro" else "")]
    return "\n".join(l)


def texto_lista(lista: dict) -> str:
    l = [f"🕹️ <b>{lista['titulo']} DE SEGUNDA MANO POR MENOS DE {LISTA_MAXIMO:.0f} €</b>", ""]
    for d in lista["juegos"]:
        l.append(f"• <a href=\"{html.escape(d['url'])}\">{html.escape(d['nombre'])}</a> — <b>{telegram.euros(d['precio'])}</b>")
    l += ["", "🏪 Todos en TodoConsolas. Mira en la ficha si viene completo o solo el juego; el envío va aparte.",
          "", "#publi #segundamano #retro"]
    return "\n".join(l)


def _destino(canal: str) -> str | None:
    if config.MODO == "produccion":
        return (config.CANAL_RETRO if canal == "retro" else config.CANAL) or None
    return (config.CANAL_PRUEBAS or None) if config.MODO == "pruebas" else None


def _mandar(chat: str, cuerpo: str, imagen: str, filas: list) -> bool:
    base = f"https://api.telegram.org/bot{config.TOKEN}"
    datos = {"chat_id": chat, "parse_mode": "HTML", "reply_markup": json.dumps({"inline_keyboard": filas})}
    if imagen:
        r = requests.post(f"{base}/sendPhoto", data={**datos, "photo": imagen, "caption": cuerpo}, timeout=40)
        if r.ok:
            return True
        print(f"[segunda] foto rechazada ({r.status_code}), va solo texto")
    r = requests.post(f"{base}/sendMessage", data={**datos, "text": cuerpo,
                                                   "link_preview_options": '{"is_disabled": true}'}, timeout=30)
    if not r.ok:
        print(f"[segunda] error {r.status_code}: {r.text[:200]}")
    return r.ok


def publicar(en_horario: bool) -> int:
    """Como mucho un post por pasada, espaciados y con tope diario en cada canal."""
    if not en_horario or not config.TOKEN:
        return 0
    pend, estado = detector.cargar(PENDIENTES, {}), detector.cargar(ESTADO, {})
    if not pend or not estado:
        return 0
    ahora = datetime.now(ZoneInfo(config.ZONA))
    hoy = ahora.strftime("%Y-%m-%d")
    dia = estado.get("dia", {})
    if dia.get("fecha") != hoy:
        dia = {"fecha": hoy, "retro": 0, "principal": 0, "listas": 0}
    estado["dia"] = dia
    ultimo = estado.setdefault("ultimo", {})
    mas = [{"text": "📢 Todos los chollos: @BotinGamer", "url": "https://t.me/BotinGamer"}]

    def toca(canal):
        u = ultimo.get(canal)
        return _destino(canal) and dia[canal] < MAX_DIA[canal] and \
            (not u or detector.ahora() - datetime.fromisoformat(u) >= timedelta(hours=HORAS_ENTRE[canal]))

    hechos = 0
    n, listas = dia["listas"], pend.get("listas", [])
    # si por la mañana se perdió una, no se acumulan: cada hora de la lista da derecho a una
    if listas and n < len(HORAS_LISTA) and ahora.hour >= HORAS_LISTA[n] and toca("retro"):
        lista = listas.pop(0)
        if _mandar(_destino("retro"), texto_lista(lista), lista["juegos"][0]["imagen"], [mas]):
            dia["listas"] += 1
            ultimo["retro"] = detector.ahora().isoformat()
            for d in lista["juegos"]:
                estado.setdefault("avisado", {})[d["id"]] = hoy
            hechos = 1
            print(f"[segunda] selección «{lista['titulo']}» enviada ({len(lista['juegos'])} juegos)")
    for canal in ("retro", "principal"):
        if hechos or not toca(canal):
            continue
        for a in [a for a in pend["ofertas"] if a["canal"] == canal][:3]:   # como mucho 3 fichas por pasada
            f = ficha(a["ficha"])
            pend["ofertas"].remove(a)
            if f and (f["vendido"] or "tara" in f["estado"].lower()):
                print(f"[segunda] «{a['nombre']}» {'vendido' if f['vendido'] else 'con taras'}: no sale")
                estado.setdefault("avisado", {})[a["id"]] = hoy
                continue
            filas = [[{"text": f"🛒 Ver en TodoConsolas · {telegram.euros(a['precio'])}", "url": a["url"]}]]
            if canal == "retro":
                filas.append(mas)
            if _mandar(_destino(canal), texto(a, f["estado"] if f else ""), a["imagen"], filas):
                estado.setdefault("avisado", {})[a["id"]] = hoy
                dia[canal] += 1
                ultimo[canal] = detector.ahora().isoformat()
                hechos = 1
                print(f"[segunda] {a['tipo']} «{a['nombre']}» enviado a {canal}")
            break
    detector.guardar(PENDIENTES, pend)
    detector.guardar(ESTADO, estado)
    return hechos
