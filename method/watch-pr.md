---
name: watch-pr
description: Look after an open pull request until it is ready to merge - checks green, up to date with main, no unresolved review threads - fixing real problems along the way, then report. Never merges. Use after opening a pull request or when asked to watch one.
---

# Watch a pull request

Ready means all three: every check green, branch up to date with main, no unresolved review threads.

1. Check the state with `gh pr view <n> --json statusCheckRollup,mergeStateStatus,reviewDecision` and `gh pr checks <n>`. Wait between checks in proportion to how long they take; never poll in a tight loop.
2. Failing check: read the log, fix the real cause, push. If it fails at random, rerun it once, then report it.
3. Behind main or in conflict: merge main into the branch, resolve, run the local checks, push.
4. Review comment: fix it if it is right. If you disagree, reply with the reason and leave the thread for a person.
5. When ready, stop and tell me in one line with the link. Merging needs my explicit yes.

Pushing to the pull request's own branch is part of this skill. Anything outside that branch is not.
