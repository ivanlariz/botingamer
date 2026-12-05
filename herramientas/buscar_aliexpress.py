"""Busca consolas retro portátiles en AliExpress con envío desde España (sin API), para proponerlas
a mano en datos/propuestos.json con nuestro enlace de afiliado (s.click del portal).

Uso: python -m herramientas.buscar_aliexpress
"""
import json
import re

from curl_cffi import requests

BUSQUEDAS = ["anbernic", "retroid pocket", "miyoo mini", "trimui", "powkiddy", "ayn odin", "ayaneo pocket",
             "consola retro portatil", "8bitdo"]


def _lista(html: str) -> list[dict]:
    i = html.find('"itemList":')
    if i < 0:
        return []
    datos, _ = json.JSONDecoder().raw_decode(html[i + len('"itemList":'):])
    return datos.get("content", [])


def buscar() -> list[dict]:
    s = requests.Session(impersonate="chrome")
    vistos, salida = set(), []
    for q in BUSQUEDAS:
        url = f"https://es.aliexpress.com/w/wholesale-{q.replace(' ', '-')}.html?shipFromCountry=ES&g=y&SearchText={q.replace(' ', '+')}"
        for it in _lista(s.get(url, headers={"Accept-Language": "es-ES,es;q=0.9"}, timeout=30).text):
            pid = it.get("productId")
            if not pid or pid in vistos:
                continue
            vistos.add(pid)
            pr = it.get("prices") or {}
            venta = (pr.get("salePrice") or {}).get("minPrice")
            orig = (pr.get("originalPrice") or {}).get("minPrice")
            texto = json.dumps(it, ensure_ascii=False)
            ventas = (it.get("trade") or {}).get("tradeDesc", "")
            nota = (it.get("evaluation") or {}).get("starRating", "")
            envio = re.findall(r'Env[ií]o:? [^<"\\]{3,30}', texto)
            salida.append({"id": pid, "titulo": (it.get("title") or {}).get("displayTitle", ""), "precio": venta,
                           "antes": orig, "descuento": (pr.get("salePrice") or {}).get("discount"),
                           "ventas": ventas, "nota": nota, "envio": envio[:1], "busqueda": q,
                           "imagen": "https:" + ((it.get("image") or {}).get("imgUrl") or ""),
                           "url": f"https://es.aliexpress.com/item/{pid}.html"})
    return salida


if __name__ == "__main__":
    for x in buscar():
        print(f"{x['id']} {x['precio']}€ (antes {x['antes']}) -{x['descuento']}% ★{x['nota']} {x['ventas']} "
              f"{x['envio']} | {x['titulo'][:90]}")
