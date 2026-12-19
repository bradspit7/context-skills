#!/usr/bin/env python
"""codex-page.py -- the website page step that hands Codex page work.

The user's website projects give Codex two jobs on substantial page work (the user's ruling,
2026-10-19/20, after a Codex second opinion, 20261020-212603-d7b6cb, section 3): the FULL ASSIGNMENT when a page is created or
substantially redesigned (a `codex-ask --kind ui` call in a plain sandbox copy of the page),
and a rendered ACCEPTANCE REVIEW after Claude integrates it (`codex-ask --kind review` with
desktop and mobile screenshots). This script decides when that step applies and builds what
the calls need; Codex itself is only ever started through codex-ask.py.

  python ~/.claude/codex-page.py classify [--repo DIR] [--base REF] [--head REF] [--site-root DIR]
  python ~/.claude/codex-page.py sandbox --page FILE [--repo DIR] [--ref REF] [--into site|integrated]
  python ~/.claude/codex-page.py shots (--root DIR --path page.html | --url URL) --out PREFIX
                                       [--allow-host HOST ...] [--timeout-ms MS]

classify   Which changed pages are a NEW page or a SUBSTANTIAL redesign (the step fires), and
           which are copy-level (it does not). Compares --base (default HEAD) with the working
           tree plus untracked files, or with --head when given. One line per changed page or
           stylesheet, then the verdict line:
             CODEX-PAGE FIRE pages=N ...      the step applies to the pages marked fire
             CODEX-PAGE SKIP ...              nothing changed is page-level work
           Each page line names its sandbox key and any logged Codex call for it
           (assignment=<call-id> / review=<call-id>, with its outcome or `outcome=PENDING`), so a
           page that already had its full assignment is not given another.
sandbox    A plain folder copy of one page and every local asset it references (stylesheets,
           scripts, images, fonts, and the url()s inside the copied stylesheets), outside any git
           repo, at ~/.claude/run/codex/pages/<key>/<into>/. With --into site it also writes
           BRIEF.md (the assignment skeleton); with --into integrated, REVIEW.md. The folder name
           is the key, so codex-ask logs the call under it and classify can find it later.
shots      Desktop (1440) and mobile (390) screenshots for --image: <out>-<width>-first.png, the
           first screen as the page loads, before any scroll (a bar the page shows only once
           the visitor scrolls is not on it), then numbered segments of 2400 px from the top,
           <out>-<width>-01.png to at most -12.png (28,800 px), the number padded to two
           digits so name order (a glob, sorted()) is capture order. A taller page is cut
           there and its line says what is left out:
             CODEX-PAGE shots width=<w> page_px=<h> covered_px=<c> TRUNCATED left_out_px=<h-c>
           Once a width's capture has succeeded, every numbered segment for the same --out and
           width that this run did not write (<out>-<width>-<digits>.png: an earlier run's
           past the new count, and the unpadded -1.png .. -12.png runs before 2026-11-08 wrote)
           is removed, each named on a `CODEX-PAGE removed` line, so a page that got shorter
           hands over none of the old page; no other file is touched, and a failed render
           removes nothing. --path is
           relative to --root with NO leading slash: Git Bash rewrites `/page.html` into a
           Windows path before Python sees it. A page that answers 4xx/5xx is no evidence
           (exit 2), never a screenshot. Requests and WebSockets go only to the page's own
           origin (scheme, host and port of the URL shot, as the browser spells it: 127.1 is
           127.0.0.1) and Google Fonts; everything else (Turnstile, a map iframe, a pixel, a
           socket) is aborted before it leaves, and one line names what was:
             CODEX-PAGE BLOCKED <n> request(s): <host> x<k>, ...
           (a blocked iframe renders as an empty box). A REDIRECT HOP is the exception: the
           route sees only a request's first URL, so when an allowed request redirects off the
           allowlist the browser follows it. That is reported, not stopped, on a second line:
             CODEX-PAGE NOT-BLOCKED <n> redirect hop(s) left the allowlist: <host> x<k>, ...
           Both lines are printed, 0 included. The allowlist is there so pages reach `load`
           and a retrying widget goes quiet; it is not a security boundary. --allow-host HOST
           lets one more exact host through, e.g. a production page's own CDN; for a --url
           that redirects to another origin, pass the final URL. It waits for `load` plus a
           short settle, never `networkidle`, which a widget that retries forever never
           reaches; --timeout-ms bounds the wait (default 60000).
           --lockdown is for a page nobody vetted, rendered outside the sandbox that wrote it
           (codex_see.py). The route cannot see WebRTC, WebTransport or a DNS lookup, and
           Playwright starts Chromium with --no-sandbox unless told otherwise, so it turns
           Chromium's own sandbox on, removes WebRTC from the page, serves a connect-src policy
           that limits WebTransport in the page and its workers to its own address and Google
           Fonts, and resolves only 127.0.0.1 and Google
           Fonts. This is hardening, not a proof that nothing can leave. It takes --root only and refuses
           --allow-host, since neither a --url's host nor an extra host would resolve. A browser
           that cannot start this way is NO-SHOTS, never a render with the sandbox off.
           Nothing here stops a <link rel=preconnect> to an IP address; on chromium-1243 it reached
           a test listener on neither an ordinary nor a --lockdown launch, so that is unproven.

Exit: 0 done (classify: FIRE or SKIP, read the verdict line), 2 cannot classify or cannot
render (never a pass), 3 policy refusal (sandbox inside a git repo), 64 usage error.
Thresholds are calibrated on the user's website repos' 2026-09-20..10-20 history (316 commits; the
calibration notes and tests/test-codex-page.py, which carries the fixtures, are kept in the central tooling
repo). The site-root folders classify tries first come from CODEX_PAGE_SITE_ROOTS (comma-separated,
default public,site,docs,www,dist); after them, any top-level folder holding an index.html. ASCII-only.
"""
import argparse
import difflib
import html.parser
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.parse
from datetime import datetime, timedelta, timezone

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import codex_budget as cb  # noqa: E402

