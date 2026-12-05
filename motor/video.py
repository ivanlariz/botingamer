"""Vídeos cortos verticales (Reels, Shorts, TikTok) hechos solos con los datos del motor.

Primer formato, «el parte de la PS5»: ¿hay PS5 hoy?, cómo está cada modelo en las tiendas,
dónde ha vuelto más este mes y cuánto cuesta de segunda mano en Wallapop. Todo sale de
datos/ (stock, historial y segunda mano), con voz (edge-tts) y nuestras propias imágenes:
nada de tráilers ni fotos ajenas más allá de la foto oficial del producto.

    python -m motor.video                  -> videos/parte-ps5-AAAA-MM-DD.mp4 (+ .txt con el texto del post)

Necesita ffmpeg y el paquete edge-tts.
"""
import asyncio
import shutil
import subprocess
import tempfile
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from PIL import Image, ImageDraw

from motor import config, stock
from motor.fuentes.stock_web import MODELOS, PVP
from motor.tarjeta import AZUL, AZUL_OSC, BLANCO, GRIS, ORO, ROJO, VERDE, _ajusta, _euros, _f, _foto

W, H = 1080, 1920
VOZ = "es-ES-AlvaroNeural"
CARPETA = config.RAIZ / "videos"
FOTOS = {"PS5 Digital": "https://gmedia.playstation.com/is/image/SIEPDC/PlayStation5-Digital-CFI2100-06-1x1-01-09apr26$en?$native--t$",
         "PS5 con lector": "https://gmedia.playstation.com/is/image/SIEPDC/PS5Console-CFI2100-06-1x1-01-09apr26$en?$native--t$"}
DIAS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]
MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre",
         "octubre", "noviembre", "diciembre"]


def _e(v: float) -> str:
    """Precio corto para pantalla: 750 -> «750 €», 599.99 -> «599,99 €»."""
    return f"{v:,.0f} €".replace(",", ".") if float(v).is_integer() else _euros(v)


def _num(v: float) -> str:
    """Para la voz: 599.99 -> «599 con 99»; 750 -> «750»."""
    e, c = int(v), round((v - int(v)) * 100)
    return f"{e} con {c:02d}" if c else f"{e}"


