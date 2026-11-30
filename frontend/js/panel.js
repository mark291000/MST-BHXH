import { CONFIG } from "./config.js";
import { api, ApiError, usage } from "./api.js";
import { ExcelGrid, ICON, isEmpty } from "./grid.js";
import { dlgError, dlgInfo, dlgWarning, dlgYesNo } from "./dialog.js";
import { esc, nfc, proper, rafThrottle, stamp } from "./util.js";
import { autoProvincePlan, canonProvince, cccdProvinceCode, newProvName, toNewProvince } from "./provinces.js";

export const KIND_COLOR = {
  pending: "#6B7280", run: "#1D4ED8", ok: "#15803D", none: "#B45309", captcha: "#B91C1C",
  err: "#B91C1C", paused: "#D97706", wait: "#0E7490",
};
const C_TEXT = "#1F2937";
const RETRY_KINDS = ["captcha", "err"];
const N_WORKERS = CONFIG.N_WORKERS;
const EXCELJS_URLS = [
  "https://cdn.jsdelivr.net/npm/exceljs@4.4.0/dist/exceljs.min.js",
  "https://unpkg.com/exceljs@4.4.0/dist/exceljs.min.js",
];

const mstNorm = (key, v) => nfc(v).replace(/\s/g, "").toUpperCase();
const mstValidate = (vals) => (vals[0] ? "" : "Thiếu dữ liệu");
const mstMakeItem = (row) => ({ key: row.id, code: row.vals[0], sig: row.vals[0].toUpperCase() });

function bhxhNorm(key, v) {
  if (key === "cccd") return nfc(v).replace(/\s/g, "");
  if (key === "tinh") return canonProvince(v) || proper(v);
  return proper(v);
}

function bhxhValidate([tinh, cccd, ten]) {
  if (!(cccd && ten)) return "Thiếu dữ liệu";
  if (tinh && toNewProvince(tinh) === null) return "Sai Tỉnh/TP";
  if (!/\d{6,}/.test(cccd)) return "Sai CCCD";
  return "";
}

function bhxhMakeItem(row) {
  const [tinh, cccd, ten] = row.vals;
  return {
    key: row.id, tinh, cccd, ten, auto: !tinh,
    sig: JSON.stringify([tinh ? toNewProvince(tinh) : "auto", cccd, ten.toLowerCase()]),
  };
}

const LABELS = (none) => ({
  pending: "Chưa xử lý", run: "Đang tra cứu", ok: "Thành công", none,
  captcha: "Không giải được captcha", err: "Lỗi", paused: "Tạm dừng", wait: "Chờ lượt",
});

export const MST_CFG = {
  id: "mst", tab: "Tra cứu MST", prefix: "KetQua_TraCuu_MST", labels: LABELS("Không có MST"),
  cols: [["code", "Mã số thuế / CCCD", 2, 175, "w"]],
  out: [["Mã số thuế", 2, 120, "w"], ["Tên người nộp thuế", 3, 170, "w"],
    ["Cơ quan thuế quản lý", 4, 180, "w"], ["Trạng thái MST", 3, 150, "w"]],
  norm: mstNorm, validate: mstValidate, makeItem: mstMakeItem,
  textCols: ["Mã số thuế / CCCD", "Mã số thuế"], numCols: [],
  lookup: (item, signal) => api("/api/lookup/mst", { method: "POST", body: { code: item.code }, signal }),
};

export const BHXH_CFG = {
  id: "bhxh", tab: "Tra cứu BHXH", prefix: "KetQua_TraCuu_BHXH", labels: LABELS("Không có kết quả"),
  cols: [["tinh", "Tỉnh/TP", 2, 130, "w"], ["cccd", "CCCD", 2, 120, "w"], ["ten", "Họ tên", 3, 150, "w"]],
  out: [["Mã số BHXH", 2, 135, "w"], ["Giới tính", 1, 100, "c"], ["Năm sinh", 1, 100, "c"],
    ["Mã hộ", 2, 110, "w"], ["Địa chỉ", 5, 200, "w"]],
  norm: bhxhNorm, validate: bhxhValidate, makeItem: bhxhMakeItem,
  textCols: ["CCCD", "Mã số BHXH", "Mã hộ"], numCols: ["Năm sinh"],
  lookup: (item, signal) => api("/api/lookup/bhxh", {
    method: "POST", body: { tinh: item.tinh, cccd: item.cccd, ten: item.ten }, signal,
  }),
};

class Scheduler {
  constructor(panel) {
    this.p = panel;
    this.full = [];
    this.fullRun = 0;
    this.fullRunning = new Map();
    this.auto = new Map();
    this.hold = new Set();
    this.held = new Map();
  }

  addFull(item, front = false) {
    this.hold.delete(item.key);
    if (front) this.full.unshift(item); else this.full.push(item);
  }

  addAuto(item, plan, pstate, front = false) {
    const key = item.key;
    this.hold.delete(key);
    this.auto.set(key, { item, plan: [...plan], ps: [...pstate], run: 0, over: false });
    if (front) this.auto = new Map([[key, this.auto.get(key)], ...[...this.auto].filter(([k]) => k !== key)]);
  }

  static todo(st) {
    return st.ps.indexOf("todo");
  }

  give(st, i) {
    st.ps[i] = "run";
    st.run += 1;
    this.p.evPstat(st.item.key, i, "run");
    return { type: "auto", item: st.item, i, nk: st.plan[i] };
  }

  finalize(st) {
    st.over = true;
    const key = st.item.key;
    this.hold.delete(key);
    const errs = st.ps.filter((x) => x === "err").length;
    if (errs === st.ps.length) this.p.evResult(key, [], "err", "Lỗi: không tra cứu được Tỉnh/TP nào");
    else if (errs) this.p.evResult(key, [], "none", `Không có kết quả (${errs} Tỉnh/TP lỗi)`);
    else this.p.evResult(key, [], "none", "Không có kết quả");
  }

