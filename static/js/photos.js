// 照片：前端縮圖（去 EXIF）→ 上傳（帶 client_uuid 可重送）、縮圖格線
import { api, del, patch, uuid } from './api.js';
import { confirmBox, dialog, fail, field, h, sel, toast } from './ui.js';

async function shrink(file, max = 1600) {
  try {
    const bmp = await createImageBitmap(file, { imageOrientation: 'from-image' });
    const s = Math.min(1, max / Math.max(bmp.width, bmp.height));
    const c = document.createElement('canvas'); c.width = Math.round(bmp.width * s); c.height = Math.round(bmp.height * s);
    c.getContext('2d').drawImage(bmp, 0, 0, c.width, c.height);
    const blob = await new Promise(r => c.toBlob(r, 'image/jpeg', 0.85));
    return blob || file;
  } catch { return file; }
}

export async function uploadPhotos(targetType, targetId, category, files, caption = '') {
  let ok = 0;
  for (const f of files) {
    const blob = await shrink(f);
    const fd = new FormData();
    fd.append('file', blob, (f.name || 'photo').replace(/\.\w+$/, '') + '.jpg');
    fd.append('target_type', targetType); fd.append('target_id', targetId);
    fd.append('category', category); fd.append('caption', caption); fd.append('client_uuid', uuid());
    let tries = 0;
    for (;;) {
      try { await api('POST', '/api/attachments', fd); ok++; break; }
      catch (e) { if (++tries >= 3 || (e.status && e.status < 500)) { fail(e); break; } await new Promise(r => setTimeout(r, 800 * tries)); }
    }
  }
  return ok;
}

export const imgUrl = (aid, thumb = true) => `/api/files/${aid}` + (thumb ? '?thumb=1' : '');

export function photoGrid(items, { onChange, canEdit = true, selected, onToggle } = {}) {
  if (!items.length) return h('div.empty', '還沒有照片');
  return h('div.photos', items.map(p => {
    const fig = h('figure' + (selected && selected.has(p.attachment_id) ? '.sel' : ''),
      h('img', { src: imgUrl(p.attachment_id), loading: 'lazy', alt: p.caption || p.category, onclick: () => (onToggle ? onToggle(p, fig) : window.open(imgUrl(p.attachment_id, false), '_blank')) }),
      h('figcaption', h('b', p.category), p.caption ? ' ' + p.caption : '',
        canEdit && onChange ? h('button.btn.sm.ghost.w', { title: '移除', onclick: async () => { if (await confirmBox('移除照片', '確定移除這張照片？', '移除', 'danger')) { try { await del('/api/attachment-links/' + p.link_id); onChange(); } catch (e) { fail(e); } } } }, '✕') : null));
    return fig;
  }));
}

export function uploadDialog({ targetType, targetId, categories, defaultCategory, onDone }) {
  const cat = sel('cat', categories, defaultCategory || categories[0]);
  const fi = h('input', { type: 'file', accept: 'image/*', multiple: true, capture: null });
  const cap = h('input', { placeholder: '說明（選填）' });
  dialog({ title: '上傳照片', body: h('div', field('分類', cat), field('照片（可多選）', fi), field('說明', cap)),
    actions: [{ label: '取消', onclick() { } }, { label: '上傳', kind: 'pri', async onclick() {
      if (!fi.files.length) { toast('請選擇照片', 'err'); return false; }
      const n = await uploadPhotos(targetType, targetId, cat.value, [...fi.files], cap.value);
      if (n) { toast(`已上傳 ${n} 張`, 'ok'); onDone && onDone(); }
    } }] });
}
