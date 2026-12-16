import { get } from '../api.js';
import { chipBar, emptyAction, errorBox, rerunRoute, h, day, respList } from '../ui.js';

export default async function (root, ctx) {
  const box = h('div');
  let q = '', seg = 'all';
  let all = [], seqN = 0, loaded = false;
  async function load() {   // 取資料（搜尋時）；只有「目前條件、最新一次」成功的結果才會進快取
    const seq = ++seqN; loaded = false; let items;
    try { items = (await get('/api/addresses?q=' + encodeURIComponent(q))).items; } catch (e) { if (ctx.alive() && seq === seqN) box.replaceChildren(errorBox(e, load)); return; }
    if (!ctx.alive() || seq !== seqN) return;
    all = items; loaded = true; draw();
  }
  function draw() {   // 只篩選已取得的資料（切 chips 不重送請求）
    if (!loaded) return;
    const items = all.filter(a => seg === 'all' || (seg === 'done' ? a.unit_count > 0 : a.unit_count === 0));
    box.replaceChildren(respList({ rows: items, none: q || seg !== 'all' ? emptyAction('找不到符合的地址', '清除篩選', () => { q = ''; seg = 'all'; location.hash = '#/equipment'; rerunRoute(); }) : '還沒有地址', onRow: (a) => (location.hash = '#/equipment/' + a.id),
      head: ['客戶', '地址', '系統', '設備', '最近服務'],
      cells: (a) => [h('b', a.customer_name), (a.label ? a.label + '：' : '') + a.address, a.system_count, a.unit_count + ' 台', { c: day(a.last_service) || '—', cls: '.muted' }],
      card: (a) => ({ title: a.customer_name, badge: a.unit_count ? null : h('span.badge.b2', '尚未建立設備'), sub: '📍 ' + (a.label ? a.label + '：' : '') + a.address,
        mini: [[a.system_count, '設備系統'], [a.unit_count, '設備機組']], meta: [['最近服務', day(a.last_service) || '—']],
        foot: a.unit_count ? null : h('div.rc-line.w', h('span.btn.g.w100', '＋ 建立設備資料')) }) }));
  }
  root.append(h('div.topbar', h('h1', '設備與履歷')), chipBar([['all', '全部客戶'], ['done', '已建檔'], ['todo', '待建檔']], seg, (v) => { seg = v; draw(); }), h('div.row', { style: 'margin-bottom:12px' }, h('input', { placeholder: '搜尋 客戶 / 地址', style: 'max-width:320px', oninput: (e) => { q = e.target.value; seqN++; loaded = false; clearTimeout(box._t); box._t = setTimeout(load, 250); } })), h('div.card', box));
  await load();
}
