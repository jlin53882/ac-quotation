import { get } from '../api.js';
import { chipBar, emptyAction, errorBox, rerunRoute, h, day, respList } from '../ui.js';

export default async function (root, ctx) {
  const box = h('div');
  let q = '', seg = 'all';
  let seqN = 0;
  async function load() {   // 搜尋條件與「已建檔／待建檔」都交給後端（不受 300 筆限制影響）；只有最新一次請求的結果會畫出來
    const seq = ++seqN; let res;
    try { res = await get('/api/addresses?limit=500&q=' + encodeURIComponent(q) + (seg === 'done' ? '&units=with' : seg === 'todo' ? '&units=without' : '')); } catch (e) { if (ctx.alive() && seq === seqN) box.replaceChildren(errorBox(e, load)); return; }
    if (!ctx.alive() || seq !== seqN) return;
    draw(res.items, res.total);
  }
  function draw(items, total) {
    box.replaceChildren(total > items.length ? h('div.banner.warn', `符合的地址共 ${total} 筆，目前只顯示前 ${items.length} 筆，請縮小搜尋範圍。`) : null, respList({ rows: items, none: q || seg !== 'all' ? emptyAction('找不到符合的地址', '清除篩選', () => { q = ''; seg = 'all'; location.hash = '#/equipment'; rerunRoute(); }) : '還沒有地址', onRow: (a) => (location.hash = '#/equipment/' + a.id),
      head: ['客戶', '地址', '系統', '設備', '最近服務'],
      cells: (a) => [h('b', a.customer_name), (a.label ? a.label + '：' : '') + a.address, a.system_count, a.unit_count + ' 台', { c: day(a.last_service) || '—', cls: '.muted' }],
      card: (a) => ({ title: a.customer_name, badge: a.unit_count ? null : h('span.badge.b2', '尚未建立設備'), sub: [h('div', '📍 ' + (a.label ? a.label + '：' : '') + a.address), a.system_names ? h('div.small', a.system_names) : null],
        mini: [[a.system_count, '設備系統'], [a.unit_count, '設備機組']], meta: [['最近服務', day(a.last_service) || '—']],
        foot: a.unit_count ? null : h('div.rc-line.w', h('a.btn.g.w100', { href: '#/equipment/' + a.id + '?new=1', onclick: (e) => e.stopPropagation() }, '＋ 建立設備資料')) }) }));
  }
  root.append(h('div.topbar', h('h1', '設備與履歷')), chipBar([['all', '全部客戶'], ['done', '已建檔'], ['todo', '待建檔']], seg, (v) => { seg = v; load(); }), h('div.row', { style: 'margin-bottom:12px' }, h('input', { placeholder: '搜尋 客戶 / 地址 / 設備型號', style: 'max-width:320px', oninput: (e) => { q = e.target.value; seqN++; clearTimeout(box._t); box._t = setTimeout(load, 250); } })), h('div.card', box));
  await load();
}
