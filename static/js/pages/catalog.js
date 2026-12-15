import { del, get, post, put } from '../api.js';
import { chip, confirmBox, dialog, empty, fail, field, h, inp, money, sel, toast, val } from '../ui.js';

export default async function (root, ctx) {
  const settings = await get('/api/settings');
  const types = settings.service_types.split(','), units = settings.units.split(',');
  const box = h('div'); let q = '';
  async function load() {
    const { items } = await get('/api/catalog?q=' + encodeURIComponent(q));
    if (!ctx.alive()) return;
    box.replaceChildren(items.length ? h('table.t', h('thead', h('tr', ['項目', '類型', '預設單價', '單位', '成本', '狀態', ''].map((t, i) => h('th' + (i === 2 || i === 4 ? '.num' : ''), t)))),
      h('tbody', items.map(c => h('tr', h('td', h('b', c.name), c.description ? h('div.small.muted', c.description) : null), h('td', c.service_type), h('td.num', c.default_price == null ? '待估價' : money(c.default_price)), h('td', c.unit),
        h('td.num.muted', c.cost == null ? '—' : money(c.cost)), h('td', c.active ? chip('啟用', 'ok') : chip('停用')), h('td.right.w', h('button.btn.sm', { onclick: () => edit(c) }, '編輯')))))) : empty('沒有常用項目'));
  }
  function edit(c) {
    const b = h('div', field('項目名稱', inp('name', c?.name), true), h('div.grid3', field('類型', sel('service_type', ['', ...types], c?.service_type || '')), field('單位', sel('unit', units, c?.unit || '式')), field('預設單價（留空＝待估價）', inp('default_price', c?.default_price ?? '', { type: 'number', min: 0 }))),
      field('說明', inp('description', c?.description)), field('內部成本（客戶看不到）', inp('cost', c?.cost ?? '', { type: 'number', min: 0 })), h('label.row', h('input', { type: 'checkbox', name: 'active', checked: c ? !!c.active : true, style: 'width:auto' }), '啟用'));
    dialog({ title: c ? '編輯項目' : '新增常用項目', body: b, actions: [c ? { label: '刪除', kind: 'danger', async onclick() { if (!await confirmBox('刪除項目', '已寫入報價的內容不受影響（報價是複製價格）。', '刪除', 'danger')) return false; await del('/api/catalog/' + c.id); load(); } } : null,
      { label: '取消', onclick() { } }, { label: '儲存', kind: 'pri', async onclick() {
        const num = (k) => val(b, k) === '' ? null : Math.round(Number(val(b, k)));
        const body = { name: val(b, 'name').trim(), service_type: val(b, 'service_type'), unit: val(b, 'unit'), default_price: num('default_price'), description: val(b, 'description'), cost: num('cost'), active: b.querySelector('[name=active]').checked };
        if (!body.name) { toast('請填寫名稱', 'err'); return false; }
        c ? await put('/api/catalog/' + c.id, body) : await post('/api/catalog', body); load(); } }].filter(Boolean) });
  }
  root.append(h('div.topbar', h('h1', '常用項目'), h('div.grow'), h('button.btn.pri.w', { onclick: () => edit() }, '＋ 新增項目')),
    h('div.banner.info', '常用項目只是「快速帶入」的預設值，加入報價後價格會被複製，之後調整這裡的價格不會影響既有報價。'),
    h('div.row', { style: 'margin-bottom:12px' }, h('input', { placeholder: '搜尋', style: 'max-width:300px', oninput: (e) => { q = e.target.value; clearTimeout(box._t); box._t = setTimeout(load, 250); } })), h('div.card', box));
  await load();
}
