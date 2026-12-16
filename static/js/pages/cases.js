import { get } from '../api.js';
import { STAGE, chip, chipBar, emptyAction, relDay, errorBox, rerunRoute, h, inp, money, respList, sel, stageChip } from '../ui.js';

const sched = (k, none) => { const n = k.next_schedule; return n ? relDay(n.scheduled_date) + (n.scheduled_time ? ' ' + n.scheduled_time.slice(0, 5) : '') : none; };
// 階段群組（chips）：筆數由已載入的清單即時算出，與目前搜尋／狀態一致
const GROUPS = [['', '全部', null], ['awaiting', '待客戶回覆', ['awaiting']], ['to_schedule', '待排程', ['to_schedule']], ['doing', '施工中', ['scheduled', 'in_progress']], ['awaiting_payment', '待收款', ['awaiting_payment']], ['ready_close', '可結案', ['ready_to_close']]];
const inGroup = (g, k) => { const def = GROUPS.find(x => x[0] === g); return !def || !def[2] || def[2].includes(k.stage.key); };

export default async function (root, ctx) {
  const state = { q: ctx.query.get('q') || '', stage: ctx.query.get('stage') || '', status: 'open' };
  const box = h('div');
  const ctl = h('div.row', { style: 'margin-bottom:12px' },
    h('input', { placeholder: '搜尋 案號 / 客戶 / 地址 / 報價單號', value: state.q, style: 'max-width:320px', oninput: (e) => { state.q = e.target.value; seqN++; clearTimeout(ctl._t); ctl._t = setTimeout(load, 250); } }),
    sel('status', [['open', '進行中'], ['', '全部'], ['closed', '已結案'], ['cancelled', '已取消']], state.status, { style: 'max-width:130px', onchange: (e) => { state.status = e.target.value; load(); } }));
  const chipBox = h('div', { style: 'margin-bottom:12px' });
  let chipBtns = null;
  function drawChips(all) {   // 第一次建立；之後只更新文字，按鈕節點不重建（鍵盤焦點才不會掉）
    const cur = GROUPS.some(g => g[0] === state.stage) ? state.stage : '';
    if (!chipBtns) { chipBox.replaceChildren(chipBar(GROUPS.map(([k, t]) => [k, t]), cur, (v) => { state.stage = v; load(); })); chipBtns = [...chipBox.querySelectorAll('button')]; }
    GROUPS.forEach(([k, t], i) => { chipBtns[i].textContent = t + ' ' + all.filter(x => inGroup(k, x)).length; });
  }
  let seqN = 0; const mySeq = () => seqN;
  async function load() {
    const seq = ++seqN;
    const qs = new URLSearchParams({ q: state.q, status: state.status });   // 階段在前端篩選，才能同時算出各群組的筆數
    let all; try { ({ items: all } = await get('/api/cases?' + qs)); } catch (e) { if (ctx.alive() && seq === mySeq()) box.replaceChildren(errorBox(e, load)); return; }
    if (!ctx.alive() || seq !== mySeq()) return;
    const single = !GROUPS.some(g => g[0] === state.stage) && state.stage;   // 舊連結 ?stage=某單一階段
    const items = all.filter(k => single ? k.stage.key === state.stage : inGroup(state.stage, k));
    drawChips(all);
    box.replaceChildren(respList({ rows: items, none: (state.q || state.stage || state.status !== 'open') ? emptyAction('找不到符合的案件', '清除篩選', () => { location.hash = '#/cases'; rerunRoute(); }) : '目前沒有進行中的案件', rowActions: (k) => k.status !== 'open' ? [] : ({ awaiting: [['記錄決定', 'accept']], to_schedule: [['建立工單', 'wo']], awaiting_payment: [['登錄收款', 'pay']], ready_to_close: [['結案', 'close']] }[k.stage.key] || []).map(([t, d]) => h('a.btn.sm.pri.w', { href: '#/cases/' + k.id + '?do=' + d }, t)), onRow: (k) => (location.hash = '#/cases/' + k.id), numCols: [5, 6],
      head: ['案號', '客戶 / 地址', '案件 / 報價', '階段', '下次施工', '應收', '未收'],
      cells: (k) => [{ c: k.case_no, cls: '.nowrap' }, [h('b', k.customer_name), h('div.small.muted.addr1', { title: k.address }, k.address)], [k.title || '—', h('div.small.muted', [k.service_type, k.latest_quote ? (k.service_type ? ' ・ ' : '') + k.latest_quote.quote_no + ' v' + k.latest_quote.version_no : ''])], stageChip(k.stage), { c: sched(k, '—'), cls: '.small' },
        { c: k.receivable ? money(k.receivable) : '—', cls: '.nowrap' }, { c: k.outstanding > 0 ? h('b', money(k.outstanding)) : '—', cls: '.nowrap' }],
      card: (k) => ({ top: k.case_no, badge: stageChip(k.stage), title: k.customer_name, sub: k.address,
        lines: h('div.rc-line', h('span', k.title || '（未命名案件）'), k.service_type ? chip(k.service_type, 'info') : null),
        metaCols: 2, meta: [['報價號碼', k.latest_quote ? [k.latest_quote.quote_no + ' v' + k.latest_quote.version_no, h('div.small.muted', k.latest_quote.total_cached != null ? money(k.latest_quote.total_cached) : '尚未計算')] : '尚未報價'], ['施工日期', sched(k, '尚未排程')], ['應收', k.receivable ? money(k.receivable) : '—'], ['未收', k.outstanding > 0 ? h('b', money(k.outstanding)) : '—']] }) }));
  }
  root.append(h('div.topbar', h('h1', '案件與報價'), h('div.grow'), h('a.btn.pri.w', { href: '#/cases/new' }, '＋ 新增案件報價')), ctl, chipBox, h('div.card', box));
  await load();
}
