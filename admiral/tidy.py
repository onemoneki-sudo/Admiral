"""Tidy: clear what ended work left behind (worktrees, local branches, registrations) once nothing has touched it for
a while, and lose nothing doing it.

Whether something is still used cannot be proven: a Codex app keeps every conversation open, and any session may be
resumed days later. So it is judged by signs of use within the quiet period ([tidy] quiet_days, 3 by default): a
process working in it, a session's commands, edits or working directory there (whether that session is open or not),
a registration naming it that reported, git or the files in it changing. A sign anywhere keeps it.

Whether removing it loses anything is not judged at all: before anything goes, what no remote has (the commits of its
head, its branch and their reflogs), its uncommitted changes and the files git does not track and that cannot be
rebuilt are archived under <state_dir>/tidy/archive, from where `admiral tidy restore` puts them back. What cannot be
archived whole (too large, a volume not mounted, git not readable) is left for the person. The main checkout, the
default branch and a worktree locked with `git worktree lock` are never touched.

A session that comes back finds a notice: printed by its next `admiral state` or `register`, and handed to a Codex
session before its next call.
"""

import fcntl
import fnmatch
import glob
import json
import os
import re
import shutil
import subprocess
import tarfile
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

from . import codex, registry, sessions
from .registry import read_json, write_json

AUTO_EVERY_S = 20 * 3600  # the background job's daily run: at most once in this long
NOTICE_KEEP_S = 60 * 86400  # a notice its session never came back for goes after this long
NOTICES_MAX = 50  # notices kept for one session; the oldest go first
EXAMPLES = 5  # items named per group unless --all

TEXT = {
    "en": {
        "head": "Tidy ({repos}; quiet for {days} days counts as unused; archive {archive}: {n} items, {mb} MB)",
        "clear": "== To clear ({n}): what --apply does; anything git or a remote does not have is archived first ==",
        "in_use": "== In use ({n}): kept ==",
        "person": "== For you ({n}): not done automatically ==",
        "none": "  (nothing)",
        "more": "    … {n} more (--all lists every one)",
        "kind": {"worktree": "worktrees", "gone": "worktree records whose directory is gone", "branch": "local branches",
                 "registration": "registrations"},
        "plain": "nothing to archive", "archive": "archived first: {what}",
        "what": {"commits": "{n} commits no remote has", "changes": "uncommitted changes",
                 "files": "{n} untracked or ignored files that cannot be rebuilt", "registration": "the registration"},
        "unlanded": "its changes are not all on {default}",
        "landed": "its changes are on {default}",
        "applied": "cleared {n}, skipped {s}; restore any with `admiral tidy restore <id>` ({log})",
        "did": "  {id}: {what}", "skipped": "  skipped {what}: {why}",
        "auto_off": "automatic tidying is off: set auto = true under [tidy] in the config",
        "busy": "another tidy is running", "restored": "restored {what}",
        "notice": ("Admiral: while this session was quiet for {days} days, Admiral tidied what it had left:\n{items}\n"
                   "Nothing was lost; restore what you still need with the command beside it, then carry on."),
    },
    "zh": {
        "head": "整理（{repos}；{days} 天没动静算不用了；存档 {archive}：{n} 项，{mb} MB）",
        "clear": "== 将清理（{n}）：--apply 会做；git 或远端没有的，先打包存档再删 ==",
        "in_use": "== 还在用（{n}）：留着 ==",
        "person": "== 要你看（{n}）：不自动做 ==",
        "none": "  （没有）",
        "more": "    …… 另有 {n} 项（--all 逐项列出）",
        "kind": {"worktree": "worktree", "gone": "目录已不在的 worktree 记录", "branch": "本地分支",
                 "registration": "登记"},
        "plain": "没有要存的", "archive": "先存档：{what}",
        "what": {"commits": "{n} 个远端没有的提交", "changes": "没提交的改动",
                 "files": "{n} 个未跟踪或不能重建的被忽略文件", "registration": "登记内容"},
        "unlanded": "改动没有全部在 {default} 上",
        "landed": "改动已在 {default} 上",
        "applied": "清理 {n} 项，跳过 {s} 项；任何一项都能用 `admiral tidy restore <编号>` 恢复（{log}）",
        "did": "  {id}：{what}", "skipped": "  跳过 {what}：{why}",
        "auto_off": "自动整理没开：在配置的 [tidy] 下写 auto = true",
        "busy": "已有一个整理在运行", "restored": "已恢复 {what}",
        "notice": ("Admiral：这个对话 {days} 天没有动静，Admiral 已整理它留下的东西：\n{items}\n"
                   "什么都没丢；还要用的，用旁边的命令恢复，再接着做。"),
    },
}
# why something is kept or left, by key: the same in the list and in --apply's re-check
WHY = {
    "en": {"main": "the main checkout", "default": "the default branch", "locked": "locked with git worktree lock",
           "keep": "listed in [tidy] keep", "process": "a process works in it: {detail}",
           "session": "a session used it {ago} ago", "registration": "a registration naming it reported {ago} ago",
           "files": "something in it changed {ago} ago", "git": "git in it moved {ago} ago",
           "lock": "a lock is held by {detail}", "checked_out": "checked out in {detail}",
           "live": "its session is at work", "unmounted": "its volume {detail} is not mounted",
           "too_big": "{detail} MB to archive, over [tidy] max_archive_mb", "git_error": "git could not read it: {detail}",
           "no_lsof": "lsof could not list which processes work where", "changed": "it changed since it was listed",
           "submodule": "it has submodules, whose work a worktree's archive does not hold"},
    "zh": {"main": "主 checkout", "default": "默认分支", "locked": "被 git worktree lock 锁着",
           "keep": "在 [tidy] keep 里", "process": "有进程在里面工作：{detail}",
           "session": "对话 {ago}前用过", "registration": "指向它的登记 {ago}前报过阶段",
           "files": "里面的文件 {ago}前改过", "git": "git {ago}前动过",
           "lock": "锁被 {detail} 拿着", "checked_out": "在 {detail} 里检出着",
           "live": "它的对话正在干活", "unmounted": "所在的卷 {detail} 没挂载",
           "too_big": "要存档 {detail} MB，超过 [tidy] max_archive_mb", "git_error": "git 读不了：{detail}",
           "no_lsof": "lsof 列不出哪些进程在哪里工作", "changed": "清点之后又变了",
           "submodule": "有子模块，worktree 的存档装不下子模块里的工作"},
}


