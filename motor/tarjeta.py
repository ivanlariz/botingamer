"""Tarjeta de imagen para cada chollo que se publica en Telegram.

Cabecera con el logo y el % de descuento, foto del producto en un panel blanco y
abajo la tienda y el precio en una pastilla dorada con el precio anterior tachado.
Colores de la web (azul noche + dorado). Fuentes libres en recursos/tipos (OFL).
"""
import io
import re

import requests
from PIL import Image, ImageDraw, ImageFont

from motor import config

TIPOS = config.RAIZ / "recursos" / "tipos"
W = H = 1080

AZUL_OSC = (15, 31, 54)
AZUL = (29, 53, 87)
ORO = (201, 162, 39)
ORO_CLARO = (247, 239, 211)
BLANCO = (255, 255, 255)
GRIS = (160, 172, 189)
ROJO = (214, 51, 51)
VERDE = (31, 122, 77)


# Fotos oficiales guardadas en el repositorio: un aviso de stock de consola nunca sale sin foto
CONSOLAS = {"PS5 Digital": "ps5-digital.jpg", "PS5 con lector": "ps5-lector.jpg", "PS5 Pro": "ps5-pro.jpg"}


class SinFoto(Exception):
    """No hay foto del producto: la tarjeta no se hace (22-dic-2026: «que salgan siempre con las imágenes»)."""


def logo_tienda(tienda: str) -> Image.Image | None:
    """Logo de la tienda (estatico/img/tiendas/<tienda>.png, ya preparado para fondo oscuro) o None."""
    nombre = re.sub(r"[^a-z0-9]", "", tienda.lower())
    ruta = config.ESTATICO / "img" / "tiendas" / f"{nombre}.png"
    try:
        return Image.open(ruta).convert("RGBA")
    except OSError:
        return None


def _f(nombre: str, tam: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(TIPOS / nombre), tam)


def _ajusta(d: ImageDraw.ImageDraw, texto: str, nombre: str, tam: int, ancho: int, minimo: int = 20):
    """Fuente lo más grande posible (hasta tam) para que el texto quepa en ancho."""
    while tam > minimo and d.textlength(texto, font=_f(nombre, tam)) > ancho:
        tam -= 2
    return _f(nombre, tam)


def _euros(v: float) -> str:
    return f"{v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".") + "€"


def _bajar(url: str):
    """Descarga la foto imitando a Chrome (huella TLS con curl_cffi). ToysRus, tras Cloudflare, bloquea
    las IP de GitHub: si la descarga directa falla se repite por el proxy residencial (secreto PROXY_URL)."""
    from motor.fuentes.stock_web import PROXY, cffi, motivo
    cab = {"Accept": "image/avif,image/webp,image/*,*/*;q=0.8", "Accept-Language": "es-ES,es;q=0.9"}
    intentos = [None] + ([{"http": PROXY, "https": PROXY}] if PROXY else [])
    for proxies in intentos:
        try:
            if cffi:
                r = cffi.get(url, headers=cab, timeout=25, proxies=proxies, impersonate="chrome")
            else:
                cab["User-Agent"] = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                                     "(KHTML, like Gecko) Chrome/140.0 Safari/537.36")
                r = requests.get(url, headers=cab, timeout=25, proxies=proxies)
            if r.status_code == 200 and r.content[:4] != b"<!DO":
                return r
            print(f"[tarjeta] foto {'por proxy' if proxies else 'directa'}: HTTP {r.status_code}")
        except Exception as e:
            print(f"[tarjeta] foto {'por proxy' if proxies else 'directa'}: {motivo(e)}")
    raise IOError("foto no descargada")


def _foto(url: str) -> Image.Image | None:
    if not url:
        return None
    try:
        r = _bajar(url)
        img = Image.open(io.BytesIO(r.content))
        img.load()
        if img.mode in ("RGBA", "LA", "P"):
            img = img.convert("RGBA")
            fondo = Image.new("RGBA", img.size, BLANCO + (255,))
            img = Image.alpha_composite(fondo, img)
        return img.convert("RGB")
    except Exception as e:
        print(f"[tarjeta] no pude bajar la foto: {type(e).__name__}")
        return None


def urls_foto(c: dict) -> list[str]:
    """La foto de la tienda y, si falla, las del mismo producto (mismo EAN) en otras tiendas."""
    return list(dict.fromkeys(u for u in [c.get("imagen"), *(c.get("fotos") or [])] if u))


