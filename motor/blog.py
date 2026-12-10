"""Blog de Botín Gamer: artículos con datos propios (stock, precios, chollos de la semana).

Cada artículo es un fichero blog/<slug>.html con una cabecera y el cuerpo en HTML:

    titulo: ¿Hay stock de PS5? ...
    fecha: 2026-12-05
    descripcion: Resumen para Google y redes (unos 150 caracteres).
    imagen: https://... (opcional; si no, el logo)
    keyword: la búsqueda a la que va el artículo (una sola: así lo seguimos en el rank tracker)
    actualizado: 2026-12-20 (opcional: si se revisa el texto)
    pregunta: ¿Pregunta frecuente? || Respuesta (tantas líneas como preguntas: FAQ con schema)
    ---
    <p>Primer párrafo...</p>

Un fichero con fecha futura no se publica hasta ese día. Salen en /blog/, /blog/<slug>/,
/blog/feed.xml y el sitemap.

En el cuerpo se pueden poner bloques que se rellenan en cada pasada con los datos del día:
    {{precios:ps5}}   tabla de las ofertas más baratas de esa consola (slugs de datos/consolas.json)
    {{stock_ps5}}     estado del stock de PS5 por tienda ahora mismo
    {{chollos:accesorios:30:6}}   los 6 mejores chollos vigentes de esa categoría/plataforma
                                  («todo» = todas) hasta 30 €; un 5.º campo opcional filtra por regex
    {{ir:https://tienda/producto|texto}}     enlace a la tienda, con afiliado si tenemos programa
    {{boton:https://tienda/producto|texto}}  lo mismo, como botón dorado
                                  (programas en config.AFILIADOS_TD / AFILIADOS_AWIN / Amazon / IG)
"""
import html
import re
from dataclasses import dataclass
from datetime import date, datetime
from zoneinfo import ZoneInfo

from motor import config

CARPETA = config.RAIZ / "blog"
E = html.escape


@dataclass
class Articulo:
    slug: str
    titulo: str
    fecha: date
    descripcion: str
    imagen: str
    cuerpo: str
    keyword: str = ""
    actualizado: date | None = None
    preguntas: tuple = ()
    etiqueta: str = "Guía de compra"

    @property
    def ruta(self) -> str:
        return f"/blog/{self.slug}/"

    @property
    def minutos(self) -> int:
        return max(2, round(len(re.sub(r"<[^>]+>", " ", self.cuerpo).split()) / 200))


def cabecera(f) -> tuple[dict, list, str]:
    """Lee un artículo: (campos de la cabecera, preguntas frecuentes, cuerpo)."""
    texto = f.read_text(encoding="utf-8")
    cab, _, cuerpo = texto.partition("\n---\n")
    meta, preguntas = {}, []
    for linea in cab.splitlines():
        k, _, v = linea.partition(":")
        if k.strip() == "pregunta":
            q, _, r = v.partition("||")
            preguntas.append((q.strip(), r.strip()))
        else:
            meta[k.strip()] = v.strip()
    return meta, preguntas, cuerpo.strip()


def leer() -> list[Articulo]:
    """Los artículos ya publicables, del más nuevo al más viejo."""
    hoy = datetime.now(ZoneInfo(config.ZONA)).date()
    articulos = []
    for f in sorted(CARPETA.glob("*.html")):
        meta, preguntas, cuerpo = cabecera(f)
        portada = (config.ESTATICO / "img" / "blog" / f"{f.stem}.jpg")
        imagen = meta.get("imagen") or (f"{config.DOMINIO}/img/blog/{f.stem}.jpg" if portada.exists() else "")
        try:
            a = Articulo(f.stem, meta["titulo"], date.fromisoformat(meta["fecha"]), meta.get("descripcion", ""),
                         imagen, cuerpo, meta.get("keyword", ""),
                         date.fromisoformat(meta["actualizado"]) if meta.get("actualizado") else None, tuple(preguntas),
                         meta.get("etiqueta") or "Guía de compra")
        except (KeyError, ValueError) as e:
            print(f"[blog] {f.name}: cabecera incompleta ({e})")
            continue
        if a.fecha <= hoy:
            articulos.append(a)
    return sorted(articulos, key=lambda a: (a.fecha, a.slug), reverse=True)


def fecha_larga(d: date) -> str:
    from motor.web import MESES_LARGOS
    return f"{d.day} de {MESES_LARGOS[d.month - 1]} de {d.year}"


