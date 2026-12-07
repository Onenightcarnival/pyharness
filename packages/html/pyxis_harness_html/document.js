(() => {
  if (parent === window) return;
  const MARK = "data-pyxis-preview";
  const EXCERPT = 4000;
  const say = (type, more) => parent.postMessage({ pyxisPreview: type, ...more }, "*");
  say("shown");

  try {
    const key = "pyh-scroll:";
    const name = window.name || "";
    if (name.startsWith(key)) {
      const at = name.slice(key.length).split(",");
      addEventListener("load", () => scrollTo(+at[0] || 0, +at[1] || 0));
    }
    let timer;
    addEventListener(
      "scroll",
      () => {
        clearTimeout(timer);
        timer = setTimeout(() => {
          window.name = `${key + scrollX},${scrollY}`;
        }, 100);
      },
      { passive: true },
    );
  } catch {
    /* window.name is not writable here */
  }

  const step = (el) => {
    if (el.id && document.querySelectorAll(`#${CSS.escape(el.id)}`).length === 1) return `#${CSS.escape(el.id)}`;
    const tag = el.localName;
    const classes = [...el.classList]
      .slice(0, 2)
      .map((c) => `.${CSS.escape(c)}`)
      .join("");
    const same = el.parentElement ? [...el.parentElement.children].filter((c) => c.localName === tag) : [el];
    return tag + classes + (same.length > 1 ? `:nth-of-type(${same.indexOf(el) + 1})` : "");
  };
  const selector = (el) => {
    const steps = [];
    for (let cur = el; cur && cur.nodeType === 1 && cur !== document.documentElement; cur = cur.parentElement) {
      steps.unshift(step(cur));
      if (steps[0].startsWith("#") || cur === document.body) break;
    }
    return steps.join(" > ") || "html";
  };
  const source = (el) => {
    const copy = el.cloneNode(true);
    copy.querySelectorAll(`[${MARK}]`).forEach((node) => {
      node.remove();
    });
    const html = copy.outerHTML;
    return html.length > EXCERPT ? `${html.slice(0, EXCERPT)}…` : html;
  };

  let frame = null;
  let cursor = null;
  let target = null;
  let fading = null;
  const outline = (el, label) => {
    if (!frame) {
      frame = document.createElement("div");
      frame.setAttribute(MARK, "");
      frame.style.cssText =
        "position:fixed;z-index:2147483647;pointer-events:none;box-sizing:border-box;" +
        "border:2px solid #2f6fed;background:rgba(47,111,237,.12);border-radius:2px;margin:0;padding:0;";
      const tag = document.createElement("span");
      tag.style.cssText =
        "position:absolute;left:-2px;top:-22px;height:20px;padding:0 6px;white-space:nowrap;" +
        "font:11px/20px ui-monospace,SFMono-Regular,Menlo,monospace;color:#fff;background:#2f6fed;border-radius:3px;";
      frame.append(tag);
      document.documentElement.append(frame);
    }
    const rect = el.getBoundingClientRect();
    Object.assign(frame.style, {
      left: `${rect.left}px`,
      top: `${rect.top}px`,
      width: `${rect.width}px`,
      height: `${rect.height}px`,
    });
    frame.firstChild.textContent = label;
    frame.firstChild.style.top = rect.top < 24 ? "0" : "-22px";
  };
  const clear = () => {
    clearTimeout(fading);
    frame?.remove();
    frame = null;
    target = null;
  };
  const flash = (el, label) => {
    outline(el, label);
    clearTimeout(fading);
    fading = setTimeout(clear, 1200);
  };
  const labelOf = (el) => {
    const rect = el.getBoundingClientRect();
    return `${step(el).replace(/:nth-of-type\(\d+\)$/, "")}  ${Math.round(rect.width)}×${Math.round(rect.height)}`;
  };
  const elementOf = (event) => {
    const el = event.target && event.target.nodeType === 1 ? event.target : null;
    return el === document.documentElement ? document.body : el;
  };

  const hover = (event) => {
    const el = elementOf(event);
    if (!el || el === target) return;
    clearTimeout(fading);
    target = el;
    outline(el, labelOf(el));
  };
  const swallow = (event) => {
    event.preventDefault();
    event.stopImmediatePropagation();
  };
  const choose = (event) => {
    swallow(event);
    const el = elementOf(event);
    if (!el) return;
    pick(false);
    flash(el, labelOf(el));
    say("picked", {
      element: selector(el),
      // biome-ignore lint/performance/useDomNodeTextContent: innerText is the text as it is rendered, line breaks included
      text: (el.innerText || el.textContent || "").replace(/\s+/g, " ").trim().slice(0, 200),
      excerpt: source(el),
    });
  };
  const onEscape = (event) => {
    if (event.key !== "Escape") return;
    swallow(event);
    pick(false);
    clear();
    say("pick", { on: false });
  };
  const follow = () => {
    if (target) outline(target, labelOf(target));
  };
  const SWALLOWED = ["mousedown", "mouseup", "pointerdown", "pointerup", "dblclick", "contextmenu", "submit"];
  const pick = (on) => {
    const listen = on ? addEventListener : removeEventListener;
    listen("mousemove", hover, true);
    listen("click", choose, true);
    listen("keydown", onEscape, true);
    listen("scroll", follow, true);
    for (const type of SWALLOWED) listen(type, swallow, true);
    cursor?.remove();
    cursor = null;
    if (on) {
      cursor = document.createElement("style");
      cursor.setAttribute(MARK, "");
      cursor.textContent = "*{cursor:crosshair!important}";
      document.documentElement.append(cursor);
    }
  };

  const SKIPPED = new Set(["script", "style", "noscript", "textarea", "title"]);
  const textAt = (x, y) => {
    const caret = document.caretPositionFromPoint ? document.caretPositionFromPoint(x, y) : null;
    const range = caret ? null : document.caretRangeFromPoint?.(x, y);
    const node = caret ? caret.offsetNode : range?.startContainer;
    if (node?.nodeType !== 3 || !node.data.trim() || !node.parentElement) return null;
    if (SKIPPED.has(node.parentElement.localName) || node.parentElement.closest(`[${MARK}]`)) return null;
    const spot = document.createRange();
    spot.selectNodeContents(node);
    const inside = [...spot.getClientRects()].some(
      (r) => x >= r.left - 2 && x <= r.right + 2 && y >= r.top - 2 && y <= r.bottom + 2,
    );
    return inside ? node : null;
  };
  const boxOf = (node) => {
    const spot = document.createRange();
    spot.selectNodeContents(node);
    return spot.getBoundingClientRect();
  };
  const occurrenceOf = (node) => {
    const walker = document.createTreeWalker(document.documentElement, NodeFilter.SHOW_TEXT);
    let count = 0;
    for (let other = walker.nextNode(); other && other !== node; other = walker.nextNode()) {
      if (
        other.data === node.data &&
        other.parentElement &&
        other.parentElement.localName === node.parentElement.localName
      )
        count += 1;
    }
    return count;
  };

  // The colour behind an element: its own background, or the nearest one that is not transparent.
  const ground = (el) => {
    for (let cur = el; cur; cur = cur.parentElement) {
      const colour = getComputedStyle(cur).backgroundColor;
      if (colour && colour !== "transparent" && !/,\s*0\)$/.test(colour)) return colour;
    }
    return "#fff";
  };
  let field = null;
  const waiting = new Map();
  let serial = 0;
  const close = () => {
    field?.remove();
    field = null;
  };
  const settle = (node) => {
    if (!field) return;
    const typed = field.value;
    const kept = /^(\s*)[\s\S]*?(\s*)$/.exec(node.data);
    const before = node.data;
    const after = field.dataset.as === "written" ? typed : kept[1] + typed.trim() + kept[2];
    close();
    if (!typed.trim() || after === before) return;
    const id = ++serial;
    const occurrence = occurrenceOf(node);
    node.data = after;
    waiting.set(id, { node, before });
    say("edited", { id, old: before, new: after, occurrence, parent: node.parentElement.localName });
  };
  const write = (node) => {
    close();
    clear();
    const box = boxOf(node);
    const look = getComputedStyle(node.parentElement);
    field = document.createElement("textarea");
    field.setAttribute(MARK, "");
    // White space is the source's layout, except where the element shows it as written.
    field.dataset.as = look.whiteSpace.startsWith("pre") ? "written" : "flowed";
    field.value = field.dataset.as === "written" ? node.data : node.data.trim().replace(/\s+/g, " ");
    field.style.cssText =
      "position:fixed;z-index:2147483647;box-sizing:content-box;margin:0;resize:none;overflow:hidden;" +
      "border:2px solid #2f6fed;border-radius:3px;outline:none;padding:2px 4px;" +
      `background:${ground(node.parentElement)};color:${look.color};` +
      `left:${Math.max(box.left - 6, 0)}px;top:${Math.max(box.top - 4, 0)}px;` +
      `width:${Math.max(box.width + 24, 120)}px;height:${Math.max(box.height, 20)}px;` +
      `font:${look.font};letter-spacing:${look.letterSpacing};text-align:${look.textAlign};`;
    field.addEventListener("keydown", (event) => {
      event.stopPropagation();
      if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
        event.preventDefault();
        settle(node);
      }
      if (event.key === "Escape") {
        event.preventDefault();
        close();
      }
    });
    field.addEventListener("input", () => {
      field.style.height = "0";
      field.style.height = `${field.scrollHeight}px`;
    });
    field.addEventListener("blur", () => settle(node));
    for (const type of ["mousedown", "mouseup", "click", "pointerdown", "pointerup"])
      field.addEventListener(type, (event) => event.stopPropagation());
    document.documentElement.append(field);
    field.focus();
    field.select();
  };
  const offer = (event) => {
    if (field) return;
    const node = textAt(event.clientX, event.clientY);
    if (!node) {
      clear();
      return;
    }
    if (node === target) return;
    clearTimeout(fading);
    target = node;
    const box = boxOf(node);
    outline({ getBoundingClientRect: () => box }, node.parentElement.localName);
  };
  const begin = (event) => {
    if (field?.contains(event.target)) return;
    swallow(event);
    if (field) {
      field.blur();
      return;
    }
    const node = textAt(event.clientX, event.clientY);
    if (node) write(node);
  };
  const leave = (event) => {
    if (event.key !== "Escape" || field) return;
    swallow(event);
    edit(false);
    clear();
    say("edit", { on: false });
  };
  const hold = (event) => {
    if (!field?.contains(event.target)) swallow(event);
  };
  const HELD = ["mousedown", "mouseup", "pointerdown", "pointerup", "dblclick", "contextmenu", "submit"];
  const edit = (on) => {
    const listen = on ? addEventListener : removeEventListener;
    listen("mousemove", offer, true);
    listen("click", begin, true);
    listen("keydown", leave, true);
    for (const type of HELD) listen(type, hold, true);
    if (!on) close();
    cursor?.remove();
    cursor = null;
    if (on) {
      cursor = document.createElement("style");
      cursor.setAttribute(MARK, "");
      cursor.textContent = "*{cursor:text!important}";
      document.documentElement.append(cursor);
    }
  };

  addEventListener("message", (event) => {
    const message = event.data;
    if (event.source !== parent || !message || typeof message !== "object") return;
    if (message.pyxisPreview === "pick") {
      edit(false);
      pick(false);
      clear();
      if (message.on) pick(true);
    }
    if (message.pyxisPreview === "edit") {
      pick(false);
      edit(false);
      clear();
      if (message.on) edit(true);
    }
    if (message.pyxisPreview === "saved") {
      const held = waiting.get(message.id);
      waiting.delete(message.id);
      if (held && !message.ok) held.node.data = held.before;
    }
    if (message.pyxisPreview === "reveal") {
      let el = null;
      try {
        el = document.querySelector(String(message.element));
      } catch {
        /* not a selector of this document */
      }
      if (!el) return;
      el.scrollIntoView({ block: "center", inline: "nearest" });
      flash(el, labelOf(el));
    }
  });
})();
