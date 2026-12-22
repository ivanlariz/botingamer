"""Stock de PS5 leyendo la ficha de cada modelo en las tiendas sin feed que dejan leerla.

Solo para el aviso y la página de stock (motor/stock.py), no para chollos. El usuario quiere
que el stock de PS5 se lea aunque la tienda ponga trabas anti-bot: las fichas se piden con
curl_cffi imitando a Chrome (cabeceras y huella TLS), y si no está instalado, con requests.
Si aun así la tienda bloquea, esa tienda no cuenta en la pasada.
"""
import html as H
import json
import os
import re

import requests

from motor import config

try:
    from curl_cffi import requests as cffi
except ImportError:  # sin curl_cffi se usa requests normal
    cffi = None

NAVEGADOR = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
                           "Chrome/131.0 Safari/537.36",
             "Accept-Language": "es-ES,es;q=0.9",
             "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"}

# Proxy residencial (secreto PROXY_URL, http://usuario:clave@host:puerto): solo para las tiendas que
# bloquean las IP de GitHub. Las demás van directas para no gastar tráfico de pago.
# Del secreto se saca solo usuario:clave@host:puerto, se pegue como se pegue: la línea de «Copiar»,
# con http:// o el ejemplo entero de DataImpulse (curl -x "http://…" https://api.ipify.org/)
_p = re.search(r"([^\s\"'/]+:[^\s\"'@/]+@[\w.-]+:\d+)", os.environ.get("PROXY_URL", ""))
PROXY = "http://" + _p.group(1) if _p and config.USAR_PROXY else ""
# (el país, España, va en el propio usuario: «__cr.es», tal como lo da DataImpulse)
HUELLAS = ["chrome", "safari", "edge"]   # si una tienda da 403, se reintenta imitando otro navegador
CON_PROXY = {"TodoConsolas", "PcComponentes", "Coolmod", "Amazon", "Carrefour", "MediaMarkt"}


def motivo(e: Exception) -> str:
    """Tipo de fallo y código de curl o del proxy (407 = clave o saldo), nunca el texto: podría llevar la clave."""
    t = str(e)
    n = re.search(r"curl: \((\d+)\)", t)
    h = re.search(r"response (\d{3})", t)
    return type(e).__name__ + (f" curl {n.group(1)}" if n else "") + (f" HTTP {h.group(1)}" if h else "")


DIGITAL, LECTOR, PRO = "PS5 Digital", "PS5 con lector", "PS5 Pro"
MODELOS = [DIGITAL, LECTOR, PRO]
PVP = {DIGITAL: 599.99, LECTOR: 649.99, PRO: 899.99}   # precio oficial de Sony en España (dic-2026)

