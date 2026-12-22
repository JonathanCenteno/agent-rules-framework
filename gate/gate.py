#!/usr/bin/env python3
"""Delivery gate for the prototype: one command that says PASS or FAIL.

    python3 -I gate/gate.py [--task FILE.json] [--only CHECK_ID] [--update-baseline]

No model and no opinion: only things a machine can decide. It starts its own dev server, opens every
screen at 1440x900, compares what it finds with gate/baseline.json and fails only on NEW problems.
See gate/README.md.
"""
import argparse
import asyncio
import datetime
import hashlib
import json
import os
import pathlib
import re
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
import urllib.request

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))          # python3 -I does not add the script's folder

import approvals    # noqa: E402
import copy_rules   # noqa: E402
import only_f0      # noqa: E402
import onscreen     # noqa: E402
import scope        # noqa: E402

CHECKS = [
    ('starts', 'It starts: types pass, the server is up and every screen opens without errors'),
    ('only-f0', 'Only F0: no new hand-made controls, colours or sizes in src (outside src/kit)'),
    ('copy', 'Copy: the part of the writing guidelines a machine can judge (each message carries the rule\'s ID)'),
    ('not-broken', 'Nothing broken on screen: sideways scroll, cut or overlapping text, double lines, repeated titles, short lines; and the mistakes already corrected, also in what opens with a click'),
    ('nothing-lost', 'Nothing lost: headings, tabs, navigation, buttons and columns that were there are still there'),
    ('clickable', 'Clickable things react: rows and cards with a hand cursor change on hover'),
]
BROWSER_CHECKS = {'starts', 'not-broken', 'nothing-lost', 'clickable'}
PORTS = range(5230, 5250)
BASELINE_VERSION = 1


# ---------------------------------------------------------------------- small tools
def sh(cmd, **kw):
    return subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, **kw)


def commit():
    head = sh(['git', 'rev-parse', '--short', 'HEAD']).stdout.strip() or 'unknown'
    dirty = [line for line in sh(['git', 'status', '--porcelain']).stdout.splitlines() if line.strip()]
    return head + (' +%d local change%s' % (len(dirty), '' if len(dirty) == 1 else 's') if dirty else '')


def load_json(path, default):
    try:
        return json.loads(pathlib.Path(path).read_text(encoding='utf-8'))
    except FileNotFoundError:
        return default


def fail(where, what, how, shot=None):
    return {'where': where, 'what': what, 'how_to_fix': how, 'screenshot': shot}


def starts_fix(problem):
    if 'falls back to /home' in problem:
        return 'Point it at an address that exists: the routes are declared in src/App.tsx (old addresses in its MOVED table). If the screen is new, add its <Route> there.'
    if 'error overlay' in problem:
        return 'Fix the build error it shows (it names the file and the line), then reload.'
    if 'is blank' in problem:
        return 'Open the screen in the dev server: a blank page means its component threw while drawing, or the route draws nothing.'
    if 'Request failed' in problem or 'The server answered' in problem:
        return 'The page asks for a file that is not there: fix the path or add the file. Known noise that already exists on main goes in gate/ignore.json with its reason (design lead approves).'
    return 'Open the screen, fix the error and make sure the console is clean. Known noise that already exists on main goes in gate/ignore.json with its reason (design lead approves).'


# ---------------------------------------------------------------------- routes written in the source
def route_patterns(root):
    """The addresses the router declares: path="..." in src/App.tsx and path: "..." in src/nav.ts."""
    app = (root / 'src/App.tsx').read_text(encoding='utf-8')
    nav = (root / 'src/nav.ts').read_text(encoding='utf-8') if (root / 'src/nav.ts').exists() else ''
    return sorted(set(re.findall(r'\bpath="(/[^"]*)"', app)) | set(re.findall(r'\bpath:\s*"(/[^"]*)"', nav)))


def matches(path, pattern):
    """'/home/recent' matches '/home/*'; '/items/abc' matches '/items/:id'; '/help/x' does not match '/help'."""
    want, have = [s for s in pattern.split('/') if s], [s for s in path.split('/') if s]
    for i, seg in enumerate(want):
        if seg == '*':
            return True
        if i >= len(have) or (not seg.startswith(':') and seg != have[i]):
            return False
    return len(have) == len(want)


def source_routes(root):
    """Every address written literally in src that the router can serve, plus each declared route without parameters."""
    patterns, found = route_patterns(root), set()
    for p in patterns:
        base = re.sub(r'/\*$', '', p) or '/'
        if ':' not in base and '*' not in base:
            found.add(base)
    for f in sorted((root / 'src').rglob('*.ts*')):
        for m in re.finditer(r'["\'`](/[a-z0-9][a-z0-9/_-]*)["\'`]', f.read_text(encoding='utf-8', errors='replace')):
            lit = m.group(1).rstrip('/') or '/'
            if any(matches(lit, p) for p in patterns):
                found.add(lit)
    return sorted(found), patterns


# ---------------------------------------------------------------------- the dev server
def listening(port):
    for host in ('127.0.0.1', '::1'):
        try:
            with socket.create_connection((host, port), timeout=0.3):
                return True
        except OSError:
            pass
    return False


def answers(url, run_id):
    """True only when the server on that port is the one this run started (it knows this run's id)."""
    try:
        with urllib.request.urlopen(url + '/__gate_id', timeout=3) as r:
            return r.status == 200 and r.read().decode('utf-8', 'replace').strip() == run_id
    except Exception:
        return False


