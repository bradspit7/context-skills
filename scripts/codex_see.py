"""codex_see.py -- Codex's eyes: screenshots on request while a `codex-ask --kind ui` job runs.

A browser Codex starts itself always dies in its Windows sandbox (`platform_channel.cc:108
Access is denied`), and each crash can put a modal on the user's screen. Codex CAN read a local
PNG in there, so a Watcher thread in codex-ask, outside the sandbox, renders on request through
`codex-page.py shots`. The client it writes to <cwd>/.render/<call-id>/see.py drops a request file
and prints the PNG paths, or one plain line saying why not. The prompt names the exact path:

  python .render/<call-id>/see.py site/page.html

Page jobs keep their site in <cwd>/site with root-relative links resolving against it (the BRIEF
in codex-page.py), so that is the root when it exists, else <cwd>.

A request is untrusted data from a sandboxed process and the watcher runs with full rights, so:
- it writes nothing under <cwd> once the job is running. Replies and PNGs go in the call folder,
  which the sandbox can read and not write, so a junction in .render/ has nothing to redirect.
  (Measured 2026-11-05, call 20261105-212853-c3a28d: the sandbox read a text file and viewed a PNG
  under ~/.claude/run/codex/calls/.) It never deletes a request either; a set of names remembers them.
- a page path is judged as text first, so a UNC path never reaches realpath (which would open
  a network connection with the user's credentials), then again once resolved.
- the render serves a private copy of the root taken by a walk that follows nothing and refuses
  on any link, so an asset behind a junction is not served and a link planted after the walk cannot
  reach the render. A swap during the walk itself can only make it copy a file the sandbox could
  already read. The copy sits in the temp folder, which the job cannot write: under calls/, a .jsonl
  in the site would be read as a Codex usage reading (codex_budget.newest_in_root).
- renders per job, requests per job, request size and render time are all capped, and the render's
  time starts before the snapshot. A refusal or a failed render is one line to Codex and never fails
  the job.

If Codex starts a browser anyway, the crash box is closed from here. The box belongs to csrss, so
a WM_CLOSE looked likely to be blocked. Measured 2026-11-05 on real crashes in the real sandbox:
with nobody closing it the box was still up after 2 seconds, and PostMessage returned true and it
was gone 6 ms later (call 20261105-213949-dd6503); the shipped sweep closed another with none left
(20261105-213831-876807). The crashed process exits 0x80000003 with it. So WM_CLOSE is the whole
mechanism, and only for a visible dialog with exactly this title. The box takes the foreground the
moment it appears, which nothing out here can stop, so the sweep is quick; PostMessage itself takes
no focus. The title names no job, so crash_windows in a call's record counts every such box seen
while that call ran, whichever job made it.

Each call has its own folder under .render/, so two jobs sharing a --cwd leave each other alone and
starting a job deletes nothing: .render/ is made if missing and otherwise left as found. If it or
the call's folder is a link or a file, or that folder already exists, there is no client and no
sentence, and the job runs as it would have. A hard-killed job's leftovers just stay.

stop() ends the render and everything it started. It returns only once the worker has ended; if the
worker truly cannot end in the join time, the counts say render_stuck: true rather than reading as a
clean stop, and if the process then exits first, that worker's private copy stays in the temp folder.

stop() then removes only what this watcher made, under exact known names, with plain non-recursive
unlink and rmdir: see.py, the request files it saw, and its own folders once empty. It never
recurses under <cwd>, because the sandbox can change anything there at any moment and this runs with
the user's rights: shutil.rmtree on Windows does not resist a junction swapped in after its checks
(shutil.rmtree.avoids_symlink_attacks is False), so a process still running could aim it at files
outside the workspace. What remains: a swap in that instant can at worst lose a file with one of
those exact names, or an empty folder named requests. A folder holding anything else simply stays,
so what Codex left there is not lost, and it is not in site/, so it does not reach what Claude
integrates. Two jobs overlapping can leave an empty .render/: the one that made it could not remove
it while the other was there, and the other did not make it. ASCII-only.
"""
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import threading
import time

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import codex_budget as cb  # noqa: E402

