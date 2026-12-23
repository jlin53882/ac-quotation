import { ApiError, download, get, patch, post, uuid } from '../api.js';
import { chip, confirmBox, dialog, dt, empty, fail, field, h, inp, money, num, sel, stageChip, STAGE, respList, todayStr, toast, val, vChip, woChip, day, phoneLink, navButtons, foldBlock, overflowMenu, SOURCES, nextBanner, progressBar } from '../ui.js';
import { imgUrl, photoGrid, uploadDialog } from '../photos.js';
import { completeWorkOrder } from './workorder.js';
import { addressUnits, editWorkOrderUnits, workOrderUnitPicker } from '../workorder-units.js';

const STEPS = [['quoting', '報價'], ['awaiting', '客戶回覆'], ['to_schedule', '排程'], ['in_progress', '施工'], ['awaiting_payment', '收款'], ['closed', '結案']];
const ORDER = ['quoting', 'awaiting', 'rejected', 'to_schedule', 'scheduled', 'in_progress', 'awaiting_payment', 'ready_to_close', 'closed'];
const stepIdx = (k) => ({ quoting: 0, awaiting: 1, rejected: 1, to_schedule: 2, scheduled: 2, in_progress: 3, awaiting_payment: 4, ready_to_close: 4, closed: 5, cancelled: -1 }[k]);

