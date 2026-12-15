// API 封裝：Bearer token、401 導回登入、錯誤訊息整理、冪等鍵
export class ApiError extends Error {
  constructor(msg, status, detail) { super(msg); this.status = status; this.detail = detail; }
}
export const me = () => JSON.parse(localStorage.getItem('user') || 'null');
export const uuid = () => (crypto.randomUUID ? crypto.randomUUID() : String(Date.now()) + Math.random().toString(16).slice(2));

function messageOf(d) {
  if (!d) return '發生錯誤';
  if (typeof d === 'string') return d;
  if (d.message) return d.message;
  if (Array.isArray(d)) return d.map(x => (x.loc ? x.loc.slice(1).join('.') + '：' : '') + (x.msg || '')).join('；');
  return JSON.stringify(d);
}

export async function api(method, path, body, opts = {}) {
  const headers = { Authorization: 'Bearer ' + (localStorage.getItem('token') || '') };
  let payload;
  if (body instanceof FormData) payload = body;
  else if (body !== undefined) { headers['Content-Type'] = 'application/json'; payload = JSON.stringify(body); }
  if (opts.idem) headers['Idempotency-Key'] = opts.idem;
  const r = await fetch(path, { method, headers, body: payload, signal: opts.signal });
  if (r.status === 401) {
    localStorage.removeItem('token'); localStorage.removeItem('user');
    location.href = '/login.html'; throw new ApiError('未登入', 401);
  }
  const ct = r.headers.get('content-type') || '';
  const data = ct.includes('json') ? await r.json() : await r.blob();
  if (!r.ok) {
    if (r.status === 403 && data && data.detail && data.detail.code === 'must_change_password') window.dispatchEvent(new Event('must-change-pw'));
    throw new ApiError(messageOf(data && data.detail), r.status, data && data.detail);
  }
  return data;
}
export const get = (p, o) => api('GET', p, undefined, o);
export const post = (p, b, o) => api('POST', p, b ?? {}, o);
export const put = (p, b, o) => api('PUT', p, b, o);
export const patch = (p, b, o) => api('PATCH', p, b, o);
export const del = (p, o) => api('DELETE', p, undefined, o);

// 下載（Excel/CSV）：需要帶 token，所以用 fetch → blob
export async function download(path, filename) {
  const blob = await get(path);
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob); a.download = filename; a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 2000);
}
