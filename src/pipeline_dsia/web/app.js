// Página web del proyecto: todo lo que enseña lo pide a la API (/api/... y /health).
// Los textos que llegan de la API se insertan siempre con textContent, nunca como HTML.
"use strict";

const $ = (selector) => document.querySelector(selector);
const NOMBRES = {};                 // id del carburante → nombre ("gasolina_95" → "gasolina 95")
let filtrosBusqueda = null;         // filtros de la última búsqueda (para "Explicar con IA")
let estacionActual = null;          // última estación consultada (para cambiar el carburante del gráfico)

// --------------------------------------------------------------------------------------
// Utilidades
// --------------------------------------------------------------------------------------

async function api(ruta, opciones = {}) {
  const cabeceras = { Accept: "application/json" };
  if (opciones.body) cabeceras["Content-Type"] = "application/json";
  const respuesta = await fetch(ruta, { ...opciones, headers: cabeceras });
  let cuerpo = null;
  try { cuerpo = await respuesta.json(); } catch { /* respuesta sin JSON */ }
  if (!respuesta.ok) {
    let detalle = `Error ${respuesta.status}`;
    if (cuerpo && typeof cuerpo.detalle === "string") detalle = cuerpo.detalle;
    else if (cuerpo && cuerpo.error === "peticion_no_valida") detalle = "Algún filtro no es válido";
    const rid = cuerpo && cuerpo.request_id ? ` (request_id ${cuerpo.request_id})` : "";
    throw new Error(detalle + rid);
  }
  return cuerpo;
}

// Crea un elemento. Los hijos de texto se añaden como nodos de texto (sin interpretar HTML).
function el(etiqueta, propiedades = {}, ...hijos) {
  const nodo = document.createElement(etiqueta);
  for (const [clave, valor] of Object.entries(propiedades)) {
    if (valor === undefined || valor === null || valor === false) continue;
    if (clave === "class") nodo.className = valor;
    else if (clave === "text") nodo.textContent = valor;
    else if (clave.startsWith("on")) nodo.addEventListener(clave.slice(2), valor);
    else nodo.setAttribute(clave, valor === true ? "" : valor);
  }
  for (const hijo of hijos) if (hijo !== null && hijo !== undefined) nodo.append(hijo);
  return nodo;
}

const SVG = "http://www.w3.org/2000/svg";
function svgEl(etiqueta, atributos = {}, texto = null) {
  const nodo = document.createElementNS(SVG, etiqueta);
  for (const [clave, valor] of Object.entries(atributos)) nodo.setAttribute(clave, valor);
  if (texto !== null) nodo.textContent = texto;
  return nodo;
}

const numero = (v, decimales) =>
  v.toLocaleString("es-ES", { minimumFractionDigits: decimales, maximumFractionDigits: decimales });
const precio = (v) => (v === null || v === undefined ? "—" : numero(v, 3));
const fecha = (iso) => (iso ? iso.split("-").reverse().join("/") : "—");
const fechaCorta = (iso) => iso.split("-").reverse().slice(0, 2).join("/");

// Cambio previsto en céntimos: flecha + número (el color solo acompaña a la flecha)
function cambio(cts) {
  if (cts === null || cts === undefined) return el("span", { text: "—" });
  if (Math.abs(cts) < 0.05) return el("span", { class: "cambio" }, el("span", { "aria-hidden": "true", text: "= " }), "0,0 cts");
  const sube = cts > 0;
  return el("span", { class: "cambio" },
    el("span", { class: sube ? "flecha-sube" : "flecha-baja", "aria-hidden": "true", text: sube ? "▲ " : "▼ " }),
    `${sube ? "+" : ""}${numero(cts, 1)} cts`);
}

function aviso(selector, texto, esError = false) {
  const nodo = $(selector);
  nodo.textContent = texto;
  nodo.classList.toggle("error", esError);
}

function rellenar(select, pares, textoTodos) {
  const opciones = pares.map(([valor, texto]) => el("option", { value: valor, text: texto }));
  if (textoTodos !== undefined) opciones.unshift(el("option", { value: "", text: textoTodos }));
  select.replaceChildren(...opciones);
}

// --------------------------------------------------------------------------------------
// Pestañas y estado del servicio
// --------------------------------------------------------------------------------------

