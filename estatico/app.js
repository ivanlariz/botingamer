// Filtros, buscador y "ver más" de los listados de Botín Gamer (sin dependencias).
(function () {
  var POR_PAGINA = 48;
  var rejilla = document.getElementById("rejilla");
  var caja = document.querySelector(".filtros");

  // copiar enlace en las fichas
  document.querySelectorAll(".copiar").forEach(function (b) {
    b.addEventListener("click", function () {
      navigator.clipboard.writeText(b.dataset.url).then(function () { b.textContent = "¡Copiado!"; });
    });
  });

  if (!rejilla || !caja) return;
  var tarjetas = Array.prototype.slice.call(rejilla.querySelectorAll(".tarjeta"));
  var q = document.getElementById("f-q"), cat = document.getElementById("f-cat");
  var max = document.getElementById("f-max"), orden = document.getElementById("f-orden");
  var verMas = document.getElementById("ver-mas"), vacio = document.getElementById("vacio"), n = document.getElementById("f-n");
  var plat = caja.dataset.plat || "", catFija = caja.dataset.cat || "", visibles = POR_PAGINA;

  // búsqueda desde la cabecera (?q=)
  var params = new URLSearchParams(location.search);
  if (params.get("q")) {
    q.value = params.get("q");
    document.getElementById("chollos") && document.getElementById("chollos").scrollIntoView();
  }

  function aplicar() {
    var texto = (q.value || "").toLowerCase().trim().split(/\s+/).filter(Boolean);
    var c = catFija || (cat ? cat.value : ""), m = parseFloat(max.value) || Infinity, o = orden.value;
    var lista = tarjetas.filter(function (t) {
      if (plat && t.dataset.p !== plat) return false;
      if (c && t.dataset.c !== c) return false;
      if (parseFloat(t.dataset.precio) > m) return false;
      return texto.every(function (w) { return t.dataset.t.indexOf(w) !== -1; });
    });
    var clave = { pts: "pts", dto: "dto", ahorro: "ahorro", barato: "precio" }[o];
    lista.sort(function (a, b) {
      var x = parseFloat(a.dataset[clave]), y = parseFloat(b.dataset[clave]);
      return o === "barato" ? x - y : y - x;
    });
    tarjetas.forEach(function (t) { t.hidden = true; });
    lista.forEach(function (t, i) { rejilla.appendChild(t); t.hidden = i >= visibles; });
    n.textContent = lista.length + (lista.length === 1 ? " chollo" : " chollos");
    verMas.hidden = lista.length <= visibles;
    vacio.hidden = lista.length > 0;
  }

  caja.querySelectorAll(".chip").forEach(function (ch) {
    ch.addEventListener("click", function () {
      caja.querySelectorAll(".chip").forEach(function (x) { x.classList.remove("activo"); });
      ch.classList.add("activo"); plat = ch.dataset.f; visibles = POR_PAGINA; aplicar();
    });
  });
  [q, cat, max, orden].forEach(function (el) {
    if (el) el.addEventListener("input", function () { visibles = POR_PAGINA; aplicar(); });
  });
  verMas.addEventListener("click", function () { visibles += POR_PAGINA; aplicar(); });
  aplicar();
})();

// franja de stock PS5: cuenta atrás hasta la próxima búsqueda (cada 15 min desde la última)
(function () {
  var el = document.querySelector(".fs-cuenta");
  if (!el) return;
  var b = el.querySelector("b"), ultima = +el.dataset.ultima * 1000, ciclo = 15 * 60 * 1000;
  function pinta() {
    var falta = ultima + ciclo - Date.now();
    if (falta <= 0) { el.firstChild.nodeValue = " · "; b.textContent = "Buscando ahora…"; return; }
    var m = Math.floor(falta / 60000), s = Math.floor(falta / 1000) % 60;
    el.firstChild.nodeValue = " · Nueva búsqueda en ";
    b.textContent = m + ":" + (s < 10 ? "0" : "") + s;
  }
  pinta(); setInterval(pinta, 1000);
})();
