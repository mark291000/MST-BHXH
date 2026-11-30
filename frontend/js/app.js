import { CONFIG } from "./config.js";
import { api, clearSession, loadSession, onAuthExpired, saveSession, session, usage } from "./api.js";
import { BHXH_CFG, LookupPanel, MST_CFG } from "./panel.js";
import { dlgError, dlgInfo, dlgWarning, dlgYesNo } from "./dialog.js";
import { esc } from "./util.js";
import { ICON } from "./grid.js";

const $ = (s, el = document) => el.querySelector(s);

class App {
  constructor() {
    this.panels = [];
    this.perms = {};
    this.verifying = null;
    this.blocking = false;
    this.mainOpen = false;
    this.relogin = null;
    this.current = 0;
    this.gisReady = false;
  }

  async init() {
    document.title = CONFIG.APP_TITLE;
    $("#admin-line").textContent = `Cần cấp quyền? Liên hệ Admin: ${CONFIG.ADMIN_NAME} • ${CONFIG.ADMIN_PHONE}`;
    onAuthExpired(() => this.onAuthExpired());
    usage.start();
    window.addEventListener("beforeunload", (e) => {
      if (this.panels.some((p) => p.running)) { e.preventDefault(); e.returnValue = ""; }
    });
    this.gisPromise = this.initGis();
    if (loadSession()) {
      this.showSplash("Đang kiểm tra quyền truy cập...");
      try {
        const me = await api("/api/me");
        saveSession({ perms: me.perms });
        this.openMain(me.perms);
        return;
      } catch (e) {
        clearSession();
        this.showLogin(e.status === 401 ? "" : e.message);
        return;
      }
    }
    this.showLogin("");
  }

  async initGis() {
    const t0 = Date.now();
    while (!window.google?.accounts?.id) {
      if (Date.now() - t0 > 15000) {
        this.setLoginStatus("Không tải được dịch vụ đăng nhập Google. Vui lòng kiểm tra mạng rồi tải lại trang.");
        return false;
      }
      await new Promise((r) => setTimeout(r, 100));
    }
    google.accounts.id.initialize({
      client_id: CONFIG.GOOGLE_CLIENT_ID,
      callback: (r) => this.onCredential(r),
      auto_select: false,
      cancel_on_tap_outside: true,
      ux_mode: "popup",
      context: "signin",
      itp_support: true,
    });
    this.gisReady = true;
    return true;
  }

  async renderGoogleButton(el) {
    if (!(await this.gisPromise)) return;
    el.innerHTML = "";
    google.accounts.id.renderButton(el, {
      type: "standard", theme: "outline", size: "large", shape: "pill",
      text: "signin_with", logo_alignment: "left", width: 320, locale: "vi",
    });
  }

  showSplash(text) {
    $("#splash-text").textContent = text;
    $("#splash").classList.remove("hidden");
    $("#login").classList.add("hidden");
    $("#main").classList.add("hidden");
  }

  showLogin(msg) {
    $("#splash").classList.add("hidden");
    $("#main").classList.add("hidden");
    $("#login").classList.remove("hidden");
    this.mainOpen = false;
    this.setLoginStatus(msg || "");
    this.renderGoogleButton($("#gbtn"));
  }

  setLoginStatus(msg, ok = false) {
    const el = this.relogin ? $(".relogin-status", this.relogin) : $("#login-status");
    if (!el) return;
    el.textContent = msg;
    el.classList.toggle("ok", ok);
  }

  async onCredential(resp) {
    this.setLoginStatus("Đang xác thực tài khoản...", true);
    try {
      const data = await api("/api/auth/google", { method: "POST", body: { credential: resp.credential }, auth: false });
      const prevEmail = session.email;
      saveSession(data);
      if (this.relogin) {
        this.closeRelogin();
        if (prevEmail && prevEmail.toLowerCase() !== data.email.toLowerCase()) {
          location.reload();
          return;
        }
        this.applyPerms(data.perms);
        this.updateUser();
        for (const p of this.panels) p.resumeAfterAuth();
        return;
      }
      this.openMain(data.perms);
    } catch (e) {
      if (e.status === 403) {
        const email = e.data?.email || "";
        const text = (e.message || "Tài khoản chưa được cấp quyền sử dụng app.").split("\n\nAdmin")[0];
        this.setLoginStatus(`${email}\n${text}\nVui lòng chọn tài khoản khác hoặc liên hệ Admin.`);
      } else {
        this.setLoginStatus(e.message || "Đăng nhập Google không thành công.");
      }
    }
  }

