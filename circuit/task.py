#!/usr/bin/env python3
"""The few commands a night agent needs. Nothing here pushes, opens a PR, merges or deletes.

  python3 -I task.py start ID      create (or reuse) this task's own copy; prints FOLDER, BRANCH, RECORD, BASE_FOLDER
  python3 -I task.py serve DIR     start that copy's app on a free port, or reuse the one running; prints URL
  python3 -I task.py unserve DIR   stop it (only a server this command started)
  python3 -I task.py gate ID       run the delivery gate on this task's copy: exit 0 passed, 1 failed, 4 not available yet
  python3 -I task.py criteria      the numbered rules of the rule list a checker answers one by one
  python3 -I task.py verdict ID N  is round N's checker.json complete? exit 0 valid, 1 not valid (says what is missing)
  python3 -I task.py deliver ID    can the last checked round go to the designer? exit 0 DELIVERY=ok or does_not_pass, 1 DELIVERY=no
  python3 -I task.py piece "Name" FILE THING [...]  after the designer answered «New piece: Name» in the chat: write their yes down
  python3 -I task.py time          minutes left before tonight's deadline

Layout, all under $NIGHT_DIR (default ~/projects/your-prototype-night):
  tasks/ID.json    the task: what was asked, what done looks like, who the end user is
  base-NAME/       starting points (read only), e.g. base-main
  t-ID/            one copy per task, on its own branch night-ID
  record/ID/       each agent's verdict and evidence for that task (not in git)
  circuit/         this folder: task.py, browser.py, the rule list, GATE_READY.json
  baselines/       what the gate compares each starting point with
"""
import datetime, fcntl, json, os, pathlib, re, signal, socket, subprocess, sys, time, urllib.request

NIGHT = pathlib.Path(os.environ.get("NIGHT_DIR") or pathlib.Path.home() / "projects/your-prototype-night")
# The main checkout of the prototype; every night copy links to its installed dependencies instead of installing its own.
PROTOTYPE = pathlib.Path(os.environ.get("PROTOTYPE_DIR") or pathlib.Path.home() / "projects/your-prototype")
MODULES = PROTOTYPE / "node_modules"
PORTS = range(5250, 5290)
# The builder must open the three design guides itself (a rule the designer added). Rounds started before this day are not checked.
GUIDES_FROM = datetime.datetime(2000, 1, 1)  # set to the moment you add this rule
TASTE_FROM = datetime.datetime(2000, 1, 1)  # rounds created after this also answer the "Taste" lines; set to the moment you add that section

# The rule list: one line per rule, in two sections (see SEEN_HEADING and TASTE_HEADING). Not included in this repository.
RULES_FILE = "RULES.md"
SEEN_HEADING = "## Checked on screen"  # rules the checker verifies on screen
TASTE_HEADING = "## Taste"             # taste rules, answered too since TASTE_FROM
# When the rules change with the designer's approval, the old list is kept under another name, and a round
# keeps being judged by the list it was built under. Newest first: (rounds created from this moment, file).
# Example: [(datetime.datetime(2000, 2, 1), "RULES.md"), (datetime.datetime(2000, 1, 1), "RULES-until-february.md")]
RULE_VERSIONS = []

GUIDES = ("interface-taste/SKILL.md", "f0-design/SKILL.md", "content-design/SKILL.md")
LOG_DIRS = [pathlib.Path.home() / ".claude/projects", pathlib.Path.home() / ".codex/sessions"]
# Optional command that prints "green" when the machine has memory to spare; then two gate runs may go at once.
MEMORY_CHECK = os.environ.get("MEMORY_CHECK")


def die(msg, code=2):
    print(f"ERROR: {msg}")
    sys.exit(code)


def git(cwd, *args, check=True):
    r = subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, text=True)
    if check and r.returncode:
        die(f"git {' '.join(args)} failed in {cwd}: {(r.stderr or r.stdout).strip()[:300]}")
    return r


def task(tid):
    if not tid or not all(c.isalnum() or c in "-_" for c in tid):
        die("the task id may only contain letters, digits, - and _")
    f = NIGHT / "tasks" / f"{tid}.json"
    if not f.exists():
        die(f"there is no task file {f}. Check the id you were given; do not create the file yourself.")
    return json.loads(f.read_text())


