"""Check `only-f0`: hand-made controls, colours and sizes in the source, outside src/kit/. No browser.

It counts, per file and per rule, and compares with the baseline: a count that goes up, or a new file with
any, fails. Each message names the F0 piece to use; the names are looked up in the installed F0 package and
in how this repo already imports them, so a renamed or removed piece is noticed instead of recommended.
"""
import pathlib
import re

F0_PACKAGE = 'node_modules/@factorialco/f0-react'
F0_ENTRIES = (('@factorialco/f0-react', 'dist/f0.d.ts'), ('@factorialco/f0-react/dist/experimental', 'dist/experimental.d.ts'))
KIT = 'src/kit/'
ESCAPE = 'If F0 really has no piece for this, ask the design lead first (a new piece of our own needs their yes); until they say so, use the closest F0 piece.'

# rule id -> (what it counts, how to fix it; [[Name]] is replaced by the F0 piece and where to import it from)
RULES = {
    'raw-button': ('a raw <button>', 'Use [[F0Button]] (icon only: add hideLabel; pressed/unpressed: [[F0ButtonToggle]]). A whole row or card that is clickable belongs to an F0 list piece: [[OneDataCollection]] rows, [[F0Card]] or [[OneListItem]].'),
    'raw-input': ('a raw <input>', 'Use [[F0TextInput]] for text, [[F0NumberInput]] for numbers, [[F0SearchInput]] for search, [[F0Checkbox]] for a tick box, [[Switch]] for on/off, [[F0DatePicker]] for dates.'),
    'raw-input-file': ('a raw <input type="file">', 'F0 has no stand-alone file picker (only a file field inside [[F0Form]]). Keep the hidden native picker in src/kit/, opened by an [[F0Button]].'),
    'raw-select': ('a raw <select>', 'Use [[Dropdown]] with an [[F0Button]] that shows the current choice, or [[F0SegmentedControl]] for two to four choices.'),
    'raw-textarea': ('a raw <textarea>', 'Use [[F0TextAreaInput]].'),
    'raw-table': ('a raw <table>', 'Build tables and lists with [[OneDataCollection]] and [[useDataCollectionSource]], so they get F0\'s search, filters and views.'),
    'colour-literal': ('a colour written by hand (hex, rgb(), hsl()...)', 'Use an F0 token instead: hsl(var(--neutral-50)) style variables in CSS, or F0 props and classes (text-f1-foreground, bg-f1-background-secondary...).'),
    'inline-style': ('an inline style={{...}} that sets a size or a colour', 'Move it to a class in the section\'s CSS file using F0 tokens, or use [[F0Box]] props (padding, gap, width...). A value only known at run time may be passed as a CSS variable: style={{ "--panel-w": `${w}px` }}.'),
    'kit-copy': ('the inner pieces of a shared component rebuilt by hand outside it (its own class names used in another file)', 'Reuse the shared component itself: [[KIT]]. If it needs to change, change it there so every place that uses it changes too.'),
    'tw-arbitrary': ('a Tailwind arbitrary value such as w-[13px] or text-[#abc]', 'Use the Tailwind scale and F0 tokens (w-64, gap-2, text-f1-foreground) instead of a value in square brackets.'),
    'hand-svg': ('an icon or drawing made by hand (<svg> in the code)', 'Use an F0 icon: F0Icon with a name from "@factorialco/f0-react/icons/app" (see node_modules/@factorialco/f0-react/icons/app for the whole list); for a chart, the F0 chart pieces ([[F0ProgressSeries]]). A drawing F0 does not have lives in src/kit/ or src/assets/.'),
    'filled-icon': ('a filled or bare F0 icon where its line version belongs (the icon of a button or of a line of text)', '[[ICON]]'),
    'own-piece': ('a new piece of our own without the design lead\'s yes, or missing from the list of candidates for F0', '[[OWN]]'),
    'banned-text': ('a text the design lead asked never to show (gate/banned-texts.json)', '[[BANNED]]'),
}
RULE_ORDER = list(RULES)

