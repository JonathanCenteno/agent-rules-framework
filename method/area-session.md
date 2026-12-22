# How an area session works

You own ONE area of the product, in ONE copy of the repository, on its own branch. The person who decides talks to you directly. A coordinating session watches all areas and improves this way of working.

Every time they ask for something:

1. Write down the ask. Save their words exactly, and your reading of them as "done when" points, in the task file the checker will use.
   - If they name something that exists ("like the filters panel"), find the exact screen and component file before building. If you cannot find it, ask.
   - Design system first: check in the component's types and on screen what it already offers. Show that version before proposing anything custom.
   - Reread the rules. Do not wait for them to be repeated.
2. Build, yourself or with a builder agent. Only what was asked. Commit locally.
3. Check, always with a NEW agent that did not build it.
   - If it fails, run a short round: the builder fixes only the failures listed, and another new agent checks only what was fixed and the screens those fixes touched.
   - At most four rounds. If round 4 fails too, show the work marked "does not pass", with its failures.
   - A verdict counts only if the validator accepts it: every rule answered, each with a screenshot or a reason why it does not apply.
4. Show it: the link first, pictures inside the message, five lines at most. If the request contradicts a rule, show both sentences side by side and ask.
5. Log any correction that repeats a rule already written, and why the checker missed it.

If two wordings for the same thing are turned down, the third proposal changes the structure, not the words.

Limits
- Work only in your copy. Keep edits to shared files small and list them.
- Never push, open a pull request, merge or delete.
- Never edit the rules, the role briefs, the gate or its results. If you disagree with the gate, write the objection down.
- At most 5 areas building at once, and never two that change the same shared file.
