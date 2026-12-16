import { ApiError, get, post, uuid } from '../api.js';
import { confirmBox, dialog, empty, fail, field, h, inp, day, phoneLink, respList, sel, toast, val } from '../ui.js';

export function customerDialog(onDone) {
  const b = h('div', h('div.grid2', field('客戶名稱', inp('name'), true), field('類型', sel('type', [['individual', '個人'], ['company', '公司 / 社區']], 'individual'))),
    h('div.grid2', field('電話', inp('phone', '', { type: 'tel' })), field('聯絡人', inp('contact'))), field('Email', inp('email', '', { type: 'email' })),
    field('第一個服務地址（可稍後補）', inp('address')), field('備註', h('textarea', { name: 'notes' })));
  let key = uuid();
  dialog({ full: true, title: '新增客戶', body: b, actions: [{ label: '取消', onclick() { } }, { label: '儲存', kind: 'pri', async onclick() {
    const body = { name: val(b, 'name').trim(), type: val(b, 'type'), phone: val(b, 'phone'), contact: val(b, 'contact'), email: val(b, 'email'), address: val(b, 'address'), notes: val(b, 'notes') };
    if (!body.name) { toast('請填寫客戶名稱', 'err'); return false; }
    try { const r = await post('/api/customers', body, { idem: key }); toast('已新增', 'ok'); onDone && onDone(r); }
    catch (e) {
      if (e instanceof ApiError && e.detail && e.detail.code === 'duplicate') {
        const same = e.detail.duplicates.map(d => `${d.name}（${d.phone}）`).join('、');
        if (!await confirmBox('可能是重複客戶', `電話與既有客戶相同：${same}。仍要新增嗎？`, '仍要新增')) return false;
        key = uuid(); const r = await post('/api/customers', { ...body, confirm_duplicate: true }, { idem: key }); toast('已新增', 'ok'); onDone && onDone(r);
      } else throw e;
    }
  } }] });
}

export default async function (root, ctx) {
  const st = { q: '', archived: 0 }; const box = h('div');
  async function load() {
    const { items } = await get(`/api/customers?q=${encodeURIComponent(st.q)}&archived=${st.archived}`);
    if (!ctx.alive()) return;
    box.replaceChildren(respList({ rows: items, none: st.q ? '找不到符合的客戶' : '還沒有客戶', onRow: (c) => (location.hash = '#/customers/' + c.id),
      head: ['客戶', '電話', '地址', '設備', '案件', '最近服務'],
      cells: (c) => [[h('b', c.name), c.type === 'company' ? h('span.chip.info', { style: 'margin-left:6px' }, '公司') : null, h('div.small.muted', c.contact)], c.phone || '—', c.address_count + ' 處', c.unit_count + ' 台', c.case_count, { c: day(c.last_service) || '—', cls: '.muted' }],
      card: (c) => ({ top: c.type === 'company' ? '公司 / 社區' : '個人', title: c.name, sub: c.contact && c.contact !== c.name ? c.contact : null,
        lines: c.phone ? h('div.rc-line', phoneLink(c.phone, { stop: true })) : null,
        mini: [[c.address_count + ' 處', '服務地址'], [c.unit_count ? c.unit_count + ' 台' : '—', '設備機組'], [c.case_count + ' 件', '歷史案件']],
        meta: [['最近服務', day(c.last_service) || '—']] }) }));
  }
  root.append(h('div.topbar', h('h1', '客戶'), h('div.grow'), h('button.btn.pri.w', { onclick: () => customerDialog((r) => (location.hash = '#/customers/' + r.id)) }, '＋ 新增客戶')),
    h('div.row', { style: 'margin-bottom:12px' }, h('input', { placeholder: '搜尋 姓名 / 電話 / 地址', style: 'max-width:320px', oninput: (e) => { st.q = e.target.value; clearTimeout(box._t); box._t = setTimeout(load, 250); } }),
      h('label.row', h('input', { type: 'checkbox', style: 'width:auto', onchange: (e) => { st.archived = e.target.checked ? 1 : 0; load(); } }), '顯示已封存')),
    h('div.card', box));
  await load();
}