  live() {
    const out = [];
    for (const [key, st] of this.auto) {
      if (st.over) continue;
      if (st.run === 0 && Scheduler.todo(st) < 0) { this.finalize(st); continue; }
      if (this.hold.has(key)) continue;
      out.push(st);
    }
    return out;
  }

  nextTask() {
    const autos = this.live();
    if (this.full.length || this.fullRun) {
      if (autos.length && autos.reduce((s, st) => s + st.run, 0) === 0) {
        const i = Scheduler.todo(autos[0]);
        if (i >= 0) return this.give(autos[0], i);
      }
      if (this.full.length) {
        this.fullRun += 1;
        const item = this.full.shift();
        this.fullRunning.set(item.key, item);
        return { type: "full", item };
      }
      return "wait";
    }
    if (!autos.length) return null;
    if (autos.length === 1) {
      const st = autos[0];
      if (st.ps.length && (st.ps[0] === "todo" || st.ps[0] === "run") && st.run > 0) return "wait";
      const i = Scheduler.todo(st);
      if (i >= 0 && st.run < N_WORKERS) return this.give(st, i);
      return "wait";
    }
    let active = autos.filter((st) => st.run > 0).length;
    for (const st of autos) {
      if (st.run > 0) continue;
      if (active >= N_WORKERS) break;
      const i = Scheduler.todo(st);
      if (i >= 0) return this.give(st, i);
    }
    return "wait";
  }

  fullDone(item) {
    this.fullRun = Math.max(0, this.fullRun - 1);
    this.fullRunning.delete(item.key);
    this.hold.delete(item.key);
  }

  autoDone(task, rows, kind) {
    const { item, i, nk } = task;
    const key = item.key;
    const st = this.auto.get(key);
    if (!st) return;
    st.run = Math.max(0, st.run - 1);
    if (st.over) {
      st.ps[i] = "done";
      this.p.evPstat(key, i, "done");
      return;
    }
    if (kind === "ok") {
      st.ps[i] = "found";
      st.over = true;
      this.hold.delete(key);
      this.p.evPstat(key, i, "found");
      this.p.evProvFound(key, newProvName(nk));
      this.p.evResult(key, rows || [], "ok", "Thành công");
      return;
    }
    st.ps[i] = kind === "none" ? "done" : "err";
    this.p.evPstat(key, i, st.ps[i]);
    if (st.run === 0 && Scheduler.todo(st) < 0) this.finalize(st);
  }

  backTodo(task) {
    const st = this.auto.get(task.item.key);
    if (!st) return;
    st.run = Math.max(0, st.run - 1);
    if (st.ps[task.i] === "run") {
      st.ps[task.i] = "todo";
      this.p.evPstat(task.item.key, task.i, "todo");
    }
  }

  abort(task) {
    if (task.type === "full") {
      const item = task.item;
      this.fullRun = Math.max(0, this.fullRun - 1);
      this.fullRunning.delete(item.key);
      if (this.hold.has(item.key)) this.held.set(item.key, item);
      else this.full.unshift(item);
      return;
    }
    this.backTodo(task);
  }

  rowStopped(task) {
    this.abort(task);
  }

  pause(key) {
    const st = this.auto.get(key);
    if (st && !st.over) { this.hold.add(key); return true; }
    const idx = this.full.findIndex((it) => it.key === key);
    if (idx >= 0) {
      const [it] = this.full.splice(idx, 1);
      this.held.set(key, it);
      this.hold.add(key);
      return true;
    }
    if (this.fullRunning.has(key)) { this.hold.add(key); return true; }
    return false;
  }

  resume(key) {
    if (!this.hold.has(key)) return false;
    this.hold.delete(key);
    const item = this.held.get(key);
    if (item) {
      this.held.delete(key);
      this.full.unshift(item);
      return true;
    }
    const st = this.auto.get(key);
    if (st && !st.over) {
      this.auto = new Map([[key, st], ...[...this.auto].filter(([k]) => k !== key)]);
      return true;
    }
    return this.fullRunning.has(key);
  }

  hasWork() {
    if (this.full.length) return true;
    for (const [k, st] of this.auto) {
      if (!st.over && !this.hold.has(k) && Scheduler.todo(st) >= 0) return true;
    }
    return false;
  }

  remainingIds() {
    const ids = this.full.map((it) => it.key);
    for (const [k, st] of this.auto) if (!st.over && !this.hold.has(k)) ids.push(k);
    return ids;
  }
}

function loadScript(src) {
  return new Promise((resolve, reject) => {
    const s = document.createElement("script");
    s.src = src;
    s.onload = resolve;
    s.onerror = () => reject(new Error("Không tải được thư viện xuất Excel."));
    document.head.appendChild(s);
  });
}

export class LookupPanel {
  constructor(app, parent, cfg) {
    this.app = app;
    this.cfg = cfg;
    this.labels = cfg.labels;
    this.locked = false;
    this.sched = new Scheduler(this);
    this.running = false;
    this.stopping = false;
    this.stopReason = "";
    this.pausing = false;
    this.paused = null;
    this.lastStop = "";
    this.active = 0;
    this.ctrls = new Set();
    this.inflight = new Map();
    this.followers = new Map();
    this.sigLead = new Map();
    this.spin = new Map();
    this.queued = new Set();
    this.refresh = rafThrottle(() => { this.grid.rebuild(); this.updateSummary(); });
    this.buildDom(parent);
    this.updateSummary();
  }

