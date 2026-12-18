// Panel del administrador: clientes por estado, mensajes de WhatsApp, reglas y premios.
{
let C = [], P = [], cfg = null, filtro = 'Todos', abierto = null, borrar = null;
const SEGS = [['Recurrente', 'Recurrentes', 's-rec'], ['Nuevo', 'Nuevos', 's-new'], ['En riesgo', 'En riesgo', 's-risk'], ['No volvió', 'No volvieron', 's-gone']];
const cls = s => (SEGS.find(x => x[0] === s) || [])[2] || '';
const pronto = c => c.cumple_en !== null && c.cumple_en <= 7;
const ultima = d => d === 0 ? 'Hoy' : d === 1 ? 'Ayer' : `Hace ${d} días`;
const opciones = sel => Object.entries(ICON_NOMBRES).map(([k, v]) => `<option value="${k}"${k === sel ? ' selected' : ''}>${v}</option>`).join('');

async function load() {
  try {
    [C, cfg, P] = await Promise.all([api('/api/panel/clientes'), api('/api/panel/config'), api('/api/panel/premios')]);
  } catch (e) {
    if (e.status === 403) { $('main').innerHTML = '<div class="card mt"><p>Solo el administrador puede ver el panel.</p><a class="btn" href="/caja">Ir a la caja</a></div>'; return; }
    if (!irALogin(e)) toast(e.message);
    return;
  }
  drawClientes(); drawCfg(); drawPremios();
}

function drawClientes() {
  const k = [['Todos', C.length, 'Clientes', ''], ...SEGS.map(([s, pl]) => [s, C.filter(c => c.segmento === s).length, pl, s === 'En riesgo' || s === 'No volvió' ? 'hot' : '']), ['Cumple', C.filter(pronto).length, 'Cumplen esta semana', '']];
  $('#kpi').innerHTML = k.map(([f, n, l, c]) => `<button class="${c}" data-a="f" data-f="${f}" aria-pressed="${filtro === f}"><b>${n}</b><span>${l}</span></button>`).join('');
  const lista = C.filter(c => filtro === 'Todos' || (filtro === 'Cumple' ? pronto(c) : c.segmento === filtro));
  $('#filas').innerHTML = lista.map(c => `<tr>
    <td><b>${esc(c.nombre)}</b><div class="mute sm">${tel(c.telefono)}</div></td>
    <td>${ultima(c.dias)}</td><td>${c.visitas}</td><td><b>${c.saldo}</b></td>
    <td><span class="seg ${cls(c.segmento)}">${esc(c.segmento)}</span>${pronto(c) ? `<span class="seg s-bd">Cumple ${c.cumple_en === 0 ? 'hoy' : c.cumple_en === 1 ? 'mañana' : 'en ' + c.cumple_en + ' días'}</span>` : ''}</td>
    <td><button class="ghost" data-a="msg" data-id="${c.id}">Mensaje</button></td></tr>`).join('') || '<tr><td colspan="6" class="mute">No hay clientes en este grupo.</td></tr>';
  drawDrawer();
}

function drawDrawer() {
  const c = C.find(x => x.id === abierto);
  if (!c) { $('#drawer').innerHTML = ''; return; }
  const m = c.mensaje;
  $('#drawer').innerHTML = `<div class="drawer"><div class="row sb"><b>Mensaje para ${esc(c.nombre)}</b><button class="ghost mini" data-a="cerrar">Cerrar</button></div>
    <p class="bubble">${esc(m.texto)}</p>
    ${c.regalo_hoy ? '<p class="sm mute">Ya le regalaste puntos hoy.</p>' : ''}
    <div class="row">
      <a class="btn" href="${esc(m.wa)}" target="_blank" rel="noopener" data-a="enviar" data-id="${c.id}">${m.regalo ? `Regalar ${m.regalo} puntos y abrir WhatsApp` : 'Abrir WhatsApp'}</a>
      <button class="ghost" data-a="copiar">Copiar mensaje</button>
    </div>
    <p class="sm mute">Sale desde el WhatsApp de este dispositivo, con el mensaje ya escrito.</p>
    ${borrar === c.id
      ? `<div class="row mt"><span class="b">¿Borrar a ${esc(c.nombre)}? Se borran sus datos y sus puntos, y no se puede deshacer.</span><button class="danger" data-a="borrar-si" data-id="${c.id}">Sí, borrar</button><button class="ghost" data-a="borrar-no">No</button></div>`
      : `<p style="margin-bottom:0"><button class="link sm mute" data-a="borrar" data-id="${c.id}">Borrar los datos de este cliente</button></p>`}
  </div>`;
}

function drawCfg() {
  $('#ppp').value = cfg.pesos_por_punto; $('#bien').value = cfg.bienvenida; $('#reg').value = cfg.regalo;
  ejemplo();
}
function ejemplo() { const v = parseInt($('#ppp').value, 10) || 1; $('#ej').textContent = `Una compra de $46.000 suma ${Math.floor(46000 / v)} puntos.`; }

function drawPremios() {
  $('#premios').innerHTML = P.map(p => `<div class="prz" data-id="${p.id}"><span class="ico">${icon(p.icono)}</span><div>
    <div class="f"><input aria-label="Nombre del premio" data-k="nombre" value="${esc(p.nombre)}" maxlength="60"><input aria-label="Puntos" data-k="puntos" type="number" min="1" value="${p.puntos}"></div>
    <div class="f2"><select aria-label="Dibujo" data-k="icono">${opciones(p.icono)}</select><label class="on"><input type="checkbox" data-k="activo"${p.activo ? ' checked' : ''}>Visible para clientes</label></div>
  </div></div>`).join('');
  $('#np-i').innerHTML = opciones('caja');
}

document.addEventListener('click', async e => {
  const b = e.target.closest('[data-a]'); if (!b) return;
  const a = b.dataset.a, id = +b.dataset.id;
  if (a === 'f') { filtro = b.dataset.f; abierto = null; drawClientes(); }
  else if (a === 'msg') { abierto = id; borrar = null; drawDrawer(); $('#drawer').scrollIntoView({block: 'nearest'}); }
  else if (a === 'cerrar') { abierto = null; drawDrawer(); }
  else if (a === 'copiar') {
    const c = C.find(x => x.id === abierto);
    try { await navigator.clipboard.writeText(c.mensaje.texto); toast('Mensaje copiado'); } catch (err) { toast('No se pudo copiar: seleccionalo a mano'); }
  }
  else if (a === 'enviar') {
    // El link abre WhatsApp; en paralelo se carga el regalo.
    const c = C.find(x => x.id === id);
    if (c && c.mensaje.regalo) {
      try { const r = await api('/api/panel/regalos', {body: {cliente_id: id}}); toast(`${first(c.nombre)} recibió ${r.regalo} puntos de regalo`); }
      catch (err) { if (!irALogin(err)) toast(err.message); }
      load();
    }
  }
  else if (a === 'borrar') { borrar = id; drawDrawer(); }
  else if (a === 'borrar-no') { borrar = null; drawDrawer(); }
  else if (a === 'borrar-si') {
    try { await api(`/api/panel/clientes/${id}`, {method: 'DELETE'}); toast('Datos del cliente borrados'); abierto = null; borrar = null; load(); }
    catch (err) { if (!irALogin(err)) toast(err.message); }
  }
});

// Cada cambio en un premio se guarda solo.
document.addEventListener('change', async e => {
  const fila = e.target.closest('.prz'); if (!fila) return;
  const get = k => fila.querySelector(`[data-k="${k}"]`);
  const body = {nombre: get('nombre').value, puntos: parseInt(get('puntos').value, 10) || 0, icono: get('icono').value, activo: get('activo').checked};
  try { await api(`/api/panel/premios/${fila.dataset.id}`, {method: 'PUT', body}); toast('Premio guardado'); P = await api('/api/panel/premios'); drawPremios(); }
  catch (err) { if (!irALogin(err)) toast(err.message); }
});

$('#ppp').addEventListener('input', ejemplo);
$('#f-cfg').addEventListener('submit', async e => {
  e.preventDefault();
  try {
    cfg = await api('/api/panel/config', {method: 'PUT', body: {pesos_por_punto: +$('#ppp').value, bienvenida: +$('#bien').value, regalo: +$('#reg').value}});
    toast('Reglas guardadas'); drawCfg(); load();
  } catch (err) { if (!irALogin(err)) toast(err.message); }
});
$('#f-prem').addEventListener('submit', async e => {
  e.preventDefault();
  try {
    await api('/api/panel/premios', {body: {nombre: $('#np-n').value, puntos: parseInt($('#np-p').value, 10) || 0, icono: $('#np-i').value, activo: true}});
    $('#np-n').value = ''; $('#np-p').value = ''; toast('Premio agregado');
    P = await api('/api/panel/premios'); drawPremios();
  } catch (err) { if (!irALogin(err)) toast(err.message); }
});
$('#reload').addEventListener('click', load);
$('#logout').addEventListener('click', async () => { try { await api('/api/logout', {method: 'POST'}); } catch (e) {} location.href = '/login?next=/panel'; });

load();
}
