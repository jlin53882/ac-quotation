import { del, download, get, patch, post, put } from '../api.js';
import { chip, confirmBox, dialog, empty, fail, field, h, inp, sel, respList, toast, val, dt } from '../ui.js';

const ROLE = { admin: '管理者', staff: '行政 / 報價', tech: '技師', viewer: '檢視者' };
const KEYS = [['company_name', '公司名稱'], ['company_phone', '電話'], ['company_address', '地址'], ['company_tax_id', '統一編號'], ['tax_rate', '預設營業稅率（0.05 = 5%）'], ['default_validity_days', '報價預設有效天數'], ['followup_months', '回訪提醒：幾個月沒服務'],
  ['default_payment_terms', '預設付款條件'], ['default_warranty_text', '預設保固說明'], ['default_customer_note', '預設給客戶的備註'], ['service_types', '服務類型（逗號分隔）'], ['photo_categories', '照片分類（逗號分隔）'], ['units', '單位（逗號分隔）']];

function parseCSV(text) {
  const rows = []; let row = [], cur = '', q = false;
  text = text.replace(/^﻿/, '');
  for (let i = 0; i < text.length; i++) {
    const c = text[i];
    if (q) { if (c === '"') { if (text[i + 1] === '"') { cur += '"'; i++; } else q = false; } else cur += c; }
    else if (c === '"') q = true; else if (c === ',') { row.push(cur); cur = ''; }
    else if (c === '\n' || c === '\r') { if (c === '\r' && text[i + 1] === '\n') i++; row.push(cur); cur = ''; if (row.some(x => x.trim())) rows.push(row); row = []; }
    else cur += c;
  }
  row.push(cur); if (row.some(x => x.trim())) rows.push(row);
  return rows;
}
const HEAD = { name: ['name', '客戶名稱', '姓名', '名稱', '客戶'], phone: ['phone', '電話', '手機'], contact: ['contact', '聯絡人'], email: ['email', 'e-mail', '信箱'], address: ['address', '地址'] };

