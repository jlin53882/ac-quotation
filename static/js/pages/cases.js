import { get } from '../api.js';
import { STAGE, chip, emptyAction, errorBox, rerunRoute, h, inp, money, respList, sel, stageChip } from '../ui.js';

export default async function (root, ctx) {
  const state = { q: ctx.query.get('q') || '', stage: ctx.query.get('stage') || '', status: 'open' };
  const box = h('div');
  const ctl = h('div.row', { style: 'margin-bottom:12px' },
    h('input', { placeholder: '搜尋 案號 / 客戶 / 地址 / 報價單號', value: state.q, style: 'max-width:320px', oninput: (e) => { state.q = e.target.value; seqN++; clearTimeout(ctl._t); ctl._t = setTimeout(load, 250); } }),
    sel('stage', [['', '全部階段'], ...Object.entries(STAGE).map(([k, v]) => [k, v[0]])], state.stage, { style: 'max-width:160px', onchange: (e) => { state.stage = e.target.value; load(); } }),
    sel('status', [['open', '進行中'], ['', '全部'], ['closed', '已結案'], ['cancelled', '已取消']], state.status, { style: 'max-width:130px', onchange: (e) => { state.status = e.target.value; load(); } }));
  let seqN = 0; const mySeq = () => seqN;
  async function load() {
    const seq = ++seqN;
    const qs = new URLSearchParams({ q: state.q, stage: state.stage, status: state.status });
    let items; try { ({ items } = await get('/api/cases?' + qs)); } catch (e) { if (ctx.alive() && seq === mySeq()) box.replaceChildren(errorBox(e, load)); return; }
    if (!ctx.alive() || seq !== mySeq()) return;
    box.replaceChildren(respList({ rows: items, none: (state.q || state.stage || state.status !== 'open') ? emptyAction('找不到符合的案件', '清除篩選', () => { location.hash = '#/cases'; rerunRoute(); }) : '目前沒有進行中的案件', onRow: (k) => (location.hash = '#/cases/' + k.id), numCols: [5, 6],
      head: ['案號', '客戶 / 地址', '案件', '階段', '報價', '應收', '未收'],
      cells: (k) => [{ c: k.case_no, cls: '.nowrap' }, [h('b', k.customer_name), h('div.small.muted', k.address)], [k.title || '—', h('div.small.muted', k.service_type)], stageChip(k.stage),
        k.latest_quote ? [k.latest_quote.quote_no + ' v' + k.latest_quote.version_no, h('div.small.muted', money(k.latest_quote.total_cached))] : '—', k.receivable ? money(k.receivable) : '—', k.outstanding > 0 ? h('b', money(k.outstanding)) : '—'],
      card: (k) => ({ top: k.case_no, badge: stageChip(k.stage), title: k.customer_name, sub: k.address,
        lines: h('div.rc-line', h('span', k.title || '（未命名案件）'), k.service_type ? chip(k.service_type, 'info') : null),
        meta: [['報價', k.latest_quote ? [k.latest_quote.quote_no + ' v' + k.latest_quote.version_no, h('div.small.muted', k.latest_quote.total_cached != null ? money(k.latest_quote.total_cached) : '尚未計算')] : '尚未報價'], ['應收', k.receivable ? money(k.receivable) : '—'], ['未收', k.outstanding > 0 ? h('b', money(k.outstanding)) : '—']] }) }));
  }
  root.append(h('div.topbar', h('h1', '案件與報價'), h('div.grow'), h('a.btn.pri.w', { href: '#/cases/new' }, '＋ 新增案件報價')), ctl, h('div.card', box));
  await load();
}
