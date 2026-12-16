// 外殼：導覽列、hash 路由、頁面生命週期
import { getLeaveGuard, setLeaveGuard } from './guard.js';
import { get, me, post, put } from './api.js';
import { initGlobalSearch } from './gsearch.js';
import { confirmBox, dialog, fail, field, h, inp, syncNoscroll, toast } from './ui.js';

if (!localStorage.getItem('token')) location.href = '/login.html';
const user = me();
if (user && user.role === 'viewer') document.body.classList.add('viewer');

const NAV_OFFICE = [
  ['dashboard', '總覽', '▦'], ['cases', '案件與報價', '❐'], ['schedule', '施工排程', '▤'], ['customers', '客戶', '☺'],
  ['equipment', '設備與履歷', '❄'], ['payments', '收款', '＄'], ['reports', '報表與提醒', '◔'], ['catalog', '常用項目', '☰'], ['settings', '設定與匯入', '⚙'],
];
const NAV_TECH = [['tech', '我的工單', '▤']];
// 手機底部導覽：5 個等寬入口；其餘功能收進「更多」。技師只有「我的工單」＋「更多」
const BNAV_OFFICE = ['dashboard', 'cases', 'schedule', 'customers'];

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
  nav.replaceChildren(...items.map(([k, t, ic]) => h('a', { href: '#/' + k, class: k === active ? 'on' : '', title: t, 'aria-label': t }, h('span', ic), t)));
  buildBottomNav(items, active);
}

const ROLE_NAME = { admin: '管理者', staff: '行政/報價', tech: '技師', viewer: '檢視者' };
const SHORT = { cases: '案件', schedule: '排程', tech: '我的工單' };
let moreEl = null, moreOpener = null, moreHist = false;
function teardownMore() {
  moreEl.remove(); moreEl = null; syncNoscroll();
  document.removeEventListener('keydown', moreKey);
  if (moreOpener && document.contains(moreOpener)) moreOpener.focus();
}
// 一般關閉：面板開啟時 push 過一筆歷史，主動關閉要把它消耗掉（fromPop＝本來就是按返回鍵關的，不用再 back）
function closeMore(fromPop) {
  if (!moreEl) return;
  const had = moreHist; moreHist = false; teardownMore();
  if (had && !fromPop) history.back();
}
// 關閉後接著做事（導頁 / 開改密碼視窗）：先等返回完成，才不會留下多餘歷史或與導頁互相競爭
let moreTask = null;   // 等待「返回完成」後要做的事（同一時間只留一個；重開面板或重複點擊都不會疊加）
function closeMoreThen(fn) {
  if (moreTask) return;
  if (!moreEl) { fn(); return; }
  const had = moreHist; moreHist = false; teardownMore();
  if (!had) { fn(); return; }
  const task = moreTask = { done: false }, url0 = location.href;   // 面板的歷史紀錄與目前頁同網址：返回完成後網址應仍相同
  const run = () => { if (task.done) return; task.done = true; clearTimeout(timer); window.removeEventListener('popstate', run); if (moreTask === task) moreTask = null; if (location.href === url0) fn(); };   // 期間使用者已導到別頁 → 取消，不覆蓋較新的操作
  const timer = setTimeout(run, 400);   // 保底：popstate 沒來也不會卡住
  window.addEventListener('popstate', run); history.back();
}
const moreKey = (e) => { if (e.key === 'Escape' && !document.querySelector('.ov')) closeMore(); };   // 有 dialog 疊在上面時，Escape 先給 dialog
function openMore(items, active) {
  if (moreEl || moreTask) return;
  const link = ([k, t, ic]) => h('a.more-item' + (k === active ? '.on' : ''), { href: '#/' + k, onclick: (e) => { e.preventDefault(); closeMoreThen(() => { location.hash = '#/' + k; }); } }, h('span.ic', ic), t);
  const rest = items.filter(([k]) => !BNAV_OFFICE.includes(k) && k !== 'tech');
  moreEl = h('div#more-ov', { onmousedown: (e) => { if (e.target === moreEl) closeMore(); } },
    h('div.more-sheet', { role: 'dialog', 'aria-modal': 'true', 'aria-label': '更多功能' },
      h('div.more-head', h('div', h('b', user.display_name || user.username), h('div.small.muted', ROLE_NAME[user.role] || user.role)), h('button.x', { type: 'button', 'aria-label': '關閉', onclick: () => closeMore() }, '×')),
      rest.length ? h('div.more-grid', rest.map(link)) : null,
      h('div.more-grid', h('button.more-item', { type: 'button', onclick: () => closeMoreThen(() => document.getElementById('chpw').click()) }, h('span.ic', '🔑'), '改密碼'),
        h('button.more-item.danger', { type: 'button', onclick: () => document.getElementById('logout').click() }, h('span.ic', '⎋'), '登出'))));
  document.body.append(moreEl); syncNoscroll();
  document.addEventListener('keydown', moreKey);
  history.pushState({ more: 1 }, ''); moreHist = true;
  const f = moreEl.querySelector('a,button'); f && f.focus();
}
window.addEventListener('popstate', () => { if (moreEl) closeMore(true); });
// 放大到桌面寬度時，面板已看不到 → 一併關閉並清掉捲動鎖／歷史
window.matchMedia('(max-width:820px)').addEventListener('change', (e) => { if (!e.matches) closeMore(); });
window.addEventListener('hashchange', () => { if (moreEl) closeMore(true); });
function buildBottomNav(items, active) {
  const bn = document.getElementById('bnav');
  const main5 = user.role === 'tech' ? items : items.filter(([k]) => BNAV_OFFICE.includes(k));
  const inMore = !main5.some(([k]) => k === active);
  bn.replaceChildren(...main5.map(([k, t, ic]) => h('a', { href: '#/' + k, class: k === active ? 'on' : '', 'aria-current': k === active ? 'page' : null }, h('span.ic', ic), SHORT[k] || t)),
    h('button', { type: 'button', class: inMore ? 'on' : '', 'aria-haspopup': 'dialog', onclick: (e) => { moreOpener = e.currentTarget; openMore(items, active); } }, h('span.ic', '⋯'), '更多'));
  bn.style.setProperty('--cols', main5.length + 1);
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
    buildNav(nav === 'tech' && user.role !== 'tech' ? 'cases' : nav);   // 辦公室帳號看工單時，導覽停在「案件」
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
const weakEl = document.getElementById('weak');
document.getElementById('weakgo').onclick = (e) => { e.preventDefault(); document.getElementById('chpw').click(); };
document.getElementById('weakx').onclick = () => { weakEl.classList.add('hidden'); sessionStorage.setItem('weakx', '1'); };   // 只收起到本次分頁關閉；密碼沒改，下次開啟仍會提醒
window.addEventListener('must-change-pw', () => { if (pwOpen) return; weakEl.classList.remove('hidden'); document.getElementById('chpw').click(); });
if (localStorage.getItem('weak') === '1' && !sessionStorage.getItem('weakx')) weakEl.classList.remove('hidden');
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

initGlobalSearch(document.getElementById('gbar'), user);
route();
