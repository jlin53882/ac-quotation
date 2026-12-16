// 全域搜尋（桌面頂列）＋鍵盤快捷鍵：/ 搜尋、N 新增案件。只組合既有的列表 API，不新增後端。
import { get } from './api.js';
import { h, relDay } from './ui.js';

export function initGlobalSearch(host, user) {
  if (user.role === 'tech') return;
  const canNew = user.role === 'admin' || user.role === 'staff';
  let seq = 0, timer = 0, items = [], idx = -1;
  const list = h('div.gs-list.hidden', { role: 'listbox', id: 'gs-list', 'aria-label': '搜尋結果' });
  const input = h('input', { type: 'search', role: 'combobox', placeholder: '搜尋客戶、電話、地址、案號、設備型號', 'aria-label': '全域搜尋', 'aria-controls': 'gs-list', 'aria-expanded': 'false', 'aria-autocomplete': 'list', autocomplete: 'off',
    oninput: () => { seq++; items = []; idx = -1; list.replaceChildren(); hide(); clearTimeout(timer); timer = setTimeout(run, 220); },   // 輸入當下就讓舊請求與舊結果失效
    onfocus: () => { if (items.length) show(); else if (input.value.trim()) run(); },   // 失焦時請求已作廢：回來時若有字沒結果就重查
    onblur: () => { setTimeout(() => { if (!box.contains(document.activeElement)) close(); }, 0); },
    onkeydown: (e) => {
      if (e.isComposing || e.keyCode === 229) return;   // 輸入法選字中的 Enter／方向鍵不處理
      if (e.key === 'ArrowDown') { e.preventDefault(); move(1); } else if (e.key === 'ArrowUp') { e.preventDefault(); move(-1); }
      else if (e.key === 'Enter') { const it = items[idx >= 0 ? idx : 0]; if (it && !list.classList.contains('hidden')) { e.preventDefault(); go(it); } }
      else if (e.key === 'Escape') { close(); input.blur(); }
    } });
  const box = h('div.gs', h('span.gs-ic', { 'aria-hidden': 'true' }, '⌕'), input, h('kbd', '/'), list);
  host.append(box, h('div.grow'), canNew ? h('a.btn.acc', { href: '#/cases/new' }, '＋ 新增案件報價') : null);
  const show = () => { list.classList.remove('hidden'); input.setAttribute('aria-expanded', 'true'); };
  const hide = () => { list.classList.add('hidden'); input.setAttribute('aria-expanded', 'false'); input.removeAttribute('aria-activedescendant'); };
  const close = () => { clearTimeout(timer); seq++; hide(); idx = -1; list.querySelectorAll('.gs-item.on').forEach(el => { el.classList.remove('on'); el.setAttribute('aria-selected', 'false'); }); };   // 關閉時一併讓進行中的請求失效，完成後不會再把面板打開
  const go = (it) => { close(); input.value = ''; items = []; idx = -1; list.replaceChildren(); location.hash = it.href; };
  const move = (d) => {
    if (!items.length) return; idx = idx < 0 ? (d > 0 ? 0 : items.length - 1) : (idx + d + items.length) % items.length;
    [...list.querySelectorAll('.gs-item')].forEach((el, i) => { const on = i === idx; el.classList.toggle('on', on); el.setAttribute('aria-selected', String(on)); if (on) { input.setAttribute('aria-activedescendant', el.id); el.scrollIntoView({ block: 'nearest' }); } });
  };
  async function run() {
    const q = input.value.trim(), my = ++seq;
    if (!q) { items = []; hide(); return; }
    const enc = encodeURIComponent(q), safe = (p) => get(p).catch(() => ({ items: [] }));
    const [cu, ca, ad] = await Promise.all([safe('/api/customers?q=' + enc), safe('/api/cases?q=' + enc + '&status='), safe('/api/addresses?limit=6&q=' + enc)]);
    if (my !== seq || input.value.trim() !== q || document.activeElement !== input) return;   // 只畫最新一次、且仍在搜尋框內的結果
    const sec = [
      ['客戶', cu.items.slice(0, 5).map(c => ({ href: '#/customers/' + c.id, t: c.name, s: [c.phone, c.address_count + ' 個地址'].filter(Boolean).join('・') }))],
      ['案件', ca.items.slice(0, 6).map(k => ({ href: '#/cases/' + k.id, t: k.customer_name + '　' + (k.title || ''), s: k.case_no + '・' + k.stage.label + (k.next_schedule ? '・' + relDay(k.next_schedule.scheduled_date) : '') }))],
      ['地址／設備', ad.items.slice(0, 5).map(a => ({ href: '#/equipment/' + a.id, t: a.customer_name + '　' + a.address, s: a.system_names || (a.unit_count ? a.unit_count + ' 台機組' : '尚未建檔設備') }))],
    ].filter(([, a]) => a.length);
    items = sec.flatMap(([, a]) => a); idx = -1; let n = 0;
    list.replaceChildren(...(sec.length ? sec.flatMap(([title, arr]) => [h('div.gs-h', { role: 'presentation' }, title), ...arr.map(it => h('div.gs-item', { role: 'option', id: 'gs-o' + (n++), 'aria-selected': 'false', onmousedown: (e) => { e.preventDefault(); go(it); } }, h('b', it.t), h('span.small.muted', it.s)))]) : [h('div.gs-empty', '找不到符合的資料')]));
    show();
  }
  document.addEventListener('mousedown', (e) => { if (!host.contains(e.target)) close(); });
  document.addEventListener('keydown', (e) => {
    const tag = (e.target.tagName || '').toLowerCase(), typing = tag === 'input' || tag === 'textarea' || tag === 'select' || e.target.isContentEditable;
    if (typing || e.ctrlKey || e.metaKey || e.altKey || document.querySelector('.ov') || !host.offsetParent) return;
    if (e.key === '/') { e.preventDefault(); input.focus(); }
    else if ((e.key === 'n' || e.key === 'N') && canNew) { e.preventDefault(); location.hash = '#/cases/new'; }
  });
}
