import { get, post } from '../api.js';
import { chip, chipBar, empty, fail, h, navButtons, todayStr, toast, woChip } from '../ui.js';

export default async function (root, ctx) {
  const [{ items }, doneRes] = await Promise.all([get('/api/workorders?active=1'), get('/api/workorders?status=done&limit=10')]);
  const active = items;
  const recentDone = doneRes.items;
  const t = todayStr();
  const card = (w) => h('div.card.tech-card', { role: 'link', tabindex: '0', style: 'cursor:pointer', onclick: () => { location.hash = '#/wo/' + w.id; }, onkeydown: (e) => { if (e.key === 'Enter' && e.target === e.currentTarget) location.hash = '#/wo/' + w.id; } },
    h('div.row', h('b', { style: 'flex:1;font-size:16px' }, w.customer.name), woChip(w.status)), h('div', (w.scheduled_date === t ? '今天 ' : (w.scheduled_date || '未排程') + ' ') + (w.scheduled_time || '')),
    h('div.muted', w.address.address), w.address.access_note ? h('div.small', '🔑 ' + w.address.access_note) : null, w.materials_ready ? null : chip('材料未備', 'warn'),
    h('div.small.muted', { style: 'margin-top:4px' }, w.lines.map(l => `${l.name}×${l.qty}`).join('、')),
    h('div', { onclick: (e) => e.stopPropagation() }, navButtons(w.address.address, w.address.contact_phone || w.customer.phone),
      ctx.user.role === 'viewer' ? null : w.status === 'scheduled' ? h('button.btn.big.w100', { type: 'button', style: 'margin-top:8px', onclick: async (e) => { e.target.disabled = true; try { await post(`/api/workorders/${w.id}/status`, { status: 'in_progress' }); toast('已開始施工', 'ok'); w.status = 'in_progress'; draw(); } catch (err) { fail(err); e.target.disabled = false; } } }, '▶ 開始施工')
        : w.status === 'in_progress' ? h('a.btn.pri.big.w100', { href: '#/wo/' + w.id, style: 'margin-top:8px', onclick: (e) => e.stopPropagation() }, '完工回報（確認項目與照片）') : null));
  const ymd = (d) => d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0') + '-' + String(d.getDate()).padStart(2, '0');
  const mon = new Date(); mon.setDate(mon.getDate() - ((mon.getDay() + 6) % 7)); const nextMon = new Date(mon); nextMon.setDate(mon.getDate() + 7);   // 本週一 ～ 下週一（左閉右開，與排程頁週起算一致）
  const wkFrom = ymd(mon), wkTo = ymd(nextMon);
  const inWeek = (w) => !!w.scheduled_date && w.scheduled_date >= wkFrom && w.scheduled_date < wkTo;
  let seg = 'today';
  const list = h('div');
  const draw = () => {
    const rows = seg === 'done' ? recentDone : seg === 'today' ? active.filter(w => w.scheduled_date === t) : seg === 'week' ? active.filter(inWeek) : active;
    list.replaceChildren(...(rows.length ? rows.map(card) : [empty(seg === 'done' ? '最近沒有完工的工單' : seg === 'today' ? '今天沒有排定的工單' : seg === 'week' ? '本週沒有排定的工單' : '目前沒有被指派的工單')]));
  };
  root.append(h('div.topbar', h('h1', '我的工單'), h('div.grow'), h('span.muted', ctx.user.display_name)),
    chipBar([['today', `今日 (${active.filter(w => w.scheduled_date === t).length})`], ['week', `本週 (${active.filter(inWeek).length})`], ['all', `全部未完工 (${active.length})`], ['done', '最近完工']], seg, (v) => { seg = v; draw(); }), list);
  draw();
}