_SIZE_KEYS = r'width|height|minWidth|maxWidth|minHeight|maxHeight|padding(?:Top|Right|Bottom|Left|Inline|Block)?|margin(?:Top|Right|Bottom|Left|Inline|Block)?|gap|rowGap|columnGap|fontSize|lineHeight|top|left|right|bottom|inset|borderRadius|borderWidth|flexBasis|letterSpacing'
_COLOUR_KEYS = r'color|background|backgroundColor|borderColor|border(?:Top|Right|Bottom|Left)?(?:Color)?|fill|stroke|boxShadow|outline|outlineColor|caretColor|accentColor'
_RE_STYLE_KEY = re.compile(r'(?<![\w$.\'"-])(?:%s|%s)\s*(?=[:,}])' % (_SIZE_KEYS, _COLOUR_KEYS))
_RE_UNIT = re.compile(r'\b\d+(?:\.\d+)?(?:px|rem|em|vh|vw|ch)\b|\d%')
import json as _json
# Shared components that must be reused, never rebuilt: {name: {"file", "use", "classes": [inner class names]}}.
# A line per correction from the design lead; see components.json.
KIT_COMPONENTS = _json.loads((pathlib.Path(__file__).with_name('components.json')).read_text())
# Copies that were already in main when a component was added to components.json (known debt, not new failures).
KIT_DEBT = _json.loads((pathlib.Path(__file__).with_name('components-debt.json')).read_text())
# Texts that must never be shown, anywhere in src (src/kit/ and .ts data files included): [{"text", "why"}].
BANNED = _json.loads((pathlib.Path(__file__).with_name('banned-texts.json')).read_text())['texts']
# Banned texts that were already in main when they were added to the list (known debt): {file: [lines]}.
# Drawings and filled icons that were already in main when those two rules were added: {file: [lines]}.
ICONS_DEBT = _json.loads((pathlib.Path(__file__).with_name('icons-debt.json')).read_text())
BANNED_DEBT = _json.loads((pathlib.Path(__file__).with_name('banned-texts-debt.json')).read_text())
_RE_BANNED = [(b, re.compile(r'(?<![\w])' + r'\s+'.join(re.escape(w) for w in b['text'].split()) + r'(?![\w])')) for b in BANNED]
_KIT_CLASS = {c: name for name, spec in KIT_COMPONENTS.items() for c in spec['classes']}
_RE_CLASSNAME = re.compile(r'className=(?:"([^"]*)"|\{`([^`]*)`\}|\{"([^"]*)"\})')
_RE_TAG = re.compile(r'<(button|input|select|textarea|table)\b')
_RE_HEX = re.compile(r'#([0-9a-fA-F]{3,8})(?![0-9a-zA-Z_-])')
_RE_FUNC = re.compile(r'\b(?:rgba?|hsla?|hwb|lab|lch|oklab|oklch)\(\s*(?=[\d.+-])')
_RE_TW = re.compile(r'(?<![\w\]$.\[])!?-?[a-z][a-z0-9]*(?:-[a-z0-9]+)*-\[([^\]\s"\'`]+)\]')
_RE_TW_VALUE = re.compile(r'\d|#|var\(|calc\(')


