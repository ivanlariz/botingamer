"""Sube un vídeo a TikTok con la Content Posting API oficial.

    python -m motor.tiktok videos/radar-ps5-2026-12-06.mp4      (el texto sale del .txt de al lado)

El permiso de la cuenta lo guarda el Worker del bot (comando /tiktok); aquí se le pide un token fresco a
/tiktok/token con una clave derivada del token del bot, así GitHub no necesita ningún secreto nuevo.

TIKTOK_MODO:
  borrador (por defecto) -> va a la bandeja de TikTok como borrador; se publica desde la app con un toque.
                            Funciona sin que TikTok haya auditado la app.
  directo                -> se publica solo. Hasta que TikTok audite la app, solo deja privacidad SELF_ONLY.
TIKTOK_PRIVACIDAD (solo en directo): SELF_ONLY por defecto; PUBLIC_TO_EVERYONE cuando la app esté auditada.
TIKTOK_IA: 1 (por defecto) marca el vídeo como contenido generado con IA (voz/avatar).
"""
import hashlib
import os
import sys
import time
from pathlib import Path

import requests

from motor import config

WORKER = os.environ.get("BOT_URL", "https://botingamer-bot.dosmediabilbao.workers.dev")
API = "https://open.tiktokapis.com/v2"


def _token() -> str | None:
    clave = hashlib.sha256(f"botingamer-tiktok:{config.TOKEN}".encode()).hexdigest()[:48]
    r = requests.post(f"{WORKER}/tiktok/token", headers={"X-Clave": clave}, timeout=30)
    if r.status_code == 404:
        print("[tiktok] la cuenta no está conectada (manda /tiktok al bot); no subo nada")
        return None
    r.raise_for_status()
    return r.json()["access_token"]


def _post(token: str, ruta: str, cuerpo: dict) -> dict:
    r = requests.post(f"{API}{ruta}", json=cuerpo, timeout=60,
                      headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json; charset=UTF-8"})
    d = r.json()
    if r.status_code != 200 or d.get("error", {}).get("code", "ok") != "ok":
        raise RuntimeError(f"TikTok {ruta}: {r.status_code} {d.get('error')}")
    return d.get("data", {})


def publicar(ruta: str, texto: str | None = None) -> str | None:
    video = Path(ruta)
    if texto is None:
        txt = video.with_suffix(".txt")
        texto = txt.read_text(encoding="utf-8").strip() if txt.exists() else ""
    token = _token()
    if not token:
        return None
    modo = os.environ.get("TIKTOK_MODO", "borrador")
    tam = video.stat().st_size
    fuente = {"source": "FILE_UPLOAD", "video_size": tam, "chunk_size": tam, "total_chunk_count": 1}
    if tam > 64 * 1024 * 1024:
        raise RuntimeError("vídeo de más de 64 MB: habría que trocearlo")

    if modo == "directo":
        info = _post(token, "/post/publish/creator_info/query/", {})
        privacidad = os.environ.get("TIKTOK_PRIVACIDAD", "SELF_ONLY")
        if privacidad not in info.get("privacy_level_options", []):
            raise RuntimeError(f"privacidad {privacidad} no permitida: {info.get('privacy_level_options')}")
        d = _post(token, "/post/publish/video/init/", {
            "post_info": {"title": texto[:2200], "privacy_level": privacidad,
                          "disable_comment": False, "disable_duet": False, "disable_stitch": False,
                          "is_aigc": os.environ.get("TIKTOK_IA", "1") == "1"},
            "source_info": fuente})
    else:
        d = _post(token, "/post/publish/inbox/video/init/", {"source_info": fuente})

    with open(video, "rb") as f:
        r = requests.put(d["upload_url"], data=f, timeout=600, headers={
            "Content-Type": "video/mp4", "Content-Length": str(tam), "Content-Range": f"bytes 0-{tam - 1}/{tam}"})
    if r.status_code not in (200, 201):
        raise RuntimeError(f"subida: {r.status_code} {r.text[:300]}")

    pid = d["publish_id"]
    visto = None
    for _ in range(60):  # hasta 5 min
        time.sleep(5)
        info = _post(token, "/post/publish/status/fetch/", {"publish_id": pid})
        estado = info.get("status")
        if estado != visto:
            print(f"[tiktok] estado: {info}", flush=True)
            visto = estado
        if estado in ("PUBLISH_COMPLETE", "SEND_TO_USER_INBOX"):
            print(f"[tiktok] {video.name}: {estado} ({modo})")
            if modo == "borrador":
                print("[tiktok] texto para pegar al publicarlo:\n" + texto)
            return pid
        if estado == "FAILED":
            raise RuntimeError(f"TikTok rechazó {video.name}")
    print(f"[tiktok] {video.name}: sigue procesándose (publish_id {pid})")
    return pid


def estado(pid: str) -> None:
    """Muestra lo que dice TikTok de una subida (estado y motivo de fallo)."""
    token = _token()
    if token:
        print(f"[tiktok] {pid}: {_post(token, '/post/publish/status/fetch/', {'publish_id': pid})}")


if __name__ == "__main__":
    if sys.argv[1:2] == ["--estado"]:
        for pid in sys.argv[2:]:
            estado(pid)
    else:
        for ruta in sys.argv[1:]:
            publicar(ruta)
