"""What a change touches, measured against its own starting point. Nothing stored, nothing to refresh by hand.

- The starting point is the commit the change grew from: the merge-base of the checked folder's HEAD with its
  base branch. When the copy later took in a newer main, that newer main is its starting point (the closest
  merge-base of all candidates wins), so a copy is never blamed for what main changed meanwhile.
- The changed files are `git diff <start>` (committed and not) plus files git does not know yet.
- The touched screens are worked out from the source: which files import the changed ones, and which <Route>
  draws those files (src/App.tsx and every nested <Routes>), turned into real addresses written in src.
- The starting point is laid out, read only, with `git archive` in the gate's own cache, so its screens can be
  opened side by side with the changed ones. The checked folder and its git history are never written.
"""
import os
import pathlib
import re
import shutil
import subprocess
import tarfile
import io

HERE = pathlib.Path(__file__).resolve().parent
CACHE = HERE / '.cache'
KEEP_TREES = 3
SOURCE_SUFFIXES = ('.tsx', '.ts', '.jsx', '.js', '.css')


def git(root, *args, binary=False):
    r = subprocess.run(['git', '-C', str(root), *args], capture_output=True, text=not binary)
    return r


# ---------------------------------------------------------------------- the starting point
def candidates(root, night=None):
    """Branches a copy can have grown from, best first. The task's own base branch (night-base-X) is read from
    the task file when the folder is a task copy (t-ID next to tasks/ID.json)."""
    out = []
    root = pathlib.Path(root)
    tfile = (night or root.parent) / 'tasks' / (root.name[2:] + '.json') if root.name.startswith('t-') else None
    if tfile and tfile.exists():
        import json
        base = json.loads(tfile.read_text()).get('base')
        if base:
            out.append('night-base-%s' % base)
    out += ['origin/main', 'main']
    return out


def find_base(root, override=None):
    """{'sha', 'short', 'ref', 'ahead', 'tried'} or {'error'}. With several candidates, the merge-base closest to
    HEAD (fewest commits between it and HEAD) is the starting point."""
    if override:
        r = git(root, 'rev-parse', '--verify', '--quiet', override + '^{commit}')
        if r.returncode:
            return {'error': 'The starting point %s given with --base is not a commit in %s.' % (override, root)}
        sha = r.stdout.strip()
        mb = git(root, 'merge-base', 'HEAD', sha).stdout.strip() or sha
        return {'sha': mb, 'short': mb[:7], 'ref': override, 'ahead': int(git(root, 'rev-list', '--count', mb + '..HEAD').stdout.strip() or 0), 'tried': [override]}
    best, tried = None, []
    for ref in candidates(root):
        if git(root, 'rev-parse', '--verify', '--quiet', ref).returncode:
            continue
        mb = git(root, 'merge-base', 'HEAD', ref).stdout.strip()
        if not mb:
            continue
        ahead = int(git(root, 'rev-list', '--count', mb + '..HEAD').stdout.strip() or 0)
        tried.append('%s -> %s (%d commits since)' % (ref, mb[:7], ahead))
        if best is None or ahead < best['ahead']:
            best = {'sha': mb, 'short': mb[:7], 'ref': ref, 'ahead': ahead}
    if not best:
        return {'error': 'No starting point found for %s: none of %s exists in its git history.' % (root, ', '.join(candidates(root)))}
    best['tried'] = tried
    return best


def changed_files(root, sha):
    """[{'path', 'status', 'old'}] between the starting point and the folder as it is now (saved or not)."""
    out = []
    r = git(root, 'diff', '--name-status', '-M', sha, '--')
    for line in r.stdout.splitlines():
        parts = line.split('\t')
        st = parts[0][:1]
        if st == 'R':
            out.append({'path': parts[2], 'status': 'renamed', 'old': parts[1]})
        elif st == 'D':
            out.append({'path': parts[1], 'status': 'deleted', 'old': parts[1]})
        elif st == 'A':
            out.append({'path': parts[1], 'status': 'added', 'old': None})
        else:
            out.append({'path': parts[1], 'status': 'changed', 'old': parts[1]})
    for p in git(root, 'ls-files', '--others', '--exclude-standard').stdout.splitlines():
        out.append({'path': p, 'status': 'new, not in git yet', 'old': None})
    return sorted(out, key=lambda x: x['path'])


def text_at(root, sha, path):
    """A file as it was at the starting point, or None."""
    if not path:
        return None
    r = git(root, 'show', '%s:%s' % (sha, path), binary=True)
    return r.stdout.decode('utf-8', 'replace') if r.returncode == 0 else None