EXIT_OK, EXIT_INVALID, EXIT_POLICY, EXIT_USAGE = 0, 2, 3, 64
# A modified page is a substantial redesign when at least TAG_MIN structural tokens (start
# tags with their classes, plus inline <style> declarations) changed AND they are TAG_FRAC of
# the page or number TAG_ABS (a new 50-token component is substantial on a long page too).
# Copy edits, fact refreshes and claim sweeps change text, not structure. Calibrated
# 2026-10-20 on 316 commits of the user's website repos.
TAG_MIN = 25
TAG_FRAC = 0.05
TAG_ABS = 50
# A stylesheet change is a restyle when this many declarations changed.
CSS_MIN = 40
LOOKBACK_DAYS = 45
PAGE_EXT = (".html", ".htm")
ASSET_ATTRS = {("link", "href"), ("script", "src"), ("img", "src"), ("img", "srcset"),
               ("source", "src"), ("source", "srcset"), ("video", "poster"), ("video", "src"),
               ("audio", "src"), ("image", "href"), ("use", "href"), ("object", "data")}
CSS_URL = re.compile(r"""url\(\s*(['"]?)([^'")]+)\1\s*\)|@import\s+(['"])([^'"]+)\3""", re.I)
SEG_PX = 2400
# 12 segments reach 28,800 px, so the tallest pages measured (2026-11-06, 390 wide: 28,232 and
# 23,289 px, then 43% and 52% captured at 5) fit whole. codex-ask passes each image as its own
# -i, with no count limit. A taller page is still cut, and its TRUNCATED line says what is left out.
# Segment names carry the number in two digits (_segment_path), so MAX_SEGS stays below 100.
MAX_SEGS = 12
# shots lets a request or WebSocket through only to the page's own origin, Google Fonts and
# the hosts --allow-host names: an ALLOWLIST (G#677), never a list of known third parties, so
# a widget nobody listed (Cloudflare Turnstile retrying forever on a localhost origin, a map
# iframe, a pixel) is aborted before it leaves and the page still reaches `load`. Hosts match
# exactly. A redirect hop from an allowed request is followed, and reported (NOT-BLOCKED):
# stopping it would need fetch+fulfill, which measured would break same-origin redirects.
SHOTS_ALLOW_HOSTS = ("fonts.googleapis.com", "fonts.gstatic.com")
# What the request route cannot stop. The UDP policy alone leaves WebRTC over TCP working and
# reaching any address a page names (Codex 20261106-110747-b66815, confirmed at a listener), and
# CSP's webrtc directive did not stop it on chromium-1243, so the page loses the APIs themselves.
# WebTransport is exposed in workers, which an init script never reaches (Codex
# 20261106-124457-cb0b83), so the snapshot server sends a connect-src policy instead, which a
# worker inherits or receives with its script. It limits WebTransport to the page's own address
# and Google Fonts rather than removing it, which is enough: neither is a place a page can send to
# (Codex 20261106-141927-fa67b4 on the first half). Fonts and the page's own requests are unaffected.
LOCKDOWN_CSP = "connect-src 'self' data: blob: " + " ".join("https://" + h for h in SHOTS_ALLOW_HOSTS)
LOCKDOWN_INIT = ("for (const n of ['RTCPeerConnection', 'webkitRTCPeerConnection']) "
                 "{ try { delete window[n]; } catch (e) {} }")
LOCKDOWN_ARGS = ("--force-webrtc-ip-handling-policy=disable_non_proxied_udp",
                 "--host-resolver-rules=MAP * ~NOTFOUND , EXCLUDE 127.0.0.1 , "
                 + " , ".join("EXCLUDE %s" % h for h in SHOTS_ALLOW_HOSTS))
DEFAULT_PORTS = {"http": 80, "https": 443}
WS_SCHEMES = {"ws": "http", "wss": "https"}
SETTLE_MS = 1500