  buildDom(parent) {
    const el = document.createElement("section");
    el.className = "panel hidden";
    el.innerHTML = `
      <div class="card main-card">
        <div class="toolbar">
          <h2>Danh sách tra cứu</h2>
          <span class="badge" data-r="count">0 dòng</span>
          <span class="hint">Nhập / dán trực tiếp vào các cột nhập liệu. Cột <span class="lk-inline">${ICON.lock}</span> là dữ liệu tra về, không chỉnh sửa.</span>
          <span class="spacer"></span>
          <button type="button" class="btn" data-a="unfilter">Bỏ lọc</button>
          <button type="button" class="btn" data-a="clear">Xóa tất cả</button>
          <button type="button" class="btn btn-copy" data-a="copy">Copy bảng</button>
          <button type="button" class="btn btn-accent" data-a="export">Xuất XLSX</button>
        </div>
        <div class="grid-host"></div>
      </div>
      <div class="card footer">
        <button type="button" class="btn btn-start" data-a="run">${ICON.play}<span>Bắt đầu tra cứu</span></button>
        <button type="button" class="btn btn-stop" data-a="pause" disabled>${ICON.pause}<span>Tạm dừng</span></button>
        <div class="state" data-r="state" aria-live="polite">Sẵn sàng</div>
        <div class="progress"><div class="bar" data-r="bar"></div></div>
        <span class="pct" data-r="pct">0/0</span>
        <div class="stats">
          <span data-s="ok" style="color:${KIND_COLOR.ok}"></span>
          <span data-s="none" style="color:${KIND_COLOR.none}"></span>
          <span data-s="err" style="color:${KIND_COLOR.err}"></span>
          <span data-s="pending" style="color:${KIND_COLOR.pending}"></span>
        </div>
      </div>
      <div class="lock-overlay hidden"><div class="lock-box">${ICON.lock}<div>Chưa được cấp quyền sử dụng trang này</div></div></div>`;
    parent.appendChild(el);
    this.el = el;
    const q = (s) => el.querySelector(s);
    this.btnRun = q('[data-a="run"]');
    this.btnPause = q('[data-a="pause"]');
    this.btnClear = q('[data-a="clear"]');
    this.btnCopy = q('[data-a="copy"]');
    this.btnUnfilter = q('[data-a="unfilter"]');
    this.btnExport = q('[data-a="export"]');
    this.controls = [this.btnRun, this.btnClear, this.btnCopy, this.btnUnfilter, this.btnExport];
    this.lblState = q('[data-r="state"]');
    this.lblCount = q('[data-r="count"]');
    this.bar = q('[data-r="bar"]');
    this.pct = q('[data-r="pct"]');
    this.stats = Object.fromEntries([...el.querySelectorAll("[data-s]")].map((s) => [s.dataset.s, s]));
    this.overlay = q(".lock-overlay");
    el.addEventListener("click", (e) => {
      const a = e.target.closest("button[data-a]");
      if (!a || a.disabled) return;
      const act = a.dataset.a;
      if (act === "run") this.start();
      else if (act === "pause") this.onPauseBtn();
      else if (act === "clear") this.clearAll();
      else if (act === "copy") this.copyTable();
      else if (act === "export") this.exportXlsx();
      else if (act === "unfilter") this.grid.clearFilters();
    });
    const cols = this.cfg.cols.map(([key, title, weight, min, align]) => ({ key, title, kind: "data", weight, min, align }));
    this.cfg.out.forEach(([title, weight, min, align], i) => cols.push({ key: `o${i}`, title, kind: "out", oi: i, weight, min, align }));
    cols.push({ key: "_status", title: "Kết quả tra cứu", kind: "status", weight: 3, min: 190, align: "w" });
    this.grid = new ExcelGrid(this, q(".grid-host"), cols);
  }

  show(on) { this.el.classList.toggle("hidden", !on); if (on) this.grid.schedule(); }

  lbl(text, color = C_TEXT) {
    this.lblState.textContent = text;
    this.lblState.style.color = color;
  }

  setLocked(flag) {
    const was = this.locked;
    this.locked = flag;
    if (flag) this.paused = null;
    this.syncControls();
    if (flag) this.lbl("Chưa được cấp quyền sử dụng trang này", KIND_COLOR.err);
    else if (was) this.lbl("Sẵn sàng");
    this.grid.schedule();
  }

  showOverlay(on) { this.overlay.classList.toggle("hidden", !on); this.el.classList.toggle("blocked", on); }

  syncControls() {
    const lock = this.locked, run = this.running;
    for (const b of this.controls) b.disabled = lock;
    if (!lock) { this.btnRun.disabled = run; this.btnClear.disabled = run; }
    const b = this.btnPause;
    if (run) {
      b.innerHTML = this.pausing ? "<span>Đang tạm dừng...</span>" : `${ICON.pause}<span>Tạm dừng</span>`;
      b.className = "btn btn-stop";
      b.disabled = this.stopping;
    } else if (this.paused && !lock) {
      b.innerHTML = `${ICON.play}<span>Tiếp tục</span>`;
      b.className = "btn btn-accent";
      b.disabled = false;
    } else {
      b.innerHTML = `${ICON.pause}<span>Tạm dừng</span>`;
      b.className = "btn btn-stop";
      b.disabled = true;
    }
    this.grid.setReadonly(lock || run);
  }

  norm(key, v) { return this.cfg.norm(key, v); }

  isValid(row) { return !isEmpty(row) && !this.cfg.validate(row.vals); }

