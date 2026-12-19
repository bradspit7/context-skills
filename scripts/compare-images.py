#!/usr/bin/env python
"""compare-images.py -- the comparison page for a round whose options are IMAGES (ads, social posts,
covers): one spec file, one command.

compare-choices.py shows real pages, so every project that asked the user to pick between images wrote
its own generator of a base snapshot and one folder choice per option (eight of them by 2026-11-24). This
is that generator, once. It builds an ORDINARY compare-choices manifest and hands it to compare-choices.py
beside it: the same page, picks, comments and review link, and the same refusals.

  python ~/.claude/compare-images.py check SPEC [--live]
  python ~/.claude/compare-images.py serve SPEC [--port N] [--owner SESSION_ID] [--out DIR]
  python ~/.claude/compare-images.py build SPEC [--out DIR]

check     Build the round in a temp folder and run compare-choices check on it. Writes nothing beside SPEC.
serve     Build it, then compare-choices serve: the link, the review link, the user's picks, all as there.
          Pass --owner from a Terminal-panel tab, as for compare-choices.
build     Build it and stop.
          serve and build write DIR (default: <SPEC's name>-page beside SPEC): manifest.json, base/ (Keep as
          is, and a frozen copy of every image), choices/ (one folder per option), and .compare-images.json
          (what this wrote). The round is checked before DIR is touched. A rebuild changes only what differs,
          so an unchanged round keeps its manifest's date and the user's picks, and it removes only files
          this tool wrote. A decision whose images or words changed is a new decision to the page (its id in
          the manifest ends in a mark of what it shows), so the user's pick and comments on it are asked again; the
          other decisions keep theirs. A DIR that holds files but was not built by this tool is refused.
          `compare-choices.py picks DIR/manifest.json` reads the picks.

THE SPEC (JSON). Relative image paths resolve against the spec's own folder.

  {
    "title": "Post images", "id": "posts-2026-11",      as in a compare-choices manifest, with lede and
    "port": 8829,                                        port optional
    "account": {"name": "The Page's name",               optional: the post mock's header (picture is an
                "line": "Sponsored",                     image path; initials without one) and its link
                "picture": "profile.png",                bar's site and button; every field optional
                "site": "example.com", "button": "Learn more"},
    "texts": {"shared": {"text": ["A paragraph.", "Another."],       optional: words several posts share
                         "headline": "...", "description": "..."}},
    "decisions": [
      {"id": "post-1", "title": "Post 1", "why": "...",               widths optional, as in a manifest
       "keep": {"text": "Text only today.", "posts": [POST, ...]},    what is there today; [] when nothing is
       "choices": [                                                   in order, Codex's last
         {"name": "Option A", "text": "One plain line.", "posts": [POST, ...],
          "recommended": true, "codex_call": "..."}]}]                both optional, as in a manifest
  }
  POST = {"label": "Feed", "image": "out/a.png", "story": "out/a-9x16.png",
          "use": "shared", "text": "..." or ["...", ...], "headline": "...", "description": "..."}

Every POST field is optional, but a post shows something. With text, a headline or a description (its own,
or those of the `texts` entry `use` names; its own win) a post is drawn as a plain feed post: the account
header, the words, the image, and a link bar when it has a headline or description. Without any, it is its
image under its label. `story` is drawn beside it. An option may hold several posts (sizes, placements).
Keep as is is choice 1 and is always there; the options are choices 2, 3, ... in the spec's order.

Refusals (exit 2, one `COMPARE-IMAGES REFUSED <what>` line each, nothing written): a spec that is missing
or not JSON; an unknown key (a typo would otherwise drop an image quietly); a field of the wrong type; a
`use` that names no text; a post that shows nothing; an option or keep without posts; a missing image, or a
file the server would not serve as an image a browser shows, each naming the path. Everything else (ids,
titles, 60 words, one recommended, Codex last) is compare-choices.py's own refusal, in its own words.

Every word of the spec is escaped in the page. Exit: 0 done, 2 refused (or as compare-choices), 64 usage
error. ASCII-only. Guard (in the central tooling repo): tests/test-compare-images.py; mutation battery
tests/mutations/compare_images.py.
"""
import argparse
import hashlib
import html
import importlib.util
import json
import mimetypes
import os
import re
import shutil
import sys
import tempfile
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)
    sys.stderr.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)

