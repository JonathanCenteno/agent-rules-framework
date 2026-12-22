# Teaching coding agents a designer's taste

This repository holds the system we use to make coding agents build a product the way its design lead would. The product is a prototype of a B2B application built with [F0](https://github.com/factorialco/f0), Factorial's open-source design system. The goal is to reduce how often the design lead has to correct the agents, and to make every correction count once, not many times.

It is shared to get feedback on the architecture. It is a snapshot, not a product: the parts that only make sense inside our prototype have been taken out (see [What is not included and why](#what-is-not-included-and-why)), so nothing here runs on its own as is. The code is here to read and adapt.

## How it works, in one paragraph

Each area of the product has its own agent session. Work on an area goes through a **circuit**: a builder agent makes the change in its own copy of the repository; a deterministic **gate** (scripts, no model) checks what a script can check; then a **fresh checker agent**, with no history, opens the running app and judges the change against the **written rules** only, screen by screen, at three widths, with a screenshot for every rule. A round fails if any rule is broken. When the design lead corrects something, the correction is logged and, together with them, becomes a rule or a gate check. A **blind test** measures how many of their past corrections a fresh agent would now catch from the rules alone.

![The circuit](architecture/arch.svg)

## What is where

| Folder | What it is |
|---|---|
| `method/` | The skills and role write-ups, in general English: `work` (the entry point), `worker` (rules every helper agent follows), `builder`, `checker`, `area-session`, `gate` (how to build a gate for any project), `rules` (the rule template), `interface-taste` (the taste principles, with neutral examples), `verify-on-screen`, `session-retro`, `status`, `update-skills`, `watch-pr`. |
| `circuit/` | `task.py` runs the circuit (start, gate, serve, verdict, delivery); `browser.py` drives the browser for screenshots. `roles/builder.md` and `roles/checker.md` are the two agent briefs. Product configuration (areas, screens, paths) is replaced by placeholders. |
| `gate/` | The deterministic checks: static rules on the code (only design system components, copy rules) and on-screen detectors run in a real browser (cut, overlapping, lost or unreachable elements, and others). Approval of new custom components is checked against what the designer typed. Read `gate/README.md`. Product-specific data files are replaced by empty examples. |
| `templates/` | The learnings file each session writes when it closes, the mould every rule must fill, and the instructions for the blind-test reviewer and grader. |
| `architecture/` | The diagram of the circuit. |

## What changed on 21 December, after a conversation with an engineer who builds agent systems

1. **Reviews only with the rules.** The checker no longer reads the history of corrections, the area's notes or earlier verdicts, and reads the builder's notes last. If it cannot apply a rule without history, it reports the rule as unclear.
2. **Rules written together.** No agent adds or proposes finished rules on its own; rules are written with the designer, from their context and their reasons.
3. **A learnings file per session** (`templates/learnings-TEMPLATE.md`): the designer's corrections with their words and why, clashes between rules, rules that were unclear, decisions taken with no rule, and what worked.
4. **Rules tested on other models.** The blind test now runs on Claude and on Codex (GPT). Gemini is next.

## First result across models (blind test, 21 December)

Two fresh reviewers (Claude Opus 5.5 and Codex GPT-6.3), same rules, same 29 screenshots: 25 the design lead had corrected and 4 they had approved. Graded blind by two fresh graders, one of each model, who agreed:

- Both catch **21 of 25** corrections (whole or in part), up from 17 two days earlier. Part of that gain comes from rules written from these same corrections.
- Both miss **the same 4**, which points to the rules rather than the model. Both graders point at the same three rules to rewrite.
- On the 4 approved screens, Codex raises **51** warnings and Claude **10**: Codex reports the same defect row by row and adds some false ones. Same rules, very different noise.

The instructions both reviewers and graders received are in `templates/`.

## Questions we would like feedback on

- Is a fresh checker with only written rules, plus a deterministic gate, the right split? What would you move from one to the other?
- How would you measure progress beyond the blind test and the count of repeated corrections?
- Our rules are written as plain sentences. Would a more structured format make them hold better across models?

## What is not included and why

Everything below is tied to the specific product, so it stays private:

- **The project's rule list and approved examples.** About 70 rules and 18 worked examples written from one product's screens. The mould they follow and a few neutral examples are in `templates/rule-mould.md` and `method/rules.md`.
- **The design lead's correction log.** It names screens, copy and decisions of the product.
- **The blind-test cases, answer key, answers and grades.** They are screenshots of the product. Only the aggregate results above are shared.
- **The circuit's protocol log** and the per-area notes, which record product decisions day by day.
- **Gate data files**: baselines, lists of known old problems, screen states, ignore lists, banned texts. Each is left empty, with a note on its shape (the ignore list keeps one harmless entry, the missing favicon, as an example), and `gate/README.md` says what goes in each.
- **Product configuration in the code**: areas, routes, screen names and private paths are replaced by placeholders with a comment.
- **Screenshots of the product**, names of people and internal links.

## License

MIT. See `LICENSE`.
