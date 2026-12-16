import { get } from '../api.js';
import { chipBar, empty, h, money, day, phoneLink, respList } from '../ui.js';

const RANGES = [['1', '本月'], ['last', '上月'], ['3', '近 3 個月'], ['6', '近 6 個月'], ['ytd', '今年'], ['12', '近 12 個月']];
export default async function (root, ctx) {
  const key = RANGES.some(([k]) => k === ctx.query.get('m')) ? ctx.query.get('m') : '6';
  const nowM = new Date().getMonth() + 1;
  const fetchN = key === 'last' ? 2 : key === 'ytd' ? nowM : Number(key);
  const d = await get('/api/reports/summary?months=' + fetchN);
  const months = d.months.length;   // 區間內的月份數（月份由舊到新）
  if (key === 'last') d.months = d.months.slice(0, -1);
  const sum = (f) => d.months.reduce((n, m) => n + (f(m) || 0), 0);
  const max = Math.max(1, ...d.months.map(m => Math.max(Math.abs(m.accepted_amount), Math.abs(m.collected))));
  const bar = (v, color) => h('div', { style: `height:10px;background:${v < 0 ? '#e5a3a3' : color};width:${Math.round(Math.abs(v) / max * 100)}%;border-radius:3px;min-width:${v ? 2 : 0}px` });
  const maxC = Math.max(1, ...d.months.map(m => Math.abs(m.collected)));   // 實收是扣掉退款的淨額，可能為 0 或負數
  const chart = h('div.card.blk-m', h('header', h('h2', '每月實收')), h('div.bars', d.months.map(m => h('div' + (m.collected < 0 ? '.neg' : ''), { title: m.month + ' ' + money(m.collected), style: `height:${m.collected ? Math.max(4, Math.round(Math.abs(m.collected) / maxC * 100)) : 0}%` }))),
    h('div.bars-l', d.months.map(m => h('span', m.month.slice(5) + '月'))));
  root.append(h('div.topbar', h('h1', '報表與提醒')),
    chipBar(RANGES, key, (v) => { location.hash = '#/reports?m=' + v; }),
    h('div.grid3', { style: 'margin-bottom:14px' }, [['實收（已扣退款）', money(sum(m => m.collected))], ['接受金額', money(sum(m => m.accepted_amount))], ['完工工單', sum(m => m.completed_workorders) + ' 張']].map(([l, v]) => h('div.card.kpi', { style: 'margin:0' }, h('div.n', v), h('div.l', l)))), chart,
    h('div.card', h('header', h('h2', RANGES.find(([k]) => k === key)[1] + '（逐月）')), respList({ rows: d.months, numCols: [4, 5],
      head: ['月份', '發出報價', '客戶接受', '成交率', '接受金額', '實收', '完工工單'],
      cells: (m) => [m.month, m.issued_count + ' 張', m.accepted_count + ' 張', m.conversion == null ? '—' : Math.round(m.conversion * 100) + '%', [money(m.accepted_amount), bar(m.accepted_amount, 'var(--pri)')], [money(m.collected), bar(m.collected, 'var(--ok)')], m.completed_workorders],
      card: (m) => ({ title: m.month, meta: [['發出報價', m.issued_count + ' 張'], ['客戶接受', m.accepted_count + ' 張'], ['成交率', m.conversion == null ? '—' : Math.round(m.conversion * 100) + '%'], ['完工工單', m.completed_workorders]],
        lines: [h('div.rc-line', h('span.muted.small', '接受金額 '), h('b', money(m.accepted_amount))), bar(m.accepted_amount, 'var(--pri)'), h('div.rc-line', h('span.muted.small', '實收 '), h('b', money(m.collected))), bar(m.collected, 'var(--ok)')] }) })),
    h('div.small.muted', { style: 'margin:-6px 0 14px' }, '成交率＝當月客戶接受的報價數 ÷ 當月首次發出的報價數（不同月份的報價可能互相錯位，僅供參考）。'),
    h('div.card', h('header', h('h2', '服務類型貢獻（已接受金額・全部期間）')), respList({ rows: d.by_service_type, none: '尚無資料', numCols: [2],
      cells: (t) => [t.service_type, t.n + ' 件', money(t.amount)], card: (t) => ({ title: t.service_type, meta: [['件數', t.n + ' 件'], ['已接受金額', money(t.amount)]] }) })),
    h('div.card', h('header', h('h2', '回訪提醒'), h('span.muted.small', '距離上次服務超過設定月數、且目前沒有進行中案件')), respList({ rows: d.followups, none: '沒有需要回訪的客戶', onRow: (f) => (location.hash = '#/equipment/' + f.address_id),
      head: ['客戶', '地址', '電話', '上次服務'],
      cells: (f) => [h('b', f.customer_name), f.address, f.phone || '—', day(f.last_service) + `（${f.months_since} 個月前）`],
      card: (f) => ({ title: f.customer_name, sub: f.address, meta: [['電話', f.phone ? phoneLink(f.phone, { stop: true }) : '—'], ['上次服務', day(f.last_service) + `（${f.months_since} 個月前）`]] }) })));
}
