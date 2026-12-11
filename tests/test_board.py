"""The board against fixture files: no real sessions, transcripts, GitHub or git are read.

    python3 -m unittest discover -s tests
"""

import json
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from admiral import board, config  # noqa: E402

NOW = 1_800_000_000.0
START = "Mon Oct 12 02:23:18 2026"


def pr(number, state, review="", checks=()):
    return {"number": number, "headRefName": "", "state": state, "isDraft": False, "reviewDecision": review,
            "statusCheckRollup": [{"name": n, "status": "COMPLETED", "conclusion": c} for n, c in checks]}


class World(unittest.TestCase):
    """A temporary machine: sessions, transcripts, registrations, plans and locks, with a config pointing at it."""

    language = "en"

    def setUp(self):
        self.root = tempfile.mkdtemp()
        for d in ("sessions", "projects", "locks"):
            os.makedirs(os.path.join(self.root, d))
        self.cfg = config.Config(config.merge(config.DEFAULTS, {
            "state_dir": os.path.join(self.root, "state"), "language": self.language,
            "sessions": {"dir": os.path.join(self.root, "sessions"), "projects_dir": os.path.join(self.root, "projects"),
                         "project_dirs": ["/w/app"], "commander_prefix": "Commander"},
            "github": {"repo_dir": "/w/app"}, "locks": {"dir": os.path.join(self.root, "locks")}}))
        self.prs, self.gh_calls, self.commits = {}, [], {}
        self.mine, self.checked_out = {"open": [], "mergedToday": []}, {}
        self.gh_down = False  # gh fails, as when it is signed out or GitHub does not answer
        from admiral import codex
        self.codex_home, codex.CODEX_HOME = codex.CODEX_HOME, self.root  # never the machine's own Codex

    def tearDown(self):
        from admiral import codex
        codex.CODEX_HOME = self.codex_home
        shutil.rmtree(self.root)

    def build(self, use_gh=True, now=NOW):
        def fetch(cfg, branches):
            self.gh_calls.append(set(branches))
            if self.gh_down:
                return None
            return {b: p for b, p in self.prs.items() if b in branches}
        return board.build(self.cfg, use_gh=use_gh, now=now,
                           starts=lambda pids: {p: (START, f"ttys{p:03d}") for p in pids},
                           fetch=fetch, commits=lambda wt: self.commits.get(wt) if wt else None,
                           fetch_mine=lambda cfg, now: self.mine,
                           checked_out=lambda wt: self.checked_out.get(wt, ""),
                           worktrees=lambda cfg: {b: wt for wt, b in self.checked_out.items()})

    def session(self, pid, name, status="idle", former=(), cwd="/w/app", since=NOW - 600, **extra):
        d = {"pid": pid, "sessionId": f"s{pid}", "name": name, "status": status, "cwd": cwd, "procStart": START,
             "statusUpdatedAt": since * 1000, "formerNames": [{"name": f} for f in former], **extra}
        with open(os.path.join(self.root, "sessions", f"{pid}.json"), "w", encoding="utf-8") as fh:
            json.dump(d, fh, ensure_ascii=False)
        self.transcript(pid)

    def transcript(self, pid, *messages, cwd="/w/app"):
        """messages: (sender pid, sender name), stored as Claude Code stores a cross-session message."""
        from admiral import sessions
        path = sessions.transcript(self.cfg, cwd, f"s{pid}")
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "a", encoding="utf-8") as fh:
            for sender, name in messages:
                text = (f'<cross-session-message from="uds:/tmp/cc-socks/{sender}.sock" from-name="{name}" '
                        f'from-mode="prompting">\nwork</cross-session-message>')
                fh.write(json.dumps({"type": "user", "message": {"content": text}}, ensure_ascii=False) + "\n")

    def register(self, who, branch="", worktree="", lead="", phase=None, note=""):
        from admiral import registry
        registry.register(self.cfg, who, branch=branch, worktree=worktree, lead=lead)
        if phase:
            note = note or ("on someone" if phase in ("waiting", "needs_you") else "")
            ok, msg = registry.set_phase(self.cfg, who, phase, note)
            assert ok, msg

    def plan(self, lead, *items):
        from admiral import registry
        for branch, title, owner in items:
            registry.plan_add(self.cfg, lead, branch, title, owner)

    def written_at(self, t):
        """From now on, registrations and plans record `t` as when they were made or changed (else the real clock,
        far from NOW)."""
        import time
        import types
        from unittest import mock
        from admiral import registry
        patch = mock.patch.object(registry, "time", types.SimpleNamespace(time=lambda: t, strftime=time.strftime))
        patch.start()
        self.addCleanup(patch.stop)

    def lock(self, name, who):
        os.makedirs(os.path.join(self.root, "locks", name))
        with open(os.path.join(self.root, "locks", name, "owner"), "w", encoding="utf-8") as fh:
            fh.write(f"who={who}\npid=1\n")

    def codex(self, sid, *events, cwd="/w/app/wt1", name="", pid=50, start=START, now=NOW, home=""):
        """A Codex session, as the plugin's hooks record it on these events: each an event name, or (name, fields);
        `home` is the directory Codex's own thread list keeps for it."""
        from admiral import codex
        for e in events:
            kind, fields = e if isinstance(e, tuple) else (e, {})
            codex.hook(self.cfg, {"session_id": sid, "hook_event_name": kind, "cwd": cwd, **fields},
                       starts=lambda pids: {p: (start, f"ttys{p:03d}") for p in pids if start},
                       find_pid=lambda: pid, name_of=lambda s: name, now=now, home_of=lambda s: home)

    def codex_record(self, sid, pid=50):
        from admiral import codex, registry
        return registry.read_json(codex.record_path(self.cfg, sid, pid))

    def starts(self, pids):
        return {p: (START, f"ttys{p:03d}") for p in pids}

    def codex_threads(self, last=None, named=None, known=()):
        """Codex's own thread list, as these tests need it: never the real one."""
        import contextlib
        from admiral import codex
        @contextlib.contextmanager
        def patched():
            old = codex.last_thread, codex.thread_named, codex.thread_exists
            codex.last_thread = lambda d: (last or {}).get(d, "")
            codex.thread_named = lambda n: (named or {}).get(n, "")
            codex.thread_exists = lambda s: s in known
            try:
                yield
            finally:
                codex.last_thread, codex.thread_named, codex.thread_exists = old
        return patched()

    def queue(self):
        calls = []
        def run(cmd, **kw):
            calls.append(cmd[3])
            return type("R", (), {"returncode": 0, "stdout": "", "stderr": ""})()
        return calls, run

    def watch(self, steps, **kw):
        from admiral import relay
        steps = list(steps)
        return relay.wait(self.cfg, timeout=60, interval=1, starts=self.starts,
                          sleep=lambda s: steps.pop(0)() if steps else None, clock=iter(range(100)).__next__, **kw)

    def group(self, b, lead):
        return next(g for g in b["groups"] if g["lead"] == lead)


class Milestones(unittest.TestCase):
    def test_stage_follows_the_phase_until_the_pr_opens(self):
        self.assertEqual(board.stage_of(None, None), 1)
        self.assertEqual(board.stage_of("working", None), 1)
        self.assertEqual(board.stage_of("review", None), 2)
        self.assertEqual(board.stage_of("accepting", None), 3)
        self.assertEqual(board.stage_of("checking", None), 4)  # the delivery check, after acceptance, before CI
        self.assertEqual(board.stage_of("working", pr(1, "OPEN")), 5)  # one push straight to ready
        self.assertEqual(board.stage_of("review", dict(pr(1, "OPEN"), isDraft=True)), 2)  # a draft is not ready
        self.assertEqual(board.stage_of("review", pr(1, "MERGED")), 6)
        self.assertEqual(board.stage_of("done", None), 6)  # no PR to speak for it: the session's word
        self.assertEqual(board.stage_of("done", pr(1, "OPEN")), 5)  # done is not merged while the PR is open
        self.assertEqual(board.stage_of("done", pr(1, "CLOSED")), 4)
        self.assertEqual(board.stage_of(None, pr(1, "CLOSED")), 1)

    def test_unregistered_and_not_started(self):
        self.assertEqual(board.stage(None, pr(1, "OPEN")), 0)
        self.assertEqual(board.item_stage(None, None), 0)
        self.assertEqual(board.item_stage({"phase": None}, None), 1)
        self.assertEqual(board.item_stage(None, pr(1, "MERGED")), 6)

    def test_percentage_is_the_mean_worth(self):
        w = [0, 25, 50, 70, 80, 100]
        self.assertIsNone(board.pct([0] * 6, w))
        self.assertEqual(board.pct([0, 1, 0, 0, 0, 0], w), 25)
        self.assertEqual(board.pct([1, 0, 0, 0, 1, 1], w), 60)


class Grouping(World):
    def test_a_registered_lead_wins_over_the_last_message(self):
        self.session(1, "Commander-A")
        self.session(2, "Commander-B")
        self.session(3, "worker")
        self.transcript(3, (1, "Commander-A"))
        self.register("worker", lead="Commander-B")
        b = self.build(use_gh=False)
        self.assertEqual([x["name"] for x in self.group(b, "Commander-B")["members"]], ["worker"])

    def test_without_a_lead_the_last_commander_message_decides(self):
        self.session(1, "Commander-A")
        self.session(2, "Commander-B")
        self.session(3, "worker")
        self.transcript(3, (1, "Commander-A"), (2, "Commander-B"))
        member = self.group(self.build(use_gh=False), "Commander-B")["members"][0]
        self.assertEqual((member["name"], member["leadFrom"]), ("worker", "message"))

    def test_a_message_from_a_non_commander_is_ignored(self):
        self.session(1, "Commander-A")
        self.session(3, "worker")
        self.session(4, "peer")
        self.transcript(3, (1, "Commander-A"), (4, "peer"))
        self.assertEqual([x["name"] for x in self.group(self.build(use_gh=False), "Commander-A")["members"]], ["worker"])

    def test_a_renamed_commander_keeps_its_team(self):
        self.session(1, "Commander-New", former=["Commander-Old"])
        self.session(3, "worker")
        self.transcript(3, (1, "Commander-Old"))
        self.assertEqual([x["name"] for x in self.group(self.build(use_gh=False), "Commander-New")["members"]], ["worker"])

    def test_a_commander_is_known_by_pid_when_its_old_name_was_not_kept(self):
        self.session(1, "Commander-New")
        self.session(3, "worker")
        self.transcript(3, (1, "Commander-Old"))
        self.assertEqual([x["name"] for x in self.group(self.build(use_gh=False), "Commander-New")["members"]], ["worker"])

    def test_the_transcript_scan_resumes_where_it_stopped(self):
        self.session(1, "Commander-A")
        self.session(2, "Commander-B")
        self.session(3, "worker")
        self.transcript(3, (1, "Commander-A"))
        self.build(use_gh=False)
        self.transcript(3, (2, "Commander-B"))
        self.assertEqual([x["name"] for x in self.group(self.build(use_gh=False), "Commander-B")["members"]], ["worker"])

    def test_only_sessions_of_the_configured_projects_show(self):
        self.session(1, "Commander-A")
        self.session(9, "elsewhere", cwd="/w/other")
        self.assertEqual(self.build(use_gh=False)["count"], 1)


class PastTheLists(World):
    def test_a_draft_found_by_its_branch_past_the_lists_keeps_a_done_session_at_check(self):
        self.session(3, "worker")
        self.register("worker", branch="old", phase="done")
        # what the query answers for a draft PR past both lists, asked for by its branch
        self.prs = {"old": {"number": 7, "headRefName": "old", "state": "OPEN", "isDraft": True, "checksUnknown": True}}
        row = next(x for x in self.build()["unassigned"] if x["name"] == "worker")
        self.assertEqual((row["milestone"], row["reportedDone"]), (4, False))


class KnownBySession(World):
    """A registration made by its session follows that session, whatever it is called; one made without a session
    is found by name, as before."""

    def register_as(self, who, sid, **kw):
        """Registered by its session `sid`: kept under that session, as `admiral register` keeps it."""
        from admiral import registry
        extra = kw.pop("extra", {})
        self.register(who, **kw)
        reg = registry.read_json(registry.reg_path(self.cfg, who))
        os.remove(registry.reg_path(self.cfg, who))
        registry.write_json(registry.session_path(self.cfg, sid), dict(reg, sessionId=sid, **extra))

    def test_a_renamed_session_keeps_its_registration_with_no_hint(self):
        self.register_as("worker", "s3", branch="feat/a", phase="review")
        self.session(3, "worker-renamed", former=("worker",))
        b = self.build(use_gh=False)
        row = next(x for x in b["unassigned"] if x["sessionId"] == "s3")
        self.assertEqual((row["name"], row["registered"], row["branches"], row["milestone"]), ("worker-renamed", True, ["feat/a"], 2))
        self.assertFalse([h for h in b["hints"] if "old name" in h or "has ended" in h], b["hints"])

    def test_a_session_taking_an_ended_ones_name_does_not_inherit_its_registration(self):
        self.register_as("worker", "s9", branch="feat/old", phase="review")  # s9 has ended
        self.session(3, "worker")
        b = self.build(use_gh=False)
        row = next(x for x in b["unassigned"] if x["sessionId"] == "s3")
        self.assertEqual((row["registered"], row["branches"]), (False, []))
        self.assertTrue([h for h in b["hints"] if "ended: worker" in h], b["hints"])

    def test_a_plan_keeps_its_owner_through_a_rename(self):
        self.register_as("old", "s3", branch="feat/a", phase="accepting", extra={"aka": []})
        from admiral import registry
        reg = registry.read_json(registry.session_path(self.cfg, "s3"))
        registry.write_json(registry.session_path(self.cfg, "s3"), dict(reg, who="new", aka=["old"]))
        self.session(3, "new", former=("old",))
        self.session(1, "Commander-A")
        self.plan("Commander-A", ("feat/a", "the deliverable", "old"))
        item = self.group(self.build(use_gh=False), "Commander-A")["batch"]["items"][0]
        self.assertEqual(item["milestone"], 3)

    def test_a_plan_finds_each_owner_by_its_branch_when_two_answer_to_one_name(self):
        self.register_as("alpha", "s3", branch="feat/a", phase="review")
        self.register_as("beta", "s4", branch="feat/b", phase="done")
        from admiral import registry
        reg = registry.read_json(registry.session_path(self.cfg, "s3"))
        registry.write_json(registry.session_path(self.cfg, "s3"), dict(reg, who="beta", aka=["alpha"]))  # renamed
        self.session(3, "beta", former=("alpha",))
        self.session(4, "beta")
        self.session(1, "Commander-A")
        self.plan("Commander-A", ("feat/a", "a", "alpha"), ("feat/b", "b", "beta"))
        items = self.group(self.build(use_gh=False), "Commander-A")["batch"]["items"]
        self.assertEqual([(i["branch"], i["milestone"]) for i in items], [("feat/a", 2), ("feat/b", 6)])

    def test_an_owner_that_deregistered_keeps_its_deliverable_though_another_now_has_its_name(self):
        self.register_as("beta", "s4", branch="feat/b", phase="done")
        self.session(4, "beta")
        self.session(1, "Commander-A")
        self.plan("Commander-A", ("feat/b", "b", "beta"))
        self.build(use_gh=False)  # the board remembers what s4 registered
        from admiral import registry
        os.remove(registry.session_path(self.cfg, "s4"))  # s4 deregisters
        self.register_as("beta", "s3", branch="feat/a", phase="review")  # another, renamed to beta
        self.session(3, "beta", former=("alpha",))
        item = self.group(self.build(use_gh=False), "Commander-A")["batch"]["items"][0]
        self.assertEqual(item["milestone"], 6)

    def test_a_registration_that_records_its_session_ends_with_that_session(self):
        self.register_as("old", "s9", branch="feat/a")  # s9 runs, outside the projects, under another name
        self.session(9, "renamed", cwd="/w/other")
        self.session(4, "keeper")
        self.assertFalse([h for h in self.build(use_gh=False)["hints"] if "ended: old" in h])
        self.register_as("gone", "s8", branch="feat/b")  # s8 ended; another session elsewhere took its name
        self.session(7, "gone", cwd="/w/other")
        self.assertTrue([h for h in self.build(use_gh=False)["hints"] if "ended: gone" in h])

    def test_a_registration_without_a_session_is_found_by_name(self):
        self.register("worker", branch="feat/a")
        self.session(3, "worker")
        row = next(x for x in self.build(use_gh=False)["unassigned"] if x["sessionId"] == "s3")
        self.assertEqual((row["registered"], row["branches"]), (True, ["feat/a"]))


class OnlyWhoShouldRegister(World):
    """Running but not registered is said of a session at work that ought to register: not of a commander, listed as
    one by its name, nor of one just opened that has had no message yet."""

    def fresh(self, pid, name):
        """A session opened a moment ago: no message yet, so no transcript, and its status unchanged since it began."""
        from admiral import sessions
        self.session(pid, name, since=NOW - 60, startedAt=(NOW - 60) * 1000)
        os.remove(sessions.transcript(self.cfg, "/w/app", f"s{pid}"))

    def test_a_commander_is_not_said_to_be_unregistered(self):
        self.session(1, "Commander-A")
        self.assertFalse([h for h in self.build(use_gh=False)["hints"] if "not registered: Commander-A" in h])

    def test_a_session_just_opened_is_neither_unregistered_nor_a_sign_transcripts_moved(self):
        self.session(1, "Commander-A")
        self.fresh(3, "worker")
        b = self.build(use_gh=False)
        self.assertFalse([h for h in b["hints"] if "not registered: worker" in h], b["hints"])
        self.assertFalse([h for h in b["health"] if "no transcript" in h], b["health"])

    def test_once_it_works_unregistered_it_is_said_so(self):
        self.session(3, "worker")
        self.assertIn("running but not registered: worker", self.build(use_gh=False)["hints"])

    def test_a_status_changed_half_a_minute_after_its_start_is_a_session_at_work(self):
        from admiral import sessions
        for after, flagged in ((29, False), (31, True)):
            with self.subTest(after=after):
                self.tearDown()
                self.setUp()
                self.session(3, "worker", since=NOW - 300 + after, startedAt=(NOW - 300) * 1000)
                os.remove(sessions.transcript(self.cfg, "/w/app", "s3"))
                hints = self.build(use_gh=False)["hints"]
                self.assertEqual("running but not registered: worker" in hints, flagged, hints)

    def test_running_a_command_or_waiting_is_being_at_work(self):
        from admiral import sessions
        for status in ("shell", "waiting"):
            with self.subTest(status=status):
                self.tearDown()
                self.setUp()
                self.session(3, "worker", status=status, since=NOW - 60, startedAt=(NOW - 60) * 1000)
                os.remove(sessions.transcript(self.cfg, "/w/app", "s3"))
                self.assertIn("running but not registered: worker", self.build(use_gh=False)["hints"])

    def test_times_that_do_not_read_as_numbers_are_taken_as_begun(self):
        from admiral import sessions
        for start, changed in (("soon", None), ("NaN", None), ("Infinity", None), (10 ** 400, None), (True, None),
                               (10 ** 400, int((NOW - 60) * 1000)), (-5, None)):
            with self.subTest(start=start, changed=changed):
                self.tearDown()
                self.setUp()
                extra = {"statusUpdatedAt": changed} if changed is not None else {}
                self.session(3, "worker", since=NOW - 60, startedAt=start, **extra)
                os.remove(sessions.transcript(self.cfg, "/w/app", "s3"))
                b = self.build(use_gh=False)
                self.assertIn("running but not registered: worker", b["hints"])
                self.assertTrue([h for h in b["health"] if "no transcript" in h])

    def test_a_conversation_resumed_under_another_name_has_begun_all_the_same(self):
        from admiral import sessions
        self.session(3, "Commander-old", since=NOW - 300, startedAt=(NOW - 3600) * 1000)
        self.session(4, "worker", sessionId="s3", since=NOW - 30, startedAt=(NOW - 30) * 1000)
        os.remove(sessions.transcript(self.cfg, "/w/app", "s3"))
        self.assertTrue([h for h in self.build(use_gh=False)["health"] if "no transcript" in h])

    def test_a_resumed_conversation_has_begun_whichever_process_shows(self):
        from admiral import sessions
        self.session(3, "worker", since=NOW - 300, startedAt=(NOW - 3600) * 1000)  # at work an hour ago
        self.session(4, "worker", sessionId="s3", since=NOW - 30, startedAt=(NOW - 30) * 1000)  # resumed just now
        os.remove(sessions.transcript(self.cfg, "/w/app", "s3"))
        b = self.build(use_gh=False)
        self.assertIn("running but not registered: worker", b["hints"])
        self.assertTrue([h for h in b["health"] if "no transcript" in h])

    def test_one_worker_with_a_transcript_shows_they_are_where_expected(self):
        from admiral import sessions
        self.session(3, "quiet", since=NOW - 60, startedAt=(NOW - 60) * 1000)  # nothing since it opened, yet a transcript
        self.session(4, "busy-one", status="busy", startedAt=(NOW - 3600) * 1000)
        os.remove(sessions.transcript(self.cfg, "/w/app", "s4"))
        self.assertFalse([h for h in self.build(use_gh=False)["health"] if "no transcript" in h])

    def test_a_session_at_work_with_no_transcript_still_tells_transcripts_moved(self):
        from admiral import sessions
        self.session(3, "worker", status="busy", since=NOW - 30, startedAt=(NOW - 3600) * 1000)
        os.remove(sessions.transcript(self.cfg, "/w/app", "s3"))
        self.assertTrue([h for h in self.build(use_gh=False)["health"] if "no transcript" in h])


