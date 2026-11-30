import { esc, stripAccents, sortKey, cmpKey, rafThrottle } from "./util.js";
import { newProvName, provSearch, toNewProvince } from "./provinces.js";

export const BLANK = "(Trống)";
export const RH = 30;
const RN_W = 52;
const C_TEXT = "#1F2937";
const C_GRID = "#E2E8F0";
const C_STRIPE = "#F7F9FC";
const C_LOCK = "#F3F6FA";

export const ICON = {
  retry: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M19.5 12a7.5 7.5 0 1 1-2.2-5.3" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round"/><path d="M19.6 4.2v4.6H15" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"/></svg>',
  pause: '<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="6.5" y="5" width="3.8" height="14" rx="1.2" fill="currentColor"/><rect x="13.7" y="5" width="3.8" height="14" rx="1.2" fill="currentColor"/></svg>',
  play: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M8 5.2l11 6.8-11 6.8z" fill="currentColor"/></svg>',
  list: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 7h14M5 12h14M5 17h14" stroke="currentColor" stroke-width="2.4" stroke-linecap="round"/></svg>',
  caret: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 9l6 6 6-6" fill="none" stroke="currentColor" stroke-width="2.8" stroke-linecap="round" stroke-linejoin="round"/></svg>',
  lock: '<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="5" y="10.5" width="14" height="10" rx="2.2" fill="currentColor"/><path d="M8 10.5V8a4 4 0 0 1 8 0v2.5" fill="none" stroke="currentColor" stroke-width="2.2"/></svg>',
  arrow: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 12h12M12 6l6 6-6 6" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"/></svg>',
};

const CTL_TITLE = { retry: "Tra cứu lại dòng này", pause: "Tạm dừng dòng này", play: "Tiếp tục dòng này" };

export const isEmpty = (row) => !row.vals.some(Boolean);

function placePopup(el, x, y, flipH) {
  el.style.left = "0px";
  el.style.top = "0px";
  el.style.visibility = "hidden";
  document.body.appendChild(el);
  const w = el.offsetWidth, h = el.offsetHeight;
  const vw = window.innerWidth, vh = window.innerHeight;
  let top = y;
  if (top + h > vh - 6) top = Math.max(6, y - h - (flipH || 0));
  const left = Math.max(6, Math.min(x, vw - w - 6));
  el.style.left = `${left}px`;
  el.style.top = `${top}px`;
  el.style.visibility = "";
}

export class ExcelGrid {
  constructor(panel, host, cols) {
    this.panel = panel;
    this.cols = cols;
    this.dcols = cols.map((c, i) => (c.kind === "data" ? i : -1)).filter((i) => i >= 0);
    this.dpos = new Map(this.dcols.map((ci, n) => [ci, n]));
    this.stCol = cols.findIndex((c) => c.kind === "status");
    this.lastCol = cols.length - 1;
    this.rows = [];
    this.lines = [];
    this.view = [];
    this.byId = new Map();
    this.order = new Map();
    this.seq = 0;
    this.filters = new Map();
    this.readonly = false;
    this.anc = [0, this.dcols[0]];
    this.cur = [0, this.dcols[0]];
    this.undoStack = [];
    this.copied = null;
    this.flash = false;
    this.flashTimer = 0;
    this.editor = null;
    this.editCell = null;
    this.typed = false;
    this.drag = null;
    this.popup = null;
    this.ppopup = null;
    this.visRows = 20;
    this.schedule = rafThrottle(() => this.render());
    this.build(host);
  }

  build(host) {
    const tpl = `${RN_W}px ` + this.cols.map((c) => `minmax(${c.min}px, ${c.weight}fr)`).join(" ");
    const minW = RN_W + this.cols.reduce((s, c) => s + c.min, 0);
    host.innerHTML = `
      <div class="grid" style="--tpl:${tpl};--minw:${minW}px;--rh:${RH}px">
        <textarea class="grid-kb" aria-label="Bảng dữ liệu" spellcheck="false" autocomplete="off" tabindex="0"></textarea>
        <div class="grid-scroll">
          <div class="grid-inner">
            <div class="grid-head"></div>
            <div class="grid-body"><div class="grid-rows"></div></div>
          </div>
        </div>
      </div>`;
    this.root = host.querySelector(".grid");
    this.kb = host.querySelector(".grid-kb");
    this.scroll = host.querySelector(".grid-scroll");
    this.head = host.querySelector(".grid-head");
    this.body = host.querySelector(".grid-body");
    this.rowsEl = host.querySelector(".grid-rows");

    this.scroll.addEventListener("scroll", () => { this.closePopups(); this.schedule(); });
    new ResizeObserver(() => this.schedule()).observe(this.scroll);
    this.body.addEventListener("mousedown", (e) => this.onDown(e));
    this.body.addEventListener("dblclick", (e) => this.onDbl(e));
    this.body.addEventListener("contextmenu", (e) => this.onMenu(e));
    this.head.addEventListener("mousedown", (e) => this.onHeadDown(e));
    document.addEventListener("mousemove", (e) => this.onDragMove(e));
    document.addEventListener("mouseup", () => { this.drag = null; });
    this.kb.addEventListener("keydown", (e) => this.onKey(e));
    this.kb.addEventListener("input", () => { this.kb.value = ""; });
    this.kb.addEventListener("copy", (e) => this.onCopyEvent(e, false));
    this.kb.addEventListener("cut", (e) => this.onCopyEvent(e, true));
    this.kb.addEventListener("paste", (e) => {
      if (this.editor) return;
      e.preventDefault();
      this.pasteText(e.clipboardData?.getData("text/plain") || "");
    });
    this.scroll.addEventListener("wheel", () => this.commit(), { passive: true });
    this.render();
  }

  focus() {
    try { this.kb.focus({ preventScroll: true }); } catch (e) { this.kb.focus(); }
  }

  newRow() {
    this.seq += 1;
    return { id: this.seq, vals: Array(this.dcols.length).fill(""), status: "pending", res: [], note: "" };
  }

