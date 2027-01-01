// Bot de alertas de Botín Gamer (@BotinGamerBot) — Cloudflare Worker.
//
// - POST /webhook : mensajes de Telegram (comandos /alerta, /misalertas, /borrar, /ayuda, /start)
// - GET  /setup   : registra el webhook y el menú de comandos en Telegram
// - cron 15 min   : cruza las alertas con los chollos vigentes (DATOS_URL) y avisa por privado
//
// Datos en KV (binding ALERTAS), clave "u:<chat_id>":
//   { alertas: [{q, plat, max, clave, titulo}], enviados: {clave: precio} }
// Solo se guarda el id de chat y lo que el usuario pide vigilar. "/borrar todo" lo elimina.
// Secreto: TELEGRAM_BOT_TOKEN (wrangler secret / panel de Cloudflare). Nada más.

const MAX_ALERTAS = 10;
const MAX_AVISOS_POR_PASADA = 5;
const PLATAFORMAS = {
  ps5: "ps5", ps4: "ps4", "switch 2": "switch-2", switch2: "switch-2", switch: "switch",
  xbox: "xbox", "xbox series": "xbox", pc: "pc", retro: "retro",
};
const NOMBRE_PLAT = { ps5: "PS5", ps4: "PS4", "switch-2": "Switch 2", switch: "Switch", xbox: "Xbox", pc: "PC", retro: "Retro" };

const AYUDA = `🔔 *Alertas de Botín Gamer*

Dime qué buscas y te escribo cuando aparezca a buen precio:

\`/alerta zelda\` — ofertas con «zelda» en el nombre
\`/alerta dualsense 50\` — DualSense por 50 € o menos
\`/alerta ps5\` — cualquier chollo de PS5
\`/alerta switch 2 mario\` — Mario para Switch 2

\`/precio dualsense\` — 💡 ¿está bien de precio? tienda por tienda

\`/stock\` — 🚨 aviso cuando vuelva a haber stock de PS5 (otra vez para quitarlo)

\`/misalertas\` — ver tus alertas
\`/borrar 2\` — quitar la alerta número 2
\`/borrar todo\` — borrar todas tus alertas y tus datos

Todos los chollos: https://botingamer.es · Canal: @BotinGamer`;

// ---------- utilidades ----------

const normaliza = (s) => (s || "").toLowerCase().normalize("NFD").replace(/[̀-ͯ]/g, "").replace(/\s+/g, " ").trim();
const euros = (n) => n.toFixed(2).replace(".", ",") + "€";

async function tg(env, metodo, cuerpo) {
  const r = await fetch(`https://api.telegram.org/bot${env.TELEGRAM_BOT_TOKEN}/${metodo}`, {
    method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(cuerpo),
  });
  return r.json();
}

const responder = (env, chat, texto, extra = {}) =>
  tg(env, "sendMessage", { chat_id: chat, text: texto, parse_mode: "Markdown", link_preview_options: { is_disabled: true }, ...extra });

async function secretoWebhook(env) {
  const h = await crypto.subtle.digest("SHA-256", new TextEncoder().encode("botingamer-webhook:" + env.TELEGRAM_BOT_TOKEN));
  return [...new Uint8Array(h)].map((b) => b.toString(16).padStart(2, "0")).join("").slice(0, 48);
}

async function chollos(env) {
  const r = await fetch(env.DATOS_URL, { cf: { cacheTtl: 300 } });
  if (!r.ok) throw new Error("datos " + r.status);
  return r.json();
}

const cargarUsuario = async (env, chat) => (await env.ALERTAS.get("u:" + chat, "json")) || { alertas: [], enviados: {} };
const guardarUsuario = (env, chat, u) =>
  u.alertas.length ? env.ALERTAS.put("u:" + chat, JSON.stringify(u)) : env.ALERTAS.delete("u:" + chat);

// ---------- alertas ----------

function interpretar(texto) {
  let t = normaliza(texto);
  // primero la plataforma: si no, en «switch 2» el 2 se tomaría por un precio máximo de 2 €
  let plat = "";
  for (const k of Object.keys(PLATAFORMAS).sort((a, b) => b.length - a.length)) {
    const re = new RegExp(`(^|\\s)${k}(\\s|$)`);
    if (re.test(t)) { plat = PLATAFORMAS[k]; t = t.replace(re, " ").replace(/\s+/g, " ").trim(); break; }
  }
  let max = null;
  const m = t.match(/(?:^|\s)(\d+(?:[.,]\d+)?)\s*(?:€|eur|euros)?$/);
  if (m) { max = parseFloat(m[1].replace(",", ".")); t = t.slice(0, m.index).trim(); }
  return { q: t, plat, max };
}

function encaja(a, c) {
  if (a.clave) return c.clave === a.clave && c.precio < a.max;
  if (a.plat && c.plataforma !== a.plat) return false;
  if (a.max != null && c.precio > a.max) return false;
  const titulo = normaliza(c.titulo);
  const palabras = (a.q || "").split(" ").filter(Boolean);
  // «consola»: solo consolas, no accesorios «de/para consola» (soportes, mandos, fundas…) (6-dic-2026)
  if (palabras.some((w) => /^consolas?$/.test(w)) && !esConsola(titulo)) return false;
  return palabras.every((w) => titulo.includes(w));
}

const ACCESORIO = /\b(mandos?|controlador(es)?|soportes?|mangos?|fundas?|carcasas?|cargador(es)?|cables?|base|dock|estuches?|bolsas?|protector(es)?|pegatinas?|skins?|grips?|adaptador(es)?|ventilador(es)?|repuestos?|almohadillas?|auriculares?|cascos?|volantes?|teclados?|raton(es)?|alfombrillas?|tapas?|botones?|estacion de carga)\b/;
function esConsola(titulo) {
  if (/\b(de|para|a|con) (la |tu )?consolas?\b/.test(titulo)) return false;   // «mango de consola», «soporte para consola»
  return !ACCESORIO.test(titulo);
}

function describir(a) {
  if (a.clave) return `«${a.titulo}» si baja de ${euros(a.max)}`;
  const partes = [];
  if (a.q) partes.push(`«${a.q}»`);
  if (a.plat) partes.push(`en ${NOMBRE_PLAT[a.plat]}`);
  if (a.max != null) partes.push(`hasta ${euros(a.max)}`);
  return partes.join(" ") || "cualquier chollo";
}

function textoAviso(c) {
  return `🔔 *Tu alerta ha saltado*\n\n✅ ${c.titulo}\n🟢 *${euros(c.precio)}* (-${c.descuento}%) · ${c.tienda_ref ? "en " + c.tienda_ref : "antes"} ${euros(c.precio_ref)}\n🏬 ${c.tienda}\n\n👉 ${c.url}\n\n_#publi · /misalertas para gestionarlas_`;
}

// ---------- comandos ----------

