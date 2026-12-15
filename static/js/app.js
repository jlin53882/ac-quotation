// 外殼：導覽列、hash 路由、頁面生命週期
import { getLeaveGuard, setLeaveGuard } from './guard.js';
import { get, me, post, put } from './api.js';
import { confirmBox, dialog, fail, field, h, inp, toast } from './ui.js';

if (!localStorage.getItem('token')) location.href = '/login.html';
const user = me();
if (user && user.role === 'viewer') document.body.classList.add('viewer');

const NAV_OFFICE = [
  ['dashboard', '總覽', '▦'], ['cases', '案件與報價', '❐'], ['schedule', '施工排程', '▤'], ['customers', '客戶', '☺'],
  ['equipment', '設備與履歷', '❄'], ['payments', '收款', '＄'], ['reports', '報表與提醒', '◔'], ['catalog', '常用項目', '☰'], ['settings', '設定與匯入', '⚙'],
];
const NAV_TECH = [['tech', '我的工單', '▤']];

const ROUTES = [
  [/^(|dashboard)$/, () => import('./pages/dashboard.js'), 'dashboard'],
  [/^cases$/, () => import('./pages/cases.js'), 'cases'],
  [/^cases\/new$/, () => import('./pages/newcase.js'), 'cases'],
  [/^cases\/(\d+)$/, () => import('./pages/case.js'), 'cases'],
  [/^quote\/(\d+)$/, () => import('./pages/quote.js'), 'cases'],
  [/^customers$/, () => import('./pages/customers.js'), 'customers'],
  [/^customers\/(\d+)$/, () => import('./pages/customer.js'), 'customers'],
  [/^equipment$/, () => import('./pages/equipment-list.js'), 'equipment'],
  [/^equipment\/(\d+)$/, () => import('./pages/equipment.js'), 'equipment'],
  [/^schedule$/, () => import('./pages/schedule.js'), 'schedule'],
  [/^payments$/, () => import('./pages/payments.js'), 'payments'],
  [/^reports$/, () => import('./pages/reports.js'), 'reports'],
  [/^catalog$/, () => import('./pages/catalog.js'), 'catalog'],
  [/^settings$/, () => import('./pages/settings.js'), 'settings'],
  [/^tech$/, () => import('./pages/tech.js'), 'tech'],
  [/^wo\/(\d+)$/, () => import('./pages/workorder.js'), 'tech'],
  [/^print\/quote\/(\d+)$/, () => import('./pages/print.js'), 'cases'],
  [/^print\/report\/(\d+)$/, () => import('./pages/print.js'), 'cases'],
];

const main = document.getElementById('main');
let token = 0;

function buildNav(active) {
  const items = user.role === 'tech' ? NAV_TECH : NAV_OFFICE;
  const nav = document.getElementById('nav');
  nav.replaceChildren(...items.map(([k, t, ic]) => h('a', { href: '#/' + k, class: k === active ? 'on' : '' }, h('span', ic), t)));
}

async function route() {
  const hash = location.hash.replace(/^#\/?/, '').split('?')[0].replace(/\/$/, '');
  if (user.role === 'tech' && !/^(tech|wo\/\d+)$/.test(hash)) { location.hash = '#/tech'; return; }
  const leave = getLeaveGuard();
  if (leave) { const ok = await leave(); if (!ok) return; setLeaveGuard(null); }
  const my = ++token;
  for (const [re, loader, nav] of ROUTES) {
    const m = hash.match(re);
    if (!m) continue;
    buildNav(nav);
    main.replaceChildren(h('div.spin', '載入中…'));
    try {
      const mod = await loader();
      if (my !== token) return;
      const root = h('div');
      const ctx = { params: m.slice(1), hash, query: new URLSearchParams((location.hash.split('?')[1]) || ''), user, alive: () => my === token, go: (p) => { location.hash = '#/' + p; } };
      await mod.default(root, ctx);
      if (my !== token) return;
      main.replaceChildren(root);
      window.scrollTo(0, 0);
    } catch (e) {
      if (my !== token) return;
      main.replaceChildren(h('div.banner.bad', '載入失敗：' + (e.message || e)), h('button.btn', { onclick: route }, '重試'));
      console.error(e);
    }
    return;
  }
  main.replaceChildren(h('div.empty', '找不到頁面'));
}

window.addEventListener('hashchange', route);
window.addEventListener('beforeunload', (e) => { if (getLeaveGuard()) { e.preventDefault(); e.returnValue = ''; } });

document.getElementById('uname').textContent = user.display_name || user.username;
document.getElementById('urole').textContent = { admin: '管理者', staff: '行政/報價', tech: '技師', viewer: '檢視者' }[user.role] || user.role;
let pwOpen = false;
window.addEventListener('must-change-pw', () => { if (pwOpen) return; document.getElementById('weak').classList.remove('hidden'); document.getElementById('chpw').click(); });
if (localStorage.getItem('weak') === '1') { document.getElementById('weak').classList.remove('hidden'); document.getElementById('weakgo').onclick = () => document.getElementById('chpw').click(); }
document.getElementById('newq').onclick = () => { location.hash = '#/cases/new'; };
if (user.role === 'tech') document.getElementById('newq').classList.add('hidden');
document.getElementById('logout').onclick = async () => {
  try { await post('/api/auth/logout'); } catch { }
  localStorage.clear(); location.href = '/login.html';
};
document.getElementById('chpw').onclick = () => {
  if (pwOpen) return;
  pwOpen = true;
  const b = h('div', field('舊密碼', inp('o', '', { type: 'password', autocomplete: 'current-password' })),
    field('新密碼（至少 8 碼）', inp('n', '', { type: 'password', autocomplete: 'new-password' })));
  dialog({
    title: '修改密碼', body: b, onclose: () => { pwOpen = false; }, actions: [{ label: '取消', onclick() { } }, {
      label: '儲存', kind: 'pri', async onclick() {
        await put('/api/auth/password', { old_password: b.querySelector('[name=o]').value, new_password: b.querySelector('[name=n]').value });
        toast('已修改，請重新登入', 'ok'); setTimeout(() => { localStorage.clear(); location.href = '/login.html'; }, 800);
      }
    }],
  });
};

route();