class PutAway(World):
    """A registration whose session has ended, every branch merged on GitHub, its worktree gone and no lock held, is
    said nothing of: its work is over. Any of them missing, or any session file unread, the person decides."""

    def ended_with(self, branch="feat/a,feat/b", worktree="", states=("MERGED", "MERGED")):
        self.session(4, "keeper")  # keeps the board refreshing
        self.register("worker", branch=branch, worktree=worktree)
        self.prs = {b: pr(i + 1, st) for i, (b, st) in enumerate(zip(branch.split(","), states))}
        return self.build()

    def kept(self, b):
        from admiral import registry
        return [r["who"] for r in registry.registrations(self.cfg)]

    def test_a_session_ended_with_its_work_over_and_wrapped_up_is_said_nothing_of(self):
        b = self.ended_with(worktree=os.path.join(self.root, "gone"))
        self.assertFalse([h for h in b["hints"] if "worker" in h], b["hints"])
        self.assertEqual(self.kept(b), ["worker"])  # kept: a session that comes back still reads as finished

    def test_one_its_session_made_is_said_nothing_of_once_that_session_ended(self):
        from admiral import registry
        self.session(4, "keeper")
        self.register("worker", branch="feat/a")
        reg = registry.read_json(registry.reg_path(self.cfg, "worker"))
        os.remove(registry.reg_path(self.cfg, "worker"))
        registry.write_json(registry.session_path(self.cfg, "s9"), dict(reg, sessionId="s9"))
        self.prs = {"feat/a": pr(1, "MERGED")}
        self.assertFalse([h for h in self.build()["hints"] if "worker" in h])

    def test_a_lock_held_under_a_name_with_a_space_keeps_it(self):
        self.session(4, "keeper")
        self.register("worker two", branch="feat/a")
        self.prs = {"feat/a": pr(1, "MERGED")}
        self.lock("heavy", "worker two")
        self.assertTrue([h for h in self.build()["hints"] if "has ended: worker two" in h])

    def test_a_session_file_that_did_not_read_keeps_it(self):
        with open(os.path.join(self.root, "sessions", "77.json"), "w") as fh:
            fh.write("{ half written")
        b = self.ended_with(worktree=os.path.join(self.root, "gone"))
        self.assertTrue([h for h in b["hints"] if "may have ended: worker" in h], b["hints"])

    def test_a_session_file_missing_a_field_keeps_it(self):
        with open(os.path.join(self.root, "sessions", "77.json"), "w") as fh:
            json.dump({"sessionId": "s9", "name": "worker", "status": "busy", "cwd": "/w/app"}, fh)  # no pid
        b = self.ended_with(worktree=os.path.join(self.root, "gone"))
        self.assertTrue([h for h in b["hints"] if "may have ended: worker" in h], b["hints"])

    def test_a_worktree_with_a_comma_in_its_path_is_seen_whole(self):
        wt = os.path.join(self.root, "work,tree")
        os.makedirs(wt)
        b = self.ended_with(worktree=wt)
        self.assertTrue([h for h in b["hints"] if "has ended: worker" in h], b["hints"])

    def test_a_worktree_left_keeps_it(self):
        wt = self.root  # still there
        b = self.ended_with(worktree=wt)
        self.assertTrue([h for h in b["hints"] if "has ended: worker" in h])
        self.assertEqual(self.kept(b), ["worker"])

    def test_a_branch_not_merged_keeps_it(self):
        b = self.ended_with(states=("MERGED", "OPEN"))
        self.assertTrue([h for h in b["hints"] if "has ended: worker" in h], b["hints"])

    def test_a_session_with_no_name_keeps_them_all(self):
        with open(os.path.join(self.root, "sessions", "7.json"), "w") as fh:
            json.dump({"pid": 7, "sessionId": "s7", "status": "busy", "cwd": "/w/app", "procStart": START}, fh)
        b = self.ended_with()
        self.assertTrue([h for h in b["hints"] if "may have ended: worker" in h], b["hints"])

    def test_one_made_by_hand_for_a_running_session_known_by_another_registration_stays(self):
        self.register_as_session("task-name", "s9", branch="feat/new")
        self.session(9, "worker")  # runs; its own registration is under its task's name
        b = self.ended_with(branch="feat/a", states=("MERGED",))  # and worker, by hand, for its merged branch
        self.assertTrue([h for h in b["hints"] if "still registered: worker" in h], b["hints"])  # to wrap up, not hidden

    def register_as_session(self, who, sid, **kw):
        from admiral import registry
        self.register(who, **kw)
        reg = registry.read_json(registry.reg_path(self.cfg, who))
        os.remove(registry.reg_path(self.cfg, who))
        registry.write_json(registry.session_path(self.cfg, sid), dict(reg, sessionId=sid))

    def test_a_lock_still_held_keeps_it(self):
        self.lock("heavy", "worker")
        self.assertEqual(self.kept(self.ended_with()), ["worker"])

    def test_no_branch_keeps_it(self):
        self.assertEqual(self.kept(self.ended_with(branch="", states=())), ["worker"])

    def test_github_not_answering_keeps_it(self):
        self.gh_down = True
        b = self.ended_with()
        self.assertEqual(self.kept(b), ["worker"])
        self.assertEqual([(g["kind"], g["n"]) for g in b["tidy"] if g["kind"].startswith("gone")],
                         [("gone_unsure", 1)])  # not known to be merged or not: said as such

    def test_a_session_still_running_is_left_to_its_wrap_up(self):
        self.session(3, "worker")
        self.assertEqual(self.kept(self.ended_with()), ["worker"])


class ToTidy(World):
    """To tidy, grouped by kind: one line per kind saying what its hints are and what to do, every hint in one group."""

    def ended(self, name, branch, state, worktree=""):
        self.register(name, branch=branch, worktree=worktree)
        self.prs[branch] = pr(len(self.prs) + 1, state)

    def groups(self, b):
        return {g["kind"]: g for g in b["tidy"]}

    def test_many_of_one_kind_read_as_one_line_and_none_is_lost(self):
        self.session(4, "keeper")
        self.register("keeper")
        self.session(5, "loose")  # running, not registered
        self.transcript(5, (4, "keeper"))
        for i in range(3):
            self.ended(f"given-up-{i}", f"feat/open-{i}", "CLOSED")
        self.ended("not-cleared", "feat/done", "MERGED", worktree=self.root)  # merged, its worktree still there
        b = self.build()
        g = self.groups(b)
        self.assertEqual(g["gone_open"]["n"], 3)
        self.assertEqual(g["gone_open"]["items"], [f"registered but the session has ended: given-up-{i} "
                                                   f"(`admiral done --who \"given-up-{i}\"` once confirmed)"
                                                   for i in range(3)])
        self.assertIn("3 ended sessions whose PRs are not all merged (or have none): have one session sort them out",
                      g["gone_open"]["head"])
        self.assertIn("1 ended session whose PRs merged left a worktree or lock", g["gone_left"]["head"])
        self.assertIn("1 running session is not registered: each should register", g["unregistered"]["head"])
        self.assertEqual([x["kind"] for x in b["tidy"]][0], "gone_open")  # the largest first
        every = [h for x in b["tidy"] for h in x["items"]]
        self.assertEqual(sorted(every), sorted(b["hints"]))  # each hint in exactly one group
        md = board.markdown(b)
        self.assertIn(f"## To tidy ({len(b['hints'])})", md)
        self.assertIn("- " + g["gone_open"]["head"] + "\n  - registered but the session has ended: given-up-0", md)

    def test_merged_with_nothing_left_but_a_session_file_unread_is_its_own_kind(self):
        self.session(4, "keeper")
        self.register("keeper")
        with open(os.path.join(self.root, "sessions", "77.json"), "w") as fh:
            fh.write("{ half written")
        self.ended("maybe", "feat/a", "MERGED", worktree=os.path.join(self.root, "gone"))
        g = self.groups(self.build())
        self.assertEqual(list(g), ["gone_unsure"])
        self.assertIn("may have ended, but not everything read (a session file or GitHub)", g["gone_unsure"]["head"])

    def test_while_a_session_file_is_unread_no_ended_session_is_said_to_have_ended(self):
        self.session(4, "keeper")
        self.register("keeper")
        with open(os.path.join(self.root, "sessions", "77.json"), "w") as fh:
            fh.write("{ half written")  # it may be the file of either of them
        self.ended("open-pr", "feat/a", "OPEN")
        self.ended("left-tree", "feat/b", "MERGED", worktree=self.root)
        g = self.groups(self.build())
        self.assertEqual(list(g), ["gone_unsure"])
        self.assertEqual(g["gone_unsure"]["n"], 2)
        self.assertFalse([h for h in g["gone_unsure"]["items"] if "has ended" in h])  # not said where not known


class ToTidyInChinese(ToTidy):
    language = "zh"

    def test_many_of_one_kind_read_as_one_line_and_none_is_lost(self):
        self.session(4, "keeper")
        self.register("keeper")
        for i in range(2):
            self.ended(f"执行-{i}", f"feat/open-{i}", "CLOSED")
        g = self.groups(self.build())
        self.assertEqual(g["gone_open"]["head"], "2 个对话已结束，PR 没有全部合并（或没有 PR）：交给一个对话按收尾规则"
                                                 "（wrapup）整理，要你定的它分好类再给你")

    def test_merged_with_nothing_left_but_a_session_file_unread_is_its_own_kind(self):
        pass

    def test_while_a_session_file_is_unread_no_ended_session_is_said_to_have_ended(self):
        pass


class SeveralProjects(World):
    """[[projects]]: one board for several projects, each with its directories and repository."""

    def setUp(self):
        super().setUp()
        self.cfg = config.Config(config.merge(self.cfg.data, {"projects": [
            {"name": "Shop", "dirs": ["/w/app"], "repo_dir": "/w/app"},
            {"name": "Tool", "dirs": ["/w/tool"], "repo_dir": "/w/tool"}]}))
        self.asked = []

    def build(self, use_gh=True, now=NOW):
        def fetch(cfg, branches):
            self.asked.append((cfg.repo_dir, set(branches)))
            return {b: p for b, p in self.prs.items() if b in branches}
        return board.build(self.cfg, use_gh=use_gh, now=now,
                           starts=lambda pids: {p: (START, f"ttys{p:03d}") for p in pids}, fetch=fetch,
                           commits=lambda wt: None, fetch_mine=lambda cfg, now: {"open": [{"number": 1, "headRefName": "x"}], "mergedToday": []},
                           checked_out=lambda wt: "", worktrees=lambda cfg: {})

    def test_every_projects_sessions_are_on_one_board_saying_their_project(self):
        self.session(3, "shop-worker")
        self.session(5, "tool-worker", cwd="/w/tool", status="waiting")
        b = self.build(use_gh=False)
        self.assertEqual(b["count"], 2)
        self.assertEqual(sorted((x["name"], x["project"]) for x in b["unassigned"]),
                         [("shop-worker [Shop]", "Shop"), ("tool-worker [Tool]", "Tool")])
        self.assertEqual([x["name"] for x in b["waiting"]], ["tool-worker [Tool]"])
        self.assertIn("Tool: running but not registered: tool-worker", b["hints"])
        self.assertEqual([(g["project"], g["head"]) for g in b["tidy"]],
                         [(p, f"{p}: 1 running session is not registered: each should register (admiral register)")
                          for p in ("Shop", "Tool")])

    def test_each_project_asks_its_own_repository_for_its_own_branches(self):
        self.session(3, "shop-worker")
        self.session(5, "tool-worker", cwd="/w/tool")
        self.register("shop-worker", branch="feat/shop")
        self.register("tool-worker", branch="feat/tool")
        b = self.build()
        self.assertEqual(sorted((r, sorted(bs)) for r, bs in self.asked), [("/w/app", ["feat/shop"]), ("/w/tool", ["feat/tool"])])
        self.assertEqual(b["mine"], {"open": 2, "mergedToday": 0})  # the person's own PRs, in both repositories

    def test_a_registration_belongs_to_where_its_session_runs(self):
        self.session(5, "tool-worker", cwd="/w/tool")
        self.session(3, "shop-worker")
        self.register("tool-worker", branch="feat/tool")
        b = self.build(use_gh=False)
        x = next(x for x in b["unassigned"] if x["name"] == "tool-worker [Tool]")
        self.assertEqual((x["project"], x["registered"]), ("Tool", True))
        self.assertFalse([h for h in b["hints"] if "has ended" in h], b["hints"])

    def test_a_plan_belongs_to_its_commanders_project(self):
        self.session(8, "Commander-T", cwd="/w/tool")
        self.session(3, "shop-worker")
        self.plan("Commander-T", ("feat/t", "a tool deliverable", ""))
        b = self.build(use_gh=False)
        self.assertEqual([(g["lead"], g["project"], bool(g["leadRow"])) for g in b["groups"]],
                         [("Commander-T [Tool]", "Tool", True)])

    def test_the_markdown_board_says_each_ones_project(self):
        self.session(8, "Commander-T", cwd="/w/tool")
        self.session(3, "shop-worker")
        md = board.markdown(self.build(use_gh=False))
        self.assertIn("Commander-T [Tool]", md)
        self.assertIn("| shop-worker [Shop] |", md)

    def test_a_project_with_no_directories_has_no_sessions(self):
        self.cfg = config.Config(config.merge(self.cfg.data, {"projects": [
            {"name": "Shop", "dirs": ["/w/app"], "repo_dir": "/w/app"}, {"name": "Empty", "repo_dir": "/w/x"}]}))
        self.session(3, "shop-worker")
        b = self.build(use_gh=False)
        self.assertEqual([(x["name"], x["project"]) for x in b["unassigned"]], [("shop-worker [Shop]", "Shop")])

    def test_a_name_given_twice_is_told_apart_and_each_keeps_its_own_repository(self):
        self.cfg = config.Config(config.merge(self.cfg.data, {"projects": [
            {"name": "Same", "dirs": ["/w/app"], "repo_dir": "/w/app"},
            {"name": "Same", "dirs": ["/w/tool"], "repo_dir": "/w/tool"}]}))
        self.session(3, "a")
        self.session(5, "b", cwd="/w/tool")
        self.register("a", branch="feat/shared")
        self.register("b", branch="feat/shared")
        b = self.build()
        self.assertEqual(sorted(x["project"] for x in b["unassigned"]), ["Same", "Same (2)"])
        self.assertEqual(sorted(r for r, _ in self.asked), ["/w/app", "/w/tool"])

    def test_a_plan_goes_where_its_owner_works_when_its_commander_is_away(self):
        self.session(3, "shop-worker")
        self.session(5, "owner", cwd="/w/tool")  # not registered
        self.plan("Commander-T", ("feat/t", "a tool deliverable", "owner"))
        b = self.build()
        self.assertEqual([(g["lead"], g["project"]) for g in b["groups"]], [("Commander-T [Tool]", "Tool")])
        self.assertIn(("/w/tool", {"feat/t"}), [(r, bs) for r, bs in self.asked if "feat/t" in bs])

    def test_a_batch_whose_member_works_in_another_project_is_not_taken_for_an_old_one(self):
        self.written_at(NOW - 10 * 86400)
        self.session(3, "shop-worker")
        self.register("shop-owner", branch="feat/s", worktree="/w/app/wt")  # its session has exited
        self.plan("Commander-Old", ("feat/s", "a shop deliverable", "shop-owner"))  # Shop's, by its owner
        self.session(5, "mover", cwd="/w/tool")
        self.register("mover", lead="Commander-Old")  # its registration is Tool's, where it runs
        b = self.build(use_gh=False)
        self.assertIn("Commander-Old [Shop]", [g["lead"] for g in b["groups"]])
        self.assertFalse([h for h in b["hints"] if "has moved" in h], b["hints"])
        os.remove(os.path.join(self.root, "sessions", "5.json"))  # once it exits, the batch is an old one
        self.assertEqual(len([h for h in self.build(use_gh=False)["hints"] if "has moved" in h]), 1)

    def test_a_project_with_no_session_running_is_still_asked_while_the_board_is_read(self):
        self.session(3, "shop-worker")
        self.register("tool-worker", branch="feat/tool", worktree="/w/tool/wt")  # its session has exited
        self.build()
        self.assertIn("/w/tool", [r for r, _ in self.asked])

    def test_nested_directories_give_a_session_to_the_closer_project_only(self):
        self.cfg = config.Config(config.merge(self.cfg.data, {"projects": [
            {"name": "Parent", "dirs": ["/w"], "repo_dir": "/w/app"},
            {"name": "Child", "dirs": ["/w/tool"], "repo_dir": "/w/tool"}]}))
        self.session(5, "tool-worker", cwd="/w/tool", status="waiting")
        b = self.build(use_gh=False)
        self.assertEqual([(x["name"], x["project"]) for x in b["unassigned"]], [("tool-worker [Child]", "Child")])
        self.assertEqual(b["count"], 1)

    def test_a_current_name_wins_over_another_sessions_former_one(self):
        self.session(3, "Worker")
        self.session(5, "Renamed", cwd="/w/tool", former=("Worker",))
        self.register("Worker", branch="feat/shop")
        b = self.build()
        x = next(x for x in b["unassigned"] if x["sessionId"] == "s3")
        self.assertEqual((x["project"], x["registered"]), ("Shop", True))
        self.assertIn(("/w/app", {"feat/shop"}), self.asked)

    def test_two_sessions_of_one_name_in_two_projects_are_told_apart_everywhere(self):
        self.session(3, "same", status="waiting")
        self.session(5, "same", cwd="/w/tool", status="waiting")
        b = self.build(use_gh=False)
        self.assertEqual(sorted(x["name"] for x in b["waiting"]), ["same [Shop]", "same [Tool]"])
        md = board.markdown(b)
        self.assertIn("same [Shop]", md)
        self.assertIn("same [Tool]", md)

    def test_a_repository_that_is_not_there_stops_only_its_project(self):
        self.cfg = config.Config(config.merge(self.cfg.data, {"projects": [
            {"name": "Shop", "dirs": ["/w/app"], "repo_dir": self.root},
            {"name": "Gone", "dirs": ["/w/tool"], "repo_dir": "/no/such/dir"}]}))
        self.session(3, "shop-worker")
        self.session(5, "tool-worker", cwd="/w/tool")
        self.register("tool-worker", branch="feat/t")
        def fetch(cfg, branches):  # as the real query does: gh run in a directory that is not there
            if not os.path.isdir(cfg.repo_dir):
                raise FileNotFoundError(cfg.repo_dir)
            return {}
        b = board.build(self.cfg, now=NOW, starts=lambda pids: {p: (START, f"ttys{p:03d}") for p in pids},
                        fetch=fetch, commits=lambda wt: None, checked_out=lambda wt: "", worktrees=lambda cfg: {},
                        fetch_mine=lambda cfg, now: {"open": [], "mergedToday": []})
        self.assertEqual(b["count"], 2)
        self.assertTrue([h for h in b["health"] if h.startswith("Gone: ")], b["health"])

    def test_names_given_again_take_the_next_free_number(self):
        self.cfg = config.Config(config.merge(self.cfg.data, {"projects": [
            {"name": "A", "dirs": ["/w/a"]}, {"name": "A (3)", "dirs": ["/w/b"]}, {"name": "A", "dirs": ["/w/c"]},
            {"name": "A", "dirs": ["/w/d"]}]}))
        self.assertEqual([p["name"] for p in self.cfg.projects], ["A", "A (3)", "A (2)", "A (4)"])

    def test_a_deliverable_finds_its_owner_by_the_name_the_board_shows(self):
        self.session(1, "Commander-A")
        self.session(3, "worker")
        self.register("worker", lead="Commander-A")
        self.plan("Commander-A", ("feat/a", "a", "worker"))
        g = self.group(self.build(use_gh=False), "Commander-A [Shop]")
        self.assertEqual([it["owner"] for it in g["batch"]["items"]], [m["name"] for m in g["members"]])

    def test_a_plan_skips_an_owner_outside_every_project_for_one_inside(self):
        self.session(3, "shop-worker")
        self.session(6, "stray", cwd="/w/other")
        self.session(5, "owner", cwd="/w/tool")
        self.plan("Commander-Gone", ("feat/a", "a", "stray"), ("feat/b", "b", "owner"))
        b = self.build()
        self.assertEqual([(g["lead"], g["project"]) for g in b["groups"]], [("Commander-Gone [Tool]", "Tool")])

    def test_each_project_keeps_its_own_caches(self):
        self.session(3, "shop-worker")
        self.session(5, "tool-worker", cwd="/w/tool")
        self.build(use_gh=False)
        kept = os.listdir(os.path.join(self.root, "state", "projects"))
        self.assertEqual(sorted(k.split("_")[0] for k in kept), ["Shop", "Tool"])


