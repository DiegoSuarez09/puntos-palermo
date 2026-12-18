// Caja: ve quién escaneó, carga el importe cobrado y entrega canjes.
{
let E = null, sel = null, ppp = 1000, qTimer = 0, cargando = false;
const conocidos = new Map();

function boton(c) {
  conocidos.set(c.id, c);
  return `<button class="who" data-a="sel" data-id="${c.id}" aria-pressed="${!!sel && sel.id === c.id}"><span>${esc(c.nombre)}</span><span>${c.saldo} pts</span></button>`;
}

function marcarSel() {
  document.querySelectorAll('.who').forEach(b => b.setAttribute('aria-pressed', String(!!sel && +b.dataset.id === sel.id)));
}

function drawVenta() {
  const v = $('#venta');
  if (!sel) {
    v.innerHTML = '<div class="sel"><p style="margin:0">Elegí un cliente del mostrador para cargar su compra.</p><p class="sm mute">La caja no cobra: se tipea lo que ya se cobró y el sistema calcula los puntos.</p></div>';
    return;
  }
  v.innerHTML = `<div class="sel"><div class="sm mute">Cargando compra de</div><h3>${esc(sel.nombre)}</h3>
    <p class="mute sm" style="margin:2px 0 0"><span id="sel-saldo">${sel.saldo}</span> puntos · ${tel(sel.telefono)}</p>
    <form id="f-buy" novalidate>
      <label for="amt">Importe que ya cobraste</label>
      <div class="amtw"><span>$</span><input id="amt" inputmode="numeric" autocomplete="off" placeholder="0"></div>
      <div class="row" style="margin-top:8px">${[18500, 46000, 132000].map(x => `<button type="button" class="ghost" data-a="rapido" data-v="${x}">${money(x)}</button>`).join('')}</div>
      <p class="gain" id="gain"></p>
      <div class="row"><button id="buy" style="flex:1">Sumar puntos</button><button type="button" class="ghost" data-a="sin-sel">Cancelar</button></div>
    </form></div>`;
  gain();
  $('#amt').focus();
}

const amtVal = () => { const el = $('#amt'); return el ? parseInt(el.value.replace(/\D/g, ''), 10) || 0 : 0; };

function gain() {
  const g = $('#gain'), b = $('#buy'); if (!g) return;
  const v = amtVal(), p = Math.floor(v / ppp);
  g.innerHTML = !v ? 'Escribí el importe y te digo cuántos puntos suma.' : p < 1 ? `No llega a un punto (mínimo ${money(ppp)}).` : `Suma <b>${p} puntos</b>`;
  b.disabled = p < 1 || cargando;
}

async function refresh() {
  try { E = await api('/api/caja/estado'); }
  catch (e) { if (!irALogin(e)) toast(e.message); return; }
  ppp = E.pesos_por_punto;
  $('#cnt').textContent = E.mostrador.length;
  $('#most').innerHTML = E.mostrador.length ? E.mostrador.map(boton).join('') : '<p class="mute">Nadie escaneó todavía.</p>';
  if (sel) {
    const u = E.mostrador.find(c => c.id === sel.id);
    if (u) { sel.saldo = u.saldo; const s = $('#sel-saldo'); if (s) s.textContent = u.saldo; }
  }
  $('#pend').innerHTML = E.pendientes.length ? `<h2 class="mt">Canjes para entregar</h2>` + E.pendientes.map(k =>
    `<div class="pend"><div><b>${esc(k.nombre)}</b> quiere canjear <b>${esc(k.premio)}</b>
      <div class="mute sm">Código ${esc(k.codigo)} · ${k.puntos} puntos · tiene ${k.saldo}</div></div>
      <div class="row"><button data-a="dar" data-id="${k.id}">Entregar</button><button class="ghost" data-a="rechazar" data-id="${k.id}">Rechazar</button></div></div>`).join('') : '';
  $('#hoy').innerHTML = `<div><b>${E.hoy.compras}</b><span>Compras cargadas hoy</span></div><div><b>${E.hoy.puntos}</b><span>Puntos dados hoy</span></div><div><b>${E.hoy.canjes}</b><span>Premios entregados hoy</span></div>`;
  gain();
}

document.addEventListener('click', async e => {
  const b = e.target.closest('[data-a]'); if (!b) return;
  const a = b.dataset.a;
  if (a === 'sel') { sel = {...conocidos.get(+b.dataset.id)}; marcarSel(); drawVenta(); return; }
  if (a === 'sin-sel') { sel = null; marcarSel(); drawVenta(); return; }
  if (a === 'rapido') { const el = $('#amt'); el.value = Number(b.dataset.v).toLocaleString('es-AR'); gain(); el.focus(); return; }
  if (a === 'dar' || a === 'rechazar') {
    b.disabled = true;
    try {
      const r = await api(`/api/caja/canjes/${b.dataset.id}/${a === 'dar' ? 'entregar' : 'rechazar'}`, {method: 'POST'});
      toast(a === 'dar' ? `Entregado: ${r.premio}` : 'Canje rechazado');
    } catch (err) { if (!irALogin(err)) toast(err.message); }
    refresh();
  }
});

document.addEventListener('submit', async e => {
  e.preventDefault();
  if (e.target.id !== 'f-buy' || !sel) return;
  const v = amtVal(); if (Math.floor(v / ppp) < 1) return;
  cargando = true; gain();
  try {
    const r = await api('/api/caja/compras', {body: {cliente_id: sel.id, importe: v}});
    toast(`${first(r.nombre)} sumó ${r.puntos} puntos (ahora tiene ${r.saldo})`);
    sel = null; drawVenta();
    $('#q').value = ''; $('#res').innerHTML = '';
  } catch (err) { if (!irALogin(err)) toast(err.message); }
  cargando = false;
  refresh();
});

document.addEventListener('input', e => {
  if (e.target.id === 'amt') {
    const d = e.target.value.replace(/\D/g, '');
    e.target.value = d ? Number(d).toLocaleString('es-AR') : '';
    gain();
  } else if (e.target.id === 'q') {
    clearTimeout(qTimer);
    const q = e.target.value.trim();
    if (q.length < 2) { $('#res').innerHTML = ''; return; }
    qTimer = setTimeout(async () => {
      try {
        const r = await api('/api/caja/buscar?q=' + encodeURIComponent(q));
        $('#res').innerHTML = r.length ? r.map(boton).join('') : '<p class="mute sm">No hay clientes con ese nombre o número.</p>';
      } catch (err) { irALogin(err); }
    }, 250);
  }
});

$('#logout').addEventListener('click', async () => { try { await api('/api/logout', {method: 'POST'}); } catch (e) {} location.href = '/login?next=/caja'; });

(async () => {
  try {
    const u = await api('/api/yo');
    $('#who').textContent = u.nombre;
    if (u.rol === 'admin') $('#ir-panel').hidden = false;
  } catch (e) { if (irALogin(e)) return; }
  drawVenta();
  refresh();
  setInterval(() => { if (!document.hidden) refresh(); }, 2500);
})();
}
