---
name: wrapup
description: What to do after a PR merges or closes and when a batch ends, and which AI sessions can be closed - processes, locks, when a worktree and branch may be deleted, the batch summary, the board's close verdicts. Read when a PR of yours has merged or closed, when your task ends before its PR merges or closes or with no PR (handed over, given up, delivered inside another PR), when a batch ends or is paused for days, or when deciding which sessions to close.
---

# Wrap-up

Free what the task holds, delete only what loses nothing, give the person the rest sorted with a recommendation, and
leave the next batch one page.

## After a PR merges or closes

The session that owns the PR does it at once; if that session has been closed, its commander does it for that task
only. Work that ends before a PR of its own merges or closes, or with none, is wrapped up the same way before its
session closes: work given up, and work handed over, where the session taking over keeps what it still uses and the
registration moves to it. A train's car whose session closes before the train merges frees its processes and locks
and stays registered; the train's owner wraps it up once the train merges. A session that closed without wrapping up
is wrapped up by its commander or, with none, by the session the person asks; while it stays registered and is not
wrapped up, the board lists it under To tidy. What nobody wraps up, `admiral tidy` clears once nothing has used it for
days, archiving first whatever git or a remote lacks (`admiral tidy --help`); it is the backstop, not the wrap-up.

1. Take stock from the machine and GitHub, not memory: worktrees, branches, locks, processes, registrations, plans,
   temporary data, each with whose it is (`admiral list`, `admiral lock status`, `git worktree list`).
2. Stop the task's processes by pid and release its locks once nothing else uses them; what may be another session's
   or the commander's own stays.
3. Delete a worktree and its local branch **only when all hold**: GitHub has the PR merged, the branch head is its
   final commit, the tree is clean, no session works there. Keep evidence in the batch folder first. Only steps this
   safe run without the person.
4. Give the person what is left (a PR closed unmerged, a condition not met, unclear ownership, other data) sorted,
   never a tool's list as it stands: group it by what it is (backup branches, commits never pushed, PRs closed
   unmerged, tasks that never delivered, data), each group with its count, a few names, the evidence and your
   recommendation (keep it, or what would make deleting it lose nothing), so they decide by group; name apart only
   what needs their own knowledge.
5. `admiral done --who "<name>"`.

## When a batch ends

- The commander writes the one page the next batch reads: what merged, what was left and why, decisions in force,
  pitfalls, where baselines are kept. A single task adds a few lines to its brief.
- A line per executor (agent, model, effort, kind of task, rounds of rework, findings that held, where it stuck) shows
  over batches which work suits which.
- Count what each check (tests, review, acceptance, CI, a PR reviewer) caught that would have blocked the goal, with an
  example. Propose trimming one that caught nothing for three batches unless it guards something rare and costly
  (security, permissions, data loss, money), and trace what CI or a reviewer caught to the local check that missed it.
- With the person's agreement, open issues from the deferred list for what is risky (security, permissions, data lost
  or leaked, wrong numbers) or hurts real use; the rest gets a line in the summary.
- Check each note on where work stuck against its evidence. A step written down yet missed again is proposed as a tool
  first; what else would hold for any task is proposed as a rule change; the rest stays with the batch.
- Work paused for days gets a few lines atop its brief instead (what merged, where branches and worktrees stand, what is
  left) and phase `paused`. On resuming, those lines, the code and the PRs are what count: process notes are kept but
  not read by default, and where they disagree, the code and the PRs win.

## Which sessions can be closed

Closing discards a session's context, so it is the person's act. The board (`admiral board`, the sidebar) lists those
that can close (PR merged and wrapped up: no worktree, no lock), those to wrap up first and those for the person to
confirm, each with its reason; any other session is kept. Its To tidy groups by kind, with what to do, what ended
sessions left: whoever wraps up works it down, not the person. A commander archives its plan once every member has wrapped
up and every deliverable has merged, as the board shows, since `admiral plan close` checks neither. Archiving is not
closing: then it handles what the board still lists for it (its own locks, a worktree) and reports done.

```
admiral plan close --lead "<its name>"
admiral state --who "<its name>" --phase done
```