  rebuild() {
    this.order = new Map(this.rows.map((r, i) => [r.id, i]));
    this.byId = new Map(this.rows.map((r) => [r.id, r]));
    this.lines = [];
    for (const r of this.rows) {
      const n = Math.max(1, r.res.length);
      for (let k = 0; k < n; k++) this.lines.push([r, k]);
    }
    this.view = this.lines.filter((ln) => this.passes(ln));
    const lim = this.view.length;
    this.anc = [Math.min(this.anc[0], lim), this.anc[1]];
    this.cur = [Math.min(this.cur[0], lim), this.cur[1]];
    this.schedule();
  }

  rowLocked(row) {
    return this.readonly || row.status === "run" || row.status === "wait";
  }

  cellEditable(vr, ci) {
    if (this.readonly || this.cols[ci]?.kind !== "data") return false;
    if (vr >= this.view.length) return true;
    const [row, k] = this.view[vr];
    return k === 0 && !this.rowLocked(row);
  }

  cellText(line, ci) {
    if (!line) return "";
    const [row, k] = line;
    const c = this.cols[ci];
    if (c.kind === "data") {
      const dp = this.dpos.get(ci);
      if (dp === 0 && this.panel.cfg.id === "bhxh" && !row.vals[0]) {
        const cur = this.panel.provRunning(row);
        if (cur) return k === 0 ? cur : "";
      }
      return row.vals[dp];
    }
    if (c.kind === "out") {
      if (k < row.res.length) {
        const r = row.res[k];
        return c.oi < r.length ? String(r[c.oi] ?? "") : "";
      }
      return "";
    }
    return k === 0 ? this.panel.statusCell(row)[0] : "";
  }

  cellStyle(vr, ci) {
    const line = vr < this.view.length ? this.view[vr] : null;
    const c = this.cols[ci];
    const align = c.align === "c" ? "center" : "left";
    if (!line) return [C_TEXT, "#FFFFFF", false, align];
    const [row, k] = line;
    const blank = isEmpty(row) && !row.res.length;
    let bg = "#FFFFFF";
    if (!blank && !this.cellEditable(vr, ci)) bg = C_LOCK;
    else if (!blank && (this.order.get(row.id) || 0) % 2 === 1) bg = C_STRIPE;
    let fg = C_TEXT;
    if (c.kind === "status") { if (k === 0) fg = this.panel.statusCell(row)[1]; }
    else if (k > 0 && c.kind === "data") fg = "#A0A7B2";
    return [fg, bg, false, align];
  }

  filterText(line, ci) {
    return this.cellText(line, ci) || BLANK;
  }

  passes(line, skip) {
    for (const [ci, allowed] of this.filters) {
      if (ci !== skip && !allowed.has(this.filterText(line, ci))) return false;
    }
    return true;
  }

  applyFilters() {
    this.commit();
    this.copied = null;
    this.scroll.scrollTop = 0;
    this.anc = this.cur = [0, this.cur[1]];
    this.rebuild();
  }

  clearFilters() {
    if (this.filters.size) {
      this.filters = new Map();
      this.applyFilters();
    }
  }

  rowAt(vr, create) {
    if (vr < this.view.length) return this.view[vr];
    if (!create) return null;
    while (this.view.length <= vr) {
      const r = this.newRow();
      this.rows.push(r);
      this.lines.push([r, 0]);
      this.view.push([r, 0]);
      this.byId.set(r.id, r);
      this.order.set(r.id, this.rows.length - 1);
    }
    return this.view[vr];
  }

  snap() {
    return this.rows.map((r) => {
      const ex = {};
      for (const k of ["psel", "pauto", "plan", "pstate"]) {
        if (k in r) ex[k] = Array.isArray(r[k]) ? [...r[k]] : r[k];
      }
      return { id: r.id, vals: [...r.vals], status: r.status, res: r.res.map((x) => [...x]), note: r.note, ex };
    });
  }

  pushUndo(snap) {
    this.undoStack.push(snap || this.snap());
    if (this.undoStack.length > 50) this.undoStack.splice(0, this.undoStack.length - 50);
  }

  undo() {
    if (this.readonly) return;
    this.commit();
    if (!this.undoStack.length) {
      this.panel.lbl("Không còn thao tác để hoàn tác");
      return;
    }
    const snap = this.undoStack.pop();
    this.rows = snap.map((s) => Object.assign({ id: s.id, vals: s.vals, status: s.status, res: s.res, note: s.note }, s.ex));
    for (const r of this.rows) if (r.status === "run" || r.status === "wait") r.status = "pending";
    this.copied = null;
    this.rebuild();
    this.panel.updateSummary();
    this.panel.lbl("Đã hoàn tác (Ctrl+Z)");
  }

  fillDown() {
    if (this.readonly) return;
    this.commit();
    const [r0, c0, r1, c1] = this.selRect();
    let src, targets;
    if (r1 === r0) { src = r0 - 1; targets = [r0]; }
    else { src = r0; targets = []; for (let r = r0 + 1; r <= r1; r++) targets.push(r); }
    if (src < 0 || src >= this.view.length) return;
    const cells = [];
    for (const r of targets) {
      for (let ci = c0; ci <= c1; ci++) {
        if (this.dpos.has(ci)) cells.push([r, ci, this.cellText(this.view[src], ci)]);
      }
    }
    this.write(cells);
  }

  write(cells) {
    if (this.readonly || !cells.length) return;
    const snap = this.snap();
    const changed = new Map();
    const provChanged = new Set();
    cells.sort((a, b) => a[0] - b[0]);
    for (const [vr, ci, v0] of cells) {
      if (!this.cellEditable(vr, ci)) continue;
      const v = this.panel.norm(this.cols[ci].key, v0);
      const line = this.rowAt(vr, !!v);
      if (!line) continue;
      const row = line[0];
      const p = this.dpos.get(ci);
      if (row.vals[p] !== v) {
        row.vals[p] = v;
        changed.set(row.id, row);
        if (p === 0) provChanged.add(row.id);
      }
    }
    if (changed.size) {
      this.pushUndo(snap);
      this.copied = null;
      this.panel.onRowsEdited([...changed.values()], provChanged);
      while (this.rows.length && isEmpty(this.rows[this.rows.length - 1])) this.rows.pop();
    }
    this.rebuild();
  }