# F0 icons that are solid, or a bare tick, and the line version to use instead. Solid circles stay right for a state
# (for example, a step marked as done): only the icon of a button and the icon of an item in a details list are looked at.
LINE_ICON = {'Check': 'CheckCircleLine', 'CheckCircle': 'CheckCircleLine', 'AlertCircle': 'AlertCircleLine', 'InfoCircle': 'InfoCircleLine'}
_RE_ITEM_ICON = re.compile(r'type:\s*"item"[^{}]*\bicon:\s*(?:[\w.]+\s*\?\s*)?(Check|CheckCircle|AlertCircle|InfoCircle)\b')
_RE_BUTTON_ICON = re.compile(r'<F0Button\b[^<>]*\bicon=\{(CheckCircle|AlertCircle|InfoCircle)\}')
# Pieces of our own: a component of src/kit/, or a box drawn in a section's CSS (a frame with round corners). Rule n15.
CANDIDATES = 'MISSING-IN-F0.md'
# Folders where framed boxes are allowed without approval (assets, and any section the design lead marked as a sandbox).
OWN_EXEMPT = ('src/assets/',)
_RE_KIT_PIECE = re.compile(r'^export (?:const|function) ([A-Z][a-z]\w*)\b(?=\s*(?:=\s*(?:<[^>]*>\s*)?\(|=\s*(?:forwardRef|memo)|\())', re.M)
_RE_CSS_RULE = re.compile(r'([^{};]+)\{([^{}]*)\}')
_RE_CSS_FRAME = re.compile(r'(?:^|[;\s])(?:border|box-shadow|background|background-color)\s*:\s*(?!none|0\b|transparent|inherit|unset)')
_RE_TW_FRAME = re.compile(r'(?=.*(?<![\w-])rounded(?:-(?!none)\w+)?(?![\w-]))(?=.*(?<![\w:-])(?:border|shadow(?:-\w+)?|bg-(?!transparent)[\w-]+)(?![\w-]))')
_RE_SVG = re.compile(r'(?<![/"\'`\w])<svg\b')


def blank_comments(src, css=False):
    """The same text with comments replaced by spaces (line numbers stay). Strings are left alone."""
    out, i, n = list(src), 0, len(src)

    def blank(a, b):
        for k in range(a, b):
            if out[k] != '\n':
                out[k] = ' '

    while i < n:
        c, d = src[i], src[i + 1] if i + 1 < n else ''
        if c == '/' and d == '*':
            j = src.find('*/', i + 2)
            j = n if j < 0 else j + 2
            blank(i, j)
            i = j
        elif not css and c == '/' and d == '/' and not (i and src[i - 1] == ':'):
            j = src.find('\n', i)
            j = n if j < 0 else j
            blank(i, j)
            i = j
        elif c in '"\'':                      # a quoted string never crosses a line
            j = i + 1
            while j < n and src[j] != '\n' and src[j] != c:
                j += 2 if src[j] == '\\' else 1
            i = j + 1
        elif not css and c == '`':
            j = i + 1
            while j < n and src[j] != '`':
                j += 2 if src[j] == '\\' else 1
            i = j + 1
        else:
            i += 1
    return ''.join(out)


def _line_of(text, pos):
    return text.count('\n', 0, pos) + 1


def _snippet(lines, line_no):
    return ' '.join(lines[line_no - 1].split())[:160]


def _hex_is_colour(text, m, css):
    digits = m.group(1)
    if len(digits) not in (3, 4, 6, 8):
        return False
    before = text[max(0, m.start() - 24):m.start()]
    prev = before[-1:] if before else ''
    if prev.isalnum() or prev in '_&/':
        return False                           # &#39; an anchor, part of a word
    if css:
        k = max(before.rfind(ch) for ch in '{};:')
        return k >= 0 and before[k] == ':'     # in a value, not an #id selector
    if re.search(r'(?:href|to|id|htmlFor)=\{?["\'`]$', before) or before.rstrip().endswith('url('):
        return False
    if re.search(r'[a-fA-F]', digits):
        return True
    # digits only: "#51204" in a sentence is an order number; "#000" as a whole string or after ":" is a colour
    after = text[m.end():m.end() + 1]
    return (prev in '"\'`' and after == prev) or bool(re.search(r'(?:[:(,]\s*|\b(?:solid|dashed|dotted|double|inset)\s+)$', before))


def scan_banned(text, clean=None):
    """Banned texts in one .ts/.tsx file, outside comments: [('banned-text', line, snippet)]."""
    clean = blank_comments(text) if clean is None else clean
    lines = text.split('\n')
    return [('banned-text', _line_of(clean, m.start()), _snippet(lines, _line_of(clean, m.start()))) for _, rx in _RE_BANNED for m in rx.finditer(clean)]