def foto_de(c: dict) -> Image.Image | None:
    for u in urls_foto(c):
        foto = _foto(u)
        if foto:
            return foto
    if c.get("modelo") in CONSOLAS:
        return Image.open(config.RAIZ / "recursos" / "consolas" / CONSOLAS[c["modelo"]]).convert("RGB")
    return None


def _pixeles(d: ImageDraw.ImageDraw, x0: int, y0: int, hacia_x: int, hacia_y: int):
    """Escalera de cuadraditos dorados que se desvanece (guiño retro)."""
    s = 16
    for i in range(6):
        for j in range(6 - i):
            a = (6 - i - j) / 7
            c = tuple(int(AZUL_OSC[k] + (ORO[k] - AZUL_OSC[k]) * a) for k in range(3))
            x = x0 + hacia_x * i * s
            y = y0 + hacia_y * j * s
            d.rectangle((min(x, x + hacia_x * (s - 3)), min(y, y + hacia_y * (s - 3)),
                         max(x, x + hacia_x * (s - 3)), max(y, y + hacia_y * (s - 3))), fill=c)


def nivel(c: dict) -> int:
    """Nivel de botín de 1 a 5 monedas: descuento y mínimo histórico."""
    n = 1 + sum(c["descuento"] >= x for x in (20, 35, 50, 65))
    return min(5, n + (1 if c.get("minimo_historico") else 0))


def _moneda(d: ImageDraw.ImageDraw, cx: int, cy: int, r: int, llena: bool):
    if llena:
        d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=ORO, outline=(150, 118, 20), width=3)
        d.ellipse((cx - r + 7, cy - r + 7, cx + r - 7, cy + r - 7), outline=(232, 200, 90), width=3)
        d.text((cx, cy + 1), "B", font=_f("Anton-Regular.ttf", int(r * 1.1)), fill=(150, 118, 20), anchor="mm")
    else:
        d.ellipse((cx - r, cy - r, cx + r, cy + r), outline=AZUL, width=4)