class CurrentNamesFirst(World):
    """A name a session has now is that session's: another that once had it does not take its registration, nor a
    commander that once had it its members."""

    def test_a_registration_goes_to_the_session_with_that_name_now(self):
        self.session(3, "Worker")
        self.session(4, "Renamed", former=("Worker",))
        self.register("Worker", branch="feat/shop")
        b = self.build(use_gh=False)
        regd = {x["name"]: x["registered"] for x in b["unassigned"]}
        self.assertEqual(regd, {"Worker": True, "Renamed": False})

    def test_members_stay_with_the_commander_that_has_the_name_now(self):
        self.session(1, "Commander-A")
        self.session(2, "Commander-B", former=("Commander-A",))
        self.session(3, "worker")
        self.register("worker", lead="Commander-A")
        b = self.build(use_gh=False)
        self.assertEqual([m["name"] for m in self.group(b, "Commander-A")["members"]], ["worker"])
        self.assertEqual(self.group(b, "Commander-B")["members"], [])


class CurrentNamesFirstToo(World):
    def test_a_message_signed_with_a_name_goes_to_the_commander_that_has_it_now(self):
        self.session(1, "Commander-A")
        self.session(2, "Commander-B", former=("Commander-A",))
        self.session(3, "worker", status="busy")
        self.transcript(3, (99, "Commander-A"))  # from a process gone since, signed with the name
        b = self.build(use_gh=False)
        self.assertEqual([m["name"] for m in self.group(b, "Commander-A")["members"]], ["worker"])

    def test_a_session_elsewhere_with_the_name_now_keeps_it_from_one_that_had_it(self):
        self.session(9, "Worker", cwd="/w/other", status="busy")
        self.session(4, "Renamed", former=("Worker",))
        self.register("Worker", branch="feat/current")
        self.prs = {"feat/current": pr(1, "MERGED")}
        x = next(x for x in self.build()["unassigned"] if x["name"] == "Renamed")
        self.assertFalse(x["registered"])
        self.assertNotEqual(x["close"], "close")


class OutsideTheProjects(World):
    """Sessions outside the configured projects are not shown, but a name running there is never taken for one that
    ended, nor its batch for one with nobody running."""

    def test_a_registered_session_outside_the_projects_is_not_taken_for_ended(self):
        self.session(3, "worker")
        self.session(9, "helper", cwd="/w/other")  # registrations are shared: it may belong to another project
        self.register("helper")
        b = self.build(use_gh=False)
        self.assertEqual([x["name"] for x in b["unassigned"]], ["worker"])
        self.assertFalse([h for h in b["hints"] if "has ended" in h], b["hints"])

    def test_a_planned_owner_running_outside_the_projects_keeps_its_batch_on_the_board(self):
        self.session(3, "worker")  # keeps the board refreshing
        self.session(9, "owner", cwd="/w/other")
        self.plan("Commander-A", ("feat/a", "merged one", "owner"))
        self.prs = {"feat/a": pr(1, "MERGED")}
        b = self.build()
        self.assertEqual([g["lead"] for g in b["groups"]], ["Commander-A"])  # its owner still runs: not over
        self.assertFalse([h for h in b["hints"] if "all merged" in h], b["hints"])

    def batch_over_but_for(self, *outside):
        """A batch whose one deliverable merged and whose owner is gone, with `outside` running outside the projects."""
        self.session(3, "keeper")  # keeps the board refreshing
        self.plan("Commander-A", ("feat/a", "merged one", "gone-owner"))
        self.prs = {"feat/a": pr(1, "MERGED")}
        for pid, name in outside:
            self.session(pid, name, cwd="/w/other")
        return self.build()

    def test_a_commander_running_outside_the_projects_keeps_its_batch_on_the_board(self):
        b = self.batch_over_but_for((8, "Commander-A"))
        self.assertEqual([g["lead"] for g in b["groups"]], ["Commander-A"])
        self.assertFalse([h for h in b["hints"] if "all merged" in h], b["hints"])

    def test_a_member_running_outside_the_projects_keeps_its_batch_on_the_board(self):
        self.register("helper", lead="Commander-A")
        b = self.batch_over_but_for((9, "helper"))
        self.assertEqual([g["lead"] for g in b["groups"]], ["Commander-A"])

    def test_sessions_outside_the_projects_stay_out(self):
        self.session(1, "Commander-A")
        self.session(9, "elsewhere", cwd="/w/other")
        self.session(8, "Commander-Other", cwd="/w/other")  # another project's commander, named only there
        self.session(6, None, cwd="/w/other")  # no name: tied by none
        self.session(7, "other-worker", cwd="/w/other")
        self.register("other-worker", lead="Commander-Other")
        self.assertEqual(self.build(use_gh=False)["count"], 1)


class Progress(World):
    def test_a_plan_counts_every_deliverable_including_closed_sessions(self):
        self.session(1, "Commander-A")
        self.session(3, "worker")
        self.register("worker", branch="feat/b", lead="Commander-A")
        self.plan("Commander-A", ("feat/a", "merged one", "a closed session"), ("feat/b", "in CI", "worker"),
                  ("feat/c", "not started", ""))
        self.prs = {"feat/a": pr(1, "MERGED"), "feat/b": pr(2, "OPEN")}
        s = self.group(self.build(), "Commander-A")["summary"]
        self.assertEqual(s["milestones"], [1, 0, 0, 0, 0, 1, 1])
        self.assertEqual(s["dist"], [1, 0, 0, 0, 1, 1])  # as a sidebar from before reads it
        self.assertEqual((s["pct"], s["items"], s["itemsDone"]), (60, 3, 1))

    def test_without_a_plan_registered_members_are_averaged(self):
        self.session(1, "Commander-A")
        for pid, name in ((3, "one"), (4, "two"), (5, "three")):
            self.session(pid, name)
            self.transcript(pid, (1, "Commander-A"))
        self.register("one", phase="review")
        self.register("two", branch="feat/x")
        self.prs = {"feat/x": pr(7, "OPEN")}
        s = self.group(self.build(), "Commander-A")["summary"]
        self.assertEqual((s["total"], s["pct"]), (3, 65))

    def test_the_playbook_reminder_follows_the_config(self):
        self.assertIs(self.build(use_gh=False)["playbookReminder"], True)  # on unless turned off
        self.cfg.playbook_remind = False
        self.assertIs(self.build(use_gh=False)["playbookReminder"], False)

    def test_the_delivery_check_shows_between_accept_and_ci(self):
        self.session(1, "Commander-A")
        self.session(3, "worker")
        self.register("worker", branch="feat/a", lead="Commander-A", phase="checking")
        self.plan("Commander-A", ("feat/a", "the deliverable", "worker"))
        b = self.build(use_gh=False)
        g = self.group(b, "Commander-A")
        self.assertEqual((g["members"][0]["milestone"], g["batch"]["items"][0]["milestone"], g["summary"]["pct"]), (4, 4, 75))
        self.assertEqual(g["summary"]["milestones"], [0, 0, 0, 0, 1, 0, 0])
        # a sidebar from before reads stage and dist on its own scale, check counted as accept: never past its five
        self.assertEqual((g["members"][0]["stage"], g["batch"]["items"][0]["stage"], g["summary"]["dist"]),
                         (3, 3, [0, 0, 0, 1, 0, 0]))

    def test_the_summaries_count_seven_milestones_and_the_old_fields_agree_with_their_words(self):
        for lang, want in (("en", "merged 1 · reported done 1 · CI 1 · check 1 · accept 1"),
                           ("zh", "合并 1 · 已报告完成 1 · CI 1 · 检查 1 · 验收 1")):
            self.cfg.language = lang
            self.session(1, "Commander-A")
            for pid, (name, branch, phase) in enumerate((("m", "feat/m", "done"), ("r", "", "done"),
                                                           ("c", "feat/c", "working"), ("k", "feat/k", "checking"),
                                                           ("a", "feat/a", "accepting")), start=3):
                self.session(pid, name)
                self.transcript(pid, (1, "Commander-A"))
                self.register(name, branch=branch, lead="Commander-A", phase=phase)
            self.prs = {"feat/m": pr(1, "MERGED"), "feat/c": pr(2, "OPEN")}
            b = json.loads(json.dumps(self.build()))
            md = board.markdown(b)
            self.assertEqual(md.count(want), 2, (lang, md))  # the board's total and the commander's line
            g = self.group(b, "Commander-A")
            old = {x["name"]: b["words"]["stages"][x["stage"]] for x in g["members"]}  # as a status line from before
            new = {x["name"]: b["words"]["milestones"][x["milestone"]] for x in g["members"]}
            self.assertEqual([old[n] for n in "mckar"], [b["words"]["stages"][i] for i in (5, 4, 3, 3, 5)])
            self.assertEqual([new[n] for n in "mcka"], [b["words"]["milestones"][i] for i in (6, 5, 4, 3)])
            self.tearDown()
            self.setUp()

    def test_a_snapshot_stays_on_the_old_scale_for_a_sidebar_from_before(self):
        self.session(1, "Commander-A")
        for pid, (name, branch, phase) in enumerate((("one", "feat/a", "checking"), ("two", "feat/b", "done"),
                                                       ("three", "feat/c", "working")), start=3):
            self.session(pid, name)
            self.register(name, branch=branch, lead="Commander-A", phase=phase)
        self.prs = {"feat/b": pr(1, "MERGED"), "feat/c": pr(2, "OPEN")}
        self.plan("Commander-A", ("feat/a", "a", "one"), ("feat/b", "b", "two"), ("feat/c", "c", "three"))
        b = json.loads(json.dumps(self.build()))
        g = self.group(b, "Commander-A")
        for x in g["members"] + g["batch"]["items"]:  # what it draws: '▱'.repeat(5 - stage), stage === 4 for CI
            self.assertGreaterEqual(5 - x["stage"], 0, x)
        self.assertEqual(sorted(x["stage"] for x in g["batch"]["items"]), [3, 4, 5])
        self.assertEqual((len(b["dist"]), len(g["summary"]["dist"])), (6, 6))
        md = board.markdown(b)
        self.assertIn("| check · delivery check |", md)
        self.assertIn("accept 70%, check 75%, CI 80%", md)

    def test_check_is_worth_what_the_config_says_or_halfway_from_accept_to_ci(self):
        def weights(progress):
            path = os.path.join(self.root, "config.toml")
            with open(path, "w") as fh:
                fh.write("[progress]\n" + "".join(f"{k} = {v}\n" for k, v in progress.items()))
            return config.load(path).weights
        self.assertEqual(config.load(os.path.join(self.root, "none.toml")).weights, [0, 25, 50, 70, 75, 80, 100])
        self.assertEqual(weights({"check": 72}), [0, 25, 50, 70, 72, 80, 100])
        # written before check had a milestone: still rising at every step
        for given, want in (({"accept": 75}, [0, 25, 50, 75, 77.5, 80, 100]),
                            ({"accept": 60, "ci": 90}, [0, 25, 50, 60, 75, 90, 100]),
                            ({"develop": 10, "review": 30, "accept": 79, "ci": 80, "merged": 100},
                             [0, 10, 30, 79, 79.5, 80, 100])):
            got = weights(given)
            self.assertEqual(got, want, given)
            self.assertEqual(got, sorted(set(got)), given)

    def test_weights_come_from_the_config(self):
        self.cfg.weights = [0, 10, 20, 30, 35, 40, 100]
        self.session(3, "worker")
        self.register("worker", phase="review")
        self.assertEqual(self.build(use_gh=False)["pct"], 20)

    def test_a_failing_check_is_named_without_the_summary_job(self):
        from admiral import github
        checks = [("summary", "FAILURE"), ("tests (1)", "FAILURE")]
        self.assertEqual(github.ci(pr(1, "OPEN", checks=checks), ("summary",)), ("tests (1)", "fail"))
        self.assertEqual(github.ci(pr(1, "OPEN", checks=checks)), ("summary, tests (1)", "fail"))  # none configured
        self.assertEqual(github.ci(pr(1, "OPEN", checks=checks[:1]), ("summary",)), ("summary", "fail"))  # alone: named