EXIT_OK, EXIT_INVALID, EXIT_USAGE = 0, 2, 64
TOOL = Path(__file__).resolve().parent / "compare-choices.py"
MARKER = ".compare-images.json"
# The content types of the images a browser shows in an <img>. The type of a file is what the server itself
# would send for it (mimetypes, with compare-choices.py's own additions).
SHOWN = ("image/png", "image/jpeg", "image/gif", "image/webp", "image/avif", "image/svg+xml")
WIDTHS = [{"name": "Phone", "w": 392}, {"name": "Desktop", "w": 1440, "h": 900}]


def is_words(v):
    return isinstance(v, str) or (isinstance(v, list) and all(isinstance(x, str) for x in v))


TYPES = {"string": (lambda v: isinstance(v, str), "a string"),
         "words": (is_words, "a string or a list of strings"),
         "list": (lambda v: isinstance(v, list), "a list"),
         "object": (lambda v: isinstance(v, dict), "an object")}
# Every key and its type. None: carried into the manifest as it is, and compare-choices.py checks it.
TOP = {"title": None, "id": None, "lede": None, "port": None, "account": "object", "texts": "object",
       "decisions": "list"}
ACCOUNT = {"name": "string", "line": "string", "picture": "string", "site": "string", "button": "string"}
TEXT = {"text": "words", "headline": "string", "description": "string"}
DECISION = {"id": None, "title": None, "why": None, "widths": None, "keep": "object", "choices": "list"}
KEEP = {"text": None, "posts": "list"}
CHOICE = {"name": None, "text": None, "recommended": None, "codex_call": None, "posts": "list"}
POST = dict(TEXT, label="string", image="string", story="string", use="string")

CSS = """*{box-sizing:border-box}
body{margin:0;background:#eef0f3;color:#1c1e21;font:15px/1.4 system-ui,-apple-system,"Segoe UI",Roboto,Arial,sans-serif}
.round{display:flex;flex-wrap:wrap;gap:28px;justify-content:center;align-items:flex-start;padding:20px 14px}
.item{width:min(520px,100%)}.item.story{width:min(300px,100%)}
.label{margin:0 0 8px;font-size:12px;font-weight:600;letter-spacing:.05em;text-transform:uppercase;color:#525a66}
img.art{display:block;width:100%;height:auto}.item.bare img.art,.item.story img.art{border-radius:10px;box-shadow:0 1px 3px rgba(0,0,0,.18)}
.post{background:#fff;border-radius:10px;box-shadow:0 1px 3px rgba(0,0,0,.18);overflow:hidden}
.who{display:flex;gap:10px;align-items:center;padding:12px 14px 8px}
.face{flex:none;width:40px;height:40px;border-radius:50%;object-fit:cover;display:grid;place-items:center;background:#49505a;color:#fff;font-size:13px;font-weight:700}
.name{font-weight:600}.line{font-size:12px;color:#5f6670}
.words{padding:4px 14px 10px}.words p{margin:0 0 9px;white-space:pre-line;overflow-wrap:anywhere}.words p:last-child{margin:0}
.link{display:flex;gap:10px;align-items:center;padding:10px 14px;background:#f0f2f5}
.site{font-size:12px;color:#5f6670;text-transform:uppercase}.headline{font-weight:600}.description{font-size:13px;color:#5f6670}
.button{margin-left:auto;flex:none;padding:8px 12px;border-radius:6px;background:#dfe2e7;font-size:14px;font-weight:600}
.nothing{margin:60px 20px;color:#525a66}"""


def emit(kind, msg):
    print("COMPARE-IMAGES %s %s" % (kind, msg), flush=True)


def load_tool():
    spec = importlib.util.spec_from_file_location("compare_choices", str(TOOL))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def esc(s):
    """The user's words as HTML text or an attribute value. The slash too: the server keeps a folder choice's
    root-absolute references inside it by pattern, and a slash in somebody's words is never one of those."""
    return html.escape(s, quote=True).replace("/", "&#47;")


def paragraphs(v):
    return [p for p in ([v] if isinstance(v, str) else v or []) if p.strip()]


def carried(obj, keys):
    return {k: obj[k] for k in keys if k in obj}


