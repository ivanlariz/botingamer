"""Stock de PS5 (Digital, con lector y Pro) en cada tienda: aviso, página y historial.

Fuentes de cada pasada (15 min):
- feeds (MediaMarkt, Xtralife, ToysRus...): solo traen lo que está en stock; si una consola
  que estaba deja de venir, se da por agotada.
- fichas de tiendas sin feed (motor/fuentes/stock_web.py): dicen si está agotada o no.

Cuando una consola vuelve a estar disponible a precio de tienda (no más de un 25 % sobre el
PVP de Sony: fuera revendedores), es un aviso: sale en el canal y el Worker lo manda por
privado a quien hizo /stock (botingamer.es/datos/stock.json). La web pinta /stock-ps5/ con
el estado de cada tienda y los días con stock de los últimos 30 (datos/stock_historial.json).
"""
import hashlib
import re
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import requests

from motor import config, detector
from motor.fuentes.stock_web import MODELOS, PVP, modelo_de

ESTADO = config.DATOS / "stock.json"                 # tienda|id -> última foto de esa consola en esa tienda
AVISOS = config.DATOS / "stock_avisos.json"          # avisos enviados (la web publica los de 48 h)
PENDIENTES = config.DATOS / "stock_pendientes.json"  # avisos aún sin publicar en el canal
HISTORIAL = config.DATOS / "stock_historial.json"    # día -> modelo -> tiendas que la tuvieron en stock
SIN_LEER = timedelta(hours=3)      # una ficha que no se consigue leer en este tiempo no se enseña en la web
REVISION = config.DATOS / "stock_revision.json"      # cuándo fue la última pasada y qué tiendas se leyeron

AUSENTE_MIN = timedelta(hours=1)   # feeds: lo que falta menos de esto es un hipo del feed, no una reposición
REPOSO = timedelta(hours=6)        # como mucho un aviso por consola y tienda cada 6 h
NO_CONSOLA = re.compile(r"disco|drive|ssd|unidad de|portal|vr ?2|soporte|funda|base de carga|cargador|"
                        r"auricular|monitor|televisor|\btv\b|cable|cover|skin|licencia oficial|"
                        r"reacondicionad|segunda mano|usad", re.I)


def _iso(t: str | None) -> datetime | None:
    return datetime.fromisoformat(t) if t else None


def _clave(tienda: str, id_: str) -> str:
    return hashlib.sha1(f"stock:{tienda}:{id_}".encode()).hexdigest()[:8]


def xtralife_disponible(id_tienda: str) -> bool | None:
    """El feed de Xtralife trae también lo agotado: su API pública dice si se puede comprar ya
    («sell») o no («out_of_stock», «maybe_out_of_stock»...). None si la API no responde."""
    try:
        r = requests.get("https://api.xtralife.com/public-api/v1/sku/offer",
                         params={"storefront_id": 1, "id": id_tienda},
                         headers={"User-Agent": "Mozilla/5.0", "Accept": "application/json"}, timeout=15)
        return r.json()["body"]["disponibility"]["disponibility"] == "sell"
    except Exception as e:
        print(f"[stock] API de Xtralife sin respuesta para {id_tienda}: {type(e).__name__}")
        return None


def de_feeds(productos) -> list[dict]:
    """Las PS5 que vienen en los feeds. Casi todos solo traen lo que está en stock; Xtralife
    trae también lo agotado, así que se confirma con su API."""
    salida = []
    for p in productos:
        if p.tienda == "TodoConsolas":
            continue   # su catálogo es de una vez al día: el stock se mira en la ficha (stock_web)
        modelo = modelo_de(p.titulo)
        if (not modelo or p.manual or p.precio < 300 or NO_CONSOLA.search(p.titulo)
                or "consola" not in f"{p.titulo} {p.categoria}".lower()):
            continue
        disponible = True
        if p.tienda == "Xtralife":
            disponible = xtralife_disponible(p.id_tienda)
            if disponible is None:
                continue  # sin confirmar: esta consola no cuenta en la pasada
        salida.append({"tienda": p.tienda, "modelo": modelo, "id": p.id_tienda, "titulo": p.titulo,
                       "precio": p.precio, "url": p.url_afiliado, "imagen": p.imagen, "disponible": disponible,
                       "feed": True})
    return salida