def _bloque_precios(slug: str) -> str:
    from motor.web import cargar, CONSOLAS, euros
    m = cargar(CONSOLAS, {}).get(slug)
    if not m:
        return ""
    if not m["ofertas"]:
        return (f'<p class="precio-hoy">Hoy no hay {E(m["nombre"])} en stock en las tiendas que seguimos. '
                f'<a href="/precio/{slug}/">Mira su precio al momento</a>.</p>')
    filas = "".join(
        f'<tr{" class=mejor" if i == 0 else ""}><td>{E(o["tienda"])}</td><td>{E(o["titulo"])}</td><td class="num">{euros(o["precio"])}</td>'
        f'<td><a class="t-ir" href="/ir/{o["clave"]}" rel="sponsored nofollow noopener" target="_blank">Ver</a></td></tr>'
        for i, o in enumerate(m["ofertas"][:5]))
    return (f'<table class="comparador"><thead><tr><th>Tienda</th><th>{E(m["nombre"])}</th><th>Precio hoy</th><th></th></tr></thead>'
            f'<tbody>{filas}</tbody></table><p class="nota">Precios de hoy, revisados cada 15 minutos. '
            f'<a href="/precio/{slug}/">Todas las tiendas con {E(m["nombre"])}</a>.</p>')


def _bloque_stock() -> str:
    from motor import stock
    from motor.web import euros
    filas = []
    for modelo, lista in stock.resumen_web()["filas"].items():
        for e in lista:
            ok = e["disponible"] and stock.a_precio_de_tienda(e)
            filas.append(f'<tr><td>{E(modelo)}</td><td>{E(e["tienda"])}</td>'
                         f'<td>{"<span class=st-si>En stock</span>" if ok else "<span class=st-no>Agotada</span>"}</td>'
                         f'<td class="num">{euros(e["precio"])}</td></tr>')
    if not filas:
        return ""
    r = stock.resumen_web()["filas"]
    chapas = "".join(
        f'<span class="st-chapa {"st-si" if any(e["disponible"] and stock.a_precio_de_tienda(e) for e in l) else "st-no"}">'
        f'<b>{E(m)}</b> {"✅ hay stock" if any(e["disponible"] and stock.a_precio_de_tienda(e) for e in l) else "❌ agotada"}'
        f' · desde {euros(min(e["precio"] for e in l))}</span>' for m, l in r.items() if l)
    return (f'<div class="st-chapas">{chapas}</div>'
            f'<details class="plegable"><summary>Ver tienda por tienda ({len(filas)})</summary>'
            '<table class="comparador"><thead><tr><th>Modelo</th><th>Tienda</th><th>Stock</th><th>Precio</th></tr></thead>'
            f'<tbody>{"".join(filas)}</tbody></table></details><p class="nota">Estado de hoy, revisado cada 15 minutos. '
            'Al momento en <a href="/stock-ps5/">¿Hay stock de PS5?</a></p>')


def _bloque_chollos(seccion: str, maximo: str, n: str, filtro: str = "") -> str:
    """{{chollos:accesorios:30:6[:regex]}}: chollos vigentes de una categoría o plataforma («todo» = todas)
    por debajo de un precio, los mejores primero."""
    from motor import web
    excluir = re.compile(config.EXCLUIR.get("*", r"$^"), re.I)
    patron = re.compile(filtro, re.I) if filtro else None
    lista = [c for c in web.cargar(web.ACTUALES, [])
             if (seccion == "todo" or seccion in (web.cat_slug(c), web.plat_slug(c)))
             and c["precio"] <= float(maximo) and not excluir.search(c["titulo"])
             and (not patron or patron.search(c["titulo"]))]
    lista = sorted(lista, key=lambda c: -c.get("puntos", 0))[:int(n)]
    ruta = next((f"/categoria/{s}/" for s, *_ in web.CATEGORIAS if s == seccion),
                f"/plataforma/{seccion}/" if seccion != "todo" else "/")
    if not lista:
        return f'<p class="nota">Ahora mismo no hay chollos de este tipo por debajo de {maximo} €. <a href="{ruta}">Mira todos los vigentes</a>.</p>'
    return ('<div class="rejilla">' + "\n".join(web.tarjeta(c) for c in lista) + '</div>'
            f'<p class="nota">Chollos vigentes hoy, revisados cada 15 minutos. <a href="{ruta}">Ver todos</a>.</p>')


