---
name: update-skills
description: Bring the shared company and design system skills to their latest version while keeping my own changes. Use when I ask to update, refresh or sync skills.
---

# Update skills

Run one script (yours to write; ours is tied to internal repositories). It must do these things, in this order:

1. Back up the whole skills folder.
2. Update the shared skills from their source repository.
3. Reapply my local changes from a list kept in the script, so an update never erases them.
4. Refresh read-only copies of the design system's skills in a folder nobody edits. /work reads them from there, so every session uses the same version.
5. Link new skills so that every agent on this machine sees the same ones.

Report in plain words: what was added, removed and changed, that my changes were kept, and where the backup is. If a step failed, say so first and give the command to restore. New skills take effect in new sessions.
