"""Productos de otras tiendas en RetrodelNorte (WooCommerce, petición 22-dic-2026): precio y stock al día.

No escribe en la tienda ni tiene claves suyas: deja datos/externos_precios.json (público en GitHub) y el
mu-plugin rdn-externos.php de RetrodelNorte lo lee cada hora y actualiza sus productos «external» por SKU.
Qué productos: datos/externos.json = [{"sku", "tienda", "id"}].
  - Wakkap y Xtralife: de los catálogos que el motor ya lee en cada pasada.
  - TodoConsolas: de su catálogo (motor/fuentes/todoconsolas.py, cada 6 h) y, entre medias, abriendo fichas de
    una en una, porque casi todo son unidades sueltas y su web corta (429) si se pide mucho seguido.
  - AliExpress: detalle de esos productos por la API, cada 3 h.
  - eBay: cada anuncio por la API oficial, cada 3 h. Son piezas únicas: vendido o retirado = fuera.
Un catálogo que llega vacío o a medias no toca nada: se quedan los últimos datos buenos.
"""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta

import requests

from motor import config, detector, segunda
from motor.fuentes import aliexpress, awin, todoconsolas

LISTA = config.DATOS / "externos.json"
SALIDA = config.DATOS / "externos_precios.json"
ALTA = config.DATOS / "externos_alta.json"   # segunda mano retro de TodoConsolas entre la que elegir qué dar de alta
ALTA_POR_PLATAFORMA = 90
WEB = "https://retrodelnorte.com"
MINIMO = {"TodoConsolas": 10000, "Wakkap": 5000, "Xtralife": 1000}   # menos filas = catálogo a medias
HORAS_FICHA, FICHAS_POR_PASADA = 4, 2
HORAS_ALI, FALTAS_ALI = 3, 3   # AliExpress a veces no devuelve un producto que sigue: hacen falta 3 seguidas


HORAS_EBAY = 3
EBAY = "https://api.ebay.com"


def _hace(iso, horas) -> bool:
    return not iso or detector.ahora() - datetime.fromisoformat(iso) > timedelta(hours=horas)


def _catalogos(leidos, tc_visto: float = 0) -> dict[str, dict]:
    """tienda -> {id: (precio, en stock, enlace o None)}, solo de los catálogos leídos enteros ahora
    (el de TodoConsolas, solo si es una copia que aún no se ha mirado: una ficha abierta después manda más)."""
    tc = todoconsolas.filas()
    tc = tc if todoconsolas.cuando() != tc_visto else []
    out = {}
    for tienda, filas in (("TodoConsolas", tc), ("Wakkap", awin.FILAS.get("Wakkap") or [])):
        if len(filas) >= MINIMO[tienda]:
            out[tienda] = {f["merchant_product_id"]: (awin._num(f["search_price"]),
                                                      str(f.get("in_stock", "")).strip().lower() not in ("0", "false", "no", "")
                                                      and f.get("pre_order") != "1",
                                                      f["aw_deep_link"], f.get("merchant_deep_link")) for f in filas}
    xt = {str(p.id_tienda): (p.precio, True, None, None) for p in leidos or [] if p.tienda == "Xtralife"}
    if len(xt) >= MINIMO["Xtralife"]:
        out["Xtralife"] = xt
    return out


def _aliexpress(ids: list[str]) -> dict[str, float]:
    d = aliexpress._llamar("aliexpress.affiliate.productdetail.get", product_ids=",".join(ids), country="ES",
                           target_currency="EUR", target_language="ES", tracking_id=config.ALIEXPRESS_TRACKING_ID)
    r = (d.get("aliexpress_affiliate_productdetail_get_response") or {}).get("resp_result") or {}
    productos = ((r.get("result") or {}).get("products") or {}).get("product") or []
    if not productos:   # sin esto no se sabría por qué: la API contesta 200 también en los errores
        e = d.get("error_response") or {}
        print(f"[externos] AliExpress sin productos: {e.get('code') or r.get('resp_code')} {str(e.get('msg') or r.get('resp_msg'))[:90]}")
    return {str(p.get("product_id")): aliexpress._num(p.get("target_sale_price") or p.get("sale_price")) for p in productos}


