import { get, put } from './api.js';
import { dialog, empty, fail, h, toast } from './ui.js';

const TYPES = { indoor: '室內機', outdoor: '室外機', standalone: '獨立機' };
const STATUS = { inactive: '停用', retired: '已退役', unverified: '待確認' };

export function unitLabel(unit) {
  return [unit.system_name, TYPES[unit.unit_type], unit.location, unit.brand, unit.model, STATUS[unit.status]].filter(Boolean).join(' ・ ');
}

export async function addressUnits(addressId) {
  const equipment = await get(`/api/addresses/${addressId}/equipment`);
  const units = [...equipment.systems.flatMap(system => system.units.map(unit => ({ ...unit, system_name: system.name, system_active: system.status === 'active' }))), ...equipment.standalone];
  const replacements = new Map();
  for (const unit of units) {
    if (unit.replaced_by_unit_id && unit.retired_at) {
      const oldDate = replacements.get(unit.replaced_by_unit_id) || '';
      if (unit.retired_at > oldDate) replacements.set(unit.replaced_by_unit_id, unit.retired_at);
    }
  }
  return units.map(unit => ({ ...unit, replacement_date: replacements.get(unit.id) || '' }));
}

export function workOrderUnitPicker(units, selectedIds = [], expanded = false, getDate = () => '') {
  const selected = new Set(selectedIds);
  const choices = units.map(unit => ({ unit, check: h('input', { type: 'checkbox', style: 'width:auto' }) }));
  function relatedIds(unit) {
    const date = (getDate() || '').slice(0, 10);
    const canLink = u => u.status !== 'retired' && (!date || !u.replacement_date || u.replacement_date.slice(0, 10) <= date);
    if (!unit.system_active || !unit.system_id || !canLink(unit)) return [unit.id];
    return units.filter(u => u.system_id === unit.system_id && canLink(u)).map(u => u.id);
  }
  function value() {
    const linked = new Set();
    for (const unit of units) if (selected.has(unit.id)) relatedIds(unit).forEach(id => linked.add(id));
    return [...linked];
  }
  const summary = h('summary');
  const refresh = () => {
    const linked = new Set(value());
    choices.forEach(({ unit, check }) => { check.checked = linked.has(unit.id); });
    summary.textContent = linked.size ? `已選 ${linked.size} 台機組` : '選擇對應機組';
  };
  choices.forEach(({ unit, check }) => check.addEventListener('change', () => {
    if (check.checked) selected.add(unit.id);
    else relatedIds(unit).forEach(id => selected.delete(id));
    refresh();
  }));
  refresh();
  const element = units.length ? h('details.wo-unit-picker', { open: expanded }, summary,
    h('div.wo-unit-options', choices.map(({ unit, check }) => h('label.row', check, h('span', unitLabel(unit)))))) : empty('此地址尚未登錄機組');
  return { element, value, refresh };
}

export async function saveWorkOrderUnits(workOrderId, lines, warning) {
  warning.hidden = true;
  try {
    await put(`/api/workorders/${workOrderId}/units`, { lines });
    return true;
  } catch (e) {
    warning.textContent = e.status === 404 && e.detail === 'Not Found'
      ? '目前後端尚未載入機組關聯功能，請重新啟動系統服務後再試。'
      : (e.message || '機組關聯儲存失敗，請重試。');
    warning.hidden = false;
    return false;
  }
}

export async function editWorkOrderUnits(workOrderId, onDone, alive = () => true) {
  try {
    const order = await get('/api/workorders/' + workOrderId);
    const units = await addressUnits(order.address.id);
    if (!alive()) return;
    const rows = order.lines.map(line => ({ line, picker: workOrderUnitPicker(units, line.unit_ids, true, () => order.scheduled_date || order.created_at) }));
    const warning = h('div.banner.bad', { hidden: true, role: 'alert' });
    dialog({ title: `機組關聯 ・ ${order.wo_no}`, wide: true,
      body: h('div', h('p.muted', '為施工項目選擇機組，同空調系統內的機組會一起關聯，儲存後更新施工 / 保養履歷。'),
        rows.map(({ line, picker }) => h('div.card', h('div.row', h('b', line.name), h('span.muted', `${line.qty} ${line.unit}`)), picker.element)), warning),
      actions: [{ label: '取消', onclick() { } }, { label: '儲存機組關聯', kind: 'pri', async onclick() {
        const lines = rows.map(({ line, picker }) => ({ work_order_line_id: line.id, unit_ids: picker.value(), base_unit_ids: line.unit_ids }));
        if (!await saveWorkOrderUnits(order.id, lines, warning)) return false;
        toast('已更新機組關聯', 'ok');
        await onDone();
      } }] });
  } catch (e) { fail(e); }
}
