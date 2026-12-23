// 列印 / 另存 PDF：報價單（取發出時的快照，不含成本與內部備註）與完工報告（只含被選取的照片）
import { get } from '../api.js';
import { h, money, num, day, sel } from '../ui.js';
import { imgUrl } from '../photos.js';

export default async function (root, ctx) {
  const isReport = ctx.hash.startsWith('print/report');
  const id = Number(ctx.params[0]);
  const s = isReport ? null : await get(`/api/quote-versions/${id}/snapshot`);
  const caseId = isReport ? null : s.case_id ?? (await get(`/api/quote-versions/${id}`)).case.id;
  const returnHref = isReport ? '#/wo/' + id : '#/cases/' + caseId;
  const printLayout = isReport ? h('label.row', '列印版面', sel('report_print_layout', [['compact', '緊湊列印（節省紙張）'], ['original', '依編輯排數列印']], 'compact', {
    onchange: e => root.querySelector('.report-doc')?.classList.toggle('report-print-compact', e.target.value === 'compact')
  })) : null;
  root.append(h('div.topbar.noprint', h('h1', isReport ? '完工報告預覽' : '報價單預覽'), h('div.grow'), printLayout, h('button.btn.pri', { onclick: () => window.print() }, '列印 / 另存 PDF'), h('a.btn', { href: returnHref }, '返回')));
  if (isReport) return report(root, id);
  const co = s.company || {};
  const mode = { exclusive: '未稅（另加營業稅）', inclusive: '含稅', exempt: '免稅' }[s.tax_mode];
  root.append(h('div.doc',
    s.state && s.state !== 'issued' ? h('div.banner.warn.noprint', '注意：此版本目前狀態為「' + ({ superseded: '已被新版取代', withdrawn: '已撤回', expired: '已逾期', accepted: '客戶已接受', rejected: '客戶拒絕' }[s.state] || s.state) + '」') : null,
    h('h1', co.company_name || '報價單'), h('div.small.muted', { style: 'text-align:center' }, [co.company_phone, co.company_address, co.company_tax_id ? '統編 ' + co.company_tax_id : ''].filter(Boolean).join(' ・ ')),
    h('h2', { style: 'text-align:center;margin:14px 0' }, '報 價 單'),
    h('div.grid2', h('dl.kv', h('dt', '報價單號'), h('dd', s.quote_no + ' v' + s.version_no), h('dt', '日期'), h('dd', day(s.issued_at)), h('dt', '有效至'), h('dd', s.valid_until)),
      h('dl.kv', h('dt', '客戶'), h('dd', s.customer.name), h('dt', '電話'), h('dd', s.customer.phone || '—'), h('dt', '施工地址'), h('dd', s.address?.address || '—'))),
    s.case_title ? h('p', h('b', '案件：'), s.case_title) : null,
    h('table.t', h('thead', h('tr', ['#', '項目', '數量', '單價', '金額'].map((t, i) => h('th' + (i >= 2 ? '.num' : ''), t)))),
      h('tbody', s.lines.map((l, i) => h('tr', h('td', i + 1), h('td', l.name, l.description ? h('div.small.muted', l.description) : null, l.price_state === 'free' ? h('div.small', '（免費' + (l.state_reason ? '：' + l.state_reason : '') + '）') : null, l.price_state === 'included' ? h('div.small', '（包含於其他項目）') : null),
        h('td.num', l.qty + ' ' + l.unit), h('td.num', l.unit_price == null ? '—' : num(l.unit_price)), h('td.num', l.price_state === 'free' ? '免費' : l.price_state === 'included' ? '已含' : num(l.amount)))))),
    h('div.totals', { style: 'margin-top:12px' }, h('div', h('span', s.tax_mode === 'inclusive' ? '未稅金額' : '小計'), h('span', money(s.tax_mode === 'inclusive' ? s.totals.net : s.totals.subtotal))), h('div', h('span', '營業稅'), h('span', money(s.totals.tax))), h('div.grand', h('span', '總計'), h('span', money(s.totals.total)))),
    h('p.small.muted', '稅別：' + mode),
    s.payment_terms ? h('p', h('b', '付款條件：'), s.payment_terms) : null, s.warranty_text ? h('p', h('b', '保固：'), s.warranty_text) : null, s.customer_note ? h('p', h('b', '備註：'), s.customer_note) : null,
    h('div.grid2', { style: 'margin-top:40px' }, h('div', '客戶簽認：＿＿＿＿＿＿＿＿＿＿'), h('div', '日期：＿＿＿＿＿＿＿＿＿＿'))));
}

