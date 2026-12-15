import { get } from '../api.js';
import { empty, h, day } from '../ui.js';

export default async function (root, ctx) {
  const box = h('div');
  let q = '';
  async function load() {
    const { items } = await get('/api/addresses?q=' + encodeURIComponent(q));
    if (!ctx.alive()) return;
    box.replaceChildren(items.length ? h('table.t.stack', h('thead', h('tr', ['客戶', '地址', '系統', '設備', '最近服務'].map(t => h('th', t)))),
      h('tbody', items.map(a => h('tr.click', { onclick: () => (location.hash = '#/equipment/' + a.id) }, h('td', h('b', a.customer_name)), h('td', (a.label ? a.label + '：' : '') + a.address), h('td', a.system_count), h('td', a.unit_count + ' 台'), h('td.muted', day(a.last_service) || '—'))))) : empty('找不到符合的地址'));
  }
  root.append(h('div.topbar', h('h1', '設備與履歷')), h('div.row', { style: 'margin-bottom:12px' }, h('input', { placeholder: '搜尋 客戶 / 地址', style: 'max-width:320px', oninput: (e) => { q = e.target.value; clearTimeout(box._t); box._t = setTimeout(load, 250); } })), h('div.card', box));
  await load();
}