def base_tree(root, sha, log=print):
    """The starting point laid out on disk (read only for everyone), inside the gate's cache. Made once per
    commit with `git archive`, which only reads the repository. node_modules points where the checked folder's
    points. The oldest trees beyond KEEP_TREES are removed (only trees this file made)."""
    CACHE.mkdir(exist_ok=True)
    d = CACHE / ('start-' + sha[:12])
    done = d / '.complete'
    if not done.exists():
        if d.exists():
            shutil.rmtree(d)
        log('laying out the starting point %s (git archive, read only) ...' % sha[:7])
        r = git(root, 'archive', '--format=tar', sha, '--', '.', ':(exclude)docs', ':(exclude)evidence', binary=True)
        if r.returncode:
            raise RuntimeError('git archive failed: %s' % r.stderr.decode('utf-8', 'replace')[:300])
        d.mkdir(parents=True)
        with tarfile.open(fileobj=io.BytesIO(r.stdout)) as t:
            t.extractall(d, filter='data') if hasattr(tarfile, 'data_filter') else t.extractall(d)
        done.write_text(sha)
    nm = pathlib.Path(root) / 'node_modules'
    link = d / 'node_modules'
    if not link.exists() and nm.exists():
        link.symlink_to(nm.resolve())
    trees = sorted(CACHE.glob('start-*'), key=lambda p: p.stat().st_mtime, reverse=True)
    for old in trees[KEEP_TREES:]:
        if old != d:
            shutil.rmtree(old, ignore_errors=True)
    d.touch()
    return d


# ---------------------------------------------------------------------- imports
_RE_IMPORT = re.compile(r'''(?:^|[;\n])\s*(?:import|export)\s+(?:type\s+)?(?:([\w*{}\s,$]+?)\s+from\s+)?["'](\.{1,2}/[^"']+)["']''')
_RE_DYN = re.compile(r'''import\(\s*["'](\.{1,2}/[^"']+)["']\s*\)''')


def _resolve(spec, frm, files):
    base = (frm.parent / spec)
    parts = []
    for p in base.as_posix().split('/'):
        if p == '..':
            parts.pop()
        elif p and p != '.':
            parts.append(p)
    b = '/'.join(parts)
    for c in (b, b + '.tsx', b + '.ts', b + '.jsx', b + '.js', b + '/index.tsx', b + '/index.ts'):
        if c in files:
            return c
    return None


def graph(tree):
    """({file: set(imported files)}, {file: {local name: file it comes from}}) for src/ of a tree; paths are
    relative to the tree."""
    tree = pathlib.Path(tree)
    files = {f.relative_to(tree).as_posix(): f for f in (tree / 'src').rglob('*') if f.suffix in SOURCE_SUFFIXES and f.is_file()}
    deps, names = {}, {}
    for rel, f in files.items():
        if f.suffix == '.css':
            deps[rel] = set()
            continue
        text = f.read_text(encoding='utf-8', errors='replace')
        d, n = set(), {}
        for m in _RE_IMPORT.finditer(text):
            target = _resolve(m.group(2), pathlib.PurePosixPath(rel), files)
            if not target:
                continue
            d.add(target)
            for item in re.findall(r'[\w$]+(?:\s+as\s+[\w$]+)?', (m.group(1) or '').replace('type ', '')):
                orig, local = item.split(' as ')[0].strip(), item.split(' as ')[-1].strip()
                n[local] = (target, orig)
        for m in _RE_DYN.finditer(text):
            target = _resolve(m.group(1), pathlib.PurePosixPath(rel), files)
            if target:
                d.add(target)
        deps[rel], names[rel] = d, n
    return deps, names


def distances(deps, starts):
    """{file: fewest import steps from that file down to any of `starts`} (0 for the starts themselves)."""
    rev = {}
    for f, ds in deps.items():
        for d in ds:
            rev.setdefault(d, set()).add(f)
    dist, todo = {s: 0 for s in starts}, list(starts)
    while todo:
        nxt = []
        for f in todo:
            for up in rev.get(f, ()):
                if up not in dist:
                    dist[up] = dist[f] + 1
                    nxt.append(up)
        todo = nxt
    return dist


# ---------------------------------------------------------------------- routes
def _tags(text):
    """[(pos, 'open'|'self'|'close', attrs)] for every <Route ...> / </Route> in a file, in order."""
    out, i = [], 0
    while True:
        a = text.find('<Route', i)
        c = text.find('</Route>', i)
        if a < 0 and c < 0:
            return out
        if c >= 0 and (a < 0 or c < a):
            out.append((c, 'close', ''))
            i = c + 8
            continue
        j, depth, quote = a + 6, 0, None
        if j < len(text) and (text[j].isalnum() or text[j] == 's'):   # <Routes
            i = j
            continue
        while j < len(text):
            ch = text[j]
            if quote:
                if ch == quote:
                    quote = None
            elif ch in '"\'`' and depth:
                quote = ch
            elif ch == '{':
                depth += 1
            elif ch == '}':
                depth -= 1
            elif ch == '>' and depth == 0:
                break
            j += 1
        attrs = text[a + 6:j]
        out.append((a, 'self' if attrs.rstrip().endswith('/') else 'open', attrs))
        i = j + 1