async function report(root, id) {
  const r = await get(`/api/workorders/${id}/report-view`);
  const co = r.company || {};
  root.append(h('div.doc.report-doc.report-print-compact', co.company_name ? h('h1', co.company_name) : null, h('h2.report-title', { style: 'text-align:center;margin:10px 0' }, '施 工 完 工 報 告'),
    h('dl.kv', h('dt', '客戶'), h('dd', r.customer.name), h('dt', '地址'), h('dd', r.address), h('dt', '工單'), h('dd', r.wo_no + (r.title ? ' ・ ' + r.title : '')), h('dt', '完工日期'), h('dd', day(r.completed_at)), h('dt', '施工人員'), h('dd', r.tech_name || '—')),
    h('h3', { style: 'margin:14px 0 6px' }, '施工內容'),
    h('table.t', h('tbody', r.items.map(i => h('tr', h('td', i.done ? '✓' : '○'), h('td', i.name, i.units.length ? h('div.small.muted', i.units.map(u => (u.location || '') + ' ' + (u.brand || '') + (u.model || '')).join('、')) : null), h('td.num', i.qty + ' ' + i.unit))))),
    r.summary ? [h('h3', { style: 'margin:14px 0 6px' }, '完工說明'), h('p', { style: 'white-space:pre-wrap' }, r.summary)] : null,
    r.advice ? [h('h3', { style: 'margin:14px 0 6px' }, '後續建議'), h('p', { style: 'white-space:pre-wrap' }, r.advice)] : null,
    r.photos.length ? reportPhotos(r.photos) : null,
    r.money ? h('p.report-paid', h('b', '費用：已收'), h('strong', money(r.money.paid))) : null,
    r.show_signature ? h('div.grid2.report-signature', { style: 'margin-top:40px' }, h('div', '客戶簽收：＿＿＿＿＿＿＿＿＿＿'), h('div', '日期：＿＿＿＿＿＿＿＿＿＿')) : null));
}

function reportPhotos(photos) {
  if (photos.some(photo => photo.row_no != null)) {
    const rows = new Map();
    for (const photo of photos) {
      if (!rows.has(photo.row_no)) rows.set(photo.row_no, []);
      rows.get(photo.row_no).push(photo);
    }
    return h('section.report-photos', h('h3', '施工照片'), h('div.report-custom-rows', [...rows.values()].map(row =>
      h('div.report-custom-row', { style: `--cols:${row.length}` }, row.map(photo =>
        h('figure', h('img', { src: imgUrl(photo.attachment_id, false), alt: photo.caption || photo.category }),
          h('figcaption', h('b', photo.category || '其他'), photo.caption ? h('div', photo.caption) : null)))))));
  }
  const groups = new Map();
  for (const photo of photos) {
    const category = photo.category || '其他';
    if (!groups.has(category)) groups.set(category, []);
    groups.get(category).push(photo);
  }
  const categories = [...new Set(['施工前', '施工中', '施工後', ...groups.keys()])].filter(category => groups.has(category));
  return h('section.report-photos', h('h3', '施工照片'), h('div.report-photo-groups', categories.map(category =>
    h('section.report-photo-group', h('h4', category), h('div.report-photo-grid', groups.get(category).map(photo =>
      h('figure', h('img', { src: imgUrl(photo.attachment_id, false), alt: photo.caption || category }),
        photo.caption ? h('figcaption', photo.caption) : null)))))));
}