def a_precio_de_tienda(e: dict) -> bool:
    """Stock que cuenta: las fichas que vigilamos son de la propia tienda y avisan siempre, aunque
    sea un pack con juego (el usuario quiere aviso sí o sí). En los feeds, hasta el oficial + 40 %
    para que entren los packs y no los revendedores del marketplace. Los vendedores externos del
    Marketplace, solo hasta el oficial + 15 % (8-dic-2026: un seguidor vio uno a 840 € en una con lector)."""
    if e.get("marketplace"):  # vendedor del Marketplace de la tienda: vale, pero no a precio de reventa
        return e["precio"] <= PVP[e["modelo"]] * 1.15
    return not e.get("feed") or e["precio"] <= PVP[e["modelo"]] * 1.40


def revisar(productos, fichas: list[dict], fichas_leidas=()) -> list[dict]:
    ahora = detector.ahora()
    # las entradas del formato antiguo (clave sin «tienda|id») se descartan: esa pasada solo toma nota
    estado = {k: v for k, v in detector.cargar(ESTADO, {}).items() if "|" in k and "disponible" in v}
    primera = not estado  # la primera pasada solo toma nota de lo que hay
    entradas = de_feeds(productos) + fichas
    tiendas_leidas = {p.tienda for p in productos} | set(fichas_leidas)

    avisos, vistos = [], set()
    for e in entradas:
        k = f"{e['tienda']}|{e['id']}"
        vistos.add(k)
        previo = estado.get(k) or {}
        fuera = _iso(previo.get("fuera"))
        ultimo = _iso(previo.get("aviso"))
        if e["disponible"]:
            if not previo:
                volvio = not primera  # consola nueva que aparece ya en stock
            elif e.get("feed"):
                volvio = fuera is not None and ahora - fuera >= AUSENTE_MIN
            else:
                volvio = fuera is not None  # la ficha decía «agotada» y ahora no
            if volvio and a_precio_de_tienda(e) and (ultimo is None or ahora - ultimo >= REPOSO):
                avisos.append({**e, "clave": _clave(e["tienda"], e["id"]), "url_afiliado": e["url"],
                               "cuando": ahora.isoformat()})
                ultimo = ahora
            fuera = None
        elif fuera is None:
            fuera = ahora
        estado[k] = {"tienda": e["tienda"], "modelo": e["modelo"], "titulo": e["titulo"], "precio": e["precio"],
                     "marketplace": e.get("marketplace", ""),
                     "url": e["url"], "imagen": e.get("imagen", ""), "disponible": e["disponible"],
                     "feed": bool(e.get("feed")), "visto": ahora.isoformat(),
                     "fuera": fuera.isoformat() if fuera else None, "aviso": ultimo.isoformat() if ultimo else None}

    # lo que no ha venido de una tienda que sí se ha leído: agotado desde ahora
    limite = ahora - timedelta(days=45)
    for k in list(estado):
        e = estado[k]
        if k in vistos or e["tienda"] not in tiendas_leidas:
            continue
        if e["disponible"]:
            e["disponible"], e["fuera"] = False, ahora.isoformat()
        elif _iso(e["fuera"]) and _iso(e["fuera"]) < limite:
            del estado[k]

    detector.guardar(ESTADO, estado)
    _historial(estado, ahora)
    leidas = {**detector.cargar(REVISION, {}).get("leidas", {}), **{t: ahora.isoformat() for t in tiendas_leidas}}
    detector.guardar(REVISION, {"cuando": ahora.isoformat(), "tiendas": sorted(tiendas_leidas), "leidas": leidas})
    if avisos:
        detector.guardar(PENDIENTES, detector.cargar(PENDIENTES, []) + avisos)
        detector.guardar(AVISOS, (detector.cargar(AVISOS, []) + avisos)[-200:])
        print(f"[stock] ¡vuelve el stock! {[(a['tienda'], a['modelo'], a['precio']) for a in avisos]}")
    else:
        con = sorted({(e['tienda'], e['modelo']) for e in estado.values() if e['disponible']})
        print(f"[stock] sin novedades; en stock ahora: {con or 'nada'}")
    return avisos


