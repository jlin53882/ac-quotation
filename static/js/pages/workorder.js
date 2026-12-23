import { get, post, put, patch } from '../api.js';
import { chip, confirmBox, dialog, empty, fail, field, h, inp, sel, toast, woChip, dt, phoneLink, navButtons, foldBlock } from '../ui.js';
import { imgUrl, photoGrid, uploadPhotos } from '../photos.js';
import { enableReportPhotoDrag, moveReportPhoto } from '../report-photo-layout.js';
import { editWorkOrderUnits, unitLabel } from '../workorder-units.js';

const NEXT = { scheduled: [['in_progress', '開始施工']], in_progress: [['waiting_material', '標記待料'], ['done', '完工']], waiting_material: [['in_progress', '恢復施工']] };

export async function completeWorkOrder(w, reload) {
  const checks = w.lines.map(l => ({ l, c: h('input', { type: 'checkbox', checked: true, style: 'width:auto' }) }));
  const sum = h('textarea', { placeholder: '完工說明（選填，可在報告修改）' }, w.summary || '');
  if (!w.photos.length && !await confirmBox('還沒有照片', '這張工單還沒有任何施工照片。仍要完工嗎？', '仍要完工')) return;
  return dialog({ title: '確認完工', body: h('div', h('p.muted', '請確認哪些項目已完成：'), checks.map(x => h('label.row', { style: 'padding:4px 0' }, x.c, x.l.name + ' ×' + x.l.qty)), field('完工說明', sum)),
    actions: [{ label: '取消', onclick() { } }, { label: '完工', kind: 'pri', async onclick() { await post(`/api/workorders/${w.id}/status`, { status: 'done', summary: sum.value, done_line_ids: checks.filter(x => x.c.checked).map(x => x.l.id) }); toast('已完工', 'ok'); reload(); } }] });
}