class Linking(World):
    def test_every_registered_branch_and_the_worktree_branch_count(self):
        self.session(3, "worker")
        self.register("worker", branch="feat/a, feat/b", worktree="/w/wt/a")
        self.checked_out = {"/w/wt/a": "feat/c"}  # moved on without re-registering
        self.prs = {"feat/a": pr(1, "MERGED"), "feat/b": pr(2, "OPEN"), "feat/c": pr(3, "OPEN")}
        x = self.build()["unassigned"][0]
        self.assertEqual(sorted(x["prStates"]), [1, 2, 3])
        self.assertEqual(x["pr"]["number"], 3)

    def test_pr_counts_follow_github_not_sessions(self):
        self.session(1, "Commander-A")
        for pid, name in ((3, "one"), (4, "two"), (5, "three")):
            self.session(pid, name)
            self.transcript(pid, (1, "Commander-A"))
        self.register("one", branch="feat/a")
        self.register("two", branch="feat/b")
        self.register("three")
        self.prs = {"feat/a": pr(1, "OPEN"), "feat/b": pr(2, "MERGED")}
        b = self.build()
        s = self.group(b, "Commander-A")["summary"]
        self.assertEqual((s["prsMerged"], s["prs"], b["prsMerged"], b["prs"]), (1, 2, 1, 2))

    def test_my_open_prs_no_session_owns_are_listed(self):
        self.session(3, "worker")
        self.register("worker", branch="feat/a")
        self.prs = {"feat/a": pr(1, "OPEN")}
        self.mine = {"open": [{"number": 1, "headRefName": "feat/a"}, {"number": 9, "headRefName": "feat/z"}],
                     "mergedToday": [{"number": 5, "headRefName": "feat/y"}]}
        self.checked_out = {"/w/wt/z": "feat/z"}
        b = self.build()
        self.assertEqual(b["mine"], {"open": 2, "mergedToday": 1})
        self.assertTrue(any("PR #9 (feat/z) belongs to no session, checked out in /w/wt/z" in h for h in b["hints"]))
        self.assertFalse(any("PR #1 " in h for h in b["hints"]))

    def work(self, pid, *calls, cut=""):
        """calls: (tool, argument): edits and commands, stored as Claude Code stores a tool call; `cut` is a line
        still being written."""
        from admiral import sessions
        with open(sessions.transcript(self.cfg, "/w/app", f"s{pid}"), "a", encoding="utf-8") as fh:
            for tool, arg in calls:
                key = sessions.WORK_TOOLS[tool]
                fh.write(json.dumps({"type": "assistant", "message": {"content": [
                    {"type": "tool_use", "id": "t", "name": tool, "input": {key: arg}}]}}) + "\n")
            fh.write(cut)

    def moved(self):
        """worker registered feat/a in /w/wt/a, then went on to feat/b in /w/wt/b without re-registering."""
        self.session(3, "worker")
        self.register("worker", branch="feat/a", worktree="/w/wt/a")
        self.checked_out = {"/w/wt/a": "feat/a", "/w/wt/b": "feat/b", "/w/wt/b-old": "feat/old"}
        self.prs = {"feat/b": pr(9, "OPEN")}
        self.mine = {"open": [{"number": 9, "headRefName": "feat/b"}], "mergedToday": []}

    def test_a_session_that_moved_worktrees_is_found_by_its_work(self):
        self.moved()
        self.work(3, ("Edit", "/w/wt/b/app.py"), ("Bash", "cd /w/wt/b && git push"), ("Write", "/w/wt/b/x.py"),
                  ("Bash", "ls /w/wt/b-old"))
        self.session(4, "other")
        self.work(4, ("Bash", "git -C /w/wt/b log"))
        b = self.build()
        x = next(x for x in b["unassigned"] if x["name"] == "worker")
        self.assertEqual((x["pr"]["number"], x["guessedBranches"], x["milestone"]), (9, ["feat/b"], 5))
        self.assertTrue(any("PR #9 (feat/b) is counted for worker" in h for h in b["hints"]))
        self.assertFalse(any("belongs to no session" in h for h in b["hints"]))
        self.assertIn("add the branch to its registration", {g["kind"]: g for g in b["tidy"]}["guessed"]["head"])

    def test_a_branch_taken_by_work_still_counts_for_the_batch_after_its_pr_merges(self):
        self.moved()
        self.session(1, "Commander-A")
        self.transcript(3, (1, "Commander-A"))
        self.work(3, *[("Edit", "/w/wt/b/app.py")] * 3)
        self.build()
        self.prs = {"feat/b": pr(9, "MERGED")}
        self.mine = {"open": [], "mergedToday": [{"number": 9, "headRefName": "feat/b"}]}
        b = self.build()
        x, s = self.group(b, "Commander-A")["members"][0], self.group(b, "Commander-A")["summary"]
        self.assertEqual((s["prsMerged"], s["prs"]), (1, 1))
        # but it does not make the session look finished: it may have gone on to other work
        self.assertEqual((x["pr"], x["milestone"], x["done"]), (None, 1, False))
        self.assertFalse(any("PR #9" in h for h in b["hints"]))

    def push(self, pid, *branches, remote="git@example.com:o/app.git"):
        """A Bash call whose result is `git push` output updating these branches."""
        from admiral import sessions
        refs = "".join(f" * [new branch]      {b} -> {b}\n" if i % 2 == 0 else f"   1a2b3c4d..5e6f7a8b  {b} -> {b}\n"
                       for i, b in enumerate(branches))
        with open(sessions.transcript(self.cfg, "/w/app", f"s{pid}"), "a", encoding="utf-8") as fh:
            fh.write(json.dumps({"type": "user", "message": {"content": [
                {"type": "tool_result", "tool_use_id": "t", "content": f"Enumerating objects: 5\nTo {remote}\n{refs}"
                 f"branch '{branches[0]}' set up to track 'origin/{branches[0]}'.\n"}]}}) + "\n")

    def test_a_pushed_branch_belongs_to_the_session_that_pushed_it(self):
        self.session(3, "worker")
        self.register("worker", branch="feat/a")
        self.push(3, "feat/b", "feat/c")
        self.prs = {"feat/b": pr(9, "OPEN"), "feat/c": pr(10, "MERGED")}  # feat/c merged long ago: not taken
        self.mine = {"open": [{"number": 9, "headRefName": "feat/b"}], "mergedToday": []}
        b = self.build()
        x = b["unassigned"][0]
        self.assertEqual((x["guessedBranches"], x["pr"]["number"]), (["feat/b"], 9))
        self.assertFalse(any("belongs to no session" in h for h in b["hints"]))

    def test_a_cache_from_an_older_version_is_read_again(self):
        from admiral import registry, sessions
        self.session(3, "worker")
        self.register("worker", branch="feat/a")
        self.push(3, "feat/b")
        size = os.path.getsize(sessions.transcript(self.cfg, "/w/app", "s3"))
        registry.write_json(self.cfg.sub("work-cache.json"), {"s3": {"offset": size, "counts": {}}})  # read, by v1
        self.prs = {"feat/b": pr(9, "OPEN")}
        self.assertEqual(self.build()["unassigned"][0]["guessedBranches"], ["feat/b"])

    def test_a_branch_two_sessions_pushed_falls_back_to_the_work(self):
        self.moved()
        self.push(3, "feat/b")
        self.session(4, "acceptance")
        self.push(4, "feat/b")
        self.work(3, *[("Edit", "/w/wt/b/app.py")] * 3)
        b = self.build()
        self.assertEqual({x["name"]: x["guessedBranches"] for x in b["unassigned"]},
                         {"worker": ["feat/b"], "acceptance": []})

    def test_a_branch_a_commander_pushed_counts_for_its_batch(self):
        self.session(1, "Commander-A")
        self.session(3, "worker")
        self.transcript(3, (1, "Commander-A"))
        self.register("worker", branch="feat/a")
        self.push(1, "feat/a", "feat/b", "feat/c")
        self.prs = {"feat/a": pr(1, "OPEN"), "feat/b": pr(2, "OPEN"), "feat/c": pr(3, "MERGED")}
        self.mine = {"open": [{"number": 1, "headRefName": "feat/a"}, {"number": 2, "headRefName": "feat/b"}],
                     "mergedToday": []}
        b = self.build()
        g = self.group(b, "Commander-A")
        # feat/a stays the worker's; feat/b counts for the batch; feat/c merged before it was ever seen open
        self.assertEqual((g["summary"]["prs"], g["leadRow"]["guessedBranches"], g["leadRow"]["pr"]), (2, ["feat/b"], None))
        self.assertTrue(any("PR #2 (feat/b) was pushed by Commander-A" in h for h in b["hints"]))
        self.assertFalse(any("belongs to no session" in h for h in b["hints"]))
        self.assertEqual([g["kind"] for g in b["tidy"]], ["lead_pushed"])  # its step is the plan, not a registration
        self.assertIn("admiral plan add", b["tidy"][0]["head"])
        self.prs["feat/b"] = pr(2, "MERGED")
        s = self.group(self.build(), "Commander-A")["summary"]
        self.assertEqual((s["prsMerged"], s["prs"]), (1, 2))

    def test_a_commanders_push_does_not_outrank_its_members_work(self):
        self.moved()
        self.session(1, "Commander-A")
        self.push(1, "feat/b")
        self.work(3, *[("Edit", "/w/wt/b/app.py")] * 3)
        b = self.build()
        self.assertEqual(b["unassigned"][0]["guessedBranches"], ["feat/b"])

    def test_text_that_only_looks_like_a_push_is_ignored(self):
        from admiral import sessions
        two = {"s3": {"pushed": ["feat/b"], "counts": {}}, "s4": {"pushed": ["feat/a", "feat/b"], "counts": {}}}
        self.assertEqual((sessions.pushed_by(two, "feat/b"), sessions.pushed_by(two, "feat/a")), (None, "s4"))
        self.assertEqual(sessions.pushed("To run it:\n * [new branch] feat/x -> feat/x\n"), [])
        self.assertEqual(sessions.pushed("From github.com:o/app\n * [new branch]  feat/x -> origin/feat/x\n"), [])
        self.assertEqual(sessions.pushed("To github-alias:o/app.git\n ! [rejected]  feat/x -> feat/x (fetch first)\n"), [])
        self.assertEqual(sessions.pushed("To github-alias:o/app.git\n + 1a2b3c4...5e6f7a8 feat/x -> feat/x (forced update)\n"
                                         "   1a2b3c4..5e6f7a8  HEAD -> refs/heads/feat/y\n"), ["feat/x", "feat/y"])

    def test_unclear_work_attaches_nothing(self):
        self.moved()
        self.work(3, *[("Bash", "cd /w/wt/b")] * 3)
        self.session(4, "other")
        self.work(4, *[("Bash", "cd /w/wt/b")] * 2)
        b = self.build()
        self.assertEqual([x["guessedBranches"] for x in b["unassigned"]], [[], []])
        self.assertTrue(any("PR #9 (feat/b) belongs to no session" in h for h in b["hints"]))

    def test_a_merged_branch_is_never_attached(self):
        self.moved()
        self.prs = {"feat/b": pr(9, "MERGED")}
        self.work(3, *[("Edit", "/w/wt/b/app.py")] * 5)
        x = self.build()["unassigned"][0]
        self.assertEqual((x["pr"], x["guessedBranches"], x["milestone"], x["done"]), (None, [], 1, False))

    def test_a_commanders_work_does_not_count(self):
        self.moved()
        self.session(1, "Commander-A")
        self.work(1, *[("Bash", "git -C /w/wt/b push")] * 5)
        b = self.build()
        self.assertEqual([x["guessedBranches"] for g in b["groups"] for x in [g["leadRow"]] + g["members"]]
                         + [x["guessedBranches"] for x in b["unassigned"]], [[], []])
        self.assertTrue(any("PR #9 (feat/b) belongs to no session" in h for h in b["hints"]))

    def test_a_worktree_inside_another_is_told_apart(self):
        self.moved()
        self.checked_out = {"/w/app": "main", "/w/app/.claude/worktrees/b": "feat/b"}
        self.work(3, *[("Edit", "/w/app/.claude/worktrees/b/app.py")] * 3)
        self.assertEqual(self.build()["unassigned"][0]["guessedBranches"], ["feat/b"])

    def test_the_work_scan_reads_only_new_whole_lines(self):
        self.moved()
        self.work(3, ("Edit", "/w/wt/b/a.py"), ("Edit", "/w/wt/b/b.py"), cut='{"type": "assistant", "mess')
        self.assertEqual(self.build()["unassigned"][0]["guessedBranches"], [])  # two whole actions: not yet
        from admiral import sessions
        with open(sessions.transcript(self.cfg, "/w/app", "s3"), "a", encoding="utf-8") as fh:
            fh.write('age": {"content": [{"type": "tool_use", "name": "Edit", "input": {"file_path": "/w/wt/b/c.py"}}]}}\n')
        self.assertEqual(self.build()["unassigned"][0]["guessedBranches"], ["feat/b"])


class Waiting(World):
    def say(self, pid, *entries):
        from admiral import sessions
        path = sessions.transcript(self.cfg, "/w/app", f"s{pid}")
        with open(path, "a", encoding="utf-8") as fh:
            for kind, text in entries:
                if kind == "user":
                    d = {"type": "user", "message": {"role": "user", "content": text}}
                else:
                    blocks = [{"type": "text", "text": text}]
                    if kind == "assistant-tool":
                        blocks.append({"type": "tool_use", "id": "t1", "name": "Bash", "input": {}})
                    d = {"type": "assistant", "message": {"role": "assistant", "content": blocks}}
                fh.write(json.dumps(d, ensure_ascii=False) + "\n")
                fh.write(json.dumps({"type": "file-history-snapshot"}) + "\n")

    def waiting(self, b):
        return {x["name"]: x["waitKind"] for x in b["waiting"]}

    def test_a_turn_that_ended_asking_the_person_is_maybe_waiting(self):
        self.session(3, "acceptance")
        self.say(3, ("user", "run it"), ("assistant", "The migration has not run yet. Do you want me to go ahead?"))
        b = self.build(use_gh=False)
        self.assertEqual(self.waiting(b), {"acceptance": "maybe"})
        self.assertIn("go ahead?", b["waiting"][0]["waitingFor"])

    def test_a_long_ask_is_cut_at_a_word(self):
        from admiral import sessions
        long = "The new scorer ranks 3 of the 20 sample queries worse than the old one on the checkout page. " \
               "Do you want me to switch to it anyway, or keep both behind a flag?"
        cut = sessions.tail(long)
        self.assertTrue(cut.startswith("…") and cut.endswith("behind a flag?"))
        self.assertIn(" " + cut[1:].split(" ")[0] + " ", " " + long + " ")  # it starts on a whole word
        self.assertLessEqual(len(cut), 101)
        self.assertEqual(sessions.tail("Short question?"), "Short question?")
        self.assertEqual(sessions.tail("确" * 150)[:2], "…确")

    def test_chinese_asks_are_recognised(self):
        self.session(3, "验收")
        self.say(3, ("assistant", "部署还没开始，需要你在这里同意一下。"))
        self.assertEqual(self.waiting(self.build(use_gh=False)), {"验收": "maybe"})

    def test_a_report_the_person_answered_or_a_running_tool_is_not_waiting(self):
        for pid in (3, 4, 5):
            self.session(pid, f"s-{pid}")
        self.say(3, ("assistant", "Pushed; CI is green."))
        self.say(4, ("assistant", "Shall I continue?"), ("user", "yes"))
        self.say(5, ("assistant-tool", "Do you want tests first?"))
        self.assertEqual(self.waiting(self.build(use_gh=False)), {})

    def test_an_old_ask_or_a_working_session_is_not_offered(self):
        self.session(3, "old", since=NOW - 13 * 3600)
        self.session(4, "busy", status="busy")
        self.say(3, ("assistant", "Shall I continue?"))
        self.say(4, ("assistant", "Shall I continue?"))
        self.assertEqual(self.waiting(self.build(use_gh=False)), {})

    def test_a_reported_wait_shows_its_note_and_a_blocked_one_shows_too(self):
        self.session(3, "one")
        self.session(4, "two", status="waiting", waitingFor="input needed")
        self.register("one", phase="needs_you", note="approve the real-data run")
        b = self.build(use_gh=False)
        self.assertEqual(self.waiting(b), {"one": "reported", "two": "blocked"})
        self.assertEqual(next(x["waitingFor"] for x in b["waiting"] if x["name"] == "one"), "approve the real-data run")


class Closing(World):
    def verdicts(self, b):
        return {x["name"]: k for k, xs in b["closable"].items() for x in xs}

    def test_merged_and_wrapped_up_can_close(self):
        self.session(3, "worker")
        self.register("worker", branch="feat/a", worktree="/w/wt/a")
        self.prs = {"feat/a": pr(1, "MERGED")}
        self.commits = {"/w/wt/a": "gone"}
        self.assertEqual(self.verdicts(self.build()).get("worker"), "close")

    def deregister(self, who):
        from admiral import registry
        registry.done(self.cfg, who)

    def test_a_session_that_wrapped_up_and_deregistered_can_close_and_counts_as_merged(self):
        self.session(1, "Commander-A")
        self.session(3, "worker")
        self.transcript(3, (1, "Commander-A"))
        self.register("worker", branch="feat/a", worktree="/w/wt/a", lead="Commander-A")
        self.prs = {"feat/a": pr(1, "OPEN")}
        self.build()
        self.prs = {"feat/a": pr(1, "MERGED")}
        self.commits = {"/w/wt/a": "gone"}
        self.deregister("worker")
        b = self.build()
        v = self.verdicts(b)
        self.assertEqual((v.get("worker"), v.get("Commander-A")), ("close", "close"))
        self.assertEqual(self.group(b, "Commander-A")["summary"]["pct"], 100)
        self.assertFalse(any("worker" in h for h in b["hints"]))

    def test_a_deregistered_session_whose_worktree_remains_must_wrap_up_and_holds_its_commander(self):
        self.session(1, "Commander-A")
        self.session(3, "worker")
        self.transcript(3, (1, "Commander-A"))
        self.register("worker", branch="feat/a", worktree="/w/wt/a", lead="Commander-A")
        self.prs = {"feat/a": pr(1, "MERGED")}
        self.commits = {"/w/wt/a": NOW - 60}
        self.build()
        self.deregister("worker")
        v = self.verdicts(self.build())
        self.assertEqual(v.get("worker"), "wrapup")
        self.assertNotIn("Commander-A", v)

    def test_a_deregistered_session_that_did_not_finish_is_not_counted_done(self):
        self.session(3, "worker")
        self.register("worker", branch="feat/a")
        self.prs = {"feat/a": pr(1, "OPEN")}
        self.build()
        self.deregister("worker")
        b = self.build()
        self.assertEqual(b["unassigned"][0]["milestone"], 0)
        self.assertIsNone(self.verdicts(b).get("worker"))

    def test_merged_with_its_worktree_or_a_lock_left_must_wrap_up(self):
        self.session(3, "worker")
        self.register("worker", branch="feat/a", worktree="/w/wt/a")
        self.prs = {"feat/a": pr(1, "MERGED")}
        self.commits = {"/w/wt/a": NOW - 100}
        self.lock("port-8100", "worker acceptance service")
        b = self.build()
        self.assertEqual(self.verdicts(b).get("worker"), "wrapup")
        why = next(x["why"] for x in b["closable"]["wrapup"] if x["name"] == "worker")
        self.assertIn("worktree not deleted", why)
        self.assertIn("holds 1 lock", why)

    def test_working_waiting_or_an_open_pr_keeps_it(self):
        self.session(3, "one", status="busy")
        self.session(4, "two", status="waiting")
        self.session(5, "three")
        self.register("three", branch="feat/c")
        self.prs = {"feat/c": pr(3, "OPEN")}
        self.assertEqual(self.verdicts(self.build()), {})

    def test_a_commander_without_members_is_for_the_person_to_confirm(self):
        self.session(1, "Commander-A")
        self.session(2, "Commander-B")
        self.register("Commander-B", phase="done")
        v = self.verdicts(self.build(use_gh=False))
        self.assertEqual((v.get("Commander-A"), v.get("Commander-B")), ("confirm", "close"))

    def test_a_commander_closes_by_the_steps_the_wrapup_skill_gives(self):
        from admiral import registry
        self.session(1, "Commander-A")
        self.register("Commander-A")
        self.plan("Commander-A", ("feat/a", "first", "worker"))
        self.prs = {"feat/a": pr(1, "MERGED")}  # its member has closed; the plan is all merged
        b = self.build()
        self.assertEqual(self.verdicts(b)["Commander-A"], "wrapup")
        self.assertIn("close the plan and report done", next(c["why"] for c in b["closable"]["wrapup"]))
        registry.plan_close(self.cfg, "Commander-A")
        self.assertEqual(self.verdicts(self.build())["Commander-A"], "confirm")  # the plan closed, done not reported
        registry.set_phase(self.cfg, "Commander-A", "done")
        self.assertEqual(self.verdicts(self.build())["Commander-A"], "close")

    def test_an_old_unregistered_idle_session_is_for_the_person_to_confirm(self):
        self.session(3, "scratch", since=NOW - 30 * 3600)
        self.session(4, "fresh", since=NOW - 600)
        v = self.verdicts(self.build(use_gh=False))
        self.assertEqual((v.get("scratch"), v.get("fresh")), ("confirm", None))

    def test_a_closed_unmerged_pr_is_for_the_person_to_confirm(self):
        self.session(3, "worker")
        self.register("worker", branch="feat/a")
        self.prs = {"feat/a": pr(1, "CLOSED")}
        self.assertEqual(self.verdicts(self.build()).get("worker"), "confirm")


