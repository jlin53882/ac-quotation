import { get } from '../api.js';
import { STAGE, chip, empty, h, inp, money, sel, stageChip } from '../ui.js';

export default async function (root, ctx) {
  const state = { q: ctx.query.get('q') || '', stage: ctx.query.get('stage') || '', status: 'open' };
  const box = h('div');
  const ctl = h('div.row', { style: 'margin-bottom:12px' },
    h('input', { placeholder: '搜尋 案號 / 客戶 / 地址 / 報價單號', value: state.q, style: 'max-width:320px', oninput: (e) => { state.q = e.target.value; clearTimeout(ctl._t); ctl._t = setTimeout(load, 250); } }),
    sel('stage', [['', '全部階段'], ...Object.entries(STAGE).map(([k, v]) => [k, v[0]])], state.stage, { style: 'max-width:160px', onchange: (e) => { state.stage = e.target.value; load(); } }),
    sel('status', [['open', '進行中'], ['', '全部'], ['closed', '已結案'], ['cancelled', '已取消']], state.status, { style: 'max-width:130px', onchange: (e) => { state.status = e.target.value; load(); } }));
  async function load() {
    const qs = new URLSearchParams({ q: state.q, stage: state.stage, status: state.status });
    const { items } = await get('/api/cases?' + qs);
    if (!ctx.alive()) return;
    box.replaceChildren(items.length ? h('table.t.stack', h('thead', h('tr', ['案號', '客戶 / 地址', '案件', '階段', '報價', '應收', '未收'].map((t, i) => h('th' + (i > 4 ? '.num' : ''), t)))),
      h('tbody', items.map(k => h('tr.click', { onclick: () => (location.hash = '#/cases/' + k.id) },
        h('td.nowrap', k.case_no), h('td', h('b', k.customer_name), h('div.small.muted', k.address)), h('td', k.title || '—', h('div.small.muted', k.service_type)),
        h('td', stageChip(k.stage)),
        h('td', k.latest_quote ? [k.latest_quote.quote_no + ' v' + k.latest_quote.version_no, h('div.small.muted', money(k.latest_quote.total_cached))] : '—'),
        h('td.num', k.receivable ? money(k.receivable) : '—'), h('td.num', k.outstanding > 0 ? h('b', money(k.outstanding)) : '—')))))
      : empty('沒有符合的案件'));
  }
  root.append(h('div.topbar', h('h1', '案件與報價'), h('div.grow'), h('a.btn.pri.w', { href: '#/cases/new' }, '＋ 新增案件報價')), ctl, h('div.card', box));
  await load();
}
