"""admiral tidy on throwaway repositories: what counts as in use, what is archived, and that a restore gives it all
back. "Now" is moved days ahead instead of files' times back, so everything made here reads as quiet unless a test
gives it a sign of use at that later time."""

import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from types import SimpleNamespace

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from admiral import codex, config, registry, tidy  # noqa: E402

DAY = 86400
LATER = time.time() + 10 * DAY  # "now" for the survey: ten days after everything here was made


def read(path):
    with open(path) as fh:
        return fh.read()


def sh(cwd, *args):
    r = subprocess.run(["git", "-C", cwd, *args], capture_output=True, text=True)
    if r.returncode:
        raise AssertionError(f"git {' '.join(args)}: {r.stderr}")
    return r.stdout.strip()


class Tidy(unittest.TestCase):
    def setUp(self):
        self.dir = os.path.realpath(tempfile.mkdtemp())  # as git reports it: macOS keeps temp under a link (/var)
        os.environ.update(GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.com", GIT_COMMITTER_NAME="t",
                          GIT_COMMITTER_EMAIL="t@example.com", GIT_CONFIG_GLOBAL=os.devnull)
        d = self.dir
        sh(d, "init", "-q", "--bare", "-b", "main", "origin.git")
        sh(d, "clone", "-q", "origin.git", "repo")
        self.repo = os.path.join(d, "repo")
        with open(os.path.join(self.repo, ".gitignore"), "w") as fh:
            fh.write(".venv/\nlocal.db\n")
        self.write(self.repo, "a.txt", "one\n")
        sh(self.repo, "add", ".")
        sh(self.repo, "commit", "-qm", "first")
        sh(self.repo, "push", "-q", "origin", "HEAD:main")
        sh(self.repo, "remote", "set-head", "origin", "main")
        cfgfile = os.path.join(d, "config.toml")
        with open(cfgfile, "w") as fh:
            fh.write(f'state_dir = "{d}/state"\n[sessions]\ndir = "{d}/sessions"\nprojects_dir = "{d}/projects"\n'
                     f'[github]\nrepo_dir = "{self.repo}"\n[locks]\ndir = "{d}/locks"\n')
        os.makedirs(os.path.join(d, "sessions"))
        os.makedirs(os.path.join(d, "projects"))
        self.cfg = config.load(cfgfile)
        self.codex_home, codex.CODEX_HOME = codex.CODEX_HOME, os.path.join(d, "codex")  # no Codex threads
        self.merged, tidy.merged_heads = tidy.merged_heads, lambda repo: set()  # no GitHub

    def tearDown(self):
        codex.CODEX_HOME, tidy.merged_heads = self.codex_home, self.merged
        shutil.rmtree(self.dir, ignore_errors=True)

    def write(self, base, rel, content):
        p = os.path.join(base, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w") as fh:
            fh.write(content)

    def worktree(self, name, branch=None):
        p = os.path.join(self.dir, "wt", name)
        sh(self.repo, "worktree", "add", "-q", *(["-b", branch] if branch else ["--detach"]), p)
        return p

    def survey(self, cwds=(), uses=None, now=LATER):
        return tidy.Survey(self.cfg, now=now, cwds=lambda: list(cwds) if cwds is not None else None,
                           uses=uses or (lambda cfg, roots, since: {})).run()

    def item(self, s, kind, **match):
        found = [i for i in s.items if i["kind"] == kind and all(i.get(k) == v for k, v in match.items())]
        self.assertEqual(len(found), 1, f"{kind} {match}: {[(i['kind'], i.get('path'), i.get('branch')) for i in s.items]}")
        return found[0]

    def archive(self, aid):
        return os.path.join(self.dir, "state", "tidy", "archive", aid)

    # ---- what is cleared, and given back ----

    def test_a_quiet_worktree_goes_with_everything_it_held_archived_and_comes_back_whole(self):
        p = self.worktree("feat", "feat/x")
        self.write(p, "b.txt", "committed, never pushed\n")
        sh(p, "add", "b.txt")
        sh(p, "commit", "-qm", "local work")
        head = sh(p, "rev-parse", "HEAD")
        self.write(p, "a.txt", "one\nchanged, not committed\n")
        self.write(p, "notes/new.txt", "untracked\n")
        self.write(p, "local.db", "ignored and not rebuildable\n")
        self.write(p, ".venv/lib/x.py", "rebuildable\n")
        s = self.survey()
        it = self.item(s, "worktree", path=p)
        self.assertEqual(it["verdict"], "clear")
        self.assertEqual(it["archive"]["commits"], 1)
        self.assertTrue(it["archive"]["changes"])
        self.assertEqual(sorted(it["archive"]["files"]), ["local.db", "notes/new.txt"])  # not .venv
        self.assertIs(it["landed"], False)
        done, skipped = tidy.apply(self.cfg, s)
        self.assertEqual(skipped, [])
        self.assertFalse(os.path.exists(p))
        self.assertNotIn("feat/x", sh(self.repo, "branch", "--list", "feat/x"))  # its branch went with it
        sh(self.repo, "gc", "-q", "--prune=now")  # the commit survives only in the archive now
        sh(self.repo, "reflog", "expire", "--expire=now", "--all")
        sh(self.repo, "gc", "-q", "--prune=now")
        self.assertNotEqual(subprocess.run(["git", "-C", self.repo, "cat-file", "-e", head]).returncode, 0)
        log = read(os.path.join(self.dir, "state", "tidy", "log.jsonl")).splitlines()
        aid = next(json.loads(line)["id"] for line in log if json.loads(line)["kind"] == "worktree")
        ok, msg = tidy.restore(self.cfg, aid)
        self.assertTrue(ok, msg)
        self.assertEqual(sh(p, "rev-parse", "HEAD"), head)
        self.assertEqual(sh(p, "branch", "--show-current"), "feat/x")
        self.assertEqual(read(os.path.join(p, "a.txt")), "one\nchanged, not committed\n")
        self.assertEqual(read(os.path.join(p, "notes/new.txt")), "untracked\n")
        self.assertEqual(read(os.path.join(p, "local.db")), "ignored and not rebuildable\n")
        self.assertFalse(os.path.exists(os.path.join(p, ".venv")))

    def test_a_worktree_with_nothing_of_its_own_goes_with_nothing_to_archive(self):
        p = self.worktree("clean", "clean")
        it = self.item(self.survey(), "worktree", path=p)
        self.assertEqual((it["verdict"], it["archive"]["commits"], it["archive"]["files"]), ("clear", 0, []))
        tidy.apply(self.cfg, self.survey())
        self.assertFalse(os.path.exists(p))
        self.assertFalse(os.path.exists(os.path.join(self.archive(os.listdir(os.path.dirname(self.archive("x")))[0]),
                                                     "commits.bundle")))

    def test_a_quiet_branch_without_a_worktree_is_bundled_and_comes_back(self):
        sh(self.repo, "branch", "backup/old")
        p = self.worktree("tmp", "tmp")
        self.write(p, "c.txt", "only here\n")
        sh(p, "add", "c.txt")
        sh(p, "commit", "-qm", "only here")
        sh(self.repo, "worktree", "remove", p)
        head = sh(self.repo, "rev-parse", "tmp")
        s = self.survey()
        self.assertEqual(self.item(s, "branch", branch="tmp")["archive"]["commits"], 1)
        self.assertEqual(self.item(s, "branch", branch="backup/old")["archive"]["commits"], 0)
        tidy.apply(self.cfg, s)
        self.assertEqual(sh(self.repo, "branch", "--list", "tmp", "backup/old"), "")
        aid = next(a for a in os.listdir(os.path.dirname(self.archive("x"))) if a.endswith("-branch-tmp"))
        self.assertTrue(os.path.exists(os.path.join(self.archive(aid), "commits.bundle")))
        self.assertTrue(tidy.restore(self.cfg, aid)[0])
        self.assertEqual(sh(self.repo, "rev-parse", "tmp"), head)

    def test_a_record_whose_directory_is_gone_is_cleared(self):
        p = self.worktree("gone", "gone")
        shutil.rmtree(p)
        s = self.survey()
        self.assertEqual(self.item(s, "gone", path=p)["verdict"], "clear")
        tidy.apply(self.cfg, s)
        self.assertNotIn(p, sh(self.repo, "worktree", "list"))

    def test_the_main_checkout_and_the_default_branch_are_never_touched(self):
        s = self.survey()
        self.assertFalse([i for i in s.items if i.get("path") == self.repo or i.get("branch") == "main"])
        tidy.apply(self.cfg, s)
        self.assertTrue(os.path.isdir(self.repo))
        self.assertEqual(sh(self.repo, "branch", "--show-current"), "main")

    def test_a_gone_detached_worktree_keeps_its_commits_in_the_archive(self):
        p = self.worktree("detached")
        self.write(p, "d.txt", "detached work\n")
        sh(p, "add", "d.txt")
        sh(p, "commit", "-qm", "detached")
        head = sh(p, "rev-parse", "HEAD")
        shutil.rmtree(p)
        s = self.survey()
        self.assertEqual(self.item(s, "gone", path=p)["archive"]["commits"], 1)
        tidy.apply(self.cfg, s)
        sh(self.repo, "reflog", "expire", "--expire=now", "--all")
        sh(self.repo, "gc", "-q", "--prune=now")
        aid = next(a for a in os.listdir(os.path.dirname(self.archive("x"))) if "-gone-" in a)
        self.assertTrue(tidy.restore(self.cfg, aid)[0])
        self.assertEqual(sh(p, "rev-parse", "HEAD"), head)

    def test_changes_to_a_crlf_file_come_back_as_they_were(self):
        with open(os.path.join(self.repo, "w.txt"), "wb") as fh:
            fh.write(b"one\r\ntwo\r\n")
        sh(self.repo, "add", "w.txt")
        sh(self.repo, "commit", "-qm", "crlf")
        sh(self.repo, "push", "-q", "origin", "HEAD:main")
        p = self.worktree("crlf", "crlf")
        with open(os.path.join(p, "w.txt"), "ab") as fh:
            fh.write(b"three\r\n")
        tidy.apply(self.cfg, self.survey())
        aid = next(a for a in os.listdir(os.path.dirname(self.archive("x"))) if "-worktree-" in a)
        ok, msg = tidy.restore(self.cfg, aid)
        self.assertTrue(ok, msg)
        with open(os.path.join(p, "w.txt"), "rb") as fh:
            self.assertEqual(fh.read(), b"one\r\ntwo\r\nthree\r\n")

    def test_a_worktree_with_a_submodule_is_left_for_the_person(self):
        sub = os.path.join(self.dir, "sub")
        sh(self.dir, "init", "-q", "sub")
        self.write(sub, "s.txt", "s\n")
        sh(sub, "add", ".")
        sh(sub, "commit", "-qm", "s")
        p = self.worktree("withsub", "withsub")
        sh(p, "-c", "protocol.file.allow=always", "submodule", "add", "-q", sub, "sub")
        sh(p, "commit", "-qm", "sub")
        self.assertEqual(self.item(self.survey(), "worktree", path=p)["verdict"], "person")

    def test_nothing_goes_when_its_commits_cannot_be_bundled(self):
        p = self.worktree("nobundle", "nobundle")
        self.write(p, "n.txt", "n\n")
        sh(p, "add", "n.txt")
        sh(p, "commit", "-qm", "n")
        s = self.survey()
        real_git = tidy.git
        tidy.git = lambda repo, *a, **k: (SimpleNamespace(returncode=1, stdout="", stderr="refused")
                                          if a[:1] == ("update-ref",) and len(a) == 3 else real_git(repo, *a, **k))
        try:
            done, skipped = tidy.apply(self.cfg, s)
        finally:
            tidy.git = real_git
        self.assertTrue(os.path.isdir(p))
        self.assertIn("nobundle", sh(self.repo, "branch", "--list", "nobundle"))
        self.assertEqual(os.listdir(os.path.dirname(self.archive("x"))) if os.path.isdir(
            os.path.dirname(self.archive("x"))) else [], [])  # no archive left of what stayed

    def test_a_link_to_an_absolute_path_comes_back(self):
        p = self.worktree("link", "link")
        os.symlink("/etc/hosts", os.path.join(p, "hosts-link"))
        tidy.apply(self.cfg, self.survey())
        aid = next(a for a in os.listdir(os.path.dirname(self.archive("x"))) if "-worktree-" in a)
        ok, msg = tidy.restore(self.cfg, aid)
        self.assertTrue(ok, msg)
        self.assertEqual(os.readlink(os.path.join(p, "hosts-link")), "/etc/hosts")

    def test_main_and_master_stay_without_a_remote_to_say_which_is_default(self):
        sh(self.repo, "remote", "remove", "origin")
        sh(self.repo, "branch", "master")
        sh(self.repo, "checkout", "-q", "-b", "other")
        s = self.survey()
        self.assertFalse([i for i in s.items if i.get("branch") in ("main", "master")])

    # ---- signs of use, each on its own ----

    def test_each_sign_of_use_keeps_a_worktree(self):
        p = self.worktree("busy", "busy")
        recent = LATER - DAY
        cases = {
            "process": dict(cwds=[("123", os.path.realpath(os.path.join(p, "sub")))]),
            "session": dict(uses=lambda cfg, roots, since: {p: recent}),
        }
        for name, kw in cases.items():
            with self.subTest(name):
                it = self.item(self.survey(**kw), "worktree", path=p)
                self.assertEqual(it["verdict"], "in_use")
        with self.subTest("lsof unreadable"):
            self.assertEqual(self.item(self.survey(cwds=None), "worktree", path=p)["verdict"], "in_use")
        with self.subTest("files"):
            self.write(p, "new.txt", "x")
            os.utime(os.path.join(p, "new.txt"), (recent, recent))
            self.assertEqual(self.item(self.survey(), "worktree", path=p)["verdict"], "in_use")
            os.remove(os.path.join(p, "new.txt"))
            os.utime(p, (time.time(), time.time()))
        with self.subTest("git"):
            gdir = sh(p, "rev-parse", "--path-format=absolute", "--git-dir")
            os.utime(os.path.join(gdir, "HEAD"), (recent, recent))
            self.assertEqual(self.item(self.survey(), "worktree", path=p)["verdict"], "in_use")
            os.utime(os.path.join(gdir, "HEAD"), (time.time(), time.time()))
        with self.subTest("registration"):
            registry.register(self.cfg, "Busy", task="t", worktree=p)
            reg = registry.resolve(self.cfg, "Busy")
            reg["phaseAt"] = recent
            registry.write_json(registry.path_of(self.cfg, reg), reg)
            self.assertEqual(self.item(self.survey(), "worktree", path=p)["verdict"], "in_use")
            registry.done(self.cfg, "Busy")
        with self.subTest("git worktree lock"):
            sh(self.repo, "worktree", "lock", p)
            self.assertEqual(self.item(self.survey(), "worktree", path=p)["verdict"], "in_use")
            sh(self.repo, "worktree", "unlock", p)
        with self.subTest("[tidy] keep"):
            self.cfg.tidy_keep = [os.path.join(self.dir, "wt", "*")]
            self.assertEqual(self.item(self.survey(), "worktree", path=p)["verdict"], "in_use")
            self.cfg.tidy_keep = []
        with self.subTest("nothing: it goes"):
            self.assertEqual(self.item(self.survey(), "worktree", path=p)["verdict"], "clear")

    def test_a_worktree_used_between_the_list_and_the_apply_stays(self):
        p = self.worktree("late", "late")
        s = self.survey()
        self.assertEqual(self.item(s, "worktree", path=p)["verdict"], "clear")
        self.write(p, "late.txt", "written after the list\n")
        os.utime(os.path.join(p, "late.txt"), (LATER, LATER))
        done, skipped = tidy.apply(self.cfg, s)
        self.assertTrue(os.path.isdir(p))
        self.assertIn("late", sh(self.repo, "branch", "--list", "late"))  # its branch stays with it
        self.assertTrue(any(p in line for line in skipped))

    def test_too_much_to_archive_is_left_for_the_person(self):
        p = self.worktree("big", "big")
        self.write(p, "local.db", "x" * 4096)
        self.cfg.tidy_max_bytes = 1024
        self.assertEqual(self.item(self.survey(), "worktree", path=p)["verdict"], "person")

    # ---- registrations and the notice a session finds when it comes back ----

    def test_a_quiet_registration_is_archived_and_its_session_told_once(self):
        p = self.worktree("reg", "reg")
        registry.register(self.cfg, "Worker", task="a task", worktree=p)
        reg = registry.resolve(self.cfg, "Worker")
        os.remove(registry.path_of(self.cfg, reg))  # as its own session would have made it
        reg["sessionId"] = "sess-1"
        registry.write_json(registry.path_of(self.cfg, reg), reg)
        s = self.survey()
        self.assertEqual(self.item(s, "registration", who="Worker")["verdict"], "clear")
        tidy.apply(self.cfg, s)
        self.assertIsNone(registry.resolve(self.cfg, "Worker"))
        box = tidy.notices(self.cfg, "sess-1", take=False)
        self.assertEqual(sorted(n["kind"] for n in box), ["registration", "worktree"])
        self.assertIn("admiral tidy restore", tidy.notice_text(self.cfg, box))
        # a Codex session hears it before its next call, once
        said = codex.hook(self.cfg, {"session_id": "sess-1", "hook_event_name": "PreToolUse"}, lambda pids: {},
                          find_pid=lambda: None)
        self.assertIn("admiral tidy restore", said or "")
        self.assertEqual(tidy.notices(self.cfg, "sess-1"), [])
        aid = next(n["id"] for n in box if n["kind"] == "registration")
        self.assertTrue(tidy.restore(self.cfg, aid)[0])
        self.assertEqual(registry.resolve(self.cfg, "Worker")["task"], "a task")

    def test_a_registration_that_reported_lately_stays(self):
        registry.register(self.cfg, "Fresh", task="t")
        s = self.survey(now=time.time())
        self.assertEqual(self.item(s, "registration", who="Fresh")["verdict"], "in_use")

    # ---- what sessions' transcripts count as use ----

    def test_a_session_uses_a_worktree_by_its_commands_edits_and_directory_not_by_output(self):
        root = os.path.join(self.dir, "wt", "x")
        other = os.path.join(self.dir, "wt", "x-other")
        since = time.time() - DAY
        now = time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime())
        old = time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(time.time() - 5 * DAY))
        claude = os.path.join(self.dir, "projects", "p", "s.jsonl")
        os.makedirs(os.path.dirname(claude))
        lines = [
            {"timestamp": now, "sessionId": "c1", "cwd": "/elsewhere", "message": {"content": [
                {"type": "tool_result", "content": f"listing: {root} {other}"}]}},  # output: no use
            {"timestamp": old, "sessionId": "c1", "message": {"content": [
                {"type": "tool_use", "name": "Bash", "input": {"command": f"cd {other} && make"}}]}},  # too old
            {"timestamp": now, "sessionId": "c1", "message": {"content": [
                {"type": "tool_use", "name": "Edit", "input": {"file_path": f"{root}/a.py"}}]}},
        ]
        with open(claude, "w") as fh:
            fh.write("\n".join(json.dumps(x) for x in lines) + "\n")
        found = tidy.session_uses(self.cfg, [root, other], since)
        self.assertEqual(set(found), {root})
        home = os.path.expanduser("~")
        under_home = os.path.join(home, ".admiral-test-nonexistent", "wt")
        with open(claude, "a") as fh:
            fh.write(json.dumps({"timestamp": now, "sessionId": "c1", "message": {"content": [
                {"type": "tool_use", "name": "Bash", "input": {"command": "cd ~/.admiral-test-nonexistent/wt && ls"}}]}}) + "\n")
        self.assertIn(under_home, tidy.session_uses(self.cfg, [under_home], since))
        rollout = os.path.join(codex.CODEX_HOME, "sessions", "2026", "r.jsonl")
        os.makedirs(os.path.dirname(rollout))
        with open(rollout, "w") as fh:
            fh.write(json.dumps({"timestamp": now, "type": "response_item", "payload": {
                "type": "function_call", "arguments": json.dumps({"cmd": "pytest", "workdir": other})}}) + "\n")
        self.assertEqual(set(tidy.session_uses(self.cfg, [root, other], since)), {root, other})

    # ---- the command ----

    def test_the_list_reads_only_and_the_auto_run_does_nothing_unless_turned_on(self):
        p = self.worktree("listed", "listed")
        args = SimpleNamespace(restore="", auto=False, apply=False, all=True)
        tidy.process_cwds, saved = (lambda: []), tidy.process_cwds
        try:
            with contextlib.redirect_stdout(io.StringIO()) as out:
                self.assertEqual(tidy.main(self.cfg, args), 0)
            self.assertIn(p, out.getvalue())
            self.assertTrue(os.path.isdir(p))
            self.assertEqual(tidy.main(self.cfg, SimpleNamespace(restore="", auto=True, apply=False, all=False)), 0)
            self.assertTrue(os.path.isdir(p))
            self.assertFalse(os.path.exists(os.path.join(self.dir, "state", "tidy", "last-auto")))
        finally:
            tidy.process_cwds = saved


if __name__ == "__main__":
    unittest.main()
