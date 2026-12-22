#!/usr/bin/env python3
"""A headless browser an agent drives one step at a time, like a person: look, then act.

Every command attaches to the same browser process, so the page and the app's
in-memory state survive between commands. After every action it saves a
screenshot and prints its path: read that image before deciding the next step.

  python3 -I browser.py start  NAME [--size WxH]   start a browser called NAME (1440x900 unless --size, e.g. 1024x768 or 390x844)
  python3 -I browser.py goto   NAME URL
  python3 -I browser.py click  NAME "visible text" [--nth N]
  python3 -I browser.py click  NAME --at X,Y | --css SELECTOR
  python3 -I browser.py hover  NAME "visible text" | --at X,Y | --css SELECTOR
  python3 -I browser.py type   NAME "text" [--css SELECTOR]   types into the focused field
  python3 -I browser.py press  NAME Enter
  python3 -I browser.py scroll NAME 600         pixels down (negative = up)
  python3 -I browser.py text   NAME             visible text of the page
  python3 -I browser.py shot   NAME [FILE.png] [--full]
  python3 -I browser.py stop   NAME

Screenshots and state live in circuit/out/browser-NAME/ (or $CIRCUIT_OUT/browser-NAME/).
Exit code 0 = the step happened. Anything else prints what went wrong and what to try.
"""
import argparse, json, os, pathlib, signal, socket, subprocess, sys, time, urllib.request

HERE = pathlib.Path(__file__).resolve().parent
OUT = pathlib.Path(os.environ.get("CIRCUIT_OUT") or HERE / "out")
# Playwright's headless shell on macOS (arm64). Set HEADLESS_SHELL to point at another build or machine.
SHELL = pathlib.Path(os.environ.get("HEADLESS_SHELL") or pathlib.Path.home() / "Library/Caches/ms-playwright/chromium_headless_shell-1255/chrome-headless-shell-mac-arm64/chrome-headless-shell")
CHROME = pathlib.Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
W, H = 1440, 900


def die(msg, code=2):
    print(f"ERROR: {msg}")
    sys.exit(code)


def folder(name):
    d = OUT / f"browser-{name}"
    d.mkdir(parents=True, exist_ok=True)
    return d


def state(name):
    f = folder(name) / "state.json"
    if not f.exists():
        die(f'no browser called "{name}". Start it first: python3 -I browser.py start {name}')
    s = json.loads(f.read_text())
    try:
        os.kill(s["pid"], 0)
    except OSError:
        die(f'the browser "{name}" is no longer running (it lost the app\'s in-memory state). Start it again and redo the steps.')
    return s


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def reap(minutes=20):
    """Stop browsers nobody has used for a while: agents forget them and each can hold 1 GB or more."""
    n = 0
    for f in OUT.glob("browser-*/state.json"):
        try:
            if time.time() - f.stat().st_mtime < minutes * 60:
                continue
            pid = json.loads(f.read_text())["pid"]
            try:
                os.killpg(os.getpgid(pid), signal.SIGTERM)
                n += 1
            except OSError:
                pass
            f.unlink()
        except (OSError, KeyError, ValueError):
            pass
    if n:
        print(f"(stopped {n} browsers left idle for more than {minutes} minutes)")
    return n


def start(name, size=None):
    global W, H
    reap()
    if size:
        try:
            W, H = (int(x) for x in size.lower().split("x"))
        except ValueError:
            die("--size must look like 390x844")
    d = folder(name)
    f = d / "state.json"
    if f.exists():
        try:
            os.kill(json.loads(f.read_text())["pid"], 0)
            print(f'browser "{name}" is already running')
            return
        except (OSError, KeyError, ValueError):
            pass
    port = free_port()
    if SHELL.exists():
        cmd = [str(SHELL), f"--remote-debugging-port={port}", f"--window-size={W},{H}", f"--user-data-dir={d / 'profile'}", "--no-first-run", "--hide-scrollbars", "about:blank"]
    elif CHROME.exists():
        cmd = [str(CHROME), "--headless=new", f"--remote-debugging-port={port}", f"--window-size={W},{H}", f"--user-data-dir={d / 'profile'}", "--no-first-run", "--no-default-browser-check", "about:blank"]
    else:
        die("no browser found on this machine (looked for Playwright's headless shell and Google Chrome)")
    p = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    for _ in range(60):
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{port}/json/version", timeout=1).read()
            break
        except Exception:
            time.sleep(0.25)
    else:
        p.kill()
        die("the browser did not start within 15 seconds")
    f.write_text(json.dumps({"pid": p.pid, "port": port, "step": 0, "w": W, "h": H}))
    print(f'browser "{name}" started ({W}x{H}). Next: goto {name} URL')


def stop(name):
    f = folder(name) / "state.json"
    if not f.exists():
        print("nothing to stop")
        return
    s = json.loads(f.read_text())
    try:
        os.killpg(os.getpgid(s["pid"]), signal.SIGTERM)
    except OSError:
        pass
    f.unlink()
    print(f'browser "{name}" stopped')