  statusCell(row) {
    if (isEmpty(row)) return ["", "#6B7280"];
    const kind = row.status;
    if (kind === "pending") {
      const reason = this.cfg.validate(row.vals);
      if (reason) return [reason, KIND_COLOR.err];
      return [this.labels.pending, KIND_COLOR.pending];
    }
    if (kind === "run" || kind === "paused" || kind === "wait") {
      const ps = row.pstate;
      if (ps && !row.vals[0]) {
        const n = kind === "run" ? Math.max(1, ps.filter((x) => x !== "todo").length)
          : ps.filter((x) => x !== "todo" && x !== "run").length;
        return [`${this.labels[kind]} ${n}/${ps.length}`, KIND_COLOR[kind]];
      }
      return [this.labels[kind], KIND_COLOR[kind]];
    }
    return [row.note || this.labels[kind], KIND_COLOR[kind]];
  }

  plistBtn(row) {
    if (this.cfg.id !== "bhxh" || isEmpty(row)) return false;
    if (cccdProvinceCode(row.vals[1]) === null) return false;
    return !row.vals[0] || !!row.psel || !!row.pauto;
  }

  canPick(row) {
    if (this.cfg.id !== "bhxh" || this.locked || !row) return false;
    if (cccdProvinceCode(row.vals[1]) === null) return false;
    if (row.status === "run" || row.status === "wait") return false;
    if (this.running && this.queued.has(row.id)) return false;
    return true;
  }

  pickProvince(rid, nk) {
    const row = this.grid.byId.get(rid);
    if (!row || !this.canPick(row)) return;
    this.grid.commit();
    const val = nk ? newProvName(nk) : "";
    if (val === row.vals[0] && !!row.psel === !!nk) return;
    this.grid.pushUndo();
    this.grid.copied = null;
    row.vals[0] = val;
    this.onRowsEdited([row], new Set([rid]));
    if (nk) row.psel = true;
    this.grid.rebuild();
    this.updateSummary();
    this.lbl(nk ? `Đã chọn ${val} – bấm Bắt đầu tra cứu để tra` : "Đã chuyển về tự dò Tỉnh/TP theo CCCD");
  }

  provPlan(row) {
    let plan = row.plan, ps = row.pstate;
    if (!plan || !ps || ps.length !== plan.length) {
      plan = autoProvincePlan(row.vals[1]);
      ps = Array(plan.length).fill("todo");
    }
    return [plan, ps];
  }

  provRunning(row) {
    if (row.status !== "run" || !row.pstate) return "";
    return row.pstate.map((x, i) => (x === "run" ? newProvName(row.plan[i]) : null)).filter(Boolean).join(", ");
  }

  rowCtrl(row) {
    if (this.locked || isEmpty(row)) return null;
    const st = row.status;
    if (st === "paused") return "play";
    if (this.running && !this.stopping && (st === "run" || st === "wait" || (st === "pending" && this.queued.has(row.id)))) return "pause";
    if (this.canRetry(row)) return "retry";
    return null;
  }

  canRetry(row) {
    return !this.locked && !this.running && !this.spin.size
      && ["ok", "none", "captcha", "err"].includes(row.status) && !isEmpty(row);
  }

  isSpinning(row) {
    return this.spin.has(row.id) || (row.status === "run" && this.running);
  }

  onRowsEdited(rows, provChanged = new Set()) {
    for (const r of rows) {
      r.status = "pending";
      r.res = [];
      r.note = "";
      delete r.plan; delete r.pstate; delete r.pauto;
      if (provChanged.has(r.id)) delete r.psel;
    }
    this.updateSummary();
  }

  deleteSelected() {
    if (this.running || this.locked) return;
    this.grid.commit();
    const ids = this.grid.selectedRowIds();
    if (!ids.length) return;
    this.grid.deleteRows(ids);
    this.updateSummary();
  }

  async clearAll() {
    if (this.running || this.locked || !this.grid.rows.length) return;
    if (!(await dlgYesNo("Xóa tất cả", "Xóa toàn bộ dữ liệu trong bảng?"))) return;
    this.grid.clear();
    this.paused = null;
    this.syncControls();
    this.updateSummary();
    this.lbl("Sẵn sàng");
  }

  group(rid) { return [rid, ...(this.followers.get(rid) || [])]; }

  updateSummary() {
    const rows = this.grid.rows.filter((r) => this.isValid(r));
    const c = { pending: 0, run: 0, paused: 0, wait: 0, ok: 0, none: 0, captcha: 0, err: 0 };
    for (const r of rows) c[r.status] = (c[r.status] || 0) + 1;
    const total = rows.length;
    const waiting = c.pending + c.run + c.paused + c.wait;
    const done = total - waiting;
    this.bar.style.width = `${total ? (done / total) * 100 : 0}%`;
    this.pct.textContent = `${done}/${total}`;
    this.lblCount.textContent = `${total} dòng`;
    const vals = { ok: c.ok, none: c.none, err: c.captcha + c.err, pending: waiting };
    const names = { ok: this.labels.ok, none: this.labels.none, err: "Lỗi", pending: this.labels.pending };
    for (const k of Object.keys(this.stats)) this.stats[k].textContent = `●  ${names[k]}: ${vals[k]}`;
  }

  evStatus(rid, st) {
    const lr = this.grid.byId.get(rid);
    const held = lr && lr.status === "paused";
    if (st === "run" && !held) this.inflight.set(rid, true);
    for (const i of this.group(rid)) {
      const row = this.grid.byId.get(i);
      if (row && row.status !== "paused") row.status = st;
    }
    if (st === "run") {
      const n = this.inflight.size;
      this.lbl(n > 1 ? `Đang tra cứu ${n} dòng đồng thời` : "Đang tra cứu...");
      this.grid.seeRow(rid);
    }
    this.refresh();
  }

