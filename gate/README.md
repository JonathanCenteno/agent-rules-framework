# Delivery gate

One command that says PASS or FAIL before a screen is handed to the design lead. No model, no opinion:
only mistakes a machine can decide. It fails on **new** problems only.

It was built for a prototype of a B2B web product made with React, Vite and
[F0](https://github.com/factorialco/f0), Factorial's open-source design system. The code is shared as it runs;
every list that described that product (its routes, its screens, its texts, the debt it carried) has been
emptied. The section [Data files](#data-files) says what goes in each one.

## Default: compared with the change's own starting point (nothing stored)

The reference is not a file. Each run works it out from git: the **starting point** is the merge-base of the
checked folder's HEAD with its base branch (`night-base-<base>` from `tasks/<ID>.json` for a task copy,
`origin/main`, `main`; the closest one wins, so a copy that took in a newer main is compared with that main).
The gate itself stores nothing in this mode: it does not read `--baseline` or the `*-debt.json` files. The circuit's
`task.py` still passes a stored baseline (`baselines/<base>.json`) and reports the gate as not available when that file
is missing, so a circuit set-up needs one per base branch (written once with `--update-baseline`).

- **Code** (`only-f0`, `copy`, banned texts, copies of shared components, icons): only the files changed since
  the starting point (committed, not committed and new), each counted against the same file at the starting
  point. Under a second, no browser, no queue.
- **Screens**: only the ones the change touches, worked out from the source (which files import the changed
  ones, which `<Route>` in `src/App.tsx` and the nested `<Routes>` draws them, turned into addresses written in
  src), plus `routes`/`states` of the task. Closest first, 6 at most (`--max-screens`); the rest are listed as
  left out. The starting point is laid out read only with `git archive` in `gate/.cache/start-<commit>/` and its
  screens are opened in the same run: what the same screen (or the same click) already had there is **old**,
  listed in `result.json` under `scope.old`, and does not fail. `nothing-lost` compares each screen with the same
  screen at the starting point; `removes` still applies.
- One dev server at a time (first the starting point, then the change), two screens at once: about 3.3 GB at
  the peak, 1.5 to 2 minutes for a change of a few screens.

`result.json` keeps its shape and adds `scope`: the starting point, the files changed and checked, the screens
opened and why, the screens left out, and every old finding. `baseline` names the starting point commit.
`--mode full` is the previous gate (every screen against a stored baseline; `--update-baseline` implies it).

## Run it

```
python3 -I gate/gate.py                      # against the starting point (default): 1.5 to 2 minutes
python3 -I gate/gate.py --base origin/main   # choose the starting point by hand
python3 -I gate/gate.py --only only-f0       # one check (only-f0 and copy need no browser: under a second)
python3 -I gate/gate.py --mode full          # the previous gate: every screen against gate/baseline.json, 6 to 11 minutes
```

Checking another checkout of the same repo. The `gate/` folder can sit anywhere on disk, on its own or
inside a checkout; the folder being checked must have its `node_modules` (a link to the main copy's is
fine). The gate uses that folder's own `vite` and `tsc` and never installs or downloads anything:

```
python3 -I /abs/gate/gate.py --root /abs/other/worktree --baseline /abs/baseline.json --out /abs/outdir
```

| Option | Meaning | Default |
|---|---|---|
| `--root DIR` | the checkout to check (it must have `src/App.tsx` and `package.json`) | the folder that contains `gate/` |
| `--baseline FILE` | `--mode full` only: baseline to compare with; `--update-baseline` writes this file. Accepted and ignored in the default mode | `gate/baseline.json` |
| `--out DIR` | where `result.json`, `screenshots/` and `server.log` go | `gate/out/<time>-<pid>/` |
| `--task FILE` | `{"removes": ["texts or labels removed on purpose"], "routes": ["/extra/deep/link"], "states": [{"route": "/orders/123", "click": ["text", "text"]}]}` | none |
| `--only ID` | `starts`, `only-f0`, `copy`, `not-broken`, `nothing-lost` or `clickable` | all |
| `--jobs N` | screens open at once. Each one costs about 1 GB; 4 is twice as fast and twice as heavy | 2 |
| `--max-routes N` | most addresses opened | 120 |
| `--open N` | most things opened with a click (0: none; 200: all there is, slower, to write the debt of a new detector) | 8 (`change`), 45 (`full`) |
| `--browser shell\|chrome` | Playwright's headless shell (light) or the full Google Chrome | `shell` |
| `--mode change\|full` | against the starting point, or every screen against a stored baseline | `change` |
| `--base REF` | the starting point (commit or branch) | worked out from git |
| `--max-screens N` | most touched screens opened | 6 |
| `--update-baseline` | accept today's state as the new baseline. Prints a loud warning. **Design lead only, never agents.** Refused when the app does not start cleanly: the file is left untouched and the exit code is 1. | |

Exit code: `0` PASS, `1` FAIL (something new is wrong, or a check could not run), `2` cannot run at all
(no baseline, unreadable task file, `--root` is not the prototype or has no `node_modules`). Stopped with
Ctrl-C or `kill`, it stops its server and browser and leaves with 130 or 143.

The gate starts its own dev server on a free port between 5230 and 5249 (with `vite.gate.config.mjs`, which
loads the project's own Vite config and only moves the dependency cache and adds an id the gate can ask for),
opens every screen in a headless browser at 1440x900 (two at a time, each in a fresh browser context that is
closed once measured) and stops that server at the end. It never touches a server it did not start. Run one
gate at a time on a machine that is short of memory.

## The result

A short report on screen and `result.json` in the output folder:

```
{"passed": bool, "commit": "<short commit id> +N local changes", "root": "...", "seconds": 195, "peak_memory_mb": 3300,
 "checks": [{"id", "name", "passed", "known_debt": n,
             "new_failures": [{"where", "what", "how_to_fix", "screenshot"}]}],
 "task": {...}, "baseline": {"file", "commit", "created"},
 "details": {"routes": [every screen opened, how it was found], "same_screen": {address: screen it leads to},
             "browser": "...", "unstable": {...}, per-check numbers}}
```

`where` is `file:line` for code, or the route plus the visible text for screens. `screenshot` is the
absolute path of a cropped picture with the problem framed in magenta (on-screen failures only). Every message
says what is wrong, where, and how to fix it naming the F0 piece, because the reader is an agent that will act
on it without a person.

## What each check looks at

| Check | Looks at |
|---|---|
| `starts` | `tsc -b` passes (the project's own, what `npx tsc -b` runs); the server starts; every screen opens with real content, no Vite error overlay, no uncaught error, no console error, no failed request; a link or task address that falls back to `/home` is a dead link. Known noise lives in `ignore.json` with its reason. |
| `only-f0` | In `src/**/*.tsx` and `*.css` outside `src/kit/`: raw `<button>`, `<input>`, `<select>`, `<textarea>`, `<table>`; colours written by hand (hex, numeric `rgb()`/`hsl()`); inline `style={{}}` that sets sizes or colours; Tailwind values in square brackets; a shared component rebuilt by hand (`components.json`); a banned text (`banned-texts.json`, looked for in every `.ts`/`.tsx` under `src`, `src/kit/` included, outside comments); a hand-drawn `<svg>` outside `src/kit/` and `src/assets/` (a chart whose `viewBox` is worked out from data is fine); a solid icon, or the bare `Check`, where F0 has the line version (`CheckCircleLine`): as the icon of a list item, or a solid circle in a button. Also `own-piece`: a new component in `src/kit/` or a framed box (round corners plus border, background or shadow) in a section's CSS or classes, unless the design lead said yes to it (their own message in the chat, written down with `approvals.py record`; see below) and an entry of `MISSING-IN-F0.md` (or `docs/missing-in-f0/`) names it with "Solves:" and "Why not F0:". A piece only moved to another file is not new. Counted per file and rule; a count that goes up, or a new file with any, fails. The message names the F0 piece and its import path, looked up in the installed F0. |
| `copy` | Interface texts in `src` that break a content rule a machine can judge; the rule ID of the writing guidelines is in the message. TTL: a title, tab, label or dialog header that is a question. GRM-2: British spelling. CTA: "Submit", "OK", "Click here". TON: "easy", "quick", "simple". FRM: a placeholder written as an order ("Enter your…"). Invented sample data is not read. Word lists and the files where a question is content (a survey): `copy-words.json`. |
| `not-broken` | On every screen, every screenful down the page: sideways scroll of the page; text or a button chopped by a clipping box (not "…", not line clamp, not a scroll box, not screen-reader-only text), or sticking out above or left of where a scroll box starts (no scrolling reaches it); a menu item with a counter beside its label ("Reports 5": menus never show counters; tab bars, breadcrumbs, pagination, step numbers before the label and keyboard shortcuts are not counters); two texts drawn over each other; two divider lines within 3 px over the same span; the same title twice, or more than one page header; a tab bar or page header whose bottom line stops short of its area. Plus the design lead's repeated corrections, below. The same is measured on what opens with a click. |
| `nothing-lost` | Per screen, the visible headings, tab labels, navigation items, button labels and table column headers, compared with the starting point (or the baseline). Something missing fails unless the task file lists it in `removes`. A screen that disappeared fails too. Numbers, dates and times are normalised, so invented data may change. Folded is not lost: when a missing item is still in the page, unseen (a side menu folded on purpose, a closed section), the gate clicks what unfolds it (a control with `aria-expanded="false"`, not a pop-up menu, nothing final; at most 4) and looks again. What comes back is printed as a NOTE and kept in `details.nothing-lost.folded`; besides items that were in the page, only the toggle's other face comes back this way («Close sidebar» after «Open sidebar», a control now `aria-expanded="true"`). Anything deleted from the page fails without a click. |
| `clickable` | Rows, cards and buttons that show the hand cursor (at least 120x28 px, up to two of each kind per screen) must change visibly when the mouse is over them. |

### The design lead's repeated corrections (`repeated.js`)

Each of these started as a correction the design lead made more than once, and became a check once it could be
decided without judgement.

| Finding | Fails when | Does not fail |
|---|---|---|
| `many-main` | two or more red buttons (F0's default) are visible at once; with a window open, only its own count | a split button (one action), black and outlined buttons, disabled ones, a small icon button built into a design-system field, and a red button that comes inside an F0 piece (a Data Collection's own action); a page header's action does count |
| `no-main` | a black main button and no red one on the screen or in the open window | a red one that an F0 piece brings; pressed toggles |
| `bare-collection` | a Data Collection table with 3 rows or more has no search or no filters in its source | one or two rows; list and card formats; a search box beside it; an item of an F0AnalyticsDashboard (F0's types say its items carry no filters of their own: the dashboard's apply to all). An item is recognised only when React and the page agree: F0's `item` with type "collection" and its `createSource` a few levels up, and the table inside `[data-card-id]` within `[data-dashboard-row]` |
| `narrow-table` | a Data Collection table stops short of its area | `/settings`, windows, a centred column with a maximum width, a gap filled by the open item |
| `hand-list` | two or more rows written in our code outside `src/kit`, each with its own small button | plain bullets, forms, switches, things that unfold (expandable rows), F0 list items and cards |
| `one-colour` | in a status column of a table, three or more statuses and all in one colour, or four or more that are over half | grey pills outside a table (they say what a thing is, not how it is) |
| `small-target` | something to click is under 16 px one way, counting its invisible margin | a link inside a sentence, a single thin bar of a chart |
| `wide-settings` | a block with fields under `/settings` is over 900 px wide | tables |
| `generic-button` | a button on screen says only Submit, OK or Click here | |

They ask React who drew each piece, so they need the development server (what the gate starts).

The original also had a few checks (static and on screen) that encoded design decisions specific to that
product. They are not in this copy.

### What opens with a click

After the screens, the gate loads a screen again, clicks one thing and runs the same `not-broken` detectors and
the console check on what is there. It looks for: the first row of each table, the first items of each list, the
red button, one more tab, and buttons that open a menu or a window. At most 4 per screen and 45 in all, the best of
each screen first, and the same thing only once per section. It skips buttons of one or two words that read as final (Delete, Disconnect,
Approve, Send, Publish, Save…: `FINAL` in `repeated.js`; add your product's own final verbs there). Longer labels and clicks you configure by hand are not filtered, so run it only against demo data. Findings read
`/screen > opened by "X"`; what the screen already showed before the click is not told twice. `--update-baseline`
does not run them.

Two ways to make sure something is opened: `"states"` in the task file (each with its `route` and the texts to
click, in order; if a text is not there, `starts` fails), and `states.json`, the ones opened on every run.

Screens are discovered, not listed by hand: the routes declared in `src/App.tsx` and `src/nav.ts`, every
address written in `src` that the router can serve, the links found on each screen (three levels deep),
the screens in the baseline and the task file's `routes`. Addresses that lead to the same screen are
opened once.

To keep two runs equal: the clock is pinned (`FIXED_TIME` in `onscreen.py`, set to the "today" of the invented
data), browser storage starts empty on every screen, timers of one second or more never fire, animations are off,
and each screen is measured only after its fonts loaded and it stayed still for 0.7 s. A screen with failures is
looked at a second time: only what both looks agree on fails. What showed up once (a page caught half-drawn on a
busy machine) is printed as a NOTE and kept in `details.unstable`, so it is visible but does not fail the run.

## A new piece of our own needs the design lead's yes (`approvals.py`)

Agents like to build their own components when F0 is close but not exact. The gate does not trust an agent's
word that the design lead agreed: the agent asks in the chat with a line `New piece: Name`, the design lead
answers, and `approvals.py record "Name" FILE THING` finds that question and the first message typed **by the
design lead** after it in the same thread (the chat app records whether a person or an agent wrote each message),
and writes it down in `circuit/approved-pieces.json`. The gate reads the chat again on every run, so an entry that
does not point at a real message from the design lead does not count. An answer that starts with "no", "wait",
"not yet" and the like is a no.

Read the designer's reply from your chat app's local store: adapt `_own_words` and the queries in
`approvals.answer_to()` to it. The queries there are a marked example, not a working set-up.

## What it does not cover

- Taste: spacing, hierarchy, whether a text is good (only the five `copy` rules are), whether the screen is the right one.
- What takes two clicks or more, or comes after something final (the notice after Approve), unless a task file lists it in `states`. What was left out for time is printed as a NOTE.
- Other window sizes than 1440x900, dark mode, keyboard use.
- Sideways scroll inside a wide table (only the page itself is checked), and scroll areas nested inside the page's main one.
- Inside `src/kit/` the `only-f0` rules do not apply (those are the accepted hand-made pieces), except `own-piece`.
- `own-piece` proves that the design lead answered and that a reason is written, not that their words mean yes to this piece nor that the reason is true: whoever checks reads both. A piece drawn without a frame (only text and spacing) is not seen.
- Not built yet, on purpose, because they could not be made trustworthy: "primary, not secondary, tabs" (F0 names them the other way round in the page), hand-made avatars, missing tooltips, width jumps between tabs, default view selected.
- Title Case: tried (every hit was a name) and left out. British "labour" is not looked for (Labour Day is a name).
- Known debt can move: if one old problem is fixed and a new one of the same kind appears in the same file or screen, the count is equal and the gate stays green.

## Data files

Every file below is read by the code by its name, so each one is here, empty, with its shape. In the original
they held that product's own lists.

| File | What goes there | Read in |
|---|---|---|
| `banned-texts.json` | `{"texts": [{"text", "why", "added"}]}`: texts the design lead asked never to show again, with why in their words. | both modes |
| `components.json` | `{Name: {"file", "use", "classes": [inner class names], "why"}}`: shared components that must be reused, never rebuilt; using their inner class names outside them fails (`kit-copy`). One entry per correction. | both modes |
| `copy-words.json` | `british`: British -> American spellings (kept: a generic list). `questions_allowed_in`: files whose questions are content, not titles (empty: list your own). | both modes |
| `ignore.json` | `[{"pattern", "route"?, "why"}]`: console or network noise accepted as known, each with its reason; `route` limits it to some screens. Only the missing favicon is kept as an example. | both modes |
| `states.json` | `{"states": [{"route", "click": [texts], "why"}]}`: states behind a click the design lead corrected once, opened on every run. | both modes |
| `baseline.json` | What `--update-baseline` writes: every screen's findings, inventory and the static counts at a commit the design lead accepted. | `--mode full` |
| `components-debt.json`, `banned-texts-debt.json` | `{file: [lines]}`: copies and banned texts already in main when the entry was added. | `--mode full` |
| `icons-debt.json` | `{"hand-svg" \| "filled-icon": {file: [lines]}}`: drawings and solid icons already in main when those rules were added. | `--mode full` |
| `copy-debt.json` | `{rule: {text: times}}`: texts already in main when the copy check was added. | `--mode full` |
| `onscreen-debt.json` | `{"any_route": {key: why}, "routes": {address: {key: count}}}`: on-screen findings already in main when their detector was added. | `--mode full` |
| `repeated-debt.json` | `{"screens" \| "opened": {section: {key: count}}, "opened_console": {section: [texts]}}`: the same for the detectors of `repeated.js`, by section of the app. | `--mode full` |

Also product configuration, left neutral in the code: `SAMPLE_DATA` in `copy_rules.py` (file names that hold
invented content), `OWN_EXEMPT` in `only_f0.py` (folders where framed boxes need no approval), `FINAL` in
`repeated.js` (words never clicked) and `FIXED_TIME` in `onscreen.py`.

The debt files exist because the gate was added to a product that already had mistakes: a copy made from main
must not be blocked by what main already had. The default mode no longer needs them (it compares with the change's
own starting point); they are kept for `--mode full`.

## Self-test

Each detector had a passing and a failing example page. They are left out because they were drawn from the product.

## Add a check

1. Static rule: add it to `RULES` and `scan_text` in `only_f0.py`. On-screen detector: add a function to
   `page.js` (or `repeated.js`), call it from `G.notBroken` (or `G.repeated`), and give its findings a stable key
   and a message in `onscreen.py` (`finding_key`, `describe`, `KIND_NAMES`). The message must say what is wrong,
   where, and how to fix it naming the F0 piece.
2. Write one page or snippet that must fail and one near miss that must pass, and run the detector on both. A
   detector that cannot be made to fail is not a detector.
3. Run the gate on a clean checkout. If the new check finds old problems, put them in a debt
   file; if it finds noise, fix the detector or leave it out.

Files: `gate.py` (command, server, report), `scope.py` (starting point, changed files, touched screens),
`only_f0.py` (static rules), `copy_rules.py`, `approvals.py` (the design lead's yes), `onscreen.py` (browser run,
findings, ratchet), `page.js` and `repeated.js` (measuring code that runs inside each page), `normalise.py`,
`vite.gate.config.mjs` (the project's Vite config with the gate's own dependency cache), and the data files above. Needs Python 3 with Playwright and its headless shell (or an installed Chrome), and the checked
folder's `node_modules`; nothing else.