def enlace_afiliado(url: str) -> tuple[str, bool]:
    """(enlace, es_afiliado): la URL de la tienda convertida al enlace de afiliado si tenemos programa."""
    from urllib.parse import quote, urlparse
    dominio = urlparse(url).netloc.lower().removeprefix("www.").removeprefix("es.")
    if dominio in config.AFILIADOS_TD:
        return (f"https://clk.tradedoubler.com/click?p={config.AFILIADOS_TD[dominio]}&a={config.TD_SITIO}"
                f"&url={quote(url, safe='')}", True)
    mid, aprobado = config.AFILIADOS_AWIN.get(dominio, (0, False))
    if aprobado:
        return f"https://www.awin1.com/cread.php?awinmid={mid}&awinaffid={config.AWIN_ID}&ued={quote(url, safe='')}", True
    if dominio == "amazon.es":
        return url + ("&" if "?" in url else "?") + f"tag={config.AMAZON_TAG}", True
    if dominio == "instant-gaming.com":
        return url + ("&" if "?" in url else "?") + f"igr={config.INSTANT_GAMING_REF}", True
    if dominio in ("s.click.aliexpress.com", "click.aliexpress.com"):
        return url, True
    return url, False


def _ir(m) -> str:
    """{{ir:url|texto}} enlace en línea; {{boton:url|texto}} botón dorado."""
    href, af = enlace_afiliado(m.group(2).strip())
    rel = "sponsored nofollow noopener" if af else "nofollow noopener"
    clase = ' class="btn-oro"' if m.group(1) == "boton" else ""
    return f'<a{clase} href="{E(href)}" rel="{rel}" target="_blank">{m.group(3).strip()}</a>'


def _rellenar(cuerpo: str) -> str:
    cuerpo = re.sub(r"\{\{(ir|boton):([^|}]+)\|([^}]+)\}\}", _ir, cuerpo)

    def chollos(m):
        try:
            return _bloque_chollos(*m.group(1).split(":", 3))
        except Exception as e:
            print(f"[blog] bloque {m.group(0)} falló: {type(e).__name__}: {e}")
            return ""
    cuerpo = re.sub(r"\{\{chollos:([^}]+)\}\}", chollos, cuerpo)

    def bloque(m):
        try:
            return _bloque_stock() if m.group(1) == "stock_ps5" else _bloque_precios(m.group(2))
        except Exception as e:
            print(f"[blog] bloque {m.group(0)} falló: {type(e).__name__}: {e}")
            return ""
    return re.sub(r"\{\{(stock_ps5|precios:([\w-]+))\}\}", bloque, cuerpo)


def _tarjeta(a: Articulo) -> str:
    img = (f'<a class="bl-img" href="{a.ruta}"><img src="{a.imagen.replace(config.DOMINIO, "")}" alt="{E(a.titulo)}" '
           f'width="1200" height="630" loading="lazy"></a>' if a.imagen else "")
    return (f'<article class="bl-item">{img}<div class="bl-cuerpo"><p class="bl-etiqueta">{E(a.etiqueta)}</p>'
            f'<h2><a href="{a.ruta}">{E(a.titulo)}</a></h2><p>{E(a.descripcion)}</p>'
            f'<p class="bl-fecha">{a.fecha:%d/%m/%Y} · {a.minutos} min</p></div></article>')


def pagina_indice(articulos: list[Articulo]) -> str:
    from motor.web import pagina, migas_ld
    lista = "".join(_tarjeta(a) for a in articulos) or '<p class="nota">Pronto, el primer artículo.</p>'
    cuerpo = f"""<div class="ancho"><nav class="migas"><a href="/">Inicio</a> › Blog</nav>
<h1>Blog de Botín Gamer</h1>
<p class="sub">Stock, precios y chollos de consolas y videojuegos en España, con los datos que recogemos cada 15 minutos en las tiendas. <a href="/blog/feed.xml">RSS</a></p>
<div class="bl-rejilla">{lista}</div>
<section class="banda"><div><h2>Los chollos, al momento</h2><p>En el canal de Telegram publicamos cada rebaja en cuanto la vemos.</p></div><a class="btn-oro" href="https://t.me/{config.CANAL}">Unirme al canal</a></section></div>
{migas_ld([("Inicio", "/"), ("Blog", "/blog/")])}"""
    return pagina(f"Blog: stock, precios y chollos gaming | {config.MARCA}", cuerpo,
                  "Artículos sobre stock de PS5, precio de consolas y chollos de videojuegos en España, con datos propios.",
                  "/blog/", extra_head=f'<link rel="alternate" type="application/rss+xml" title="Blog de {config.MARCA}" href="/blog/feed.xml">')