  selectedRowIds() {
    const [r0, , r1] = this.selRect();
    const out = [];
    for (let vr = r0; vr <= Math.min(r1, this.view.length - 1); vr++) {
      const rid = this.view[vr][0].id;
      if (!out.includes(rid)) out.push(rid);
    }
    return out;
  }

  deleteRows(ids) {
    this.pushUndo();
    this.copied = null;
    const s = new Set(ids);
    this.rows = this.rows.filter((r) => !s.has(r.id));
    const r0 = this.selRect()[0];
    this.anc = this.cur = [r0, this.cur[1]];
    this.rebuild();
  }

  clear() {
    this.cancelEdit();
    if (this.rows.length) this.pushUndo();
    this.rows = [];
    this.filters = new Map();
    this.copied = null;
    this.scroll.scrollTop = 0;
    this.scroll.scrollLeft = 0;
    this.anc = this.cur = [0, this.dcols[0]];
    this.rebuild();
  }

  setReadonly(flag) {
    if (flag) this.cancelEdit();
    this.readonly = flag;
    this.schedule();
  }

  seeRow(rid) {
    if (this.editor || this.drag) return;
    const vr = this.view.findIndex(([row]) => row.id === rid);
    if (vr >= 0) this.see(vr);
  }

  selRect() {
    const [ar, ac] = this.anc, [cr, cc] = this.cur;
    return [Math.min(ar, cr), Math.min(ac, cc), Math.max(ar, cr), Math.max(ac, cc)];
  }

  headH() { return this.head.offsetHeight || 34; }

  colBox(ci) {
    const hc = this.head.children[ci + 1];
    return hc ? [hc.offsetLeft, hc.offsetWidth] : [0, 100];
  }

  see(vr, ci) {
    const sc = this.scroll;
    const viewH = Math.max(RH, sc.clientHeight - this.headH());
    const y = vr * RH;
    if (y < sc.scrollTop) sc.scrollTop = y;
    else if (y + RH > sc.scrollTop + viewH) sc.scrollTop = y + RH - viewH;
    if (ci !== undefined && ci !== null && ci >= 0) {
      const [x, w] = this.colBox(ci);
      if (x - RN_W < sc.scrollLeft) sc.scrollLeft = x - RN_W;
      else if (x + w > sc.scrollLeft + sc.clientWidth) sc.scrollLeft = x + w - sc.clientWidth;
    }
    this.schedule();
  }

  render() {
    const sc = this.scroll;
    const n = this.view.length;
    const headH = this.headH();
    const viewH = Math.max(RH, sc.clientHeight - headH);
    this.visRows = Math.max(1, Math.floor(viewH / RH));
    const total = Math.max(n + 1, this.visRows);
    this.body.style.height = `${total * RH}px`;
    const first = Math.max(0, Math.floor(sc.scrollTop / RH) - 1);
    const last = Math.min(total, first + this.visRows + 3);
    const [r0, c0, r1, c1] = this.selRect();
    const [cr, cc] = this.cur;
    const cp = this.copied;
    const nrows = this.rows.length;
    const isB = this.panel.cfg.id === "bhxh";
    const pp = this.ppopup;
    const out = [];
    for (let vr = first; vr < last; vr++) {
      const line = vr < n ? this.view[vr] : null;
      const row = line ? line[0] : null;
      const k = line ? line[1] : 0;
      const blank = !line || (isEmpty(row) && !row.res.length);
      const stripe = !blank && (this.order.get(row.id) || 0) % 2 === 1;
      const num = !line ? String(nrows + (vr - n) + 1) : k === 0 ? String((this.order.get(row.id) || 0) + 1) : "↳";
      let h = `<div class="gr${stripe ? " stripe" : ""}" style="top:${vr * RH}px">`;
      h += `<div class="rn${r0 <= vr && vr <= r1 ? " hsel" : ""}" data-r="${vr}" data-c="-1">${num}</div>`;
      for (let ci = 0; ci < this.cols.length; ci++) {
        const c = this.cols[ci];
        const sel = r0 <= vr && vr <= r1 && c0 <= ci && ci <= c1;
        const locked = !blank && !this.cellEditable(vr, ci);
        let cls = "c";
        if (cp && this.flash && cp[0] <= vr && vr <= cp[2] && cp[1] <= ci && ci <= cp[3]) cls += " flash";
        else if (sel) cls += locked ? " sel-locked" : " sel";
        else if (locked) cls += " locked";
        if (c.align === "c") cls += " center";
        if (vr === cr && ci === cc) cls += " cur";
        if (cp && cp[0] <= vr && vr <= cp[2] && cp[1] <= ci && ci <= cp[3]) {
          cls += " cp";
          if (vr === cp[0]) cls += " cpt";
          if (vr === cp[2]) cls += " cpb";
          if (ci === cp[1]) cls += " cpl";
          if (ci === cp[3]) cls += " cpr";
        }
        let inner = "";
        let title = "";
        if (line) {
          if (c.kind === "status") {
            if (k === 0) {
              const [label, color] = this.panel.statusCell(row);
              const spin = this.panel.isSpinning(row);
              const ctrl = this.panel.rowCtrl(row);
              inner = label ? `<span class="st" style="color:${color}"><i>●</i>${esc(label)}</span>` : "";
              title = label;
              if (ctrl) {
                inner += `<button type="button" class="ctl ctl-${ctrl}${spin ? " spin" : ""}" data-act="${ctrl}" tabindex="-1" title="${CTL_TITLE[ctrl]}">${ICON[ctrl]}</button>`;
              } else if (spin) {
                inner += `<span class="ctl ctl-busy spin"></span>`;
              }
            }
          } else {
            const txt = this.cellText(line, ci);
            const gray = k > 0 && c.kind === "data";
            inner = `<span class="tx${gray ? " gray" : ""}">${esc(txt)}</span>`;
            title = txt;
            if (isB && c.kind === "data" && this.dpos.get(ci) === 0 && k === 0 && this.panel.plistBtn(row)) {
              const on = pp && pp.rid === row.id;
              inner += `<button type="button" class="plist${on ? " on" : ""}" data-act="plist" tabindex="-1" title="Danh sách Tỉnh/TP">${ICON.list}</button>`;
            }
          }
        }
        out.push(h);
        h = "";
        out.push(`<div class="${cls}" data-r="${vr}" data-c="${ci}"${title ? ` title="${esc(title)}"` : ""}>${inner}</div>`);
      }
      out.push(h + "</div>");
    }
    this.rowsEl.innerHTML = out.join("");
    this.renderHead(c0, c1);
  }

