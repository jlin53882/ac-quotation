import { get } from '../api.js';
import { chip, empty, h, money, woChip, stageChip } from '../ui.js';

const woRow = (w) => h('tr.click', { onclick: () => (location.hash = '#/cases/' + w.case_id) },
  h('td.nowrap', (w.scheduled_date || '').slice(5) + ' ' + (w.scheduled_time || '')), h('td', h('b', w.customer_name), h('div.small.muted', w.address)),
  h('td', w.title || w.case_no), h('td', w.tech_name || h('span.muted', '未指派')), h('td', woChip(w.status), !w.materials_ready ? chip(' 材料未備', 'warn') : null));

const woTable = (rows, none) => rows.length ? h('table.t', h('tbody', rows.map(woRow))) : empty(none);

export default async function (root, ctx) {
  const d = await get('/api/dashboard');
  const kpi = (n, l, href, kind) => h('a.card.kpi', { href, style: 'text-decoration:none;color:inherit;margin:0' }, h('div.n' + (kind ? '' : ''), n), h('div.l', l));
  root.append(
    h('div.topbar', h('h1', '總覽'), h('div.grow'), h('a.btn.pri.w', { href: '#/cases/new' }, '＋ 新增案件報價')),
    h('div.grid4', { style: 'margin-bottom:14px' },
      kpi(d.today.length, '今日施工', '#/schedule'), kpi(d.awaiting_reply.length, '待客戶回覆的報價', '#/cases'),
      kpi(d.to_schedule.length, '已接受・待排程', '#/schedule'), kpi(money(d.outstanding_total), '未收款合計', '#/payments')),
    d.overdue.length ? h('div.banner.bad', `有 ${d.overdue.length} 張工單已超過排定日期仍未開工，請確認。`) : null,
    h('div.card', h('header', h('h2', '今日施工'), h('a', { href: '#/schedule' }, '看完整排程')), woTable(d.today, '今天沒有排定的施工')),
    h('div.card', h('header', h('h2', '未來 7 天')), woTable(d.week, '未來 7 天沒有排程')),
    h('div.grid2',
      h('div.card', h('header', h('h2', '待客戶回覆')),
        d.awaiting_reply.length ? h('table.t', h('tbody', d.awaiting_reply.map(k => h('tr.click', { onclick: () => (location.hash = '#/cases/' + k.id) },
          h('td', h('b', k.customer_name), h('div.small.muted', k.title || k.case_no)),
          h('td.num', money(k.quote && k.quote.total_cached)),
          h('td', k.days_waiting >= 3 ? chip('已等 ' + k.days_waiting + ' 天', 'warn') : h('span.muted.small', k.days_waiting + ' 天'),
            k.quote && k.quote.valid_until ? h('div.small.muted', '有效至 ' + k.quote.valid_until) : null))))) : empty('沒有待回覆的報價')),
      h('div.card', h('header', h('h2', '回訪提醒'), h('a', { href: '#/reports' }, '更多')),
        d.followups.length ? h('table.t', h('tbody', d.followups.map(f => h('tr.click', { onclick: () => (location.hash = '#/equipment/' + f.address_id) },
          h('td', h('b', f.customer_name), h('div.small.muted', f.address)), h('td.nowrap', f.months_since + ' 個月前服務'))))) : empty('目前沒有需要回訪的客戶'))),
    d.outstanding_cases.length ? h('div.card', h('header', h('h2', '未收款案件'), h('a', { href: '#/payments' }, '收款管理')),
      h('table.t', h('tbody', d.outstanding_cases.map(k => h('tr.click', { onclick: () => (location.hash = '#/cases/' + k.id) },
        h('td', k.case_no), h('td', k.title), h('td.num', money(k.receivable)), h('td.num', '已收 ' + money(k.paid)), h('td.num', h('b', money(k.outstanding)))))))) : null);
}
