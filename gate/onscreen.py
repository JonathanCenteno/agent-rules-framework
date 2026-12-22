from urllib.parse import urlparse
"""The on-screen half of the gate: opens every route in headless Chrome at 1440x900 and measures it.

Used for the checks `starts` (route part), `not-broken`, `nothing-lost` and `clickable`.
The measuring itself is gate/page.js; this file drives the browser, turns measurements into findings with a
stable key, compares them with the baseline and takes the screenshots.
"""
import asyncio
import json
import pathlib
import re
import time

from playwright.async_api import async_playwright

import normalise

HERE = pathlib.Path(__file__).resolve().parent
VIEWPORT = {'width': 1440, 'height': 900}
# Fixed clock so screenshots are stable; set to your data's "today".
FIXED_TIME = '2025-03-12T15:00:00'
SHELLS = pathlib.Path.home() / 'Library/Caches/ms-playwright'

# Runs before the page's own code on every load:
#  - empties the browser storage, so no route depends on what another one left behind;
#  - timers of 1 s or more never fire (live tickers stay on their first item; short timers, which pages use
#    to finish drawing, run as usual);
#  - animations and transitions are off, so nothing is measured half-way.
PREP = """
try { localStorage.clear(); sessionStorage.clear(); } catch (e) {}
(() => { const real = window.setInterval; window.setInterval = function (fn, ms, ...rest) { return ms >= 1000 ? real(() => {}, 2147483647) : real(fn, ms, ...rest); }; })();
document.addEventListener('DOMContentLoaded', () => { const s = document.createElement('style'); s.setAttribute('data-gate', ''); s.textContent = '*,*::before,*::after{animation:none!important;transition:none!important;caret-color:transparent!important;scroll-behavior:auto!important}'; document.head.appendChild(s); });
"""

KIND_NAMES = {
    'hscroll': 'sideways scroll', 'cut': 'cut off', 'overlap': 'text over text', 'double-line': 'double divider',
    'dup-title': 'title shown twice', 'multi-header': 'more than one page header', 'short-line': 'line stops short', 'no-hover': 'no hover',
    'menu-counter': 'counter in a menu',
    'many-main': 'more than one main action', 'bare-collection': 'collection without search or filters', 'narrow-table': 'table not edge to edge',
    'hand-list': 'list made by hand', 'one-colour': 'statuses all in one colour', 'no-main': 'the main step is black and nothing is red', 'small-target': 'too small to click', 'wide-settings': 'settings too wide', 'generic-button': 'button that does not say what it does',
}

# Findings that were already in main when their detector was added (known debt, not new failures), kept apart
# from the baselines, which only the design lead rewrites. "any_route": {key: why} counts on every screen
# (a menu that shows on many screens); "routes": {route: {key: count}} only on that screen.
DEBT = __import__('json').loads((HERE / 'onscreen-debt.json').read_text())


# The same for what main already had when they were added in the detectors of repeated.js and in the opened states.
# By section of the app (the first part of the address) and not by exact address: the first row of a list, and so
# the address it opens, changes with the invented data. "screens": as they load; "opened": after a click.
REPEATED_DEBT = json.loads((HERE / 'repeated-debt.json').read_text())
# States that are always opened, besides the ones found on each screen: see states.json.
STANDING = json.loads((HERE / 'states.json').read_text())['states']


def section(path):
    return '/' + path.split('?')[0].strip('/').split('/')[0]


# False when the gate compares with the change's own starting point (gate.py, default mode): the debt files
# describe main as it was when each detector was added and mean nothing there; what was already wrong at the start is read from the start itself.
USE_DEBT = True


def with_debt(route, base, opened=False):
    """The baseline of one screen plus the debt files' entries for it."""
    out = {k: dict(v) for k, v in base.items()}
    if not USE_DEBT:
        return out
    owed = [DEBT.get('routes', {}).get(route, {}), REPEATED_DEBT['screens'].get(section(route), {})]
    if opened:
        owed += [REPEATED_DEBT['opened'].get(section(route), {}), REPEATED_DEBT['opened'].get('*', {})]
    for key, n in [kv for d in owed for kv in d.items()]:
        e = out.setdefault(key, {'n': 0, 'texts': []})
        e['n'] += n
    return out


def debt_any(key):
    return USE_DEBT and key in DEBT.get('any_route', {})


