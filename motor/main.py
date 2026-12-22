"""El motor va en dos fases para que la ficha web exista antes que el post:

  python -m motor.main preparar   leer fuentes -> detectar -> cola -> elegir
                                  los que tocan -> generar la web
  (GitHub Actions despliega sitio/ en Cloudflare Pages)
  python -m motor.main publicar   enviar a Telegram los elegidos
  python -m motor.main web        solo regenerar la web
  python -m motor.main prueba     enviar un post de ejemplo (comprobar el bot)
"""
import re
import sys
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from collections import Counter

from motor import config, consolas, corregir, detector, externos, gratis, indexnow, facebook, joyas, segunda, retro, stock, telegram, web, whatsapp, youtube
from motor.fuentes import aliexpress, awin, instantgaming, manuales, playasia, stock_web, tiendas_extra, todoconsolas, tradedoubler, wallapop

COLA = config.DATOS / "cola.json"
ACTUALES = config.DATOS / "actuales.json"   # catálogo de chollos vigentes para la web (no se versiona)
EN_WEB = config.DATOS / "en_web.json"       # claves con ficha en la última web publicada
PENDIENTES = config.DATOS / "pendientes.json"
ULTIMAS_TIENDAS = config.DATOS / "ultimas_tiendas.json"   # tiendas de los ultimos posts, para variar
ULTIMOS_TIPOS = config.DATOS / "ultimos_tipos.json"   # tipo de producto de los ultimos posts del principal
SEMANAS = config.DATOS / "semanas_publicadas.json"   # semanas cuyo top ya salio en el canal
GRATIS_PUBLICADOS = config.DATOS / "gratis_publicados.json"
RITMO = config.DATOS / "ritmo.json"  # {"fecha": "AAAA-MM-DD", "n": chollos del día en el canal principal}  # id del juego gratis -> cuándo salió en el canal


def en_horario() -> bool:
    hora = datetime.now(ZoneInfo(config.ZONA)).hour
    return config.HORA_INICIO <= hora < config.HORA_FIN


def _ritmo_hoy() -> dict:
    hoy = datetime.now(ZoneInfo(config.ZONA)).date().isoformat()
    r = detector.cargar(RITMO, {})
    return r if r.get("fecha") == hoy else {"fecha": hoy, "n": 0}


def hay_cupo() -> bool:
    """Reparte CHOLLOS_DIA a lo largo del horario: no deja adelantarse al ritmo (petición 8-dic-2026)."""
    ahora = datetime.now(ZoneInfo(config.ZONA))
    horas = (ahora.hour + ahora.minute / 60) - config.HORA_INICIO
    tramo = max(0.0, min(1.0, horas / (config.HORA_FIN - config.HORA_INICIO)))
    return _ritmo_hoy()["n"] < config.CHOLLOS_DIA * tramo + 1


def contar_principal(c: dict) -> None:
    if c.get("manual") or telegram.solo_pc(c):
        return
    r = _ritmo_hoy()
    r["n"] += 1
    detector.guardar(RITMO, r)


# tiendas leídas enteras en esta pasada (feeds de TradeDoubler y Awin): si un producto suyo ya no
# viene en el feed, se ha agotado o lo han retirado (p. ej. un usado de Wakkap que ya se vendió)
FEED_COMPLETO: set[str] = set()