class Evidence(World):
    """Merged is what GitHub says. A session's own word that it is done shows as reported done: it ends the session's
    progress only where no PR speaks for it, never counts as a merge, and never alone makes a session closable."""

    def verdicts(self, b):
        return {x["name"]: k for k, xs in b["closable"].items() for x in xs}

    def why(self, b, name):
        return next(x["why"] for xs in b["closable"].values() for x in xs if x["name"] == name)

    def batch(self, phase, pr_=None):
        """A commander whose plan has one deliverable, feat/a, owned by a live, registered worker."""
        self.session(1, "Commander-A")
        self.session(3, "worker")
        self.register("worker", branch="feat/a", lead="Commander-A", phase=phase)
        self.plan("Commander-A", ("feat/a", "the deliverable", "worker"))
        if pr_:
            self.prs = {"feat/a": pr_}
        b = self.build()
        g = self.group(b, "Commander-A")
        return b, g, next(x for x in g["members"] if x["name"] == "worker")

    def test_a_draft_pr_leaves_the_session_where_its_phase_says(self):
        draft = dict(pr(1, "OPEN"), isDraft=True)
        b, g, x = self.batch("working", draft)
        self.assertEqual((x["milestone"], g["batch"]["items"][0]["milestone"], g["summary"]["pct"]), (1, 1, 25))
        self.prs = {"feat/a": dict(draft, isDraft=False)}  # marked ready: now it is in CI
        g = self.group(self.build(), "Commander-A")
        self.assertEqual((g["batch"]["items"][0]["milestone"], g["summary"]["pct"]), (5, 80))

    def test_done_with_no_pr_is_reported_done_not_merged(self):
        b, g, x = self.batch("done")
        self.assertEqual((x["milestone"], x["reportedDone"], g["summary"]["pct"]), (6, True, 100))
        self.assertEqual((g["summary"]["prsMerged"], g["summary"]["prs"], b["prsMerged"], b["prs"]), (0, 1, 0, 1))
        md = board.markdown(b)
        self.assertIn("progress 100% (reported done 1)", md)
        self.assertIn("plan, merged 0/1", md)
        self.assertIn("| the deliverable | feat/a | worker | reported done | - |", md)
        self.assertIn("| reported done · done |", md)  # the worker's own row
        self.assertNotIn("merged 1/1", md)
        self.assertNotIn("(merged 1", md)
        self.assertEqual(self.verdicts(b)["worker"], "confirm")
        self.assertIn("no merged PR", self.why(b, "worker"))
        self.assertNotIn("Commander-A", self.verdicts(b))  # it waits for its member

    def test_done_with_its_pr_still_open_is_in_ci_not_merged(self):
        b, g, x = self.batch("done", pr(1, "OPEN"))
        self.assertEqual((x["milestone"], x["reportedDone"], g["summary"]["prsMerged"], g["summary"]["pct"]),
                         (5, False, 0, 80))
        self.assertNotIn("worker", self.verdicts(b))

    def test_done_with_its_pr_closed_unmerged_is_not_finished(self):
        b, g, x = self.batch("done", pr(1, "CLOSED"))
        self.assertEqual((x["milestone"], x["done"], g["summary"]["prsMerged"]), (4, False, 0))
        self.assertEqual(self.verdicts(b)["worker"], "confirm")
        self.assertIn("PR closed without merging", self.why(b, "worker"))

    def test_done_and_merged_is_merged(self):
        b, g, x = self.batch("done", pr(1, "MERGED"))
        self.assertEqual((x["milestone"], x["reportedDone"], g["summary"]["prsMerged"], g["summary"]["prs"]),
                         (6, False, 1, 1))
        self.assertEqual(self.verdicts(b)["worker"], "close")
        self.assertIn("progress 100% (merged 1)", board.markdown(b))

    def test_with_github_down_done_is_not_taken_as_done_without_a_pr(self):
        b, g, x = self.batch("done", pr(1, "OPEN"))
        self.assertEqual(g["summary"]["pct"], 80)
        self.gh_down = True  # GitHub does not answer: the open PR is unknown, not gone
        b = self.build()
        g = self.group(b, "Commander-A")
        x = next(x for x in g["members"] if x["name"] == "worker")
        self.assertIn("gh failed", " ".join(b["health"]))
        self.assertEqual((x["milestone"], x["reportedDone"], g["batch"]["items"][0]["milestone"]), (4, False, 4))
        self.assertEqual((g["summary"]["pct"], g["summary"]["prsMerged"]), (75, 0))
        self.assertNotIn("worker", self.verdicts(b))

    def test_with_github_down_a_task_with_no_branch_still_ends_on_its_report(self):
        self.gh_down = True
        self.session(3, "investigation")
        self.register("investigation", phase="done")  # no branch: no PR could speak for it
        x = self.build()["unassigned"][0]
        self.assertEqual((x["milestone"], x["reportedDone"]), (6, True))

    def test_a_commander_with_its_own_pr_open_is_kept(self):
        self.session(1, "Commander-A")
        self.register("Commander-A", branch="chore/a", phase="done")
        self.prs = {"chore/a": pr(5, "OPEN")}
        self.assertNotIn("Commander-A", self.verdicts(self.build()))

    def test_a_deliverable_keeps_its_owners_report_after_the_owner_deregisters(self):
        from admiral import registry
        self.batch("done")
        registry.done(self.cfg, "worker")  # wrapped up; its session still runs
        g = self.group(self.build(), "Commander-A")
        it = g["batch"]["items"][0]
        self.assertEqual((it["milestone"], it["reportedDone"], g["summary"]["pct"], g["summary"]["prsMerged"]),
                         (6, True, 100, 0))

    def test_a_plan_finished_only_by_reports_is_for_the_person_to_confirm(self):
        self.session(1, "Commander-A")
        self.register("worker", branch="feat/a", lead="Commander-A", phase="done")  # its session has closed
        self.register("other", branch="feat/b", lead="Commander-A")
        self.plan("Commander-A", ("feat/a", "reported", "worker"), ("feat/b", "merged", "other"))
        self.prs = {"feat/b": pr(2, "MERGED")}
        b = self.build()
        self.assertEqual(self.verdicts(b)["Commander-A"], "confirm")
        self.assertIn("1 deliverable", self.why(b, "Commander-A"))
        self.prs["feat/a"] = pr(1, "MERGED")
        b = self.build()
        self.assertEqual(self.verdicts(b)["Commander-A"], "wrapup")  # all merged: close the plan
        self.assertEqual(self.group(b, "Commander-A")["summary"]["prsMerged"], 2)

    def test_a_deregistered_session_is_judged_by_the_same_evidence(self):
        from admiral import registry
        self.session(3, "closed-pr")
        self.session(4, "no-pr")
        self.register("closed-pr", branch="feat/a", phase="done")
        self.register("no-pr", phase="done")
        self.prs = {"feat/a": pr(1, "CLOSED")}
        self.build()
        registry.done(self.cfg, "closed-pr")
        registry.done(self.cfg, "no-pr")
        b = self.build()
        rows = {x["name"]: x for x in b["unassigned"]}
        self.assertFalse(rows["closed-pr"]["finished"])
        self.assertEqual((rows["no-pr"]["finished"], rows["no-pr"]["reportedDone"]), (True, True))
        v = self.verdicts(b)
        self.assertNotEqual(v.get("closed-pr"), "close")
        self.assertEqual(v.get("no-pr"), "confirm")

    def status_lines(self, b, sid):
        """The status line a session sees, drawn from the board as written: (raw, without colors)."""
        import re
        from admiral import statusline
        board.write(self.cfg, b)
        raw = statusline.admiral_lines(self.cfg.sub("board.json"), sid, now=NOW)
        return raw, [re.sub(r"\x1b\[[0-9;]*m", "", ln) for ln in raw]

    def test_the_status_line_shows_reported_done_and_counts_no_merge(self):
        b, g, x = self.batch("done")
        raw, lines = self.status_lines(b, "s3")
        self.assertTrue(any("100%  merged 0/1 · closed 0 · open 0" in ln for ln in lines), lines)
        self.assertTrue(lines[-1].startswith("this session  ▰▰▰▰▰▰ reported done"), lines[-1])
        self.assertIn("\x1b[2m▰", raw[-1])  # the last milestone dim: the session's word, not a merge
        b, g, x = self.batch("done", pr(1, "MERGED"))
        self.assertNotIn("\x1b[2m▰", self.status_lines(b, "s3")[0][-1])

    def test_with_github_down_a_commanders_own_pr_is_unknown_not_absent(self):
        self.session(1, "Commander-A")
        self.register("Commander-A", branch="chore/own", phase="done")
        self.prs = {"chore/own": pr(5, "OPEN")}
        self.build()
        self.gh_down = True
        b = self.build()
        self.assertNotIn("Commander-A", self.verdicts(b))
        self.assertEqual(b["groups"][0]["leadRow"]["milestone"], 4)

    def test_with_github_down_a_taken_branch_is_unknown_not_absent(self):
        from tests.test_board import Linking
        self.session(3, "worker")
        self.register("worker", phase="done")  # no branch registered: the board takes the one it pushed
        Linking.push(self, 3, "feat/pushed")
        self.prs = {"feat/pushed": pr(9, "OPEN")}
        self.assertEqual(self.build()["unassigned"][0]["milestone"], 5)
        self.gh_down = True
        x = self.build()["unassigned"][0]
        self.assertEqual((x["milestone"], x["reportedDone"]), (4, False))

    def test_an_owners_last_registration_speaks_only_for_the_deliverables_it_named(self):
        from admiral import registry
        self.batch("done")  # worker reported feat/a done, with no PR
        registry.done(self.cfg, "worker")
        self.plan("Commander-A", ("feat/new", "next", "worker"))  # planned for it since, not started
        items = {i["branch"]: i["milestone"] for i in self.group(self.build(), "Commander-A")["batch"]["items"]}
        self.assertEqual(items, {"feat/a": 6, "feat/new": 0})

    def test_an_owner_renamed_after_deregistering_keeps_its_deliverable(self):
        from admiral import registry
        self.batch("done")
        registry.done(self.cfg, "worker")
        self.build()
        self.session(3, "worker-2", former=("worker",))  # renamed in Claude Code
        self.plan("Commander-A", ("feat/a", "the deliverable", "worker-2"))  # the plan follows the new name
        g = self.group(self.build(), "Commander-A")
        self.assertEqual((g["batch"]["items"][0]["milestone"], g["summary"]["pct"]), (6, 100))

    def test_with_github_down_from_the_start_a_pushed_branch_is_unknown_not_absent(self):
        from tests.test_board import Linking
        self.gh_down = True  # never answered: the push alone says there is a branch
        self.session(1, "Commander-A")
        self.register("Commander-A", phase="done")
        Linking.push(self, 1, "feat/for-a-member")
        self.session(3, "worker")
        self.register("worker", phase="done")
        Linking.push(self, 3, "feat/pushed")
        b = self.build()
        x = b["unassigned"][0]
        self.assertEqual((x["milestone"], x["reportedDone"]), (4, False))
        self.assertEqual(self.verdicts(b), {})  # neither can close while GitHub cannot say

    def test_a_commanders_own_pr_closed_unmerged_is_for_the_person_to_confirm(self):
        self.session(1, "Commander-A")
        self.register("Commander-A", branch="feat/a", phase="done")
        self.prs = {"feat/a": pr(1, "CLOSED")}
        b = self.build()
        self.assertEqual((self.verdicts(b)["Commander-A"], self.why(b, "Commander-A")),
                         ("confirm", "PR closed without merging"))

    def test_an_owners_memory_is_only_for_the_branches_its_registration_named(self):
        from admiral import registry
        self.session(3, "worker")
        self.register("worker", branch="feat/a", worktree="/w/wt/a", phase="done")
        self.checked_out = {"/w/wt/a": "feat/b"}  # its worktree has another branch checked out
        self.build()
        registry.done(self.cfg, "worker")
        self.plan("Commander-A", ("feat/b", "never registered", "worker"))
        self.assertEqual(self.group(self.build(), "Commander-A")["batch"]["items"][0]["milestone"], 0)

    def test_two_owners_that_swapped_names_keep_each_their_deliverable(self):
        from admiral import registry
        self.session(3, "alpha")
        self.session(4, "beta")
        self.register("alpha", branch="feat/a", phase="done")
        self.register("beta", branch="feat/b", phase="done")
        self.build()
        registry.done(self.cfg, "alpha")
        registry.done(self.cfg, "beta")
        self.session(3, "beta", former=("alpha",))
        self.session(4, "alpha", former=("beta",))
        self.plan("Commander-A", ("feat/a", "a", "alpha"), ("feat/b", "b", "beta"))
        items = {i["branch"]: i["milestone"] for i in self.group(self.build(), "Commander-A")["batch"]["items"]}
        self.assertEqual(items, {"feat/a": 6, "feat/b": 6})

    def test_a_session_that_finished_and_deregistered_reads_as_finished(self):
        from admiral import registry
        self.session(3, "investigation")
        self.register("investigation", phase="done")
        self.build()
        registry.done(self.cfg, "investigation")  # wrapped up; its session still runs
        b = self.build()
        self.assertIn("| investigation | idle 10 min | reported done |", board.markdown(b))
        self.assertTrue(self.status_lines(b, "s3")[1][-1].startswith("this session  ▰▰▰▰▰▰ reported done"))


class FinishedBatches(World):
    """A batch whose commander has gone: over once every deliverable merged and nobody of it runs, and then no longer
    shown, its plan left for `admiral plan close`; else still shown, marked commander not running."""

    def setUp(self):
        super().setUp()
        self.session(4, "elsewhere")  # some session runs, so the board is built and GitHub asked
        self.written_at(NOW - 600)  # a batch of today: one untouched for days leaves the board too (OldBatches)

    def gone(self, *prs_by_branch):
        self.plan("Commander-Gone", *[(b, b, "worker") for b, _ in prs_by_branch])
        self.prs = {b: p for b, p in prs_by_branch if p}
        return self.build()

    def lead_of(self, b):
        return next((g for g in b["groups"] if g["lead"] == "Commander-Gone"), None)

    def test_a_batch_all_merged_with_nobody_running_leaves_the_board_and_its_plan_stays(self):
        from admiral import registry, statusline
        import re
        b = self.gone(("feat/a", pr(1, "MERGED")), ("feat/b", pr(2, "MERGED")))
        self.assertIsNone(self.lead_of(b))
        self.assertEqual([p["lead"] for p in registry.plans(self.cfg)], ["Commander-Gone"])  # the board closes no plan
        self.assertIn('the plan of Commander-Gone is all merged and nobody of its batch runs: no longer shown; '
                      'admiral plan close --lead "Commander-Gone" puts it away', b["hints"])
        self.assertEqual((b["prsMerged"], b["prs"]), (0, 0))  # not counted, as a closed plan is not
        board.write(self.cfg, b)
        shown = " ".join(re.sub(r"\x1b\[[0-9;]*m", "", ln)
                         for ln in statusline.admiral_lines(self.cfg.sub("board.json"), "s4", now=NOW))
        self.assertNotIn("Gone", shown)
        self.assertNotIn("commander not running", shown)
        self.assertNotIn("## Commander-Gone", board.markdown(b))

    def test_a_batch_with_anything_unmerged_stays_marked_commander_not_running(self):
        for second in (pr(2, "OPEN"), pr(2, "CLOSED"), None):
            with self.subTest(second=second):
                self.tearDown()
                self.setUp()
                g = self.lead_of(self.gone(("feat/a", pr(1, "MERGED")), ("feat/b", second)))
                self.assertIsNotNone(g)
                self.assertIsNone(g["leadRow"])

    def test_a_deliverable_only_reported_done_keeps_the_batch(self):
        self.register("worker", branch="feat/b", phase="done")  # its session has closed; no PR
        self.assertIsNotNone(self.lead_of(self.gone(("feat/a", pr(1, "MERGED")), ("feat/b", None))))

    def test_with_github_down_the_batch_is_kept(self):
        self.gh_down = True
        self.assertIsNotNone(self.lead_of(self.gone(("feat/a", pr(1, "MERGED")))))

    def test_a_running_commander_closes_its_own_plan(self):
        self.session(1, "Commander-Gone")
        g = self.lead_of(self.gone(("feat/a", pr(1, "MERGED"))))
        self.assertIsNotNone(g)
        self.assertEqual(g["leadRow"]["close"], "wrapup")  # "plan all merged: close the plan and report done"

    def test_a_member_still_running_keeps_the_batch(self):
        self.session(3, "worker")
        self.register("worker", branch="feat/a", lead="Commander-Gone")
        g = self.lead_of(self.gone(("feat/a", pr(1, "MERGED"))))
        self.assertEqual([m["name"] for m in g["members"]], ["worker"])

    def test_an_owner_still_running_keeps_the_batch_though_nothing_groups_it(self):
        for name, former in (("worker", ()), ("worker-2", ("worker",))):  # by its name, or the one it had
            with self.subTest(name=name):
                self.tearDown()
                self.setUp()
                self.session(3, name, former=former)
                self.register(name, branch="feat/a")  # no --lead, no commander message
                b = self.gone(("feat/a", pr(1, "MERGED")))
                self.assertIsNotNone(self.lead_of(b))
                self.assertFalse([h for h in b["hints"] if "nobody of its batch runs" in h])

    def test_a_member_that_only_heard_from_the_commander_keeps_the_batch(self):
        self.session(1, "Commander-Gone")
        self.session(3, "reviewer")  # no --lead, owns no planned PR: its batch is known from the commander's message
        self.transcript(3, (1, "Commander-Gone"))
        self.assertEqual([m["name"] for m in self.lead_of(self.gone(("feat/a", pr(1, "MERGED"))))["members"]],
                         ["reviewer"])
        os.remove(os.path.join(self.root, "sessions", "1.json"))  # the commander exits; the reviewer runs on
        b = self.build()
        self.assertIsNotNone(self.lead_of(b))
        self.assertFalse([h for h in b["hints"] if "nobody of its batch runs" in h])

    def test_an_empty_plan_is_not_taken_for_a_finished_one(self):
        self.plan("Commander-Gone", ("feat/a", "a", "worker"))
        from admiral import registry
        registry.plan_remove(self.cfg, "Commander-Gone", "feat/a")
        self.assertIsNotNone(self.lead_of(self.build()))

    def test_the_board_leaves_the_plan_file_as_it_was(self):
        self.plan("Commander-Gone", ("feat/a", "a", "worker"))
        self.prs = {"feat/a": pr(1, "MERGED")}
        d = self.cfg.sub("batches")
        before = {f: (open(os.path.join(d, f), "rb").read(), os.stat(os.path.join(d, f)).st_mtime_ns) for f in os.listdir(d)}
        self.assertIsNone(self.lead_of(self.build()))
        after = {f: (open(os.path.join(d, f), "rb").read(), os.stat(os.path.join(d, f)).st_mtime_ns) for f in os.listdir(d)}
        self.assertEqual(before, after)

    def test_once_the_plan_is_closed_the_hint_goes_too(self):
        from admiral import registry
        self.gone(("feat/a", pr(1, "MERGED")))
        registry.plan_close(self.cfg, "Commander-Gone")
        self.assertFalse([h for h in self.build()["hints"] if "Commander-Gone" in h])


