import { get } from '../api.js';
import { chip, chipBar, empty, h, money, respList, stageChip } from '../ui.js';

export default async function (root) {
  const [d, rp] = await Promise.all([get('/api/receivables'), get('/api/reports/summary?months=1').catch(() => null)]);
  const mon = rp && rp.months && rp.months.length ? rp.months[rp.months.length - 1] : null;
  const pick = (v) => { root.querySelector('#pay-out').classList.toggle('hide-m', v !== 'out'); root.querySelector('#pay-recent').classList.toggle('hide-m', v !== 'recent'); };
  root.append(h('div.topbar', h('h1', '收款')),
    h('div.grid3', { style: 'margin-bottom:14px' }, mon ? h('div.card.kpi', { style: 'margin:0' }, h('div.n', money(mon.collected)), h('div.l', mon.month + ' 實收（已扣退款）')) : null, h('div.card.kpi', { style: 'margin:0' }, h('div.n', money(d.total_outstanding)), h('div.l', '未收款合計')), h('div.card.kpi', { style: 'margin:0' }, h('div.n', d.outstanding.filter(x => x.outstanding > 0).length), h('div.l', '有未收款的案件'))),
    h('div.blk-m', chipBar([['out', '未收款案件'], ['recent', '最近收款']], 'out', pick)),
    h('div.card#pay-out', h('header', h('h2', '未收款 / 待處理')), respList({ rows: d.outstanding, none: '目前沒有未收款', onRow: (k) => (location.hash = '#/cases/' + k.id), numCols: [3, 4, 5],
      head: ['案件', '客戶', '階段', '應收', '已收', '未收', '最近收款'],
      cells: (k) => [[k.case_no, h('div.small.muted', k.title)], k.customer_name, stageChip(k.stage), money(k.receivable), money(k.paid), [h('b', { style: k.outstanding < 0 ? 'color:var(--bad)' : '' }, money(k.outstanding)), k.outstanding < 0 ? h('div.small', '多收') : null], { c: k.last_paid_at || '—', cls: '.muted' }],
      card: (k) => ({ top: k.case_no, badge: stageChip(k.stage), title: k.customer_name, sub: k.title,
        meta: [['應收', money(k.receivable)], ['已收', money(k.paid)], ['未收', [h('b', { style: k.outstanding < 0 ? 'color:var(--bad)' : '' }, money(k.outstanding)), k.outstanding < 0 ? ' 多收' : null]], ['最近收款', k.last_paid_at || '—']] }) })),
    h('div.card.hide-m#pay-recent', h('header', h('h2', '最近收款紀錄')), respList({ rows: d.recent, none: '尚無收款紀錄', numCols: [4],
      cells: (p) => [{ c: [p.paid_at, p.voided ? h('div.small', chip('已作廢', 'mute')) : null], cls: '.nowrap' }, p.customer_name, h('a', { href: '#/cases/' + p.case_id }, p.case_no), { deposit: '訂金', final: '尾款', refund: '退款' }[p.kind], h('span', { style: p.voided ? 'opacity:.5;text-decoration:line-through' : '' }, (p.kind === 'refund' ? '-' : '') + money(p.amount)), { c: p.method, cls: '.muted' }, { c: p.note, cls: '.muted.small' }],
      card: (p) => ({ top: p.paid_at + (p.voided ? '（已作廢）' : ''), badge: h('b', { style: p.voided ? 'opacity:.5;text-decoration:line-through' : '' }, (p.kind === 'refund' ? '-' : '') + money(p.amount)), title: p.customer_name,
        sub: [h('a', { href: '#/cases/' + p.case_id }, p.case_no), ' ・ ', { deposit: '訂金', final: '尾款', refund: '退款' }[p.kind], p.method ? ' ・ ' + p.method : ''], lines: p.note ? h('div.rc-line.muted.small', p.note) : null }) })));
}