SEE_DIR = ".render"
MAX_RENDERS = 12            # a job's iterate-and-look budget, not a measured limit
MAX_REQUESTS = 64           # past this a job's requests get no answer at all
MAX_REQUEST_BYTES = 4096
MAX_SNAPSHOT_FILES = 20000
MAX_SNAPSHOT_DIRS = 20000
MAX_SNAPSHOT_BYTES = 500 * 1024 * 1024
SNAPSHOT_STOPPED = "the snapshot was stopped"
RENDER_TIMEOUT_S = 180      # the wall clock on one render, snapshot included; shots has no overall bound
PAGE_TIMEOUT_MS = 45000     # shots waits this long for a page's load event, per width
CLIENT_WAIT_S = 240         # past one render's bound, so a render's own failure line gets through
POLL_S = 0.5
JOIN_S = 30
SWEEP_S = 0.1
CRASH_TITLE = "chrome-headless-shell.exe - Application Error"
CRASH_CLASS = "#32770"      # the dialog class
WM_CLOSE = 0x0010
_REQUEST_NAME = re.compile(r"^[0-9a-f]{32}\.json$")
_TRUNCATED = re.compile(r"^CODEX-PAGE shots width=(\d+) page_px=(\d+) covered_px=(\d+) TRUNCATED")
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)     # never flash a console on the user's screen

if sys.platform == "win32":
    import ctypes
    from ctypes import wintypes
    _user32 = ctypes.WinDLL("user32", use_last_error=True)
    _ENUM_WINDOWS = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    _user32.EnumWindows.argtypes = [_ENUM_WINDOWS, wintypes.LPARAM]
    _user32.EnumWindows.restype = wintypes.BOOL
    _user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    _user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    _user32.IsWindowVisible.argtypes = [wintypes.HWND]
    _user32.IsWindowVisible.restype = wintypes.BOOL
    _user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    _user32.PostMessageW.restype = wintypes.BOOL

CLIENT = r'''#!/usr/bin/env python
"""See a page in this folder: python %(client)s site/page.html
Prints the desktop and phone screenshot PNGs to open, or one line saying why not."""
import json
import os
import sys
import time
import uuid

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

REPLIES = %(replies)s
WAIT_S = %(wait)d


def main(argv):
    if len(argv) != 2:
        print("usage: python %(client)s site/page.html")
        return 2
    name = uuid.uuid4().hex
    folder = os.path.join(os.path.dirname(os.path.abspath(__file__)), "requests")
    temp = os.path.join(folder, name + ".tmp")
    with open(temp, "w", encoding="utf-8", newline="") as fh:
        json.dump({"page": os.path.abspath(argv[1])}, fh)
    os.replace(temp, os.path.join(folder, name + ".json"))
    deadline = time.time() + WAIT_S
    while time.time() < deadline:
        try:
            with open(os.path.join(REPLIES, name + ".txt"), encoding="utf-8") as fh:
                text = fh.read()
        except OSError:
            time.sleep(0.5)
            continue
        print(text)
        return 0 if text.startswith("Screenshots of") else 1
    print("no render came back in %%d seconds, so carry on without one" %% WAIT_S)
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
'''


def top_windows():
    """[(hwnd, title, class, visible)] for every top-level window. Reading these sends the windows
    no message, so a hung one cannot hang this."""
    if sys.platform != "win32":
        return []
    found = []

    def one(hwnd, _param):
        title = ctypes.create_unicode_buffer(256)
        cls = ctypes.create_unicode_buffer(64)
        _user32.GetWindowTextW(hwnd, title, 256)
        _user32.GetClassNameW(hwnd, cls, 64)
        found.append((hwnd, title.value, cls.value, bool(_user32.IsWindowVisible(hwnd))))
        return True
    _user32.EnumWindows(_ENUM_WINDOWS(one), 0)
    return found


