import { json } from "./api.js";

export async function highlightBlocks(root) {
  const blocks = [...root.querySelectorAll(".codeBlock:not([data-hl]) pre code")];
  if (!blocks.length) return;
  const items = blocks.map((c) => {
    c.closest(".codeBlock").dataset.hl = "pending";
    return { code: c.textContent, lang: c.closest(".codeBlock").querySelector(".lang")?.textContent || "" };
  });
  let res;
  try {
    res = await json("/highlight", { method: "POST", body: JSON.stringify({ items }) });
  } catch {
    blocks.forEach((c) => {
      delete c.closest(".codeBlock").dataset.hl;
    });
    return;
  }
  res.items.forEach((it, i) => {
    const c = blocks[i];
    const block = c.closest(".codeBlock");
    if (!c.isConnected || c.textContent !== items[i].code) {
      delete block.dataset.hl;
      return;
    }
    if (it.html) {
      c.innerHTML = it.html;
      c.classList.add("hl");
    }
    block.dataset.hl = it.html ? "done" : "plain";
  });
}
export async function highlightCode(codeEl, code, filename, alive) {
  try {
    const r = await json("/highlight", { method: "POST", body: JSON.stringify({ items: [{ code, filename }] }) });
    if (alive() && codeEl.isConnected && r.items[0]?.html) {
      codeEl.innerHTML = r.items[0].html;
      codeEl.classList.add("hl");
    }
  } catch {
    /* plain text stays */
  }
}
