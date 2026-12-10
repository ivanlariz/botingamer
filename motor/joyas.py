"""Joyas de coleccionista de Wakkap (petición 9-dic-2026): Limited Run, Strictly Limited, Signature,
Special Reserve, importación (USA, Asia, Japón), ediciones coleccionista/limitadas y reservas.

No son chollos (no se habla de «antes» ni de descuentos inventados): se avisa cuando
  - aparece una edición nueva en el catálogo («nueva»),
  - una que estaba agotada vuelve a estar en stock («stock»),
  - baja un BAJADA_MINIMA % o más respecto al precio más bajo que le hemos visto («bajada»).
Solo nuevas (no usadas), en stock y de videojuegos/hardware. Lo retro va a @BotinGamerRetro y el resto
al canal principal, con tope diario en cada uno. La primera vez solo se apunta lo que hay (sin avisos).
Estado en datos/joyas.json; cola de avisos en datos/joyas_pendientes.json.
"""
import html
import json
import re
from datetime import datetime, timedelta

import requests

from motor import config, detector, telegram

ESTADO = config.DATOS / "joyas.json"
PENDIENTES = config.DATOS / "joyas_pendientes.json"
ESCAPARATE = config.DATOS / "joyas_escaparate.json"   # lo mejor en stock, para el vídeo semanal de los sábados

BAJADA_MINIMA = 10      # % bajo el mínimo que le hemos visto
DIAS_SIN_REPETIR = 7    # no volver a avisar del mismo producto en una semana
MAX_PENDIENTES = 30
MAX_DIA = {"principal": 3, "retro": 4}
VERSION = 2              # súbelo al cambiar los criterios: la siguiente pasada vuelve a apuntar sin avisar

# etiqueta -> patrón (el orden es el de importancia en el post)
ETIQUETAS = [
    ("Limited Run", r"limited run"),
    ("Strictly Limited", r"strictly limited"),
    ("Super Rare Games", r"super rare"),
    ("Red Art Games", r"red art"),
    ("Special Reserve", r"special reserve"),
    ("Signature Edition", r"signature edition"),
    ("Reserva", r"^reserva\b|\bpreventa\b|pre-?order"),
    ("Edición coleccionista", r"collector'?s?\b|coleccionista"),
    ("Edición limitada", r"limited edition|edici[oó]n (f[ií]sica )?limitada|ed\. ?limitada"),
    ("Importación USA", r"- usa\b"),
    ("Importación Asia", r"- asia\b"),
    ("Importación Japón", r"- (jp|jap[oó]n|japan)\b"),
    ("Importación", r"- import\b"),
]
_ETIQUETAS = [(n, re.compile(p, re.I)) for n, p in ETIQUETAS]
USADO = re.compile(r"\bused\b|segunda mano|usado|solo cartucho", re.I)
# lo de los 2000 para atrás va al canal retro (como en telegram.es_retro)
RETRO = re.compile(r"- (ps1|psx|ps2|n64|gc|gb|gbc|gba|snes|nes|mega drive|md|master system|saturn|dc|"
                   r"dreamcast|neo ?geo|pce|turbografx|atari|nds|psp)\b|mega drive|super nintendo|game ?boy", re.I)


def etiquetas(nombre: str) -> list[str]:
    return [n for n, rx in _ETIQUETAS if rx.search(nombre)]


def _num(v) -> float | None:
    try:
        n = float(str(v).replace(",", ".").strip())
        return n if n > 0 else None
    except ValueError:
        return None


def candidatos(filas: list[dict]) -> dict[str, dict]:
    """Ediciones especiales del feed: id -> datos (incluye las agotadas, para ver cuándo vuelven)."""
    out = {}
    for f in filas:
        nombre = (f.get("product_name") or "").strip()
        cat = (f.get("merchant_category") or f.get("category_name") or "").lower()
        if not nombre or cat not in ("game", "hardware", "merchandise"):
            continue
        if USADO.search(nombre) or (f.get("condition") or "").lower() == "used":
            continue
        tags = etiquetas(nombre)
        # consolas y accesorios retro nuevos (Mega 95, mini consolas...): también son joya (petición 9-dic)
        hardware_retro = (cat == "hardware" or "consola" in nombre.lower()) and bool(RETRO.search(nombre) or telegram._RETRO.search(nombre))
        if hardware_retro:
            tags = ["Consola retro" if "consol" in nombre.lower() else "Retro"] + tags
        precio = _num(f.get("search_price"))
        if not tags or not precio or not f.get("aw_deep_link"):
            continue
        out[str(f.get("merchant_product_id") or f.get("aw_product_id"))] = {
            "nombre": re.sub(r"\s*-\s*Standard\b", "", nombre), "precio": precio, "stock": str(f.get("in_stock", "")).strip() not in ("0", "false", ""),
            "url": f["aw_deep_link"], "imagen": f.get("merchant_image_url") or f.get("aw_image_url") or "",
            "etiquetas": tags, "retro": hardware_retro or bool(RETRO.search(nombre)),
            "principal_tambien": hardware_retro and "consol" in nombre.lower(),
        }
    return out


