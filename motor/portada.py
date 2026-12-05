"""Portada de cada artículo del blog (1200x630, sirve también para Google y redes).

Fondo blanco, título grande en azul con un recuadro destacado, dos líneas con el dato
clave, la foto del producto a la derecha y una franja dorada abajo. Se genera una vez,
a mano, y se guarda en estatico/img/blog/<slug>.jpg:

    python -m motor.portada ps5-digital-o-con-lector     (o sin nombre: todas las que falten)

Lo que pinta sale de la cabecera del artículo:
    portada: PS5 DIGITAL | ¿O CON LECTOR?        (línea de título | recuadro destacado)
    portada_datos: primera línea || segunda línea
    portada_fotos: https://foto1 https://foto2   (una o dos fotos de producto)
"""
import sys

from PIL import Image, ImageChops, ImageDraw

from motor import config
from motor.tarjeta import AZUL, AZUL_OSC, BLANCO, ORO, _ajusta, _f, _foto

W, H = 1200, 630
CARPETA = config.ESTATICO / "img" / "blog"
GRIS_TXT = (90, 102, 118)


def _recorta(img: Image.Image) -> Image.Image:
    """Quita el margen blanco de la foto para que el producto llene su hueco."""
    fondo = Image.new("RGB", img.size, BLANCO)
    caja = ImageChops.difference(img, fondo).convert("L").point(lambda v: 255 if v > 18 else 0).getbbox()
    return img.crop(caja) if caja else img


def _pega(lienzo: Image.Image, img: Image.Image, caja: tuple[int, int, int, int]):
    x0, y0, x1, y1 = caja
    img = _recorta(img)
    img.thumbnail((x1 - x0, y1 - y0), Image.LANCZOS)
    lienzo.paste(img, (x0 + (x1 - x0 - img.width) // 2, y0 + (y1 - y0 - img.height) // 2))


def generar(titulo: str, destacado: str, datos: list[str], fotos: list[str]) -> Image.Image:
    im = Image.new("RGB", (W, H), BLANCO)
    d = ImageDraw.Draw(im)

    # fotos a la derecha (una grande o dos solapadas)
    imgs = [i for i in (_foto(u) for u in fotos[:2]) if i]
    if len(imgs) == 1:
        _pega(im, imgs[0], (700, 60, 1150, 540))
    elif len(imgs) == 2:
        imgs = [_recorta(i) for i in imgs]
        if all(i.width > i.height * 1.15 for i in imgs):  # apaisadas: una encima de otra
            _pega(im, imgs[0], (680, 40, 1160, 290))
            _pega(im, imgs[1], (680, 310, 1160, 560))
        else:  # verticales: una al lado de otra
            _pega(im, imgs[0], (660, 60, 920, 540))
            _pega(im, imgs[1], (920, 60, 1170, 540))

    x, ancho = 64, 580
    # título
    f = _ajusta(d, titulo.upper(), "Anton-Regular.ttf", 92, ancho, 48)
    d.text((x, 52), titulo.upper(), font=f, fill=AZUL_OSC)
    y = 52 + f.size + 18
    # recuadro destacado: azul con texto dorado
    fd = _ajusta(d, destacado.upper(), "Anton-Regular.ttf", 84, ancho - 44, 44)
    caja = d.textbbox((0, 0), destacado.upper(), font=fd)
    alto = caja[3] - caja[1]
    d.rounded_rectangle((x, y, x + caja[2] + 44, y + alto + 40), radius=10, fill=AZUL)
    d.text((x + 22, y + 20 - caja[1]), destacado.upper(), font=fd, fill=ORO)
    y += alto + 40 + 40
    # dato clave
    for i, linea in enumerate(datos[:2]):
        fl = _ajusta(d, linea, "Barlow-Bold.ttf" if i == 0 else "Barlow-SemiBold.ttf", 34, ancho, 22)
        d.text((x, y), linea, font=fl, fill=AZUL_OSC if i == 0 else GRIS_TXT)
        y += fl.size + 14
    # firma y franja dorada
    try:
        marca = Image.open(config.ESTATICO / "img" / "logo-512.png").convert("RGBA").resize((44, 44), Image.LANCZOS)
        im.paste(marca, (x, H - 86), marca)
    except OSError:
        pass
    d.text((x + 56, H - 78), "Botín Gamer · botingamer.es", font=_f("Barlow-SemiBold.ttf", 26), fill=GRIS_TXT)
    d.rectangle((0, H - 14, W, H), fill=ORO)
    return im


def guardar(slug: str, meta: dict) -> bool:
    if not meta.get("portada"):
        print(f"[portada] {slug}: sin «portada:» en la cabecera")
        return False
    titulo, _, destacado = meta["portada"].partition("|")
    datos = [x.strip() for x in meta.get("portada_datos", "").split("||") if x.strip()]
    im = generar(titulo.strip(), destacado.strip(), datos, meta.get("portada_fotos", "").split())
    CARPETA.mkdir(parents=True, exist_ok=True)
    im.save(CARPETA / f"{slug}.jpg", quality=86, optimize=True, progressive=True)
    print(f"[portada] {slug}.jpg")
    return True


if __name__ == "__main__":
    from motor import blog
    pedidos = set(sys.argv[1:])
    for f in sorted(blog.CARPETA.glob("*.html")):
        if (pedidos and f.stem not in pedidos) or (not pedidos and (CARPETA / f"{f.stem}.jpg").exists()):
            continue
        guardar(f.stem, blog.cabecera(f)[0])
