import { ApiError, get, post, uuid } from '../api.js';
import { SOURCES, confirmBox, dialog, fail, field, h, inp, sel, toast, val } from '../ui.js';

export default async function (root, ctx) {
  const settings = await get('/api/settings');
  const types = (settings.service_types || '').split(',').filter(Boolean);
  const S = { customer: null, addresses: [], newCustomer: false };
  const idem = { cust: uuid(), case: uuid(), quote: uuid() };
  const pickBox = h('div'), addrBox = h('div');
  const form = h('div.card');

  async function pick(c) {
    const d = await get('/api/customers/' + c.id);
    S.customer = d; S.addresses = d.addresses.filter(a => !a.archived); S.newCustomer = false; renderPick(); renderAddr();
  }
  function renderPick() {
    pickBox.replaceChildren();
    if (S.customer) {
      pickBox.append(h('div.row', h('b', S.customer.name), h('span.muted', S.customer.phone || ''), h('button.btn.sm', { onclick: () => { S.customer = null; S.addresses = []; renderPick(); renderAddr(); } }, '換一位')));
      return;
    }
    if (S.newCustomer) {
      pickBox.append(h('div.grid3', field('客戶名稱', inp('cname'), true), field('電話', inp('cphone', '', { type: 'tel' })), field('聯絡人', inp('ccontact'))),
        h('button.btn.sm', { onclick: () => { S.newCustomer = false; renderPick(); renderAddr(); } }, '改為搜尋既有客戶'));
      return;
    }
    const list = h('div', { style: 'margin-top:6px' });
    const box = h('input', { placeholder: '輸入姓名、電話或地址搜尋既有客戶…', oninput: async (e) => {
      const q = e.target.value.trim(); if (!q) { list.replaceChildren(); return; }
      const { items } = await get('/api/customers?q=' + encodeURIComponent(q));
      list.replaceChildren(...items.slice(0, 8).map(c => h('div.row', { style: 'padding:6px 4px;border-bottom:1px solid #eef1f4;cursor:pointer', onclick: () => pick(c) },
        h('b', c.name), h('span.muted.small', c.phone), h('span.muted.small', c.address_count + ' 個地址'))), items.length ? null : h('div.muted.small', '找不到，可改為「新客戶」'));
    } });
    pickBox.append(box, list, h('button.btn.sm', { style: 'margin-top:8px', onclick: () => { S.newCustomer = true; renderPick(); renderAddr(); } }, '＋ 新客戶'));
  }
  function renderAddr() {
    addrBox.replaceChildren();
    if (!S.customer && !S.newCustomer) { addrBox.append(h('div.muted', '請先選擇客戶')); return; }
    const opts = S.addresses.map(a => [a.id, (a.label ? a.label + '：' : '') + a.address]);
    if (S.customer && opts.length) {
      // 選單在手機會截斷長地址 → 下方再顯示完整地址
      const full = h('div.small.muted.addr-full', opts[0][1]);
      addrBox.append(sel('addr', [...opts, ['new', '＋ 新增另一個地址']], opts[0][0], { onchange: (e) => { newAddr.classList.toggle('hidden', e.target.value !== 'new'); const o = opts.find(x => String(x[0]) === e.target.value); full.textContent = o ? o[1] : ''; } }), full);
    }
    const newAddr = h('div', { class: S.customer && opts.length ? 'hidden' : '' }, field('服務地址', inp('naddr', '', { placeholder: '例：台北市信義區松仁路 1 號 8 樓' }), true), field('門禁/停車備註', inp('anote')));
    addrBox.append(newAddr);
  }

  async function create(startQuote) {
    const need = (c, m) => { if (!c) throw new Error(m); };
    let cid, aid;
    if (S.newCustomer) {
      const name = val(form, 'cname').trim(); need(name, '請填寫客戶名稱');
      const address = val(form, 'naddr').trim(); need(address, '請填寫服務地址');
      const body = { name, phone: val(form, 'cphone'), contact: val(form, 'ccontact'), address };
      let r;
      try { r = await post('/api/customers', body, { idem: idem.cust }); }
      catch (e) {
        if (e instanceof ApiError && e.detail && e.detail.code === 'duplicate') {
          const names = e.detail.duplicates.map(d => `${d.name}（${d.phone}）`).join('、');
          const ok = await confirmBox('可能是重複客戶', `電話與既有客戶相同：${names}。要仍建立新客戶嗎？（取消後可改選既有客戶）`, '仍要建立');
          if (!ok) return;
          idem.cust = uuid();
          r = await post('/api/customers', { ...body, confirm_duplicate: true }, { idem: idem.cust });
        } else throw e;
      }
      cid = r.id; aid = r.address_id;
    } else {
      need(S.customer, '請選擇客戶'); cid = S.customer.id;
      const sv = form.querySelector('[name=addr]');
      if (!sv || sv.value === 'new') {
        const address = val(form, 'naddr').trim(); need(address, '請填寫服務地址');
        aid = (await post(`/api/customers/${cid}/addresses`, { address, access_note: val(form, 'anote') })).id;
      } else aid = Number(sv.value);
    }
    const c = await post('/api/cases', { customer_id: cid, address_id: aid, service_type: val(form, 'stype'), source: val(form, 'source'), title: val(form, 'title'), description: val(form, 'desc') }, { idem: idem.case });
    if (startQuote) {
      const q = await post(`/api/cases/${c.id}/quotes`, { lines: [] }, { idem: idem.quote });
      location.hash = '#/quote/' + q.version_id;
    } else { toast('已建立案件 ' + c.case_no, 'ok'); location.hash = '#/cases/' + c.id; }
  }

  const go = (flag) => (e) => { e.target.disabled = true; create(flag).catch(fail).finally(() => { e.target.disabled = false; }); };
  form.append(
    h('h2', '1. 客戶'), pickBox, h('div', { style: 'height:14px' }),
    h('h2', '2. 服務地址'), addrBox, h('div', { style: 'height:14px' }),
    h('h2', '3. 這次要做什麼'),
    h('div.grid2', field('服務類型', sel('stype', [['', '（未分類）'], ...types], '')), field('來源', sel('source', [['', '（未填）'], ...SOURCES.map(x => [x, x])], ''))),
    field('案件名稱', inp('title', '', { placeholder: '例：客廳、主臥冷氣清洗' })),
    field('需求說明', h('textarea', { name: 'desc', placeholder: '客戶描述的狀況、希望的時間…' })),
    h('div.row.cta', h('button.btn.pri', { onclick: go(true) }, '建立並開始報價'), h('button.btn', { onclick: go(false) }, '只建立案件（稍後報價）'), h('a.btn.ghost', { href: '#/cases' }, '取消')));
  root.append(h('div.topbar', h('div', h('div.crumbs', '案件與報價'), h('h1', '新增案件'))), form);
  renderPick(); renderAddr();
  const pre = ctx.query.get('customer');
  if (pre) await pick({ id: Number(pre) });
}