class Round(object):
    """One spec: read, checked, and built as a compare-choices manifest with its base and folders."""

    def __init__(self, path, tool):
        self.path, self.tool = Path(path).resolve(), tool
        self.spec, self.problems = {}, []
        self.sources = {}           # an image path as the spec gives it -> the file
        self.unusable = set()       # the texts entries already refused
        self.files = []             # what build() wrote, relative to its folder, "/" separated

    def refuse(self, msg):
        self.problems.append(msg)

    # -- reading and checking ------------------------------------------------ #

    def read(self):
        """The spec, checked. True when nothing was refused."""
        try:
            self.spec = json.loads(self.path.read_text(encoding="utf-8-sig"))
        except OSError as e:
            self.refuse("the spec %s cannot be read (%s)" % (self.path, e.strerror))
        except ValueError as e:
            self.refuse("the spec %s is not valid JSON: %s" % (self.path, e))
        if not self.problems and self.fields(self.spec, TOP, "the spec"):
            self.check()
        return not self.problems

    def fields(self, obj, allowed, where):
        """True when `obj` is an object of known keys with the right types; refuses each one that is not."""
        if not isinstance(obj, dict):
            self.refuse("%s must be an object, not %s" % (where, self.tool.type_name(obj)))
            return False
        before = len(self.problems)
        for k in sorted(set(obj) - set(allowed)):
            self.refuse("unknown key %r in %s (allowed: %s)" % (k, where, ", ".join(sorted(allowed))))
        for k in sorted(set(obj) & set(allowed)):
            if allowed[k] and not TYPES[allowed[k]][0](obj[k]):
                self.refuse("%s: %r must be %s, not %s" % (where, k, TYPES[allowed[k]][1],
                                                           self.tool.type_name(obj[k])))
        return len(self.problems) == before

    def check(self):
        s = self.spec
        account = s.get("account", {})
        if self.fields(account, ACCOUNT, "account") and "picture" in account:
            self.image(account["picture"], "account picture")
        for name, text in s.get("texts", {}).items():
            if not self.fields(text, TEXT, "texts %r" % name):
                self.unusable.add(name)
        if not s.get("decisions"):
            self.refuse("no decisions: the spec needs at least one decision")
        ids = [d["id"] for d in s.get("decisions", []) if isinstance(d, dict) and isinstance(d.get("id"), str)]
        for x in sorted(set(ids)):
            if ids.count(x) > 1:
                self.refuse("duplicate decision id %r" % x)
        for i, d in enumerate(s.get("decisions", []), 1):
            where = "decision %d" % i
            if not self.fields(d, DECISION, where):
                continue
            if isinstance(d.get("id"), str):
                where = "decision %r" % d["id"]
            if "keep" not in d:
                self.refuse("%s needs 'keep' (what is there today)" % where)
            elif self.fields(d["keep"], KEEP, where + " keep"):
                if "posts" not in d["keep"]:
                    self.refuse("%s keep needs 'posts': what is there today, or [] when nothing is" % where)
                self.posts(d["keep"].get("posts", []), where + " keep")
            if not d.get("choices"):
                self.refuse("%s has no options: 'choices' needs at least one" % where)
            for j, c in enumerate(d.get("choices", []), 2):
                cw = "%s choice %d" % (where, j)
                if self.fields(c, CHOICE, cw):
                    if not c.get("posts"):
                        self.refuse("%s needs 'posts' with at least one post" % cw)
                    self.posts(c.get("posts", []), cw)

    def posts(self, posts, where):
        for n, p in enumerate(posts, 1):
            pw = "%s post %d" % (where, n)
            if not self.fields(p, POST, pw):
                continue
            texts = self.spec.get("texts", {})
            if "use" in p and p["use"] not in texts:
                self.refuse("%s: use %r names none of the texts (%s)"
                            % (pw, p["use"], ", ".join(sorted(texts)) or "the spec has none"))
            elif p.get("use") in self.unusable:
                pass                                    # its words cannot be read, and that is said once
            elif "image" not in p and "story" not in p and not self.has_words(self.words(p)):
                self.refuse("%s shows nothing: give it an image, a story or text" % pw)
            for k in ("image", "story"):
                if k in p:
                    self.image(p[k], "%s %s" % (pw, k))

    def words(self, p):
        """A post's text, headline and description: the texts entry it uses, its own winning."""
        return dict(self.spec.get("texts", {}).get(p.get("use"), {}), **carried(p, TEXT))

    @staticmethod
    def has_words(w):
        return any(paragraphs(w.get(k)) for k in TEXT)

    def image(self, given, where):
        p = Path(os.path.expanduser(given))
        p = p if p.is_absolute() else self.path.parent / p
        if not p.is_file():
            self.refuse("missing image: %s %s (%s)" % (where, given, p))
            return
        ctype, packed = mimetypes.guess_type(p.name)
        if ctype not in SHOWN or packed:
            self.refuse("not an image the server serves as one: %s %s (%s); use .png, .jpg, .gif, .webp, .avif or .svg"
                        % (where, given, p))
            return
        self.sources[given] = p

    # -- building ------------------------------------------------------------- #

    def write(self, dest, rel, data):
        path = dest / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        self.files.append(rel)

    def build(self, dest):
        """The round as a compare-choices manifest in `dest`, an empty folder. Returns the manifest's path."""
        (dest / "base").mkdir(parents=True, exist_ok=True)
        self.names = {}
        for given, src in self.sources.items():
            data = src.read_bytes()
            stem = re.sub(r"[^A-Za-z0-9_-]+", "-", src.stem).strip("-")[:40] or "image"
            rel = "base/img/%s-%s%s" % (stem, hashlib.sha256(data).hexdigest()[:12], src.suffix.lower())
            self.names[given] = "/img/" + rel.rsplit("/", 1)[1]
            if rel not in self.files:
                self.write(dest, rel, data)
        decisions = []
        for i, d in enumerate(self.spec["decisions"], 1):
            # Folders are numbered, so an id is never a path; compare-choices.py judges the id itself.
            page = "round/%d/index.html" % i
            pages = [self.page(d, posts) for posts in [d["keep"]["posts"]] + [c["posts"] for c in d["choices"]]]
            self.write(dest, "base/" + page, pages[0])
            choices = [dict(carried(d["keep"], ("text",)), c="1", kind="keep", name=self.tool.KEEP_NAME)]
            for j, c in enumerate(d["choices"], 2):
                folder = "choices/%d-%d" % (i, j)
                self.write(dest, "%s/%s" % (folder, page), pages[j - 1])
                choices.append(dict(carried(c, ("name", "text", "recommended", "codex_call")), c=str(j), kind="folder",
                                    folder=folder))
            # compare-choices.py keeps a pick whose decision, choice id and choice name are the same. The pages
            # name each image by its bytes, so a changed image or word is a different decision.
            mark = hashlib.sha256(b"\0".join(pages)).hexdigest()[:8]
            named = {"id": "%s-%s" % (d["id"], mark)} if isinstance(d.get("id"), str) and d["id"] else {}
            decisions.append(dict({"widths": WIDTHS}, **dict(carried(d, ("id", "title", "why", "widths")), **named),
                                  pages=[{"name": "The images", "path": "/round/%d/" % i}], choices=choices))
        manifest = dict(carried(self.spec, ("title", "lede", "id", "port")), base={"snapshot_dir": "base"},
                        decisions=decisions)
        self.write(dest, "manifest.json", (json.dumps(manifest, indent=1) + "\n").encode("ascii"))
        return dest / "manifest.json"

    def page(self, d, posts):
        body = "".join(self.post(p) for p in posts) or '<p class="nothing">Nothing is there today.</p>'
        text = ('<!doctype html>\n<html lang="en"><head><meta charset="utf-8"><meta name="viewport" '
                'content="width=device-width,initial-scale=1"><title>%s</title><style>%s</style></head>\n'
                '<body><main class="round">%s</main></body></html>\n' % (esc(str(d.get("title", ""))), CSS, body))
        return text.encode("utf-8", "replace")

    def img(self, given, label, css="art"):
        return '<img class="%s" src="%s" alt="%s">' % (css, self.names[given], esc(label))

    def post(self, p):
        """One post: the feed post mock when it has words, else its image; its Stories image beside it."""
        w = self.words(p)
        label = p.get("label", "")
        head = '<p class="label">%s</p>' % esc(label) if label.strip() else ""
        art = self.img(p["image"], label) if "image" in p else ""
        out = ""
        if self.has_words(w):
            words = "".join("<p>%s</p>" % esc(x) for x in paragraphs(w.get("text")))
            words = '<div class="words">%s</div>' % words if words else ""
            out = '<section class="item">%s<article class="post">%s%s%s%s</article></section>' % (
                head, self.who(), words, art, self.link(w))
        elif art:
            out = '<section class="item bare">%s%s</section>' % (head, art)
        if "story" in p:
            out += '<section class="item story"><p class="label">Stories</p>%s</section>' % self.img(p["story"], "Stories")
        return out

    def who(self):
        a = self.spec.get("account", {})
        name, line = a.get("name", ""), a.get("line", "")
        if not (name or line or "picture" in a):
            return ""
        face = self.img(a["picture"], "", "face") if "picture" in a else '<span class="face">%s</span>' % esc(
            "".join(x[0] for x in name.split()[:3]).upper())
        return '<div class="who">%s<div><div class="name">%s</div><div class="line">%s</div></div></div>' % (
            face, esc(name), esc(line))

    def link(self, w):
        headline, description = w.get("headline", ""), w.get("description", "")
        if not (headline.strip() or description.strip()):
            return ""
        a = self.spec.get("account", {})
        button = '<div class="button">%s</div>' % esc(a["button"]) if a.get("button") else ""
        return ('<div class="link"><div><div class="site">%s</div><div class="headline">%s</div>'
                '<div class="description">%s</div></div>%s</div>'
                % (esc(a.get("site", "")), esc(headline), esc(description), button))