def is_crash_window(title, cls, visible):
    return title == CRASH_TITLE and cls == CRASH_CLASS and visible


def post_close(hwnd):
    return bool(_user32.PostMessageW(hwnd, WM_CLOSE, 0, 0)) if sys.platform == "win32" else False


def _is_link(st):
    return stat.S_ISLNK(st.st_mode) or bool(
        getattr(st, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def _real_dir(path):
    """A real folder here, not a link or junction to one somewhere else."""
    try:
        st = os.lstat(path)
    except OSError:
        return False
    return stat.S_ISDIR(st.st_mode) and not _is_link(st)


def _under(path, base):
    return os.path.normcase(path).startswith(os.path.normcase(base).rstrip("\\/") + os.sep)


def resolve_page(cwd, root, given):
    """(the page's path relative to root, None), or (None, why it is refused). Text checks come
    before anything touches the disk."""
    if not isinstance(given, str) or not given.strip() or "\0" in given or len(given) > 1024:
        return None, "the request names no page"
    full = os.path.normpath(os.path.join(cwd, given))
    realroot = os.path.realpath(root)
    if not (_under(full, root) or _under(full, realroot)):
        return None, "%s is outside %s" % (given, root)
    real = os.path.realpath(full)
    if not _under(real, realroot):
        return None, "%s resolves outside %s through a link" % (given, root)
    rel = os.path.relpath(real, realroot)
    if ":" in rel or not rel.lower().endswith(".html"):
        return None, "%s is not an .html page" % given
    try:
        st = os.lstat(real)
    except OSError:
        return None, "%s is not a file under %s" % (given, root)
    if not stat.S_ISREG(st.st_mode) or _is_link(st):
        return None, "%s is not a file under %s" % (given, root)
    return rel, None


def snapshot(root, dest, skip, halt, deadline):
    """Copy root's regular files into dest, following nothing. None, why it is refused, or
    SNAPSHOT_STOPPED once halt is set or deadline has passed; both are looked at for every folder
    and every entry in it. One copy already running cannot be interrupted (stop() reports that). A
    file held open (a dead browser's profile, say) is left out: the page can do without it."""
    def stopped():
        return halt.is_set() or time.time() > deadline

    def too_much():
        return "%s holds too much to render (over %d files, %d folders or %d MB)" % (
            root, MAX_SNAPSHOT_FILES, MAX_SNAPSHOT_DIRS, MAX_SNAPSHOT_BYTES // (1024 * 1024))
    files = size = dirs = 0
    stack = [(root, dest, True)]
    while stack:
        if stopped():
            return SNAPSHOT_STOPPED
        src, dst, top = stack.pop()
        os.makedirs(dst, exist_ok=True)
        try:
            with os.scandir(src) as it:
                for e in it:
                    if stopped():
                        return SNAPSHOT_STOPPED
                    if top and e.name in skip:
                        continue
                    try:
                        st = e.stat(follow_symlinks=False)
                    except OSError:
                        continue
                    if _is_link(st):
                        return "%s is a link, so nothing was rendered" % os.path.relpath(e.path, root)
                    if stat.S_ISDIR(st.st_mode):
                        dirs += 1
                        if dirs > MAX_SNAPSHOT_DIRS:
                            return too_much()
                        stack.append((e.path, os.path.join(dst, e.name), False))
                    elif stat.S_ISREG(st.st_mode):
                        files += 1
                        size += st.st_size
                        if files > MAX_SNAPSHOT_FILES or size > MAX_SNAPSHOT_BYTES:
                            return too_much()
                        try:
                            shutil.copyfile(e.path, os.path.join(dst, e.name), follow_symlinks=False)
                        except OSError:
                            pass
        except OSError:
            continue
    return None


def renderer_cmd():
    fake = cb.test_knob("CODEX_ASK_RENDERER")
    if fake:
        return [sys.executable, fake]
    script = os.path.join(os.path.dirname(os.path.abspath(__file__)), "codex-page.py")
    return [sys.executable, script] if os.path.isfile(script) else None


def _drop(folder, names=()):
    """Unlink these exact names in a folder, then rmdir it, ignoring failure and never recursing. A
    link in the folder's place loses only the link; a folder holding anything else stays."""
    if _real_dir(folder):
        for name in names:
            try:
                os.unlink(os.path.join(folder, name))
            except OSError:
                pass
    try:
        os.rmdir(folder)
    except OSError:
        pass


def _remove(path):
    """Remove a folder without following a link in it. A link in its place loses only the link.
    Recursive, so never under <cwd>: only for the private copy and the call folder (see above)."""
    try:
        st = os.lstat(path)
    except OSError:
        return
    if _is_link(st):
        try:
            os.rmdir(path)
        except OSError:
            try:
                os.unlink(path)
            except OSError:
                pass
    elif stat.S_ISDIR(st.st_mode):
        shutil.rmtree(path, ignore_errors=True)


def _kill_tree(proc):
    if proc is None or proc.poll() is not None:
        return
    if sys.platform == "win32":
        try:
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)], stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL, timeout=15,
                           creationflags=_NO_WINDOW)
        except (OSError, subprocess.SubprocessError):
            pass
    try:
        proc.kill()
        proc.wait(timeout=5)
    except (OSError, subprocess.SubprocessError):
        pass