def leer_fuentes():
    productos = []
    FEED_COMPLETO.clear()
    try:
        leidos = tradedoubler.leer()
        productos += leidos
        FEED_COMPLETO.update(p.tienda for p in leidos)
    except Exception as e:  # una fuente caída no para el resto
        print(f"[fuentes] TradeDoubler falló: {e}")
    try:
        leidos = awin.leer()
        productos += leidos
        FEED_COMPLETO.update(p.tienda for p in leidos)
    except Exception as e:
        print(f"[fuentes] Awin falló: {type(e).__name__}")
    try:
        productos += aliexpress.leer()
    except Exception as e:
        print(f"[fuentes] AliExpress falló: {type(e).__name__}")
    try:
        productos += instantgaming.leer()
    except Exception as e:
        print(f"[fuentes] Instant Gaming falló: {type(e).__name__}")
    try:  # catálogo de Awin, sin proxy
        leidos = todoconsolas.leer()
        productos += leidos
        FEED_COMPLETO.update(p.tienda for p in leidos)
    except Exception as e:
        print(f"[fuentes] TodoConsolas falló: {type(e).__name__}")
    try:  # Amazon y Carrefour (cada ~2 h)
        productos += tiendas_extra.leer()
        FEED_COMPLETO.update(tiendas_extra.CADUCADAS)   # precios demasiado viejos: fuera de la cola
    except Exception as e:
        print(f"[fuentes] Amazon/Carrefour fallaron: {type(e).__name__}: {e}")
    try:  # novedades de Switch en Play-Asia: las deja en propuestos.json, que lee manuales
        playasia.planificar()
    except Exception as e:
        print(f"[fuentes] Play-Asia falló: {type(e).__name__}")
    try:
        productos += manuales.leer()
    except Exception as e:
        print(f"[fuentes] /amazon y /ali (bot) fallaron: {type(e).__name__}")
    print(f"[fuentes] {len(productos)} productos leídos")
    return productos


def variados(chollos: list[dict], total: int) -> list[dict]:
    """Los mejores por puntos; una tienda pasa del 60 % de la web solo si las demás no llegan."""
    tope, cuenta, elegidos = int(total * 0.6), Counter(), []
    for c in chollos:
        if cuenta[c["tienda"]] < tope:
            elegidos.append(c)
            cuenta[c["tienda"]] += 1
        if len(elegidos) == total:
            return elegidos
    # si las demás tiendas no llegan, se rellena con lo mejor que quede
    vistos = {id(c) for c in elegidos}
    resto = [c for c in chollos if id(c) not in vistos]
    elegidos += resto[: total - len(elegidos)]
    elegidos.sort(key=lambda c: c.get("puntos", 0), reverse=True)
    return elegidos


def elegir_variados(candidatos: list[dict], n: int) -> list[dict]:
    """Los mejores de la cola, pero sin que una tienda acapare el canal: nunca 2 posts seguidos
    de la misma tienda ni más de 4 de los 10 últimos, y tras 2 seguidos de Xtralife/MediaMarkt el
    siguiente es de otra tienda (Amazon, AliExpress, Carrefour...), siempre que haya alternativa."""
    ultimas = detector.cargar(ULTIMAS_TIENDAS, [])
    tipos = detector.cargar(ULTIMOS_TIPOS, [])
    elegidos = []
    for _ in range(n):
        libres = [c for c in candidatos if c not in elegidos]
        if not libres:
            break
        # Variedad de producto (petición 9-dic-2026: «4 o 5 auriculares seguidos»): en el canal
        # principal no se repite tipo (auriculares, ratón, volante…) en los 3 últimos posts ni más de 2 de cada 10.
        distinto = [c for c in libres if telegram.solo_pc(c) or not tipo(c) or (tipo(c) not in tipos[-3:] and tipos[-10:].count(tipo(c)) < 2)]
        if distinto:
            libres = distinto

        def cabe(c):
            t = c["tienda"]
            grandes = len(ultimas) >= 2 and all(u in config.TIENDAS_GRANDES for u in ultimas[-2:])
            return (ultimas[-1:] != [t] and ultimas[-10:].count(t) < 4
                    and not (grandes and t in config.TIENDAS_GRANDES))

        # Prioridad Amazon (petición 9-dic-2026: llegar a 3 ventas para la Creators API):
        # si en los 3 últimos posts no ha salido Amazon y hay uno en la cola, sale el mejor de Amazon.
        amazon = next((c for c in libres if c["tienda"] == "Amazon"), None)
        # Igual con Carrefour (aprobado en Awin el 10-dic-2026): si hay uno en la cola, sale pronto.
        prioritaria = next((c for c in libres if c["tienda"] in config.TIENDAS_PRIORITARIAS
                            and c["tienda"] not in ultimas[-3:]), None)
        # AliExpress (14-dic-2026: 1 pedido con 15 clics, convierte mucho mejor que Amazon): uno cada 4 posts
        ali = next((c for c in libres if c["tienda"] == "AliExpress"), None)
        if amazon and "Amazon" not in ultimas[-3:]:
            c = amazon
        elif ali and "AliExpress" not in ultimas[-4:]:
            c = ali
        elif prioritaria:
            c = prioritaria
        else:
            c = next((c for c in libres if cabe(c)), libres[0])
        elegidos.append(c)
        ultimas.append(c["tienda"])
        if not telegram.solo_pc(c):
            tipos.append(tipo(c) or "")
    detector.guardar(ULTIMAS_TIENDAS, ultimas[-10:])
    detector.guardar(ULTIMOS_TIPOS, tipos[-10:])
    return elegidos


