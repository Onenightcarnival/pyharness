let tipEl = null;
let tipTimer = 0;
let tipTarget = null;
function tipHide() {
  clearTimeout(tipTimer);
  tipTimer = 0;
  if (tipEl) {
    tipEl.remove();
    tipEl = null;
  }
  tipTarget = null;
}
function tipShow(el) {
  const text = el.dataset.tip;
  if (!text) return;
  tipEl = document.createElement("div");
  tipEl.className = "tipBubble";
  tipEl.textContent = text;
  document.body.appendChild(tipEl);
  const r = el.getBoundingClientRect();
  const b = tipEl.getBoundingClientRect();
  let top = r.bottom + 6;
  if (top + b.height > window.innerHeight - 8) top = r.top - b.height - 6;
  let left = r.left + r.width / 2 - b.width / 2;
  left = Math.max(8, Math.min(left, window.innerWidth - b.width - 8));
  tipEl.style.top = `${Math.round(top)}px`;
  tipEl.style.left = `${Math.round(left)}px`;
}

export function wire() {
  document.addEventListener("mouseover", (e) => {
    const el = e.target.closest("[title], [data-tip]");
    if (!el || el === tipTarget) return;
    tipHide();
    if (el.hasAttribute("title")) {
      el.dataset.tip = el.getAttribute("title");
      if (!el.hasAttribute("aria-label") && !el.textContent.trim()) el.setAttribute("aria-label", el.dataset.tip);
      el.removeAttribute("title");
    }
    if (!el.dataset.tip || (el.closest(".menu") && !el.hasAttribute("data-menu-tip"))) return;
    tipTarget = el;
    tipTimer = setTimeout(() => {
      if (tipTarget === el && el.isConnected && el.matches(":hover")) tipShow(el);
    }, 450);
  });
  document.addEventListener("mouseout", (e) => {
    if (tipTarget && !tipTarget.contains(e.relatedTarget)) tipHide();
  });
  document.addEventListener("mousedown", tipHide, true);
  document.addEventListener("scroll", tipHide, true);
}
