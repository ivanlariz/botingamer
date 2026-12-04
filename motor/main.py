"""El motor va en dos fases para que la ficha web exista antes que el post:

  python -m motor.main preparar   leer fuentes -> detectar -> cola -> elegir
                                  los que tocan -> generar la web
  (GitHub Actions despliega sitio/ en Cloudflare Pages)
  python -m motor.main publicar   enviar a Telegram los elegidos
  python -m motor.main web        solo regenerar la web
"""
import sys
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from motor import config, detector, telegram, web
from motor.fuentes import tradedoubler

COLA = config.DATOS / "cola.json"
PENDIENTES = config.DATOS / "pendientes.json"


def en_horario() -> bool:
    hora = datetime.now(ZoneInfo(config.ZONA)).hour
    return config.HORA_INICIO <= hora < config.HORA_FIN


def leer_fuentes():
    productos = []
    try:
        productos += tradedoubler.leer(config.TRADEDOUBLER_FEED)
    except Exception as e:  # una fuente caída no para el resto
        print(f"[fuentes] TradeDoubler falló: {e}")
    print(f"[fuentes] {len(productos)} productos leídos")
    return productos


def preparar(productos=None):
    nuevos = detector.analizar(leer_fuentes() if productos is None else productos)
    print(f"[detector] {len(nuevos)} chollos nuevos")

    cola = detector.cargar(COLA, [])
    limite = datetime.now(timezone.utc) - timedelta(hours=config.CADUCIDAD_COLA_HORAS)
    cola = [c for c in cola if datetime.fromisoformat(c["visto"]) > limite]
    claves = {c["clave"] for c in cola}
    cola += [c for c in nuevos if c["clave"] not in claves]
    cola.sort(key=lambda c: c["descuento"], reverse=True)

    elegidos = []
    if en_horario() and config.MODO != "off":
        elegidos, cola = cola[:config.MAX_POR_PASADA], cola[config.MAX_POR_PASADA:]
        for c in elegidos:
            web.registrar(c)
    else:
        print("[cola] fuera de horario o MODO=off: no se elige nada")

    detector.guardar(COLA, cola)
    detector.guardar(PENDIENTES, elegidos)
    web.generar()
    print(f"[preparar] elegidos {len(elegidos)}, en cola {len(cola)}")


def publicar():
    pendientes = detector.cargar(PENDIENTES, [])
    hechos = 0
    for c in pendientes:
        if telegram.publicar(c):
            detector.marcar_publicado(c)
            hechos += 1
    detector.guardar(PENDIENTES, [])
    print(f"[publicar] {hechos}/{len(pendientes)} enviados")


if __name__ == "__main__":
    orden = sys.argv[1] if len(sys.argv) > 1 else "preparar"
    {"preparar": preparar, "publicar": publicar, "web": web.generar}[orden]()