def _attr_path(attrs):
    if re.search(r'(?:^|\s)index(?:\s|=|/|$)', attrs):
        return ''
    m = re.search(r'\bpath=(?:"([^"]*)"|\{`([^`]*)`\}|\{"([^"]*)"\})', attrs)
    if not m:
        return None                                  # a layout route: adds nothing to the address
    p = next(g for g in m.groups() if g is not None)
    return re.sub(r'\$\{[^}]*\}', ':x', p)


def _element_names(attrs):
    m = re.search(r'\belement=\{', attrs)
    if not m:
        return []
    j, depth = m.end(), 1
    while j < len(attrs) and depth:
        depth += {'{': 1, '}': -1}.get(attrs[j], 0)
        j += 1
    return re.findall(r'<([A-Z][\w.]*)', attrs[m.end():j])


def _join(prefix, path):
    if path is None:
        return prefix
    if path.startswith('/'):
        return path
    pre = re.sub(r'/\*$', '', prefix)
    return (pre.rstrip('/') + '/' + path) if path else (pre or '/')


_RE_COMPONENT = re.compile(r'^(?:export\s+)?(?:const|function)\s+([A-Z]\w*)', re.M)


def routes(tree, deps, names, entry='src/App.tsx'):
    """[{'pattern', 'elements': set(files), 'file'}] for every <Route> in src, with its full address.
    Worked out per component, not per file: two route components in one file do not share an address."""
    tree = pathlib.Path(tree)
    raw = []                                         # ((file, component), path chain, [(file, component)])
    for rel in deps:
        if not rel.endswith('.tsx'):
            continue
        text = (tree / rel).read_text(encoding='utf-8', errors='replace')
        if '<Route' not in text:
            continue
        comps = [(m.start(), m.group(1)) for m in _RE_COMPONENT.finditer(text)]
        stack = []
        for pos, kind, attrs in _tags(text):
            if kind == 'close':
                if stack:
                    stack.pop()
                continue
            inside = ([c for at, c in comps if at < pos] or ['*'])[-1]
            path = _attr_path(attrs)
            els = []
            for name in _element_names(attrs):
                name = name.split('.')[0]
                if name in ('Navigate', 'Route', 'Routes', 'Outlet'):
                    continue
                els.append(names.get(rel, {}).get(name, (rel, name)))
            raw.append(((rel, inside), list(stack) + [path], els))
            if kind == 'open':
                stack.append(path)
    declared = {k for k, _, _ in raw}
    prefix = {(entry, c): {''} for f, c in declared if f == entry}
    prefix[(entry, '*')] = {''}

    def where(f, c):                                 # the routes drawn by component c of file f
        return [(f, c)] if (f, c) in declared else [k for k in declared if k[0] == f and k not in prefix_from_inside]
    prefix_from_inside = set()
    for k, _, els in raw:
        prefix_from_inside.update(e for e in els if e[0] == k[0] and e in declared)
    for _ in range(8):
        changed = False
        for k, chain, els in raw:
            for pre in list(prefix.get(k, ())):
                full = pre
                for p in chain:
                    full = _join(full, p)
                for e in els:
                    if e[0] == k[0] and e not in declared:
                        continue                 # a page of the same file: it draws a screen, not more routes
                    for target in where(*e):
                        if target == k:
                            continue
                        if target[0] == entry or full.count('/') > 12:
                            continue
                        if full not in prefix.setdefault(target, set()):
                            prefix[target].add(full)
                            changed = True
        if not changed:
            break
    out = []
    for k, chain, els in raw:
        for pre in prefix.get(k, ()):
            full = pre
            for p in chain:
                full = _join(full, p)
            out.append({'pattern': full or '/', 'elements': {e[0] for e in els}, 'file': k[0]})
    return out


def matches(path, pattern):
    """Like gate.matches, plus optional parameters (:id?) and a pattern that ends in /*."""
    want = [s for s in pattern.split('/') if s]
    have = [s for s in path.split('?')[0].split('/') if s]
    i = 0
    for seg in want:
        if seg == '*':
            return True
        if i >= len(have):
            return seg.endswith('?')
        if seg.startswith(':') or seg == have[i]:
            i += 1
            continue
        if seg.endswith('?'):
            continue
        return False
    return i == len(have)