_TIPOS = [
    ("auriculares", r"auricular|cascos|headset|arctis|cloud (ii|iii|alpha|jet|stinger)"),
    ("volante", r"volante|race kit|pedales|wheel"),
    ("mando", r"\bmando\b|controlador|controller|gamepad|dualsense|joy-?con"),
    ("raton", r"rat[oó]n|mouse"),
    ("teclado", r"teclado|keyboard"),
    ("alfombrilla", r"alfombrilla"),
    ("silla", r"\bsilla\b"),
    ("monitor", r"monitor"),
    ("figura", r"funko|figura|amiibo"),
    ("tarjeta", r"tarjeta (regalo|prepago)|psn|fc points|v-bucks|monedas"),
    ("consola", r"^(consola|pack consola)|\bconsola (ps5|playstation|xbox|nintendo|switch)"),
]


def tipo(c: dict) -> str | None:
    """Tipo de producto para no repetir seguidos; los juegos no tienen tipo (pueden ir seguidos)."""
    t = c.get("titulo", "").lower()
    return next((n for n, r in _TIPOS if re.search(r, t)), None)


def _fecha(iso: str) -> datetime:
    try:
        return datetime.fromisoformat(iso.replace("Z", "+00:00"))
    except ValueError:
        return datetime.min.replace(tzinfo=timezone.utc)


def manuales_pendientes(en_web: set) -> list[dict]:
    """Los que el equipo ha mandado con /amazon, /ali, /ig o /playasia y aún no han salido en el canal."""
    publicados = detector.cargar(detector.PUBLICADOS, {})
    salida = []
    for p, cuando in manuales.pendientes:
        previo = publicados.get(p.clave)
        if previo and _fecha(previo["cuando"]) >= _fecha(cuando):
            continue  # ya salió después de que lo mandaran
        d = p.a_dict()
        ref = p.precio_antes if p.precio_antes and p.precio_antes > p.precio else None
        d["precio_ref"] = ref or p.precio
        d["descuento"] = round((1 - p.precio / ref) * 100) if ref else 0
        d["con_ficha"] = d["clave"] in en_web
        d["imagen"] = p.imagen or manuales.imagen(p)
        salida.append(d)
    if salida:
        print(f"[manuales] {len(salida)} pendientes van al canal con tarjeta")
    return salida


