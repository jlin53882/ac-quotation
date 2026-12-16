import { get } from '../api.js';
import { chip, empty, h, money, respList, woChip, stageChip } from '../ui.js';
const todayLabel = () => new Date().toLocaleDateString('zh-TW', { year: 'numeric', month: 'long', day: 'numeric', weekday: 'long' });

const goCase = (id) => (location.hash = '#/cases/' + id);
const woTable = (rows, none) => respList({ rows, none, onRow: (w) => goCase(w.case_id),
  cells: (w) => [{ c: (w.scheduled_date || '').slice(5) + ' ' + (w.scheduled_time || ''), cls: '.nowrap' }, [h('b', w.customer_name), h('div.small.muted', w.address)], w.title || w.case_no, w.tech_name || h('span.muted', '未指派'), [woChip(w.status), !w.materials_ready ? chip(' 材料未備', 'warn') : null]],
  card: (w) => ({ top: ((w.scheduled_date || '').slice(5) + ' ' + (w.scheduled_time || '')).trim() || '未排程', badge: woChip(w.status), title: w.customer_name, sub: w.address,
    meta: [['案件', w.title || w.case_no], ['技師', w.tech_name || '未指派']], foot: !w.materials_ready ? h('div.rc-line', chip('材料未備', 'warn')) : null }) });

// 手機：未來 7 天的日期格（有工單的日子標圓點與數量）
// 日期格範圍與 API 的「未來 7 天」一致：明天～第 7 天
const weekStrip = (rows) => {
  const days = [...Array(7)].map((_, i) => { const d = new Date(); d.setDate(d.getDate() + i + 1); const k = d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0') + '-' + String(d.getDate()).padStart(2, '0'); return [k, d]; });
  return h('div.days.blk-m', days.map(([k, d], i) => { const n = rows.filter(w => w.scheduled_date === k).length;
    return h('a', { href: '#/schedule' }, h('span', '日一二三四五六'[d.getDay()]), h('b', d.getDate()), h('i', n ? '●' + (n > 1 ? n : '') : '')); }));
};

export default async function (root, ctx) {
  const d = await get('/api/dashboard');
  const kpi = (n, l, href, kind) => h('a.card.kpi', { href, style: 'text-decoration:none;color:inherit;margin:0' }, h('div.n' + (kind ? '' : ''), n), h('div.l', l));
  root.append(
    h('div.topbar', h('div', h('h1', '總覽'), h('div.small.muted.blk-m', todayLabel())), h('div.grow'), h('a.btn.pri.w', { href: '#/cases/new' }, '＋ 新增案件報價')),
    h('div.grid4', { style: 'margin-bottom:14px' },
      kpi(d.today.length, '今日施工', '#/schedule'), kpi(d.awaiting_reply.length, '待客戶回覆的報價', '#/cases'),
      kpi(d.to_schedule.length, '已接受・待排程', '#/schedule'), kpi(money(d.outstanding_total), '未收款合計', '#/payments')),
    d.overdue.length ? h('div.banner.bad', `有 ${d.overdue.length} 張工單已超過排定日期仍未開工，請確認。`) : null,
    h('div.card', h('header', h('h2', '今日施工'), h('a', { href: '#/schedule' }, '看完整排程')), woTable(d.today, '今天沒有排定的施工')),
    h('div.card', h('header', h('h2', '未來 7 天'), h('a', { href: '#/schedule' }, '完整月曆')), weekStrip(d.week), woTable(d.week, '未來 7 天沒有排程')),
    h('div.card.blk-m', h('header', h('h2', '待辦事項')),
      [['待客戶回覆的報價', d.awaiting_reply.length + ' 件', '#/cases'], ['已接受・待排程', d.to_schedule.length + ' 件', '#/schedule'], ['未收款合計', money(d.outstanding_total), '#/payments'], ['待回訪地址', d.followups.length >= 10 ? '10 筆以上' : d.followups.length + ' 筆', '#/reports']]
        .map(([t, v, href]) => h('a.todo', { href }, h('span', t), h('i', v + ' ›')))),
    h('div.grid2',
      h('div.card', h('header', h('h2', '待客戶回覆')),
        respList({ rows: d.awaiting_reply, none: '沒有待回覆的報價', onRow: (k) => goCase(k.id),
          cells: (k) => [[h('b', k.customer_name), h('div.small.muted', k.title || k.case_no)], { c: money(k.quote && k.quote.total_cached), cls: '.num' },
            [k.days_waiting >= 3 ? chip('已等 ' + k.days_waiting + ' 天', 'warn') : h('span.muted.small', k.days_waiting + ' 天'), k.quote && k.quote.valid_until ? h('div.small.muted', '有效至 ' + k.quote.valid_until) : null]],
          card: (k) => ({ top: k.title || k.case_no, badge: k.days_waiting >= 3 ? chip('已等 ' + k.days_waiting + ' 天', 'warn') : h('span.muted.small', k.days_waiting + ' 天'), title: k.customer_name,
            meta: [['報價金額', money(k.quote && k.quote.total_cached)], ['有效至', (k.quote && k.quote.valid_until) || '—']] }) })),
      h('div.card', h('header', h('h2', '回訪提醒'), h('a', { href: '#/reports' }, '更多')),
        respList({ rows: d.followups, none: '目前沒有需要回訪的客戶', onRow: (f) => (location.hash = '#/equipment/' + f.address_id),
          cells: (f) => [[h('b', f.customer_name), h('div.small.muted', f.address)], { c: f.months_since + ' 個月前服務', cls: '.nowrap' }],
          card: (f) => ({ title: f.customer_name, sub: f.address, meta: [['上次服務', f.months_since + ' 個月前']] }) }))),
    d.outstanding_cases.length ? h('div.card', h('header', h('h2', '未收款案件'), h('a', { href: '#/payments' }, '收款管理')),
      respList({ rows: d.outstanding_cases, onRow: (k) => goCase(k.id), numCols: [2, 3, 4],
        cells: (k) => [k.case_no, k.title, money(k.receivable), '已收 ' + money(k.paid), h('b', money(k.outstanding))],
        card: (k) => ({ top: k.case_no, title: k.title || k.case_no, meta: [['應收', money(k.receivable)], ['已收', money(k.paid)], ['未收', h('b', money(k.outstanding))]] }) })) : null);
}
