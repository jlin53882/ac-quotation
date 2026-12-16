import { get, post, put, patch } from '../api.js';
import { chip, confirmBox, dialog, empty, fail, field, h, inp, sel, toast, woChip, dt, phoneLink, navButtons, foldBlock } from '../ui.js';
import { imgUrl, photoGrid, uploadPhotos } from '../photos.js';

const NEXT = { scheduled: [['in_progress', '開始施工']], in_progress: [['waiting_material', '標記待料'], ['done', '完工']], waiting_material: [['in_progress', '恢復施工']] };

export default async function (root, ctx) {
  const id = Number(ctx.params[0]);
  const isTech = ctx.user.role === 'tech', viewer = ctx.user.role === 'viewer';
  const settings = await get('/api/settings');
  const cats = settings.photo_categories.split(',').filter(Boolean);
  const box = h('div'); root.append(box);
  const reload = async () => { const w = await get('/api/workorders/' + id); if (ctx.alive()) draw(w); };
  const sel_ = new Set();

  function draw(w) {
    const editable = !viewer && !['cancelled'].includes(w.status);
    box.replaceChildren(
      h('div.topbar', h('div', h('div.crumbs', h('a', { href: isTech ? '#/tech' : '#/cases/' + w.case.id }, isTech ? '我的工單' : w.case.case_no), ' › ', w.wo_no), h('h1', w.customer.name, ' ', woChip(w.status))), h('div.grow'),
        !isTech ? h('a.btn', { href: '#/cases/' + w.case.id }, '案件') : null),
      h('div.card', h('dl.kv', h('dt', '時間'), h('dd', (w.scheduled_date || '未排程') + ' ' + (w.scheduled_time || '')), h('dt', '地址'), h('dd', h('a', { href: 'https://www.google.com/maps/search/?api=1&query=' + encodeURIComponent(w.address.address), target: '_blank', rel: 'noopener' }, w.address.address)),
        h('dt', '門禁'), h('dd', w.address.access_note || '—'), h('dt', '聯絡'), h('dd', w.address.contact_name || w.customer.contact || '—', ' ', phoneLink(w.address.contact_phone || w.customer.phone)),
        h('dt', '備註'), h('dd', { style: 'white-space:pre-wrap' }, w.notes || '—'), h('dt', '材料'), h('dd', w.materials_ready ? '已備妥' : chip('尚未備妥', 'warn')))),
      h('div.blk-m', { style: 'margin-bottom:10px' }, navButtons(w.address.address, w.address.contact_phone || w.customer.phone)),
      h('div.card', h('header', h('h2', '施工項目')), w.lines.map(l => h('div', { style: 'padding:8px 0;border-bottom:1px solid #eef1f4' }, h('div.row', h('b', { style: 'flex:1' }, l.name), h('span', l.qty + ' ' + l.unit), l.done ? chip('已完成', 'ok') : null),
        l.units.length ? h('div.small.muted', '機組：' + l.units.map(u => `${u.unit_type === 'outdoor' ? '外機' : '內機'}${u.location ? ' ' + u.location : ''} ${u.brand || ''}${u.model || ''}`).join('、')) : null, l.note ? h('div.small', l.note) : null))),
      statusBar(w, editable),
      foldBlock('施工照片', w.photos.length, h('div.card', h('header', h('h2', '施工照片'), editable ? h('span.small.muted', '上傳後可在完工報告挑選給客戶看的照片') : null), editable ? uploadBar(w) : null, photoGrid(w.photos, { onChange: reload, canEdit: editable && w.status !== 'done' }))),
      w.status === 'done' || w.report ? reportCard(w, editable) : null);
  }
  function statusBar(w, editable) {
    if (!editable) return null;
    const moves = isTech ? (NEXT[w.status] || []) : [...(NEXT[w.status] || []), ...(w.status === 'pending' || w.status === 'scheduled' ? [] : []), ...(w.status === 'done' ? [['in_progress', '重新開啟（補做）']] : [])];
    if (!moves.length) return null;
    return h('div.card', moves.map(([st, label]) => h('button.btn.bigbtn' + (st === 'done' ? '.pri' : ''), { onclick: (e) => change(w, st, e.target) }, label)),
      !isTech && ['pending', 'scheduled', 'waiting_material'].includes(w.status) ? h('button.btn.danger.w', { style: 'margin-top:8px', onclick: async () => { if (await confirmBox('取消工單', '取消後已派數量會釋放，可重新派工。', '取消工單', 'danger')) { try { await post(`/api/workorders/${id}/cancel`, {}); reload(); } catch (e) { fail(e); } } } }, '取消工單') : null);
  }
  async function change(w, st, btn) {
    if (st === 'done') {
      const checks = w.lines.map(l => ({ l, c: h('input', { type: 'checkbox', checked: true, style: 'width:auto' }) })); const sum = h('textarea', { placeholder: '完工說明（選填，可在報告修改）' }, w.summary || '');
      if (!w.photos.length && !await confirmBox('還沒有照片', '這張工單還沒有任何施工照片。仍要完工嗎？', '仍要完工')) return;
      return dialog({ title: '確認完工', body: h('div', h('p.muted', '請確認哪些項目已完成：'), checks.map(x => h('label.row', { style: 'padding:4px 0' }, x.c, x.l.name + ' ×' + x.l.qty)), field('完工說明', sum)),
        actions: [{ label: '取消', onclick() { } }, { label: '完工', kind: 'pri', async onclick() { await post(`/api/workorders/${id}/status`, { status: 'done', summary: sum.value, done_line_ids: checks.filter(x => x.c.checked).map(x => x.l.id) }); toast('已完工', 'ok'); reload(); } }] });
    }
    btn.disabled = true;
    try { await post(`/api/workorders/${id}/status`, { status: st }); reload(); } catch (e) { fail(e); btn.disabled = false; }
  }
  function uploadBar(w) {
    const cat = sel('cat', cats, w.status === 'in_progress' ? '施工中' : w.status === 'done' ? '施工後' : '施工前');
    const fi = h('input', { type: 'file', accept: 'image/*', multiple: true, style: 'display:none', onchange: async (e) => {
      const files = [...e.target.files]; if (!files.length) return; const bar = h('span.muted.small', `上傳中 0/${files.length}…`); fi.after(bar);
      const n = await uploadPhotos('work_order', id, cat.value, files); bar.remove(); toast(`已上傳 ${n} 張`, 'ok'); reload();
    } });
    return h('div.row', { style: 'margin-bottom:10px' }, h('div', { style: 'width:130px' }, cat), h('button.btn.pri', { onclick: () => fi.click() }, '📷 拍照 / 選照片'), fi);
  }
  function reportCard(w, editable) {
    const r = w.report;
    return h('div.card', h('header', h('h2', '完工報告'), r && !isTech ? h('a.btn.sm', { href: '#/print/report/' + id, target: '_blank' }, '預覽 / 列印') : null, editable ? h('button.btn.sm.pri', { onclick: () => reportDialog(w) }, r ? '編輯報告' : '建立報告') : null),
      r ? h('div', h('p', { style: 'white-space:pre-wrap' }, r.summary || '—'), r.advice ? h('p.muted', '建議：' + r.advice) : null, h('div.small.muted', `將給客戶看 ${r.photos.length} 張照片`)) : h('div.muted', '尚未建立。報告只會包含您挑選的照片，不會自動放入全部照片。'));
  }
  function reportDialog(w) {
    const r = w.report || { summary: w.summary || '', advice: '', show_signature: 1, show_price: 0, photos: [] };
    const chosen = new Map(r.photos.map(p => [p.attachment_id, p.caption])); const sum = h('textarea', {}, r.summary), adv = h('textarea', {}, r.advice);
    const price = h('input', { type: 'checkbox', checked: !!r.show_price, style: 'width:auto' }), sig = h('input', { type: 'checkbox', checked: !!r.show_signature, style: 'width:auto' });
    const grid = h('div.photos'); const draw = () => grid.replaceChildren(...w.photos.map(p => { const on = chosen.has(p.attachment_id);
      const f = h('figure' + (on ? '.sel' : ''), h('img', { src: imgUrl(p.attachment_id), onclick: () => { on ? chosen.delete(p.attachment_id) : chosen.set(p.attachment_id, p.caption || ''); draw(); } }), h('figcaption', h('b', p.category), on ? ' ✓ 已選' : ''),
        on ? h('input', { value: chosen.get(p.attachment_id), placeholder: '照片說明', oninput: (e) => chosen.set(p.attachment_id, e.target.value) }) : null); return f; }));
    draw();
    dialog({ title: '完工報告', wide: true, body: h('div', h('div.banner.info', '客戶只會看到「已選」的照片。點照片即可選取 / 取消。'), field('完工說明', sum), field('後續建議（選填）', adv), h('h3', { style: 'margin:8px 0' }, '挑選照片'), w.photos.length ? grid : empty('尚無照片'),
      h('label.row', sig, '報告上附客戶簽收欄'), !isTech ? h('label.row', price, '報告顯示金額') : null),
      actions: [{ label: '取消', onclick() { } }, { label: '儲存', kind: 'pri', async onclick() {
        await put(`/api/workorders/${id}/report`, { base_rev: w.report_rev, summary: sum.value, advice: adv.value, show_signature: sig.checked, show_price: price.checked, photos: [...chosen].map(([attachment_id, caption]) => ({ attachment_id, caption })) }); toast('已儲存', 'ok'); reload(); } }] });
  }
  draw(await get('/api/workorders/' + id));
}