def preparar(productos=None):
    leidos = leer_fuentes() if productos is None else productos
    if leidos:
        consolas.guardar(leidos)
        try:
            fichas = stock_web.leer()  # GAME, PS Direct, TodoConsolas, PcComponentes, Coolmod, Amazon
            stock.revisar(leidos, fichas, stock_web.leidas)
            detector.guardar(config.DATOS / "stock_tiendas.json",
                             {"cuando": detector.ahora().isoformat(), **stock_web.resumen})
        except Exception as e:  # el aviso de stock no puede parar la pasada
            print(f"[stock] falló: {type(e).__name__}: {e}")
        try:  # PS5 de segunda mano a buen precio y de vendedor con valoraciones
            stock.segunda_mano(*wallapop.buscar())
        except Exception as e:
            print(f"[wallapop] falló: {type(e).__name__}: {e}")
    try:  # Evercade y retro para @BotinGamerRetro: reservas, de nuevo en stock y bajadas (una vez por hora)
        retro.revisar(leidos)
    except Exception as e:
        print(f"[retro] falló: {type(e).__name__}: {e}")
    try:  # ediciones de coleccionista de Wakkap (Limited Run, importación...): nuevas, vuelta a stock y bajadas
        joyas.revisar(awin.FILAS.get("Wakkap"))
    except Exception as e:
        print(f"[joyas] falló: {type(e).__name__}: {e}")
    try:  # segunda mano de TodoConsolas con oferta (cada 6 h): canal retro y, de vez en cuando, el principal
        segunda.revisar(leidos)
    except Exception as e:  # sin el texto del error: podría llevar la URL con la clave del feed
        print(f"[segunda] falló: {type(e).__name__}")
    try:  # precio y stock de los productos de otras tiendas que enseña RetrodelNorte
        externos.revisar(leidos)
    except Exception as e:
        print(f"[externos] falló: {type(e).__name__}")
    if leidos:  # para la web: una ficha que ya no es chollo pero sigue a la venta no sale «terminada»
        detector.guardar(web.DISPONIBLES, {p.clave: p.precio for p in leidos if p.precio})
    nuevos = detector.analizar(leidos)
    print(f"[detector] {len(nuevos)} chollos vigentes: {dict(Counter(c['tienda'] for c in nuevos))}")
    if nuevos or productos is not None:
        detector.guardar(ACTUALES, variados(nuevos, config.MAX_EN_WEB))

    cola = detector.cargar(COLA, [])
    limite = datetime.now(timezone.utc) - timedelta(hours=config.CADUCIDAD_COLA_HORAS)
    cola = [c for c in cola if datetime.fromisoformat(c["visto"]) > limite
            and not detector.excluido(c["tienda"], c["titulo"])
            and not detector.modelo_repetido(c)   # otro anuncio del mismo producto ya salió hace poco
            # los de AliExpress de antes del 6-dic llevaban su «antes» inflado (-50 % falsos): fuera
            and not (c["tienda"] == "AliExpress" and "ref" not in c)]
    # fuera de la cola lo que ya no es chollo (14-dic-2026: salió un usado de Wakkap ya vendido y su
    # ficha decía «oferta terminada»): o se ha leído y ya no pasa el filtro, o su tienda se ha leído
    # entera y el producto ya no está
    if leidos and productos is None:
        leidas, vivas = {p.clave for p in leidos}, {c["clave"] for c in nuevos}
        antes = len(cola)
        cola = [c for c in cola if c["clave"] in vivas or c.get("manual")
                or (c["clave"] not in leidas and c["tienda"] not in FEED_COMPLETO)]
        if len(cola) < antes:
            print(f"[cola] {antes - len(cola)} quitados: ya no están o ya no son chollo")
    claves = {c["clave"] for c in cola}
    # los publicados a mano con /amazon o /ali ya salieron en Telegram: solo van a la web
    cola += [c for c in nuevos if c["clave"] not in claves and not c.get("manual") and not c.get("repetido")]
    cola.sort(key=lambda c: c.get("puntos", 0), reverse=True)
    fotos = {c["clave"]: c["fotos"] for c in nuevos if c.get("fotos")}   # otras fotos, también para los que ya esperaban
    for c in cola:
        if c["clave"] in fotos:
            c["fotos"] = fotos[c["clave"]]

    # La web solo se publica cada ~2 h (límite de 500 despliegues/mes de Cloudflare Pages).
    # Si esta pasada publica, se genera la web y sus fichas cuentan como «en la web».
    en_web = set(detector.cargar(EN_WEB, []))
    if config.DESPLEGAR:
        en_web = web.generar()
        detector.guardar(EN_WEB, sorted(en_web))

    elegidos = []
    if en_horario() and config.MODO != "off":
        # solo chollos cuya ficha ya está (o va a estar) publicada, para no enlazar a un 404
        candidatos = [c for c in cola if c["clave"] in en_web
                      and _fecha(c.get("sin_foto_hasta", "")) < datetime.now(timezone.utc)]
        if not hay_cupo():  # el principal va por delante de su ritmo diario: solo lo que va al canal de PC
            print(f"[cola] canal principal al día ({_ritmo_hoy()['n']} de {config.CHOLLOS_DIA}): espero")
            candidatos = [c for c in candidatos if telegram.solo_pc(c)]
        elegidos = elegir_variados(candidatos, config.MAX_POR_PASADA)
        fuera = {c["clave"] for c in elegidos}
        cola = [c for c in cola if c["clave"] not in fuera]
        for c in elegidos:
            web.registrar(c)
    else:
        print("[cola] fuera de horario o MODO=off: no se elige nada")

    if config.MODO != "off":  # /amazon, /ali... del bot: salen ya, con su tarjeta, a cualquier hora
        elegidos = manuales_pendientes(en_web) + elegidos

    facebook.preparar_instagram()  # los mejores del día, con su tarjeta publicada en la web
    detector.guardar(COLA, cola)
    detector.guardar(PENDIENTES, elegidos)
    print(f"[preparar] web {'publicada' if config.DESPLEGAR else 'sin cambios'}, "
          f"elegidos {len(elegidos)}, en cola {len(cola)}")