def _historial(estado: dict, ahora: datetime):
    hoy = ahora.astimezone(ZoneInfo(config.ZONA)).date().isoformat()
    h = detector.cargar(HISTORIAL, {})
    dia = h.setdefault(hoy, {})
    for e in estado.values():
        if e["disponible"] and a_precio_de_tienda(e):
            tiendas = set(dia.get(e["modelo"], []))
            tiendas.add(e["tienda"])
            dia[e["modelo"]] = sorted(tiendas)
    for d in sorted(h)[:-60]:
        del h[d]
    detector.guardar(HISTORIAL, h)


POSTS = config.DATOS / "stock_posts.json"  # avisos publicados en el canal, para marcarlos «AGOTADO»


def registrar_post(avisos: list[dict], post: dict):
    posts = detector.cargar(POSTS, [])
    posts.append({**post, "claves": [f"{a['tienda']}|{a['id']}" for a in avisos],
                  "cuando": avisos[0]["cuando"], "agotado": None})
    detector.guardar(POSTS, posts[-100:])


def por_agotar() -> list[dict]:
    """Posts de stock cuyo stock ya no está en ninguna de sus tiendas (comprobado después del aviso)."""
    estado = detector.cargar(ESTADO, {})
    limite = datetime.now(timezone.utc) - timedelta(days=7)
    fuera = []
    for p in detector.cargar(POSTS, []):
        if p.get("agotado") or _iso(p["cuando"]) < limite:
            continue
        es = [estado.get(k) for k in p["claves"]]
        cuando = _iso(p["cuando"])
        # agotado = ya no está a precio de tienda (la ficha puede redirigir a un revendedor «disponible» y carísimo)
        if all(e and not (e["disponible"] and a_precio_de_tienda(e)) and _iso(e["visto"]) > cuando for e in es):
            if p.get("agotado_en"):  # hora apuntada a mano (avisos de antes de guardar los posts)
                det = _iso(p["agotado_en"])
            else:  # «fuera» si es posterior al aviso; si no, la pasada que lo comprobó
                det = max(_iso(e["fuera"]) if e.get("fuera") and _iso(e["fuera"]) > cuando else _iso(e["visto"]) for e in es)
            fuera.append({**p, "detectado": det.isoformat()})
    return fuera


def marcar_agotado(post: dict, cuando: datetime):
    """Apunta la hora de agotado en el post y en sus avisos (la web la enseña en /stock-ps5/)."""
    posts = detector.cargar(POSTS, [])
    for p in posts:
        if p["msg"] == post["msg"]:
            p["agotado"] = cuando.isoformat()
    detector.guardar(POSTS, posts)
    claves = {_clave(*k.split("|", 1)) for k in post["claves"]}
    avisos = detector.cargar(AVISOS, [])
    for a in avisos:
        if a.get("clave") in claves and a.get("cuando") == post["cuando"]:
            a["agotado"] = cuando.isoformat()
    detector.guardar(AVISOS, avisos)


def registro(dias: int = 7) -> list[dict]:
    """Para /stock-ps5/: cada aviso de los últimos días con su hora de agotado, lo más nuevo primero."""
    limite = datetime.now(timezone.utc) - timedelta(days=dias)
    lista = [a for a in detector.cargar(AVISOS, []) if _iso(a["cuando"]) > limite]
    return sorted(lista, key=lambda a: a["cuando"], reverse=True)[:15]


def recientes(horas: int = 48) -> list[dict]:
    """Para la web (datos/stock.json): lo que el Worker manda por privado."""
    limite = datetime.now(timezone.utc) - timedelta(hours=horas)
    campos = ("clave", "modelo", "tienda", "titulo", "precio", "url_afiliado", "cuando", "agotado")
    return [{k: a.get(k) for k in campos} for a in detector.cargar(AVISOS, []) if _iso(a["cuando"]) > limite]