def git(repo, *args, check=True):
    p = subprocess.run(["git", "-C", repo] + list(args), capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    if check and p.returncode != 0:
        raise RuntimeError("git %s: %s" % (" ".join(args), p.stderr.strip()[:300]))
    return p.stdout


def repo_top(path):
    try:
        return os.path.normpath(git(path, "rev-parse", "--show-toplevel").strip())
    except (RuntimeError, OSError):
        return None


def repo_name(repo):
    """The main repository's folder name, the same from any of its worktrees."""
    common = git(repo, "rev-parse", "--git-common-dir").strip()
    if not os.path.isabs(common):
        common = os.path.join(repo, common)
    common = os.path.normpath(common)
    return os.path.basename(os.path.dirname(common)) if os.path.basename(common) == ".git" \
        else os.path.basename(common)


def site_root_for(repo, rel_page):
    """The highest folder at or above the page (below the repo root) holding an index.html."""
    parts = rel_page.replace("\\", "/").split("/")[:-1]
    best = None
    for i in range(len(parts), 0, -1):
        cand = "/".join(parts[:i])
        if os.path.isfile(os.path.join(repo, cand, "index.html")):
            best = cand
    return best


# The folders detect_site_root tries first, in order: a project's own docroot name goes here (one site's
# docroot had an 8.3-style folder name, which the default list would only find in the fallback scan).
SITE_ROOT_CANDIDATES = tuple(n.strip() for n in os.environ.get(
    "CODEX_PAGE_SITE_ROOTS", "public,site,docs,www,dist").split(",") if n.strip())


def detect_site_root(repo):
    for cand in SITE_ROOT_CANDIDATES:
        if os.path.isfile(os.path.join(repo, cand, "index.html")):
            return cand
    for name in sorted(os.listdir(repo)):
        if not name.startswith(".") and os.path.isfile(os.path.join(repo, name, "index.html")):
            return name
    return None


def slug_of(rel):
    s = re.sub(r"\.(html?)$", "", rel.replace("\\", "/"), flags=re.I)
    s = re.sub(r"[^A-Za-z0-9]+", "-", s).strip("-").lower()
    return s[:90] or "index"


def key_for(repo, rel_in_site):
    return "%s--%s" % (repo_name(repo), slug_of(rel_in_site))


def pages_root():
    return os.path.join(cb.run_dir(), "pages")


# ---------------------------------------------------------------------------- structure

class _Tokens(html.parser.HTMLParser):
    """Start tags with their sorted classes, plus inline <style> declarations. Text, and the
    bodies of <script> blocks (JSON-LD included), are content and never become tokens."""
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out = []
        self._style = False

    def handle_starttag(self, tag, attrs):
        cls = sorted((dict(attrs).get("class") or "").split())
        self.out.append(tag + ("." + ".".join(cls) if cls else ""))
        if tag == "style":
            self._style = True

    def handle_endtag(self, tag):
        if tag == "style":
            self._style = False

    def handle_data(self, data):
        if self._style:
            self.out.extend("css:" + d for d in css_decls(data))


def css_decls(text):
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    return [re.sub(r"\s+", " ", t).strip() for t in re.split(r"[{};]", text) if t.strip()]


def structure(text):
    p = _Tokens()
    try:
        p.feed(text)
        p.close()
    except Exception:                         # html.parser is lenient; never let it crash a gate
        pass
    return p.out


def changed_count(a, b):
    sm = difflib.SequenceMatcher(None, a, b, autojunk=False)
    return sum(max(i2 - i1, j2 - j1) for op, i1, i2, j1, j2 in sm.get_opcodes() if op != "equal")


def text_lines_changed(a, b):
    sm = difflib.SequenceMatcher(None, a.splitlines(), b.splitlines(), autojunk=False)
    return sum(max(i2 - i1, j2 - j1) for op, i1, i2, j1, j2 in sm.get_opcodes() if op != "equal")


# ---------------------------------------------------------------------------- classify

def is_sandboxed(rel):
    return any(c.lower().startswith("sandbox") for c in rel.replace("\\", "/").split("/"))


def changed_files(repo, base, head):
    """[(status, old_path, new_path)] for files changed between base and head (or the
    working tree plus untracked files when head is None)."""
    args = ["diff", "--name-status", "-M", base] + ([head] if head else []) + ["--"]
    out = []
    for line in git(repo, *args).splitlines():
        f = line.split("\t")
        if not f or not f[0]:
            continue
        st = f[0][0]
        if st == "R" and len(f) >= 3:
            out.append(("R" + f[0][1:], f[1], f[2]))
        elif len(f) >= 2:
            out.append((st, f[1], f[1]))
    if head is None:
        for p in git(repo, "ls-files", "--others", "--exclude-standard").splitlines():
            if p.strip():
                out.append(("A", None, p.strip()))
    return out


def read_at(repo, ref, path):
    if ref is None:
        try:
            with open(os.path.join(repo, path), "r", encoding="utf-8", errors="replace") as fh:
                return fh.read()
        except OSError:
            return None
    p = subprocess.run(["git", "-C", repo, "show", "%s:%s" % (ref, path)], capture_output=True)
    return p.stdout.decode("utf-8", "replace") if p.returncode == 0 else None


def calls_for(key, now=None):
    """(latest ui call, latest review call) logged for this sandbox key, each as
    (id, outcome-or-None), within LOOKBACK_DAYS."""
    now = now or datetime.now(timezone.utc)
    recs = cb.load_records()
    outcomes = {r.get("id"): r.get("outcome") for r in recs if r.get("type") == "outcome"}
    best = {"ui": None, "review": None}
    for r in recs:
        if r.get("type") != "call" or r.get("project") != key or r.get("exit") != 0:
            continue
        kind = "ui" if r.get("kind") == "ui" else ("review" if str(r.get("kind", "")).startswith(
            "review") else None)
        if not kind:
            continue
        try:
            t = datetime.strptime(r.get("t", ""), "%Y-%m-%dT%H:%M:%S.%fZ").replace(tzinfo=timezone.utc)
        except ValueError:
            continue
        if now - t > timedelta(days=LOOKBACK_DAYS):
            continue
        if best[kind] is None or r.get("t", "") > best[kind][2]:
            best[kind] = (r.get("id"), outcomes.get(r.get("id")), r.get("t", ""))
    return best["ui"], best["review"]


def fmt_call(label, c):
    if not c:
        return "%s=none" % label
    return "%s=%s outcome=%s" % (label, c[0], c[1] or "PENDING")


def classify(a):
    repo = repo_top(a.repo)
    if not repo:
        print("CODEX-PAGE INVALID not a git repo: %s" % a.repo)
        return EXIT_INVALID
    base = a.base or "HEAD"
    try:
        git(repo, "rev-parse", "--verify", base + "^{commit}")
        if a.head:
            git(repo, "rev-parse", "--verify", a.head + "^{commit}")
        files = changed_files(repo, base, a.head)
    except RuntimeError as exc:
        print("CODEX-PAGE INVALID %s" % exc)
        return EXIT_INVALID
    root = (a.site_root or detect_site_root(repo) or "").replace("\\", "/").strip("/")
    if not root:
        print("CODEX-PAGE INVALID no site root found under %s (pass --site-root)" % repo)
        return EXIT_INVALID
    pre = root + "/"
    fired, scanned, skipped_sandbox = [], 0, 0
    for st, old, new in files:
        if not new.startswith(pre) or st == "D":
            continue
        rel = new[len(pre):]
        if is_sandboxed(rel):
            skipped_sandbox += 1
            continue
        low = new.lower()
        if low.endswith(PAGE_EXT):
            scanned += 1
            cur = read_at(repo, a.head, new)
            if cur is None:
                continue
            if st == "A":
                verdict, detail = "fire", "change=new"
            else:
                prev = read_at(repo, base, old) or ""
                ta, tb = structure(prev), structure(cur)
                n = changed_count(ta, tb)
                frac = n / float(max(len(ta), len(tb), 1))
                txt = text_lines_changed(prev, cur)
                big = n >= TAG_MIN and (frac >= TAG_FRAC or n >= TAG_ABS)
                if st.startswith("R") and n == 0:
                    verdict, detail = "skip", "change=rename"
                else:
                    verdict = "fire" if big else "skip"
                    detail = "change=%s structure=%d/%d (%.0f%%) text_lines=%d" % (
                        "redesign" if big else "copy", n, max(len(ta), len(tb)), 100 * frac, txt)
            key = key_for(repo, rel)
            ui, rv = calls_for(key)
            print("CODEX-PAGE %s page=%s %s key=%s %s %s" % (
                verdict, new, detail, key, fmt_call("assignment", ui), fmt_call("review", rv)))
            if verdict == "fire":
                fired.append(new)
        elif low.endswith(".css"):
            scanned += 1
            cur = read_at(repo, a.head, new) or ""
            prev = "" if st == "A" else (read_at(repo, base, old) or "")
            n = changed_count(css_decls(prev), css_decls(cur))
            verdict = "fire" if n >= CSS_MIN else "skip"
            print("CODEX-PAGE %s stylesheet=%s change=%s declarations=%d" % (
                verdict, new, "restyle" if verdict == "fire" else "tweak", n))
            if verdict == "fire":
                fired.append(new)
    scope = "base=%s head=%s site=%s scanned=%d sandbox_skipped=%d" % (
        base, a.head or "working-tree", root, scanned, skipped_sandbox)
    if fired:
        print("CODEX-PAGE FIRE pages=%d %s" % (len(fired), scope))
    else:
        print("CODEX-PAGE SKIP %s (%s)" % (scope, "no page or stylesheet changed" if not scanned
                                           else "copy-level changes only"))
    return EXIT_OK


# ---------------------------------------------------------------------------- sandbox

class _Assets(html.parser.HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.refs = []
        self._style = False

    def handle_starttag(self, tag, attrs):
        d = dict(attrs)
        for (t, at) in ASSET_ATTRS:
            if t == tag and d.get(at):
                if at == "srcset":
                    self.refs.extend(x.strip().split()[0] for x in d[at].split(",") if x.strip())
                else:
                    self.refs.append(d[at])
        if d.get("style"):
            self.refs.extend(m[1] or m[3] for m in CSS_URL.findall(d["style"]))
        if tag == "link" and "icon" in (d.get("rel") or "") and d.get("href"):
            self.refs.append(d["href"])
        if tag == "style":
            self._style = True

    def handle_endtag(self, tag):
        if tag == "style":
            self._style = False

    def handle_data(self, data):
        if self._style:
            self.refs.extend(m[1] or m[3] for m in CSS_URL.findall(data))


def local_ref(ref, from_rel):
    """The site-relative path of a local reference, or None for external/data/anchor refs."""
    ref = (ref or "").strip()
    if not ref or re.match(r"^(?:[a-z][a-z0-9+.-]*:|//|#)", ref, re.I):
        return None
    ref = ref.split("#")[0].split("?")[0]
    if not ref:
        return None
    if ref.startswith("/"):
        p = ref.lstrip("/")
    else:
        p = os.path.normpath(os.path.join(os.path.dirname(from_rel), ref)).replace("\\", "/")
    if p.startswith("../") or p == "..":
        return None
    return p


def build_sandbox(a):
    repo = repo_top(a.repo)
    if not repo:
        print("CODEX-PAGE INVALID not a git repo: %s" % a.repo)
        return EXIT_INVALID
    page_abs = os.path.normpath(os.path.join(repo, a.page)) if not os.path.isabs(a.page) \
        else os.path.normpath(a.page)
    rel_repo = os.path.relpath(page_abs, repo).replace("\\", "/")
    root = (a.site_root or site_root_for(repo, rel_repo) or detect_site_root(repo) or "")
    root = root.replace("\\", "/").strip("/")
    if not root or not rel_repo.startswith(root + "/"):
        print("CODEX-PAGE INVALID %s is not under a site root (pass --site-root)" % rel_repo)
        return EXIT_INVALID
    rel = rel_repo[len(root) + 1:]
    key = key_for(repo, rel)
    dest = os.path.join(pages_root(), key)
    holder = inside_git_repo(os.path.dirname(dest))
    if holder:
        print("CODEX-PAGE REFUSED the sandbox must be outside every git repo; %s is inside %s"
              % (dest, holder))
        return EXIT_POLICY
    ref = None if (a.into == "integrated" or not a.ref) else a.ref
    page_text = read_at(repo, ref, rel_repo)
    if page_text is None:
        print("CODEX-PAGE INVALID cannot read %s at %s" % (rel_repo, ref or "the working tree"))
        return EXIT_INVALID
    out = os.path.join(dest, a.into)
    if os.path.isdir(out):
        shutil.rmtree(out)
    os.makedirs(out)
    copied, missing, seen = 0, [], set()
    queue = [(rel, page_text, True)]
    while queue:
        cur_rel, text, is_page = queue.pop()
        target = os.path.join(out, cur_rel)
        os.makedirs(os.path.dirname(target), exist_ok=True)
        if is_page:
            with open(target, "w", encoding="utf-8", newline="") as fh:
                fh.write(text)
            p = _Assets()
            try:
                p.feed(text)
            except Exception:
                pass
            refs = p.refs
        else:
            refs = [m[1] or m[3] for m in CSS_URL.findall(text)]
        for r in refs:
            lr = local_ref(r, cur_rel)
            if not lr or lr in seen:
                continue
            seen.add(lr)
            src = os.path.join(repo, root, lr)
            if not os.path.isfile(src):
                missing.append(lr)
                continue
            dst = os.path.join(out, lr)
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.copyfile(src, dst)
            copied += 1
            if lr.lower().endswith(".css"):
                with open(src, "r", encoding="utf-8", errors="replace") as fh:
                    queue.append((lr, fh.read(), False))
    os.makedirs(os.path.join(dest, "shots"), exist_ok=True)
    # Slots only: a call in this sandbox counts as its source repo. The log's `project` stays the key.
    with open(os.path.join(dest, cb.SANDBOX_MARKER), "w", encoding="utf-8", newline="") as fh:
        json.dump({"source_repo": repo, "project_id": cb.project_id(repo), "key": key}, fh)
    brief = os.path.join(dest, "BRIEF.md" if a.into == "site" else "REVIEW.md")
    kept_brief = os.path.isfile(brief) and not a.force_brief
    if not kept_brief:
        with open(brief, "w", encoding="utf-8", newline="") as fh:
            fh.write((BRIEF if a.into == "site" else REVIEW).format(
                page=rel, key=key, cap="{:,} px".format(MAX_SEGS * SEG_PX)))
    else:
        with open(brief, "r", encoding="utf-8", errors="replace") as fh:
            heading = next((line.strip() for line in fh if re.match(r"^#{1,6}\s+\S", line)),
                           "(no heading)")
        modified = datetime.fromtimestamp(os.path.getmtime(brief), timezone.utc).strftime(
            "%Y-%m-%d %H:%M:%S UTC")
        print("CODEX-PAGE WARNING kept %s from an earlier assignment "
              "(mtime=%s; first heading: %s). Re-run sandbox with --force-brief "
              "to write a fresh skeleton." % (brief, modified, heading))
    brief_step = ("review and update %s for this assignment" if kept_brief
                  else "fill the TODOs in %s") % brief
    print("CODEX-PAGE sandbox=%s into=%s page=%s from=%s assets=%d missing=%d" % (
        dest, a.into, rel, ref or "working-tree", copied, len(missing)))
    for m in missing:
        print("CODEX-PAGE missing-asset %s" % m)
    shot = "python ~/.claude/codex-page.py shots --root \"%s\" --path %s --out \"%s\"" % (
        out, rel, os.path.join(dest, "shots", "before" if a.into == "site" else "after"))
    if a.into == "site":
        print("next: %s" % shot)
        print("next: %s, then in the BACKGROUND:" % brief_step)
        print("next: python ~/.claude/codex-ask.py --kind ui --cwd \"%s\" --prompt-file \"%s\""
              " --image <each shots/before-*.png>" % (dest, brief))
    else:
        print("next: screenshot the INTEGRATED page from the project's own preview server:")
        print("next: python ~/.claude/codex-page.py shots --url <preview URL of %s> --out \"%s\""
              % (rel, os.path.join(dest, "shots", "after")))
        print("next: %s, then in the BACKGROUND:" % brief_step)
        print("next: python ~/.claude/codex-ask.py --kind review --cwd \"%s\" --prompt-file \"%s\""
              " --image <each shots/after-*.png>" % (dest, brief))
    return EXIT_OK


def inside_git_repo(path):
    p = os.path.realpath(path)
    while True:
        if os.path.exists(os.path.join(p, ".git")):
            return p
        parent = os.path.dirname(p)
        if parent == p:
            return None
        p = parent


BRIEF = """# Codex full assignment: {page}

Sandbox key: `{key}`. Work ONLY inside `site/`. The page is `site/{page}`; its stylesheets,
scripts, images and fonts are copied beside it at their site paths. Root-relative links
(`/styles.css`) resolve against `site/`.

## The assignment

TODO(Claude): one paragraph. NEW page or SUBSTANTIAL REDESIGN, what the page is for, and that
Codex owns the whole design: layout, typography, spacing, image treatment, mobile behaviour,
generated supporting art. Leave a finished, working page at `site/{page}` (edit in place).

## The page's intended action

TODO(Claude): the one thing a visitor should do here (call, request a callback, book, find a
location) and where it must stay reachable on a phone.

## Approved business content (use only these facts)

TODO(Claude): every fact the page may state, each with its source (the live page, the
project's canonical facts file, a user answer). No new services, prices, hours, credentials,
coverage or payment terms, regulated claims or outcomes. Wording may change; facts may not.

## The project's own rules for this page

TODO(Claude): paste the rules that bind this page from the project's CLAUDE.md and rule files
(voice and copy rules, compliance fences, protected elements, the design system's tokens).

## The user's taste

TODO(Claude): pages or sections the user picked before, and what they said about them.

## Current screenshots

Attached as images: `shots/before-1440-*.png` (desktop) and `shots/before-390-*.png` (mobile).
`-first.png` is the first screen a visitor sees, as the page loads, before any scroll. The
numbered segments run down the page from the top, in order, to at most {cap}; in them a fixed
or sticky element (a header, a call bar) is painted once, where it sits with the page scrolled
to the top, so a bar that appears only after a scroll is in them but not in `-first.png`. A page
taller than {cap} is cut there: when the last segment ends before the page's footer, the rest of
the page is not shown.

## Images

Generated images are SUPPORTING art only. They must never stand in for the business's real
staff, premises or customers, and never show a customer outcome, a before/after,
or a result. Where identity matters, use the real photos already in `site/`. Design each
generated image for its slot: crop, focal point, room for text, aspect ratio, mobile crop.

## Your answer

List what you changed, every generated image and where it is used, and anything you could not
do with what this folder holds.
"""

REVIEW = """# Codex acceptance review: {page}

Sandbox key: `{key}`. Review only; change nothing.

- The integrated page as it now ships: `integrated/{page}` (with its assets).
- What it was built from: TODO(Claude): the picked candidate (`site/{page}` if Codex's own
  assignment was picked, else the path of the picked option) and the user's words choosing it.
- Attached screenshots of the INTEGRATED page: `shots/after-1440-*.png` (desktop) and
  `shots/after-390-*.png` (mobile). `-first.png` is the first screen a visitor sees, as the page
  loads, before any scroll. The numbered segments run down the page from the top, in order, to
  at most {cap}; in them a fixed or sticky element (a header, a call bar) is painted once, where
  it sits with the page scrolled to the top, so judge those from `-first.png` (a bar that appears
  only after a scroll is not on it). A page taller than {cap} is cut there: when the last segment
  ends before the page's footer, the rest of the page is not shown.
- The page's intended action: TODO(Claude).

Look at the rendered result against that reference: a cropped subject, text that cannot be
read, a decorative element that dominates, the intended action obscured or pushed down, a
mobile layout that lost its hierarchy, and anything the integration lost from the reference.
Screenshots cannot show keyboard use, form behaviour or submission; Claude checks those.
"""


# ---------------------------------------------------------------------------- shots

def _origin(url):
    """(scheme, host, port) of a URL, host lowercased and the default port written out;
    ws/wss read as http/https, so a WebSocket to the page's own host:port is its origin.
    ValueError on a malformed one (urlsplit's port check)."""
    u = urllib.parse.urlsplit(url)
    scheme = WS_SCHEMES.get(u.scheme.lower(), u.scheme.lower())
    return scheme, (u.hostname or "").lower(), u.port or DEFAULT_PORTS.get(scheme)


def _shots_allows(request_url, page_url, extra_hosts=()):
    """True when shots lets this request or WebSocket through: the page's own origin (scheme,
    host AND port of the URL being shot), Google Fonts, or a host --allow-host names, each
    matched exactly; data: and blob: URLs never leave the browser. Everything else is aborted.
    Pure: page_url must already be in the browser's spelling (_normalized_page_url), since
    requests arrive in it (http://127.1 -> 127.0.0.1, an IDN host -> its xn-- form)."""
    scheme = request_url.split(":", 1)[0].lower()
    if scheme in ("data", "blob"):
        return True
    try:
        req = _origin(request_url)
        own = _origin(page_url)
    except ValueError:
        return False
    if req == own:
        return True
    scheme, host = req[0], req[1]
    allowed = set(SHOTS_ALLOW_HOSTS) | {h.lower() for h in extra_hosts}
    return scheme in ("http", "https") and host in allowed


def _normalized_page_url(page, url):
    """The page URL as the browser itself spells it (`new URL(u).href`): http://127.1:8123/
    becomes http://127.0.0.1:8123/ and an IDN host its xn-- form. Requests reach the route in
    that spelling, so the origin they are compared with must be in it too. No request is made."""
    return page.evaluate("u => new URL(u).href", url)


def _host_label(url):
    try:
        scheme, host, port = _origin(url)
    except ValueError:
        return "(malformed url)"
    if not host:
        return scheme + ":"
    return host if port == DEFAULT_PORTS.get(scheme) else "%s:%s" % (host, port)


def _tally(counts, url):
    label = _host_label(url)
    counts[label] = counts.get(label, 0) + 1


def _host_counts(counts):
    return ", ".join("%s x%d" % (h, counts[h]) for h in sorted(counts))


def _blocked_line(blocked):
    """One line naming every aborted request and WebSocket by host, sorted; `BLOCKED 0` when
    none, never silence (a blocked map iframe renders as an empty box)."""
    n = sum(blocked.values())
    if not n:
        return "CODEX-PAGE BLOCKED 0 request(s)"
    return "CODEX-PAGE BLOCKED %d request(s): %s" % (n, _host_counts(blocked))


def _escaped_line(escaped):
    """One line naming every redirect hop that left the allowlist. The route sees only a
    request's FIRST url, so a hop from an allowed request is followed by the browser: it is
    reported here, not stopped. `NOT-BLOCKED 0` when none, never silence."""
    n = sum(escaped.values())
    if not n:
        return "CODEX-PAGE NOT-BLOCKED 0 redirect hop(s)"
    return "CODEX-PAGE NOT-BLOCKED %d redirect hop(s) left the allowlist: %s" % (n, _host_counts(escaped))


def _launch_options(lockdown):
    """pw.chromium.launch's keywords. Playwright passes --no-sandbox unless chromium_sandbox is
    True (measured 2026-11-06, chromium-1243), so an unvetted page needs it asked for."""
    return {"chromium_sandbox": True, "args": list(LOCKDOWN_ARGS)} if lockdown else {}


def _segment_path(out, width, n):
    """Segment n (from 1) for this --out and width: `<out>-<width>-NN.png`, n in two digits, so
    name order (the brief's `after-1440-*.png` glob, a runner's sorted(glob)) is capture order.
    Unpadded, -10 .. -12 sorted between -1 and -2 and Codex read the page out of order."""
    return "%s-%d-%02d.png" % (out, width, n)


def _stale_segments(out, width, segs):
    """Every numbered segment file for this --out and width that this run did not write: a name
    `<out>-<width>-<digits>.png` other than the `segs` names _segment_path gave it. That is an
    earlier run's segments past the new count, and every unpadded `-1.png` .. `-12.png` a run
    before the padding wrote (`-3.png` too when this run wrote `-03.png`). Nothing else matches:
    not a sibling prefix (after-old-1440-1.png beside --out after), another width, -first.png,
    or a name that is not all digits (after-1440-extra.png, after-1440-3x.png). Read from the
    folder, so a gap an earlier run left is found too."""
    folder, head = os.path.split("%s-%d-" % (out, width))
    head = os.path.normcase(head)
    mine = {os.path.normcase(os.path.basename(_segment_path(out, width, n))) for n in range(1, segs + 1)}
    try:
        names = os.listdir(folder or ".")
    except OSError:
        return []
    stale = []
    for name in sorted(names):
        norm = os.path.normcase(name)
        m = re.fullmatch(r"([0-9]+)\.png", norm[len(head):]) if norm.startswith(head) else None
        path = os.path.join(folder, name)
        if m and norm not in mine and os.path.isfile(path):
            stale.append(path)
    return stale


def _drop_stale_segments(out, width, segs):
    """Called only once this width's new capture has SUCCEEDED (a failed render leaves the old
    files, the last evidence there is). The brief attaches `shots/after-1440-*.png`, so a page
    that got shorter, or an earlier version's unpadded names, would otherwise hand Codex segments
    of a page that no longer exists. Each file is named as it goes; one that cannot be removed is
    named too, never silently kept."""
    for path in _stale_segments(out, width, segs):
        try:
            os.remove(path)
            print("CODEX-PAGE removed %s (an earlier run's segment; the page now has %d)" % (path, segs))
        except OSError as exc:
            print("CODEX-PAGE STALE-KEPT %s could not be removed (%s): it is an earlier run's segment, "
                  "not this page" % (path, exc.strerror or type(exc).__name__))


def shots(a):
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("CODEX-PAGE NO-SHOTS python playwright is not installed: no visual evidence obtained")
        return EXIT_INVALID
    server = None
    url = a.url
    if a.root:
        rel = a.path.replace("\\", "/")
        if re.match(r"^[A-Za-z]:/", rel):
            print("CODEX-PAGE NO-SHOTS --path %s is a Windows path, not one relative to --root (Git Bash "
                  "rewrites a leading-slash /page.html; pass page.html)" % a.path)
            return EXIT_USAGE
        if not os.path.isfile(os.path.join(a.root, rel.lstrip("/"))):
            print("CODEX-PAGE NO-SHOTS %s is not a file under %s: no visual evidence obtained" % (rel, a.root))
            return EXIT_INVALID
        import http.server
        import functools

        class Quiet(http.server.SimpleHTTPRequestHandler):
            def log_message(self, *args, **kw):
                pass

            def end_headers(self):
                if a.lockdown:
                    self.send_header("Content-Security-Policy", LOCKDOWN_CSP)
                super().end_headers()
        handler = functools.partial(Quiet, directory=a.root)
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        url = "http://127.0.0.1:%d/%s" % (server.server_port, rel.lstrip("/"))
    os.makedirs(os.path.dirname(os.path.abspath(a.out)) or ".", exist_ok=True)
    written = []
    blocked = {}
    escaped = {}
    routed = False
    page_url = None                           # url in the browser's spelling, set after launch

    def route(r):
        u = r.request.url
        try:
            if _shots_allows(u, page_url, a.allow_host):
                r.continue_()
            else:
                _tally(blocked, u)
                r.abort()
        except Exception:                     # the context closed under an in-flight request
            pass

    def ws_route(ws):
        u = ws.url
        try:
            if _shots_allows(u, page_url, a.allow_host):
                ws.connect_to_server()
            else:                             # left unconnected: close() here deadlocks the page
                _tally(blocked, u)
        except Exception:
            pass

    def on_request(req):
        # A redirect hop is never routed (the route sees a request's first url only): count
        # the ones that left the allowlist for the NOT-BLOCKED line.
        if req.redirected_from is not None and not _shots_allows(req.url, page_url, a.allow_host):
            _tally(escaped, req.url)
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(**_launch_options(a.lockdown))
            try:
                probe = browser.new_page()
                try:
                    page_url = _normalized_page_url(probe, url)
                finally:
                    probe.close()
                for width, height, mobile in ((1440, 900, False), (390, 844, True)):
                    # service_workers="block": a worker's own fetches would bypass the route.
                    ctx = browser.new_context(viewport={"width": width, "height": height},
                                              is_mobile=mobile, has_touch=mobile,
                                              service_workers="block")
                    if a.lockdown:
                        ctx.add_init_script(LOCKDOWN_INIT)
                    ctx.route("**/*", route)
                    ctx.route_web_socket("**/*", ws_route)
                    ctx.on("request", on_request)
                    routed = True
                    page = ctx.new_page()
                    # `load`, never `networkidle`: a widget that retries forever (Turnstile on a
                    # localhost origin) keeps the network busy, so networkidle never arrives.
                    resp = page.goto(url, wait_until="load", timeout=a.timeout_ms)
                    if resp is None or resp.status >= 400:
                        print("CODEX-PAGE NO-SHOTS %s answered %s: no visual evidence obtained" % (
                            url, resp.status if resp else "nothing"))
                        return EXIT_INVALID
                    page.evaluate("Promise.race([document.fonts.ready,"
                                  " new Promise(r => setTimeout(r, 5000))]).then(() => true)")
                    page.wait_for_timeout(SETTLE_MS)
                    page.add_style_tag(content="html{scroll-behavior:auto!important}")
                    vw = page.evaluate("window.innerWidth")
                    if not vw:
                        print("CODEX-PAGE NO-SHOTS zero-width viewport at %d: no visual evidence"
                              % width)
                        return EXIT_INVALID
                    # The first screen as it loads, BEFORE anything scrolls: a call bar a page
                    # shows only once the visitor scrolls is not on it (taken after the reveal
                    # loop, it was: 4 false findings of 50 in one review).
                    first = "%s-%d-first.png" % (a.out, width)
                    page.screenshot(path=first)
                    written.append(first)
                    total = page.evaluate("document.documentElement.scrollHeight")
                    y = 0
                    while y < total:                      # let scroll-reveal content resolve
                        page.evaluate("window.scrollTo(0, %d)" % y)
                        page.wait_for_timeout(120)
                        y += height
                    page.evaluate("window.scrollTo(0, 0)")
                    page.wait_for_timeout(400)
                    total = page.evaluate("document.documentElement.scrollHeight")
                    segs = min(MAX_SEGS, (total + SEG_PX - 1) // SEG_PX)
                    for i in range(segs):
                        h = min(SEG_PX, total - i * SEG_PX)
                        path = _segment_path(a.out, width, i + 1)
                        page.screenshot(path=path, full_page=True,
                                        clip={"x": 0, "y": i * SEG_PX, "width": width, "height": h})
                        written.append(path)
                    covered = min(total, segs * SEG_PX)
                    print("CODEX-PAGE shots width=%d page_px=%d covered_px=%d%s" % (
                        width, total, covered,
                        "" if covered >= total else " TRUNCATED left_out_px=%d" % (total - covered)))
                    _drop_stale_segments(a.out, width, segs)
                    ctx.close()
            finally:
                browser.close()
    except Exception as exc:
        print("CODEX-PAGE NO-SHOTS %s: %s (no visual evidence obtained)" % (type(exc).__name__,
                                                                             str(exc)[:200]))
        return EXIT_INVALID
    finally:
        if server:
            server.shutdown()
        if routed:
            print(_blocked_line(blocked))
            print(_escaped_line(escaped))
    for p in written:
        print("CODEX-PAGE image %s" % p)
    return EXIT_OK


def main(argv=None):
    p = argparse.ArgumentParser(description="The website page step that hands Codex page work.")
    sub = p.add_subparsers(dest="cmd")
    c = sub.add_parser("classify")
    c.add_argument("--repo", default=".")
    c.add_argument("--base")
    c.add_argument("--head")
    c.add_argument("--site-root")
    s = sub.add_parser("sandbox")
    s.add_argument("--page", required=True)
    s.add_argument("--repo", default=".")
    s.add_argument("--ref")
    s.add_argument("--site-root")
    s.add_argument("--into", choices=("site", "integrated"), default="site")
    s.add_argument("--force-brief", action="store_true")
    h = sub.add_parser("shots")
    h.add_argument("--root")
    h.add_argument("--path", default="index.html")
    h.add_argument("--url")
    h.add_argument("--out", required=True)
    h.add_argument("--allow-host", action="append", default=[], metavar="HOST",
                   help="let requests to this exact host through as well (repeatable), e.g. a "
                        "production page's own CDN; requests and WebSockets off the allowlist are "
                        "aborted (BLOCKED line), redirect hops off it are reported (NOT-BLOCKED line)")
    h.add_argument("--lockdown", action="store_true",
                   help="for a page nobody vetted: Chromium's sandbox on, no WebRTC, connections limited, and only "
                        "127.0.0.1 and Google Fonts resolve; --root only, no --allow-host")
    h.add_argument("--timeout-ms", type=int, default=60000, metavar="MS",
                   help="how long to wait for the page's load event (default 60000)")
    a = p.parse_args(argv)
    if a.cmd == "classify":
        return classify(a)
    if a.cmd == "sandbox":
        return build_sandbox(a)
    if a.cmd == "shots":
        if bool(a.root) == bool(a.url):
            print("shots takes --root DIR --path page.html, or --url URL", file=sys.stderr)
            return EXIT_USAGE
        if a.lockdown and (a.url or a.allow_host):
            print("shots --lockdown takes --root only, with no --allow-host: only 127.0.0.1 and "
                  "Google Fonts resolve under it", file=sys.stderr)
            return EXIT_USAGE
        bad = [h for h in a.allow_host if not re.fullmatch(r"[A-Za-z0-9.-]+", h)]
        if bad:
            print("shots --allow-host takes a bare host name (cdn.example.com), not %s" % bad[0],
                  file=sys.stderr)
            return EXIT_USAGE
        if a.timeout_ms <= 0:
            print("shots --timeout-ms must be positive (0 is Playwright's wait-forever)", file=sys.stderr)
            return EXIT_USAGE
        return shots(a)
    p.print_help()
    return EXIT_USAGE


if __name__ == "__main__":
    sys.exit(main())
