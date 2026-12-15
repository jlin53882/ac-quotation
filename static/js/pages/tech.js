import { get } from '../api.js';
import { chip, empty, h, todayStr, woChip } from '../ui.js';

export default async function (root, ctx) {
  const [{ items }, doneRes] = await Promise.all([get('/api/workorders?active=1'), get('/api/workorders?status=done&limit=10')]);
  const active = items;
  const recentDone = doneRes.items;
  const t = todayStr();
  const card = (w) => h('a.card.tech-card', { href: '#/wo/' + w.id, style: 'display:block;color:inherit;text-decoration:none' },
    h('div.row', h('b', { style: 'flex:1;font-size:16px' }, w.customer.name), woChip(w.status)), h('div', (w.scheduled_date === t ? '今天 ' : (w.scheduled_date || '未排程') + ' ') + (w.scheduled_time || '')),
    h('div.muted', w.address.address), w.address.access_note ? h('div.small', '🔑 ' + w.address.access_note) : null, w.materials_ready ? null : chip('材料未備', 'warn'),
    h('div.small.muted', { style: 'margin-top:4px' }, w.lines.map(l => `${l.name}×${l.qty}`).join('、')));
  root.append(h('div.topbar', h('h1', '我的工單'), h('div.grow'), h('span.muted', ctx.user.display_name)),
    active.length ? active.map(card) : empty('目前沒有被指派的工單'),
    recentDone.length ? h('details', h('summary.muted', { style: 'cursor:pointer;margin:12px 0' }, '最近完工'), recentDone.map(card)) : null);
}
