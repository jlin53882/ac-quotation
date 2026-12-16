// 電話判斷（純函式、無 DOM，可用 node 直接測試）
// 回傳 { text, href }；href 為 null 表示不是可撥打的號碼（例：「LINE 通話」、兩支電話寫在同一欄）
export function parsePhone(raw) {
  const text = String(raw ?? '').trim();
  if (!text) return { text: '', href: null };
  const m = text.match(/^(\+?[\d\s\-().]+?)\s*(?:(?:#|ext\.?|x|分機)\s*(\d{1,6}))?$/i);
  if (!m) return { text, href: null };
  const digits = m[1].replace(/\D/g, '');
  if (digits.length < 6 || digits.length > 15) return { text, href: null };
  // 空白分隔、且不只一段本身就像完整電話（≥6 位）→ 其實是兩支電話寫在同一欄，不要串成一支
  if (m[1].trim().replace(/^\+\d{1,3}[\s-]?/, '').split(/\s+/).filter(t => t.replace(/\D/g, '').length >= 6).length > 1) return { text, href: null };
  return { text, href: 'tel:' + (m[1].trim().startsWith('+') ? '+' : '') + digits + (m[2] ? ';ext=' + m[2] : '') };
}
