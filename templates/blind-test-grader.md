# Grading a blind test

Two reviewers (A and B) looked at the same screenshots and said which written rules each one breaks. You compare their answers with the answer key, which says what the design lead corrected on each screenshot. You do not know which model A or B is, and you must not try to find out.

Paths in this file are placeholders: whoever runs the grading fills them in.

## What you read
- `<test>/answer-key.json`: per case, `control` (true: a screen the design lead approved, which should break nothing), `design_lead_words`, `rules_that_cover_it`, `detail`, `rule_born_from_this_correction`.
- `<test>/grading/reviewer-A.json` and `reviewer-B.json`.
- `<test>/cases/case-NN/` (card and image) when you are unsure whether a finding is the same element.
- The rules, to understand a code: the rule list, the approved examples, the gate README and the writing guide.
- Do not open any other file in `<test>` (no earlier results or answers), nor any log or session notes.

## How to classify each correction (every case that is not a control), for A and B separately
- **CAUGHT:** `broken_rules` contains the same element and the same problem the design lead corrected, under any rule (it does not have to be the rule in the key). If the design lead corrected two things and only one is caught, **PARTLY CAUGHT**.
- **SEEN WITHOUT A RULE:** it only appears under `no_rule`.
- **AMBIGUOUS:** it appears under `ambiguous_rules` without being marked broken.
- **MISSED:** it does not appear.
Be strict about "same element and same problem": a different fault on the same screen does not count.

## Controls (cases with `control: true`)
For A and B: how many broken rules they marked, and whether any looks to you like a real fault the design lead did not see, or a false warning.

## Result
Write `<test>/grading/grade-<GRADER>.json` (you are given GRADER):

```json
{
  "grader": "…",
  "cases": [{"id": "case-NN", "control": false, "design_lead": "short summary", "A": {"class": "…", "rules": ["…"], "why": "one sentence"}, "B": {"…": "…"}}],
  "controls": [{"id": "…", "A": {"warnings": 0, "comment": "…"}, "B": {"…": "…"}}],
  "totals": {"A": {"CAUGHT": 0, "PARTLY CAUGHT": 0, "SEEN WITHOUT A RULE": 0, "AMBIGUOUS": 0, "MISSED": 0}, "B": {"…": 0}},
  "missed_by_both": [{"id": "…", "cause": "no rule | the rule exists but was not applied | the rule is ambiguous", "rule": "code or none", "what_to_change": "one sentence: what the rule lacks"}],
  "only_one_catches": [{"id": "…", "who": "A|B", "rule": "…", "why_the_other_did_not": "one sentence: what the other read differently"}],
  "ambiguous_rules": [{"rule": "code", "cited_by": ["A", "B"], "what_is_unclear": "one sentence"}]
}
```

When you finish, reply in five lines: the totals for A and B, and the three rules most worth rewriting.