# ------------------------------------------------------------------ findings: key, label, words
def finding_key(f):
    """A key that stays the same between runs and does not depend on the invented data shown."""
    k = f['kind']
    if k == 'hscroll':
        return 'hscroll|%s' % f['area']
    if k == 'cut':
        return 'cut %s|%s|inside %s' % (f['what'], f['sig'], f['by'])
    if k == 'overlap':
        return 'overlap|%s' % f['by']
    if k == 'double-line':
        return 'double-line|%s|%s' % (f['a'], f['b'])
    if k in ('dup-title', 'multi-header'):
        return '%s|%s' % (k, ' + '.join(f['where']))
    if k == 'short-line':
        return 'short-line|%s|%s' % (f['what'], f['by'])
    if k == 'no-hover':
        return 'no-hover|%s' % f['sig']
    if k == 'menu-counter':
        return 'menu-counter|%s|%s' % (f['menu'], normalise.label(f['text']))
    if k == 'many-main':
        return 'many-main|%s' % ' + '.join(sorted({normalise.label(x) for x in f['labels']}))
    if k == 'bare-collection':
        return 'bare-collection|%s|no %s' % (f['file'], f['missing'])
    if k == 'narrow-table':
        return 'narrow-table|%s' % f['file']
    if k == 'hand-list':
        return 'hand-list|%s|%s' % (f['file'], f['sig'])
    if k == 'one-colour':
        return 'one-colour|%s' % normalise.label(f['column'])
    if k == 'small-target':
        return 'small-target|%s|in %s' % (f['sig'], f['by'])
    if k == 'wide-settings':
        return 'wide-settings|%s' % f['sig']
    if k == 'no-main':
        return 'no-main|%s' % normalise.label(f['text'])
    if k == 'generic-button':
        return 'generic-button|%s' % normalise.label(f['text'])
    return k


def finding_label(f):
    return normalise.label(' / '.join(x for x in (f.get('text'), f.get('text2')) if x))


