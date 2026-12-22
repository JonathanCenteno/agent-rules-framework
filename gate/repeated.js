// Detectors for the mistakes the design lead kept correcting, and the finder of things to open.
// Loaded after page.js, in the same page. It only measures: pass or fail is decided in Python.
// Where possible it asks React who drew an element (dev builds keep the source file), so a rule can tell
// "our own code in src/" from "a piece of F0" without guessing from class names.
(() => {
  const G = window.__gate;
  if (!G || G.repeated) return;
  const { ref, norm, sig, rnd, box, alpha, cs, shown, srOnly, clips, onScreen, hardHidden, paneOf, mainRoot, newPass, accName, headerBlocks } = G._h;

  // ---------------------------------------------------------------- who drew it
  const fiberOf = (e) => { const k = Object.keys(e).find((x) => x.startsWith('__reactFiber$')); return k ? e[k] : null; };
  const nameOf = (f) => { const t = f && f.type; if (!t || typeof t === 'string') return ''; return t.displayName || t.name || (t.render && (t.render.displayName || t.render.name)) || (t.type && (t.type.displayName || t.type.name)) || ''; };
  /** "src/pages/x.tsx" when our code wrote this piece, '' when F0 did (its package carries no source notes). */
  const fileOf = (f) => { const s = f && f._debugSource && f._debugSource.fileName; const i = s ? s.lastIndexOf('/src/') : -1; return i < 0 ? '' : s.slice(i + 1); };
  const whereOf = (f) => fileOf(f) + (f && f._debugSource ? ':' + f._debugSource.lineNumber + ':' + f._debugSource.columnNumber : '');
  const hostOf = (f) => { for (let x = f; x;) { if (x.stateNode instanceof HTMLElement) return x.stateNode; x = x.child; } return null; };
  const ownFile = (f) => { for (let x = f; x; x = x.return) { const n = fileOf(x); if (n) return n; } return ''; };
  const below = (e, name) => { const go = (f) => { for (; f; f = f.sibling) { if (nameOf(f) === name || (f.child && go(f.child))) return true; } return false; }; const f = fiberOf(e); return !!(f && f.child && go(f.child)); };

  const DIALOG = '[role=dialog], [role=alertdialog], dialog[open]';
  const POPPER = '[role=tooltip], [role=menu], [role=listbox], [data-radix-popper-content-wrapper], vite-error-overlay';
  const usable = (e) => shown(e) && !srOnly(e) && !e.closest('[data-gate-ignore], [inert]') && !hardHidden(e.getBoundingClientRect(), clips(e, false));
  /** The dialog on top, if one is open: what is behind it does not count. */
  const topDialog = () => { const l = [...document.querySelectorAll(DIALOG)].filter((d) => shown(d) && d.getBoundingClientRect().width > 200); return l.length ? l[l.length - 1] : null; };
  const inScope = (e, dlg) => (dlg ? dlg.contains(e) : !e.closest(DIALOG)) && !e.closest(POPPER);

  // ---------------------------------------------------------------- 1. more than one main action
  const hsl = (c) => {
    const m = (c || '').match(/^rgba?\(([^)]+)\)/); if (!m) return null;
    const [r, g, b] = m[1].split(/[\s,/]+/).map((x) => parseFloat(x) / 255), mx = Math.max(r, g, b), mn = Math.min(r, g, b), d = mx - mn, l = (mx + mn) / 2;
    if (!d) return { h: 0, s: 0, l };
    const h = mx === r ? ((g - b) / d + 6) % 6 : mx === g ? (b - r) / d + 2 : (r - g) / d + 4;
    return { h: h * 60, s: d / (1 - Math.abs(2 * l - 1)), l };
  };
  /** F0's accent red, the fill of F0Button's default variant (348 80% 50%, darker when pressed). */
  const isMainRed = (c) => { if (alpha(c) < 0.9) return false; const x = hsl(c); return !!x && x.h >= 343 && x.h <= 353 && x.s >= 0.65 && x.l >= 0.3 && x.l <= 0.6; };
  /** A small icon button built into a design-system field: round, in the same small box as the field. It never counts. */
  const isFieldIcon = (e) => {
    const r = e.getBoundingClientRect();
    if (r.width > 48 || Math.abs(r.width - r.height) > 4) return false;
    for (let b = e.parentElement; b && b.offsetHeight < 320; b = b.parentElement) if (b.querySelector('textarea, [contenteditable]')) return true;
    return false;
  };
  /**
   * A red button that comes inside an F0 piece (a Data Collection's own «New», a card's action): it may live beside the
   * screen's main step. The nearest thing our code wrote is that piece, not the button.
   * A page header is not one of them: its action is the main step of the page.
   */
  const builtIn = (e) => {
    let f = fiberOf(e);
    while (f && !fileOf(f)) f = f.return;
    if (!f || typeof f.type === 'string') return false;
    const h = hostOf(f);
    if (!h || h === e || !h.contains(e) || norm(h.innerText) === norm(e.innerText)) return false;
    return !headerBlocks().some((b) => b.contains(e));
  };
  /** F0's black button (variant "primary"): near black, light letters, with words on it. */
  const isMainBlack = (e) => {
    const c = hsl(cs(e).backgroundColor), t = hsl(cs(e).color);
    return alpha(cs(e).backgroundColor) >= 0.8 && !!c && c.l <= 0.25 && !!t && t.l >= 0.8;
  };
  /** The main step is black and there is no red anywhere on screen, seen or a scroll away: nobody says what comes next. */
  const noMain = () => {
    const dlg = topDialog(), all = [...document.querySelectorAll('button, a[href], [role=button]')].filter((e) => inScope(e, dlg) && !e.closest('nav, [role=navigation], .f0-action-bar') && usable(e));
    if (all.some((e) => isMainRed(cs(e).backgroundColor) && !isFieldIcon(e)) || (dlg && [...document.querySelectorAll('button')].some((e) => isMainRed(cs(e).backgroundColor) && dlg.contains(e)))) return [];
    const black = all.filter((e) => { const r = e.getBoundingClientRect(); return r.height >= 24 && r.width > 48 && isMainBlack(e) && !/^(true|false)$/.test(e.getAttribute('aria-pressed') || '') && !/^(tab|radio|switch|checkbox)$/.test(e.getAttribute('role') || ''); });
    if (!black.length) return [];
    return [{ kind: 'no-main', text: accName(black[0]).slice(0, 40), times: black.length, dialog: !!dlg, file: ownFile(fiberOf(black[0])), el: ref(black[0]) }];
  };
  const mainActions = () => {
    const dlg = topDialog(), hits = [];
    for (const e of document.querySelectorAll('button, a[href], [role=button]')) {
      if (!inScope(e, dlg) || e.disabled || e.getAttribute('aria-disabled') === 'true' || e.closest('nav, [role=navigation]')) continue;
      if (!isMainRed(cs(e).backgroundColor) || !usable(e) || isFieldIcon(e) || builtIn(e)) continue;
      const r = e.getBoundingClientRect(), v = onScreen(r, clips(e, false));
      if (r.height < 20 || r.width < 20 || v.width * v.height < 0.6 * r.width * r.height) continue;
      hits.push({ e, r, text: accName(e) });
    }
    // a split button (the action and its arrow, glued together) is one action
    const one = hits.filter((b) => !hits.some((a) => a !== b && Math.abs(a.r.top - b.r.top) < 2 && b.r.left - a.r.right >= -1 && b.r.left - a.r.right <= 2));
    if (one.length < 2) return [];
    return [{ kind: 'many-main', times: one.length, labels: one.map((x) => x.text.slice(0, 40)), text: one.map((x) => x.text.slice(0, 40)).join(' | '), dialog: !!dlg, el: ref(one[0].e), el2: ref(one[1].e) }];
  };

  // ---------------------------------------------------------------- collections on screen
  /**
   * True when this collection is an item of an F0AnalyticsDashboard. F0's types say such an item must not carry
   * its own filters or presets: the dashboard carries them for every item (DashboardCollectionItem.createSource,
   * f0.d.ts). Both signs must agree, so a collection of our own is never taken for one:
   * - React: a few levels up, F0's CollectionItem holds `item` with type "collection" and its createSource
   *   (the props of F0's public DashboardCollectionItem; F0's component names are minified, its props are not);
   * - the page: the table sits in a dashboard card (`[data-card-id]`) inside a dashboard row (`[data-dashboard-row]`),
   *   what F0's DashboardGrid draws (F0 16.39 and 18.27).
   */
  const inDashboard = (f, host) => {
    let item = false;
    for (let x = f.return, i = 0; x && i < 8 && !item; x = x.return, i++) {
      const it = x.memoizedProps && x.memoizedProps.item;
      item = !!it && it.type === 'collection' && typeof it.createSource === 'function';
    }
    const card = host.closest('[data-card-id]');
    return item && !!card && !!card.closest('[data-dashboard-row]');
  };
  /** Every F0 Data Collection drawn now: its source and the element it starts at. */
  const collections = () => {
    const out = [], seen = new Set();
    const rootEl = [...document.querySelectorAll('#root, body > *')].find((e) => Object.keys(e).some((k) => k.startsWith('__reactContainer$')));
    if (!rootEl) return out;
    const stack = [rootEl[Object.keys(rootEl).find((k) => k.startsWith('__reactContainer$'))]];
    // the container may hold the tree that was drawn before the current one
    if (stack[0] && stack[0].stateNode && stack[0].stateNode.current) stack[0] = stack[0].stateNode.current;
    while (stack.length) {
      const f = stack.pop(); if (!f) continue;
      if (f.sibling) stack.push(f.sibling);
      const p = f.memoizedProps;
      if (p && p.source && p.source.dataAdapter && Array.isArray(p.visualizations)) {
        if (!seen.has(p.source)) {
          seen.add(p.source);
          const host = hostOf(f);
          if (host && shown(host)) out.push({ host, source: p.source, file: ownFile(f), dashboard: inDashboard(f, host) });
        }
        continue;
      }
      if (f.child) stack.push(f.child);
    }
    return out;
  };

  // ---------------------------------------------------------------- 2. a collection without search or filters
  const SEARCH = 'input[type=search], input[placeholder*="earch"], [role=searchbox], [role=search]';
  G.MIN_ROWS = 3;   // fewer rows than this need no search or filters
  const bareCollections = () => {
    const out = [], dlg = topDialog();
    for (const c of collections()) {
      if (!inScope(c.host, dlg) || c.dashboard) continue;   // a dashboard's filters are the dashboard's, not the item's
      const table = [...c.host.querySelectorAll('table')].find(shown);
      if (!table) continue;
      const rows = [...table.querySelectorAll('tbody tr')].filter(shown).length;
      if (rows < G.MIN_ROWS) continue;
      const s = c.source, pane = paneOf(c.host).el;
      const search = (s.search && s.search.enabled !== false) || [...pane.querySelectorAll(SEARCH)].some(shown);
      const filters = !!(s.filters && Object.keys(s.filters).length);
      if (search && filters) continue;
      const cols = [...table.querySelectorAll('th')].map((x) => norm(x.innerText)).filter(Boolean);
      out.push({ kind: 'bare-collection', missing: !search && !filters ? 'search and filters' : !search ? 'search' : 'filters', rows, file: c.file, text: cols.join(' | ').slice(0, 80), el: ref(c.host) });
    }
    return out;
  };

  // ---------------------------------------------------------------- 3. a table that stops short of its area
  const narrowTables = () => {
    const out = [];
    if (/^\/settings(\/|$)/.test(location.pathname)) return out;       // settings are a centred column on purpose
    for (const c of collections()) {
      const table = [...c.host.querySelectorAll('table')].find(shown);
      if (!table || c.host.closest(DIALOG)) continue;
      const rows = [...table.querySelectorAll('tbody tr')].filter(shown).length;
      if (!rows) continue;
      const wrap = table.closest('.overflow-auto, .overflow-x-auto') || table.parentElement, r = wrap.getBoundingClientRect(), pane = paneOf(c.host);
      // a gap that something else fills (the open item beside the list) is not a gap
      const filled = (x) => [0.1, 0.5, 0.9].some((k) => { const h = document.elementFromPoint(x, Math.min(innerHeight - 2, Math.max(2, r.top + r.height * k))); return !!h && !h.contains(wrap) && !pane.el.matches('html') && h !== pane.el; });
      let left = rnd(r.left - pane.l), right = rnd(pane.r - r.right);
      if (left > 2 && filled(pane.l + left / 2)) left = 0;
      if (right > 2 && filled(r.right + right / 2)) right = 0;
      if (left <= 2 && right <= 2) continue;
      // a column with a maximum width, placed in the middle: a reading page, not a table that fell short
      let centred = false;
      for (let a = c.host; a && a !== pane.el; a = a.parentElement) { const m = cs(a).maxWidth; if (m !== 'none' && m !== '100%' && parseFloat(m) > 0 && a.getBoundingClientRect().width >= parseFloat(m) - 1) centred = true; }
      if (centred) continue;
      out.push({ kind: 'narrow-table', left: Math.max(0, left), right: Math.max(0, right), w: Math.round(r.width), area: Math.round(pane.r - pane.l), rows, file: c.file, text: [...table.querySelectorAll('th')].map((x) => norm(x.innerText)).filter(Boolean).join(' | ').slice(0, 80), el: ref(wrap) });
    }
    return out;
  };

  // ---------------------------------------------------------------- 4. a list made by hand
  const CONTROL = 'button, [role=button]', FIELD = 'input:not([type=checkbox]):not([type=radio]):not([type=hidden]), textarea, select, [role=combobox]';
  /**
   * Two or more sibling rows written by the same line of our code (outside src/kit), one under the other, each with
   * a control inside, that are not F0's OneListItem, cards or table rows.
   */
  const handLists = () => {
    const out = [], done = new Set();
    for (const e of document.body.querySelectorAll('li, div, article, section')) {
      const p = e.parentElement; if (!p || done.has(p) || e.closest('table, nav, [role=tablist], [role=radiogroup], [role=menu], [role=listbox]')) continue;
      const f = fiberOf(e), at = whereOf(f);
      if (!at || at.startsWith('src/kit/')) continue;
      const rows = [...p.children].filter((x) => { const g = fiberOf(x); return g && whereOf(g) === at && usable(x); });
      if (rows.length < 2) continue;
      done.add(p);
      const R = rows.map((x) => x.getBoundingClientRect());
      if (R.some((r, i) => r.width < 240 || r.height > 140 || (i && (r.top < R[i - 1].bottom - 1 || Math.abs(r.left - R[0].left) > 2)))) continue;
      // an action of the row: not a switch (a settings form), not something that unfolds (expandable rows), not a
      // card that fills the row (a title with F0 cards under it)
      const actions = (x) => [...x.querySelectorAll(CONTROL)].filter((b) => usable(b) && !b.matches('[role=switch], [role=checkbox], [aria-expanded]') && b.getBoundingClientRect().width < 0.6 * x.getBoundingClientRect().width);
      const acts = rows.filter((x) => actions(x).length);
      if (acts.length < 2 || acts.length < rows.length / 2) continue;
      if (rows.some((x) => [...x.querySelectorAll(FIELD)].some(shown))) continue;      // a form (one row per field)
      if (rows.some((x) => ['OneListItem', 'F0Card', 'OneDataCollection', 'F0Form'].some((n) => below(x, n)))) continue;
      out.push({ kind: 'hand-list', rows: rows.length, file: fileOf(f), sig: sig(e), text: norm(rows[0].innerText).slice(0, 80), list: /^(ul|ol)$/.test(p.localName), controls: [...new Set(actions(acts[0]).map((b) => accName(b).slice(0, 30)))].slice(0, 4), el: ref(p) });
    }
    return out;
  };

  // ---------------------------------------------------------------- 5. every status in one colour
  /** F0's status tag is a pill whose first child is a small round dot; the dot's colour is the status colour. */
  const statusTags = () => {
    const out = [];
    for (const d of document.body.querySelectorAll('[aria-hidden=true].rounded-full')) {
      const p = d.parentElement; if (!p || p.firstElementChild !== d || !p.classList.contains('rounded-full') || !shown(p)) continue;
      const r = d.getBoundingClientRect(); if (r.width > 12 || r.width < 4 || Math.abs(r.width - r.height) > 1) continue;
      const text = norm(p.innerText); if (text) out.push({ el: p, text, colour: cs(d).backgroundColor });
    }
    return out;
  };
  const sameColour = () => {
    const out = [], groups = new Map();
    for (const t of statusTags()) {
      // table columns only: outside a table the same grey pill also says what a thing is (a type or a role), not how it is
      const td = t.el.closest('td'); if (!td) continue;
      const table = td.closest('table'), i = td.cellIndex, key = [table, i], th = table.querySelectorAll('thead th')[i], label = th ? norm(th.innerText) : '';
      let g = [...groups.values()].find((x) => x.key[0] === key[0] && x.key[1] === key[1]);
      if (!g) groups.set(groups.size, (g = { key, label, tags: [] }));
      g.tags.push(t);
    }
    for (const g of groups.values()) {
      // the words only: "2 days left" and "5 days left" are one status
      const by = new Map(), all = new Set();
      for (const t of g.tags) { const w = t.text.toLowerCase().replace(/\d+/g, '#'); all.add(w); (by.get(t.colour) || by.set(t.colour, new Map()).get(t.colour)).set(w, t); }
      for (const [colour, words] of by) {
        if (!(words.size >= 3 && words.size === all.size) && !(words.size >= 4 && words.size > all.size / 2)) continue;
        const list = [...words.values()];
        out.push({ kind: 'one-colour', column: g.label, colour, n: words.size, of: all.size, text: list.map((t) => t.text).join(' | ').slice(0, 120), el: ref(list[0].el), el2: ref(list[1].el) });
      }
    }
    return out;
  };

  // ---------------------------------------------------------------- 6. too small to click
  const TARGET = 'button, a[href], [role=button], [role=link], [role=tab], [role=switch], [role=checkbox], [role=radio], [role=menuitem], summary, [tabindex="0"]';
  G.MIN_TARGET = 16;
  /** A thing that can be pointed at or focused and is under 16 px one way, measured by where the mouse really hits it. */
  const smallTargets = () => {
    const out = [], kinds = new Map(), dlg = topDialog();
    for (const e of document.body.querySelectorAll(TARGET)) {
      const r = e.getBoundingClientRect();
      if (r.width >= G.MIN_TARGET && r.height >= G.MIN_TARGET) continue;
      if (!inScope(e, dlg) || !usable(e) || r.width < 2 || r.height < 2 || cs(e).pointerEvents === 'none') continue;
      if (/^inline/.test(cs(e).display) && e.matches('a, [role=link], button') && [...e.parentElement.childNodes].some((n) => n.nodeType === 3 && n.nodeValue.trim())) continue;   // a link inside a sentence
      // focusable only to show its tooltip (a chart): one bar is fine, several thin ones side by side are the mistake
      if (!e.matches('button, a[href], [role=button], [role=link], [role=tab], [role=switch], [role=checkbox], [role=radio], [role=menuitem], summary') && cs(e).cursor !== 'pointer' && [...e.parentElement.parentElement.querySelectorAll('[tabindex="0"]')].filter((x) => sig(x) === sig(e)).length < 2) continue;
      const x = r.left + r.width / 2, y = r.top + r.height / 2;
      if (x < 0 || y < 0 || x > innerWidth || y > innerHeight) continue;
      const hit = (a, b) => { const h = document.elementFromPoint(a, b); return !!h && (h === e || e.contains(h)); };
      if (!hit(x, y)) continue;                                                   // something over it takes the click
      const reach = G.MIN_TARGET / 2 - 0.5;                                         // an invisible margin around it counts
      const okW = r.width >= G.MIN_TARGET || (hit(x - reach, y) && hit(x + reach, y)), okH = r.height >= G.MIN_TARGET || (hit(x, y - reach) && hit(x, y + reach));
      if (okW && okH) continue;
      const k = sig(e) + '|' + sig(e.parentElement), had = kinds.get(k);
      if (had) { had.times++; continue; }
      const f = { kind: 'small-target', times: 1, w: rnd(r.width), h: rnd(r.height), sig: sig(e), by: sig(e.parentElement), file: ownFile(fiberOf(e)), text: accName(e).slice(0, 80), el: ref(e), el2: ref(e.parentElement) };
      kinds.set(k, f); out.push(f);
    }
    return out;
  };

  // ---------------------------------------------------------------- 7. settings wider than the other settings
  G.SETTINGS_MAX = 900;
  const wideSettings = () => {
    if (!/^\/settings(\/|$)/.test(location.pathname)) return [];
    const root = mainRoot(); let worst = null;
    for (const c of root.querySelectorAll('input, textarea, [role=switch], [role=combobox], [role=radio], button[aria-haspopup]')) {
      if (!usable(c) && !(c.closest('label, [role=switch]') && shown(c.closest('label, [role=switch]')))) continue;
      if (c.closest(DIALOG) || c.closest('table, nav, header, .resource-header, [role=tablist]')) continue;
      // the card or section it belongs to
      let card = null;
      for (let a = c.parentElement; a && a !== root; a = a.parentElement) {
        const s = cs(a), bordered = ['Left', 'Right'].every((k) => parseFloat(s['border' + k + 'Width']) > 0 && s['border' + k + 'Style'] !== 'none' && alpha(s['border' + k + 'Color']) >= 0.04);
        if (/^(auto|scroll)$/.test(s.overflowY) && a.clientHeight > 300) break;
        if ((bordered && a.getBoundingClientRect().height >= 40) || /^(section|form|fieldset)$/.test(a.localName)) card = a;
      }
      if (!card || [...card.querySelectorAll('table')].some(shown)) continue;
      const w = card.getBoundingClientRect().width;
      if (w > G.SETTINGS_MAX && (!worst || w > worst.w)) worst = { w, card };
    }
    return worst ? [{ kind: 'wide-settings', w: Math.round(worst.w), max: G.SETTINGS_MAX, sig: sig(worst.card), file: ownFile(fiberOf(worst.card)), text: norm(worst.card.innerText).slice(0, 60), el: ref(worst.card) }] : [];
  };

  // ---------------------------------------------------------------- 8. a button that does not say what it does
  const genericButtons = () => [...document.querySelectorAll('button, a[href], [role=button]')].filter((e) => /^(submit|ok|okay|click here)$/i.test(accName(e)) && usable(e) && inScope(e, topDialog()))
    .map((e) => ({ kind: 'generic-button', text: accName(e), where: topDialog() ? 'a window' : 'the page', el: ref(e) }));

  G._r = { noMain, bareCollections, narrowTables, handLists, sameColour, wideSettings, genericButtons, mainActions, smallTargets };   // by name, to time or try one
  /** Everything that is the same wherever the page is scrolled. */
  G.repeated = () => { newPass(); return [...bareCollections(), ...narrowTables(), ...handLists(), ...sameColour(), ...wideSettings(), ...genericButtons(), ...noMain()]; };
  /** What depends on what is in the window now; called once per screenful. */
  G.repeatedHere = () => [...mainActions(), ...smallTargets()];

  // ---------------------------------------------------------------- things to open
  // Never clicked: whatever reads as final, or leaves the app. Add the final verbs of your own product here.
  const FINAL = /\b(delete|remove|disconnect|approve|send|publish|discard|refuse|reject|accept|resolve|archive|revoke|sign out|log out|save|confirm|undo|apply|close|cancel|dismiss|done|finish|skip|turn off|turn on|export|download|print|copy|upload|reset|connect|mark|call|pay|order|leave|try all|run)\b/i;
  // nor what only shows a hint, hides something, or changes one value (tried on main: nothing to see behind them)
  const CHROME = /^(about |clear$|hide |on this page|showing |skip to content|search|collapse|expand|close sidebar|open sidebar|show sidebar|toggle)| actions$|^[^:]{3,20}: \S/i;
  /**
   * What a person would open on this screen, one of each kind: the first row of each table, the first items of each
   * list (the first three when the list is short), the red button, one more tab of each tab bar,
   * and buttons that open a menu or a window. Links are left out: the gate already opens their address.
   */
  G.openers = (cap = 6) => {
    newPass();
    const root = mainRoot(), dlg = topDialog(), found = [], taken = new Set();
    const ok = (e) => usable(e) && inScope(e, dlg) && !e.closest('nav, [role=navigation], [aria-label="breadcrumb" i]') && !e.disabled && e.getAttribute('aria-disabled') !== 'true';
    const free = (e) => ![...taken].some((t) => t === e || t.contains(e) || e.contains(t));
    const add = (rank, kind, e, text, nth = 0) => { if (free(e)) { taken.add(e); found.push({ rank, kind, el: ref(e), nth, text: text.slice(0, 60), sig: sig(e) }); } };
    for (const t of root.querySelectorAll('table')) {
      if (!shown(t) || !inScope(t, dlg)) continue;
      const row = [...t.querySelectorAll('tbody tr')].find((x) => ok(x) && (cs(x).cursor === 'pointer' || [...x.querySelectorAll('td *')].slice(0, 40).some((y) => cs(y).cursor === 'pointer')));
      for (const x of t.querySelectorAll('tr')) taken.add(x);
      if (row) { const cell = [...row.querySelectorAll('td')].find((x) => norm(x.innerText).length > 3) || row; found.push({ rank: 1, kind: 'row', el: ref(cell), nth: 0, text: norm(cell.innerText).split(/ View$/)[0].slice(0, 60), sig: [...t.querySelectorAll('th')].map((x) => norm(x.innerText)).filter(Boolean).slice(0, 4).join(',') }); }
    }
    const lists = new Map();
    for (const e of root.querySelectorAll('*')) {
      const r = e.getBoundingClientRect();
      if (r.width < 160 || r.height < 28 || r.height > 260 || cs(e).cursor !== 'pointer' || (e.parentElement && cs(e.parentElement).cursor === 'pointer') || !ok(e) || e.matches('a[href], input, label, [role=switch], [role=tab]') || e.closest('table')) continue;
      // the list is the nearest ancestor with more of the same beside it
      let item = e, list = null;
      for (let n = 0; item.parentElement && n < 5; item = item.parentElement, n++) if ([...item.parentElement.children].some((x) => x !== item && sig(x).split('.').slice(0, 2).join('.') === sig(item).split('.').slice(0, 2).join('.') && x.getBoundingClientRect().height > 20)) { list = item.parentElement; break; }
      const k = list || e; (lists.get(k) || lists.set(k, []).get(k)).push(e);
    }
    for (const [, items] of lists) {
      const n = items.length > 6 ? 1 : 2;
      items.filter((e) => accName(e).split(' ').length > 2 || !FINAL.test(accName(e))).slice(0, n).forEach((e, i) => add(items.length > 1 ? 1 + i * 0.9 : 2, 'item', e, accName(e), i));
    }
    for (const e of root.querySelectorAll('button, [role=button]')) {
      const t = accName(e);
      if (!ok(e) || !/\p{L}{2}/u.test(t) || FINAL.test(t) || CHROME.test(t) || e.closest('table, [role=tablist], [role=radiogroup]') || e.hasAttribute('aria-pressed') || /^(radio|checkbox|switch)$/.test(e.getAttribute('role')) || !free(e)) continue;
      const pop = e.getAttribute('aria-haspopup'), exp = e.getAttribute('aria-expanded');
      if (isMainRed(cs(e).backgroundColor)) add(1.2, 'main button', e, t);
      else if (pop === 'dialog') add(2, 'button', e, t);
      else if (pop || exp === 'false') add(3, 'menu', e, t);
      else if (exp !== 'true') add(2.5, 'button', e, t);
    }
    for (const bar of root.querySelectorAll('[role=tablist], nav[aria-label="secondary-navigation"]')) {
      const tab = [...bar.querySelectorAll('[role=tab], button')].find((x) => shown(x) && !x.matches('a[href]') && !x.querySelector('a[href]') && !x.closest('a[href]') && x.getAttribute('aria-selected') !== 'true' && x.getAttribute('data-state') !== 'active' && x.getAttribute('aria-current') !== 'page');
      if (tab && inScope(tab, dlg)) add(1.4, 'tab', tab, accName(tab));
    }
    return found.sort((a, b) => a.rank - b.rank).slice(0, cap * 3);
  };
  /**
   * Controls that say they unfold something and have it closed now (aria-expanded="false"): the toggle of a folded side
   * menu, the header of a closed section. Used only when something seems lost, to see whether it is folded away rather
   * than gone. Menus and lists that pop up (aria-haspopup) are left out: what they show is drawn only when they open,
   * so it was never in the page to begin with. Nothing that reads as final is clicked.
   */
  G.foldOpeners = () => {
    newPass();
    const out = [];
    for (const e of document.querySelectorAll('[aria-expanded="false"]')) {
      if (!e.matches('button, [role=button], summary') || !usable(e) || e.closest(DIALOG) || e.closest(POPPER) || e.disabled || e.getAttribute('aria-disabled') === 'true') continue;
      const pop = (e.getAttribute('aria-haspopup') || '').toLowerCase();
      if (pop && pop !== 'false') continue;
      const t = accName(e);
      if (FINAL.test(t)) continue;
      const ctl = (e.getAttribute('aria-controls') || '').split(/\s+/).map((id) => id && document.getElementById(id)).filter(Boolean);
      const rank = ctl.length ? 0 : /sidebar|menu|navigation/i.test(t) ? 1 : 2;
      out.push({ el: ref(e), text: t.slice(0, 60), rank });
    }
    return out.sort((a, b) => a.rank - b.rank);
  };
  /** The names of the controls that are unfolded now (aria-expanded="true"): the other face of a toggle just clicked. */
  G.expandedNames = () => { newPass(); return [...document.querySelectorAll('[aria-expanded="true"]')].filter((e) => usable(e)).map((e) => accName(e)).filter(Boolean); };
  /** On a fresh load: the same opener again (same kind and words, or the same place in the list). */
  G.findOpener = (want) => {
    const all = G.openers(99);
    const hit = all.find((o) => o.kind === want.kind && o.text === want.text && o.sig === want.sig) || all.find((o) => o.kind === want.kind && o.sig === want.sig && o.nth === want.nth);
    return hit ? hit.el : null;
  };
  /** For a state written in a task file: the smallest visible thing on top whose words are, or start with, this text. */
  G.findText = (text) => {
    newPass();
    const want = norm(text).toLowerCase(), dlg = topDialog(), all = [...document.body.querySelectorAll('*')].filter((e) => !['script', 'style'].includes(e.localName));
    const score = (e) => { const n = accName(e).toLowerCase(); return n === want ? 0 : n.startsWith(want) ? 1 : n.includes(want) ? 2 : 9; };
    let best = null, bs = 9, bl = 1e9;
    for (const e of all) {
      const n = accName(e); if (!n || n.length > 400) continue;
      const s = score(e) + (e.closest('button, a, [role=button], [role=tab], [role=menuitem], tr') ? 0 : 0.5) + (dlg && !dlg.contains(e) && !e.closest(POPPER) ? 4 : 0); if (s >= 9 || !usable(e)) continue;
      if (s < bs || (s === bs && n.length <= bl)) { best = e; bs = s; bl = n.length; }
    }
    return best ? ref(best) : null;
  };
  /** A fingerprint of what is drawn, to tell whether a click opened something. */
  G.fingerprint = () => { const t = norm(document.body.innerText); let h = 0; for (let i = 0; i < t.length; i++) h = (h * 31 + t.charCodeAt(i)) | 0; return location.pathname + location.search + '|' + t.length + '|' + h + '|' + document.body.querySelectorAll('*').length; };
})();
