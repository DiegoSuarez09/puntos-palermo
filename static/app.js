// Utilidades compartidas por las páginas.
const $ = s => document.querySelector(s);
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const money = n => '$' + Math.round(n).toLocaleString('es-AR');
const tel = p => p ? p.slice(0, 4) + ' ' + p.slice(4) : '';
const first = n => String(n || '').split(' ')[0];

async function api(path, opt = {}) {
  const o = {method: opt.method || (opt.body !== undefined ? 'POST' : 'GET'), headers: {}, credentials: 'same-origin'};
  if (opt.body !== undefined) { o.headers['Content-Type'] = 'application/json'; o.body = JSON.stringify(opt.body); }
  let r;
  try { r = await fetch(path, o); }
  catch (e) { const err = new Error('Sin conexión. Probá de nuevo.'); err.status = 0; throw err; }
  let data = null;
  try { data = await r.json(); } catch (e) { /* sin cuerpo */ }
  if (!r.ok) {
    const d = data && data.detail;
    const err = new Error(typeof d === 'string' ? d : Array.isArray(d) ? 'Revisá los datos que cargaste.' : 'Algo falló (' + r.status + ').');
    err.status = r.status;
    throw err;
  }
  return data;
}

let _tt = 0;
function toast(t) {
  const el = $('#toast'); if (!el) return;
  el.textContent = t; el.classList.add('on');
  clearTimeout(_tt); _tt = setTimeout(() => el.classList.remove('on'), 2800);
}

function irALogin(e) {
  if (e && e.status === 401) { location.href = '/login?next=' + encodeURIComponent(location.pathname); return true; }
  return false;
}

const ICONS = {
  spray: '<svg viewBox="0 0 48 48" aria-hidden="true"><rect x="27" y="5" width="10" height="4" rx="1" fill="#222"/><rect x="18" y="7" width="12" height="7" rx="2" fill="#222"/><rect x="15" y="13" width="18" height="30" rx="4" fill="#fe0000" stroke="#000" stroke-width="1.5"/><rect x="15" y="22" width="18" height="8" fill="#fff"/><rect x="17" y="15" width="4" height="26" rx="2" fill="#fff" opacity=".3"/></svg>',
  bottle: '<svg viewBox="0 0 48 48" aria-hidden="true"><rect x="19" y="4" width="10" height="6" rx="1.5" fill="#222"/><path d="M17 10h14l4 8v22a4 4 0 0 1-4 4H15a4 4 0 0 1-4-4V18z" fill="#ffe600" stroke="#000" stroke-width="2"/><rect x="14" y="24" width="18" height="11" rx="2" fill="#0000fe"/><path d="M15 14l-2 5" stroke="#fff" stroke-width="2" opacity=".7"/></svg>',
  ring: '<svg viewBox="0 0 48 48" aria-hidden="true"><circle cx="24" cy="26" r="15" fill="none" stroke="#1b1b1b" stroke-width="8"/><circle cx="24" cy="26" r="15" fill="none" stroke="#5c5c5c" stroke-width="2" stroke-dasharray="2 4"/><rect x="22" y="3" width="4" height="9" rx="1" fill="#9a9a9a"/></svg>',
  gear: '<svg viewBox="0 0 48 48" aria-hidden="true"><circle cx="24" cy="24" r="18" fill="none" stroke="#2e2e2e" stroke-width="6" stroke-dasharray="3.6 2.6"/><circle cx="24" cy="24" r="14" fill="#5a5a5a"/><circle cx="24" cy="24" r="9" fill="none" stroke="#fe0000" stroke-width="2.5"/><circle cx="24" cy="24" r="4.5" fill="#fff"/></svg>',
  helmet: '<svg viewBox="0 0 48 48" aria-hidden="true"><path d="M7 33a17 17 0 0 1 34-5v8H11a4 4 0 0 1-4-3z" fill="#0000fe" stroke="#000" stroke-width="2"/><path d="M26 22h15v9H26a4.5 4.5 0 0 1 0-9z" fill="#1b1b1b"/><path d="M12 23c3-6 8-9 14-9" stroke="#fff" stroke-width="2.5" fill="none" opacity=".55"/><rect x="9" y="36" width="31" height="4" rx="2" fill="#fe0000"/></svg>',
  caja: '<svg viewBox="0 0 48 48" aria-hidden="true"><path d="M8 16l16-8 16 8v18l-16 8-16-8z" fill="#ffe600" stroke="#000" stroke-width="2"/><path d="M8 16l16 8 16-8M24 24v18" fill="none" stroke="#000" stroke-width="2"/><path d="M16 12l16 8v6" fill="none" stroke="#fe0000" stroke-width="3"/></svg>'
};
const ICON_NOMBRES = {spray: 'Lubricante', bottle: 'Aceite', ring: 'Cámara', gear: 'Transmisión', helmet: 'Casco', caja: 'Caja'};
const icon = k => ICONS[k] || ICONS.caja;