// /precio: ¿está bien de precio? Lee datos/precios.json (lo genera motor/web.py) y compara con el mínimo visto.
async function consultarPrecio(env, chat, arg) {
  const limpio = (t) => (t || "").replace(/[*_`[\]]/g, "");
  const pal = normaliza(arg).split(" ").filter((w) => w.length > 1);
  if (!pal.length) return responder(env, chat, "Dime qué buscas, por ejemplo: `/precio dualsense` o `/precio ps5 digital`");
  const r = await fetch(env.DATOS_URL.replace("chollos.json", "precios.json"), { cf: { cacheTtl: 600 } });
  if (!r.ok) return responder(env, chat, "Ahora mismo no puedo mirar precios. Prueba en un rato.");
  const todos = (await r.json()).filter((x) => { const t = normaliza(x.t); return pal.every((w) => t.includes(w)); });
  if (!todos.length)
    return responder(env, chat, `No tengo precios de «${limpio(arg)}» todavía. Crea una alerta y te aviso cuando salga: \`/alerta ${limpio(arg)}\``);
  const vivos = todos.filter((x) => x.v).sort((a, b) => a.p - b.p);
  const viejos = todos.filter((x) => !x.v).sort((a, b) => a.p - b.p);
  const veredicto = (x) => (x.n || 0) < 3 && x.p <= x.m * 1.02 ? "⚪ aún sin historial para comparar"
    : x.p <= x.m * 1.02 ? "🟢 el más bajo que hemos visto"
    : x.p <= x.m * 1.1 ? `🟡 cerca del mínimo (${euros(x.m)})` : `🔴 lo hemos visto a ${euros(x.m)}`;
  const corto = (t) => limpio(t.length > 70 ? t.slice(0, 68) + "…" : t);
  let msg = `💡 *Precios de «${limpio(arg)}»*\n`;
  if (vivos.length) {
    msg += "\n*Ahora mismo, de más barato a más caro:*\n" +
      vivos.slice(0, 6).map((x) => `• *${euros(x.p)}* en ${x.ti} — ${corto(x.t)}\n   ${veredicto(x)} · [ver](${x.u})`).join("\n");
  } else msg += "\nAhora mismo no lo tenemos en oferta en ninguna de nuestras tiendas.";
  if (viejos.length) {
    const b = viejos[0];
    msg += `\n\n📉 Lo más barato que lo hemos visto: *${euros(Math.min(b.p, b.m))}* en ${b.ti} (${corto(b.t)})`;
  }
  msg += `\n\n🔔 Que te avise si baja: \`/alerta ${limpio(arg)}\`\n_#publi · tiendas que vigilamos, Amazon no incluido_`;
  return responder(env, chat, msg);
}

// ---------- sorteo (Navidad 2026) ----------
// Mecánica: /start sorteo (o /sorteo) apunta al usuario si está en @BotinGamer y le da SU enlace de
// invitación al canal (createChatInviteLink, nombre «s:<id>»). Cada persona NUEVA que entra por ese enlace
// es +1 papeleta (máx. SORTEO_MAX_AMIGOS); si luego se va del canal, esa papeleta se pierde. +1 por cada
// canal temático en el que esté. Al cerrar (/sorteo_lista, por tandas) se numeran las papeletas por orden
// de inscripción y se saca la lista para publicar; el ganador se elige en directo con random.org (1..N)
// y /sorteo_numero N dice de quién es esa papeleta.
// KV: «sp:<id>» {nombre, usuario, enlace, invitados:[ids], alta} · «si:<id>» = quién lo invitó ·
//     «sorteo:cierre» (progreso del recuento) · «sorteo:lista» (lista definitiva, congelada).
const SORTEO = {
  premio: "50 € en tarjeta regalo digital de Amazon, PlayStation Store o Nintendo eShop (a elegir)",
  inicio: Date.parse("2026-12-21T00:00:00+01:00"),   // adelantado: el anuncio salió el 21-dic por la tarde
  fin: Date.parse("2026-12-31T23:59:59+01:00"),
  textoFin: "31 de diciembre a las 23:59, con las campanadas",
  textoSorteo: "1 de enero",
};
const SORTEO_MAX_AMIGOS = 10;
const SORTEO_TANDA = 8;   // participantes por tanda del recuento (4 consultas a Telegram cada uno; el plan gratis da 50)
const CANALES_EXTRA = ["@BotinGamerRetro", "@BotinGamerSwitch", "@BotinGamerPC"];

const plano = (env, chat, texto, extra = {}) =>
  tg(env, "sendMessage", { chat_id: chat, text: texto, link_preview_options: { is_disabled: true }, ...extra });

async function estaEn(env, canal, uid) {
  const r = await tg(env, "getChatMember", { chat_id: canal, user_id: uid });
  if (!r.ok) return null;
  const e = r.result.status;
  return ["creator", "administrator", "member"].includes(e) || (e === "restricted" && r.result.is_member);
}

async function papeletas(env, uid, p) {
  const amigos = Math.min(p.invitados.length, SORTEO_MAX_AMIGOS);
  let extra = 0;
  const en = [];
  for (const c of CANALES_EXTRA) if (await estaEn(env, c, uid)) { extra++; en.push(c); }
  return { total: 1 + amigos + extra, amigos, extra, en };
}

const rango = (f) => (f.n === 1 ? `nº ${f.desde}` : `nº ${f.desde} a ${f.desde + f.n - 1}`);
// nombre para la lista pública: nombre de pila + 3 últimas cifras del id (sin @ ni apellidos)
const nombrePublico = (id, p) => `${((p.nombre || "").trim().split(/\s+/)[0] || "Participante").slice(0, 20)} (…${String(id).slice(-3)})`;

function textoPapeletas(pp, enlace) {
  const faltan = CANALES_EXTRA.filter((c) => !pp.en.includes(c));
  return `🎟️ Ahora mismo tienes ${pp.total} papeleta${pp.total === 1 ? "" : "s"}:\n` +
    `• 1 por estar en @BotinGamer\n• ${pp.amigos} por amigos que han entrado con tu enlace (máx. ${SORTEO_MAX_AMIGOS})\n` +
    `• ${pp.extra} por nuestros canales temáticos` +
    (faltan.length ? `\n\n➕ Suma 1 más por cada uno: ${faltan.join(" · ")}` : "") +
    `\n\n🔗 Tu enlace para invitar (cada amigo nuevo = +1):\n${enlace}` +
    `\n\n🔢 Al cerrar (${SORTEO.textoFin}) cada papeleta recibe un número y publicamos la lista en el canal. ` +
    `El ${SORTEO.textoSorteo} sacamos el ganador en directo con random.org. Bases: https://botingamer.es/sorteo/`;
}

async function sorteoApuntar(env, chat, from, origen = "") {
  const ahora = Date.now();
  // origen («meta»…): viene de un anuncio (t.me/BotinGamerBot?start=sorteo_meta); se guarda para medirlo
  if (origen && !(await env.ALERTAS.get("so:" + chat))) { await env.ALERTAS.put("so:" + chat, origen); await sumar(env, "sorteo:start:" + origen); }
  origen = origen || (await env.ALERTAS.get("so:" + chat)) || "";
  if (ahora < SORTEO.inicio) return plano(env, chat, "🎁 El sorteo de Navidad aún no ha empezado. ¡Atento al canal @BotinGamer!");
  const clave = "sp:" + chat;
  let p = await env.ALERTAS.get(clave, "json");
  if (ahora > SORTEO.fin) {
    if (!p) return plano(env, chat, "⏰ El plazo para apuntarse ya terminó. ¡Habrá más sorteos en @BotinGamer!");
    const lista = await env.ALERTAS.get("sorteo:lista", "json");
    const f = lista && lista.filas.find((x) => x.id === String(chat));
    if (!lista) return plano(env, chat, `⏰ El plazo ya terminó y estás dentro. En cuanto publiquemos la lista numerada te digo aquí tus números (pulsa otra vez «Ver mis papeletas»). Sorteo: ${SORTEO.textoSorteo}.`);
    if (!f) return plano(env, chat, "⏰ El plazo ya terminó. Al cerrar no estabas en @BotinGamer, así que esta vez no entras en la lista. ¡Habrá más sorteos!");
    return plano(env, chat, `🎟️ Tus papeletas en el sorteo: ${rango(f)} (de ${lista.total}).\nEn la lista del canal sales como «${f.nombre}». Sorteo en directo el ${SORTEO.textoSorteo}. ¡Suerte!`);
  }
  const dentro = await estaEn(env, env.CANAL || "@BotinGamer", chat);
  if (dentro === null) return plano(env, chat, "Ahora mismo no puedo comprobarlo. Prueba otra vez en un rato, por favor.");
  if (!dentro) {
    return plano(env, chat, "🎁 Para participar en el sorteo de " + SORTEO.premio + " primero únete al canal y luego vuelve a pulsar el botón 👇", {
      reply_markup: { inline_keyboard: [[{ text: "1️⃣ Unirme a @BotinGamer", url: (origen === "meta" && (await env.ALERTAS.get("enlace:Sorteo Meta"))) || "https://t.me/BotinGamer" }], [{ text: "2️⃣ Ya estoy dentro: apúntame", callback_data: "sorteo" }]] },
    });
  }
  if (!p) {
    const r = await tg(env, "createChatInviteLink", { chat_id: env.CANAL || "@BotinGamer", name: "s:" + chat });
    if (!r.ok) return plano(env, chat, "Ups, no he podido crear tu enlace. Prueba otra vez en un rato.");
    p = { nombre: (from && from.first_name) || "", usuario: (from && from.username) || "", enlace: r.result.invite_link, invitados: [], alta: new Date().toISOString() };
    await env.ALERTAS.put(clave, JSON.stringify(p));
    await sumar(env, "sorteo:apuntados");
    if (origen) { p.origen = origen; await env.ALERTAS.put(clave, JSON.stringify(p)); await sumar(env, "sorteo:apuntados:" + origen); }
  }
  const pp = await papeletas(env, chat, p);
  const compartir = "https://t.me/share/url?url=" + encodeURIComponent(p.enlace) +
    "&text=" + encodeURIComponent("🎁 Botín Gamer sortea 50 € en tarjeta regalo (Amazon, PlayStation o Nintendo) hasta las campanadas. Entra al canal de chollos gaming con mi enlace y apúntate:");
  return plano(env, chat, "✅ ¡Estás dentro del sorteo de Navidad!\n\n" + textoPapeletas(pp, p.enlace), {
    reply_markup: { inline_keyboard: [[{ text: "📤 Invitar a amigos", url: compartir }], [{ text: "🔄 Ver mis papeletas", callback_data: "sorteo" }]] },
  });
}

const esCanalPrincipal = (env, chat) => {
  const c = String(env.CANAL || "@BotinGamer");
  return !!chat && (String(chat.id) === c || ("@" + (chat.username || "")).toLowerCase() === c.toLowerCase());
};

// alguien entra al canal por un enlace «s:<id>»: +1 al que lo invitó (solo si es la primera vez que entra así)
async function sorteoAlta(env, cm) {
  const nombre = cm.invite_link && cm.invite_link.name;
  if (!nombre || !nombre.startsWith("s:")) return false;
  const quien = nombre.slice(2), nuevo = cm.new_chat_member && cm.new_chat_member.user && String(cm.new_chat_member.user.id);
  if (!nuevo || nuevo === quien || Date.now() > SORTEO.fin) return true;
  if (await env.ALERTAS.get("si:" + nuevo)) return true;   // ya contó para alguien
  const p = await env.ALERTAS.get("sp:" + quien, "json");
  if (!p) return true;
  await env.ALERTAS.put("si:" + nuevo, quien);
  if (!p.invitados.includes(nuevo)) p.invitados.push(nuevo);
  await env.ALERTAS.put("sp:" + quien, JSON.stringify(p));
  if (p.invitados.length <= SORTEO_MAX_AMIGOS)
    await plano(env, quien, `🎉 ¡Alguien ha entrado al canal con tu enlace! Ya llevas ${Math.min(p.invitados.length, SORTEO_MAX_AMIGOS)} amigo${p.invitados.length === 1 ? "" : "s"} (+1 papeleta cada uno).`).catch(() => {});
  return true;
}

// un invitado se va del canal antes del cierre: su papeleta se le quita al que lo invitó (y no vuelve a contar)
async function sorteoBaja(env, cm) {
  const ahora = cm.new_chat_member && cm.new_chat_member.status;
  if (!["left", "kicked"].includes(ahora) || !esCanalPrincipal(env, cm.chat) || Date.now() > SORTEO.fin) return;
  const uid = String(cm.new_chat_member.user.id), quien = await env.ALERTAS.get("si:" + uid);
  if (!quien) return;
  const p = await env.ALERTAS.get("sp:" + quien, "json");
  if (!p || !p.invitados.includes(uid)) return;
  p.invitados = p.invitados.filter((i) => i !== uid);
  await env.ALERTAS.put("sp:" + quien, JSON.stringify(p));
}

async function participantes(env) {
  const lista = [];
  let cursor;
  do {
    const l = await env.ALERTAS.list({ prefix: "sp:", cursor });
    for (const k of l.keys) lista.push([k.name.slice(3), await env.ALERTAS.get(k.name, "json")]);
    cursor = l.list_complete ? null : l.cursor;
  } while (cursor);
  return lista;
}

// textos de la lista para publicar (troceados para el límite de 4096 caracteres de Telegram)
function textosLista(lista) {
  const lineas = lista.filas.map((f) => `${rango(f)} · ${f.nombre}`);
  const cab = `🎁 SORTEO DE NAVIDAD · LISTA DE PAPELETAS\n${lista.filas.length} participantes · ${lista.total} papeletas (del 1 al ${lista.total})\n` +
    `El ganador sale hoy con random.org, entre el 1 y el ${lista.total}, en un vídeo grabado sin cortes.\n\n`;
  const trozos = [];
  let t = cab;
  for (const l of lineas) {
    if ((t + l + "\n").length > 3800) { trozos.push(t); t = ""; }
    t += l + "\n";
  }
  trozos.push(t);
  return trozos;
}

// una tanda del recuento final; devuelve {lista} si ya está cerrada o {hechos, pendientes}
async function sorteoRecuento(env) {
  let lista = await env.ALERTAS.get("sorteo:lista", "json");
  if (lista) return { lista, nueva: false };
  let c = await env.ALERTAS.get("sorteo:cierre", "json");
  if (!c) {
    const todos = await participantes(env);
    todos.sort((a, b) => (a[1].alta < b[1].alta ? -1 : a[1].alta > b[1].alta ? 1 : a[0] < b[0] ? -1 : 1));
    c = { pend: todos.map(([id]) => id), filas: [], fuera: 0 };
  }
  for (const id of c.pend.splice(0, SORTEO_TANDA)) {
    if (c.filas.some((f) => f.id === id)) continue;
    const p = await env.ALERTAS.get("sp:" + id, "json");
    const dentro = p && (await estaEn(env, env.CANAL || "@BotinGamer", id));
    if (!dentro) { c.fuera++; continue; }
    const pp = await papeletas(env, id, p);
    c.filas.push({ id, nombre: nombrePublico(id, p), n: pp.total });
  }
  if (c.pend.length) {
    await env.ALERTAS.put("sorteo:cierre", JSON.stringify(c));
    return { hechos: c.filas.length + c.fuera, pendientes: c.pend.length };
  }
  let n = 1;
  for (const f of c.filas) { f.desde = n; n += f.n; }
  lista = { filas: c.filas, total: n - 1, fuera: c.fuera, cerrada: new Date().toISOString() };
  await env.ALERTAS.put("sorteo:lista", JSON.stringify(lista));
  await env.ALERTAS.delete("sorteo:cierre");
  return { lista, nueva: true };
}

async function enviarLista(env, chat, lista) {
  if (!lista.total) return plano(env, chat, "🎁 Sorteo cerrado: no hay participantes válidos.");
  await plano(env, chat, `✅ Lista del sorteo cerrada: ${lista.filas.length} participantes, ${lista.total} papeletas (${lista.fuera} fuera por no seguir en el canal).

` +
    `1) Reenvía al canal ${textosLista(lista).length > 1 ? "los " + textosLista(lista).length + " mensajes" : "el mensaje"} de abajo.
2) Graba el sorteo: random.org, del 1 al ${lista.total}.
3) Escríbeme /sorteo_numero y el número que salga para saber de quién es.

(Si necesitas la lista otra vez: /sorteo_lista)`);
  for (const t of textosLista(lista)) await plano(env, chat, t);
}

// cron cada 2 min: tras el cierre hace el recuento solo y, al acabar, manda la lista al admin
async function sorteoCierreAuto(env) {
  if (Date.now() < SORTEO.fin || !env.ADMIN_ID) return;
  if (await env.ALERTAS.get("sorteo:lista-enviada")) return;
  const r = await sorteoRecuento(env);
  if (!r.lista) return;
  await env.ALERTAS.put("sorteo:lista-enviada", "1");
  await enviarLista(env, env.ADMIN_ID, r.lista);
}

// admin: /sorteo_estado · /sorteo_lista (estado del recuento o la lista otra vez) · /sorteo_numero N
async function sorteoAdmin(env, chat, orden, arg) {
  if (orden === "/sorteo_estado") {
    const lista = await participantes(env);
    const inv = lista.reduce((a, [, p]) => a + p.invitados.length, 0);
    const top = lista.sort((a, b) => b[1].invitados.length - a[1].invitados.length).slice(0, 5)
      .map(([id, p]) => `• ${p.usuario ? "@" + p.usuario : p.nombre || id}: ${p.invitados.length}`).join("\n");
    return plano(env, chat, `🎁 Sorteo de Navidad\nApuntados: ${lista.length}\nAmigos invitados (siguen en el canal): ${inv}\nDesde el anuncio de Meta: ${(await env.ALERTAS.get("sorteo:start:meta")) || 0} abren el bot, ${(await env.ALERTAS.get("sorteo:apuntados:meta")) || 0} se apuntan, ${(await env.ALERTAS.get("alta:Sorteo Meta")) || 0} entran al canal\n\nQuién más invita:\n${top || "—"}`);
  }
  if (orden === "/sorteo_lista") {
    if (Date.now() < SORTEO.fin) return plano(env, chat, "Aún no ha terminado el plazo (" + SORTEO.textoFin + ").");
    const r = await sorteoRecuento(env);
    if (r.pendientes) return plano(env, chat, `⏳ Recuento: ${r.hechos} comprobados, quedan ${r.pendientes}. Lo sigue haciendo solo cada 2 minutos; cuando acabe te llega la lista.`);
    return enviarLista(env, chat, r.lista);
  }
  if (orden === "/sorteo_numero") {
    const lista = await env.ALERTAS.get("sorteo:lista", "json");
    if (!lista) return plano(env, chat, "Primero cierra la lista con /sorteo_lista.");
    const n = parseInt(arg, 10);
    const f = lista.filas.find((x) => n >= x.desde && n < x.desde + x.n);
    if (!f) return plano(env, chat, `Pon un número del 1 al ${lista.total}: /sorteo_numero 17`);
    const p = (await env.ALERTAS.get("sp:" + f.id, "json")) || {};
    return plano(env, chat, `🎟️ La papeleta ${n} es de ${f.nombre}: ${rango(f)}.\nContacto: ${p.usuario ? "@" + p.usuario : "sin @usuario"} · id ${f.id}\n(Si ya ha salido antes como ganador o suplente, se vuelve a tirar.)`);
  }
}

async function comando(env, chat, texto, from) {
  const [cmd, ...resto] = texto.trim().split("\n")[0].trim().split(/\s+/);
  const arg = resto.join(" ");
  const orden = cmd.toLowerCase().replace(/@\w+$/, "");

  if (orden === "/sorteo" || orden === "/papeletas" || (orden === "/start" && /^sorteo(_\w+)?$/.test(arg))) return sorteoApuntar(env, chat, from, arg.startsWith("sorteo_") ? arg.slice(7) : "");
  if (["/sorteo_estado", "/sorteo_lista", "/sorteo_numero"].includes(orden) && esAdmin(env, chat)) return sorteoAdmin(env, chat, orden, arg);

  if (orden === "/start") {
    if (arg.startsWith("a_")) return alertaProducto(env, chat, arg.slice(2));
    if (arg === "stock" || arg.startsWith("stock_")) {
      // stock_<origen> (ig, tt, yt, fb, web, canal…): cuenta de qué red llega la gente, sin guardar quién
      const origen = (arg.slice(6) || "directo").replace(/[^a-z0-9]/g, "").slice(0, 12) || "directo";
      const clave = "origen:stock:" + origen;
      await env.ALERTAS.put(clave, String((parseInt(await env.ALERTAS.get(clave), 10) || 0) + 1));
      return apuntarStock(env, chat, true);
    }
    return responder(env, chat, AYUDA);
  }
  if (orden === "/ayuda" || orden === "/help") return responder(env, chat, AYUDA);

  if (orden === "/alerta") {
    if (!arg) return responder(env, chat, "Escribe qué quieres vigilar, por ejemplo: `/alerta zelda` o `/alerta dualsense 50`");
    const a = interpretar(arg);
    if (!a.q && !a.plat) return responder(env, chat, "No he entendido qué vigilar. Prueba con `/alerta zelda` o `/alerta ps5 40`.");
    const u = await cargarUsuario(env, chat);
    if (u.alertas.length >= MAX_ALERTAS) return responder(env, chat, `Ya tienes ${MAX_ALERTAS} alertas. Borra alguna con /borrar.`);
    u.alertas.push(a);
    const ahora = (await chollos(env).catch(() => [])).filter((c) => encaja(a, c)).slice(0, 3);
    for (const c of ahora) u.enviados[c.clave] = c.precio;
    await guardarUsuario(env, chat, u);
    let msg = `✅ Alerta creada: ${describir(a)}.\nTe escribiré cuando aparezca un chollo que encaje.`;
    if (ahora.length) msg += "\n\n*Ahora mismo hay estos:*\n" + ahora.map((c) => `• ${c.titulo} — *${euros(c.precio)}* (-${c.descuento}%)\n${c.url}`).join("\n");
    return responder(env, chat, msg);
  }

  if (orden === "/precio") return consultarPrecio(env, chat, arg);

  if (orden === "/stock") return apuntarStock(env, chat, normaliza(arg) === "no" ? false : null);

  if (orden === "/misalertas") {
    const u = await cargarUsuario(env, chat);
    if (!u.alertas.length) return responder(env, chat, "No tienes alertas. Crea una con `/alerta zelda`.");
    return responder(env, chat, "*Tus alertas:*\n" + u.alertas.map((a, i) => `${i + 1}. ${describir(a)}`).join("\n") + "\n\nBorra una con `/borrar 1`.");
  }

  if (orden === "/borrar") {
    const u = await cargarUsuario(env, chat);
    if (normaliza(arg) === "todo") {
      await env.ALERTAS.delete("u:" + chat);
      return responder(env, chat, "🗑️ Borradas todas tus alertas y tus datos.");
    }
    const i = parseInt(arg, 10) - 1;
    if (isNaN(i) || !u.alertas[i]) return responder(env, chat, "Dime el número de la alerta (míralo en /misalertas) o `/borrar todo`.");
    const [quitada] = u.alertas.splice(i, 1);
    await guardarUsuario(env, chat, u);
    return responder(env, chat, `🗑️ Alerta borrada: ${describir(quitada)}.`);
  }

  if (orden === "/origenes") {
    if (!esAdmin(env, chat)) return responder(env, chat, "Este comando es solo para el equipo de Botín Gamer.");
    const l = await env.ALERTAS.list({ prefix: "origen:" });
    const filas = await Promise.all(l.keys.map(async (k) => [k.name.slice(7), parseInt(await env.ALERTAS.get(k.name), 10) || 0]));
    filas.sort((a, b) => b[1] - a[1]);
    return responder(env, chat, filas.length ? "*Altas por origen:*\n" + filas.map(([n, v]) => `• ${n}: ${v}`).join("\n") : "Aún no hay altas con origen.");
  }

  if (orden === "/enlaces") {
    if (!esAdmin(env, chat)) return responder(env, chat, "Este comando es solo para el equipo de Botín Gamer.");
    const { enlaces, altas } = await datosEnlaces(env);
    const filas = Object.entries(altas).sort((a, b) => b[1].total - a[1].total)
      .map(([n, a]) => `• ${n}: ${a.total} altas` + (a.dias[hoyMadrid()] ? ` (hoy ${a.dias[hoyMadrid()]})` : ""));
    const links = Object.entries(enlaces).map(([n, l]) => `• ${n}: ${l}`);
    return responder(env, chat, (filas.length ? "Altas por enlace (desde el 14-dic):\n" + filas.join("\n") : "Aún no hay altas contadas.")
      + (links.length ? "\n\nEnlaces:\n" + links.join("\n") : ""), { parse_mode: undefined });
  }

  if (orden === "/yo") return responder(env, chat, `Tu id de Telegram es \`${chat}\``);

  const MANUALES = { "/amazon": "Amazon", "/ali": "AliExpress", "/playasia": "Play-Asia", "/ig": "Instant Gaming" };
  if (MANUALES[orden]) {
    if (!esAdmin(env, chat)) return responder(env, chat, "Este comando es solo para el equipo de Botín Gamer.");
    return publicarManual(env, chat, arg, MANUALES[orden]);
  }

  if (orden === "/cupones") {
    if (!esAdmin(env, chat)) return responder(env, chat, "Este comando es solo para el equipo de Botín Gamer.");
    return publicarCupones(env, chat, texto);
  }

  if (orden === "/whatsapp") {
    if (!esAdmin(env, chat)) return responder(env, chat, "Este comando es solo para el equipo de Botín Gamer.");
    return paraWhatsapp(env, chat, arg.trim());
  }
  if (orden === "/resumenwa") {
    if (!esAdmin(env, chat)) return responder(env, chat, "Este comando es solo para el equipo de Botín Gamer.");
    return resumenWhatsapp(env, chat, arg.trim());
  }
  if (orden === "/wafiltro") {
    if (!esAdmin(env, chat)) return responder(env, chat, "Este comando es solo para el equipo de Botín Gamer.");
    return filtroWhatsapp(env, chat, arg.trim());
  }

  if (orden === "/programar" || orden === "/programados" || orden === "/desprogramar") {
    if (!esAdmin(env, chat)) return responder(env, chat, "Este comando es solo para el equipo de Botín Gamer.");
    if (orden === "/programados") return listarProgramados(env, chat);
    if (orden === "/desprogramar") return desprogramar(env, chat, arg.trim());
    return programar(env, chat, texto);
  }

  if (orden === "/borrarpost") { // /borrarpost 11 → borra ese mensaje del canal
    if (!esAdmin(env, chat)) return responder(env, chat, "Este comando es solo para el equipo de Botín Gamer.");
    const id = parseInt(arg, 10);
    if (!id) return responder(env, chat, "Uso: `/borrarpost <número del post>`");
    const r = await tg(env, "deleteMessage", { chat_id: env.CANAL, message_id: id });
    return responder(env, chat, r.ok ? `🗑️ Post ${id} borrado del canal.` : `No se pudo borrar el post ${id}: ${r.description}`);
  }

  if (orden === "/descripcion") { // solo actualiza la descripción del canal
    if (!esAdmin(env, chat)) return responder(env, chat, "Este comando es solo para el equipo de Botín Gamer.");
    const desc = await tg(env, "setChatDescription", { chat_id: env.CANAL, description: DESCRIPCION_CANAL });
    return responder(env, chat, desc.ok ? "📝 Descripción del canal actualizada (sin WhatsApp)." : `Descripción sin cambiar: ${desc.description}.`);
  }

  if (orden === "/sorteo_anuncio") { // publica y fija en el canal el anuncio del sorteo (con imagen y botón)
    if (!esAdmin(env, chat)) return responder(env, chat, "Este comando es solo para el equipo de Botín Gamer.");
    return responder(env, chat, await publicarAnuncioSorteo(env));
  }

  if (orden === "/bienvenida") { // publica y fija la bienvenida y pone la descripción del canal
    if (!esAdmin(env, chat)) return responder(env, chat, "Este comando es solo para el equipo de Botín Gamer.");
    const r = await tg(env, "sendMessage", { chat_id: env.CANAL, text: BIENVENIDA, parse_mode: "HTML",
      link_preview_options: { is_disabled: true } });
    if (!r.ok) return responder(env, chat, `No se pudo publicar: ${r.description}`);
    const fijar = await tg(env, "pinChatMessage", { chat_id: env.CANAL, message_id: r.result.message_id, disable_notification: true });
    const desc = await tg(env, "setChatDescription", { chat_id: env.CANAL, description: DESCRIPCION_CANAL });
    return responder(env, chat, `👋 Bienvenida publicada en ${env.CANAL}` +
      (fijar.ok ? " y fijada." : ` (sin fijar: ${fijar.description}).`) +
      (desc.ok ? " Descripción del canal actualizada." : ` Descripción sin cambiar: ${desc.description}.`));
  }

  if (orden === "/anunciowa") { // anuncia el canal de WhatsApp en el de Telegram y lo pone en la descripción
    if (!esAdmin(env, chat)) return responder(env, chat, "Este comando es solo para el equipo de Botín Gamer.");
    const r = await tg(env, "sendMessage", { chat_id: env.CANAL, text: ANUNCIO_WA, parse_mode: "HTML",
      link_preview_options: { is_disabled: true },
      reply_markup: { inline_keyboard: [[{ text: "📲 Seguir en WhatsApp", url: WA_CANAL }]] } });
    if (!r.ok) return responder(env, chat, `No se pudo publicar: ${r.description}`);
    const desc = await tg(env, "setChatDescription", { chat_id: env.CANAL, description: DESCRIPCION_CANAL });
    return responder(env, chat, `📲 Canal de WhatsApp anunciado en ${env.CANAL}.` +
      (desc.ok ? " Descripción actualizada." : ` Descripción sin cambiar: ${desc.description}.`));
  }

  if (orden === "/tiktok") { // enlace de un solo uso para conectar la cuenta de TikTok (Content Posting API)
    if (!esAdmin(env, chat)) return responder(env, chat, "Este comando es solo para el equipo de Botín Gamer.");
    if (!env.TIKTOK_CLIENT_KEY || !env.TIKTOK_CLIENT_SECRET) return responder(env, chat, "Falta configurar la app de TikTok (TIKTOK_CLIENT_KEY y TIKTOK_CLIENT_SECRET).");
    const enlace = await enlaceTiktok(env, "https://botingamer-bot.dosmediabilbao.workers.dev");
    return responder(env, chat, "Abre este enlace con la cuenta de TikTok de Botín Gamer (caduca en 15 min):", {
      reply_markup: { inline_keyboard: [[{ text: "🎵 Conectar TikTok", url: enlace }]] } });
  }

  if (orden === "/foto") { // pone el logo como foto del canal: /foto [@canal]
    if (!esAdmin(env, chat)) return responder(env, chat, "Este comando es solo para el equipo de Botín Gamer.");
    const destino = arg.trim() || env.CANAL;
    const variante = { "@botingamerswitch": "-switch", "@botingamerpc": "-pc", "@botingamerretro": "-retro" }[destino.toLowerCase()] || "";
    const img = await fetch(`https://botingamer.es/img/perfil-telegram${variante}.jpg?v=${Date.now()}`);
    if (!img.ok) return responder(env, chat, `No encuentro la foto en la web (${img.status}). Prueba tras la próxima pasada.`);
    const form = new FormData();
    form.append("chat_id", destino);
    form.append("photo", new Blob([await img.arrayBuffer()], { type: "image/jpeg" }), "botingamer.jpg");
    const r = await (await fetch(`https://api.telegram.org/bot${env.TELEGRAM_BOT_TOKEN}/setChatPhoto`, { method: "POST", body: form })).json();
    return responder(env, chat, r.ok ? `🖼️ Foto puesta en ${destino}.` : `No pude ponerla en ${destino}: ${r.description} (el bot necesita el permiso de cambiar la info del canal).`);
  }

  if (orden === "/quitar" || orden === "/amazonfuera") {
    if (!esAdmin(env, chat)) return responder(env, chat, "Este comando es solo para el equipo de Botín Gamer.");
    const id = arg.trim();
    if (!id) return responder(env, chat, "Uso: `/quitar <código>` (el que te di al publicarlo)");
    await env.ALERTAS.delete("man:" + id);
    return responder(env, chat, `🗑️ ${id} quitado; desaparece de la web en la próxima publicación.`);
  }

  return responder(env, chat, "No conozco ese comando.\n\n" + AYUDA);
}

// ---------- Amazon, AliExpress, Play-Asia e Instant Gaming semiautomáticos (solo admin) ----------
// /amazon <enlace> <precio> [precio_antes] [cupon:CODIGO] <título>
// /ali <enlace s.click de afiliado> <precio> [precio_antes] [cupon:CODIGO] <título>
// Publica en env.CANAL y lo guarda 3 días para la web (el motor lo lee de /manuales.json).

// ---------- posts programados (solo admin) ----------
// /programar [hoy|mañana|DD/MM] HH[:MM] /ig https://... 9,99 29,99 Título
// Se guarda en KV «prog:<ms>:<id>» y el cron (cada 15 min) lo lanza cuando llega la hora (hora de Madrid).
// /programados lista la cola · /desprogramar <n> quita el número n.

// ---------- WhatsApp (semimanual) ----------
// WhatsApp no deja publicar en canales por programa: el bot prepara los mejores
// botines con el formato de WhatsApp (*negrita*, ~tachado~) y el admin los pega.
const WA_DIAS = 3; // no repetir un chollo en WhatsApp durante estos días
const WA_CANAL = "https://whatsapp.com/channel/0029VbEGpKf0VycEispvsK3U";
const WA_HORAS = [20]; // hora de Madrid a la que el bot manda al admin el resumen del día
const WA_RESUMEN = 5;   // botines en el resumen diario

function horaMadrid(ms = Date.now()) {
  const f = new Intl.DateTimeFormat("es-ES", { timeZone: "Europe/Madrid", hour: "numeric", minute: "numeric", hourCycle: "h23" });
  const [h, m] = f.format(new Date(ms)).split(":").map(Number);
  return { h, m };
}

// el cron va cada 15 min: en el primer cuarto de cada hora de WA_HORAS manda el resumen al admin
async function whatsappAutomatico(env) {
  const { h, m } = horaMadrid();
  if (!env.ADMIN_ID || !WA_HORAS.includes(h) || m >= 15) return;
  const marca = `wa-tanda:${new Date().toISOString().slice(0, 10)}:${h}`;
  if (await env.ALERTAS.get(marca)) return;
  await env.ALERTAS.put(marca, "1", { expirationTtl: 86400 });
  await resumenWhatsapp(env, env.ADMIN_ID);
}

// los mejores botines que no hayan salido en WhatsApp en WA_DIAS días (sin repetir producto)
async function mejoresParaWhatsapp(env, filtro, n) {
  const todos = await chollos(env);
  const usados = new Set((await env.ALERTAS.list({ prefix: "wa:" })).keys.map((k) => k.name.slice(3)));
  // misma puntuación que el motor: rebaja ponderada por el ahorro en euros
  const puntos = (c) => c.descuento * Math.log1p(Math.max(c.precio_ref - c.precio, 0));
  const vistos = new Set(), elegidos = [];
  for (const c of todos.filter((c) => !usados.has(c.clave) && c.precio_ref > c.precio && (!filtro || encaja(filtro, c)))
    .sort((a, b) => puntos(b) - puntos(a))) {
    const nombre = normaliza(c.titulo).slice(0, 40);
    if (vistos.has(nombre)) continue;
    vistos.add(nombre);
    elegidos.push(c);
    if (elegidos.length === n) break;
  }
  return elegidos;
}

const NUMEROS = ["1️⃣", "2️⃣", "3️⃣", "4️⃣", "5️⃣", "6️⃣", "7️⃣", "8️⃣", "9️⃣", "🔟"];

function textoResumen(lista) {
  const dia = new Intl.DateTimeFormat("es-ES", { timeZone: "Europe/Madrid", weekday: "long", day: "numeric", month: "long" }).format(new Date());
  const items = lista.map((c, i) => {
    const antes = c.tienda_ref ? `en ${c.tienda_ref}: ${euros(c.precio_ref)}` : `~${euros(c.precio_ref)}~`;
    return `${NUMEROS[i]} *${c.titulo}*
💰 *${euros(c.precio)}* (-${c.descuento}%) · ${antes}
⚓ ${c.tienda} · 🗺️ ${c.url}`;
  }).join("\n\n");
  return `💰 *LOS ${lista.length} BOTINES DEL DÍA*
_${dia}_

${items}

🔔 ¿Solo quieres los de tu consola? Crea una alerta gratis: t.me/BotinGamerBot
🎁 Juegos gratis hoy: botingamer.es/juegos-gratis/

#publi`;
}

// /resumenwa [filtro] — un solo mensaje con los 5 mejores del día, listo para pegar en el canal de WhatsApp
async function resumenWhatsapp(env, chat, arg = "") {
  const texto_filtro = (arg || "").trim() || (await env.ALERTAS.get("wa-filtro")) || "";
  const filtro = texto_filtro ? interpretar(texto_filtro) : null;
  const elegidos = await mejoresParaWhatsapp(env, filtro, WA_RESUMEN);
  if (!elegidos.length) return responder(env, chat, "No hay botines nuevos para el resumen de WhatsApp ahora mismo.");
  const texto = textoResumen(elegidos);
  await tg(env, "sendMessage", { chat_id: chat, text: "📲 *Resumen del día para WhatsApp*\nPulsa «📤 Publicar en WhatsApp», elige el canal *Botín Gamer* y envía. Son 3 toques.",
    parse_mode: "Markdown" });
  await tg(env, "sendMessage", { chat_id: chat, text: texto, link_preview_options: { is_disabled: true },
    reply_markup: { inline_keyboard: [[{ text: "📤 Publicar en WhatsApp", url: "https://wa.me/?text=" + encodeURIComponent(texto) }]] } });
  for (const c of elegidos) await env.ALERTAS.put("wa:" + c.clave, "1", { expirationTtl: WA_DIAS * 86400 });
}

// /wafiltro switch 2 → el resumen de WhatsApp solo trae eso · /wafiltro todo → sin filtro
async function filtroWhatsapp(env, chat, arg) {
  if (!arg) {
    const f = await env.ALERTAS.get("wa-filtro");
    return responder(env, chat, f ? `📲 El resumen de WhatsApp solo trae: *${describir(interpretar(f))}*\n\`/wafiltro todo\` para quitarlo.`
      : "📲 El resumen de WhatsApp trae de todo.\nEjemplos: `/wafiltro switch 2` · `/wafiltro ps5` · `/wafiltro retro` · `/wafiltro switch 2 mario`");
  }
  if (/^(todo|nada|quitar|off)$/i.test(arg)) {
    await env.ALERTAS.delete("wa-filtro");
    return responder(env, chat, "📲 Filtro quitado: el resumen de WhatsApp vuelve a traer de todo.");
  }
  const a = interpretar(arg);
  if (!a.q && !a.plat && a.max == null) return responder(env, chat, "No he entendido el filtro. Ejemplo: `/wafiltro switch 2`");
  await env.ALERTAS.put("wa-filtro", arg);
  return responder(env, chat, `📲 Hecho: el resumen de WhatsApp (${WA_HORAS.map((h) => h + ":00").join(", ")}) y \`/whatsapp\` solo traerán *${describir(a)}*.`);
}

function textoWhatsapp(c) {
  const g = c.descuento >= 50 ? "🏴‍☠️ *¡TESORO A LA VISTA!*" : c.descuento >= 30 ? "💰 *¡BOTÍN JUGOSO!*" : "🔭 *¡BOTÍN AVISTADO!*";
  const antes = c.tienda_ref ? `⚔️ En ${c.tienda_ref}: ${euros(c.precio_ref)}` : `❌ ANTES: ~${euros(c.precio_ref)}~`;
  return `${g}\n\n*${c.titulo}*\n\n💰 AHORA: *${euros(c.precio)}* (-${c.descuento}%)\n${antes}\n⚓ Puerto: ${c.tienda}\n\n🗺️ ${c.url}\n\n#publi`;
}

// /whatsapp [n] [filtro] — p. ej. /whatsapp, /whatsapp 3, /whatsapp switch 2. Sin filtro usa el de /wafiltro.
async function paraWhatsapp(env, chat, arg, cuantos) {
  let n = cuantos || 5, texto_filtro = (arg || "").trim();
  const num = texto_filtro.match(/^(\d{1,2})(?:\s+|$)/);
  if (num) { n = parseInt(num[1], 10); texto_filtro = texto_filtro.slice(num[0].length).trim(); }
  n = Math.min(Math.max(n, 1), 10);
  if (!texto_filtro) texto_filtro = (await env.ALERTAS.get("wa-filtro")) || "";
  const filtro = texto_filtro ? interpretar(texto_filtro) : null;
  const elegidos = await mejoresParaWhatsapp(env, filtro, n);
  const de = filtro ? ` de ${describir(filtro)}` : "";
  if (!elegidos.length) return responder(env, chat, `No hay botines nuevos${de} para WhatsApp ahora mismo. Prueba más tarde.`);
  await responder(env, chat, `📲 *${elegidos.length} botines${de} para WhatsApp*\nEn cada uno: pulsa «📤 Enviar a WhatsApp» y elige el canal, o mantén pulsado → Copiar → pégalo en el canal. No se repetirán en ${WA_DIAS} días.`,
    { reply_markup: { inline_keyboard: [[{ text: "📲 Abrir el canal de WhatsApp", url: WA_CANAL }]] } });
  for (const c of elegidos) {
    const texto = textoWhatsapp(c);
    await tg(env, "sendMessage", { chat_id: chat, text: texto, link_preview_options: { is_disabled: true },
      reply_markup: { inline_keyboard: [[{ text: "📤 Enviar a WhatsApp", url: "https://wa.me/?text=" + encodeURIComponent(texto) }]] } });
    await env.ALERTAS.put("wa:" + c.clave, "1", { expirationTtl: WA_DIAS * 86400 });
  }
}

const PROGRAMABLES = ["/sorteo_anuncio", "/borrarpost", "/descripcion", "/whatsapp", "/resumenwa", "/ig", "/ali", "/amazon", "/playasia", "/cupones", "/bienvenida"];
const USO_PROGRAMAR = "Uso: `/programar [hoy|mañana|DD/MM] HH:MM <comando>`\nEjemplos:\n" +
  "`/programar 21:30 /ig https://www.instant-gaming.com/es/... 9,99 29,99 Elden Ring PC`\n" +
  "`/programar mañana 10:00 /ali https://s.click.aliexpress.com/e/_abc 39,90 59 Anbernic RG35XX`\n" +
  "`/programar 25/12 9:00 /cupones Navidad` (y debajo los códigos, como siempre)\n" +
  "Sale en la siguiente revisión del bot (cada 15 min). Ver la cola: /programados";

// minutos que Madrid va por delante de UTC en ese momento (60 en invierno, 120 en verano)
function desfaseMadrid(ms) {
  const p = Object.fromEntries(new Intl.DateTimeFormat("en-GB", { timeZone: "Europe/Madrid", hourCycle: "h23",
    year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit" }).formatToParts(new Date(ms))
    .map((x) => [x.type, Number(x.value)]));
  return (Date.UTC(p.year, p.month - 1, p.day, p.hour, p.minute) - Math.floor(ms / 60000) * 60000) / 60000;
}

function madrid(ms) { // {año, mes, dia} de Madrid para un instante
  const d = new Date(ms + desfaseMadrid(ms) * 60000);
  return { y: d.getUTCFullYear(), m: d.getUTCMonth(), d: d.getUTCDate() };
}

function horaMadridAMs(y, m, d, h, mi) {
  const aprox = Date.UTC(y, m, d, h, mi);
  return aprox - desfaseMadrid(aprox) * 60000;
}

const fechaBonita = (ms) => new Intl.DateTimeFormat("es-ES", { timeZone: "Europe/Madrid", weekday: "short", day: "numeric",
  month: "short", hour: "2-digit", minute: "2-digit" }).format(new Date(ms));

async function programar(env, chat, texto) {
  const m = texto.trim().match(/^\/programar(?:@\w+)?\s+(?:(hoy|ma[nñ]ana|\d{1,2}\/\d{1,2})\s+)?(\d{1,2})(?::(\d{2}))?h?\s+(\/[\s\S]+)$/i);
  if (!m) return responder(env, chat, USO_PROGRAMAR);
  const [, dia, hh, mm = "0", orden] = m;
  const cmd = orden.trim().split(/\s+/)[0].toLowerCase();
  if (!PROGRAMABLES.includes(cmd)) return responder(env, chat, `Solo se pueden programar: ${PROGRAMABLES.join(", ")}.`);
  const h = Number(hh), mi = Number(mm);
  if (h > 23 || mi > 59) return responder(env, chat, "Esa hora no existe.");
  const ahora = Date.now();
  let { y, m: mes, d } = madrid(ahora);
  if (dia && /^ma/i.test(dia)) ({ y, m: mes, d } = madrid(ahora + 86400000));
  else if (dia && dia.includes("/")) {
    const [dd, mo] = dia.split("/").map(Number);
    d = dd; mes = mo - 1;
    if (horaMadridAMs(y, mes, d, h, mi) < ahora) y += 1; // 05/01 en diciembre = el año que viene
  }
  let cuando = horaMadridAMs(y, mes, d, h, mi);
  if (!dia && cuando < ahora) cuando += 86400000; // «21:30» ya pasado hoy -> mañana
  if (cuando < ahora - 60000) return responder(env, chat, "Esa hora ya ha pasado.");
  const clave = `prog:${cuando}:${crypto.randomUUID().slice(0, 6)}`;
  await env.ALERTAS.put(clave, JSON.stringify({ texto: orden.trim(), chat, cuando }), { expirationTtl: Math.max(60, Math.ceil((cuando - ahora) / 1000) + 7 * 86400) });
  return responder(env, chat, `⏰ Programado para el ${fechaBonita(cuando)} (sale en la siguiente revisión, como mucho 15 min después).\nVer la cola: /programados`);
}

async function colaProgramados(env) {
  const { keys } = await env.ALERTAS.list({ prefix: "prog:" });
  return keys.map((k) => k.name).sort((a, b) => Number(a.split(":")[1]) - Number(b.split(":")[1]));
}

async function listarProgramados(env, chat) {
  const cola = await colaProgramados(env);
  if (!cola.length) return responder(env, chat, "No hay nada programado.\n\n" + USO_PROGRAMAR);
  const lineas = await Promise.all(cola.map(async (k, i) => {
    const p = await env.ALERTAS.get(k, "json");
    const resumen = (p?.texto || "").split("\n")[0].replace(/https?:\/\/\S+/, "…").slice(0, 70);
    return `${i + 1}. ${fechaBonita(Number(k.split(":")[1]))} · \`${resumen}\``;
  }));
  return responder(env, chat, `*Programados:*\n${lineas.join("\n")}\n\nQuitar uno: \`/desprogramar 1\``);
}

async function desprogramar(env, chat, arg) {
  const cola = await colaProgramados(env);
  const i = parseInt(arg, 10) - 1;
  if (isNaN(i) || !cola[i]) return responder(env, chat, "Dime el número (míralo en /programados).");
  await env.ALERTAS.delete(cola[i]);
  return responder(env, chat, `🗑️ Quitado el programado número ${i + 1}.`);
}

async function publicarProgramados(env) {
  const ahora = Date.now();
  for (const k of await colaProgramados(env)) {
    if (Number(k.split(":")[1]) > ahora) break;
    const p = await env.ALERTAS.get(k, "json");
    await env.ALERTAS.delete(k); // primero se borra: si algo falla no se publica dos veces
    if (!p) continue;
    await responder(env, p.chat, `⏰ Toca el programado: \`${p.texto.split("\n")[0].slice(0, 60)}\``);
    await comando(env, p.chat, p.texto);
  }
}

// ---------- bienvenida fijada y descripción del canal (/bienvenida) ----------
const DESCRIPCION_CANAL = "🏴‍☠️ Botines gaming con rebaja de verdad, revisados cada 15 min.\n🔔 Alertas: @BotinGamerBot\n🌐 botingamer.es\n🎁 Juegos gratis: botingamer.es/juegos-gratis/\n#publi: enlaces de afiliado, sin coste extra para ti.";
const ANUNCIO_SORTEO = `🎁 <b>SORTEO DE NAVIDAD: 50 € EN TARJETA REGALO</b> 🎄

Sorteamos una tarjeta regalo digital de 50 € y tú eliges de dónde: 🛒 Amazon · 🎮 PlayStation Store · 🍄 Nintendo eShop. Te llega el código por Telegram.

<b>Cómo participar:</b>
1️⃣ Estar en este canal ✅
2️⃣ Pulsar el botón «Participar» de abajo y darle a «Iniciar» en el bot. Te da 1 papeleta.

<b>Suma más papeletas:</b>
👥 +1 por cada amigo que entre al canal con tu enlace personal (hasta 10)
🕹️ +1 por cada canal temático en el que estés: @BotinGamerRetro · @BotinGamerSwitch · @BotinGamerPC

⏰ Hasta el 31 de diciembre a las 23:59, con las campanadas.
🔢 Al cierre numeramos todas las papeletas y publicamos la lista aquí.
🎲 El 1 de enero sacamos el ganador en directo con random.org, en vídeo y sin cortes.

Gratis, para mayores de 18 residentes en España. No patrocinado por Amazon, Sony ni Nintendo. <a href="https://botingamer.es/sorteo/">Bases</a>`;
// recordatorio (último aviso, 30-dic): sale poniendo «recordatorio» en la clave «sorteo:anuncio-pendiente»
const RECORDATORIO_SORTEO = `🚨 <b>¡ÚLTIMO AVISO! SORTEAMOS 50 € Y CERRAMOS CON LAS CAMPANADAS</b>

Es una <b>tarjeta regalo de 50 €</b> de Amazon, PlayStation o Nintendo: la eliges tú.

👀 <b>Solo hay unos 20 apuntados</b>, así que tienes muchas opciones de ganar.

⚠️ Estar en el canal no basta: <b>hay que apuntarse</b>. Es gratis: pulsa el botón de abajo y dale a «Iniciar».

🎟️ <b>¿Quieres más papeletas?</b>
• +1 por cada amigo nuevo que entre con tu enlace (hasta 10)
• +1 por cada canal en el que estés: @BotinGamerRetro, @BotinGamerSwitch y @BotinGamerPC

⏰ Hasta el 31 de diciembre a las 23:59.
🎲 El 1 de enero sacamos al ganador con random.org, en vídeo y sin cortes.

Gratis, para mayores de 18 residentes en España. No patrocinado por Amazon, Sony ni Nintendo. <a href="https://botingamer.es/sorteo/">Bases</a>`;
async function publicarAnuncioSorteo(env, texto = ANUNCIO_SORTEO) {
  const r = await tg(env, "sendPhoto", { chat_id: env.CANAL, photo: "https://botingamer.es/img/sorteo-navidad.jpg", caption: texto, parse_mode: "HTML",
    reply_markup: { inline_keyboard: [[{ text: "🎁 Participar en el sorteo", url: "https://t.me/BotinGamerBot?start=sorteo" }]] } });
  if (!r.ok) return `No se pudo publicar el anuncio: ${r.description}`;
  const fijar = await tg(env, "pinChatMessage", { chat_id: env.CANAL, message_id: r.result.message_id, disable_notification: false });
  await env.ALERTAS.put("sorteo:anuncio-post", String(r.result.message_id));
  return `🎁 Anuncio del sorteo publicado en ${env.CANAL} (post ${r.result.message_id})` + (fijar.ok ? " y fijado." : ` (sin fijar: ${fijar.description}).`);
}

// lista numerada en el canal, antes del sorteo (valor «lista» en la misma clave)
async function publicarListaSorteo(env) {
  const lista = await env.ALERTAS.get("sorteo:lista", "json");
  if (!lista) return "La lista del sorteo aún no está cerrada.";
  const posts = [];
  for (const text of textosLista(lista)) {
    const r = await tg(env, "sendMessage", { chat_id: env.CANAL, text });
    if (!r.ok) return `No se pudo publicar la lista: ${r.description}`;
    posts.push(r.result.message_id);
  }
  return `🎁 Lista del sorteo publicada en ${env.CANAL} (post ${posts.join(", ")}).`;
}
// resultado (valor «resultado»): vídeo + texto al canal y aviso privado al ganador. Lo prepara wrangler en KV:
// «sorteo:resultado» {texto, ganador, privado} y «sorteo:video» (mp4). Se borra antes de enviar: nunca sale dos veces.
async function publicarResultadoSorteo(env) {
  const d = await env.ALERTAS.get("sorteo:resultado", "json");
  const video = await env.ALERTAS.get("sorteo:video", "arrayBuffer");
  if (!d || !video) return "Falta el texto o el vídeo del resultado del sorteo.";
  await env.ALERTAS.delete("sorteo:resultado");
  const f = new FormData();
  f.append("chat_id", env.CANAL); f.append("caption", d.texto); f.append("parse_mode", "HTML"); f.append("supports_streaming", "true");
  f.append("width", String(d.ancho)); f.append("height", String(d.alto));
  f.append("video", new Blob([video], { type: "video/mp4" }), "sorteo.mp4");
  const r = await (await fetch(`https://api.telegram.org/bot${env.TELEGRAM_BOT_TOKEN}/sendVideo`, { method: "POST", body: f })).json();
  if (!r.ok) return `No se pudo publicar el resultado (al ganador no se le ha escrito): ${r.description}`;
  const g = await tg(env, "sendMessage", { chat_id: d.ganador, text: d.privado });
  return `🏆 Resultado publicado en ${env.CANAL} (post ${r.result.message_id}). ` +
    (g.ok ? "Mensaje entregado al ganador." : `NO se pudo escribir al ganador: ${g.description}`);
}
// valor «fijar»: fija el resultado (post 1706) y suelta los tres anuncios del sorteo, sin borrarlos
async function fijarResultadoSorteo(env) {
  const r = await tg(env, "pinChatMessage", { chat_id: env.CANAL, message_id: 1706, disable_notification: true });
  if (!r.ok) return `No se pudo fijar el resultado: ${r.description}`;
  const q = [];
  for (const id of [1623, 1360, 1090]) { const x = await tg(env, "unpinChatMessage", { chat_id: env.CANAL, message_id: id }); q.push(`${id} ${x.ok ? "ok" : x.description}`); }
  const c = await tg(env, "getChat", { chat_id: env.CANAL });
  return `📌 Resultado fijado. Anuncios soltados: ${q.join(" · ")}. Fijado ahora: ${c.result?.pinned_message?.message_id}`;
}
// valor «entregado»: avisa de que el premio está entregado, lo fija y suelta el resultado (1706), sin borrarlo
async function publicarPremioEntregado(env) {
  const r = await tg(env, "sendMessage", { chat_id: env.CANAL, text: `✅ Premio entregado

Mantis (…738), ganador del sorteo de Navidad, ya tiene su tarjeta regalo de 50 € de Amazon.es. ¡Enhorabuena! 🎉

Gracias a los 23 que habéis participado. El vídeo del sorteo sigue en el canal.` });
  if (!r.ok) return `No se pudo publicar la entrega: ${r.description}`;
  const id = r.result.message_id;
  const p = await tg(env, "pinChatMessage", { chat_id: env.CANAL, message_id: id, disable_notification: true });
  const u = p.ok ? await tg(env, "unpinChatMessage", { chat_id: env.CANAL, message_id: 1706 }) : p;
  const c = await tg(env, "getChat", { chat_id: env.CANAL });
  return `✅ Entrega publicada (post ${id}). Fijar: ${p.ok ? "ok" : p.description}. Soltar 1706: ${u.ok ? "ok" : u.description}. Fijado ahora: ${c.result?.pinned_message?.message_id}`;
}
// publicación pedida desde fuera del chat (clave KV «sorteo:anuncio-pendiente», la pone wrangler): sale en el cron de 2 min
async function anuncioPendiente(env) {
  const cual = await env.ALERTAS.get("sorteo:anuncio-pendiente");
  if (!cual) return;
  await env.ALERTAS.delete("sorteo:anuncio-pendiente");
  const t = cual === "lista" ? await publicarListaSorteo(env) : cual === "resultado" ? await publicarResultadoSorteo(env) : cual === "fijar" ? await fijarResultadoSorteo(env) : cual === "entregado" ? await publicarPremioEntregado(env) : await publicarAnuncioSorteo(env, cual === "recordatorio" ? RECORDATORIO_SORTEO : ANUNCIO_SORTEO);
  await env.ALERTAS.put("sorteo:anuncio-resultado", t);
  if (env.ADMIN_ID) await plano(env, env.ADMIN_ID, t);
}

const ANUNCIO_WA = `📲 <b>¡ABRIMOS PUERTO EN WHATSAPP!</b>

Ahora también puedes seguir a Botín Gamer en WhatsApp. Allí soltamos solo los <b>mejores botines del día</b>, unos pocos y bien elegidos, para quien prefiere no tener tanto movimiento.

🏴‍☠️ Aquí en Telegram seguimos con todo el botín, cada 15 minutos.

👉 <a href="${"https://whatsapp.com/channel/0029VbEGpKf0VycEispvsK3U"}">Seguir el canal de WhatsApp</a>`;
const BIENVENIDA = `🏴‍☠️ <b>¡BIENVENIDO A BORDO, GRUMETE!</b>

Aquí cazamos botines gaming: juegos, consolas y accesorios con rebaja de verdad en tiendas españolas (Xtralife, MediaMarkt, Instant Gaming, AliExpress, Amazon…).

🤖 Un robot revisa los precios cada 15 minutos y solo publica cuando la rebaja es real o es el precio más bajo visto.

<b>Cómo leer cada botín:</b>
🏴‍☠️ ¡Tesoro a la vista! → -50 % o más
💰 ¡Botín jugoso! → -30 % o más
🔭 ¡Botín avistado! → rebajas más pequeñas
🗺️ Mapa del tesoro → ficha con el historial de precio

<b>Botones de cada post:</b>
💰 ¡Botín! → si te parece un chollo
💀 Saqueado → si ya no está a ese precio
🔔 Avísame si baja → el bot te escribe cuando baje más

🔔 Alertas a tu medida: @BotinGamerBot (prueba con <code>/alerta ps5</code>)
🌐 Todos los chollos: <a href="https://botingamer.es">botingamer.es</a>
🕹️ Retro: @BotinGamerRetro
🔴 Switch: @BotinGamerSwitch
🖥️ PC: @BotinGamerPC

Comparte el canal con tu tripulación 👉 t.me/BotinGamer

#publi · Enlaces de afiliado: si compras, nos llevamos una pequeña comisión sin coste extra para ti.`;

const MANUAL_DIAS = 3;
// cabecera pirata según lo gordo que sea el botín (igual que grito() en motor/telegram.py)
const grito = (d) => d >= 50 ? "🏴‍☠️ <b>¡TESORO A LA VISTA!</b>" : d >= 30 ? "💰 <b>¡BOTÍN JUGOSO!</b>" : "🔭 <b>¡BOTÍN AVISTADO!</b>";
const escapa = (s) => s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
const esAdmin = (env, chat) => env.ADMIN_ID && String(chat) === String(env.ADMIN_ID);

async function asinDe(enlace) {
  let url = enlace;
  if (/amzn\.(eu|to)|a\.co\//.test(url)) { // enlace corto: seguir la redirección sin leer la página
    const r = await fetch(url, { method: "HEAD", redirect: "manual" });
    url = r.headers.get("location") || url;
  }
  const m = url.match(/\/(?:dp|gp\/product|gp\/aw\/d)\/([A-Z0-9]{10})/i);
  return m ? m[1].toUpperCase() : null;
}

async function publicarManual(env, chat, arg, tienda) {
  const uso = {
    "Amazon": "Uso: `/amazon <enlace> <precio> [precio antes] [cupon:CODIGO] <título>`\nEjemplo: `/amazon https://amzn.eu/d/abc 5,89 17 Bandolera Pokéball`",
    "AliExpress": "Uso: `/ali <enlace de afiliado> <precio> [precio antes] [cupon:CODIGO] <título>`\nEjemplo: `/ali https://s.click.aliexpress.com/e/_abc 39,90 59 cupon:ESGAMER5 Anbernic RG35XX`\nEl enlace sácalo con «Compartir» en la app de AliExpress Afiliados o en el generador de enlaces del portal.",
    "Play-Asia": "Uso: `/playasia <enlace del producto> <precio> [precio antes] [cupon:CODIGO] <título>`\nEjemplo: `/playasia https://www.play-asia.com/bunny-garden-2/13/70abcd 42,90 59 Bunny Garden 2 Switch`",
    "Instant Gaming": "Uso: `/ig <enlace del juego> <precio> [precio antes] [cupon:CODIGO] <título>`\nEjemplo: `/ig https://www.instant-gaming.com/es/12345-comprar-elden-ring/ 24,99 59,99 Elden Ring PC`\nPega el enlace normal: el código de afiliado lo pongo yo.",
  }[tienda];
  const partes = arg.split(/\s+/).filter(Boolean);
  const enlace = partes.shift();
  if (!enlace || !/^https?:\/\//.test(enlace)) return responder(env, chat, uso);
  const nums = [];
  while (partes.length && /^\d+(?:[.,]\d+)?€?$/.test(partes[0]) && nums.length < 2) nums.push(parseFloat(partes.shift().replace(",", ".").replace("€", "")));
  let cupon = "";
  const iCupon = partes.findIndex((p) => /^(cup[oó]n|codigo|código|code):\S+$/i.test(p));
  if (iCupon >= 0) cupon = partes.splice(iCupon, 1)[0].split(":").slice(1).join(":");
  const titulo = partes.join(" ");
  if (!nums.length || !titulo) return responder(env, chat, uso);

  let id, url;
  if (tienda === "Amazon") {
    const asin = await asinDe(enlace);
    if (!asin) return responder(env, chat, "No encuentro el producto en ese enlace. Usa el enlace de la ficha de Amazon (con /dp/).");
    id = asin;
    url = `https://www.amazon.es/dp/${asin}?tag=${env.AMAZON_TAG}`;
  } else if (tienda === "Play-Asia") {
    const u = new URL(enlace);
    if (!/(^|\.)play-asia\.com$/.test(u.hostname)) return responder(env, chat, "Ese enlace no es de play-asia.com.");
    u.search = "";
    u.searchParams.set("affiliate_id", env.PLAYASIA_ID); // afiliado de Retro del Norte
    const m = u.pathname.match(/\/13\/([0-9a-z]+)/i);
    id = "pa-" + (m ? m[1] : u.pathname.split("/").filter(Boolean).pop());
    url = u.toString();
  } else if (tienda === "Instant Gaming") {
    const u = new URL(enlace);
    if (!/(^|\.)instant-gaming\.com$/.test(u.hostname)) return responder(env, chat, "Ese enlace no es de instant-gaming.com.");
    u.search = ""; u.hash = "";
    u.searchParams.set("igr", env.IG_REF); // nuestro código de afiliado (sustituye cualquier otro)
    const m = u.pathname.match(/\/(\d+)-/);
    id = "ig-" + (m ? m[1] : u.pathname.split("/").filter(Boolean).pop());
    url = u.toString();
  } else {
    // solo enlaces de afiliado: los normales de aliexpress.com no pagan comisión
    const m = enlace.match(/s\.click\.aliexpress\.com\/e\/([\w-]+)/i);
    if (!m) return responder(env, chat, "Ese enlace no es de afiliado. Usa uno que empiece por https://s.click.aliexpress.com/e/ (botón «Compartir» de la app de Afiliados o el generador de enlaces del portal).");
    id = "ali-" + m[1];
    url = enlace;
  }

  const [precio, antes] = nums;
  // no se manda desde aquí: el motor (GitHub Actions) lo publica con la tarjeta maquetada, como los automáticos
  await env.ALERTAS.put("man:" + id, JSON.stringify({ tienda, id, titulo, precio, antes: antes || null, cupon, url,
    cuando: new Date().toISOString(), pendiente: true }), { expirationTtl: MANUAL_DIAS * 86400 });
  await lanzarMotor(env);
  const web = antes && antes > precio ? "y saldrá en la web (si la rebaja es de un 15 % o más)" : "(sin precio antes no sale en la web)";
  return responder(env, chat, `⏳ En cola: sale en el canal (${env.CANAL}) con su tarjeta en 2-4 minutos ${web}.
Para quitarlo de la web: \`/quitar ${id}\``);
}

// ---------- cupones generales de AliExpress (solo admin) ----------
// /cupones [título]            <- primera línea
// ESBF02 -2 13                 <- una línea por código: código, descuento y compra mínima (en cualquier orden)
// https://s.click.aliexpress.com/e/_xxx   <- opcional: enlace de afiliado a la campaña
// cualquier otra línea         <- nota que se añade tal cual (p. ej. «PayPal: -20€ extra»)
// Publica la lista en el canal, la fija y desfija la anterior. Sin líneas, enseña la lista guardada.

const BANNER_CUPONES = "https://botingamer.es/img/cupones.png?v=2"; // sale de herramientas/banner_cupones.py

const USO_CUPONES ="Uso (cada código en su línea: código, descuento y compra mínima):\n```\n/cupones Black Friday\nESBF02 -2 13\nESBF06 -6 46\nESBF10 -10 65\nhttps://s.click.aliexpress.com/e/_xxxx\n```\nPuedes añadir líneas de texto como notas. El enlace (opcional) tiene que ser de afiliado.";

async function publicarCupones(env, chat, texto) {
  const lineas = texto.split("\n").map((l) => l.trim()).filter(Boolean);
  const titulo = lineas.shift().replace(/^\/cupones(@\w+)?/i, "").trim() || "Cupones de AliExpress";
  const cupones = [], notas = [];
  let enlace = "";
  for (const l of lineas) {
    if (/^https?:\/\//.test(l)) { enlace = l.split(/\s+/)[0]; continue; }
    const codigo = (l.match(/\b(?=[A-Z0-9]*[A-Z])(?=[A-Z0-9]*\d)[A-Z0-9]{4,}\b/) || [])[0];
    const nums = codigo ? (l.replace(codigo, " ").match(/\d+(?:[.,]\d+)?/g) || []).map((n) => parseFloat(n.replace(",", "."))) : [];
    if (codigo && nums.length >= 2) cupones.push({ codigo, descuento: Math.min(...nums), minimo: Math.max(...nums) });
    else notas.push(l);
  }
  const guardado = await env.ALERTAS.get("cupones", "json");
  if (!cupones.length) {
    if (!guardado) return responder(env, chat, USO_CUPONES);
    return responder(env, chat, `*Cupones fijados ahora* (${guardado.titulo}):\n` +
      guardado.cupones.map((c) => `\`${c.codigo}\` -${c.descuento}€ desde ${c.minimo}€`).join("\n") + "\n\n" + USO_CUPONES);
  }
  if (enlace && !/s\.click\.aliexpress\.com\/e\//.test(enlace))
    return responder(env, chat, "El enlace tiene que ser de afiliado (https://s.click.aliexpress.com/e/…), si no, no cobramos comisión.");

  cupones.sort((a, b) => a.minimo - b.minimo);
  const num = (n) => String(n).replace(".", ",");
  let post = `<a href="${BANNER_CUPONES}">&#8203;</a>⚠️ <b>${escapa(titulo.toUpperCase())}</b> ‼️\n\n` +
    "<i>Consejo: mete todos los cupones el primer día aunque no compres todavía (prueba con algo caro en el carrito). " +
    "Una vez probados, se quedan guardados en tu cuenta durante toda la promo.</i>\n\n" +
    "🗝️ <b>Llaves del cofre activas en España:</b>\n";
  post += cupones.map((c) => `\n🛒 Compras desde <b>${num(c.minimo)}€</b>\n✂️ <code>${escapa(c.codigo)}</code>  ➜  <b>-${num(c.descuento)}€</b>`).join("\n");
  if (notas.length) post += "\n\n" + notas.map((n) => "➕ " + escapa(n)).join("\n");
  post += "\n\n👆 Toca el código para copiarlo y pégalo al pagar.";
  if (enlace) post += `\n\n🏴‍☠️ <b><a href="${enlace}">¡Al abordaje en AliExpress!</a></b> 👈`;
  post += "\n\n🔔 Más botín cada día en @BotinGamer\n\n#aliexpress #cupones #ofertas #gaming #botingamer #publi";

  const r = await tg(env, "sendMessage", { chat_id: env.CANAL, text: post, parse_mode: "HTML",
    link_preview_options: { url: BANNER_CUPONES, prefer_large_media: true, show_above_text: true } });
  if (!r.ok) return responder(env, chat, `No se pudo publicar: ${r.description}`);
  const id = r.result.message_id;
  if (guardado?.mensaje && guardado.canal === String(env.CANAL))
    await tg(env, "unpinChatMessage", { chat_id: env.CANAL, message_id: guardado.mensaje });
  const fijar = await tg(env, "pinChatMessage", { chat_id: env.CANAL, message_id: id, disable_notification: true });
  await env.ALERTAS.put("cupones", JSON.stringify({ titulo, cupones, notas, enlace, mensaje: id, canal: String(env.CANAL), cuando: new Date().toISOString() }));
  return responder(env, chat, `📌 ${cupones.length} cupones publicados en el canal (${env.CANAL})` +
    (fijar.ok ? " y fijados." : `, pero no pude fijarlos: ${fijar.description} (dale al bot el permiso de editar/fijar mensajes en el canal).`));
}

// ---------- botones de los posts: «💰 ¡Botín!» (buen chollo) y «💀 Saqueado» (ya no está) ----------
// callback_data "f:<clave>" / "x:<clave>". Un voto por persona y chollo (14 días).
// El contador se ve en el propio botón; los «ya no está» te llegan por privado (ADMIN_ID).

const VOTO_DIAS = 14;
const ETIQUETA_VOTO = { f: "💰 ¡Botín!", x: "💀 Saqueado" };

async function votar(env, q) {
  const [tipo, clave] = (q.data || "").split(":");
  if (!ETIQUETA_VOTO[tipo] || !clave) return tg(env, "answerCallbackQuery", { callback_query_id: q.id });
  const marca = `voto:${tipo}:${clave}:${q.from.id}`;
  if (await env.ALERTAS.get(marca))
    return tg(env, "answerCallbackQuery", { callback_query_id: q.id, text: "Ya habías votado este chollo 😉" });
  const ttl = { expirationTtl: VOTO_DIAS * 86400 };
  await env.ALERTAS.put(marca, "1", ttl);
  const votos = (await env.ALERTAS.get("votos:" + clave, "json")) || { f: 0, x: 0 };
  votos[tipo] += 1;
  await env.ALERTAS.put("votos:" + clave, JSON.stringify(votos), ttl);

  const msg = q.message;
  if (msg?.reply_markup) { // reescribe los textos con el contador y deja el resto de botones igual
    const teclado = msg.reply_markup.inline_keyboard.map((fila) => fila.map((b) => {
      const t = (b.callback_data || "").split(":")[0];
      return ETIQUETA_VOTO[t] ? { text: votos[t] ? `${ETIQUETA_VOTO[t]} (${votos[t]})` : ETIQUETA_VOTO[t], callback_data: b.callback_data } : b;
    }));
    await tg(env, "editMessageReplyMarkup", { chat_id: msg.chat.id, message_id: msg.message_id, reply_markup: { inline_keyboard: teclado } });
  }
  if (tipo === "x" && env.ADMIN_ID && msg) {
    const enlace = msg.chat.username ? `https://t.me/${msg.chat.username}/${msg.message_id}` : `mensaje ${msg.message_id}`;
    await tg(env, "sendMessage", { chat_id: env.ADMIN_ID, text: `💀 ${votos.x} persona(s) dicen que el chollo ${clave} está saqueado (agotado o sin precio): ${enlace}`,
      link_preview_options: { is_disabled: true } });
  }
  return tg(env, "answerCallbackQuery", { callback_query_id: q.id,
    text: tipo === "f" ? "💰 ¡Botín anotado, gracias!" : "💀 Gracias por avisar, lo revisamos" });
}

async function manualesVigentes(env) {
  const lista = [];
  let cursor;
  do {
    const pagina = await env.ALERTAS.list({ prefix: "man:", cursor });
    for (const k of pagina.keys) {
      const v = await env.ALERTAS.get(k.name, "json");
      if (v) lista.push(v);
    }
    cursor = pagina.list_complete ? null : pagina.cursor;
  } while (cursor);
  return lista;
}

async function alertaProducto(env, chat, clave) {
  const c = (await chollos(env).catch(() => [])).find((x) => x.clave === clave);
  if (!c) return responder(env, chat, "Ese chollo ya no está activo. Crea una alerta por nombre, por ejemplo `/alerta zelda`.");
  const u = await cargarUsuario(env, chat);
  if (u.alertas.length >= MAX_ALERTAS) return responder(env, chat, `Ya tienes ${MAX_ALERTAS} alertas. Borra alguna con /borrar.`);
  u.alertas = u.alertas.filter((a) => a.clave !== clave);
  u.alertas.push({ clave, titulo: c.titulo, max: c.precio });
  u.enviados[clave] = c.precio;
  await guardarUsuario(env, chat, u);
  return responder(env, chat, `✅ Te aviso si *${c.titulo}* baja de ${euros(c.precio)}.\n\nMás comandos: /ayuda`);
}

// ---------- cron ----------

async function repasar(env) {
  const lista = await chollos(env);
  let cursor;
  do {
    const pagina = await env.ALERTAS.list({ prefix: "u:", cursor });
    for (const k of pagina.keys) {
      const chat = k.name.slice(2);
      const u = await cargarUsuario(env, chat);
      let enviados = 0, cambiado = false;
      for (const c of lista) {
        if (enviados >= MAX_AVISOS_POR_PASADA) break;
        const previo = u.enviados[c.clave];
        if (previo != null && c.precio >= previo) continue;
        if (!u.alertas.some((a) => encaja(a, c))) continue;
        const r = await responder(env, chat, textoAviso(c));
        if (r.ok) { u.enviados[c.clave] = c.precio; enviados++; cambiado = true; }
        else if (r.error_code === 403) { await env.ALERTAS.delete(k.name); cambiado = false; break; } // bloqueó el bot
      }
      if (cambiado) {
        const vivos = new Set(lista.map((c) => c.clave));
        for (const clave of Object.keys(u.enviados)) if (!vivos.has(clave) && Object.keys(u.enviados).length > 300) delete u.enviados[clave];
        await guardarUsuario(env, chat, u);
      }
    }
    cursor = pagina.list_complete ? null : pagina.cursor;
  } while (cursor);
}

// ---------- stock de PS5 ----------
// El motor detecta cuándo vuelve el stock y lo deja en botingamer.es/datos/stock.json (últimas 48 h).
// Cada 15 min se mandan por privado los avisos nuevos a quien hizo /stock (clave st:<chat>).

async function apuntarStock(env, chat, alta) {
  const dentro = (await env.ALERTAS.get("st:" + chat)) !== null;
  if (alta === null) alta = !dentro; // /stock solo: alterna
  if (!alta) {
    await env.ALERTAS.delete("st:" + chat);
    return responder(env, chat, "🔕 Ya no te aviso del stock de PS5. Para volver: /stock");
  }
  await env.ALERTAS.put("st:" + chat, "1");
  return responder(env, chat, "🚨 *Apuntado al aviso de stock de PS5* (normal, Digital y Pro).\n\nEn cuanto vuelva a haber unidades en MediaMarkt, Xtralife, ToysRus, PCbox o Beep te escribo por aquí con el enlace. Vuelan rápido: entra en cuanto te llegue.\n\nPara quitarlo: `/stock no`");
}

async function repasarStock(env) {
  const r = await fetch(env.DATOS_URL.replace("chollos.json", "stock.json"), { cf: { cacheTtl: 0 } });
  if (!r.ok) return;
  const avisos = await r.json();
  const visto = (await env.ALERTAS.get("stockvisto")) || "";
  const nuevos = avisos.filter((a) => a.cuando > visto);
  if (!nuevos.length) return;
  await env.ALERTAS.put("stockvisto", nuevos.map((a) => a.cuando).sort().pop());
  if (!visto) return; // primera vez: solo marca dónde va
  const texto = "🚨 ¡Hay stock de PS5!\n\n" + nuevos.slice(0, 5).map((a) =>
    `🎮 ${a.titulo}\n💰 ${euros(a.precio)} · ${a.tienda}\n👉 ${a.url_afiliado}`).join("\n\n") +
    "\n\n#publi · /stock no para dejar de recibirlo";
  let cursor;
  do {
    const pagina = await env.ALERTAS.list({ prefix: "st:", cursor });
    for (const k of pagina.keys) {
      const res = await responder(env, k.name.slice(3), texto, { parse_mode: undefined }); // texto plano: los títulos traen * y _
      if (!res.ok && res.error_code === 403) await env.ALERTAS.delete(k.name); // bloqueó el bot
    }
    cursor = pagina.list_complete ? null : pagina.cursor;
  } while (cursor);
}

// ---------- motor ----------
// El cron de GitHub Actions se salta muchas pasadas, así que el cron de este Worker
// lanza el workflow cada 15 min (secret GH_TOKEN: token fine-grained con
// Actions: Read and write solo sobre el repo). GitHub encola, nunca solapa (concurrency).

async function lanzarMotor(env) {
  if (!env.GH_TOKEN) return;
  const r = await fetch(`https://api.github.com/repos/${env.REPO}/actions/workflows/motor.yml/dispatches`, {
    method: "POST",
    headers: {
      authorization: `Bearer ${env.GH_TOKEN}`, accept: "application/vnd.github+json",
      "x-github-api-version": "2022-11-28", "user-agent": "botingamer-bot",
    },
    body: JSON.stringify({ ref: "main" }),
  });
  if (!r.ok) console.log("lanzarMotor", r.status, await r.text());
}

// ---------- TikTok (Content Posting API oficial) ----------
// /tiktok (solo admin) da un enlace de un solo uso para conectar la cuenta @botingamer.es; TikTok vuelve a
// /tiktok/callback y el permiso (refresh token, 1 año) se guarda en KV. GitHub pide un token fresco a
// /tiktok/token con una clave derivada del token del bot, que ya tiene, y sube el vídeo (motor/tiktok.py).
const TT_SCOPES = "user.info.basic,video.publish,video.upload";

async function claveTiktok(env) {
  const h = await crypto.subtle.digest("SHA-256", new TextEncoder().encode("botingamer-tiktok:" + env.TELEGRAM_BOT_TOKEN));
  return [...new Uint8Array(h)].map((b) => b.toString(16).padStart(2, "0")).join("").slice(0, 48);
}

async function enlaceTiktok(env, origen) {
  const estado = crypto.randomUUID();
  await env.ALERTAS.put("tt-estado:" + estado, "1", { expirationTtl: 900 });
  const q = new URLSearchParams({ client_key: env.TIKTOK_CLIENT_KEY, scope: TT_SCOPES, response_type: "code",
    redirect_uri: `${origen}/tiktok/callback`, state: estado });
  return `https://www.tiktok.com/v2/auth/authorize/?${q}`;
}

async function tokenTiktok(env, params) {
  const r = await fetch("https://open.tiktokapis.com/v2/oauth/token/", {
    method: "POST", headers: { "content-type": "application/x-www-form-urlencoded" },
    body: new URLSearchParams({ client_key: env.TIKTOK_CLIENT_KEY, client_secret: env.TIKTOK_CLIENT_SECRET, ...params }),
  });
  const d = await r.json();
  if (!d.access_token) throw new Error("TikTok: " + (d.error_description || d.error || r.status));
  const guardado = { access_token: d.access_token, refresh_token: d.refresh_token, open_id: d.open_id,
    expira: Date.now() + (d.expires_in - 600) * 1000 };
  await env.ALERTAS.put("tiktok", JSON.stringify(guardado));
  return guardado;
}

async function rutasTiktok(env, url, req) {
  if (url.pathname === "/tiktok/callback") {
    const estado = url.searchParams.get("state");
    if (!estado || !(await env.ALERTAS.get("tt-estado:" + estado))) return new Response("Enlace caducado: pide otro con /tiktok", { status: 400 });
    await env.ALERTAS.delete("tt-estado:" + estado);
    if (url.searchParams.get("error")) return new Response("TikTok no dio permiso: " + url.searchParams.get("error_description"), { status: 400 });
    await tokenTiktok(env, { code: url.searchParams.get("code"), grant_type: "authorization_code", redirect_uri: `${url.origin}/tiktok/callback` });
    if (env.ADMIN_ID) await responder(env, env.ADMIN_ID, "✅ TikTok conectado: los vídeos se publicarán solos.");
    return new Response("✅ TikTok conectado con Botín Gamer. Ya puedes cerrar esta pestaña.", { headers: { "content-type": "text/plain; charset=utf-8" } });
  }
  if (url.pathname === "/tiktok/token" && req.method === "POST") {
    if (req.headers.get("X-Clave") !== (await claveTiktok(env))) return new Response("no", { status: 401 });
    let t = await env.ALERTAS.get("tiktok", "json");
    if (!t) return Response.json({ error: "sin conectar: manda /tiktok al bot" }, { status: 404 });
    if (Date.now() > t.expira) t = await tokenTiktok(env, { grant_type: "refresh_token", refresh_token: t.refresh_token });
    return Response.json({ access_token: t.access_token });
  }
  return null;
}

// ---------- enlaces de invitación con nombre (para medir anuncios) ----------
// 14-dic-2026: cada anuncio lleva su propio enlace de invitación al canal; al entrar alguien por él,
// Telegram manda un chat_member con invite_link.name y aquí se cuenta (KV «alta:<nombre>», «alta:<nombre>:<día>»).
const ENLACES = ["Meta ads", "Google ads", "Sorteo Meta"];   // «Sorteo Meta»: anuncio del sorteo (22-dic-2026); se crean solos (una vez) y se guardan en KV «enlace:<nombre>»

const hoyMadrid = () => new Date().toLocaleDateString("sv-SE", { timeZone: "Europe/Madrid" });
const sumar = async (env, clave) => env.ALERTAS.put(clave, String((parseInt(await env.ALERTAS.get(clave), 10) || 0) + 1));

async function contarAlta(env, cm) {
  const antes = cm.old_chat_member && cm.old_chat_member.status, ahora = cm.new_chat_member && cm.new_chat_member.status;
  const era = antes === "left" || antes === "kicked", es = ["member", "administrator", "creator"].includes(ahora);
  if (!(era && es)) {
    if (["member"].includes(antes) && ["left", "kicked"].includes(ahora)) await sumar(env, `baja:${hoyMadrid()}`);
    return;
  }
  const nombre = (cm.invite_link && cm.invite_link.name) || "sin enlace";
  await sumar(env, `alta:${nombre}`);
  await sumar(env, `alta:${nombre}:${hoyMadrid()}`);
}

async function crearEnlaces(env) {
  for (const nombre of ENLACES) {
    if (await env.ALERTAS.get("enlace:" + nombre)) continue;
    const r = await tg(env, "createChatInviteLink", { chat_id: env.CANAL || "@BotinGamer", name: nombre });
    if (!r.ok) { await env.ALERTAS.put("enlace-error", `${nombre}: ${r.description || "sin respuesta"}`, { expirationTtl: 86400 }); continue; }
    await env.ALERTAS.put("enlace:" + nombre, r.result.invite_link);
    if (env.ADMIN_ID) await responder(env, env.ADMIN_ID, `🔗 Enlace de invitación «${nombre}» creado: ${r.result.invite_link}\nLas altas que entren por él las ves con /enlaces.`, { parse_mode: undefined });
  }
}

async function datosEnlaces(env) {
  const enlaces = {};
  for (const k of (await env.ALERTAS.list({ prefix: "enlace:" })).keys) enlaces[k.name.slice(7)] = await env.ALERTAS.get(k.name);
  const altas = {};
  for (const k of (await env.ALERTAS.list({ prefix: "alta:" })).keys) {
    const [nombre, dia] = k.name.slice(5).split(":");
    altas[nombre] = altas[nombre] || { total: 0, dias: {} };
    const v = parseInt(await env.ALERTAS.get(k.name), 10) || 0;
    if (dia) altas[nombre].dias[dia] = v; else altas[nombre].total = v;
  }
  return { enlaces, altas, error: await env.ALERTAS.get("enlace-error") };
}

// ---------- entrada ----------

export default {
  async fetch(req, env) {
    const url = new URL(req.url);
    if (url.pathname === "/setup") {
      const w = await tg(env, "setWebhook", {
        url: `${url.origin}/webhook`, secret_token: await secretoWebhook(env), allowed_updates: ["message", "callback_query", "chat_member"], drop_pending_updates: true,
      });
      const c = await tg(env, "setMyCommands", { commands: [
        { command: "precio", description: "¿Está bien de precio? /precio dualsense" },
        { command: "alerta", description: "Crear una alerta: /alerta zelda 30" },
        { command: "misalertas", description: "Ver tus alertas" },
        { command: "borrar", description: "Borrar una alerta: /borrar 1 o /borrar todo" },
        { command: "ayuda", description: "Cómo funciona" },
      ] });
      // nombre distinto del canal para encontrarlo fácil en el buscador de Telegram
      const n = await tg(env, "setMyName", { name: "Botín Gamer Bot 🔔 Alertas" });
      return Response.json({ webhook: w.ok, comandos: c.ok, nombre: n.ok || n.description, descripcion: w.description });
    }
    if (url.pathname.startsWith("/tiktok/")) {
      try {
        const r = await rutasTiktok(env, url, req);
        if (r) return r;
      } catch (e) {
        return new Response(String(e.message || e), { status: 502 });
      }
    }
    if (url.pathname === "/enlaces.json") {
      return Response.json(await datosEnlaces(env), { headers: { "cache-control": "no-store" } });
    }
    if (url.pathname === "/manuales.json") {
      return Response.json(await manualesVigentes(env), { headers: { "cache-control": "no-store" } });
    }
    if (url.pathname === "/webhook" && req.method === "POST") {
      if (req.headers.get("X-Telegram-Bot-Api-Secret-Token") !== (await secretoWebhook(env))) return new Response("no", { status: 401 });
      const upd = await req.json();
      if (upd.chat_member) {
        try {
          await sorteoBaja(env, upd.chat_member);
          if (await sorteoAlta(env, upd.chat_member)) await sumar(env, `alta:Sorteo:${hoyMadrid()}`).then(() => sumar(env, "alta:Sorteo"));
          else await contarAlta(env, upd.chat_member);
        } catch (e) { /* un alta sin contar no importa */ }
        return new Response("ok");
      }
      if (upd.callback_query && upd.callback_query.data === "sorteo") {
        const q = upd.callback_query;
        try { await tg(env, "answerCallbackQuery", { callback_query_id: q.id }); await sorteoApuntar(env, q.from.id, q.from); } catch (e) { /* nada */ }
        return new Response("ok");
      }
      if (upd.callback_query) {
        try { await votar(env, upd.callback_query); } catch (e) { /* un voto perdido no importa */ }
        return new Response("ok");
      }
      const m = upd.message;
      // en grupos (el chat del canal) solo responde a /precio; lo demás va por privado
      const enGrupo = m && m.chat && (m.chat.type === "group" || m.chat.type === "supergroup");
      if (enGrupo && /^\/precio(@\w+)?(\s|$)/i.test(m.text || "")) {
        try { await consultarPrecio(env, m.chat.id, m.text.replace(/^\/precio(@\w+)?/i, "").trim()); } catch (e) { /* nada */ }
        return new Response("ok");
      }
      if (m && m.chat && m.chat.type === "private" && m.text) {
        try { await comando(env, m.chat.id, m.text, m.from); }
        catch (e) { await responder(env, m.chat.id, "Ups, algo ha fallado. Inténtalo de nuevo en un rato."); }
      }
      return new Response("ok");
    }
    return new Response("Botín Gamer · bot de alertas. Escríbenos en https://t.me/BotinGamerBot", { headers: { "content-type": "text/plain; charset=utf-8" } });
  },
  async scheduled(evento, env, ctx) {
    if (evento.cron === "*/2 * * * *") return ctx.waitUntil(Promise.all([sorteoCierreAuto(env).catch(() => {}), anuncioPendiente(env).catch(() => {})]));
    ctx.waitUntil(Promise.all([repasar(env), repasarStock(env).catch(() => {}), lanzarMotor(env), publicarProgramados(env), crearEnlaces(env).catch(() => {}), anuncioPendiente(env).catch(() => {})]));
  },
};