  renderHead(c0, c1) {
    let h = `<div class="hc corner" data-c="-1"></div>`;
    this.cols.forEach((c, ci) => {
      const on = this.filters.has(ci);
      const sel = c0 <= ci && ci <= c1;
      h += `<div class="hc${sel ? " hsel" : ""}" data-c="${ci}"><span class="ht">${esc(c.title)}${c.kind !== "data" ? ` <span class="lk" title="Dữ liệu tra về – chỉ đọc">${ICON.lock}</span>` : ""}</span>`
        + `<button type="button" class="fbtn${on ? " on" : ""}" data-f="${ci}" tabindex="-1" title="Lọc">${ICON.caret}</button></div>`;
    });
    if (this.head.innerHTML !== h) this.head.innerHTML = h;
  }

  cellFromPoint(x, y) {
    const el = document.elementFromPoint(x, y)?.closest?.(".grid-body [data-r]");
    if (!el || !this.body.contains(el)) return null;
    return [+el.dataset.r, +el.dataset.c];
  }

  onDown(e) {
    if (e.button !== 0) return;
    const cell = e.target.closest("[data-r]");
    if (!cell || e.target === this.editor) return;
    const act = e.target.closest("[data-act]");
    e.preventDefault();
    this.commit();
    const vr = +cell.dataset.r, ci = +cell.dataset.c;
    if (act) {
      this.focus();
      const line = this.view[vr];
      if (!line) return;
      const rid = line[0].id;
      const a = act.dataset.act;
      if (a === "plist") this.openPlist(vr, cell);
      else if (a === "retry") this.panel.retry(rid);
      else if (a === "pause") this.panel.pauseRow(rid);
      else if (a === "play") this.panel.resumeRow(rid);
      return;
    }
    this.focus();
    if (ci === -1) {
      if (e.shiftKey) this.cur = [vr, this.lastCol];
      else { this.anc = [vr, 0]; this.cur = [vr, this.lastCol]; }
      this.drag = "row";
    } else {
      if (e.shiftKey) this.cur = [vr, ci];
      else this.anc = this.cur = [vr, ci];
      this.drag = "cell";
    }
    this.schedule();
  }

  onDragMove(e) {
    if (!this.drag) return;
    if (!(e.buttons & 1)) { this.drag = null; return; }
    const rect = this.scroll.getBoundingClientRect();
    const headH = this.headH();
    if (e.clientY < rect.top + headH) this.scroll.scrollTop -= RH;
    else if (e.clientY > rect.bottom - 4) this.scroll.scrollTop += RH;
    const x = Math.min(Math.max(e.clientX, rect.left + RN_W + 2), rect.right - 18);
    const y = Math.min(Math.max(e.clientY, rect.top + headH + 2), rect.bottom - 18);
    this.render();
    const hit = this.cellFromPoint(this.drag === "row" ? rect.left + 4 : x, y);
    if (!hit) return;
    const [vr, ci] = hit;
    if (this.drag === "row" || ci < 0) this.cur = [vr, this.lastCol];
    else this.cur = [vr, ci];
    this.schedule();
  }

  onDbl(e) {
    if (e.target.closest("[data-act]")) return;
    const cell = e.target.closest("[data-r]");
    if (!cell) return;
    this.clearCopied();
    const vr = +cell.dataset.r, ci = +cell.dataset.c;
    if (ci >= 0 && this.cellEditable(vr, ci)) {
      this.anc = this.cur = [vr, ci];
      this.startEdit();
    }
  }

  onHeadDown(e) {
    const hc = e.target.closest(".hc");
    if (!hc) return;
    e.preventDefault();
    this.commit();
    const ci = +hc.dataset.c;
    const last = Math.max(this.view.length - 1, 0);
    if (e.target.closest(".fbtn")) {
      this.openFilter(ci, hc);
      return;
    }
    if (ci === -1) { this.anc = [0, 0]; this.cur = [last, this.lastCol]; }
    else { this.anc = [0, ci]; this.cur = [last, ci]; }
    this.focus();
    this.schedule();
  }