def pagina_articulo(a: Articulo, otros: list[Articulo]) -> str:
    from motor.web import pagina, migas_ld, ld_json, faq_html
    url = config.DOMINIO + a.ruta
    modificado = a.actualizado or a.fecha
    ld = ld_json({"@context": "https://schema.org", "@type": "NewsArticle", "headline": a.titulo,
                  "description": a.descripcion, "datePublished": a.fecha.isoformat(), "dateModified": modificado.isoformat(),
                  "mainEntityOfPage": url, "image": [a.imagen or config.DOMINIO + "/img/logo-512.png"],
                  "author": {"@type": "Organization", "name": config.MARCA, "url": config.DOMINIO},
                  "publisher": {"@type": "Organization", "name": config.MARCA,
                                "logo": {"@type": "ImageObject", "url": config.DOMINIO + "/img/logo-512.png"}}})
    mas = "".join(
        f'<a class="bl-mini" href="{o.ruta}">'
        + (f'<img src="{o.imagen.replace(config.DOMINIO, "")}" alt="" loading="lazy">' if o.imagen else "")
        + f'<b>{E(o.titulo)}</b></a>' for o in otros[:4])
    mas = f'<section class="bl-mas"><h2>Más del blog</h2><div class="bl-minis">{mas}</div></section>' if mas else ""
    cuerpo = f"""<div class="ancho estrecho"><nav class="migas"><a href="/">Inicio</a> › <a href="/blog/">Blog</a> › {E(a.titulo)}</nav>
<article class="bl-articulo"><h1>{E(a.titulo)}</h1>
{f'<img class="bl-portada" src="{a.imagen.replace(config.DOMINIO, "")}" alt="{E(a.titulo)}" width="1200" height="630">' if a.imagen else ""}
<p class="bl-fecha">{fecha_larga(a.fecha)}{" · actualizado el " + fecha_larga(a.actualizado) if a.actualizado else ""} · {config.MARCA}</p>
<div class="texto bl-texto">{_rellenar(a.cuerpo)}</div>
{faq_html(list(a.preguntas)) if a.preguntas else ""}</article>
<section class="banda"><div><h2>🔔 Que no se te escape</h2><p>Únete al canal de Telegram: chollos y avisos de stock al momento.</p></div><a class="btn-oro" href="https://t.me/{config.CANAL}">Unirme al canal</a></section>
{mas}
<p class="nota">Algunos enlaces son de afiliado: si compras a través de ellos podemos recibir una comisión, sin coste extra para ti. Precios y stock del día del artículo: pueden cambiar en cualquier momento.</p></div>
{migas_ld([("Inicio", "/"), ("Blog", "/blog/"), (a.titulo, a.ruta)])}{ld}"""
    return pagina(f"{a.titulo} | {config.MARCA}", cuerpo, a.descripcion, a.ruta, imagen=a.imagen,
                  extra_head=f'<meta property="og:type" content="article"><link rel="alternate" type="application/rss+xml" title="Blog de {config.MARCA}" href="/blog/feed.xml">')


def feed(articulos: list[Articulo]) -> str:
    from email.utils import format_datetime
    items = "".join(
        f"<item><title>{E(a.titulo)}</title><link>{config.DOMINIO}{a.ruta}</link><guid>{config.DOMINIO}{a.ruta}</guid>"
        f"<pubDate>{format_datetime(datetime(a.fecha.year, a.fecha.month, a.fecha.day, 9, tzinfo=ZoneInfo(config.ZONA)))}</pubDate>"
        f"<description>{E(a.descripcion)}</description></item>" for a in articulos[:30])
    return (f'<?xml version="1.0" encoding="UTF-8"?><rss version="2.0"><channel><title>Blog de {config.MARCA}</title>'
            f"<link>{config.DOMINIO}/blog/</link><description>Stock, precios y chollos gaming en España</description>"
            f"<language>es-es</language>{items}</channel></rss>")


def generar(escribir) -> list[str]:
    """Escribe el blog en el sitio y devuelve sus rutas para el sitemap."""
    articulos = leer()
    escribir("/blog/", pagina_indice(articulos))
    for a in articulos:
        escribir(a.ruta, pagina_articulo(a, [o for o in articulos if o is not a]))
    (config.SITIO / "blog" / "feed.xml").write_text(feed(articulos), encoding="utf-8")
    print(f"[blog] {len(articulos)} artículos")
    return ["/blog/"] + [a.ruta for a in articulos]