def start(tid):
    t = task(tid)
    rec = NIGHT / "record" / tid
    rec.mkdir(parents=True, exist_ok=True)
    base = t.get("base")
    if not base:
        print(f"RECORD={rec}\n(this task builds nothing: it has no copy of the prototype)")
        return
    based, d, br = NIGHT / f"base-{base}", NIGHT / f"t-{tid}", f"night-{tid}"
    if not based.exists():
        die(f"the starting point {based} is missing. Stop and report this; do not create it yourself.")
    if d.exists():
        print(f"reusing the copy that already exists for {tid}")
    else:
        if git(based, "rev-parse", "--verify", "--quiet", br, check=False).returncode == 0:
            git(based, "worktree", "add", str(d), br)
        else:
            git(based, "worktree", "add", "-b", br, str(d), f"night-base-{base}")
        (d / "node_modules").symlink_to(MODULES)
    print(f"FOLDER={d}\nBRANCH={br}\nRECORD={rec}\nBASE_FOLDER={based}")


def alive(pid):
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def answers(port):
    try:
        urllib.request.urlopen(f"http://localhost:{port}/", timeout=2).read(200)
        return True
    except Exception:
        return False


def taken(port):
    for fam, host in ((socket.AF_INET, "127.0.0.1"), (socket.AF_INET6, "::1")):
        try:
            with socket.socket(fam) as s:
                s.settimeout(0.5)
                if s.connect_ex((host, port)) == 0:
                    return True
        except OSError:
            pass
    return False


def server_files(d):
    """Server state and log live outside the copy, so they never end up in a commit."""
    sd = NIGHT / "servers"
    sd.mkdir(exist_ok=True)
    state, log = sd / f"{d.name}.json", sd / f"{d.name}.log"
    old, oldlog = d / ".circuit-server.json", d / ".circuit-server.log"
    if old.exists():
        old.replace(state)
    if oldlog.exists():
        oldlog.replace(log)
    return state, log


def tidy():
    lock = open(NIGHT / ".serve.lock", "w")
    fcntl.flock(lock, fcntl.LOCK_EX)
    for d in sorted(NIGHT.glob("t-*")) + sorted(NIGHT.glob("base-*")):
        server_files(d)
    print("tidied")


