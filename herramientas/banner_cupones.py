"""Genera estatico/img/cupones.png, la cabecera del post fijado de cupones (/cupones del bot).

Colores de la web: azul noche + dorado. Ejecutar: python herramientas/banner_cupones.py
"""
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

RAIZ = Path(__file__).resolve().parent.parent
SALIDA = RAIZ / "estatico" / "img" / "cupones.png"
FUENTES = Path("C:/Windows/Fonts")

AZUL_OSC = (15, 31, 54)
AZUL = (29, 53, 87)
ORO = (201, 162, 39)
ORO_CLARO = (247, 239, 211)
BLANCO = (255, 255, 255)

W, H = 1280, 720


def fuente(nombre, tam):
    return ImageFont.truetype(str(FUENTES / nombre), tam)


def centrado(d, y, texto, f, color, sombra=True):
    w = d.textlength(texto, font=f)
    x = (W - w) / 2
    if sombra:
        d.text((x + 5, y + 6), texto, font=f, fill=(0, 0, 0))
    d.text((x, y), texto, font=f, fill=color)


def ticket(img, d, x, y, w, h, texto, f):
    """Cupón con muescas laterales y línea de corte."""
    r = h // 7
    d.rounded_rectangle((x, y, x + w, y + h), radius=18, fill=ORO)
    for cy in (y + h // 2,):
        d.ellipse((x - r, cy - r, x + r, cy + r), fill=img.getpixel((x - r - 4, cy)))
        d.ellipse((x + w - r, cy - r, x + w + r, cy + r), fill=img.getpixel((x + w + r + 4, cy)))
    corte = x + int(w * 0.28)
    for yy in range(y + 14, y + h - 14, 18):
        d.line((corte, yy, corte, yy + 9), fill=AZUL_OSC, width=4)
    d.text((x + int(w * 0.14), y + h // 2), "%", font=fuente("impact.ttf", int(h * 0.55)), fill=AZUL_OSC, anchor="mm")
    d.text((corte + (x + w - corte) // 2, y + h // 2), texto, font=f, fill=AZUL_OSC, anchor="mm")


def main():
    img = Image.new("RGB", (W, H), AZUL_OSC)
    d = ImageDraw.Draw(img)

    # degradado radial suave hacia el centro
    halo = Image.new("L", (W, H), 0)
    ImageDraw.Draw(halo).ellipse((W * 0.12, -H * 0.25, W * 0.88, H * 0.95), fill=170)
    halo = halo.filter(ImageFilter.GaussianBlur(140))
    img = Image.composite(Image.new("RGB", (W, H), AZUL), img, halo)
    d = ImageDraw.Draw(img)

    # rejilla de píxeles dorados en las esquinas (guiño retro)
    for i in range(9):
        for j in range(9 - i):
            a = 40 + 22 * (8 - i - j)
            c = tuple(int(AZUL_OSC[k] + (ORO[k] - AZUL_OSC[k]) * a / 255) for k in range(3))
            s = 22
            d.rectangle((i * s + 4, j * s + 4, i * s + s - 2, j * s + s - 2), fill=c)
            d.rectangle((W - (i + 1) * s + 2, H - (j + 1) * s + 2, W - i * s - 4, H - j * s - 4), fill=c)

    # marco
    d.rounded_rectangle((26, 26, W - 26, H - 26), radius=28, outline=ORO, width=4)

    centrado(d, 70, "ALIEXPRESS · ESPAÑA", fuente("bahnschrift.ttf", 46), ORO_CLARO, sombra=False)
    centrado(d, 125, "CUPONES", fuente("impact.ttf", 210), ORO)
    centrado(d, 345, "ACTUALIZADOS", fuente("impact.ttf", 92), BLANCO)

    f_ticket = fuente("impact.ttf", 58)
    ancho, alto, hueco = 330, 120, 40
    x0 = (W - (3 * ancho + 2 * hueco)) // 2
    for n, t in enumerate(["-2€", "-10€", "-50€"]):
        ticket(img, d, x0 + n * (ancho + hueco), 480, ancho, alto, t, f_ticket)

    marca = Image.open(RAIZ / "estatico" / "img" / "logo-512.png").convert("RGBA").resize((92, 92), Image.LANCZOS)
    pie = fuente("segoeuib.ttf", 34)
    texto = "BOTÍN GAMER  ·  t.me/BotinGamer"
    w = d.textlength(texto, font=pie)
    d.text(((W - w) / 2 + 50, 632), texto, font=pie, fill=ORO_CLARO)
    img.paste(marca, (int((W - w) / 2 + 50 - 104), 604), marca)

    SALIDA.parent.mkdir(parents=True, exist_ok=True)
    img.save(SALIDA, optimize=True)
    print(SALIDA)


if __name__ == "__main__":
    main()