def generar(c: dict) -> bytes:
    foto = foto_de(c)
    if foto is None:
        raise SinFoto(c["titulo"][:60])
    img = Image.new("RGB", (W, H), AZUL_OSC)
    d = ImageDraw.Draw(img)

    # ---- cabecera: logo + descuento
    try:  # logo del cofre (estatico/img/logo-512.png)
        marca = Image.open(config.ESTATICO / "img" / "logo-512.png").convert("RGBA").resize((104, 104), Image.LANCZOS)
        img.paste(marca, (34, 10), marca)
    except OSError:
        _pixeles(d, 6, 6, 1, 1)
    logo = _f("Anton-Regular.ttf", 76)
    x = 156
    d.text((x, 62), "BOTÍN", font=logo, fill=BLANCO, anchor="lm")
    x += d.textlength("BOTÍN ", font=logo)
    d.text((x, 62), "GAMER", font=logo, fill=ORO, anchor="lm")

    dto = c.get("etiqueta") or (f"-{c['descuento']}%" if c.get("descuento") else "CHOLLO")
    fd = _f("Anton-Regular.ttf", 64)
    wd = d.textlength(dto, font=fd)
    d.rounded_rectangle((W - 60 - wd - 44, 18, W - 60, 108), radius=45, fill=ORO)
    d.text((W - 60 - (wd + 44) / 2, 62), dto, font=fd, fill=AZUL_OSC, anchor="mm")

    # ---- panel con la foto
    px0, py0, px1, py1 = 40, 130, W - 40, 740
    d.rounded_rectangle((px0, py0, px1, py1), radius=30, fill=BLANCO)
    if foto.width / foto.height > 1.4:
        # portada apaisada (juegos digitales): llena todo el panel, recortada y con las esquinas redondas
        pw, ph = px1 - px0, py1 - py0
        k = max(pw / foto.width, ph / foto.height)
        foto = foto.resize((round(foto.width * k), round(foto.height * k)), Image.LANCZOS)
        x, y = (foto.width - pw) // 2, (foto.height - ph) // 2
        foto = foto.crop((x, y, x + pw, y + ph))
        mascara = Image.new("L", (pw, ph), 0)
        ImageDraw.Draw(mascara).rounded_rectangle((0, 0, pw - 1, ph - 1), radius=30, fill=255)
        img.paste(foto, (px0, py0), mascara)
    else:
        # con «AHORRAS» arriba a la izquierda, la foto va debajo para que la etiqueta no la tape
        arriba = 100 if c["precio_ref"] - c["precio"] >= 1 else 25
        caja_w, caja_h = px1 - px0 - 50, py1 - py0 - arriba - 25
        foto.thumbnail((caja_w, caja_h), Image.LANCZOS)
        if foto.width < caja_w * 0.6 and foto.height < caja_h * 0.6:  # fotos pequeñas: ampliar algo
            k = min(caja_w * 0.8 / foto.width, caja_h * 0.8 / foto.height)
            foto = foto.resize((int(foto.width * k), int(foto.height * k)), Image.LANCZOS)
        img.paste(foto, (px0 + (px1 - px0 - foto.width) // 2, py0 + arriba + (caja_h - foto.height) // 2))

    ahorro = c["precio_ref"] - c["precio"]
    if ahorro >= 1:
        fa_ = _f("Anton-Regular.ttf", 44)
        t = f"AHORRAS {_euros(ahorro).replace(',00€', '€')}"
        wt = d.textlength(t, font=fa_)
        d.rounded_rectangle((px0 + 24, py0 + 22, px0 + 24 + wt + 44, py0 + 90), radius=16, fill=AZUL_OSC)
        d.text((px0 + 46 + wt / 2, py0 + 56), t, font=fa_, fill=ORO, anchor="mm")

    if c.get("minimo_historico"):
        fm = _f("Barlow-Bold.ttf", 30)
        t = "MÍNIMO HISTÓRICO"
        wm = d.textlength(t, font=fm)
        d.rounded_rectangle((px0 + 24, py1 - 70, px0 + 24 + wm + 40, py1 - 22), radius=24, fill=VERDE)
        d.text((px0 + 44 + wm / 2, py1 - 46), t, font=fm, fill=BLANCO, anchor="mm")

    # ---- pie: tienda a la izquierda, precio a la derecha
    izq_w = 450
    logo = logo_tienda(c["tienda"])
    if logo:
        logo.thumbnail((izq_w, 110), Image.LANCZOS)
        img.paste(logo, (60, 840 - logo.height // 2), logo)
    else:
        ft = _ajusta(d, c["tienda"].upper(), "Anton-Regular.ttf", 104, izq_w)
        d.text((60, 840), c["tienda"].upper(), font=ft, fill=BLANCO, anchor="lm")
    extra = " · ".join(x for x in (f"CON CÓDIGO {c['cupon']}" if c.get("cupon") else "",
                                   c.get("plataforma"), c.get("categoria"),
                                   "ENVÍO DESDE ESPAÑA" if c.get("envio_espana") else "") if x)
    if extra:
        fe = _ajusta(d, extra, "Barlow-SemiBold.ttf", 34, izq_w)
        d.text((62, 918), extra, font=fe, fill=ORO_CLARO, anchor="lm")
    d.text((62, 975), "NIVEL DE BOTÍN", font=_f("Barlow-Bold.ttf", 26), fill=GRIS, anchor="lm")
    n = nivel(c)
    for i in range(5):
        _moneda(d, 86 + i * 66, 1028, 26, i < n)

    pill = (540, 880, W - 40, 1040)
    d.rounded_rectangle(pill, radius=80, fill=ORO)
    precio = _euros(c["precio"])
    fp = _ajusta(d, precio, "Anton-Regular.ttf", 130, pill[2] - pill[0] - 70)
    d.text(((pill[0] + pill[2]) / 2, (pill[1] + pill[3]) / 2 - 4), precio, font=fp, fill=AZUL_OSC, anchor="mm")

    cx = (pill[0] + pill[2]) / 2
    if c["precio_ref"] <= c["precio"]:  # publicado a mano sin precio «antes»: no hay nada que tachar
        _pixeles(d, W - 22, H - 22, -1, -1)
        salida = io.BytesIO()
        img.save(salida, "PNG", optimize=True)
        return salida.getvalue()
    antes = _euros(c["precio_ref"])
    fa = _f("Barlow-Bold.ttf", 64)
    if c.get("tienda_ref"):  # chollo entre tiendas: se compara con el precio de otra tienda
        fr = _ajusta(d, f"EN {c['tienda_ref'].upper()}", "Barlow-Bold.ttf", 30, 440)
        d.text((cx, 778), f"EN {c['tienda_ref'].upper()}", font=fr, fill=GRIS, anchor="mm")
    d.text((cx, 830), antes, font=fa, fill=GRIS, anchor="mm")
    wa = d.textlength(antes, font=fa)
    d.line((cx - wa / 2 - 8, 852, cx + wa / 2 + 8, 806), fill=ROJO, width=8)

    _pixeles(d, W - 22, H - 22, -1, -1)

    salida = io.BytesIO()
    img.save(salida, "PNG", optimize=True)
    return salida.getvalue()


MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto",
         "septiembre", "octubre", "noviembre", "diciembre"]


def _lineas(d: ImageDraw.ImageDraw, texto: str, fuente, ancho: int, maximo: int = 2) -> list[str]:
    """Parte el texto en líneas que quepan en ancho (la última con «…» si no cabe todo)."""
    palabras, lineas, actual = texto.split(), [], ""
    for p in palabras:
        prueba = f"{actual} {p}".strip()
        if d.textlength(prueba, font=fuente) <= ancho:
            actual = prueba
            continue
        lineas.append(actual)
        actual = p
        if len(lineas) == maximo:
            break
    if len(lineas) < maximo and actual:
        lineas.append(actual)
    usadas = " ".join(lineas).split()
    if len(usadas) < len(palabras):
        ultima = lineas[-1]
        while ultima and d.textlength(ultima + "…", font=fuente) > ancho:
            ultima = ultima[:-1]
        lineas[-1] = ultima.rstrip(" -–,·") + "…"
    return lineas


def resumen(chollos: list[dict], dia) -> bytes:
    """Foto resumen para Instagram (1080x1350, 4:5): los mejores chollos del día en filas."""
    RW, RH = 1080, 1350
    img = Image.new("RGB", (RW, RH), AZUL_OSC)
    d = ImageDraw.Draw(img)
    _pixeles(d, RW - 22, RH - 22, -1, -1)

    # cabecera
    try:
        marca = Image.open(config.ESTATICO / "img" / "logo-512.png").convert("RGBA").resize((96, 96), Image.LANCZOS)
        img.paste(marca, (40, 34), marca)
    except OSError:
        pass
    n = len(chollos)
    titulo = _f("Anton-Regular.ttf", 74)
    d.text((156, 82), f"LOS {n} CHOLLOS", font=titulo, fill=BLANCO, anchor="lm")
    x = 156 + d.textlength(f"LOS {n} CHOLLOS ", font=titulo)
    d.text((x, 82), "DE HOY", font=titulo, fill=ORO, anchor="lm")
    d.text((158, 146), f"{dia.day} de {MESES[dia.month - 1]} · Botín Gamer", font=_f("Barlow-SemiBold.ttf", 30),
           fill=GRIS, anchor="lm")

    # filas
    sep, y = 16, 196
    alto = min(240, (RH - y - 110 - sep * (n - 1)) // max(n, 1))   # las filas llenan el hueco
    f_tit = _f("Barlow-Bold.ttf", 34)
    f_tienda = _f("Barlow-SemiBold.ttf", 26)
    for i, c in enumerate(chollos):
        d.rounded_rectangle((32, y, RW - 32, y + alto), radius=22, fill=AZUL)
        # número
        d.text((70, y + alto // 2), str(i + 1), font=_f("Anton-Regular.ttf", 64), fill=ORO, anchor="mm")
        # foto en panel blanco
        px, lado = 108, alto - 32
        d.rounded_rectangle((px, y + 16, px + lado, y + 16 + lado), radius=14, fill=BLANCO)
        foto = foto_de(c)
        if foto:
            foto.thumbnail((lado - 16, lado - 16), Image.LANCZOS)
            img.paste(foto, (px + (lado - foto.width) // 2, y + 16 + (lado - foto.height) // 2))
        # texto
        tx = px + lado + 24
        ancho_txt = RW - 32 - 250 - tx
        lineas = _lineas(d, c["titulo"], f_tit, ancho_txt)
        ty = y + 30
        for l in lineas:
            d.text((tx, ty), l, font=f_tit, fill=BLANCO)
            ty += 42
        d.text((tx, y + alto - 30), c["tienda"], font=f_tienda, fill=GRIS, anchor="ls")
        # precio a la derecha
        dx = RW - 56
        pd = f"-{c['descuento']}%"
        fp = _f("Anton-Regular.ttf", 34)
        wpd = d.textlength(pd, font=fp)
        d.rounded_rectangle((dx - wpd - 28, y + 22, dx, y + 72), radius=25, fill=ORO)
        d.text((dx - 14, y + 47), pd, font=fp, fill=AZUL_OSC, anchor="rm")
        precio = _ajusta(d, _euros(c["precio"]), "Anton-Regular.ttf", 62, 230)
        d.text((dx, y + alto - 28), _euros(c["precio"]), font=precio, fill=ORO, anchor="rs")
        if c.get("precio_ref") and not c.get("tienda_ref"):
            antes = _euros(c["precio_ref"])
            fa = _f("Barlow-SemiBold.ttf", 28)
            ay = y + alto - 98
            d.text((dx, ay), antes, font=fa, fill=GRIS, anchor="rm")
            wa = d.textlength(antes, font=fa)
            d.line((dx - wa - 2, ay + 3, dx + 2, ay + 3), fill=ROJO, width=3)
        y += alto + sep

    # pie
    d.text((RW // 2, RH - 52), "Todos los chollos al momento en Telegram: t.me/BotinGamer",
           font=_f("Barlow-Bold.ttf", 30), fill=ORO_CLARO, anchor="mm")
    out = io.BytesIO()
    img.save(out, "JPEG", quality=88)
    return out.getvalue()


def portada_carrusel(chollos: list[dict], dia) -> bytes:
    """Primera foto del carrusel de Instagram (1080x1080): título, fecha y las fotos de los chollos
    en cuadrícula con su descuento; el resto de fotos del carrusel son las tarjetas de cada chollo."""
    img = Image.new("RGB", (W, H), AZUL_OSC)
    d = ImageDraw.Draw(img)
    _pixeles(d, W - 22, H - 22, -1, -1)
    try:
        marca = Image.open(config.ESTATICO / "img" / "logo-512.png").convert("RGBA").resize((120, 120), Image.LANCZOS)
        img.paste(marca, (54, 52), marca)
    except OSError:
        pass
    n = len(chollos)
    grande = _f("Anton-Regular.ttf", 104)
    d.text((196, 88), f"LOS {n} CHOLLOS", font=grande, fill=BLANCO, anchor="lm")
    d.text((196, 196), "DE HOY", font=grande, fill=ORO, anchor="lm")
    x = 196 + d.textlength("DE HOY  ", font=grande)
    d.text((x, 214), f"{dia.day} de {MESES[dia.month - 1]}", font=_f("Barlow-Bold.ttf", 40), fill=GRIS, anchor="ls")

    # cuadrícula de fotos (4 por fila)
    cols, lado, hueco = 4, 228, 20
    x0 = (W - cols * lado - (cols - 1) * hueco) // 2
    y0 = 300
    fb = _f("Anton-Regular.ttf", 34)
    for i, c in enumerate(chollos[:8]):
        fx = x0 + (i % cols) * (lado + hueco)
        fy = y0 + (i // cols) * (lado + hueco)
        d.rounded_rectangle((fx, fy, fx + lado, fy + lado), radius=18, fill=BLANCO)
        foto = foto_de(c)
        if foto:
            foto.thumbnail((lado - 24, lado - 24), Image.LANCZOS)
            img.paste(foto, (fx + (lado - foto.width) // 2, fy + (lado - foto.height) // 2))
        else:
            for k, l in enumerate(_lineas(d, c["titulo"], _f("Barlow-Bold.ttf", 26), lado - 24, 4)):
                d.text((fx + 12, fy + 14 + k * 32), l, font=_f("Barlow-Bold.ttf", 26), fill=AZUL_OSC)
        pd = f"-{c['descuento']}%"
        wpd = d.textlength(pd, font=fb)
        d.rounded_rectangle((fx + lado - wpd - 30, fy + lado - 56, fx + lado - 8, fy + lado - 10), radius=23, fill=ORO)
        d.text((fx + lado - 19, fy + lado - 33), pd, font=fb, fill=AZUL_OSC, anchor="rm")

    # pie: desliza
    py = y0 + 2 * lado + hueco + 60
    fd = _f("Anton-Regular.ttf", 56)
    txt = "DESLIZA PARA VERLOS  ›"
    wt = d.textlength(txt, font=fd)
    d.rounded_rectangle(((W - wt) / 2 - 40, py, (W + wt) / 2 + 40, py + 92), radius=46, fill=ORO)
    d.text((W / 2, py + 46), txt, font=fd, fill=AZUL_OSC, anchor="mm")
    d.text((W / 2, py + 140), "Todos al momento en Telegram: t.me/BotinGamer", font=_f("Barlow-Bold.ttf", 30),
           fill=ORO_CLARO, anchor="mm")
    out = io.BytesIO()
    img.save(out, "JPEG", quality=88)
    return out.getvalue()
