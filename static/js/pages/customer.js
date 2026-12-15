import { del, get, patch, post } from '../api.js';
import { chip, confirmBox, dialog, empty, fail, field, h, inp, sel, stageChip, toast, val } from '../ui.js';

export default async function (root, ctx) {
  const id = Number(ctx.params[0]);
  const box = h('div'); root.append(box);
  const reload = async () => { const c = await get('/api/customers/' + id); if (ctx.alive()) draw(c); };

  function draw(c) {
    const addrs = c.addresses;
    box.replaceChildren(
      h('div.topbar', h('div', h('div.crumbs', h('a', { href: '#/customers' }, '客戶'), ' › ', c.name), h('h1', c.name, ' ', c.is_deleted ? chip('已封存', 'mute') : null, c.type === 'company' ? chip(' 公司', 'info') : null)), h('div.grow'),
        h('a.btn.pri.w', { href: '#/cases/new?customer=' + id }, '＋ 新增案件'),
        h('button.btn.w', { onclick: () => editDialog(c) }, '編輯'),
        c.is_deleted ? h('button.btn.w', { onclick: async () => { await post(`/api/customers/${id}/restore`); reload(); } }, '還原') : h('button.btn.w', { onclick: async () => { try { await post(`/api/customers/${id}/archive`); toast('已封存', 'ok'); reload(); } catch (e) { fail(e); } } }, '封存'),
        h('button.btn.danger.w', { onclick: async () => { if (await confirmBox('刪除客戶', '只有完全沒有案件與設備的客戶才能刪除（無法復原）。有紀錄的客戶請用「封存」。', '刪除', 'danger')) { try { await del('/api/customers/' + id); location.hash = '#/customers'; } catch (e) { fail(e); } } } }, '刪除')),
      h('div.grid2',
        h('div.card', h('header', h('h2', '聯絡資料')), h('dl.kv', h('dt', '電話'), h('dd', c.phone || '—'), h('dt', '聯絡人'), h('dd', c.contact || '—'), h('dt', 'Email'), h('dd', c.email || '—'), h('dt', '備註'), h('dd', { style: 'white-space:pre-wrap' }, c.notes || '—'))),
        h('div.card', h('header', h('h2', '服務地址'), h('button.btn.sm.w', { onclick: () => addrDialog() }, '＋ 新增地址')),
          addrs.length ? addrs.map(a => h('div', { style: 'padding:8px 0;border-bottom:1px solid #eef1f4;' + (a.archived ? 'opacity:.5' : '') },
            h('div.row', h('b', { style: 'flex:1' }, (a.label ? a.label + '：' : '') + a.address), a.archived ? chip('已封存') : h('a.btn.sm', { href: '#/equipment/' + a.id }, `設備 ${a.unit_count} 台`),
              h('button.btn.sm.ghost.w', { onclick: () => addrDialog(a) }, '編輯'), h('button.btn.sm.ghost.w', { onclick: async () => { try { await post(`/api/addresses/${a.id}/${a.archived ? 'restore' : 'archive'}`); reload(); } catch (e) { fail(e); } } }, a.archived ? '還原' : '封存')),
            a.access_note ? h('div.small.muted', '門禁/備註：' + a.access_note) : null)) : empty('尚無地址'))),
      h('div.card', h('header', h('h2', '案件歷史')), c.cases.length ? h('table.t', h('tbody', c.cases.map(k => h('tr.click', { onclick: () => (location.hash = '#/cases/' + k.id) }, h('td', k.case_no), h('td', k.title || '—'), h('td.muted', k.service_type), h('td', chip({ open: '進行中', closed: '已結案', cancelled: '已取消' }[k.status], k.status === 'open' ? 'info' : 'mute')), h('td.muted.small', (k.created_at || '').slice(0, 10)))))) : empty('還沒有案件')));
  }
  function editDialog(c) {
    const b = h('div', h('div.grid2', field('客戶名稱', inp('name', c.name), true), field('類型', sel('type', [['individual', '個人'], ['company', '公司 / 社區']], c.type))),
      h('div.grid2', field('電話', inp('phone', c.phone)), field('聯絡人', inp('contact', c.contact))), field('Email', inp('email', c.email)), field('備註', h('textarea', { name: 'notes' }, c.notes)));
    dialog({ title: '編輯客戶', body: b, actions: [{ label: '取消', onclick() { } }, { label: '儲存', kind: 'pri', async onclick() {
      await patch('/api/customers/' + id, { name: val(b, 'name'), type: val(b, 'type'), phone: val(b, 'phone'), contact: val(b, 'contact'), email: val(b, 'email'), notes: val(b, 'notes') }); reload(); } }] });
  }
  function addrDialog(a) {
    const b = h('div', field('名稱（選填）', inp('label', a?.label, { placeholder: '例：住家 / 辦公室 / 老家' })), field('地址', inp('address', a?.address), true), field('門禁 / 停車 / 注意事項', inp('access_note', a?.access_note)),
      h('div.grid2', field('現場聯絡人', inp('contact_name', a?.contact_name)), field('現場電話', inp('contact_phone', a?.contact_phone))));
    dialog({ title: a ? '編輯地址' : '新增服務地址', body: b, actions: [{ label: '取消', onclick() { } }, { label: '儲存', kind: 'pri', async onclick() {
      const body = Object.fromEntries(['label', 'address', 'access_note', 'contact_name', 'contact_phone'].map(k => [k, val(b, k)]));
      if (!body.address.trim()) { toast('請填寫地址', 'err'); return false; }
      a ? await patch('/api/addresses/' + a.id, body) : await post(`/api/customers/${id}/addresses`, body); reload(); } }] });
  }
  draw(await get('/api/customers/' + id));
}