class Server:
    """The gate's own Vite server, on a free port between 5230 and 5249. Only this process is ever stopped."""

    def __init__(self, root, outdir, command=None, ports=PORTS, wait=180):
        self.root, self.log_path, self.proc, self.url, self.error = root, outdir / 'server.log', None, None, None
        self.command, self.wait = command, wait
        first = os.getpid() % len(ports)        # gates of other sessions start looking at a different port
        self.ports = list(ports)[first:] + list(ports)[:first]
        self.run_id = '%d-%d' % (os.getpid(), time.time() * 1000)
        # one dependency cache per checked folder, inside the gate's own folder (see vite.gate.config.mjs)
        self.env = dict(os.environ, GATE_RUN_ID=self.run_id, GATE_VITE_CACHE=str(HERE / '.cache' / ('vite-' + hashlib.sha1(str(root).encode()).hexdigest()[:10])))

    def start(self):
        for port in self.ports:
            if listening(port):
                continue
            cmd = self.command(port) if self.command else [str(self.root / 'node_modules/.bin/vite'), '--config', str(HERE / 'vite.gate.config.mjs'), '--port', str(port), '--strictPort']
            log = open(self.log_path, 'ab')
            self.proc = subprocess.Popen(cmd, cwd=self.root, env=self.env, stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, start_new_session=True)
            url, t0, told = 'http://localhost:%d' % port, time.time(), False
            while time.time() - t0 < self.wait:
                if self.proc.poll() is not None:
                    break
                if answers(url, self.run_id):
                    self.url = url
                    return True
                if not told and time.time() - t0 > 20:
                    print('   the server has not answered for 20 s; still waiting (it may be waiting for memory)...', flush=True)
                    told = True
                time.sleep(0.4)
            lines = [x.strip() for x in self.log_path.read_text(errors='replace').splitlines() if x.strip()]
            said = [x for x in lines if re.search(r'error|cannot|failed|not found|in use', x, re.I) and not x.startswith('at ')][:4]
            tail = ' | '.join(said or lines[-6:])[:900]
            if self.proc.poll() is None:
                self.stop()
                self.error = 'The dev server did not answer on %s within %d s. Last lines: %s' % (url, self.wait, tail)
                return False
            self.error = 'The dev server stopped right after starting (exit %s). Last lines: %s' % (self.proc.returncode, tail)
            if 'is already in use' not in tail and not listening(port):
                return False
        self.error = self.error or 'No free port between %d and %d.' % (self.ports[0], self.ports[-1])
        return False

    def stop(self):
        if self.proc and self.proc.poll() is None:
            try:
                os.killpg(self.proc.pid, signal.SIGTERM)
                self.proc.wait(timeout=8)
            except Exception:
                try:
                    os.killpg(self.proc.pid, signal.SIGKILL)
                except Exception:
                    pass
        self.proc = None


class MemoryWatch(threading.Thread):
    """Every 2 s, the memory in use by this run: the gate, its dev server and its browser, added up."""

    def __init__(self):
        super().__init__(daemon=True)
        self.peak_mb, self.halt = 0, threading.Event()

    def run(self):
        while not self.halt.wait(2):
            try:
                kids, rss = {}, {}
                for line in subprocess.run(['ps', '-axo', 'pid=,ppid=,rss='], capture_output=True, text=True).stdout.splitlines():
                    pid, ppid, kb = (int(x) for x in line.split())
                    kids.setdefault(ppid, []).append(pid)
                    rss[pid] = kb
                total, todo = 0, [os.getpid()]
                while todo:
                    pid = todo.pop()
                    total += rss.get(pid, 0)
                    todo += kids.get(pid, [])
                self.peak_mb = max(self.peak_mb, round(total / 1024))
            except Exception:
                pass