def describe(f):
    """(what is wrong, how to fix it) in plain words, for an agent that will act on it without a human."""
    k, t = f['kind'], f.get('text') or ''
    if k == 'hscroll':
        what = 'The page scrolls sideways: %s holds %d px of content in %d px.' % (f['area'], f['content'], f['visible'])
        if f.get('by') and f['by'] != f['area']:
            what += ' What sticks out: %s%s.' % (f['by'], ' «%s»' % t if t else '')
        return what, 'Nothing may be wider than the page at 1440 px. Remove the fixed width or min-width of that piece, let the row wrap, or give its flex/grid parent min-width: 0. Do not hide it with overflow: hidden.'
    if k == 'cut':
        if f['side'] == 'lines':
            what = 'The text «%s» loses its last %d line%s: %s has a fixed height and hides the rest, with no "…".' % (t, f['px'], '' if f['px'] == 1 else 's', f['by'])
        elif f['side'].endswith('-start'):
            return ('The %s «%s» sticks out %g px %s where the scroll box %s starts: no scrolling reaches that part, so it is cut (a header pulled up by a negative margin, for example).' % (f['what'], t, f['px'], 'above' if f['side'] == 'top-start' else 'to the left of', f['by']),
                    'Give it room at the start of that scroll box: padding at the top of the list or of its first group (for example `padding-top: 8px` on the first group, which is enough for F0\'s group headers). Do not hide it with overflow.')
        else:
            what = 'The %s «%s» is cut %g px at the %s by %s (overflow hidden).' % (f['what'], t, f['px'], f['side'], f['by'])
        return what, 'Give it room: remove the fixed width/height on that container or let the content wrap. If shortening is intended, do it properly with "…": F0Text with the `ellipsis` prop (or the `truncate` / `line-clamp-N` class) on the text itself.'
    if k == 'overlap':
        return ('Two texts are drawn on top of each other (%d x %d px shared): «%s» and «%s» (%s).' % (f['w'], f['h'], t, f.get('text2', ''), f['by']),
                'Give each text its own space: no absolute positioning or negative margins to place them, let the row wrap, or give the columns min-width: 0 and truncate with F0Text `ellipsis`.')
    if k == 'double-line':
        return ('Two divider lines %g px apart over %d px look like one thick line: %s and %s.' % (f['gap'], f['len'], f['a'], f['b']),
                'Keep one. F0 pieces (Tabs, the page header, tables, OneDataCollection) already draw their own line: remove the border or divider added on the wrapper next to it.')
    if k == 'dup-title':
        return ('The title «%s» is shown %d times on this screen (%s).' % (t, f['times'], ', '.join(f['where'])),
                'Show it once, in the page header (PageShell `header`, which is F0ResourceHeader). The breadcrumb already names the page; delete the repeated heading or give that section its own name.')
    if k == 'multi-header':
        return ('This screen has %d page headers: %s (%s).' % (f['times'], ' | '.join('«%s»' % x for x in t.split(' | ')), ', '.join(f['where'])),
                'One page header per screen: a single PageShell with its `header` (F0ResourceHeader). Turn the other into a section title with F0Heading (h2), or remove it.')
    if k == 'short-line':
        gaps = ' and '.join(x for x in ('%g px short on the left' % f['left'] if f['left'] > 2 else '', '%g px short on the right' % f['right'] if f['right'] > 2 else '') if x)
        return ('The line under the %s «%s» does not reach the edges of its area: %s (line %d px, area %s %d px).' % (f['what'], t, gaps, f['line'], f['pane'], f['area']),
                'Tabs and page headers run edge to edge. Place the F0 Tabs (or PageShell header) directly in the page or panel, outside any padded, centred or max-width wrapper; put the padding on the content below instead.')
    if k == 'no-hover':
        return ('«%s» (%s, %d x %d px) shows the hand cursor but nothing changes when the mouse is over it.' % (t, f['sig'], f['w'], f['h']),
                'Give it a hover state, for example `background: hsl(var(--neutral-5))` on :hover in its CSS, or build the row with an F0 piece that has one (OneDataCollection rows, F0Card with onClick, OneListItem). If it is not really clickable, remove cursor: pointer.')
    if k == 'menu-counter':
        return ('The menu item «%s» (menu %s) shows a counter: %s.' % (t, f['menu'], f['count']),
                'Menus never show counters (design lead\'s rule). Remove the number from the item: no `tag`, `badge` or count on the F0 Menu item, no count span in a side menu. If the number matters, say it on the page itself (the section\'s description or the list\'s own total).')
    if k == 'many-main':
        return ('%d red buttons are visible at once%s: %s.' % (f['times'], ' in this window' if f.get('dialog') else '', ', '.join('«%s»' % x for x in f['labels'])),
                'One main step per screen (design lead\'s rule); a red button that an F0 piece brings by itself does not count. Keep red (F0Button default) for the one that matters most; make the others variant="outline", or, when they decide something inside a row, the black button: F0Button variant="primary".')
    if k == 'bare-collection':
        return ('This table (%s; %d rows) has no %s.' % (t, f['rows'], f['missing'].replace(' and ', ' and no ')),
                'Give its source in %s what is missing: `search: { enabled: true }` and `filters: {...}` in useDataCollectionSource, and use them in fetchData.' % f['file'])
    if k == 'narrow-table':
        return ('The table (%s) does not run edge to edge: %s of its area (table %d px, area %d px).' % (t, ' and '.join(x for x in ('%g px short on the left' % f['left'] if f['left'] > 2 else '', '%g px short on the right' % f['right'] if f['right'] > 2 else '') if x), f['w'], f['area']),
                'Place the OneDataCollection (in %s) directly in the page or panel, outside any padded, centred or max-width wrapper; F0 gives the cells their own margin. Text around it keeps its padding.' % f['file'])
    if k == 'hand-list':
        return ('A list of %d rows built by hand in %s (%s); first row «%s», with %s.' % (f['rows'], f['file'], f['sig'], t, ', '.join('«%s»' % x for x in f['controls'] if x) or 'a control'),
                'Use F0: OneDataCollection (import from "@factorialco/f0-react/dist/experimental") with the list visualization, its row actions and avatar, or OneListItem for a short fixed list. Do not draw rows with <li> or <div>.')
    if k == 'one-colour':
        return ('%d different statuses in «%s» are drawn in the same colour (%s): %s.' % (f['n'], f['column'], f['colour'], t),
                'Give each state the colour F0 has for it: F0TagStatus (or the `status` cell) with critical, warning, info, positive or neutral according to what it means, and the same colour wherever that state is shown.')
    if k == 'small-target':
        return ('%s «%s» is %g x %g px%s: too small to point at (minimum 16 px).' % (f['sig'].split('.')[0], t, f['w'], f['h'], ' (%d like it)' % f['times'] if f['times'] > 1 else ''),
                'Make the whole piece one target of at least 16 px each way (the whole group of ticks, the row, or an F0Button with hideLabel), not each small part of it%s.' % (' (it is in %s)' % f['file'] if f.get('file') else ''))
    if k == 'no-main':
        return ('«%s» is black and there is no red button%s%s.' % (t, ' in this window' if f.get('dialog') else ' on the screen', ' (%d black buttons)' % f['times'] if f['times'] > 1 else ''),
                'The main step of a screen is red: F0Button without a variant (default). Black (variant="primary") is only for a second step when a red one is already there; if this one is not the main step, make it variant="outline"%s.' % (' (it is in %s)' % f['file'] if f.get('file') else ''))
    if k == 'generic-button':
        return ('CTA: the button «%s» in %s does not say what it does.' % (t, f['where']),
                'Name the action: «Save», «Add», «Send». F0Form writes «Submit» when nobody gives it a text: pass its submitConfig label.')
    if k == 'wide-settings':
        return ('This settings block is %d px wide («%s»); the other settings pages stop at %d px or less.' % (f['w'], t, f['max']),
                'Settings use the limited width: wrap the content in the same narrow column the other settings pages use (880 px at most)%s.' % (' in %s' % f['file'] if f.get('file') else ''))
    return k, ''


def ratchet(findings, base):
    """Split findings into (new, known). `base` is {key: {'n': count, 'texts': [labels]}} from the baseline."""
    groups = {}
    for f in findings:
        groups.setdefault(f['key'], []).append(f)
    new, known = [], 0
    for key in sorted(groups):
        items, was = groups[key], base.get(key, {'n': 0, 'texts': []})
        extra = len(items) - was['n']
        if extra <= 0:
            known += len(items)
            continue
        pool, fresh = list(was.get('texts', [])), []
        for f in items:                         # those whose text was not there before are the likeliest new ones
            if f['label'] in pool:
                pool.remove(f['label'])
            else:
                fresh.append(f)
        fresh = (fresh + [f for f in reversed(items) if f not in fresh])[:extra]
        new += fresh
        known += len(items) - len(fresh)
    return new, known