def serve(d):
    d = pathlib.Path(d).resolve()
    if not (d / "package.json").exists():
        die(f"{d} is not a copy of the prototype")
    if NIGHT.resolve() not in d.parents:
        die(f"{d} is not one of tonight's copies. Serve only folders under {NIGHT}.")
    lock = open(NIGHT / ".serve.lock", "w")
    fcntl.flock(lock, fcntl.LOCK_EX)  # one start at a time, so two agents never pick the same port
    f, logf = server_files(d)
    if f.exists():
        s = json.loads(f.read_text())
        if alive(s["pid"]) and answers(s["port"]):
            print(f"URL=http://localhost:{s['port']}")
            return
    for port in PORTS:
        if taken(port):
            continue
        log = open(logf, "w")
        proc = subprocess.Popen(["npx", "vite", "--port", str(port), "--strictPort"], cwd=d, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
        ok = False
        for _ in range(240):
            if proc.poll() is not None:
                break
            if answers(port):
                ok = True
                break
            time.sleep(0.5)
        if ok:
            f.write_text(json.dumps({"pid": proc.pid, "port": port}))
            print(f"URL=http://localhost:{port}")
            return
        if proc.poll() is None:
            os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
        tail = logf.read_text()[-600:]
        if "is already in use" in tail or "EADDRINUSE" in tail:
            continue
        die(f"the app did not start. The reason is usually a build error in the last change. End of {logf}:\n{tail}")
    die("no free port between 5250 and 5289. Report it; do not stop servers you did not start.")


def unserve(d):
    f, _ = server_files(pathlib.Path(d).resolve())
    if not f.exists():
        print("nothing to stop")
        return
    s = json.loads(f.read_text())
    try:
        os.killpg(os.getpgid(s["pid"]), signal.SIGTERM)
    except OSError:
        pass
    f.unlink()
    print("stopped")


def gate_key(d):
    """What exactly was checked: the commit plus any unsaved change."""
    import hashlib
    h = hashlib.sha1()
    for args in (("rev-parse", "HEAD"), ("diff", "HEAD"), ("status", "--porcelain")):
        h.update(git(d, *args).stdout.encode())
    # a different gate (GATE_READY.json) or a new commit of it must run again, not reuse an old result
    ready = NIGHT / "circuit" / "GATE_READY.json"
    if ready.exists():
        h.update(ready.read_bytes())
        try:
            gp = pathlib.Path(json.loads(ready.read_text())["gate_py"]).parent
            h.update(git(gp, "rev-parse", "HEAD", check=False).stdout.encode())
        except (ValueError, KeyError):
            pass
    return h.hexdigest()[:16]


def gate_slot():
    """One gate run at a time (two when the machine has memory to spare): each run needs about 3 GB."""
    told = False
    while True:
        mem = subprocess.run([MEMORY_CHECK], capture_output=True, text=True).stdout if MEMORY_CHECK else ""
        for i in range(2 if mem.startswith("green") else 1):
            f = open(NIGHT / f".gate.lock{i}", "w")
            try:
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                return f
            except BlockingIOError:
                f.close()
        if not told:
            print("waiting: another gate run is ahead", flush=True)
            told = True
        time.sleep(5)


def rules_file(born):
    """The rule list a round is judged by: the current one, or the one in force when the round folder was created."""
    if born is None:
        return RULES_FILE
    for since, name in RULE_VERSIONS:
        if born >= since:
            return name
    return RULE_VERSIONS[-1][1] if RULE_VERSIONS else RULES_FILE


def criteria_lines(taste=True, born=None):
    """The numbered lines a checker answers: first the "Checked on screen" section, then "Taste".
    born: when the round folder was created, so an older round reads the rules it was checked with."""
    seen, taste_out, cur = [], [], None
    for l in (NIGHT / "circuit" / rules_file(born)).read_text().splitlines():
        if l.startswith("## "):
            cur = "seen" if l.startswith(SEEN_HEADING) else "taste" if l.startswith(TASTE_HEADING) else None
        elif cur and l.startswith("- "):
            (seen if cur == "seen" else taste_out).append(l[2:])
    return seen + (["[Taste] " + x for x in taste_out] if taste else [])


def criteria():
    for i, l in enumerate(criteria_lines(), 1):
        print(f"{i}. {l}")


SPLIT = re.compile(r"[;\n|]|\\n|&&")
READS = re.compile(r"(^|[\s\"'(`])(cat|sed|head|tail|nl|less|more|bat|awk)\s")
WRITES = re.compile(r"(>>?|\btee\b(\s+-a)?|\bsed\s+-i\b.*|\bcp\b.*|\bmv\b.*|Add File:|Update File:|write_text\(.*|json\.dump\(.*)\s*['\"]?\S*builder\.json"
                    r"|open\([^)]*builder\.json[^)]*['\"][wa]")


def tool_calls(path):
    """(kind, text) for each tool call in a Claude Code or Codex session log: kind is read, write or cmd."""
    with open(path, "rb") as fh:
        for line in fh:
            if b"SKILL.md" not in line and b"builder.json" not in line:
                continue
            try:
                e = json.loads(line)
            except ValueError:
                continue
            p = e.get("payload")
            if isinstance(p, dict) and e.get("type") == "response_item":  # Codex
                t = p.get("arguments") if p.get("type") == "function_call" else p.get("input") if p.get("type") == "custom_tool_call" else \
                    json.dumps(p.get("action")) if p.get("type") == "local_shell_call" else None
                if isinstance(t, str):
                    yield "cmd", t
                continue
            c = (e.get("message") or {}).get("content") if isinstance(e.get("message"), dict) else None
            for b in c if isinstance(c, list) else []:
                if not isinstance(b, dict) or b.get("type") != "tool_use" or not isinstance(b.get("input"), dict):
                    continue
                i, name = b["input"], b.get("name")
                if name == "Read":
                    yield "read", str(i.get("file_path", ""))
                elif name in ("Write", "Edit", "MultiEdit"):
                    yield "write", str(i.get("file_path", ""))
                elif name == "Bash":
                    yield "cmd", str(i.get("command", ""))


def expand(parts):
    """Fill in simple shell variables (S=…/content-design/SKILL.md; sed -n 1,80p $S) so a read through a variable still counts."""
    env, out = {}, []
    for s in parts:
        for k in sorted(env, key=len, reverse=True):
            s = s.replace("${" + k + "}", env[k]).replace("$" + k, env[k])
        m = re.match(r"\s*(?:export\s+)?([A-Za-z_]\w*)=(['\"]?)([^\s'\"]+)\2\s*$", s)
        if m:
            env[m.group(1)] = m.group(3)
        out.append(s)
    return out


def builder_logs(tid, n, since):
    """The session logs that wrote record/ID/round-N/builder.json, each with the design guides it opened."""
    since = max(since, time.time() - 3 * 86400) - 60
    target, rnd = f"record/{tid}/round-{n}/builder.json", re.compile(rf"round-{n}(?!\d)")
    found = []
    for root in LOG_DIRS:
        for f in root.rglob("*.jsonl") if root.exists() else []:
            try:
                if f.stat().st_mtime < since:
                    continue
                with open(f, "rb") as fh:
                    data = fh.read()
            except OSError:
                continue
            if f"record/{tid}".encode() not in data or b"builder.json" not in data:
                continue
            wrote, opened = False, set()
            for kind, t in tool_calls(f):
                if kind == "read":
                    opened |= {g for g in GUIDES if t.endswith(g)}
                elif kind == "write":
                    wrote = wrote or t.endswith(target)
                else:
                    parts = expand(SPLIT.split(t))
                    opened |= {g for g in GUIDES for s in parts if g in s and READS.search(s)}
                    if not wrote and f"record/{tid}" in t and rnd.search(t):
                        wrote = any(WRITES.search(s) for s in parts)
            if wrote:
                found.append((f, opened))
    return found


def guides_check(tid, n, d):
    """(problem, warning): did the builder of this round open the three design guides with a file-read tool?"""
    st = d.stat()
    born = getattr(st, "st_birthtime", st.st_mtime)
    if datetime.datetime.fromtimestamp(born) < GUIDES_FROM:
        return None, None
    logs = builder_logs(tid, n, born)
    if not logs:
        return None, (f"WARNING: no session log of the builder of round {n} was found (none in {', '.join(str(x) for x in LOG_DIRS)} from the last 3 days "
                      f"wrote record/{tid}/round-{n}/builder.json), so it was NOT checked whether the builder opened the design guides. This alone does not make the verdict not valid.")
    f, opened = max(logs, key=lambda x: len(x[1]))
    missing = [g.split("/")[0] for g in GUIDES if g not in opened]
    if missing:
        return (f"the builder of round {n} did not open {', '.join(missing)} with a file-read tool in its own session ({f}). "
                f"Send the round back to the builder: it opens the guides and checks its work against them."), None
    return None, None


def verdict_check(tid, n):
    """(problems, warning, checker.json) of round N, or exit 1 when there is no readable checker.json."""
    d = NIGHT / "record" / tid / f"round-{n}"
    f = d / "checker.json"
    if not f.exists():
        die(f"{f} does not exist", 1)
    try:
        v = json.loads(f.read_text())
    except ValueError as e:
        die(f"{f} is not valid JSON: {e}", 1)
    rows = v.get("criteria")
    bad = []
    if not isinstance(rows, list) or not rows:
        bad.append("`criteria` is missing or empty")
        rows = []
    by = {r.get("n"): r for r in rows if isinstance(r, dict)}
    st = d.stat()
    born = datetime.datetime.fromtimestamp(getattr(st, "st_birthtime", st.st_mtime))
    taste = born >= TASTE_FROM
    for i, line in enumerate(criteria_lines(taste, born), 1):
        r = by.get(i)
        if r is None:
            bad.append(f"rule {i} not answered: {line[:80]}")
        elif r.get("ok") is None:
            if not r.get("why"):
                bad.append(f"rule {i} says it does not apply but not why")
        else:
            shot = r.get("screenshot")
            if not shot or not ((d / shot).exists() or pathlib.Path(shot).exists()):
                bad.append(f"rule {i} has no screenshot that exists")
    if v.get("passed") and any(r.get("ok") is False for r in by.values()):
        bad.append("`passed` is true with a broken rule")
    problem, warning = guides_check(tid, n, d)
    if problem:
        bad.append(problem)
    return bad, warning, v


def verdict(tid, n):
    """A verdict counts only if it answers every on-screen rule."""
    bad, warning, v = verdict_check(tid, n)
    if bad:
        print("VERDICT=not_valid  Send it back to the checker; do not show the designer the work as checked.")
        print("\n".join("- " + b for b in bad))
        if warning:
            print(warning)
        sys.exit(1)
    print("VERDICT=valid  passed=" + str(bool(v.get("passed"))).lower())
    if warning:
        print(warning)


def deliver(tid):
    """Can the work go to the designer? Only the last round with a checker.json counts."""
    task(tid)
    rec = NIGHT / "record" / tid
    rounds = [int(m.group(1)) for p in (rec.iterdir() if rec.exists() else []) if (m := re.fullmatch(r"round-(\d+)", p.name)) and (p / "checker.json").exists()]
    if not rounds:
        print(f"DELIVERY=no  No round of {tid} has a checker.json yet: a fresh checker has to check the work first.")
        sys.exit(1)
    n = max(rounds)
    bad, warning, v = verdict_check(tid, str(n))
    if bad:
        print(f"DELIVERY=no  The verdict of round {n} is not valid. Fix what is listed (`task.py verdict {tid} {n}` says the same) before anything goes to the designer:")
        print("\n".join("- " + b for b in bad))
    elif v.get("passed") is True:
        print(f"DELIVERY=ok  Round {n} passed with a valid verdict: show the designer the work.")
    else:
        def said(x):  # checkers name the parts of a failure in different words
            if not isinstance(x, dict):
                return str(x)
            where = [str(x[k]) for k in ("point", "n", "title", "page") if x.get(k)][:2]
            what = [str(x[k]) for k in ("wrong", "what_i_saw", "seen", "what", "problem") if x.get(k)][:1]
            return ": ".join(where + what) or json.dumps(x, ensure_ascii=False)
        fails = [said(x) for x in v.get("failures") or []] \
            or [f"rule {r.get('n')}: {r.get('why', '')}" for r in v.get("criteria") or [] if isinstance(r, dict) and r.get("ok") is False]
        if n < 4:
            print(f"DELIVERY=no  Round {n} did not pass. Run a short round {n + 1}: the builder fixes only these, then a NEW fresh checker looks only at what was fixed.")
        else:
            print(f"DELIVERY=does_not_pass  Round {n} still fails after {n} rounds. Stop the rounds: show the designer the work marked «does not pass», with these failures.")
        print("\n".join("- " + " ".join(f.split())[:300] for f in fails) or "- (the checker listed no failures: read its checker.json)")
    if warning:
        print(warning)
    sys.exit(0 if not bad and (v.get("passed") is True or n >= 4) else 1)


def gate_run(tid):
    """Internal: the detached run itself. Started by `gate`, never by hand."""
    t = task(tid)
    cfg = json.loads((NIGHT / "circuit" / "GATE_READY.json").read_text())
    d, out = NIGHT / f"t-{tid}", NIGHT / "record" / tid / "gate"
    key = sys.argv[3]
    slot = gate_slot()
    cmd = [sys.executable, "-I", cfg["gate_py"], "--root", str(d), "--baseline", str(NIGHT / "baselines" / f"{t['base']}.json"), "--out", str(out / "last")] + cfg.get("extra", [])
    removes = NIGHT / "record" / tid / "removes.json"
    if removes.exists():
        cmd += ["--task", str(removes)]
    r = subprocess.run(cmd, text=True, capture_output=True)
    (out / "output.txt").write_text(r.stdout[-8000:] + ("\n--- errors ---\n" + r.stderr[-1500:] if r.returncode not in (0, 1) else ""))
    tmp = out / "exit.tmp"
    tmp.write_text(json.dumps({"key": key, "code": r.returncode, "at": time.strftime("%H:%M")}))
    os.replace(tmp, out / "exit.json")
    slot.close()


def gate(tid):
    t = task(tid)
    ready = NIGHT / "circuit" / "GATE_READY.json"
    base = t.get("base")
    if not base or not ready.exists() or not (NIGHT / "baselines" / f"{base}.json").exists():
        print('GATE=not_available  (the gate is not installed yet tonight; write gate "not_available" in your result and go on)')
        sys.exit(4)
    d, out = NIGHT / f"t-{tid}", NIGHT / "record" / tid / "gate"
    if not d.exists():
        die(f"{d} does not exist: run `task.py start {tid}` first")
    out.mkdir(parents=True, exist_ok=True)
    key = gate_key(d)
    exitf, runf = out / "exit.json", out / "run.json"

    def finished():
        if exitf.exists():
            e = json.loads(exitf.read_text())
            if e["key"] == key:
                return e
        return None

    e = finished()
    if not e:
        run = json.loads(runf.read_text()) if runf.exists() else None
        if not (run and run["key"] == key and alive(run["pid"])):
            if run and alive(run["pid"]):  # a run on an older state of the copy: stop it, it no longer says anything
                try:
                    os.killpg(os.getpgid(run["pid"]), signal.SIGTERM)
                except OSError:
                    pass
            log = open(out / "run.log", "w")
            proc = subprocess.Popen([sys.executable, "-I", __file__, "_gate_run", tid, key], stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
            runf.write_text(json.dumps({"pid": proc.pid, "key": key, "started": time.strftime("%H:%M")}))
        for _ in range(45):  # wait up to 90 seconds in this call
            time.sleep(2)
            e = finished()
            if e:
                break
    if not e:
        print(f"GATE=running  A run takes about 1 to 2 minutes, longer if another run is ahead (one at a time, for memory). "
              f"It keeps going by itself: call `task.py gate {tid}` again in a minute to collect the result. Do not change files in your copy meanwhile, or the run starts over.")
        sys.exit(5)
    sys.stdout.write((out / "output.txt").read_text())
    if e["code"] not in (0, 1):
        print(f'\nGATE=broken (exit {e["code"]}): this is a fault in the gate, not in your work. Write gate "not_available" and quote the lines above in gate_objections.')
        sys.exit(4)
    if e["code"] == 0:
        print("\nGATE=passed")
    else:
        print(f"\nGATE=failed  Fix what is listed above and run it again. If a line is about something you removed or renamed ON PURPOSE because the task asks for it, do not put it back: "
              f'list those exact labels in {NIGHT / "record" / tid / "removes.json"} as {{"removes": ["label one", "label two"]}} and run again. The checker reviews every removal you declare.')
    sys.exit(e["code"])


def minutes_left():
    f = NIGHT / "deadline"
    if not f.exists():
        print("MINUTES_LEFT=unknown (no deadline set)")
        return
    left = int((datetime.datetime.fromisoformat(f.read_text().strip()) - datetime.datetime.now()).total_seconds() // 60)
    print(f"MINUTES_LEFT={left}")
    if left < 15:
        print("Less than 15 minutes: do not start anything new. Commit what works, write your result file and return now.")


if __name__ == "__main__":
    a = sys.argv[1:]
    if a == ["time"]:
        minutes_left()
    elif a == ["criteria"]:
        criteria()
    elif len(a) == 3 and a[0] == "verdict":
        verdict(a[1], a[2])
    elif len(a) == 2 and a[0] == "deliver":
        deliver(a[1])
    elif len(a) >= 4 and a[0] == "piece":  # a new custom component needs the designer's yes; the gate's approvals.py records it
        gate_py = pathlib.Path(json.loads((NIGHT / "circuit" / "GATE_READY.json").read_text())["gate_py"])
        sys.exit(subprocess.run([sys.executable, "-I", str(gate_py.with_name("approvals.py")), "record", *a[1:]]).returncode)
    elif a == ["tidy"]:
        tidy()
    elif len(a) == 3 and a[0] == "_gate_run":
        gate_run(a[1])
    elif len(a) == 2 and a[0] in ("start", "serve", "unserve", "gate"):
        {"start": start, "serve": serve, "unserve": unserve, "gate": gate}[a[0]](a[1])
    else:
        die("usage: task.py start ID | serve DIR | unserve DIR | gate ID | criteria | verdict ID N | deliver ID | piece NAME FILE THING... | time")
