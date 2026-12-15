// UI 小工具：h()、格式化、chip、對話框、toast
// 讓 append/prepend/replaceChildren 忽略 null / false，並攤平陣列（避免畫面出現 "null"）
for (const m of ['append', 'prepend', 'replaceChildren']) {
  const orig = Element.prototype[m];
  Element.prototype[m] = function (...a) { return orig.apply(this, a.flat(4).filter(x => x != null && x !== false)); };
}

export const esc = (s) => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

// h('div.cls#id', {onclick, value, class}, child, [children], 'text')
export function h(sel, attrs, ...kids) {
  const m = sel.match(/^([a-z0-9]+)?((?:[.#][\w-]+)*)/i);
  const el = document.createElement(m[1] || 'div');
  (m[2].match(/[.#][\w-]+/g) || []).forEach(t => t[0] === '.' ? el.classList.add(t.slice(1)) : (el.id = t.slice(1)));
  if (attrs != null && (typeof attrs !== 'object' || attrs instanceof Node || Array.isArray(attrs))) { kids.unshift(attrs); attrs = null; }
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v == null || v === false) continue;
    if (k.startsWith('on') && typeof v === 'function') el.addEventListener(k.slice(2), v);
    else if (k === 'class') v.split(' ').filter(Boolean).forEach(c => el.classList.add(c));
    else if (k === 'value') el.value = v;
    else if (k === 'checked' || k === 'disabled' || k === 'selected') el[k] = !!v;
    else if (k === 'html') el.innerHTML = v;
    else el.setAttribute(k, v === true ? '' : v);
  }
  const add = (c) => {
    if (c == null || c === false) return;
    if (Array.isArray(c)) c.forEach(add);
    else el.append(c instanceof Node ? c : document.createTextNode(String(c)));
  };
  kids.forEach(add);
  return el;
}

export const money = (n) => n == null ? '—' : (n < 0 ? '-' : '') + 'NT$ ' + Math.abs(Math.round(n)).toLocaleString('en-US');
export const num = (n) => n == null ? '—' : Math.round(n).toLocaleString('en-US');
export const dt = (s) => (s || '').replace('T', ' ').slice(0, 16);
export const day = (s) => (s || '').slice(0, 10);
export const todayStr = () => { const d = new Date(); return d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0') + '-' + String(d.getDate()).padStart(2, '0'); };
export const addDays = (n, from) => { const d = from ? new Date(from) : new Date(); d.setDate(d.getDate() + n); return d.toISOString().slice(0, 10); };

export const chip = (text, kind = 'mute') => h('span.chip.' + kind, text);

export const STAGE = {
  quoting: ['報價中', 'info'], awaiting: ['待客戶回覆', 'warn'], rejected: ['客戶拒絕', 'bad'], to_schedule: ['待排程', 'warn'],
  scheduled: ['已排程', 'info'], in_progress: ['施工中', 'info'], awaiting_payment: ['待收款', 'warn'], ready_to_close: ['可結案', 'ok'],
  closed: ['已結案', 'mute'], cancelled: ['已取消', 'mute'],
};
export const stageChip = (s) => { const [t, k] = STAGE[s.key] || [s.label, 'mute']; return chip(t, k); };
export const VSTATE = {
  draft: ['草稿', 'mute'], issued: ['已發出・待回覆', 'warn'], accepted: ['客戶已接受', 'ok'], rejected: ['客戶拒絕', 'bad'],
  expired: ['已逾期', 'bad'], superseded: ['已被新版取代', 'mute'], withdrawn: ['已撤回', 'mute'],
};
export const vChip = (s) => { const [t, k] = VSTATE[s] || [s, 'mute']; return chip(t, k); };
export const WO = {
  pending: ['待排程', 'warn'], scheduled: ['已排程', 'info'], in_progress: ['施工中', 'info'], waiting_material: ['待料', 'warn'], done: ['已完工', 'ok'], cancelled: ['已取消', 'mute'],
};
export const woChip = (s) => { const [t, k] = WO[s] || [s, 'mute']; return chip(t, k); };

// ---- toast ----
export function toast(msg, kind = '') {
  const t = h('div.toast' + (kind ? '.' + kind : ''), msg);
  document.getElementById('toasts').append(t);
  setTimeout(() => t.remove(), kind === 'err' ? 6000 : 3000);
}
export const fail = (e) => { console.error(e); toast(e.message || String(e), 'err'); };

// ---- modal ----
// dialog({title, body(Node), actions:[{label, kind, onclick(close) → 回傳 false 則不關閉}], wide})
export function dialog({ title, body, actions = [], wide = false, onclose }) {
  const ov = h('div.ov');
  const close = () => { ov.remove(); document.removeEventListener('keydown', esc_); onclose && onclose(); };
  const esc_ = (e) => { if (e.key === 'Escape') close(); };
  document.addEventListener('keydown', esc_);
  const foot = h('footer', actions.map(a => {
    const b = h('button.btn' + (a.kind ? '.' + a.kind : ''), { type: 'button' }, a.label);
    b.addEventListener('click', async () => {
      b.disabled = true;
      try { const r = await a.onclick(close); if (r !== false) close(); } catch (e) { fail(e); } finally { b.disabled = false; }
    });
    return b;
  }));
  const dlg = h('div.dlg' + (wide ? '.wide' : ''), { role: 'dialog', 'aria-modal': 'true' },
    h('header', h('h2', title), h('button.x', { type: 'button', onclick: close, 'aria-label': '關閉' }, '×')),
    h('div.body', body), actions.length ? foot : null);
  ov.append(dlg);
  ov.addEventListener('mousedown', (e) => { if (e.target === ov) close(); });
  document.body.append(ov);
  const first = dlg.querySelector('input,select,textarea'); first && first.focus();
  return { close, el: dlg };
}
export const confirmBox = (title, msg, okLabel = '確定', kind = 'pri') => new Promise((res) => {
  let done = false;
  dialog({ title, body: h('div', typeof msg === 'string' ? h('p', msg) : msg),
    actions: [{ label: '取消', onclick: () => { } }, { label: okLabel, kind, onclick: () => { done = true; } }], onclose: () => res(done) });
});

// 表單欄位：field('label', input, {req})
export const field = (label, input, req = false, hint = '') =>
  h('label.f', h('span', label, req ? h('span.req', ' *') : null), input, hint ? h('div.small.muted', hint) : null);
export const inp = (name, val = '', attrs = {}) => h('input', { name, value: val ?? '', ...attrs });
export const sel = (name, opts, val, attrs = {}) => {
  const s = h('select', { name, ...attrs }, opts.map(o => { const [v, t] = Array.isArray(o) ? o : [o, o]; return h('option', { value: v, selected: String(v) === String(val) }, t); }));
  return s;
};
export const val = (root, name) => { const e = root.querySelector(`[name="${name}"]`); return e ? e.value : ''; };

export function setBusy(btn, on) { btn.disabled = on; }
export const empty = (t) => h('div.empty', t);
export const spin = () => h('div.spin', '載入中…');
