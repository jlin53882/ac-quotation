import { get } from '../api.js';
import { empty, h, money, day } from '../ui.js';

export default async function (root) {
  const d = await get('/api/reports/summary?months=6');
  const max = Math.max(1, ...d.months.map(m => Math.max(m.accepted_amount, m.collected)));
  const bar = (v, color) => h('div', { style: `height:10px;background:${color};width:${Math.round(v / max * 100)}%;border-radius:3px;min-width:${v ? 2 : 0}px` });
  root.append(h('div.topbar', h('h1', '報表與提醒')),
    h('div.card', h('header', h('h2', '近 6 個月')), h('table.t.stack', h('thead', h('tr', ['月份', '發出報價', '客戶接受', '成交率', '接受金額', '實收', '完工工單'].map((t, i) => h('th' + (i >= 4 && i <= 5 ? '.num' : ''), t)))),
      h('tbody', d.months.map(m => h('tr', h('td', m.month), h('td', m.issued_count + ' 張'), h('td', m.accepted_count + ' 張'), h('td', m.conversion == null ? '—' : Math.round(m.conversion * 100) + '%'),
        h('td.num', money(m.accepted_amount), bar(m.accepted_amount, 'var(--pri)')), h('td.num', money(m.collected), bar(m.collected, 'var(--ok)')), h('td', m.completed_workorders)))))),
    h('div.small.muted', { style: 'margin:-6px 0 14px' }, '成交率＝當月客戶接受的報價數 ÷ 當月首次發出的報價數（不同月份的報價可能互相錯位，僅供參考）。'),
    h('div.card', h('header', h('h2', '服務類型貢獻（已接受金額）')), d.by_service_type.length ? h('table.t', h('tbody', d.by_service_type.map(t => h('tr', h('td', t.service_type), h('td', t.n + ' 件'), h('td.num', money(t.amount)))))) : empty('尚無資料')),
    h('div.card', h('header', h('h2', '回訪提醒'), h('span.muted.small', '距離上次服務超過設定月數、且目前沒有進行中案件')), d.followups.length ? h('table.t', h('thead', h('tr', ['客戶', '地址', '電話', '上次服務'].map(t => h('th', t)))),
      h('tbody', d.followups.map(f => h('tr.click', { onclick: () => (location.hash = '#/equipment/' + f.address_id) }, h('td', h('b', f.customer_name)), h('td', f.address), h('td', f.phone || '—'), h('td', day(f.last_service) + `（${f.months_since} 個月前）`))))) : empty('沒有需要回訪的客戶')));
}