class OldBatches(World):
    """A batch nobody of which runs and nothing of which moved for days leaves the board: named once under To tidy,
    with the command that puts its plan away, rather than marked commander not running on every refresh."""

    HINT = ('nothing of the batch of Commander-Old has moved for over 3 days and nobody of it runs (merged 1/2): no '
            'longer shown; admiral plan close --lead "Commander-Old" puts it away, or its commander, opened again, '
            'takes it up')

    def setUp(self):
        super().setUp()
        self.session(4, "elsewhere")  # some session runs, so the board is built
        self.written_at(NOW - 10 * 86400)
        self.register("old-worker", branch="feat/b", lead="Commander-Old", phase="review")  # its session has closed
        self.plan("Commander-Old", ("feat/a", "a", "old-worker"), ("feat/b", "b", "old-worker"))
        self.prs = {"feat/a": pr(1, "MERGED")}

    def lead_of(self, b):
        return next((g for g in b["groups"] if g["lead"] == "Commander-Old"), None)

    def shown(self, b):
        import re
        from admiral import statusline
        board.write(self.cfg, b)
        raw = statusline.admiral_lines(self.cfg.sub("board.json"), "s4", now=NOW)
        return raw, " ".join(re.sub(r"\x1b\[[0-9;]*m", "", ln) for ln in raw)

    def test_an_old_batch_leaves_the_board_named_once_under_to_tidy(self):
        from admiral import registry
        b = self.build()
        self.assertIsNone(self.lead_of(b))
        self.assertEqual([h for h in b["hints"] if "Commander-Old" in h], [self.HINT])
        self.assertEqual((b["prsMerged"], b["prs"]), (0, 0))  # not counted, as a closed plan is not
        raw, shown = self.shown(b)
        self.assertNotIn("Old", shown)
        self.assertNotIn("commander not running", shown)
        md = board.markdown(b)
        self.assertNotIn("## Commander-Old", md)
        self.assertEqual(md.count("Commander-Old"), self.HINT.count("Commander-Old"))  # in the hint alone
        self.assertIn(f"- {self.HINT}", md)
        self.assertEqual([p["lead"] for p in registry.plans(self.cfg)], ["Commander-Old"])  # the board closes nothing
        self.assertEqual(len([h for h in self.build(now=NOW + 60)["hints"] if "Commander-Old" in h]), 1)

    def test_a_batch_that_moved_lately_stays_marked_commander_not_running(self):
        for when in (NOW - 2 * 86400, NOW - 3 * 86400 + 60):
            with self.subTest(when=when):
                self.written_at(when)
                self.register("old-worker", branch="feat/b", lead="Commander-Old", phase="accepting")
                b = self.build()
                self.assertIsNone(self.lead_of(b)["leadRow"])
                self.assertFalse([h for h in b["hints"] if "Commander-Old" in h])
                raw, shown = self.shown(b)
                self.assertIn("\x1b[31mcommander not running", "".join(raw))

    def test_a_deliverable_added_lately_keeps_the_batch(self):
        self.written_at(NOW - 3600)
        self.plan("Commander-Old", ("feat/c", "c", ""))
        self.assertIsNotNone(self.lead_of(self.build()))

    def test_a_plan_changed_lately_keeps_the_batch(self):
        from admiral import registry
        for change in ("rm", "add"):
            with self.subTest(change=change):
                self.written_at(NOW - 10 * 86400)
                self.plan("Commander-Old", ("feat/c", "c", "old-worker"))
                self.assertIsNone(self.lead_of(self.build()))
                self.written_at(NOW - 3600)
                if change == "rm":
                    registry.plan_remove(self.cfg, "Commander-Old", "feat/c")
                else:  # a planned deliverable retitled, or given another owner
                    registry.plan_add(self.cfg, "Commander-Old", "feat/c", "c, retitled", "new-worker")
                self.assertIsNotNone(self.lead_of(self.build()))
                registry.plan_remove(self.cfg, "Commander-Old", "feat/c")

    def test_a_plan_add_that_changes_nothing_leaves_the_batch_old(self):
        from admiral import registry
        self.written_at(NOW - 3600)
        registry.plan_add(self.cfg, "Commander-Old", "feat/a", "", "")  # as it was: no new title, no new owner
        registry.plan_add(self.cfg, "Commander-Old", "feat/b", "b", "old-worker")
        self.assertIsNone(self.lead_of(self.build()))

    def test_a_session_of_it_running_outside_the_projects_under_another_name_keeps_the_batch(self):
        from admiral import registry
        self.session(7, "terminal-worker", cwd="/elsewhere")  # shown nowhere, and named apart from its registration
        registry.write_json(registry.session_path(self.cfg, "s7"), {"who": "registered-worker", "sessionId": "s7",
                                                                    "lead": "Commander-Old", "since": NOW - 10 * 86400})
        b = self.build()
        self.assertIsNotNone(self.lead_of(b))
        self.assertFalse([h for h in b["hints"] if "Commander-Old" in h])

    def test_a_session_that_heard_from_it_but_registered_under_another_commander_keeps_nothing(self):
        self.session(5, "Commander-Current")
        self.session(3, "mover")
        self.transcript(3, (1, "Commander-Old"))  # once told by Commander-Old, since gone
        self.register("mover", lead="Commander-Current")  # and moved to another batch
        b = self.build()
        self.assertEqual([m["name"] for m in self.group(b, "Commander-Current")["members"]], ["mover"])
        self.assertIsNone(self.lead_of(b))
        self.assertEqual(len([h for h in b["hints"] if "Commander-Old" in h]), 1)
        from admiral import registry
        registry.done(self.cfg, "mover")  # registered under nobody: what it last heard says whose it is
        self.assertIsNotNone(self.lead_of(self.build()))

    def test_anyone_of_it_running_keeps_the_batch(self):
        for pid, name in ((1, "Commander-Old"), (3, "old-worker")):
            with self.subTest(name=name):
                self.session(pid, name)
                self.assertIsNotNone(self.lead_of(self.build()))
                os.remove(os.path.join(self.root, "sessions", f"{pid}.json"))
        self.assertIsNone(self.lead_of(self.build()))

    def test_a_plan_all_merged_is_named_as_finished_not_as_old(self):
        self.prs["feat/b"] = pr(2, "MERGED")
        hints = [h for h in self.build()["hints"] if "Commander-Old" in h]
        self.assertEqual(len(hints), 1)
        self.assertIn("is all merged", hints[0])

    def test_a_plan_that_records_no_time_is_not_taken_for_an_old_one(self):
        from admiral import registry
        registry.done(self.cfg, "old-worker")
        path = registry.batch_path(self.cfg, "Commander-Old")
        p = registry.read_json(path)
        p.pop("created")
        p.pop("changed")
        for it in p["items"]:
            it.pop("added")
        registry.write_json(path, p)
        self.assertIsNotNone(self.lead_of(self.build()))


class OldBatchesInChinese(World):
    language = "zh"

    def test_the_hint_reads_in_chinese(self):
        self.session(4, "elsewhere")
        self.written_at(NOW - 10 * 86400)
        self.plan("Commander-Old", ("feat/a", "a", "old-worker"))
        self.assertIn('Commander-Old 的批次已超过 3 天没有动静，批次里也没有对话在运行（已合并 0/1）：已不再显示；'
                      '用 admiral plan close --lead "Commander-Old" 收起它，或重新打开总指挥接着做', self.build()["hints"])


class PlanPrStates(World):
    """A plan's PRs counted as GitHub has them, merged, closed and open apart: one closed counts as closed, never as
    merged, whatever may have carried its work (a train, say)."""

    def setUp(self):
        super().setUp()
        self.session(1, "Commander-Checkout")
        self.plan("Commander-Checkout", ("feat/cart", "cart", ""), ("feat/pay", "pay", ""), ("feat/ship", "ship", ""),
                  ("feat/tax", "tax", ""))
        self.prs = {"feat/cart": pr(11, "MERGED"), "feat/pay": pr(12, "CLOSED"), "feat/ship": pr(13, "OPEN")}

    def test_merged_closed_and_open_are_counted_apart(self):
        import re
        from admiral import statusline
        b = self.build()
        s = self.group(b, "Commander-Checkout")["summary"]
        self.assertEqual((s["prsMerged"], s["prs"], s["prsClosed"], s["prsOpen"]), (1, 4, 1, 1))
        self.assertIn("## Commander-Checkout (", board.markdown(b))
        self.assertIn("plan, merged 1/4 · closed 1 · open 1)", board.markdown(b))
        board.write(self.cfg, b)
        with open(self.cfg.sub("board.json"), encoding="utf-8") as fh:
            shown = json.load(fh)["groups"][0]["summary"]
        self.assertEqual((shown["prsMerged"], shown["prsClosed"], shown["prsOpen"]), (1, 1, 1))
        lines = [re.sub(r"\x1b\[[0-9;]*m", "", ln)
                 for ln in statusline.admiral_lines(self.cfg.sub("board.json"), "s1", now=NOW)]
        self.assertTrue(any("merged 1/4 · closed 1 · open 1" in ln for ln in lines), lines)

    def status_command(self, columns):
        """The status line as `admiral statusline` prints it, `columns` wide, without its colors."""
        import contextlib
        import io
        import re
        from unittest import mock
        from admiral import statusline
        out = io.StringIO()
        env = {k: v for k, v in os.environ.items() if k not in ("ADMIRAL_IN_BASE", "ADMIRAL_PROBE")}
        with mock.patch.dict(os.environ, dict(env, COLUMNS=str(columns)), clear=True), \
                mock.patch("sys.stdin", io.StringIO('{"session_id": "s9"}')), contextlib.redirect_stdout(out):
            statusline.main(self.cfg)
        return [re.sub(r"\x1b\[[0-9;]*m", "", ln) for ln in out.getvalue().splitlines()]

    def test_too_narrow_the_counts_go_before_what_the_line_always_said(self):
        from admiral import statusline
        os.remove(os.path.join(self.root, "sessions", "1.json"))  # its commander gone, its plan changed just now
        self.session(9, "elsewhere")
        self.written_at(NOW - 60)
        self.plan("Commander-Checkout", ("feat/tax", "tax, retitled", ""))
        board.write(self.cfg, self.build())
        wide = next(ln for ln in self.status_command(300) if ln.lstrip().startswith("Checkout"))
        self.assertIn("merged 1/4 · closed 1 · open 1", wide)
        self.assertTrue(wide.endswith("commander not running"), wide)
        before = wide.replace("merged 1/4 · closed 1 · open 1", "PRs merged 1/4")  # the line as it was
        for columns in (statusline.width(before) + 4, statusline.width(wide) + 3):
            line = next(ln for ln in self.status_command(columns) if ln.lstrip().startswith("Checkout"))
            self.assertEqual(line, before)
        line = next(ln for ln in self.status_command(60) if ln.lstrip().startswith("Checkout"))
        self.assertNotIn("closed", line)  # cut as it always was cut, not in the middle of the new counts
        self.assertIn("PRs merged 1/4", line)

    def test_with_only_the_persons_own_prs_unread_the_counts_stand(self):
        self.mine = None  # the PRs were read; the person's own were not
        b = self.build()
        s = self.group(b, "Commander-Checkout")["summary"]
        self.assertIn("gh failed", " ".join(b["health"]))
        self.assertEqual((s["prsClosed"], s["prsOpen"]), (1, 1))
        self.assertIn("plan, merged 1/4 · closed 1 · open 1)", board.markdown(b))

    def test_with_github_down_closed_and_open_are_unknown_not_none(self):
        import re
        from admiral import statusline
        self.gh_down = True
        b = self.build()
        s = self.group(b, "Commander-Checkout")["summary"]
        self.assertEqual((s["prsClosed"], s["prsOpen"]), (None, None))
        self.assertIn("closed ? · open ?)", board.markdown(b))
        board.write(self.cfg, b)
        with open(self.cfg.sub("board.json"), encoding="utf-8") as fh:
            shown = json.load(fh)["groups"][0]["summary"]
        self.assertEqual((shown["prsClosed"], shown["prsOpen"]), (None, None))
        lines = [re.sub(r"\x1b\[[0-9;]*m", "", ln)
                 for ln in statusline.admiral_lines(self.cfg.sub("board.json"), "s1", now=NOW)]
        self.assertTrue(any("closed ? · open ?" in ln for ln in lines), lines)

    def test_a_plan_a_train_merged_shows_its_prs_closed_not_merged(self):
        self.prs = {b: pr(20 + i, "CLOSED") for i, b in enumerate(("feat/cart", "feat/pay", "feat/ship", "feat/tax"))}
        s = self.group(self.build(), "Commander-Checkout")["summary"]
        self.assertEqual((s["prsMerged"], s["prsClosed"], s["prsOpen"]), (0, 4, 0))

    def test_without_a_plan_the_count_is_as_before(self):
        import re
        from admiral import statusline
        from admiral import registry
        registry.plan_close(self.cfg, "Commander-Checkout")
        self.session(3, "worker")
        self.register("worker", branch="feat/solo", lead="Commander-Checkout")
        self.prs = {"feat/solo": pr(5, "MERGED"), "feat/old": pr(4, "CLOSED")}
        b = self.build()
        board.write(self.cfg, b)
        lines = [re.sub(r"\x1b\[[0-9;]*m", "", ln)
                 for ln in statusline.admiral_lines(self.cfg.sub("board.json"), "s3", now=NOW)]
        team = next(ln for ln in lines if ln.lstrip().startswith("Checkout"))
        self.assertIn("PRs merged 1/1", team)
        self.assertNotIn("closed", team)


class PlanPrStatesInChinese(PlanPrStates):
    language = "zh"

    def test_merged_closed_and_open_are_counted_apart(self):
        import re
        from admiral import statusline
        b = self.build()
        self.assertIn("交付清单，已合并 1/4 · 已关闭 1 · 进行中 1", board.markdown(b))
        board.write(self.cfg, b)
        lines = [re.sub(r"\x1b\[[0-9;]*m", "", ln)
                 for ln in statusline.admiral_lines(self.cfg.sub("board.json"), "s1", now=NOW)]
        self.assertTrue(any("已合并 1/4 · 已关闭 1 · 进行中 1" in ln for ln in lines), lines)

    def test_without_a_plan_the_count_is_as_before(self):
        pass  # the English one says it

    def test_too_narrow_the_counts_go_before_what_the_line_always_said(self):
        pass

    def test_with_only_the_persons_own_prs_unread_the_counts_stand(self):
        pass

    def test_with_github_down_closed_and_open_are_unknown_not_none(self):
        b = (setattr(self, "gh_down", True), self.build())[1]
        self.assertIn("已关闭 ? · 进行中 ?", board.markdown(b))


class OneConversation(World):
    """One conversation resumed in several terminals is one session; two sessions sharing a name stay two."""

    def test_a_conversation_open_in_two_terminals_is_one_session(self):
        self.session(3, "worker", status="busy", since=NOW - 300)
        self.session(4, "worker", status="waiting", since=NOW - 30, sessionId="s3")  # the same one, resumed again
        b = self.build(use_gh=False)
        rows = [x for x in b["unassigned"] if x["name"] == "worker"]
        self.assertEqual((b["count"], len(rows)), (1, 1))
        self.assertEqual((rows[0]["status"], rows[0]["tty"]), ("waiting", "ttys004"))  # the one that needs the person
        self.assertEqual(len(b["waiting"]), 1)
        self.assertTrue(any("worker" in h and "ttys003" in h and "ttys004" in h for h in b["hints"]), b["hints"])

    def test_a_commander_open_twice_leads_one_batch(self):
        self.session(1, "Commander-A", status="busy")
        self.session(2, "Commander-A", status="idle", sessionId="s1")
        self.session(3, "worker")
        self.transcript(3, (1, "Commander-A"))
        groups = [g for g in self.build(use_gh=False)["groups"] if g["lead"] == "Commander-A"]
        self.assertEqual(len(groups), 1)
        self.assertEqual([m["name"] for m in groups[0]["members"]], ["worker"])

    def test_a_message_from_any_process_of_a_commander_finds_it(self):
        self.session(1, "Commander-New", status="waiting")
        self.session(2, "Commander-New", status="idle", sessionId="s1")  # the same commander; it wrote to the member
        self.session(3, "worker")
        self.transcript(3, (2, "Commander-Old"))  # under a name no session keeps: only its process tells who it was
        g = next(g for g in self.build(use_gh=False)["groups"] if g["lead"] == "Commander-New")
        self.assertEqual([m["name"] for m in g["members"]], ["worker"])

    def test_a_name_only_one_process_remembers_still_finds_the_session(self):
        self.session(1, "Commander-New", status="waiting")
        self.session(2, "Commander-New", status="idle", sessionId="s1", former=("Commander-Old",))
        self.session(3, "worker")
        self.register("worker", lead="Commander-Old")
        b = self.build(use_gh=False)
        self.assertEqual([[m["name"] for m in g["members"]] for g in b["groups"]], [["worker"]])
        self.assertFalse([h for h in b["hints"] if "not running" in h])

    def test_processes_of_one_conversation_that_differ_in_name_or_directory_lose_nothing(self):
        self.session(1, "Commander-New", status="waiting")
        self.session(2, "Commander-Old", sessionId="s1")  # renamed in one terminal only
        self.session(3, "worker")
        self.session(5, "helper", cwd="/w/app/wt")
        self.session(6, "helper", cwd="/w/app", sessionId="s5")  # resumed from another directory
        self.transcript(5, (1, "Commander-New"), cwd="/w/app/wt")
        self.register("worker", lead="Commander-Old")
        b = self.build(use_gh=False)
        self.assertFalse([h for h in b["hints"] if "not running" in h], b["hints"])
        self.assertEqual([m["name"] for m in self.group(b, "Commander-Old")["members"]], ["worker"])
        self.assertEqual([m["name"] for m in self.group(b, "Commander-New")["members"]], ["helper", "helper"])
        self.assertEqual(len([h for h in b["hints"] if "open 2 times" in h]), 2)  # still told it is open twice

    def test_a_member_open_twice_is_one_member(self):
        self.session(1, "Commander-A")
        self.session(3, "worker", status="idle")
        self.session(4, "worker", status="busy", sessionId="s3")
        self.register("worker", lead="Commander-A")
        g = self.group(self.build(use_gh=False), "Commander-A")
        self.assertEqual(([m["name"] for m in g["members"]], g["summary"]["busy"]), (["worker"], 1))

    def test_two_processes_in_one_terminal_are_named_once(self):
        self.session(3, "worker", status="busy")
        self.session(4, "worker", status="idle", sessionId="s3")
        b2 = board.build(self.cfg, use_gh=False, now=NOW, starts=lambda pids: {p: (START, "ttys001") for p in pids})
        hint = next(h for h in b2["hints"] if "open 2 times" in h)
        self.assertIn("(ttys001)", hint)

    def test_two_sessions_sharing_a_commanders_name_both_stay_shown(self):
        self.session(1, "Commander-A", status="busy")
        self.session(2, "Commander-A", status="waiting")  # another conversation, given the same name
        b = self.build(use_gh=False)
        self.assertEqual(sorted(g["leadRow"]["sessionId"] for g in b["groups"]), ["s1", "s2"])  # neither is dropped
        self.assertFalse([h for h in b["hints"] if "times (" in h])

    def test_different_conversations_with_different_names_stay_apart(self):
        self.session(3, "one", status="busy")
        self.session(4, "two", status="waiting")
        b = self.build(use_gh=False)
        self.assertEqual(sorted(x["name"] for x in b["unassigned"]), ["one", "two"])
        self.assertFalse([h for h in b["hints"] if "times (" in h])