class Watcher(object):
    def __init__(self, cwd, call_dir, renderer):
        self.cwd = cwd
        self.renderer = renderer
        self.call_id = os.path.basename(os.path.normpath(call_dir))
        self.folder = os.path.join(cwd, SEE_DIR)    # shared: only ever removed by who made it
        self.made_folder = False
        self.base = os.path.join(self.folder, self.call_id)
        self.requests = os.path.join(self.base, "requests")
        self.work = os.path.join(call_dir, "see")
        self.replies = os.path.join(self.work, "replies")
        site = os.path.join(cwd, "site")
        self.has_site = _real_dir(site)
        self.root = site if self.has_site else cwd
        self.skip = () if self.has_site else (SEE_DIR,)
        self.render_timeout = float(cb.test_knob("CODEX_ASK_RENDER_TIMEOUT_S") or RENDER_TIMEOUT_S)
        self.seen = set()
        self.attempts = self.renders = self.refused = self.failed = 0
        self.proc = None
        self.crash_seen = set()
        self.list_windows, self.close_window = top_windows, post_close
        self.halt = threading.Event()
        self.thread = threading.Thread(target=self._loop, name="codex-see", daemon=True)
        self.sweeper = threading.Thread(target=self._sweep_loop, name="codex-see-crash", daemon=True)

    def client(self):
        """The client's path as Codex is told it, relative to --cwd."""
        return "%s/%s/see.py" % (SEE_DIR, self.call_id)

    def write_client(self):
        """Raises OSError when .render/ or this call's folder in it cannot be ours. A .render/ that
        is here already is left as it is, whatever it holds; this call's folder must be new."""
        try:
            os.mkdir(self.folder)
            self.made_folder = True
        except FileExistsError:
            if not _real_dir(self.folder):
                raise OSError("%s is not a real folder" % self.folder)
        os.mkdir(self.base)
        os.mkdir(self.requests)
        os.makedirs(self.replies, exist_ok=True)
        with open(os.path.join(self.base, "see.py"), "x", encoding="ascii", newline="") as fh:
            fh.write(CLIENT % {"replies": ascii(self.replies), "wait": CLIENT_WAIT_S,
                               "client": self.client()})

    def sentence(self):
        """The one sentence the ui prompt gains, only once the client really exists."""
        if self.has_site:
            return ("To see your page, run `python %s site/your-page.html` and open the "
                    "desktop and phone PNGs it prints; .render/ is allowed even where you are told "
                    "to work only inside site/, and a browser you start yourself will crash in this "
                    "sandbox." % self.client())
        return ("To see your page, run `python %s your-page.html` and open the desktop "
                "and phone PNGs it prints; a browser you start yourself will crash in this "
                "sandbox." % self.client())

    def _loop(self):
        while not self.halt.is_set():
            try:
                self._poll()
            except Exception:       # a broken request or a full disk never touches the job
                pass
            self.halt.wait(POLL_S)

    def _crash_windows(self):
        return [w[0] for w in self.list_windows() if is_crash_window(w[1], w[2], w[3])]

    def _sweep(self):
        for hwnd in self._crash_windows():
            self.crash_seen.add(hwnd)
            self.close_window(hwnd)

    def _sweep_loop(self):
        while not self.halt.is_set():
            try:
                self._sweep()
            except Exception:
                pass
            self.halt.wait(SWEEP_S)

    def _poll(self):
        if not (_real_dir(self.folder) and _real_dir(self.base) and _real_dir(self.requests)):
            return
        with os.scandir(self.requests) as it:
            names = sorted(e.name for e in it
                           if _REQUEST_NAME.match(e.name) and e.name not in self.seen)
        for name in names:
            if self.halt.is_set():
                return
            self.seen.add(name)
            if len(self.seen) <= MAX_REQUESTS:
                try:
                    self._answer(name[:-5], os.path.join(self.requests, name))
                except Exception as exc:        # the client is waiting: it still gets its line
                    self.failed += 1
                    self._reply(name[:-5], "render failed: %s" % type(exc).__name__)

    def _reply(self, reply_id, text):
        temp = os.path.join(self.replies, reply_id + ".tmp")
        with open(temp, "w", encoding="utf-8", newline="") as fh:
            fh.write(text)
        os.replace(temp, os.path.join(self.replies, reply_id + ".txt"))

    def _refuse(self, reply_id, why):
        self.refused += 1
        self._reply(reply_id, "refused: " + why)

    def _answer(self, reply_id, path):
        try:
            st = os.lstat(path)
            if not stat.S_ISREG(st.st_mode) or _is_link(st) or st.st_size > MAX_REQUEST_BYTES:
                return self._refuse(reply_id, "the request file is not a small plain file")
            with open(path, "rb") as fh:
                req = json.loads(fh.read(MAX_REQUEST_BYTES).decode("utf-8"))
        except (OSError, ValueError):
            return self._refuse(reply_id, "the request file could not be read")
        page = req.get("page") if isinstance(req, dict) else None
        rel, why = resolve_page(self.cwd, self.root, page)
        if why:
            return self._refuse(reply_id, why)
        if self.attempts >= MAX_RENDERS:
            return self._refuse(reply_id, "this job has used its %d renders" % MAX_RENDERS)
        self._render(reply_id, rel, page)

    def _render(self, reply_id, rel, page):
        self.attempts += 1
        folder = os.path.join(self.work, "%02d" % self.attempts)
        os.makedirs(folder, exist_ok=True)
        deadline = time.time() + self.render_timeout
        copy = tempfile.mkdtemp(prefix="codex-see-")
        try:
            why = snapshot(self.root, copy, self.skip, self.halt, deadline)
            if why == SNAPSHOT_STOPPED:
                rc, late = None, not self.halt.is_set()
            elif why:
                self.attempts -= 1
                _remove(folder)
                return self._refuse(reply_id, why)
            else:
                rc, late = self._run_renderer(copy, folder, rel, deadline)
        finally:
            _remove(copy)
        if self.halt.is_set():
            return None
        lines = _read_lines(os.path.join(folder, "shots.log"))
        images = [ln.split(" ", 2)[2] for ln in lines if ln.startswith("CODEX-PAGE image ")]
        images = [p for p in images if os.path.isfile(p)]
        if rc == 0 and images:
            self.renders += 1
            return self._reply(reply_id, _good_reply(page, images, lines))
        self.failed += 1
        said = [ln for ln in lines if "NO-SHOTS" in ln]
        reason = ("it ran past %d seconds" % self.render_timeout if late
                  else (said[-1] if said else "the renderer exited %s with no images" % rc))
        return self._reply(reply_id, "render failed: %s" % reason)

    def _run_renderer(self, copy, folder, rel, deadline):
        """(its exit code, whether it ran past the deadline). Starts nothing once halted."""
        argv = self.renderer + ["shots", "--root", copy, "--path", rel.replace("\\", "/"),
                                "--out", os.path.join(folder, "shot"), "--lockdown",
                                "--timeout-ms", str(PAGE_TIMEOUT_MS)]
        with open(os.path.join(folder, "shots.log"), "w", encoding="utf-8", newline="") as out:
            if self.halt.is_set():
                return None, False
            self.proc = subprocess.Popen(argv, stdout=out, stderr=subprocess.STDOUT,
                                         stdin=subprocess.DEVNULL, creationflags=_NO_WINDOW)
        late = False
        try:
            while self.proc.poll() is None:
                if self.halt.is_set() or time.time() > deadline:
                    late = not self.halt.is_set()
                    _kill_tree(self.proc)
                    break
                self.halt.wait(0.1)
            return self.proc.poll(), late
        finally:
            self.proc = None

    def _clean(self):
        """Only what this watcher made, by exact name and never recursively (see above). seen is
        copied because a worker that would not end could still be adding to it."""
        if _real_dir(self.folder):
            if _real_dir(self.base):
                _drop(self.requests, sorted(self.seen))
            _drop(self.base, ("see.py",))
        if self.made_folder:
            _drop(self.folder)

    def stop(self):
        """End the watcher and anything it started, then take back what it made. Its counts, which
        say render_stuck when the worker has not ended by the last join."""
        self.halt.set()
        self.thread.join(JOIN_S)
        if self.thread.is_alive():
            _kill_tree(self.proc)
            self.thread.join(JOIN_S)
        self.sweeper.join(JOIN_S)
        left = 0
        try:
            self._sweep()                   # a crash in the job's last moments
            if self._crash_windows():
                time.sleep(0.5)
                left = len(self._crash_windows())
        except Exception:
            pass
        self._clean()
        return {"renders": self.renders, "render_refused": self.refused,
                "render_failed": self.failed, "crash_windows": len(self.crash_seen),
                "crash_windows_left": left, "render_stuck": self.thread.is_alive()}