def scan_own(rel, text):
    """Pieces of our own in one file: a component of src/kit/, or a framed box in a section's CSS or classes."""
    if rel.startswith(OWN_EXEMPT):
        return []
    css, kit = rel.endswith('.css'), rel.startswith(KIT)
    clean, found = blank_comments(text, css=css), []
    if kit:
        if rel.endswith('.tsx'):
            found = [('own-piece', _line_of(clean, m.start()), m.group(1)) for m in _RE_KIT_PIECE.finditer(clean)]
    elif css:
        for m in _RE_CSS_RULE.finditer(clean):
            sel = ' '.join(m.group(1).split())
            if re.search(r':(?!:)|::|^@|^\d|^from|^to\b', sel) or 'border-radius' not in m.group(2) or not _RE_CSS_FRAME.search(m.group(2)):
                continue
            found.append(('own-piece', _line_of(clean, m.start() + len(m.group(1)) - len(m.group(1).lstrip())), sel[:120]))
    elif rel.endswith('.tsx'):
        for m in _RE_CLASSNAME.finditer(clean):
            names = next(g for g in m.groups() if g is not None)
            if _RE_TW_FRAME.match(names.replace('\n', ' ')):
                found.append(('own-piece', _line_of(clean, m.start()), names[:120]))
    return found


def candidates_text(read, files):
    """The entries of the list: each bullet or titled paragraph of MISSING-IN-F0.md and docs/missing-in-f0/."""
    out = []
    for f in files:
        out += [x.strip() for x in re.split(r'\n(?=[-*] |#)|\n\s*\n', read(f) or '') if x.strip()]
    return out


def is_listed(where, snippet, now):
    """In the list: an entry names the piece (its name or its class) and says what it solves and why F0 is not enough."""
    names = {snippet} | set(re.findall(r'\.[A-Za-z][\w-]+', snippet))
    return any(any(re.search(r'(?<![\w-])%s(?![\w-])' % re.escape(n), e) for n in names)
               and re.search(r'(?i)\bsolves:\s*\S.{14,}', e) and re.search(r'(?i)\bwhy not f0:\s*\S.{14,}', e) for e in now)


def scan_text(text, is_css):
    """All occurrences in one file: [(rule, line, snippet)]."""
    clean = blank_comments(text, css=is_css)
    if is_css:
        clean = re.sub(r'url\([^)]*\)', lambda m: 'url(' + ' ' * (len(m.group(0)) - 5) + ')', clean)
    lines, found = text.split('\n'), []

    def add(rule, pos):
        ln = _line_of(clean, pos)
        found.append((rule, ln, _snippet(lines, ln)))

    for m in _RE_HEX.finditer(clean):
        if _hex_is_colour(clean, m, is_css):
            add('colour-literal', m.start())
    for m in _RE_FUNC.finditer(clean):
        add('colour-literal', m.start())
    if not is_css:
        for m in _RE_TAG.finditer(clean):
            rule = 'raw-' + m.group(1)
            if m.group(1) == 'input' and re.search(r'\btype=\{?["\']file["\']', clean[m.end():m.end() + 400].split('>')[0]):
                rule = 'raw-input-file'
            add(rule, m.start())
        for m in re.finditer(r'\bstyle=\{\{', clean):
            depth, j = 0, m.end() - 2
            while j < len(clean):
                if clean[j] == '{':
                    depth += 1
                elif clean[j] == '}':
                    depth -= 1
                    if depth == 0:
                        break
                j += 1
            body = clean[m.end():j]
            if _RE_STYLE_KEY.search(body) or _RE_UNIT.search(body) or _RE_FUNC.search(body) or any(_hex_is_colour(body, h, False) for h in _RE_HEX.finditer(body)):
                add('inline-style', m.start())
        for m in _RE_CLASSNAME.finditer(clean):
            names = re.findall(r'[A-Za-z0-9_-]+', next(g for g in m.groups() if g is not None))
            if any(n in _KIT_CLASS for n in names):
                add('kit-copy', m.start())
        for m in _RE_SVG.finditer(clean):
            if re.match(r'<svg\b[^>]{0,200}?\bviewBox=\{', clean[m.start():m.start() + 240]):
                continue                        # a box worked out from data: a small chart, not an icon
            add('hand-svg', m.start())
        for rx in (_RE_ITEM_ICON, _RE_BUTTON_ICON):
            for m in rx.finditer(clean):
                add('filled-icon', m.start(1))
        for m in _RE_TW.finditer(clean):
            if _RE_TW_VALUE.search(m.group(1)):
                add('tw-arbitrary', m.start())
        found += scan_banned(text, clean)
    found.sort(key=lambda x: (RULE_ORDER.index(x[0]), x[1]))
    return found


