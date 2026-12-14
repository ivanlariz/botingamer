"""Vídeos cortos verticales (Reels, Shorts, TikTok) hechos solos con los datos del motor.

Primer formato, «el parte de la PS5»: ¿hay PS5 hoy?, cómo está cada modelo en las tiendas,
dónde ha vuelto más este mes y cuánto cuesta de segunda mano en Wallapop. Todo sale de
datos/ (stock, historial y segunda mano), con voz (edge-tts) y nuestras propias imágenes:
nada de tráilers ni fotos ajenas más allá de la foto oficial del producto.

    python -m motor.video                  -> videos/parte-ps5-AAAA-MM-DD.mp4 (+ .txt con el texto del post)

Necesita ffmpeg y el paquete edge-tts.
"""
import asyncio
import os
import re
import shutil
import subprocess
import tempfile
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from PIL import Image, ImageDraw

from motor import chica, config, stock
from motor.fuentes.stock_web import MODELOS, PVP
from motor.tarjeta import AZUL, AZUL_OSC, BLANCO, GRIS, ORO, ROJO, VERDE, _ajusta, _euros, _f, _foto

RADAR_CHICA: list[str] = []   # frases de la chica para el radar (las rellena guion_radar_dia)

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

    # 1. gancho: con el dato del día si ha vuelto (es lo que engancha: «volvió 3 veces y duró 4 minutos»)
    avisos = stock.registro(dias=1)
    minutos = [int((datetime.fromisoformat(a["agotado"]) - datetime.fromisoformat(a["cuando"])).total_seconds() // 60) + 1
               for a in avisos if a.get("agotado")]
    im, d = _base()
    if avisos:
        veces = f"{len(avisos)} {'VEZ' if len(avisos) == 1 else 'VECES'}"
        y = _titulo(d, f"HOY HA VUELTO\n{veces}", 380, 190)
        _pastilla(d, f"LA MÁS CORTA DURÓ {min(minutos)} MIN" if minutos else hoy.upper(), y + 40, ORO, AZUL_OSC, 58)
        d.text((W // 2, y + 260), "¿Llegaste a tiempo?", font=_f("Barlow-Bold.ttf", 58), fill=BLANCO, anchor="mm")
        voz = (f"Hoy la PS5 ha vuelto {'una vez' if len(avisos) == 1 else f'{len(avisos)} veces'}"
               + (f", y la reposición más corta duró {min(minutos)} {'minuto' if min(minutos) == 1 else 'minutos'}." if minutos else ".")
               + " ¿Llegaste a tiempo? Este es el parte.")
    else:
        y = _titulo(d, "¿HAY PS5\nHOY?", 420, 230)
        _pastilla(d, hoy.upper(), y + 40, ORO, AZUL_OSC, 58)
        d.text((W // 2, y + 260), f"Hemos mirado {tiendas} tiendas", font=_f("Barlow-Bold.ttf", 58), fill=BLANCO, anchor="mm")
        voz = f"¿Hay PS5 hoy, {hoy}? Hemos mirado {tiendas} tiendas. Este es el parte."
    _foto_en(im, FOTOS["PS5 con lector"], (190, 1130, 890, 1700))
    escenas.append((im, voz))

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
    y = _titulo(d, "QUE NO SE\nTE ESCAPE\nLA PRÓXIMA", 400, 150, ORO)
    d.text((W // 2, y + 60), "Aviso en segundos, gratis", font=_f("Barlow-Bold.ttf", 58), fill=BLANCO, anchor="mt")
    y = _pastilla(d, "ÚNETE: t.me/BotinGamer", y + 220, ORO, AZUL_OSC, 72)
    d.text((W // 2, y + 80), "enlace en el perfil", font=_f("Barlow-Bold.ttf", 56), fill=BLANCO, anchor="mt")
    escenas.append((im, "La próxima no se te escapa: únete al canal de Telegram Botín Gamer y te avisamos en segundos, gratis. "
                        "El enlace está en el perfil. Y tú, ¿la buscas Digital, con lector o Pro?"))

    estado = (f"Hay stock de {' y '.join(con)}" if con else "Agotada en todas las tiendas a precio oficial")
    if avisos:
        estado = (f"Hoy ha vuelto {len(avisos)} {'vez' if len(avisos) == 1 else 'veces'}"
                  + (f" y la más corta duró {min(minutos)} min" if minutos else "") + f". Ahora: {estado[0].lower()}{estado[1:]}")
    post = (f"¿Hay PS5 hoy? Parte del {hoy} 📦\n\n{estado}. Lo revisamos cada 15 minutos en {tiendas} tiendas.\n\n"
            "🔔 Aviso en segundos, gratis: únete al Telegram t.me/BotinGamer\n\n"
            "¿La buscas Digital, con lector o Pro? 👇\n\n"
            "Stock en directo y aviso por Telegram: enlace en el perfil 👆\n\n"
            "#ps5 #stockps5 #playstation5 #chollos #gaming")
    return escenas, post


# ── montaje ──────────────────────────────────────────────────────────────────────────────
# cómo se dicen las marcas en voz (en pantalla salen bien escritas)
PRONUNCIA = [("Xtralife", "Extraláif"), ("Instant Gaming", "Instant Guéiming"), ("Epic Games", "Épic Guéims"),
             ("Steam", "Estím"), ("MediaMarkt", "Médiamarkt"), ("Wallapop", "Guálapop"), ("GOG", "Gog")]


# ElevenLabs (más natural): la cuenta de Dosmedia, plan Starter, 40.000 caracteres al mes compartidos
# con otros proyectos. Voz: el clon de la chica de Omni («Chica Botín Gamer (Omni)», ajustes «versión A»).
# Petición 10-dic-2026: nunca más la voz de Daniel (7QQzpAyzlKTVrRzQJmTE), siempre la de la chica.
ELEVEN_VOZ = os.environ.get("ELEVENLABS_VOZ", "k3IdadIRD32ExQ96WTfQ")


def _voz_eleven(texto: str, destino: Path) -> bool:
    clave = os.environ.get("ELEVENLABS_API_KEY")
    if not clave:
        return False
    import requests
    try:
        r = requests.post(f"https://api.elevenlabs.io/v1/text-to-speech/{ELEVEN_VOZ}?output_format=mp3_44100_128",
                          headers={"xi-api-key": clave},
                          json={"text": texto, "model_id": "eleven_multilingual_v2", "language_code": "es",
                                "voice_settings": {"stability": 0.30, "similarity_boost": 1.0, "style": 0,
                                                     "use_speaker_boost": True, "speed": 1.05}},
                          timeout=120)
    except requests.RequestException as e:
        print(f"[video] ElevenLabs no responde ({type(e).__name__}): voz de Edge")
        return False
    if not r.ok:
        print(f"[video] ElevenLabs {r.status_code}: voz de Edge")
        return False
    destino.write_bytes(r.content)
    return True


async def _voz(texto: str, destino: Path):
    for marca, dicho in PRONUNCIA:
        texto = texto.replace(marca, dicho)
    if _voz_eleven(texto, destino):
        return
    # el usuario quiere siempre la voz de ElevenLabs: Edge solo si se pide a propósito (VOZ_EDGE=1)
    if os.environ.get("VOZ_EDGE") != "1":
        raise RuntimeError("ElevenLabs no ha dado la voz (¿falta ELEVENLABS_API_KEY o saldo?): vídeo sin generar")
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



# ── utilidades comunes de los demás formatos ─────────────────────────────────────────────
def _parrafo(d, texto: str, y: int, fuente: str, tam: int, color, ancho: int = W - 140, max_lineas: int = 3) -> int:
    """Texto centrado partido en líneas que quepan en «ancho»."""
    f = _f(fuente, tam)
    lineas, actual = [], ""
    for palabra in texto.split():
        prueba = f"{actual} {palabra}".strip()
        if d.textlength(prueba, font=f) <= ancho:
            actual = prueba
        else:
            lineas.append(actual)
            actual = palabra
    lineas.append(actual)
    if len(lineas) > max_lineas:
        lineas = lineas[:max_lineas]
        lineas[-1] = lineas[-1].rstrip(" ,.-") + "…"
    for linea in lineas:
        d.text((W // 2, y), linea, font=f, fill=color, anchor="mt")
        y += int(tam * 1.2)
    return y


def _cierre(titulo: str, sub: str, voz: str) -> tuple[Image.Image, str]:
    im, d = _base()
    y = _titulo(d, titulo, 520, 160, ORO)
    d.text((W // 2, y + 30), sub, font=_f("Barlow-Bold.ttf", 56), fill=BLANCO, anchor="mt")
    y = _pastilla(d, "ENLACE EN EL PERFIL", y + 200, ORO, AZUL_OSC, 72)
    d.text((W // 2, y + 80), "Telegram: @BotinGamer", font=_f("Barlow-Bold.ttf", 56), fill=BLANCO, anchor="mt")
    return im, voz


def _hoy() -> str:
    a = datetime.now(ZoneInfo(config.ZONA))
    return f"{DIAS[a.weekday()]} {a.day} de {MESES[a.month - 1]}"


def _para_voz(titulo: str) -> str:
    """Quita del título lo que suena mal leído: plataforma entre guiones, paréntesis, códigos."""
    import re
    t = re.sub(r"\s*[-–|]\s*(PC|PS4|PS5|Xbox.*|Switch.*|Steam|Epic.*|EU|Europe)\b.*$", "", titulo, flags=re.I)
    t = re.sub(r"\(.*?\)|\[.*?\]", "", t)
    return re.sub(r"\s+", " ", t).strip()


# ── formato 2: los 3 mejores botines del día ─────────────────────────────────────────────
def _tipo(c: dict) -> str | None:
    from motor import main
    return main.tipo(c)


def _es_juego(c: dict) -> bool:
    return not _tipo(c) and not re.search(r"funko|figura|peluche|camiseta|taza|lego|tarjeta|suscripci|membres|estuche|funda|kit de|cargador|protector|soporte|cable|base de carga|bolsa", c["titulo"], re.I)


# tops temáticos: clave → (filtro, rótulo en pantalla, cómo lo dice la voz, título del post, hashtags)
TEMAS = {
    "ps5": (lambda c: c.get("plataforma") == "PS5" and _es_juego(c), "JUEGOS PS5\nREBAJADOS",
            "juegos de PS5 más rebajados", "Los juegos de PS5 más rebajados de hoy", "#ps5 #playstation5"),
    "switch": (lambda c: c.get("plataforma") in ("Switch", "Switch 2") and _es_juego(c), "JUEGOS SWITCH\nREBAJADOS",
               "juegos de Switch más rebajados", "Los juegos de Switch más rebajados de hoy", "#nintendoswitch #switch2"),
    "xbox": (lambda c: c.get("plataforma") in ("Xbox Series", "Xbox One") and _es_juego(c), "JUEGOS XBOX\nREBAJADOS",
             "juegos de Xbox más rebajados", "Los juegos de Xbox más rebajados de hoy", "#xbox #xboxseriesx"),
    "menos-10": (lambda c: c["precio"] < 10, "POR MENOS\nDE 10 €", "botines gamer por menos de 10 euros",
                 "Botines gamer por menos de 10 € hoy", "#chollos10euros"),
    "minimos": (lambda c: bool(c.get("minimo_historico")), "PRECIO MÁS\nBAJO EVER",
                "chollos en su precio más bajo de siempre", "Hoy en su precio más bajo de siempre", "#minimohistorico"),
    "perifericos": (lambda c: _tipo(c) in ("auriculares", "mando", "raton", "teclado", "volante", "alfombrilla"),
                    "PERIFÉRICOS\nREBAJADOS", "periféricos gaming más rebajados",
                    "Periféricos gaming rebajados hoy", "#setupgamer #perifericos"),
    "retro": (lambda c: c.get("plataforma") == "Retro", "RETRO\nREBAJADO", "chollos retro",
              "Chollos retro de hoy", "#retrogaming #retro"),
}
# tops de las 14:00, uno distinto cada día (0 = lunes)
TOPS_SEMANA = {0: "ps5", 1: "menos-10", 2: "switch", 3: "minimos", 4: "perifericos", 5: "xbox", 6: "retro"}


def guion_top_chollos(n: int = 3, tema: str = "") -> tuple[list, str]:
    import json
    chollos = json.loads((config.DATOS / "chollos.json").read_text(encoding="utf-8"))
    filtro, rotulo, dicho, titulo_post, tags = TEMAS[tema] if tema else (lambda c: True, "", "", "", "")
    elegidos, tiendas = [], set()
    for c in sorted(chollos, key=lambda c: -c.get("puntos", 0)):
        if c.get("imagen") and c.get("descuento", 0) >= 20 and not re.search(r"funko|figura|peluche|camiseta|taza", c["titulo"], re.I) and filtro(c) and (c["tienda"] not in tiendas or len(tiendas) >= n):
            elegidos.append(c)
            tiendas.add(c["tienda"])
        if len(elegidos) == n:
            break
    if tema and len(elegidos) < n:   # en un tema hay pocos: se repite tienda antes que quedarse corto
        validos = [c for c in sorted(chollos, key=lambda c: -c.get("puntos", 0)) if c not in elegidos and c.get("imagen")
                   and c.get("descuento", 0) >= 20 and filtro(c) and not re.search(r"funko|figura|peluche|camiseta|taza", c["titulo"], re.I)]
        elegidos += validos[:n - len(elegidos)]
    if len(elegidos) < n:
        raise RuntimeError(f"top {tema or 'chollos'}: solo {len(elegidos)} chollos que valgan")
    hoy = _hoy()
    escenas = []
    im, d = _base()
    y = _titulo(d, rotulo or f"{n} BOTINES\nDE HOY", 460, 190 if rotulo else 220)
    _pastilla(d, f"TOP {n} · {hoy.upper()}" if rotulo else hoy.upper(), y + 30, ORO, AZUL_OSC, 58)
    ahorro = sum((c.get("precio_ref") or c["precio"]) - c["precio"] for c in elegidos)
    d.text((W // 2, y + 250), f"Te ahorras {_e(round(ahorro))} entre los {n}", font=_f("Barlow-Bold.ttf", 58), fill=BLANCO, anchor="mm")
    intro = f"Top {n} de {dicho} hoy, {hoy}." if tema else f"Los {n} mejores botines gamer de hoy, {hoy}."
    escenas.append((im, f"{intro} Atento al número {n}."))
    for i, c in enumerate(elegidos, 1):
        im, d = _base()
        d.text((W // 2, 250), f"#{i}", font=_f("Anton-Regular.ttf", 140), fill=ORO, anchor="mt")
        _foto_en(im, c["imagen"], (110, 450, 970, 1000))
        y = _parrafo(d, c["titulo"], 1050, "Barlow-Bold.ttf", 56, BLANCO, max_lineas=2)
        antes = c.get("precio_ref") or c.get("precio_antes")
        y += 30
        d.text((W // 2, y), _e(c["precio"]), font=_f("Anton-Regular.ttf", 170), fill=ORO, anchor="mt")
        y += 210
        if antes and antes > c["precio"]:
            fa = _f("Barlow-Bold.ttf", 60)
            txt = f"antes {_e(antes)}"
            ancho = d.textlength(txt, font=fa)
            d.text((W // 2, y), txt, font=fa, fill=GRIS, anchor="mt")
            d.line((W // 2 - ancho / 2, y + 36, W // 2 + ancho / 2, y + 36), fill=ROJO, width=6)
            y += 100
        _pastilla(d, f"-{c['descuento']} % · {c['tienda'].upper()}", y, ROJO, BLANCO, 60)
        voz = f"Número {i}: {_para_voz(c['titulo'])}, a {_num(c['precio'])} euros en {c['tienda']}"
        voz += f", un {c['descuento']} por ciento menos." if c.get("descuento") else "."
        escenas.append((im, voz))
    escenas.append(_cierre("CADA DÍA,\nMÁS BOTINES", "Chollos gamer cada 15 minutos",
                           "Cada día publicamos los mejores chollos gamer en cuanto salen. El enlace está en el perfil. "
                           "¿Con cuál te quedas?"))
    post = ((f"{titulo_post} ({hoy}) 🏴‍☠️\n\n" if tema else f"Los {n} mejores botines gamer de hoy ({hoy}) 🏴‍☠️\n\n")
            + "\n".join(f"{i}. {c['titulo'][:60]} — {_e(c['precio'])} en {c['tienda']} (-{c['descuento']} %)"
                        for i, c in enumerate(elegidos, 1))
            + "\n\n¿Con cuál te quedas? 👇\n\nTodos los chollos: enlace en el perfil 👆\n\n"
            + (f"{tags} " if tags else "") + "#chollos #videojuegos #gaming #ofertas #publi")
    return escenas, post


# ── formato 3: ¿dónde está más barata la consola hoy? ────────────────────────────────────
def guion_precio_consola(slug: str = "switch-2") -> tuple[list, str]:
    import json
    datos = json.loads((config.DATOS / "consolas.json").read_text(encoding="utf-8"))[slug]
    nombre = datos["nombre"]
    mejor_por_tienda = {}
    for o in datos["ofertas"]:
        if o["tienda"] not in mejor_por_tienda or o["precio"] < mejor_por_tienda[o["tienda"]]["precio"]:
            mejor_por_tienda[o["tienda"]] = o
    ranking = sorted(mejor_por_tienda.values(), key=lambda o: o["precio"])[:4]
    hoy = _hoy()
    escenas = []
    im, d = _base()
    y = _titulo(d, f"¿DÓNDE ESTÁ\nMÁS BARATA LA\n{nombre.upper()}?", 380, 125)
    _pastilla(d, hoy.upper(), y + 20, ORO, AZUL_OSC, 58)
    foto = next((o["imagen"] for o in datos["ofertas"] if o.get("imagen")), "")
    _foto_en(im, foto, (160, y + 200, 920, y + 720))
    escenas.append((im, f"¿Dónde está más barata la {nombre} hoy? Hemos comparado {len(datos['ofertas'])} ofertas."))

    im, d = _base()
    y = _titulo(d, "PRECIO HOY", 280, 150)
    d.text((W // 2, y), "la más barata de cada tienda", font=_f("Barlow-Bold.ttf", 50), fill=GRIS, anchor="mt")
    y += 120
    for i, o in enumerate(ranking):
        alto = 300
        d.rounded_rectangle((70, y, W - 70, y + alto), radius=30, fill=VERDE if i == 0 else AZUL)
        d.text((110, y + 40), o["tienda"], font=_f("Anton-Regular.ttf", 72), fill=BLANCO)
        f_t = _f("Barlow-SemiBold.ttf", 40)
        t = o["titulo"]
        while d.textlength(t, font=f_t) > 560 and len(t) > 10:
            t = t[:-2]
        d.text((110, y + 150), t if t == o["titulo"] else t.rstrip() + "…", font=f_t, fill=GRIS if i else BLANCO)
        d.text((W - 110, y + alto // 2), _e(o["precio"]), font=_f("Anton-Regular.ttf", 100), fill=ORO, anchor="rm")
        y += alto + 30
    primera, ultima = ranking[0], ranking[-1]
    voz = f"La más barata hoy, en {primera['tienda']}: {_num(primera['precio'])} euros."
    if len(ranking) > 1:
        voz += f" Le sigue {ranking[1]['tienda']}, a {_num(ranking[1]['precio'])}."
    if ultima["precio"] - primera["precio"] >= 10:
        voz += f" Entre una tienda y otra hay hasta {_num(round(ultima['precio'] - primera['precio']))} euros de diferencia."
    escenas.append((im, voz))
    escenas.append(_cierre("COMPARA ANTES\nDE COMPRAR", "Precios de consolas, cada día",
                           f"Antes de comprar la {nombre}, compara: el precio cambia cada día. "
                           "El comparador está en el enlace del perfil. ¿Tú dónde la comprarías?"))
    post = (f"¿Dónde está más barata la {nombre} hoy? ({hoy}) 🎮\n\n"
            + "\n".join(f"{'🥇🥈🥉🏅'[i]} {o['tienda']}: {_e(o['precio'])}" for i, o in enumerate(ranking))
            + "\n\n¿Tú dónde la comprarías? 👇\n\nComparador de precios: enlace en el perfil 👆\n\n"
            + f"#{nombre.replace(' ', '').lower()} #{MARCA.get(slug, 'consolas')} #consolas #chollos #publi")
    return escenas, post


# ── formato 4: juegos gratis de la semana ────────────────────────────────────────────────
def guion_gratis() -> tuple[list, str]:
    import json
    g = json.loads((config.DATOS / "gratis.json").read_text(encoding="utf-8"))
    juegos = [j for lista in g.values() if isinstance(lista, list) for j in lista if isinstance(j, dict) and j.get("estado") == "ahora" and j.get("imagen")]
    # vídeo diario: solo si hay algún juego gratis nuevo en las últimas 24 h (si no, sería el de ayer repetido);
    # los nuevos van primero y luego los de más valor
    hace_un_dia = datetime.now(ZoneInfo(config.ZONA)) - timedelta(hours=24)
    def _nuevo(j):
        try:
            return datetime.fromisoformat(j["desde"].replace("Z", "+00:00")) >= hace_un_dia
        except (KeyError, TypeError, ValueError, AttributeError):
            return False
    if not any(_nuevo(j) for j in juegos):
        raise RuntimeError("no hay juegos gratis nuevos desde ayer")
    juegos.sort(key=lambda j: (not _nuevo(j), -(j.get("valor") or 0)))
    juegos = juegos[:4]
    total = sum(j.get("valor") or 0 for j in juegos)
    escenas = []
    im, d = _base()
    y = _titulo(d, "JUEGOS\nGRATIS", 420, 240, ORO)
    d.text((W // 2, y + 10), "para quedártelos para siempre", font=_f("Barlow-Bold.ttf", 58), fill=BLANCO, anchor="mt")
    if total:
        _pastilla(d, f"{_e(round(total))} EN JUEGOS, A 0 €", y + 150, VERDE, BLANCO, 66)
    escenas.append((im, f"Juegos gratis para quedártelos para siempre. Hoy hay {len(juegos)}"
                        + (f", que valen {_num(round(total))} euros." if total else ".")))
    for j in juegos:
        im, d = _base()
        _pastilla(d, j["tienda"].upper(), 260, AZUL, BLANCO, 64)
        _foto_en(im, j["imagen"], (70, 420, 1010, 950))
        y = _parrafo(d, j["titulo"], 1010, "Anton-Regular.ttf", 96, BLANCO, max_lineas=2)
        if j.get("valor"):
            fa = _f("Barlow-Bold.ttf", 64)
            txt = _e(j["valor"])
            ancho = d.textlength(txt, font=fa)
            d.text((W // 2 - 140, y + 90), txt, font=fa, fill=GRIS, anchor="mm")
            d.line((W // 2 - 140 - ancho / 2, y + 90, W // 2 - 140 + ancho / 2, y + 90), fill=ROJO, width=6)
            d.text((W // 2 + 120, y + 90), "GRATIS", font=_f("Anton-Regular.ttf", 110), fill=ORO, anchor="mm")
            y += 170
        hasta = j.get("hasta")
        if hasta:
            fin = datetime.fromisoformat(hasta.replace("Z", "+00:00")).astimezone(ZoneInfo(config.ZONA))
            d.text((W // 2, y + 60), f"hasta el {DIAS[fin.weekday()]} {fin.day} a las {fin:%H:%M}",
                   font=_f("Barlow-Bold.ttf", 52), fill=BLANCO, anchor="mt")
        voz = f"{_para_voz(j['titulo'])}, gratis en {j['tienda']}"
        if hasta:
            voz += f" hasta el {DIAS[fin.weekday()]} {fin.day}"
        voz += (f". Normalmente cuesta {_num(j['valor'])} euros." if j.get("valor") else ".")
        escenas.append((im, voz))
    escenas.append(_cierre("QUE NO SE TE\nESCAPE NINGUNO", "Avisamos de cada juego gratis",
                           "Cada vez que hay un juego gratis, lo avisamos al momento por Telegram. El enlace está en el perfil. "
                           "¿Cuál te vas a pillar?"))
    post = ("Juegos GRATIS para quedártelos para siempre 🎁\n\n"
            + "\n".join(f"🎮 {j['titulo']} ({j['tienda']})" + (f" — valor {_e(j['valor'])}" if j.get('valor') else "")
                        for j in juegos)
            + "\n\n¿Cuál te vas a pillar? 👇\n\nAviso de cada juego gratis: enlace en el perfil 👆\n\n#juegosgratis #epicgames #steam #pcgaming #gratis")
    return escenas, post


MARCA = {"ps5": "playstation", "ps5-pro": "playstation", "switch-2": "nintendo", "switch-oled": "nintendo",
         "xbox-series-x": "xbox", "xbox-series-s": "xbox", "steam-deck": "steamdeck"}

# ── formato promo: cómo vigilamos el stock de PS5 (reel para promocionar, a mano) ─────────
def _chips(d, nombres: list[str], y: int, tam: int = 50) -> int:
    """Nombres en pastillas, repartidos en filas centradas."""
    f = _f("Barlow-Bold.ttf", tam)
    filas, fila, ancho = [], [], 0
    for n in nombres:
        w = d.textlength(n, font=f) + 70
        if fila and ancho + w + 24 > W - 100:
            filas.append((fila, ancho))
            fila, ancho = [], 0
        fila.append((n, w))
        ancho += w + (24 if ancho else 0)
    filas.append((fila, ancho))
    for fila, ancho in filas:
        x = (W - ancho) // 2
        for n, w in fila:
            d.rounded_rectangle((x, y, x + w, y + tam + 44), radius=(tam + 44) // 2, fill=AZUL, outline=ORO, width=3)
            d.text((x + w / 2, y + (tam + 44) / 2), n, font=f, fill=BLANCO, anchor="mm")
            x += w + 24
        y += tam + 44 + 24
    return y


def _burbuja(im, d, y: int, lineas: list[tuple[str, str, int, tuple]], alto: int):
    """Mensaje tipo Telegram: caja oscura redondeada con líneas (texto, fuente, tamaño, color)."""
    x0, x1 = 90, W - 90
    d.rounded_rectangle((x0, y, x1, y + alto), radius=36, fill=(23, 33, 48), outline=(60, 80, 110), width=2)
    yy = y + 40
    for texto, fuente, tam, color in lineas:
        d.text((x0 + 44, yy), texto, font=_f(fuente, tam), fill=color)
        yy += int(tam * 1.35)


def guion_promo_stock() -> tuple[list, str]:
    """Reel de promoción: qué hacemos con el stock de PS5 (nueva en 9 tiendas y de segunda mano en
    Wallapop) y que se active el aviso en Telegram. Los datos de Wallapop salen de datos/."""
    from motor.fuentes.stock_web import FICHAS
    tiendas = list(dict.fromkeys(t for t, _, _ in FICHAS))
    escenas = []

    # 1. gancho
    im, d = _base()
    _foto_en(im, FOTOS["PS5 con lector"], (190, 330, W - 190, 1030))
    y = _titulo(d, "¿BUSCAS\nUNA PS5?", 1090, 190, ORO)
    _pastilla(d, "AGOTADA EN TODAS PARTES", y + 10, ROJO, BLANCO, 64)
    escenas.append((im, "¿Buscas una PS5 y está agotada en todas partes? La buscamos por ti."))

    # 2. las tiendas
    im, d = _base()
    y = _titulo(d, f"VIGILAMOS\n{len(tiendas)} TIENDAS", 300, 170, BLANCO)
    y = _pastilla(d, "CADA 15 MINUTOS", y + 10, ORO, AZUL_OSC, 70)
    _chips(d, tiendas, y + 90, 50)
    escenas.append((im, f"Vigilamos {len(tiendas)} tiendas cada quince minutos: GAME, MediaMarkt, Amazon, El Corte Inglés y más."))

    # 3. también packs y marketplace
    im, d = _base()
    y = _titulo(d, "NO SOLO\nLA CONSOLA", 330, 170, BLANCO)
    for texto in ["Consola suelta", "Packs con juego", "Packs con 2.º mando", "Día y noche"]:
        f = _f("Barlow-Bold.ttf", 64)
        d.rounded_rectangle((140, y, W - 140, y + 130), radius=30, fill=AZUL)
        d.ellipse((180, y + 45, 220, y + 85), fill=VERDE)
        d.text((250, y + 65), texto, font=f, fill=BLANCO, anchor="lm")
        y += 160
    escenas.append((im, "Y también los packs, que es donde más sale el stock."))

    # 4. aviso en Telegram
    im, d = _base()
    y = _titulo(d, "TE AVISAMOS\nAL MOMENTO", 300, 170, ORO)
    _burbuja(im, d, y + 40, [("Botín Gamer", "Barlow-Bold.ttf", 46, (110, 180, 255)),
                             ("🚨 ¡HAY STOCK DE PS5 DIGITAL!".replace("🚨 ", ""), "Anton-Regular.ttf", 66, BLANCO),
                             ("Consola PS5 Slim Digital", "Barlow-SemiBold.ttf", 48, (220, 228, 240)),
                             ("599,99 € · MediaMarkt", "Barlow-Bold.ttf", 52, ORO),
                             ("Comprar ahora ›", "Barlow-Bold.ttf", 52, (110, 180, 255))], 470)
    d.text((W // 2, y + 540), "ejemplo de aviso", font=_f("Barlow-SemiBold.ttf", 36), fill=GRIS, anchor="mt")
    _pastilla(d, "GRATIS EN TELEGRAM", y + 620, ORO, AZUL_OSC, 70)
    escenas.append((im, "Cuando vuelve, te avisamos al momento en Telegram, con el enlace para comprarla."))

    # 5. segunda mano en Wallapop (datos reales)
    sm = stock.segunda_mano_web()
    merc = sm.get("mercado", {})
    # ejemplo creíble: ahorro de 50 a 250 € frente a lo normal y, entre esos, el vendedor más valorado
    creibles = [x for x in sm.get("anuncios", [])
                if 50 <= (merc.get(x["modelo"]) or {}).get("mediana", 0) - x["precio"] <= 250]
    a = max(creibles, key=lambda x: x["valoraciones"], default=None)
    im, d = _base()
    y = _titulo(d, "¿Y DE SEGUNDA\nMANO?", 300, 160, BLANCO)
    if a:
        ahorro = merc[a["modelo"]]["mediana"] - a["precio"]
        x0, x1, yc = 110, W - 110, y + 40
        d.rounded_rectangle((x0, yc, x1, yc + 560), radius=36, fill=BLANCO)
        d.rounded_rectangle((x0 + 40, yc + 40, x0 + 40 + 330, yc + 110), radius=35, fill=AZUL_OSC)
        d.text((x0 + 205, yc + 75), a["modelo"].upper(), font=_f("Barlow-Bold.ttf", 38), fill=BLANCO, anchor="mm")
        d.text((x1 - 40, yc + 75), _e(a["precio"]), font=_f("Anton-Regular.ttf", 84), fill=AZUL_OSC, anchor="rm")
        d.rounded_rectangle((x0 + 40, yc + 150, x0 + 560, yc + 220), radius=14, fill=(232, 246, 238))
        d.text((x0 + 60, yc + 185), f"{_e(ahorro)} menos que lo normal", font=_f("Barlow-Bold.ttf", 40),
               fill=VERDE, anchor="lm")
        for i, t in enumerate(["✓ Con envío de Wallapop".replace("✓ ", ""), f"Vendedor con {a['valoraciones']} valoraciones",
                               f"{a['ventas']} ventas · {a.get('ciudad') or 'España'}"]):
            d.ellipse((x0 + 44, yc + 268 + i * 80, x0 + 74, yc + 298 + i * 80), fill=VERDE)
            d.text((x0 + 100, yc + 283 + i * 80), t, font=_f("Barlow-SemiBold.ttf", 46), fill=(60, 70, 85), anchor="lm")
        y = yc + 600
    _pastilla(d, "SOLO VENDEDORES DE FIAR", y + 20, ORO, AZUL_OSC, 64)
    voz = "¿Y de segunda mano? En Wallapop solo te enseñamos PS5 con envío, a buen precio y de vendedores de fiar."
    if a:
        voz += f" Como esta, {_num(round(ahorro))} euros por debajo de lo normal."
    escenas.append((im, voz))

    # 6. la web
    im, d = _base()
    y = _titulo(d, "TODO EN\nDIRECTO", 330, 180, BLANCO)
    d.rounded_rectangle((110, y + 20, W - 110, y + 330), radius=30, fill=AZUL_OSC, outline=ORO, width=5)
    d.text((160, y + 70), "¿Hay stock de PS5?", font=_f("Anton-Regular.ttf", 64), fill=ORO)
    d.rounded_rectangle((160, y + 170, 600, y + 240), radius=35, fill=(243, 156, 18))
    d.text((380, y + 205), "BUSCANDO STOCK...", font=_f("Barlow-Bold.ttf", 40), fill=(26, 19, 0), anchor="mm")
    d.text((160, y + 270), "Nueva búsqueda en 14:32", font=_f("Barlow-Bold.ttf", 40), fill=(245, 176, 65))
    _pastilla(d, "botingamer.es/stock-ps5", y + 420, ORO, AZUL_OSC, 66)
    escenas.append((im, "Todo en directo en botingamer punto es."))

    # 7. cierre
    escenas.append(_cierre("ACTIVA\nEL AVISO", "Gratis · stock en tiendas al momento",
                           "Activa el aviso gratis, enlace en el perfil. ¡Que no te la quiten!"))

    post = ("¿Buscas una PS5 y está agotada? 🎮 La vigilamos por ti en "
            f"{len(tiendas)} tiendas cada 15 minutos (también packs) y en Wallapop de segunda mano, "
            "solo vendedores de fiar. Cuando vuelve, aviso al momento en Telegram 🔔\n\n"
            "Stock en directo: botingamer.es/stock-ps5 · Enlace en el perfil 👆\n\n"
            "#ps5 #stockps5 #playstation5 #ps5slim #wallapop #gaming #chollos")
    return escenas, post


# ── formato radar: resumen del día del stock de PS5 (cada noche a las 21:00) ──────────────
def _dura(minutos: int, voz: bool = False) -> str:
    if minutos < 90:
        return f"menos de {minutos} minuto{'s' if minutos != 1 else ''}" if voz else f"menos de {minutos} min"
    h = round(minutos / 60)
    return f"unas {h} hora{'s' if h != 1 else ''}" if voz else f"unas {h} h"


def _avisos_de_hoy() -> list[dict]:
    """Los avisos de stock de hoy (hora de Madrid), del más antiguo al más nuevo, con hora y minutos."""
    from motor import detector
    zona = ZoneInfo(config.ZONA)
    hoy = datetime.now(zona).date()
    lista = []
    for a in detector.cargar(stock.AVISOS, []):
        ini = datetime.fromisoformat(a["cuando"]).astimezone(zona)
        if ini.date() != hoy:
            continue
        fin = datetime.fromisoformat(a["agotado"]).astimezone(zona) if a.get("agotado") else None
        minutos = max(1, int((fin - ini).total_seconds() // 60) + 1) if fin else None
        lista.append({**a, "ini": ini, "fin": fin, "minutos": minutos})
    return sorted(lista, key=lambda a: a["ini"])


def guion_radar_dia() -> tuple[list, str]:
    """Reel de la noche con nuestros datos: cada vez que ha vuelto la PS5 hoy, en qué tienda, a qué precio,
    a qué hora la vimos y a qué hora ya estaba agotada. Sin avisos hoy, no hay vídeo."""
    avisos = _avisos_de_hoy()
    if not avisos:
        raise RuntimeError("hoy no ha vuelto la PS5: no hay radar")
    n, hoy = len(avisos), _hoy()
    veces = "1 VEZ" if n == 1 else f"{n} VECES"
    escenas = []

    # 1. gancho
    im, d = _base()
    _pastilla(d, "RADAR PS5", 230, ORO, AZUL_OSC, 56)
    y = _titulo(d, f"HOY LA PS5\nVOLVIÓ {veces}", 400, 150)
    _pastilla(d, hoy.upper(), y + 10, AZUL, BLANCO, 54)
    _foto_en(im, FOTOS["PS5 Digital" if avisos[0]["modelo"] == "PS5 Digital" else "PS5 con lector"], (210, y + 190, W - 210, y + 770))
    escenas.append((im, f"Radar PS5 de hoy, {hoy}: la PS5 ha vuelto {'una vez' if n == 1 else f'{n} veces'} a las tiendas. "
                        "Te contamos dónde, a qué precio y cuánto duró."))

    # 2. la lista, de 5 en 5
    for k in range(0, n, 5):
        tanda = avisos[k:k + 5]
        im, d = _base()
        _pastilla(d, "RADAR PS5", 230, ORO, AZUL_OSC, 56)
        y = 390
        if len(tanda) <= 3:  # con pocos avisos sobra sitio: título y tarjetas centradas
            y = _titulo(d, "ASÍ HA IDO\nHOY", 400, 150)
            y = max(y + 40, (y + 1720 - len(tanda) * 280) // 2)
        for a in tanda:
            d.rounded_rectangle((60, y, W - 60, y + 250), radius=30, fill=AZUL)
            d.text((100, y + 30), a["tienda"], font=_f("Anton-Regular.ttf", 66), fill=BLANCO)
            d.text((100, y + 140), f"{a['modelo']} · {_e(a['precio'])}" + (" · vendedor externo" if a.get("marketplace") else ""),
                   font=_f("Barlow-Bold.ttf", 46), fill=ORO)
            horas = f"{a['ini']:%H:%M} – {a['fin']:%H:%M}" if a["fin"] else f"desde las {a['ini']:%H:%M}"
            d.text((W - 100, y + 70), horas, font=_f("Anton-Regular.ttf", 60), fill=BLANCO, anchor="rm")
            if a["fin"]:
                d.text((W - 100, y + 170), f"duró {_dura(a['minutos'])}", font=_f("Barlow-Bold.ttf", 44), fill=(240, 110, 110), anchor="rm")
            else:
                d.text((W - 100, y + 170), "sin agotar aún", font=_f("Barlow-Bold.ttf", 44), fill=(90, 200, 140), anchor="rm")
            y += 280
        voz = []
        for a in tanda[:3]:
            v = (f"En {a['tienda']}" + (", de un vendedor externo" if a.get("marketplace") else "")
                 + f", la {a['modelo']} a {_num(a['precio'])} euros")
            v += (f": la vimos a las {a['ini']:%H:%M} y a las {a['fin']:%H:%M} ya estaba agotada." if a["fin"]
                  else f": la vimos a las {a['ini']:%H:%M} y aún queda.")
            voz.append(v)
        if len(tanda) > 3:
            voz.append(f"Y {len(tanda) - 3} más en pantalla.")
        escenas.append((im, " ".join(voz)))

    # 3. la que menos duró (si hay varias)
    agotadas = [a for a in avisos if a["fin"]]
    if n > 1 and agotadas:
        r = min(agotadas, key=lambda a: a["minutos"])
        im, d = _base()
        _pastilla(d, "RADAR PS5", 230, ORO, AZUL_OSC, 56)
        y = _titulo(d, "LA QUE\nMENOS DURÓ", 420, 170, ORO)
        d.text((W // 2, y + 20), f"{r['tienda']} · {r['modelo']}", font=_f("Barlow-Bold.ttf", 60), fill=BLANCO, anchor="mt")
        _pastilla(d, _dura(r["minutos"]).upper(), y + 160, ROJO, BLANCO, 110)
        escenas.append((im, f"La que menos duró: la de {r['tienda']}, {_dura(r['minutos'], True)}."))

    # 4. cierre
    escenas.append(_cierre("NO TE PIERDAS\nNINGUNA", "Stock de PS5 y chollos de segunda mano",
                           "Para no perderte la próxima, únete gratis a nuestro canal de Telegram: te avisamos al momento. "
                           "Y también de las PS5 de segunda mano a buen precio en Wallapop. "
                           "El enlace está en el perfil. ¿Tú llegaste a ver alguna?"))

    # lo que dice la chica en la versión de pantalla dividida (motor/chica.py): 3 frases de ≤ 10 s
    agot = [a for a in avisos if a["fin"]]
    corta = min(agot, key=lambda a: a["minutos"]) if agot else None
    a0 = avisos[0]
    medio = (f"{'La primera' if n > 1 else 'Fue'} en {a0['tienda']}: la {a0['modelo']} a {round(a0['precio'])} euros, "
             + (f"y duró {_dura(a0['minutos'], True)}." if a0["fin"] else "y aún queda."))
    if corta and corta is not a0:
        medio += f" La que menos, en {corta['tienda']}: {_dura(corta['minutos'], True)}."
    elif n > 1:
        medio += " Las demás, en pantalla."
    RADAR_CHICA[:] = [
        (f"Radar PS5 de hoy: la PS5 ha vuelto {'una vez' if n == 1 else f'{n} veces'} a las tiendas. "
         "Te cuento dónde, a qué precio y cuánto ha durado."),
        medio,
        # Omni rechaza en su filtro «únete… enlace en el perfil» (8-dic): esta forma sí pasa
        "Para la próxima, yo te aviso al momento en nuestro canal, y también de PS5 de segunda mano baratas en Wallapop. Nos vemos en el canal.",
    ]

    lineas = "\n".join(f"📍 {a['tienda']}" + (f" (Marketplace: {a['marketplace']})" if a.get("marketplace") else "")
                        + f" · {a['modelo']} · {_e(a['precio'])} · "
                        + (f"{a['ini']:%H:%M} → {a['fin']:%H:%M} (duró {_dura(a['minutos'])})" if a["fin"]
                           else f"desde las {a['ini']:%H:%M}, sin agotar aún")
                        for a in avisos)
    post = (f"📡 RADAR PS5 · {hoy}\n\nHoy la PS5 ha vuelto {'1 vez' if n == 1 else f'{n} veces'}:\n{lineas}\n\n"
            "¿Llegaste a ver alguna? 👇\n\n"
            "No te pierdas la próxima: únete gratis a nuestro canal de Telegram, enlace en el perfil 👆 "
            "También avisamos de PS5 de segunda mano a buen precio en Wallapop.\n\n"
            "#ps5 #stockps5 #playstation5 #ps5slim #gaming #chollos")
    return escenas, post


EXPRES_MIN = 5   # una reposición que se agota en menos de esto merece su propio reel al momento


def guion_expres() -> tuple[list, str]:
    """Reel exprés: la PS5 volvió y en menos de EXPRES_MIN minutos ya no quedaba. Lo lanza el motor al marcarla
    agotada (como mucho uno al día); también se puede pedir a mano con el formato «expres-ps5»."""
    rapidas = [a for a in _avisos_de_hoy() if a["fin"] and a["minutos"] < EXPRES_MIN]
    if not rapidas:
        raise RuntimeError(f"hoy ninguna reposición se ha agotado en menos de {EXPRES_MIN} min")
    a = rapidas[-1]
    escenas = []

    im, d = _base()
    _pastilla(d, "RADAR PS5", 230, ORO, AZUL_OSC, 56)
    y = _titulo(d, f"SE AGOTÓ EN\n{a['minutos']} MIN", 390, 190, ROJO)
    y = _pastilla(d, f"{a['tienda'].upper()} · {_e(a['precio'])}", y + 10, AZUL, BLANCO, 60)
    d.text((W // 2, y + 40), f"{a['modelo']} · {a['ini']:%H:%M} → {a['fin']:%H:%M}", font=_f("Barlow-Bold.ttf", 56),
           fill=BLANCO, anchor="mt")
    _foto_en(im, FOTOS["PS5 Digital" if a["modelo"] == "PS5 Digital" else "PS5 con lector"], (230, y + 150, W - 230, y + 700))
    escenas.append((im, f"La PS5 {a['modelo'].removeprefix('PS5 ')} volvió a {a['tienda']} a {_num(a['precio'])} euros "
                        f"a las {a['ini']:%H:%M}. A las {a['fin']:%H:%M} ya no quedaba: {_dura(a['minutos'], True)}."))
    escenas.append(_cierre("LA PRÓXIMA\nES TUYA", "Aviso en segundos por Telegram",
                           "La próxima te avisamos al momento en nuestro canal de Telegram, gratis. "
                           "Y también de PS5 de segunda mano a buen precio en Wallapop. El enlace está en el perfil."))
    RADAR_CHICA[:] = [
        (f"La PS5 volvió a {a['tienda']} a {round(a['precio'])} euros, y en {_dura(a['minutos'], True)} "
         "ya estaba agotada. Así de rápido va."),
        "Para la próxima, yo te aviso al momento en nuestro canal, y también de PS5 de segunda mano baratas en Wallapop. Nos vemos en el canal.",
    ]
    post = (f"⚡ La PS5 se agotó en {_dura(a['minutos'])}\n\n📍 {a['tienda']} · {a['modelo']} · {_e(a['precio'])} · "
            f"{a['ini']:%H:%M} → {a['fin']:%H:%M}\n\n¿Llegaste a tiempo? 👇\n\n"
            "Aviso en segundos, gratis: únete a nuestro canal de Telegram, enlace en el perfil 👆 "
            "También avisamos de PS5 de segunda mano a buen precio en Wallapop.\n\n"
            "#ps5 #stockps5 #playstation5 #gaming #chollos")
    return escenas, post


# ── formato especial: regalos gamer por menos de X € (Navidad) ───────────────────────────
def guion_regalos(claves: list[str] | None = None, tope: float = 20, n: int = 5) -> tuple[list, str]:
    """Regalos que parecen caros y no llegan a `tope` €. Con `claves` (regalos:clave1,clave2…) salen esos
    chollos en ese orden; si no, los mejores vistos en las últimas 36 h (precios recientes, no de hace días)."""
    import json
    from datetime import timedelta, timezone
    chollos = json.loads((config.DATOS / "chollos.json").read_text(encoding="utf-8"))
    if claves:
        por_clave = {c["clave"]: c for c in chollos}
        elegidos = [por_clave[k] for k in claves if k in por_clave]
    else:
        desde = (datetime.now(timezone.utc) - timedelta(hours=36)).isoformat()
        elegidos, vistos = [], set()
        for c in sorted(chollos, key=lambda c: -c.get("puntos", 0)):
            nombre = _para_voz(c["titulo"]).lower()
            if (c["precio"] < tope and c.get("imagen") and c.get("visto", "") >= desde and c.get("descuento", 0) >= 40
                    and c["tienda"] not in ("Instant Gaming", "AliExpress") and nombre not in vistos
                    and not re.search(r"funko|figura|peluche|camiseta|taza|points|dlc|pack de", c["titulo"], re.I)):
                elegidos.append(c)
                vistos.add(nombre)
            if len(elegidos) == n:
                break
    n = len(elegidos)
    hoy = _hoy()
    escenas = []
    im, d = _base()
    y = _titulo(d, f"{n} REGALOS\nGAMER", 380, 230)
    y = _parrafo(d, "que parecen caros…", y + 40, "Barlow-Bold.ttf", 76, BLANCO)
    y = _pastilla(d, f"Y NINGUNO LLEGA A {int(tope)} €", y + 50, ORO, AZUL_OSC, 72)
    lado, hueco = 180, 20                     # miniaturas de los regalos para enganchar desde el primer segundo
    x0 = (W - n * lado - (n - 1) * hueco) // 2
    for i, c in enumerate(elegidos):
        x = x0 + i * (lado + hueco)
        _foto_en(im, c["imagen"], (x, y + 120, x + lado, y + 120 + int(lado * 1.3)))
    escenas.append((im, f"{n} regalos gamer que parecen caros… y ninguno llega a {int(tope)} euros."))
    for i, c in enumerate(elegidos, 1):
        im, d = _base()
        d.text((W // 2, 230), f"REGALO {i}/{n}", font=_f("Anton-Regular.ttf", 110), fill=ORO, anchor="mt")
        _foto_en(im, c["imagen"], (110, 420, 970, 1000))
        y = _parrafo(d, _nombre_regalo(c), 1050, "Barlow-Bold.ttf", 56, BLANCO, max_lineas=2)
        antes = c.get("precio_ref") or c.get("precio_antes")
        y += 30
        d.text((W // 2, y), _e(c["precio"]), font=_f("Anton-Regular.ttf", 170), fill=ORO, anchor="mt")
        y += 210
        if antes and antes > c["precio"]:
            fa = _f("Barlow-Bold.ttf", 60)
            txt = f"antes {_e(antes)}"
            ancho = d.textlength(txt, font=fa)
            d.text((W // 2, y), txt, font=fa, fill=GRIS, anchor="mt")
            d.line((W // 2 - ancho / 2, y + 36, W // 2 + ancho / 2, y + 36), fill=ROJO, width=6)
            y += 100
        _pastilla(d, c["tienda"].upper(), y, ROJO, BLANCO, 60)
        solo = _nombre_regalo(c).rsplit(" (", 1)[0] if c.get("plataforma") else _nombre_regalo(c)
        voz = f"{solo}, a {_num(c['precio'])} euros en {c['tienda']}"
        voz += f". Antes costaba {_num(round(antes))}." if antes and antes > c["precio"] else "."
        escenas.append((im, voz))
    escenas.append(_cierre("LOS PRECIOS\nCAMBIAN CADA DÍA", "Te aviso gratis de cada bajada",
                           "Los precios cambian cada día. En nuestro canal de Telegram te avisamos gratis de cada bajada. "
                           "El enlace está en el perfil. ¿Cuál regalarías?"))
    post = (f"🎁 {n} regalos gamer que parecen caros (y ninguno llega a {int(tope)} €)\n\n"
            + "\n".join(f"{i}. {_nombre_regalo(c)} — {_e(c['precio'])} en {c['tienda']}" for i, c in enumerate(elegidos, 1))
            + f"\n\nPrecios del {hoy}: pueden cambiar.\n¿Cuál regalarías? 👇\n\n"
            "Avisos de chollos gratis en Telegram: enlace en el perfil 👆\n\n"
            "#regalosgamer #regalosnavidad #videojuegos #chollos #gaming #publi")
    return escenas, post


def _nombre_regalo(c: dict) -> str:
    """«Battlefield 6 (Xbox Series)»: sin el prefijo de plataforma de MediaMarkt y con la plataforma al final."""
    t = re.sub(r"^(PS[45]|Nintendo Switch(?: 2)?|Xbox Series X|Xbox One)\s+", "", c["titulo"])
    t = _para_voz(t)[:60]
    return f"{t} ({c['plataforma']})" if c.get("plataforma") else t


# ── formato: joyas de coleccionista de la semana (Wakkap; sábados, con la chica) ─────────
def _nombre_joya(nombre: str, corto: bool = False) -> str:
    """«Consola Mega 95 Handheld … - Retro» → «Mega 95 Handheld…»; para la voz, todavía más corto."""
    t = re.split(r"\s+-\s+", nombre)[0]
    t = re.sub(r"^(consola( port[aá]til)?)\s+", "", t, flags=re.I)
    if corto:
        t = re.split(r"\s+(?:con|para|\+)\s+", t, flags=re.I)[0]
        t = " ".join(t.split()[:6])
    return t.strip()


def guion_joyas(n: int = 4) -> tuple[list, str]:
    import json
    from motor import joyas
    ruta = config.DATOS / "joyas_escaparate.json"
    lista = json.loads(ruta.read_text(encoding="utf-8")) if ruta.exists() else []
    if len(lista) < 3:   # sin escaparate (feed caído): el top de chollos de siempre
        return guion_top_chollos()
    # variedad: una de cada tipo (consola retro, Limited Run, importación…) antes de repetir tipo
    elegidas, tipos = [], set()
    for j in lista:
        t = next((t for t in joyas.PRIORIDAD if t in j["etiquetas"]), "")
        if t not in tipos:
            elegidas.append(j)
            tipos.add(t)
        if len(elegidas) == n:
            break
    elegidas += [j for j in lista if j not in elegidas][:n - len(elegidas)]
    escenas = []
    im, d = _base()
    y = _titulo(d, "JOYAS DE\nCOLECCIONISTA", 440, 170, ORO)
    d.text((W // 2, y + 20), "de esta semana", font=_f("Barlow-Bold.ttf", 64), fill=BLANCO, anchor="mt")
    _pastilla(d, "LIMITED RUN · IMPORTACIÓN · RETRO", y + 150, AZUL, BLANCO, 50)
    escenas.append((im, "Joyas de coleccionista de esta semana."))
    for j in elegidas:
        im, d = _base()
        etiqueta = next((t for t in joyas.PRIORIDAD if t in j["etiquetas"]), j["etiquetas"][0])
        _pastilla(d, etiqueta.upper(), 250, ORO, AZUL_OSC, 60)
        _foto_en(im, j["imagen"], (90, 400, 990, 1000))
        y = _parrafo(d, _nombre_joya(j["nombre"]), 1050, "Anton-Regular.ttf", 84, BLANCO, max_lineas=2)
        d.text((W // 2, y + 40), _e(j["precio"]), font=_f("Anton-Regular.ttf", 160), fill=ORO, anchor="mt")
        _pastilla(d, "EN WAKKAP", y + 250, AZUL, BLANCO, 54)
        escenas.append((im, f"{_nombre_joya(j['nombre'], True)}, a {_num(j['precio'])} euros."))
    escenas.append(_cierre("QUE NO SE TE\nESCAPE NINGUNA", "Avisamos cuando vuelven a stock",
                           "Cuando una de estas vuelve a estar en stock, lo avisamos al momento. ¿Cuál te llevarías?"))
    a, b = elegidas[0], elegidas[1]
    RADAR_CHICA[:] = [
        "Joyas de coleccionista de esta semana: ediciones limitadas, importaciones y consolas retro "
        "que no vas a ver en cualquier tienda.",
        f"Por ejemplo, {_nombre_joya(a['nombre'], True)} a {round(a['precio'])} euros, "
        f"o {_nombre_joya(b['nombre'], True)}. Las demás, en pantalla.",
        "Estas tiradas se agotan rápido. Cuando vuelven a estar en stock, yo te aviso al momento "
        "en nuestro canal retro. Nos vemos allí.",
    ]
    post = ("💎 Joyas de coleccionista de esta semana\n\n"
            + "\n".join(f"• {_nombre_joya(j['nombre'])} ({', '.join(j['etiquetas'][:2])}) — {_e(j['precio'])} en Wakkap"
                        for j in elegidas)
            + "\n\n¿Cuál te llevarías? 👇\n\nAvisos de ediciones limitadas y retro: t.me/BotinGamerRetro\n\n"
              "#coleccionista #retrogaming #limitedrun #videojuegos #publi")
    return escenas, post


# ── sorteo (config.SORTEO): anuncio con la chica en pantalla dividida ───────────────────
def guion_sorteo() -> tuple[list, str]:
    so = config.SORTEO
    if not so:
        raise RuntimeError("no hay sorteo en config.SORTEO")
    escenas = []
    # 1) gancho
    im, d = _base()
    y = _titulo(d, "SORTEO", 420, 230, ORO)
    y2 = _titulo(d, so["premio_corto"].upper().replace(" DE ", "\nDE ", 1), y + 40, 120, BLANCO)
    _pastilla(d, "GRATIS · SIN COMPRAR NADA", y2 + 50, ROJO, BLANCO, 56)
    escenas.append((im, f"Sorteamos una {so['premio_corto']}."))
    # 2) el premio: una tarjeta dibujada (sin logos de marca)
    im, d = _base()
    d.rounded_rectangle((170, 520, 910, 990), radius=48, fill=(228, 0, 15))
    d.rounded_rectangle((170, 520, 910, 990), radius=48, outline=BLANCO, width=6)
    d.text((W // 2, 640), "eShop", font=_f("Anton-Regular.ttf", 150), fill=BLANCO, anchor="mm")
    d.text((W // 2, 840), "50 €", font=_f("Anton-Regular.ttf", 210), fill=BLANCO, anchor="mm")
    _parrafo(d, "Código digital para la eShop de España", 1060, "Barlow-Bold.ttf", 60, BLANCO, max_lineas=2)
    _pastilla(d, "TE LLEGA EL CÓDIGO AL MÓVIL", 1250, ORO, AZUL_OSC, 58)
    escenas.append((im, "Código digital para la eShop de España."))
    # 3) cómo participar
    im, d = _base()
    y = _titulo(d, "PARA\nPARTICIPAR", 260, 150, ORO)
    pasos = [("1", "ÚNETE AL TELEGRAM", f"t.me/{so['telegram']}"),
             ("2", "SÍGUENOS EN INSTAGRAM", f"@{so['instagram']}"),
             ("3", "COMENTA EL POST", "mencionando a 2 amigos")]
    yy = y + 90
    for num, titulo, sub in pasos:
        d.ellipse((90, yy, 230, yy + 140), fill=ORO)
        d.text((160, yy + 70), num, font=_f("Anton-Regular.ttf", 100), fill=AZUL_OSC, anchor="mm")
        d.text((270, yy + 18), titulo, font=_f("Anton-Regular.ttf", 72), fill=BLANCO, anchor="lt")
        d.text((270, yy + 102), sub, font=_f("Barlow-Bold.ttf", 46), fill=GRIS, anchor="lt")
        yy += 230
    escenas.append((im, "Únete a nuestro canal de Telegram, síguenos en Instagram y comenta mencionando a dos amigos."))
    # 4) fechas
    im, d = _base()
    y = _titulo(d, "HASTA EL\nJUEVES 17", 480, 170, BLANCO)
    _pastilla(d, "GANADOR EL VIERNES 18", y + 40, ORO, AZUL_OSC, 66)
    d.text((W // 2, y + 230), "Bases en botingamer.es/sorteo", font=_f("Barlow-Bold.ttf", 54), fill=BLANCO, anchor="mt")
    escenas.append((im, "Tienes hasta el jueves diecisiete. El viernes dieciocho elegimos al ganador."))
    # 5) cierre
    escenas.append(_cierre("¡MUCHA\nSUERTE!", "Telegram: t.me/" + so["telegram"],
                           "Las bases están en botingamer punto es barra sorteo. Mucha suerte."))
    RADAR_CHICA[:] = [
        "Arrancamos el sorteo de Navidad de Botín Gamer. El premio: cincuenta euros en juegos de Switch.",
        "Para participar, únete a nuestro canal de Telegram, síguenos en Instagram y comenta el post "
        "mencionando a dos amigos. Tienes hasta el jueves diecisiete.",
        "El viernes dieciocho elegimos al ganador. Las bases están en la web. Mucha suerte.",
    ]
    post = (f"🎁 SORTEO: {so['premio_corto']} 🎮\n\n"
            "Para participar:\n"
            f"1️⃣ Únete a nuestro canal de Telegram: t.me/{so['telegram']}\n"
            f"2️⃣ Síguenos en Instagram: @{so['instagram']}\n"
            "3️⃣ Comenta el post de Instagram mencionando a 2 amigos\n\n"
            "📅 Hasta el jueves 17 de diciembre a las 23:59. Ganador el viernes 18.\n"
            "Mayores de 18 años residentes en España. Bases: botingamer.es/sorteo\n\n"
            "Instagram y Meta no patrocinan ni administran este sorteo.\n\n"
            "#sorteo #nintendoswitch #eshop #regalo #videojuegos")
    return escenas, post


FORMATOS = {"parte-ps5": guion_parte_ps5, "promo-stock": guion_promo_stock, "top-chollos": guion_top_chollos,
            "gratis": guion_gratis, "radar-ps5": guion_radar_dia, "joyas": guion_joyas,
            "sorteo": guion_sorteo}

# qué sale cada día (0 = lunes); el parte de PS5 solo a mano (python -m motor.video parte-ps5).
SEMANA = {0: "top-chollos", 1: "precio-ps5", 2: "top-chollos", 3: "precio-switch-2",
          4: "top-chollos", 5: "joyas", 6: "precio-xbox-series-x"}
# Además, cada mañana el de juegos gratis (es lo que más se comparte y se guarda); se salta si no hay
# ninguno nuevo desde ayer.
DIARIOS = ["gratis"]


def _guion(formato: str):
    if formato.startswith("precio-"):
        return guion_precio_consola(formato.removeprefix("precio-"))
    if formato == "top-tema":   # el de las 14:00: el tema del día
        formato = "top:" + TOPS_SEMANA[datetime.now(ZoneInfo(config.ZONA)).weekday()]
    if formato.startswith("top:"):   # «top:ps5», «top:menos-10»…; si no hay 3 buenos, el siguiente tema
        tema = formato.partition(":")[2]
        orden = list(TOPS_SEMANA.values())
        for t in [tema] + orden[orden.index(tema) + 1:] + orden[:orden.index(tema)] if tema in orden else [tema]:
            try:
                return guion_top_chollos(tema=t)
            except RuntimeError as e:
                print(f"[video] {e}: pruebo otro tema")
        return guion_top_chollos()
    if formato.startswith("regalos"):   # «regalos» o «regalos:clave1,clave2,…»
        claves = formato.partition(":")[2]
        return guion_regalos(claves.split(",") if claves else None)
    return FORMATOS[formato]()


def generar(formato: str) -> Path:
    RADAR_CHICA.clear()
    escenas, post = _guion(formato)
    ahora = datetime.now(ZoneInfo(config.ZONA))
    if formato == "top-tema":
        formato = "top:" + TOPS_SEMANA[ahora.weekday()]
    destino = CARPETA / f"{formato.replace(':', '-')}-{ahora.date().isoformat()}.mp4"
    hecho = False
    if formato in ("radar-ps5", "joyas", "sorteo") and RADAR_CHICA and chica.activo():
        # pantalla dividida con la chica: gancho / la lista y la que menos duró / cierre
        ims = [im for im, _ in escenas]
        reparto = [[0], list(range(1, len(ims) - 1)) or [0], [len(ims) - 1]]
        frases = list(RADAR_CHICA)
        for marca, dicho in PRONUNCIA:
            frases = [f.replace(marca, dicho) for f in frases]
        try:
            chica.montar(ims, reparto, frases, destino)
            post += "\n\n🤖 Vídeo creado con IA."
            hecho = True
        except Exception as e:  # si Omni falla, sale el reel de siempre
            print(f"[video] la versión con la chica ha fallado ({type(e).__name__}: {e}): reel normal")
    if not hecho:
        montar(escenas, destino)
        post += "\n\n🤖 Voz creada con IA."   # la locución es el clon de la chica
    destino.with_suffix(".txt").write_text(post, encoding="utf-8")
    print(f"[video] {destino} ({len(escenas)} escenas)")
    return destino


def diario(formatos: list[str] | None = None) -> None:
    """Los vídeos del día: se generan y se mandan al canal de pruebas con su texto, listos para
    descargarlos en el móvil y subirlos a TikTok, Reels y Shorts."""
    import requests
    hoy = datetime.now(ZoneInfo(config.ZONA))
    formatos = formatos or list(dict.fromkeys([SEMANA[hoy.weekday()]] + DIARIOS))
    for formato in formatos:
        try:
            destino = generar(formato)
        except Exception as e:  # un formato sin datos no tumba los demás
            print(f"[video] {formato} no se ha podido generar: {type(e).__name__}: {e}")
            continue
        if not (config.TOKEN and config.CANAL_PRUEBAS):
            continue
        post = destino.with_suffix(".txt").read_text(encoding="utf-8")
        with open(destino, "rb") as f:
            r = requests.post(f"https://api.telegram.org/bot{config.TOKEN}/sendVideo",
                              data={"chat_id": config.CANAL_PRUEBAS, "caption": post[:1024],
                                    "supports_streaming": "true", "width": W, "height": H},
                              files={"video": (destino.name, f, "video/mp4")}, timeout=300)
        print(f"[video] {destino.name} al canal de pruebas: {r.status_code}")
        r = requests.post(f"https://api.telegram.org/bot{config.TOKEN}/sendMessage",
                          data={"chat_id": config.CANAL_PRUEBAS, "parse_mode": "HTML",
                                "text": texto_tiktok(post)}, timeout=30)
        print(f"[video] texto TikTok de {destino.name}: {r.status_code}")


def texto_tiktok(post: str) -> str:
    """Mensaje para subir el vídeo a TikTok a mano desde el móvil: el texto en bloque de código (un toque lo
    copia entero) y los pasos. La API de TikTok no audita apps que solo publican en cuentas propias."""
    from html import escape
    pasos = ("📲 <b>Para TikTok</b>: guarda el vídeo de arriba en la galería (⋮ → Guardar) y súbelo "
             "en TikTok con el +. Toca el texto de abajo para copiarlo y pégalo como descripción.")
    if "#publi" in post:
        pasos += "\n💼 Lleva enlaces de afiliado: activa «Divulgación de contenido» → «Tu marca»."
    return f"{pasos}\n\n<pre>{escape(post.strip()[:3500])}</pre>"


def datos_youtube(video: Path) -> dict:
    """Título y descripción para YouTube Shorts (los usa el módulo de YouTube del escenario de Make).
    YouTube no admite «<» ni «>» en el título y lo corta a 100 caracteres."""
    post = video.with_suffix(".txt").read_text(encoding="utf-8").strip()
    lineas = [l.strip() for l in post.splitlines() if l.strip() and not l.strip().startswith("#")]
    titulo = re.sub(r"[<>]", "", lineas[0] if lineas else video.stem)
    titulo = re.sub(r"\s*#\w+", "", titulo).strip()     # los hashtags van al final, no en mitad del título
    if len(titulo) > 88:
        titulo = titulo[:87].rsplit(" ", 1)[0] + "…"
    descripcion = re.sub(r"[<>]", "", post)
    descripcion += ("\n\n📲 Chollos y stock de PS5 al momento en Telegram: https://t.me/BotinGamer"
                    "\n🌐 Todos los chollos: https://botingamer.es\n\n#shorts #chollos #videojuegos")
    return {"yt_titulo": f"{titulo} #shorts", "yt_descripcion": descripcion[:4900]}


def reel(ruta: str) -> None:
    """Manda a Make el vídeo (ya subido a la release «reels» de GitHub) para publicarlo como Reel."""
    import requests
    url = os.environ.get("MAKE_WEBHOOK")
    if not url:
        return
    video = Path(ruta)
    texto = video.with_suffix(".txt").read_text(encoding="utf-8").strip()
    texto += "\n\n🔗 Enlace en la bio · Avisos al momento en Telegram: t.me/BotinGamer"
    publico = f"https://github.com/{os.environ.get('GITHUB_REPOSITORY', 'ivanlariz/botingamer')}/releases/download/reels/{video.name}"
    r = requests.post(url, json={"red": "reel", "video": publico, "mensaje": texto[:2200], "titulo": video.stem,
                                 **datos_youtube(video)}, timeout=30)
    print(f"[video] Reel {video.name} → Make: {r.status_code}")


if __name__ == "__main__":
    import sys
    if sys.argv[1:2] == ["diario"]:
        diario(sys.argv[2:] or None)
    elif sys.argv[1:2] == ["reel"]:
        reel(sys.argv[2])
    else:
        for formato in (sys.argv[1:] or ["parte-ps5"]):
            generar(formato)