export default async function (root, ctx) {
  const id = Number(ctx.params[0]);
  const isTech = ctx.user.role === 'tech', viewer = ctx.user.role === 'viewer';
  const settings = await get('/api/settings');
  const cats = settings.photo_categories.split(',').filter(Boolean);
  const box = h('div'); root.append(box);
  const reload = async () => { const w = await get('/api/workorders/' + id); if (ctx.alive()) draw(w); return w; };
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
      h('div.card', h('header', h('h2', '施工項目'), editable && !isTech ? h('button.btn.sm', { onclick: () => editWorkOrderUnits(w.id, reload, ctx.alive) }, '機組關聯') : null), w.lines.map(l => h('div', { style: 'padding:8px 0;border-bottom:1px solid #eef1f4' }, h('div.row', h('b', { style: 'flex:1' }, l.name), h('span', l.qty + ' ' + l.unit), l.done ? chip('已完成', 'ok') : null),
        h('div.small.muted', l.units.length ? '機組：' + l.units.map(unitLabel).join('、') : '尚未關聯機組'), l.note ? h('div.small', l.note) : null))),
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
    if (st === 'done') return completeWorkOrder(w, reload);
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
    return h('div.card', h('header', h('h2', '完工報告'), r && !isTech ? h('a.btn.sm', { href: '#/print/report/' + id }, '預覽 / 列印') : null, editable ? h('button.btn.sm.pri', { onclick: () => reportDialog(w) }, r ? '編輯報告' : '建立報告') : null),
      r ? h('div', h('p', { style: 'white-space:pre-wrap' }, r.summary || '—'), r.advice ? h('p.muted', '建議：' + r.advice) : null, h('div.small.muted', `將給客戶看 ${r.photos.length} 張照片`)) : h('div.muted', '尚未建立。報告只會包含您挑選的照片，不會自動放入全部照片。'));
  }
  function reportDialog(w) {
    const r = w.report || { summary: w.summary || '', advice: '', show_signature: 1, show_price: 0, photos: [] };
    const pictures = new Map(w.photos.map(p => [p.attachment_id, p]));
    const saved = r.photos.filter(p => pictures.has(p.attachment_id));
    const chosen = new Map(saved.map(p => [p.attachment_id, p.caption]));
    let reportRev = w.report_rev;
    const custom = saved.some(p => p.row_no != null);
    const rows = [];
    for (const photo of saved) {
      if (!rows.length || (custom ? photo.row_no !== rows.length - 1 : rows.at(-1).length >= 2)) rows.push([]);
      rows.at(-1).push(photo.attachment_id);
    }
    const sum = h('textarea', {}, r.summary), adv = h('textarea', {}, r.advice);
    const price = h('input', { type: 'checkbox', checked: !!r.show_price, style: 'width:auto' }), sig = h('input', { type: 'checkbox', checked: !!r.show_signature, style: 'width:auto' });
    const mode = sel('photo_layout', [['auto', '自動依施工階段分組'], ['custom', '自訂順序與每排張數']], custom ? 'custom' : 'auto', { onchange: drawLayout });
    const grid = h('div.photos'), layout = h('div.report-editor-layout');
    const cancelDrag = enableReportPhotoDrag(layout, (aid, target) => {
      if (moveReportPhoto(rows, aid, target)) { mode.value = 'custom'; drawLayout(); }
    });
    function togglePhoto(photo) {
      const aid = photo.attachment_id;
      if (chosen.has(aid)) {
        chosen.delete(aid);
        const index = rows.findIndex(row => row.includes(aid));
        rows[index].splice(rows[index].indexOf(aid), 1);
        if (!rows[index].length) rows.splice(index, 1);
      } else {
        chosen.set(aid, photo.caption || '');
        if (!rows.length || rows.at(-1).length >= 2) rows.push([]);
        rows.at(-1).push(aid);
      }
      drawSelection(); drawLayout();
    }
    function drawSelection() {
      grid.replaceChildren(...w.photos.map(p => {
        const on = chosen.has(p.attachment_id);
        return h('figure' + (on ? '.sel' : ''), h('img', { src: imgUrl(p.attachment_id), alt: p.caption || p.category, onclick: () => togglePhoto(p) }),
          h('figcaption', h('label.row', h('input', { type: 'checkbox', checked: on, style: 'width:auto', onchange: () => togglePhoto(p) }), h('b', p.category))));
      }));
    }
    function resizeRow(index, count) {
      const remaining = rows.slice(index).flat();
      const sizes = [count, ...rows.slice(index + 1).map(row => row.length)];
      const replacement = sizes.map(size => remaining.splice(0, size)).filter(row => row.length);
      while (remaining.length) replacement.push(remaining.splice(0, 2));
      rows.splice(index, rows.length - index, ...replacement);
      mode.value = 'custom'; drawLayout();
    }
    function movePhoto(index, direction) {
      const ordered = rows.flat();
      const next = index + direction;
      if (next < 0 || next >= ordered.length) return;
      const aid = ordered[index];
      [ordered[index], ordered[next]] = [ordered[next], ordered[index]];
      const replacement = rows.map(row => ordered.splice(0, row.length));
      rows.splice(0, rows.length, ...replacement);
      mode.value = 'custom'; drawLayout();
      layout.querySelector(`[data-photo-aid="${aid}"] .report-photo-drag-handle`)?.focus();
    }
    function drawLayout() {
      const ordered = rows.flat();
      layout.replaceChildren(...rows.map((row, index) => {
        const limit = Math.min(4, rows.slice(index).flat().length);
        const size = sel('row_size', Array.from({ length: limit }, (_, i) => [String(i + 1), `${i + 1} 張`]), String(row.length), { style: 'width:auto', onchange: e => resizeRow(index, Number(e.target.value)) });
        return h('section.report-editor-row', { 'data-photo-row': index }, h('div.row', h('b', `第 ${index + 1} 排`), h('label.row', '照片張數', size)),
          h('div.report-editor-photos', row.map(aid => {
            const p = pictures.get(aid), position = ordered.indexOf(aid);
            return h('div.report-editor-photo', { 'data-photo-aid': aid },
              h('button.report-photo-drag-handle', { type: 'button', 'aria-label': `${p.category}照片，拖曳或使用方向鍵調整順序`, onkeydown: e => {
                if (['ArrowLeft', 'ArrowRight', 'ArrowUp', 'ArrowDown'].includes(e.key)) { e.preventDefault(); movePhoto(position, ['ArrowLeft', 'ArrowUp'].includes(e.key) ? -1 : 1); }
              } }, h('img', { src: imgUrl(aid), alt: p.caption || p.category, draggable: 'false' }), h('span.small', '⠿ 拖曳照片')),
              h('div.small', h('b', p.category)), h('input', { value: chosen.get(aid), placeholder: '照片說明', oninput: e => chosen.set(aid, e.target.value) }));
          })));
      }));
      if (!rows.length) layout.append(empty('請先挑選照片'));
      else layout.append(h('div.report-new-photo-row', { 'data-new-photo-row': '' }, '＋ 拖曳照片到此新增一排'));
    }
    drawSelection(); drawLayout();
    dialog({ title: '完工報告', wide: true, onclose: cancelDrag, body: h('div', field('完工說明', sum), field('後續建議（選填）', adv), h('h3', { style: 'margin:8px 0' }, '挑選照片'), w.photos.length ? grid : empty('尚無照片'),
      h('h3', { style: 'margin:16px 0 8px' }, '照片排版'), field('排版方式', mode), h('p.small.muted', '拖曳或調整每排張數會切換為自訂排版。若選擇自動分組，預覽將依施工階段排列。按住照片拖曳，也可使用方向鍵調整順序。'), layout,
      h('label.row', sig, '報告上附客戶簽收欄'), !isTech ? h('label.row', price, '報告顯示已收金額') : null),
      actions: [{ label: '取消', onclick() { } }, { label: '儲存', kind: 'pri', async onclick() {
        const photos = rows.flatMap((row, rowNo) => row.map(attachment_id => ({ attachment_id, caption: chosen.get(attachment_id), row_no: mode.value === 'custom' ? rowNo : null })));
        const isCustom = mode.value === 'custom';
        await put(`/api/workorders/${id}/report`, { base_rev: reportRev, summary: sum.value, advice: adv.value, show_signature: sig.checked, show_price: price.checked, photos });
        const updated = await reload();
        reportRev = updated.report_rev;
        const stored = updated.report?.photos || [];
        if (isCustom && (stored.length !== photos.length || photos.some((p, i) => stored[i]?.attachment_id !== p.attachment_id || stored[i]?.row_no !== p.row_no))) {
          toast('照片排版尚未完整儲存，請確認後端已更新再試一次', 'err');
          return false;
        }
        toast('已儲存', 'ok');
      } }] });
  }
  draw(await get('/api/workorders/' + id));
}
