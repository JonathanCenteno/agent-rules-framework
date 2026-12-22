"""Check `copy`: what a machine can judge of the product's UI copy guidelines, read from the source, outside
src/data/ (invented sample content). No browser. Each finding carries the rule's ID from the writing guidelines.

It only reads words in a known place: a prop or a field (title=, label:, placeholder=...) or the text between two
tags. A text is debt when main already had it (copy-debt.json, by the text itself, so moving a file changes nothing).
"""
import json
import pathlib
import re

import only_f0

HERE = pathlib.Path(__file__).resolve().parent
DEBT = json.loads((HERE / 'copy-debt.json').read_text())
SPEC = json.loads((HERE / 'copy-words.json').read_text())
BRITISH = SPEC['british']
QUESTIONS_OK = set(SPEC['questions_allowed_in'])

# rule -> (the writing guidelines' rule ID, what is wrong, how to fix it)
RULES = {
    'question-title': ('TTL', 'a title, tab, label or window header written as a question', 'Name the thing or the action instead («Delete documents», not «Delete all the selected documents?»). Only the files listed in copy-words.json (questions_allowed_in) may ask.'),
    'british': ('GRM-2', 'a British spelling', 'The product is written in American English: «%s».'),
    'generic-button': ('CTA', 'a button that does not say what it does', 'Use the verb of the action: «Save», «Add», «Send», or verb and noun when it opens something («Add member»).'),
    'easy-words': ('TON', 'a word that assumes it is easy for the reader (easy, quick, simple)', 'Take the word out, or say what it really does or how long it takes.'),
    'placeholder-order': ('FRM', 'a placeholder written as an instruction', 'A placeholder is only an example of what to type («e.g., john@example.com»); the instruction goes in the label.'),
}
ORDER = list(RULES)
# File names outside src/data/ that hold invented sample content (what made-up people write), read as data, not as UI copy.
# Add your project's own sample-data file names here.
SAMPLE_DATA = {'data.ts', 'data.tsx'}
_TITLE_PROPS = {'title', 'heading', 'header', 'tab', 'label'}
_BUTTON_PROPS = {'label', 'primaryLabel', 'confirmLabel', 'cta'}
_TEXT_PROPS = _TITLE_PROPS | _BUTTON_PROPS | {'description', 'subtitle', 'content', 'text', 'placeholder', 'hint', 'help', 'helpText', 'tooltip', 'note', 'sub', 'empty', 'aria-label', 'ariaLabel', 'message', 'children', 'why', 'name', 'body', 'caption'}
_RE_EASY = re.compile(r'\b(easy|easily|easier|quick|quickly|simple|simply)\b', re.I)
# "Write a note…" in a text box is the box's own name, so only plain orders to fill a field count.
_RE_ORDER = re.compile(r'^(enter|type|fill in|input|insert|provide|paste)\b', re.I)
_RE_WORD = re.compile(r"[A-Za-z][A-Za-z'’-]*")


def _strings(src):
    """[(line, prop or 'jsx' or '', text)] for one .tsx/.ts file."""
    clean, out, i, n = only_f0.blank_comments(src), [], 0, 0
    n = len(clean)
    spans = []
    while i < n:
        c = clean[i]
        if c in '"\'`':
            j = i + 1
            while j < n and clean[j] != c and (c == '`' or clean[j] != '\n'):
                j += 2 if clean[j] == '\\' else 1
            if j < n and clean[j] == c:
                spans.append((i, j + 1, clean[i + 1:j]))
                i = j + 1
                continue
        i += 1
    for a, b, text in spans:
        before = clean[max(0, a - 160):a]
        m = re.search(r'([A-Za-z][\w-]*)\s*(?:=\s*\{?|:)\s*\(?$', before)
        if not m:                                # the two sides of a choice: label={on ? "Hide" : "Show"}
            m = re.search(r'([A-Za-z][\w-]*)\s*(?:=\s*\{|:\s)[^"\'`{},;]*(?:["\'`][^"\'`]*["\'`][^"\'`{},;]*)?\?[^"\'`{},;]*(?:["\'`][^"\'`]*["\'`]\s*:\s*)?$', before)
        out.append((only_f0._line_of(clean, a), m.group(1) if m else '', re.sub(r'\$\{[^}]*\}', '…', text), a))
    quoted = list(clean)
    for a, b, _ in spans:
        for k in range(a, b):
            if quoted[k] != '\n':
                quoted[k] = '\x00'
    bare = ''.join(quoted)
    for m in re.finditer(r'(?<![=\-])>([^<>{}\x00;=()]*[A-Za-z][^<>{}\x00;=()]*)(?=</|\{|<[A-Za-z])', bare):
        out.append((only_f0._line_of(clean, m.start(1) + len(m.group(1)) - len(m.group(1).lstrip())), 'jsx', m.group(1), m.start()))
    return clean, [(ln, prop, ' '.join(t.split()), pos) for ln, prop, t, pos in out if re.search(r'[A-Za-z]{2}', t)]