# (tienda, modelo, ficha)
FICHAS = [
    ("GAME", DIGITAL, "https://www.game.es/consola-playstation-5-digital-chassis-e-aon/269173"),
    # 14-dic-2026: la ficha de la chassis E con lector (269172) da 404; GAME vende ahora la chassis D
    ("GAME", LECTOR, "https://www.game.es/consola-playstation-5-chassis-d-aon/269179"),
    ("GAME", DIGITAL, "https://www.game.es/consola-playstation-5-digital-chassis-c-aon/269176"),
    ("GAME", PRO, "https://www.game.es/consola-playstation-5-modelo-pro-chassis-d-aon/268898"),
    ("GAME", PRO, "https://www.game.es/playstation-5-modelo-pro/236300"),
    ("PlayStation Direct", DIGITAL, "https://www.playstation.com/es-es/ps5/digital-edition-825-gb/product/PSD001-PSDE01916_79-PS5DIGITALKKBAEE/"),
    ("PlayStation Direct", LECTOR, "https://www.playstation.com/es-es/ps5/1-tb-disc/product/PSD001-PSDE01929_59-PS5CONSOLEHB2OYE/"),
    ("PlayStation Direct", PRO, "https://www.playstation.com/es-es/ps5/ps5-pro/buy-now/product/PSD001-PSDE01942_39-PS5PROCHASASIRSE/"),
    ("TodoConsolas", DIGITAL, "https://www.todoconsolas.com/index.php?controller=product&id_product=181546"),
    ("TodoConsolas", LECTOR, "https://www.todoconsolas.com/index.php?controller=product&id_product=188929"),
    ("PcComponentes", DIGITAL, "https://www.pccomponentes.com/sony-playstation-5-slim-digital-chasis-e"),
    ("PcComponentes", LECTOR, "https://www.pccomponentes.com/sony-playstation-5-slim-chasis-e"),
    ("PcComponentes", PRO, "https://www.pccomponentes.com/sony-playstation-5-pro"),
    ("Coolmod", DIGITAL, "https://www.coolmod.com/sony-playstation-5-slim-digital/"),
    ("Coolmod", PRO, "https://www.coolmod.com/sony-playstation-5-pro/"),
    ("Amazon", DIGITAL, "https://www.amazon.es/dp/B0FN7ZG39D"),
    ("Amazon", LECTOR, "https://www.amazon.es/dp/B0CLT54ZNZ"),
    ("Amazon", PRO, "https://www.amazon.es/dp/B0DHSV68YZ"),
    ("El Corte Inglés", DIGITAL, "https://www.elcorteingles.es/videojuegos/A200069099-consola-playstation-5-digital/"),
    ("El Corte Inglés", LECTOR, "https://www.elcorteingles.es/videojuegos/A200069098-consola-playstation-5-chasis-e-1tb/"),
    ("El Corte Inglés", PRO, "https://www.elcorteingles.es/videojuegos/A200071568-consola-playstation-5-pro/"),
    # Carrefour solo vende él mismo la PS5 en pack (la Pro suelta es de revendedores del marketplace)
    ("Carrefour", DIGITAL, "https://www.carrefour.es/consola-playstation-5-digital-825gb-e-con-grand-theft-auto-vi-edicion-estandar-codigo-en-caja/VLOT-35005806/p"),
    ("Carrefour", LECTOR, "https://www.carrefour.es/consola-playstation-5-estandar-e-1tb-2-mando-dualsense-blanco/VC4A-32254502/p"),
    # packs (consola + juego o 2.º mando): es donde más sale el stock (fichas de ofertasjuegos.es, dic-2026)
    ("Carrefour", DIGITAL, "https://www.carrefour.es/consola-playstation-5-digital-825gb-2-mando-dualsense-blanco-grand-theft-auto-vi/VLOT-35195714/p"),
    ("El Corte Inglés", DIGITAL, "https://www.elcorteingles.es/videojuegos/A200225263-playstation-5-digital-2-mandos-dualsense/"),
    ("GAME", LECTOR, "https://www.game.es/consola-playstation-5-chassis-d-aon-marvel-lobezno-marvels-spider-man-2/269534"),
    ("PlayStation Direct", LECTOR, "https://www.playstation.com/es-es/ps5/ghost-of-yotei-limited-edition-bundle-black/product/playstation-5-console-model-group-slim/"),
    # MediaMarkt directo: su feed de TradeDoubler va con horas de retraso y las reposiciones duran minutos
    ("MediaMarkt", DIGITAL, "https://www.mediamarkt.es/es/product/_consola-sony-ps5-slim-digital-edition-825-gb-ssd-4k-1-mando-chasis-e-blanco-1605666.html"),
    ("MediaMarkt", DIGITAL, "https://www.mediamarkt.es/es/product/_consola-sony-ps5-slim-digital-edition-825-gb-ssd-4k-2-mandos-dualsense-chasis-e-blanco-1608844.html"),
    ("MediaMarkt", LECTOR, "https://www.mediamarkt.es/es/product/_consola-ardistel-ps5tm-slim-standard-1-tb-ssd-4k-1-mando-chasis-e-blanco-marvel-lobezno-marvels-spider-man-2-1678222.html"),
    ("MediaMarkt", LECTOR, "https://www.mediamarkt.es/es/product/_consola-ardistel-ps5tm-slim-standard-1tb-ssd-4k-1-mando-chasis-e-blanco-juego-en-disco-the-blood-of-dawnwalker-juego-en-disco-ghost-of-yotei-1678224.html"),
]
AMAZON_TAG = "botingamer-21"
AMAZON_ES = "A1AT7YVPFBWXBL"   # vendedor Amazon.es: solo cuenta lo que vende Amazon, no revendedores