  evPstat(rid, idx, pst) {
    for (const i of this.group(rid)) {
      const row = this.grid.byId.get(i);
      const ps = row ? row.pstate : null;
      if (!ps || idx >= ps.length) continue;
      ps[idx] = pst;
      if (pst === "run" && ["pending", "run", "wait"].includes(row.status)) row.status = "run";
      else if (pst === "todo" && row.status === "run" && !ps.includes("run")) row.status = "pending";
    }
    const lr = this.grid.byId.get(rid);
    if (pst === "run" && !(lr && lr.status === "paused")) {
      this.inflight.set(rid, true);
      const n = this.inflight.size;
      this.lbl(n > 1 ? `Đang tra cứu ${n} dòng đồng thời` : "Đang tra cứu...");
      this.grid.seeRow(rid);
    } else if (pst === "todo") {
      const row = this.grid.byId.get(rid);
      if (!row || !(row.pstate || []).includes("run")) this.inflight.delete(rid);
    }
    this.refresh();
  }

  evProvFound(rid, name) {
    for (const i of this.group(rid)) {
      const row = this.grid.byId.get(i);
      if (row) { row.vals[0] = name; row.pauto = true; }
    }
    this.refresh();
  }

  evResult(rid, rows, st, note) {
    this.inflight.delete(rid);
    const grp = this.group(rid);
    for (const i of grp) this.queued.delete(i);
    usage.add(grp.filter((i) => this.grid.byId.has(i)).length);
    for (const i of grp) {
      const row = this.grid.byId.get(i);
      if (row) {
        row.status = st;
        row.note = note;
        row.res = (rows || []).map((x) => [...x]);
      }
      this.spin.delete(i);
    }
    this.followers.delete(rid);
    for (const [s, lead] of [...this.sigLead]) if (lead === rid) this.sigLead.delete(s);
    this.refresh();
  }

  launch() {
    if (!this.running) {
      this.stopping = false;
      this.stopReason = "";
      this.pausing = false;
    }
    this.running = true;
    this.syncControls();
    this.pump();
  }

  pump() {
    if (!this.running || this.stopping) return;
    while (this.active < N_WORKERS) {
      const t = this.sched.nextTask();
      if (t === null) {
        if (this.active === 0) this.finish("done");
        return;
      }
      if (t === "wait") {
        if (this.active === 0) setTimeout(() => this.pump(), 250);
        return;
      }
      this.runTask(t);
    }
  }

  async runTask(t) {
    this.active += 1;
    const key = t.item.key;
    const ctrl = new AbortController();
    const entry = { ctrl, key };
    this.ctrls.add(entry);
    if (t.type === "full") this.evStatus(key, "run");
    try {
      let res;
      if (t.type === "full") {
        res = await this.cfg.lookup(t.item, ctrl.signal);
        this.sched.fullDone(t.item);
        this.evResult(key, res.rows, res.kind, res.note);
      } else {
        res = await api("/api/lookup/bhxh-province", {
          method: "POST", body: { cccd: t.item.cccd, ten: t.item.ten, province: t.nk }, signal: ctrl.signal,
        });
        this.sched.autoDone(t, res.rows, res.kind);
      }
    } catch (e) {
      if ((e && e.name === "AbortError") || ctrl.signal.aborted) {
        if (!this.stopping && this.sched.hold.has(key)) this.sched.rowStopped(t);
        else {
          this.sched.abort(t);
          if (t.type === "full" && !this.sched.hold.has(key)) this.evStatus(key, "pending");
        }
      } else if (e instanceof ApiError && [401, 403, 429, 503].includes(e.status)) {
        this.sched.abort(t);
        if (t.type === "full") this.evStatus(key, "pending");
        const reason = e.status === 401 ? "auth" : e.status === 403 ? "perm" : e.status === 429 ? "ratelimit" : "permerr";
        this.stopAll(reason, e.message);
      } else {
        const note = e instanceof ApiError ? (e.status === 0 ? e.message : `Lỗi: ${e.message}`) : `Lỗi: ${e?.message || e}`;
        if (t.type === "full") {
          this.sched.fullDone(t.item);
          this.evResult(key, [], "err", note);
        } else {
          this.sched.autoDone(t, null, "err");
        }
      }
    } finally {
      this.ctrls.delete(entry);
      this.active -= 1;
      if (this.stopping) {
        if (this.active === 0) this.finish(this.stopReason || "stopped");
      } else {
        this.pump();
      }
    }
  }

  stopAll(reason, msg = "") {
    if (!this.running) return;
    if (!this.stopping) {
      this.stopping = true;
      this.stopReason = reason;
      this.stopMsg = msg;
    }
    for (const c of this.ctrls) c.ctrl.abort();
    this.syncControls();
    if (this.active === 0) this.finish(this.stopReason);
  }

  enqueue(ids, force = false, front = false) {
    let rows = ids.map((i) => this.grid.byId.get(i)).filter(Boolean);
    rows = rows.filter((r) => this.isValid(r) && (force || r.status !== "ok"));
    if (!rows.length) return 0;
    this.paused = null;
    this.grid.undoStack = [];
    if (!this.running) this.sched = new Scheduler(this);
    const items = rows.map((row) => [row, this.cfg.makeItem(row)]);
    items.sort((a, b) => Number(!!a[1].auto) - Number(!!b[1].auto));
    let n = 0;
    for (const [row, item] of items) {
      row.status = front && this.running ? "wait" : "pending";
      this.queued.add(row.id);
      row.res = [];
      row.note = "";
      const auto = !!item.auto;
      if (auto) {
        let plan = row.plan, ps = row.pstate;
        if (force || !plan || !ps || ps.length !== plan.length || ps.includes("found")
          || (!ps.includes("todo") && !ps.includes("run"))) {
          plan = autoProvincePlan(item.cccd);
          ps = Array(plan.length).fill("todo");
        } else {
          ps = ps.map((x) => (x === "run" ? "todo" : x));
        }
        row.plan = plan;
        row.pstate = ps;
      }
      const lead = this.sigLead.get(item.sig);
      if (lead !== undefined && lead !== row.id && this.grid.byId.has(lead)) {
        if (!this.followers.has(lead)) this.followers.set(lead, []);
        this.followers.get(lead).push(row.id);
        if (auto) {
          const lr = this.grid.byId.get(lead);
          row.plan = lr.plan;
          row.pstate = lr.pstate;
        }
        continue;
      }
      this.sigLead.set(item.sig, row.id);
      if (auto) this.sched.addAuto(item, row.plan, row.pstate, front);
      else this.sched.addFull(item, front);
      n += 1;
    }
    this.grid.rebuild();
    this.updateSummary();
    if (!this.running) this.lbl("Đang bắt đầu...");
    if (n) this.launch();
    return n;
  }

