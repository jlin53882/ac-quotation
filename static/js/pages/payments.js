import { get } from '../api.js';
import { chip, empty, h, money, stageChip } from '../ui.js';

export default async function (root) {
  const d = await get('/api/receivables');
  root.append(h('div.topbar', h('h1', '收款')),
    h('div.grid3', { style: 'margin-bottom:14px' }, h('div.card.kpi', { style: 'margin:0' }, h('div.n', money(d.total_outstanding)), h('div.l', '未收款合計')), h('div.card.kpi', { style: 'margin:0' }, h('div.n', d.outstanding.filter(x => x.outstanding > 0).length), h('div.l', '有未收款的案件'))),
    h('div.card', h('header', h('h2', '未收款 / 待處理')), d.outstanding.length ? h('table.t.stack', h('thead', h('tr', ['案件', '客戶', '階段', '應收', '已收', '未收', '最近收款'].map((t, i) => h('th' + (i >= 3 && i <= 5 ? '.num' : ''), t)))),
      h('tbody', d.outstanding.map(k => h('tr.click', { onclick: () => (location.hash = '#/cases/' + k.id) }, h('td', k.case_no, h('div.small.muted', k.title)), h('td', k.customer_name), h('td', stageChip(k.stage)), h('td.num', money(k.receivable)), h('td.num', money(k.paid)),
        h('td.num', h('b', { style: k.outstanding < 0 ? 'color:var(--bad)' : '' }, money(k.outstanding)), k.outstanding < 0 ? h('div.small', '多收') : null), h('td.muted', k.last_paid_at || '—'))))) : empty('目前沒有未收款')),
    h('div.card', h('header', h('h2', '最近收款紀錄')), d.recent.length ? h('table.t', h('tbody', d.recent.map(p => h('tr', { style: p.voided ? 'opacity:.5;text-decoration:line-through' : '' }, h('td.nowrap', p.paid_at), h('td', p.customer_name), h('td', h('a', { href: '#/cases/' + p.case_id }, p.case_no)),
      h('td', { deposit: '訂金', final: '尾款', refund: '退款' }[p.kind]), h('td.num', (p.kind === 'refund' ? '-' : '') + money(p.amount)), h('td.muted', p.method), h('td.muted.small', p.note))))) : empty('尚無收款紀錄')));
}
