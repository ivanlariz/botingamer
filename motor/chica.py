"""Versión del reel en pantalla dividida: arriba las escenas del vídeo (los datos) y abajo la chica de Botín Gamer
contándolo, como los Shorts que mejor funcionan. 8-dic-2026.

La chica se genera con Gemini Omni en ApiMart (voz y labios a la vez; ver estudio-de-reels/trabajo/avatares.md):
un clip de 10 s por frase, 0,24 $ cada uno. Sin APIMART_API_KEY no se hace y se queda el reel normal.
Siempre lleva el rótulo «Creado con IA».
"""
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

import requests
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from motor import config

API = "https://api.apimart.ai/v1"
FOTO = config.RAIZ / "recursos" / "chica-setup.jpg"
W, H = 1080, 1920
ARRIBA = 1000            # alto de la mitad de los datos; el resto (920) es la chica
PROMPT = ("A young woman gamer sits in a white gaming chair in her gaming setup with soft purple LED lights, navy t-shirt, "
          "headphones around her neck. She talks straight to the camera like a news presenter giving a quick update: "
          "calm, confident and serious, neutral friendly expression, she never laughs, giggles or chuckles and does not "
          "grin, no laughter sounds at all. Relaxed natural hand gestures, small head movements, real blinking, "
          "steady camera, realistic skin. "
          "She is a native speaker from Madrid, Spain, with a standard Castilian Spanish accent (never Latin American): "
          "she pronounces every 'z' and every 'c' before 'e' or 'i' as the 'th' sound of 'think' (distinción, no seseo), "
          "e.g. 'cincuenta' = 'thinkuenta', 'mencionando' = 'menthionando'. "
          "She speaks clearly and at a natural pace, and says exactly: \"{}\"")
# 10-dic-2026: en el sorteo se le escapó «mensionando» (seseo); el usuario quiere acento de España
# el usuario no quiere la «risa tonta» que Omni le pone a veces (8-dic-2026)
NEGATIVO = "subtitles, on-screen text, captions, logos, watermark, laughing, giggling, chuckling, laughter, big grin"


def activo() -> bool:
    return bool(os.environ.get("APIMART_API_KEY"))


def _pide(metodo: str, ruta: str, **kw) -> dict:
    r = requests.request(metodo, API + ruta, headers={"Authorization": "Bearer " + os.environ["APIMART_API_KEY"]},
                         timeout=120, **kw)
    if not r.ok:
        raise RuntimeError(f"ApiMart {r.status_code}: {r.text[:300]}")
    return r.json()


def _urls(o):
    if isinstance(o, str) and o.startswith("http") and ".mp4" in o.lower():
        yield o
    elif isinstance(o, dict):
        for v in o.values():
            yield from _urls(v)
    elif isinstance(o, list):
        for v in o:
            yield from _urls(v)


def clips(frases: list[str], carpeta: Path) -> list[Path]:
    """Pide todos los clips a la vez (tardan unos minutos cada uno) y los descarga en orden."""
    with open(FOTO, "rb") as f:
        foto = _pide("POST", "/uploads/images?retention_days=3", files={"file": f})["url"]
    tareas = []
    salidas = [None] * len(frases)
    for i, frase in enumerate(frases):
        hecho = carpeta / f"chica{i}.mp4"
        if hecho.exists() and hecho.stat().st_size > 10000:  # ya hecho en una pasada anterior
            salidas[i] = hecho
            tareas.append(None)
            continue
        cuerpo = {"model": "gemini-omni-1.2-flash-ext", "prompt": PROMPT.format(frase), "duration": 10,
                  "resolution": "720p", "aspect_ratio": "9:16", "first_frame_image": foto,
                  "negative_prompt": NEGATIVO}
        tareas.append(_pide("POST", "/videos/generations", json=cuerpo)["data"][0]["task_id"])
    fallos = {}
    for _ in range(150):  # hasta 25 min (a veces Omni va lento)
        time.sleep(10)
        for i, t in enumerate(tareas):
            if salidas[i] or i in fallos:
                continue
            d = _pide("GET", f"/tasks/{t}")["data"]
            if d.get("status") == "completed":
                url = next(_urls(d.get("result")), None)
                if not url:
                    raise RuntimeError("Omni terminó sin vídeo: " + json.dumps(d)[:300])
                salidas[i] = carpeta / f"chica{i}.mp4"
                salidas[i].write_bytes(requests.get(url, timeout=120).content)
                print(f"[chica] clip {i + 1}/{len(tareas)} listo (coste {d.get('cost')})")
            elif d.get("status") in ("failed", "cancelled", "error"):
                # no paramos: los demás clips ya están pagados y hay que descargarlos
                fallos[i] = json.dumps(d.get("error") or d, ensure_ascii=False)[:300]
                print(f"[chica] clip {i + 1} falló: {fallos[i]}")
        if all(salidas[i] or i in fallos for i in range(len(tareas))):
            if fallos:
                raise RuntimeError(f"Omni falló en los clips {[i + 1 for i in fallos]}: " + "; ".join(fallos.values()))
            return salidas
    raise RuntimeError("Omni tarda demasiado")


