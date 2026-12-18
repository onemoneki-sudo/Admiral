# Changelog

Each version says what changed for someone using Admiral. The version lives in `admiral/__init__.py`, and
`plugin/.claude-plugin/plugin.json` and `plugin/.codex-plugin/plugin.json` carry the same one (the tests check):
Claude Code keeps an installed plugin in its cache, one copy per version, so a change to the sidebar or the playbook
reaches people only when the version moves.

## 0.2.32 (2026-12-18)

**Playbook**
- roles: a commander's fix decision points to principles for the point every path passes through instead of
  restating it; the benefit at realistic volume for a new mechanism and the reason (decisions after the plan review
  go unreviewed) stay.

## 0.2.31 (2026-12-18)

**Tidy**
- `admiral tidy` lists what ended work left behind (worktrees, local branches, registrations, records of worktrees
  whose directory is gone) and, with `--apply`, clears what has shown no sign of use for `[tidy] quiet_days` (3 by
  default). A sign is a process working in it, a session's command, edit or directory there (whether the session is
  still open or not: an app keeps every conversation open), a registration naming it that reported, or git or its files
  changing. Before anything goes, the commits no remote has, uncommitted changes and files that cannot be rebuilt are
  archived under `<state dir>/tidy/archive`, and `admiral tidy restore ID` puts them back; too much to archive is left
  for the person. Never touched: the main checkout, the default branch, a worktree locked with `git worktree lock`,
  anything in `[tidy] keep`.
- With `[tidy] auto = true` the background job runs it once a day, in a process of its own.
- A session that comes back after its work was tidied is told what went and how to restore it: at its next
  `admiral state` or `register`, and a Codex session before its next call.

## 0.2.30 (2026-12-11)

**Board and sidebar**
- To tidy is grouped by kind, a line each that says what the hints are, how many, and what to do, largest first; the
  sidebar shows those lines under its count, and opening it shows every hint under its line (`tidy` in board.json;
  `hints` stays as it was). A session that ended is now told apart three ways: its PR merged but a worktree or lock is
  left, no merged PR shows its work, or it may still run (a session file did not read). Before, a machine with many
  ended sessions showed only "to tidy 71", and opening it gave 71 lines, 65 of them the same sentence.