  openMain(perms) {
    $("#splash").classList.add("hidden");
    $("#login").classList.add("hidden");
    $("#main").classList.remove("hidden");
    if (!this.panels.length) this.build();
    this.mainOpen = true;
    this.updateUser();
    this.applyPerms(perms);
    const first = this.panels.findIndex((p) => !p.locked);
    this.selectTab(first >= 0 ? first : 0, true);
  }

  build() {
    const host = $("#panels");
    const tabs = $("#tabs");
    [MST_CFG, BHXH_CFG].forEach((cfg, i) => {
      const p = new LookupPanel(this, host, cfg);
      this.panels.push(p);
      const b = document.createElement("button");
      b.type = "button";
      b.className = "tab";
      b.dataset.i = i;
      b.textContent = cfg.tab;
      tabs.appendChild(b);
    });
    tabs.addEventListener("click", (e) => {
      const b = e.target.closest(".tab");
      if (b) this.onTab(+b.dataset.i);
    });
    $("#btn-contact").addEventListener("click", (e) => { e.stopPropagation(); this.toggleContact(); });
    $("#btn-info").addEventListener("click", () => this.showInfo());
    $("#btn-logout").addEventListener("click", () => this.logout());
    document.addEventListener("mousedown", (e) => {
      const pop = $("#contact-pop");
      if (!pop.classList.contains("hidden") && !pop.contains(e.target) && !e.target.closest("#btn-contact")) this.closeContact();
    });
    window.addEventListener("resize", () => this.closeContact());
  }

  updateUser() {
    $("#user-email").textContent = session.email || "";
    const img = $("#user-pic");
    if (session.picture) { img.src = session.picture; img.classList.remove("hidden"); }
    else img.classList.add("hidden");
  }

  selectTab(i, silent = false) {
    this.current = i;
    this.panels.forEach((p, j) => p.show(j === i));
    [...$("#tabs").children].forEach((b, j) => b.classList.toggle("active", j === i));
    if (!silent) this.closeContact();
  }

  onTab(i) {
    if (i === this.current) return;
    this.selectTab(i);
    const p = this.panels[i];
    if (p.locked) p.showOverlay(true);
    this.verify().then(() => this.afterTab(p));
  }

  afterTab(p) {
    if (this.panels[this.current] !== p) { p.showOverlay(false); return; }
    if (p.locked) this.blockPage(p);
    else p.showOverlay(false);
  }

  async blockPage(p) {
    if (this.blocking || !this.mainOpen) return;
    this.blocking = true;
    try {
      if (this.panels[this.current] === p) p.showOverlay(true);
      await dlgWarning("Chưa được cấp quyền", `Bạn chưa được cấp quyền sử dụng trang ${p.cfg.tab}.`);
      const target = this.panels.findIndex((x) => !x.locked);
      if (target < 0) { await this.denyApp(); return; }
      if (this.panels[this.current] === p) this.selectTab(target);
      p.showOverlay(false);
    } finally {
      this.blocking = false;
    }
  }

  verify() {
    if (this.verifying) return this.verifying;
    this.verifying = (async () => {
      try {
        const me = await api("/api/me");
        saveSession({ perms: me.perms });
        this.applyPerms(me.perms);
        return { status: "ok" };
      } catch (e) {
        if (e.status === 403) { await this.denyApp(e.message); return { status: "denied" }; }
        if (e.status === 401) return { status: "auth", msg: "" };
        return { status: "error", msg: e.message };
      } finally {
        this.verifying = null;
      }
    })();
    return this.verifying;
  }