# ── lienzo ───────────────────────────────────────────────────────────────────────────────
def _base() -> tuple[Image.Image, ImageDraw.ImageDraw]:
    im = Image.new("RGB", (W, H), AZUL_OSC)
    d = ImageDraw.Draw(im)
    for y in range(0, H, 6):  # degradado suave hacia abajo
        t = y / H
        d.line([(0, y), (W, y)], fill=tuple(int(AZUL_OSC[i] * (1 - t) + AZUL[i] * t) for i in range(3)), width=6)
    try:
        logo = Image.open(config.ESTATICO / "img" / "logo-512.png").convert("RGBA").resize((96, 96), Image.LANCZOS)
        im.paste(logo, (60, 70), logo)
    except OSError:
        pass
    d.text((172, 88), "BOTÍN GAMER", font=_f("Anton-Regular.ttf", 54), fill=BLANCO)
    d.rectangle((0, H - 18, W, H), fill=ORO)
    d.text((W // 2, H - 90), "botingamer.es", font=_f("Barlow-Bold.ttf", 44), fill=GRIS, anchor="mm")
    return im, d


def _titulo(d, texto: str, y: int, tam: int = 150, color=BLANCO) -> int:
    for linea in texto.split("\n"):
        f = _ajusta(d, linea, "Anton-Regular.ttf", tam, W - 120, 60)
        d.text((W // 2, y), linea, font=f, fill=color, anchor="mt")
        y += int(f.size * 1.08)
    return y + 30


def _pastilla(d, texto: str, y: int, fondo, color=BLANCO, tam: int = 64) -> int:
    f = _f("Anton-Regular.ttf", tam)
    caja = d.textbbox((0, 0), texto, font=f)
    ancho = caja[2] - caja[0] + 80
    x0 = (W - ancho) // 2
    d.rounded_rectangle((x0, y, x0 + ancho, y + tam + 50), radius=24, fill=fondo)
    d.text((W // 2, y + (tam + 50) // 2), texto, font=f, fill=color, anchor="mm")
    return y + tam + 50


def _foto_en(im, url: str, caja: tuple[int, int, int, int]):
    img = _foto(url)
    if not img:
        return
    x0, y0, x1, y1 = caja
    fondo = Image.new("RGB", (x1 - x0, y1 - y0), BLANCO)
    img.thumbnail((x1 - x0 - 60, y1 - y0 - 60), Image.LANCZOS)
    fondo.paste(img, ((fondo.width - img.width) // 2, (fondo.height - img.height) // 2))
    mascara = Image.new("L", fondo.size, 0)
    ImageDraw.Draw(mascara).rounded_rectangle((0, 0, fondo.width, fondo.height), radius=40, fill=255)
    im.paste(fondo, (x0, y0), mascara)


# ── guion del parte de la PS5 ────────────────────────────────────────────────────────────
def guion_parte_ps5() -> tuple[list[tuple[Image.Image, str]], str]:
    """Escenas (imagen, texto que se lee) y el texto del post."""
    r = stock.resumen_web()
    sm = stock.segunda_mano_web()
    ahora = datetime.now(ZoneInfo(config.ZONA))
    hoy = f"{DIAS[ahora.weekday()]} {ahora.day} de {MESES[ahora.month - 1]}"
    tiendas = len(r["revision"].get("tiendas") or []) or 10
    escenas = []

    hay = {m: [e for e in r["filas"].get(m, []) if e["disponible"] and stock.a_precio_de_tienda(e)] for m in MODELOS}
    con = [m for m in MODELOS if hay[m]]

    # 1. gancho
    im, d = _base()
    y = _titulo(d, "¿HAY PS5\nHOY?", 420, 230)
    _pastilla(d, hoy.upper(), y + 40, ORO, AZUL_OSC, 58)
    d.text((W // 2, y + 260), f"Hemos mirado {tiendas} tiendas", font=_f("Barlow-Bold.ttf", 58), fill=BLANCO, anchor="mm")
    _foto_en(im, FOTOS["PS5 con lector"], (190, 1130, 890, 1700))
    escenas.append((im, f"¿Hay PS5 hoy, {hoy}? Hemos mirado {tiendas} tiendas. Este es el parte."))

    # 2. los modelos con stock, uno a uno (es la noticia)
    for m in con:
        im, d = _base()
        y = _titulo(d, m.upper(), 300, 130)
        d.text((W // 2, y), f"Precio oficial: {_e(PVP[m])}", font=_f("Barlow-Bold.ttf", 52), fill=GRIS, anchor="mt")
        foto = FOTOS.get(m) or next((e.get("imagen") for e in r["filas"].get(m, []) if e.get("imagen")), "")
        _foto_en(im, foto, (190, y + 110, 890, y + 710))
        y += 790
        mejor = hay[m][0]
        tiendas_m = sorted({e["tienda"] for e in hay[m]})
        y = _pastilla(d, "HAY STOCK", y, VERDE, BLANCO, 80)
        d.text((W // 2, y + 40), ", ".join(tiendas_m), font=_f("Barlow-Bold.ttf", 56), fill=BLANCO, anchor="mt")
        d.text((W // 2, y + 120), f"desde {_e(mejor['precio'])}", font=_f("Anton-Regular.ttf", 96), fill=ORO, anchor="mt")
        escenas.append((im, f"¡La {m} ha vuelto! Hay stock en {' y '.join(tiendas_m)}, desde {_num(mejor['precio'])} euros. Corre, que vuela."))

    # 2b. el resto, juntos
    sin = [m for m in MODELOS if m not in con]
    if sin:
        im, d = _base()
        y = _titulo(d, "AGOTADAS" if len(sin) > 1 else "AGOTADA", 290, 200, ROJO)
        d.text((W // 2, y), "a precio oficial, en todas las tiendas", font=_f("Barlow-Bold.ttf", 52), fill=BLANCO, anchor="mt")
        y += 180
        for m in sin:
            d.rounded_rectangle((70, y, W - 70, y + 330), radius=30, fill=AZUL)
            foto = FOTOS.get(m) or next((e.get("imagen") for e in r["filas"].get(m, []) if e.get("imagen")), "")
            _foto_en(im, foto, (100, y + 30, 370, y + 300))
            d.text((410, y + 80), m, font=_f("Anton-Regular.ttf", 76), fill=BLANCO)
            d.text((410, y + 200), f"oficial {_e(PVP[m])}", font=_f("Barlow-Bold.ttf", 48), fill=GRIS)
            cx, cy = W - 150, y + 165  # aspa roja dibujada (las fuentes no traen ✘)
            d.line((cx - 40, cy - 40, cx + 40, cy + 40), fill=ROJO, width=18)
            d.line((cx - 40, cy + 40, cx + 40, cy - 40), fill=ROJO, width=18)
            y += 380
        nombres = " ni la ".join(sin) if len(sin) == 2 else ", ".join(sin[:-1]) + " ni la " + sin[-1] if len(sin) > 2 else sin[0]
        escenas.append((im, (f"Ni la {nombres}: agotadas a precio oficial en todas las tiendas." if len(sin) > 1
                             else f"La {sin[0]}, agotada a precio oficial en todas las tiendas.")))

    # 3. dónde vuelve más (si hay historial)
    dt = r["dias_tienda"]
    if dt and r["dias"] >= 7:  # con pocos días el ranking no dice nada
        im, d = _base()
        y = _titulo(d, "¿DÓNDE VUELVE\nMÁS?", 320, 150)
        d.text((W // 2, y + 10), f"Días con stock en los últimos {r['dias']}", font=_f("Barlow-Bold.ttf", 50), fill=GRIS, anchor="mt")
        y += 140
        maximo = max(dt.values())
        top = sorted(dt.items(), key=lambda x: -x[1])[:5]
        for t, n in top:
            d.text((90, y), t, font=_f("Barlow-Bold.ttf", 58), fill=BLANCO)
            largo = int(560 * n / maximo)
            d.rounded_rectangle((90, y + 80, 90 + max(largo, 30), y + 130), radius=20, fill=ORO)
            d.text((90 + max(largo, 30) + 24, y + 105), f"{n} días", font=_f("Anton-Regular.ttf", 50), fill=ORO, anchor="lm")
            y += 190
        primera = top[0]
        escenas.append((im, f"¿Dónde vuelve más? En los últimos {r['dias']} días, {primera[0]} es la que más: "
                            f"{primera[1]} {'día' if primera[1] == 1 else 'días'} con stock."))

    # 4. segunda mano
    merc = sm.get("mercado") or {}
    if merc:
        from motor.fuentes.wallapop import BUEN_PRECIO
        im, d = _base()
        y = _titulo(d, "¿Y DE SEGUNDA\nMANO?", 320, 150)
        d.text((W // 2, y + 10), "Lo normal en Wallapop hoy", font=_f("Barlow-Bold.ttf", 52), fill=GRIS, anchor="mt")
        y += 150
        for m in MODELOS:
            if m not in merc:
                continue
            d.rounded_rectangle((70, y, W - 70, y + 230), radius=30, fill=AZUL)
            d.text((110, y + 40), m, font=_f("Barlow-Bold.ttf", 56), fill=BLANCO)
            d.text((110, y + 120), f"buen precio: hasta {_e(int(BUEN_PRECIO[m]))}", font=_f("Barlow-SemiBold.ttf", 44), fill=GRIS)
            d.text((W - 110, y + 115), _e(merc[m]["mediana"]), font=_f("Anton-Regular.ttf", 96), fill=ORO, anchor="rm")
            y += 270
        lector = merc.get("PS5 con lector") or next(iter(merc.values()))
        voz = (f"¿Y de segunda mano? En Guálapop, la PS5 con lector se anuncia de normal a unos {_num(lector['mediana'])} euros. "
               f"Por debajo de {_num(int(BUEN_PRECIO['PS5 con lector']))} es buen precio.")
        if sm.get("anuncios"):
            a = sm["anuncios"][0]
            voz += f" Hoy hemos encontrado una {a['modelo']} a {_num(a['precio'])} euros de un vendedor con {a['valoraciones']} valoraciones."
        escenas.append((im, voz))

    # 5. cierre
    im, d = _base()
    y = _titulo(d, "TE AVISAMOS\nAL MOMENTO", 520, 160, ORO)
    d.text((W // 2, y + 60), "Stock de PS5 cada 15 minutos", font=_f("Barlow-Bold.ttf", 58), fill=BLANCO, anchor="mt")
    y = _pastilla(d, "ENLACE EN EL PERFIL", y + 220, ORO, AZUL_OSC, 72)
    d.text((W // 2, y + 80), "Telegram: @BotinGamer", font=_f("Barlow-Bold.ttf", 56), fill=BLANCO, anchor="mt")
    escenas.append((im, "¿Quieres enterarte la próxima vez que vuelva? Te avisamos al momento por Telegram. "
                        "El enlace está en el perfil. Y tú, ¿la buscas Digital, con lector o Pro?"))

    estado = (f"Hay stock de {' y '.join(con)}" if con else "Agotada en todas las tiendas a precio oficial")
    post = (f"¿Hay PS5 hoy? Parte del {hoy} 📦\n\n{estado}. Lo revisamos cada 15 minutos en {tiendas} tiendas.\n\n"
            "¿La buscas Digital, con lector o Pro? 👇\n\n"
            "Stock en directo y aviso por Telegram: enlace en el perfil 👆\n\n"
            "#ps5 #stockps5 #playstation5 #chollos #gaming")
    return escenas, post


# ── montaje ──────────────────────────────────────────────────────────────────────────────
async def _voz(texto: str, destino: Path):
    import edge_tts
    await edge_tts.Communicate(texto, VOZ, rate="+15%").save(str(destino))


def _duracion(mp3: Path) -> float:
    salida = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(mp3)],
                            capture_output=True, text=True, check=True).stdout
    return float(salida.strip())


def montar(escenas: list[tuple[Image.Image, str]], destino: Path):
    tmp = Path(tempfile.mkdtemp(prefix="video_"))
    try:
        partes = []
        for i, (im, texto) in enumerate(escenas):
            png, mp3, mp4 = tmp / f"{i}.png", tmp / f"{i}.mp3", tmp / f"{i}.mp4"
            im.save(png)
            asyncio.run(_voz(texto, mp3))
            dur = _duracion(mp3) + 0.5
            frames = int(dur * 30)
            # zoom lento sobre cada escena para que no sea una foto fija
            subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-loop", "1", "-i", str(png), "-i", str(mp3),
                            "-filter_complex",
                            f"[0:v]scale=1112:1977,zoompan=z='min(1+0.0004*on,1.04)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)'"
                            f":d={frames}:s={W}x{H}:fps=30,format=yuv420p[v];[1:a]apad[a]",
                            "-map", "[v]", "-map", "[a]", "-t", f"{dur:.2f}", "-c:v", "libx264", "-preset", "veryfast",
                            "-crf", "23", "-c:a", "aac", "-b:a", "128k", "-ar", "44100", str(mp4)], check=True)
            partes.append(mp4)
        lista = tmp / "lista.txt"
        lista.write_text("".join(f"file '{p.as_posix()}'\n" for p in partes), encoding="utf-8")
        destino.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(lista),
                        "-c", "copy", "-movflags", "+faststart", str(destino)], check=True)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def parte_ps5() -> Path:
    escenas, post = guion_parte_ps5()
    hoy = datetime.now(ZoneInfo(config.ZONA)).date().isoformat()
    destino = CARPETA / f"parte-ps5-{hoy}.mp4"
    montar(escenas, destino)
    destino.with_suffix(".txt").write_text(post, encoding="utf-8")
    print(f"[video] {destino} ({len(escenas)} escenas)")
    return destino


if __name__ == "__main__":
    parte_ps5()