  async verifyThen(action, onFail) {
    this.btnRun.disabled = true;
    this.btnPause.disabled = true;
    if (!this.running) this.lbl("Đang kiểm tra quyền truy cập...");
    const res = await this.app.verify();
    this.syncControls();
    if (res.status === "denied") { onFail?.(); return; }
    if (res.status === "auth") {
      onFail?.();
      this.authRetry = () => this.verifyThen(action, onFail);
      if (!this.running) this.lbl("Phiên đăng nhập hết hạn – đăng nhập lại để tiếp tục");
      return;
    }
    if (res.status === "error") {
      onFail?.();
      if (!this.running) this.lbl("Sẵn sàng");
      if (res.msg) await dlgError("Không kiểm tra được quyền", res.msg);
      return;
    }
    if (this.locked) {
      onFail?.();
      this.app.blockPage(this);
      return;
    }
    try {
      action();
    } catch (ex) {
      onFail?.();
      this.syncControls();
      this.lbl("Sẵn sàng");
      dlgError("Không xử lý lại được", String(ex?.message || ex));
    }
  }

  start() {
    if (this.running || this.locked) return;
    this.grid.commit();
    this.verifyThen(() => this.startChecked());
  }

  startChecked() {
    if (this.running) return;
    const rows = this.grid.rows.filter((r) => !isEmpty(r));
    if (!rows.length) {
      this.lbl("Sẵn sàng");
      dlgWarning("Thiếu dữ liệu", "Hãy nhập hoặc dán ít nhất một dòng cần tra.").then(() => this.grid.focus());
      return;
    }
    const valid = rows.filter((r) => this.isValid(r));
    if (!valid.length) {
      this.lbl("Sẵn sàng");
      dlgWarning("Dữ liệu chưa hợp lệ", "Không có dòng hợp lệ để tra cứu.\nXem cột Kết quả tra cứu để biết dòng nào cần sửa.");
      return;
    }
    const todo = valid.filter((r) => r.status === "pending" || RETRY_KINDS.includes(r.status));
    if (!todo.length) {
      this.lbl("Tất cả các dòng đã được tra cứu");
      return;
    }
    const first = (this.paused || []).filter((i) => this.grid.byId.has(i));
    const fs = new Set(first);
    this.enqueue([...first, ...todo.map((r) => r.id).filter((i) => !fs.has(i))]);
  }

  onPauseBtn() {
    if (this.running) this.pause();
    else if (this.paused && !this.locked) this.verifyThen(() => this.resumeChecked());
  }

  pause() {
    if (!this.running || this.stopping) return;
    this.pausing = true;
    this.lbl("Đang tạm dừng... (chờ các dòng đang gửi dừng lại)");
    this.stopAll("stopped");
  }

  stop() {
    this.stopAll("perm");
  }

  resumeChecked() {
    const ids = (this.paused || []).filter((i) => this.grid.byId.has(i)
      && (this.grid.byId.get(i).status === "pending" || RETRY_KINDS.includes(this.grid.byId.get(i).status)));
    if (!ids.length || this.enqueue(ids) === 0) {
      this.paused = null;
      this.syncControls();
      this.lbl("Không còn dòng nào cần tra tiếp");
    }
  }

  resumeAfterAuth() {
    if (this.authRetry) {
      const f = this.authRetry;
      this.authRetry = null;
      if (!this.running) f();
      return;
    }
    if (!this.running && this.paused && this.lastStop === "auth" && !this.locked) {
      this.lastStop = "";
      this.verifyThen(() => this.resumeChecked());
    }
  }

  retry(rid) {
    if (this.locked || this.running || this.spin.size || rid == null) return;
    const row = this.grid.byId.get(rid);
    if (!row || !["ok", "none", "captcha", "err"].includes(row.status)) return;
    this.grid.commit();
    this.spin.set(rid, "verify");
    this.grid.schedule();
    this.verifyThen(() => this.retryChecked(rid), () => { this.spin.delete(rid); this.grid.schedule(); });
  }

  retryChecked(rid) {
    const row = this.grid.byId.get(rid);
    if (!row || !this.isValid(row) || !["ok", "none", "captcha", "err"].includes(row.status)) {
      this.spin.delete(rid);
      this.grid.schedule();
      if (!this.running) this.lbl("Sẵn sàng");
      return;
    }
    const keep = this.paused;
    row.res = [];
    row.note = "";
    this.spin.set(rid, "queued");
    const n = this.enqueue([rid], true);
    if (!this.running) this.paused = keep;
    if (n === 0 && !this.running) {
      this.spin.delete(rid);
      this.grid.schedule();
      this.lbl("Sẵn sàng");
    } else {
      this.lbl("Đang tra cứu lại dòng...");
    }
  }

  leadOf(rid) {
    if (this.followers.has(rid)) return rid;
    for (const [lead, fl] of this.followers) if (fl.includes(rid)) return lead;
    return rid;
  }