def target(page, a):
    """The element an action refers to, plus a short description of it."""
    if a.at:
        return None, f"point {a.at}"
    if a.css:
        loc = page.locator(a.css)
        n = loc.count()
        if n == 0:
            die(f"nothing matches the selector {a.css!r}. Run `text` or `shot` to see what is on the page.")
        return loc.nth(a.nth or 0), f"{a.css} ({n} match{'es' if n != 1 else ''})"
    t = a.what
    if not t:
        die("say what to act on: visible text in quotes, --at X,Y or --css SELECTOR")
    found = []
    for role in ("button", "link", "tab", "menuitem", "option", "checkbox", "radio", "switch", "row"):
        loc = page.get_by_role(role, name=t)
        for i in range(min(loc.count(), 8)):
            if loc.nth(i).is_visible():
                found.append((role, loc.nth(i)))
    if not found:
        loc = page.get_by_text(t)
        for i in range(min(loc.count(), 8)):
            if loc.nth(i).is_visible():
                found.append(("text", loc.nth(i)))
    if not found:
        die(f'nothing visible with the text "{t}". Run `text` to read the page, or `shot` and use --at X,Y.')
    n = a.nth or 0
    if n >= len(found):
        die(f'only {len(found)} visible match(es) for "{t}"; --nth {n} is out of range')
    if len(found) > 1 and a.nth is None:
        print(f'{len(found)} visible matches for "{t}"; using the first. Others (pick with --nth):')
        for i, (role, el) in enumerate(found[:6]):
            b = el.bounding_box() or {}
            print(f"   --nth {i}: {role} at {round(b.get('x', 0))},{round(b.get('y', 0))} · {(el.inner_text() or '').strip()[:60]!r}")
    role, el = found[n]
    return el, f'{role} "{t}"'


def main():
    if len(sys.argv) == 1:
        print(__doc__)
        return
    ap = argparse.ArgumentParser(add_help=False)
    ap.add_argument("cmd")
    ap.add_argument("name")
    ap.add_argument("what", nargs="?")
    ap.add_argument("--at")
    ap.add_argument("--css")
    ap.add_argument("--size")
    ap.add_argument("--nth", type=int)
    ap.add_argument("--full", action="store_true")
    a = ap.parse_args()
    if a.cmd == "reap":
        reap(int(a.name) if a.name.isdigit() else 20)
        print("reaped")
        return
    if a.cmd == "start":
        return start(a.name, a.size)
    if a.cmd == "stop":
        return stop(a.name)
    s = state(a.name)
    d = folder(a.name)
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        try:
            br = p.chromium.connect_over_cdp(f"http://127.0.0.1:{s['port']}")
        except Exception as e:
            die(f"could not attach to the browser: {str(e)[:120]}. Stop it and start it again.")
        ctx = br.contexts[0]
        page = ctx.pages[-1] if ctx.pages else ctx.new_page()
        page.set_viewport_size({"width": s.get("w", W), "height": s.get("h", H)})
        problems = []
        page.on("pageerror", lambda e: problems.append(f"page error: {str(e)[:200]}"))
        page.on("console", lambda m: problems.append(f"console error: {m.text[:200]}") if m.type == "error" else None)
        acted = True
        try:
            if a.cmd == "goto":
                if not a.what:
                    die("goto needs a URL")
                r = page.goto(a.what, wait_until="load", timeout=45000)
                if r and r.status >= 400:
                    print(f"WARNING: the page answered {r.status}")
            elif a.cmd in ("click", "hover"):
                el, desc = target(page, a)
                if el is None:
                    x, y = (float(v) for v in a.at.split(","))
                    page.mouse.move(x, y)
                    if a.cmd == "click":
                        page.mouse.click(x, y)
                else:
                    getattr(el, a.cmd)(timeout=8000)
                print(f"{a.cmd}: {desc}")
            elif a.cmd == "type":
                if a.css:
                    page.locator(a.css).nth(a.nth or 0).click(timeout=8000)
                page.keyboard.type(a.what or "", delay=15)
                print(f"typed {len(a.what or '')} characters")
            elif a.cmd == "press":
                page.keyboard.press(a.what or "Enter")
                print(f"pressed {a.what or 'Enter'}")
            elif a.cmd == "scroll":
                vp = page.viewport_size or {"width": W, "height": H}
                page.mouse.move(vp["width"] * 0.6, vp["height"] * 0.55)  # scroll the main content, as a person with the pointer over the page would
                page.mouse.wheel(0, float(a.what or 600))
            elif a.cmd == "text":
                acted = False
                t = page.evaluate("() => document.body.innerText")
                print(f"URL: {page.url}\n---\n{t[:7000]}" + ("\n… (cut at 7000 characters)" if len(t) > 7000 else ""))
            elif a.cmd == "shot":
                acted = False
            else:
                die(f"unknown command {a.cmd!r}. See the top of browser.py for the list.")
        except SystemExit:
            raise
        except Exception as e:
            die(f"{a.cmd} failed: {str(e).splitlines()[0][:200]}. Take a `shot` to see the page as it is now.")
        if acted:
            try:
                page.wait_for_load_state("networkidle", timeout=4000)
            except Exception:
                pass
            page.wait_for_timeout(500)
        if a.cmd != "text":
            s["step"] = s.get("step", 0) + 1
            (d / "state.json").write_text(json.dumps(s))
            f = pathlib.Path(a.what) if (a.cmd == "shot" and a.what) else d / f"step-{s['step']:03d}-{a.cmd}.png"
            f.parent.mkdir(parents=True, exist_ok=True)
            page.screenshot(path=str(f), full_page=a.full)
            print(f"URL: {page.url}\nscreenshot: {f}")
        for x in problems[:5]:
            print(x)
        # Leave the browser running: closing here would only detach.


if __name__ == "__main__":
    main()
