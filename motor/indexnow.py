"""IndexNow: avisa a Bing (y a Yandex, Seznam…) de páginas nuevas en cuanto se publican.

La clave es pública por diseño: Bing la comprueba leyendo /<clave>.txt en la web
(el fichero está en estatico/). Google no usa IndexNow; para él está el sitemap.
"""
import requests

from motor import config

CLAVE = "0b7f89236ed204c50ae8f54eab769d4d"


def avisar(rutas: list[str]) -> None:
    urls = sorted({config.DOMINIO + r for r in rutas if r})
    if not urls:
        return
    host = config.DOMINIO.replace("https://", "")
    try:
        r = requests.post("https://api.indexnow.org/indexnow", timeout=20, json={
            "host": host, "key": CLAVE, "keyLocation": f"{config.DOMINIO}/{CLAVE}.txt", "urlList": urls})
        print(f"[indexnow] {len(urls)} URL avisadas: {r.status_code}")
    except requests.RequestException as e:  # nunca para la pasada
        print(f"[indexnow] falló: {type(e).__name__}")
