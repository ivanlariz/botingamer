"""Vigía rápido del stock de PS5 (14-dic-2026).

El motor lee las tiendas cada 15 min, y las reposiciones de PlayStation Direct duran de 15 s a 5 min:
se escapaban (el 14-dic a las 8:55 y 8:56, que StockSonar sí vio). Este proceso corre en su propio
workflow (vigia.yml) y mira las fichas de las tiendas que se pueden leer sin proxy (RITMO: 30-60 s).
Cuando una cambia de agotada a disponible (o al revés) hace lo mismo que el motor: stock.revisar con
solo esas fichas, publicar el aviso en el canal (o marcarlo AGOTADO) y guardar datos/ en el repo.

    python -m motor.vigia [minutos]
"""
import subprocess
import sys
import time

from motor import detector, stock
from motor.fuentes import stock_web

# tienda -> cada cuántos segundos se mira (solo tiendas sin proxy: las del proxy gastan tráfico de pago)
RITMO = {"PlayStation Direct": 30, "GAME": 30, "El Corte Inglés": 60}
TIENDAS = set(RITMO)
CADA = min(RITMO.values())                   # segundos entre vueltas


def _git(*args) -> None:
    subprocess.run(["git", *args], check=False)


def _guardar(motivo: str) -> None:
    _git("add", "datos")
    if subprocess.run(["git", "diff", "--cached", "--quiet"]).returncode == 0:
        return
    _git("-c", "user.name=botingamer-bot", "-c", "user.email=actions@users.noreply.github.com",
         "commit", "-q", "-m", f"vigía: {motivo} [CF-Pages-Skip]")
    for _ in range(3):
        _git("pull", "-q", "--rebase", "-X", "theirs")
        if subprocess.run(["git", "push", "-q"]).returncode == 0:
            return
        time.sleep(5)


_ultima: dict[str, float] = {}


def vuelta(previo: dict) -> dict:
    """Lee las fichas que tocan en esta vuelta; si alguna cambia, pasa por el flujo normal del motor."""
    from motor import main
    ahora_t = time.time()
    toca = {t for t, s in RITMO.items() if ahora_t - _ultima.get(t, 0) >= s - 2}
    for t in toca:
        _ultima[t] = ahora_t
    todas = stock_web.FICHAS
    stock_web.FICHAS = [f for f in todas if f[0] in toca]
    try:
        fichas = stock_web.leer()
    finally:
        stock_web.FICHAS = todas
    ahora = {f"{f['tienda']}|{f['id']}": f["disponible"] for f in fichas}
    cambios = [k for k, v in ahora.items() if k in previo and previo[k] != v]
    if cambios:
        print(f"[vigía] cambio: {cambios}")
        _git("pull", "-q", "--rebase", "-X", "theirs")   # el estado más reciente del motor
        stock.revisar([], fichas, stock_web.leidas)
        main.publicar_stock()                              # aviso nuevo o «AGOTADO» en los que ya salieron
        _guardar(", ".join(cambios)[:120])
        # la web solo se publica cada 2 h: se pide una pasada del motor con web=true para que
        # /stock-ps5/ muestre el cambio en unos minutos (sitio/ no va a git, se despliega como artefacto)
        subprocess.run(["gh", "workflow", "run", "motor.yml", "--ref", "main", "-f", "web=true"], check=False)
    return {**previo, **ahora}


def vigilar(minutos: float) -> None:
    fin = time.time() + minutos * 60
    previo: dict = {}
    # punto de partida: lo que el motor ya tiene apuntado (así una ficha disponible al arrancar no avisa dos veces)
    for k, e in detector.cargar(stock.ESTADO, {}).items():
        if e.get("tienda") in TIENDAS:
            previo[k] = e.get("disponible", False)
    while time.time() < fin:
        t0 = time.time()
        try:
            previo = vuelta(previo)
        except Exception as e:  # una vuelta fallida no para el vigía
            print(f"[vigía] vuelta fallida: {type(e).__name__}: {e}")
        time.sleep(max(5, CADA - (time.time() - t0)))


if __name__ == "__main__":
    vigilar(float(sys.argv[1]) if len(sys.argv) > 1 else 345)