**Playbook**
- wrapup: work that ends without a PR of its own merging (a train's car, work given up or handed over) is wrapped up
  the same way before its session closes, and a session that closed without it is wrapped up by its commander or the
  session the person asks. What is left goes to the person sorted by what it is, each group with its count, evidence
  and a recommendation, never as a tool's list: a session had passed on "426 items for you to decide".
- workspace: `admiral done` comes once wrapped up, also when the work stops without a merge; the reminder names that
  moment for wrapup.

## 0.2.29 (2026-12-09)

**CLI**
- The stop command a service's ready line prints now names the run (`admiral run stop --lock <n> --run <id>`) and
  stops only that run, whether it waits, runs or has just ended; once it has ended, a lock since taken by another run
  is left alone. Without `--run` the command works as before. Before, stopping a
  service that had already ended by its shared slot (`pg-1`, taken from `pg-1|pg-2`) stopped whoever held it next,
  and a choice could not carry a task's own lock name to stop it by instead.

**Playbook**
- roles: before a commander decides how something is fixed, or adds a mechanism such as a lock, merging duplicate
  concurrent calls, a cache or stored state, it logs the one point every path of that kind passes through and whether
  the fix sits there, and for a mechanism its benefit estimated at realistic volume. When it cannot name them, it
  finds them out before deciding. The plan review still comes first; this covers the decisions taken after it, which
  it never sees. A kind patched only where it first surfaced kept coming back in the next area, and a mechanism added
  without its benefit estimated brought new races and was withdrawn.

## 0.2.28 (2026-12-05)

**Playbook**
- pipeline: review by a different model now also covers a change to a document that adds or alters what it says
  about the code (paths, functions, commands, settings, numbers) or what it tells people to do (rules, guides). The
  reviewer checks each such claim against what it rests on (the code, its configuration, the rules above it), and
  the document points at the code where it can instead of restating details that will change. Changes that keep
  the meaning still get your own read of the final diff. A wrong claim in a rule misleads everyone who follows it,
  and such claims slipped through while every document change counted as low-risk.

## 0.2.27 (2026-11-30)

**Playbook**
- principles: a reachable failure blocks only when real use meets it, counted at real volume, or when its harm cannot
  be undone. A rare one that recovers or is noticed on the spot is deferred, saying why it is rare and how it
  recovers. A rare case that needs a large fix goes to whoever decides, since that fix is a risk of its own. Reviewers
  who keep raising strictly possible edge cases no longer hold delivery open round after round.

## 0.2.26 (2026-11-28)

**Board**
- The delivery check has a milestone of its own, **check**, between accept and CI, and a phase to report it,
  `checking` (Chinese: 交付检查). After acceptance a session reports `checking` through review by a different model and
  the pre-push run, instead of staying `accepting`; a change that skips acceptance reports `checking` at its delivery
  check. `review` keeps its place before accept, for projects that review first. Each milestone is still the phase
  reported now.
- `[progress]` takes `check` (75 by default). Left out, as in a config written before, it is halfway between that
  config's accept and ci, so the bar still rises at every step.
- The status line and the sidebar draw one pip per milestone, six now. A phase `done` with a draft or a closed PR is
  check, with an open ready PR CI, as before.
- The snapshot keeps `stage`, `dist` and the words' `stages` on the old six-step scale (check counted as accept), so
  a status line or sidebar not yet updated still reads it right; the seven-step ones are `milestone`, `milestones`
  and the words' `milestones`, which the new ones read, falling back to the old fields on a snapshot written before.

**Commands**
- Every command's `--help` says what it does, what each argument means, and gives an example: `admiral --help` lists
  them all, `admiral lock` and `admiral run` included. `admiral lock --help` is new: what acquire, queue, leave,
  attach, release, status, port, prio and stats do, with an example each, the waiting line, priorities, stale locks
  and takeovers, which were written only in the lock tool's comments. `admiral plan --help` shows each action with an
  example; its options still go before or after the action, and an empty `--lead` or `--branch` is still refused.
- Every `--help` works when the config cannot be read, `lock`, `lock stats` and `run` included.
- `admiral run --help` says when its clocks start: `--limit` when the command starts, once the locks are taken;
  `--ready-timeout` once the run is seen running, the recording of the command's pid on the locks done; the wait in
  line has none. It also says that a lock whose pid could not be moved to the command keeps the run's own.
- `admiral lock attach` fails (exit 1) when the pid was not written, and needs `--pid`.
- `admiral run`'s ready line, its stop command and `$ADMIRAL_LOCK` name the first `--lock` given, the task's own,
  not the first in the order the locks are taken.
- An empty or blank `--lead` or `--branch` is refused wherever one is taken (`register`, `plan`, `wait`).
- `admiral lock --help` prints without a here-document, so it works where bash cannot write a temporary file.

**Playbook**
- workspace: after acceptance a session reports `checking`, and a change without acceptance reports it at its
  delivery check; the advice to stay `accepting` through the delivery check is gone.
- pipeline: acceptance and the delivery check name their phase.
- resources, roles, workspace: what a command's options do is left to its `--help`, which each rule now points to;
  the rules on when and why to use them stay.

## 0.2.25 (2026-11-27)

**Playbook**
- All six skills rewritten to their essentials, about 41 KB down to about 29 KB: each opens with what it governs, each
  rule is a sentence on what it prevents, and what a tool does is a pointer to its `admiral` command. The floors are
  unchanged: one worktree per task, stopping by pid only, no shared git state changed, pushing and merging left to the
  person, no data exposed, production announced first, locks.
- pipeline: a new default order, light checks while developing, then the person's acceptance, then one delivery check
  on the final version, the review by a different model beside the pre-push run of the affected tests, so changes made
  during acceptance are reviewed once. Both checks are tied to one recorded candidate (a commit and its base); a fix
  reruns only the checks it invalidates. A behaviour change has its invariants and the point every path passes through
  reviewed before the code; findings are grouped by invariant before the first fix. A project can set another order.
- principles: the floors in one place; a finding is fixed when the goal is not reached without it, and shown to hold
  by evidence (a failure the code can reach now, a breach of the brief or a decision); a regression this work brought
  and a security finding on changed lines are fixed whatever the goal, the latter never deferred; a step missed again
  becomes a tool whose strength follows what a miss costs.
- pipeline: an existing test is adapted before one is added, and each test sits on the lowest layer that exposes the
  error.
- workspace: after acceptance a session stays `accepting` through the delivery check rather than report `review`,
  which the board counts lower; `waiting`, `needs_you` and `paused` may show less for a while, and on resuming the
  session reports its real phase.
- wrapup: the clean-up is taken from the machine and GitHub, not memory, each item with whose it is, and only steps
  that lose nothing run without the person. A commander checks on the board that its members have wrapped up and its
  plan has merged before `admiral plan close --lead`, which checks neither, and archiving the plan is not closing.
- resources: `admiral run stop` stops whatever run holds the lock name now, so a service is stopped only by a lock
  name its own task uses, never a shared slot's.
- pipeline: how to word completion moves to principles.
- pipeline: a review brief on security code is worded as checking that each protection holds, not as attacking it,
  which a reviewer's provider may refuse; a part still refused is recorded as unreviewed, never as passed.

**Board**
- A plan's PRs are counted as GitHub has them, merged, closed and open apart: a batch's line in the status line and its
  heading in `admiral board` read "merged 5/13 · closed 8 · open 0" (was "PRs merged 5/13"), so a deliverable whose PR
  was closed, its work perhaps carried by another PR, shows as closed, never as merged and never as missing. When
  GitHub's PRs could not be read and a deliverable shows none, closed and open read "?" (null in the board's JSON), not
  0; on a narrow terminal the line drops them before anything it showed before. The board's JSON adds `prsClosed` and
  `prsOpen` to each batch's summary; the other fields keep their names.
