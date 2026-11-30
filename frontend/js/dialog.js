import { esc } from "./util.js";

const ICONS = {
  info: ["i", "#2E75B6"], warning: ["!", "#D97706"], error: ["×", "#DC2626"], question: ["?", "#2E75B6"],
};

export function dialog(title, msg, kind = "info", buttons = [["OK", true]], cancel = true) {
  return new Promise((resolve) => {
    const [ch, color] = ICONS[kind] || ICONS.info;
    const wrap = document.createElement("div");
    wrap.className = "modal-backdrop";
    wrap.innerHTML = `
      <div class="modal" role="dialog" aria-modal="true" aria-labelledby="dlg-t">
        <div class="modal-head" id="dlg-t">${esc(title)}</div>
        <div class="modal-body">
          <div class="modal-icon" style="background:${color}">${ch}</div>
          <div class="modal-msg">${esc(msg).replace(/\n/g, "<br>")}</div>
        </div>
        <div class="modal-foot">${buttons.map(([t], i) =>
          `<button type="button" class="btn ${i === 0 ? "btn-accent" : ""}" data-i="${i}">${esc(t)}</button>`).join("")}</div>
      </div>`;
    const prev = document.activeElement;
    const done = (v) => {
      document.removeEventListener("keydown", onKey, true);
      wrap.remove();
      try { prev?.focus?.({ preventScroll: true }); } catch (e) { /* ignore */ }
      resolve(v);
    };
    const onKey = (e) => {
      if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); done(cancel); }
      if (e.key === "Enter") { e.preventDefault(); e.stopPropagation(); done(buttons[0][1]); }
    };
    wrap.addEventListener("click", (e) => {
      const b = e.target.closest("button[data-i]");
      if (b) done(buttons[+b.dataset.i][1]);
    });
    document.addEventListener("keydown", onKey, true);
    document.body.appendChild(wrap);
    wrap.querySelector(".btn-accent")?.focus();
  });
}

export const dlgInfo = (t, m) => dialog(t, m, "info");
export const dlgWarning = (t, m) => dialog(t, m, "warning");
export const dlgError = (t, m) => dialog(t, m, "error");
export const dlgYesNo = (t, m) => dialog(t, m, "question", [["Có", true], ["Không", false]], false);
