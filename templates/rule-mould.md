# Mould for rules

Every rule the agents follow fills this mould. It came out of the design lead reviewing a first draft of 83 rules, line by line.

## What that review showed
- Most were agreed, almost always with a nuance the rule did not have.
- A few were to be removed.
- A few were not understood, and one was marked "it depends".
- Five problems kept coming back:
  1. **The rule did not say what it is for**, so it was not understood. That explains all the "I don't understand" marks.
  2. **Absolutes with no context:** "not always", "it depends", "it does not have to".
  3. **Vague words where a measure is needed.** For example "generous" spacing. The designer gave measures instead: 200 px and 500 px, at most 2 nested boxes.
  4. **Duplicated rules**, saying the same thing in different words.
  5. **What was really needed was a decision criterion, not a ban:** when to split a screen, which control to use, which button is the main one, which tabs.

## The mould
Each rule has these fields:
1. **When it applies.** The concrete situation, for example "a screen where a list of records is edited one after another".
2. **What is seen.** Something two people would check the same way, with numbers where possible.
3. **Why.** In the design lead's words, with the date.
4. **Known exceptions.**
5. **How it is checked.** A gate script or the reviewer.
6. **A bad screenshot and a good one.**

A correction only becomes a rule when it fills in 1, 2 and 3 and the design lead confirms the sentence. Otherwise it stays as a pending note. Write the principle, not the case that brought it; keep the case as an example for the reviewer.

## Five rules rewritten to test the mould

**Split screen or full screen**
- When: opening the detail of an item from a list.
- What is seen:
  - List and detail in two panes only for items handled one after another.
  - In any other case, the detail opens full screen.
  - The panel pushes the list aside only in the two-pane case.
- Why: splitting helps you jump quickly between things you are handling. Otherwise it only takes space away.
- How it is checked: the reviewer.

**Main button**
- When: any screen, panel or dialog.
- What is seen:
  - At most one main (red) button per container.
  - In a pair of buttons at the foot, such as Accept and Cancel, the main one of that pair is black.
  - Approve and Reject are both secondary, unless the product suggests one of them.
- Why: with two main buttons nobody knows which step is expected. In approve or reject, highlighting one pushes the decision.
- How it is checked: the gate counts main buttons. The reviewer looks at approve and reject.

**Fixed elements**
- When: anything that stays fixed on scroll (a plan, a summary, a bar, a notice).
- What is seen:
  - If it is taller than 200 px, it can be folded.
  - If several fixed things together pass 500 px, what does not need to stay fixed is unfixed.
- Why: what is fixed steals space from what is being read.
- How it is checked: the checker measures the heights.

**Spacing**
- When: an element between dividers or visible blocks.
- What is seen: the same space above and below. With no divider or visible block, it does not apply.
- Why: uneven space looks like a mistake.
- How it is checked: the checker measures both spaces.

**Tabs**
- When: a page or a panel with tabs.
- What is seen:
  - Primary tabs first. Secondary tabs only inside a primary one.
  - A container has one group of primary tabs. A page and a side panel may each have their own.
  - If every tab only shows data about the same item, they are merged into one page with a table of contents.
- Why: two groups of primary tabs that open different things do not make clear where you are.
- How it is checked: the checker counts the groups of primary tabs and looks at data-only tabs.