  onMenu(e) {
    const cell = e.target.closest("[data-r]");
    if (!cell) return;
    e.preventDefault();
    this.commit();
    this.focus();
    const vr = +cell.dataset.r, ci = +cell.dataset.c;
    const [r0, c0, r1, c1] = this.selRect();
    if (!(r0 <= vr && vr <= r1 && (ci === -1 || (c0 <= ci && ci <= c1)))) {
      if (ci === -1) { this.anc = [vr, 0]; this.cur = [vr, this.lastCol]; }
      else this.anc = this.cur = [vr, ci];
      this.schedule();
    }
    const ro = this.readonly;
    const delOff = this.panel.running || this.panel.locked;
    const items = [
      ["Copy", "Ctrl+C", false, () => this.copyToClipboard(false)],
      ["Dán", "Ctrl+V", ro, () => this.pasteFromClipboard()],
      null,
      ["Hoàn tác", "Ctrl+Z", ro, () => this.undo()],
      ["Điền xuống", "Ctrl+D", ro, () => this.fillDown()],
      null,
      ["Xóa nội dung ô", "Delete", ro, () => this.clearSelection()],
      ["Xóa dòng", "", delOff, () => this.panel.deleteSelected()],
    ];
    const m = document.createElement("div");
    m.className = "ctx-menu";
    m.innerHTML = items.map((it, i) => (it === null ? '<div class="sep"></div>'
      : `<button type="button" data-i="${i}" ${it[2] ? "disabled" : ""}><span>${it[0]}</span><kbd>${it[1]}</kbd></button>`)).join("");
    const close = () => { m.remove(); document.removeEventListener("mousedown", outside, true); window.removeEventListener("blur", close); };
    const outside = (ev) => { if (!m.contains(ev.target)) close(); };
    m.addEventListener("click", (ev) => {
      const b = ev.target.closest("button[data-i]");
      if (!b || b.disabled) return;
      close();
      items[+b.dataset.i][3]();
      this.focus();
    });
    placePopup(m, e.clientX, e.clientY, 0);
    setTimeout(() => {
      document.addEventListener("mousedown", outside, true);
      window.addEventListener("blur", close);
    }, 0);
  }

  move(dr, dc, extend = false) {
    let [r, c] = this.cur;
    const lim = Math.max(this.view.length, r);
    r = Math.max(0, Math.min(r + dr, lim));
    if (dc) c = Math.max(0, Math.min(c + dc, this.lastCol));
    this.cur = [r, c];
    if (!extend) this.anc = this.cur;
    this.see(r, c);
  }

  onKey(e) {
    if (this.editor) return;
    const k = e.key;
    const ctrl = e.ctrlKey || e.metaKey;
    const shift = e.shiftKey;
    if (ctrl) {
      const kl = k.toLowerCase();
      if (kl === "c" || kl === "v" || kl === "x") return;
      if (kl === "z") this.undo();
      else if (kl === "d") this.fillDown();
      else if (kl === "a") {
        this.anc = [0, 0];
        this.cur = [Math.max(this.view.length - 1, 0), this.lastCol];
        this.schedule();
      } else if (k === "Home") { this.anc = this.cur = [0, 0]; this.see(0, 0); }
      else if (k === "End") { this.anc = this.cur = [this.view.length, this.cur[1]]; this.see(this.view.length, this.cur[1]); }
      else return;
      e.preventDefault();
      return;
    }
    const moves = { ArrowUp: [-1, 0], ArrowDown: [1, 0], ArrowLeft: [0, -1], ArrowRight: [0, 1] };
    if (moves[k]) this.move(moves[k][0], moves[k][1], shift);
    else if (k === "Enter") this.move(shift ? -1 : 1, 0);
    else if (k === "Tab") this.move(0, shift ? -1 : 1);
    else if (k === "PageUp") this.move(-this.visRows, 0, shift);
    else if (k === "PageDown") this.move(this.visRows, 0, shift);
    else if (k === "Home") this.move(0, -this.cols.length, shift);
    else if (k === "End") this.move(0, this.cols.length, shift);
    else if (k === "F2") this.startEdit();
    else if (k === "Escape") this.clearCopied();
    else if (k === "Delete" || k === "Backspace") this.clearSelection();
    else if (k.length === 1 && !e.altKey) this.startEdit(k);
    else if (k === "Process" || k === "Unidentified") { this.startEdit(""); return; }
    else return;
    e.preventDefault();
  }

  startEdit(initial) {
    const [r, c] = this.cur;
    if (!this.cellEditable(r, c)) return;
    this.anc = this.cur;
    this.see(r, c);
    this.render();
    const line = r < this.view.length ? this.view[r] : null;
    const [x, w] = this.colBox(c);
    const inp = document.createElement("input");
    inp.className = "cell-editor";
    inp.spellcheck = false;
    inp.autocomplete = "off";
    inp.value = initial !== undefined && initial !== null ? initial : (line ? line[0].vals[this.dpos.get(c)] : "");
    Object.assign(inp.style, { left: `${x}px`, top: `${r * RH}px`, width: `${w + 1}px`, height: `${RH + 1}px` });
    this.body.appendChild(inp);
    this.editor = inp;
    this.editCell = [r, c];
    this.typed = initial !== undefined && initial !== null;
    inp.focus({ preventScroll: true });
    const end = inp.value.length;
    inp.setSelectionRange(end, end);
    inp.addEventListener("keydown", (e) => {
      const k = e.key;
      if (e.isComposing) return;
      if (k === "Enter") { e.preventDefault(); this.finish(e.shiftKey ? -1 : 1, 0); }
      else if (k === "Tab") { e.preventDefault(); this.finish(0, e.shiftKey ? -1 : 1); }
      else if (k === "Escape") { e.preventDefault(); this.cancelEdit(); this.focus(); }
      else if ((k === "ArrowUp" || k === "ArrowDown") && this.typed) {
        e.preventDefault();
        this.finish(k === "ArrowUp" ? -1 : 1, 0);
      }
    });
    inp.addEventListener("blur", () => this.commit());
    inp.addEventListener("paste", (e) => {
      const t = e.clipboardData?.getData("text/plain") || "";
      const body = t.replace(/[\r\n]+$/, "");
      if (/[\t\r\n]/.test(body)) {
        e.preventDefault();
        this.cancelEdit();
        this.focus();
        this.pasteText(t);
      }
    });
    inp.addEventListener("mousedown", (e) => e.stopPropagation());
    inp.addEventListener("dblclick", (e) => e.stopPropagation());
  }

  finish(dr, dc) {
    this.commit();
    this.focus();
    this.move(dr, dc);
  }

  commit() {
    const inp = this.editor;
    if (!inp) return;
    this.editor = null;
    const val = inp.value;
    const [r, c] = this.editCell;
    inp.remove();
    this.write([[r, c, val]]);
  }