def to_base(findings):
    out = {}
    for f in findings:
        e = out.setdefault(f['key'], {'n': 0, 'texts': []})
        e['n'] += 1
        e['texts'].append(f['label'])
    return {k: {'n': v['n'], 'texts': sorted(v['texts'])} for k, v in sorted(out.items())}


def tidy_inventory(raw):
    """Normalised, de-duplicated, data-only labels dropped."""
    out = {}
    for cat, items in raw.items():
        labels = {normalise.label(x) for x in items}
        out[cat] = sorted(x for x in labels if normalise.has_words(x))
    return out


def lost_items(base_inv, cur_inv, removes):
    """What the baseline had on a route and is nowhere on it now, minus what the task removed on purpose."""
    everything = {x for items in cur_inv.values() for x in items}
    allowed = {normalise.label(x) for x in removes}
    return [(cat, x) for cat in sorted(base_inv) for x in base_inv[cat] if x not in everything and x not in allowed]


# ------------------------------------------------------------------ the browser
async def launch(p, which='shell'):
    """Playwright's headless shell by default: it needs far less memory than the full Google Chrome."""
    if which != 'chrome':
        for exe in sorted(SHELLS.glob('chromium_headless_shell-*/chrome-headless-shell-*/chrome-headless-shell'), reverse=True):
            try:
                browser = await p.chromium.launch(executable_path=str(exe), headless=True)
                browser.gate_name = 'headless shell %s' % browser.version
                return browser
            except Exception:
                pass
    browser = await p.chromium.launch(channel='chrome', headless=True)
    browser.gate_name = 'Google Chrome %s' % browser.version
    return browser


async def new_context(browser):
    ctx = await browser.new_context(viewport=VIEWPORT, device_scale_factor=1, reduced_motion='reduce', locale='en-US', timezone_id='Europe/Madrid')
    await ctx.clock.set_fixed_time(FIXED_TIME)
    await ctx.add_init_script(PREP)
    await ctx.add_init_script(path=str(HERE / 'page.js'))
    await ctx.add_init_script(path=str(HERE / 'repeated.js'))
    return ctx


async def new_page(browser):
    ctx = await new_context(browser)
    return ctx, await ctx.new_page()


class Tracker:
    """What a page said and asked for while it loaded."""

    def __init__(self, page, ignore):
        self.page, self.ignore, self.live = page, ignore, set()
        self.reset()
        page.on('console', self._console)
        page.on('pageerror', lambda e: self.problems.append(('error', 'Uncaught error: %s' % str(e).split('\n')[0][:300])))
        page.on('request', lambda r: self.live.add(r))
        page.on('requestfinished', lambda r: self.live.discard(r))
        page.on('requestfailed', self._failed)
        page.on('response', self._response)

    def reset(self):
        self.problems, self.ignored = [], []
        self.live.clear()

    def _add(self, kind, text):
        for rule in self.ignore:
            if rule.get('route') and not re.search(rule['route'], urlparse(self.page.url).path):
                continue  # this known noise is accepted only on the screens the rule names
            if re.search(rule['pattern'], text):
                self.ignored.append(text)
                return
        self.problems.append((kind, text))

    def _console(self, m):
        if m.type == 'error':
            loc = (m.location or {}).get('url', '')
            self._add('console', 'Console error: %s%s' % (m.text.split('\n')[0][:300], ' (%s)' % loc if loc else ''))

    def _failed(self, r):
        self.live.discard(r)
        if 'ERR_ABORTED' not in (r.failure or ''):
            self._add('request', 'Request failed: %s (%s)' % (r.url, r.failure))

    def _response(self, r):
        if r.status >= 400:
            self._add('request', 'The server answered %d for %s' % (r.status, r.url))


async def settle(page, tracker, limit=25, quiet=700):
    """Fonts loaded, nothing being downloaded and the page still for 0.7 s."""
    t0 = time.time()
    while True:
        await page.evaluate('q => __gate.settle(q, 10000)', quiet)
        if not tracker.live or time.time() - t0 > limit:
            return
        await asyncio.sleep(0.1)


def failing(visit):
    return bool(visit.get('error') or visit.get('problems') or visit.get('new') or visit.get('lost') or visit.get('hover_new'))


def confirm(first, second):
    """A screen with failures is looked at twice. Only what both looks agree on is a failure; what showed up
    once (a page caught half-drawn on a busy machine) is listed as unstable and does not fail the run."""
    if 'error' in second:
        return first                            # could not look again: the first look stands
    if 'error' in first:
        second['unstable'] = ['could not be measured at the first look: %s' % first['error']]
        return second
    dropped = []

    def both(name, ident):
        if name not in first:
            return
        pool, keep = [ident(x) for x in second.get(name) or []], []
        for x in first[name]:
            if ident(x) in pool:
                pool.remove(ident(x))
                keep.append(x)
            else:
                dropped.append('%s: %s' % (name, ident(x)))
        first[name] = keep
    both('problems', lambda x: re.sub(r'localhost:\d+', 'localhost', x))
    both('new', lambda f: '%s «%s»' % (f['key'], f['label']))
    both('lost', lambda x: '%s «%s»' % tuple(x))
    both('hover_new', lambda f: '%s «%s»' % (f['key'], f['label']))
    if dropped:
        first['unstable'] = dropped
    return first


