"""Genera la web estática de botingamer.es (Cloudflare Pages sirve la carpeta sitio/).

- /                 portada con los últimos chollos
- /c/<slug>/        ficha de cada chollo (el post de Telegram enlaza aquí)
- /ir/<clave>       redirección 302 al enlace de afiliado (fichero _redirects);
                    solo se llega con un clic del usuario en la ficha
"""
import html
import shutil
from datetime import datetime
from zoneinfo import ZoneInfo

from motor import config
from motor.detector import cargar, guardar
from motor.telegram import euros

CHOLLOS = config.DATOS / "chollos.json"
MAX_CHOLLOS = 600
E = html.escape


def registrar(chollo: dict):
    lista = cargar(CHOLLOS, [])
    lista = [c for c in lista if c["clave"] != chollo["clave"]]
    lista.insert(0, chollo)
    guardar(CHOLLOS, lista[:MAX_CHOLLOS])


def fecha(iso: str) -> str:
    d = datetime.fromisoformat(iso).astimezone(ZoneInfo(config.ZONA))
    return d.strftime("%d/%m/%Y %H:%M")


def pagina(titulo: str, cuerpo: str, descripcion: str = "", canonica: str = "/") -> str:
    return f"""<!DOCTYPE html>
<html lang="es"><head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{E(titulo)}</title>
<meta name="description" content="{E(descripcion or 'Chollos gaming verificados: consolas, juegos, periféricos y sillas gaming al mejor precio.')}">
<link rel="canonical" href="{config.DOMINIO}{canonica}">
<link rel="stylesheet" href="/estilo.css">
</head><body>
<header><div class="ancho"><a class="logo" href="/">Botín<span>Gamer</span></a>
<a class="tg" href="https://t.me/BotinGamer">Únete al canal de Telegram</a></div></header>
<main class="ancho">{cuerpo}</main>
<footer><div class="ancho">
<p>Los enlaces de esta web son de afiliado: si compras a través de ellos podemos recibir una comisión, sin coste extra para ti. Los precios pueden cambiar en cualquier momento; el que manda es el de la tienda.</p>
<p><a href="/afiliacion/">Afiliación</a> · <a href="https://t.me/BotinGamer">Telegram</a> · <a href="https://t.me/BotinGamerRetro">Retro</a></p>
</div></footer>
</body></html>
"""


def tarjeta(c: dict) -> str:
    img = f'<img src="{E(c["imagen"])}" alt="" loading="lazy">' if c.get("imagen") else '<div class="sinimg">🎮</div>'
    return f"""<a class="tarjeta" href="/c/{c['slug']}/">{img}
<div class="info"><h2>{E(c['titulo'])}</h2>
<p class="precio"><b>{euros(c['precio'])}</b> <s>{euros(c['precio_ref'])}</s> <span class="dto">-{c['descuento']}%</span></p>
<p class="meta">{E(c['tienda'])} · {fecha(c['visto'])}</p></div></a>"""


def ficha(c: dict) -> str:
    img = f'<img class="grande" src="{E(c["imagen"])}" alt="{E(c["titulo"])}">' if c.get("imagen") else ""
    minimo = '<p class="minimo">📉 Mínimo histórico según nuestro seguimiento</p>' if c.get("minimo_historico") else ""
    cuerpo = f"""<article class="ficha">{img}<div>
<h1>{E(c['titulo'])}</h1>
<p class="precio"><b>{euros(c['precio'])}</b> <s>{euros(c['precio_ref'])}</s> <span class="dto">-{c['descuento']}%</span></p>
{minimo}
<p><a class="boton" href="/ir/{c['clave']}" rel="sponsored nofollow">Ir a {E(c['tienda'])}</a></p>
<p class="aviso">Precio visto el {fecha(c['visto'])}. Puede cambiar; comprueba el precio final en la tienda. #Publicidad</p>
</div></article>"""
    desc = f"{c['titulo']} a {euros(c['precio'])} (-{c['descuento']}%) en {c['tienda']}."
    return pagina(f"{c['titulo']} a {euros(c['precio'])} | {config.MARCA}", cuerpo, desc, f"/c/{c['slug']}/")


def generar():
    lista = cargar(CHOLLOS, [])
    if config.SITIO.exists():
        shutil.rmtree(config.SITIO)
    shutil.copytree(config.ESTATICO, config.SITIO)

    tarjetas = "\n".join(tarjeta(c) for c in lista[:60]) or "<p>Muy pronto, los primeros chollos.</p>"
    portada = f'<h1 class="titular">Últimos chollos gaming</h1><div class="rejilla">{tarjetas}</div>'
    (config.SITIO / "index.html").write_text(
        pagina(f"{config.MARCA} · Chollos gaming verificados", portada), encoding="utf-8")

    redirecciones = []
    urls = [f"{config.DOMINIO}/"]
    for c in lista:
        carpeta = config.SITIO / "c" / c["slug"]
        carpeta.mkdir(parents=True, exist_ok=True)
        (carpeta / "index.html").write_text(ficha(c), encoding="utf-8")
        redirecciones.append(f"/ir/{c['clave']} {c['url_afiliado']} 302")
        urls.append(f"{config.DOMINIO}/c/{c['slug']}/")

    (config.SITIO / "_redirects").write_text("\n".join(redirecciones) + "\n", encoding="utf-8")
    mapa = "".join(f"<url><loc>{E(u)}</loc></url>" for u in urls)
    (config.SITIO / "sitemap.xml").write_text(
        f'<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{mapa}</urlset>',
        encoding="utf-8")
    print(f"[web] {len(lista)} fichas generadas")
