"""Chollos publicados a mano con /amazon y /ali en el bot (Cloudflare Worker).

Sin API no se pueden leer precios de Amazon (hasta tener la Creators API) ni de
AliExpress (hasta que aprueben la Affiliates API), así que la web muestra lo que
el equipo publica con el bot. El Worker los guarda 3 días y los sirve en
/manuales.json. Los marcados «pendiente» aún no han salido en Telegram: los
publica el motor con su tarjeta (main.preparar); al resto no los vuelve a mandar.
"""
import re

import requests

from motor import config
from motor.fuentes.tradedoubler import PLAT_TITULO
from motor.modelo import Producto


# (Producto, cuando) de los que el bot ha dejado para que el motor los publique con tarjeta
pendientes: list[tuple[Producto, str]] = []

NAVEGADOR = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
                           "Chrome/131.0 Safari/537.36", "Accept-Language": "es-ES,es;q=0.9"}


def imagen(p: Producto) -> str:
    """Foto del producto para la tarjeta, sacada de su página (sin API). Vacío si no se puede."""
    try:
        if p.tienda == "Amazon":
            asin = p.id_tienda
            try:
                html = requests.get(f"https://www.amazon.es/dp/{asin}", headers=NAVEGADOR, timeout=20).text
                m = re.search(r'data-old-hires="(https://[^"]+)"', html) or re.search(r'"hiRes":"(https://[^"]+)"', html)
                if m:
                    return m.group(1)
            except requests.RequestException:
                pass
            # foto principal por ASIN (si no la tiene, Amazon devuelve un gif de 43 bytes)
            url = f"https://m.media-amazon.com/images/P/{asin}.01._SCLZZZZZZZ_.jpg"
            return url if len(requests.get(url, headers=NAVEGADOR, timeout=20).content) > 1000 else ""
        html = requests.get(p.url_afiliado, headers=NAVEGADOR, timeout=20).text  # sigue las redirecciones
        m = (re.search(r'property="og:image"\s+content="([^"]+)"', html)
             or re.search(r'content="([^"]+)"\s+property="og:image"', html))
        return m.group(1) if m else ""
    except Exception as e:
        print(f"[manuales] sin foto de {p.id_tienda}: {type(e).__name__}")
        return ""


FOTOS = config.DATOS / "manuales_fotos.json"  # id -> [foto, día del último intento]


def _con_foto(productos: list[Producto]):
    """Foto para la ficha de la web y la tarjeta; se busca una vez (o una vez al día si no hubo suerte)."""
    from datetime import date
    from motor import detector
    fotos, hoy, cambio = detector.cargar(FOTOS, {}), date.today().isoformat(), False
    for p in productos:
        if p.imagen:
            continue
        foto, dia = fotos.get(p.id_tienda, ["", ""])
        if not foto and dia != hoy:
            foto, cambio = imagen(p), True
            fotos[p.id_tienda] = [foto, hoy]
        p.imagen = foto
    if cambio:
        detector.guardar(FOTOS, fotos)


PROPUESTOS = config.DATOS / "propuestos.json"
PROPUESTOS_DIAS = 3


def _propuestos() -> list[Producto]:
    """Chollos de Amazon/AliExpress buscados a mano (semiautomático, hasta tener las API) y guardados en
    datos/propuestos.json con nuestro enlace de afiliado y la hora a la que deben salir («salir»).
    Salen como si se hubieran mandado con /amazon o /ali: con tarjeta en el canal y 3 días en la web."""
    from datetime import datetime, timedelta, timezone
    from motor import detector
    ahora = datetime.now(timezone.utc)
    productos = []
    for a in detector.cargar(PROPUESTOS, []):
        salir = datetime.fromisoformat(a["salir"])
        if salir > ahora or ahora - salir > timedelta(days=PROPUESTOS_DIAS):
            continue
        p = Producto(
            tienda=a["tienda"], id_tienda=a["id"], titulo=a["titulo"], precio=float(a["precio"]),
            precio_antes=float(a["antes"]) if a.get("antes") else None, url_afiliado=a["url"],
            plataforma=next((pl for pl, rx in PLAT_TITULO if rx.search(a["titulo"])), ""),
            cupon=a.get("cupon") or "", manual=True, envio_espana=bool(a.get("envio_espana")),
        )
        if a.get("imagen"):
            p.imagen = a["imagen"]
        productos.append(p)
        pendientes.append((p, a["salir"]))   # manuales_pendientes descarta los que ya salieron
    return productos


def leer() -> list[Producto]:
    pendientes.clear()
    r = requests.get(f"{config.BOT_URL}/manuales.json", timeout=30)
    r.raise_for_status()
    productos = []
    for a in r.json():
        titulo = (a.get("titulo") or "").strip()
        if not titulo or not a.get("precio") or not a.get("url"):
            continue
        p = Producto(
            tienda=a.get("tienda") or "Amazon",
            id_tienda=a["id"],
            titulo=titulo,
            precio=float(a["precio"]),
            precio_antes=float(a["antes"]) if a.get("antes") else None,
            url_afiliado=a["url"],
            plataforma=next((pl for pl, rx in PLAT_TITULO if rx.search(titulo)), ""),
            cupon=a.get("cupon") or "",
            manual=True,
        )
        productos.append(p)
        if a.get("pendiente"):
            pendientes.append((p, a.get("cuando") or ""))
    productos += _propuestos()
    _con_foto(productos)
    print(f"[manuales] {len(productos)} publicados a mano, {len(pendientes)} pendientes de salir en Telegram")
    return productos