def scan_text(src, rel=''):
    clean, strings = _strings(src)
    out = []
    for line, prop, text, pos in strings:
        near = clean[max(0, pos - 300):pos]
        tag = re.findall(r'<([A-Z]\w*)\b', near)
        tag = tag[-1] if tag else ''
        shown = prop == 'jsx' or prop in _TEXT_PROPS
        if not shown or '${' in text:             # a text inside a text: only half of it would be read
            continue
        add = lambda rule, extra='': out.append((rule, line, text[:160], extra))
        if prop in _TITLE_PROPS and text.endswith('?') and rel not in QUESTIONS_OK:
            add('question-title')
        for w in _RE_WORD.findall(text):
            if w.lower() in BRITISH:
                add('british', BRITISH[w.lower()])
                break
        if prop in _BUTTON_PROPS and re.sub(r'[.!]$', '', text).strip().lower() in ('submit', 'ok', 'okay', 'click here', 'here') or (prop == 'jsx' and text.strip().lower() in ('click here', 'submit')):
            add('generic-button')
        if _RE_EASY.search(text):
            add('easy-words')
        if prop == 'placeholder' and _RE_ORDER.search(text):
            add('placeholder-order')
    return out


def counted(rel, text):
    """True when copy reads this file (not invented content)."""
    return rel.startswith('src/') and rel.endswith(('.ts', '.tsx')) and not rel.startswith('src/data/') and not rel.endswith('.d.ts') and rel.rsplit('/', 1)[-1] not in SAMPLE_DATA


def scan_files(texts):
    """The same as scan_tree for some files only: {rel: text}."""
    out = {}
    for rel, text in sorted(texts.items()):
        if not counted(rel, text):
            continue
        for rule, line, t, extra in scan_text(text, rel):
            out.setdefault(rule, {}).setdefault(t, []).append({'file': rel, 'line': line, 'extra': extra})
    return out


def scan_tree(root):
    """{rule: {text: [{'file', 'line', 'extra'}]}} for src/**/*.ts(x), without src/data/."""
    root, out = pathlib.Path(root), {}
    for f in sorted((root / 'src').rglob('*.ts*')):
        rel = f.relative_to(root).as_posix()
        if rel.startswith('src/data/') or rel.endswith('.d.ts') or f.name in SAMPLE_DATA:
            continue
        for rule, line, text, extra in scan_text(f.read_text(encoding='utf-8', errors='replace'), rel):
            out.setdefault(rule, {}).setdefault(text, []).append({'file': rel, 'line': line, 'extra': extra})
    return out


def compare(current, debt=None):
    """(new failures, known debt). A text main had n times may appear n times."""
    debt, new, known = DEBT if debt is None else debt, [], 0
    for rule in ORDER:
        for text, places in sorted(current.get(rule, {}).items()):
            was = debt.get(rule, {}).get(text, 0)
            known += min(len(places), was)
            for p in places[was:]:
                rid, what, how = RULES[rule]
                new.append({'where': '%s:%d' % (p['file'], p['line']), 'what': '%s (%s): %s  |  «%s»' % (rid, rule, what, text), 'how_to_fix': how % p['extra'] if '%s' in how else how, 'screenshot': None})
    return new, known