- A batch nobody of which runs (in any project, by its registrations' sessions and names), and nothing of which (its
  plan made or changed, its sessions' registrations and phases, in any project) moved for `idle_flag_days` (3 by
  default), leaves the board rather than show "commander not running" in red on every refresh: it is named once under To
  tidy, with the `admiral plan close` that puts it away. Opening its commander again shows it again. `admiral plan add`
  and `admiral plan rm` now record when the plan changed; a `plan add` that changes nothing leaves the plan as it was.

## 0.2.24 (2026-11-23)

**Playbook**
- resources: a lock taken by hand without a pid is kept past its ttl while its session runs; a takeover is told to the
  holder it was taken from; a lock's name is spelled one way.

**Locks**
- A lock taken without a pid is no longer taken over past its ttl while the session that took it still runs (the
  nearest claude or codex process above the command, recorded with its start time; `ADMIRAL_LOCK_SESSION` names
  another pid, or `none`). A service started by hand kept its port only for the ttl, and a session's own recorder lost
  it to another session's while still pointed at it, so every run after failed on the spot.
- A takeover is kept in `<locks dir>/.taken/<name>`: the holder it was taken from is told so (who took it, when and
  why) the next time it acquires, attaches or releases that lock, and `admiral lock status` lists the last day's.
- A lock's owner records the spelling it was taken under, and `acquire` and `queue` refuse another spelling of its
  name, naming the holder and how long it has held it: on macOS's disk the two are one lock, and a session waited two
  hours behind another's, unaware. (On a disk that tells case apart they stay two locks.)
