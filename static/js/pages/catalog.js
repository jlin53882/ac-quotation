import { del, get, post, put } from '../api.js';
import { chip, chipBar, errorBox, confirmBox, dialog, empty, fail, field, h, inp, money, respList, sel, toast, val } from '../ui.js';

export default async function (root, ctx) {
  const settings = await get('/api/settings');
  const types = settings.service_types.split(','), units = settings.units.split(',');
  const box = h('div'); let q = '', seg = '';
  let all = [], seqN = 0, loaded = false;
  async function load() {
    const seq = ++seqN; loaded = false; let items;
    try { items = (await get('/api/catalog?q=' + encodeURIComponent(q))).items; } catch (e) { if (ctx.alive() && seq === seqN) box.replaceChildren(errorBox(e, load)); return; }
    if (!ctx.alive() || seq !== seqN) return;
    all = items; loaded = true; draw();
  }
  function draw() {
    if (!loaded) return;
    const items = seg ? all.filter(c => c.service_type === seg) : all;
    box.replaceChildren(respList({ rows: items, none: '沒有常用項目', numCols: [2, 4],
      head: ['項目', '類型', '預設單價', '單位', '成本', '狀態', ''],
      cells: (c) => [[h('b', c.name), c.description ? h('div.small.muted', c.description) : null], c.service_type, c.default_price == null ? '待估價' : money(c.default_price), c.unit, { c: c.cost == null ? '—' : money(c.cost), cls: '.muted' }, c.active ? chip('啟用', 'ok') : chip('停用'), { c: h('button.btn.sm', { onclick: () => edit(c) }, '編輯'), cls: '.right.w' }],
      card: (c) => ({ top: c.service_type || '未分類', badge: c.active ? chip('啟用', 'ok') : chip('停用'), title: c.name, sub: c.description || null,
        meta: [['預設單價', c.default_price == null ? '待估價' : money(c.default_price)], ['單位', c.unit || '—'], ['成本', c.cost == null ? '—' : money(c.cost)]], foot: h('div.rc-line.w', h('button.btn.sm', { onclick: () => edit(c) }, '編輯')) }) }));
  }
  function edit(c) {
    const b = h('div', field('項目名稱', inp('name', c?.name), true), h('div.grid3', field('類型', sel('service_type', ['', ...types], c?.service_type || '')), field('單位', sel('unit', units, c?.unit || '式')), field('預設單價（留空＝待估價）', inp('default_price', c?.default_price ?? '', { type: 'number', min: 0 }))),
      field('說明', inp('description', c?.description)), field('內部成本（客戶看不到）', inp('cost', c?.cost ?? '', { type: 'number', min: 0 })), h('label.row', h('input', { type: 'checkbox', name: 'active', checked: c ? !!c.active : true, style: 'width:auto' }), '啟用'));
    dialog({ full: true, title: c ? '編輯項目' : '新增常用項目', body: b, actions: [c ? { label: '刪除', kind: 'danger', async onclick() { if (!await confirmBox('刪除項目', '已寫入報價的內容不受影響（報價是複製價格）。', '刪除', 'danger')) return false; await del('/api/catalog/' + c.id); load(); } } : null,
      { label: '取消', onclick() { } }, { label: '儲存', kind: 'pri', async onclick() {
        const num = (k) => val(b, k) === '' ? null : Math.round(Number(val(b, k)));
        const body = { name: val(b, 'name').trim(), service_type: val(b, 'service_type'), unit: val(b, 'unit'), default_price: num('default_price'), description: val(b, 'description'), cost: num('cost'), active: b.querySelector('[name=active]').checked };
        if (!body.name) { toast('請填寫名稱', 'err'); return false; }
        c ? await put('/api/catalog/' + c.id, body) : await post('/api/catalog', body); load(); } }].filter(Boolean) });
  }
  root.append(h('div.topbar', h('h1', '常用項目'), h('div.grow'), h('button.btn.pri.w', { onclick: () => edit() }, '＋ 新增項目')),
    h('div.banner.info', '常用項目只是「快速帶入」的預設值，加入報價後價格會被複製，之後調整這裡的價格不會影響既有報價。'),
    chipBar([['', '全部'], ...types.map(t => [t, t])], seg, (v) => { seg = v; draw(); }),
    h('div.row', { style: 'margin-bottom:12px' }, h('input', { placeholder: '搜尋', style: 'max-width:300px', oninput: (e) => { q = e.target.value; seqN++; loaded = false; clearTimeout(box._t); box._t = setTimeout(load, 250); } })), h('div.card', box));
  await load();
}