def slug(path):
    return re.sub(r'[^a-z0-9]+', '-', path.lower()).strip('-') or 'root'


class Run:
    def __init__(self, base_url, outdir, baseline, want, update=False, removes=(), ignore=(), jobs=2, max_routes=80, max_depth=3, log=print, browser='shell', most_opened=45):
        self.base, self.outdir, self.baseline = base_url.rstrip('/'), pathlib.Path(outdir), baseline
        self.want, self.update, self.removes, self.ignore = set(want), update, list(removes), list(ignore)
        self.jobs, self.max_routes, self.max_depth, self.log = jobs, max_routes, max_depth, log
        self.states, self.states_skipped, self.most_opened = [], 0, most_opened
        self.claimed, self.shots, self.browser, self.browser_name = {}, 0, browser, ''
        self.only_routes = None                  # set: only these screens (and their clicks) are looked at
        self.screen_limit = 600                  # seconds one screen may take before it counts as not measured

    # -------------------------------------------------------------- screenshots
    async def shot(self, page, name, spec=None):
        d = self.outdir / 'screenshots'
        d.mkdir(parents=True, exist_ok=True)
        self.shots += 1
        path = d / ('%s-%d.png' % (name[:90], self.shots))
        try:
            clip = await page.evaluate('s => __gate.mark(s)', spec) if spec else None
            if clip:
                await page.screenshot(path=str(path), clip=clip)
            else:
                await page.screenshot(path=str(path))
            await page.evaluate('__gate.unmark()')
            return str(path)
        except Exception as e:
            return 'screenshot failed: %s' % str(e).split('\n')[0][:120]

    # -------------------------------------------------------------- one route
    async def visit(self, page, tracker, req, depth, origin, linked_from=None):
        res = {'requested': req, 'depth': depth, 'origin': origin, 'from': linked_from}
        t0 = time.time()
        await page.goto('about:blank')
        tracker.reset()
        try:
            resp = await page.goto(self.base + req, wait_until='load', timeout=60000)
        except Exception as e:
            res['error'] = 'The page did not load: %s' % str(e).split('\n')[0][:200]
            return res
        try:
            await page.wait_for_function("() => { const r = document.getElementById('root') || document.body; return !!r && r.children.length > 0 }", timeout=15000)
            await page.wait_for_timeout(150)
        except Exception:
            pass
        bare = req.split('?')[0].rstrip('/') or '/'
        src = ' (linked from %s)' % linked_from if linked_from else ' (listed in the task file)'
        dead = 'The address %s%s does not open anything: the app falls back to /home.' % (req, src)

        def is_dead(path):
            return origin in ('task', 'link') and path.split('?')[0] == '/home' and bare not in ('/', '/home')
        early = await page.evaluate('location.pathname + location.search')
        if self.claimed.get(early, req) != req:
            res['alias_of'] = early
            if is_dead(early):
                res['problems'] = [dead]
            return res
        await settle(page, tracker)
        state = await page.evaluate('__gate.state()')
        path = state['path']
        if self.claimed.setdefault(path, req) != req:
            res['alias_of'] = path
            if is_dead(path):
                res['problems'] = [dead]
            return res
        res.update(path=path, state=state, links=await page.evaluate('__gate.links()'))

        # ---- starts: did it really open?
        problems = [text for _, text in tracker.problems]
        if resp is not None and resp.status >= 400:
            problems.insert(0, 'The server answered %d for this address.' % resp.status)
        if state['overlay']:
            problems.insert(0, 'Vite shows its error overlay: %s' % state['overlayText'])
        if state['text'] < 20 and not state['overlay']:
            problems.append('The page is blank (%d characters of text, %d elements).' % (state['text'], state['elements']))
        if is_dead(path):
            problems.append(dead)
        res['problems'], res['ignored'] = sorted(set(problems)), sorted(set(tracker.ignored))
        if res['problems']:
            res['problem_shot'] = await self.shot(page, slug(path) + '--did-not-open')

        # ---- not-broken
        if 'not-broken' in self.want:
            nb = await page.evaluate('__gate.notBroken()')
            res['openers'] = [] if self.update else await page.evaluate('__gate.openers()')
            findings = nb['findings']
            for f in findings:
                f['key'], f['label'] = finding_key(f), finding_label(f)
            res['findings'], res['coverage'] = findings, {'screens': nb['passes'], 'covered': round(nb['covered'], 2), 'scroller': nb['scroller']}
            res['new'], res['known'] = ratchet(findings, {} if self.update else with_debt(path, self.baseline.get('not-broken', {}).get(path, {})))
            if not self.update:
                owed = [f for f in res['new'] if debt_any(f['key'])]
                res['new'] = [f for f in res['new'] if not debt_any(f['key'])]
                res['known'] += len(owed)
            if not self.update:
                for f in res['new'][:12]:
                    by_box = f['kind'] in ('double-line', 'short-line', 'hscroll')
                    spec = {'box': f.get('box'), 'at': f.get('at', 0)} if by_box else {'ids': [f.get('el'), f.get('el2')]}
                    f['screenshot'] = await self.shot(page, '%s--%s' % (slug(path), f['kind']), spec)

        # ---- nothing-lost
        if 'nothing-lost' in self.want:
            res['inventory'] = tidy_inventory(await page.evaluate('__gate.inventory()'))
            base_inv = None if self.update else self.baseline.get('nothing-lost', {}).get(path)
            res['lost'] = lost_items(base_inv, res['inventory'], self.removes) if base_inv is not None else []
            if res['lost']:
                await page.evaluate('() => { if (__gate._scroller) __gate._scroller.scrollTop = 0 }')
                res['lost_shot'] = await self.shot(page, slug(path) + '--lost')

        # ---- clickable (last: it moves the mouse)
        if 'clickable' in self.want:
            cl = await page.evaluate('__gate.clickables()')
            dead, untestable = [], 0
            for c in cl['candidates']:
                pt = await page.evaluate('i => __gate.hoverPoint(i)', c['el'])
                if not pt:
                    untestable += 1
                    continue
                await page.mouse.move(1, 1)
                await page.evaluate('i => __gate.lookBefore(i)', c['el'])
                await page.mouse.move(pt['x'], pt['y'])
                changed = await page.evaluate('i => __gate.lookChanged(i)', c['el'])
                await page.mouse.move(1, 1)
                if not changed:
                    f = dict(c, kind='no-hover')
                    f['key'], f['label'] = finding_key(f), finding_label(f)
                    dead.append(f)
            res['hover'] = {'tried': len(cl['candidates']) - untestable, 'untestable': untestable, 'findings': dead}
            res['hover_new'], res['hover_known'] = ratchet(dead, {} if self.update else self.baseline.get('clickable', {}).get(path, {}))
            if not self.update:
                for f in res['hover_new'][:8]:
                    f['screenshot'] = await self.shot(page, slug(path) + '--no-hover', {'ids': [f['el']]})
        # ---- nothing-lost, second step (last of all: it clicks)
        if res.get('lost'):
            await self.unfold(page, tracker, res, path)
        res['seconds'] = round(time.time() - t0, 1)
        return res

    async def unfold(self, page, tracker, res, path, most=4):
        """Something that was on the screen is not seen now. If it is still in the page, inside something folded (a side
        menu closed on purpose, a closed section), open what folds it and look again: what comes back is folded, not
        lost, and is listed in res['folded'] instead. Proven by opening, never assumed: what stays unseen is still lost.
        A lost item that was not in the page at all comes back only as the other face of the toggle just clicked
        («Close sidebar» once «Open sidebar» was clicked, a control now aria-expanded="true"); anything else
        that is not in the page was deleted, and fails without a click."""
        every = tidy_inventory(await page.evaluate('__gate.inventory(true)'))
        in_page = {x for items in every.values() for x in items}
        pending = {x for _, x in res['lost']}
        folded_in = pending & in_page
        if not folded_in:
            return
        back, tried = {}, []
        for o in (await page.evaluate('__gate.foldOpeners()'))[:most]:
            pt = await page.evaluate('i => __gate.hoverPoint(i)', o['el'])
            if not pt:
                continue
            await page.mouse.click(pt['x'], pt['y'])
            await page.wait_for_timeout(60)
            await settle(page, tracker, quiet=350)
            tried.append(o['text'])
            if (await page.evaluate('location.pathname + location.search')) != path:
                break                                       # it left the screen: nothing more to learn here
            now = tidy_inventory(await page.evaluate('__gate.inventory()'))
            seen = {x for items in now.values() for x in items}
            toggles = {normalise.label(x) for x in await page.evaluate('__gate.expandedNames()')}
            for x in sorted(pending):
                if x in seen and (x in folded_in or x in toggles):
                    back[x] = o['text']
            pending -= set(back)
            if not pending & folded_in:
                break
        res['folded'] = [{'item': x, 'opened_by': back[x]} for x in sorted(back)]
        res['unfold_tried'] = tried
        res['lost'] = [(c, x) for c, x in res['lost'] if x not in back]
        if not res['lost']:
            res.pop('lost_shot', None)

    # -------------------------------------------------------------- what opens with a click
    async def open_state(self, page, tracker, st, origin):
        """A fresh load of st['route'], its clicks one after another, and the same detectors on what is there then.
        What the screen already had before the click is not told twice."""
        res, t0 = dict(st), time.time()
        await page.goto('about:blank')
        tracker.reset()
        await page.goto(self.base + st['route'], wait_until='load', timeout=60000)
        await page.wait_for_function("() => { const r = document.getElementById('root') || document.body; return !!r && r.children.length > 0 }", timeout=15000)
        await settle(page, tracker, quiet=450)
        for step in st['click']:
            el = await (page.evaluate('t => __gate.findText(t)', step) if isinstance(step, str) else page.evaluate('o => __gate.findOpener(o)', step))
            pt = await page.evaluate('i => __gate.hoverPoint(i)', el) if el is not None else None
            if not pt:
                res['gone'] = step if isinstance(step, str) else step['text']
                return res
            before = await page.evaluate('__gate.fingerprint()')
            await page.mouse.click(pt['x'], pt['y'])
            await page.wait_for_timeout(60)
            await settle(page, tracker, quiet=350)
        if await page.evaluate('__gate.fingerprint()') == before:
            res['nothing'] = True                       # it opened nothing
            return res
        path = await page.evaluate('location.pathname + location.search')
        if path != st['route']:
            if self.claimed.get(path, st['label']) != st['label'] and st['found_by'] == 'found':
                res['covered_by'] = path                # an address that is measured as a screen of its own
                return res
            self.claimed[path] = st['label']
        res['path'] = path
        noise = REPEATED_DEBT.get('opened_console', {}).get(section(path), []) if USE_DEBT else []
        res['problems'] = sorted({text for _, text in tracker.problems if not any(x in text for x in noise)})
        nb = await page.evaluate('__gate.notBroken(4)')
        findings = nb['findings']
        for f in findings:
            f['key'], f['label'] = finding_key(f), finding_label(f)
        had = to_base(origin.get('findings', []))
        res['new'], res['known'] = ratchet(findings, with_debt(path, had, opened=True))
        res['findings'] = ratchet(findings, had)[0]
        res['new'] = [f for f in res['new'] if not debt_any(f['key'])]
        res['known'] = len(res['findings']) - len(res['new'])
        for f in res['new'][:8]:
            by_box = f['kind'] in ('double-line', 'short-line', 'hscroll')
            spec = {'box': f.get('box'), 'at': f.get('at', 0)} if by_box else {'ids': [f.get('el'), f.get('el2')]}
            f['screenshot'] = await self.shot(page, '%s--%s' % (slug(st['label']), f['kind']), spec)
        if path != st['route']:
            res['openers'] = await page.evaluate('__gate.openers()')
        res['seconds'] = round(time.time() - t0, 1)
        return res

    def pick_states(self, screens, seen, cap):
        """At most `cap` openers per screen, one of each kind over the whole app: a button that is on ten screens
        is opened once, and so is the first row of a table that ten screens share."""
        out = []
        rank = getattr(self, 'rank', None) or {}
        for path in sorted(screens, key=lambda x: (rank.get(screens[x].get('requested', x), len(rank)), x)):
            n = 0
            for o in screens[path].get('openers', []):
                words = normalise.label(o['text'])
                key = (section(path), 'row', o['sig']) if o['kind'] == 'row' else (o['kind'] in ('menu', 'tab') or section(path), words)
                if n >= cap or key in seen:
                    continue
                seen.add(key)
                n += 1
                out.append((n, {'route': path, 'click': [o], 'label': '%s > opened by "%s"' % (path, o['text']), 'found_by': 'found', 'kind': o['kind']}))
        # the best opener of every screen first, then the second of each: if the limit cuts, it cuts the least useful
        out = [st for _, st in sorted(out, key=lambda x: x[0])]   # stable: screens closest to the change first
        return out

    async def opened(self, browser, measured, extra):
        """The states behind a click: the ones written in the task file and in states.json, the ones found on every
        screen, and one level more on the addresses that only a click leads to."""
        cap = 4 if self.most_opened <= 60 else 6
        seen, done, left = set(), [], self.most_opened
        todo = [dict(s, label='%s > opened by "%s"' % (s['route'], '" > "'.join(s['click']))) for s in extra] + self.pick_states(measured, seen, cap)
        for depth in (0, 1):
            self.states_skipped += max(0, len(todo) - left)
            queue, got = asyncio.Queue(), []
            for st in todo[:left]:
                queue.put_nowait(st)
            left -= min(left, len(todo))

            async def look(st):
                ctx = None
                try:
                    ctx = await new_context(browser)
                    page = await ctx.new_page()
                    return await self.open_state(page, Tracker(page, self.ignore), st, measured.get(st['route'], {}))
                except Exception as e:
                    return dict(st, error='The gate could not open this: %s' % str(e).split('\n')[0][:300])
                finally:
                    try:
                        if ctx:
                            await ctx.close()
                    except Exception:
                        pass

            async def work():
                while True:
                    try:
                        st = queue.get_nowait()
                    except asyncio.QueueEmpty:
                        return
                    v = await look(st)
                    if failing(v):
                        v = confirm(v, await look(st))
                    got.append(v)
            await asyncio.gather(*[work() for _ in range(self.jobs)])
            done += got
            self.log('   opened states, round %d: %d clicks, %d things measured' % (depth + 1, len(got), sum(1 for v in got if 'findings' in v)))
            fresh = {v['path']: v for v in got if v.get('openers') and v['path'] not in measured}
            todo = self.pick_states(fresh, seen, cap)
            measured = dict(measured, **fresh)
        return sorted(done, key=lambda v: v['label'])

    # -------------------------------------------------------------- a first load, so Vite has its modules ready
    async def warm(self, path='/home', limit=240):
        """Loads one screen and waits until it is still, then once more: a cold Vite server bundles its
        dependencies on the first visit and may reload the page meanwhile. Returns the seconds it took."""
        t0 = time.time()
        async with async_playwright() as p:
            browser = await launch(p, self.browser)
            for _ in range(2):
                ctx = await new_context(browser)
                page = await ctx.new_page()
                try:
                    await page.goto(self.base + path, wait_until='load', timeout=limit * 1000)
                    await page.wait_for_function("() => { const r = document.getElementById('root'); return !!r && r.children.length > 0 }", timeout=limit * 1000)
                    await page.evaluate('q => __gate.settle(q, 20000)', 700)
                except Exception:
                    pass
                await ctx.close()
            await browser.close()
        return round(time.time() - t0, 1)

    # -------------------------------------------------------------- the same clicks somewhere else
    async def reopen(self, states):
        """The same clicks (route and what to click) on this run's server; used on the starting point's server
        to tell what a click already showed before the change. Returns {label: result}."""
        out = {}
        async with async_playwright() as p:
            browser = await launch(p, self.browser)
            queue = asyncio.Queue()
            for st in states:
                queue.put_nowait(st)

            async def work():
                while True:
                    try:
                        st = queue.get_nowait()
                    except asyncio.QueueEmpty:
                        return
                    ctx = None
                    try:
                        ctx = await new_context(browser)
                        page = await ctx.new_page()
                        out[st['label']] = await self.open_state(page, Tracker(page, self.ignore), {k: st[k] for k in ('route', 'click', 'label', 'found_by')}, {})
                    except Exception as e:
                        out[st['label']] = {'error': str(e).split('\n')[0][:200]}
                    finally:
                        try:
                            if ctx:
                                await ctx.close()
                        except Exception:
                            pass
            await asyncio.gather(*[work() for _ in range(self.jobs)])
            await browser.close()
        return out

    # -------------------------------------------------------------- all routes
    async def go(self, seeds, task_states=()):
        """seeds: [(path, origin)] in priority order. Returns every visit, measured or not; `self.states` gets
        what was opened with a click."""
        visits, asked = [], set()
        async with async_playwright() as p:
            browser = await launch(p, self.browser)
            self.browser_name = browser.gate_name

            async def level(items):
                queue, done = asyncio.Queue(), []
                for it in items:
                    queue.put_nowait(it)

                async def look(req, depth, origin, src):
                    ctx = None
                    try:
                        # One fresh browser context per screen, closed as soon as it is measured, so memory
                        # stays flat. (A second page in the same context does not work: F0's table rows stay
                        # invisible there, their entrance animation never runs.)
                        ctx = await new_context(browser)
                        page = await ctx.new_page()
                        return await asyncio.wait_for(self.visit(page, Tracker(page, self.ignore), req, depth, origin, src), self.screen_limit)
                    except asyncio.TimeoutError:
                        return {'requested': req, 'depth': depth, 'origin': origin, 'from': src, 'error': 'The gate could not measure this route in %d s.' % self.screen_limit}
                    except Exception as e:
                        return {'requested': req, 'depth': depth, 'origin': origin, 'from': src, 'error': 'The gate could not measure this route: %s' % str(e).split('\n')[0][:300]}
                    finally:
                        try:
                            if ctx:
                                await ctx.close()
                        except Exception:
                            pass

                async def work(w):
                    while True:
                        try:
                            item = queue.get_nowait()
                        except asyncio.QueueEmpty:
                            return
                        v = await look(*item)
                        if failing(v) and not self.update:
                            v = confirm(v, await look(*item))
                        done.append(v)
                await asyncio.gather(*[work(i) for i in range(self.jobs)])
                return sorted(done, key=lambda r: r['requested'])

            frontier, depth, skipped = [], 0, []
            for path, origin in seeds:
                if path not in asked:
                    asked.add(path)
                    frontier.append((path, 0, origin, None))
            while frontier:
                got = await level(frontier)
                visits += got
                self.log('   depth %d: %d addresses opened, %d screens measured so far' % (depth, len(got), sum(1 for v in visits if 'path' in v)))
                depth += 1
                found = {}
                if depth <= self.max_depth:
                    for v in got:
                        for href in v.get('links', []):
                            link = href.split('#')[0]
                            link = link.rstrip('/') if len(link) > 1 and '?' not in link else link
                            if link and link not in asked and link not in found:
                                found[link] = v['path']
                frontier = []
                for link in sorted(found):
                    if len(asked) >= self.max_routes:
                        skipped.append(link)
                        continue
                    asked.add(link)
                    frontier.append((link, depth, 'link', found[link]))
            if 'not-broken' in self.want and not self.update and self.most_opened:
                standing = [s for s in STANDING if self.only_routes is None or s['route'] in self.only_routes]
                extra = [dict(s, found_by='task') for s in task_states] + [dict(route=s['route'], click=s['click'], found_by='standing') for s in standing]
                self.states = await self.opened(browser, {v['path']: v for v in visits if 'path' in v}, extra)
            await browser.close()
        return visits, sorted(skipped)
