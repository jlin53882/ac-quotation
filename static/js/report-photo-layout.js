// 以照片 ID 和排索引調整位置；保持每排最多四張。
export function moveReportPhoto(rows, aid, target) {
  const source = rows.find(row => row.includes(aid));
  if (!source || target.aid === aid) return false;
  const destination = target.row == null ? [] : rows[target.row];
  if (!destination) return false;
  const sourceIndex = source.indexOf(aid);
  if (source !== destination && destination.length >= 4) {
    const targetIndex = destination.indexOf(target.aid);
    if (targetIndex < 0) return false;
    [source[sourceIndex], destination[targetIndex]] = [destination[targetIndex], aid];
    return true;
  }
  if (target.aid != null && !destination.includes(target.aid)) return false;
  source.splice(sourceIndex, 1);
  const insertAt = target.aid == null ? destination.length : destination.indexOf(target.aid) + (target.after ? 1 : 0);
  destination.splice(insertAt, 0, aid);
  if (target.row == null) rows.push(destination);
  if (!source.length) rows.splice(rows.indexOf(source), 1);
  return true;
}

// Pointer Events 同時處理滑鼠、觸控筆和手機觸控。
export function enableReportPhotoDrag(layout, onDrop) {
  let drag = null;
  let frame = 0;
  const highlightClasses = ['drop-before', 'drop-after', 'drop-above', 'drop-below', 'drop-target'];

  function clearTarget() {
    if (drag?.target) drag.target.element.classList.remove(...highlightClasses);
  }

  function findTarget(x, y) {
    const hit = document.elementFromPoint(x, y);
    if (!hit || !layout.contains(hit)) return null;
    const newRow = hit.closest('[data-new-photo-row]');
    if (newRow) return { element: newRow, row: null, aid: null, after: false, highlight: 'drop-target' };
    const row = hit.closest('[data-photo-row]');
    if (!row) return null;
    const card = hit.closest('[data-photo-aid]');
    const rowIndex = Number(row.dataset.photoRow);
    const full = rowIndex !== drag.sourceRow && row.querySelectorAll('[data-photo-aid]').length >= 4;
    if (!card) return full ? null : { element: row, row: rowIndex, aid: null, after: false, highlight: 'drop-target' };
    const aid = Number(card.dataset.photoAid);
    if (aid === drag.aid) return null;
    const vertical = getComputedStyle(card.parentElement).gridTemplateColumns.trim().split(/\s+/).length === 1;
    const rect = card.getBoundingClientRect();
    const after = vertical ? y > rect.top + rect.height / 2 : x > rect.left + rect.width / 2;
    const highlight = full ? 'drop-target' : vertical ? (after ? 'drop-below' : 'drop-above') : (after ? 'drop-after' : 'drop-before');
    return { element: card, row: rowIndex, aid, after, highlight };
  }

  function updateTarget() {
    clearTarget();
    drag.target = findTarget(drag.x, drag.y);
    if (drag.target) drag.target.element.classList.add(drag.target.highlight);
  }

  function scrollWhileDragging() {
    if (!drag?.active) return;
    if (!layout.isConnected) { finish(); return; }
    const scroller = layout.closest('.body');
    if (scroller) {
      const rect = scroller.getBoundingClientRect();
      const edge = 56;
      const speed = drag.y < rect.top + edge ? -Math.min(16, (rect.top + edge - drag.y) / 4) :
        drag.y > rect.bottom - edge ? Math.min(16, (drag.y - rect.bottom + edge) / 4) : 0;
      if (speed) { scroller.scrollTop += speed; updateTarget(); }
    }
    frame = requestAnimationFrame(scrollWhileDragging);
  }

  function start(event) {
    const handle = event.target.closest('.report-photo-drag-handle');
    if (!handle || drag || !event.isPrimary || event.button !== 0) return;
    const card = handle.closest('[data-photo-aid]');
    const row = card.closest('[data-photo-row]');
    drag = { pointerId: event.pointerId, aid: Number(card.dataset.photoAid), source: card, sourceRow: Number(row.dataset.photoRow), handle, x: event.clientX, y: event.clientY, startX: event.clientX, startY: event.clientY };
    layout.setPointerCapture(event.pointerId);
  }

  function move(event) {
    if (!drag || event.pointerId !== drag.pointerId) return;
    drag.x = event.clientX;
    drag.y = event.clientY;
    if (!drag.active && Math.hypot(drag.x - drag.startX, drag.y - drag.startY) < 6) return;
    event.preventDefault();
    if (!drag.active) {
      drag.active = true;
      drag.source.classList.add('is-dragging');
      drag.preview = drag.handle.cloneNode(true);
      drag.preview.classList.add('report-drag-preview');
      drag.preview.setAttribute('aria-hidden', 'true');
      drag.preview.tabIndex = -1;
      document.body.append(drag.preview);
      frame = requestAnimationFrame(scrollWhileDragging);
    }
    drag.preview.style.left = `${drag.x}px`;
    drag.preview.style.top = `${drag.y}px`;
    updateTarget();
  }

  function finish(event) {
    if (!drag || (event && event.pointerId !== drag.pointerId)) return;
    const target = drag.active && event?.type === 'pointerup' ? findTarget(event.clientX, event.clientY) : null;
    const aid = drag.aid;
    const pointerId = drag.pointerId;
    clearTarget();
    drag.source.classList.remove('is-dragging');
    drag.preview?.remove();
    drag = null;
    cancelAnimationFrame(frame);
    if (layout.hasPointerCapture(pointerId)) layout.releasePointerCapture(pointerId);
    if (target) onDrop(aid, target);
  }

  layout.addEventListener('pointerdown', start);
  layout.addEventListener('pointermove', move);
  layout.addEventListener('pointerup', finish);
  layout.addEventListener('pointercancel', finish);
  layout.addEventListener('lostpointercapture', event => { if (event.target === layout) finish(event); });
  return () => finish();
}
