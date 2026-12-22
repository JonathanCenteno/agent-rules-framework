// Measuring code for the delivery gate. It runs inside the page (the running app).
// It only measures and reports: every decision about pass or fail is taken in Python against the baseline.
// No dependencies. Everything hangs from window.__gate.
(() => {
  if (window.__gate) return;
  const G = (window.__gate = {});

  // ---------------------------------------------------------------- small helpers
  const els = [];
  const ref = (e) => { let i = els.indexOf(e); if (i < 0) i = els.push(e) - 1; return i; };
  const norm = (t) => (t || '').replace(/\s+/g, ' ').trim();
  const clsOf = (e) => norm((e.getAttribute && e.getAttribute('class')) || '');
  /** Short description of an element, stable between runs: tag plus its first three classes. */
  const sig = (e) => e.localName + clsOf(e).split(' ').filter(Boolean).slice(0, 3).map((c) => '.' + c).join('');
  const rnd = (n) => Math.round(n * 10) / 10;
  const box = (r) => ({ x: rnd(r.left), y: rnd(r.top), w: rnd(r.right - r.left), h: rnd(r.bottom - r.top) });
  const alpha = (c) => {
    if (!c || c === 'transparent') return 0;
    let m = c.match(/\/\s*([\d.]+%?)\s*\)/);
    if (m) return m[1].endsWith('%') ? parseFloat(m[1]) / 100 : parseFloat(m[1]);
    m = c.match(/^rgba\(([^)]+)\)/);
    if (m) { const p = m[1].split(',').map((x) => x.trim()); return p.length > 3 ? parseFloat(p[3]) : 1; }
    return 1;
  };
  const raf2 = () => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)));

  // Per-pass caches: computed styles and "is it shown" are asked thousands of times.
  let csCache = new Map(), shownCache = new Map(), chainCache = new Map();
  const newPass = () => { csCache = new Map(); shownCache = new Map(); chainCache = new Map(); };
  const cs = (e) => { let s = csCache.get(e); if (!s) csCache.set(e, (s = getComputedStyle(e))); return s; };
  /** Displayed, not visibility:hidden, not fully transparent, and with a box. */
  const shown = (e) => {
    let v = shownCache.get(e);
    if (v === undefined) {
      v = !!e.isConnected;
      if (v && e.checkVisibility) v = e.checkVisibility({ opacityProperty: true, visibilityProperty: true, contentVisibilityAuto: true });
      if (v) { const r = e.getBoundingClientRect(); v = r.width > 0 && r.height > 0; }
      shownCache.set(e, v);
    }
    return v;
  };
  /** Text kept only for screen readers (the usual 1 px clipped box). */
  const srOnly = (e) => {
    for (let x = e, i = 0; x && x.nodeType === 1 && i < 4; x = x.parentElement, i++) {
      const s = cs(x);
      if (s.position === 'absolute' && (s.clip === 'rect(0px, 0px, 0px, 0px)' || s.clipPath === 'inset(50%)' || (x.clientWidth <= 1 && x.clientHeight <= 1 && s.overflowX !== 'visible'))) return true;
    }
    return false;
  };
  const OVERLAY = '[role=dialog], [role=tooltip], [role=menu], [role=listbox], [data-radix-popper-content-wrapper], vite-error-overlay';

  // ---------------------------------------------------------------- what clips what
  const fixedCB = (s) => s.transform !== 'none' || s.filter !== 'none' || s.perspective !== 'none' || /paint|layout|strict|content/.test(s.contain) || /transform|filter|perspective/.test(s.willChange);
  /**
   * The ancestors whose overflow can hide part of `e`, nearest first. An absolutely positioned box is only
   * clipped by its containing block and what is above it, so the ancestors in between are skipped.
   * With self=true the element itself is included (its own overflow clips the text inside it).
   */
  const clips = (e, self) => {
    const key = e, kind = self ? 's' : 'p';
    let hit = chainCache.get(key); if (hit && hit[kind]) return hit[kind];
    const out = [];
    let pos = self ? 'static' : cs(e).position;
    let p = self ? e : e.parentElement;
    while (p && p.nodeType === 1 && p !== document.body && p !== document.documentElement) {
      const s = cs(p);
      const isCB = s.position !== 'static' || fixedCB(s);
      if ((pos === 'fixed' && !fixedCB(s)) || (pos === 'absolute' && !isCB)) { p = p.parentElement; continue; }
      const ox = s.overflowX, oy = s.overflowY;
      if (ox !== 'visible' || oy !== 'visible') {
        const r = p.getBoundingClientRect(), l = r.left + p.clientLeft, t = r.top + p.clientTop;
        out.push({ el: p, s, cx: ox !== 'visible', cy: oy !== 'visible', sx: ox === 'auto' || ox === 'scroll', sy: oy === 'auto' || oy === 'scroll', l, t, r: l + p.clientWidth, b: t + p.clientHeight });
      }
      pos = s.position; p = p.parentElement;
    }
    if (!hit) chainCache.set(key, (hit = {})); hit[kind] = out;
    return out;
  };
  /** The part of a rectangle that is really on screen now (every clipping ancestor and the window). */
  const onScreen = (r, chain) => {
    let l = Math.max(r.left, 0), t = Math.max(r.top, 0), R = Math.min(r.right, innerWidth), b = Math.min(r.bottom, innerHeight);
    for (const c of chain) {
      if (c.cx) { l = Math.max(l, c.l); R = Math.min(R, c.r); }
      if (c.cy) { t = Math.max(t, c.t); b = Math.min(b, c.b); }
    }
    return { left: l, top: t, right: R, bottom: b, width: Math.max(0, R - l), height: Math.max(0, b - t) };
  };
  /** True when a non-scrolling clip hides the whole box (collapsed panels, zero-width wrappers...). */
  const hardHidden = (r, chain) => {
    let l = r.left, t = r.top, R = r.right, b = r.bottom, doX = true, doY = true;
    for (const c of chain) {
      if (doX && c.cx) { if (c.sx) doX = false; else { l = Math.max(l, c.l); R = Math.min(R, c.r); } }
      if (doY && c.cy) { if (c.sy) doY = false; else { t = Math.max(t, c.t); b = Math.min(b, c.b); } }
    }
    return R - l < 2 || b - t < 2;
  };

  // ---------------------------------------------------------------- text on the page
  const SKIP_TEXT = new Set(['script', 'style', 'noscript', 'template', 'option', 'title', 'textarea', 'desc']);
  const textItems = () => {
    const out = [], w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT), range = document.createRange();
    let n;
    while ((n = w.nextNode())) {
      if (!n.nodeValue || !n.nodeValue.trim()) continue;
      const p = n.parentElement;
      if (!p || SKIP_TEXT.has(p.localName) || !shown(p)) continue;
      if (p.closest('vite-error-overlay, [data-gate-ignore]')) continue;
      range.selectNodeContents(n);
      const rects = [...range.getClientRects()].filter((r) => r.width > 0.5 && r.height > 0.5);
      if (rects.length) out.push({ node: n, el: p, rects, text: norm(n.nodeValue) });
    }
    return out;
  };
  /** Does `c` (a clipping ancestor) draw "…" for this text? Only when the text is inline content of that block. */
  const inlineUpTo = (el, stop) => {
    for (let x = el; x && x !== stop; x = x.parentElement) { const d = cs(x).display; if (!/^(inline|contents)/.test(d)) return false; }
    return true;
  };

  // ---------------------------------------------------------------- 1. cut text and cut buttons
  /**
   * A line of text, or a button, whose box sticks out of an ancestor that hides overflow without scrolling.
   * Not counted: truncation with "…" (text-overflow: ellipsis) or line clamp, anything inside a scroll area
   * on that axis, screen-reader-only text, and boxes hidden completely (collapsed content is not "cut").
   * A scroll area does cut what sticks out above or to the left of where its scrolling starts (a header pulled up
   * by a negative margin, for example): no scrolling ever reaches it.
   */
  const cutOf = (rect, chain, textEl, fontSize) => {
    let l = rect.left, t = rect.top, R = rect.right, b = rect.bottom, doX = true, doY = true, worst = null;
    const tx = 3, ty = textEl ? Math.max(3, 0.2 * fontSize) : 3;
    const note = (side, px, c) => { if (!worst || px > worst.px) worst = { side, px: rnd(px), by: c.el }; };
    for (const c of chain) {
      if (doX && c.cx) {
        if (c.sx) {
          // A scroll box only scrolls right and down: what sticks out before its start can never be scrolled to.
          const o = c.l - c.el.scrollLeft;
          if (o - l >= tx) note('left-start', o - l, c);
          doX = false;
        } else {
          // "…", or a fade drawn on purpose (a mask on the box that cuts)
          const dots = textEl && (c.s.textOverflow !== 'clip' || /gradient/.test(c.s.maskImage || c.s.webkitMaskImage || '')) && inlineUpTo(textEl, c.el);
          if (R <= c.l + 1 || l >= c.r - 1) return dots ? { hidden: true, ok: true } : { hidden: true, by: c.el };
          if (!dots) { if (c.l - l >= tx) note('left', c.l - l, c); if (R - c.r >= tx) note('right', R - c.r, c); }
          l = Math.max(l, c.l); R = Math.min(R, c.r);
        }
      }
      if (doY && c.cy) {
        if (c.sy) {
          const o = c.t - c.el.scrollTop;
          if (o - t >= ty) note('top-start', o - t, c);
          doY = false;
        } else {
          const clamp = textEl && c.s.webkitLineClamp && c.s.webkitLineClamp !== 'none' && inlineUpTo(textEl, c.el);
          if (b <= c.t + 1 || t >= c.b - 1) return clamp ? { hidden: true, ok: true } : { hidden: true, by: c.el };
          if (!clamp) { if (c.t - t >= ty) note('top', c.t - t, c); if (b - c.b >= ty) note('bottom', b - c.b, c); }
          t = Math.max(t, c.t); b = Math.min(b, c.b);
        }
      }
    }
    return worst || { ok: true };
  };
  const BUTTONISH = 'button, [role=button], [role=tab], [role=link], [role=switch], a[href], input[type=button], input[type=submit], summary';
  G.cuts = () => {
    newPass();
    const found = [], cutButtons = [];
    for (const e of document.body.querySelectorAll(BUTTONISH)) {
      if (!shown(e) || srOnly(e) || e.closest('[data-gate-ignore]')) continue;
      const r = e.getBoundingClientRect(), res = cutOf(r, clips(e, false), null, 0);
      if (res.side) {
        cutButtons.push(e);
        found.push({ kind: 'cut', what: 'button', sig: sig(e), el: ref(e), text: norm(e.getAttribute('aria-label') || e.innerText).slice(0, 80), side: res.side, px: res.px, by: sig(res.by), byEl: ref(res.by), box: box(r) });
      }
    }
    for (const it of textItems()) {
      if (srOnly(it.el) || cutButtons.some((b) => b.contains(it.el))) continue;
      const chain = clips(it.el, true), fs = parseFloat(cs(it.el).fontSize) || 14;
      let worst = null, hiddenLines = 0, hiddenBy = null, okLines = 0;
      for (const r of it.rects) {
        const res = cutOf(r, chain, it.el, fs);
        if (res.hidden) { if (!res.ok) { hiddenLines++; hiddenBy = res.by; } }
        else if (res.side) { if (!worst || res.px > worst.px) worst = res; }
        else okLines++;
      }
      // Some lines shown and the rest swallowed by a fixed height, with no "…": the text ends without saying so.
      if (!worst && hiddenLines && okLines) worst = { side: 'lines', px: hiddenLines, by: hiddenBy };
      if (!worst) continue;
      const range = document.createRange(); range.selectNodeContents(it.node);
      found.push({ kind: 'cut', what: 'text', sig: sig(it.el), el: ref(it.el), text: it.text.slice(0, 80), side: worst.side, px: worst.px, by: sig(worst.by), byEl: ref(worst.by), box: box(range.getBoundingClientRect()) });
    }
    return found;
  };

  // ---------------------------------------------------------------- 2. the page scrolls sideways
  /**
   * The document, or an area that takes (almost) the whole page, has content wider than itself.
   * A wide table inside its own scroll box is not page-level and is not reported here.
   */
  G.hscroll = () => {
    newPass();
    const out = [], vw = document.documentElement.clientWidth;
    const main = [...document.querySelectorAll('main, [role=main]')].find(shown);
    const area = main ? main.getBoundingClientRect() : { width: innerWidth, height: innerHeight };
    const culprit = (root, edge) => {
      let best = null, bestR = edge + 1;
      for (const e of root.querySelectorAll('*')) {
        const r = e.getBoundingClientRect();
        if (r.width <= 0 || r.right <= bestR || !shown(e)) continue;
        if (hardHidden(r, clips(e, false).filter((c) => root.contains(c.el) && c.el !== root))) continue;
        best = e; bestR = r.right;
      }
      // the deepest element that reaches that far is the most useful to name
      if (best) for (let again = true; again;) { again = false; for (const c of best.children) { if (shown(c) && c.getBoundingClientRect().right >= bestR - 0.5) { best = c; again = true; break; } } }
      return best ? { el: best, over: rnd(bestR - edge) } : null;
    };
    const docW = Math.max(document.documentElement.scrollWidth, document.body.scrollWidth);
    if (docW > vw + 1) {
      const c = culprit(document.body, vw);
      out.push({ kind: 'hscroll', area: 'the page', content: docW, visible: vw, el: c ? ref(c.el) : null, text: c ? norm(c.el.innerText || c.el.getAttribute('aria-label')).slice(0, 60) : '', by: c ? sig(c.el) : 'html', box: { x: 0, y: 0, w: innerWidth, h: innerHeight } });
    }
    for (const e of document.body.querySelectorAll('*')) {
      if (e.scrollWidth <= e.clientWidth + 1) continue;
      const r = e.getBoundingClientRect();
      if (r.width * r.height < 0.9 * area.width * area.height) continue;
      const s = cs(e);
      if (s.overflowX === 'visible' || !shown(e)) continue;
      const edge = r.left + e.clientLeft + e.clientWidth, c = culprit(e, edge);
      if (!c && s.overflowX !== 'auto' && s.overflowX !== 'scroll') continue;   // hidden overflow with nothing visible sticking out
      out.push({ kind: 'hscroll', area: sig(e), content: e.scrollWidth, visible: e.clientWidth, el: c ? ref(c.el) : ref(e), text: c ? norm(c.el.innerText || c.el.getAttribute('aria-label')).slice(0, 60) : '', by: c ? sig(c.el) : sig(e), box: box(r) });
    }
    return out;
  };

  // ---------------------------------------------------------------- horizontal lines (dividers)
  const MIN_LINE = 80;
  const bgBehind = (e) => { for (let x = e; x && x.nodeType === 1; x = x.parentElement) { const c = cs(x).backgroundColor; if (alpha(c) > 0.5) return c; } return 'rgb(255, 255, 255)'; };
  const visibleColor = (c, e) => alpha(c) >= 0.04 && !(alpha(c) === 1 && c === bgBehind(e));
  const stuck = (e) => { for (let x = e; x && x.nodeType === 1 && x !== document.body; x = x.parentElement) { const p = cs(x).position; if (p === 'sticky' || p === 'fixed') return true; } return false; };
  /** Every horizontal line at least 80 px long that is on screen now: borders, 1-2 px boxes, ::before/::after lines, 1 px shadows. */
  const collectLines = () => {
    const L = [];
    const add = (el, kind, x1, x2, y, h, chain) => {
      if (x2 - x1 < MIN_LINE || h <= 0) return;
      const v = onScreen({ left: x1, right: x2, top: y, bottom: y + h }, chain);
      if (v.width < MIN_LINE || v.height < 0.4) return;
      L.push({ el, kind, x1, x2, vx1: v.left, vx2: v.right, y, h, stuck: stuck(el) });
    };
    for (const e of document.body.querySelectorAll('*')) {
      const r = e.getBoundingClientRect();
      if (r.width < MIN_LINE || r.bottom < -4 || r.top > innerHeight + 4) continue;
      if (!shown(e) || e.closest('[data-gate-ignore]')) continue;
      const s = cs(e), chain = clips(e, false);
      for (const [side, y0] of [['Top', r.top], ['Bottom', null]]) {
        const w = parseFloat(s['border' + side + 'Width']) || 0;
        if (w > 0 && !/none|hidden/.test(s['border' + side + 'Style']) && visibleColor(s['border' + side + 'Color'], e)) add(e, 'border-' + side.toLowerCase(), r.left, r.right, y0 === null ? r.bottom - w : y0, w, chain);
      }
      if (r.height <= 2.5 && visibleColor(s.backgroundColor, e.parentElement || e)) add(e, 'thin box', r.left, r.right, r.top, r.height, chain);
      if (s.boxShadow && s.boxShadow !== 'none') {
        // "color x y blur spread [inset]" entries; only sharp ones (blur 0) draw a line
        for (const part of s.boxShadow.split(/,(?![^(]*\))/)) {
          const m = part.match(/^\s*(.+?)\s+(-?[\d.]+)px\s+(-?[\d.]+)px\s+(-?[\d.]+)px\s+(-?[\d.]+)px(\s+inset)?\s*$/);
          if (!m || parseFloat(m[4]) !== 0 || !visibleColor(m[1], e)) continue;
          const x = parseFloat(m[2]), y = parseFloat(m[3]), sp = parseFloat(m[5]), inset = !!m[6];
          if (x !== 0) continue;
          if (y === 0 && sp > 0 && sp <= 2) {        // a ring
            if (inset) { add(e, 'ring', r.left, r.right, r.top, sp, chain); add(e, 'ring', r.left, r.right, r.bottom - sp, sp, chain); }
            else { add(e, 'ring', r.left, r.right, r.top - sp, sp, chain); add(e, 'ring', r.left, r.right, r.bottom, sp, chain); }
          } else if (sp === 0 && Math.abs(y) > 0 && Math.abs(y) <= 2) {   // a line shadow
            if (inset) add(e, 'shadow line', r.left, r.right, y > 0 ? r.top : r.bottom + y, Math.abs(y), chain);
            else add(e, 'shadow line', r.left, r.right, y > 0 ? r.bottom : r.top + y, Math.abs(y), chain);
          }
        }
      }
      if (s.position === 'static') continue;   // ::before/::after lines are placed against a positioned parent
      for (const ps of ['::before', '::after']) {
        const p = getComputedStyle(e, ps);
        if (p.content === 'none' || p.content === 'normal' || p.display === 'none' || p.position !== 'absolute' || p.visibility === 'hidden' || parseFloat(p.opacity) === 0) continue;
        const h = parseFloat(p.height), w = parseFloat(p.width);
        if (!(h > 0) || !(w >= MIN_LINE)) continue;
        const pl = r.left + e.clientLeft, pt = r.top + e.clientTop, pw = e.clientWidth, ph = e.clientHeight;
        const left = p.left !== 'auto' ? pl + parseFloat(p.left) : p.right !== 'auto' ? pl + pw - parseFloat(p.right) - w : pl;
        const top = p.top !== 'auto' ? pt + parseFloat(p.top) : p.bottom !== 'auto' ? pt + ph - parseFloat(p.bottom) - h : pt;
        const selfChain = clips(e, true);
        if (h <= 2.5 && visibleColor(p.backgroundColor, e)) add(e, ps + ' line', left, left + w, top, h, selfChain);
        const bt = parseFloat(p.borderTopWidth) || 0, bb = parseFloat(p.borderBottomWidth) || 0;
        if (bt > 0 && !/none|hidden/.test(p.borderTopStyle) && visibleColor(p.borderTopColor, e)) add(e, ps + ' border-top', left, left + w, top, bt, selfChain);
        if (bb > 0 && !/none|hidden/.test(p.borderBottomStyle) && visibleColor(p.borderBottomColor, e)) add(e, ps + ' border-bottom', left, left + w, top + h - bb, bb, selfChain);
      }
    }
    return L;
  };

  // ---------------------------------------------------------------- 3. two divider lines together
  /**
   * Two different horizontal lines, each at least 80 px on screen, 0 to 3 px apart (not on the same pixel row),
   * sharing at least 80% of the shorter one. On screen that reads as one thick or doubled line.
   */
  const layerOf = (e) => e.closest(OVERLAY);
  const scrollerOf = (e) => { for (let a = e.parentElement; a; a = a.parentElement) if (a.scrollHeight > a.clientHeight + 8 && /^(auto|scroll)$/.test(cs(a).overflowY)) return a; return null; };
  const doubleLines = (L, scrolled) => {
    const out = [], sorted = [...L].sort((a, b) => a.y - b.y);
    for (let i = 0; i < sorted.length; i++) {
      const a = sorted[i];
      for (let j = i + 1; j < sorted.length; j++) {
        const b = sorted[j];
        if (b.y - (a.y + a.h) > 3) break;
        if (b.y - a.y < 0.75 || a.el === b.el) continue;
        if (layerOf(a.el) !== layerOf(b.el)) continue;        // one in a window or menu, the other on the page behind it
        // Lines that move apart when the page scrolls (a sticky bar, or the frame around the scroll area, and a row
        // passing by) meet by chance. Only at the top of an unscrolled page is that how the screen really opens.
        if ((scrolled || a.y > innerHeight / 2) && (a.stuck !== b.stuck || scrollerOf(a.el) !== scrollerOf(b.el))) continue;
        const ov = Math.min(a.vx2, b.vx2) - Math.max(a.vx1, b.vx1);
        if (ov < MIN_LINE || ov < 0.8 * Math.min(a.vx2 - a.vx1, b.vx2 - b.vx1)) continue;
        out.push({ a, b, ov, gap: rnd(Math.max(0, b.y - (a.y + a.h))) });
      }
    }
    // one finding per pair of pixel rows (a table header split in cells would repeat it once per cell)
    const rows = new Map();
    for (const p of out) { const k = Math.round(p.a.y) + '/' + Math.round(p.b.y); const cur = rows.get(k); if (!cur) rows.set(k, { best: p, n: 1 }); else { cur.n++; if (p.ov > cur.best.ov) cur.best = p; } }
    return [...rows.values()].map(({ best: p, n }) => ({
      kind: 'double-line', a: sig(p.a.el) + ' (' + p.a.kind + ')', b: sig(p.b.el) + ' (' + p.b.kind + ')', gap: p.gap, len: Math.round(p.ov), segments: n,
      el: ref(p.a.el), el2: ref(p.b.el), pair: [p.a.el, p.b.el],
      box: { x: rnd(Math.max(p.a.vx1, p.b.vx1)), y: rnd(p.a.y - 8), w: rnd(p.ov), h: rnd(p.b.y + p.b.h - p.a.y + 16) },
    }));
  };

  // ---------------------------------------------------------------- 4. tab bars and headers: the line under them
  const mainRoot = () => [...document.querySelectorAll('main, [role=main]')].find(shown) || document.body;
  const TABBAR = 'nav[aria-label="primary-navigation"], nav[aria-label="secondary-navigation"], [role=tablist]';
  /** The page header blocks on screen: F0's resource header, and any h1 outside one. */
  const headerBlocks = () => {
    const root = mainRoot(), out = [];
    for (const e of root.querySelectorAll('.resource-header, h1')) {
      if (!shown(e) || e.closest(OVERLAY)) continue;
      if (e.localName === 'h1' && e.closest('.resource-header')) continue;
      if (hardHidden(e.getBoundingClientRect(), clips(e, false))) continue;
      out.push(e);
    }
    return out;
  };
  const headerTitle = (e) => {
    if (e.localName === 'h1') return norm(e.innerText);
    const h = e.querySelector('h1, h2, [role=heading]'); if (h) return norm(h.innerText);
    for (const x of e.querySelectorAll('*')) { if ([...x.childNodes].some((n) => n.nodeType === 3 && n.nodeValue.trim()) && parseFloat(cs(x).fontSize) >= 18) return norm(x.innerText); }
    return norm(e.innerText).slice(0, 60);
  };
  /**
   * The area a bar is expected to span: the nearest ancestor that is a real column (another tall box stands
   * beside it), or clips or scrolls sideways, or is a main / aside / dialog, or has a side border.
   */
  const paneOf = (bar) => {
    const minH = Math.max(2 * bar.getBoundingClientRect().height, 120);
    for (let a = bar; a.parentElement; a = a.parentElement) {
      const p = a.parentElement, ar = a.getBoundingClientRect();
      if (ar.height >= minH && /flex|grid/.test(cs(p).display)) {
        for (const sib of p.children) {
          if (sib === a || !shown(sib)) continue;
          const r = sib.getBoundingClientRect();
          if (r.height >= minH && r.width >= 40 && (r.right <= ar.left + 1 || r.left >= ar.right - 1) && Math.min(r.bottom, ar.bottom) - Math.max(r.top, ar.top) > minH / 2) return { el: a, l: ar.left, r: ar.right };
        }
      }
      if (p === document.body || p === document.documentElement) break;
      const s = cs(p);
      const sideBorder = (parseFloat(s.borderLeftWidth) > 0 && s.borderLeftStyle !== 'none' && alpha(s.borderLeftColor) >= 0.04) || (parseFloat(s.borderRightWidth) > 0 && s.borderRightStyle !== 'none' && alpha(s.borderRightColor) >= 0.04);
      if (s.overflowX !== 'visible' || /^(main|aside|dialog)$/.test(p.localName) || /^(dialog|main|complementary|tabpanel)$/.test(p.getAttribute('role') || '') || sideBorder) {
        const r = p.getBoundingClientRect(), l = r.left + p.clientLeft; return { el: p, l, r: l + p.clientWidth };
      }
    }
    return { el: document.body, l: 0, r: document.documentElement.clientWidth };
  };
  const lineUnder = (block, L, tol, itemBoxes) => {
    const r = block.getBoundingClientRect(); let best = null;
    for (const ln of L) {
      if (Math.abs(ln.y - r.bottom) > tol && Math.abs(ln.y + ln.h - r.bottom) > tol) continue;
      if (Math.min(ln.x2, r.right) - Math.max(ln.x1, r.left) < 30) continue;
      if (itemBoxes && itemBoxes.some((t) => ln.x1 >= t.left - 2 && ln.x2 <= t.right + 2)) continue;   // the mark under the active tab
      if (!best || ln.x2 - ln.x1 > best.x2 - best.x1) best = ln;
    }
    return best;
  };
  /** A tab bar or page header whose bottom line does not reach both edges of its area (2 px tolerance). */
  const shortLines = (L, done) => {
    const out = [];
    const judge = (owner, what, label, ln) => {
      const judged = done.lines || (done.lines = new Set());   // lines already judged; a bar may draw its own line
      if (!ln || judged.has(ln.el)) return;
      const pane = paneOf(owner), left = rnd(ln.x1 - pane.l), right = rnd(pane.r - ln.x2);
      judged.add(ln.el);
      if (left <= 2 && right <= 2) return;
      out.push({ kind: 'short-line', what, text: label.slice(0, 80), left: Math.max(0, left), right: Math.max(0, right), line: Math.round(ln.x2 - ln.x1), area: Math.round(pane.r - pane.l), pane: sig(pane.el), by: sig(ln.el) + ' (' + ln.kind + ')', el: ref(ln.el), box: { x: rnd(pane.l), y: rnd(ln.y - 40), w: rnd(pane.r - pane.l), h: 60 } });
    };
    for (const bar of document.querySelectorAll(TABBAR)) {
      if (done.has(bar) || !shown(bar) || bar.closest(OVERLAY)) continue;
      const r = bar.getBoundingClientRect();
      if (r.width < 100 || r.bottom < 0 || r.bottom > innerHeight) continue;
      done.add(bar);
      const items = [...bar.querySelectorAll('[role=tab], li, a, button')].filter(shown);
      judge(bar, 'tab bar', items.filter((x) => !items.some((y) => y !== x && y.contains(x))).map((x) => norm(x.innerText)).filter(Boolean).join(' | '), lineUnder(bar, L, 4, items.map((x) => x.getBoundingClientRect())));
    }
    for (const head of headerBlocks()) {
      if (done.has(head)) continue;
      const r = head.getBoundingClientRect();
      if (r.bottom < 0 || r.bottom > innerHeight) continue;
      done.add(head);
      const pane = paneOf(head);
      for (let b = head; b && b !== pane.el; b = b.parentElement) {
        if (b.getBoundingClientRect().height > 240) break;
        const ln = lineUnder(b, L, 3, null);
        if (ln) { judge(b, 'page header', headerTitle(head), ln); break; }
      }
    }
    return out;
  };

  // ---------------------------------------------------------------- 5. text drawn over text
  /**
   * Two different pieces of text whose letters share the same pixels. Each line of text is reduced to its
   * core (the band where the letter bodies are); the cores must share at least 4 x 2 px, and neither text may
   * be covered at that point by something with a solid background (then one is hidden, not overlapped).
   */
  const coveredAt = (el, stack) => {
    let i = stack.indexOf(el);
    for (let a = el.parentElement; i < 0 && a; a = a.parentElement) i = stack.indexOf(a);
    if (i < 0) return true;
    for (let k = 0; k < i; k++) { const s = cs(stack[k]); if (alpha(s.backgroundColor) >= 0.6 || s.backgroundImage !== 'none') return true; }
    return false;
  };
  const overlaps = (scrolled, seen) => {
    const cores = [];
    for (const it of textItems()) {
      const first = it.rects[0], last = it.rects[it.rects.length - 1];
      if (last.bottom < 0 || first.top > innerHeight) continue;
      if (srOnly(it.el)) continue;
      const chain = clips(it.el, true);
      for (const r of it.rects) {
        const v = onScreen(r, chain);
        if (v.width < 4 || v.height < 4) continue;
        const c = { l: v.left + 1, r: v.right - 1, t: Math.max(v.top, r.top + 0.28 * r.height), b: Math.min(v.bottom, r.bottom - 0.22 * r.height), it };
        if (c.r - c.l >= 3 && c.b - c.t >= 2) cores.push(c);
      }
    }
    cores.sort((a, b) => a.t - b.t);
    const out = [];
    for (let i = 0; i < cores.length; i++) {
      const a = cores[i];
      for (let j = i + 1; j < cores.length && cores[j].t < a.b; j++) {
        const b = cores[j];
        if (a.it.node === b.it.node) continue;
        const ix = Math.min(a.r, b.r) - Math.max(a.l, b.l), iy = Math.min(a.b, b.b) - Math.max(a.t, b.t);
        if (ix < 4 || iy < 2) continue;
        const key = a.it.node, pairSeen = seen.get(key) || seen.set(key, new Set()).get(key);
        if (pairSeen.has(b.it.node) || (seen.get(b.it.node) || new Set()).has(a.it.node)) continue;
        if (scrolled && stuck(a.it.el) !== stuck(b.it.el)) continue;
        if (alpha(cs(a.it.el).color) < 0.1 || alpha(cs(b.it.el).color) < 0.1) continue;
        const x = Math.max(a.l, b.l) + ix / 2, y = Math.max(a.t, b.t) + iy / 2, stack = document.elementsFromPoint(x, y);
        if (coveredAt(a.it.el, stack) || coveredAt(b.it.el, stack)) continue;
        pairSeen.add(b.it.node);
        out.push({ kind: 'overlap', text: a.it.text.slice(0, 60), text2: b.it.text.slice(0, 60), w: Math.round(ix), h: Math.round(iy), el: ref(a.it.el), el2: ref(b.it.el), by: sig(a.it.el) + ' / ' + sig(b.it.el),
          box: { x: rnd(Math.min(a.l, b.l)), y: rnd(Math.min(a.t, b.t) - 6), w: rnd(Math.max(a.r, b.r) - Math.min(a.l, b.l)), h: rnd(Math.max(a.b, b.b) - Math.min(a.t, b.t) + 12) } });
      }
    }
    return out;
  };

  // ---------------------------------------------------------------- 6. titles and page headers
  /**
   * Titles are h1, h2 (and role=heading up to level 2) plus the title of F0's resource header, inside the page's
   * main area and outside dialogs. The same title text twice, or more than one page header, is reported.
   */
  G.titles = () => {
    newPass();
    const root = mainRoot(), out = [], titles = [];
    const usable = (e) => shown(e) && !e.closest(OVERLAY) && !srOnly(e) && !hardHidden(e.getBoundingClientRect(), clips(e, false));
    for (const e of root.querySelectorAll('h1, h2, [role=heading]')) {
      if (e.getAttribute('role') === 'heading' && !/^h[12]$/.test(e.localName) && parseInt(e.getAttribute('aria-level') || '2', 10) > 2) continue;
      if (usable(e)) titles.push({ el: e, text: norm(e.innerText) });
    }
    const heads = headerBlocks();
    for (const h of heads) if (h.localName !== 'h1' && !h.querySelector('h1, h2, [role=heading]')) titles.push({ el: h, text: headerTitle(h) });
    const groups = new Map();
    for (const t of titles) { if ((t.text.match(/\p{L}/gu) || []).length < 3) continue; const k = t.text.toLowerCase(); (groups.get(k) || groups.set(k, []).get(k)).push(t); }
    for (const list of groups.values()) {
      const distinct = list.filter((t) => !list.some((o) => o !== t && o.el.contains(t.el)));
      if (distinct.length > 1) out.push({ kind: 'dup-title', text: distinct[0].text.slice(0, 80), times: distinct.length, where: distinct.map((t) => sig(t.el)), el: ref(distinct[1].el), el2: ref(distinct[0].el), box: box(distinct[1].el.getBoundingClientRect()) });
    }
    if (heads.length > 1) out.push({ kind: 'multi-header', text: heads.map(headerTitle).map((t) => t.slice(0, 40)).join(' | '), times: heads.length, where: heads.map(sig), el: ref(heads[1]), el2: ref(heads[0]), box: box(heads[1].getBoundingClientRect()) });
    const crumbs = [...root.querySelectorAll('nav[aria-label="breadcrumb" i]')].filter(usable);
    if (crumbs.length > 1) out.push({ kind: 'multi-header', text: crumbs.map((c) => norm(c.innerText).slice(0, 40)).join(' | '), times: crumbs.length, where: crumbs.map(sig).map((s) => s + ' (breadcrumb)'), el: ref(crumbs[1]), el2: ref(crumbs[0]), box: box(crumbs[1].getBoundingClientRect()) });
    return out;
  };

  // ---------------------------------------------------------------- 7. counters in menus
  /**
   * A menu item that shows a number beside its label ("Reports 5", "Projects 1"). The design lead's rule:
   * menus never carry counters. Menus are nav / role=navigation areas on screen, except tab bars, breadcrumbs
   * and pagination. The number must be its own piece of text (a badge or a separate span), made only of digits
   * ("12", "99+"), and come after the label; numbers inside the label ("Round 11"), step numbers before it
   * ("1 Your company") and keyboard shortcuts (<kbd>) do not count.
   */
  const COUNT = /^\d{1,5}\+?$/;
  G.menuCounters = () => {
    newPass();
    const out = [], seen = new Set();
    const ITEM = 'a, button, [role=link], [role=menuitem], [role=treeitem], [role=button]';
    for (const nav of document.querySelectorAll('nav, [role=navigation], [role=menubar]')) {
      if (!shown(nav) || nav.closest(OVERLAY) || nav.closest('[data-gate-ignore]') || nav.matches(TABBAR) || nav.querySelector('[role=tab]')) continue;
      const name = nav.getAttribute('aria-label') || '';
      if (/breadcrumb|pagination|pager/i.test(name) || /breadcrumb|pagination/i.test(clsOf(nav))) continue;
      const items = [...nav.querySelectorAll(ITEM)];
      for (const it of items) {
        if (seen.has(it) || items.some((o) => o !== it && o.contains(it))) continue;
        seen.add(it);
        if (!shown(it) || hardHidden(it.getBoundingClientRect(), clips(it, false))) continue;
        const parts = [], w = document.createTreeWalker(it, NodeFilter.SHOW_TEXT);
        for (let n; (n = w.nextNode());) {
          const p = n.parentElement, t = norm(n.nodeValue);
          if (!t || !p || !shown(p) || srOnly(p) || p.closest('kbd')) continue;
          if (hardHidden(p.getBoundingClientRect(), clips(p, false))) continue;
          parts.push({ el: p, t });
        }
        // the count comes after the label ("Reports 5"); a number before it is a step number ("1 Your company")
        const first = parts.findIndex((x) => /\p{L}/u.test(x.t));
        const num = first < 0 ? null : parts.slice(first + 1).find((x) => COUNT.test(x.t));
        const label = parts.filter((x) => x !== num && /\p{L}/u.test(x.t)).map((x) => x.t).join(' ');
        if (!num || !label || parts.some((x) => x !== num && x.el === num.el)) continue;
        out.push({ kind: 'menu-counter', menu: name || sig(nav), text: label.slice(0, 80), count: num.t, sig: sig(num.el), el: ref(it), el2: ref(num.el), box: box(it.getBoundingClientRect()) });
      }
    }
    return out;
  };

  // ---------------------------------------------------------------- the whole "not broken" pass
  const pageScroller = () => {
    let best = null, area = 0;
    for (const e of document.body.querySelectorAll('*')) {
      if (e.scrollHeight <= e.clientHeight + 8 || e.clientHeight < 200) continue;
      const oy = cs(e).overflowY;
      if ((oy !== 'auto' && oy !== 'scroll') || !shown(e)) continue;
      const a = e.clientWidth * e.clientHeight; if (a > area) { best = e; area = a; }
    }
    const de = document.scrollingElement;
    if (de && de.scrollHeight > innerHeight + 8 && innerWidth * innerHeight > area) best = de;
    return best;
  };
  /**
   * Checks that need to see the screen as it is drawn (overlapping text, double lines, short lines) run once
   * per screenful: the page's main scroll area is moved down in steps of 85% of its height, up to `maxSteps`.
   */
  G.notBroken = async (maxSteps = 8) => {
    const all = [...G.hscroll(), ...G.cuts(), ...G.titles(), ...G.menuCounters(), ...(G.repeated ? G.repeated() : [])], here = new Set();
    const sc = (G._scroller = pageScroller()), seenPairs = new Map(), doneBars = new Set(), seenDouble = new Set();
    const max = sc ? sc.scrollHeight - sc.clientHeight : 0, step = sc ? Math.max(200, Math.floor(sc.clientHeight * 0.85)) : 0;
    let passes = 0;
    for (let k = 0; k < maxSteps; k++) {
      const top = Math.min(k * step, max);
      if (sc) { sc.scrollTop = top; await raf2(); }
      newPass(); passes++;
      const L = collectLines();
      for (const d of doubleLines(L, top > 0)) {
        const [a, b] = d.pair; delete d.pair;
        const had = seenDouble.has(a) && seenDouble.has(b); seenDouble.add(a); seenDouble.add(b);
        if (!had) all.push(Object.assign(d, { at: top }));
      }
      for (const f of shortLines(L, doneBars)) all.push(Object.assign(f, { at: top }));
      for (const f of overlaps(top > 0, seenPairs)) all.push(Object.assign(f, { at: top }));
      for (const f of G.repeatedHere ? G.repeatedHere() : []) { const k = f.kind + '|' + (f.sig || '') + '|' + (f.by || ''); if (!here.has(k)) { here.add(k); all.push(Object.assign(f, { at: top })); } }
      if (!sc || top >= max) break;
    }
    if (sc) { sc.scrollTop = 0; await raf2(); }
    return { findings: all, passes, scroller: sc ? sig(sc) : null, covered: sc ? Math.min(1, (Math.min((passes - 1) * step, max) + sc.clientHeight) / sc.scrollHeight) : 1 };
  };

  // ---------------------------------------------------------------- inventory (nothing lost)
  const accName = (e) => {
    const by = (e.getAttribute('aria-labelledby') || '').split(/\s+/).filter(Boolean).map((id) => { const x = document.getElementById(id); return x ? x.innerText : ''; }).join(' ');
    return norm(e.getAttribute('aria-label')) || norm(by) || norm(e.innerText) || norm(e.getAttribute('title')) || norm(e.value) || norm([...e.querySelectorAll('img[alt], svg[aria-label]')].map((x) => x.getAttribute('alt') || x.getAttribute('aria-label')).join(' '));
  };
  /**
   * What a person can see and use on this screen as it opens: headings, tab labels, navigation, buttons, column headers.
   * With all=true, the same pieces wherever they are in the page, seen or not (inside a folded menu, a closed section).
   */
  G.inventory = (all = false) => {
    newPass();
    const seenOn = all ? (e) => !e.closest(OVERLAY) : (e) => shown(e) && !e.closest(OVERLAY) && !hardHidden(e.getBoundingClientRect(), clips(e, false));
    const inv = { headings: [], tabs: [], navigation: [], buttons: [], columns: [] };
    for (const e of document.querySelectorAll('h1, h2, h3, h4, h5, h6, [role=heading]')) if (seenOn(e)) inv.headings.push(norm(e.innerText));
    for (const h of headerBlocks()) if (h.localName !== 'h1') inv.headings.push(headerTitle(h));
    const tabEls = new Set();
    for (const bar of document.querySelectorAll(TABBAR)) {
      const items = [...bar.querySelectorAll('[role=tab]')]; const list = items.length ? items : [...bar.querySelectorAll('li')];
      for (const e of list) { tabEls.add(e); for (const d of e.querySelectorAll('*')) tabEls.add(d); if (seenOn(e)) inv.tabs.push(accName(e)); }
    }
    for (const e of document.querySelectorAll('[role=tab]')) if (!tabEls.has(e) && seenOn(e)) { tabEls.add(e); inv.tabs.push(accName(e)); }
    const navEls = new Set();
    for (const nav of document.querySelectorAll('nav, [role=navigation]')) {
      for (const e of nav.querySelectorAll('a, button, [role=link], [role=menuitem], [role=button]')) {
        if (tabEls.has(e) || navEls.has(e)) continue; navEls.add(e);
        if ([...navEls].some((o) => o !== e && o.contains(e))) continue;
        if (seenOn(e)) inv.navigation.push(accName(e));
      }
    }
    for (const e of document.querySelectorAll('button, [role=button], [role=switch], [role=menuitem], input[type=button], input[type=submit], summary')) {
      if (tabEls.has(e) || navEls.has(e) || e.closest('nav, [role=navigation]')) continue;
      const outer = e.parentElement && e.parentElement.closest('button, [role=button]');
      if (outer && !tabEls.has(outer) && accName(outer) === accName(e)) continue;
      if (seenOn(e)) inv.buttons.push(accName(e));
    }
    for (const e of document.querySelectorAll('th, [role=columnheader]')) if (seenOn(e)) inv.columns.push(accName(e));
    for (const k in inv) inv[k] = inv[k].filter(Boolean);
    return inv;
  };

  // ---------------------------------------------------------------- clickable rows and cards
  /**
   * Row- or card-sized things (at least 120 x 28 px) that show the hand cursor. Only the outermost element that
   * sets the cursor counts. At most `perKind` of each kind (same tag and classes) are tried.
   */
  G.clickables = (perKind = 2, cap = 40) => {
    newPass();
    const out = [], kinds = new Map();
    for (const e of document.body.querySelectorAll('*')) {
      const r = e.getBoundingClientRect();
      if (r.width < 120 || r.height < 28) continue;
      if (cs(e).cursor !== 'pointer' || (e.parentElement && cs(e.parentElement).cursor === 'pointer')) continue;
      if (!shown(e) || e.closest(OVERLAY) || e.closest('[data-gate-ignore]') || hardHidden(r, clips(e, false))) continue;
      if (e.disabled || e.getAttribute('aria-disabled') === 'true') continue;
      // already in its "chosen" state: hover often changes nothing there, by design
      const chosen = (x) => /^(true|page|step|location)$/.test(x.getAttribute('aria-selected') || '') || /^(true|page|step|location)$/.test(x.getAttribute('aria-current') || '') || x.getAttribute('aria-pressed') === 'true' || x.getAttribute('aria-checked') === 'true' || /^(active|on|checked|open)$/.test(x.getAttribute('data-state') || '') || !!x.querySelector(':scope > input:checked, :scope input[type=radio]:checked, :scope input[type=checkbox]:checked');
      if (chosen(e)) continue;
      const k = sig(e), n = kinds.get(k) || 0; kinds.set(k, n + 1);
      if (n >= perKind || out.length >= cap) continue;
      out.push({ el: ref(e), sig: k, text: accName(e).slice(0, 80), w: Math.round(r.width), h: Math.round(r.height) });
    }
    return { candidates: out, kinds: [...kinds].map(([k, n]) => ({ sig: k, n })) };
  };
  const LOOK = ['backgroundColor', 'backgroundImage', 'color', 'borderTopColor', 'borderRightColor', 'borderBottomColor', 'borderLeftColor', 'borderTopWidth', 'borderBottomWidth', 'boxShadow', 'outlineColor', 'outlineStyle', 'outlineWidth', 'opacity', 'textDecorationLine', 'textDecorationColor', 'transform', 'filter', 'visibility', 'display', 'fill', 'stroke', 'fontWeight'];
  const lookOf = (e) => {
    const parts = [];
    const one = (x, tag) => { const s = getComputedStyle(x); parts.push(tag + '|' + LOOK.map((p) => s[p]).join('|')); for (const ps of ['::before', '::after']) { const q = getComputedStyle(x, ps); if (q.content !== 'none' && q.content !== 'normal') parts.push(tag + ps + '|' + q.backgroundColor + '|' + q.opacity + '|' + q.display + '|' + q.borderTopColor + '|' + q.boxShadow + '|' + q.visibility); } };
    one(e, 'self');
    let i = 0; for (const d of e.querySelectorAll('*')) { if (i++ >= 120) break; one(d, 'd' + i); }
    let a = e.parentElement; for (let k = 1; a && k <= 3 && a !== document.body; a = a.parentElement, k++) one(a, 'a' + k);
    return parts;
  };
  /** Scrolls the element into view and returns a point on it that the mouse can really reach. */
  G.hoverPoint = async (i) => {
    const e = els[i]; e.scrollIntoView({ block: 'center', inline: 'nearest' }); await raf2();
    const r = e.getBoundingClientRect();
    for (const [fx, fy] of [[0.5, 0.5], [0.25, 0.5], [0.75, 0.5], [0.5, 0.25], [0.5, 0.75], [0.1, 0.5], [0.9, 0.5]]) {
      const x = r.left + r.width * fx, y = r.top + r.height * fy;
      if (x < 1 || y < 1 || x > innerWidth - 1 || y > innerHeight - 1) continue;
      const hit = document.elementFromPoint(x, y);
      if (hit && e.contains(hit)) return { x, y, box: box(r) };
    }
    return null;
  };
  G.lookBefore = (i) => { els[i].__gateLook = lookOf(els[i]); return els[i].__gateLook.length; };
  G.lookChanged = async (i) => {
    await raf2();
    const before = els[i].__gateLook || [], after = lookOf(els[i]);
    if (before.length !== after.length) return ['children changed'];
    const diff = []; for (let k = 0; k < before.length; k++) if (before[k] !== after[k]) diff.push(after[k].split('|')[0]);
    return diff;
  };

  // ---------------------------------------------------------------- page state, links, screenshots
  G.state = () => {
    const root = document.getElementById('root') || document.body;
    const ov = document.querySelector('vite-error-overlay');
    return { path: location.pathname + location.search, text: norm(root.innerText).length, elements: root.querySelectorAll('*').length, overlay: !!ov, overlayText: ov ? norm((ov.shadowRoot || ov).textContent).slice(0, 400) : '', title: document.title };
  };
  G.links = () => [...new Set([...document.querySelectorAll('a[href]')].map((a) => a.getAttribute('href')).filter((h) => h && h.startsWith('/') && !h.startsWith('//')))];
  /** Resolves when the fonts are in and the DOM has been still for `quiet` ms (or after `max` ms). */
  G.settle = (quiet = 700, max = 10000) => new Promise((resolve) => {
    const t0 = performance.now(); let last = performance.now();
    const mo = new MutationObserver(() => { last = performance.now(); });
    mo.observe(document.documentElement, { subtree: true, childList: true, attributes: true, characterData: true });
    const tick = () => {
      const now = performance.now();
      if (now - last >= quiet || now - t0 >= max) { mo.disconnect(); resolve({ ms: Math.round(now - t0), still: now - last >= quiet }); }
      else setTimeout(tick, 50);
    };
    (document.fonts && document.fonts.ready ? document.fonts.ready : Promise.resolve()).then(() => { last = performance.now(); tick(); });
  });
  /**
   * Prepares a screenshot of a finding and returns the area to capture (window coordinates).
   * With `box` and `at` it goes back to the scroll position where the finding was seen and frames that area;
   * otherwise it scrolls the elements into view and outlines them.
   */
  G.mark = async (spec) => {
    G.unmark();
    const frame = (l, t, w, h, dashed) => {
      const m = document.createElement('div'); m.setAttribute('data-gate-mark', '');
      m.style.cssText = `position:fixed;z-index:2147483647;pointer-events:none;left:${l - 2}px;top:${t - 2}px;width:${w + 4}px;height:${h + 4}px;outline:2px ${dashed ? 'dashed' : 'solid'} #e6007e;`;
      document.documentElement.appendChild(m);
    };
    let l = Infinity, t = Infinity, r = -Infinity, b = -Infinity;
    if (spec.box && spec.at !== undefined && spec.at !== null) {
      if (G._scroller && G._scroller.isConnected) { G._scroller.scrollTop = spec.at; await raf2(); }
      frame(spec.box.x, spec.box.y, spec.box.w, spec.box.h, false);
      l = spec.box.x; t = spec.box.y; r = l + spec.box.w; b = t + spec.box.h;
    } else {
      const list = (spec.ids || []).filter((i) => i !== null && i !== undefined && els[i] && els[i].isConnected).map((i) => els[i]);
      if (list[0]) { list[0].scrollIntoView({ block: 'center', inline: 'nearest' }); await raf2(); }
      list.forEach((e, k) => {
        const q = e.getBoundingClientRect(); if (!(q.width > 0 || q.height > 0)) return;
        frame(q.left, q.top, q.width, q.height, k > 0);
        l = Math.min(l, q.left); t = Math.min(t, q.top); r = Math.max(r, q.right); b = Math.max(b, q.bottom);
      });
    }
    if (!isFinite(l)) return null;
    const pad = 48, x = Math.max(0, l - pad), y = Math.max(0, t - pad);
    const w = Math.min(innerWidth, r + pad) - x, h = Math.min(innerHeight, b + pad) - y;
    return w > 4 && h > 4 ? { x, y, width: w, height: h } : null;
  };
  G.unmark = () => { for (const m of document.querySelectorAll('[data-gate-mark]')) m.remove(); };
  G._h = { ref, norm, sig, rnd, box, alpha, cs, shown, srOnly, clips, onScreen, hardHidden, paneOf, mainRoot, newPass, accName, headerBlocks };   // for repeated.js
})();