function mostrarVista(nombre) {
  document.querySelectorAll(".pestana").forEach((boton) => {
    const activa = boton.dataset.vista === nombre;
    boton.classList.toggle("activa", activa);
    boton.setAttribute("aria-selected", String(activa));
  });
  document.querySelectorAll(".vista").forEach((vista) => vista.classList.toggle("activa", vista.id === `vista-${nombre}`));
  if (nombre === "estado") cargarEstado();
}

async function comprobarSalud() {
  const boton = $("#salud");
  try {
    const salud = await api("/health");
    boton.className = `salud ${salud.status}`;
    $("#salud-texto").textContent = salud.status === "ok" ? "Servicio OK" : "Servicio degradado";
  } catch {
    boton.className = "salud caido";
    $("#salud-texto").textContent = "Sin conexión con la API";
  }
}

// --------------------------------------------------------------------------------------
// Buscar
// --------------------------------------------------------------------------------------

async function cargarOpciones() {
  const opciones = await api("/api/opciones");
  for (const c of opciones.carburantes) NOMBRES[c.id] = c.nombre;
  const carburantes = opciones.carburantes.map((c) => [c.id, c.nombre]);
  rellenar($("#f-provincia"), opciones.provincias.map((p) => [p, p]), "Toda España");
  rellenar($("#f-carburante"), carburantes);
  rellenar($("#f-carb-est"), carburantes);
  $("#f-carburante").value = "gasolina_95";
  $("#f-carb-est").value = "gasolina_95";
  $("#marcas").replaceChildren(...opciones.marcas.map((m) => el("option", { value: m })));
}

async function cambiarProvincia() {
  const provincia = $("#f-provincia").value;
  const select = $("#f-municipio");
  if (!provincia) {
    rellenar(select, [], "Todos");
    select.disabled = true;
    return;
  }
  try {
    const opciones = await api(`/api/opciones?${new URLSearchParams({ provincia })}`);
    rellenar(select, opciones.municipios.map((m) => [m, m]), "Todos");
    select.disabled = false;
  } catch (error) {
    aviso("#buscar-aviso", error.message, true);
  }
}

function filtrosActuales() {
  const filtros = {
    provincia: $("#f-provincia").value,
    municipio: $("#f-municipio").value,
    rotulo: $("#f-rotulo").value.trim(),
    carburante: $("#f-carburante").value,
  };
  // exacto: la provincia y el municipio de los desplegables deben coincidir enteros
  return { ...Object.fromEntries(Object.entries(filtros).filter(([, valor]) => valor)), exacto: true };
}

async function buscar(evento) {
  if (evento) evento.preventDefault();
  const filtros = filtrosActuales();
  aviso("#buscar-aviso", "Buscando…");
  try {
    const r = await api(`/api/predicciones?${new URLSearchParams({ ...filtros, top: $("#f-top").value })}`);
    filtrosBusqueda = filtros;
    pintarResumen(r.resumen);
    pintarResultados(r.estaciones);
    $("#ia-texto").textContent = "Pulsa el botón para que el modelo de lenguaje explique la previsión de esta búsqueda.";
    $("#ia-proveedor").textContent = "";
    aviso("#buscar-aviso", r.total_estaciones
      ? `Previsión para el ${fecha(r.fecha_prediccion)} · ${r.total_estaciones.toLocaleString("es-ES")} estaciones`
      : "Ninguna estación coincide con esos filtros.");
  } catch (error) {
    pintarResumen([]);
    pintarResultados([]);
    aviso("#buscar-aviso", error.message, true);
  }
}

function pintarResumen(resumen) {
  $("#resumen").replaceChildren(...resumen.map((r) => el("div", { class: "tarjeta" },
    el("p", { class: "tarjeta-tit", text: `${r.nombre} · media de ${r.estaciones.toLocaleString("es-ES")} estaciones` }),
    el("p", { class: "tarjeta-cifra", text: `${precio(r.precio_medio_previsto)} €/l` }),
    el("p", { class: "tarjeta-txt" }, `mañana · hoy ${precio(r.precio_medio_hoy)} · `, cambio(r.variacion_cts)),
  )));
}

