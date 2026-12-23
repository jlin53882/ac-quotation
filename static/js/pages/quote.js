// 報價編輯器（只編輯草稿；發出後內容凍結，改版請從案件頁建立新版本）
import { ApiError, del, get, post, put } from '../api.js';
import { setLeaveGuard } from '../guard.js';
import { chip, confirmBox, dialog, empty, fail, field, h, inp, money, num, sel, toast, vChip } from '../ui.js';

const rnd = (x) => (x < 0 ? -1 : 1) * Math.round(Math.abs(x));
export function calc(lines, mode, rate) {
  let sub = 0, unpriced = 0;
  for (const l of lines) {
    const a = l.price_state === 'priced' && l.unit_price !== '' && l.unit_price != null ? rnd(l.qty * l.unit_price) : (l.price_state === 'free' || l.price_state === 'included' ? 0 : null);
    if (a == null) { if (l.kind === 'item') unpriced++; continue; }
    sub += a;
  }
  let tax = 0, total = sub, net = sub;
  if (mode === 'exclusive') { tax = rnd(sub * rate); total = sub + tax; }
  else if (mode === 'inclusive') { net = rnd(sub / (1 + rate)); tax = sub - net; }
  return { sub, tax, total, net, unpriced };
}
const amountOf = (l) => l.price_state === 'priced' && l.unit_price !== '' && l.unit_price != null ? rnd(l.qty * l.unit_price) : (['free', 'included'].includes(l.price_state) ? 0 : null);