def modelo_de(titulo: str) -> str | None:
    """PS5 Digital / con lector / Pro a partir del título (None si no es una PS5)."""
    t = titulo.lower()
    if not re.search(r"playstation\W{0,3}5|\bps5\b", t):
        return None
    if re.search(r"\bpro\b", t):
        return PRO
    return DIGITAL if "digital" in t else LECTOR


def _precio(v) -> float | None:
    try:
        s = str(v).replace("€", "").strip()
        if "," in s:
            s = s.replace(".", "").replace(",", ".")
        return float(s)
    except (TypeError, ValueError):
        return None


def _amazon(texto: str) -> dict | None:
    """Ficha de Amazon: disponible solo si la vende y envía Amazon.es (con «En stock» y precio)."""
    titulo = re.search(r'id="productTitle"[^>]*>\s*([^<]+?)\s*<', texto)
    if not titulo:
        return None
    precio = re.search(r'priceToPay[^>]*>\s*([\d.]+,\d{2})', texto) or re.search(
        r'id="corePrice_feature_div".*?class="a-offscreen">([\d.]+,\d{2})', texto, re.S)
    disp = re.search(r'id="availability"[^>]*>(.{0,600})', texto, re.S)
    img = re.search(r'"hiRes":"(https://[^"]+)"', texto)
    disponible = bool(precio and disp and re.search(r"En stock|Quedan", disp.group(1))
                      and f'"merchantId":"{AMAZON_ES}"' in texto and "buybox-see-all-buying-choices" not in texto)
    return {"titulo": H.unescape(titulo.group(1)), "precio": _precio(precio.group(1)) if precio else None,
            "disponible": disponible, "imagen": img.group(1) if img else ""}


def _ficha(texto: str) -> dict | None:
    """Nombre, precio y disponibilidad de una ficha de producto (JSON-LD o microdatos)."""
    if 'id="productTitle"' in texto and "amazon" in texto[:5000].lower():
        return _amazon(texto)
    info = None
    for bloque in re.findall(r'<script[^>]*application/ld\+json[^>]*>(.*?)</script>', texto, re.S):
        try:
            j = json.loads(bloque)
        except ValueError:
            continue
        nodos = j if isinstance(j, list) else (j.get("@graph") or [j]) if isinstance(j, dict) else []
        for n in nodos:
            if isinstance(n, dict) and n.get("@type") == "BuyAction":  # MediaMarkt mete el producto dentro
                n = n.get("object") or {}
            if isinstance(n, dict) and n.get("@type") == "Product" and n.get("offers"):
                o = n["offers"]
                o = o[0] if isinstance(o, list) else o
                img = n.get("image")
                vendedor = str((o.get("seller") or {}).get("name") or "") if isinstance(o.get("seller"), dict) else ""
                # MediaMarkt a veces da la oferta de un vendedor de su Marketplace: cuenta, pero se marca
                de_otro = bool(vendedor) and "mediamarkt" in texto[:20000].lower() and "mediamarkt" not in vendedor.lower()
                info = {"titulo": n.get("name") or "", "precio": _precio(o.get("price") or o.get("lowPrice")),
                        "disponible": "InStock" in str(o.get("availability")),
                        "marketplace": vendedor if de_otro else "",
                        "imagen": img[0] if isinstance(img, list) else (img if isinstance(img, str) else "")}
                break
        if info:
            break
    if info is None:  # microdatos (PrestaShop: TodoConsolas)
        disp = re.search(r'itemprop="availability"\s+(?:href|content)="([^"]+)"', texto)
        if not disp:
            return None
        precio = re.search(r'itemprop="price"\s+content="([\d.,]+)"', texto)
        titulo = re.search(r'<h1[^>]*>(.*?)</h1>', texto, re.S)
        img = re.search(r'<meta property="og:image" content="([^"]+)"', texto)
        info = {"titulo": re.sub(r"<[^>]+>", "", titulo.group(1)).strip() if titulo else "",
                "precio": _precio(precio.group(1)) if precio else None,
                "disponible": "InStock" in disp.group(1), "imagen": img.group(1) if img else ""}
    # PlayStation Direct marca InStock aunque no se pueda comprar: manda el botón
    boton = re.search(r'data-qa="mfeCtaMain#offer0#finalPrice"[^>]*>([^<]+)<', texto)
    if boton and "€" not in boton.group(1):
        info["disponible"] = False
    # Coolmod marca InStock en el JSON-LD aunque la ficha diga «Artículo no disponible»
    if re.search(r"Disponibilidad\s*(?:<[^>]+>\s*)*Artículo no disponible", texto):
        info["disponible"] = False
    # Carrefour también marca InStock en el JSON-LD con el botón en «Agotado temporalmente»
    if re.search(r"add-to-cart-button__button--sold-out|buybox__add-to-cart-button--not-available", texto):
        info["disponible"] = False
    info["titulo"] = re.sub(r"\s*[®™]\s*", " ", H.unescape(info["titulo"])).strip()
    return info


