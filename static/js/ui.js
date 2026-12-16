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
// 背景捲動鎖統一由「現在有沒有任何 overlay」決定，避免 dialog 與底部「更多」面板互相解鎖
export function syncNoscroll() { document.body.classList.toggle('noscroll', !!document.querySelector('.ov,#more-ov')); }
export function dialog({ title, body, actions = [], wide = false, full = false, onclose }) {
  const ov = h('div.ov'); const opener = document.activeElement;
  let closed = false;
  const close = () => {
    if (closed) return; closed = true;
    ov.remove(); document.removeEventListener('keydown', esc_);
    syncNoscroll();   // 背景捲動鎖：所有 dialog／更多面板都關了才解除
    if (opener && opener !== document.body && document.contains(opener)) opener.focus();   // 焦點回到開啟它的按鈕
    onclose && onclose();
  };
  const esc_ = (e) => { if (e.key === 'Escape' && ov === [...document.querySelectorAll('.ov')].pop()) close(); };   // 只有最上層的視窗回應 Escape
  document.addEventListener('keydown', esc_);
  actions = actions.filter(Boolean);
  const foot = h('footer', actions.map(a => {
    const b = h('button.btn' + (a.kind ? '.' + a.kind : ''), { type: 'button' }, a.label);
    b.addEventListener('click', async () => {
      b.disabled = true;
      try { const r = await a.onclick(close); if (r !== false) close(); } catch (e) { fail(e); } finally { b.disabled = false; if (!closed && (!document.activeElement || document.activeElement === document.body)) b.focus(); }
    });
    return b;
  }));
  const dlg = h('div.dlg' + (wide ? '.wide' : '') + (full ? '.full' : ''), { role: 'dialog', 'aria-modal': 'true' },
    h('header', h('h2', title), h('button.x', { type: 'button', onclick: close, 'aria-label': '關閉' }, '×')),
    h('div.body', body), actions.length ? foot : null);
  ov.append(dlg);
  ov.addEventListener('mousedown', (e) => { if (e.target === ov) close(); });
  document.body.append(ov); document.body.classList.add('noscroll');
  const first = dlg.querySelector('input:not([disabled]),select:not([disabled]),textarea:not([disabled])') || dlg.querySelector('.body button:not([disabled]),.body a,footer button:not([disabled])') || dlg.querySelector('header .x'); first && first.focus();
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

// 響應式清單：同一份資料、同一組事件，桌面畫成表格、手機畫成資訊卡片。
// 兩種呈現都在 DOM 內，只用 CSS 切換顯示 → 縮放視窗不會重建畫面，搜尋條件與輸入內容都保留。
//   head: 表頭（可省略）；cells(r): 表格各欄內容（可用 {c, cls} 指定欄位 class）；numCols: 靠右的數字欄索引
//   card(r): { top, badge, title, sub, lines:[節點], meta:[[標籤, 值], …], foot } 手機卡片內容；onRow(r): 點整列/整張卡
import { parsePhone } from './phone.js';
// 電話：真的是號碼才做 tel: 連結（含分機），否則只顯示文字；stop＝在可點整列的卡片內避免冒泡導頁
export function phoneLink(p, { stop = false } = {}) {
  const { text, href } = parsePhone(p);
  if (!text) return null;
  return href ? h('a', { href, onclick: stop ? (e) => e.stopPropagation() : null }, text) : h('span', text);
}
export function respList({ head, rows, cells, card, onRow, numCols = [], none = '沒有資料', rowActions }) {
  if (!rows.length) return none instanceof Node ? none : empty(none);
  const spec = (x) => x && typeof x === 'object' && !(x instanceof Node) && !Array.isArray(x) && 'c' in x;
  const table = h('table.t.desk', head ? h('thead', h('tr', head.map((t, i) => h('th' + (numCols.includes(i) ? '.num' : ''), t)), rowActions ? h('th.ra-h') : null)) : null,
    h('tbody', rows.map(r => h('tr' + (onRow ? '.click' : ''), onRow ? { onclick: () => onRow(r) } : {},
      cells(r).map((c, i) => h('td' + (numCols.includes(i) ? '.num' : '') + (spec(c) && c.cls ? c.cls : ''), spec(c) ? c.c : c)),
      rowActions ? h('td.ra', { onclick: (e) => e.stopPropagation() }, h('div.rowact', rowActions(r) || [])) : null))));
  const cards = h('div.cards', rows.map(r => {
    const c = card(r);
    const a = onRow ? { role: 'link', tabindex: '0', onclick: () => onRow(r), onkeydown: (e) => { if (e.key === 'Enter' && e.target === e.currentTarget) onRow(r); } } : {};
    return h('div.rcard' + (onRow ? '.click' : ''), a,
      c.top || c.badge ? h('div.rc-top', h('span', c.top), c.badge) : null, c.title ? h('div.rc-title', c.title) : null, c.sub ? h('div.rc-sub', c.sub) : null,
      c.lines || null, c.mini && c.mini.length ? h('div.rc-mini', c.mini.map(([v, l]) => h('div', h('b', v), h('span', l)))) : null, c.meta && c.meta.length ? h('dl.rc-meta', c.metaCols ? { style: `grid-template-columns:repeat(${c.metaCols},minmax(0,1fr))` } : {}, c.meta.map(([l, v]) => h('div', h('dt', l), h('dd', v)))) : null, c.foot || null);
  }));
  return h('div.resp', table, cards);
}

// 手機：把頁首列的次要寫入按鈕（button.btn.w，不含主要按鈕）收進一顆選單按鈕；桌面仍是原本的按鈕列。
// 選單項目直接觸發原按鈕的 click，所以邏輯與確認視窗完全共用。
export function topbarMenu(bar, label = '⋯ 更多') {
  const acts = [...bar.querySelectorAll(':scope > button.btn.w:not(.pri)')];
  if (!acts.length) return bar;
  acts.forEach(b => b.classList.add('hide-m'));
  bar.append(h('button.btn.show-m.w', { type: 'button', 'aria-haspopup': 'dialog', onclick: () => {
    const d = dialog({ title: label.replace(/^[⋯＋\s]+/, ''), body: h('div.menu', acts.map(b => h('button.btn' + (b.classList.contains('danger') ? '.danger' : ''), { type: 'button', onclick: () => { d.close(); b.click(); } }, b.textContent))), actions: [] });
  } }, label));
  return bar;
}

// 篩選 chips（可橫向捲動）：opts=[[value,label],…]；onpick(value)
export function chipBar(opts, value, onpick) {
  const bar = h('div.chips');
  const btns = opts.map(([k, t]) => h('button.chip', { type: 'button', onclick: () => { mark(k); onpick(k); } }, t));
  const mark = (v) => btns.forEach((b, i) => { const on = opts[i][0] === v; b.classList.toggle('on', on); b.setAttribute('aria-pressed', String(on)); });   // 只更新樣式，不重建節點（鍵盤焦點才不會掉）
  bar.append(...btns); mark(value); return bar;
}
// 空狀態（可附「清除篩選」之類的動作）
export function emptyAction(msg, label, fn) { return h('div.empty', h('div', msg), label ? h('button.btn.g', { type: 'button', style: 'margin-top:10px', onclick: fn }, label) : null); }
// 導航 / 撥打（只在真的有地址／可撥號碼時出現）
export function navButtons(address, phone) {
  const { href } = parsePhone(phone);
  return h('div.row2.navbtns', address ? h('a.btn.g', { href: 'https://www.google.com/maps/search/?api=1&query=' + encodeURIComponent(address), target: '_blank', rel: 'noopener' }, '📍 導航') : null,
    href ? h('a.btn.g', { href }, '📞 撥打') : null);
}

// 列表載入失敗：訊息＋重試（保留搜尋條件，不整頁重載）
export const errorBox = (e, retry) => h('div.banner.bad', h('div', '載入失敗：' + (e && e.message || e)), h('button.btn.k', { type: 'button', style: 'margin-top:8px', onclick: retry }, '重試'));
// 讓目前頁面重新跑一次（清除篩選用；不會整頁 reload）
export const rerunRoute = () => window.dispatchEvent(new HashChangeEvent('hashchange'));

export const SOURCES = ['LINE', '電話', '現場', '親友介紹', '網路', '其他'];
// 手機次要區塊收合（桌面永遠展開，由 CSS 控制）；開合狀態依「頁面＋標題」記住，重新載入不重置
const foldMem = new Map();
export function foldBlock(title, n, card) {
  const key = location.hash.split('?')[0] + '|' + title, open0 = foldMem.get(key) === true;
  const d = h('div.fold' + (open0 ? '' : '.collapsed'));
  const btn = h('button.fold-sum', { type: 'button', 'aria-expanded': String(open0), onclick: () => {
    const open = d.classList.contains('collapsed'); d.classList.toggle('collapsed', !open); foldMem.set(key, open); btn.setAttribute('aria-expanded', String(open));
  } }, title, n == null ? null : h('span.muted', ` (${n})`));
  d.append(btn, card); return d;
}
// 手機：把次要按鈕收進「⋯ 更多」（桌面維持原本的按鈕；選單項目會去點那些按鈕，所以不複製任何邏輯）
export function overflowMenu(buttons, label = '⋯ 更多') {
  buttons = buttons.filter(Boolean);
  if (!buttons.length) return null;
  buttons.forEach(b => b.classList.add('hide-m'));
  return h('button.btn.sm.show-m', { type: 'button', 'aria-haspopup': 'dialog', onclick: () => {
    const d = dialog({ title: label.replace(/^[⋯\s]+/, ''), body: h('div.menu', buttons.map(b => h('button.btn' + (b.classList.contains('danger') ? '.danger' : ''), { type: 'button', onclick: () => { d.close(); b.click(); } }, b.textContent))), actions: [] });
  } }, label);
}

// 相對日期：今天／明天／昨天，其餘 MM/DD 週X（列表用；詳情仍顯示完整日期）
const WDN = ['日', '一', '二', '三', '四', '五', '六'];
export function relDay(ds) {
  if (!ds) return '';
  const d = new Date(ds.slice(0, 10) + 'T00:00:00'), t = new Date(todayStr() + 'T00:00:00'), n = Math.round((d - t) / 864e5);
  if (n === 0) return '今天'; if (n === 1) return '明天'; if (n === -1) return '昨天';
  return ds.slice(5, 10).replace('-', '/') + ' 週' + WDN[d.getDay()];
}
// 款項進度條：已收／應收（應收為 0 就不畫）
export function progressBar(paid, total) {
  if (!(total > 0)) return null;
  const pct = Math.max(0, Math.min(100, Math.round(paid / total * 100)));
  return h('div.prog-wrap', h('div.prog', { role: 'progressbar', 'aria-valuemin': '0', 'aria-valuemax': '100', 'aria-valuenow': String(pct), 'aria-label': '已收款比例' }, h('i.a', { style: `width:${pct}%` })),
    h('div.prog-l.mono', h('span.muted.small', '已收 ' + money(paid)), h('span.small', '應收 ' + money(total))));
}
// 「下一步」橫幅：一句話＋最多兩個按鈕（actions: [{label, onclick, kind}]）
export function nextBanner(title, hint, actions = []) {
  return h('div.next', h('div.t', h('b', title), hint ? h('span.small.muted', hint) : null),
    actions.map(a => h('button.btn' + (a.kind ? '.' + a.kind : ''), { type: 'button', onclick: a.onclick }, a.label)));
}