function pintarResultados(estaciones) {
  const cuerpo = $("#tabla-resultados tbody");
  if (!estaciones.length) {
    cuerpo.replaceChildren(el("tr", {}, el("td", { colspan: "5", class: "nota", text: "Sin resultados." })));
    return;
  }
  cuerpo.replaceChildren(...estaciones.map((e, i) => {
    const abrir = () => abrirEstacion(e.id, e.carburante);
    return el("tr", {
      class: i === 0 ? "clicable destacada" : "clicable", tabindex: "0",
      onclick: abrir, onkeydown: (ev) => { if (ev.key === "Enter") abrir(); },
    },
    el("td", {}, `${e.rotulo ?? "Sin rótulo"} `, el("span", { class: "id", text: `· ${e.id}` })),
    el("td", { text: e.municipio ?? "—" }),
    el("td", { class: "num", text: precio(e.precio_hoy) }),
    el("td", { class: "num", text: precio(e.precio_previsto) }),
    el("td", { class: "num" }, cambio(e.variacion_cts)));
  }));
}

async function explicar() {
  const boton = $("#boton-explicar");
  boton.disabled = true;
  $("#ia-texto").textContent = "Generando la explicación…";
  $("#ia-proveedor").textContent = "";
  try {
    const r = await api("/api/explicar", { method: "POST", body: JSON.stringify(filtrosBusqueda ?? filtrosActuales()) });
    $("#ia-texto").textContent = r.texto;
    $("#ia-proveedor").textContent = r.proveedor === "hf"
      ? `Redactado por ${r.modelo} (Hugging Face) · ${r.estaciones.toLocaleString("es-ES")} estaciones`
      : `Redactado con el mock (plantilla, sin IA externa) · ${r.estaciones.toLocaleString("es-ES")} estaciones`;
  } catch (error) {
    $("#ia-texto").textContent = error.message;
  } finally {
    boton.disabled = false;
  }
}

// --------------------------------------------------------------------------------------
// Estación
// --------------------------------------------------------------------------------------

async function abrirEstacion(id, carburante) {
  $("#f-estacion").value = id;
  if (carburante) $("#f-carb-est").value = carburante;
  mostrarVista("estacion");
  await verEstacion();
}

async function verEstacion(evento) {
  if (evento) evento.preventDefault();
  const id = $("#f-estacion").value.trim();
  if (!id) {
    aviso("#estacion-aviso", "Escribe el id de una estación.", true);
    return;
  }
  aviso("#estacion-aviso", "Cargando…");
  try {
    estacionActual = await api(`/api/estaciones/${encodeURIComponent(id)}?dias=14`);
    pintarEstacion(estacionActual);
    $("#estacion-detalle").hidden = false;
    aviso("#estacion-aviso", "");
  } catch (error) {
    $("#estacion-detalle").hidden = true;
    aviso("#estacion-aviso", error.message, true);
  }
}

function carburantesDeEstacion(e) {
  const conPrecio = new Set(e.prevision.map((p) => p.carburante));
  for (const dia of e.historial) for (const c of Object.keys(NOMBRES)) if (dia[c] !== null && dia[c] !== undefined) conPrecio.add(c);
  return Object.keys(NOMBRES).filter((c) => conPrecio.has(c));
}

function pintarEstacion(e) {
  $("#est-nombre").textContent = `${e.rotulo ?? "Gasolinera"} · ${e.id}`;
  const lugar = [e.municipio, e.provincia ? `(${e.provincia})` : null].filter(Boolean).join(" ");
  const hijosLugar = [lugar];
  if (typeof e.latitud === "number" && typeof e.longitud === "number") {
    const url = `https://www.openstreetmap.org/?mlat=${e.latitud}&mlon=${e.longitud}#map=17/${e.latitud}/${e.longitud}`;
    hijosLugar.push(" · ", el("a", { href: url, target: "_blank", rel: "noopener", text: "Ver en el mapa" }));
  }
  $("#est-lugar").replaceChildren(...hijosLugar);

  $("#est-prevision").replaceChildren(...e.prevision.map((p) => el("div", { class: "tarjeta" },
    el("p", { class: "tarjeta-tit", text: `${p.nombre} · mañana (${fecha(e.fecha_prediccion)})` }),
    el("p", { class: "tarjeta-cifra", text: `${precio(p.precio_previsto)} €/l` }),
    el("p", { class: "tarjeta-txt" }, `hoy ${precio(p.precio_hoy)} · `, cambio(p.variacion_cts)),
  )));

  // Desplegable del gráfico: solo los carburantes que vende esta estación
  const disponibles = carburantesDeEstacion(e);
  const select = $("#f-carb-est");
  const elegido = disponibles.includes(select.value) ? select.value : disponibles[0];
  rellenar(select, disponibles.map((c) => [c, NOMBRES[c] ?? c]));
  if (elegido) select.value = elegido;

  pintarGrafico(e, elegido);
  pintarHistorial(e, disponibles);
}