resumen: dict[str, str] = {}   # tienda -> cómo ha ido (datos/stock_tiendas.json)
leidas: set[str] = set()       # tiendas con alguna ficha leída en esta pasada


def leer() -> list[dict]:
    """Una entrada por ficha leída: tienda, modelo, id, titulo, precio, url, imagen, disponible."""
    catalogo = []
    resumen.clear()
    leidas.clear()
    sesion = cffi.Session(impersonate="chrome") if cffi else None
    for tienda, modelo, url in FICHAS:
        proxies = {"http": PROXY, "https": PROXY} if PROXY and tienda in CON_PROXY else None
        try:
            if sesion:
                for huella in HUELLAS:
                    r = sesion.get(url, headers={"Accept-Language": "es-ES,es;q=0.9"}, timeout=40,
                                   proxies=proxies, impersonate=huella)
                    if r.status_code != 403 or not proxies:
                        break
                    trozo = re.sub(r"<[^>]+>|\s+", " ", r.text[:400])[:160]
                    print(f"[stock_web] {tienda} {modelo}: 403 como {huella} (server={r.headers.get('server')}, "
                          f"cf-mitigated={r.headers.get('cf-mitigated')}) {trozo}")
            else:
                r = requests.get(url, headers=NAVEGADOR, timeout=40, proxies=proxies)
            r.encoding = "utf-8"
        except Exception as e:  # requests o curl_cffi: sin respuesta
            resumen.setdefault(tienda, f"sin respuesta ({motivo(e)})")
            continue
        if r.status_code != 200 or len(r.text) < 20000:
            resumen.setdefault(tienda, f"no deja leer (HTTP {r.status_code})")
            print(f"[stock_web] {tienda} {modelo}: HTTP {r.status_code}")
            continue
        info = _ficha(r.text)
        if info and not info["precio"] and tienda == "Amazon":
            info["precio"] = PVP[modelo]  # agotada en Amazon: sin precio, se apunta el oficial
        if not info or not info["precio"]:
            resumen.setdefault(tienda, "ficha cambiada")
            print(f"[stock_web] {tienda} {modelo}: no entiendo la ficha")
            continue
        leidas.add(tienda)
        estado = "EN STOCK" if info["disponible"] else "agotada"
        previo = resumen.get(tienda, "")
        resumen[tienda] = (previo + " · " if previo.startswith("ok") else "ok · ") + f"{modelo}: {estado}"
        print(f"[stock_web] {tienda} {modelo}: {estado} a {info['precio']}€")
        if tienda == "Amazon":
            enlace = f"{url}?tag={AMAZON_TAG}"
        else:  # MediaMarkt, Xtralife… por TradeDoubler; GAME y cía. cuando Awin las apruebe
            from motor.blog import enlace_afiliado
            enlace = enlace_afiliado(url)[0]
        catalogo.append({"tienda": tienda, "modelo": modelo, "id": url, "url": enlace, **info})
    return catalogo
