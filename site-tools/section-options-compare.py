#!/usr/bin/env python
"""section-options-compare.py -- write a section-options run's compare.json for compare-choices.py.

Shared website tool, installed at ~/.claude/site-tools/. The section-options workflow builds the comparison
manifest in code, but a workflow cannot write a file: a relay agent copies the manifest into a draft with
the Write tool, and an agent's copy of a long JSON object can drift. So the workflow also computes the
draft's digest (FNV-1a 32 over the UTF-8 of JSON.stringify(manifest)) and this script refuses a draft whose
compact re-serialization does not hash to it. A transcription error is caught here, never served.

  python ~/.claude/site-tools/section-options-compare.py DRAFT --digest HEX --out COMPARE_JSON [--root DIR]
  python ~/.claude/site-tools/section-options-compare.py --selftest

DRAFT is compare-choices' manifest (see compare-choices.py's docstring) without "base" and without the
decision's "pages", plus one private key the workflow fills and this script removes:

  "_so": {"replace_id": "callback-box",    the id of the element an option replaces (or "replace_text":
                                             an exact substring, line endings ignored, as compare-choices
                                             matches it; replace_id wins when both are given)
          "page": "/locations/x.html",     optional: the page shown first (must carry the element once)
          "at": "[id^=\\"callback-box\\"]", optional: the selector each frame scrolls to (default: that, for
                                             replace_id; none for replace_text)
          "rollout_pages": 4,              optional: how many of the pages carrying it the decision shows
          "port_wrap": "fullspan",          optional: one of the project's port_wraps
          "reference": "site/x.html"}      optional: the locked markup; a dirty one is a WARNING

A choice may carry "_caution": the caution for the user, kept whole at the end of its text while the text is cut
to compare-choices' 60 words (the pitch gives way first).

What it fills in: "base" = {repo: the git top level, pin: HEAD's sha (never "HEAD"), site_root: the
project's docroot}; the decision's "pages" = every docroot page whose HTML carries the element exactly once
(the pages a rollout touches), `page` first, the first rollout_pages of them, each with q=at=<selector>;
every fragment choice's replace_id / replace_text; and, for a port wrap, a "js" per fragment choice that
gives the option's host the wrap's class, removes the wrap's `remove` element from that host, and inlines
the sheet's rule when the page does not link the sheet (Keep as is gets none: it shows the page as it is).

A folder choice (Codex's take: the codex-page.py sandbox's site/ folder, under ~/.claude/run/ on THIS machine
only) whose folder is outside the repo is copied into <the folder holding COMPARE_JSON>/<choice id>-site/ and
named by that relative path, so a committed compare.json serves on any machine (2026-11-12: two
runs built on one machine were refused on the other). The copy holds every page in the folder, every
file its map names, and every other file that differs from the pinned docroot's copy (a text file compared with
line endings ignored, any other byte for byte); the rest falls back to the base, as it did from the folder. A
re-run replaces the copy whole, staged first, so a copy that fails half way leaves the earlier copy and
compare.json as they were. A map target written as an absolute path inside the folder is named relative to it.
A folder already inside the repo stays where it is, named relative to COMPARE_JSON. A folder that is missing,
or a choice id that is not letters, digits, - or _, refuses.

Then it runs `compare-choices.py check` on the result and prints ONE JSON line: ok, compare, pin, pages,
rolloutPages (every page carrying the element, not only the shown ones), warnings, portWrapUnhosted (null with no
port wrap, else the shown pages where no host element encloses the section: their frames are NOT widened), copied
(one {choice, from, to, files, unchanged} per folder copied: to is repo-relative, files the count copied,
unchanged the count left to the base), check, checkTail, serve. The element is found as compare-choices finds
replace_id (html.parser), so a data-id, a comment or script text never counts and an uppercase ID or a character
reference does.

Exit 0 written and checked; 2 refused (one SECTION-OPTIONS-COMPARE REFUSED line each; nothing is written)
or compare-choices' check refused the result (compare.json is left for the reader, ok false); 64 usage.
"""
import sys
if hasattr(sys.stdout, "reconfigure"):  # cp1252 consoles crash on non-ASCII output (#244)
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

import argparse
import html.parser
import importlib.util
import json
import os
import re
import shutil
import subprocess
import tempfile
import urllib.parse

EXIT_OK, EXIT_INVALID, EXIT_USAGE = 0, 2, 64
MAX_WORDS = 60  # compare-choices' cap on a choice's text
DEFAULT_ROLLOUT = 4
SO_KEYS = ("replace_id", "replace_text", "page", "at", "rollout_pages", "port_wrap", "reference")
HERE = os.path.dirname(os.path.abspath(__file__))
# A folder choice's copy (folder_copy): every page is copied; a file of these kinds that differs from the pinned
# base only in its line endings is not (a checkout's CRLF against the stored LF renders the same).
PAGE_EXT = (".html", ".htm")
TEXT_EXT = (".html", ".htm", ".css", ".js", ".mjs", ".cjs", ".svg", ".json", ".txt", ".xml", ".md", ".map",
            ".webmanifest")
CHOICE_ID = re.compile(r"[A-Za-z0-9_-]+")


class Refused(Exception):
    pass


def fnv1a32(text):
    """FNV-1a 32 over the UTF-8 bytes of `text`, as 8 lowercase hex digits (the workflow's digest)."""
    h = 0x811C9DC5
    for b in text.encode("utf-8"):
        h = ((h ^ b) * 0x01000193) & 0xFFFFFFFF
    return "%08x" % h


def canonical(obj):
    """What JSON.stringify(obj) prints for the plain JSON a manifest holds (strings, ints, booleans, null,
    arrays, objects in insertion order): compact separators, non-ASCII as is."""
    return _LONE_SURROGATE.sub(lambda m: "\\u%04x" % ord(m.group(0)),
                               json.dumps(obj, ensure_ascii=False, separators=(",", ":")))


# JSON.stringify writes a lone UTF-16 surrogate as a lowercase \udXXX escape (well-formed JSON.stringify, ES2019);
# json.dumps(ensure_ascii=False) writes the code point itself, which UTF-8 cannot encode (Codex
# 20261101-203844-4bb4ff #9: a title cut inside an emoji's surrogate pair crashed the digest).
_LONE_SURROGATE = re.compile(u"[\ud800-\udfff]")


