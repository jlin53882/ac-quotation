import { get, patch } from '../api.js';
import { chip, dialog, foldBlock, empty, field, h, inp, sel, toast, woChip } from '../ui.js';

const WD = ['日', '一', '二', '三', '四', '五', '六'];
const pad = (n) => String(n).padStart(2, '0');
const ymd = (d) => d.getFullYear() + '-' + pad(d.getMonth() + 1) + '-' + pad(d.getDate());
const ST = { scheduled: '已排程', in_progress: '施工中', done: '已完工' };

// 月曆顏色：材料未備（尚未開工）為灰，其餘依工單狀態
const colorOf = (w) => (w.status === 'done' ? 'done' : w.status === 'in_progress' ? 'doing' : (!w.materials_ready || w.status === 'waiting_material') ? 'wait' : 'todo');

export default async function (root, ctx) {
  const now = new Date(), todayKey = ymd(now);
  const S = { y: now.getFullYear(), m: now.getMonth(), view: 'month', sel: todayKey, tech: '', st: '', items: [] };
  const techs = (await get('/api/users/techs')).items;
  const body = h('div'), side = h('div');
  const monthKey = () => S.y + '-' + pad(S.m + 1);

  async function load() {
    const off = (new Date(S.y, S.m, 1).getDay() + 6) % 7, days = new Date(S.y, S.m + 1, 0).getDate();
    const from = ymd(new Date(S.y, S.m, 1 - off)), to = ymd(new Date(S.y, S.m, 1 - off + Math.ceil((off + days) / 7) * 7 - 1));
    const [wk, un] = await Promise.all([get(`/api/workorders?date_from=${from}&date_to=${to}`), get('/api/workorders/unscheduled')]);
    if (!ctx.alive()) return;
    S.items = wk.items.filter(w => w.status !== 'cancelled' && w.scheduled_date);
    S.un = un;
    draw();
  }
  const visible = () => S.items.filter(w => (!S.tech || String(w.tech_id) === S.tech) && (!S.st || w.status === S.st));
  const byTime = (a, b) => (a.scheduled_time || '').localeCompare(b.scheduled_time || '');

  function itemRow(w) {
    return h('div.sch-row',
      h('div.sch-t', (w.scheduled_time || '').slice(0, 5) || '—'),
      h('div', h('a', { href: '#/cases/' + w.case_id }, h('b', w.customer.name)), ' ', chip(w.case.service_type || '', 'mute'), w.materials_ready || w.status === 'done' ? null : [' ', chip('材料未備', 'warn')],
        h('div.small.muted', w.address.address), h('div.small.muted.show-s', (w.tech_name || '未指派') + ' ・ ' + w.wo_no)),
      h('div.small.muted.hide-s', w.tech_name || '未指派'), h('div.small.muted.hide-s', w.wo_no),
      h('div.nowrap', woChip(w.status), w.status === 'done' ? null : h('button.btn.sm.ghost.w', { title: '改期／換技師', onclick: () => schedDialog(w) }, '改期')));
  }

  function draw() {
    syncFilterLabel();
    const all = visible().filter(w => w.scheduled_date.startsWith(monthKey()));
    const bar = h('div.sch-bar', h('button.btn.sch-nav.show-s', { 'aria-label': '上個月', onclick: () => go(-1) }, '‹'), h('h2', `${S.y} 年 ${S.m + 1} 月`), h('button.btn.sch-nav.show-s', { 'aria-label': '下個月', onclick: () => go(1) }, '›'), h('button.btn.show-s', { onclick: () => { S.y = now.getFullYear(); S.m = now.getMonth(); S.sel = todayKey; load(); } }, '本月'), h('span.grow'), h('span.small.muted', `共 ${all.length} 筆工單`));
    const legend = h('div.sch-legend', [['todo', '已排程'], ['doing', '施工中'], ['done', '已完工'], ['wait', '材料未備']].map(([k, t]) => h('span', h('i.sch-dot.c-' + k), t)));
    let main;
    if (S.view === 'month') {
      const off = (new Date(S.y, S.m, 1).getDay() + 6) % 7, days = new Date(S.y, S.m + 1, 0).getDate(), total = Math.ceil((off + days) / 7) * 7;
      const vis = visible(), cells = [];
      for (let i = 0; i < total; i++) {
        const d = new Date(S.y, S.m, 1 - off + i), key = ymd(d), its = vis.filter(w => w.scheduled_date === key).sort(byTime);
        cells.push(h('div.sch-cell', { class: [d.getMonth() !== S.m ? 'out' : '', key === todayKey ? 'today' : '', key === S.sel ? 'sel' : ''].join(' '), onclick: () => { S.sel = key; draw(); } },
          h('span.sch-num', d.getDate()),
          its.slice(0, 3).map(w => h('span.sch-ev.hide-s.c-' + colorOf(w), ((w.scheduled_time || '').slice(0, 5) + ' ' + w.customer.name).trim())),
          its.length > 3 ? h('div.small.muted.hide-s', `+${its.length - 3} 筆`) : null,
          its.length ? h('div.sch-dots.show-s', its.slice(0, 3).map(w => h('i.sch-dot.c-' + colorOf(w))), h('span', its.length)) : null));
      }
      const its = vis.filter(w => w.scheduled_date === S.sel).sort(byTime), sd = new Date(S.sel);
      main = h('div', h('div.sch-mhead', ['一', '二', '三', '四', '五', '六', '日'].map(x => h('div', x))), h('div.sch-grid', cells),
        h('div.sch-detail', h('b', S.sel.slice(5) + ' 週' + WD[sd.getDay()]), ' ', h('span.small.muted', its.length + ' 筆'), its.length ? its.map(itemRow) : empty('這天沒有工單')));
    } else {
      const groups = {}; all.forEach(w => (groups[w.scheduled_date] = groups[w.scheduled_date] || []).push(w));
      const keys = Object.keys(groups).sort();
      main = keys.length ? h('div', keys.map(k => h('div', h('div.sch-dayh', h('b', k.slice(5) + ' 週' + WD[new Date(k).getDay()]), k === todayKey ? chip('今天', 'info') : null, h('span.small.muted', groups[k].length + ' 筆')), groups[k].sort(byTime).map(itemRow)))) : empty('本月沒有符合條件的工單');
    }
    body.replaceChildren(h('div.card', bar, legend, main));

    const un = S.un, done = all.filter(w => w.status === 'done').length, nm = all.filter(w => !w.materials_ready && w.status !== 'done').length;
    const techCount = techs.map(t => `${t.display_name}：${all.filter(w => w.tech_id === t.id).length} 筆`);
    side.replaceChildren(
      foldBlock('待排程', un.pending_workorders.length + un.cases_with_remaining.length, h('div.card', h('header', h('h2', '待排程'), chip(String(un.pending_workorders.length), 'warn')),
        un.pending_workorders.map(w => h('div.row', { style: 'padding:6px 0;border-bottom:1px solid #eef1f4' }, h('div', { style: 'flex:1' }, h('b', w.customer.name), h('div.small.muted', w.wo_no + ' ' + w.address.address)),
          h('button.btn.sm.w', { onclick: () => schedDialog(w) }, '排程'))),
        un.cases_with_remaining.length ? [h('div.small.muted', { style: 'margin-top:8px' }, '已接受、還有項目沒派工的案件：'), un.cases_with_remaining.map(k => h('div.row', { style: 'padding:6px 0' }, h('a', { href: '#/cases/' + k.id, style: 'flex:1' }, k.customer_name + ' — ' + (k.title || k.case_no)), chip(k.remaining_lines + ' 項', 'warn')))] : null,
        !un.pending_workorders.length && !un.cases_with_remaining.length ? empty('沒有待排程的項目') : null)),
      h('div.card', h('header', h('h2', '本月摘要')), h('div.small.muted', { style: 'line-height:1.9' }, `已完工 ${done} ／ 共 ${all.length}`, h('br'), `材料未備 ${nm} 筆`, techCount.map(t => [h('br'), t]))));
  }

  function schedDialog(w) {
    const d = inp('d', w.scheduled_date || '', { type: 'date' }), t = inp('t', w.scheduled_time || '', { type: 'time' }), tech = sel('tech', [['', '（未指派）'], ...(w.tech_id && !techs.some(x => x.id === w.tech_id) ? [[w.tech_id, (w.tech_name || '原技師') + '（已停用）']] : []), ...techs.map(x => [x.id, x.display_name])], w.tech_id || '');
    dialog({ title: `排程 ${w.wo_no}`, body: h('div', h('p.muted', w.customer.name + ' ・ ' + w.address.address), h('div.grid3', field('日期', d, true), field('時間', t), field('技師', tech))),
      actions: [{ label: '取消', onclick() { } }, { label: '儲存', kind: 'pri', async onclick() { if (!d.value) { toast('請選擇日期', 'err'); return false; }
        await patch('/api/workorders/' + w.id, { scheduled_date: d.value, scheduled_time: t.value, tech_id: tech.value ? Number(tech.value) : null }); toast('已排程', 'ok'); load(); } }] });
  }
  const techSel = sel('tech', [['', '全部技師'], ...techs.map(x => [String(x.id), x.display_name])], '', { onchange: (e) => { S.tech = e.target.value; draw(); } });
  const stSel = sel('st', [['', '全部狀態'], ['scheduled', '已排程'], ['in_progress', '施工中'], ['done', '已完工']], '', { onchange: (e) => { S.st = e.target.value; draw(); } });
  techSel.classList.add('hide-s'); stSel.classList.add('hide-s');
  const filterBtn = h('button.btn.show-s', { type: 'button', 'aria-haspopup': 'dialog', onclick: () => {
    const t2 = sel('tech', [['', '全部技師'], ...techs.map(x => [String(x.id), x.display_name])], S.tech), s2 = sel('st', [['', '全部狀態'], ['scheduled', '已排程'], ['in_progress', '施工中'], ['done', '已完工']], S.st);
    dialog({ title: '篩選', body: h('div', field('技師', t2), field('狀態', s2)), actions: [{ label: '清除', onclick() { S.tech = ''; S.st = ''; techSel.value = ''; stSel.value = ''; draw(); } },
      { label: '套用', kind: 'pri', onclick() { S.tech = t2.value; S.st = s2.value; techSel.value = S.tech; stSel.value = S.st; draw(); } }] });
  } }, '篩選');
  const syncFilterLabel = () => { filterBtn.textContent = '篩選' + ((S.tech ? 1 : 0) + (S.st ? 1 : 0) ? ` (${(S.tech ? 1 : 0) + (S.st ? 1 : 0)})` : ''); };
  const seg = h('div.seg', [['month', '月曆'], ['list', '清單']].map(([v, t]) => h('button', { class: v === S.view ? 'on' : '', onclick: (e) => { S.view = v; seg.querySelectorAll('button').forEach(b => b.classList.toggle('on', b === e.target)); draw(); } }, t)));
  const go = (n) => { const d = new Date(S.y, S.m + n, 1); S.y = d.getFullYear(); S.m = d.getMonth(); load(); };
  root.append(h('div.topbar', h('h1', '施工排程'), seg, h('div.grow'), techSel, stSel, filterBtn,
    h('button.btn.hide-s', { onclick: () => go(-1) }, '← 上個月'), h('button.btn.hide-s', { onclick: () => { S.y = now.getFullYear(); S.m = now.getMonth(); S.sel = todayKey; load(); } }, '本月'), h('button.btn.hide-s', { onclick: () => go(1) }, '下個月 →')),
    h('div.sch-layout', body, side));
  await load();
}
