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
  let max = null;
  const m = t.match(/(?:^|\s)(\d+(?:[.,]\d+)?)\s*(?:€|eur|euros)?$/);
  if (m) { max = parseFloat(m[1].replace(",", ".")); t = t.slice(0, m.index).trim(); }
  let plat = "";
  for (const k of Object.keys(PLATAFORMAS).sort((a, b) => b.length - a.length)) {
    const re = new RegExp(`(^|\\s)${k}(\\s|$)`);
    if (re.test(t)) { plat = PLATAFORMAS[k]; t = t.replace(re, " ").trim(); break; }
  }
  return { q: t, plat, max };
}

function encaja(a, c) {
  if (a.clave) return c.clave === a.clave && c.precio < a.max;
  if (a.plat && c.plataforma !== a.plat) return false;
  if (a.max != null && c.precio > a.max) return false;
  const titulo = normaliza(c.titulo);
  return (a.q || "").split(" ").filter(Boolean).every((w) => titulo.includes(w));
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
  return `🔔 *Tu alerta ha saltado*\n\n✅ ${c.titulo}\n🟢 *${euros(c.precio)}* (-${c.descuento}%) · ${c.tienda_ref ? "en " + c.tienda_ref : "antes"} ${euros(c.precio_ref)}\n🏬 ${c.tienda}\n\n👉 ${c.url}\n\n_#Publicidad · /misalertas para gestionarlas_`;
}

// ---------- comandos ----------

