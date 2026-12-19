"""git_child_env.py -- the environment a git child runs with, and the guard around `git init` in a copy.

A library (no command line). The installer copies every scripts/*.py flat into ~/.claude/, so the live copy
is ~/.claude/git_child_env.py; a caller imports it as a sibling:

    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from git_child_env import git_child_env, init_own_repo

WHY. `git -C <dir>` trusts git to find <dir>'s OWN repository, and the inherited environment overrules it. A
git hook run from a LINKED worktree exports GIT_DIR (`<repo>/.git/worktrees/<name>`) and GIT_INDEX_FILE, and
every child it starts inherits them: a selftest that runs `git init` and `git add -A` in its own temp dir then
re-initialises the real repository instead (with no work tree named, init writes core.bare=true into the
SHARED .git/config, and git fails in every worktree) and stages the temp dir's files into the commit. A plain
clone exports no GIT_DIR to its hooks, so a test built in a plain clone cannot see this. The second route to
the same harm is a `.git` that is a FILE: in a linked worktree `.git` is one line, `gitdir: <real>/.git/
worktrees/<name>`, so a copy of the tree's root files carries the pointer, and git run in the copy answers
for the real repository.

WHAT IT GIVES.
  repo_env_vars()            the variables that bind git to one repository: what `git rev-parse
                             --local-env-vars` prints (what `git submodule` unsets before it enters another
                             repo), asked once per process, never fewer than GIT_REPO_ENV_FLOOR.
  git_child_env(env, **kw)   `env` (default: this process's) minus those variables, compared without regard
                             to case (Windows environment keys are case-insensitive), plus `kw`.
  init_own_repo(root)        `git init` in `root` with that environment, refusing a `root` that already holds
                             a `.git` (file or directory) BEFORE init runs, and raising AFTER it unless
                             `git rev-parse --absolute-git-dir` is root's own `.git`.
"""
import os
import subprocess

# The floor holds even when git cannot be asked: the three a hook exports, and the rest of the names that point
# git at another repository's objects, index or namespace.
GIT_REPO_ENV_FLOOR = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_OBJECT_DIRECTORY",
                      "GIT_ALTERNATE_OBJECT_DIRECTORIES", "GIT_COMMON_DIR", "GIT_NAMESPACE", "GIT_PREFIX")
_repo_env_vars = None   # memo: derived once per process

BEFORE_INIT = "before-init"
AFTER_INIT = "after-init"


class ForeignGitDir(RuntimeError):
    """`git init` in a copy would answer, or did answer, for a repository other than the copy's own.
    `stage` says which check refused: BEFORE_INIT (git init never ran) or AFTER_INIT."""

    def __init__(self, stage, message):
        RuntimeError.__init__(self, message)
        self.stage = stage


def _without(env, names):
    drop = {n.upper() for n in names}
    return {k: v for k, v in env.items() if k.upper() not in drop}


def repo_env_vars():
    """The variables that bind a git call to one repository (see the module docstring), upper-cased."""
    global _repo_env_vars
    if _repo_env_vars is None:
        names = set(GIT_REPO_ENV_FLOOR)
        try:
            probe_env = _without(os.environ, GIT_REPO_ENV_FLOOR)
            r = subprocess.run(["git", "rev-parse", "--local-env-vars"], env=probe_env, capture_output=True,
                               encoding="utf-8", errors="replace", timeout=60)
            if r.returncode == 0:
                names |= set(r.stdout.split())
        except (OSError, subprocess.SubprocessError):
            pass   # git could not be asked: every git call fails anyway, and the floor still holds
        _repo_env_vars = frozenset(n.upper() for n in names)
    return _repo_env_vars


def git_child_env(env=None, **extra):
    """The environment a git child runs with: `env` (default: this process's) minus every repo-binding
    variable, whatever its case, then `extra` (the caller's explicit choice, applied after the scrub).
    Everything else -- PATH, HOME, GIT_CEILING_DIRECTORIES -- passes."""
    child = _without(os.environ if env is None else env, repo_env_vars())
    child.update(extra)
    return child


def _same_path(a, b):
    try:
        return os.path.samefile(a, b)     # %TEMP% can be an 8.3 short path: never compare the strings
    except OSError:
        return False


def check_own_git_dir(root, env=None, timeout=120):
    """Raise ForeignGitDir(AFTER_INIT) unless git, run in `root` with git_child_env(env), answers for
    root's own `.git` directory. Returns that git dir."""
    root = str(root)
    dot = os.path.join(root, ".git")
    r = subprocess.run(["git", "-C", root, "rev-parse", "--absolute-git-dir"], env=git_child_env(env),
                       capture_output=True, encoding="utf-8", errors="replace", timeout=timeout)
    own = (r.stdout or "").strip()
    if r.returncode != 0 or not own or not os.path.isdir(dot) or not _same_path(own, dot):
        raise ForeignGitDir(AFTER_INIT, "git in %s answers for %r, not for its own .git (rc=%d %s): stop before "
                            "anything is added" % (root, own, r.returncode, (r.stderr or "").strip()))
    return own


def init_own_repo(root, *init_args, env=None, timeout=120):
    """`git init -q [init_args]` in `root` (a copy of a tree, or a scratch dir), guarded both sides.

    Before: refuse (ForeignGitDir, stage BEFORE_INIT, git never runs) when `root/.git` exists as a file OR a
    directory or a dangling link: a copied linked-worktree pointer would make init answer for the real repo.
    After: check_own_git_dir(root). Returns root's own git dir. Every git call runs with git_child_env(env)."""
    root = str(root)
    dot = os.path.join(root, ".git")
    if os.path.lexists(dot):
        kind = "directory" if os.path.isdir(dot) else "file"
        raise ForeignGitDir(BEFORE_INIT, "%s already holds a .git %s before git init: a copied .git answers for "
                            "another repository, so nothing was run" % (root, kind))
    r = subprocess.run(["git", "-C", root, "init", "-q"] + list(init_args), env=git_child_env(env),
                       capture_output=True, encoding="utf-8", errors="replace", timeout=timeout)
    if r.returncode != 0:
        raise RuntimeError("git init failed in %s (rc=%d): %s" % (root, r.returncode, (r.stderr or "").strip()))
    return check_own_git_dir(root, env=env, timeout=timeout)
