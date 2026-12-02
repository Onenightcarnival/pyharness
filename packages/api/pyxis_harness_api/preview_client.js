(() => {
  if (parent === window) return;
  const MARK = 'data-pyxis-preview';
  const EXCERPT = 4000;
  const say = (type, more) => parent.postMessage({ pyxisPreview: type, ...more }, '*');
  say('shown');

  try {
    const key = 'pyh-scroll:';
    const name = window.name || '';
    if (name.startsWith(key)) {
      const at = name.slice(key.length).split(',');
      addEventListener('load', () => scrollTo(+at[0] || 0, +at[1] || 0));
    }
    let timer;
    addEventListener('scroll', () => {
      clearTimeout(timer);
      timer = setTimeout(() => { window.name = key + scrollX + ',' + scrollY; }, 100);
    }, { passive: true });
  } catch (e) { /* window.name is not writable here */ }

  const step = (el) => {
    if (el.id && document.querySelectorAll('#' + CSS.escape(el.id)).length === 1) return '#' + CSS.escape(el.id);
    const tag = el.localName;
    const classes = [...el.classList].slice(0, 2).map((c) => '.' + CSS.escape(c)).join('');
    const same = el.parentElement ? [...el.parentElement.children].filter((c) => c.localName === tag) : [el];
    return tag + classes + (same.length > 1 ? `:nth-of-type(${same.indexOf(el) + 1})` : '');
  };
  const selector = (el) => {
    const steps = [];
    for (let cur = el; cur && cur.nodeType === 1 && cur !== document.documentElement; cur = cur.parentElement) {
      steps.unshift(step(cur));
      if (steps[0].startsWith('#') || cur === document.body) break;
    }
    return steps.join(' > ') || 'html';
  };
  const source = (el) => {
    const copy = el.cloneNode(true);
    copy.querySelectorAll(`[${MARK}]`).forEach((node) => node.remove());
    const html = copy.outerHTML;
    return html.length > EXCERPT ? html.slice(0, EXCERPT) + '…' : html;
  };

  let frame = null;
  let cursor = null;
  let target = null;
  let fading = null;
  const outline = (el, label) => {
    if (!frame) {
      frame = document.createElement('div');
      frame.setAttribute(MARK, '');
      frame.style.cssText = 'position:fixed;z-index:2147483647;pointer-events:none;box-sizing:border-box;'
        + 'border:2px solid #2f6fed;background:rgba(47,111,237,.12);border-radius:2px;margin:0;padding:0;';
      const tag = document.createElement('span');
      tag.style.cssText = 'position:absolute;left:-2px;top:-22px;height:20px;padding:0 6px;white-space:nowrap;'
        + 'font:11px/20px ui-monospace,SFMono-Regular,Menlo,monospace;color:#fff;background:#2f6fed;border-radius:3px;';
      frame.append(tag);
      document.documentElement.append(frame);
    }
    const rect = el.getBoundingClientRect();
    Object.assign(frame.style, {
      left: rect.left + 'px', top: rect.top + 'px', width: rect.width + 'px', height: rect.height + 'px',
    });
    frame.firstChild.textContent = label;
    frame.firstChild.style.top = rect.top < 24 ? '0' : '-22px';
  };
  const clear = () => { clearTimeout(fading); frame?.remove(); frame = null; target = null; };
  const flash = (el, label) => { outline(el, label); clearTimeout(fading); fading = setTimeout(clear, 1200); };
  const labelOf = (el) => {
    const rect = el.getBoundingClientRect();
    return `${step(el).replace(/:nth-of-type\(\d+\)$/, '')}  ${Math.round(rect.width)}×${Math.round(rect.height)}`;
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
  const swallow = (event) => { event.preventDefault(); event.stopImmediatePropagation(); };
  const choose = (event) => {
    swallow(event);
    const el = elementOf(event);
    if (!el) return;
    pick(false);
    flash(el, labelOf(el));
    say('picked', {
      element: selector(el),
      text: (el.innerText || el.textContent || '').replace(/\s+/g, ' ').trim().slice(0, 200),
      excerpt: source(el),
    });
  };
  const escape = (event) => {
    if (event.key !== 'Escape') return;
    swallow(event);
    pick(false);
    clear();
    say('pick', { on: false });
  };
  const follow = () => { if (target) outline(target, labelOf(target)); };
  const SWALLOWED = ['mousedown', 'mouseup', 'pointerdown', 'pointerup', 'dblclick', 'contextmenu', 'submit'];
  const pick = (on) => {
    const listen = on ? addEventListener : removeEventListener;
    listen('mousemove', hover, true);
    listen('click', choose, true);
    listen('keydown', escape, true);
    listen('scroll', follow, true);
    for (const type of SWALLOWED) listen(type, swallow, true);
    cursor?.remove();
    cursor = null;
    if (on) {
      cursor = document.createElement('style');
      cursor.setAttribute(MARK, '');
      cursor.textContent = '*{cursor:crosshair!important}';
      document.documentElement.append(cursor);
    }
  };

  addEventListener('message', (event) => {
    const message = event.data;
    if (event.source !== parent || !message || typeof message !== 'object') return;
    if (message.pyxisPreview === 'pick') { pick(false); clear(); if (message.on) pick(true); }
    if (message.pyxisPreview === 'reveal') {
      let el = null;
      try { el = document.querySelector(String(message.element)); } catch (e) { /* not a selector of this document */ }
      if (!el) return;
      el.scrollIntoView({ block: 'center', inline: 'nearest' });
      flash(el, labelOf(el));
    }
  });
})();