def _read_lines(path):
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            return fh.read().splitlines()
    except OSError:
        return []


def _good_reply(page, images, log_lines=()):
    lines = ["Screenshots of %s. -first is the first screen a visitor sees, before any scroll; the "
             "numbered ones run down the page from the top in segments, where a fixed bar shows once. "
             "When they stop short of the bottom, a line below says how much is left out." % page]
    for label, width in (("desktop", "-1440-"), ("phone", "-390-")):
        lines += ["%s %s" % (label, p) for p in images if width in os.path.basename(p)]
    for ln in log_lines:            # shots' segments stop at a cap: what they leave out must be said
        m = _TRUNCATED.match(ln)
        if m:
            lines.append("The %s page is %s px tall and these show only its top %s px. Its bottom %d px "
                         "are left out." % ("desktop" if m.group(1) == "1440" else "phone", m.group(2),
                                            m.group(3), int(m.group(2)) - int(m.group(3))))
    return "\n".join(lines)


def start(cwd, call_dir):
    """A running Watcher, or None when the client could not be written. Then the prompt says
    nothing about it, and the job runs as it would have."""
    try:
        renderer = renderer_cmd()
        if not renderer:
            return None
        w = Watcher(cwd, call_dir, renderer)
        w.write_client()
    except (OSError, ValueError):
        return None
    w.thread.start()
    w.sweeper.start()
    return w