def run_tsc(root, timeout=600, tsc=None):
    """(ok, message). The project's own `tsc -b` (what `npx tsc -b` runs), from the given folder."""
    try:
        r = subprocess.run([str(tsc or root / 'node_modules/.bin/tsc'), '-b'], cwd=root, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return False, 'The type check did not finish in %d s.' % timeout
    except OSError as e:
        return False, 'The type check could not run: %s' % e
    if r.returncode == 0:
        return True, ''
    lines = [x for x in (r.stdout + r.stderr).splitlines() if x.strip()]
    return False, '%d line%s of type errors. First ones: %s' % (len(lines), '' if len(lines) == 1 else 's', ' | '.join(lines[:8])[:1500])


# ---------------------------------------------------------------------- the run
def assemble(want, checks, extra, visits, states, measured, baseline, removes, update, starts):
    """Turn what was measured on screen into the four on-screen checks (in place in `checks` and `extra`)."""
    # starts, per route
    ignored = set()
    for v in visits:
        where = v.get('path') or v['requested']
        if 'error' in v:
            starts.append(fail(where, v['error'], 'Open http://localhost:<port>%s in the dev server and fix what stops it from loading.' % v['requested']))
        for p in v.get('problems', []):
            starts.append(fail(where, p, starts_fix(p), v.get('problem_shot')))
        ignored |= set(v.get('ignored', []))
    for v in states:
        if 'error' in v:
            starts.append(fail(v['label'], v['error'], 'Open the screen, do the same click and fix what stops it.'))
        if 'gone' in v and v['found_by'] == 'task':
            starts.append(fail(v['label'], 'The task file asks to open this, but there is nothing to click that says «%s» there.' % v['gone'], 'Correct the words in "states" in the task file (they must be what is written on screen), or bring the piece back.'))
        for p in v.get('problems', []):
            starts.append(fail(v['label'], p, starts_fix(p)))
    if not measured and not starts:
        starts.append(fail('dev server', 'No screen could be opened.', 'Check that /home loads.'))
    if 'starts' in want:
        checks['starts'] = {'new': starts, 'known': 0}
        extra['starts'] = {'screens': len(measured), 'ignored_noise': sorted(re.sub(r'localhost:\d+', 'localhost:<port>', x) for x in ignored)}

    if 'not-broken' in want:
        new, known, kinds = [], 0, {}
        for p, v in sorted(measured.items()):
            known += v.get('known', 0)
            for f in v.get('findings', []):
                kinds[f['kind']] = kinds.get(f['kind'], 0) + 1
            for f in v.get('new', []):
                what, how = onscreen.describe(f)
                new.append(dict(fail(p + ('  «%s»' % f['text'][:60] if f.get('text') else ''), '%s: %s' % (onscreen.KIND_NAMES[f['kind']], what), how, f.get('screenshot')), key=f['key']))
        opened_kinds = {}
        for v in states:
            known += v.get('known', 0)
            for f in v.get('findings', []):
                opened_kinds[f['kind']] = opened_kinds.get(f['kind'], 0) + 1
            for f in v.get('new', []):
                what, how = onscreen.describe(f)
                new.append(dict(fail(v['label'] + ('  «%s»' % f['text'][:60] if f.get('text') else ''), '%s: %s' % (onscreen.KIND_NAMES[f['kind']], what), how, f.get('screenshot')), key=f['key'], opened=v['path']))
        checks['not-broken'] = {'new': [] if update else new, 'known': known + (len(new) if update else 0)}
        extra['not-broken'] = {'by_kind': kinds, 'by_kind_opened': opened_kinds, 'screens_scrolled': sum(1 for v in measured.values() if v.get('coverage', {}).get('screens', 1) > 1),
                               'screens_not_fully_covered': sorted(p for p, v in measured.items() if v.get('coverage', {}).get('covered', 1) < 0.999)}

    if 'clickable' in want:
        new, known, tried, untestable = [], 0, 0, 0
        for p, v in sorted(measured.items()):
            h = v.get('hover', {})
            tried += h.get('tried', 0)
            untestable += h.get('untestable', 0)
            known += v.get('hover_known', 0)
            for f in v.get('hover_new', []):
                what, how = onscreen.describe(f)
                new.append(fail('%s  «%s»' % (p, f.get('text', '')[:60]), what, how, f.get('screenshot')))
        checks['clickable'] = {'new': [] if update else new, 'known': known + (len(new) if update else 0)}
        extra['clickable'] = {'tried': tried, 'could_not_reach': untestable}

    if 'nothing-lost' in want:
        new, items = [], 0
        for p, v in sorted(measured.items()):
            items += sum(len(x) for x in v.get('inventory', {}).values())
            for cat, label in v.get('lost', []):
                new.append(fail('%s  «%s»' % (p, label), 'The %s «%s» was on this screen and is gone (numbers read as #, dates as <day>/<month>).' % (cat[:-1] if cat != 'navigation' else 'navigation item', label),
                                'Put it back. If the task asked to remove it, add its text to "removes" in the task file and pass it with --task.', v.get('lost_shot')))
        if not update:
            for r in baseline.get('routes', []):
                if r in measured or r in removes:
                    continue
                asked = baseline.get('requested_of', {}).get(r, r)
                v = next((x for x in visits if x['requested'] in (r, asked)), {})
                now = 'it now leads to %s' % v['alias_of'] if 'alias_of' in v else v.get('error', 'it was not opened')
                new.append(fail(r, 'The screen %s was there and is gone: %s.' % (r, now), 'Restore the route. If the task asked to remove this screen, add "%s" to "removes" in the task file.' % r))
        checks['nothing-lost'] = {'new': [] if update else new, 'known': 0}
        extra['nothing-lost'] = {'items_watched': items, 'screens': len(measured), 'new_screens_not_in_baseline': sorted(set(measured) - set(baseline.get('routes', []))) if not update else [],
                                 'folded': {p: v['folded'] for p, v in sorted(measured.items()) if v.get('folded')}}


def build_checks(a, baseline, task, outdir, log):
    want = [c for c, _ in CHECKS if a.only in (None, c)]
    removes, checks, extra = list(task.get('removes', [])), {}, {}
    update = a.update_baseline

    # ---- only-f0 (no browser)
    static_now = None
    if 'only-f0' in want:
        log('only-f0: reading src ...')
        static_now, index = only_f0.scan_tree(ROOT), only_f0.F0Index(ROOT)
        new, known = only_f0.compare(static_now, {} if update else baseline.get('only-f0', {}), index)
        if index.missing:
            new.append(fail('gate/only_f0.py', 'The installed F0 no longer exports: %s. The advice in this check names pieces that do not exist.' % ', '.join(sorted(index.missing)), 'Update the advice in gate/only_f0.py (RULES) to the current F0 names.'))
        checks['only-f0'] = {'new': [] if update else new, 'known': known + (len(new) if update else 0)}
        extra['only-f0'] = {'by_rule': only_f0.debt_by_rule(static_now), 'files': len(static_now)}

    # ---- copy (no browser)
    if 'copy' in want:
        log('copy: reading the texts in src ...')
        new, known = copy_rules.compare(copy_rules.scan_tree(ROOT))
        checks['copy'] = {'new': [] if update else new, 'known': known + (len(new) if update else 0)}

    # ---- everything that needs the app running
    visits, skipped, measured, states, run = [], [], {}, [], None
    if BROWSER_CHECKS & set(want):
        starts = []
        if 'starts' in want:
            log('starts: type check (tsc -b) ...')
            ok, msg = run_tsc(ROOT)
            if not ok:
                starts.append(fail('npx tsc -b', msg, 'Fix the type errors; run `npx tsc -b` until it prints nothing.'))
        src_routes, patterns = source_routes(ROOT)
        seeds = [(r, 'task') for r in task.get('routes', [])] + [('/home', 'home')] + [(r, 'source') for r in src_routes]
        if not update:
            seeds += [(r, 'baseline') for r in baseline.get('routes', [])]
        log('starting the dev server ...')
        server = Server(ROOT, outdir)

        def stopped(signum, _frame):            # stop the server, then leave at once; the browser closes with us
            server.stop()
            print('\nstopped by signal %d; the dev server of this run was stopped' % signum, flush=True)
            os._exit(128 + signum)
        signal.signal(signal.SIGTERM, stopped)
        signal.signal(signal.SIGINT, stopped)
        try:
            if not server.start():
                how = 'From %s, run `node_modules/.bin/vite --config %s --port 5230 --strictPort` by hand and fix what it prints (usually a broken vite.config.ts or a missing package in node_modules). A server of another session is never touched by the gate.' % (ROOT, HERE / 'vite.gate.config.mjs')
                starts.append(fail('dev server', server.error, how))
                for c in BROWSER_CHECKS & set(want):
                    checks[c] = {'new': list(starts) if c == 'starts' else [fail('dev server', 'This check could not run because the dev server did not start. %s' % server.error, how)], 'known': 0}
            else:
                log('server up at %s; opening the screens (%d workers) ...' % (server.url, a.jobs))
                run = onscreen.Run(server.url, outdir, baseline, want, update=update, removes=removes, ignore=load_json(HERE / 'ignore.json', []), jobs=a.jobs, max_routes=a.max_routes, log=log, browser=a.browser, most_opened=a.open)
                visits, skipped = asyncio.run(run.go(seeds, task.get('states', [])))
                extra['browser'] = run.browser_name
        finally:
            server.stop()
        measured = {v['path']: v for v in visits if 'path' in v}
        extra['routes'] = [{'path': p, 'opened_as': v['requested'], 'found_by': v['origin'], 'depth': v['depth'], 'seconds': v.get('seconds')} for p, v in sorted(measured.items())]
        extra['same_screen'] = {v['requested']: v['alias_of'] for v in visits if 'alias_of' in v}
        extra['skipped_over_the_cap'] = skipped
        states = run.states if run else []
        extra['opened'] = [{'what': v['label'], 'found_by': v['found_by'], 'seconds': v.get('seconds'), 'result': v.get('error') or ('not there: «%s»' % v['gone'] if 'gone' in v else 'nothing opened' if v.get('nothing') else 'same as the screen %s' % v['covered_by'] if 'covered_by' in v else 'measured')} for v in states]
        extra['opened_over_the_cap'] = run.states_skipped if run else 0
        extra['unstable'] = {v.get('path') or v['requested']: v['unstable'] for v in visits if v.get('unstable')}
        extra['unstable'].update({v['label']: v['unstable'] for v in states if v.get('unstable')})
        extra['declared_route_patterns'] = patterns

        if server.url:
            assemble(want, checks, extra, visits, states, measured, baseline, removes, update, starts)
    return want, checks, extra, measured, static_now


# ---------------------------------------------------------------------- default mode: against the starting point
def _norm_problem(x):
    return re.sub(r'localhost:\d+', 'localhost', re.sub(r'\?t=\d+|\?v=[0-9a-f]+', '', x))


def _tsc_lines(msg):
    """Type errors without their line numbers, so the same error a few lines further down is still the same."""
    return {re.sub(r'\(\d+,\d+\)', '', x).strip() for x in msg.split(' | ') if 'error TS' in x}


def build_change(a, task, outdir, log):
    """Every check, on what the change touched only, compared with the change's own starting point, which is
    worked out now from git (nothing stored). Returns (want, checks, extra, scope_info) or None when no starting
    point can be found."""
    want = [c for c, _ in CHECKS if a.only in (None, c)]
    removes, checks, extra = list(task.get('removes', [])), {}, {}
    start = scope.find_base(ROOT, a.base)
    if 'error' in start:
        print(start['error'])
        return None
    sha = start['sha']
    files = scope.changed_files(ROOT, sha)
    info = {'mode': 'starting point', 'start': {'commit': start['short'], 'from': start['ref'], 'commits_since': start['ahead'], 'candidates': start.get('tried', [])},
            'files_changed': ['%s (%s)' % (f['path'], f['status']) for f in files], 'files_checked': {}, 'screens': [], 'screens_left_out': [], 'old': []}
    log('starting point: %s (merge-base with %s, %d commit%s since); %d file%s changed' % (start['short'], start['ref'], start['ahead'], '' if start['ahead'] == 1 else 's', len(files), '' if len(files) == 1 else 's'))
    onscreen.USE_DEBT = False

    def old(check, where, what):
        info['old'].append({'check': check, 'where': where, 'what': what})

    now_texts, then_texts = {}, {}
    for f in files:
        if f['status'] == 'deleted' or not f['path'].startswith('src/') or not f['path'].endswith(('.ts', '.tsx', '.css')):
            continue
        try:
            now_texts[f['path']] = (ROOT / f['path']).read_text(encoding='utf-8', errors='replace')
        except OSError:
            continue
        was = scope.text_at(ROOT, sha, f['old'])
        if was is not None:
            then_texts[f['path']] = (f['old'], was)

    # ---- only-f0 (no browser): the changed files, against the same files at the start
    if 'only-f0' in want:
        index = only_f0.F0Index(ROOT)
        current = {rel: r for rel, r in ((rel, only_f0.scan_file(rel, t)) for rel, t in now_texts.items()) if r}
        before = {rel: {rule: [o['snippet'] for o in occ] for rule, occ in only_f0.scan_file(o, t).items()} for rel, (o, t) in then_texts.items()}
        new, known = only_f0.compare(current, before, index, use_debt=False, word='at the start it had')
        # a piece of our own passes when the change wrote it down in the list of candidates for F0
        lists = sorted({only_f0.CANDIDATES} | {str(p.relative_to(ROOT)) for p in (ROOT / 'docs/missing-in-f0').glob('*.md')})
        entries = only_f0.candidates_text(lambda f: (ROOT / f).read_text(encoding='utf-8', errors='replace') if (ROOT / f).is_file() else '', lists)
        own = [x for x in new if x['what'].startswith('own-piece:')]
        # a piece that only moved to another file is not new
        moved = []
        if own:
            for f in files:
                was = scope.text_at(ROOT, sha, f['old']) if (f['old'] or '').startswith('src/') and f['old'].endswith(('.tsx', '.css')) else None
                if was:
                    left_here = [o['snippet'] for o in current.get(f['path'], {}).get('own-piece', [])] if f['status'] != 'deleted' else []
                    for o in only_f0.scan_file(f['old'], was).get('own-piece', []):
                        if o['snippet'] in left_here:
                            left_here.remove(o['snippet'])
                        else:
                            moved.append(o['snippet'])
        info['own_pieces'] = []
        for x in own:
            piece, file = x['what'].split('  |  ', 1)[1], x['where'].rsplit(':', 1)[0]
            if piece in moved:
                moved.remove(piece)
                new.remove(x)
                continue
            yes, why = approvals.approval(file, piece)
            listed = only_f0.is_listed(x['where'], piece, entries)
            info['own_pieces'].append({'where': x['where'], 'piece': piece, 'listed': listed, 'approved': yes})
            if yes and listed:
                new.remove(x)
            else:
                x['what'] += '  |  ' + (why if not yes else 'approved, but not in %s with its reason' % only_f0.CANDIDATES)
        if index.missing:
            new.append(fail('gate/only_f0.py', 'The installed F0 no longer exports: %s. The advice in this check names pieces that do not exist.' % ', '.join(sorted(index.missing)), 'Update the advice in gate/only_f0.py (RULES) to the current F0 names.'))
        checks['only-f0'] = {'new': new, 'known': known}
        info['files_checked']['only-f0'] = sorted(now_texts)
        fresh = {}
        for x in new:
            fresh[(x['where'].rsplit(':', 1)[0], x['what'].split(':')[0])] = fresh.get((x['where'].rsplit(':', 1)[0], x['what'].split(':')[0]), 0) + 1
        for rel, rules in sorted(current.items()):
            for rule, occ in rules.items():
                kept = len(occ) - fresh.get((rel, rule), 0)
                if kept > 0:
                    old('only-f0', rel, '%d x %s (already at the start)' % (kept, rule))

    # ---- copy (no browser)
    if 'copy' in want:
        current = copy_rules.scan_files(now_texts)
        before = copy_rules.scan_files({rel: t for rel, (o, t) in then_texts.items()})
        debt = {rule: {text: len(places) for text, places in texts.items()} for rule, texts in before.items()}
        new, known = copy_rules.compare(current, debt)
        checks['copy'] = {'new': new, 'known': known}
        info['files_checked']['copy'] = sorted(rel for rel, t in now_texts.items() if copy_rules.counted(rel, t))
        for rule, texts in sorted(current.items()):
            for text, places in sorted(texts.items()):
                k = min(len(places), debt.get(rule, {}).get(text, 0))
                if k:
                    old('copy', ', '.join(sorted({p['file'] for p in places})), '%s «%s» (already at the start%s)' % (copy_rules.RULES[rule][0], text[:80], ', %d times' % k if k > 1 else ''))

    # ---- on screen: the touched screens, side by side with the same screens at the start
    browser_want = BROWSER_CHECKS & set(want)
    visits, states, measured = [], [], {}
    if browser_want:
        starts = []
        start_dir = scope.base_tree(ROOT, sha, log)
        tsc_box = {}
        tsc_thread = None
        if 'starts' in want:
            log('starts: type check (tsc -b), while the screens are opened ...')
            tsc_thread = threading.Thread(target=lambda: tsc_box.update(r=run_tsc(ROOT)), daemon=True)
            tsc_thread.start()

        def tsc_verdict():
            if not tsc_thread:
                return
            tsc_thread.join()
            ok, msg = tsc_box.get('r', (False, 'The type check did not run.'))
            if not ok:
                log('   type errors; checking whether the starting point already had them ...')
                ok0, msg0 = run_tsc(start_dir)
                fresh_errors = _tsc_lines(msg) - _tsc_lines(msg0) if not ok0 else _tsc_lines(msg) or {msg}
                if fresh_errors or ok0:
                    starts.append(fail('npx tsc -b', msg, 'Fix the type errors; run `npx tsc -b` until it prints nothing.'))
                else:
                    old('starts', 'npx tsc -b', 'the same type errors were already at the start: %s' % msg[:300])
            log('starts: type check done (%s)' % ('passes' if ok else 'type errors'))
        addresses = sorted(set(source_routes(ROOT)[0]) | set(source_routes(start_dir)[0]))
        picked, left, sinfo = scope.screens_for_change(ROOT, start_dir, files, addresses, task.get('routes', []), limit=a.max_screens)
        info['screens'] = [{'address': x, 'why': w} for x, w in picked]
        info['screens_left_out'] = [{'address': x, 'why': w} for x, w in left]
        info['drawn_around_every_screen'] = sinfo.get('global', False)
        extra['declared_route_patterns'] = route_patterns(ROOT)
        if not picked:
            tsc_verdict()
            log('no screen draws a changed file: nothing to open')
            for c in browser_want:
                checks[c] = {'new': list(starts) if c == 'starts' else [], 'known': 0}
            extra['routes'] = []
            return want, checks, extra, info
        seeds = [(x, 'task' if w == 'listed in the task' else 'change') for x, w in picked]
        log('%d screen%s touched: %s' % (len(seeds), '' if len(seeds) == 1 else 's', ', '.join(x for x, _ in seeds)))
        here, there = Server(ROOT, outdir), Server(start_dir, outdir / 'start')
        (outdir / 'start').mkdir(exist_ok=True)

        def stopped(signum, _frame):
            here.stop()
            there.stop()
            print('\nstopped by signal %d; the dev servers of this run were stopped' % signum, flush=True)
            os._exit(128 + signum)
        signal.signal(signal.SIGTERM, stopped)
        signal.signal(signal.SIGINT, stopped)
        try:
            # the starting point shares node_modules with the change: it starts from the change's bundled
            # dependencies instead of bundling them again (Vite checks they still fit and redoes them if not)
            for have, need in ((here, there), (there, here)):
                if not pathlib.Path(need.env['GATE_VITE_CACHE']).exists() and pathlib.Path(have.env['GATE_VITE_CACHE']).exists():
                    shutil.copytree(have.env['GATE_VITE_CACHE'], need.env['GATE_VITE_CACHE'], symlinks=True)
            ignore = load_json(HERE / 'ignore.json', [])

            def up(srv, name):
                """Start one dev server and load one screen on it; (ok, error checks)."""
                if not srv.start():
                    how = 'From %s, run `node_modules/.bin/vite --config %s --port 5230 --strictPort` by hand and fix what it prints.' % (srv.root, HERE / 'vite.gate.config.mjs')
                    for c in browser_want:
                        checks[c] = {'new': [fail('dev server (%s)' % name, ('' if c == 'starts' else 'This check could not run because the dev server did not start. ') + srv.error, how)], 'known': 0}
                    return False
                log('   %s: dev server at %s, first load %s s' % (name, srv.url, asyncio.run(onscreen.Run(srv.url, outdir, {}, [], browser=a.browser).warm())))
                return True
            # one dev server at a time (memory): first the starting point, then the change
            log('the starting point: opening %d screen%s ...' % (len(seeds), '' if len(seeds) == 1 else 's'))
            if not up(there, 'the starting point'):
                return want, checks, extra, info
            run0 = onscreen.Run(there.url, outdir / 'start', {}, want, update=True, ignore=ignore, jobs=a.jobs, max_routes=len(seeds) + 2, max_depth=0, log=log, browser=a.browser, most_opened=0)
            run0.only_routes = {x for x, _ in seeds}
            run0.screen_limit = 180
            visits0, _ = asyncio.run(run0.go(seeds, []))
            again = [(v['requested'], v['origin']) for v in visits0 if 'error' in v]
            if again:
                log('   %d screen%s of the starting point could not be measured; once more ...' % (len(again), '' if len(again) == 1 else 's'))
                run0.claimed = {k: v for k, v in run0.claimed.items() if k not in {x for x, _ in again}}
                more, _ = asyncio.run(run0.go(again, []))
                visits0 = [v for v in visits0 if 'error' not in v] + more
            extra['start_not_measured'] = {v['requested']: v['error'] for v in visits0 if 'error' in v}
            there.stop()                          # memory: one dev server at a time from here on
            m0 = {v['path']: v for v in visits0 if 'path' in v}
            baseline = {'routes': sorted(m0), 'requested_of': {p: v['requested'] for p, v in m0.items()},
                        'not-broken': {p: onscreen.to_base(v.get('findings', [])) for p, v in m0.items()},
                        'clickable': {p: onscreen.to_base(v.get('hover', {}).get('findings', [])) for p, v in m0.items()},
                        'nothing-lost': {p: v['inventory'] for p, v in m0.items() if 'inventory' in v}}
            problems0 = {}
            for v in visits0:
                problems0.setdefault(v['requested'], set()).update(_norm_problem(x) for x in v.get('problems', []))
            log('the change: opening the same screens and what opens with a click there ...')
            if not up(here, 'the change'):
                return want, checks, extra, info
            run = onscreen.Run(here.url, outdir, baseline, want, update=False, removes=removes, ignore=ignore, jobs=a.jobs, max_routes=len(seeds) + 2, max_depth=0, log=log, browser=a.browser, most_opened=a.open)
            run.only_routes = {x for x, _ in seeds}
            run.rank = {x: i for i, (x, _) in enumerate(seeds)}
            run.screen_limit = 180
            visits, skipped = asyncio.run(run.go(seeds, task.get('states', [])))
            states = run.states
            extra['browser'] = run.browser_name
            # what a click shows: the same click at the start, and what it already showed there is old
            doubtful = [v for v in states if v.get('new') or v.get('problems')]
            if doubtful:
                log('   %d opened thing%s with findings: the same click at the starting point ...' % (len(doubtful), '' if len(doubtful) == 1 else 's'))
                here.stop()
                then = {}
                if there.start():
                    run2 = onscreen.Run(there.url, outdir / 'start', {}, want, update=False, ignore=ignore, jobs=a.jobs, log=log, browser=a.browser)
                    asyncio.run(run2.warm(limit=120))
                    then = asyncio.run(run2.reopen(doubtful))
                    there.stop()
                else:
                    log('   the starting point did not start again: %s' % there.error)
                for v in doubtful:
                    v0 = then.get(v['label'], {})
                    pool = ['%s «%s»' % (f['key'], f['label']) for f in v0.get('findings', [])]
                    keep = []
                    for f in v.get('new', []):
                        ident = '%s «%s»' % (f['key'], f['label'])
                        if ident in pool:
                            pool.remove(ident)
                            old('not-broken', v['label'], '%s: %s (the same click showed it at the start)' % (onscreen.KIND_NAMES[f['kind']], onscreen.describe(f)[0][:200]))
                        else:
                            keep.append(f)
                    v['new'] = keep
                    p0 = {_norm_problem(x) for x in v0.get('problems', [])}
                    for x in [x for x in v.get('problems', []) if _norm_problem(x) in p0]:
                        old('starts', v['label'], x + ' (also at the start)')
                    v['problems'] = [x for x in v.get('problems', []) if _norm_problem(x) not in p0]
        finally:
            here.stop()
            there.stop()
            tsc_verdict()
        # problems on a screen that the same screen had at the start are old
        for v in visits:
            p0 = problems0.get(v['requested'], set())
            for x in [x for x in v.get('problems', []) if _norm_problem(x) in p0]:
                old('starts', v.get('path') or v['requested'], x + ' (also at the start)')
            v['problems'] = [x for x in v.get('problems', []) if _norm_problem(x) not in p0]
            for f in v.get('findings', []):
                if f not in v.get('new', []):
                    old('not-broken', v.get('path', v['requested']), '%s: %s' % (onscreen.KIND_NAMES[f['kind']], onscreen.describe(f)[0][:200]))
            for f in v.get('hover', {}).get('findings', []):
                if f not in v.get('hover_new', []):
                    old('clickable', v.get('path', v['requested']), onscreen.describe(f)[0][:200])
        measured = {v['path']: v for v in visits if 'path' in v}
        extra['routes'] = [{'path': p, 'opened_as': v['requested'], 'found_by': v['origin'], 'depth': v['depth'], 'seconds': v.get('seconds')} for p, v in sorted(measured.items())]
        extra['routes_at_start'] = [{'path': p, 'opened_as': v['requested'], 'seconds': v.get('seconds')} for p, v in sorted(m0.items())]
        extra['same_screen'] = {v['requested']: v['alias_of'] for v in visits if 'alias_of' in v}
        extra['opened'] = [{'what': v['label'], 'found_by': v['found_by'], 'seconds': v.get('seconds'), 'result': v.get('error') or ('not there: «%s»' % v['gone'] if 'gone' in v else 'nothing opened' if v.get('nothing') else 'same as the screen %s' % v['covered_by'] if 'covered_by' in v else 'measured')} for v in states]
        extra['opened_over_the_cap'] = run.states_skipped
        extra['unstable'] = {v.get('path') or v['requested']: v['unstable'] for v in visits if v.get('unstable')}
        extra['unstable'].update({v['label']: v['unstable'] for v in states if v.get('unstable')})
        assemble(want, checks, extra, visits, states, measured, baseline, removes, False, starts)
    return want, checks, extra, info



def new_baseline(old, want, measured, static_now):
    b = dict(old)
    b.update(version=BASELINE_VERSION, commit=commit(), created=datetime.datetime.now().strftime('%Y-%m-%d %H:%M'), viewport='1440x900')
    if 'only-f0' in want and static_now is not None:
        b['only-f0'] = only_f0.to_baseline(static_now)
    if measured:
        b['routes'] = sorted(measured)
        if 'not-broken' in want:
            b['not-broken'] = {p: onscreen.to_base(v['findings']) for p, v in sorted(measured.items()) if v.get('findings')}
        if 'clickable' in want:
            b['clickable'] = {p: onscreen.to_base(v['hover']['findings']) for p, v in sorted(measured.items()) if v.get('hover', {}).get('findings')}
        if 'nothing-lost' in want:
            b['nothing-lost'] = {p: v['inventory'] for p, v in sorted(measured.items()) if 'inventory' in v}
    return b


def report(result, extra, limit=12, scope_info=None):
    out = ['', 'DELIVERY GATE   commit %s   screens %s   opened with a click %d   %d s   peak memory %d MB' % (result['commit'], len(extra.get('routes', [])) or '-', sum(1 for v in extra.get('opened', []) if v['result'] == 'measured'), result['seconds'], result.get('peak_memory_mb', 0))]
    if scope_info:
        st = scope_info['start']
        out.append('  Compared with the starting point %s (where this change grew from: merge-base with %s, %d commit%s ago), worked out now; nothing stored.' % (st['commit'], st['from'], st['commits_since'], '' if st['commits_since'] == 1 else 's'))
        out.append('  Files changed: %d. Screens opened, here and at the start: %s' % (len(scope_info['files_changed']), ', '.join(x['address'] for x in scope_info['screens']) or 'none (no changed file is drawn on a screen)'))
    debt = 'already there at the start' if scope_info else 'known debt'
    for c in result['checks']:
        n = len(c['new_failures'])
        out.append('  %s  %-13s %s' % ('PASS' if c['passed'] else 'FAIL', c['id'], ('%d new problem%s' % (n, '' if n == 1 else 's') if n else 'nothing new') + ('   (%s: %d)' % (debt, c['known_debt']) if c['known_debt'] else '')))
        for f in c['new_failures'][:limit]:
            out.append('        - %s' % f['where'])
            out.append('          %s' % f['what'])
            out.append('          Fix: %s' % f['how_to_fix'])
            if f.get('screenshot'):
                out.append('          Picture: %s' % f['screenshot'])
        if n > limit:
            out.append('        ... and %d more in result.json' % (n - limit))
    if extra.get('skipped_over_the_cap'):
        out.append('  NOTE: %d linked addresses were not opened (cap of --max-routes): %s' % (len(extra['skipped_over_the_cap']), ', '.join(extra['skipped_over_the_cap'][:8])))
    if extra.get('opened_over_the_cap'):
        out.append('  NOTE: %d more things to open were left out (cap for time); they are not counted.' % extra['opened_over_the_cap'])
    for v in extra.get('opened', []):
        if v['found_by'] == 'standing' and v['result'].startswith('not there'):
            out.append('  NOTE: gate/states.json asks to open %s: %s' % (v['what'], v['result']))
    for where, items in sorted(extra.get('unstable', {}).items()):
        out.append('  NOTE: %s gave %d finding%s at the first look that the second look did not confirm; not counted: %s' % (where, len(items), '' if len(items) == 1 else 's', '; '.join(items)[:300]))
    for where, items in sorted(extra.get('nothing-lost', {}).get('folded', {}).items()):
        by = sorted({x['opened_by'] for x in items})
        out.append('  NOTE: %s hides %d item%s in something folded; opening «%s» brought %s back, so %s not lost: %s' % (where, len(items), '' if len(items) == 1 else 's', '», «'.join(by), 'it' if len(items) == 1 else 'them', 'it is' if len(items) == 1 else 'they are', ', '.join(x['item'] for x in items)[:200]))
    fresh = extra.get('nothing-lost', {}).get('new_screens_not_in_baseline')
    if fresh:
        out.append('  NOTE: %d screen%s %s (everything found there counts as new): %s' % (len(fresh), '' if len(fresh) == 1 else 's', 'did not exist at the starting point' if scope_info else 'not in the baseline yet', ', '.join(fresh[:8])))
    for where, why in sorted(extra.get('start_not_measured', {}).items()):
        out.append('  NOTE: %s could not be opened at the starting point (%s): what is found there now counts as new.' % (where, why[:160]))
    for x in [x for x in (scope_info or {}).get('own_pieces', []) if x['listed'] and x['approved']]:
        out.append('  NOTE: new piece of our own, approved by the design lead: %s (%s). Their words: «%s». Whoever checks: read them in the chat and the reason in %s, and say whether both hold for this piece.' % (x['piece'], x['where'], x['approved']['words'][:200], only_f0.CANDIDATES))
    if scope_info and scope_info.get('screens_left_out'):
        left = scope_info['screens_left_out']
        out.append('  NOTE: %d more address%s the change may reach were not opened (cap of --max-screens): %s' % (len(left), '' if len(left) == 1 else 'es', ', '.join(x['address'] for x in left[:8])))
    bad = [c['id'] for c in result['checks'] if not c['passed']]
    out.append('RESULT: %s' % ('PASS' if not bad else 'FAIL (%s)' % ', '.join(bad)))
    return '\n'.join(out)


def task_file_for(root, task):
    """The circuit passes only removes.json; a task copy (DIR/t-ID) also has DIR/tasks/ID.json, whose
    `routes` and `states` say which screens and clicks the task is about."""
    if root.name.startswith('t-'):
        f = root.parent / 'tasks' / (root.name[2:] + '.json')
        t = load_json(f, {}) if f.exists() else {}
        if isinstance(t, dict):
            merged = dict(task)
            for k in ('routes', 'states', 'removes'):
                if t.get(k):
                    merged[k] = list(task.get(k, [])) + [x for x in t[k] if x not in task.get(k, [])]
            return merged
    return task


def main_change(a, task, outdir, t0):
    def log(msg):
        print('[%4ds] %s' % (time.time() - t0, msg), flush=True)
    task = task_file_for(ROOT, task)
    memory = MemoryWatch()
    memory.start()
    got = build_change(a, task, outdir, log)
    memory.halt.set()
    if got is None:
        return 2
    want, checks, extra, info = got
    result = {'passed': True, 'commit': commit(), 'root': str(ROOT), 'seconds': 0, 'peak_memory_mb': memory.peak_mb, 'checks': []}
    for cid, name in CHECKS:
        if cid in want:
            c = checks.get(cid, {'new': [fail('gate', 'This check did not run.', 'See the messages above.')], 'known': 0})
            result['checks'].append({'id': cid, 'name': name, 'passed': not c['new'], 'new_failures': c['new'], 'known_debt': c['known']})
    result['passed'] = all(c['passed'] for c in result['checks'])
    result['seconds'] = round(time.time() - t0)
    result.update(task=task, baseline={'file': None, 'commit': info['start']['commit'], 'created': 'worked out at run time from git (merge-base with %s)' % info['start']['from'], 'kind': 'starting point'}, details=extra, scope=info)
    print(report(result, extra, scope_info=info))
    (outdir / 'result.json').write_text(json.dumps(result, indent=1, ensure_ascii=False) + '\n', encoding='utf-8')
    print('Details: %s' % (outdir / 'result.json'))
    return 0 if result['passed'] else 1


def main():
    ap = argparse.ArgumentParser(description='Delivery gate: PASS or FAIL, no model, no opinion.')
    ap.add_argument('--task', help='JSON from the task being built: {"removes": [...], "routes": [...]}')
    ap.add_argument('--only', choices=[c for c, _ in CHECKS], help='run a single check')
    ap.add_argument('--update-baseline', action='store_true', help='rewrite gate/baseline.json with what exists now (not for agents)')
    ap.add_argument('--jobs', type=int, default=2, help='screens open at once (default 2; each one costs memory)')
    ap.add_argument('--browser', choices=['shell', 'chrome'], default='shell', help="Playwright's headless shell (default, light) or the full Google Chrome")
    ap.add_argument('--max-routes', type=int, default=120, help='most addresses to open, counting redirects (default 120)')
    ap.add_argument('--open', type=int, default=None, help='most things to open with a click (default 8 against the starting point, 45 with --mode full; 0 opens nothing)')
    ap.add_argument('--mode', choices=['change', 'full'], default='change', help='change (default): only what the change touched, against its own starting point, worked out from git; full: every screen against a stored baseline (the old gate)')
    ap.add_argument('--base', help='the starting point to compare with (a commit or branch); default: the closest merge-base of HEAD with the task\'s base branch, origin/main or main')
    ap.add_argument('--max-screens', type=int, default=6, help='most touched screens opened (default 6, the closest to the change first); the rest are listed as left out')
    ap.add_argument('--root', default=str(HERE.parent), help='the checkout to check (default: the folder that contains gate/)')
    ap.add_argument('--baseline', default=str(HERE / 'baseline.json'), help='baseline to compare with, and to write with --update-baseline (default: gate/baseline.json)')
    ap.add_argument('--out', help='folder for result.json, screenshots and the server log (default: gate/out/<time>-<pid>/)')
    a = ap.parse_args()

    global ROOT
    ROOT = pathlib.Path(a.root).resolve()
    if not (ROOT / 'src' / 'App.tsx').exists() or not (ROOT / 'package.json').exists():
        print('%s does not look like the prototype (no src/App.tsx or package.json).' % ROOT)
        sys.exit(2)
    missing = [t for t in ('vite', 'tsc') if not (ROOT / 'node_modules/.bin' / t).exists()]
    if missing:
        print('%s has no node_modules/.bin/%s. The gate uses the checked folder\'s own tools and never installs anything: '
              'link node_modules as the other worktrees do (ln -s <main copy>/node_modules %s/node_modules) and run again.' % (ROOT, ' or '.join(missing), ROOT))
        sys.exit(2)

    t0 = time.time()
    stamp = datetime.datetime.now().strftime('%Y%m%d-%H%M%S') + '-%d' % os.getpid()
    outdir = pathlib.Path(a.out).resolve() if a.out else HERE / 'out' / stamp
    outdir.mkdir(parents=True, exist_ok=True)
    if a.update_baseline:
        a.mode = 'full'                         # only the old gate keeps a stored baseline
    if a.open is None:
        a.open = 8 if a.mode == 'change' else 45
    task = load_json(a.task, None) if a.task else {}
    if task is None or not isinstance(task, dict):
        print('The task file %s could not be read as a JSON object.' % a.task)
        sys.exit(2)
    if a.mode == 'change':
        sys.exit(main_change(a, task, outdir, t0))
    baseline = load_json(a.baseline, None)
    if baseline is None and not a.update_baseline:
        print('There is no baseline (%s). The design lead creates it once with --update-baseline.' % a.baseline)
        sys.exit(2)
    baseline = baseline or {}
    task = load_json(a.task, None) if a.task else {}
    if task is None or not isinstance(task, dict):
        print('The task file %s could not be read as a JSON object.' % a.task)
        sys.exit(2)
    if a.update_baseline:
        print('\n' + '!' * 78 + '\n!!  --update-baseline: the gate is about to ACCEPT everything that is wrong today\n!!  as known debt and rewrite %s.\n!!  Only the design lead does this, on a commit they have accepted. Agents never do.\n' % pathlib.Path(a.baseline).name + '!' * 78 + '\n', flush=True)

    def log(msg):
        print('[%4ds] %s' % (time.time() - t0, msg), flush=True)

    memory = MemoryWatch()
    memory.start()
    want, checks, extra, measured, static_now = build_checks(a, baseline, task, outdir, log)
    memory.halt.set()
    result = {'passed': True, 'commit': commit(), 'root': str(ROOT), 'seconds': 0, 'peak_memory_mb': memory.peak_mb, 'checks': []}
    for cid, name in CHECKS:
        if cid in want:
            c = checks.get(cid, {'new': [fail('gate', 'This check did not run.', 'See the messages above.')], 'known': 0})
            result['checks'].append({'id': cid, 'name': name, 'passed': not c['new'], 'new_failures': c['new'], 'known_debt': c['known']})
    result['passed'] = all(c['passed'] for c in result['checks'])
    result['seconds'] = round(time.time() - t0)
    result.update(task=task, baseline={'file': str(pathlib.Path(a.baseline).resolve()), 'commit': baseline.get('commit'), 'created': baseline.get('created')}, details=extra)

    if a.update_baseline:
        starts = next((c for c in result['checks'] if c['id'] == 'starts'), None)
        if starts and not starts['passed']:
            print(report(result, extra))
            print('\n!!  The baseline was NOT rewritten (%s is untouched): the app does not start cleanly, and a broken state is never accepted as debt. Exit code 1.' % a.baseline)
            result['passed'] = False
            result['baseline_rewritten'] = False
        else:
            pathlib.Path(a.baseline).write_text(json.dumps(new_baseline(baseline, want, measured, static_now), indent=1, ensure_ascii=False, sort_keys=True) + '\n', encoding='utf-8')
            print(report(result, extra))
            print('\n!!  BASELINE REWRITTEN: %s  (checks: %s). Review the diff before committing it.' % (a.baseline, ', '.join(want)))
    else:
        print(report(result, extra))
    (outdir / 'result.json').write_text(json.dumps(result, indent=1, ensure_ascii=False) + '\n', encoding='utf-8')
    print('Details: %s' % (outdir / 'result.json'))
    sys.exit(0 if result['passed'] else 1)


if __name__ == '__main__':
    main()