def text(cfg):
    return TEXT.get(cfg.language, TEXT["en"])


def why(cfg, key, **kw):
    table = WHY.get(cfg.language, WHY["en"])
    return table[key].format(**kw)


def ago(seconds, language):
    seconds = max(0, seconds)
    if seconds < 3600:
        n, unit = seconds // 60, ("min", "分钟")
    elif seconds < 86400:
        n, unit = seconds // 3600, ("h", "小时")
    else:
        n, unit = seconds // 86400, ("d", "天")
    return f"{int(n)}{unit[1] if language == 'zh' else ' ' + unit[0]}"


# ---- git ----

def git(repo, *args, data=None):
    """Run git without taking optional locks, so a look never rewrites an index another session reads."""
    env = dict(os.environ, GIT_OPTIONAL_LOCKS="0", LC_ALL="C", GIT_TERMINAL_PROMPT="0")
    return subprocess.run(["git", "-C", repo, *args], capture_output=True, text=True, env=env, input=data,
                          errors="surrogateescape")


def real(p):
    return os.path.realpath(p) if p else ""


def inside(p, root):
    return p == root or p.startswith(root.rstrip("/") + "/")


def admin_dir(cdir, path):
    """A worktree's own directory in the repository (worktrees/<id>), found by the gitdir file that names it; "" when
    none does."""
    want = {os.path.join(path, ".git"), os.path.join(real(path), ".git")}
    for g in glob.glob(os.path.join(glob.escape(cdir), "worktrees", "*", "gitdir")):
        try:
            with open(g, encoding="utf-8") as fh:
                if fh.read().strip() in want:
                    return os.path.dirname(g)
        except OSError:
            continue
    return ""


def worktrees(repo):
    """The repository's worktrees, the main checkout first: path, head, branch, locked, prunable, main."""
    r = git(repo, "worktree", "list", "--porcelain", "-z")
    if r.returncode != 0:
        return None
    out = []
    for block in r.stdout.split("\0\0"):
        d = {"locked": False, "prunable": False, "branch": "", "head": ""}
        for line in block.split("\0"):
            k, _, v = line.partition(" ")
            if k == "worktree":
                d["path"] = v
            elif k == "HEAD":
                d["head"] = v
            elif k == "branch":
                d["branch"] = v.removeprefix("refs/heads/")
            elif k in ("locked", "prunable"):
                d[k] = True
            elif k == "bare":
                d["bare"] = True
        if "path" in d:
            d["main"] = not out
            out.append(d)
    return out


def common_dir(repo):
    r = git(repo, "rev-parse", "--path-format=absolute", "--git-common-dir")
    return r.stdout.strip() if r.returncode == 0 else ""


def git_dir(path):
    r = git(path, "rev-parse", "--path-format=absolute", "--git-dir")
    return r.stdout.strip() if r.returncode == 0 else ""


def default_branch(repo):
    """(the remote default branch as a ref, like origin/main; its local name), or ("", "") when unknown."""
    r = git(repo, "symbolic-ref", "--short", "refs/remotes/origin/HEAD")
    if r.returncode == 0 and r.stdout.strip():
        ref = r.stdout.strip()
        return ref, ref.split("/", 1)[1]
    for name in ("main", "master"):
        if git(repo, "rev-parse", "--verify", "--quiet", f"refs/remotes/origin/{name}").returncode == 0:
            return f"origin/{name}", name
    return "", ""


def reflog_commits(*logs):
    """Every commit a reflog file names, old and new, newest last."""
    out = []
    for log in logs:
        try:
            with open(log, encoding="utf-8", errors="replace") as fh:
                for line in fh:
                    parts = line.split(" ", 2)
                    if len(parts) >= 2:
                        out += [x for x in parts[:2] if re.fullmatch(r"[0-9a-f]{40,64}", x) and set(x) != {"0"}]
        except OSError:
            continue
    return list(dict.fromkeys(out))


class Unpushed:
    """Which commits no remote-tracking ref has, for many items at once: one walk of the repository, not one each
    (a repository with hundreds of branches takes a second per walk)."""

    def __init__(self, repo, tips):
        tips = list(dict.fromkeys(t for t in tips if t))
        self.ok, self.exists, self.parents = True, set(), {}
        if not tips:
            return
        r = git(repo, "cat-file", "--batch-check=%(objectname) %(objecttype)", data="\n".join(tips) + "\n")
        self.exists = {ln.split()[0] for ln in r.stdout.splitlines() if ln.endswith(" commit")}  # gc removes some
        if r.returncode != 0:
            self.ok = False
            return
        if not self.exists:
            return
        r = git(repo, "rev-list", "--parents", "--stdin", "--not", "--remotes", data="\n".join(self.exists) + "\n")
        if r.returncode != 0:
            self.ok = False
            return
        for line in r.stdout.splitlines():
            c, *ps = line.split()
            self.parents[c] = ps

    def of(self, tips):
        """(how many commits these tips hold that no remote has; the tips that hold any, to bundle), or (-1, [])
        when git could not say."""
        if not self.ok:
            return -1, []
        mine = [t for t in dict.fromkeys(tips) if t in self.parents]
        seen, stack = set(), list(mine)
        while stack:
            c = stack.pop()
            if c not in seen:
                seen.add(c)
                stack += [x for x in self.parents[c] if x in self.parents and x not in seen]
        return len(seen), mine


def merged_heads(repo):
    """The head commits of the repository's merged pull requests, as GitHub has them; empty when gh cannot say."""
    try:
        r = subprocess.run(["gh", "pr", "list", "--state", "merged", "--limit", "1000", "--json", "headRefOid"],
                           capture_output=True, text=True, cwd=repo, timeout=120)
        return {p["headRefOid"] for p in json.loads(r.stdout)} if r.returncode == 0 else set()
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return set()


def landed(repo, default_ref, commit, merged=()):
    """Whether everything this commit changes is already on the default branch: the head of a merged pull request,
    an ancestor, or a commit whose merge there changes nothing (a squash or a train that carried it too). Only said
    beside what is archived: what is archived is kept either way. None when unknown."""
    if commit in merged:
        return True
    if not default_ref or not commit:
        return None
    if git(repo, "merge-base", "--is-ancestor", commit, default_ref).returncode == 0:
        return True
    r = git(repo, "merge-tree", "--write-tree", "--no-messages", default_ref, commit)
    if r.returncode not in (0, 1):
        return None
    tree = r.stdout.split("\n", 1)[0].strip()
    base = git(repo, "rev-parse", default_ref + "^{tree}").stdout.strip()
    return r.returncode == 0 and tree == base