def _ebay(ids: list[str]) -> dict[str, tuple]:
    """id -> (precio o None, a la venta). Lo que no se ha podido saber no sale: se queda como estaba."""
    r = requests.post(f"{EBAY}/identity/v1/oauth2/token", auth=(config.EBAY_APP_ID, config.EBAY_CERT_ID), timeout=30,
                      data={"grant_type": "client_credentials", "scope": f"{EBAY}/oauth/api_scope"})
    r.raise_for_status()
    cab = {"Authorization": "Bearer " + r.json()["access_token"], "X-EBAY-C-MARKETPLACE-ID": "EBAY_ES"}

    def uno(i):
        try:
            r = requests.get(f"{EBAY}/buy/browse/v1/item/v1%7C{i}%7C0", headers=cab, timeout=30)
            d = r.json()
        except (requests.RequestException, ValueError):
            return i, None
        if r.status_code == 404:   # 11001: el anuncio ya no existe; cualquier otro 404 no dice nada
            return i, (None, False) if any(e.get("errorId") == 11001 for e in d.get("errors") or []) else None
        if r.status_code != 200 or d.get("price", {}).get("currency") != "EUR":
            return i, None
        fin = d.get("itemEndDate")
        acabado = bool(fin) and datetime.fromisoformat(fin.replace("Z", "+00:00")) <= detector.ahora()
        disp = (d.get("estimatedAvailabilities") or [{}])[0].get("estimatedAvailabilityStatus")
        return i, (aliexpress._num(d["price"].get("value")),
                   not acabado and disp != "OUT_OF_STOCK" and "FIXED_PRICE" in (d.get("buyingOptions") or []))

    with ThreadPoolExecutor(5) as ex:
        return {i: v for i, v in ex.map(uno, ids) if v}


def candidatos() -> None:
    """Una vez por catálogo: usados y reacondicionados retro en stock, repartidos por plataforma (petición 26-dic-2026).
    Todas las consolas y, de juegos y accesorios, los de más valor de cada máquina: lo barato no compensa ficha."""
    filas = todoconsolas.filas()
    if len(filas) < MINIMO["TodoConsolas"] or detector.cargar(ALTA, {}).get("tc") == todoconsolas.cuando():
        return
    grupos: dict[tuple, list] = {}
    for f in filas:
        precio = awin._num(f["search_price"])
        if f["condition"] not in ("used", "refurbished") or f["in_stock"] != "1" or f.get("pre_order") == "1" \
                or f["merchant_category"] not in segunda.CATEGORIAS or not segunda.RETRO.search(f["product_type"] or "") \
                or segunda.NO_VALE.search(f["product_name"]) or not f["merchant_image_url"] or not f["aw_deep_link"] \
                or not precio or precio < 8:
            continue
        nombre, edicion = segunda._limpio(f["product_name"])
        grupos.setdefault((f["product_type"], f["merchant_category"]), []).append(
            {"id": f["merchant_product_id"], "nombre": nombre, "edicion": edicion, "precio": precio, "estado": f["condition"],
             "tipo": f["product_type"], "categoria": f["merchant_category"], "url": f["aw_deep_link"],
             "imagen": f["merchant_image_url"], "ean": todoconsolas.ean(f)})
    elegidos = []
    for (_, cat), g in grupos.items():
        g.sort(key=lambda x: -x["precio"])
        elegidos += g if cat == "Consola" else g[: ALTA_POR_PLATAFORMA * (4 if "Retro" in g[0]["tipo"] else 1)]
    detector.guardar(ALTA, {"tc": todoconsolas.cuando(), "productos": elegidos})
    print(f"[externos] {len(elegidos)} candidatos de TodoConsolas para dar de alta")