async function comando(env, chat, texto) {
  const [cmd, ...resto] = texto.trim().split("\n")[0].trim().split(/\s+/);
  const arg = resto.join(" ");
  const orden = cmd.toLowerCase().replace(/@\w+$/, "");

  if (orden === "/start") {
    if (arg.startsWith("a_")) return alertaProducto(env, chat, arg.slice(2));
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

  if (orden === "/yo") return responder(env, chat, `Tu id de Telegram es \`${chat}\``);

  if (orden === "/amazon") {
    if (!env.ADMIN_ID || String(chat) !== String(env.ADMIN_ID)) return responder(env, chat, "Este comando es solo para el equipo de Botín Gamer.");
    return publicarAmazon(env, chat, arg);
  }

  if (orden === "/amazonfuera") {
    if (!env.ADMIN_ID || String(chat) !== String(env.ADMIN_ID)) return responder(env, chat, "Este comando es solo para el equipo de Botín Gamer.");
    const asin = /^[A-Z0-9]{10}$/i.test(arg) ? arg.toUpperCase() : await asinDe(arg);
    if (!asin) return responder(env, chat, "Uso: `/amazonfuera <ASIN o enlace>`");
    await env.ALERTAS.delete("amz:" + asin);
    return responder(env, chat, `🗑️ ${asin} quitado; desaparece de la web en la próxima publicación.`);
  }

  return responder(env, chat, "No conozco ese comando.\n\n" + AYUDA);
}

// ---------- Amazon semiautomático (solo admin) ----------
// /amazon <enlace> <precio> [precio_antes] <título>
// Publica en env.CANAL (por defecto el canal de pruebas) con el tag de afiliado.

const AMAZON_DIAS = 3;
const escapa = (s) => s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");

async function asinDe(enlace) {
  let url = enlace;
  if (/amzn\.(eu|to)|a\.co\//.test(url)) { // enlace corto: seguir la redirección sin leer la página
    const r = await fetch(url, { method: "HEAD", redirect: "manual" });
    url = r.headers.get("location") || url;
  }
  const m = url.match(/\/(?:dp|gp\/product|gp\/aw\/d)\/([A-Z0-9]{10})/i);
  return m ? m[1].toUpperCase() : null;
}

async function publicarAmazon(env, chat, arg) {
  const uso = "Uso: `/amazon <enlace> <precio> [precio antes] <título>`\nEjemplo: `/amazon https://amzn.eu/d/abc 5,89 17 Bandolera Pokéball`";
  const partes = arg.split(/\s+/).filter(Boolean);
  const enlace = partes.shift();
  if (!enlace || !/^https?:\/\//.test(enlace)) return responder(env, chat, uso);
  const nums = [];
  while (partes.length && /^\d+(?:[.,]\d+)?€?$/.test(partes[0]) && nums.length < 2) nums.push(parseFloat(partes.shift().replace(",", ".").replace("€", "")));
  const titulo = partes.join(" ");
  if (!nums.length || !titulo) return responder(env, chat, uso);
  const asin = await asinDe(enlace);
  if (!asin) return responder(env, chat, "No encuentro el producto en ese enlace. Usa el enlace de la ficha de Amazon (con /dp/).");
  const [precio, antes] = nums;
  const url = `https://www.amazon.es/dp/${asin}?tag=${env.AMAZON_TAG}`;
  let texto = `✅ <b>${escapa(titulo)}</b> #Publicidad\n\n🟢 AHORA: <b>${euros(precio)}</b>`;
  if (antes && antes > precio) texto += ` (-${Math.round((1 - precio / antes) * 100)}%)\n❌ ANTES: <s>${euros(antes)}</s>`;
  texto += `\n🏬 Amazon\n\n🛒 <a href="${url}">Ver en Amazon</a>`;
  const r = await tg(env, "sendMessage", { chat_id: env.CANAL, text: texto, parse_mode: "HTML" });
  if (!r.ok) return responder(env, chat, `No se pudo publicar: ${r.description}`);
  // también a la web: el motor lo lee de /amazon.json en su siguiente pasada (caduca a los 3 días)
  await env.ALERTAS.put("amz:" + asin, JSON.stringify({ asin, titulo, precio, antes: antes || null, url, cuando: new Date().toISOString() }),
    { expirationTtl: AMAZON_DIAS * 86400 });
  const web = antes && antes > precio ? "y saldrá en la web en la próxima publicación (si la rebaja es de un 15 % o más)" : "(sin precio antes no sale en la web)";
  return responder(env, chat, `📣 Publicado en el canal (${env.CANAL}) ${web}.
Para quitarlo de la web: \`/amazonfuera ${asin}\``);
}

async function amazonVigentes(env) {
  const lista = [];
  let cursor;
  do {
    const pagina = await env.ALERTAS.list({ prefix: "amz:", cursor });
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

// ---------- entrada ----------

export default {
  async fetch(req, env) {
    const url = new URL(req.url);
    if (url.pathname === "/setup") {
      const w = await tg(env, "setWebhook", {
        url: `${url.origin}/webhook`, secret_token: await secretoWebhook(env), allowed_updates: ["message"], drop_pending_updates: true,
      });
      const c = await tg(env, "setMyCommands", { commands: [
        { command: "alerta", description: "Crear una alerta: /alerta zelda 30" },
        { command: "misalertas", description: "Ver tus alertas" },
        { command: "borrar", description: "Borrar una alerta: /borrar 1 o /borrar todo" },
        { command: "ayuda", description: "Cómo funciona" },
      ] });
      return Response.json({ webhook: w.ok, comandos: c.ok, descripcion: w.description });
    }
    if (url.pathname === "/amazon.json") {
      return Response.json(await amazonVigentes(env), { headers: { "cache-control": "no-store" } });
    }
    if (url.pathname === "/webhook" && req.method === "POST") {
      if (req.headers.get("X-Telegram-Bot-Api-Secret-Token") !== (await secretoWebhook(env))) return new Response("no", { status: 401 });
      const upd = await req.json();
      const m = upd.message;
      if (m && m.chat && m.chat.type === "private" && m.text) {
        try { await comando(env, m.chat.id, m.text); }
        catch (e) { await responder(env, m.chat.id, "Ups, algo ha fallado. Inténtalo de nuevo en un rato."); }
      }
      return new Response("ok");
    }
    return new Response("Botín Gamer · bot de alertas. Escríbenos en https://t.me/BotinGamerBot", { headers: { "content-type": "text/plain; charset=utf-8" } });
  },
  async scheduled(evento, env, ctx) {
    ctx.waitUntil(repasar(env));
  },
};
