Create a delivery gate for this project: one command that says PASS or FAIL before work is shown to a person. No model and no opinion: only mistakes a machine can decide.

1. Read the project. Say how it starts, where its screens are and which design system it uses.
2. Compare each change with its own starting point (the merge-base with main), opened in the same run. Do not keep a stored list of old problems: it goes out of date. What the starting point already had is reported as old and does not fail.
3. Look only at what changed: the changed files, and the screens that draw them (6 at most, closest first).
4. Start with six checks:
   - starts: it compiles, and every screen opens with content and no errors.
   - design system only: no raw controls, hand-written colours or copies of existing components.
   - copy: the content rules a machine can judge.
   - not broken: nothing cut, overlapping or scrolling sideways, also in what opens with a click. Never click a final action such as Delete or Send.
   - nothing lost: headings, tabs, buttons and columns that were there are still there, unless the task lists them as removed.
   - clickable: what looks clickable reacts to the pointer.
5. Look twice at a screen that fails. Only what both looks agree on counts. Pin the clock and turn animations off.
6. Every failure says where it is, shows a picture and names what to use instead.
7. Give every detector one case that must fail and one near miss that must pass. A detector without both does not count.
8. Before switching a new version on, replay it over past deliveries and see what it would have stopped.
9. Keep the live version behind a pointer file, so a change is switched on, or rolled back, by editing one line. Build the next version in a separate copy.

Agents never edit the gate to make it pass. They write down their objection.
