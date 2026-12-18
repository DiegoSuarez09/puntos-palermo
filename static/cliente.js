// Pantalla del cliente: se abre al escanear el QR del mostrador (/c?qr=1).
{
const vista = $('#app');
const st = {s: 'cargando', d: null, tel: '', telN: '', nom: '', cum: '', ok: false, err: '', flash: '', pid: null, wait: null, busy: false};

const movTxt = m => ({compra: 'Compra en el local', canje: m.premio || 'Canje', regalo: 'Regalo del local', alta: 'Bienvenida', ajuste: 'Ajuste'}[m.tipo] || m.tipo);

// Ajusta la pantalla según el estado del último canje.
function sync() {
  const k = st.d && st.d.canje;
  if (!k) { if (st.s === 'espera') st.s = 'home'; return; }
  if (k.estado === 'pendiente') { if (st.s !== 'conf') { st.s = 'espera'; st.wait = k.id; } return; }
  if (st.s === 'espera' && st.wait === k.id) {
    if (k.estado === 'entregado') st.s = 'ok';
    else { st.s = 'home'; if (k.estado === 'rechazado') st.flash = 'La caja no confirmó el canje. Consultá en el mostrador.'; }
    st.wait = null;
  }
}

function draw() {
  const d = st.d;
  const flash = st.flash ? `<div class="flash">${esc(st.flash)}</div>` : '';
  st.flash = '';
  let h = '';
  if (st.s === 'cargando') {
    h = '<p class="ph mute">Cargando…</p>';
  } else if (st.s === 'id') {
    h = `<div class="hero-c"><h1 class="out">Sumá puntos</h1><p>Sumás puntos con cada compra en el local y los cambiás por premios.</p></div>
    <div class="ph"><form id="f-id" novalidate>
      <label for="tel">Tu número de WhatsApp, con característica</label>
      <input id="tel" inputmode="tel" autocomplete="tel" placeholder="3794 555011" value="${esc(st.tel)}">
      <p class="err">${esc(st.err)}</p>
      <button class="full"${st.busy ? ' disabled' : ''}>Continuar</button>
    </form><p class="sm mute">No hace falta bajar ninguna app.</p></div>`;
  } else if (st.s === 'alta') {
    h = `<div class="ph"><h2>Creá tu cuenta</h2>
    <p style="margin-top:0">Número ${esc(tel(st.telN))}. <button class="link" data-a="volver-id">Cambiar</button></p>
    <form id="f-alta" novalidate>
      <label for="nom">Nombre y apellido</label><input id="nom" autocomplete="name" value="${esc(st.nom)}">
      <label for="cum">Cumpleaños (opcional)</label><input id="cum" inputmode="numeric" placeholder="dd/mm" value="${esc(st.cum)}">
      <label class="check"><input type="checkbox" id="ok"${st.ok ? ' checked' : ''}><span>Acepto que Nuevo Palermo Repuestos guarde mi nombre y teléfono para el programa de puntos y me escriba por WhatsApp. Puedo pedir que los borren cuando quiera.</span></label>
      <p class="err">${esc(st.err)}</p>
      <button class="full"${st.busy ? ' disabled' : ''}>Crear mi cuenta</button>
    </form></div>`;
  } else if (st.s === 'home' && d) {
    const nx = d.premios.find(p => p.puntos > d.saldo);
    h = `<div class="ptop"><div class="row sb"><span class="b">Hola, ${esc(first(d.nombre))}</span><button class="link" data-a="salir">Salir</button></div>
      <div class="pts">${d.saldo}</div><div class="b">puntos</div>
      ${nx ? `<div class="prog"><i style="width:${Math.min(100, Math.round(d.saldo / nx.puntos * 100))}%"></i></div><div class="sm">Te faltan <b>${nx.puntos - d.saldo}</b> para ${esc(nx.nombre)}</div>` : '<p class="sm">Te alcanza para cualquier premio.</p>'}
    </div>
    ${d.en_mostrador ? '<div class="chip">Estás en el mostrador: el vendedor ya te ve.</div>' : '<div class="chip row sb"><span>¿Estás en el local?</span><button class="mini" data-a="estoy">Avisar en caja</button></div>'}
    ${flash}
    <div class="ph"><h2>Premios</h2>
      ${d.premios.map(p => `<div class="prize"><span class="ico">${icon(p.icono)}</span><div><b>${esc(p.nombre)}</b><div class="mute sm">${p.puntos} puntos</div></div>${d.saldo >= p.puntos ? `<button class="mini" data-a="ask" data-p="${p.id}">Canjear</button>` : `<span class="mute sm">Faltan ${p.puntos - d.saldo}</span>`}</div>`).join('') || '<p class="mute">Todavía no hay premios cargados.</p>'}
      <h2 class="mt">Tus movimientos</h2>
      ${d.movimientos.length ? d.movimientos.map(m => `<div class="mov"><span>${esc(movTxt(m))}</span><b class="${m.puntos < 0 ? 'neg' : ''}">${m.puntos > 0 ? '+' : ''}${m.puntos}</b></div>`).join('') : '<p class="mute sm">Todavía no hay movimientos.</p>'}
      <p class="sm mute">Sumás puntos con cada compra en el local.</p>
    </div>`;
  } else if (st.s === 'conf' && d) {
    const p = d.premios.find(x => x.id === st.pid);
    if (!p) { st.s = 'home'; return draw(); }
    h = `<div class="mid center"><span class="ico" style="display:inline-block">${icon(p.icono)}</span>
      <h2 class="mt">¿Canjear ${esc(p.nombre)}?</h2>
      <p>Se descuentan ${p.puntos} puntos. Te quedan ${d.saldo - p.puntos}.</p>${flash}
      <div class="row" style="justify-content:center"><button data-a="req"${st.busy ? ' disabled' : ''}>Pedirlo en caja</button><button class="ghost" data-a="back">Volver</button></div></div>`;
  } else if (st.s === 'espera' && d && d.canje) {
    const k = d.canje;
    h = `<div class="mid center"><p class="b" style="margin:0">Mostrale esto al vendedor</p>
      <div class="ticket"><b style="font-size:20px">${esc(d.nombre)}</b><span>${esc(k.premio)}</span><div class="code">${esc(k.codigo)}</div></div>
      <p class="mute sm">Esperando que la caja lo confirme…</p>
      <button class="ghost" data-a="cancel">Cancelar canje</button></div>`;
  } else if (st.s === 'ok' && d && d.canje) {
    h = `<div class="ptop center" style="padding:28px 20px"><span class="ico" style="display:inline-block">${icon(d.canje.icono)}</span>
      <div class="pts" style="font-size:60px">¡Listo!</div><p>Retirá tu ${esc(d.canje.premio)} en el mostrador.</p></div>
      <div class="ph center"><p>Te quedan <b>${d.saldo}</b> puntos.</p><button data-a="ok">Volver a mis puntos</button></div>`;
  } else {
    st.s = d ? 'home' : 'id';
    return draw();
  }
  vista.innerHTML = h;
}

function fallo(err) {
  if (err.status === 401) { st.s = 'id'; st.d = null; }
  else { st.flash = err.message; if (st.s === 'conf' && err.status === 409) st.s = 'home'; }
}

document.addEventListener('click', async e => {
  const b = e.target.closest('[data-a]'); if (!b) return;
  const a = b.dataset.a;
  try {
    if (a === 'ask') { st.pid = +b.dataset.p; st.s = 'conf'; }
    else if (a === 'back' || a === 'ok') { st.s = 'home'; }
    else if (a === 'req') {
      st.busy = true; draw();
      st.d = await api('/api/c/canjes', {body: {premio_id: st.pid}});
      st.s = 'espera'; st.wait = st.d.canje && st.d.canje.id;
    }
    else if (a === 'cancel') { if (st.wait) st.d = await api(`/api/c/canjes/${st.wait}/cancelar`, {method: 'POST'}); st.wait = null; st.s = 'home'; }
    else if (a === 'estoy') { st.d = await api('/api/c/estoy', {method: 'POST'}); toast('Listo: el vendedor ya te ve en la caja'); }
    else if (a === 'salir') { await api('/api/c/salir', {method: 'POST'}); st.d = null; st.s = 'id'; st.tel = ''; }
    else if (a === 'volver-id') { st.s = 'id'; st.err = ''; }
    else return;
  } catch (err) { fallo(err); }
  st.busy = false;
  draw();
});

document.addEventListener('submit', async e => {
  e.preventDefault();
  st.err = '';
  if (e.target.id === 'f-id') {
    st.tel = $('#tel').value;
    st.busy = true; draw();
    try {
      const r = await api('/api/c/identificar', {body: {telefono: st.tel}});
      if (r.nuevo) { st.s = 'alta'; st.telN = r.telefono; }
      else { st.d = r; st.s = 'home'; st.flash = 'Ya estás en el mostrador: el vendedor te ve en la caja.'; sync(); }
    } catch (err) { st.err = err.message; }
  } else if (e.target.id === 'f-alta') {
    st.nom = $('#nom').value; st.cum = $('#cum').value; st.ok = $('#ok').checked;
    if (st.nom.trim().length < 2) st.err = 'Escribí tu nombre.';
    else if (!st.ok) st.err = 'Para sumar puntos tenés que aceptar el uso de tus datos.';
    else {
      st.busy = true; draw();
      try {
        const r = await api('/api/c/alta', {body: {telefono: st.telN, nombre: st.nom, cumple: st.cum, acepto: st.ok}});
        st.d = r; st.s = 'home';
        st.flash = r.bienvenida ? `Te regalamos ${r.bienvenida} puntos de bienvenida` : '¡Listo! Ya sumás puntos.';
      } catch (err) { st.err = err.message; }
    }
  }
  st.busy = false;
  draw();
});

// Cada 3 segundos se fija si la caja le sumó puntos o le entregó el canje.
async function tick() {
  if (document.hidden || !['home', 'espera', 'ok'].includes(st.s)) return;
  try {
    const prev = st.d, d = await api('/api/c/yo');
    if (prev && st.s === 'home' && d.saldo > prev.saldo) st.flash = `+${d.saldo - prev.saldo} puntos`;
    const cambio = JSON.stringify(d) !== JSON.stringify(prev), s0 = st.s;
    st.d = d; sync();
    if (cambio || st.s !== s0 || st.flash) draw();
  } catch (err) { if (err.status === 401) { st.s = 'id'; st.d = null; draw(); } }
}
setInterval(tick, 3000);

(async () => {
  const params = new URLSearchParams(location.search);
  const desdeQr = params.has('qr');
  if (desdeQr) history.replaceState(null, '', location.pathname);
  try {
    st.d = desdeQr ? await api('/api/c/estoy', {method: 'POST'}) : await api('/api/c/yo');
    st.s = 'home'; sync();
  } catch (e) { st.s = 'id'; }
  draw();
})();
}