function pintarHistorial(e, carburantes) {
  const tabla = $("#tabla-historial");
  tabla.tHead.replaceChildren(el("tr", {}, el("th", { text: "Fecha" }),
    ...carburantes.map((c) => el("th", { class: "num", text: NOMBRES[c] ?? c }))));
  const filas = [];
  if (e.prevision.length) {
    const previsto = Object.fromEntries(e.prevision.map((p) => [p.carburante, p.precio_previsto]));
    filas.push(el("tr", { class: "destacada" }, el("td", { text: `${fecha(e.fecha_prediccion)} (previsto)` }),
      ...carburantes.map((c) => el("td", { class: "num", text: precio(previsto[c]) }))));
  }
  for (const dia of [...e.historial].reverse()) {
    filas.push(el("tr", {}, el("td", { text: fecha(dia.fecha) }),
      ...carburantes.map((c) => el("td", { class: "num", text: precio(dia[c]) }))));
  }
  tabla.tBodies[0].replaceChildren(...filas);
}

// Gráfico de línea: precio de los últimos días (línea continua) y previsión de mañana (tramo discontinuo).
function pintarGrafico(e, carburante) {
  const contenedor = $("#grafico");
  contenedor.replaceChildren();
  $("#grafico-titulo").textContent = carburante
    ? `${NOMBRES[carburante] ?? carburante}: precio de los últimos días y previsión de mañana (€/l)`
    : "Precio de los últimos días";
  const reales = e.historial.filter((d) => d[carburante] !== null && d[carburante] !== undefined)
    .map((d) => ({ fecha: d.fecha, valor: d[carburante], previsto: false }));
  if (!carburante || !reales.length) {
    contenedor.append(el("p", { class: "nota", text: "No hay precios de este carburante en los últimos días." }));
    return;
  }
  const prevision = e.prevision.find((p) => p.carburante === carburante);
  const puntos = prevision && e.fecha_prediccion
    ? [...reales, { fecha: e.fecha_prediccion, valor: prevision.precio_previsto, previsto: true }]
    : reales;

  const W = 760, H = 280, m = { arriba: 20, derecha: 140, abajo: 36, izquierda: 64 };
  const dia = (iso) => new Date(`${iso}T00:00:00`).getTime();
  const x0 = dia(puntos[0].fecha), x1 = dia(puntos[puntos.length - 1].fecha);
  const x = (iso) => m.izquierda + (x1 === x0 ? 0.5 : (dia(iso) - x0) / (x1 - x0)) * (W - m.izquierda - m.derecha);

  const valores = puntos.map((p) => p.valor);
  const minimo = Math.min(...valores), maximo = Math.max(...valores);
  const margen = Math.max((maximo - minimo) * 0.2, 0.004);
  const paso = [0.001, 0.002, 0.005, 0.01, 0.02, 0.05, 0.1].find((p) => (maximo - minimo + 2 * margen) / p <= 5) ?? 0.1;
  const yMin = Math.floor((minimo - margen) / paso) * paso;
  const yMax = Math.ceil((maximo + margen) / paso) * paso;
  const y = (v) => m.arriba + (1 - (v - yMin) / (yMax - yMin)) * (H - m.arriba - m.abajo);

  const svg = svgEl("svg", { viewBox: `0 0 ${W} ${H}`, role: "img",
    "aria-label": `Precio de ${NOMBRES[carburante] ?? carburante} en los últimos días y previsión de mañana` });

  // Rejilla y eje Y (líneas finas y discretas)
  for (let v = yMin; v <= yMax + paso / 2; v += paso) {
    svg.append(svgEl("line", { x1: m.izquierda, x2: W - m.derecha, y1: y(v), y2: y(v), stroke: "#EFE6DF", "stroke-width": 1 }));
    svg.append(svgEl("text", { x: m.izquierda - 10, y: y(v) + 4, "text-anchor": "end", "font-size": 12, fill: "#5E6478" }, numero(v, 3)));
  }
  // Eje X: de derecha a izquierda ("mañana" siempre), saltando las fechas que se pisarían
  let ultimaX = Infinity;
  for (const p of [...puntos].reverse()) {
    if (ultimaX - x(p.fecha) < 56) continue;
    ultimaX = x(p.fecha);
    svg.append(svgEl("text", { x: x(p.fecha), y: H - 12, "text-anchor": "middle", "font-size": 12, fill: "#5E6478" },
      p.previsto ? "mañana" : fechaCorta(p.fecha)));
  }

  // Línea de los precios reales y tramo previsto
  const ruta = reales.map((p, i) => `${i ? "L" : "M"}${x(p.fecha).toFixed(1)},${y(p.valor).toFixed(1)}`).join(" ");
  svg.append(svgEl("path", { d: ruta, fill: "none", stroke: "#F26A1B", "stroke-width": 2, "stroke-linejoin": "round", "stroke-linecap": "round" }));
  const ultimo = reales[reales.length - 1];
  const manana = puntos[puntos.length - 1];
  if (manana.previsto) {
    svg.append(svgEl("line", { x1: x(ultimo.fecha), y1: y(ultimo.valor), x2: x(manana.fecha), y2: y(manana.valor),
      stroke: "#14284B", "stroke-width": 2, "stroke-dasharray": "5 4", "stroke-linecap": "round" }));
  }
  for (const p of reales) {
    svg.append(svgEl("circle", { cx: x(p.fecha), cy: y(p.valor), r: 4, fill: "#F26A1B", stroke: "#FFFFFF", "stroke-width": 2 }));
  }
  if (manana.previsto) {
    svg.append(svgEl("circle", { cx: x(manana.fecha), cy: y(manana.valor), r: 5, fill: "#FFFFFF", stroke: "#14284B", "stroke-width": 2.5 }));
  }
  // Etiqueta directa al final de la línea
  const final = manana;
  svg.append(svgEl("text", { x: x(final.fecha) + 12, y: y(final.valor) - 2, "font-size": 14, "font-weight": 700, fill: "#1F2D47" },
    `${numero(final.valor, 3)} €/l`));
  svg.append(svgEl("text", { x: x(final.fecha) + 12, y: y(final.valor) + 15, "font-size": 12, fill: "#5E6478" },
    final.previsto ? "mañana (previsto)" : fecha(final.fecha)));

  // Interacción: línea vertical que se engancha a la fecha más cercana + tooltip
  const cruz = svgEl("line", { y1: m.arriba, y2: H - m.abajo, stroke: "#A7B1C4", "stroke-width": 1, visibility: "hidden" });
  const zona = svgEl("rect", { x: m.izquierda - 20, y: 0, width: W - m.izquierda - m.derecha + 40, height: H, fill: "transparent" });
  svg.append(cruz, zona);
  const tooltip = el("div", { class: "tooltip", hidden: true });
  contenedor.append(svg, tooltip);

  zona.addEventListener("pointermove", (ev) => {
    const caja = svg.getBoundingClientRect();
    const escala = caja.width / W;
    const xRaton = (ev.clientX - caja.left) / escala;
    const cercano = puntos.reduce((a, b) => (Math.abs(x(b.fecha) - xRaton) < Math.abs(x(a.fecha) - xRaton) ? b : a));
    cruz.setAttribute("x1", x(cercano.fecha));
    cruz.setAttribute("x2", x(cercano.fecha));
    cruz.setAttribute("visibility", "visible");
    tooltip.replaceChildren(el("strong", { text: `${numero(cercano.valor, 3)} €/l` }),
      ` · ${fecha(cercano.fecha)}${cercano.previsto ? " (previsto)" : ""}`);
    tooltip.style.left = `${x(cercano.fecha) * escala}px`;
    tooltip.style.top = `${y(cercano.valor) * escala}px`;
    tooltip.hidden = false;
  });
  zona.addEventListener("pointerleave", () => {
    cruz.setAttribute("visibility", "hidden");
    tooltip.hidden = true;
  });
}