export default async function (root, ctx) {
  const id = Number(ctx.params[0]);
  const settings = await get('/api/settings');
  const cats = settings.photo_categories.split(',').filter(Boolean);
  const box = h('div');
  root.append(box);
  const reload = async () => { const k = await get('/api/cases/' + id); if (ctx.alive()) draw(k); };

  function draw(k) {
    const open = k.status === 'open';
    const si = stepIdx(k.stage.key);
    const base = k.quotes.find(q => q.kind === 'base');
    const baseAccepted = base && base.versions.some(v => v.state === 'accepted');
    box.replaceChildren(
      h('div.topbar', h('div', h('div.crumbs', h('a', { href: '#/cases' }, '案件與報價'), ' › ', k.case_no),
        h('h1', k.title || '（未命名案件）', ' ', stageChip(k.stage), k.service_type ? chip(' ' + k.service_type, 'info') : null)), h('div.grow'),
        open ? h('button.hide-m.btn.w', { onclick: () => editCase(k) }, '編輯案件') : h('button.hide-m.btn.w', { onclick: async () => { try { await post(`/api/cases/${id}/reopen`); reload(); } catch (e) { fail(e); } } }, '重新開啟'),
        open && k.stage.key === 'ready_to_close' ? h('button.hide-m.btn.pri.w', { onclick: () => closeCase(k) }, '結案') : null,
        open && !['ready_to_close'].includes(k.stage.key) ? h('button.hide-m.btn.w', { onclick: () => closeCase(k) }, '結案…') : null,
        open ? h('button.hide-m.btn.danger.w', { onclick: () => cancelCase(k) }, '取消案件') : null, k.stage.key === 'cancelled' && open ? null : actionMenu(k, open)),
      h('div.steps', STEPS.map(([key, t], i) => h('span.s' + (si === i ? '.now' : si > i ? '.done' : ''), (si > i ? '✓ ' : '') + t))),
      open && k.allocation.some(a => a.remaining > 0) ? h('div.blk-m.w', { style: 'margin-bottom:10px' }, h('button.btn.g.w100', { type: 'button', onclick: () => woDialog(k) }, '＋ 建立工單')) : null,
      k.stage.key === 'cancelled' ? h('div.banner.bad', '此案件已取消。原因：' + (k.cancel_reason || '—')) : null,
      h('div.case-grid', h('div.case-side',
      nextHint(k),
      k.money.receivable > 0 ? h('div.card.pay-card', h('header', h('h2', '款項')), progressBar(k.money.paid, k.money.receivable)) : null,
        h('div.card', h('header', h('h2', '客戶與地點')), h('dl.kv', h('dt', '客戶'), h('dd', h('a', { href: '#/customers/' + k.customer.id }, k.customer.name)),
          h('dt', '電話'), h('dd', k.customer.phone ? phoneLink(k.customer.phone) : '—'), h('dt', '地址'), h('dd', h('a', { href: '#/equipment/' + k.address.id }, k.address.address)),
          h('dt', '備註'), h('dd', k.address.access_note || '—'), h('dt', '來源'), h('dd', k.source || '—')), h('div.blk-m', { style: 'margin-top:10px' }, navButtons(k.address.address, k.customer.phone))),
        h('div.card', h('header', h('h2', '需求說明')), h('p', { style: 'white-space:pre-wrap;margin:0' }, k.description || '—'), k.internal_note ? h('p.muted.small', '內部：' + k.internal_note) : null)),
      h('div.case-main', quotesSection(k, open, base, baseAccepted), fold('工單 / 施工', k.work_orders.length, workSection(k, open)), fold('收款', k.payments.length, paySection(k, open)), fold('案件照片 / 附件', (k.photos || []).length, photoSection(k, open)),
      timelineCard(k))));
    const doq = ctx.query.get('do');   // 從列表列操作帶進來：直接開對應視窗（仍走原本的對話框與驗證）
    if (doq && ctx.user.role !== 'viewer' && k.status === 'open') {
      ctx.query.delete('do'); history.replaceState(null, '', '#/cases/' + id);
      const iss = k.quotes.flatMap(q => q.versions).filter(v => v.state === 'issued' || v.state === 'expired').pop();
      if (doq === 'pay' && k.money.outstanding > 0) payDialog(k, ''); else if (doq === 'close' && k.stage.key === 'ready_to_close') closeCase(k); else if (doq === 'wo' && k.allocation.some(a => a.remaining > 0)) woDialog(k); else if (doq === 'accept' && iss) decisionDialog(iss, 'accept');
    }
    const pv = ctx.query.get('pay');   // 從收款頁「登錄收款」選案件後帶進來
    if (pv) { ctx.query.delete('pay'); history.replaceState(null, '', '#/cases/' + id); if (ctx.user.role !== 'viewer' && k.status === 'open' && k.money.outstanding > 0) payDialog(k, ''); }
    const dv = ctx.query.get('deliver');
    if (dv) { ctx.query.delete('deliver'); history.replaceState(null, '', '#/cases/' + id); if (ctx.user.role !== 'viewer') deliverDialog(Number(dv)); }
  }

  // 手機：次要區塊預設收合，摘要列顯示數量；桌面：維持展開、不顯示摘要列
  // 次要區塊：用 class 控制收合（只有手機 CSS 會隱藏內容；桌面永遠展開，不需要監聽視窗縮放）
  const fold = foldBlock;
  // 手機：案件操作收進「⋯」選單（桌面仍是原本的按鈕列；確認視窗不變）
  function actionMenu(k, open) {
    const items = open ? [['編輯案件', () => editCase(k)], ...(k.stage.key === 'ready_to_close' ? [['結案', () => closeCase(k), 'pri']] : [['結案…', () => closeCase(k)]]), ['取消案件', () => cancelCase(k), 'danger']]
      : [['重新開啟', async () => { try { await post(`/api/cases/${id}/reopen`); reload(); } catch (e) { fail(e); } }]];
    return h('button.btn.show-m.w', { type: 'button', 'aria-haspopup': 'dialog', onclick: () => {
      const d = dialog({ title: '案件操作', body: h('div.menu', items.map(([t, fn, kind]) => h('button.btn' + (kind ? '.' + kind : ''), { type: 'button', onclick: () => { d.close(); fn(); } }, t))), actions: [] });
    } }, '⋯ 操作');
  }

  // 「下一步」：依階段只推薦一個最可能的動作；按鈕呼叫的都是本頁既有的對話框／流程，沒有新的狀態入口
  function nextHint(k) {
    if (k.status !== 'open') return null;
    const stage = k.stage.key, can = ctx.user.role !== 'viewer';
    const draft = k.quotes.flatMap(q => q.versions).filter(v => v.status === 'draft').pop();
    const issued = k.quotes.flatMap(q => q.versions).filter(v => v.state === 'issued' || v.state === 'expired').pop();
    const A = (label, onclick, kind) => can ? [{ label, onclick, kind }] : [];
    const m = {
      quoting: ['下一步：完成報價並發出', '發出後內容會凍結；要改只能建立新版本。', draft ? A('繼續編輯報價', () => { location.hash = '#/quote/' + draft.id; }, 'pri') : []],
      awaiting: ['下一步：記錄客戶的回覆', '口頭同意也可以記，要註明管道。', issued ? [...A('客戶接受', () => decisionDialog(issued, 'accept'), 'pri'), ...A('客戶拒絕', () => decisionDialog(issued, 'reject'))] : []],
      to_schedule: ['下一步：建立工單並排程', '客戶已接受報價。', k.allocation.some(a => a.remaining > 0) ? A('建立工單', () => woDialog(k), 'pri') : []],
      awaiting_payment: ['下一步：登錄收款', '施工完成；收齊後即可結案。' + (k.money.outstanding > 0 ? '　未收 ' + money(k.money.outstanding) : ''), A('登錄收款', () => payDialog(k, ''), 'pri')],
      ready_to_close: ['已收齊款項，可以結案', '', A('結案', () => closeCase(k), 'pri')],
      rejected: ['客戶已拒絕', '可建立新版本重新報價，或取消案件。', []],
    }[stage];
    return m ? nextBanner(m[0], m[1], m[2]) : null;
  }
  const FIELD = { service_type: '服務類型', title: '案件名稱', description: '說明', internal_note: '內部備註', address_id: '服務地址', customer_id: '客戶', name: '名稱', phone: '電話', mobile: '手機', email: '電子郵件', address: '地址', note: '備註', contact: '聯絡人', tax_id: '統編', brand: '品牌', model: '型號', location: '位置', status: '狀態' };
  const detailText = (t) => t.action === 'update' ? String(t.detail || '').split(',').map(f => FIELD[f] || f).join('、') : t.detail;
  function timelineCard(k) {
    const open = { v: false };
    const body = h('div', { style: 'max-height:320px;overflow:auto;display:none' }, respList({ rows: k.timeline, none: '尚無紀錄', cells: (t) => [{ c: dt(t.at), cls: '.nowrap.muted.small' }, { c: ACT[t.action] || t.action, cls: '.nowrap' }, { c: detailText(t), cls: '.muted.small' }],
      card: (t) => ({ top: dt(t.at), title: ACT[t.action] || t.action, sub: detailText(t) || null }) }));
    const btn = h('button.btn.sm.ghost', { onclick: () => { open.v = !open.v; body.style.display = open.v ? '' : 'none'; btn.textContent = open.v ? '收合' : '展開'; } }, '展開');
    return h('div.card', h('header', h('h2', `歷程（${k.timeline.length}）`), btn), body);
  }
  const ACT = { create: '建立案件', quote_create: '建立報價', quote_issue: '發出報價', quote_withdraw: '撤回報價', quote_new_version: '建立新版本', quote_save: '儲存報價', decision_accept: '客戶接受', decision_reject: '客戶拒絕', decision_revoke: '撤銷決定', workorder_create: '建立工單', workorder_update: '修改工單', workorder_in_progress: '開工', workorder_done: '完工', workorder_cancelled: '取消工單', payment_deposit: '收訂金', payment_final: '收尾款', payment_refund: '退款', payment_void: '作廢收款', close: '結案', cancel: '取消案件', reopen: '重新開啟', update: '修改案件', report_save: '儲存完工報告', quote_delete_draft: '刪除草稿' };

  // ---------- 報價 ----------
  function quotesSection(k, open, base, baseAccepted) {
    const sec = h('div.card', h('header', h('h2', '報價'),
      open && !base ? h('button.btn.pri.w', { onclick: async () => { try { const q = await post(`/api/cases/${id}/quotes`, { lines: [] }, { idem: uuid() }); location.hash = '#/quote/' + q.version_id; } catch (e) { fail(e); } } }, '＋ 建立報價') : null,
      open && baseAccepted ? h('button.btn.w', { onclick: () => addendumDialog(k) }, '＋ 追加報價（客戶接受後新增項目）') : null));
    if (!k.quotes.length) sec.append(empty('尚未建立報價'));
    k.quotes.forEach(q => {
      sec.append(h('div', { style: 'margin-bottom:14px' }, h('div.row', h('h3', q.quote_no), q.kind === 'addendum' ? chip('追加單：' + q.reason, 'info') : chip('主報價', 'mute')),
        q.versions.slice().reverse().map(v => versionBlock(k, q, v, open))));
    });
    return sec;
  }
  function versionBlock(k, q, v, open) {
    const t = v.totals, last = q.versions[q.versions.length - 1].id === v.id;
    const dec = v.decision;
    const body = h('div.card', { style: 'margin:8px 0;background:#fcfdfe' },
      h('div.row', h('b', 'v' + v.version_no), vChip(v.state), v.issued_at ? h('span.muted.small', '發出 ' + dt(v.issued_at)) : null, v.valid_until ? h('span.muted.small', '有效至 ' + v.valid_until) : null,
        h('div.grow', { style: 'flex:1' }), h('b.mono', money(v.status === 'draft' ? t.total : v.total_cached ?? t.total))),
      dec ? h('div.small', { style: 'margin:6px 0' }, dec.kind === 'accept' ? '✓ 客戶接受' : '✗ 客戶拒絕', dec.verbal ? '（口頭）' : '', ' ・', dec.channel || '—', ' ・發生於 ', dt(dec.occurred_at), dec.reason ? ' ・' + dec.reason : '', h('span.muted', '（記錄於 ' + dt(dec.recorded_at) + '）')) : null,
      h('details', h('summary.small.muted', { style: 'cursor:pointer' }, `明細 ${v.lines.length} 項`),
        respList({ rows: v.lines, numCols: [1, 2, 3], head: ['項目', '數量', '單價', '金額', '設備'],
          cells: (l) => [[l.name, l.state_reason ? h('div.small.muted', l.state_reason) : null], l.qty + ' ' + l.unit, l.unit_price == null ? '—' : num(l.unit_price), l.price_state === 'free' ? '免費' : l.price_state === 'included' ? '已包含' : l.amount == null ? '待估價' : num(l.amount), { c: (l.unit_ids || []).length ? l.unit_ids.length + ' 台' : '', cls: '.small.muted' }],
          card: (l) => ({ title: l.name, sub: l.state_reason || null, meta: [['數量', l.qty + ' ' + l.unit], ['單價', l.unit_price == null ? '—' : num(l.unit_price)], ['金額', l.price_state === 'free' ? '免費' : l.price_state === 'included' ? '已包含' : l.amount == null ? '待估價' : num(l.amount)], ...((l.unit_ids || []).length ? [['設備', l.unit_ids.length + ' 台']] : [])] }) }),
        h('div.small.muted', `小計 ${money(t.subtotal)} ・ 稅 ${money(t.tax)} ・ 總計 ${money(t.total)}（${{ exclusive: '未稅', inclusive: '含稅', exempt: '免稅' }[v.tax_mode]}）`)),
      h('div.row.w', { style: 'margin-top:8px' }, versionActions(k, q, v, last, open)));
    return body;
  }
  function versionActions(k, q, v, last, open) {
    const a = [], minor = [];
    const B = (label, fn, cls = '') => h('button.btn.sm' + (cls ? '.' + cls : ''), { onclick: () => fn().catch(fail) }, label);
    if (!open) return a;
    if (v.status === 'draft') a.push(h('a.btn.sm.pri', { href: '#/quote/' + v.id }, '繼續編輯'));
    else {
      a.push(h('a.btn.sm', { href: '#/print/quote/' + v.id }, '預覽 / 列印'));
      a.push(minor[minor.push(B('下載 Excel', () => download(`/api/quote-versions/${v.id}/excel`, `${q.quote_no}-v${v.version_no}.xlsx`))) - 1]);
      if (v.state === 'issued' || v.state === 'expired') {
        a.push(minor[minor.push(B('記錄已交付', async () => deliverDialog(v.id))) - 1]);
        a.push(B('客戶接受', async () => decisionDialog(v, 'accept'), 'pri'));
        a.push(B('客戶拒絕', async () => decisionDialog(v, 'reject')));
        a.push(minor[minor.push(B('撤回', async () => { const r = await promptReason('撤回報價', '客戶會以為這份報價已作廢。原因：'); if (r != null) { await post(`/api/quote-versions/${v.id}/withdraw`, { reason: r }); reload(); } })) - 1]);
      }
      if (v.decision) a.push(minor[minor.push(B('撤銷決定', async () => { const r = await promptReason('撤銷客戶決定', '請說明原因（會留下紀錄）：', true); if (r) { await post(`/api/decisions/${v.decision.id}/revoke`, { reason: r }); reload(); } })) - 1]);
    }
    const more = overflowMenu(minor); if (more) a.push(more);
    if (last && v.status !== 'draft' && !(v.decision && v.decision.kind === 'accept')) a.push(B('建立新版本', async () => { const r = await post(`/api/quotes/${q.id}/new-version`); location.hash = '#/quote/' + r.version_id; }));
    return a;
  }
  const promptReason = (title, label, required = false) => new Promise((res) => {
    const t = h('textarea', { placeholder: required ? '必填' : '選填' }); let out = null;
    dialog({ title, body: h('div', field(label, t, required)), actions: [{ label: '取消', onclick() { } }, { label: '確定', kind: 'pri', onclick() { if (required && !t.value.trim()) { toast('請填寫原因', 'err'); return false; } out = t.value.trim(); } }], onclose: () => res(out) });
  });
  function deliverDialog(vid) {
    const m = sel('method', ['LINE', 'Email', '當面遞交', '列印郵寄', '其他'], 'LINE'); const n = h('input', { placeholder: '備註（選填）' });
    dialog({ title: '記錄報價已交付客戶', body: h('div', h('p.muted', '實際傳送請用「預覽 / 列印」存成 PDF 後自行寄出；這裡只記錄交付方式與時間。'), field('交付方式', m), field('備註', n)),
      actions: [{ label: '略過', onclick() { } }, { label: '記錄', kind: 'pri', async onclick() { await post(`/api/quote-versions/${vid}/deliveries`, { method: m.value, note: n.value }); toast('已記錄', 'ok'); reload(); } }] });
  }
  function decisionDialog(v, kind) {
    const when = inp('occurred_at', todayStr(), { type: 'date', max: todayStr() }); const ch = sel('channel', ['', '電話', 'LINE', '現場口頭', 'Email', '簽回報價單'], kind === 'accept' ? '電話' : '');
    const verbal = h('input', { type: 'checkbox', checked: false, style: 'width:auto' }); const why = h('textarea', { placeholder: kind === 'reject' ? '必填：客戶為什麼拒絕？（價格 / 時間 / 找別家…）' : '選填' });
    const key = uuid();
    dialog({ title: kind === 'accept' ? '記錄客戶接受' : '記錄客戶拒絕', body: h('div',
      h('div.banner.info', kind === 'accept' ? '接受後這份報價就是應收款依據，內容不可再改。' : '記錄拒絕後，可以建立新版本重新報價。'),
      field('客戶是哪一天決定的', when), field('管道', ch), kind === 'accept' ? h('label.row', verbal, '口頭同意（沒有書面）') : null, field('備註 / 原因', why, kind === 'reject')),
      actions: [{ label: '取消', onclick() { } }, { label: '確定記錄', kind: 'pri', async onclick() {
        if (kind === 'reject' && !why.value.trim()) { toast('請填寫拒絕原因', 'err'); return false; }
        await post(`/api/quote-versions/${v.id}/decisions`, { kind, occurred_at: when.value, channel: ch.value, verbal: verbal.checked, reason: why.value }, { idem: key });
        toast('已記錄', 'ok'); reload();
      } }] });
  }
  function addendumDialog(k) {
    const why = h('input', { placeholder: '例：拆開後發現管線老化，需更換' });
    dialog({ full: true, title: '追加報價', body: h('div', h('div.banner.info', '主報價已被客戶接受，不能再改。新增的項目請開追加單，客戶接受後才會加入應收。'), field('追加原因', why, true)),
      actions: [{ label: '取消', onclick() { } }, { label: '建立', kind: 'pri', async onclick() { if (!why.value.trim()) { toast('請填寫原因', 'err'); return false; }
        const q = await post(`/api/cases/${id}/quotes`, { kind: 'addendum', reason: why.value, lines: [] }, { idem: uuid() }); location.hash = '#/quote/' + q.version_id; } }] });
  }

  // ---------- 工單 ----------
  function workSection(k, open) {
    const woAct = (w) => {
      if (w.status === 'cancelled') return null;
      const linkUnits = ctx.user.role !== 'viewer' ? h('button.btn.sm', { onclick: () => editWorkOrderUnits(w.id, reload, ctx.alive) }, '機組關聯') : null;
      if (w.status === 'done') return h('div.row', linkUnits, h('a.btn.sm', { href: '#/wo/' + w.id }, '報告'));
      if (!open) return linkUnits;
      const label = { scheduled: '開始施工', in_progress: '完工', waiting_material: '恢復施工' }[w.status];
      return h('div.row',
        ctx.user.role !== 'viewer' && label ? h('button.btn.sm.pri', { onclick: (e) => changeWorkOrder(w, e.currentTarget) }, label) : null,
        linkUnits, h('button.btn.sm.w', { onclick: () => woEditDialog(w) }, '編輯'));
    };
    const rem = k.allocation.filter(a => a.remaining > 0);
    const sec = h('div.card', h('header', h('h2', '工單 / 施工'), open && rem.length ? h('button.btn.pri.w', { onclick: () => woDialog(k) }, '＋ 建立工單') : null));
    if (k.allocation.length) sec.append(respList({ rows: k.allocation, numCols: [2, 3, 4], head: ['已接受項目', '報價單', '總數', '已派', '尚可派'],
      cells: (a) => [a.name, { c: a.quote_no, cls: '.muted' }, a.qty + ' ' + a.unit, a.allocated, a.remaining > 0 ? h('b', a.remaining) : '0'],
      card: (a) => ({ top: a.quote_no, title: a.name, meta: [['總數', a.qty + ' ' + a.unit], ['已派', a.allocated], ['尚可派', a.remaining > 0 ? h('b', a.remaining) : '0']] }) }));
    else sec.append(h('div.muted', '客戶接受報價後，才能建立工單。'));
    if (k.work_orders.length) sec.append(h('div', { style: 'margin-top:10px' }, respList({ rows: k.work_orders, head: ['工單', '日期', '技師', '狀態', '施工照片', '操作'],
      cells: (w) => [h('a', { href: '#/wo/' + w.id }, w.wo_no), (w.scheduled_date || '未排程') + ' ' + (w.scheduled_time || ''), w.tech_name || '—', [woChip(w.status), w.materials_ready ? null : chip(' 材料未備', 'warn')], workPhotoActions(k, w), { c: woAct(w), cls: '.right' }],
      card: (w) => ({ top: (w.scheduled_date || '未排程') + ' ' + (w.scheduled_time || ''), badge: woChip(w.status), title: h('a', { href: '#/wo/' + w.id }, w.wo_no), sub: '技師：' + (w.tech_name || '—'),
        lines: h('div', w.materials_ready ? null : h('div.rc-line', chip('材料未備', 'warn')), h('div.rc-line', workPhotoActions(k, w))), foot: woAct(w) ? h('div.rc-line', woAct(w)) : null }) })));
    return sec;
  }
  function workPhotoActions(k, w) {
    const canEdit = ctx.user.role !== 'viewer' && w.status !== 'cancelled';
    const defaultCategory = w.status === 'done' ? '施工後' : ['in_progress', 'waiting_material'].includes(w.status) ? '施工中' : '施工前';
    return h('div.row',
      h('button.btn.sm', { onclick: () => viewWorkPhotos(w) }, w.photo_count == null ? '查看照片' : `${w.photo_count} 張`),
      canEdit ? h('button.btn.sm', { onclick: () => uploadDialog({ targetType: 'work_order', targetId: w.id, categories: cats, defaultCategory, onDone: reload }) }, '＋ 上傳') : null,
      canEdit ? h('button.btn.sm', { onclick: () => selectCasePhotos(k, w) }, '選取案件照片') : null);
  }
  async function viewWorkPhotos(w) {
    try {
      const detail = await get('/api/workorders/' + w.id);
      if (!ctx.alive()) return;
      dialog({ title: `${w.wo_no} 施工照片（${detail.photos.length} 張）`, wide: true, body: photoGrid(detail.photos, { canEdit: false }), actions: [{ label: '關閉', onclick() { } }] });
    } catch (e) { fail(e); }
  }
  async function selectCasePhotos(k, w) {
    try {
      const detail = await get('/api/workorders/' + w.id);
      if (!ctx.alive()) return;
      const linked = new Set(detail.photos.map(p => p.attachment_id));
      const available = (k.photos || []).filter(p => !linked.has(p.attachment_id));
      if (!available.length) { toast('沒有尚未關聯的案件照片', 'info'); return; }
      const choices = available.map(p => {
        const check = h('input', { type: 'checkbox', style: 'width:auto' });
        const figure = h('figure', h('img', { src: imgUrl(p.attachment_id), alt: p.caption || p.category, loading: 'lazy', style: 'cursor:pointer', onclick: () => check.click() }),
          h('figcaption', h('label.row', check, h('b', p.category)), p.caption || ''));
        check.addEventListener('change', () => figure.classList.toggle('sel', check.checked));
        return { p, check, figure };
      });
      const all = h('input', { type: 'checkbox', style: 'width:auto', onchange: () => { choices.forEach(x => { x.check.checked = all.checked; x.figure.classList.toggle('sel', all.checked); }); } });
      choices.forEach(x => x.check.addEventListener('change', () => { all.checked = choices.every(y => y.check.checked); }));
      dialog({ title: `選取案件照片 ・ ${w.wo_no}`, wide: true, body: h('div', h('p.muted', '勾選要關聯至此工單的照片，原本的案件照片會保留。'), h('label.row', all, '全選'), h('div.photos', choices.map(x => x.figure))),
        actions: [{ label: '取消', onclick() { } }, { label: '關聯照片', kind: 'pri', async onclick() {
          const link_ids = choices.filter(x => x.check.checked).map(x => x.p.link_id);
          if (!link_ids.length) { toast('請至少選取一張照片', 'err'); return false; }
          const result = await post(`/api/workorders/${w.id}/case-photos`, { link_ids });
          toast(`已關聯 ${result.linked} 張照片`, 'ok');
          await reload();
        } }] });
    } catch (e) { fail(e); }
  }
  async function changeWorkOrder(w, btn) {
    btn.disabled = true;
    try {
      if (w.status === 'in_progress') {
        const detail = await get('/api/workorders/' + w.id);
        if (!ctx.alive()) return;
        if (detail.status !== 'in_progress') { await reload(); return; }
        await completeWorkOrder(detail, reload);
      } else {
        await post(`/api/workorders/${w.id}/status`, { status: 'in_progress' });
        toast(w.status === 'waiting_material' ? '已恢復施工' : '已開始施工', 'ok');
        await reload();
      }
    } catch (e) { fail(e); }
    finally { btn.disabled = false; }
  }
  async function woEditDialog(w) {
    const techs = (await get('/api/users/techs')).items;
    if (!ctx.alive()) return;
    const date = inp('d', w.scheduled_date || '', { type: 'date' }), time = inp('t', (w.scheduled_time || '').slice(0, 5), { type: 'time' });
    const tech = sel('tech', [['', '（未指派）'], ...(w.tech_id && !techs.some(t => t.id === w.tech_id) ? [[w.tech_id, (w.tech_name || '原技師') + '（已停用）']] : []), ...techs.map(t => [t.id, t.display_name])], w.tech_id || '');   // 原技師已停用時保留選取，免得儲存備註時被清成未指派
    const mat = h('input', { type: 'checkbox', checked: !!w.materials_ready, style: 'width:auto' }), notes = h('textarea', { placeholder: '現場注意事項（給技師看）' }, w.notes || '');
    notes.value = w.notes || '';
    dialog({ full: true, title: `編輯工單 ${w.wo_no}`, body: h('div', h('div.grid3', field('施工日期', date), field('時間', time), field('技師', tech)), h('label.row', mat, '材料 / 設備已備妥'), field('備註', notes),
      h('div.small.muted', '要改派項目或數量，請取消這張工單後重新建立。')),
      actions: [{ label: '取消', onclick() { } }, { label: '儲存', kind: 'pri', async onclick() {
        const body = { tech_id: tech.value ? Number(tech.value) : null, materials_ready: mat.checked, notes: notes.value };
        if (date.value) { body.scheduled_date = date.value; body.scheduled_time = time.value; } else if (w.scheduled_date) { body.clear_schedule = true; }
        await patch('/api/workorders/' + w.id, body); toast('已更新工單', 'ok'); reload();
      } }] });
  }
  async function woDialog(k) {
    const [techResponse, units] = await Promise.all([get('/api/users/techs'), addressUnits(k.address.id)]);
    const techs = techResponse.items;
    if (!ctx.alive()) return;
    const date = inp('d', '', { type: 'date' }), time = inp('t', '', { type: 'time' }), tech = sel('tech', [['', '（未指派）'], ...techs.map(t => [t.id, t.display_name])], ''), mat = h('input', { type: 'checkbox', checked: true, style: 'width:auto' }), notes = h('textarea', { placeholder: '現場注意事項（給技師看）' });
    const rows = k.allocation.filter(a => a.remaining > 0).map(a => ({ a, use: h('input', { type: 'checkbox', style: 'width:auto' }), qty: h('input', { type: 'number', value: a.remaining, min: 0.01, max: a.remaining, step: 'any', style: 'width:80px' }), picker: workOrderUnitPicker(units, (a.units || []).map(u => u.id), false, () => date.value) }));
    date.addEventListener('change', () => rows.forEach(row => row.picker.refresh()));
    const allBox = h('input', { type: 'checkbox', title: '全選', style: 'width:auto', onchange: () => rows.forEach(r => { r.use.checked = allBox.checked; }) });
    rows.forEach(r => r.use.addEventListener('change', () => { allBox.checked = rows.every(x => x.use.checked); }));
    const key = uuid();
    dialog({ title: '建立工單', wide: true, body: h('div', h('label.row', allBox, '全選施工項目'), h('p.small.muted', '已帶入報價指定的機組；同一空調系統的機組會一起關聯。'),
      rows.map(r => h('div.card', h('div.row', h('label.row', r.use, h('b', r.a.name)), h('span.small.muted', r.a.quote_no), h('span.small', `尚可派 ${r.a.remaining} ${r.a.unit}`), h('label.row', '派工數量', r.qty)), r.picker.element)),
      h('div.grid3', { style: 'margin-top:10px' }, field('施工日期（可留空）', date), field('時間', time), field('技師', tech)),
      h('label.row', mat, '材料 / 設備已備妥'), field('備註', notes)),
      actions: [{ label: '取消', onclick() { } }, { label: '建立', kind: 'pri', async onclick() {
        const lines = rows.filter(r => r.use.checked).map(r => ({ quote_line_id: r.a.line_id, qty: Number(r.qty.value), unit_ids: r.picker.value() }));
        if (!lines.length) { toast('請勾選要派的項目', 'err'); return false; }
        await post(`/api/cases/${id}/workorders`, { scheduled_date: date.value || null, scheduled_time: time.value, tech_id: tech.value ? Number(tech.value) : null, materials_ready: mat.checked, notes: notes.value, lines }, { idem: key });
        toast('已建立工單', 'ok'); reload();
      } }] });
  }

  // ---------- 收款 ----------
  function paySection(k, open) {
    const m = k.money;
    const sec = h('div.card', h('header', h('h2', '收款'), open && m.receivable > 0 ? h('button.btn.w', { onclick: () => payDialog(k, 'deposit') }, '收訂金 / 尾款') : null, open && m.paid > 0 ? h('button.btn.w', { onclick: () => payDialog(k, 'refund') }, '退款') : null),
      h('div.grid3', h('div', h('div.small.muted', '應收（客戶已接受的報價）'), h('b.mono', money(m.receivable))), h('div', h('div.small.muted', '已收'), h('b.mono', money(m.paid))), h('div', h('div.small.muted', '未收'), h('b.mono', { style: m.outstanding > 0 ? 'color:var(--warn)' : '' }, money(m.outstanding)))));
    if (m.items.length > 1) sec.append(h('div.small.muted', '組成：' + m.items.map(i => `${i.quote_no} ${money(i.total)}`).join(' ＋ ')));
    const voidBtn = (p) => (p.kind !== 'refund' && !p.voided && open ? h('button.btn.sm.ghost.w', { onclick: async () => { const r = await promptReason('作廢這筆收款', '原因：', true); if (r) { try { await post(`/api/payments/${p.id}/void`, { reason: r }); reload(); } catch (e) { fail(e); } } } }, '作廢') : null);
    const KIND = { deposit: '訂金', final: '尾款', refund: '退款' }, amt = (p) => (p.kind === 'refund' ? '-' : '') + money(p.amount);
    if (k.payments.length) sec.append(h('div', { style: 'margin-top:10px' }, respList({ rows: k.payments, numCols: [2],
      cells: (p) => [{ c: [p.paid_at, p.voided ? h('div.small', chip('已作廢', 'mute')) : null], cls: '.nowrap' }, KIND[p.kind], h('span', { style: p.voided ? 'opacity:.5;text-decoration:line-through' : '' }, amt(p)), p.method, { c: p.note, cls: '.muted.small' }, { c: voidBtn(p), cls: '.right' }],
      card: (p) => ({ top: p.paid_at + (p.voided ? '（已作廢）' : ''), badge: h('b', { style: p.voided ? 'opacity:.5;text-decoration:line-through' : '' }, amt(p)), title: KIND[p.kind], sub: p.method || null, lines: p.note ? h('div.rc-line.muted.small', p.note) : null, foot: voidBtn(p) ? h('div.rc-line', voidBtn(p)) : null }) })));
    return sec;
  }
  function payDialog(k, kind0) {
    const kind = sel('kind', kind0 === 'refund' ? [['refund', '退款']] : [['deposit', '訂金'], ['final', '尾款']], kind0 === 'refund' ? 'refund' : (k.money.paid > 0 ? 'final' : 'deposit'));
    const amt = inp('amt', kind0 === 'refund' ? '' : k.money.outstanding, { type: 'number', min: 1, step: 1 }), meth = sel('m', ['現金', '轉帳', 'LINE Pay', '支票', '其他'], '現金'), when = inp('d', todayStr(), { type: 'date', max: todayStr() }), note = inp('n', '', { placeholder: kind0 === 'refund' ? '必填：退款原因' : '選填' });
    const key = uuid();
    dialog({ full: true, title: kind0 === 'refund' ? '退款' : '登錄收款', body: h('div', h('div.small.muted', `未收 ${money(k.money.outstanding)}，已收 ${money(k.money.paid)}`), h('div.grid2', field('類型', kind), field('金額', amt, true)), h('div.grid2', field('方式', meth), field('日期', when)), field('備註', note, kind0 === 'refund')),
      actions: [{ label: '取消', onclick() { } }, { label: '登錄', kind: 'pri', async onclick() {
        await post(`/api/cases/${id}/payments`, { kind: kind.value, amount: Math.round(Number(amt.value)), method: meth.value, paid_at: when.value, note: note.value }, { idem: key }); toast('已登錄', 'ok'); reload();
      } }] });
  }

  // ---------- 照片 ----------
  function photoSection(k, open) {
    return h('div.card', h('header', h('h2', '案件照片 / 附件'), h('button.btn.w', { onclick: () => uploadDialog({ targetType: 'case', targetId: id, categories: cats, defaultCategory: '現勘', onDone: reload }) }, '＋ 上傳照片')), photoGrid(k.photos, { onChange: reload }));
  }

  // ---------- 案件操作 ----------
  async function editCase(k) {
    const t = inp('title', k.title), d = h('textarea', { name: 'description' }, k.description), n = h('textarea', { name: 'internal_note' }, k.internal_note), st = sel('service_type', ['', ...settings.service_types.split(',')], k.service_type), so = sel('source', [['', '（未填）'], ...(k.source && !SOURCES.includes(k.source) ? [[k.source, k.source]] : []), ...SOURCES.map(x => [x, x])], k.source || '');   // 既有來源不在選單內時保留原值，避免儲存時被清空
    dialog({ full: true, title: '編輯案件', body: h('div', field('服務類型', st), field('來源', so), field('案件名稱', t), field('需求說明', d), field('內部備註', n)),
      actions: [{ label: '取消', onclick() { } }, { label: '儲存', kind: 'pri', async onclick() { await patch('/api/cases/' + id, { title: t.value, description: d.value, internal_note: n.value, service_type: st.value, source: so.value }); reload(); } }] });
  }
  async function closeCase(k) {
    const owe = k.money.outstanding;
    const drafts = k.quotes.flatMap(q => q.versions.filter(v => v.status === 'draft').map(v => ({ q, v })));
    if (drafts.length) {
      const goOn = await confirmBox('還有草稿報價', h('div', h('p', `這個案件還有 ${drafts.length} 份草稿報價：`),
        h('ul', drafts.map(({ q, v }) => h('li', h('a', { href: '#/quote/' + v.id, onclick: (e) => e.currentTarget.closest('.ov')?.querySelector('footer button')?.click() }, `${q.quote_no} v${v.version_no}`)))),
        h('p', '請記得移除草稿，或編輯後發出成正式報價，再結案。草稿不會算進應收。')), '仍要結案', 'danger');
      if (!goOn) return;
    }
    const r = await promptReason('結案', owe > 0 ? `尚有未收款 ${money(owe)}。若仍要結案，請說明原因：` : '確定結案嗎？（可填備註）', owe > 0);
    if (r == null) return;
    try { await post(`/api/cases/${id}/close`, { reason: r }); reload(); } catch (e) { fail(e); }
  }
  async function cancelCase() {
    const r = await promptReason('取消案件', '取消原因（會留下紀錄）：', true); if (!r) return;
    try { await post(`/api/cases/${id}/cancel`, { reason: r }); reload(); } catch (e) { fail(e); }
  }
  const k0 = await get('/api/cases/' + id);
  if (!ctx.alive()) return;   // 等待期間已離開這頁：不要再改網址或開視窗
  draw(k0);
}