def revisar(leidos=None) -> None:
    try:
        candidatos()
    except Exception as e:
        print(f"[externos] candidatos falló: {type(e).__name__}")
    lista = detector.cargar(LISTA, [])
    if not lista:
        return
    ahora = detector.ahora().isoformat()
    datos = detector.cargar(SALIDA, {})
    prods = {x["sku"]: datos.get("productos", {}).get(x["sku"], {}) for x in lista}
    cat = _catalogos(leidos, datos.get("tc", 0))
    if "TodoConsolas" in cat:
        datos["tc"] = todoconsolas.cuando()
    for x in lista:
        p, c = prods[x["sku"]], cat.get(x["tienda"])
        if c is None:
            continue
        precio, stock, url, ficha = c.get(x["id"], (None, False, None, None))
        p.update(catalogo=bool(stock and precio), visto=ahora)
        if precio:
            p["precio"] = precio
        if url:
            p["url"] = url
        if ficha:
            p["ficha"] = ficha

    # TodoConsolas: las fichas que llevan más tiempo sin mirarse
    turno = sorted((prods[x["sku"]] for x in lista if x["tienda"] == "TodoConsolas" and prods[x["sku"]].get("ficha")
                    and prods[x["sku"]].get("catalogo")), key=lambda p: p.get("mirada") or "")
    for p in [p for p in turno if _hace(p.get("mirada"), HORAS_FICHA)][:FICHAS_POR_PASADA]:
        try:
            f = segunda.ficha(p["ficha"])
        except Exception as e:
            print(f"[externos] ficha falló: {type(e).__name__}")
            break
        p["mirada"] = ahora          # aunque no conteste: así no se atasca siempre en la misma
        if f:
            p["vendido"], p["visto"] = f["vendido"], ahora

    ali = [x for x in lista if x["tienda"] == "AliExpress"]
    if ali and config.ALIEXPRESS_APP_KEY and _hace(datos.get("ali"), HORAS_ALI):
        try:
            precios = _aliexpress([x["id"] for x in ali])
            if precios:
                datos["ali"] = ahora
                for x in ali:
                    p, precio = prods[x["sku"]], precios.get(x["id"])
                    p["faltas"] = 0 if precio else p.get("faltas", 0) + 1
                    if precio:
                        p["precio"] = precio
                    p.update(catalogo=p["faltas"] < FALTAS_ALI, visto=ahora)
        except Exception as e:
            print(f"[externos] AliExpress falló: {type(e).__name__}")

    eb = [x for x in lista if x["tienda"] == "eBay"]
    if eb and config.EBAY_APP_ID and config.EBAY_CERT_ID and _hace(datos.get("ebay"), HORAS_EBAY):
        try:
            visto = _ebay([x["id"] for x in eb])
            if visto:
                datos["ebay"] = ahora
            for x in eb:
                if x["id"] in visto:
                    p, (precio, venta) = prods[x["sku"]], visto[x["id"]]
                    if precio:
                        p["precio"] = precio
                    p.update(catalogo=venta, visto=ahora)
            print(f"[externos] eBay: {len(visto)}/{len(eb)} anuncios leídos")
        except Exception as e:
            print(f"[externos] eBay falló: {type(e).__name__}")

    for p in prods.values():
        if "catalogo" in p:
            p["stock"] = bool(p["catalogo"] and not p.get("vendido"))
    datos.update(generado=ahora, productos=prods)
    if _hace(datos.get("ping"), 1):   # la tienda aún no tiene visitas que despierten su cron
        try:
            requests.get(f"{WEB}/wp-cron.php?doing_wp_cron", timeout=20)
            datos["ping"] = ahora
        except requests.RequestException as e:
            print(f"[externos] la tienda no contesta: {type(e).__name__}")
    detector.guardar(SALIDA, datos)
    con = [p for p in prods.values() if "stock" in p]
    print(f"[externos] {len(con)}/{len(prods)} con datos, {sum(p['stock'] for p in con)} a la venta; "
          f"catálogos leídos: {sorted(cat)}")
