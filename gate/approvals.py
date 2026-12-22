"""A piece of our own needs the design lead's yes. The yes is their own message in the chat, never an agent's word.

  python3 -I approvals.py ask-format                      how to ask them
  python3 -I approvals.py record "Name" FILE THING [...]  after they answered: finds the question and the answer in the
                                                          chat and writes it down. THING is what the gate calls the piece:
                                                          the component's name, or the class of a framed box (.x-card)

The question is a message of an agent's thread holding the line «New piece: Name»; the answer is the first message
typed by the design lead in that same thread afterwards. The chat app records who wrote each message (a person or
an agent), and the gate reads it again every time, so an agent cannot approve its own piece.

How it reads the answer: read the designer's reply from your chat app's local store; adapt `_own_words` and the
queries in `answer_to()` to it. The queries below are only an EXAMPLE, written for a SQLite store with one row per
message (thread, time, who wrote it, text); the rest does not change.
"""
import json
import os
import pathlib
import re
import sqlite3
import sys

# Where approvals are written down: one entry per approved piece, with the message that approved it.
FILE = pathlib.Path(__file__).resolve().parents[1] / 'circuit' / 'approved-pieces.json'
# Set to your chat app's local store (read only): the database file and the table that holds its messages.
# GATE_CHAT_DB overrides the file.
DB = pathlib.Path(os.environ.get('GATE_CHAT_DB') or pathlib.Path.home() / '.your-chat-app/store.sqlite')
TABLE = 'messages'
ASK = 'New piece: '
# An answer that starts like this is a no. Add the words your designer uses.
_NO = re.compile(r'(?i)^\W*(no\b|nope|not yet|wait|stop|hold on|nop|ni hablar|espera|todav[ií]a no|a[uú]n no|para\b)')


def _db():
    c = sqlite3.connect('file:%s?mode=ro' % DB, uri=True, timeout=20)
    c.row_factory = sqlite3.Row
    return c


def _own_words(text):
    """What the designer typed, without what they quoted from our messages. ADAPT: if your chat app stores quotes
    or replies inside the text, strip them here so that only their own words are judged."""
    return ' '.join((text or '').split())


def _asks(text, name):
    return any(re.sub(r'[*_`«»".]', '', line).strip(' -').casefold() == (ASK + name).casefold() for line in (text or '').splitlines())


def answer_to(name, con=None):
    """The design lead's answer to the last «New piece: name», or (None, why)."""
    con = con or _db()
    # EXAMPLE QUERY: adapt the table and column names to your chat app's store. It needs, per message: the thread,
    # the time, whether an agent or a person wrote it, and the text.
    rows = con.execute("select thread_id, created_at, text t from %s where author='agent' and text like ? order by created_at desc" % TABLE, ('%' + ASK.strip() + '%',)).fetchall()
    asked = [r for r in rows if _asks(r['t'], name)]
    if not asked:
        return None, 'nobody has asked the design lead: no message in the chat has the line «%s%s»' % (ASK, name)
    q = asked[0]
    # EXAMPLE QUERY: the person's messages in the same thread after the question. Only messages a person typed count,
    # never ones an agent wrote on their behalf: use whatever field your chat app keeps for that.
    a = con.execute("select message_id, created_at, text t from %s where thread_id=? and author='person' and created_at>? order by created_at" % TABLE, (q['thread_id'], q['created_at'])).fetchall()
    a = [r for r in a if _own_words(r['t']) and not _own_words(r['t']).startswith('/')]
    if not a:
        return None, 'the design lead was asked and has not answered yet'
    words = _own_words(a[0]['t'])
    if _NO.match(words):
        return None, 'the design lead answered: «%s»' % words[:200]
    return {'message': a[0]['message_id'], 'thread': q['thread_id'], 'at': a[0]['created_at'], 'words': words[:400]}, ''


def load():
    try:
        return json.loads(FILE.read_text())
    except OSError:
        return []


def approval(file, thing, entries=None, con=None):
    """(entry, '') when the design lead said yes to this piece in this file, or (None, why)."""
    names = {thing} | set(re.findall(r'\.[A-Za-z][\w-]+', thing))
    mine = [e for e in (load() if entries is None else entries) if e.get('file') == file and names & set(e.get('covers', []))]
    if not mine:
        return None, 'the design lead has not approved it'
    why = ''
    for e in mine:
        try:
            got, why = answer_to(e['name'], con)
        except sqlite3.Error as x:
            return None, 'the answer could not be read in the chat app (%s)' % x
        if got and got['message'] == e.get('message'):
            return dict(e, **got), ''
        why = why or 'the message written down is not the design lead\'s answer'
    return None, why


def record(name, file, things):
    got, why = answer_to(name)
    if not got:
        print('PIECE=no  %s. Build it with F0 meanwhile.' % why)
        return 1
    if FILE.exists():
        entries = load()
    else:
        entries = []
    entries = [e for e in entries if (e['name'], e['file']) != (name, file)] + [dict(got, name=name, file=file, covers=things)]
    tmp = FILE.with_suffix('.tmp')
    tmp.write_text(json.dumps(entries, ensure_ascii=False, indent=1) + '\n')
    tmp.replace(FILE)
    print('PIECE=written  Their words: «%s». If they do not say yes to this piece, take the entry out of %s and build it with F0.' % (got['words'], FILE))
    return 0


if __name__ == '__main__':
    a = sys.argv[1:]
    if len(a) >= 4 and a[0] == 'record':
        sys.exit(record(a[1], a[2], a[3:]))
    print(__doc__)
    sys.exit(0 if a == ['ask-format'] else 2)