class Sources(World):
    def test_a_registered_branch_keeps_its_merge_while_its_session_is_away(self):
        self.session(4, "other")  # keeps the board refreshing
        self.register("worker", branch="feat/a")  # its session has exited; the registration stays
        self.prs = {"feat/a": pr(1, "MERGED")}
        self.build()
        self.prs = {}  # the merge fell out of the 300 most recent PRs
        self.build(now=NOW + 60)
        self.build(now=NOW + 120)
        self.session(3, "worker")  # back
        x = next(x for x in self.build(now=NOW + 180)["unassigned"] if x["name"] == "worker")
        self.assertEqual((x["milestone"], (x["pr"] or {}).get("state")), (6, "MERGED"))

    def test_open_prs_past_the_open_list_say_their_ci_is_not_shown(self):
        self.session(3, "worker")
        self.register("worker", branch="feat/a")
        self.prs = {"feat/a": dict(pr(1, "OPEN"), checksUnknown=True)}
        self.assertIn("1 open PR is past the newest 100: its CI is not shown", self.build()["health"])

    def test_no_session_means_no_github_call(self):
        self.register("gone", branch="feat/a")
        self.build()
        self.assertEqual(self.gh_calls, [])

    def test_quiet_sessions_ask_github_every_quarter_hour(self):
        self.session(3, "worker", since=NOW - 2 * 3600)
        self.register("worker", branch="feat/a")
        self.prs = {"feat/a": pr(1, "OPEN")}
        self.build()
        self.prs = {"feat/a": pr(1, "MERGED")}
        b = self.build(now=NOW + 5 * 60)
        self.assertEqual((len(self.gh_calls), b["unassigned"][0]["pr"]["state"], b["ghReused"]), (1, "OPEN", True))
        b = self.build(now=NOW + 16 * 60)
        self.assertEqual((len(self.gh_calls), b["unassigned"][0]["pr"]["state"]), (2, "MERGED"))

    def test_a_working_session_keeps_github_asked_every_run(self):
        self.session(3, "worker", status="busy")
        self.register("worker", branch="feat/a")
        self.build()
        self.build(now=NOW + 60)
        self.assertEqual(len(self.gh_calls), 2)

    def test_without_a_repository_github_is_never_asked(self):
        self.cfg.repo_dir = ""
        self.session(3, "worker", status="busy")
        self.register("worker", branch="feat/a")
        self.build()
        self.assertEqual(self.gh_calls, [])

    def test_a_session_file_missing_fields_is_reported(self):
        self.session(1, "Commander-A")
        with open(os.path.join(self.root, "sessions", "2.json"), "w", encoding="utf-8") as fh:
            json.dump({"pid": 2, "sessionId": "s2", "cwd": "/w/app", "procStart": START}, fh)
        self.assertTrue(any("lack" in h for h in self.build(use_gh=False)["health"]))

    def test_no_commander_message_anywhere_is_reported(self):
        self.session(1, "Commander-A")
        self.session(3, "worker")
        self.assertTrue(any("grouping by message may be off" in h for h in self.build(use_gh=False)["health"]))

    def test_missing_transcripts_are_reported(self):
        from admiral import sessions
        self.session(1, "Commander-A")
        self.session(3, "worker")
        os.remove(sessions.transcript(self.cfg, "/w/app", "s3"))
        self.assertTrue(any("no transcript found" in h for h in self.build(use_gh=False)["health"]))


class Chinese(World):
    language = "zh"

    def test_the_board_speaks_the_configured_language(self):
        self.cfg.commander_prefix = "总指挥"
        self.session(1, "总指挥-甲")
        self.session(3, "执行-一")
        self.transcript(3, (1, "总指挥-甲"))
        self.register("执行-一", phase="Codex审查")
        b = self.build(use_gh=False)
        md = board.markdown(b)
        self.assertIn("## 总指挥-甲", md)
        self.assertIn("审查 · 审查中", md)  # "Codex审查" is still accepted as input
        self.assertIn("开发 25%、审查 50%、验收 70%、检查 75%、CI 80%", md)
        self.assertEqual(b["words"]["waiting"], "待处理")
        self.register("执行-一", phase="交付检查")
        self.assertIn("检查 · 交付检查", board.markdown(self.build(use_gh=False)))

    def test_a_waiting_line_reads_as_chinese(self):
        self.cfg.commander_prefix = "总指挥"
        self.session(1, "总指挥-甲")
        self.session(3, "执行-一", since=NOW - 20)
        self.register("执行-一", lead="总指挥-甲", phase="needs_you", note="批准沙箱密钥")
        md = board.markdown(self.build(use_gh=False))
        self.assertIn("- 执行-一（总指挥-甲）：批准沙箱密钥，刚刚", md)

    def test_reported_done_reads_as_chinese(self):
        self.session(3, "执行-一")
        self.register("执行-一", phase="完成")
        b = self.build(use_gh=False)
        md = board.markdown(b)
        self.assertIn("已报告完成 · 完成", md)
        self.assertIn("已报告完成，但没有已合并的 PR", next(x["why"] for x in b["closable"]["confirm"]))


if __name__ == "__main__":
    unittest.main()


class CodexSessions(World):
    """Codex sessions as the plugin's Codex hooks record them, on the board beside Claude Code's."""

    def test_a_nameless_codex_session_is_its_worktrees_registration_and_waits_for_the_person(self):
        self.session(1, "Commander-A")
        self.register("exec-codex", worktree="/w/app/wt1", lead="Commander-A")  # made by its commander
        self.codex("t-1", "SessionStart", "UserPromptSubmit", "PreToolUse", "PermissionRequest")
        b = self.build(use_gh=False)
        member = next(x for x in self.group(b, "Commander-A")["members"])
        self.assertEqual((member["name"], member["agent"], member["status"]), ("exec-codex", "codex", "waiting"))
        self.assertEqual([x["name"] for x in b["waiting"]], ["exec-codex"])

    def test_an_approved_call_and_a_finished_turn_clear_the_wait(self):
        self.register("exec-codex", worktree="/w/app/wt1")
        self.codex("t-1", "SessionStart", "PermissionRequest", "PostToolUse")
        self.assertEqual(self.build(use_gh=False)["waiting"], [])
        self.codex("t-1", "Stop")
        self.assertEqual(self.codex_record("t-1")["status"], "idle")
        self.codex("t-1", "SessionEnd")
        self.assertIsNone(self.codex_record("t-1"))

    def test_an_interrupted_wait_or_turn_ends(self):
        self.codex("t-1", "UserPromptSubmit", ("PermissionRequest", {"tool_use_id": "a"}), "Interrupt")
        self.assertEqual(self.codex_record("t-1")["status"], "idle")

    def test_compaction_mid_turn_keeps_the_turn_going(self):
        self.codex("t-1", "UserPromptSubmit", ("SessionStart", {"source": "compact"}))
        self.assertEqual(self.codex_record("t-1")["status"], "busy")
        self.codex("t-1", ("SessionStart", {"source": "startup"}))
        self.assertEqual(self.codex_record("t-1")["status"], "idle")

    def test_a_parallel_call_that_ran_leaves_the_one_asked_about_waiting(self):
        # as Codex gives them: a request carries no tool_use_id, only the command its call began with
        self.codex("t-1", "UserPromptSubmit", ("PreToolUse", {"tool_use_id": "a", "tool_input": {"command": "curl x"}}),
                   ("PreToolUse", {"tool_use_id": "b", "tool_input": {"command": "ls"}}),
                   ("PermissionRequest", {"tool_input": {"command": "curl x", "description": "network"}}),
                   ("PostToolUse", {"tool_use_id": "b"}))
        self.assertEqual(self.codex_record("t-1")["status"], "waiting")
        self.codex("t-1", ("PostToolUse", {"tool_use_id": "a"}))
        self.assertEqual(self.codex_record("t-1")["status"], "busy")

    def test_two_requests_for_one_command_go_to_two_calls(self):
        same = {"tool_input": {"command": "curl x"}}
        self.codex("t-1", "UserPromptSubmit", ("PreToolUse", {"tool_use_id": "a", **same}),
                   ("PreToolUse", {"tool_use_id": "b", **same}), ("PermissionRequest", same), ("PermissionRequest", same))
        self.assertEqual(self.codex_record("t-1")["pending"], ["a", "b"])
        self.codex("t-1", ("PostToolUse", {"tool_use_id": "a"}))
        self.assertEqual(self.codex_record("t-1")["status"], "waiting")

    def test_an_approved_call_that_ends_ends_the_wait(self):
        # what a live session did: the request named no call, and the call's end must still clear it
        self.codex("t-1", "UserPromptSubmit", ("PreToolUse", {"tool_use_id": "c1", "tool_input": {"command": "sleep 20"}}),
                   ("PermissionRequest", {"tool_input": {"command": "sleep 20 && curl", "description": "retry"}}))
        self.assertEqual(self.codex_record("t-1")["status"], "waiting")
        self.codex("t-1", ("PostToolUse", {"tool_use_id": "c9"}))
        self.assertEqual(self.codex_record("t-1")["status"], "busy")

    def test_one_conversation_in_two_processes_is_two_records(self):
        self.codex("t-1", "SessionStart", pid=50)
        self.codex("t-1", "SessionStart", "UserPromptSubmit", pid=60)
        self.codex("t-1", "SessionEnd", pid=50)
        self.assertIsNone(self.codex_record("t-1", 50))
        self.assertEqual(self.codex_record("t-1", 60)["status"], "busy")

    def test_no_record_without_the_process_start(self):
        self.codex("t-1", "SessionStart", start=None)
        self.assertIsNone(self.codex_record("t-1"))

    def test_a_registration_another_session_has_is_not_taken_by_directory(self):
        self.session(7, "worker", cwd="/w/app/wt1")
        self.register("worker", worktree="/w/app/wt1")
        self.codex("t-1", "SessionStart")
        b = self.build(use_gh=False)
        rows = [x for g in b["groups"] for x in g["members"]] + b.get("unassigned", [])
        self.assertEqual(sorted(x["name"] for x in rows), ["t-1", "worker"])

    def test_a_codex_session_named_later_keeps_its_registration(self):
        self.session(1, "Commander-A")
        self.register("exec-codex", worktree="/w/app/wt1", lead="Commander-A")
        self.codex("t-1", "SessionStart", name="a name Codex was given")
        b = self.build(use_gh=False)
        self.assertEqual([x["name"] for x in self.group(b, "Commander-A")["members"]], ["exec-codex"])

    def test_a_named_codex_session_goes_by_its_name(self):
        self.session(1, "Commander-A")
        self.register("exec-named", lead="Commander-A")
        self.codex("t-2", "SessionStart", "UserPromptSubmit", name="exec-named", cwd="/w/app/elsewhere")
        b = self.build(use_gh=False)
        self.assertEqual([(x["name"], x["status"]) for x in self.group(b, "Commander-A")["members"]],
                         [("exec-named", "busy")])

    def test_two_registrations_on_one_worktree_name_neither(self):
        self.register("one", worktree="/w/app/wt1")
        self.register("two", worktree="/w/app/wt1")
        self.codex("t-3", "SessionStart")
        b = self.build(use_gh=False)
        rows = [x for g in b["groups"] for x in g["members"]] + b.get("unassigned", [])
        self.assertEqual([x["name"] for x in rows if x["sessionId"] == "t-3"], ["t-3"])  # by its id: no guess

    def test_a_codex_session_registers_itself_by_its_thread(self):
        from admiral import registry
        self.codex("t-4", "SessionStart", name="")
        old = dict(os.environ)
        try:
            os.environ.pop("CLAUDE_CODE_SESSION_ID", None)
            os.environ["CODEX_THREAD_ID"] = "t-4"
            reg = registry.register(self.cfg, "exec-self", lead="Commander-A")
        finally:
            os.environ.clear()
            os.environ.update(old)
        self.assertEqual(reg.get("sessionId"), "t-4")
        b = self.build(use_gh=False)
        self.assertIn("exec-self", [x["name"] for g in b["groups"] for x in g["members"]])

    def test_records_of_gone_processes_are_pruned(self):
        from admiral import codex
        self.codex("t-5", "SessionStart", pid=60)
        codex.prune(self.cfg, starts=lambda pids: {})
        self.assertEqual([f for f in os.listdir(codex.sessions_dir(self.cfg)) if f.endswith(".json")], [])


