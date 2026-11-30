export const nfc = (s) => String(s ?? "").normalize("NFC").replace(/\u00a0/g, " ");

export function stripAccents(s) {
  return String(s ?? "").normalize("NFD").replace(/[\u0300-\u036f]/g, "")
    .replace(/đ/g, "d").replace(/Đ/g, "D");
}

export function esc(s) {
  return String(s ?? "").replace(/[&<>"']/g, (c) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  }[c]));
}

export function proper(s, keepAbbr = false) {
  s = nfc(s).split(/\s+/).filter(Boolean).join(" ");
  if (!s) return s;
  const allUpper = s === s.toUpperCase();
  return s.split(" ").map((w) => {
    const letters = [...w].filter((c) => /\p{L}/u.test(c));
    if (!letters.length || (keepAbbr && !allUpper && letters.length >= 2 && letters.length <= 4
      && w === w.toUpperCase())) return w;
    return w.toLowerCase().replace(/(^|[(\-/.])([\p{L}\p{N}_])/gu, (m, a, b) => a + b.toUpperCase());
  }).join(" ");
}

export function sortKey(v, blank) {
  if (v === blank) return [2, ""];
  const s = stripAccents(v).toLowerCase();
  return /^\d+$/.test(s) ? [0, s.padStart(20, "0")] : [1, s];
}

export function cmpKey(a, b) {
  if (a[0] !== b[0]) return a[0] - b[0];
  return a[1] < b[1] ? -1 : a[1] > b[1] ? 1 : 0;
}

export function stamp() {
  const d = new Date();
  const p = (n) => String(n).padStart(2, "0");
  return `${d.getFullYear()}${p(d.getMonth() + 1)}${p(d.getDate())}_${p(d.getHours())}${p(d.getMinutes())}`;
}

export function rafThrottle(fn) {
  let id = 0;
  return () => {
    if (id) return;
    id = requestAnimationFrame(() => { id = 0; fn(); });
  };
}