// --------------------------------------------------------------------------------------
// Modelo y estado
// --------------------------------------------------------------------------------------

const CHECKS = {
  predicciones: "Hay predicciones para mañana (data/predicciones.csv)",
  modelo: "Modelo entrenado (models/modelo.joblib)",
  historico: "Histórico de precios disponible",
  datos_recientes: "Datos recientes (último día con datos hace 3 días o menos)",
};

const NOMBRES_MODELOS = {
  persistencia: "Persistencia (el precio no cambia)",
  ridge: "Ridge",
  gradient_boosting: "Gradient boosting (elegido)",
};

function datos(selector, pares) {
  $(selector).replaceChildren(...pares.flatMap(([clave, valor]) => [el("dt", { text: clave }), el("dd", { text: valor })]));
}

async function cargarEstado() {
  try {
    const s = await api("/health");
    $("#checks").replaceChildren(...Object.entries(s.checks).map(([clave, ok]) => el("li", {},
      el("span", { class: ok ? "marca-ok" : "marca-ko", text: ok ? "✓" : "✗" }),
      el("span", { text: `${CHECKS[clave] ?? clave}${ok ? "" : " · revisar"}` }))));
    datos("#estado-datos", [
      ["Estado", s.status === "ok" ? "ok" : "degraded (el servicio funciona con los últimos datos)"],
      ["Previsión para", fecha(s.fecha_prediccion)],
      ["Último día con datos", fecha(s.ultimo_dia_historico)],
      ["Predicciones", s.predicciones.toLocaleString("es-ES")],
      ["Proveedor de IA", s.proveedor_ia],
      ["Versión", s.version],
      ["Comprobado", new Date(s.hora).toLocaleString("es-ES")],
    ]);
  } catch (error) {
    $("#checks").replaceChildren(el("li", {}, el("span", { class: "marca-ko", text: "✗" }), el("span", { text: error.message })));
  }

  try {
    const m = await api("/api/modelo");
    const cuerpo = $("#tabla-modelo tbody");
    cuerpo.replaceChildren(...Object.entries(m.metricas_test ?? {}).map(([nombre, v]) => el("tr",
      { class: nombre === "gradient_boosting" ? "destacada" : null },
      el("td", { text: NOMBRES_MODELOS[nombre] ?? nombre }),
      el("td", { class: "num", text: numero(v.mae_cts, 2) }),
      el("td", { class: "num", text: numero(v.rmse_cts, 2) }),
      el("td", { class: "num", text: nombre === "persistencia" ? "—" : `${numero(v.acierto_direccion, 1)} %` }))));
    const hiper = Object.entries(m.hiperparametros ?? {})
      .map(([k, v]) => `${k} = ${typeof v === "number" ? v.toLocaleString("es-ES") : v}`).join(" · ");
    datos("#modelo-datos", [
      ["Entrenado", m.fecha_entrenamiento ? new Date(m.fecha_entrenamiento).toLocaleString("es-ES") : "—"],
      ["Entrenamiento", `${fecha(m.train_desde)} – ${fecha(m.train_hasta)} · ${(m.filas_train ?? 0).toLocaleString("es-ES")} filas`],
      ["Test", `${fecha(m.test_desde)} – ${fecha(m.test_hasta)} · ${(m.filas_test ?? 0).toLocaleString("es-ES")} filas`],
      ["Hiperparámetros", hiper || "—"],
      ["Objetivo", m.objetivo ?? "—"],
      ["Variables", `${(m.features ?? []).length}: ${(m.features ?? []).join(", ")}`],
    ]);
  } catch (error) {
    $("#tabla-modelo tbody").replaceChildren();
    datos("#modelo-datos", [["Modelo", error.message]]);
  }
}

// --------------------------------------------------------------------------------------
// Arranque
// --------------------------------------------------------------------------------------

document.querySelectorAll(".pestana").forEach((boton) => boton.addEventListener("click", () => mostrarVista(boton.dataset.vista)));
$("#salud").addEventListener("click", () => mostrarVista("estado"));
$("#form-buscar").addEventListener("submit", buscar);
$("#f-provincia").addEventListener("change", cambiarProvincia);
$("#boton-explicar").addEventListener("click", explicar);
$("#form-estacion").addEventListener("submit", verEstacion);
$("#f-carb-est").addEventListener("change", () => {
  if (estacionActual) pintarGrafico(estacionActual, $("#f-carb-est").value);
});

comprobarSalud();
setInterval(comprobarSalud, 60000);
cargarOpciones()
  .then(() => buscar())
  .catch((error) => aviso("#buscar-aviso", error.message, true));