# ---- signs of use ----

def process_cwds():
    """The working directory of every process the user can see, as real paths; None when lsof cannot say."""
    exe = shutil.which("lsof") or "/usr/sbin/lsof"
    try:
        r = subprocess.run([exe, "-nP", "-w", "-d", "cwd", "-Fpn"], capture_output=True, text=True, timeout=120,
                           errors="surrogateescape")
    except (OSError, subprocess.TimeoutExpired):
        return None
    if r.returncode not in (0, 1) or not r.stdout:
        return None
    out, pid = [], ""
    for line in r.stdout.splitlines():
        if line.startswith("p"):
            pid = line[1:]
        elif line.startswith("n") and line[1:].startswith("/"):
            out.append((pid, line[1:]))
    return out


def stamp(at):
    """Epoch seconds of a transcript line's timestamp; None when it has none."""
    try:
        return datetime.fromisoformat(str(at).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def uses_in(d):
    """(session id, the text of each use a transcript line records): its working directory, the input of an edit or
    a command. A tool's output is not a use: a listing of every worktree touches none of them."""
    found, sid = [], d.get("sessionId") or ""
    if d.get("cwd"):
        found.append(str(d["cwd"]))
    msg = d.get("message")
    for b in (msg.get("content") if isinstance(msg, dict) else None) or []:
        if isinstance(b, dict) and b.get("type") == "tool_use" and b.get("name") in sessions.WORK_TOOLS:
            found.append(str((b.get("input") or {}).get(sessions.WORK_TOOLS[b["name"]], "")))
    p = d.get("payload")
    if isinstance(p, dict):  # a Codex transcript: its turns' directory, its calls' arguments (the workdir with them)
        sid = sid or p.get("id") or ""
        if d.get("type") in ("turn_context", "session_meta") and p.get("cwd"):
            found.append(str(p["cwd"]))
        if str(p.get("type") or "").endswith("_call"):
            found.append(str(p.get("arguments") or p.get("input") or p.get("action") or ""))
    return sid, found


def transcripts(cfg, since):
    files = glob.glob(os.path.join(glob.escape(cfg.projects_dir), "**", "*.jsonl"), recursive=True)
    for sub in ("sessions", "archived_sessions"):
        files += glob.glob(os.path.join(glob.escape(codex.CODEX_HOME), sub, "**", "*.jsonl"), recursive=True)
    out = []
    for f in files:
        try:
            if os.path.getmtime(f) >= since:
                out.append(f)
        except OSError:
            continue
    return out


TIMESTAMP = re.compile(rb'"timestamp"\s*:\s*"([^"]+)"')  # a line's own: its first; text inside a string is escaped
CWD = re.compile(rb'"cwd"\s*:\s*"((?:[^"\\]|\\.)*)"')  # a session's or a Codex turn's directory


def session_uses(cfg, roots, since):
    """root -> the latest time since `since` a session's line used it (a session open or not), read from every
    Claude Code and Codex transcript written to since then."""
    if not roots:
        return {}
    forms, home = {}, os.path.expanduser("~")
    for r in roots:
        for f in {r, real(r)}:
            variants = {f, f.replace(" ", "\\ ")}  # as written, and as a shell command escapes its spaces
            if inside(f, home):
                rest = f[len(home):]
                variants |= {"~" + rest, "$HOME" + rest, "${HOME}" + rest}
            for v in variants:
                forms[v] = r
    pattern = re.compile("|".join(re.escape(f) + r"(?![-\w.])" for f in sorted(forms, key=len, reverse=True)))
    # a few top directories, not every worktree's parent: hundreds of `in` tests a line were most of the time
    parents = {"/".join(f.split("/")[:4 if f.startswith("/") else 3]).encode() for f in forms}
    near = re.compile(b"|".join(re.escape(x) for x in sorted(parents, key=len, reverse=True)))
    out = {}
    for t in transcripts(cfg, since):
        try:
            with open(t, "rb") as fh:
                for line in fh:
                    # cheap first: most lines name none of these, are older than the quiet period, or are a tool's
                    # output (never a use); only a line with a call in it is parsed whole
                    if not near.search(line):
                        continue
                    # the latest the line holds: an object nested in it may carry an older time of its own
                    at = max((x for x in (stamp(m.decode(errors="replace")) for m in TIMESTAMP.findall(line))
                              if x is not None), default=None)
                    if at is None or at < since:
                        continue
                    uses = []
                    for c in CWD.findall(line):
                        try:
                            uses.append(json.loads(b'"' + c + b'"'))
                        except ValueError:
                            pass
                    if b'"tool_use"' in line or b'_call"' in line:
                        try:
                            d = json.loads(line)
                        except ValueError:
                            d = None
                        uses += uses_in(d)[1] if isinstance(d, dict) else []
                    for use in uses:
                        for m in pattern.finditer(use):
                            root = forms[m.group(0)]
                            out[root] = max(out.get(root, 0), at)
        except OSError:
            continue
    return out


def file_times(path, gdir):
    """The latest change git or the files in a worktree show: its HEAD, index and reflog; the directory, its entries
    and the files git reports changed or untracked. A tool's cache changing is a test run: it counts too."""
    latest = {"git": 0.0, "files": 0.0}
    for f in ("HEAD", "index", os.path.join("logs", "HEAD")):
        try:
            latest["git"] = max(latest["git"], os.lstat(os.path.join(gdir, f)).st_mtime)
        except OSError:
            pass
    try:
        latest["files"] = os.lstat(path).st_mtime
        with os.scandir(path) as it:
            for e in it:
                if e.name != ".git":
                    try:
                        latest["files"] = max(latest["files"], e.stat(follow_symlinks=False).st_mtime)
                    except OSError:
                        pass
    except OSError:
        pass
    return latest


def status(path, regen):
    """(changed: tracked changes, staged or not; untracked files; ignored paths that cannot be rebuilt), or None when
    git cannot read it."""
    r = git(path, "status", "--porcelain=v1", "-z", "--untracked-files=no")
    o = git(path, "ls-files", "--others", "--exclude-standard", "-z")
    i = git(path, "status", "--porcelain=v1", "-z", "--untracked-files=normal", "--ignored=traditional")
    if r.returncode or o.returncode or i.returncode:
        return None
    changed = bool(r.stdout.strip("\0"))
    untracked = [x for x in o.stdout.split("\0") if x]
    ignored = [e[3:] for e in i.stdout.split("\0") if e.startswith("!! ")]
    kept = [x for x in ignored if not rebuildable(x, regen)]
    return changed, untracked, kept


def rebuildable(rel, regen):
    """Whether an ignored path is one a tool rebuilds (a virtualenv, node_modules, a cache): any part of it matches."""
    return any(fnmatch.fnmatch(part, pat) for part in rel.rstrip("/").split("/") for pat in regen)


def size_of(base, rels, cap):
    """Bytes of these paths under base, counting no further than cap."""
    total = 0
    for rel in rels:
        p = os.path.join(base, rel)
        if os.path.isfile(p) or os.path.islink(p):
            total += os.lstat(p).st_size if os.path.lexists(p) else 0
        else:
            for d, _, fs in os.walk(p):
                for f in fs:
                    try:
                        total += os.lstat(os.path.join(d, f)).st_size
                    except OSError:
                        pass
                    if total > cap:
                        return total
        if total > cap:
            return total
    return total


# ---- the survey ----

class Survey:
    """What is there, what uses it, and what tidying would do: one list of items, each with its verdict."""

    def __init__(self, cfg, now=None, cwds=process_cwds, uses=session_uses):
        self.cfg, self.now = cfg, time.time() if now is None else now
        self.since = self.now - cfg.tidy_quiet_s
        self.cwds = cwds
        self.uses = uses
        self.items = []

    def repos(self):
        dirs = [self.cfg.repo_dir] + [p["repo_dir"] for p in self.cfg.projects] + self.cfg.tidy_repos
        seen, out = set(), []
        for d in dirs:
            c = common_dir(d) if d and os.path.isdir(d) else ""
            if c and c not in seen:
                seen.add(c)
                out.append(d)
        return out

    def run(self):
        cfg = self.cfg
        procs = self.cwds()
        regs = registry.registrations(cfg)
        holders = set(sessions.lock_holders(cfg).values())
        held = {real(w) for r in regs if any(h == n or h.startswith(n + " ") for h in holders
                                             for n in registry.names_of(r)) for w in reg_paths(r)}
        repos = [(repo, worktrees(repo)) for repo in self.repos()]
        roots = [w["path"] for _, wts in repos for w in wts or [] if not w["main"]]
        used = self.uses(cfg, roots, self.since)
        for repo, wts in repos:
            if wts is None:
                self.add("worktree", repo, path=repo, verdict="person", why=why(cfg, "git_error", detail=repo))
                continue
            self.survey_repo(repo, wts, procs, used, regs, held)
        self.survey_regs(regs, used, held)
        return self

    def add(self, kind, repo, **kw):
        item = dict(kind=kind, repo=repo, **kw)
        self.items.append(item)
        return item

    def keep_listed(self, *names):
        return any(fnmatch.fnmatch(n, pat) or fnmatch.fnmatch(real(n), pat)
                   for n in names if n for pat in self.cfg.tidy_keep)

    def survey_repo(self, repo, wts, procs, used, regs, held):
        """Signs of use first, for every worktree and branch, which is cheap; then, for what shows none, what
        removing it would need archived: one walk for the commits, git's status of each worktree in parallel."""
        cfg = self.cfg
        default_ref, default_name = default_branch(repo)
        cdir = common_dir(repo)
        main = wts[0]
        checked_out = {w["branch"]: w["path"] for w in wts if w["branch"]}
        quiet_wts, gone, leaving = [], [], set()  # leaving: branches of worktrees that go, which go with them
        for w in wts:
            if w["main"]:
                continue
            p = w["path"]
            base = dict(path=p, branch=w["branch"], head=w["head"], default=default_name)
            if w["prunable"] or not os.path.isdir(p):
                vol = mount_of(p)
                if vol and not os.path.isdir(vol):
                    self.add("gone", repo, **base, verdict="person", why=why(cfg, "unmounted", detail=vol))
                elif w["locked"]:
                    self.add("gone", repo, **base, verdict="in_use", why=why(cfg, "locked"))
                else:  # its directory is gone, but its HEAD's reflog goes with the record: archived like a worktree's
                    adm = admin_dir(cdir, p)
                    logs = [os.path.join(adm, "logs", "HEAD")] if adm else []
                    if w["branch"]:
                        logs.append(os.path.join(cdir, "logs", "refs", "heads", *w["branch"].split("/")))
                    gone.append((self.add("gone", repo, **base, verdict="clear", archive={}),
                                 [w["head"]] + reflog_commits(*logs)))
                    leaving.add(w["branch"])
                continue
            if w["locked"]:
                self.add("worktree", repo, **base, verdict="in_use", why=why(cfg, "locked"))
                continue
            if self.keep_listed(p):
                self.add("worktree", repo, **base, verdict="in_use", why=why(cfg, "keep"))
                continue
            gdir = git_dir(p)
            if not gdir:
                self.add("worktree", repo, **base, verdict="person", why=why(cfg, "git_error", detail=p))
                continue
            busy = self.in_use(p, procs, used, regs, held, gdir)
            if busy:
                self.add("worktree", repo, **base, verdict="in_use", why=busy)
                continue
            logs = [os.path.join(gdir, "logs", "HEAD")]
            if w["branch"]:
                logs.append(os.path.join(cdir, "logs", "refs", "heads", *w["branch"].split("/")))
            quiet_wts.append((w, base, [w["head"]] + reflog_commits(*logs)))
            leaving.add(w["branch"])
        leaving.discard("")
        quiet_branches = []
        r = git(repo, "for-each-ref", "refs/heads", "--format=%(refname:short)%00%(objectname)%00%(committerdate:unix)")
        for line in r.stdout.splitlines() if r.returncode == 0 else []:
            name, head, when = (line.split("\0") + ["", "", "0"])[:3]
            base = dict(branch=name, head=head, default=default_name)
            if name in {default_name, main.get("branch"), "main", "master"}:
                continue  # never touched, and not worth a line: whatever the remote says is default, these too
            if name in checked_out and name not in leaving:
                continue  # it stays with its worktree, which says why
            if self.keep_listed(name):
                self.add("branch", repo, **base, verdict="in_use", why=why(cfg, "keep"))
                continue
            log = os.path.join(cdir, "logs", "refs", "heads", *name.split("/"))
            try:
                moved = os.path.getmtime(log)
            except OSError:
                moved = 0.0
            latest = max(moved, float(when or 0))
            if latest >= self.since and name not in leaving:
                self.add("branch", repo, **base, verdict="in_use",
                         why=why(cfg, "git", ago=ago(self.now - latest, cfg.language)))
                continue
            quiet_branches.append((name, base, [head] + reflog_commits(log)))
        walk = Unpushed(repo, [t for _, _, tips in quiet_wts + quiet_branches for t in tips]
                        + [t for _, tips in gone for t in tips])
        for item, tips in gone:
            n, bundle = walk.of(tips)
            if n < 0:
                item.update(verdict="person", why=why(cfg, "git_error", detail=item["path"]))
            else:
                item["archive"] = {"commits": n, "bundle": bundle}
        self.merged = merged_heads(repo) if quiet_wts or quiet_branches else set()
        with ThreadPoolExecutor(max_workers=8) as pool:  # git's own work: the threads only wait on it
            judged = list(pool.map(lambda x: self.judge_worktree(repo, *x, walk, default_ref), quiet_wts))
            judged += list(pool.map(lambda x: self.judge_branch(repo, *x, walk, default_ref, leaving), quiet_branches))
        for item in judged:
            self.items.append(item)
            if item["kind"] == "worktree" and item["verdict"] != "clear":
                leaving.discard(item.get("branch"))
        for item in self.items:  # a branch whose worktree stays after all stays with it
            if item["repo"] == repo and item["kind"] == "branch" and item.get("with_worktree") \
                    and item["branch"] not in leaving:
                item.update(verdict="in_use", why=why(cfg, "checked_out", detail=checked_out[item["branch"]]))

    def in_use(self, path, procs, used, regs, held, gdir):
        """Why a worktree is in use, or "" when nothing shows it is."""
        cfg, rp, lang = self.cfg, real(path), self.cfg.language
        if procs is None:
            return why(cfg, "no_lsof")
        hits = [pid for pid, cwd in procs if inside(cwd, rp)]
        if hits:
            return why(cfg, "process", detail="pid " + ", ".join(sorted(set(hits))[:3]))
        if rp in held or any(inside(h, rp) for h in held):
            return why(cfg, "lock", detail=path)
        if used.get(path, 0) >= self.since:
            return why(cfg, "session", ago=ago(self.now - used[path], lang))
        for r in regs:
            if any(inside(real(w), rp) for w in reg_paths(r)):
                at = max(r.get("since") or 0, r.get("phaseAt") or 0)
                if at >= self.since:
                    return why(cfg, "registration", ago=ago(self.now - at, lang))
        t = file_times(path, gdir)
        for k in ("git", "files"):
            if t[k] >= self.since:
                return why(cfg, k, ago=ago(self.now - t[k], lang))
        return ""

    def judge_worktree(self, repo, w, base, tips, walk, default_ref):
        """A quiet worktree: what removing it needs archived, or why it is left for the person."""
        cfg, p = self.cfg, w["path"]
        item = dict(kind="worktree", repo=repo, **base)
        st = status(p, cfg.tidy_regen)
        n, bundle = walk.of(tips)
        if st is None or n < 0:
            return dict(item, verdict="person", why=why(cfg, "git_error", detail=p))
        changed, untracked, kept = st
        sub = git(p, "ls-files", "--stage")
        if sub.returncode != 0 or any(ln.startswith("160000 ") for ln in sub.stdout.splitlines()):
            # a submodule's own commits, changes and files are not in this worktree's: it cannot be archived whole
            return dict(item, verdict="person", why=why(cfg, "submodule"))
        if size_of(p, untracked + kept, cfg.tidy_max_bytes) > cfg.tidy_max_bytes:
            return dict(item, verdict="person", why=why(cfg, "too_big", detail=f">{cfg.tidy_max_bytes // 2**20}"))
        archive = {"commits": n, "bundle": bundle, "changes": changed, "files": untracked + kept}
        return dict(item, verdict="clear", archive=archive, status=[changed, untracked, kept],
                    landed=landed(repo, default_ref, w["head"], self.merged) if n or changed else None)

    def judge_branch(self, repo, name, base, tips, walk, default_ref, leaving):
        n, bundle = walk.of(tips)
        item = dict(kind="branch", repo=repo, **base, with_worktree=name in leaving)
        if n < 0:
            return dict(item, verdict="person", why=why(self.cfg, "git_error", detail=name))
        return dict(item, verdict="clear", archive={"commits": n, "bundle": bundle},
                    landed=landed(repo, default_ref, base["head"], self.merged) if n else None)

    def survey_regs(self, regs, used, held):
        """A registration goes once nothing it names is in use and neither it nor its session moved in the quiet
        period. It is archived whole, so its note is never lost."""
        cfg = self.cfg
        kept = {real(i["path"]) for i in self.items if i["kind"] == "worktree" and i["verdict"] != "clear"}
        for r in regs:
            base = dict(who=r["who"], path=r.get("worktree") or "", reg=r)
            at = max(r.get("since") or 0, r.get("phaseAt") or 0, session_moved(cfg, r.get("sessionId") or ""))
            if at >= self.since:
                self.add("registration", "", **base, verdict="in_use",
                         why=why(cfg, "registration", ago=ago(self.now - at, cfg.language)))
                continue
            paths = [real(w) for w in reg_paths(r)]
            if any(p in held for p in paths):
                self.add("registration", "", **base, verdict="in_use", why=why(cfg, "lock", detail=r["who"]))
                continue
            if any(p in kept for p in paths):
                continue  # its worktree stays, and says why: the registration with it
            self.add("registration", "", **base, verdict="clear", archive={"registration": True})


def reg_paths(r):
    return [os.path.expanduser(w.strip()) for w in (r.get("worktree") or "").split(",") if w.strip()]


def session_moved(cfg, sid):
    """When a session last wrote to its transcript: Claude Code's or Codex's; 0 when unknown."""
    if not sid or "/" in sid:
        return 0.0
    files = glob.glob(os.path.join(glob.escape(cfg.projects_dir), "*", glob.escape(sid) + ".jsonl"))
    t = codex.transcript_of(sid)
    files += [t] if t else []
    times = []
    for f in files:
        try:
            times.append(os.path.getmtime(f))
        except OSError:
            pass
    return max(times, default=0.0)


def mount_of(path):
    """The volume a path is on, when it is under /Volumes (macOS) or /media and /mnt (Linux); "" otherwise."""
    parts = path.split("/")
    if len(parts) > 2 and parts[1] == "Volumes":
        return "/".join(parts[:3])
    if len(parts) > 3 and parts[1] == "media":
        return "/".join(parts[:4])
    if len(parts) > 2 and parts[1] == "mnt":
        return "/".join(parts[:3])
    return ""


# ---- archive and apply ----

def tidy_dir(cfg, *parts):
    return cfg.sub("tidy", *parts)


def slug(s):
    return re.sub(r"[^A-Za-z0-9._-]+", "-", s).strip("-")[-60:] or "item"


def new_id(cfg, item):
    if item["kind"] == "branch":
        name = item["branch"]
    elif item["kind"] == "registration":
        name = item["who"]
    else:  # a tool that nests a checkout under a folder per task (task/repo) is known by the task
        p = item["path"].rstrip("/")
        name = os.path.basename(p)
        if name == os.path.basename(item["repo"].rstrip("/")):
            name = os.path.basename(os.path.dirname(p))
    base = f"{time.strftime('%Y%m%d-%H%M%S')}-{item['kind']}-{slug(name or '')}"
    out, n = base, 1
    while os.path.exists(tidy_dir(cfg, "archive", out)):
        n += 1
        out = f"{base}-{n}"
    return out


def describe(cfg, item):
    k = item["kind"]
    if k == "registration":
        return item["who"]
    if k == "branch":
        return item["branch"]
    return item["path"] + (f" [{item['branch']}]" if item.get("branch") else "")


def archive_words(cfg, item):
    T, a = text(cfg), item.get("archive") or {}
    parts = []
    if a.get("commits"):
        parts.append(T["what"]["commits"].format(n=a["commits"]))
    if a.get("changes"):
        parts.append(T["what"]["changes"])
    if a.get("files"):
        parts.append(T["what"]["files"].format(n=len(a["files"])))
    if a.get("registration"):
        parts.append(T["what"]["registration"])
    return T["archive"].format(what="; ".join(parts)) if parts else T["plain"]


def recheck(cfg, item, survey, procs, used, regs, held):
    """Judge one item again right before it goes: anything that moved since the list keeps it."""
    if item["kind"] == "worktree":
        gdir = git_dir(item["path"])
        if not gdir:
            return why(cfg, "changed")
        busy = survey.in_use(item["path"], procs, used, regs, held, gdir)
        if busy:
            return busy
        if git(item["path"], "rev-parse", "HEAD").stdout.strip() != item["head"]:
            return why(cfg, "changed")
        if status(item["path"], cfg.tidy_regen) != tuple(item["status"]):
            return why(cfg, "changed")
    elif item["kind"] == "branch":
        r = git(item["repo"], "rev-parse", "--verify", "--quiet", "refs/heads/" + item["branch"])
        if r.stdout.strip() != item["head"]:
            return why(cfg, "changed")
    elif item["kind"] == "gone":
        if os.path.exists(item["path"]):
            return why(cfg, "changed")
    elif item["kind"] == "registration":
        now = read_json(registry.path_of(cfg, item["reg"]))
        if not now or any(now.get(k) != item["reg"].get(k) for k in ("since", "phaseAt", "worktree", "sessionId")):
            return why(cfg, "changed")
        for p in reg_paths(now):  # its worktree stayed (in use since the list, say): so does the registration
            if os.path.isdir(p) and git_dir(p):
                return why(cfg, "checked_out", detail=p)
    return ""


def write_archive(cfg, item, aid):
    """Everything removing the item would lose, under the archive; the info file last, so an archive with one is
    whole. Returns the info."""
    d = tidy_dir(cfg, "archive", aid)
    os.makedirs(d, mode=0o700, exist_ok=True)
    a, repo = item.get("archive") or {}, item.get("repo")
    info = {k: item.get(k) for k in ("kind", "repo", "path", "branch", "head", "who", "default", "landed")}
    info.update(id=aid, at=time.time())
    if a.get("bundle"):
        refs = {}
        try:
            for i, c in enumerate(a["bundle"]):
                ref = f"refs/admiral-tidy/{aid}/{i}"
                r = git(repo, "update-ref", ref, c)
                if r.returncode != 0:  # a commit not bundled would be lost: nothing goes
                    raise RuntimeError(r.stderr.strip() or f"git update-ref {ref} failed")
                refs[ref] = c
            r = git(repo, "bundle", "create", os.path.join(d, "commits.bundle"), *refs, "--not", "--remotes")
            if r.returncode != 0 and "empty bundle" in r.stderr:
                refs = {}  # a remote has them all since the list: nothing to keep
            elif r.returncode != 0:
                raise RuntimeError(r.stderr.strip() or "git bundle failed")
        finally:
            for ref in list(refs) or [f"refs/admiral-tidy/{aid}/{i}" for i in range(len(a["bundle"]))]:
                git(repo, "update-ref", "-d", ref)
        info["bundle_refs"] = {ref.rsplit("/", 1)[1]: c for ref, c in refs.items()}
    if a.get("changes"):  # as bytes: text mode would turn a CRLF file's lines into LF and the patch would not apply
        r = subprocess.run(["git", "-C", item["path"], "diff", "--binary", "HEAD"], capture_output=True,
                           env=dict(os.environ, GIT_OPTIONAL_LOCKS="0", LC_ALL="C"))
        if r.returncode != 0:
            raise RuntimeError(r.stderr.decode(errors="replace").strip() or "git diff failed")
        with open(os.path.join(d, "changes.patch"), "wb") as fh:
            fh.write(r.stdout)
    if a.get("files"):
        with tarfile.open(os.path.join(d, "files.tar.gz"), "w:gz") as tar:
            for rel in a["files"]:
                tar.add(os.path.join(item["path"], rel), arcname=rel.rstrip("/"))
    if a.get("registration"):
        write_json(os.path.join(d, "registration.json"), item["reg"])
    info["restore"] = f"admiral tidy restore {aid}"
    write_json(os.path.join(d, "info.json"), info)
    return info


def act(cfg, item):
    """Remove the item, its archive already written."""
    k = item["kind"]
    if k in ("worktree", "gone"):
        st = item.get("status") or [False, [], []]
        force = ["--force"] if (st[0] or st[1] or st[2]) else []  # once: twice would remove a locked one
        r = git(item["repo"], "worktree", "remove", *force, item["path"])
        if r.returncode != 0:
            raise RuntimeError(r.stderr.strip() or "git worktree remove failed")
    elif k == "branch":
        r = git(item["repo"], "update-ref", "-d", "refs/heads/" + item["branch"], item["head"])
        if r.returncode != 0:
            raise RuntimeError(r.stderr.strip() or "git update-ref failed")
    elif k == "registration":
        p = registry.path_of(cfg, item["reg"])
        if os.path.exists(p):
            os.remove(p)


def owners(cfg, item):
    """The sessions to tell when they come back: the registration's, and those that worked in the worktree."""
    sids = set()
    if item.get("reg", {}).get("sessionId"):
        sids.add(item["reg"]["sessionId"])
    for r in registry.registrations(cfg):
        if r.get("sessionId") and item.get("path") and real(item["path"]) in {real(w) for w in reg_paths(r)}:
            sids.add(r["sessionId"])
    if item.get("path") and item["kind"] in ("worktree", "gone"):
        mangled = re.sub(r"[^A-Za-z0-9]", "-", item["path"])
        for f in glob.glob(os.path.join(glob.escape(cfg.projects_dir), glob.escape(mangled), "*.jsonl")):
            sids.add(os.path.basename(f)[:-6])
        t = codex.last_thread(item["path"])
        if t:
            sids.add(t)
    return sids


def notify(cfg, sids, entry):
    for sid in sids:
        if not sid or "/" in sid:
            continue
        p = tidy_dir(cfg, "notices", sid + ".json")
        box = (read_json(p) or [])[-(NOTICES_MAX - 1):]
        write_json(p, box + [entry])


def notices(cfg, sid, take=True):
    """The notices waiting for a session, oldest first; taken out unless take is False."""
    if not sid or "/" in sid:
        return []
    p = tidy_dir(cfg, "notices", sid + ".json")
    box = read_json(p) or []
    if box and take:
        try:
            os.remove(p)
        except FileNotFoundError:
            pass
    return box


def notice_text(cfg, box):
    lines = "\n".join(f"- {n['what']}: `{n['restore']}`" for n in box)
    return text(cfg)["notice"].format(days=f"{cfg.tidy_quiet_s / 86400:g}", items=lines)


def prune_notices(cfg, now):
    for f in glob.glob(os.path.join(glob.escape(tidy_dir(cfg, "notices")), "*.json")):
        try:
            if now - os.path.getmtime(f) > NOTICE_KEEP_S:
                os.remove(f)
        except OSError:
            pass


LOG_MAX = 4 * 2**20  # the log is moved to log.1.jsonl past this, the one before dropped


def log(cfg, entry):
    os.makedirs(tidy_dir(cfg), exist_ok=True)
    try:
        if os.path.getsize(tidy_dir(cfg, "log.jsonl")) > LOG_MAX:
            os.replace(tidy_dir(cfg, "log.jsonl"), tidy_dir(cfg, "log.1.jsonl"))
    except OSError:
        pass
    with open(tidy_dir(cfg, "log.jsonl"), "a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry, ensure_ascii=False) + "\n")


def apply(cfg, survey):
    """Clear every item the survey would, each judged again first. Returns (done, skipped) lists of lines."""
    procs = survey.cwds()
    regs = registry.registrations(cfg)
    holders = set(sessions.lock_holders(cfg).values())
    held = {real(w) for r in regs if any(h == n or h.startswith(n + " ") for h in holders
                                         for n in registry.names_of(r)) for w in reg_paths(r)}
    paths = [i["path"] for i in survey.items if i["kind"] == "worktree" and i["verdict"] == "clear"]
    used = survey.uses(cfg, paths, survey.now - 60)  # only what sessions did since the list: the rest it has seen
    done, skipped, gone_worktrees = [], [], set()
    T = text(cfg)
    order = {"gone": 0, "worktree": 1, "branch": 2, "registration": 3}
    for item in sorted((i for i in survey.items if i["verdict"] == "clear"), key=lambda i: order[i["kind"]]):
        what = describe(cfg, item)
        if item["kind"] == "branch" and item.get("with_worktree") and item["branch"] not in gone_worktrees:
            skipped.append(T["skipped"].format(what=what, why=why(cfg, "checked_out", detail="its worktree")))
            continue
        busy = recheck(cfg, item, survey, procs, used, regs, held)
        if busy:
            skipped.append(T["skipped"].format(what=what, why=busy))
            continue
        aid = new_id(cfg, item)
        try:
            info = write_archive(cfg, item, aid)
            sids = owners(cfg, item)
            act(cfg, item)
        except (OSError, RuntimeError, tarfile.TarError) as e:
            shutil.rmtree(tidy_dir(cfg, "archive", aid), ignore_errors=True)  # it stays, so does nothing of it
            skipped.append(T["skipped"].format(what=what, why=str(e).splitlines()[0] if str(e) else type(e).__name__))
            continue
        if item["kind"] in ("worktree", "gone") and item.get("branch"):
            gone_worktrees.add(item["branch"])
        entry = {"id": aid, "kind": item["kind"], "what": what, "restore": info["restore"], "at": info["at"]}
        log(cfg, dict(entry, archived=archive_words(cfg, item)))
        notify(cfg, sids, entry)
        done.append(T["did"].format(id=aid, what=f"{what} ({archive_words(cfg, item)})"))
    prune_notices(cfg, time.time())
    return done, skipped


def restore(cfg, aid):
    """Put an archived item back: the worktree at its path on its branch, its commits, changes and files; a branch;
    a registration. (ok, message)."""
    aid = os.path.basename(aid.rstrip("/"))
    d = tidy_dir(cfg, "archive", aid)
    info = read_json(os.path.join(d, "info.json"))
    if not info:
        return False, f"no archive {aid} under {tidy_dir(cfg, 'archive')}"
    k, repo = info["kind"], info.get("repo")
    bundle = os.path.join(d, "commits.bundle")
    if os.path.exists(bundle) and info.get("bundle_refs"):  # back as refs, every one, so gc keeps every commit
        r = git(repo, "fetch", "--no-write-fetch-head", bundle,
                f"refs/admiral-tidy/{aid}/*:refs/admiral-tidy/{aid}/*")
        if r.returncode != 0:
            return False, r.stderr.strip()
    head, branch = info.get("head"), info.get("branch")
    if k == "registration":
        reg = read_json(os.path.join(d, "registration.json"))
        if not reg:
            return False, f"{aid} holds no registration"
        write_json(registry.path_of(cfg, reg), reg)
        return True, text(cfg)["restored"].format(what=reg["who"])
    if branch:
        now = git(repo, "rev-parse", "--verify", "--quiet", "refs/heads/" + branch).stdout.strip()
        if now and now != head:  # made again since, and moved on: its changes were made against the old head
            return False, f"branch {branch} now points at {now[:10]}, not {head[:10]}: rename it, then restore again"
        if not now:
            r = git(repo, "branch", branch, head)
            if r.returncode != 0:
                return False, r.stderr.strip()
    if k == "branch":
        return True, text(cfg)["restored"].format(what=branch)
    path = info["path"]
    if os.path.exists(path):
        return False, f"{path} exists: move it aside first"
    r = git(repo, "worktree", "add", path, branch) if branch else git(repo, "worktree", "add", "--detach", path, head)
    if r.returncode != 0:
        return False, r.stderr.strip()
    patch = os.path.join(d, "changes.patch")
    if os.path.exists(patch) and os.path.getsize(patch):
        r = git(path, "apply", "--binary", "--index", patch)
        if r.returncode != 0:
            r = git(path, "apply", "--binary", patch)
        if r.returncode != 0:
            return False, f"the worktree is back, but its changes did not apply: {r.stderr.strip()} ({patch})"
    files = os.path.join(d, "files.tar.gz")
    if os.path.exists(files):
        problems = []
        try:  # the session's own files, links to anywhere among them: the tar filter, one member at a time
            with tarfile.open(files) as tar:
                for m in tar.getmembers():
                    try:
                        tar.extract(m, path, filter="tar")
                    except (OSError, tarfile.TarError) as e:
                        problems.append(f"{m.name}: {e}")
        except (OSError, tarfile.TarError) as e:
            problems.append(str(e))
        if problems:
            return False, f"the worktree is back, but not all its files unpacked ({files}): " + "; ".join(problems[:5])
    return True, text(cfg)["restored"].format(what=path + (f" [{branch}]" if branch else ""))


# ---- the report ----

def archive_size(cfg):
    n, total = 0, 0
    for d, _, fs in os.walk(tidy_dir(cfg, "archive")):
        if "info.json" in fs:
            n += 1
        for f in fs:
            try:
                total += os.lstat(os.path.join(d, f)).st_size
            except OSError:
                pass
    return n, total


def report(cfg, survey, every=False):
    T, lang = text(cfg), cfg.language
    n, total = archive_size(cfg)
    repos = ", ".join(survey.repos()) or "-"
    out = [T["head"].format(repos=repos, days=f"{cfg.tidy_quiet_s / 86400:g}", archive=tidy_dir(cfg, "archive"), n=n,
                            mb=round(total / 2**20, 1)), ""]
    for verdict, head in (("clear", "clear"), ("in_use", "in_use"), ("person", "person")):
        items = [i for i in survey.items if i["verdict"] == verdict]
        out.append(T[head].format(n=len(items)))
        if not items:
            out.append(T["none"])
        for kind in ("worktree", "gone", "branch", "registration"):
            group = [i for i in items if i["kind"] == kind]
            if not group:
                continue
            if verdict == "clear":
                out.append(f"  {T['kind'][kind]} ({len(group)})")
                shown = group if every else group[:EXAMPLES * 2]
                for i in shown:
                    note = archive_words(cfg, i)
                    if i.get("landed") is False and i.get("default"):
                        note += "; " + T["unlanded"].format(default=i["default"])
                    out.append(f"    {describe(cfg, i)}: {note}")
                if len(group) > len(shown):
                    out.append(T["more"].format(n=len(group) - len(shown)))
            else:  # by reason, the reason's kind, not its numbers
                out.append(f"  {T['kind'][kind]} ({len(group)})")
                by = {}
                for i in group:
                    by.setdefault(re.sub(r"\d+", "N", i["why"]), []).append(i)
                for reason, its in sorted(by.items(), key=lambda x: -len(x[1])):
                    names = [describe(cfg, i) for i in (its if every else its[:EXAMPLES])]
                    out.append(f"    {len(its)} × {its[0]['why'] if len(its) == 1 else reason}: " + ", ".join(names)
                               + ("" if every or len(its) <= EXAMPLES else " …"))
        out.append("")
    return "\n".join(out)


def detach(cfg):
    """Go on in a process of its own session, so the background job's next minute neither waits for this run nor
    stops it when the job ends. True in the parent, which returns at once."""
    if not hasattr(os, "fork"):
        return False
    if os.fork():
        return True
    os.setsid()
    err = open(tidy_dir(cfg, "last-error.txt"), "w")
    os.dup2(err.fileno(), 2)
    os.dup2(os.open(os.devnull, os.O_RDWR), 0)
    os.dup2(os.open(os.devnull, os.O_RDWR), 1)
    return False


class Busy(Exception):
    pass


def locked(cfg):
    os.makedirs(tidy_dir(cfg), exist_ok=True)
    fh = open(tidy_dir(cfg, ".lock"), "w")
    try:
        fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        fh.close()
        raise Busy()
    return fh


def main(cfg, args):
    T = text(cfg)
    if args.restore:
        ok, msg = restore(cfg, args.restore)
        print(msg)
        return 0 if ok else 1
    if args.auto:
        if not cfg.tidy_auto:
            return 0
        last = tidy_dir(cfg, "last-auto")
        try:
            if time.time() - os.path.getmtime(last) < AUTO_EVERY_S:
                return 0
        except OSError:
            pass
    try:
        lock = locked(cfg)
    except Busy:
        print(T["busy"])
        return 1
    with lock:
        if args.auto:
            with open(tidy_dir(cfg, "last-auto"), "w") as fh:  # first: a run that fails is not retried every minute
                fh.write(time.strftime("%Y-%m-%d %H:%M:%S\n"))
            if detach(cfg):
                return 0  # the parent: the background job goes on with its minute while the child tidies
        s = Survey(cfg).run()
        if not (args.apply or args.auto):
            print(report(cfg, s, every=args.all))
            return 0
        done, skipped = apply(cfg, s)
        summary = [T["applied"].format(n=len(done), s=len(skipped), log=tidy_dir(cfg, "log.jsonl"))] + done + skipped
        if args.auto:
            with open(tidy_dir(cfg, "last.txt"), "w", encoding="utf-8") as fh:
                fh.write(time.strftime("%Y-%m-%d %H:%M\n") + "\n".join(summary) + "\n")
        else:
            print("\n".join(summary))
    return 0