def scan_file(rel, text):
    """{rule: [{'line', 'snippet'}]} for one file, by its path relative to the checkout (src/...)."""
    suffix = '.' + rel.rsplit('.', 1)[-1] if '.' in rel else ''
    if suffix not in ('.tsx', '.css', '.ts') or not rel.startswith('src/'):
        return {}
    if rel.startswith((KIT, 'src/assets/')) or suffix == '.ts':
        found = [] if suffix == '.css' else scan_banned(text)
    else:
        found = scan_text(text, suffix == '.css')
    found = found + scan_own(rel, text)
    out = {}
    for rule, line, snippet in found:
        out.setdefault(rule, []).append({'line': line, 'snippet': snippet})
    return out


def scan_tree(root):
    """{file: {rule: [{'line', 'snippet'}]}} for src/**/*.tsx and *.css outside src/kit/; banned texts in every .ts/.tsx."""
    root, out = pathlib.Path(root), {}
    for f in sorted((root / 'src').rglob('*')):
        if f.suffix not in ('.tsx', '.css', '.ts') or not f.is_file():
            continue
        rel = f.relative_to(root).as_posix()
        found = scan_file(rel, f.read_text(encoding='utf-8', errors='replace'))
        if found:
            out[rel] = found
    return out


class F0Index:
    """What the installed F0 exports, and how this repo imports it."""

    def __init__(self, root):
        root = pathlib.Path(root)
        self.root = root
        self.exports, self.usage, self.missing = {}, {}, set()
        for entry, dts in F0_ENTRIES:
            p = root / F0_PACKAGE / dts
            if not p.exists():
                continue
            text = p.read_text(encoding='utf-8', errors='replace')
            names = set(re.findall(r'export declare (?:const|function|class) (\w+)', text))
            for block in re.findall(r'export \{([^}]*)\}', text):
                for item in block.split(','):
                    m = re.match(r'\s*(type\s+)?(\w+)(?:\s+as\s+(\w+))?\s*$', item)
                    if m and not m.group(1):
                        names.add(m.group(3) or m.group(2))
            for n in names:
                self.exports.setdefault(n, []).append(entry)
        for f in (root / 'src').rglob('*.ts*'):
            text = f.read_text(encoding='utf-8', errors='replace')
            for m in re.finditer(r'import\s+(?:type\s+)?\{([^}]*)\}\s+from\s+"(@factorialco/f0-react[^"]*)"', text):
                for item in m.group(1).split(','):
                    name = re.sub(r'^type\s+', '', item.strip()).split(' as ')[0].strip()
                    if name:
                        self.usage.setdefault(name, {}).setdefault(m.group(2), set()).add(str(f))

    def piece(self, name):
        """'F0Button (import from "@factorialco/f0-react", used in 38 files here)'; just the name if F0 lost it."""
        used = self.usage.get(name, {})
        if name not in self.exports:
            self.missing.add(name)
            return name
        path = max(used, key=lambda p: len(used[p])) if used else self.exports[name][0]
        n = len(used.get(path, ()))
        return '%s (import from "%s"%s)' % (name, path, ', used in %d file%s here' % (n, '' if n == 1 else 's') if n else '')

    def fix(self, rule, snippet=''):
        if rule == 'banned-text':
            hit = [b for b, rx in _RE_BANNED if rx.search(snippet)] or BANNED
            return ' '.join('Remove «%s»: %s' % (b['text'], b['why']) for b in hit[:1] if snippet) or 'Remove the banned text (see gate/banned-texts.json).'
        if rule == 'own-piece':
            return ('Use F0: look at its types and try it on screen; F0Box draws a frame (border, borderRadius, background). If F0 really falls short, build this with the closest F0 piece and propose the new one; do not add it. Only after the design lead says yes to it (their own message in the chat, written down with `gate/approvals.py record`) does it go in src/kit/, with a line in %s: "- **Name** (`its file or class`). Solves: what a person can do with it. Why not F0: the closest F0 piece and what it lacks."' % CANDIDATES)
        if rule == 'filled-icon':
            hit = [n for n in LINE_ICON if re.search(r'icon(?::|=\{)[^,}]*\b%s\b' % n, snippet)]
            gone = [LINE_ICON[n] for n in hit if not (self.root / F0_PACKAGE / 'icons/app' / (LINE_ICON[n] + '.js')).exists()]
            self.missing.update(gone)
            return 'Use the line version: %s (import from "@factorialco/f0-react/icons/app").' % ', '.join('%s instead of %s' % (LINE_ICON[n], n) for n in hit or ['CheckCircle'])
        if rule == 'kit-copy':
            names = sorted({_KIT_CLASS[n] for n in re.findall(r'[A-Za-z0-9_-]+', snippet) if n in _KIT_CLASS})
            kit = '; '.join('%s (%s, from %s)' % (n, KIT_COMPONENTS[n]['use'], KIT_COMPONENTS[n]['file']) for n in names) or 'the component in src/kit/'
            return RULES[rule][1].replace('[[KIT]]', kit)
        return re.sub(r'\[\[(\w+)\]\]', lambda m: self.piece(m.group(1)), RULES[rule][1]) + ' ' + ESCAPE