def revisar(filas: list[dict] | None) -> int:
    """Compara con lo visto antes y deja los avisos en la cola. Devuelve cuántos avisos nuevos hay."""
    if not filas:
        return 0
    estado = detector.cargar(ESTADO, {})
    if estado.get("_v") != VERSION:   # criterios nuevos: se vuelve a apuntar todo sin avisar
        estado = {"_v": VERSION, **({"_dia": estado["_dia"]} if "_dia" in estado else {})}
    primera = len(estado) <= 2
    hoy = detector.ahora().strftime("%Y-%m-%d")
    pend = detector.cargar(PENDIENTES, [])
    en_cola = {a["id"] for a in pend}
    nuevos = 0
    escaparate = []
    for pid, d in candidatos(filas).items():
        e = estado.get(pid)
        tipo = None
        if e is None:
            tipo = "nueva" if d["stock"] else None
            e = estado[pid] = {"min": d["precio"], "stock": d["stock"], "aviso": "", "desde": "" if primera else hoy}
        else:
            if d["stock"] and not e["stock"]:
                tipo = "stock"
            elif d["stock"] and d["precio"] <= e["min"] * (1 - BAJADA_MINIMA / 100):
                tipo = "bajada"
            if tipo == "bajada":
                d["antes"] = e["min"]   # el más bajo que le habíamos visto (no un PVP)
            e["stock"] = d["stock"]
            e["min"] = min(e["min"], d["precio"])
        if d["stock"]:
            escaparate.append({"id": pid, "desde": e.get("desde", ""), **d})
        # la primera vez solo se apunta lo que hay, salvo las consolas retro en stock (se publican poco a poco)
        if primera and not (tipo == "nueva" and d.get("principal_tambien")):
            continue
        if not tipo or pid in en_cola:
            continue
        if e.get("aviso") and e["aviso"] > (detector.ahora() - timedelta(days=DIAS_SIN_REPETIR)).strftime("%Y-%m-%d"):
            continue
        e["aviso"] = hoy
        canales = ["retro"] if d["retro"] and config.CANAL_RETRO else ["principal"]
        if d.get("principal_tambien") and "principal" not in canales:
            canales.append("principal")   # las consolas retro también van al canal principal
        for canal in canales:
            pend.append({"id": pid, "tipo": tipo, "canal": canal, **d})
            nuevos += 1
    detector.guardar(ESTADO, estado)
    detector.guardar(PENDIENTES, pend[-MAX_PENDIENTES:])
    detector.guardar(ESCAPARATE, _escaparate(escaparate))
    print(f"[joyas] {sum(not k.startswith('_') for k in estado)} ediciones vigiladas{' (primera vez: solo se apuntan)' if primera else ''}, "
          f"{nuevos} avisos nuevos, {len(pend[-MAX_PENDIENTES:])} en cola")
    return nuevos


# para el escaparate: lo más llamativo primero
PRIORIDAD = ["Consola retro", "Limited Run", "Strictly Limited", "Super Rare Games", "Red Art Games", "Special Reserve",
             "Signature Edition", "Reserva", "Importación Japón", "Importación Asia", "Edición coleccionista",
             "Importación USA", "Importación", "Edición limitada", "Retro"]


def _escaparate(lista: list[dict], n: int = 40) -> list[dict]:
    """Lo que hay en stock: primero lo que ha llegado esta semana, luego por tipo de edición; sin repetir
    el mismo juego en varias plataformas."""
    hace_7 = (detector.ahora() - timedelta(days=7)).strftime("%Y-%m-%d")

    def orden(d):
        rango = min((PRIORIDAD.index(t) for t in d["etiquetas"] if t in PRIORIDAD), default=99)
        return (0 if d.get("desde", "") >= hace_7 else 1, rango, -d["precio"])

    vistos, out, por_tipo = set(), [], {}
    for d in sorted(lista, key=orden):
        base = re.split(r"\s+-\s+", d["nombre"])[0].lower()
        tipo = orden(d)[1]
        if base in vistos or not d.get("imagen") or por_tipo.get(tipo, 0) >= 8:  # variedad: 8 por tipo
            continue
        vistos.add(base)
        por_tipo[tipo] = por_tipo.get(tipo, 0) + 1
        out.append(d)
        if len(out) == n:
            break
    return out


