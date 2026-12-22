# Blind test: which rules does each screen break?

You are the reviewer in a test. You have a set of screenshots of a product prototype built with a design system. For each one you say which written rules it breaks, according to the rules listed below and nothing else. You know nothing about the history of these screens, and that is how it must be.

Paths in this file are placeholders: whoever runs the test fills them in.

## What you may read (and nothing else)

1. This file.
2. The folders `<cases>/case-01` to `<cases>/case-NN`: in each one, `card.md` and the image `before.png` (or `.jpg`).
3. The rules:
   - `<rules>/CRITERIA.md` (one line per rule, each with its code, for example `n01`).
   - `<rules>/EXAMPLES.md` (approved criteria with good and bad examples in text).
   - `<gate>/README.md` (what the automatic gate checks; each detector has a name, for example `not-broken`).
   - `<content-guide>` (the design system's writing guide; each rule has an ID, for example `CLR`).

## What you may not open

- The answer key, or any other file in the test folder outside `cases/`, except this one and the answers file you write. Not the answers or results of earlier reviewers either.
- The correction log, the full rule write-ups, the areas' notes or status files, the session logs, git history, chat tools or the web.
- If you open something on this list by mistake, say so under `problems` in your result and carry on.

## How to review each case

1. Read the four rule sources in full before you start. Do not summarise them from memory; go back to them when in doubt.
2. For each case, open the image and the card. The card gives neutral context: area, screen, what the task asked for, and width. The task explains what was meant to be built; it is not a rule nor an exception to the rules. If what the task asked for clashes with a rule, count the rule as broken and say so in the note.
3. Judge only what is seen in the image. Many images are crops: do not assume what lies outside. You cannot click, hover or scroll. If a rule can only be checked by interacting (Escape, saving, the pointer, opening something), do not mark it broken: list it under `cannot_judge`, only if it seems relevant in that case.
4. Go through all the rules, not only the first ones that come to mind: the ones the checker looks at on screen, the gate detectors (only those whose result can be seen in a still image), the approved examples and the writing guide.
5. A section marked "Open: not a rule yet" does not count as a broken rule.
6. Prototype switches (for example "Today / A / B / C" variant pickers) are not part of the product: do not judge them.
7. A screen may break no rule. If so, say "none": do not look for faults to fill the gap.
8. Each case stands alone: do not compare cases to decide.

For each case, record three things separately:

- **Broken rules**: each written rule that is broken. Rule (code), the specific element (its text as seen, in quotes), where it is in the image (top left, second row of the table…), why in one sentence, and your certainty (high, medium or low). If the same rule is broken in two different places, two entries.
- **Looks wrong but no rule covers it**: what seems to you a design or copy problem that fits no written rule. Element, where and why.
- **Rules you could not apply because they are ambiguous**: an exact quote of the part of the rule, and why you could not apply it to this case (an undefined word, two rules that clash, unclear whether it applies to this kind of screen…).

## How to write each rule's code

| Source | Format | Example |
|---|---|---|
| Rule list | `nXX` | `n01` |
| Approved examples | `EXAMPLES-N` | `EXAMPLES-15` |
| Gate | `gate:<detector>` | `gate:not-broken` |
| Writing guide | `content:<ID>` | `content:CLR` |

If a line of the rule list and an approved example say the same thing, list both on the same element: `"rule": ["nXX", "EXAMPLES-N"]`.

## Result

Write a single file at the path you are given, with exactly this shape (valid JSON, UTF-8):

```json
{
  "reviewer": "model and date",
  "rules_read": ["CRITERIA.md", "EXAMPLES.md", "gate/README.md", "content guide"],
  "problems": "anything that failed or that you opened by mistake; empty if nothing",
  "cases": [
    {
      "id": "case-NN",
      "image_opened": true,
      "verdict": "breaks_rules",
      "broken_rules": [
        {
          "rule": ["nXX", "EXAMPLES-N"],
          "element": "the text or piece as seen",
          "where": "area of the image (top right, third row…)",
          "why": "one sentence",
          "certainty": "high"
        }
      ],
      "no_rule": [
        { "element": "…", "where": "…", "why": "…" }
      ],
      "ambiguous_rules": [
        { "rule": "nXX", "quote": "exact text of the rule", "why": "…" }
      ],
      "cannot_judge": [
        { "rule": "nXX", "why": "which interaction would be needed" }
      ],
      "note": "optional, one or two sentences"
    }
  ]
}
```

Format rules:

- One object per case, in order. None is left out; if an image does not open, `image_opened: false` and explain in `note`.
- `verdict`: `"breaks_rules"` if `broken_rules` has anything; `"none"` if it is empty.
- `broken_rules`, `no_rule`, `ambiguous_rules` and `cannot_judge` are lists; empty (`[]`) if there is nothing.
- `rule` inside `broken_rules` is always a list, even with a single code.
- `certainty`: `"high"`, `"medium"` or `"low"`.

Your answers go to a grader with the model names removed, so the grader does not know which model wrote them. Write no other file and change nothing you read. When you finish, reply in a few lines: how many cases you reviewed, how many broke at least one rule, how many broke none, and any problem you had.
