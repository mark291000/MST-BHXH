import { CONFIG } from "./config.js";

const KEY = "tracuu_session";
const base = () => CONFIG.API_BASE.replace(/\/+$/, "");

export const session = { token: "", exp: 0, email: "", name: "", picture: "", perms: {} };

export function loadSession() {
  try {
    const s = JSON.parse(sessionStorage.getItem(KEY) || "null");
    if (s && s.token && s.exp * 1000 > Date.now() + 60000) {
      Object.assign(session, s);
      return true;
    }
  } catch (e) { /* ignore */ }
  clearSession();
  return false;
}

export function saveSession(data) {
  Object.assign(session, {
    token: data.token ?? session.token, exp: data.exp ?? session.exp,
    email: data.email ?? session.email, name: data.name ?? session.name,
    picture: data.picture ?? session.picture, perms: data.perms ?? session.perms,
  });
  sessionStorage.setItem(KEY, JSON.stringify(session));
}

export function clearSession() {
  Object.assign(session, { token: "", exp: 0, email: "", name: "", picture: "", perms: {} });
  sessionStorage.removeItem(KEY);
}

export class ApiError extends Error {
  constructor(status, code, message, data) {
    super(message);
    this.status = status;
    this.code = code;
    this.data = data || {};
  }
}

const listeners = { auth: [] };
export function onAuthExpired(fn) { listeners.auth.push(fn); }

export async function api(path, { method = "GET", body, signal, auth = true } = {}) {
  const headers = { "Content-Type": "application/json" };
  if (auth && session.token) headers.Authorization = `Bearer ${session.token}`;
  let r;
  try {
    r = await fetch(base() + path, {
      method, headers, signal, body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch (e) {
    if (e && e.name === "AbortError") throw e;
    throw new ApiError(0, "network", "Không kết nối được máy chủ. Vui lòng kiểm tra mạng.");
  }
  let data = null;
  try { data = await r.json(); } catch (e) { data = null; }
  if (!r.ok) {
    const d = (data && data.detail && typeof data.detail === "object") ? data.detail : {};
    const msg = d.message || (typeof data?.detail === "string" ? data.detail : "") || `Lỗi máy chủ (${r.status})`;
    const err = new ApiError(r.status, d.code || "http", msg, d);
    if (r.status === 401 && auth) listeners.auth.forEach((fn) => fn(err));
    throw err;
  }
  return data;
}

export const usage = {
  pending: 0,
  timer: 0,
  start() {
    if (this.timer) return;
    this.timer = setInterval(() => this.flush(), CONFIG.USAGE_FLUSH_SECS * 1000);
    window.addEventListener("pagehide", () => this.beacon());
    document.addEventListener("visibilitychange", () => {
      if (document.visibilityState === "hidden") this.beacon();
    });
  },
  add(n) { if (n > 0) this.pending += n; },
  async flush() {
    if (!this.pending || !session.token) return;
    const n = this.pending;
    this.pending = 0;
    try {
      await api("/api/usage", { method: "POST", body: { count: n } });
    } catch (e) {
      this.pending += n;
    }
  },
  beacon() {
    if (!this.pending || !session.token) return;
    const ok = navigator.sendBeacon?.(base() + "/api/usage",
      JSON.stringify({ count: this.pending, token: session.token }));
    if (ok) this.pending = 0;
  },
};