def _measure():
    """section-options-measure.py beside this file (load_site, wrap_spec, port_wrap_css)."""
    spec = importlib.util.spec_from_file_location("section_options_measure",
                                                  os.path.join(HERE, "section-options-measure.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def compare_choices_path():
    """~/.claude/compare-choices.py when installed (beside ~/.claude/site-tools/), skills/design-variants/scripts/
    in the repo."""
    for p in (os.path.join(os.path.dirname(HERE), "compare-choices.py"),
              os.path.join(os.path.dirname(HERE), "skills", "design-variants", "scripts", "compare-choices.py")):
        if os.path.isfile(p):
            return p
    return None


def git(root, *argv):
    r = subprocess.run(["git", "-C", root] + list(argv), capture_output=True, text=True, encoding="utf-8",
                       errors="replace")
    if r.returncode != 0:
        raise Refused("git %s failed in %s: %s" % (" ".join(argv), root, (r.stderr or "").strip()[:200]))
    return r.stdout


def words(text):
    return text.split()


def fit_text(pitch, caution):
    """The choice text: the pitch cut to the words the caution leaves, then the caution whole. A caution that
    alone runs past the cap is cut too (returned flag True: the caller warns that the full one is in the run's
    report)."""
    pw, cw = words(pitch or ""), words(caution or "")
    cut = False
    if len(cw) > MAX_WORDS:
        cw, pw, cut = cw[:MAX_WORDS - 1] + ["..."], [], True
    room = MAX_WORDS - len(cw)
    if len(pw) > room:
        pw = pw[:max(room - 1, 0)] + (["..."] if room > 0 else [])
    return " ".join(pw + cw), cut


_TITLE_RE = re.compile(r"<title\b[^>]*>(.*?)</title\s*>", re.I | re.S)


def page_url(docroot, path):
    """The URL path compare-choices serves `path` (a file under docroot) at: /d/ for d/index.html, else /x.html."""
    rel = os.path.relpath(path, docroot).replace(os.sep, "/")
    if rel == "index.html":
        return "/"
    if rel.endswith("/index.html"):
        return "/" + rel[:-len("index.html")]
    return "/" + rel


VOID_TAGS = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track",
             "wbr"}


class _IdScan(html.parser.HTMLParser):
    """Every element whose id attribute is `target`, read as compare-choices finds replace_id (html.parser: attribute
    names lowercased, character references decoded, comments and script text never taken for markup), and for each
    whether an element of class `host` is among its open ancestors (Codex 20261101-203844-4bb4ff #1 and #5)."""

    def __init__(self, target, host=None):
        super().__init__(convert_charrefs=True)
        self.target, self.host, self.stack, self.found = target, host, [], []

    def _hit(self, attrs):
        if dict(attrs).get("id") == self.target:
            self.found.append(bool(self.host) and any(self.host in cls for _, cls in self.stack))

    def handle_starttag(self, tag, attrs):
        self._hit(attrs)
        if tag not in VOID_TAGS:
            self.stack.append((tag, (dict(attrs).get("class") or "").split()))

    def handle_startendtag(self, tag, attrs):
        self._hit(attrs)

    def handle_endtag(self, tag):
        for i in range(len(self.stack) - 1, -1, -1):
            if self.stack[i][0] == tag:
                del self.stack[i:]
                break


def id_scan(html_text, replace_id, host=None):
    """[hosted, ...] for every element whose id is `replace_id` (hosted: a `host`-classed ancestor encloses it)."""
    p = _IdScan(replace_id, host)
    p.feed(html_text)
    p.close()
    return p.found


def element_count(html_text, replace_id=None, replace_text=None):
    if replace_id is not None:
        return len(id_scan(html_text, replace_id))
    # Line endings ignored on both sides (a CRLF reads as an LF), as compare-choices matches a replace_text.
    return html_text.replace("\r\n", "\n").count(replace_text.replace("\r\n", "\n"))


def rollout_pages(docroot, replace_id=None, replace_text=None):
    """[(url, name)] of every docroot page carrying the element exactly once, sorted by URL."""
    found = []
    for dirpath, dirnames, filenames in os.walk(docroot):
        dirnames[:] = sorted(d for d in dirnames if not d.startswith("."))
        for fn in sorted(filenames):
            if not fn.lower().endswith((".html", ".htm")):
                continue
            path = os.path.join(dirpath, fn)
            try:
                with open(path, encoding="utf-8", errors="replace") as fh:
                    text = fh.read()
            except OSError:
                continue
            if element_count(text, replace_id, replace_text) != 1:
                continue
            m = _TITLE_RE.search(text)
            name = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", m.group(1))).strip() if m else ""
            url = page_url(docroot, path)
            found.append((url, (name or url)[:60]))
    return sorted(found)


def port_wrap_js(key, spec, css):
    """A frame script: the option's host (the .host around .opt-<key>, else every .host) gets `add`, the wrap's
    `remove` element goes from it, and the rule is inlined unless the page links the docroot's own sheet, enabled and
    with media that applies (section-options-measure.loads_sheet's rule, Codex 20261101-203844-4bb4ff #4: a same-named
    sheet in another folder, a print-only or a disabled link left the class without its rule). A leading
    /v/<decision>/<choice>/ is compare-choices' frame path, not the file's."""
    return ("(function(){var H=%s,A=%s,R=%s,S=%s,C=%s;"
            "var o=document.querySelector('.opt-'+%s),h=o&&o.closest('.'+H);"
            "var hs=h?[h]:Array.prototype.slice.call(document.querySelectorAll('.'+H));"
            "hs.forEach(function(e){e.classList.add(A);if(R){Array.prototype.forEach.call(e.querySelectorAll(R),"
            "function(x){x.remove();});}});"
            "var linked=Array.prototype.some.call(document.querySelectorAll('link[rel~=stylesheet]'),function(l){"
            "if(l.disabled||(l.media&&!window.matchMedia(l.media).matches))return false;var u;"
            "try{u=new URL(l.getAttribute('href')||'',location.href);}catch(e){return false;}"
            "return u.origin===location.origin&&u.pathname.replace(/^\\/v\\/[^\\/]+\\/[^\\/]+\\//,'/')==='/'+S;});"
            "if(!linked&&!document.getElementById('cmp-port-width')){var st=document.createElement('style');"
            "st.id='cmp-port-width';st.textContent=C;document.head.appendChild(st);}})();"
            % (json.dumps(spec["host"]), json.dumps(spec["add"]), json.dumps(spec.get("remove") or ""),
               json.dumps(spec["sheet"].replace("\\", "/").lstrip("/")), json.dumps(css), json.dumps(key)))


def within(path, top):
    """Is path inside top (or top itself)? Real paths, case folded where the filesystem folds it."""
    p, t = os.path.normcase(os.path.realpath(path)), os.path.normcase(os.path.realpath(top))
    try:
        return os.path.commonpath([p, t]) == t
    except ValueError:  # another drive
        return False


def _lf(data):
    return data.replace(b"\r\n", b"\n")


def pinned_contents(top, sha, paths):
    """{repo-relative path: its bytes at sha, or None when sha has no such file}, read in one git cat-file --batch."""
    paths = [p for p in paths if "\n" not in p]
    if not paths:
        return {}
    feed = "".join("%s:%s\n" % (sha, p) for p in paths).encode("utf-8")
    r = subprocess.run(["git", "-C", top, "cat-file", "--batch"], input=feed, capture_output=True)
    if r.returncode != 0:
        raise Refused("git cat-file could not read the pinned files: %s"
                      % r.stderr.decode("utf-8", "replace").strip()[:200])
    out, i, got = r.stdout, 0, {}
    for p in paths:
        j = out.index(b"\n", i)
        head = out[i:j].split(b" ")
        i = j + 1
        if head[-1] == b"missing" or len(head) != 3 or not head[2].isdigit():
            got[p] = None
            continue
        size = int(head[2])
        got[p] = out[i:i + size] if head[1] == b"blob" else None
        i += size + 1
    return got


def folder_copy(c, top, sha, site_root, out_dir):
    """A folder choice outside the repo: the copy to make (src, dest, the files) and the choice renamed to it.
    A folder inside the repo: named relative to out_dir, nothing copied (None)."""
    cid, folder = c.get("c"), c.get("folder")
    if not isinstance(folder, str) or not folder:
        raise Refused("choice %r: a folder choice needs its folder" % cid)
    src = os.path.expanduser(folder)
    src = os.path.normpath(src if os.path.isabs(src) else os.path.join(out_dir, src))
    if not os.path.isdir(src):
        raise Refused("choice %r: folder %s is not a directory" % (cid, src))
    # compare-choices accepts a map target written as an absolute path inside the folder; named relative to the
    # folder it survives the move (Codex 20261112-191800-5090e0 #2: left absolute, the copy's check refused it).
    if isinstance(c.get("map"), dict):
        for page, target in list(c["map"].items()):
            t = os.path.expanduser(target) if isinstance(target, str) else None
            if t and os.path.isabs(t) and within(t, src):
                c["map"][page] = os.path.relpath(os.path.realpath(t), os.path.realpath(src)).replace(os.sep, "/")
    if within(src, top):
        c["folder"] = os.path.relpath(src, out_dir).replace(os.sep, "/")
        return None
    if not isinstance(cid, str) or not CHOICE_ID.fullmatch(cid):
        raise Refused("choice %r: its folder is outside the repo and is copied into <choice id>-site/ beside the "
                      "compare file, so its id must be letters, digits, - or _" % (cid,))
    files = []
    for dirpath, dirnames, filenames in os.walk(src):
        dirnames[:] = sorted(d for d in dirnames if d != ".git")
        files += [os.path.relpath(os.path.join(dirpath, fn), src).replace(os.sep, "/") for fn in sorted(filenames)]
    mp = c.get("map") if isinstance(c.get("map"), dict) else {}
    named = {os.path.normpath(v).replace(os.sep, "/").lstrip("/") for v in mp.values() if isinstance(v, str)}
    prefix = "" if site_root in (".", "") else site_root.rstrip("/") + "/"
    base = pinned_contents(top, sha, [prefix + f for f in files])
    copy, unchanged = [], 0
    for f in files:
        if f.lower().endswith(PAGE_EXT) or f in named:
            copy.append(f)
            continue
        with open(os.path.join(src, *f.split("/")), "rb") as fh:
            data = fh.read()
        old = base.get(prefix + f)
        if old is not None and (old == data or (f.lower().endswith(TEXT_EXT) and _lf(old) == _lf(data))):
            unchanged += 1
        else:
            copy.append(f)
    dest = os.path.join(out_dir, "%s-site" % cid)
    c["folder"] = "%s-site" % cid
    return {"choice": cid, "src": src, "dest": dest, "files": copy, "unchanged": unchanged,
            "to": os.path.relpath(dest, top).replace(os.sep, "/")}


def make_copies(copies):
    """Write each planned folder copy, replacing an earlier run's whole (a stale file would be served). Every copy
    is staged beside its destination first, and an earlier copy is replaced only once every stage is complete: a
    copy that fails half way leaves the earlier copy, and the compare.json that names it, as they were (Codex
    20261112-191800-5090e0 #1). A stage's name holds a dot, which no choice id does."""
    staged = []
    try:
        for cp in copies:
            stage = cp["dest"] + ".new"
            if os.path.isdir(stage):
                shutil.rmtree(stage)
            staged.append(stage)
            os.makedirs(stage)
            for f in cp["files"]:
                to = os.path.join(stage, *f.split("/"))
                os.makedirs(os.path.dirname(to), exist_ok=True)
                shutil.copyfile(os.path.join(cp["src"], *f.split("/")), to)
    except OSError:
        for stage in staged:
            shutil.rmtree(stage, ignore_errors=True)
        raise
    for cp, stage in zip(copies, staged):
        if os.path.isdir(cp["dest"]):
            shutil.rmtree(cp["dest"])
        os.replace(stage, cp["dest"])


def build(draft_text, digest, out_path, root=None):
    """(manifest, info) or raise Refused. Reads the project, writes nothing."""
    try:
        draft = json.loads(draft_text)
    except ValueError as e:
        raise Refused("the draft is not JSON: %s" % e)
    got = fnv1a32(canonical(draft))
    want = (digest or "").strip().lower()
    want = want[2:] if want.startswith("0x") else want
    if got != want:
        raise Refused("the draft hashes to %s, not the workflow's %s: the copy changed on the way; re-copy "
                      "result.compareManifest exactly (or write it from the main thread)" % (got, want or "(none)"))
    if not isinstance(draft, dict):
        raise Refused("the draft is not a JSON object")
    so = draft.pop("_so", None)
    if not isinstance(so, dict):
        raise Refused("the draft has no \"_so\" object (replace_id or replace_text, page, at, ...)")
    unknown = sorted(set(so) - set(SO_KEYS))
    if unknown:
        raise Refused("unknown _so key(s): %s" % ", ".join(unknown))
    rid, rtext = so.get("replace_id") or None, so.get("replace_text") or None
    if rid is None and rtext is None:
        raise Refused("_so needs replace_id (the section's element id) or replace_text")
    if rid is not None:
        rtext = None
    for k, v in (("replace_id", rid), ("replace_text", rtext), ("page", so.get("page")), ("at", so.get("at")),
                 ("port_wrap", so.get("port_wrap")), ("reference", so.get("reference"))):
        if v is not None and not isinstance(v, str):
            raise Refused("_so.%s must be a string" % k)
    n = so.get("rollout_pages", DEFAULT_ROLLOUT)
    if isinstance(n, bool) or not isinstance(n, int) or n < 1:
        raise Refused("_so.rollout_pages must be a whole number of at least 1")
    decisions = draft.get("decisions")
    if not isinstance(decisions, list) or len(decisions) != 1 or not isinstance(decisions[0], dict):
        raise Refused("the draft must hold exactly one decision (the section)")
    if "base" in draft or "pages" in decisions[0]:
        raise Refused("the draft must not carry base or pages: this script fills them from the project")

    m = _measure()
    try:
        site = m.load_site(root)
    except ValueError as e:
        raise Refused(str(e))
    top = os.path.normpath(git(site.root, "rev-parse", "--show-toplevel").strip())
    sha = git(site.root, "rev-parse", "HEAD").strip()
    if not re.fullmatch(r"[0-9a-f]{40}", sha):
        raise Refused("HEAD did not resolve to a commit sha (%r)" % sha)
    docroot = os.path.normpath(site.docroot)
    site_root = os.path.relpath(docroot, top).replace(os.sep, "/")
    warnings = []

    every = rollout_pages(docroot, rid, rtext)
    what = ('id="%s"' % rid) if rid is not None else "the replace_text"
    if not every:
        raise Refused("no page under %s carries %s exactly once: nothing to show an option on" % (docroot, what))
    first = so.get("page")
    if first:
        first = "/" + first.lstrip("/")
        if first not in [u for u, _ in every]:
            raise Refused("_so.page %s does not carry %s exactly once (pages that do: %s)"
                          % (first, what, ", ".join(u for u, _ in every[:8])))
        every = [p for p in every if p[0] == first] + [p for p in every if p[0] != first]
    shown = every[:n]
    at = so.get("at") or ('[id^="%s"]' % rid if rid is not None else "")
    q = ("at=" + urllib.parse.quote(at, safe="")) if at else ""
    decisions[0]["pages"] = [dict({"name": name, "path": url}, **({"q": q} if q else {})) for url, name in shown]

    dirty = []
    for url, _ in shown:
        rel = os.path.relpath(os.path.join(docroot, url.lstrip("/") + ("index.html" if url.endswith("/") else "")),
                              top).replace(os.sep, "/")
        if git(top, "status", "--porcelain", "--", rel).strip():
            dirty.append(rel)
    ref = so.get("reference")
    if ref and git(top, "status", "--porcelain", "--", ref).strip():
        dirty.append(ref)
    if dirty:
        warnings.append("Keep as is shows HEAD %s; uncommitted changes in %s are not in it (commit them, or "
                        "they never appear on the compare page)" % (sha[:12], ", ".join(sorted(set(dirty)))))

    spec = css = None
    if so.get("port_wrap"):
        try:
            spec = m.wrap_spec(so["port_wrap"], site.port_wraps)
            css = m.port_wrap_css(so["port_wrap"], docroot, site.port_wraps)
        except ValueError as e:
            raise Refused(str(e))
    # A frame script that finds no host widens nothing and still succeeds, and compare-choices' check never runs it,
    # so the host is checked here per shown page (Codex 20261101-203844-4bb4ff #5: an older scrub counted the hosts it
    # widened, and the workflow warned when that fell short). replace_text names no element, so it cannot be checked.
    unhosted = None
    if spec is not None:
        unhosted = []
        for url, _ in shown:
            path = os.path.join(docroot, url.lstrip("/") + ("index.html" if url.endswith("/") else ""))
            with open(path, encoding="utf-8", errors="replace") as fh:
                found = id_scan(fh.read(), rid, spec["host"]) if rid is not None else []
            if found != [True]:
                unhosted.append(url)
        if unhosted:
            warnings.append("port wrap %r: no .%s encloses the section on %s, so those frames show the article width, "
                            "not the port width%s" % (so["port_wrap"], spec["host"], ", ".join(unhosted),
                                                     "" if rid is not None else " (replace_text names no element "
                                                     "to check)"))
    out_dir = os.path.dirname(os.path.abspath(out_path))
    choices = decisions[0].get("choices")
    if not isinstance(choices, list) or not choices:
        raise Refused("the decision has no choices")
    copies = []
    for c in choices:
        if not isinstance(c, dict):
            raise Refused("a choice is not a JSON object")
        caution = c.pop("_caution", None)
        if caution is not None and not isinstance(caution, str):
            raise Refused("choice %r: _caution must be a string" % c.get("c"))
        if isinstance(c.get("text"), str) or caution:
            text, cut = fit_text(c.get("text") if isinstance(c.get("text"), str) else "", caution or "")
            if cut:
                warnings.append("choice %r: its caution ran past %d words and was cut on the page; the run's "
                                "report holds it whole" % (c.get("c"), MAX_WORDS))
            c["text"] = text
        if c.get("kind") == "folder":
            cp = folder_copy(c, top, sha, site_root, out_dir)
            if cp is not None:
                copies.append(cp)
            continue
        if c.get("kind") != "fragment":
            continue
        if "replace_id" not in c and "replace_text" not in c:
            c["replace_id" if rid is not None else "replace_text"] = rid if rid is not None else rtext
        ff = c.get("fragment_file")
        if not isinstance(ff, str) or not os.path.isfile(os.path.join(out_dir, ff)):
            raise Refused("choice %r: fragment_file %r is not a file beside %s" % (c.get("c"), ff, out_path))
        if spec is not None:
            js = port_wrap_js(str(c.get("c")), spec, css)
            c["js"] = (c["js"] + "\n" + js) if isinstance(c.get("js"), str) and c["js"] else js
    manifest = {}
    for k, v in draft.items():  # base right after the heading keys, the way compare-choices' docstring shows it
        manifest[k] = v
        if k == "id":
            manifest["base"] = {"repo": top.replace(os.sep, "/"), "pin": sha, "site_root": site_root}
    manifest.setdefault("base", {"repo": top.replace(os.sep, "/"), "pin": sha, "site_root": site_root})
    if site_root in (".", ""):
        del manifest["base"]["site_root"]
    return manifest, {"pin": sha, "pages": [u for u, _ in shown], "rolloutPages": [u for u, _ in every],
                      "warnings": warnings, "portWrapUnhosted": unhosted, "copies": copies}


def run(argv):
    ap = argparse.ArgumentParser(add_help=False)
    ap.add_argument("draft", nargs="?")
    ap.add_argument("--digest")
    ap.add_argument("--out")
    ap.add_argument("--root")
    ap.add_argument("--compare-choices")
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("-h", "--help", action="store_true")
    try:
        args = ap.parse_args(argv)
    except SystemExit:
        return EXIT_USAGE
    if args.help:
        print(__doc__)
        return EXIT_OK
    if args.selftest:
        return selftest()
    if not (args.draft and args.digest and args.out):
        print("usage: section-options-compare.py DRAFT --digest HEX --out COMPARE_JSON [--root DIR]", file=sys.stderr)
        return EXIT_USAGE
    try:
        with open(args.draft, encoding="utf-8") as fh:
            draft_text = fh.read()
        manifest, info = build(draft_text, args.digest, args.out, args.root)
        make_copies(info["copies"])
    except (OSError, Refused) as e:
        print("SECTION-OPTIONS-COMPARE REFUSED %s" % e)
        return EXIT_INVALID
    with open(args.out, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(manifest, fh, ensure_ascii=False, indent=2)
        fh.write("\n")
    cc = args.compare_choices or compare_choices_path()
    if not cc:
        rc, tail = None, "compare-choices.py not found beside site-tools/ (run bootstrap)"
    else:
        r = subprocess.run([sys.executable, cc, "check", args.out], capture_output=True, text=True, encoding="utf-8",
                           errors="replace")
        rc, tail = r.returncode, "\n".join(((r.stdout or "") + (r.stderr or "")).strip().splitlines()[-6:])
    out = os.path.abspath(args.out).replace(os.sep, "/")
    print(json.dumps({"ok": rc == 0, "compare": out, "pin": info["pin"], "pages": info["pages"],
                      "rolloutPages": info["rolloutPages"], "warnings": info["warnings"],
                      "portWrapUnhosted": info["portWrapUnhosted"],
                      "copied": [{"choice": cp["choice"], "from": cp["src"].replace(os.sep, "/"), "to": cp["to"],
                                  "files": len(cp["files"]), "unchanged": cp["unchanged"]} for cp in info["copies"]],
                      "check": rc,
                      "checkTail": tail, "serve": 'python "$HOME/.claude/compare-choices.py" serve "%s"' % out},
                     ensure_ascii=True))
    return EXIT_OK if rc == 0 else EXIT_INVALID


# ---------------------------------------------------------------------------------------------------------------
def selftest():
    import io
    import shutil
    import contextlib
    failures, cases = [], [0]

    def ok(cond, label):
        cases[0] += 1
        print("  %s %s" % ("PASS" if cond else "FAIL", label))
        if not cond:
            failures.append(label)

    ok(fnv1a32("") == "811c9dc5", "fnv1a32 of the empty string is the offset basis")
    ok(fnv1a32("a") == "e40c292c", "fnv1a32('a') matches the published vector")
    ok(fnv1a32("foobar") == "bf9cf968", "fnv1a32('foobar') matches the published vector")
    ok(fnv1a32("\u00e9") == "1e9de8c1" and fnv1a32("\u00e9") != fnv1a32("\u00c3\u00a9"),
       "fnv1a32 hashes UTF-8 bytes: e-acute is 2 bytes, one hash")
    ok(canonical({"a": "\u00e9\"\n", "b": [1, True, None], "c": {"d": "/x"}})
       == '{"a":"\u00e9\\"\\n","b":[1,true,null],"c":{"d":"/x"}}', "canonical() prints what JSON.stringify prints")
    t, cut = fit_text(" ".join(["p"] * 70), "Caution: check the phone layout.")
    ok(len(t.split()) <= MAX_WORDS and t.endswith("Caution: check the phone layout.") and not cut,
       "a long pitch gives way and the caution is kept whole")
    t, cut = fit_text("Short pitch.", " ".join(["c"] * 70))
    ok(len(t.split()) <= MAX_WORDS and cut and "Short" not in t, "a caution past the cap is cut and flagged")
    ok(fit_text("Two words.", "")[0] == "Two words.", "a short text is left as is")
    # Codex 20261101-203844-4bb4ff #1: the element is found the way compare-choices finds replace_id
    for html_text, label in (('<section id="box">x</section><button data-id="box">y</button>', "a data-id is not an id"),
                             ('<!-- id="box" --><section id="box">x</section>', "an id in a comment is not markup"),
                             ('<section ID="box">x</section>', "an uppercase ID attribute counts"),
                             ('<section id="b&#111;x">x</section>', "a character reference in the id is decoded"),
                             ("<script>var s = '<div id=\"box\">';</script><section id=\"box\">x</section>",
                              "an id inside script text is not markup")):
        ok(element_count(html_text, "box") == 1, "element scan: %s" % label)
    ok(id_scan('<div class="wrap x"><img src="a.png"><br><div><section id="box"></section></div></div>', "box", "wrap")
       == [True], "host scan: a .wrap ancestor encloses the section (void elements never left open)")
    ok(id_scan('<div class="wrap"></div><section id="box"></section>', "box", "wrap") == [False],
       "host scan: a closed .wrap sibling does not count")
    ok(id_scan('<div class="wrapper"><section id="box"></section></div>', "box", "wrap") == [False],
       "host scan: a class merely containing the host's name does not count")
    # 2026-11-02: replace_text is counted with line endings ignored, as compare-choices matches
    # it, so a page written CRLF (core.autocrlf=true) and an LF replace_text agree, and the reverse.
    lf_block, crlf_block = "<p>one</p>\n<p>two</p>", "<p>one</p>\r\n<p>two</p>"
    ok(element_count("<body>\r\n" + crlf_block + "\r\n</body>\r\n", None, lf_block) == 1,
       "line endings: a CRLF page counts an LF replace_text once")
    ok(element_count("<body>\n" + lf_block + "\n</body>\n", None, crlf_block) == 1,
       "line endings: an LF page counts a CRLF replace_text once")
    ok(element_count("<body>\n" + crlf_block + "\n<hr>\n" + lf_block + "\n</body>\n", None, lf_block) == 2,
       "line endings: the block once in CRLF and once in LF counts 2")
    ok(element_count("<body>\r\n<p>one</p>\r\n<p>three</p>\r\n</body>\r\n", None, lf_block) == 0,
       "line endings: an absent replace_text counts 0")
    le_root = tempfile.mkdtemp(prefix="so-compare-le-")
    try:
        le_page = os.path.join(le_root, "page.html")
        with open(le_page, "wb") as fh:  # bytes: a text-mode write would turn the CRLF into something else
            fh.write(b"<html><head><title>LE</title></head><body>\r\n<p>one</p>\r\n<p>two</p>\r\n</body></html>\r\n")
        with open(le_page, "rb") as fh:
            le_bytes = fh.read()
        ok(le_bytes.count(b"\r\n") == 4 and le_bytes.count(b"\n") == 4,
           "line endings: premise: the rollout page is written with CRLF bytes")
        ok([u for u, _n in rollout_pages(le_root, None, lf_block)] == ["/page.html"],
           "line endings: rollout_pages lists a CRLF page for an LF replace_text")
        ok([u for u, _n in rollout_pages(le_root, None, crlf_block)] == ["/page.html"],
           "line endings: rollout_pages lists a CRLF page for a CRLF replace_text")
    finally:
        shutil.rmtree(le_root, ignore_errors=True)
    # Codex #9: a lone surrogate (a title cut inside an emoji) is escaped as JSON.stringify escapes it
    lone = {"t": "a" + chr(0xD83D)}
    ok(canonical(lone) == '{"t":"a\\ud83d"}', "canonical() escapes a lone surrogate as JSON.stringify does")
    try:
        ok(len(fnv1a32(canonical(lone))) == 8, "a lone surrogate no longer crashes the digest")
    except UnicodeEncodeError:
        ok(False, "a lone surrogate no longer crashes the digest")
    node_bin = shutil.which("node")
    if node_bin:
        r = subprocess.run([node_bin, "-e", "process.stdout.write(JSON.stringify({t: 'a\\ud83d'}))"],
                           capture_output=True, text=True, encoding="utf-8", errors="surrogatepass")
        ok(r.stdout == canonical(lone), "node's JSON.stringify and canonical() agree on a lone surrogate (%r)" % r.stdout)

    tmp = tempfile.mkdtemp(prefix="so-compare-")
    try:
        repo = os.path.join(tmp, "repo")
        site = os.path.join(repo, "site")
        os.makedirs(os.path.join(site, "loc"))
        cfg = {"schema": 1, "site": {"docroot": "site", "sandbox_dir": "sandbox"},
               "tools": {"section-options": {"design_context": {"design_system": "d.md", "visual_prefs": "v.md",
                                                                "voice": "voice.md"},
                                             "css_links": ["/styles.css"],
                                             "in_article": {"prefix": ".article-body", "chain": ["div.article-body"]},
                                             "port_wraps": {"wide": {"host": "wrap", "add": "wrap-wide", "main": "main",
                                                                     "sheet": "styles.css", "remove": "aside.card"}}}}}
        with open(os.path.join(repo, "site-tools.json"), "w", encoding="utf-8") as fh:
            json.dump(cfg, fh)
        page = ('<!doctype html><html><head><title>%s</title><link rel="stylesheet" href="/x.css"></head><body>'
                '<div class="wrap"><div class="main"><section id="box"><p>old</p></section></div>'
                '<aside class="card">side</aside></div></body></html>')
        for rel, title in (("index.html", "Home"), ("loc/a.html", "Location A"), ("loc/b.html", "Location B")):
            with open(os.path.join(site, rel), "w", encoding="utf-8", newline="\n") as fh:
                fh.write(page % title)
        with open(os.path.join(site, "two.html"), "w", encoding="utf-8") as fh:
            fh.write('<section id="box"></section><section id="box"></section>')
        with open(os.path.join(site, "z-nohost.html"), "w", encoding="utf-8") as fh:
            fh.write('<!doctype html><html><head><title>No host</title></head><body><section id="box"></section>'
                     '</body></html>')
        with open(os.path.join(site, "none.html"), "w", encoding="utf-8") as fh:
            fh.write('<section id="boxer"></section>')
        with open(os.path.join(site, "styles.css"), "w", encoding="utf-8") as fh:
            fh.write(".wrap{display:grid}.wrap.wrap-wide{grid-template-columns:1fr}\n")
        # Binary: a NUL inside, so git never converts its CRLF whatever core.autocrlf says.
        a_bin, same_bin = b"\x89PNG\r\n\x1a\n\x00\x00A-BIN\r\n", b"\x89PNG\r\n\x1a\n\x00\x00SAME\r\n"
        os.makedirs(os.path.join(site, "img"))
        for name, data in (("a.bin", a_bin), ("same.bin", same_bin)):
            with open(os.path.join(site, "img", name), "wb") as fh:
                fh.write(data)
        g = ["git", "-C", repo, "-c", "user.email=t@example.invalid", "-c", "user.name=t"]
        subprocess.run(["git", "init", "-q", repo], check=True)
        subprocess.run(g + ["add", "-A"], check=True)
        subprocess.run(g + ["commit", "-q", "-m", "fixture"], check=True)
        out_dir = os.path.join(repo, "sandbox", "run")
        os.makedirs(os.path.join(out_dir, "box-options"))
        for k in ("a", "b"):
            with open(os.path.join(out_dir, "box-options", "opt-%s.html" % k), "w", encoding="utf-8") as fh:
                fh.write('<style>.opt-%s{color:#123}</style><section class="opt-%s" id="box-%s">new</section>'
                         % (k, k, k))
        out = os.path.join(out_dir, "compare.json")

        def draft(**so_over):
            so = {"replace_id": "box", "page": "/loc/b.html", "rollout_pages": 2}
            so.update(so_over)
            so = {k: v for k, v in so.items() if v is not None}
            return {"title": "Box: 2 options", "lede": "Pick one.", "id": "box-options",
                    "decisions": [{"id": "box", "title": "Box", "why": "The box is cramped.",
                                   "choices": [{"c": "keep", "kind": "keep", "name": "Keep as is", "text": "No change."},
                                               {"c": "a", "kind": "fragment", "name": "Option A: Grid",
                                                "text": " ".join(["pitch"] * 70), "_caution": "Check it on a phone.",
                                                "fragment_file": "box-options/opt-a.html"},
                                               {"c": "b", "kind": "fragment", "name": "Option B: Rail",
                                                "text": "A rail beside the facts.",
                                                "fragment_file": "box-options/opt-b.html"}]}],
                    "_so": so}

        def go(d, digest=None, extra=(), keep_out=False):
            path = os.path.join(out_dir, "compare.draft.json")
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(json.dumps(d, ensure_ascii=False, indent=1))
            if os.path.exists(out) and not keep_out:
                os.remove(out)
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = run([path, "--digest", digest or fnv1a32(canonical(d)), "--out", out, "--root", repo] + list(extra))
            text = buf.getvalue()
            line = text.strip().splitlines()[-1] if text.strip() else ""
            try:
                res = json.loads(line)
            except ValueError:
                res = None
            return rc, text, res

        rc, text, res = go(draft())
        man = json.load(open(out, encoding="utf-8")) if os.path.exists(out) else {}
        dec = (man.get("decisions") or [{}])[0]
        ok(rc == EXIT_OK and res and res["ok"] and res["check"] == 0, "a good draft is written and passes "
           "compare-choices' check (%s)" % (res and res.get("checkTail")))
        ok(man.get("base", {}).get("pin", "") and re.fullmatch(r"[0-9a-f]{40}", man["base"]["pin"]),
           "base.pin is HEAD's full sha, never HEAD")
        ok(man.get("base", {}).get("site_root") == "site", "base.site_root is the project's docroot")
        ok([p["path"] for p in dec.get("pages", [])] == ["/loc/b.html", "/"], "pages: _so.page first, then by URL, "
           "cut to rollout_pages")
        ok(res and res["rolloutPages"] == ["/loc/b.html", "/", "/loc/a.html", "/z-nohost.html"], "rolloutPages lists every page "
           "carrying the id once; two.html (twice) and none.html (a longer id) are not among them")
        ok(all(p.get("q") == "at=%5Bid%5E%3D%22box%22%5D" for p in dec.get("pages", [])),
           "each page scrolls to the section by default")
        cs = {c["c"]: c for c in dec.get("choices", [])}
        ok(cs.get("a", {}).get("replace_id") == "box" and cs.get("b", {}).get("replace_id") == "box",
           "every fragment choice gets the replace_id")
        ok(len(cs.get("a", {}).get("text", "").split()) <= MAX_WORDS
           and cs.get("a", {}).get("text", "").endswith("Check it on a phone.") and "_caution" not in cs.get("a", {}),
           "the caution survives the word cap and the private key is gone")
        ok("_so" not in man and "js" not in cs.get("a", {}), "_so is removed; no port wrap, no js")
        ok(res and not res["warnings"], "a clean tree raises no warning")

        rc, text, res = go(draft(), digest="deadbeef")
        ok(rc == EXIT_INVALID and "REFUSED the draft hashes to" in text and not os.path.exists(out),
           "a digest mismatch (a changed copy) refuses and writes nothing")
        d = draft()
        d["decisions"][0]["choices"][2]["name"] = "Option B: Rails"
        rc, text, res = go(d, digest=fnv1a32(canonical(draft())))
        ok(rc == EXIT_INVALID and "hashes to" in text, "a one-letter drift in the copy is caught by the digest")
        d = draft()
        del d["_so"]
        rc, text, res = go(d)
        ok(rc == EXIT_INVALID and "no \"_so\"" in text, "a draft with no _so refuses")
        rc, text, res = go(draft(replace_id=None))
        ok(rc == EXIT_INVALID and "replace_id" in text, "no replace_id and no replace_text refuses")
        rc, text, res = go(draft(page="/two.html"))
        ok(rc == EXIT_INVALID and "does not carry" in text, "a _so.page that carries the id twice refuses")
        rc, text, res = go(draft(replace_id="nowhere", page=None))
        ok(rc == EXIT_INVALID and "no page" in text, "an id no page carries refuses")
        rc, text, res = go(draft(colour="x"))
        ok(rc == EXIT_INVALID and "unknown _so key" in text, "an unknown _so key refuses (a typo would apply nothing)")
        d = draft()
        d["base"] = {"repo": repo, "pin": "HEAD"}
        rc, text, res = go(d)
        ok(rc == EXIT_INVALID and "must not carry base" in text, "a draft carrying its own base refuses")
        d = draft()
        d["decisions"][0]["choices"][1]["fragment_file"] = "box-options/opt-z.html"
        rc, text, res = go(d)
        ok(rc == EXIT_INVALID and "is not a file" in text, "a missing fragment file refuses")

        rc, text, res = go(draft(port_wrap="wide"))
        man = json.load(open(out, encoding="utf-8")) if os.path.exists(out) else {}
        cs = {c["c"]: c for c in man["decisions"][0]["choices"]} if man else {}
        js = cs.get("a", {}).get("js", "")
        ok(rc == EXIT_OK and '"wrap-wide"' in js and '"aside.card"' in js and "grid-template-columns:1fr" in js
           and "'.opt-'+\"a\"" in js, "a port wrap gives each fragment choice the class, the removal and the inlined "
           "rule, keyed to its own option")
        ok("js" not in cs.get("keep", {}), "Keep as is gets no port-wrap script")
        node = shutil.which("node")
        if node:
            r = subprocess.run([node, "--check", "-"], input=js, capture_output=True, text=True, encoding="utf-8")
            ok(r.returncode == 0, "the port-wrap script parses (node --check): %s" % (r.stderr or "").strip()[:200])
            # Codex #4: the frame injects the rule unless the docroot's own sheet is linked, enabled, for this media
            stub = ("var links=%s,appended=[],classes=[];"
                    "var host={classList:{add:function(c){classes.push(c)}},querySelectorAll:function(){return []}};"
                    "var opt={closest:function(){return host}};"
                    "global.location={href:'http://127.0.0.1:8790/v/box/a/loc/b.html',origin:'http://127.0.0.1:8790'};"
                    "global.window={matchMedia:function(m){return {matches:m==='screen'||m==='all'}}};"
                    "global.document={querySelector:function(){return opt},querySelectorAll:function(s){"
                    "return s.indexOf('link')===0?links.map(function(l){return {disabled:!!l.disabled,media:l.media||'',"
                    "getAttribute:function(){return l.href}}}):[host]},getElementById:function(){return null},"
                    "createElement:function(){return {}},head:{appendChild:function(e){appended.push(e)}}};"
                    "eval(%s);process.stdout.write(JSON.stringify({injected:appended.length,classes:classes}));")
            for links, want, label in (([{"href": "/styles.css?v=3"}], 0, "the docroot's own sheet is linked: no copy"),
                                       ([{"href": "../styles.css"}], 0, "a relative link to it under the frame path counts"),
                                       ([{"href": "/legacy/styles.css"}], 1, "a same-named sheet in another folder does not"),
                                       ([{"href": "/styles.css", "media": "print"}], 1, "a print-only link does not"),
                                       ([{"href": "/styles.css", "disabled": True}], 1, "a disabled link does not"),
                                       ([], 1, "no link: the rule is inlined")):
                r = subprocess.run([node_bin or node, "-e", stub % (json.dumps(links), json.dumps(js))],
                                   capture_output=True, text=True, encoding="utf-8")
                try:
                    got = json.loads(r.stdout)
                except ValueError:
                    got = {}
                ok(got.get("injected") == want and got.get("classes") == ["wrap-wide"],
                   "frame script: %s (%r %s)" % (label, got, (r.stderr or "").strip()[:160]))
        ok(res and res.get("portWrapUnhosted") == [], "port wrap: every shown page has a host around the section")
        rc, text, res = go(draft(port_wrap="wide", page="/z-nohost.html"))
        ok(res and res.get("portWrapUnhosted") == ["/z-nohost.html"] and any("z-nohost" in w for w in res["warnings"]),
           "port wrap: a shown page with no host is named in portWrapUnhosted and a warning (Codex #5)")
        rc, text, res = go(draft())
        ok(res and res.get("portWrapUnhosted") is None, "no port wrap: portWrapUnhosted is null, not an empty list")
        rc, text, res = go(draft(port_wrap="narrow"))
        ok(rc == EXIT_INVALID and "unknown port wrap" in text, "an unknown port wrap refuses")

        # 2026-11-12 (a device switch): Codex's folder lives outside the repo on the machine
        # that built the run, so the run copies what it needs into itself and names that.
        codex = os.path.join(tmp, "codex", "site")
        for rel, data in (("loc/b.html", (page % "Codex B").encode("utf-8")), ("index.html", (page % "Home").encode("utf-8")),
                          ("codex.css", b".codex{color:#123}\n"), ("img/a.bin", a_bin.replace(b"\r\n", b"\n")),
                          ("img/same.bin", same_bin)):
            p = os.path.join(codex, *rel.split("/"))
            os.makedirs(os.path.dirname(p), exist_ok=True)
            with open(p, "wb") as fh:
                fh.write(data)
        css_blob = subprocess.run(["git", "-C", repo, "cat-file", "blob", "HEAD:site/styles.css"],
                                  capture_output=True).stdout
        css_other = _lf(css_blob) if b"\r\n" in css_blob else css_blob.replace(b"\n", b"\r\n")
        with open(os.path.join(codex, "styles.css"), "wb") as fh:
            fh.write(css_other)
        ok(css_blob and css_other != css_blob and _lf(css_other) == _lf(css_blob),
           "codex: premise: its stylesheet differs from the pinned one in line endings only")
        copy_dir = os.path.join(out_dir, "codex-site")

        def with_codex(folder=codex, cid="codex"):
            d = draft()
            d["decisions"][0]["choices"].append({"c": cid, "kind": "folder", "name": "Codex's take", "text": "Its take.",
                                                 "folder": folder.replace(os.sep, "/"),
                                                 "map": {"/loc/b.html": "loc/b.html"},
                                                 "codex_call": "20261112-000000-abc123"})
            return d

        def codex_choice():
            m = json.load(open(out, encoding="utf-8")) if os.path.exists(out) else {}
            return {c["c"]: c for c in (m.get("decisions") or [{}])[0].get("choices", [])}.get("codex", {})

        def listing(d):
            return sorted(os.path.relpath(os.path.join(dp, f), d).replace(os.sep, "/")
                          for dp, _dn, fs in os.walk(d) for f in fs)

        rc, text, res = go(with_codex())
        cx, got = codex_choice(), listing(copy_dir)
        ok(rc == EXIT_OK and res and res["check"] == 0 and cx.get("folder") == "codex-site"
           and cx.get("map") == {"/loc/b.html": "loc/b.html"} and cx.get("codex_call"),
           "codex: the choice names its copy beside compare.json and compare-choices' check passes (%s)"
           % (res and res.get("checkTail")))
        ok("index.html" in got, "codex: a page is copied even when it is unchanged")
        ok("loc/b.html" in got, "codex: Codex's page (its map target) is copied")
        ok("codex.css" in got, "codex: a file the base lacks is copied")
        ok("styles.css" not in got, "codex: a stylesheet differing only in line endings is not copied")
        ok("img/a.bin" in got, "codex: a binary differing only in CR bytes is copied")
        ok("img/same.bin" not in got, "codex: a binary identical to the base is not copied")
        ok(got == ["codex.css", "img/a.bin", "index.html", "loc/b.html"] and res and res.get("copied") == [
            {"choice": "codex", "from": codex.replace(os.sep, "/"), "to": "sandbox/run/codex-site", "files": 4,
             "unchanged": 2}], "codex: the copy holds exactly those four files, and the JSON line says so (%r %r)"
           % (got, res and res.get("copied")))
        moved = os.path.join(tmp, "codex-elsewhere")
        os.rename(os.path.join(tmp, "codex"), moved)
        try:
            r = subprocess.run([sys.executable, compare_choices_path(), "check", out], capture_output=True, text=True,
                               encoding="utf-8", errors="replace")
            ok(r.returncode == 0, "codex: with Codex's run folder gone (another machine) the run still passes check "
               "with every choice: %s" % (r.stdout + r.stderr).strip().splitlines()[-1:])
        finally:
            os.rename(moved, os.path.join(tmp, "codex"))
        os.makedirs(copy_dir, exist_ok=True)  # a mutant that copies nothing must fail the case below, not crash here
        with open(os.path.join(copy_dir, "stale.txt"), "w", encoding="utf-8") as fh:
            fh.write("an earlier run's")
        rc, text, res = go(with_codex())
        ok(rc == EXIT_OK and not os.path.exists(os.path.join(copy_dir, "stale.txt")),
           "codex: a re-run replaces the copy whole (an earlier run's file is gone)")
        # Codex 20261112-191800-5090e0 #1: a re-run whose copy fails half way (the second file cannot be read) leaves
        # the earlier copy and the compare.json naming it as they were.
        with open(out, "rb") as fh:
            man_before = fh.read()
        copy_before = {f: open(os.path.join(copy_dir, *f.split("/")), "rb").read() for f in listing(copy_dir)}
        with open(os.path.join(codex, "codex.css"), "wb") as fh:
            fh.write(b".codex{color:#456}\n")  # the re-run carries a changed file, copied first
        real_copyfile, copies_tried = shutil.copyfile, [0]

        def failing_copyfile(a, b, *args, **kw):
            copies_tried[0] += 1
            if copies_tried[0] == 2:
                raise OSError("injected: the second file cannot be read")
            return real_copyfile(a, b, *args, **kw)
        shutil.copyfile = failing_copyfile
        try:
            rc, text, res = go(with_codex(), keep_out=True)
        finally:
            shutil.copyfile = real_copyfile
        copy_after = {f: open(os.path.join(copy_dir, *f.split("/")), "rb").read() for f in listing(copy_dir)}
        with open(out, "rb") as fh:
            man_after = fh.read()
        ok(rc == EXIT_INVALID and "injected" in text and copy_after == copy_before and man_after == man_before,
           "codex: a re-run whose copy fails half way leaves the earlier copy and compare.json as they were (%s)"
           % sorted(copy_after))
        ok(not os.path.exists(copy_dir + ".new"), "codex: a failed re-run leaves no staging folder behind")
        with open(os.path.join(codex, "codex.css"), "wb") as fh:
            fh.write(b".codex{color:#123}\n")
        # Codex 20261112-191800-5090e0 #2: compare-choices accepts a map target written as an absolute path inside the
        # folder, so the copy names it relative to the folder rather than leaving it pointing at the original.
        d = with_codex()
        d["decisions"][0]["choices"][-1]["map"] = {"/loc/b.html": os.path.join(codex, "loc", "b.html").replace(os.sep, "/")}
        rc, text, res = go(d)
        ok(rc == EXIT_OK and res and res["check"] == 0 and codex_choice().get("map") == {"/loc/b.html": "loc/b.html"}
           and "loc/b.html" in listing(copy_dir),
           "codex: a map target written as an absolute path inside the folder is named relative to it (%s)"
           % (res and res.get("checkTail")))
        shutil.rmtree(copy_dir)
        mine = os.path.join(out_dir, "mine")
        os.makedirs(os.path.join(mine, "loc"))
        with open(os.path.join(mine, "loc", "b.html"), "w", encoding="utf-8", newline="\n") as fh:
            fh.write(page % "Mine B")
        rc, text, res = go(with_codex(mine))
        ok(rc == EXIT_OK and codex_choice().get("folder") == "mine" and not os.path.exists(copy_dir)
           and res and res.get("copied") == [],
           "codex: a folder inside the repo is named relative to compare.json and not copied")
        shutil.rmtree(mine)
        rc, text, res = go(with_codex(os.path.join(tmp, "nowhere")))
        ok(rc == EXIT_INVALID and "is not a directory" in text and not os.path.exists(out),
           "codex: a missing folder refuses and writes nothing")
        # Refused HERE, before anything is copied or replaced: compare-choices' check refuses such an id too, but only
        # after this script has written the copy (and removed an earlier one) wherever the id points.
        rc, text, res = go(with_codex(cid="../x"))
        ok(rc == EXIT_INVALID and "SECTION-OPTIONS-COMPARE REFUSED" in text and "is copied into" in text
           and not os.path.exists(out) and not os.path.exists(os.path.join(repo, "sandbox", "x-site")),
           "codex: a choice id that is not a plain name refuses before any copy (it would land outside the run)")

        with open(os.path.join(site, "loc", "b.html"), "a", encoding="utf-8") as fh:
            fh.write("<!-- edit -->")
        rc, text, res = go(draft())
        ok(rc == EXIT_OK and res and res["warnings"] and "site/loc/b.html" in res["warnings"][0],
           "an uncommitted change to a shown page is a warning naming it")
        subprocess.run(["git", "-C", repo, "checkout", "-q", "--", "site/loc/b.html"], check=True)

        os.remove(os.path.join(repo, "site-tools.json"))
        rc, text, res = go(draft())
        ok(rc == EXIT_INVALID and "REFUSED" in text, "a project with no site-tools.json refuses")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print("section-options-compare selftest: %d failure(s) (%d cases)" % (len(failures), cases[0]))
    return EXIT_OK if not failures else 1


def main():
    return run(sys.argv[1:])


if __name__ == "__main__":
    sys.exit(main())