CABECERA = {"nueva": "💎 <b>JOYA DE COLECCIONISTA</b>", "stock": "🔄 <b>DE NUEVO EN STOCK</b>",
            "bajada": "📉 <b>JOYA DE COLECCIONISTA MÁS BARATA</b>"}


def texto(a: dict) -> str:
    l = [CABECERA[a["tipo"]], "", f"<b>{html.escape(a['nombre'])}</b>", f"🏷️ {' · '.join(a['etiquetas'])}", ""]
    l.append(f"💰 Precio: <b>{telegram.euros(a['precio'])}</b> en Wakkap")
    if a["tipo"] == "bajada" and a.get("antes"):
        l.append(f"📉 Lo más barato que lo habíamos visto: {telegram.euros(a['antes'])}")
    l.append("")
    if a["tipo"] == "stock":
        l.append("⚠️ Estaba agotado: estas ediciones vuelven en pocas unidades.")
    elif any(t in a["etiquetas"] for t in ("Limited Run", "Strictly Limited", "Super Rare Games", "Red Art Games",
                                           "Special Reserve", "Signature Edition")):
        l.append("⚠️ Tirada limitada: cuando se acaba no se reedita.")
    elif any(t.startswith("Importación") for t in a["etiquetas"]):
        l.append("✈️ Edición de importación: difícil de encontrar en tiendas de aquí.")
    if "Consola retro" in a["etiquetas"] or "Retro" in a["etiquetas"]:
        l.append("🕹️ Para coleccionistas retro: Wakkap trae estas consolas en pocas unidades.")
    l += ["", "#publi #coleccionista" + (" #retro" if a.get("retro") else "")]
    return "\n".join(l)


def botones(a: dict, retro: bool) -> dict:
    filas = [[{"text": f"🛒 Ver en Wakkap · {telegram.euros(a['precio'])}", "url": a["url"]}]]
    if retro:
        filas.append([{"text": "📢 Todos los chollos: @BotinGamer", "url": "https://t.me/BotinGamer"}])
    return {"inline_keyboard": filas}


def _enviar(a: dict, chat: str, retro: bool) -> bool:
    base = f"https://api.telegram.org/bot{config.TOKEN}"
    datos = {"chat_id": chat, "parse_mode": "HTML", "reply_markup": json.dumps(botones(a, retro))}
    if a.get("imagen"):
        r = requests.post(f"{base}/sendPhoto", data={**datos, "photo": a["imagen"], "caption": texto(a)}, timeout=40)
        if r.ok:
            return True
        print(f"[joyas] foto rechazada ({r.status_code}), va solo texto")
    r = requests.post(f"{base}/sendMessage", data={**datos, "text": texto(a),
                                                   "link_preview_options": '{"is_disabled": true}'}, timeout=30)
    if not r.ok:
        print(f"[joyas] error {r.status_code}: {r.text[:200]}")
    return r.ok


def _destino(retro: bool) -> str | None:
    if config.MODO == "produccion":
        return (config.CANAL_RETRO if retro else config.CANAL) or None
    if config.MODO == "pruebas":
        return config.CANAL_PRUEBAS or None
    return None


def publicar(en_horario: bool) -> int:
    """Como mucho un aviso por pasada, en horario, respetando el tope diario de cada canal."""
    pend = detector.cargar(PENDIENTES, [])
    if not pend or not config.TOKEN or not en_horario:
        return 0
    estado = detector.cargar(ESTADO, {})
    hoy = detector.ahora().strftime("%Y-%m-%d")
    cuenta = estado.get("_dia") if isinstance(estado.get("_dia"), dict) and estado["_dia"].get("dia") == hoy \
        else {"dia": hoy, "principal": 0, "retro": 0}
    orden = {"stock": 0, "nueva": 1, "bajada": 2}
    pend.sort(key=lambda a: orden[a["tipo"]])
    for a in pend:
        canal = a.get("canal") or ("retro" if a.get("retro") and config.CANAL_RETRO else "principal")
        if cuenta[canal] >= MAX_DIA[canal]:
            continue
        chat = _destino(canal == "retro")
        if not chat:
            return 0
        ok = _enviar(a, chat, canal == "retro")
        print(f"[joyas] {a['tipo']} «{a['nombre']}» {'enviado' if ok else 'NO enviado'} a {chat}")
        pend.remove(a)
        if ok:
            cuenta[canal] += 1
            estado["_dia"] = cuenta
            detector.guardar(ESTADO, estado)
        detector.guardar(PENDIENTES, pend)
        return int(ok)
    return 0