def _fin_de_voz(clip: Path) -> float:
    """Segundo en que acaba de hablar (Omni rellena los 10 s con silencio al final)."""
    salida = subprocess.run(["ffmpeg", "-i", str(clip), "-af", "silencedetect=noise=-35dB:d=0.4", "-f", "null", "-"],
                            capture_output=True, text=True).stderr
    inicios = [float(x) for x in re.findall(r"silence_start: ([\d.]+)", salida)]
    total = float(re.search(r"Duration: (\d+):(\d+):([\d.]+)", salida).group(3))
    fin = max((s for s in inicios if s > 2), default=total)
    return min(total, fin + 0.35)


def _rotulo() -> Image.Image:
    im = Image.new("RGBA", (W, 60), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    from motor.tarjeta import _f
    f = _f("Barlow-Bold.ttf", 30)
    d.rounded_rectangle((W - 290, 10, W - 20, 54), radius=14, fill=(0, 0, 0, 150))
    d.text((W - 155, 32), "Creado con IA", font=f, fill=(255, 255, 255, 230), anchor="mm")
    return im


def _arriba(escena: Image.Image) -> Image.Image:
    """La escena (1080x1920) entera, centrada sobre una copia suya desenfocada que llena el ancho."""
    fondo = escena.convert("RGB").resize((W, int(escena.height * W / escena.width))).crop((0, 300, W, 300 + ARRIBA))
    fondo = fondo.filter(ImageFilter.GaussianBlur(30)).point(lambda v: int(v * 0.55))
    alto = ARRIBA - 20
    peque = escena.convert("RGB").resize((int(escena.width * alto / escena.height), alto))
    fondo.paste(peque, ((W - peque.width) // 2, 10))
    return fondo


def montar(escenas: list[Image.Image], reparto: list[list[int]], frases: list[str], destino: Path) -> None:
    """reparto[i] = índices de las escenas que se ven arriba mientras la chica dice frases[i]."""
    tmp = Path(tempfile.mkdtemp(prefix="chica_"))
    try:
        # CHICA_CLIPS: carpeta fija para guardar los clips y no repagarlos si otro falla (21-dic-2026)
        fija = os.environ.get("CHICA_CLIPS")
        if fija:
            Path(fija).mkdir(parents=True, exist_ok=True)
        videos = clips(frases, Path(fija) if fija else tmp)
        rotulo = tmp / "rotulo.png"
        _rotulo().save(rotulo)
        partes = []
        for i, (clip, idx) in enumerate(zip(videos, reparto)):
            dur = _fin_de_voz(clip)
            trozo = dur / len(idx)
            pngs = []
            for k, e in enumerate(idx):
                p = tmp / f"a{i}_{k}.png"
                _arriba(escenas[e]).save(p)
                pngs += ["-loop", "1", "-t", f"{trozo:.2f}", "-i", str(p)]
            n = len(idx)
            cadena = "".join(f"[{k + 1}:v]" for k in range(n)) + f"concat=n={n}:v=1:a=0,fps=30[arr];"
            filtro = (cadena +
                      f"[0:v]scale={W}:-2,crop={W}:{H - ARRIBA}:0:60[chi];"
                      f"[arr][chi]vstack=inputs=2[pila];[pila][{n + 1}:v]overlay=0:{ARRIBA - 60}[v];"
                      "[0:a]loudnorm=I=-16:TP=-1.5:LRA=11,aresample=44100[a]")
            mp4 = tmp / f"p{i}.mp4"
            subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-t", f"{dur:.2f}", "-i", str(clip), *pngs,
                            "-i", str(rotulo), "-filter_complex", filtro, "-map", "[v]", "-map", "[a]",
                            "-t", f"{dur:.2f}", "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
                            "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "128k", str(mp4)], check=True)
            partes.append(mp4)
        lista = tmp / "lista.txt"
        lista.write_text("".join(f"file '{p.as_posix()}'\n" for p in partes), encoding="utf-8")
        # en GitHub la carpeta videos/ aún no existe a estas alturas (fallo del 9-dic: salía el reel con Daniel)
        destino.parent.mkdir(parents=True, exist_ok=True)
        r = subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(lista),
                            "-c", "copy", "-movflags", "+faststart", str(destino)], capture_output=True, text=True)
        if r.returncode:
            raise RuntimeError(f"ffmpeg concat: {r.stderr.strip()[-300:]}")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