def publicar_stock():
    """Stock de PS5: sale al momento, a cualquier hora (es lo que la gente espera)."""
    marcar_agotados()
    avisos = detector.cargar(stock.PENDIENTES, [])
    # el botón de compra va a la primera tienda: Carrefour antes que las que aún no nos pagan comisión
    avisos.sort(key=lambda a: config.rango_tienda(a["tienda"]))
    if not avisos or config.MODO == "off":
        return
    post = telegram.publicar_stock(avisos, silencioso=not en_horario())
    if post:
        stock.registrar_post(avisos, post)
        detector.guardar(stock.PENDIENTES, [])
        whatsapp.avisar_stock(avisos)  # aviso personal al dueño, si tiene CallMeBot configurado


def marcar_agotados():
    """Los avisos de stock que ya se han agotado se editan en el canal: «AGOTADO · duró…» y sin botón de compra
    (las tiendas redirigen la ficha agotada a otra consola de un revendedor, más cara)."""
    if config.MODO == "off":
        return
    for p in stock.por_agotar():
        det = datetime.fromisoformat(p["detectado"])
        minutos = max(1, int((det - datetime.fromisoformat(p["cuando"])).total_seconds() // 60) + 1)
        if telegram.marcar_agotado(p, minutos):
            stock.marcar_agotado(p, det)
            print(f"[stock] post {p['msg']} marcado como agotado ({minutos} min)")


def publicar_segunda_mano():
    """PS5 de segunda mano a buen precio: al canal en horario (fuera, esperan a la mañana)."""
    nuevas = detector.cargar(stock.WALLAPOP_PENDIENTES, [])
    if not nuevas or config.MODO == "off" or not en_horario():
        return
    # las de hace más de 3 h (de madrugada) probablemente ya estén vendidas: no salen
    limite = datetime.now(timezone.utc) - timedelta(hours=3)
    nuevas = [n for n in nuevas if datetime.fromisoformat(n["detectado"]) > limite
              and wallapop.sigue_disponible(n) is not False]
    if not nuevas:
        detector.guardar(stock.WALLAPOP_PENDIENTES, [])
        return
    if telegram.publicar_segunda_mano(nuevas):
        detector.guardar(stock.WALLAPOP_PENDIENTES, [])


def publicar():
    publicar_stock()
    if config.MODO != "off":
        try:
            retro.publicar(en_horario())
        except Exception as e:
            print(f"[retro] no se pudo publicar: {type(e).__name__}: {e}")
        try:
            joyas.publicar(en_horario())
        except Exception as e:
            print(f"[joyas] no se pudo publicar: {type(e).__name__}: {e}")
        try:  # correcciones de mensajes antiguos (enlaces, etiquetas): solo editar
            corregir.pasar()
        except Exception as e:
            print(f"[corregir] falló: {type(e).__name__}")
        try:
            segunda.publicar(en_horario())
        except Exception as e:
            print(f"[segunda] no se pudo publicar: {type(e).__name__}")
        try:
            youtube.publicar(en_horario())
        except Exception as e:
            print(f"[youtube] no se pudo publicar: {type(e).__name__}: {e}")
    # Wallapop ya no sale en el canal (decisión del usuario, 5-dic-2026): solo en la web /stock-ps5/.
    # El canal avisa solo del stock nuevo en tiendas. Se vacía la cola para que no se acumule.
    detector.guardar(stock.WALLAPOP_PENDIENTES, [])
    pendientes = detector.cargar(PENDIENTES, [])
    hechos, rutas, vuelven = 0, [], []
    for c in pendientes:
        if telegram.publicar(c):
            detector.marcar_publicado(c)
            contar_principal(c)
            hechos += 1
            facebook.publicar(c)
            if c.get("con_ficha", True):
                rutas.append(f"/c/{c['slug']}/")
            if c.get("con_ficha", True) and web.es_juego(c):
                rutas.append(f"/juego/{web.slug_juego(web.nombre_juego(c['titulo']))}/")
        elif not c.get("manual"):   # sin foto no sale: vuelve a la cola y se reintenta en 3 h (los manuales, en la próxima)
            vuelven.append({**c, "sin_foto_hasta": (datetime.now(timezone.utc) + timedelta(hours=3)).isoformat()})
    if vuelven:
        detector.guardar(COLA, detector.cargar(COLA, []) + vuelven)
    detector.guardar(PENDIENTES, [])
    print(f"[publicar] {hechos}/{len(pendientes)} enviados")
    facebook.publicar_instagram()
    publicar_gratis()
    publicar_semana()
    if rutas and config.MODO == "produccion":
        indexnow.avisar(rutas)


def publicar_semana():
    """Los domingos desde las 20:00 (Madrid), una vez por semana: el top 10 en el canal."""
    ahora = datetime.now(ZoneInfo(config.ZONA))
    if ahora.weekday() != 6 or ahora.hour < 20 or not en_horario() or config.MODO == "off":
        return
    semana = "%d-W%02d" % ahora.isocalendar()[:2]
    hechas = detector.cargar(SEMANAS, [])
    if semana in hechas:
        return
    if telegram.publicar_semana(web.mejores_semana(detector.cargar(ACTUALES, []), 10)):
        detector.guardar(SEMANAS, (hechas + [semana])[-60:])
        print(f"[semana] top {semana} publicado")


def publicar_gratis():
    """Cada juego gratis nuevo (de los que ya se pueden conseguir) sale una vez en el canal; uno por pasada."""
    if not en_horario() or config.MODO == "off":
        return
    try:
        juegos = gratis.actuales()
    except Exception as e:
        print(f"[gratis] falló: {type(e).__name__}")
        return
    hechos = detector.cargar(GRATIS_PUBLICADOS, {})
    for j in juegos:
        if j["estado"] == "ahora" and j["id"] not in hechos:
            if telegram.publicar_gratis(j):
                hechos[j["id"]] = datetime.now(timezone.utc).isoformat()
                detector.guardar(GRATIS_PUBLICADOS, hechos)
                print(f"[gratis] publicado: {j['titulo']}")
            break


def prueba():
    """Envía un post de ejemplo al canal de destino para comprobar el bot."""
    c = {"titulo": "🧪 PRUEBA · Mando DualSense (post de ejemplo)", "precio": 49.99,
         "precio_ref": 69.99, "descuento": 29, "minimo_historico": True,
         "tienda": "Tienda de prueba", "slug": "prueba", "imagen": f"{config.DOMINIO}/img/logo-512.png"}
    ok = telegram.publicar(c)
    print(f"[prueba] enviado: {ok}")
    if not ok:
        sys.exit(1)


def prueba_retro():
    """Manda al canal de PRUEBAS (nunca al público) un aviso retro de ejemplo con datos reales."""
    estado = detector.cargar(retro.ESTADO, {})
    reservas = [(k, e) for k, e in estado.items() if not k.startswith("_") and e.get("estado") == "reserva"]
    ean, e = (reservas or [(k, e) for k, e in estado.items() if not k.startswith("_")])[0]
    a = retro._aviso("reserva" if reservas else "bajada", ean, e, retro._sesion(), [])
    ok = bool(config.CANAL_PRUEBAS and config.TOKEN) and retro.enviar(a, config.CANAL_PRUEBAS)
    print(f"[prueba retro] {a['nombre']}: enviado {ok}")
    if not ok:
        sys.exit(1)


if __name__ == "__main__":
    orden = sys.argv[1] if len(sys.argv) > 1 else "preparar"
    {"preparar": preparar, "publicar": publicar, "web": web.generar, "prueba": prueba,
     "prueba_retro": prueba_retro}[orden]()