- `admiral run` says whom it waits for while it waits (the holder and since when; for `a|b`, each lock's holder),
  where before the lock tool's waiting lines were shown only once the lock was taken; `admiral lock acquire --wait`
  adds since when the holder has held it.

## 0.2.23 (2026-11-20)

**Playbook**
- principles: a fact that can change (a setting, a price, a limit, what production runs) is read from its source
  before it is stated, or said to be unchecked; memory and older notes tell where to look, not what is so.
- workspace: a branch another session builds on is not rewritten either, pushed or not; one still to be tidied has
  its owner say when its head is final, and is only added to after that.
- roles: a dispatch says which branch builds on which, where they stack, as it hands out the numbers not to repeat.

## 0.2.22 (2026-11-10)

**Locks**
- Each take of a lock is recorded with how long its taker waited in line, and each release with how long it was held
  (`<locks dir>/.history/<year>-<month>.log`, the three latest months kept). `admiral lock stats [--days 30]` shows,
  for each lock, how often a take waited 10 seconds or more, how long those waited (median, 90th percentile, longest),
  how long it was held, and the share of the time it was held: until now only how long a lock was held could be
  seen, never whether anyone waited for it, so how many slots a resource needed was a guess.

**Playbook**
- resources: how many slots a resource gets, and whether its line needs any order beyond short jobs first, follow
  from `admiral lock stats` rather than a guess.

## 0.2.21 (2026-11-09)

**Locks**
- A lock's waiting line no longer outlives its waiters. Every lock name ever taken left an empty line behind
  (`.q.<name>` in the locks directory), so runs under a name of their own, one per service, left hundreds, and every
  acquire and `admiral lock status` went through them all: with 860, a status took 20 seconds and each acquire most
  of a second more. Taking, releasing or leaving a lock, and `status`, now clear the lines that have been empty for
  a minute, the ones older versions left among them. A waiter that has gone still leaves its line when that line is
  next read, as before: a line whose only waiter died and whose lock is never taken again stays.
- A waiter whose place in a line cannot be written is told so (`admiral lock queue` and `acquire` exit 2) rather
  than told it is in line, and a priority that cannot be written says so and keeps the one the waiter had.

**Playbook**
- pipeline: what changes during acceptance gets one review, narrowed to all of it, once acceptance ends, rather than a
  round for each change; the reviewing model is given the decisions the person has made, so it does not report what
  they chose as a defect.
- pipeline: acceptance is opened for the person where possible, a tab per case, signed in and on the page to look at;
  environments or accounts open at once need host names of their own, as cookies are shared across ports.
- pipeline: a test an impact tool left out that then failed joins the changes the tool is checked against.
- wrapup: a batch's summary counts what each check caught, so that one catching nothing for three batches is proposed
  for trimming (unless it guards against what is rare and costly) and what CI or a reviewer caught is traced back.
- resources: a service that holds nothing scarce still runs under a lock named for it; a look at the machine as a lock
  is taken says nothing of the run that follows, so a check is added only where measurements show it catching
  something.

## 0.2.20 (2026-11-02)

**Codex**
- A Codex session that runs a command in another directory (a call's `workdir`) stays where it is. Codex gives a
  call's hooks that directory as the session's, so an executor registered by its worktree, running a test from a
  tools folder, was shown as no longer running, and `admiral wait` told its commander that its session had ended.

**Playbook**
- pipeline: work that picks things out (the tests a change affects, a filter) is accepted also on what it must leave
  out; accepted only on what it must pick, a tool that picked everything passed.

## 0.2.19 (2026-11-02)

**Locks**
- `admiral run --lock 'pg-1|pg-2'` (quoted) takes whichever of the locks comes free first, waiting in line at each
  and leaving the others' lines once it holds one; the command learns what it holds from `$ADMIRAL_LOCK` (the first
  lock) and `$ADMIRAL_LOCKS` (all of them). Such a choice is the run's only --lock: waiting on it while holding
  another could deadlock two runs. `admiral run stop` names the lock actually held.
- `admiral run --priority <n>` places the run in each lock's line as `admiral lock acquire --priority` does, so a
  short job run through it still goes first.

## 0.2.18 (2026-11-02)

**Locks**
- `admiral run --lock <name> --who <who> [--limit <minutes>] -- <command>` runs a command under its locks: it waits
  its turn, records the command's own pid on each lock, stops the command and everything it started at its time limit
  (180 minutes by default) or when told to, and releases the locks when it ends. A time limit put on a shell stopped
  the shell alone, leaving what it started holding ports and databases.
- With `--port` it also claims a free port, given to the command as `$PORT`; with `--ready "<check>"` it starts a
  service, returns once the check passes and keeps it until `admiral run stop --lock <name>` or its limit.
- A process that turns itself into a daemon (`pg_ctl start`) is stopped too once it has been seen leaving the
  command's process group; one never seen is reported when its port is still taken after the stop.
- A run holds its locks under its own name (`<who> [run <id>]`) and knows every process by its pid and start time,
  so it never releases another run's lock or signals a process that only reuses a pid of its own.
- resources: run what uses a locked resource with `admiral run`, and start services in the foreground.

## 0.2.17 (2026-11-02)

**Commanders**
- `admiral wait --quiet <seconds>` also returns when a member at work has reported nothing for that long, so an
  executor going in circles in the background, which says nothing of it, wakes its commander.
- `admiral wait` and `admiral send` find a member working in any configured project. With several `[[projects]]`
  they looked only in the first one's directories, so `admiral wait` never heard an executor of another.

**Playbook**
- roles: a background Codex segment runs to where a Claude Code executor would stop too, instead of being cut small;
  in auto mode, start full-access Codex through one fixed launcher script the person allows; an executor stuck after
  three different attempts reports `stuck:` and may go on, and the commander decides; each time `admiral wait`
  returns, the commander reads every member's state, as a report made before it was started again wakes nothing.
- wrapup: the batch summary has a line per executor (agent, model and effort, kind of task, rework, review findings
  that held, where it stuck), so the person can see over a few batches which work suits which.
- principles: a changed choice upstream is checked against what depends on it downstream; a performance claim
  compares both sides on the same real path; PRs and reports read as a third party's account.

## 0.2.16 (2026-11-02)

**Codex**
- A message `admiral send` hands over mid-turn tells the model that it is its commander's new instruction and
  overrides the plan where they differ. Seen live: worded as before, Codex retried the call it was stopped at and
  went on with the old plan.
- roles: a Codex executor's brief says that its commander's messages may come that way and override the brief; told
  nothing of it, Codex stops at such a message rather than act on it.

## 0.2.15 (2026-11-02)

**Codex**
- `admiral send` reaches a Codex session in the middle of its turn: the message waits for its next call, which the
  plugin's PreToolUse hook stops, handing the model the message instead, so a long turn no longer runs on the old
  plan until it ends; a turn about to end before another call goes on with it. A session between turns gets it
  through `codex queue`, as before. Codex asks you to trust the hooks again.
- `admiral register --agent codex` registers a Codex session from a Claude Code session that is not named as a
  commander; without it the registration was taken as that session's own, and the board tied the Codex executor to
  it.

**Playbook**
- roles: register a Codex executor with `--agent codex`; a brief names the few reasons to stop and leaves the rest
  to the executor's judgement; a background segment stopped by its pid leaves its processes and locks, which the next
  segment cleans up first.

## 0.2.14 (2026-10-29)

**Playbook**
- A change to behaviour people rely on is tried on real data through its real entry early, before review, and the
  tests and uses that rely on the old behaviour are listed at the start.
- Before pushing, the affected tests run on the branch with the latest default branch merged in, for verification
  only; a test reruns only when what it covers changed, and heavy runs happen once, on the final version.
- A lower stacked PR merged with a merge commit, where the project allows it, spares the PR above the repair a squash
  needs.
- A step the rules state but people keep missing becomes a tool or a check, not more words.
- Where work sticks is noted as it happens, with checkable evidence, and at a batch's end the notes become proposals
  to the person: rule changes, or tools for steps written down yet missed.
- A write that is not safe to repeat (a comment, a PR, a release) is checked before it is retried.
- A Codex executor can run in the background a segment at a time, `codex exec resume`, for long work: a window takes
  a message only when its turn ends. The roles skill says what that needs: approvals given beforehand, and either the
  commander commits or the executor runs with full access behind the project's hooks, as Codex's sandbox does not let
  it write a linked worktree's `.git`.
- A commander keeps `admiral wait` running and starts it again each time it returns, at the latest after its time
  limit, so it wakes even when nobody reports.

**Locks**
- `admiral lock acquire` and `admiral lock port` warn when the lock has no pid: such a lock is taken over after its ttl
  even while in use. The resources skill says whose pid to give it.

## 0.2.13 (2026-10-27)

**Codex**
- After you approve a call, a Codex session shows as working again within the board's next refresh, not when its
  turn ends: Codex tells no hook of the approval, so the board reads the session's transcript, where the call's
  output, a message or the turn's end follows it.
- The README says that Codex asks you to trust the plugin's hooks again after each Admiral update, and that a
  session is not on the board until you do.

## 0.2.12 (2026-10-27)

**Codex**
- A Codex session no longer shows as waiting for you until its turn ends after you approve a call: Codex gives a
  permission request no call id, so the request is now matched to its call by the command, and one that cannot be
  matched ends with the next call that ends. Codex tells no hook when you approve, so a call you approved still
  shows as waiting until it ends.

## 0.2.11 (2026-10-27)

**Codex**
- Codex installs the plugin from the same marketplace without a warning: it read the sidebar's hooks file as its own
  and could not parse it. The plugin now has a Codex manifest naming a hooks file of Codex's, and Codex loads the
  playbook's skills from it.
- Codex sessions are on the board beside Claude Code's: working, idle, or waiting for your approval, as Codex
  itself reports it to the plugin's hooks (trust them once when Codex asks), and counted in their commander's batch.
  One without a name is shown under the registration whose worktree is its directory, so a commander can register
  a Codex executor before it starts; `admiral register` run inside Codex is tied to its session.
- `admiral send <name> "<message>"` puts a message into a Codex session (through `codex queue`; one closed takes it
  up when resumed), so a commander dispatches to Codex executors without the person relaying.
- `admiral wait --lead <commander>` (or `--who <name>`) returns when a member reports, starts waiting for the person,
  ends a turn or ends: a commander leaves it running in the background and hears of it, whatever agent the member is.
- Playbook: a batch may mix Claude Code and Codex executors (roles); code Codex wrote is refuted by Claude, read-only
  (pipeline); a Codex session whose sandbox keeps `admiral` from its state directory asks the person (workspace).

## 0.2.10 (2026-10-26)

**Playbook**
- A PR stacked on one that landed squashed first restores the history the squash left out (on a scratch branch from
  the default branch, an "ours" merge of the lower PR's final head) and merges that in: otherwise the lower PR's
  changes are misread, as conflicts where there are none or as changes lost or brought back silently. Where the lower
  PR's history was rewritten after the stacked branch took it, the PR's own changes are redone on a new branch instead.
  Either way, the diff against the default branch is checked to show every change of the PR's and nothing else.
- A stacked PR is not merged by hand either while its base is another branch: it would land there, not on the
  default branch.
- A defect of a kind already fixed that turns up again elsewhere is fixed once, at the point every path passes
  through, with a test over every path; two findings are one kind when they break the same invariant.
- Review by a different model: the reviewer runs with a time limit and a finite input or none (`codex exec` with an
  open input waits on it and never starts); a large change has its first round in parts; a fix is reviewed again unless it stays
  in one module, touches no rendering, state, storage or permissions, is tested through the real path and shown red
  then green.
- An impact tool finds affected tests only once checked on the project against known cases. A failed CI run is fixed
  from all its failures at once, in one push.
- Workspace: each worktree has its own environment, never a link to another's; containers are stopped only by whoever
  started them; files are written by absolute path and text handed to a shell is kept literal; what was refused is handed
  to the person, never to another session.
- Also: changing production is the person's decision, and reading it is announced first; work is not narrowed to
  avoid a review; a call that breaks its callee's contract and stale generated files count as ordinary defects; empty
  output from a background job is not taken as done; real model calls are gathered per stage; paused work leaves a few
  lines of state at the top of its brief; an unrelated new batch gets a new commander.

## 0.2.9 (2026-10-18)

**Background job**
- On a busy machine a refresh can take minutes; the status line, the sidebar and `admiral doctor` now say the job is
  still refreshing, slowed by a busy machine, rather than that it may have stopped, while a refresh begun since the
  board was written is under way (under ten minutes) and has written no error.
- The background job is set up so that macOS does not slow it down like background work: on a busy Mac a refresh took
  several times longer than the same one run by hand. A job set up by an earlier install keeps the old way until the
  install script runs again; `admiral doctor` says so.

**Status line**
- The status line set before Admiral's (claude-hud, say) no longer comes and goes on a busy machine: when it takes
  longer than its 5 seconds, the last it showed in that session stands in for it, if that is under two minutes old.

## 0.2.8 (2026-10-18)

**Playbook**
- A brief's acceptance says the cases it must hold in and those it leaves alone, so that a review does not take every
  edge case for a failure.
- The tests a change affects are found by more than one route, as deep as the change warrants: its callers, with an
  impact tool or by hand, and a search for the names and paths it touches. Files read at run time rather than imported
  are found by their paths, and a test that scans the whole tree or a registry runs on any change to what it scans.
- A background job meant to finish gets a time limit from how long it should take, since a hang sends no notice and
  keeps its lock; one making less progress than expected is looked into, not waited on. The resources skill is now
  read before starting such a job.
- Before new work, the remote is checked for the same work under way or done (open PRs, issues, recent merges, wherever
  the project keeps them), as closely as the work's size warrants: a session that has ended may have left a PR open.
  What is found goes to the person rather than being started again.
- PRs of one batch can each pass alone and fail together: before they go ready they are checked merged together on the
  latest default branch, and one that adds what every change must satisfy (a check across the repository, a registry,
  a numbered sequence) merges after the PRs it must cover, catching up with them itself; two that need each other are
  ordered or combined. One that guards against harm going on merges first, without waiting for the batch.
  Numbers a batch must not repeat are handed out with the dispatch.
- An independent session stops once it has worked out what is asked, before it writes a design, a brief or code: it
  says what it will do, roughly how big that is and how it splits into PRs, recommends doing it itself or being named a
  commander, and waits for the person to decide. A small fix asked for plainly, or work the person said to do directly,
  it does.
- How work splits into PRs: one for each result the person can accept at once, and one for each independent small fix.
  Split further only for parts that can go ahead at the same time, a risky part better reviewed alone, or a whole too
  much to review clearly, judged by how well it can be reviewed rather than by line count; not by steps or layers of
  one result.

## 0.2.7 (2026-10-16)

**Playbook**
- A session that hands a piece of work over (done, sent for review, ready to push), or is in doubt, says unasked, a
  sentence each with its evidence, whether the work still serves the goal, stays within the task's scope and holds for
  every case of its kind rather than one; a small change needs a few words. The review by a different model asks the
  same, adding to a repository's own review prompt only what it does not ask, and the report before a push carries it.

**Try it**
- `admiral demo` prints the demo's status line, and the command that opens Claude Code on the demo with Admiral's status
  line and sidebar read from the clone for that session only: the demo can be tried right after cloning, before
  anything is installed or set. "Try it in a minute" in the README now starts from the clone. Run from a copy without
  the plugin, the demo says the session needs it installed; a path with an emoji in it no longer stops the demo.

**Status line**
- On a board of several projects, the status line leaves a name's project out wherever the name then reads like no
  other on the line (a session waiting, a batch, the commander a session works under): with it, batch names were cut
  short. Names that would read alike keep their project; the board and the sidebar still give every name its project.

## 0.2.6 (2026-10-15)

**Board**
- A registration a session makes for itself records that session, and follows it: renamed, it stays registered with
  its task, branch and phase, with no hint to register again, and reports under its new name move the registration
  along; a new session taking an ended one's name no longer inherits its registration. A session registering itself
  under another name (its task's, say) is known all the same, and told so. One made by hand, or for another session
  (by a commander, under a running session's name, or by a session registered as itself already), is found by name
  as before. The commands are unchanged.
- "Running but not registered" is said only of a session at work that ought to register: not of a commander, listed
  as one by its name, nor of one just opened that has had no message yet. Executors just opened no longer make the
  board say transcripts may have moved.
- A registration whose session ended with its work over and wrapped up (every branch merged on GitHub, its worktree
  gone, no lock held) is no longer listed to tidy; it stays, so a session that comes back still reads as finished.
  Any of them missing, or a session file that did not read, it is listed as before.
- Several projects on one board: `[[projects]]`, each with its `dirs` and `repo_dir`, is read project by project (its
  sessions, PRs, CI and caches) and put together, every batch and session saying its project; a registration or plan
  belongs to where its session or commander works. With none, `[sessions] project_dirs` and `[github] repo_dir` work
  as always. `admiral doctor` checks each project.
- A name a session has now is that session's: another session that once had it no longer takes its registration,
  nor a commander that once had it the other's members.
- Not seen among the projects' sessions is no proof a session has ended. A registered session running outside
  `project_dirs` is not shown, as before, but no longer reads as ended, and a batch with anyone of it working there
  (an owner, its commander, a member) is not taken for one that is over.
- A PR list that comes back full may leave a branch's PR out: those branches are asked for by name, one more call
  for every 50, which gives each its open PR, else its newest. So an old PR past both lists is found rather than
  taken for none, a session that reported done with its draft still open stays at accept, and an open PR wins over
  a newer one of its branch closed or merged. If that call fails too, the PRs read as unknown, as when GitHub does
  not answer.

**Status line and sidebar**
- In Chinese, a commander's planned PRs are headed 交付清单, as the board names the plan everywhere else, rather than
  计划中的 PR, which read as PRs not started yet.
- A batch with no plan and no member registered reads "progress unknown: no member registered" rather than "no
  progress yet", which read as nothing done.

**Install**
- `admiral doctor` asks Admiral whether the status line reaches it, rather than reading the command: one that runs it
  through `exec`, `env`, `sh -c` or a script named in the command passes, and one that names Admiral but does not run
  it is never offered to run first, inside Admiral's own status line. A status line run that way draws nothing, so no
  setting can make Admiral run itself.
- A config of your own (`ADMIRAL_CONFIG`) goes with the background job, as the full path Admiral reads it as: the
  install script writes it into the macOS job and its note for Linux, and doctor's fixes (the install command, the
  cron line) carry it, since launchd and cron start the job without your shell's environment or directory.

## 0.2.5 (2026-10-15)

**Board**
- One conversation resumed in several terminals is one session: counted once, shown as its most pressing process
  (waiting before working before idle), and the to-tidy list names where it is open, since each process writes the
  same conversation. A commander open twice no longer shows two batches; a message from any of its processes, or
  under a name any of them remembers, still finds it.
- Merged means merged on GitHub. A session's own `done` no longer counts as a merge: with its PR still open it stays
  in CI; with its PR closed unmerged it is not finished, and closing it is yours to confirm; with no PR at all it reads
  *reported done*, its own progress complete, and closing it is yours to confirm too. PR counts, the plan's "merged
  n/m" and "plan all merged" count only PRs GitHub merged.
- A draft PR no longer moves its session to CI: the session stays at the phase it reported until the PR is ready.
- While GitHub does not answer, a session's `done` is not taken for a task with no PR: a session with any branch,
  registered or taken from its push, stays at accept and is kept until GitHub says what became of its PR.
- A commander whose own PR is still open is kept, like any session.
- A planned PR whose owner reported done and then deregistered keeps its place rather than going back to not started;
  the owner's last registration speaks only for the branches it named, under its old name or its session's new one.
- A session that finished and deregistered reads as finished in `admiral board` and its own status line, not as
  unregistered.
- "Merged today" is the day where you are: GitHub read the bare date as a UTC day, so east of UTC it missed the
  morning's merges, and west of UTC it counted the evening before.
- A deliverable merged days ago keeps counting after it falls out of the 300 most recent PRs: the board remembers
  merged PRs of branches still in use.
- Past the newest 100 open PRs, a draft is still a draft, and the board says their CI is not shown, rather than
  showing none.
- The background job and a session building the board at once no longer trip over one temporary file, which could
  fail a refresh or leave a cache broken.
- A batch whose commander was closed before its plan leaves the status line and the sidebar once every
  deliverable has merged and no session of it runs, rather than showing "commander not running"; its plan stays
  until `admiral plan close`, which the board's to-tidy list suggests. A batch with anything unmerged, or unknown,
  still shows, marked as before.

**Sidebar**
- A session or planned PR only reported done says so, and its last milestone is drawn dim: it no longer looks merged.

**Playbook**
- Only what any project can use, as defaults rather than a checklist, at about half the length. Thresholds, tools and
  one team's procedures (minutes in a lock queue, when a fix is reviewed again, the fields of a pre-ready report,
  fixes after approval) are left to each project's own rules, which win wherever they differ.
- Acceptance is the person's call, asked before pushing: before the PR, or by using the change once merged; either
  way shown at its real entry rather than described.
- A fix settles the kind its defect belongs to, never a condition for the one case that broke.
- When a batch ends, the commander writes a short summary, the one thing the next batch reads; what was deferred along
  the way is gone through once, and issues are opened only for what is risky or hurts real use.
- Once a PR is ready, push only what it needs, since every push runs CI again and voids approvals; local checks run
  under the conditions CI and production have.
- The review by a different model names an example: for code Claude wrote, Codex.
- The wrap-up skill's verdicts follow the board: a session that reported done with no merged PR is for you to confirm.

**Install**
- `admiral doctor` checks each piece Admiral needs: Python, `admiral` on the PATH, the config, `gh` and the
  repository, the background job and the board's freshness, the status line, the plugin and its version. It says
  what is not in place and how to fix it, changes nothing, and asks GitHub once at most. The install script ends by
  pointing to it.

**Docs**
- The README's to-tidy list, first batch and records follow the board and the playbook as they now are.

## 0.2.4 (2026-10-15)

**Sidebar**
- A commander's planned PRs are led by the session that owns each, like every other row, and a click on it brings
  that session forward; the PR's title and number sit under it. The list is headed "planned PRs".
- A long title no longer pushes a row's milestone onto a second line.
- The sidebar and the playbook reminder have tests that run against Claude Code itself (`claude plugin test plugin`).

**Docs**
- The README opens with six things rather than four: records rather than memory, and a fleet that costs nothing to
  watch; each session is a real one, not a subagent.

## 0.2.3 (2026-10-15)

**Playbook**
- Every session reads it: the plugin ends each session's system prompt with a short reminder of which skill to read at
  which moment, about 1 KB; `[playbook] remind = false` turns it off where a project's own rules do that job.
- In a batch, the commander pushes: executors commit locally and hand it the push, so the person's go-ahead and any
  push confirmations happen in one session rather than across the fleet.

**Install**
- While Claude Code's automatic memory is on, the install script recommends turning it off, and says why; it never
  changes the setting itself.

**Docs**
- The README explains the reminder and the memory recommendation, with a `CLAUDE.md` line for a Claude Code without
  plugin function hooks.

## 0.2.2 (2026-10-15)

**Playbook**
- A session given work that spans several areas proposes splitting it and being named a commander, rather than doing
  it all alone; a commander given a requirement proposes the batch without being asked.

**Docs**
- The README plays the film, and walks through your first batch, from a new project to a running fleet.
- The README says why the board spends no model tokens, and what in your sessions does.

## 0.2.1 (2026-10-15)

**Playbook**
- Commanders gather the decisions only the person can make and bring them together, each with options and a
  recommendation; the low-risk ones they make go into the batch's decision log.
- Where knowledge lives: rules, product principles, the task brief, the decision log and environment notes, each in
  its file, not in one conversation or an automatic memory.

**Docs**
- The README says why decisions go through commanders and why the work runs on briefs and records rather than memory.
- The film shows decisions gathered at the commander; the README's film links follow the latest release.

## 0.2.0 (2026-10-15)

The first versioned release.

**Board**
- One background job builds the board every minute; the status line and the sidebar only read it. GitHub is asked
  four times a refresh while any session works, every 15 minutes once all have been idle for 30 minutes, and not
  at all with no session running.
- Sessions are grouped under the commander that directs them: the commander their registration names, else the
  last commander whose message they received (matched by process, so renames hold).
- Progress follows real milestones (develop, review, accept, CI, merged), each worth a configured share; a batch's
  progress is the mean, over the commander's plan when it has one, else over its running members.
- PR counts follow GitHub: the person's own open PRs and those merged today, and each batch's open and merged PRs.
- A PR whose branch nobody registered still finds its owner: the session whose `git push` output updated it, else
  the session that clearly did the work in its worktree, else the batch of the commander that pushed it. It is
  taken only while open and kept once taken; the board asks the owner to register it.
- Three ways a session waits for the person: Claude Code blocks it, it reported `needs_you` with what to do, or
  (maybe) its last turn ended asking the person something.
- Every session gets a close verdict: can close, wrap up first, for the person to confirm, or keep. Commanders are
  judged after their members; a session that finished and deregistered is still known as finished.
- Problems with the sources themselves (session files, transcripts, GitHub) are shown apart, never hidden in the
  numbers.

**Status line and sidebar**
- A status line under the one already in use (claude-hud, say): overall progress, sessions waiting, working and
  idle, CI failures, sessions that can close; one line per commander; the reading session's own milestone. A line
  too wide drops the waiting sessions' names before anything else.
- A sidebar, one click or `/admiral` away, with every session, what waiting sessions ask, the close verdicts and a
  click that brings a session's terminal tab to the front (macOS).
- English and Chinese (`language`); in Chinese a phase can be given in Chinese, such as `审查` for review.

**Commands**
- `admiral register | state | done | list`, `admiral plan add | rm | list | close`, `admiral board` (the latest
  snapshot, without a GitHub call; `--now` builds it afresh), `admiral lock`, `admiral focus`, `admiral where`,
  `admiral --version`.
- `admiral lock`: shared-resource locks with waiting lines and priorities; `[locks] commanders` names who may
  reorder a line.
- `[github] summary_checks` names CI jobs that only sum up the others; they are named only when nothing else failed.
- `admiral demo [--lang zh]`: a made-up fleet of 54 sessions under 7 commanders, built by the real board code, to see
  Admiral before running a fleet of your own.

**Docs**
- The README in English and Chinese, a short film in each (attached to the release), CONTRIBUTING and SECURITY.

**Playbook**
- Six skills for sessions working in parallel: principles, roles, workspace, resources, pipeline, wrapup.

**Install**
- `scripts/install.sh` writes a config template, installs the background job (macOS) and links `admiral` into
  `~/.local/bin`; it never edits Claude Code's settings. `--dry-run` shows what it would do; `--uninstall` undoes it.
- Everything Admiral runs uses the Python the install script checked, recorded by full path (`ADMIRAL_PYTHON`
  overrides it), falling back to `python3` if it is removed. An older Python is named plainly, in the status line
  too. The status line says why the board is missing or old: the background job's last error (a job that cannot
  even start reports it in the default state directory), or how to start the job.