export default async function (root, ctx) {
  const vid = Number(ctx.params[0]);
  const [data, settings, cat] = await Promise.all([get('/api/quote-versions/' + vid), get('/api/settings'), get('/api/catalog?active=1')]);
  if (!ctx.alive()) return;
  if (data.version.status !== 'draft' || ctx.user.role === 'viewer') { location.replace('#/cases/' + data.case.id); return; }   // 檢視者不進編輯器（replace：返回鍵不會繞回來）   // 檢視者不進編輯器
  const V = data.version;
  const units = settings.units.split(',').filter(Boolean);
  const S = {
    header: { valid_until: V.valid_until, tax_mode: V.tax_mode, tax_rate: V.tax_rate, payment_terms: V.payment_terms, warranty_text: V.warranty_text, customer_note: V.customer_note, internal_note: V.internal_note },
    lines: V.lines.map(l => ({ kind: l.kind, name: l.name, description: l.description, qty: l.qty, unit: l.unit, unit_price: l.unit_price, price_state: l.price_state,
      state_reason: l.state_reason, included_in_line_no: l.included_in_line_no, target_system_id: l.target_system_id, unit_ids: l.unit_ids, cost: l.cost, open: false })),
    dirty: false, saving: null, rev: 0, serverTotals: data.totals, srev: data.rev, serverTotals0: 1, problems: data.problems, saveTimer: null, savedAt: null,
  };
  const linesBox = h('tbody'), totalsBox = h('div.totals'), probBox = h('div'), stat = h('span.muted.small.qstat'), qtotTop = h('b.mono.qtot.hide-m');

  const touch = () => { S.dirty = true; S.rev++; stat.textContent = '尚未儲存…'; clearTimeout(S.saveTimer); S.saveTimer = setTimeout(() => save().catch(() => { }), 1500); renderTotals(); };
  const payload = () => ({ ...S.header, tax_rate: Number(S.header.tax_rate),
    lines: S.lines.map((l, i) => { if (!(Number(l.qty) > 0)) throw new Error(`第 ${i + 1} 項的數量必須大於 0`); return l; }).map(l => ({ kind: l.kind, name: l.name || (l.kind === 'adjustment' ? '折讓' : '（未命名）'), description: l.description || '', qty: Number(l.qty) || 1, unit: l.unit || '式',
      unit_price: l.price_state === 'priced' && l.unit_price !== '' && l.unit_price != null ? Math.round(Number(l.unit_price)) : null, price_state: l.price_state,
      state_reason: l.state_reason || '', included_in_line_no: l.price_state === 'included' ? (Number(l.included_in_line_no) || null) : null,
      target_system_id: l.target_system_id || null, unit_ids: l.unit_ids || [], cost: l.cost === '' || l.cost == null ? null : Math.round(Number(l.cost)) })) });
  // 儲存一律序列化：儲存期間又有修改（rev 改變）→ 迴圈再存一次，直到畫面與伺服器一致
  function save() {
    clearTimeout(S.saveTimer);
    if (S.saving) return S.saving;
    S.saving = (async () => {
      await Promise.resolve();  // 確保 finally 不會在 S.saving 指派之前執行
      try {
        while (S.dirty) {
          const rev = S.rev;
          const r = await put('/api/quote-versions/' + vid, { ...payload(), base_rev: S.srev });
          S.problems = r.problems; S.serverTotals = r.totals; S.srev = r.rev; S.savedAt = new Date();
          if (S.rev === rev) S.dirty = false;
        }
        if (S.savedAt) stat.textContent = '已儲存 ' + S.savedAt.toTimeString().slice(0, 5);
        renderProblems();
        return true;
      } catch (e) { stat.textContent = '儲存失敗'; fail(e); throw e; } finally { S.saving = null; }
    })();
    return S.saving;
  }
  setLeaveGuard(async () => {
    if (!S.dirty) return true;
    try { await save(); return true; } catch { return confirmBox('尚未儲存', '儲存失敗，確定要離開並放棄修改嗎？', '放棄修改', 'danger'); }
  });

  function renderTotals() {
    const t = calc(S.lines, S.header.tax_mode, Number(S.header.tax_rate) || 0);
    totalsBox.replaceChildren(
      h('div', h('span', S.header.tax_mode === 'inclusive' ? '含稅小計' : '小計'), h('span.mono', money(S.header.tax_mode === 'inclusive' ? t.net : t.sub))),
      h('div', h('span', S.header.tax_mode === 'exempt' ? '稅額（免稅）' : S.header.tax_mode === 'inclusive' ? '其中稅額（內含）' : `營業稅 ${(Number(S.header.tax_rate) * 100).toFixed(0)}%`), h('span.mono', money(t.tax))),
      h('div.grand', h('span', '總計'), h('span.mono', money(t.total))),
      t.unpriced ? h('div.small', { style: 'color:var(--warn)' }, `尚有 ${t.unpriced} 項未定價`) : null);
    renderLineAmounts();
  }
  function renderProblems() {
    probBox.replaceChildren(S.problems && S.problems.length ? h('div.banner.warn', h('b', '發出前還需要處理：'), h('ul', { style: 'margin:4px 0 0 18px;padding:0' }, S.problems.map(p => h('li', p)))) : h('div.banner.ok', '✓ 內容完整，可以發出'));
  }
  const amtCells = [];
  function renderLineAmounts() { amtCells.forEach(([td, l]) => { const a = amountOf(l); td.textContent = a == null ? (l.price_state === 'unpriced' ? '待估價' : '—') : (l.price_state === 'free' ? '免費' : l.price_state === 'included' ? '已包含' : num(a)); }); }

  function renderLines() {
    amtCells.length = 0; linesBox.replaceChildren();
    S.lines.forEach((l, i) => {
      const amt = h('td.amt'); amtCells.push([amt, l]);
      const needReason = (l.price_state === 'free' || l.price_state === 'included') && !String(l.state_reason || '').trim();
      const bind = (k, extra = {}) => ({ value: l[k] ?? '', oninput: (e) => { l[k] = e.target.value; touch(); }, ...extra });
      const stateSel = sel('ps', [['priced', '定價'], ['unpriced', '待估價'], ['free', '免費'], ['included', '包含於其他項']], l.price_state, { onchange: (e) => { l.price_state = e.target.value; if (l.price_state !== 'priced') l.unit_price = ''; l.open = l.open || l.price_state === 'free' || l.price_state === 'included'; touch(); renderLines(); } });
      // 交換兩行時，所有「包含於第 N 項」的引用要跟著換，否則關聯會指到別的項目
      const swap = (a, b) => { [S.lines[a], S.lines[b]] = [S.lines[b], S.lines[a]]; S.lines.forEach(x => { if (x.included_in_line_no === a + 1) x.included_in_line_no = b + 1; else if (x.included_in_line_no === b + 1) x.included_in_line_no = a + 1; }); touch(); renderLines(); };
      const up = () => swap(i, i - 1);
      const down = () => swap(i, i + 1);
      const del = () => { S.lines.splice(i, 1); S.lines.forEach(x => { if (x.included_in_line_no === i + 1) x.included_in_line_no = null; else if (x.included_in_line_no > i + 1) x.included_in_line_no--; }); touch(); renderLines(); };
      // 複製「包含於」項目後需重新指定對象 → 自動展開讓使用者補
      const dup = () => { const c = JSON.parse(JSON.stringify(l)); delete c.id; c.open = c.price_state === 'included'; if (c.included_in_line_no) c.included_in_line_no = null; S.lines.splice(i + 1, 0, c); S.lines.forEach((x, j) => { if (j !== i + 1 && x.included_in_line_no > i + 1) x.included_in_line_no++; }); touch(); renderLines(); };
      const tr = h('tr', h('td.muted', i + 1),
        h('td', { style: 'min-width:200px' }, h('input', bind('name', { placeholder: l.kind === 'adjustment' ? '折讓說明' : '項目名稱（例：分離式冷氣清洗）' }))),
        h('td', { style: 'width:70px' }, h('input', bind('qty', { type: 'number', min: '0.01', step: 'any' }))),
        h('td', { style: 'width:80px' }, sel('unit', units, l.unit, { onchange: (e) => { l.unit = e.target.value; touch(); } })),
        h('td', { style: 'width:110px' }, h('input', bind('unit_price', { type: 'number', step: '1', placeholder: l.price_state === 'priced' ? (l.kind === 'adjustment' ? '負數' : '單價') : '—', disabled: l.price_state !== 'priced' }))),
        h('td', { style: 'width:130px' }, l.kind === 'adjustment' ? chip('折讓', 'info') : stateSel), amt,
        h('td.nowrap', h('button.btn.sm.ghost', { title: needReason ? '請先填寫原因' : '更多設定', disabled: needReason, onclick: () => { l.open = !l.open; renderLines(); } }, (l.open || needReason) ? '收合' : '詳細'),
          h('span.hide-m', h('button.btn.sm.ghost', { title: '複製', onclick: dup }, '複製'), h('button.btn.sm.ghost', { disabled: i === 0, onclick: up }, '↑'),
            h('button.btn.sm.ghost', { disabled: i === S.lines.length - 1, onclick: down }, '↓'), h('button.btn.sm.ghost', { style: 'color:var(--bad)', onclick: del }, '✕')),
          h('button.btn.sm.ghost.show-m', { type: 'button', 'aria-haspopup': 'dialog', onclick: () => {
            const d = dialog({ title: `第 ${i + 1} 項　${l.name || ''}`, body: h('div.menu', [['複製此項', dup], ...(i > 0 ? [['上移', up]] : []), ...(i < S.lines.length - 1 ? [['下移', down]] : []), ['刪除此項', del, 'danger']]
              .map(([t, fn, kind]) => h('button.btn' + (kind ? '.' + kind : ''), { type: 'button', onclick: () => { d.close(); fn(); } }, t))), actions: [] });
          } }, '⋯')));
      ['#', '項目', '數量', '單位', '單價', '價格狀態', '金額', ''].forEach((t, j) => { tr.children[j].dataset.label = t; });   // 手機卡片用的欄位名稱
      linesBox.append(tr);
      if (l.open || needReason) {
        const others = S.lines.map((x, j) => [j + 1, `第 ${j + 1} 項 ${x.name || ''}`]).filter(([n]) => n !== i + 1);
        linesBox.append(h('tr', h('td'), h('td', { colspan: 6 }, h('div.grid2',
          field('說明（客戶看得到）', h('input', bind('description'))),
          l.price_state === 'free' || l.price_state === 'included' ? field(l.price_state === 'free' ? '免費原因' : '包含原因', h('input', bind('state_reason', { placeholder: '例：舊客戶回饋 / 已含在安裝費' })), true) : field('對應系統', sel('sys', [['', '（不指定）'], ...data.systems.map(s => [s.id, s.name])], l.target_system_id || '', { onchange: (e) => { l.target_system_id = e.target.value ? Number(e.target.value) : null; touch(); } }))),
          l.price_state === 'included' ? field('包含於', sel('inc', [['', '請選擇'], ...others], l.included_in_line_no || '', { onchange: (e) => { l.included_in_line_no = e.target.value ? Number(e.target.value) : null; touch(); } }), true) : null,
          h('div.grid2',
            field('對應設備（可複選）', h('select', { multiple: true, size: Math.min(4, Math.max(2, data.units.length)), onchange: (e) => { l.unit_ids = [...e.target.selectedOptions].map(o => Number(o.value)); touch(); } },
              data.units.length ? data.units.map(u => h('option', { value: u.id, selected: (l.unit_ids || []).includes(u.id) }, `${u.unit_type === 'outdoor' ? '室外機' : u.unit_type === 'indoor' ? '室內機' : '獨立機'} ${u.location || ''} ${u.brand || ''} ${u.model || ''}`)) : [h('option', { disabled: true }, '此地址尚未登錄設備')])),
            field('內部成本（客戶看不到）', h('input', bind('cost', { type: 'number', step: '1', placeholder: '選填' })))))));
      }
    });
    if (!S.lines.length) linesBox.append(h('tr', h('td', { colspan: 8 }, empty('還沒有項目 — 點下方「＋ 新增項目」或「從常用項目加入」'))));
    renderTotals();
  }
  const addLine = (o = {}) => { S.lines.push({ kind: 'item', name: '', description: '', qty: 1, unit: '式', unit_price: '', price_state: 'unpriced', state_reason: '', unit_ids: [], ...o }); touch(); renderLines(); };
  const pickCatalog = () => {
    const list = h('div'); const draw = (q = '') => list.replaceChildren(...cat.items.filter(c => !q || (c.name + c.service_type).includes(q)).map(c =>
      h('div.row', { style: 'padding:8px 4px;border-bottom:1px solid #eef1f4;cursor:pointer', onclick: () => { addLine({ name: c.name, unit: c.unit, unit_price: c.default_price ?? '', price_state: c.default_price != null ? 'priced' : 'unpriced', description: c.description, cost: c.cost ?? undefined }); d.close(); } },
        h('b', { style: 'flex:1' }, c.name), h('span.muted.small', c.service_type), h('span.mono', c.default_price != null ? money(c.default_price) + ' / ' + c.unit : '待估價'))));
    const d = dialog({ title: '從常用項目加入', body: h('div', h('input', { placeholder: '搜尋…', oninput: (e) => draw(e.target.value) }), list), actions: [{ label: '關閉', onclick() { } }] }); draw();
  };

  const hd = (k, extra = {}) => ({ value: S.header[k] ?? '', oninput: (e) => { S.header[k] = e.target.value; touch(); }, ...extra });
  root.append(
    h('div.topbar.qtop', h('div', h('div.crumbs', h('a', { href: '#/cases/' + data.case.id }, data.case.case_no + ' ' + (data.case.title || '')), ' › 報價編輯'),
      h('h1', data.quote.quote_no + ' v' + V.version_no, ' ', vChip('draft'), data.quote.kind === 'addendum' ? chip(' 追加單', 'info') : null)),
      h('div.grow'), qtotTop, stat,
      h('button.btn', { type: 'button', onclick: async (e) => {
        const btn = e.currentTarget;
        btn.disabled = true;
        try { await save(); if (ctx.alive()) ctx.go('cases/' + data.case.id); } catch { } finally { btn.disabled = false; }
      } }, '返回案件'),
      h('button.btn', { onclick: () => save().then(() => toast('已儲存', 'ok')).catch(() => { }) }, '儲存草稿'),
      h('button.btn.pri', { onclick: async (e) => {
        try { await save(); } catch { return; }
        if (S.problems.length) { renderProblems(); toast('還有項目需要處理', 'err'); window.scrollTo(0, 0); return; }
        try { await save(); } catch { return; }   // 確認視窗期間若又修改，這裡再存一次
        const rev0 = S.srev, rev00 = S.rev;
        const t = S.serverTotals || calc(S.lines, S.header.tax_mode, Number(S.header.tax_rate));
        if (!await confirmBox('發出報價', `發出後內容會被凍結（總計 ${money(t.total)}）。之後要修改只能建立新版本。確定發出？`, '確定發出')) return;
        if (S.dirty || S.rev !== rev00 || S.srev !== rev0) { toast('確認後內容有變動，請重新按「發出報價」確認', 'err'); return; }
        e.target.disabled = true; root.inert = true;   // 發出期間鎖住編輯與其他按鈕，避免請求中又改內容
        try { await save(); await post(`/api/quote-versions/${vid}/issue`, { expected_rev: S.srev }); S.dirty = false; toast('已發出，請記錄交付方式', 'ok'); if (ctx.alive()) ctx.go('cases/' + data.case.id + '?deliver=' + vid); } catch (er) { fail(er); } finally { e.target.disabled = false; root.inert = false; }
      } }, '發出報價…'),
      h('button.btn.danger', { onclick: async () => { if (await confirmBox('刪除草稿', '這份草稿將被刪除，無法復原。', '刪除', 'danger')) { root.inert = true; try { await del('/api/quote-versions/' + vid + '?expected_rev=' + encodeURIComponent(S.srev || '')); S.dirty = false; if (ctx.alive()) ctx.go('cases/' + data.case.id); } catch (er) { fail(er); } finally { root.inert = false; } } } }, '刪除草稿')),
    h('div.card', h('div.grid3', h('div', h('div.small.muted', '客戶'), h('b', data.customer.name), h('div.small', data.customer.phone || '')),
      h('div', h('div.small.muted', '服務地址'), h('b', data.address.address)), h('div', h('div.small.muted', '案件'), h('b', data.case.title || data.case.case_no), h('div.small.muted', data.case.service_type)))),
    probBox,
    h('div.card', h('header', h('h2', '報價項目'), h('button.btn.sm.w', { onclick: pickCatalog }, '從常用項目加入')),
      h('div', { style: 'overflow:auto' }, h('table.t.lines', h('thead', h('tr', ['#', '項目', '數量', '單位', '單價', '價格狀態', '金額', ''].map((t, i) => h('th' + (i === 6 ? '.right' : ''), t)))), linesBox)),
      h('div.row', { style: 'margin:10px 0' }, h('button.btn', { onclick: () => addLine() }, '＋ 新增項目'), h('button.btn', { onclick: () => addLine({ kind: 'adjustment', name: '折讓', price_state: 'priced', unit_price: '' }) }, '＋ 折讓 / 優惠')),
      totalsBox),
    h('div.card', h('header', h('h2', '條件')),
      h('div.grid3', field('報價有效期限', inp('valid_until', '', { type: 'date', ...hd('valid_until') }), true),
        field('稅別', sel('tax_mode', [['exclusive', '未稅（另加營業稅）'], ['inclusive', '含稅（金額已含稅）'], ['exempt', '免稅']], S.header.tax_mode, { onchange: (e) => { S.header.tax_mode = e.target.value; touch(); } })),
        field('營業稅率', sel('tax_rate', [[0.05, '5%'], [0, '0%']], S.header.tax_rate, { onchange: (e) => { S.header.tax_rate = Number(e.target.value); touch(); } }))),
      h('div.grid2', field('付款條件', h('textarea', hd('payment_terms'))), field('保固說明', h('textarea', hd('warranty_text')))),
      h('div.grid2', field('給客戶的備註', h('textarea', hd('customer_note'))), field('內部備註（客戶看不到）', h('textarea', hd('internal_note'))))));
  // 手機：長明細編輯完不必捲回頁首——底部再放一組同樣的操作（按下去等於按頁首那組按鈕，不複製任何邏輯）
  const tb = root.querySelector('.topbar');
  // 手機：底部固定列——總計與儲存狀態常駐，按鈕等於按頁首那組（不複製任何邏輯）
  const qtotM = h('b.mono'), statM = h('span.muted.small');
  const syncBar = () => { const g = totalsBox.querySelector('.grand span.mono'); qtotM.textContent = qtotTop.textContent = g ? '總計 ' + g.textContent : ''; statM.textContent = stat.textContent; };
  new MutationObserver(syncBar).observe(totalsBox, { childList: true, subtree: true }); new MutationObserver(syncBar).observe(stat, { childList: true, characterData: true, subtree: true });
  root.append(h('div.blk-m.qbar', h('div.qbar-t', qtotM, statM), h('div.qbar-b', [...tb.querySelectorAll(':scope > button.btn')].map(b => h('button.btn' + (b.classList.contains('pri') ? '.pri' : b.classList.contains('danger') ? '.danger' : ''), { type: 'button', onclick: () => b.click() }, b.textContent)))));
  renderLines(); renderProblems(); syncBar();
}