  pauseRow(rid) {
    if (!this.running || this.stopping) return;
    const row = this.grid.byId.get(rid);
    if (!row || !["run", "wait", "pending"].includes(row.status)) return;
    const lead = this.leadOf(rid);
    if (!this.sched.pause(lead)) return;
    for (const i of this.group(lead)) {
      const r = this.grid.byId.get(i);
      if (r && ["run", "wait", "pending"].includes(r.status)) r.status = "paused";
      this.spin.delete(i);
    }
    this.inflight.delete(lead);
    for (const c of this.ctrls) if (c.key === lead) c.ctrl.abort();
    this.grid.rebuild();
    this.updateSummary();
    const no = (this.grid.order.get(rid) || 0) + 1;
    this.lbl(`Đã tạm dừng dòng ${no} – các dòng khác vẫn tra cứu`);
  }

  resumeRow(rid) {
    if (this.locked) return;
    const row = this.grid.byId.get(rid);
    if (!row || row.status !== "paused") return;
    this.grid.commit();
    this.verifyThen(() => this.resumeRowChecked(rid));
  }

  resumeRowChecked(rid) {
    const row = this.grid.byId.get(rid);
    if (!row || row.status !== "paused") return;
    const lead = this.leadOf(rid);
    const group = this.group(lead).filter((i) => this.grid.byId.has(i) && this.grid.byId.get(i).status === "paused");
    const no = (this.grid.order.get(rid) || 0) + 1;
    if (this.running && !this.stopping && this.sched.resume(lead)) {
      for (const i of group) {
        this.grid.byId.get(i).status = "wait";
        this.queued.add(i);
      }
      this.grid.rebuild();
      this.updateSummary();
      this.lbl(`Dòng ${no} đang chờ lượt – sẽ tra khi có request trống`);
      this.pump();
      return;
    }
    const keep = this.paused;
    for (const i of group) this.grid.byId.get(i).status = "pending";
    const n = this.enqueue(group, false, true);
    if (!this.running) this.paused = keep;
    if (n === 0) {
      this.updateSummary();
      this.lbl("Sẵn sàng");
    } else if (this.running) {
      this.lbl(`Đang tra cứu lại dòng ${no}...`);
    }
  }

  finish(reason) {
    if (!this.running) return;
    usage.flush();
    if (reason === "done" && this.sched.hasWork() && !this.stopping) { this.pump(); return; }
    let resume = [...this.inflight.keys(), ...this.sched.remainingIds()];
    for (const lead of [...resume]) resume.push(...(this.followers.get(lead) || []));
    this.inflight.clear();
    this.followers.clear();
    this.sigLead.clear();
    this.queued.clear();
    this.spin.clear();
    for (const r of this.grid.rows) if (r.status === "run" || r.status === "wait") r.status = "pending";
    const nHold = this.grid.rows.filter((r) => r.status === "paused").length;
    const holdTxt = nHold ? ` – ${nHold} dòng đang tạm dừng (bấm nút tiếp tục trên dòng để tra tiếp)` : "";
    resume = [...new Set(resume)].filter((i) => this.grid.byId.has(i)
      && (this.grid.byId.get(i).status === "pending" || RETRY_KINDS.includes(this.grid.byId.get(i).status)));
    this.running = false;
    this.stopping = false;
    this.pausing = false;
    const msg = this.stopMsg || "";
    this.stopMsg = "";
    this.lastStop = reason;
    this.paused = (["stopped", "ratelimit", "auth", "perm", "permerr"].includes(reason) && resume.length && !this.locked) ? resume : null;
    this.syncControls();
    this.grid.rebuild();
    this.updateSummary();
    if (this.locked) {
      this.lbl("Chưa được cấp quyền sử dụng trang này", KIND_COLOR.err);
    } else if (reason === "done") {
      this.lbl("Hoàn tất tra cứu" + holdTxt);
    } else if (reason === "stopped") {
      this.lbl(`Đã tạm dừng – còn ${resume.length} dòng. Bấm Tiếp tục để tra tiếp.${holdTxt}`);
    } else if (reason === "ratelimit") {
      this.lbl("Máy chủ giới hạn tốc độ – đã tạm dừng");
      dlgWarning("Máy chủ giới hạn tốc độ", "Máy chủ đang chặn do quá nhiều yêu cầu.\nVui lòng chờ 15–30 phút rồi bấm Tiếp tục.");
    } else if (reason === "auth") {
      this.lbl("Phiên đăng nhập hết hạn – đăng nhập lại để tra tiếp");
    } else if (reason === "perm") {
      this.lbl("Đã dừng – quyền truy cập thay đổi");
      this.app.verify();
    } else if (reason === "permerr") {
      this.lbl("Đã tạm dừng – không kiểm tra được quyền. Bấm Tiếp tục để thử lại.");
      if (msg) dlgError("Không kiểm tra được quyền", msg);
    } else {
      this.lbl(reason);
    }
  }

  table() {
    const g = this.grid;
    const heads = ["STT", ...g.cols.map((c) => c.title)];
    const aligns = ["c", ...g.cols.map((c) => c.align || "w")];
    const data = [], kinds = [];
    for (const ln of g.view) {
      const [row] = ln;
      if (isEmpty(row)) continue;
      data.push([(g.order.get(row.id) || 0) + 1, ...g.cols.map((c, ci) => g.cellText(ln, ci))]);
      kinds.push(row.status);
    }
    return { heads, data, kinds, aligns };
  }