  cancelEdit() {
    const inp = this.editor;
    if (!inp) return;
    this.editor = null;
    inp.remove();
    this.schedule();
  }

  pasteTargets(r0, n) {
    const out = [];
    let vr = r0;
    while (out.length < n) {
      if (vr >= this.view.length) out.push(vr);
      else {
        const [row, k] = this.view[vr];
        if (k === 0 && !this.rowLocked(row)) out.push(vr);
      }
      vr += 1;
    }
    return out;
  }

  async pasteFromClipboard() {
    try {
      const t = await navigator.clipboard.readText();
      this.pasteText(t);
    } catch (e) {
      this.panel.lbl("Trình duyệt chặn đọc clipboard – hãy dùng Ctrl+V");
    }
  }

  pasteText(txt) {
    if (this.readonly) return;
    this.commit();
    txt = String(txt || "").replace(/\r\n/g, "\n").replace(/\r/g, "\n");
    if (txt.endsWith("\n")) txt = txt.slice(0, -1);
    if (!txt.trim()) return;
    let data = txt.split("\n").map((l) => l.split("\t"));
    if (this.dcols.length === 1) {
      const vals = [];
      for (const line of data) for (const cell of line) for (const p of cell.split(/[,;]/)) {
        const t = p.trim();
        if (t) vals.push(t);
      }
      data = vals.map((v) => [v]);
      if (!data.length) return;
    }
    const [r0, c0, r1, c1] = this.selRect();
    if (data.length === 1 && data[0].length === 1 && (r1 > r0 || c1 > c0)) {
      const cells = [];
      for (let r = r0; r <= r1; r++) for (let ci = c0; ci <= c1; ci++) if (this.dpos.has(ci)) cells.push([r, ci, data[0][0]]);
      this.write(cells);
      return;
    }
    const sc = this.dpos.has(c0) ? c0 : (this.dcols.find((ci) => ci >= c0) ?? this.dcols[0]);
    const p0 = this.dpos.get(sc);
    const targets = this.pasteTargets(r0, data.length);
    const cells = [];
    let maxw = 1;
    data.forEach((line, i) => {
      maxw = Math.max(maxw, line.length);
      line.forEach((v, j) => {
        if (p0 + j < this.dcols.length) cells.push([targets[i], this.dcols[p0 + j], v]);
      });
    });
    this.write(cells);
    this.anc = [targets[0], sc];
    this.cur = [targets[targets.length - 1], this.dcols[Math.min(p0 + maxw - 1, this.dcols.length - 1)]];
    this.see(this.cur[0]);
  }

  buildCopy() {
    this.commit();
    let [r0, c0, r1, c1] = this.selRect();
    r1 = Math.min(r1, this.view.length - 1);
    if (r1 < r0) return null;
    const clean = (v) => String(v ?? "").replace(/[\t\r\n]+/g, " ");
    const numTitles = this.panel.cfg.numCols || [];
    const data = [], styles = [];
    for (let r = r0; r <= r1; r++) {
      const dr = [], sr = [];
      for (let ci = c0; ci <= c1; ci++) {
        let t = "";
        try { t = clean(this.cellText(this.view[r], ci)); } catch (e) { t = ""; }
        dr.push(t);
        let st = null;
        try { st = this.cellStyle(r, ci); } catch (e) { st = null; }
        sr.push(st);
      }
      data.push(dr);
      styles.push(sr);
    }
    const num = new Set();
    for (let ci = c0; ci <= c1; ci++) if (numTitles.includes(this.cols[ci].title)) num.add(ci - c0);
    const td = (v, st, isNum) => {
      const fmt = isNum && /^\d+$/.test(v.trim()) ? "0" : "\\@";
      let css = `mso-number-format:"${fmt}";border:.5pt solid ${C_GRID};`;
      if (st) css += `color:${st[0]};background-color:${st[1]};text-align:${st[3]};${st[2] ? "font-weight:bold;" : ""}`;
      return `<td style='${css}'>${v ? esc(v) : ""}</td>`;
    };
    const html = `<table style="border-collapse:collapse;font-family:'Segoe UI';font-size:10pt">`
      + data.map((r, i) => `<tr>${r.map((x, j) => td(x, styles[i][j], num.has(j))).join("")}</tr>`).join("")
      + "</table>";
    const text = data.map((r) => r.join("\t")).join("\r\n");
    return { text, html, rect: [r0, c0, r1, c1] };
  }

  afterCopy(rect) {
    this.copied = rect;
    this.flash = true;
    clearTimeout(this.flashTimer);
    this.flashTimer = setTimeout(() => { this.flash = false; this.schedule(); }, 350);
    const nr = rect[2] - rect[0] + 1, nc = rect[3] - rect[1] + 1;
    this.panel.lbl(`Đã copy ${nr} dòng × ${nc} cột`, "#15803D");
    this.schedule();
  }

  onCopyEvent(e, cut) {
    if (this.editor) return;
    e.preventDefault();
    const res = this.buildCopy();
    if (!res) return;
    e.clipboardData.setData("text/plain", res.text);
    e.clipboardData.setData("text/html", res.html);
    this.afterCopy(res.rect);
    if (cut) this.clearSelection();
  }

  async copyToClipboard() {
    const res = this.buildCopy();
    if (!res) return;
    try {
      if (window.ClipboardItem) {
        await navigator.clipboard.write([new ClipboardItem({
          "text/plain": new Blob([res.text], { type: "text/plain" }),
          "text/html": new Blob([res.html], { type: "text/html" }),
        })]);
      } else {
        await navigator.clipboard.writeText(res.text);
      }
      this.afterCopy(res.rect);
    } catch (e) {
      this.focus();
      document.execCommand("copy");
    }
  }

  clearCopied() {
    if (this.copied) { this.copied = null; this.schedule(); }
  }