# ---------------------------------------------------------------------- the screens a change touches
def touched(tree, changed, addresses, task_routes=(), limit=8, per_pattern=2, entry='src/App.tsx'):
    """(chosen [(address, why)], left out [(address, why)]) for the changed files in one tree.
    `addresses`: every concrete address the app has (written in src). Closest routes first: a route whose own
    file changed comes before one that only imports something that imports it."""
    deps, names = graph(tree)
    starts = [c for c in changed if c in deps]
    dist = distances(deps, starts)
    each = {c: distances(deps, [c]) for c in starts}
    table = routes(tree, deps, names)

    def near(e):
        """How close a page is to the change: more changed files under it, then a folder shared with them."""
        reach = sum(1 for c in starts if e in each[c])
        folder = max((len(os.path.commonpath([e, c]).split('/')) for c in starts), default=0)
        return (-reach, -folder)
    # rank: 0 the route's own page changed, 1 it imports a changed file, ...; a page defined inside App.tsx
    # (a redirect such as Moved) only counts last, since editing the route table rarely changes it
    hit = {}
    for r in table:
        ds = []
        for e in r['elements']:
            if e in dist:
                ds.append((dist[e] + 10 if e == r['file'] == entry else dist[e], e))
        if not ds:
            continue
        d, via = min(ds)
        if r['pattern'] not in hit or d < hit[r['pattern']][0]:
            hit[r['pattern']] = (d, via)
    # a section route (/orders/*) only counts when none of its own pages is touched
    leaves = {p: v for p, v in hit.items() if not (p.endswith('*') and any(q != p and q.startswith(re.sub(r'/?\*$', '', p)) for q in hit))}
    # a layout drawn around every screen (AppLayout, main.tsx, a global CSS file): one screen of every section
    everywhere = '/' in hit or (bool(starts) and 'src/main.tsx' in dist and not [p for p in leaves if p != '/'])
    ranked = [((-1, 0, 0), i, r, 'listed in the task') for i, r in enumerate(task_routes)]
    for pat, (d, via) in leaves.items():
        if pat in ('/', ''):
            continue
        cands = sorted({a for a in addresses if matches(a, pat)}, key=lambda a: (a.count('/'), len(a), a))
        if not cands and ':' not in pat and '*' not in pat:
            cands = [pat]
        dd = d - 10 if d >= 10 else d
        why = '%s draws it%s' % (via, '' if dd == 0 else ' (%d import%s from a changed file)' % (dd, '' if dd == 1 else 's'))
        for k, a in enumerate(cands):
            ranked.append(((d + (0 if k < per_pattern else 20),) + near(via), k, a, why + ('' if k < per_pattern else ', same route')))
    if everywhere:
        why = 'drawn around every screen (%s changed)' % ', '.join(f for f in sorted(starts) if dist.get(f) == 0 and not f.startswith('src/pages/'))[:200]
        for r in sorted((r for r in table if r['file'] == 'src/App.tsx' and r['elements'] - {'src/App.tsx'} and r['pattern'] != '/'), key=lambda r: r['pattern']):
            cands = sorted({a for a in addresses if matches(a, r['pattern'])}, key=lambda a: (a.count('/'), len(a), a))
            if cands:
                ranked.append(((5, 0, 0), 0, cands[0], why))
    picked, rest, seen = [], [], set()
    for _, _, a, why in sorted(ranked, key=lambda x: (x[0], x[1], x[2])):
        if a in seen:
            continue
        seen.add(a)
        (picked if len(picked) < limit else rest).append((a, why))
    return picked, rest, {'files_on_screens': sorted(f for f in starts if dist.get(f) == 0), 'global': everywhere}


def screens_for_change(root, start_dir, files, addresses, task_routes=(), limit=8):
    """The touched addresses, from the changed tree and from the starting point (a screen the change removed is
    still opened, so its loss is seen). Files outside src/ draw nothing."""
    now = [f['path'] for f in files if f['status'] != 'deleted' and f['path'].startswith('src/')]
    then = [f['old'] for f in files if f['old'] and f['old'].startswith('src/')]
    a, rest_a, info = touched(root, now, addresses, task_routes, limit=limit)
    b, rest_b, _ = touched(start_dir, then, addresses, (), limit=limit) if start_dir else ([], [], {})
    picked, seen = list(a), {x for x, _ in a}
    for x, why in b:
        if x not in seen and len(picked) < limit:
            picked.append((x, why + ' (at the starting point)'))
            seen.add(x)
    left = [(x, w) for x, w in rest_a + rest_b + b if x not in seen]
    uniq, s2 = [], set()
    for x, w in left:
        if x not in s2:
            s2.add(x)
            uniq.append((x, w))
    return picked, uniq, info