# --------------------------------------------------------------------------- the built folder

def built_files(out):
    """What this tool wrote in `out` (its marker's list), [] for an absent or empty folder, or None when `out`
    holds something this tool did not build."""
    try:
        files = json.loads((out / MARKER).read_text(encoding="utf-8"))["files"]
        if isinstance(files, list) and all(isinstance(f, str) for f in files):
            return files
    except (OSError, ValueError, KeyError, TypeError):
        pass
    if out.is_dir():
        return None if os.listdir(out) else []
    return None if out.exists() else []


def install(built, files, out, tool):
    """Make `out` hold the round in `built`: remove what an earlier build wrote and this one does not, and write
    only what differs, the manifest last."""
    for rel in built_files(out):
        old = tool.inside(out, rel)
        if rel not in files and old is not None and old.is_file():
            old.unlink()
    out.mkdir(parents=True, exist_ok=True)
    (out / MARKER).write_bytes((json.dumps({"files": files}, indent=1) + "\n").encode("ascii"))
    for rel in files:
        data, to = (built / rel).read_bytes(), out / rel
        if not to.is_file() or to.read_bytes() != data:
            to.parent.mkdir(parents=True, exist_ok=True)
            to.write_bytes(data)


def run(args, tool):
    rnd = Round(args.spec, tool)
    out = None
    if rnd.read() and args.cmd != "check":
        out = Path(os.path.expanduser(args.out)).resolve() if args.out else rnd.path.parent / (rnd.path.stem + "-page")
        if built_files(out) is None:
            rnd.refuse("%s holds files this tool did not write: name an empty or new folder with --out" % out)
    if rnd.problems:
        for p in rnd.problems:
            emit("REFUSED", p)
        return EXIT_INVALID
    tmp = Path(tempfile.mkdtemp(prefix="compare-images-"))
    try:
        manifest = rnd.build(tmp)
        if args.cmd == "check":
            return tool.main(["check", str(manifest)] + (["--live"] if args.live else []))
        plan = tool.Plan(manifest)
        if not plan.validate():
            plan.report()
            return EXIT_INVALID
        install(tmp, rnd.files, out, tool)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    emit("built", "%s decisions=%d images=%d" % (out / "manifest.json", len(plan.m["decisions"]), len(rnd.sources)))
    if args.cmd == "build":
        return EXIT_OK
    argv = ["serve", str(out / "manifest.json")]
    for flag, value in (("--port", args.port), ("--owner", args.owner)):
        if value is not None:
            argv += [flag, str(value)]
    return tool.main(argv)