export default async function (root, ctx) {
  const isAdmin = ctx.user.role === 'admin';
  const tabs = [['general', '公司與預設', true], ['users', '使用者與角色', isAdmin], ['import', '資料匯入 / 匯出', true]].filter(t => t[2]);
  let cur = 'general'; const body = h('div');
  const bar = h('div.tabs'); const drawTabs = () => bar.replaceChildren(...tabs.map(([k, t]) => h('button' + (k === cur ? '.on' : ''), { onclick: () => { cur = k; drawTabs(); show(); } }, t)));
  async function show() { body.replaceChildren(h('div.spin', '載入中…')); const f = { general, users, import: imp }[cur]; body.replaceChildren(await f()); }

  async function general() {
    const s = await get('/api/settings');
    const form = h('div.card', h('div.grid2', KEYS.map(([k, l]) => field(l, k.startsWith('default_') && k !== 'default_validity_days' ? h('textarea', { name: k }, s[k] || '') : inp(k, s[k] || '', { disabled: !isAdmin })))),
      isAdmin ? h('button.btn.pri', { onclick: async () => { try { await put('/api/settings', Object.fromEntries(KEYS.map(([k]) => [k, val(form, k)]))); toast('已儲存', 'ok'); } catch (e) { fail(e); } } }, '儲存設定') : h('div.muted', '只有管理者可修改設定'));
    return form;
  }
  const toggleBtn = (u) => u.id === ctx.user.id ? null : h('button.btn.sm' + (u.active ? '.danger' : ''), { onclick: async () => {
    if (u.active && !await confirmBox('停用帳號', `「${u.display_name || u.username}」會立刻被登出，之後不能登入（資料與紀錄保留，可再啟用）。`, '停用', 'danger')) return;
    try { await patch('/api/users/' + u.id, { active: !u.active }); toast(u.active ? '已停用' : '已啟用', 'ok'); show(); } catch (e) { fail(e); } } }, u.active ? '停用' : '啟用');
  async function users() {
    const { items } = await get('/api/users');
    const wrap = h('div.card', h('header', h('h2', '使用者'), h('button.btn.pri', { onclick: () => userDialog() }, '＋ 新增使用者')),
      respList({ rows: items, head: ['帳號', '名稱', '角色', '狀態', '最近登入', ''],
        cells: (u) => [u.username, u.display_name, chip(ROLE[u.role] || u.role, u.role === 'admin' ? 'warn' : 'info'), u.active ? chip('啟用', 'ok') : chip('已停用', 'mute'), { c: u.last_login_at ? u.last_login_at.slice(0, 16) : '從未登入', cls: '.muted' }, { c: h('div.nowrap', h('button.btn.sm', { onclick: () => userDialog(u) }, '編輯'), ' ', toggleBtn(u)), cls: '.right' }],
        card: (u) => ({ top: u.username, badge: u.active ? chip('啟用', 'ok') : chip('已停用', 'mute'), title: u.display_name, meta: [['角色', ROLE[u.role] || u.role], ['最近登入', u.last_login_at ? u.last_login_at.slice(0, 16) : '從未登入']],
          foot: h('div.rc-line.row2', h('button.btn.sm', { onclick: () => userDialog(u) }, '編輯'), toggleBtn(u)) }) }),
      h('div.small.muted', { style: 'margin-top:10px' }, '角色說明：管理者＝全部權限；行政/報價＝客戶、報價、排程、收款（不能管使用者與設定）；技師＝只看自己被指派的工單，看不到任何價格；檢視者＝唯讀。'));
    return wrap;
  }
  function userDialog(u) {
    const b = h('div', field('帳號', inp('username', u?.username, { disabled: !!u }), true), field('顯示名稱', inp('display_name', u?.display_name)), field('角色', sel('role', Object.entries(ROLE), u?.role || 'staff')),
      field(u ? '重設密碼（留空不變）' : '密碼（至少 8 碼）', inp('password', '', { type: 'password', autocomplete: 'new-password' }), !u));
    dialog({ full: true, title: u ? '編輯使用者' : '新增使用者', body: b, actions: [u ? { label: '刪除', kind: 'danger', async onclick() { if (!await confirmBox('刪除使用者', '已有工單或案件紀錄的帳號無法刪除。', '刪除', 'danger')) return false; await del('/api/users/' + u.id); show(); } } : null,
      { label: '取消', onclick() { } }, { label: '儲存', kind: 'pri', async onclick() {
        const body = { display_name: val(b, 'display_name'), role: val(b, 'role') }; const pw = val(b, 'password');
        if (u) { if (pw) body.password = pw; await patch('/api/users/' + u.id, body); } else await post('/api/users', { ...body, username: val(b, 'username').trim(), password: pw });
        toast('已儲存', 'ok'); show(); } }].filter(Boolean) });
  }
  async function imp() {
    const out = h('div'); let rows = [];
    const file = h('input', { type: 'file', accept: '.csv,text/csv', onchange: async (e) => {
      const f = e.target.files[0]; if (!f) return;
      const table = parseCSV(await f.text()); if (table.length < 2) { toast('檔案沒有資料列', 'err'); return; }
      const head = table[0].map(x => x.trim().toLowerCase()); const idx = {};
      for (const [k, names] of Object.entries(HEAD)) idx[k] = head.findIndex(x => names.includes(x));
      if (idx.name < 0) { toast('找不到「客戶名稱」欄位', 'err'); return; }
      rows = table.slice(1).map(r => Object.fromEntries(Object.keys(HEAD).map(k => [k, idx[k] >= 0 ? (r[idx[k]] || '').trim() : ''])));
      try {
        const r = await post('/api/import/customers', { rows, dry_run: true });
        const ok = r.results.filter(x => x.status === 'ok').length;
        out.replaceChildren(h('div.banner.info', `共 ${rows.length} 列：可匯入 ${ok}、重複略過 ${r.results.filter(x => x.status === 'duplicate').length}、錯誤 ${r.results.filter(x => x.status === 'error').length}`),
          h('table.t', h('tbody', r.results.filter(x => x.status !== 'ok').slice(0, 50).map(x => h('tr', h('td', '第 ' + x.row + ' 列'), h('td', chip(x.status === 'duplicate' ? '重複' : '錯誤', x.status === 'error' ? 'bad' : 'warn')), h('td', x.message))))),
          ok ? h('button.btn.pri', { style: 'margin-top:10px', onclick: async () => { try { const r2 = await post('/api/import/customers', { rows, dry_run: false }); toast(`已匯入 ${r2.created} 位客戶`, 'ok'); out.replaceChildren(h('div.banner.ok', `已匯入 ${r2.created} 位客戶`)); } catch (er) { fail(er); } } }, `確認匯入 ${ok} 位客戶`) : null);
      } catch (er) { fail(er); }
    } });
    return h('div', h('div.card', h('header', h('h2', '匯入客戶（CSV）')), h('p.muted', '欄位：客戶名稱（必填）、電話、聯絡人、Email、地址。以電話判斷重複，重複的會略過。會先預覽，確認後才寫入。'), file, out),
      h('div.card', h('header', h('h2', '匯出')), h('div.row', h('button.btn', { onclick: () => download('/api/export/customers.csv', 'customers.csv').catch(fail) }, '下載客戶 CSV'),
        isAdmin ? h('button.btn', { onclick: () => download('/api/backup', 'ac-quotation-backup-' + new Date().toISOString().slice(0, 10) + '.db').then(() => toast('備份已下載', 'ok')).catch(fail) }, '下載資料庫備份') : null),
        isAdmin ? h('div.small.muted', { style: 'margin-top:8px' }, '資料庫備份包含全部客戶與報價資料（不含照片檔案），請妥善保管，勿傳到公開位置。') : null));
  }
  root.append(h('div.topbar', h('h1', '設定與匯入')), bar, body);
  drawTabs(); await show();
}