  applyPerms(perms) {
    this.perms = perms || {};
    this.panels.forEach((p, i) => {
      const allowed = !!this.perms[p.cfg.id];
      if (!allowed && p.running) p.stop();
      if (p.locked === allowed) p.setLocked(!allowed);
      if (allowed) p.showOverlay(false);
      const tab = $("#tabs").children[i];
      if (tab) {
        tab.innerHTML = allowed ? esc(p.cfg.tab) : `<span class="lk-inline">${ICON.lock}</span>${esc(p.cfg.tab)}`;
        tab.classList.toggle("locked", !allowed);
      }
    });
  }

  async denyApp(msg) {
    if (!this.mainOpen) return;
    this.mainOpen = false;
    for (const p of this.panels) p.stopAll("perm");
    this.closeContact();
    let text = msg || `Bạn chưa có quyền truy cập app.\nVui lòng liên hệ Admin để được cấp quyền.\n\nAdmin: ${CONFIG.ADMIN_NAME}\nSố điện thoại: ${CONFIG.ADMIN_PHONE}`;
    if (session.email) text += `\n\nTài khoản đăng nhập: ${session.email}`;
    await dlgError("Chưa có quyền truy cập", text);
    await usage.flush();
    clearSession();
    try { google.accounts.id.disableAutoSelect(); } catch (e) { /* ignore */ }
    location.reload();
  }

  onAuthExpired() {
    if (!this.mainOpen || this.relogin) return;
    for (const p of this.panels) p.stopAll("auth");
    const wrap = document.createElement("div");
    wrap.className = "modal-backdrop";
    wrap.innerHTML = `
      <div class="modal relogin" role="dialog" aria-modal="true">
        <div class="modal-head">Phiên đăng nhập đã hết hạn</div>
        <div class="relogin-body">
          <p>Vui lòng đăng nhập lại bằng tài khoản Google <b>${esc(session.email)}</b> để tiếp tục.<br>Dữ liệu trong bảng vẫn được giữ nguyên.</p>
          <div class="relogin-btn"></div>
          <div class="relogin-status login-status"></div>
          <button type="button" class="link" data-a="logout">Đăng xuất</button>
        </div>
      </div>`;
    wrap.querySelector('[data-a="logout"]').addEventListener("click", () => { this.closeRelogin(); this.logout(true); });
    document.body.appendChild(wrap);
    this.relogin = wrap;
    this.renderGoogleButton(wrap.querySelector(".relogin-btn"));
  }

  closeRelogin() {
    this.relogin?.remove();
    this.relogin = null;
  }

  toggleContact() {
    const pop = $("#contact-pop");
    if (!pop.classList.contains("hidden")) { this.closeContact(); return; }
    pop.innerHTML = `
      <div class="cp-title">Liên hệ Admin</div>
      <div class="cp-row"><span>Admin:</span><b>${esc(CONFIG.ADMIN_NAME)}</b></div>
      <div class="cp-row"><span>Số điện thoại:</span><b><a href="tel:${esc(CONFIG.ADMIN_PHONE.replace(/[^\d+]/g, ""))}">${esc(CONFIG.ADMIN_PHONE)}</a></b></div>`;
    pop.classList.remove("hidden");
    const b = $("#btn-contact").getBoundingClientRect();
    pop.style.top = `${b.bottom + 6}px`;
    pop.style.left = `${Math.max(6, Math.min(b.right - pop.offsetWidth, window.innerWidth - pop.offsetWidth - 6))}px`;
  }

  closeContact() { $("#contact-pop")?.classList.add("hidden"); }

  showInfo() {
    this.closeContact();
    dlgInfo("Thông tin ứng dụng",
      `Phiên bản: ${CONFIG.APP_VERSION}\nNgày xuất bản: ${CONFIG.APP_RELEASE_DATE}\nTài khoản: ${session.email}`);
  }

  async logout(force = false) {
    if (!force && this.panels.some((p) => p.running)
      && !(await dlgYesNo("Đăng xuất", "Đang tra cứu. Bạn có chắc muốn đăng xuất?"))) return;
    this.mainOpen = false;
    for (const p of this.panels) p.stopAll("stopped");
    await usage.flush();
    clearSession();
    try { google.accounts.id.disableAutoSelect(); } catch (e) { /* ignore */ }
    location.reload();
  }
}

const app = new App();
app.init().catch((e) => {
  console.error(e);
  dlgError("Lỗi khởi động", String(e?.message || e));
});
