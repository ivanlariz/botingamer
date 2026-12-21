"""Imágenes del anuncio del sorteo de Navidad (post 4:5 y historia 9:16).

Uso: python redes/sorteo_imagen.py  → redes/sorteo-post.png y redes/sorteo-historia.png
Colores de la marca (azul noche + dorado). Tarjetas regalo dibujadas con su nombre en texto, sin logotipos.
"""
import math
import random
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

RAIZ = Path(__file__).resolve().parent.parent
TIPOS = RAIZ / "recursos" / "tipos"
SALIDA = Path(__file__).resolve().parent

AZUL_OSC = (10, 21, 38)
AZUL = (29, 53, 87)
ORO = (201, 162, 39)
ORO_CLARO = (247, 239, 211)
BLANCO = (255, 255, 255)


def f(nombre, tam):
    return ImageFont.truetype(str(TIPOS / nombre), tam)


def fondo(W, H):
    im = Image.new("RGB", (W, H), AZUL_OSC)
    d = ImageDraw.Draw(im)
    for y in range(H):  # degradado radial suave hacia el centro
        t = y / H
        c = tuple(int(AZUL_OSC[i] + (AZUL[i] - AZUL_OSC[i]) * math.sin(math.pi * t) * 0.85) for i in range(3))
        d.line([(0, y), (W, y)], fill=c)
    # nieve
    capa = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    dc = ImageDraw.Draw(capa)
    rnd = random.Random(7)
    for _ in range(int(W * H / 5000)):
        x, y, r = rnd.randint(0, W), rnd.randint(0, H), rnd.choice([1.5, 2, 2.5, 3, 4])
        dc.ellipse([x - r, y - r, x + r, y + r], fill=(255, 255, 255, rnd.randint(40, 130)))
    im.paste(capa, (0, 0), capa)
    return im