def main(argv=None):
    if not TOOL.is_file():
        emit("REFUSED", "compare-choices.py is not beside this script (%s)" % TOOL)
        return EXIT_INVALID
    tool = load_tool()
    ap = argparse.ArgumentParser(prog="compare-images.py", description="One comparison page for an image round.")
    sub = ap.add_subparsers(dest="cmd")
    c = sub.add_parser("check", help="check SPEC: build the round in a temp folder (--live: and GET every frame)")
    c.add_argument("--live", action="store_true")
    s = sub.add_parser("serve", help="build SPEC and serve its comparison page")
    s.add_argument("--port", type=int, default=None)
    s.add_argument("--owner", type=tool.session_id_arg, default=None, metavar="SESSION_ID",
                   help="the session the picks go to, as for compare-choices.py serve")
    b = sub.add_parser("build", help="build SPEC's folder and stop")
    for p in (s, b):
        p.add_argument("--out", default=None, metavar="DIR", help="default: <SPEC's name>-page beside SPEC")
    for p in (c, s, b):
        p.add_argument("spec", metavar="SPEC", help="the round's spec file (JSON); this script's docstring has its form")
    try:
        args = ap.parse_args(sys.argv[1:] if argv is None else argv)
    except SystemExit as e:
        return EXIT_USAGE if e.code else EXIT_OK
    if not args.cmd:
        ap.print_usage()
        return EXIT_USAGE
    return run(args, tool)


if __name__ == "__main__":
    sys.exit(main())