  clearSelection() {
    if (this.readonly) return;
    let [r0, c0, r1, c1] = this.selRect();
    r1 = Math.min(r1, this.view.length - 1);
    const cells = [];
    for (let r = r0; r <= r1; r++) for (let ci = c0; ci <= c1; ci++) if (this.dpos.has(ci)) cells.push([r, ci, ""]);
    this.write(cells);
  }

  closePopups() {
    this.popup?.close();
    this.ppopup?.close();
  }

  openFilter(ci, hc) {
    this.popup?.close();
    const rect = hc.getBoundingClientRect();
    this.popup = new FilterPopup(this, ci, rect.left, rect.bottom, rect.width, rect.height);
  }

  openPlist(vr, cell) {
    const row = this.view[vr][0];
    if (this.ppopup) {
      const same = this.ppopup.rid === row.id;
      this.ppopup.close();
      if (same) return;
    }
    const rect = cell.getBoundingClientRect();
    this.ppopup = new ProvPopup(this, row.id, rect.left, rect.bottom, rect.height);
    this.schedule();
  }
}

class FilterPopup {
  constructor(grid, ci, x, y, colw, hh) {
    this.g = grid;
    this.ci = ci;
    const seen = new Set();
    for (const ln of grid.lines) {
      if (ln[1] === 0 && isEmpty(ln[0]) && !ln[0].res.length) continue;
      if (!grid.passes(ln, ci)) continue;
      seen.add(grid.filterText(ln, ci));
    }
    this.values = [...seen].sort((a, b) => cmpKey(sortKey(a, BLANK), sortKey(b, BLANK)));
    const allowed = grid.filters.get(ci);
    this.checked = new Map(this.values.map((v) => [v, !allowed || allowed.has(v)]));
    this.shown = [...this.values];
    const el = document.createElement("div");
    el.className = "pop filter-pop";
    el.style.minWidth = `${Math.max(260, Math.min(colw, 460))}px`;
    el.innerHTML = `
      <input class="pop-search" type="text" placeholder="Search" spellcheck="false">
      <div class="pop-list" role="listbox"></div>
      ${grid.filters.has(ci) ? '<button type="button" class="pop-clear">✕  Xóa lọc cột này</button>' : ""}
      <div class="pop-btns"><button type="button" class="btn btn-accent" data-a="ok">OK</button><button type="button" class="btn" data-a="cancel">Hủy</button></div>`;
    this.el = el;
    this.inp = el.querySelector(".pop-search");
    this.list = el.querySelector(".pop-list");
    this.okBtn = el.querySelector('[data-a="ok"]');
    this.inp.addEventListener("input", () => this.search());
    this.inp.addEventListener("keydown", (e) => {
      if (e.key === "Enter") { e.preventDefault(); this.ok(); }
      if (e.key === "Escape") { e.preventDefault(); this.close(); }
    });
    this.list.addEventListener("click", (e) => {
      const it = e.target.closest("[data-v]");
      if (!it) return;
      if (it.dataset.v === "__all__") {
        const on = !this.shown.every((v) => this.checked.get(v));
        for (const v of this.shown) this.checked.set(v, on);
      } else {
        const v = this.shown[+it.dataset.v];
        this.checked.set(v, !this.checked.get(v));
      }
      const top = this.list.scrollTop;
      this.fill();
      this.list.scrollTop = top;
    });
    el.querySelector(".pop-clear")?.addEventListener("click", () => {
      this.g.filters.delete(this.ci);
      this.close();
      this.g.applyFilters();
    });
    el.addEventListener("click", (e) => {
      const a = e.target.closest("[data-a]")?.dataset.a;
      if (a === "ok") this.ok();
      if (a === "cancel") this.close();
    });
    el.addEventListener("keydown", (e) => { if (e.key === "Escape") this.close(); });
    this.outside = (e) => { if (!el.contains(e.target)) this.close(); };
    this.fill();
    placePopup(el, x, y, hh);
    setTimeout(() => document.addEventListener("mousedown", this.outside, true), 0);
    setTimeout(() => this.inp.focus(), 20);
  }

  search() {
    const q = stripAccents(this.inp.value).toLowerCase().trim();
    if (q) {
      this.shown = this.values.filter((v) => stripAccents(v).toLowerCase().includes(q));
      for (const v of this.shown) this.checked.set(v, true);
    } else {
      this.shown = [...this.values];
    }
    this.fill();
  }

  fill() {
    const nOn = this.shown.filter((v) => this.checked.get(v)).length;
    const mark = this.shown.length && nOn === this.shown.length ? "on" : nOn ? "mixed" : "";
    const label = this.inp.value.trim() ? "(Select All Search Results)" : "(Select All)";
    let h = `<div class="pop-item all" data-v="__all__"><span class="cb ${mark}"></span>${label}</div>`;
    this.shown.forEach((v, i) => {
      h += `<div class="pop-item" data-v="${i}"><span class="cb ${this.checked.get(v) ? "on" : ""}"></span>${esc(v)}</div>`;
    });
    this.list.innerHTML = h;
    this.okBtn.disabled = !nOn;
  }

  ok() {
    if (this.okBtn.disabled) return;
    const searching = !!this.inp.value.trim();
    const pool = searching ? this.shown : this.values;
    const allowed = new Set(pool.filter((v) => this.checked.get(v)));
    if (!allowed.size) return;
    if (!searching && allowed.size === this.values.length) this.g.filters.delete(this.ci);
    else this.g.filters.set(this.ci, allowed);
    this.close();
    this.g.applyFilters();
  }

  close() {
    document.removeEventListener("mousedown", this.outside, true);
    this.el.remove();
    if (this.g.popup === this) this.g.popup = null;
    this.g.focus();
    this.g.schedule();
  }
}

const PROV_STATE = {
  todo: ["#F3F4F6", "#6B7280", "Chưa tra"],
  run: ["#DBEAFE", "#1D4ED8", "Đang tra"],
  done: ["#DCFCE7", "#15803D", "Đã tra"],
  found: ["#FFEDD5", "#C2410C", "Tìm thấy"],
  err: ["#FEE2E2", "#B91C1C", "Lỗi"],
  sel: ["#DBEAFE", "#1D4ED8", "Đã chọn"],
};