def luces(im, y0, W):
    """Guirnalda de luces colgando arriba."""
    capa = Image.new("RGBA", im.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(capa)
    pts = [(x, y0 + 38 * math.sin(math.pi * (x % 360) / 360)) for x in range(-20, W + 20, 6)]
    d.line(pts, fill=(80, 95, 115, 255), width=3)
    brillo = Image.new("RGBA", im.size, (0, 0, 0, 0))
    db = ImageDraw.Draw(brillo)
    for i, x in enumerate(range(20, W, 60)):
        y = y0 + 38 * math.sin(math.pi * (x % 360) / 360) + 14
        c = [ORO, ORO_CLARO, (230, 80, 80), ORO][i % 4]
        db.ellipse([x - 16, y - 16, x + 16, y + 16], fill=c + (110,))
        d.rounded_rectangle([x - 4, y - 18, x + 4, y - 10], 2, fill=(90, 100, 115, 255))
        d.ellipse([x - 7, y - 10, x + 7, y + 10], fill=c + (255,))
    brillo = brillo.filter(ImageFilter.GaussianBlur(9))
    im.paste(brillo, (0, 0), brillo)
    im.paste(capa, (0, 0), capa)


def centrado(d, W, y, texto, fuente, color, sombra=True):
    if sombra:
        d.text((W / 2 + 3, y + 4), texto, font=fuente, fill=(0, 0, 0), anchor="mt")
    d.text((W / 2, y), texto, font=fuente, fill=color, anchor="mt")


def tarjeta(nombre, sub, color, acento, tam=(400, 252), importe=True):
    w, h = tam
    t = Image.new("RGBA", (w + 40, h + 40), (0, 0, 0, 0))
    sombra = Image.new("RGBA", t.size, (0, 0, 0, 0))
    ImageDraw.Draw(sombra).rounded_rectangle([20, 28, w + 20, h + 28], 22, fill=(0, 0, 0, 150))
    t.alpha_composite(sombra.filter(ImageFilter.GaussianBlur(10)))
    d = ImageDraw.Draw(t)
    d.rounded_rectangle([20, 20, w + 20, h + 20], 22, fill=color)
    # brillo diagonal
    capa = Image.new("RGBA", t.size, (0, 0, 0, 0))
    ImageDraw.Draw(capa).polygon([(20 + w * 0.55, 20), (20 + w, 20), (20 + w, 20 + h * 0.6)], fill=(255, 255, 255, 28))
    mascara = Image.new("L", t.size, 0)
    ImageDraw.Draw(mascara).rounded_rectangle([20, 20, w + 20, h + 20], 22, fill=255)
    capa.putalpha(Image.composite(capa.getchannel("A"), Image.new("L", t.size, 0), mascara))
    t.alpha_composite(capa)
    d.text((48, 50), "TARJETA REGALO", font=f("Barlow-SemiBold.ttf", 24), fill=acento)
    fn = f("Barlow-Bold.ttf", 46)
    while d.textlength(nombre, font=fn) > w - 60:
        fn = f("Barlow-Bold.ttf", fn.size - 2)
    d.text((48, 84), nombre, font=fn, fill=BLANCO)
    d.text((48, 140), sub, font=f("Barlow-SemiBold.ttf", 26), fill=acento)
    if importe:
        d.text((w - 8, h + 2), "50 €", font=f("Anton-Regular.ttf", 74), fill=BLANCO, anchor="rb")
    # chip dorado
    d.rounded_rectangle([48, h - 64, 108, h - 20], 8, fill=ORO)
    return t


def papeleta(num, ang):
    w, h = 170, 78
    t = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(t)
    d.rounded_rectangle([0, 0, w - 1, h - 1], 10, fill=ORO)
    for y in (h // 2,):  # muescas laterales
        d.ellipse([-14, y - 14, 14, y + 14], fill=(0, 0, 0, 0))
        d.ellipse([w - 15, y - 14, w + 13, y + 14], fill=(0, 0, 0, 0))
    for y in range(8, h - 8, 10):
        d.line([(46, y), (46, y + 5)], fill=AZUL_OSC, width=2)
    d.text((56 + (w - 56) / 2, h / 2), f"Nº {num}", font=f("Anton-Regular.ttf", 36), fill=AZUL_OSC, anchor="mm")
    d.ellipse([16, h / 2 - 9, 34, h / 2 + 9], outline=AZUL_OSC, width=3)
    return t.rotate(ang, expand=True, resample=Image.BICUBIC)


def abanico(im, cx, cy, escala=1.0):
    """Cascada de tres tarjetas: cada una deja ver su nombre (de atrás adelante: Amazon, PlayStation, Nintendo)."""
    cartas = [
        (tarjeta("Amazon.es", "Lo que quieras", (35, 47, 62), (255, 176, 64), importe=False), -240, -145),
        (tarjeta("PlayStation Store", "PS5 y PS4", (0, 84, 170), (190, 220, 255), importe=False), 0, 0),
        (tarjeta("Nintendo eShop", "Switch y Switch 2", (200, 16, 30), (255, 214, 214)), 240, 145),
    ]
    for carta, dx, dy in cartas:
        c = carta.resize((int(carta.width * escala), int(carta.height * escala)), Image.LANCZOS)
        c = c.rotate(-6, expand=True, resample=Image.BICUBIC)
        im.paste(c, (int(cx + dx * escala - c.width / 2), int(cy + dy * escala - c.height / 2)), c)


def logo(im, d, W, y):
    fl = f("Anton-Regular.ttf", 54)
    texto_w = d.textlength("BOTÍN GAMER", font=fl)
    try:
        cofre = Image.open(RAIZ / "estatico" / "img" / "logo-512.png").convert("RGBA").resize((76, 76), Image.LANCZOS)
    except OSError:
        cofre = None
    total = texto_w + (92 if cofre else 0)
    x = W / 2 - total / 2
    if cofre:
        im.paste(cofre, (int(x), int(y - 6)), cofre)
        x += 92
    d.text((x, y), "BOTÍN ", font=fl, fill=BLANCO)
    d.text((x + d.textlength("BOTÍN ", font=fl), y), "GAMER", font=fl, fill=ORO)


def pieza(W, H, historia=False):
    im = fondo(W, H)
    luces(im, 0 if not historia else 120, W)
    d = ImageDraw.Draw(im)
    top = 120 if not historia else 270
    logo(im, d, W, top)
    centrado(d, W, top + 112, "SORTEO DE NAVIDAD", f("Anton-Regular.ttf", 72), ORO)
    centrado(d, W, top + 196, "50 €", f("Anton-Regular.ttf", 205), BLANCO)
    centrado(d, W, top + 418, "EN TARJETA REGALO · TÚ ELIGES", f("Barlow-Bold.ttf", 46), ORO_CLARO)
    cy = top + 712 if not historia else top + 760
    # papeletas alrededor
    for num, ang, x, y in [(7, 18, 15, cy + 60), (23, -14, W - 205, cy - 175), (41, -10, 40, cy + 190)]:
        p = papeleta(num, ang)
        im.paste(p, (x, y), p)
    abanico(im, W / 2, cy, 0.8)
    d = ImageDraw.Draw(im)
    if not historia:
        # franja inferior
        y0 = H - 210
        d.rectangle([0, y0, W, H], fill=ORO)
        d.text((W / 2, y0 + 30), "PARTICIPA EN TELEGRAM → t.me/BotinGamer", font=f("Anton-Regular.ttf", 52), fill=AZUL_OSC, anchor="mt")
        d.text((W / 2, y0 + 102), "Invita a amigos y suma papeletas · Hasta las campanadas del 31", font=f("Barlow-Bold.ttf", 33), fill=AZUL_OSC, anchor="mt")
        d.text((W / 2, y0 + 158), "Gratis · +18 residentes en España · No patrocinado por Amazon, Sony ni Nintendo · Bases: botingamer.es/sorteo", font=f("Barlow-SemiBold.ttf", 21), fill=AZUL, anchor="mt")
    else:
        y0 = cy + 320
        centrado(d, W, y0, "Invita a amigos y suma papeletas", f("Barlow-Bold.ttf", 46), BLANCO)
        centrado(d, W, y0 + 66, "Hasta las campanadas del 31", f("Barlow-Bold.ttf", 46), ORO_CLARO)
        d.rounded_rectangle([90, y0 + 150, W - 90, y0 + 280], 30, fill=ORO)
        d.text((W / 2, y0 + 215), "PARTICIPA EN TELEGRAM", font=f("Anton-Regular.ttf", 66), fill=AZUL_OSC, anchor="mm")
        d.text((W / 2, H - 120), "Gratis · +18 residentes en España · No patrocinado por Amazon, Sony ni Nintendo", font=f("Barlow-SemiBold.ttf", 24), fill=(170, 182, 200), anchor="mt")
        d.text((W / 2, H - 86), "Bases: botingamer.es/sorteo", font=f("Barlow-SemiBold.ttf", 24), fill=(170, 182, 200), anchor="mt")
    return im


if __name__ == "__main__":
    pieza(1080, 1350).save(SALIDA / "sorteo-post.png")
    pieza(1080, 1920, historia=True).save(SALIDA / "sorteo-historia.png")
    print("ok")