class Relay(World):
    """A commander messaging a Codex executor, and hearing when a member reports."""

    def test_send_finds_the_codex_session_by_its_worktree_and_queues(self):
        from admiral import relay
        self.register("exec-codex", worktree="/w/app/wt1", lead="Commander-A")
        self.codex("t-1", "SessionStart")
        calls = []
        def run(cmd, **kw):
            calls.append(cmd)
            return type("R", (), {"returncode": 0, "stdout": "", "stderr": ""})()
        ok, msg = relay.send(self.cfg, "exec-codex", "brief: see /tmp/brief.md", self.starts, run=run)
        self.assertTrue(ok, msg)
        self.assertEqual(calls, [["codex", "queue", "--thread", "t-1", "--message", "brief: see /tmp/brief.md"]])

    def test_send_reaches_a_working_codex_session_at_its_next_call(self):
        from admiral import codex, relay
        self.register("exec-codex", worktree="/w/app/wt1", lead="Commander-A")
        self.codex("t-1", "SessionStart", "UserPromptSubmit")
        ok, msg = relay.send(self.cfg, "exec-codex", "stop: use the new schema", self.starts, run=None)
        self.assertTrue(ok, msg)
        self.assertIn("next call", msg)  # not queued: a long turn would read it only at its end
        event = {"session_id": "t-1", "hook_event_name": "PreToolUse", "cwd": "/w/app/wt1", "tool_use_id": "c1",
                 "tool_input": {"command": "make migrate"}}
        blocked = codex.hook(self.cfg, event, self.starts, find_pid=lambda: 50, name_of=lambda s: "", now=NOW)
        self.assertIn("stop: use the new schema", blocked)
        self.assertIn("not run", blocked)
        self.assertEqual(self.codex_record("t-1")["running"], {})  # the call never ran: nothing waits for its end
        again = codex.hook(self.cfg, dict(event, tool_use_id="c2"), self.starts, find_pid=lambda: 50,
                           name_of=lambda s: "", now=NOW)
        self.assertIsNone(again)  # handed over once

    def test_a_turn_about_to_end_goes_on_with_the_messages_left_for_it(self):
        from admiral import codex
        self.codex("t-1", "SessionStart", "UserPromptSubmit")
        self.assertEqual(codex.post(self.cfg, "t-1", "Commander-A", "also check the docs", self.starts), "left")
        stop = {"session_id": "t-1", "hook_event_name": "Stop", "cwd": "/w/app/wt1"}
        went_on = codex.hook(self.cfg, stop, self.starts, find_pid=lambda: 50, name_of=lambda s: "", now=NOW)
        self.assertIn("From Commander-A: also check the docs", went_on)
        self.assertEqual(self.codex_record("t-1")["status"], "busy")  # still at work, so a send still waits for it
        self.assertIsNone(codex.hook(self.cfg, stop, self.starts, find_pid=lambda: 50, name_of=lambda s: "",
                                     now=NOW))  # nothing more: the turn ends
        self.assertEqual(self.codex_record("t-1")["status"], "idle")
        self.assertEqual(codex.post(self.cfg, "t-1", "Commander-A", "next", self.starts), "")  # for codex queue

    def test_a_message_goes_to_the_inbox_only_while_the_session_works(self):
        from admiral import codex
        self.codex("t-1", "SessionStart", "UserPromptSubmit", "Stop")
        self.assertEqual(codex.post(self.cfg, "t-1", "lead", "hi", self.starts), "")  # for codex queue instead
        self.codex("t-1", "UserPromptSubmit", pid=50)
        self.codex("t-1", "SessionStart", "UserPromptSubmit", pid=51)  # a second process of the session
        codex.post(self.cfg, "t-1", "lead", "for whichever calls next", self.starts)
        stop = {"session_id": "t-1", "hook_event_name": "Stop", "cwd": "/w/app/wt1"}
        self.assertIn("for whichever calls next", codex.hook(self.cfg, stop, self.starts, find_pid=lambda: 51,
                                                             name_of=lambda s: "", now=NOW))
        pre = {"session_id": "t-1", "hook_event_name": "PreToolUse", "cwd": "/w/app/wt1", "tool_use_id": "c1"}
        self.assertIsNone(codex.hook(self.cfg, pre, self.starts, find_pid=lambda: 50, name_of=lambda s: "",
                                     now=NOW))  # handed over once, to whichever process came first

    def test_messages_keep_their_order_and_none_is_dropped(self):
        from admiral import codex, registry, relay
        self.register("exec-codex", worktree="/w/app/wt1")
        self.codex("t-1", "SessionStart", "UserPromptSubmit")
        for n in range(codex.INBOX_MAX):
            self.assertEqual(codex.post(self.cfg, "t-1", "lead", f"m{n}", self.starts), "left")
        ok, msg = relay.send(self.cfg, "exec-codex", "one too many", self.starts, run=None)
        self.assertFalse(ok)
        self.assertIn("wait for exec-codex already", msg)  # refused, never an older one dropped
        box = codex.take(self.cfg, "t-1")
        self.assertEqual([m["message"] for m in box], [f"m{n}" for n in range(codex.INBOX_MAX)])

    def test_send_tells_a_claude_session_from_a_missing_one(self):
        from admiral import relay
        self.session(7, "claude-worker")
        ok, msg = relay.send(self.cfg, "claude-worker", "hi", self.starts, run=None)
        self.assertFalse(ok)
        self.assertIn("SendMessage", msg)
        ok, msg = relay.send(self.cfg, "nobody", "hi", self.starts, run=None)
        self.assertFalse(ok)
        self.assertIn("no Codex session is nobody", msg)

    def test_wait_returns_when_a_member_reports_or_waits_for_the_person(self):
        from admiral import relay, registry
        self.register("exec-codex", worktree="/w/app/wt1", lead="Commander-A")
        self.codex("t-1", "SessionStart", "UserPromptSubmit")
        steps = [lambda: None, lambda: registry.set_phase(self.cfg, "exec-codex", "review")]
        found = relay.wait(self.cfg, lead="Commander-A", timeout=60, interval=1, starts=self.starts,
                           sleep=lambda s: steps.pop(0)() if steps else None, clock=iter(range(100)).__next__)
        self.assertEqual(found, ["exec-codex: reported review"])
        steps = [lambda: self.codex("t-1", "PermissionRequest")]
        found = relay.wait(self.cfg, who=["exec-codex"], timeout=60, interval=1, starts=self.starts,
                           sleep=lambda s: steps.pop(0)() if steps else None, clock=iter(range(100)).__next__)
        self.assertEqual(found, ["exec-codex: waiting for the person (an approval or a question)"])

    def test_a_call_run_in_another_directory_leaves_the_session_where_it_is(self):
        # what Codex gives a call's hooks as cwd is the call's workdir: a session running a test from a tools folder
        # was taken for one that had left its worktree, and its commander heard that its session ended
        from admiral import relay
        self.session(1, "Commander-A")
        self.register("exec-codex", worktree="/w/app/wt1", lead="Commander-A")
        self.codex("t-1", "SessionStart", "UserPromptSubmit")
        elsewhere = {"cwd": "/w/app/tools/tests", "tool_use_id": "c1", "tool_input": {"command": "python3 -m unittest"}}
        steps = [lambda: self.codex("t-1", ("PreToolUse", elsewhere)),
                 lambda: self.codex("t-1", ("PermissionRequest", elsewhere)),
                 lambda: self.codex("t-1", ("PostToolUse", elsewhere))]
        found = relay.wait(self.cfg, lead="Commander-A", timeout=6, interval=1, starts=self.starts,
                           sleep=lambda s: steps.pop(0)() if steps else None, clock=iter(range(100)).__next__)
        self.assertEqual(found, ["exec-codex: waiting for the person (an approval or a question)"])
        found = relay.wait(self.cfg, lead="Commander-A", timeout=6, interval=1, starts=self.starts,
                           sleep=lambda s: steps.pop(0)() if steps else None, clock=iter(range(100)).__next__)
        self.assertEqual(found, [])  # back at work, in its worktree all along: nothing ended
        self.assertEqual(self.codex_record("t-1")["cwd"], "/w/app/wt1")
        member = self.group(self.build(use_gh=False), "Commander-A")["members"][0]
        self.assertEqual((member["name"], member["status"]), ("exec-codex", "busy"))
        # resumed from another directory, the session is there
        self.codex("t-1", "SessionStart", cwd="/w/app/wt2")
        self.assertEqual(self.codex_record("t-1")["cwd"], "/w/app/wt2")

    def test_a_record_a_call_begins_has_the_directory_codex_keeps_for_the_session(self):
        self.codex("t-1", ("PreToolUse", {"cwd": "/w/app/tools", "tool_use_id": "c1"}), home="/w/app/wt1")
        self.assertEqual(self.codex_record("t-1")["cwd"], "/w/app/wt1")
        self.codex("t-2", ("PreToolUse", {"cwd": "/w/app/tools", "tool_use_id": "c1"}), pid=51)
        self.assertEqual(self.codex_record("t-2", 51)["cwd"], "/w/app/tools")  # Codex keeps none: the call's it is

    def test_wait_gives_up_quietly(self):
        from admiral import relay
        self.register("exec-codex", worktree="/w/app/wt1", lead="Commander-A")
        found = relay.wait(self.cfg, lead="Commander-A", timeout=3, interval=1, starts=self.starts,
                           sleep=lambda s: None, clock=iter(range(100)).__next__)
        self.assertEqual(found, [])

    def test_send_never_reaches_a_codex_session_beside_a_claude_one_registered_there(self):
        from admiral import relay
        self.session(7, "worker", cwd="/w/app/wt1")
        self.register("worker", worktree="/w/app/wt1")
        self.codex("t-1", "SessionStart")
        ok, msg = relay.send(self.cfg, "worker", "fix the bug", self.starts, run=None)
        self.assertFalse(ok)
        self.assertIn("Claude Code session", msg)

    def test_send_reaches_a_closed_codex_session_through_codex_own_list(self):
        from admiral import codex, relay
        self.register("exec-codex", worktree="/w/app/wt1")
        calls = []
        def run(cmd, **kw):
            calls.append(cmd[3])
            return type("R", (), {"returncode": 0, "stdout": "", "stderr": ""})()
        with self.codex_threads(last={"/w/app/wt1": "t-old"}):
            ok, msg = relay.send(self.cfg, "exec-codex", "go on", self.starts, run=run)
        self.assertTrue(ok, msg)
        self.assertEqual(calls, ["t-old"])

    def test_two_nameless_codex_sessions_in_one_worktree_take_no_registration(self):
        self.register("exec-codex", worktree="/w/app/wt1")
        self.codex("t-1", "SessionStart", pid=50)
        self.codex("t-2", "SessionStart", pid=51)
        b = self.build(use_gh=False)
        rows = [x for g in b["groups"] for x in g["members"]] + b.get("unassigned", [])
        self.assertEqual(sorted(x["name"] for x in rows), ["t-1", "t-2"])

    def test_wait_hears_a_turn_begun_and_ended_between_two_looks(self):
        self.register("exec-codex", worktree="/w/app/wt1", lead="Commander-A")
        self.codex("t-1", "SessionStart")
        found = self.watch([lambda: self.codex("t-1", "UserPromptSubmit", "Stop", now=NOW + 30)], lead="Commander-A")
        self.assertEqual(found, ["exec-codex: finished a turn"])

    def test_wait_hears_a_member_that_reports_done_and_leaves(self):
        from admiral import registry
        self.register("exec-codex", worktree="/w/app/wt1", lead="Commander-A")
        def report_and_leave():
            registry.set_phase(self.cfg, "exec-codex", "done")
            registry.done(self.cfg, "exec-codex")
        found = self.watch([report_and_leave], lead="Commander-A")
        self.assertEqual(found, ["exec-codex: registration closed"])

    def test_wait_and_send_find_a_member_of_another_project(self):
        # with several projects the configuration's own directories are the first one's: a member of another is
        # still the one its registration names, and a session outside every project is claimed by no worktree
        from admiral import codex, relay
        data = config.merge(self.cfg.data, {"projects": [
            {"name": "Shop", "dirs": ["/w/app"], "repo_dir": "/w/app"},
            {"name": "Tool", "dirs": ["/w/tool"], "repo_dir": "/w/tool"}]})
        data["sessions"]["project_dirs"] = []  # only [[projects]], as a configuration written for them has it
        self.cfg = config.Config(data)
        self.register("exec-tool", worktree="/w/tool/wt1", lead="Commander-A")
        self.codex("t-9", "SessionStart", "UserPromptSubmit", cwd="/w/tool/wt1")
        found = self.watch([lambda: self.codex("t-9", "PermissionRequest", cwd="/w/tool/wt1")], lead="Commander-A")
        self.assertEqual(found, ["exec-tool: waiting for the person (an approval or a question)"])
        self.codex("t-9", "PostToolUse", cwd="/w/tool/wt1")
        ok, msg = relay.send(self.cfg, "exec-tool", "use plan B", self.starts, run=None)
        self.assertTrue(ok, msg)
        self.assertEqual([m["message"] for m in codex.take(self.cfg, "t-9")], ["use plan B"])
        self.register("exec-out", worktree="/outside/wt", lead="Commander-B")
        self.codex("t-7", "SessionStart", "UserPromptSubmit", cwd="/outside/wt", pid=70)
        self.assertEqual(relay.sessions_of(self.cfg, "exec-out", self.starts), [])
        for dirs in ([], ["/w/app"], ["/w/stale"]):  # whatever the configuration's own, older directories say
            data["sessions"]["project_dirs"] = dirs
            self.cfg = config.Config(data)
            with self.subTest(project_dirs=dirs):
                self.assertEqual(relay.sessions_of(self.cfg, "exec-out", self.starts), [])
                self.assertEqual([x["sessionId"] for x in relay.sessions_of(self.cfg, "exec-tool", self.starts)],
                                 ["t-9"])

    def test_wait_hears_a_member_at_work_that_has_said_nothing_for_long(self):
        import itertools
        from admiral import registry, relay
        self.register("exec-codex", worktree="/w/app/wt1", lead="Commander-A")
        self.register("exec-idle", worktree="/w/app/wt2", lead="Commander-A")
        self.codex("t-1", "SessionStart", "UserPromptSubmit", pid=50)
        self.codex("t-2", "SessionStart", "UserPromptSubmit", "Stop", pid=51, cwd="/w/app/wt2")
        def wait(**kw):  # each look at the clock ten minutes on; the wall clock is never read
            kw.setdefault("sleep", lambda s: None)
            return relay.wait(self.cfg, lead="Commander-A", timeout=6000, starts=self.starts,
                              clock=itertools.count(0, 600).__next__, **kw)
        # the idle one is not at work, and the busy one is heard only once the whole quiet time has gone by
        self.assertEqual(wait(quiet=1800), ["exec-codex: working, with no report for 40 minutes"])
        self.assertEqual(wait(), [])  # off unless asked for
        # a report on the way ends the wait as a report, before the quiet time is up
        steps = [lambda: registry.set_phase(self.cfg, "exec-codex", "working", "stuck: tried a, b; next: c")]
        self.assertEqual(wait(quiet=1800, sleep=lambda s: steps.pop(0)() if steps else None),
                         ["exec-codex: reported working: stuck: tried a, b; next: c"])

    def test_wait_hears_either_process_of_one_conversation(self):
        self.register("exec-codex", worktree="/w/app/wt1", lead="Commander-A")
        self.codex("t-1", "SessionStart", pid=50)
        self.codex("t-1", "SessionStart", "UserPromptSubmit", pid=60)
        found = self.watch([lambda: self.codex("t-1", ("PermissionRequest", {"tool_use_id": "a"}), pid=60)],
                           lead="Commander-A")
        self.assertEqual(found, ["exec-codex: waiting for the person (an approval or a question)"])


class CodexStates(World):
    def test_a_question_to_the_person_is_waiting(self):
        self.codex("t-1", "UserPromptSubmit", ("PreToolUse", {"tool_use_id": "q", "tool_name": "request_user_input"}))
        self.assertEqual(self.codex_record("t-1")["status"], "waiting")
        self.codex("t-1", ("PostToolUse", {"tool_use_id": "q", "tool_name": "request_user_input"}))
        self.assertEqual(self.codex_record("t-1")["status"], "busy")

    def test_calls_in_flight_are_forgotten_when_they_end(self):
        self.codex("t-1", "UserPromptSubmit", ("PreToolUse", {"tool_use_id": "a", "tool_input": {"command": "ls"}}),
                   ("PostToolUse", {"tool_use_id": "a"}))
        self.assertEqual(self.codex_record("t-1")["running"], {})
        self.codex("t-1", ("PreToolUse", {"tool_use_id": "b", "tool_input": {"command": "ls"}}), "Stop")
        self.assertEqual(self.codex_record("t-1")["running"], {})

    def test_a_codex_session_hides_no_warning_about_claude_transcripts(self):
        from admiral import sessions
        self.session(3, "worker", status="busy")
        os.remove(sessions.transcript(self.cfg, "/w/app", "s3"))
        self.codex("t-1", "SessionStart")
        self.assertIn(board.TEXT["en"]["x_no_transcripts"], self.build(use_gh=False)["health"])

    def test_send_refuses_a_worktree_with_codex_sessions_it_cannot_tell_apart(self):
        from admiral import relay
        self.register("exec-codex", worktree="/w/app/wt1")
        self.codex("t-1", "SessionStart", pid=50)
        self.codex("t-2", "SessionStart", pid=51)
        calls, run = self.queue()
        with self.codex_threads(last={"/w/app/wt1": "t-2"}):
            ok, msg = relay.send(self.cfg, "exec-codex", "go", self.starts, run=run)
        self.assertFalse(ok)
        self.assertEqual(calls, [])

    def test_a_registration_held_by_a_session_outside_the_projects_is_not_taken(self):
        self.session(7, "worker", cwd="/elsewhere")
        self.register("worker", worktree="/w/app/wt1")
        self.codex("t-1", "SessionStart")
        b = self.build(use_gh=False)
        rows = [x for g in b["groups"] for x in g["members"]] + b.get("unassigned", [])
        self.assertEqual([x["name"] for x in rows], ["t-1"])

    def test_wait_knows_a_renamed_claude_session_by_its_name_now(self):
        self.session(7, "worker-old", status="busy")
        self.register("worker-old", lead="Commander-A")
        self.session(7, "worker-new", status="busy", former=["worker-old"])
        found = self.watch([lambda: self.session(7, "worker-new", status="waiting", former=["worker-old"],
                                                 since=NOW + 30)], who=["worker-new"])
        self.assertEqual(found, ["worker-new: waiting for the person (an approval or a question)"])

    def test_send_reaches_a_closed_named_codex_session(self):
        from admiral import relay
        calls, run = self.queue()
        with self.codex_threads(named={"named-worker": "t-9"}):
            ok, msg = relay.send(self.cfg, "named-worker", "go on", self.starts, run=run)
        self.assertTrue(ok, msg)
        self.assertEqual(calls, ["t-9"])

    def test_another_process_at_work_does_not_repeat_a_wait(self):
        self.register("exec-codex", worktree="/w/app/wt1", lead="Commander-A")
        self.codex("t-1", "UserPromptSubmit", ("PermissionRequest", {"tool_use_id": "a"}), pid=50)
        self.codex("t-1", "UserPromptSubmit", pid=60)
        found = self.watch([lambda: self.codex("t-1", "PreToolUse", "PostToolUse", pid=60, now=NOW + 30)],
                           lead="Commander-A")
        self.assertEqual(found, [])


class CodexTranscript(World):
    """Codex tells no hook when the person approves; its transcript says the session went on."""

    def transcript_with(self, *events):
        from datetime import datetime, timezone
        path = os.path.join(self.root, "rollout.jsonl")
        with open(path, "w", encoding="utf-8") as fh:
            for at, kind in events:
                stamp = datetime.fromtimestamp(at, timezone.utc).isoformat().replace("+00:00", "Z")
                fh.write(json.dumps({"timestamp": stamp, "type": "response_item", "payload": {"type": kind}}) + "\n")
        from admiral import codex
        old = codex.transcript_of
        codex.transcript_of = lambda sid: path
        self.addCleanup(setattr, codex, "transcript_of", old)

    def waiting_names(self):
        return [x["name"] for x in self.build(use_gh=False, now=NOW + 60)["waiting"]]

    def test_an_answered_request_is_work_once_the_transcript_shows_the_call_ran(self):
        self.register("exec-codex", worktree="/w/app/wt1")
        self.codex("t-1", "UserPromptSubmit", ("PermissionRequest", {"tool_input": {"command": "curl x"}}))
        self.transcript_with((NOW - 5, "custom_tool_call"), (NOW + 3, "custom_tool_call_output"))
        self.assertEqual(self.waiting_names(), [])

    def test_a_request_still_open_stays_waiting(self):
        self.register("exec-codex", worktree="/w/app/wt1")
        self.codex("t-1", "UserPromptSubmit", ("PermissionRequest", {"tool_input": {"command": "curl x"}}))
        self.transcript_with((NOW - 5, "custom_tool_call_output"), (NOW + 3, "token_count"))
        self.assertEqual(self.waiting_names(), ["exec-codex"])

    def test_no_transcript_leaves_it_waiting(self):
        self.register("exec-codex", worktree="/w/app/wt1")
        self.codex("t-1", "UserPromptSubmit", ("PermissionRequest", {"tool_input": {"command": "curl x"}}))
        self.assertEqual(self.waiting_names(), ["exec-codex"])

    def transcript_calls(self, *events):
        """events: (at, type, call_id, input) as a Codex transcript holds them."""
        from datetime import datetime, timezone
        path = os.path.join(self.root, "rollout.jsonl")
        with open(path, "w", encoding="utf-8") as fh:
            for at, kind, call, given in events:
                stamp = datetime.fromtimestamp(at, timezone.utc).isoformat().replace("+00:00", "Z")
                fh.write(json.dumps({"timestamp": stamp, "type": "response_item",
                                     "payload": {"type": kind, "call_id": call, "input": given}}) + "\n")
        from admiral import codex
        old = codex.transcript_of
        codex.transcript_of = lambda sid: path
        self.addCleanup(setattr, codex, "transcript_of", old)

    def test_another_calls_output_does_not_end_the_wait(self):
        self.register("exec-codex", worktree="/w/app/wt1")
        self.codex("t-1", "UserPromptSubmit", ("PermissionRequest", {"tool_input": {"command": "curl x"}}))
        self.transcript_calls((NOW - 1, "custom_tool_call", "c-ask", 'exec_command({cmd:"curl x"})'),
                              (NOW - 1, "custom_tool_call", "c-other", 'exec_command({cmd:"ls"})'),
                              (NOW + 2, "custom_tool_call_output", "c-other", ""))
        self.assertEqual(self.waiting_names(), ["exec-codex"])
        self.transcript_calls((NOW - 1, "custom_tool_call", "c-ask", 'exec_command({cmd:"curl x"})'),
                              (NOW + 2, "custom_tool_call_output", "c-other", ""),
                              (NOW + 4, "custom_tool_call_output", "c-ask", ""))
        self.assertEqual(self.waiting_names(), [])

    def test_working_again_counts_from_when_the_call_went_on(self):
        self.register("exec-codex", worktree="/w/app/wt1")
        self.codex("t-1", "UserPromptSubmit", ("PermissionRequest", {"tool_input": {"command": "curl x"}}))
        self.transcript_calls((NOW + 40, "custom_tool_call_output", "c", ""))
        b = self.build(use_gh=False, now=NOW + 60)
        row = next(x for x in b["unassigned"] + [m for g in b["groups"] for m in g["members"]] if x["name"] == "exec-codex")
        self.assertEqual(row["statusSince"], NOW + 40)

    def test_an_output_longer_than_the_usual_read_is_still_found(self):
        from admiral import codex
        self.register("exec-codex", worktree="/w/app/wt1")
        self.codex("t-1", "UserPromptSubmit", ("PermissionRequest", {"tool_input": {"command": "curl x"}}))
        self.transcript_calls((NOW - 1, "custom_tool_call", "c-ask", "curl x"),
                              (NOW + 3, "custom_tool_call_output", "c-ask", "x" * (codex.TAIL + 1000)),
                              (NOW + 4, "token_count", "", ""))
        self.assertEqual(self.waiting_names(), [])

    def test_a_command_with_quotes_is_found_in_json_arguments(self):
        self.register("exec-codex", worktree="/w/app/wt1")
        self.codex("t-1", "UserPromptSubmit", ("PermissionRequest", {"tool_input": {"command": 'echo "hi"'}}))
        self.transcript_calls((NOW - 1, "function_call", "c-ask", json.dumps({"cmd": 'echo "hi"'})),
                              (NOW + 2, "function_call_output", "c-other", ""))
        self.assertEqual(self.waiting_names(), ["exec-codex"])

    def test_two_calls_asked_about_wait_until_both_went_on(self):
        self.register("exec-codex", worktree="/w/app/wt1")
        self.codex("t-1", "UserPromptSubmit", ("PermissionRequest", {"tool_input": {"command": "curl a"}}),
                   ("PermissionRequest", {"tool_input": {"command": "curl b"}}))
        self.transcript_calls((NOW - 1, "custom_tool_call", "ca", "curl a"), (NOW - 1, "custom_tool_call", "cb", "curl b"),
                              (NOW + 2, "custom_tool_call_output", "cb", ""))
        self.assertEqual(self.waiting_names(), ["exec-codex"])

    def test_hooks_during_a_wait_keep_when_it_began(self):
        self.codex("t-1", "UserPromptSubmit", ("PermissionRequest", {"tool_input": {"command": "curl a"}}))
        began = self.codex_record("t-1")["statusUpdatedAt"]
        self.codex("t-1", ("PreToolUse", {"tool_use_id": "zz", "tool_input": {"command": "ls"}}), now=NOW + 30)
        self.assertEqual(self.codex_record("t-1")["status"], "waiting")  # a call beginning beside it ends nothing
        self.assertEqual(self.codex_record("t-1")["statusUpdatedAt"], began)

    def test_the_approved_calls_output_counts_though_the_turn_ends_later(self):
        self.register("exec-codex", worktree="/w/app/wt1")
        self.codex("t-1", "UserPromptSubmit", ("PermissionRequest", {"tool_input": {"command": "curl a"}}))
        self.transcript_calls((NOW - 1, "custom_tool_call", "ca", "curl a"), (NOW + 3, "custom_tool_call_output", "ca", ""),
                              (NOW + 26, "task_complete", "", ""))
        b = self.build(use_gh=False, now=NOW + 60)
        row = next(x for x in b["unassigned"] + [m for g in b["groups"] for m in g["members"]] if x["name"] == "exec-codex")
        self.assertEqual(row["statusSince"], NOW + 3)