class ProvPopup {
  constructor(grid, rid, x, y, rh) {
    this.g = grid;
    this.rid = rid;
    this.scrolled = false;
    this.sig = "";
    const el = document.createElement("div");
    el.className = "pop prov-pop";
    el.innerHTML = `
      <div class="pp-title">Tỉnh/TP tra cứu</div>
      <div class="pp-sub"></div>
      <input class="pop-search" type="text" placeholder="Tìm Tỉnh/TP...  (VD: hcm, binh duong, bd)" spellcheck="false">
      <button type="button" class="pp-auto hidden">⟳  Tự dò theo CCCD</button>
      <div class="pp-legend">${["done", "run", "todo"].map((s) =>
        `<span><i style="background:${PROV_STATE[s][0]};border-color:${PROV_STATE[s][1]}"></i>${PROV_STATE[s][2]}</span>`).join("")}</div>
      <div class="pop-list pp-list"></div>`;
    this.el = el;
    this.sub = el.querySelector(".pp-sub");
    this.inp = el.querySelector(".pop-search");
    this.autoBtn = el.querySelector(".pp-auto");
    this.list = el.querySelector(".pp-list");
    this.inp.addEventListener("input", () => { this.list.scrollTop = 0; this.sig = ""; this.refresh(); });
    this.inp.addEventListener("keydown", (e) => {
      if (e.key === "Enter") { e.preventDefault(); this.enter(); }
      if (e.key === "Escape") { e.preventDefault(); this.close(); }
    });
    this.autoBtn.addEventListener("click", () => this.pick(null));
    this.list.addEventListener("click", (e) => {
      const it = e.target.closest("[data-i]");
      if (!it || !this.pickable()) return;
      const [plan] = this.plan();
      this.pick(plan[+it.dataset.i]);
    });
    this.outside = (e) => { if (!el.contains(e.target) && !e.target.closest?.(".plist")) this.close(); };
    this.refresh();
    placePopup(el, x, y, rh);
    this.timer = setInterval(() => this.refresh(), 300);
    setTimeout(() => document.addEventListener("mousedown", this.outside, true), 0);
    setTimeout(() => this.inp.focus(), 20);
  }

  row() { return this.g.byId.get(this.rid); }

  pickable() {
    const row = this.row();
    return !!row && this.g.panel.canPick(row);
  }

  plan() {
    const row = this.row();
    return row ? this.g.panel.provPlan(row) : [[], []];
  }

  enter() {
    if (!this.pickable()) return;
    const [plan] = this.plan();
    const first = this.list.querySelector("[data-i]");
    if (first) this.pick(plan[+first.dataset.i]);
  }

  pick(nk) {
    const rid = this.rid, panel = this.g.panel;
    this.close();
    panel.pickProvince(rid, nk);
  }

  refresh() {
    const row = this.row();
    if (!row) { this.close(); return; }
    const [plan, ps] = this.plan();
    const total = plan.length;
    const n = ps.filter((x) => x !== "todo").length;
    const fi = ps.indexOf("found");
    const found = fi >= 0 ? plan[fi] : null;
    const sel = row.psel ? toNewProvince(row.vals[0]) : null;
    let sub;
    if (sel) sub = `Đã chọn: ${newProvName(sel)} – chỉ tra Tỉnh/TP này`;
    else if (found) sub = `Tìm thấy tại ${newProvName(found)} – đã tra ${n}/${total} Tỉnh/TP`;
    else if (n === 0) sub = `Tự dò theo CCCD – ${total} Tỉnh/TP`;
    else sub = `Đã tra ${n}/${total} Tỉnh/TP`;
    const pickable = this.pickable();
    if (!pickable) sub += "\nĐang tra cứu – chỉ xem tiến độ, không thể chọn";
    this.sub.textContent = sub;
    this.autoBtn.classList.toggle("hidden", !(row.vals[0] && pickable));
    this.el.classList.toggle("readonly", !pickable);
    const q = this.inp.value;
    const sig = JSON.stringify([q, ps, sel, pickable]);
    if (sig === this.sig) return;
    this.sig = sig;
    let h = "";
    let count = 0;
    plan.forEach((nk, i) => {
      const [ok, old] = provSearch(nk, q);
      if (!ok) return;
      count += 1;
      let st = ps[i] || "todo";
      if (sel && nk === sel && st === "todo") st = "sel";
      const [bg, fg, lb] = PROV_STATE[st] || PROV_STATE.todo;
      const bold = st === "run" || st === "found" || st === "sel";
      h += `<div class="pp-item${bold ? " bold" : ""}" data-i="${i}" style="--bg:${bg};--fg:${fg}">`
        + `<span class="pp-no">${String(i + 1).padStart(2, " ")}.</span>`
        + `<span class="pp-name">${esc(newProvName(nk))}${old ? ` <small>(gồm ${esc(old)})</small>` : ""}</span>`
        + `<span class="pp-st">${lb}</span><span class="pp-go">${ICON.arrow}</span></div>`;
    });
    if (!count) h = '<div class="pp-empty">Không tìm thấy Tỉnh/TP phù hợp</div>';
    this.list.innerHTML = h;
    if (!this.scrolled && total && !q) {
      let cur = ps.findIndex((x) => x === "run" || x === "found");
      if (cur < 0 && sel) cur = plan.indexOf(sel);
      const it = this.list.querySelector(`[data-i="${Math.max(0, cur - 3)}"]`);
      if (it) this.list.scrollTop = it.offsetTop - this.list.offsetTop;
      this.scrolled = true;
    }
  }

  close() {
    clearInterval(this.timer);
    document.removeEventListener("mousedown", this.outside, true);
    this.el.remove();
    if (this.g.ppopup === this) this.g.ppopup = null;
    this.g.focus();
    this.g.schedule();
  }
}