def compare(current, baseline, index, use_debt=True, word='this file had'):
    """New failures against the baseline, and the size of the debt that was already there. use_debt=False: only
    the baseline counts (the change's own starting point), the debt files are not read."""
    new, total = [], 0
    for file in sorted(current):
        for rule in RULE_ORDER:
            cur = current[file].get(rule, [])
            if not cur:
                continue
            total += len(cur)
            debt = {} if not use_debt else KIT_DEBT if rule == 'kit-copy' else BANNED_DEBT if rule == 'banned-text' else ICONS_DEBT.get(rule, {}) if rule in ('hand-svg', 'filled-icon') else {}
            base = list(baseline.get(file, {}).get(rule, [])) or list(debt.get(file, []))
            extra = len(cur) - len(base)
            if rule == 'own-piece' and file.startswith(KIT):      # by name: swapping one piece for another is a new piece
                extra = len([o for o in cur if o['snippet'] not in base])
            if extra <= 0:
                continue
            pool, fresh = list(base), []
            for occ in cur:                    # the occurrences whose line is not in the baseline are the new ones
                if occ['snippet'] in pool:
                    pool.remove(occ['snippet'])
                else:
                    fresh.append(occ)
            fresh = (fresh + [o for o in reversed(cur) if o not in fresh])[:extra]
            for occ in fresh:
                new.append({
                    'where': '%s:%d' % (file, occ['line']),
                    'what': '%s: %s (%s %d, now %d)  |  %s' % (rule, RULES[rule][0], word, len(base), len(cur), occ['snippet']),
                    'how_to_fix': index.fix(rule, occ['snippet']),
                    'screenshot': None,
                })
    return new, total - len(new)


def to_baseline(current):
    return {f: {r: [o['snippet'] for o in occ] for r, occ in rules.items()} for f, rules in sorted(current.items())}


def debt_by_rule(current):
    out = {r: 0 for r in RULE_ORDER}
    for rules in current.values():
        for r, occ in rules.items():
            out[r] += len(occ)
    return out
