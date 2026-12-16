import { get, patch, post, uuid } from '../api.js';
import { chip, confirmBox, dialog, empty, fail, field, h, inp, sel, toast, val, woChip, dt, day, topbarMenu } from '../ui.js';
import { photoGrid, uploadDialog } from '../photos.js';

const KIND = { one_to_one: '一對一', one_to_two: '一對二', multi: '多聯式' };
const TYPE = { indoor: '室內機', outdoor: '室外機', standalone: '獨立機（窗型/移動式）' };
const ST = { active: ['使用中', 'ok'], inactive: ['停用', 'mute'], retired: ['已退役', 'mute'], unverified: ['待確認', 'warn'] };
const FIELDS = [['location', '位置', '客廳'], ['floor', '樓層', ''], ['brand', '品牌', ''], ['model', '型號', ''], ['serial', '序號', ''], ['capacity', '容量 / 噸數', ''], ['refrigerant', '冷媒', 'R32'], ['installed_on', '安裝日期', ''], ['warranty_until', '保固至', '']];

export default async function (root, ctx) {
  const aid = Number(ctx.params[0]);
  const settings = await get('/api/settings');
  const cats = settings.photo_categories.split(',').filter(Boolean);
  const box = h('div'); root.append(box);
  const reload = async () => { const d = await get(`/api/addresses/${aid}/equipment`); if (ctx.alive()) draw(d); };

  const node = (u) => h('div.node' + (u.unit_type === 'outdoor' ? '.out' : '') + (u.status === 'retired' ? '.retired' : ''), { onclick: () => unitDialog(u.id) },
    h('b', (u.unit_type === 'outdoor' ? '室外機 ' : '室內機 ') + (u.location || '')), h('div', [u.brand, u.model].filter(Boolean).join(' ') || '（未填型號）'), u.status !== 'active' ? chip(ST[u.status][0], ST[u.status][1]) : null);

  function draw(d) {
    const a = d.address;
    box.replaceChildren(
      topbarMenu(h('div.topbar', h('div', h('div.crumbs', h('a', { href: '#/equipment' }, '設備與履歷'), ' › ', a.customer_name), h('h1', (a.label ? a.label + '：' : '') + a.address)), h('div.grow'),
        h('a.btn', { href: '#/customers/' + a.customer_id }, '客戶資料'), h('a.btn.pri.w', { href: `#/cases/new?customer=${a.customer_id}` }, '＋ 新增案件'),
        h('button.btn.w', { onclick: () => systemDialog() }, '＋ 新增空調系統'), h('button.btn.w', { onclick: () => unitForm(null, 'standalone') }, '＋ 窗型 / 獨立機')), '＋ 新增設備'),
      h('div.banner.info', '系統與設備是「人工登錄」的現場資料（報價不會自動建立設備）。拓撲圖依「室外機—室內機」的關聯自動畫出。'),
      d.systems.length ? d.systems.map(s => h('div.sys' + (s.status === 'retired' ? '' : ''), { style: s.status === 'retired' ? 'opacity:.6' : '' },
        h('div.row', h('b', s.name), chip(KIND[s.kind], 'info'), s.status === 'retired' ? chip('已退役') : null, h('div', { style: 'flex:1' }), h('button.btn.sm.w', { onclick: () => unitForm(s) }, '＋ 加機組'),
          s.status === 'active' ? h('button.btn.sm.ghost.w', { onclick: async () => { if (await confirmBox('退役整個系統', '系統內所有機組都會標記為退役（保留歷史）。', '退役', 'danger')) { await patch('/api/systems/' + s.id, { status: 'retired' }); reload(); } } }, '退役系統') : null),
        s.notes ? h('div.small.muted', s.notes) : null, topo(s)))
        : empty('這個地址還沒有登錄空調系統'),
      d.standalone.length ? h('div.card', h('header', h('h2', '獨立機（窗型 / 移動式）')), h('div.row', d.standalone.map(u => h('div.node', { onclick: () => unitDialog(u.id) }, h('b', u.location || '獨立機'), h('div', [u.brand, u.model].filter(Boolean).join(' ') || '（未填型號）'), u.status !== 'active' ? chip(ST[u.status][0], ST[u.status][1]) : null)))) : null,
      h('div.card', h('header', h('h2', '地點照片（外觀 / 機房 / 環境）'), h('button.btn.sm.w', { onclick: () => uploadDialog({ targetType: 'address', targetId: aid, categories: cats, defaultCategory: '安裝環境', onDone: reload }) }, '＋ 上傳照片')), photoGrid(d.photos, { onChange: reload })));
  }
  function topo(s) {
    const outs = s.units.filter(u => u.unit_type === 'outdoor'), ins = s.units.filter(u => u.unit_type === 'indoor');
    if (!s.units.length) return h('div.muted.small', '尚無機組');
    const left = outs.length ? h('div', outs.map(node)) : h('div.node.out', { style: 'border-style:dashed' }, '（未登錄室外機）');
    return h('div.topo', left, h('div.links', ins.length ? ins.map(node) : [h('div.muted.small', '尚無室內機')]));
  }

  function unitForm(system, forceType) {
    const type = sel('unit_type', forceType ? [['standalone', TYPE.standalone]] : [['indoor', '室內機'], ['outdoor', '室外機']], forceType || 'indoor');
    const b = h('div', field('類型', type), h('div.grid2', FIELDS.map(([k, l, ph]) => field(l, inp(k, '', { placeholder: ph, type: k.endsWith('_on') || k === 'warranty_until' ? 'date' : 'text' })))), field('備註', h('textarea', { name: 'notes' })));
    dialog({ title: system ? `新增機組 — ${system.name}` : '新增獨立機', body: b, wide: true, actions: [{ label: '取消', onclick() { } }, { label: '儲存', kind: 'pri', async onclick() {
      const body = { unit_type: val(b, 'unit_type'), notes: val(b, 'notes'), ...Object.fromEntries(FIELDS.map(([k]) => [k, val(b, k)])), system_id: system ? system.id : null };
      await post(`/api/addresses/${aid}/units`, body); toast('已新增', 'ok'); reload(); } }] });
  }
  function systemDialog() {
    const name = inp('name', '', { placeholder: '例：客廳 / 主臥+次臥' }), kind = sel('kind', Object.entries(KIND), 'one_to_one');
    const rows = h('div'); const ins = [];
    const addRow = (type) => { const r = { type, loc: inp('loc', '', { placeholder: '位置' }), brand: inp('brand', '', { placeholder: '品牌' }), model: inp('model', '', { placeholder: '型號' }) }; ins.push(r);
      rows.append(h('div.row', { style: 'margin-bottom:6px' }, chip(TYPE[type], type === 'outdoor' ? 'warn' : 'info'), r.loc, r.brand, r.model, h('button.btn.sm.ghost', { onclick: (e) => { ins.splice(ins.indexOf(r), 1); e.target.closest('.row').remove(); } }, '✕'))); };
    addRow('outdoor'); addRow('indoor');
    dialog({ title: '新增空調系統', wide: true, body: h('div', h('div.grid2', field('系統名稱', name, true), field('型式', kind, false, '一對二＝1 室外機帶 2 室內機；多聯式＝1 室外機帶多台室內機')), h('div', { style: 'margin:8px 0' }, rows),
      h('div.row', h('button.btn.sm', { onclick: () => addRow('indoor') }, '＋ 室內機'), h('button.btn.sm', { onclick: () => addRow('outdoor') }, '＋ 室外機'))),
      actions: [{ label: '取消', onclick() { } }, { label: '建立', kind: 'pri', async onclick() {
        if (!name.value.trim()) { toast('請填寫系統名稱', 'err'); return false; }
        const units = ins.map(r => ({ unit_type: r.type, location: r.loc.value, brand: r.brand.value, model: r.model.value }));
        await post(`/api/addresses/${aid}/systems`, { name: name.value, kind: kind.value, units }, { idem: uuid() }); toast('已建立', 'ok'); reload(); } }] });
  }
  async function unitDialog(uid) {
    const u = await get('/api/units/' + uid);
    const b = h('div', h('div.row', chip(TYPE[u.unit_type].split('（')[0], 'info'), chip(ST[u.status][0], ST[u.status][1]), u.replaced_by_unit_id ? h('span.muted.small', '已由機組 #' + u.replaced_by_unit_id + ' 汰換') : null),
      h('div.grid2', { style: 'margin-top:8px' }, FIELDS.map(([k, l]) => field(l, inp(k, u[k], { type: k.endsWith('_on') || k === 'warranty_until' ? 'date' : 'text' })))), field('備註', h('textarea', { name: 'notes' }, u.notes)),
      h('h3', { style: 'margin:10px 0 6px' }, '施工 / 保養履歷'), u.history.length ? h('table.t', h('tbody', u.history.map(x => h('tr', h('td', h('a', { href: '#/cases/' + x.case_id, onclick: () => d.close() }, x.case_no)), h('td', x.title), h('td.muted.small', x.scheduled_date ? day(x.scheduled_date) : '未排程'), h('td', woChip(x.status)))))) : h('div.muted.small', '尚無紀錄'),
      h('h3', { style: 'margin:10px 0 6px' }, '照片'), photoGrid(u.photos.map(p => ({ ...p })), { canEdit: false }),
      h('div.row.w', { style: 'margin-top:8px' }, h('button.btn.sm', { onclick: () => { d.close(); uploadDialog({ targetType: 'unit', targetId: uid, categories: cats, defaultCategory: '銘牌', onDone: reload }); } }, '＋ 上傳照片')));
    const d = dialog({ title: '機組資料', body: b, wide: true, actions: [
      u.status !== 'retired' && !document.body.classList.contains('viewer') ? { label: '汰換（換新機）', onclick: () => { setTimeout(() => replaceDialog(u), 0); } } : null,
      u.status !== 'retired' && !document.body.classList.contains('viewer') ? { label: '退役', kind: 'danger', async onclick() { const r = prompt('退役原因（例：拆除、報廢）') ; if (r === null) return false; await post(`/api/units/${uid}/retire`, { reason: r }); reload(); } } : null,
      { label: '關閉', onclick() { } }, document.body.classList.contains('viewer') ? null : { label: '儲存', kind: 'pri', async onclick() {
        await patch('/api/units/' + uid, Object.fromEntries([...FIELDS.map(([k]) => [k, val(b, k)]), ['notes', val(b, 'notes')]])); toast('已儲存', 'ok'); reload(); } }].filter(Boolean) });
  }
  function replaceDialog(u) {
    const b = h('div', h('div.banner.info', '舊機會標記為退役並保留歷史，新機沿用同一系統位置。'), h('div.grid2', FIELDS.map(([k, l]) => field(l, inp(k, k === 'location' ? u.location : '', { type: k.endsWith('_on') || k === 'warranty_until' ? 'date' : 'text' })))));
    dialog({ title: '汰換機組', body: b, wide: true, actions: [{ label: '取消', onclick() { } }, { label: '確定汰換', kind: 'pri', async onclick() {
      await post(`/api/units/${u.id}/replace`, { unit_type: u.unit_type, ...Object.fromEntries(FIELDS.map(([k]) => [k, val(b, k)])) }); toast('已汰換', 'ok'); reload(); } }] });
  }
  const d0 = await get(`/api/addresses/${aid}/equipment`);
  if (!ctx.alive()) return;
  draw(d0);
  if (ctx.query.get('new') && ctx.user.role !== 'viewer') { history.replaceState(null, '', '#/equipment/' + aid); systemDialog(); }   // 從設備列表「建立設備資料」進來：直接開新增視窗
}