  async copyTable() {
    if (this.locked) return;
    this.grid.commit();
    const { heads, data } = this.table();
    if (!data.length) { this.lbl("Chưa có dữ liệu để copy"); return; }
    const clean = (v) => String(v ?? "").replace(/[\t\r\n]+/g, " ");
    const text = [heads.join("\t"), ...data.map((r) => r.map(clean).join("\t"))].join("\r\n");
    const numJ = new Set(heads.map((h, j) => ((this.cfg.numCols || []).includes(h) ? j : -1)).filter((j) => j >= 0));
    const th = (c) => `<th style='background:#1F4E79;color:#FFFFFF;font-weight:bold;border:.5pt solid #BFC9D6'>${esc(c)}</th>`;
    const td = (j, v) => {
      v = clean(v);
      const fmt = numJ.has(j) && /^\d+$/.test(v.trim()) ? "0" : "\\@";
      return `<td style='mso-number-format:"${fmt}";border:.5pt solid #BFC9D6'>${esc(v)}</td>`;
    };
    const html = "<table style='border-collapse:collapse;font-family:Calibri;font-size:11pt'><tr>"
      + heads.map(th).join("") + "</tr>"
      + data.map((r) => `<tr>${r.map((x, j) => td(j, x)).join("")}</tr>`).join("") + "</table>";
    try {
      if (window.ClipboardItem) {
        await navigator.clipboard.write([new ClipboardItem({
          "text/plain": new Blob([text], { type: "text/plain" }),
          "text/html": new Blob([html], { type: "text/html" }),
        })]);
      } else {
        await navigator.clipboard.writeText(text);
      }
    } catch (e) {
      try { await navigator.clipboard.writeText(text); } catch (e2) {
        dlgError("Không copy được", "Trình duyệt không cho phép ghi clipboard.");
        return;
      }
    }
    this.lbl(`Đã copy ${data.length} dòng`);
    const b = this.btnCopy;
    clearTimeout(this.copyTimer);
    b.textContent = "✔ Đã copy bảng";
    b.classList.add("done");
    this.copyTimer = setTimeout(() => { b.textContent = "Copy bảng"; b.classList.remove("done"); }, 1000);
  }

  async exportXlsx() {
    if (this.locked) return;
    this.grid.commit();
    const { heads, data, kinds, aligns } = this.table();
    if (!data.length) { dlgInfo("Xuất XLSX", "Chưa có dữ liệu để xuất."); return; }
    this.lbl("Đang tạo file Excel...");
    let ExcelJS = window.ExcelJS;
    try {
      for (const url of EXCELJS_URLS) {
        if (ExcelJS) break;
        try { await loadScript(url); } catch (e) { /* thử link kế tiếp */ }
        ExcelJS = window.ExcelJS;
      }
      if (!ExcelJS) throw new Error("Không tải được thư viện xuất Excel. Vui lòng kiểm tra mạng.");
    } catch (e) {
      this.lbl("Sẵn sàng");
      dlgError("Thiếu thư viện", e.message);
      return;
    }
    const wb = new ExcelJS.Workbook();
    const ws = wb.addWorksheet("Kết quả");
    ws.addRow(heads);
    for (const r of data) ws.addRow([r[0], ...r.slice(1).map((x) => String(x ?? ""))]);
    const side = { style: "thin", color: { argb: "FFBFC9D6" } };
    const border = { left: side, right: side, top: side, bottom: side };
    ws.getRow(1).height = 28;
    ws.getRow(1).eachCell((cell) => {
      cell.font = { bold: true, color: { argb: "FFFFFFFF" } };
      cell.fill = { type: "pattern", pattern: "solid", fgColor: { argb: "FF1F4E79" } };
      cell.alignment = { horizontal: "center", vertical: "middle", wrapText: true };
      cell.border = border;
    });
    const textIdx = new Set(this.cfg.textCols.map((h) => heads.indexOf(h) + 1).filter((i) => i > 0));
    const numIdx = new Set((this.cfg.numCols || []).map((h) => heads.indexOf(h) + 1).filter((i) => i > 0));
    const stripe = { type: "pattern", pattern: "solid", fgColor: { argb: "FFF7F9FC" } };
    for (let ridx = 2; ridx <= data.length + 1; ridx++) {
      const row = ws.getRow(ridx);
      const kind = kinds[ridx - 2];
      for (let cidx = 1; cidx <= heads.length; cidx++) {
        const cell = row.getCell(cidx);
        cell.border = border;
        cell.alignment = { vertical: "middle", horizontal: aligns[cidx - 1] === "c" ? "center" : "left" };
        if (textIdx.has(cidx)) cell.numFmt = "@";
        else if (numIdx.has(cidx)) {
          const v = String(cell.value ?? "").trim();
          if (/^\d+$/.test(v)) cell.value = parseInt(v, 10);
          cell.numFmt = "0";
        }
        if (ridx % 2 === 1) cell.fill = stripe;
      }
      const last = row.getCell(heads.length);
      if (["none", "captcha", "err"].includes(kind)) last.font = { color: { argb: kind === "none" ? "FFB45309" : "FFB91C1C" }, bold: true };
      else if (kind === "ok") last.font = { color: { argb: "FF15803D" }, bold: true };
    }
    heads.forEach((h, i) => {
      const longest = Math.max(String(h).length, ...data.map((r) => String(r[i] ?? "").length));
      ws.getColumn(i + 1).width = Math.min(Math.max(6, longest + 3), 60);
    });
    ws.views = [{ state: "frozen", ySplit: 1 }];
    ws.autoFilter = { from: { row: 1, column: 1 }, to: { row: data.length + 1, column: heads.length } };
    const buf = await wb.xlsx.writeBuffer();
    const blob = new Blob([buf], { type: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = `${this.cfg.prefix}_${stamp()}.xlsx`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(a.href), 4000);
    this.lbl(`Đã xuất ${data.length} dòng`);
  }
}