def resumen_web() -> dict:
    """Lo que necesita la página /stock-ps5/: por modelo, la mejor oferta de cada tienda; y el historial."""
    rev = detector.cargar(REVISION, {})
    limite = detector.ahora() - SIN_LEER

    def al_dia(e):   # de una tienda que no se consigue leer no se dice ni «agotada» ni «en stock»
        return (_iso(rev.get("leidas", {}).get(e.get("tienda")) if e.get("feed") else e.get("visto")) or
                (detector.ahora() if e.get("feed") else limite)) > limite

    estado = {k: e for k, e in detector.cargar(ESTADO, {}).items() if al_dia(e)}
    por_modelo = {m: {} for m in MODELOS}
    for e in estado.values():
        if e.get("modelo") not in por_modelo or "disponible" not in e or e["precio"] > PVP[e["modelo"]] * 1.6:
            continue
        actual = por_modelo[e["modelo"]].get(e["tienda"])
        mejor = (not e["disponible"], e["precio"])
        if actual is None or mejor < (not actual["disponible"], actual["precio"]):
            por_modelo[e["modelo"]][e["tienda"]] = e
    filas = {m: sorted(t.values(), key=lambda e: (not (e["disponible"] and a_precio_de_tienda(e)),
                                                   config.rango_tienda(e["tienda"]), e["precio"]))
             for m, t in por_modelo.items()}
    h = detector.cargar(HISTORIAL, {})
    dias = sorted(h)[-30:]
    # días (no modelos) con alguna PS5 en stock en cada tienda
    dias_tienda = {}
    for d in dias:
        for t in {t for tiendas in h[d].values() for t in tiendas}:
            dias_tienda[t] = dias_tienda.get(t, 0) + 1
    ultima = {}
    for d in dias:
        for t in {t for tiendas in h[d].values() for t in tiendas}:
            ultima[t] = d
    return {"filas": filas, "dias": len(dias), "dias_tienda": dias_tienda, "ultima": ultima,
            "revision": {**rev, "tiendas": sorted({e["tienda"] for t in por_modelo.values() for e in t.values()})}}


# ── Segunda mano (Wallapop) ──────────────────────────────────────────────────────────────
WALLAPOP = config.DATOS / "stock_wallapop.json"                  # anuncios a buen precio vistos y precio de mercado
WALLAPOP_PENDIENTES = config.DATOS / "stock_wallapop_pendientes.json"  # aún sin publicar en el canal


def segunda_mano(buenas: list[dict], mercado: dict) -> list[dict]:
    """Guarda las PS5 de segunda mano a buen precio; las que no se habían visto van al canal
    (la primera pasada solo toma nota). La web enseña las de las últimas 48 h."""
    ahora = detector.ahora()
    previo = detector.cargar(WALLAPOP, {})
    vistos = previo.get("anuncios", {})
    primera = "anuncios" not in previo
    nuevas = []
    for b in buenas:
        if b["id"] not in vistos:
            vistos[b["id"]] = {**b, "detectado": ahora.isoformat()}
            if not primera:
                nuevas.append(vistos[b["id"]])
    from motor.fuentes.wallapop import modelo, sigue_disponible
    limite = ahora - timedelta(days=7)
    # fuera también los que el filtro de ahora ya no da por consola (VR2, juegos, «cambio por PS5»…)
    vistos = {k: v for k, v in vistos.items() if _iso(v["detectado"]) > limite and modelo(v["titulo"])}
    # los de las últimas 48 h se vuelven a mirar: si se ha reservado, vendido o subido de precio, fuera
    reciente = ahora - timedelta(hours=48)
    for v in vistos.values():
        if not v.get("fuera") and _iso(v["detectado"]) > reciente and sigue_disponible(v) is False:
            v["fuera"] = ahora.isoformat()
            print(f"[wallapop] ya no está (reservada, vendida o más cara): {v['modelo']} {v['precio']}")
    detector.guardar(WALLAPOP, {"cuando": ahora.isoformat(), "mercado": mercado or previo.get("mercado", {}),
                                "anuncios": vistos})
    if nuevas:
        detector.guardar(WALLAPOP_PENDIENTES, detector.cargar(WALLAPOP_PENDIENTES, []) + nuevas)
        print(f"[wallapop] nuevas a buen precio: {[(n['modelo'], n['precio']) for n in nuevas]}")
    return nuevas


def segunda_mano_web(horas: int = 48) -> dict:
    d = detector.cargar(WALLAPOP, {})
    limite = datetime.now(timezone.utc) - timedelta(hours=horas)
    anuncios = sorted((a for a in d.get("anuncios", {}).values() if _iso(a["detectado"]) > limite and not a.get("fuera")),
                      key=lambda a: a["detectado"], reverse=True)
    return {"cuando": d.get("cuando"), "mercado": d.get("mercado", {}), "anuncios": anuncios[:12]}
