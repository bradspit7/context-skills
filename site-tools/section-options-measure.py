#!/usr/bin/env python
"""section-options-measure.py -- render ONE section-options fragment in its own headless browser and measure it.

Shared website tool, installed at ~/.claude/site-tools/. Moved from one website project's
scripts/section-options-measure.py; the checks after "THE CHECKS" below were folded in from two other
projects' October option rounds (the tools of a look-options round and of a layout-rethink round). Every
project value comes from the project's site-tools.json, tools["section-options"] (load_site): the docroot,
the stylesheets (css_links), the article host chain and prefix (in_article), the port wraps (port_wraps), the
callback link (cta) and extra locked patterns (locked). A project with no such block is refused (exit 2),
never measured with another project's markup.

Why (2026-10-18, "section-options measures where Request a Callback lands on a phone"): one page's
run 3 shipped three options whose Request a Callback sat 1,004 / 1,119 / 1,585 px into the section at 390px
while the brief asked for it inside the first answer block, and option A's finalize pass "accepted" the
overrun. Every verify agent reasoned about position from the markup; none rendered it. This is the render.

Per width (default 390x844 and 1280x900) it reports, relative to the TOP of the option's own section
(the first element carrying the scope class opt-<key>):
  callbackPx  the y of the callback link among the VISIBLE links matching the callback selector (--callback-selector,
              default the project's cta.callback_selector), picked by its words (CALLBACK_JS below: one site's service pages
              put a Verify button first with the same href); -1 = none visible (a display:none / visibility:hidden /
              opacity:0 / 1px duplicate never counts). callbackText is its words, callbackRule how it was picked, and
              callbackLinks lists EVERY visible match by its words and px, so the Verify button is listed beside it.
  telPx       the y of the highest visible a[href^="tel:"]
  telWrapped  how many visible tel: links break over more than one line (one site's gilt-text round: a phone
              number split across two lines)
  minFontPx   the smallest computed font-size of any visible, non-empty text node in the section (text inside
              <svg> is skipped: its size is scaled by the viewBox); 0 = no visible text found
  overflowPx  how far the page scrolls sideways (documentElement.scrollWidth - clientWidth)
  fontsFailed the font faces the page asked for that failed to load (document.fonts, status "error")
plus sectionHeightPx, sectionWidthPx and viewportHeight, so a caller can express px as screens.

The fragment is rendered the way a page shows it once its scripts are off: its <script> blocks stripped and any
JS-resolved reveal base state neutralised (harden-fragment-css.py's own functions), inside the project's article
host chain with --in-article (for example <section class="section light"><div class="container"><div class="article-body
prose-content">), with the in-article prefix applied in memory (idempotent, so an already hardened file is
unchanged). Stylesheets: the <link rel="stylesheet"> hrefs of --reference, else --css (default the project's
css_links), served from the docroot by a throwaway local server; the file on disk is never written.

--port-wrap NAME renders it at the width it will SHIP at when the port removes the section's side card
(added 2026-10-18, #415(e)): inside the real page's grid (the wrap's outer chain, then its host element
with the port's class added, then its main column; then the article chain with --in-article), where the wrap's
sheet gives the main column the card's place (for example .rail-grid-wrap gets .fullspan-wrap, from redesign.css,
columns 2-3 at 961px and up). A page that does not load that sheet does not carry the rule, so it is inlined, READ
from the docroot's copy at run time (never copied here); a sheet without the rule is exit 2. port_wraps,
apply_port_wrap() and port_wrap_css() are also what the page scrub (harden-fragment-css.py --strip-scripts
--port-wrap), section-options-portsim.py and section-options-compare.py use, so they agree on one rule.

Controls (exit 2, never a verdict, when one fails): the browser's innerWidth must equal the requested width
(a zero-width or mis-sized viewport measures nothing real), the empty host page must not scroll sideways on
its own, the scope element must exist, and TWO renders of the same fragment at the same width must agree on
every number above (one project's live-vs-live controls: a full-page render measurably differed 1 time in 4, so a
measurement that does not repeat is not one).

THE CHECKS (on by default; --no-checks skips them, for a designer's quick look). Each reports whether it ran:
a check that could not run says so and why, never an empty list.
  axe         axe-core (AXE_VERSION, loaded from cdnjs with its published SRI hash; offline = loaded false, never 0
              violations) on the section, per width: the WCAG 2.0/2.1/2.2 A and AA rules, which include
              color-contrast, link-in-text-block and target-size (WCAG 2.5.8: tap targets at least 24 px or spaced).
              One project ran color-contrast and link-in-text-block by hand on 2026-10-06.
  painted     for every node axe could NOT score for contrast (a gradient or image under the text: global rule
              G#389), the painted pixels: an element shot with its text made transparent gives the background (its
              modal pixel), the shot as rendered gives the glyph pixel furthest from it; the ratio of the two is
              reported. The background is exact; the glyph pixel is a bound (antialiasing) (after one
              project's groundtruth.py).
  focus       every focusable element in the section, reached with the Tab key (no scripted focus()), and whether
              its look changes when focused (outline, box-shadow, border, background or text decoration): an
              element Tab never reaches, or one that shows no change, is listed (one project's focus.py measured the ring).
  webkit      the same measurements in WebKit (Safari's engine) on the iPhone SE (3rd gen) and iPhone 13 profiles,
              at device scale 1; WebKit not installed = ok false with the fix, never a Chromium render called Safari
              (after one project's webkit.py and webkit_check.py round tools).
  scripts     every <script> block of the fragment as written (before the strip): JavaScript through
              `node --check`, JSON-LD through a JSON parse (after one project's static_checks.py).
  locked      with --reference and --locked-id ID: the element with that id in the reference page is the section
              today, and every locked item in it (a form's action, each hidden field's name, each tel:/mailto: link,
              the anti-spam widget, JSON-LD, and the project's own `locked` patterns) must appear in the fragment at
              least as many times; a missing one is listed (one project's build_claude_variants.py locked-content check,
              made per option). A section with NO id is named by its text instead: --locked-text-file PATH holds the exact
              substring of the reference the option replaces (compare-choices' replace_text, e.g. a saved
              section-today.html); --locked-id wins when both are given. Line endings are ignored (every CRLF is read
              as LF on both sides) and the text must occur exactly once in the reference: 0 or 2+ occurrences, or an
              empty text, is a check that did not run (ok false, the count in the error), never a verdict. With
              --locked-text-digest HEX8 the text must hash to it (FNV-1a 32 of its UTF-8 bytes, CRLF read as LF), so
              the file and the text the workflow was given can never silently differ.
              --lock-words (the workflow's lockWords) adds the section's words: each h1-h6, p, li, dt, dd, td, th,
              figcaption, caption and summary as its visible text with every whitespace removed (re-indenting,
              re-wrapping, a re-tagged heading or a styled numeral still match; a cut or reworded block does not;
              script, style and template text, and anything under a `hidden` attribute or an inline display:none or
              visibility:hidden, is not visible), each <a href> not starting with #, and each <img src>. A text
              block's words must occur in the option's whole visible text at least as often as in the section's own
              (so two blocks with the same words need two occurrences); a link or image in its own <a href>/<img src>.
              A class-based CSS rule that hides content is not seen (the words tier reads markup, not the render).
              NOT in the words tier: emphasis (bold, italics), the order of the blocks, and search words as such.
              Nothing to check: a section today with no locked item at all is ok false ("nothing to check"), never
              a pass of 0 items (pass --lock-words to lock its words).

--shots [DIR] also saves one PNG of the section per width (opt-<key>-<width>.png, clipped to the section)
so a designer can open it with the Read tool; DIR defaults to a per-fragment folder under the OS temp dir.

Output: ONE line of JSON on stdout (ASCII), with a `summary` object a relay can copy (summary_of()). Exit 0 =
measured, 2 = could not measure (the JSON says why). It never exits 1: whether a number is acceptable is the
caller's call (section-options.js callbackMaxPx and its cautions).

Usage (from the project root; the interpreter is "python", never "python3"):
  python "$HOME/.claude/site-tools/section-options-measure.py" FRAGMENT --key a [--in-article] [--port-wrap NAME]
         [--reference REF.html] [--locked-id ID | --locked-text-file SECTION.html [--locked-text-digest HEX8]]
         [--lock-words] [--css /a.css,/b.css] [--callback-selector SEL] [--widths 390,1280]
         [--shots [DIR]] [--no-checks] [--root DIR]
  python "$HOME/.claude/site-tools/section-options-measure.py" --selftest   (real browser, synthetic fragments)
"""
import contextlib
import functools
import html.parser
import http.server
import importlib.util
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import unicodedata

if hasattr(sys.stdout, "reconfigure"):  # cp1252 consoles crash on non-ASCII output (#244)
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import sitetools  # noqa: E402
from sitebrowser import open_browser  # noqa: E402

TOOL = "section-options"
TEL = 'a[href^="tel:"]'
HEIGHTS = {390: 844}  # any other width gets 900 (the 1280 renders on record)
HOST_PATH = "/__so_measure__.html"
CONTROL_PATH = "/__so_control__.html"
# The comparison page's inlined copy of a port-wrap rule. One project hand-fixed a comparison page with this
# id, so the scrub sees that page as already done.
PORT_STYLE_ID = "cmp-port-width"
# Which visible callback-selector link is the callback (CALLBACK_JS): its words say so; a coverage-check label is set
# aside. A project's cta.callback_words / cta.skip_words replace these.
DEFAULT_CALLBACK_WORDS = r"\bcall[\s-]?back\b"
DEFAULT_SKIP_WORDS = r"\bverif(?:y|ies|ied|ication)\b|\bcheck\b.{0,30}\b(?:coverage|insurance|benefits)\b"
# THE CHECKS
AXE_VERSION = "4.10.2"
AXE_URL = "https://cdnjs.cloudflare.com/ajax/libs/axe-core/%s/axe.min.js" % AXE_VERSION
AXE_SRI = "sha512-L2dmfC6LEkRQ7X+1d1KEBA3Qe/E8OvB4kSSr+luMNilFtuBsvglrQcdM9jd6uiFbeI+Pqax+M6s/vak/okidBw=="  # cdnjs API
AXE_TAGS = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"]
WEBKIT_DEVICES = ("iPhone SE (3rd gen)", "iPhone 13")
PAINTED_MAX = 12  # unscorable contrast nodes measured per width
# The locked-content check (one project's build_claude_variants.py patterns, generalized): each is (label, regex); the regex's
# group 1 (else the whole match) is the item, counted with multiplicity. A project's `locked` entries add to these.
DEFAULT_LOCKED = (
    ("form action", r"""<form\b[^>]*\baction\s*=\s*["']([^"']+)"""),
    ("hidden field", r"""<input\b(?=[^>]*\btype\s*=\s*["']?hidden)[^>]*\bname\s*=\s*["']([^"']+)"""),
    ("phone link", r"""\bhref\s*=\s*["'](tel:[^"']+)"""),
    ("mail link", r"""\bhref\s*=\s*["'](mailto:[^"']+)"""),
    ("anti-spam widget", r"""\bclass\s*=\s*["'][^"']*\b(cf-turnstile|g-recaptcha|h-captcha)\b"""),
    ("structured data", r"""<script\b[^>]*type\s*=\s*["']application/ld\+json"""),
)
# The words tier (--lock-words): the text blocks a section's words live in, by label.
WORD_BLOCKS = {"h1": "heading", "h2": "heading", "h3": "heading", "h4": "heading", "h5": "heading", "h6": "heading",
               "p": "paragraph", "li": "list item",
               "dt": "text", "dd": "text", "td": "text", "th": "text", "figcaption": "text", "caption": "text",
               "summary": "text"}
WORD_LABELS = frozenset(WORD_BLOCKS.values())
# Text inside these is not visible text, nor is text under an element carrying the `hidden` attribute or an inline
# style that hides it (Codex 20261112-112025-029ba3 #2: an option that moved the section into <div hidden> passed).
# A class-based CSS rule that hides content is not seen here: the words tier reads markup, not the render.
HIDDEN_TEXT = frozenset(("script", "style", "template"))
INLINE_HIDDEN_RE = re.compile(r"\b(?:display\s*:\s*none|visibility\s*:\s*hidden)\b", re.I)
# The start tags that end an open <p> (the HTML parsing spec's "close a p element" list), as a browser applies them.
P_ENDERS = frozenset(("address", "article", "aside", "blockquote", "center", "details", "dialog", "dir", "div", "dl",
                      "fieldset", "figcaption", "figure", "footer", "form", "h1", "h2", "h3", "h4", "h5", "h6",
                      "header", "hgroup", "hr", "li", "dd", "dt", "listing", "main", "menu", "nav", "ol", "p",
                      "plaintext", "pre", "search", "section", "summary", "table", "ul", "xmp"))
# A <p> is closed only inside its own button scope: one of these between it and the new tag shields it.
P_SCOPE = frozenset(("button", "table", "td", "th", "caption", "html", "marquee", "object", "applet", "template"))
LOCKED_NOT_RUN = "not run: needs --reference and --locked-id or --locked-text-file"
LOCKED_NOTHING = ("nothing to check: the section today carries no locked item (form action, hidden field, call or mail "
                  "link, anti-spam widget, structured data or a project pattern)")
LOCKED_WORDS_HINT = ("; pass --lock-words (the workflow's lockWords) to lock its headings, paragraphs, list items, links "
                     "and images")
_SEL_RE = re.compile(r"^[a-z][a-z0-9-]*(?:\.[A-Za-z0-9_-]+)*$")


class Site:
    """The project's values this tool reads: its docroot and tools["section-options"] block, or a selftest fixture's.
    in_article is {"prefix", "chain"} or None; port_wraps {name: {host, add, main, sheet, outer?, remove?, note?}}."""

    def __init__(self, docroot, css_links=(), in_article=None, port_wraps=None, cta=None, locked=(), root=None,
                 reveal=()):
        self.root, self.docroot = root, docroot
        self.css_links = list(css_links)
        self.in_article = in_article or None
        self.port_wraps = dict(port_wraps or {})
        cta = cta or {}
        self.callback_selector = cta.get("callback_selector", "")
        self.callback_words = cta.get("callback_words") or DEFAULT_CALLBACK_WORDS
        self.skip_words = cta.get("skip_words") or DEFAULT_SKIP_WORDS
        self.locked = list(DEFAULT_LOCKED) + [(x["label"], x["pattern"]) for x in locked]
        self.reveal = [tuple(x) for x in reveal]
        for label, pat in self.locked:
            try:
                re.compile(pat)
            except re.error as e:
                raise ValueError("locked pattern %r does not compile: %s" % (label, e))
        for chain in ([self.in_article["chain"]] if self.in_article else []) + \
                [w.get("outer", []) for w in self.port_wraps.values()]:
            for sel in chain:
                if not _SEL_RE.match(sel):
                    raise ValueError("host chain entry %r is not tag.class.class (e.g. div.article-body)" % sel)


def load_site(root=None):
    """The Site of the project at `root` (default: the git top level of the working directory). Raises ValueError
    (with the reason) when it has no site-tools.json, an invalid one, or no tools["section-options"] block."""
    root = root or sitetools.find_root()
    if not root:
        raise ValueError("no project root (not in a git repo and CLAUDE_PROJECT_DIR unset)")
    try:
        cfg = sitetools.load(root)
    except sitetools.ConfigError as e:
        raise ValueError(str(e))
    block = cfg["tools"].get(TOOL)
    if not block:
        raise ValueError("%s has no tools[%r] block: this project has not configured section-options"
                         % (os.path.join(root, sitetools.CONFIG_NAME), TOOL))
    return Site(os.path.join(root, cfg["site"]["docroot"]), block.get("css_links", []), block.get("in_article"),
                block.get("port_wraps"), block.get("cta"), block.get("locked", []), root, block.get("reveal", []))


def open_tags(chain):
    """['section.section.light', 'div.container'] -> ('<section class="section light"><div class="container">',
    '</div></section>')."""
    opens, closes = [], []
    for sel in chain:
        tag, _, cls = sel.partition(".")
        opens.append('<%s class="%s">' % (tag, cls.replace(".", " ")) if cls else "<%s>" % tag)
        closes.insert(0, "</%s>" % tag)
    return "".join(opens), "".join(closes)


def _harden():
    spec = importlib.util.spec_from_file_location("harden_fragment_css", os.path.join(HERE, "harden-fragment-css.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def stylesheet_hrefs(reference_html):
    """The href of every <link rel="stylesheet"> a screen applies, in order (a pure function; selftested). A link
    inside a comment, a <script> or a <style> is text, not markup; a disabled link, or one whose media names only
    print or speech, styles nothing on a screen (Codex's review of 8e262310: a commented-out redesign.css link was
    read as loaded, so the port-width rule was never inlined)."""
    out = []
    for tag in re.findall(r"<link\b[^>]*>", _PAGE_PROTECTED_RE.sub("", reference_html), re.I):
        if not re.search(r"""\brel\s*=\s*["']?[^"'>]*\bstylesheet\b""", tag, re.I):
            continue
        if re.search(r"(?<![\w-])disabled(?![\w-])", tag, re.I):
            continue
        media = re.search(r"""(?<![\w-])media\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s"'>]+))""", tag, re.I)
        media = next((g for g in media.groups() if g is not None), "") if media else ""
        if re.search(r"\b(?:print|speech)\b", media, re.I) and not re.search(r"\b(?:screen|all)\b", media, re.I):
            continue
        m = re.search(r"""\bhref\s*=\s*["']([^"']+)["']""", tag, re.I)
        if m:
            out.append(m.group(1))
    return out


def local_path(href):
    """public/-relative path for a root- or page-relative href; None for an absolute URL."""
    if re.match(r"^[a-z]+:|^//", href, re.I):
        return None
    return href.split("#")[0].split("?")[0].lstrip("/")


def loads_sheet(css_hrefs, sheet):
    """True when one of the stylesheet hrefs is the docroot's own `sheet` (query and fragment ignored). A sheet of
    that name in another folder is not the file the rule is read from, so it does not count (Codex's review of
    8e262310)."""
    return any(local_path(h) == sheet for h in css_hrefs)


def port_wrap_rules(css, cls):
    """Every rule of a stylesheet whose selector names the whole class token .cls, each kept inside the @media /
    @supports blocks around it (the other rules in those blocks left out); comments are never read as rules. Pure.
    Brace matching is harden-fragment-css.py's string- and comment-aware _find_block_end."""
    end_of = _harden()._find_block_end
    tok = re.compile(r"\." + re.escape(cls) + r"(?![\w-])")
    out, i, n = [], 0, len(css)
    while i < n:
        if css[i] in " \t\r\n;}":
            i += 1
            continue
        j = i
        while j < n and css[j] not in "{;":  # a comment is skipped whole, so its braces never end a prelude
            if css.startswith("/*", j):
                k = css.find("*/", j + 2)
                j = n if k < 0 else k + 2
                continue
            j += 1
        if j >= n:
            break
        if css[j] == ";":  # a block-less at-rule (@import, @charset)
            i = j + 1
            continue
        end = end_of(css, j)
        prelude = re.sub(r"/\*.*?\*/", " ", css[i:j], flags=re.S).strip()
        if prelude.startswith("@"):
            if re.match(r"@(media|supports)\b", prelude, re.I):
                inner = port_wrap_rules(css[j + 1:end - 1], cls)
                if inner:
                    out.append(prelude + "{" + "".join(inner) + "}")
        elif tok.search(prelude):
            out.append(prelude + css[j:end])
        i = end
    return out


def wrap_spec(name, port_wraps):
    """The project's port wrap `name`, or ValueError naming the known ones (never a prototype or a default)."""
    if not isinstance(port_wraps, dict) or name not in port_wraps:
        raise ValueError("unknown port wrap %r (known: %s)" % (name, ", ".join(sorted(port_wraps or {})) or
                                                                 "none: the project's site-tools.json has no port_wraps"))
    return port_wraps[name]


def port_wrap_css(name, docroot, port_wraps):
    """The CSS a page needs for port wrap `name` when it does not load the sheet itself: the sheet's rules naming
    the added class, read from `docroot`. Raises ValueError for an unknown wrap, a missing sheet or a sheet with no
    such rule (an empty result would render the narrow column and call it the port)."""
    spec = wrap_spec(name, port_wraps)
    path = os.path.join(docroot, spec["sheet"])
    try:
        with open(path, encoding="utf-8") as fh:
            css = fh.read()
    except OSError as e:
        raise ValueError("cannot read %s for the .%s rule: %s" % (path, spec["add"], e))
    rules = port_wrap_rules(css, spec["add"])
    if not rules:
        raise ValueError("%s has no rule naming .%s" % (path, spec["add"]))
    return "".join(rules)


# Regions of a page where a class="..." is text, not markup.
_PAGE_PROTECTED_RE = re.compile(r"<style\b[^>]*>.*?</style>|<script\b[^>]*>.*?</script>|<!--.*?-->", re.I | re.S)
_TAG_RE = re.compile(r"""<[A-Za-z](?:[^>"']|"[^"]*"|'[^']*')*>""")
_TAG_NAME_RE = re.compile(r"<[A-Za-z][^\s/>]*")
_ATTR_RE = re.compile(r"""[\s/]*([^\s"'>/=]+)(?:\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s"'=<>`]+)))?""")


def _class_attr(tag):
    """(start, end, value, quoted) of a tag's class attribute value, or None. The attributes are read one after
    another, so a data-class="..." or a class="..." written inside another attribute's value is never taken for it
    (Codex's review of 8e262310: the old regex edited data-class and reported the host widened), and an unquoted
    class=x is found. The first class attribute wins, as in a browser."""
    pos = _TAG_NAME_RE.match(tag).end()
    while True:
        a = _ATTR_RE.match(tag, pos)
        if not a or a.end() == pos:
            return None
        if a.group(1).lower() == "class":
            for g in (2, 3, 4):
                if a.group(g) is not None:
                    return a.start(g), a.end(g), a.group(g), g != 4
            return None
        pos = a.end()


def apply_port_wrap(page_html, name, docroot, port_wraps):
    """A whole page (an assembled comparison page) as it will look after the port: `add` on every `host` element,
    and the shared rule inlined before </head> (<style id=PORT_STYLE_ID>) unless the page loads the sheet itself or
    already carries that block. Returns (html, stats {name, hosts, classed, rule}); hosts 0 means the page has no
    host to widen (the caller must say so). Idempotent. Raises ValueError as port_wrap_css does. Writes nothing."""
    spec = wrap_spec(name, port_wraps)
    stats = {"name": name, "hosts": 0, "classed": 0, "rule": ""}

    def fix(m):
        tag = m.group(0)
        cm = _class_attr(tag)
        if not cm or spec["host"] not in cm[2].split():
            return tag
        stats["hosts"] += 1
        if spec["add"] in cm[2].split():
            return tag
        stats["classed"] += 1
        value = cm[2].rstrip() + " " + spec["add"]
        return tag[:cm[0]] + (value if cm[3] else '"%s"' % value) + tag[cm[1]:]

    parts, last = [], 0
    for pm in _PAGE_PROTECTED_RE.finditer(page_html):
        parts.append(_TAG_RE.sub(fix, page_html[last:pm.start()]))
        parts.append(pm.group(0))
        last = pm.end()
    parts.append(_TAG_RE.sub(fix, page_html[last:]))
    html = "".join(parts)
    if loads_sheet(stylesheet_hrefs(html), spec["sheet"]):
        port_wrap_css(name, docroot, port_wraps)  # a linked sheet without the rule is the narrow column again: raises
        stats["rule"] = "sheet-linked"
    elif re.search(r"""<style\b[^>]*\bid\s*=\s*["']?%s["'\s>]""" % re.escape(PORT_STYLE_ID), html, re.I):
        stats["rule"] = "present"
    else:
        head_end = re.search(r"</head\s*>", html, re.I)
        if not head_end:
            raise ValueError("the page has no </head> to put the .%s rule before" % spec["add"])
        nl = "\r\n" if "\r\n" in html else "\n"
        block = ('<style id="%s">/* section-options portWrap %s: the page loads no %s, so its shared .%s rule is '
                 'copied here (read from that file by the scrub) and each option shows at its port width. */%s</style>'
                 % (PORT_STYLE_ID, name, spec["sheet"], spec["add"], port_wrap_css(name, docroot, port_wraps)))
        html = html[:head_end.start()] + block + nl + html[head_end.start():]
        stats["rule"] = "inlined"
    return html, stats


def prepare_fragment(html, key, in_article):
    """The fragment as a page shows it with its scripts off: scripts out, reveal bases neutralised, and with
    in_article (the project's {"prefix", "chain"}) the in-article prefix."""
    h = _harden()
    stats = h.new_stats()
    html, _n = h.strip_scripts(html)
    if in_article:
        html = h.process_fragment(html, in_article["prefix"], "opt-" + key, stats)
    html = h.neutralize_reveal_base(html, stats)
    return html


def host_page(fragment_html, css_hrefs, in_article, port_wrap=None, port_css=""):
    """The measuring page. in_article (the project's {"prefix", "chain"}) puts the fragment inside the article host
    chain; port_wrap (a port_wraps entry) puts it in the real page's grid with the port's class added, and port_css
    (the rule, when the stylesheets do not carry it) goes in the head. With both, the wrap's chain replaces every
    article-chain element but the innermost (for example section.light > wrap > main > article-body)."""
    links = "\n".join('<link rel="stylesheet" href="%s">' % h.replace('"', "&quot;") for h in css_hrefs)
    body = fragment_html
    if in_article:
        chain = in_article["chain"]
        o, c = open_tags(chain[-1:])
        body = o + "\n" + body + "\n" + c
        if not port_wrap:
            o, c = open_tags(chain[:-1])
            body = o + body + c
    if port_wrap:
        spec = port_wrap
        o, c = open_tags(list(spec.get("outer", [])) + ["div.%s.%s" % (spec["host"], spec["add"]), "div." + spec["main"]])
        body = o + "\n" + body + "\n" + c
    port_style = '\n<style id="%s">%s</style>' % (PORT_STYLE_ID, port_css) if port_css else ""
    return ("<!DOCTYPE html><html lang=\"en\"><head><meta charset=\"UTF-8\">"
            "<meta name=\"viewport\" content=\"width=device-width, initial-scale=1.0\"><title>measure</title>\n"
            + links + port_style + "\n<style>html{scroll-behavior:auto!important}</style></head><body><main>\n"
            + body + "\n</main></body></html>")


# The one visibility rule (a <=1px box, display:none, visibility:hidden or opacity:0 never counts), shared with
# scripts/section-options-portsim.py, which imports it rather than keeping a copy.
SHOWN_JS = r"""  const shown = (el) => {
    const r = el.getBoundingClientRect();
    if (r.width <= 1 || r.height <= 1) return false;
    if (el.checkVisibility && !el.checkVisibility({ checkOpacity: true, checkVisibilityCSS: true })) return false;
    return true;
  };
"""

# Which of the visible callback-selector links is Request a Callback (2026-10-18, #415(e)). One site's service
# pages put a Verify button FIRST with the SAME href (/contact.html#request-appointment), so "the highest visible
# match" was the Verify button: every "Request a Callback N px" of one run was Verify's (657 against the real 727
# on option A). No selector separates the two; the words the visitor reads do. pickCallback(links), links being the
# VISIBLE matches as {y, text}:
#   1. one link: it is the callback whatever its words say (the old behaviour, so a fragment whose only callback-href
#      link is worded oddly is still measured);
#   2. several: the highest whose words say call back / callback ("Request a Callback", "request a call back");
#   3. none says so: the highest that is not a Verify / coverage-check label (so "Ask us to call you" still counts);
#   4. every one is a Verify label: none (-1), which the workflow turns into a caution for the user.
# Words first, rather than only setting Verify aside, because a page can carry other links with the same href above
# the button ("Book online", an in-text "contact us"), and the brief's limit is about the Request a Callback button.
# The words are innerText (what the visitor reads; it carries text-transform, so that run's buttons read "VERIFY MY ...",
# hence /i), else an icon link's aria-label, and only then its textContent: an icon's hidden SVG <title> ("Phone")
# must not stand in for the label (Codex's review of 8e262310). Shared with scripts/section-options-portsim.py.
CALLBACK_JS = r"""  const linkText = (el) => {
    const shownText = (el.innerText || '').replace(/\s+/g, ' ').trim();
    return (shownText || (el.getAttribute('aria-label') || '').trim()
      || (el.textContent || '').replace(/\s+/g, ' ').trim()).slice(0, 80);
  };
  const CALLBACK_WORDS = new RegExp(cbWords, 'i');  // the project's cta.callback_words (DEFAULT_CALLBACK_WORDS)
  const VERIFY_WORDS = new RegExp(skipWords, 'i');  // the project's cta.skip_words (DEFAULT_SKIP_WORDS)
  const topOf = (links) => links.reduce((b, l) => (b === null || l.y < b.y ? l : b), null);
  const pickCallback = (links) => {
    if (links.length <= 1) return { pick: links[0] || null, rule: links.length ? 'only-match' : 'none' };
    const said = links.filter((l) => CALLBACK_WORDS.test(l.text));
    if (said.length) return { pick: topOf(said), rule: 'callback-words' };
    const rest = links.filter((l) => !VERIFY_WORDS.test(l.text));
    if (rest.length) return { pick: topOf(rest), rule: 'not-verify' };
    return { pick: null, rule: 'all-verify' };
  };
"""

MEASURE_JS = r"""([key, cbSel, telSel, cbWords, skipWords]) => {
  const out = { innerWidth: window.innerWidth, innerHeight: window.innerHeight };
  const sec = document.querySelector('.opt-' + key);
  out.sectionFound = !!sec;
  out.overflowPx = Math.max(0, document.documentElement.scrollWidth - document.documentElement.clientWidth);
  if (!sec) return out;
  const top = sec.getBoundingClientRect().top + window.scrollY;
  out.sectionHeightPx = Math.round(sec.getBoundingClientRect().height);
  out.sectionWidthPx = Math.round(sec.getBoundingClientRect().width);
""" + SHOWN_JS + CALLBACK_JS + r"""  const scan = (sel) => {
    const links = [];
    let n = 0;
    for (const el of sec.querySelectorAll(sel)) {
      n++;
      if (!shown(el)) continue;
      const y = el.getBoundingClientRect().top + window.scrollY - top;
      links.push({ y, text: linkText(el) });
    }
    links.sort((p, q) => p.y - q.y);
    return { links, matches: n, visible: links.length };
  };
  const px = (l) => (l ? Math.round(l.y) : -1);
  // A project with no callback link (no cta.callback_selector) measures none: -1, never a crash on ''.
  const cb = cbSel ? scan(cbSel) : { links: [], matches: 0, visible: 0 }, tel = scan(telSel);
  const cbPick = pickCallback(cb.links);
  out.callbackPx = px(cbPick.pick); out.callbackText = cbPick.pick ? cbPick.pick.text : ''; out.callbackRule = cbPick.rule;
  out.callbackLinks = cb.links.map((l) => ({ text: l.text, px: px(l) }));
  out.callbackMatches = cb.matches; out.callbackVisible = cb.visible;
  out.telPx = px(topOf(tel.links)); out.telMatches = tel.matches; out.telVisible = tel.visible;
  let minFont = 0, sample = '';
  const tw = document.createTreeWalker(sec, NodeFilter.SHOW_TEXT);
  while (tw.nextNode()) {
    const t = tw.currentNode;
    if (!t.nodeValue.trim()) continue;
    const el = t.parentElement;
    if (!el || el.closest('svg')) continue;
    if (!shown(el)) continue;
    const fs = parseFloat(getComputedStyle(el).fontSize);
    if (!minFont || fs < minFont) { minFont = fs; sample = t.nodeValue.trim().slice(0, 40); }
  }
  out.minFontPx = Math.round(minFont * 10) / 10;
  out.minFontSample = sample;
  // A phone number broken over two lines (one site's gilt-text round): a visible tel: link with more than one
  // distinct line box.
  let wrapped = 0;
  for (const el of sec.querySelectorAll(telSel)) {
    if (!shown(el)) continue;
    const tops = new Set([...el.getClientRects()].filter((r) => r.width > 0 && r.height > 0).map((r) => Math.round(r.top)));
    if (tops.size > 1) wrapped++;
  }
  out.telWrapped = wrapped;
  out.fontsFailed = document.fonts ? [...document.fonts].filter((f) => f.status === 'error').map((f) => f.family.replace(/["']/g, '') + ' ' + f.weight) : [];
  return out;
}"""

# THE CHECKS, in the page. FOCUSABLES_JS snapshots each focusable element's look before any focus; FOCUS_STEP_JS
# reads the element Tab just focused against its snapshot.
FOCUSABLES_JS = r"""(key) => {
  const sec = document.querySelector('.opt-' + key);
  if (!sec) return [];
""" + SHOWN_JS + r"""  const sel = 'a[href], button, input:not([type=hidden]), select, textarea, summary, [tabindex]';
  const look = (el) => { const s = getComputedStyle(el); return [s.outlineStyle, s.outlineWidth, s.outlineColor, s.boxShadow,
    s.borderTopColor, s.borderTopWidth, s.borderBottomColor, s.backgroundColor, s.textDecorationLine, s.color].join('|'); };
  const out = [];
  let i = 0;
  for (const el of sec.querySelectorAll(sel)) {
    if (el.disabled || el.getAttribute('tabindex') === '-1' || !shown(el)) continue;
    el.setAttribute('data-so-focus', String(i));
    out.push({ i, label: (el.tagName.toLowerCase() + (el.id ? '#' + el.id : '') + ' "' +
      ((el.innerText || el.value || el.getAttribute('aria-label') || '').replace(/\s+/g, ' ').trim().slice(0, 40)) + '"'), look: look(el) });
    i++;
  }
  window.__soLook = look;
  return out;
}"""
FOCUS_STEP_JS = r"""() => {
  const el = document.activeElement;
  if (!el || !el.hasAttribute || !el.hasAttribute('data-so-focus')) return null;
  return { i: Number(el.getAttribute('data-so-focus')), look: window.__soLook(el) };
}"""
AXE_LOAD_JS = r"""async ([url, sri]) => {
  if (window.axe) return true;
  return await new Promise((res) => {
    const s = document.createElement('script');
    s.src = url; s.integrity = sri; s.crossOrigin = 'anonymous';
    s.onload = () => res(!!window.axe); s.onerror = () => res(false);
    document.head.appendChild(s);
    setTimeout(() => res(!!window.axe), 20000);
  });
}"""
AXE_RUN_JS = r"""async ([key, tags]) => {
  const r = await window.axe.run({ include: [['.opt-' + key]] }, { runOnly: { type: 'tag', values: tags }, resultTypes: ['violations', 'incomplete'] });
  const brief = (v) => ({ id: v.id, impact: v.impact || '', nodes: v.nodes.length, targets: v.nodes.slice(0, 5).map((n) => n.target.join(' ')), help: v.help });
  const cc = r.incomplete.find((v) => v.id === 'color-contrast');
  return { violations: r.violations.map(brief), incomplete: r.incomplete.map((v) => ({ id: v.id, nodes: v.nodes.length })),
           contrastUnscored: cc ? cc.nodes.map((n) => n.target.join(' ')) : [] };
}"""


class _Handler(http.server.SimpleHTTPRequestHandler):
    pages = {}

    def log_message(self, *a):
        pass

    def do_GET(self):
        path = self.path.split("?")[0]
        if path in self.pages:
            data = self.pages[path].encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return
        return super().do_GET()


def serve(pages, docroot):
    handler = type("H", (_Handler,), {"pages": dict(pages)})
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(handler, directory=docroot))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, "http://127.0.0.1:%d" % srv.server_address[1]


def shots_dir_for(fragment_path, key):
    stem = re.sub(r"[^A-Za-z0-9]+", "-", os.path.abspath(fragment_path)).strip("-")[-80:]
    return os.path.join(tempfile.gettempdir(), "section-options-shots", stem + "-" + key)


def viewport_control(pg, url, w):
    """Load the empty host page `url` into `pg` (its viewport already set to `w` px). None when both controls
    pass, else the reason (the caller exits 2, never a verdict): the page must report innerWidth == w, and it
    must not scroll sideways on its own."""
    pg.goto(url, wait_until="load")
    ctl = pg.evaluate("() => ({w: window.innerWidth, o: Math.max(0, document.documentElement.scrollWidth - document.documentElement.clientWidth)})")
    if ctl["w"] != w:
        return "viewport control failed: asked for %d px, the page reports innerWidth %s" % (w, ctl["w"])
    if ctl["o"] > 0:
        return "the empty host page itself scrolls sideways by %d px at %d px" % (ctl["o"], w)
    return None


CORE = ("callbackPx", "telPx", "minFontPx", "overflowPx", "sectionHeightPx")  # what two renders must agree on


def unstable_fields(first, second):
    """The CORE numbers two renders of the same fragment disagree on ([] = stable)."""
    return [k for k in CORE if first.get(k) != second.get(k)]


def element_by_id(page_html, element_id):
    """The source text of the element with id `element_id` in `page_html`, start tag through its matching end tag
    (html.parser, same-name depth tracked), or None when absent or not unique. Comments and scripts are text."""
    class Finder(html.parser.HTMLParser):
        VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}

        def __init__(self):
            super().__init__(convert_charrefs=False)
            self.hits, self.start, self.tag, self.depth, self.end = 0, None, None, 0, None

        def _pos(self):
            line, col = self.getpos()
            return line_starts[line - 1] + col

        def handle_starttag(self, tag, attrs):
            if dict(attrs).get("id") == element_id:
                self.hits += 1
                if self.start is None:
                    self.start, self.tag, self.depth = self._pos(), tag, (0 if tag in self.VOID else 1)
                    if tag in self.VOID:
                        self.end = self._pos() + len(self.get_starttag_text())
                    return
            if self.start is not None and self.end is None and tag == self.tag:
                self.depth += 1

        def handle_endtag(self, tag):
            if self.start is not None and self.end is None and tag == self.tag:
                self.depth -= 1
                if self.depth == 0:
                    rest = page_html[self._pos():]
                    self.end = self._pos() + rest.index(">") + 1

    line_starts, pos = [0], 0
    for line in page_html.splitlines(True):
        pos += len(line)
        line_starts.append(pos)
    f = Finder()
    f.feed(page_html)
    f.close()
    if f.hits != 1 or f.start is None or f.end is None:
        return None
    return page_html[f.start:f.end]


def locked_items(text, patterns):
    """{(label, item): count} for every locked pattern match in `text`."""
    out = {}
    for label, pat in patterns:
        for m in re.finditer(pat, text, re.I | re.S):
            item = m.group(1) if m.groups() and m.group(1) is not None else m.group(0)[:60]
            out[(label, item)] = out.get((label, item), 0) + 1
    return out


class _WordScan(html.parser.HTMLParser):
    """The words tier's reading of some markup: its text blocks [(label, chunks)] (nested blocks each count), every
    visible text chunk, the href of each <a href> not starting with # and the src of each <img src>, entities decoded.
    Text inside script, style or template, or under an element with the `hidden` attribute or an inline display:none /
    visibility:hidden, is not visible; an unclosed <p> (li, dt, dd) ends where a browser ends it."""
    VOID = frozenset(("area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track",
                      "wbr"))

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.stack, self.blocks, self.text, self.links, self.images, self.hidden = [], [], [], [], [], 0

    def _pop_to(self, i):
        self.hidden -= sum(1 for _t, _c, hides in self.stack[i:] if hides)
        del self.stack[i:]

    def _close(self, names, scope):
        """Close the innermost open element named in `names`, unless an element of `scope` is open inside it."""
        for i in range(len(self.stack) - 1, -1, -1):
            if self.stack[i][0] in names:
                self._pop_to(i)
                return
            if self.stack[i][0] in scope:
                return

    def handle_starttag(self, tag, attrs):
        if tag in P_ENDERS:
            self._close(("p",), P_SCOPE)
        if tag == "li":
            self._close(("li",), P_SCOPE | {"ul", "ol", "menu"})
        elif tag in ("dt", "dd"):
            self._close(("dt", "dd"), P_SCOPE | {"dl"})
        a = dict(attrs)
        hides = tag in HIDDEN_TEXT or "hidden" in a or bool(INLINE_HIDDEN_RE.search(a.get("style") or ""))
        if not self.hidden and not hides:
            if tag == "a" and a.get("href") is not None and not a["href"].startswith("#"):
                self.links.append(a["href"])
            elif tag == "img" and a.get("src"):
                self.images.append(a["src"])
        if tag in self.VOID:
            if tag == "br":
                self.handle_data(" ")
            return
        chunks = None
        if tag in WORD_BLOCKS and not self.hidden and not hides:
            chunks = []
            self.blocks.append((WORD_BLOCKS[tag], chunks))
        self.stack.append((tag, chunks, hides))
        if hides:
            self.hidden += 1

    def handle_startendtag(self, tag, attrs):  # a browser ignores the slash of <p/>: the element stays open
        self.handle_starttag(tag, attrs)

    def handle_endtag(self, tag):
        for i in range(len(self.stack) - 1, -1, -1):
            if self.stack[i][0] == tag:
                self._pop_to(i)
                return

    def handle_data(self, data):
        if self.hidden:
            return
        self.text.append(data)
        for _tag, chunks, _hides in self.stack:
            if chunks is not None:
                chunks.append(data)


def _word_scan(markup):
    scan = _WordScan()
    scan.feed(markup)
    scan.close()
    return scan


def squash(text):
    """A text block's key: NFC, no-break spaces read as spaces, then EVERY whitespace removed, so re-indenting,
    re-wrapping and a styled numeral (<span class="n">1.</span> Recurring) still match."""
    return re.sub(r"\s+", "", unicodedata.normalize("NFC", text).replace("\xa0", " "))


def word_items(markup):
    """The words tier's locked items of `markup`: ({(label, item): count}, {(label, item): shown}). A text block's
    item is its squashed text (shown: its first 60 characters, single-spaced); a link's its href, an image's its src."""
    scan = _word_scan(markup)
    want, shown = {}, {}
    for label, chunks in scan.blocks:
        raw = "".join(chunks)
        key = squash(raw)
        if not key:
            continue
        want[(label, key)] = want.get((label, key), 0) + 1
        one = " ".join(raw.split())
        shown.setdefault((label, key), one if len(one) <= 60 else one[:60] + "...")
    for label, values in (("link", scan.links), ("image", scan.images)):
        for v in values:
            want[(label, v)] = want.get((label, v), 0) + 1
    return want, shown


def word_counts(markup, want):
    """How often each words-tier item of `want` appears in `markup`: a text block as the non-overlapping occurrences
    of its key in the whole visible text squashed the same way (so a heading re-tagged as a styled div counts), a
    link or image among the markup's own <a href> / <img src> values."""
    scan = _word_scan(markup)
    whole = squash("".join(scan.text))
    have = {}
    for label, item in want:
        if label in WORD_LABELS:
            have[(label, item)] = whole.count(item)
        else:
            have[(label, item)] = (scan.links if label == "link" else scan.images).count(item)
    return have


def lf(text):
    """The line-ending rule the section-options tools share: every CRLF read as LF."""
    return text.replace("\r\n", "\n")


def fnv1a32(text):
    """FNV-1a 32 of `text`'s UTF-8 bytes, 8 lowercase hex digits (the workflow's fnv1a32(), this tool's own copy)."""
    h = 0x811C9DC5
    for b in text.encode("utf-8", "surrogatepass"):
        h = ((h ^ b) * 0x01000193) & 0xFFFFFFFF
    return "%08x" % h


def locked_check(fragment_html, reference_html, locked_id, patterns, section_text=None, words=False, digest=None):
    """The locked-content check: every locked item of the section today must appear in the fragment at least as many
    times. The section today is the reference's element `locked_id`, else (no id) the one occurrence of `section_text`
    in the reference, CRLF read as LF on both sides. words adds the words tier (word_items). A section text found 0 or
    2+ times, an empty one, one whose digest is not `digest`, or a section today with no locked item is ok false with
    the reason: never a verdict. {ok, error, today, missing: [{label, item, today, option}], by, words}."""
    res = {"ok": False, "error": "", "today": 0, "missing": [], "by": "", "words": bool(words)}
    if locked_id:
        res["by"] = "id"
        section = element_by_id(reference_html, locked_id)
        if section is None:
            res["error"] = "the reference has no single element with id %r" % locked_id
            return res
    elif section_text is not None:
        res["by"] = "text"
        text = lf(section_text)
        if digest is not None and fnv1a32(text) != digest.strip().lower():
            res["error"] = ("the section text file does not hold the text the workflow was given (its digest %s, "
                            "expected %s)" % (fnv1a32(text), digest))
            return res
        if not text:
            res["error"] = "the section text is empty"
            return res
        n = lf(reference_html).count(text)
        if n != 1:
            res["error"] = ("the section text occurs %d times in the reference (line endings ignored); it must occur "
                            "exactly once" % n)
            return res
        section = text
    else:
        res["error"] = LOCKED_NOT_RUN
        return res
    want, have = locked_items(section, patterns), locked_items(fragment_html, patterns)
    res["today"] = sum(want.values())
    res["missing"] = [{"label": lab, "item": item, "today": n, "option": have.get((lab, item), 0)}
                      for (lab, item), n in sorted(want.items()) if have.get((lab, item), 0) < n]
    if words:
        w_want, shown = word_items(section)
        # Both sides are counted the same way: a text block's key by its occurrences in the WHOLE visible text of the
        # section today and of the option. Counting the section side by blocks let one surviving occurrence satisfy
        # two blocks with the same words (a heading and a paragraph that both say "Call us today."; Codex
        # 20261112-112025-029ba3 #1), while an li holding a p still shares its one occurrence. A key two labels share
        # is reported once.
        w_need = word_counts(section, w_want)
        w_have = word_counts(fragment_html, w_want)
        res["today"] += sum(w_want.values())
        seen = set()
        for (lab, item) in sorted(w_want):
            if w_have[(lab, item)] >= w_need[(lab, item)] or (lab in WORD_LABELS and item in seen):
                continue
            if lab in WORD_LABELS:
                seen.add(item)
            res["missing"].append({"label": lab, "item": shown.get((lab, item), item), "today": w_need[(lab, item)],
                                   "option": w_have[(lab, item)]})
    if not res["today"]:  # a check of nothing reads as a pass: refuse it
        res["error"] = LOCKED_NOTHING + ("" if words else LOCKED_WORDS_HINT)
        return res
    res["ok"] = True
    return res


def script_check(fragment_html):
    """Every <script> block of the fragment as written: JavaScript through `node --check`, JSON-LD through a JSON
    parse. {checked, count, errors: [..], error}; checked False (with the reason) when node is missing."""
    res = {"checked": False, "count": 0, "errors": [], "error": ""}
    blocks = re.findall(r"<script\b([^>]*)>(.*?)</script>", fragment_html, re.I | re.S)
    res["count"] = len(blocks)
    node = shutil.which("node")
    tmp = tempfile.mkdtemp(prefix="so-measure-js-")
    try:
        for i, (attrs, body) in enumerate(blocks):
            typ = (re.search(r"""\btype\s*=\s*["']?([^"'\s>]+)""", attrs, re.I) or [None, ""])[1].lower()
            if re.search(r"\bsrc\s*=", attrs, re.I) and not body.strip():
                continue
            if typ in ("application/ld+json", "application/json"):
                try:
                    json.loads(body)
                except ValueError as e:
                    res["errors"].append("script %d (%s): %s" % (i + 1, typ, e))
                continue
            if typ not in ("", "text/javascript", "module", "application/javascript"):
                continue
            if not node:
                res["error"] = "node is not on PATH, so the JavaScript was not checked"
                return res
            path = os.path.join(tmp, "s%d.%s" % (i + 1, "mjs" if typ == "module" else "js"))
            with open(path, "w", encoding="utf-8", newline="\n") as fh:
                fh.write(body)
            r = subprocess.run([node, "--check", path], capture_output=True, text=True, encoding="utf-8",
                               errors="replace", timeout=60)
            if r.returncode != 0:
                msg = [l for l in r.stderr.splitlines() if "Error" in l]
                res["errors"].append("script %d: %s" % (i + 1, (msg[0] if msg else r.stderr.strip()[:200])))
        res["checked"] = True
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return res


def _luminance(rgb):
    def ch(c):
        c = c / 255.0
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = (ch(x) for x in rgb[:3])
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast_ratio(a, b):
    la, lb = sorted((_luminance(a), _luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def painted_pair(shot_text, shot_bare, why=None):
    """(fg, bg, ratio) from two PNG shots of one element: `shot_bare` with its text made transparent (its modal pixel
    is the painted background, exact) and `shot_text` as rendered. The glyph pixels are the ones that DIFFER between
    the two shots at the same position, so a border, an icon or a background image (identical in both) is never
    taken for text (Codex 20261101-203844-4bb4ff #2: a black border read 21:1 over 2.07:1 grey text); the glyph pixel
    furthest from the background is the fg (a bound). None when PIL is missing, the shots cannot be read or differ in
    size, or no pixel changed; the reason is appended to `why` when it is a list."""
    def no(reason):
        if isinstance(why, list):
            why.append(reason)
        return None
    try:
        from PIL import Image
    except ImportError:
        return no("Pillow is not installed (python -m pip install pillow)")
    try:
        bare = Image.open(io.BytesIO(shot_bare)).convert("RGB")
        text = Image.open(io.BytesIO(shot_text)).convert("RGB")
    except Exception as e:  # noqa: BLE001 -- any decode failure is "could not measure", said out loud
        return no("the screenshots could not be read (%s)" % e)
    if bare.size != text.size:
        return no("the two screenshots differ in size (%s, %s)" % (bare.size, text.size))
    counts = bare.getcolors(bare.width * bare.height) or []
    if not counts:
        return no("the text-hidden screenshot has no pixels")
    bg = max(counts)[1]
    glyphs = [t for b, t in zip(bare.getdata(), text.getdata()) if b != t]
    if not glyphs:
        return no("no pixel changed when the text was hidden, so there is no glyph to measure")
    fg = max(glyphs, key=lambda p: sum((p[i] - bg[i]) ** 2 for i in range(3)))
    return list(fg), list(bg), round(contrast_ratio(fg, bg), 2)


def _focus_check(pg, key):
    """Tab through the page (no scripted focus()) and record which of the section's focusable elements Tab reaches
    and whether each one's look changes when focused."""
    items = pg.evaluate(FOCUSABLES_JS, key)
    res = {"ok": True, "focusables": len(items), "reached": 0, "unreached": [], "noRing": []}
    if not items:
        return res
    seen = {}
    pg.evaluate("() => { const a = document.getElementById('__so_start'); if (a) a.focus(); }")
    for _ in range(len(items) * 2 + 10):
        pg.keyboard.press("Tab")
        step = pg.evaluate(FOCUS_STEP_JS)
        if step and step["i"] not in seen:
            seen[step["i"]] = step["look"]
        if len(seen) == len(items):
            break
    for it in items:
        if it["i"] not in seen:
            res["unreached"].append(it["label"])
        elif seen[it["i"]] == it["look"]:
            res["noRing"].append(it["label"])
    res["reached"] = len(seen)
    return res


def _painted_check(pg, targets):
    """The painted pixels of every node axe could not score for contrast (at most PAINTED_MAX)."""
    out = []
    for t in targets[:PAINTED_MAX]:
        el = pg.query_selector(t)
        if el is None or not el.is_visible():
            out.append({"target": t, "error": "not found or not visible"})
            continue
        try:
            shot_text = el.screenshot()
            pg.evaluate("""(t) => { const e = document.querySelector(t); e.setAttribute('data-so-paint', '1');
              const s = document.createElement('style'); s.id = '__so_paint';
              s.textContent = '[data-so-paint],[data-so-paint] *{color:transparent!important;-webkit-text-fill-color:transparent!important;text-shadow:none!important;caret-color:transparent!important}';
              document.head.appendChild(s); }""", t)
            shot_bare = el.screenshot()
        finally:
            pg.evaluate("""(t) => { const s = document.getElementById('__so_paint'); if (s) s.remove();
              const e = document.querySelector(t); if (e) e.removeAttribute('data-so-paint'); }""", t)
        why = []
        pair = painted_pair(shot_text, shot_bare, why)
        if pair is None:
            out.append({"target": t, "error": why[0] if why else "the painted pixels could not be measured"})
        else:
            out.append({"target": t, "fg": pair[0], "bg": pair[1], "ratio": pair[2]})
    return out


def _axe(pg, key):
    """axe-core on the section: {loaded, violations, incomplete, contrastUnscored, error}."""
    try:
        loaded = pg.evaluate(AXE_LOAD_JS, [AXE_URL, AXE_SRI])
    except Exception as e:  # noqa: BLE001
        return {"loaded": False, "error": "axe-core did not load: %s" % str(e).splitlines()[0][:160]}
    if not loaded:
        return {"loaded": False, "error": "axe-core %s did not load from cdnjs (offline, blocked, or the SRI hash "
                                          "did not match): NOT 0 violations" % AXE_VERSION}
    try:
        r = pg.evaluate(AXE_RUN_JS, [key, AXE_TAGS])
    except Exception as e:  # noqa: BLE001
        return {"loaded": True, "error": "axe-core ran but failed: %s" % str(e).splitlines()[0][:160]}
    r.update({"loaded": True, "error": ""})
    return r


def _row(m, w, h):
    row = {"width": w, "viewportHeight": h}
    for k in ("callbackPx", "callbackText", "callbackRule", "callbackLinks", "telPx", "telWrapped", "minFontPx",
              "minFontSample", "overflowPx", "sectionHeightPx", "sectionWidthPx", "callbackMatches",
              "callbackVisible", "telMatches", "telVisible", "fontsFailed"):
        row[k] = m.get(k)
    return row


def _webkit_pass(site, key, base, callback_selector):
    """The same measurements in WebKit on the iPhone profiles. {ok, browser, error, rows: [...]}."""
    res = {"ok": False, "browser": "", "error": "", "rows": []}
    with contextlib.redirect_stdout(sys.stderr), open_browser("section-options-measure", engine="webkit",
                                                              headless=True) as (browser, label):
        if browser is None:
            res["error"] = "WebKit did not start (python -m playwright install webkit); NOT checked in Safari's engine"
            return res
        res["browser"] = label
        devices = getattr(browser, "site_devices", {}) or {}
        for dev in WEBKIT_DEVICES:
            d = {k: v for k, v in dict(devices.get(dev) or {}).items() if k != "default_browser_type"}
            if not d:
                res["error"] = "playwright has no %r device profile" % dev
                return res
            d["device_scale_factor"] = 1
            ctx = browser.new_context(**d)
            try:
                pg = ctx.new_page()
                w = d["viewport"]["width"]
                why = viewport_control(pg, base + CONTROL_PATH, w)
                if why:
                    res["error"] = "%s: %s" % (dev, why)
                    return res
                pg.goto(base + HOST_PATH, wait_until="load")
                pg.evaluate("() => document.fonts ? document.fonts.ready.then(() => true) : true")
                pg.wait_for_timeout(150)
                m = pg.evaluate(MEASURE_JS, [key, callback_selector, TEL, site.callback_words, site.skip_words])
                if not m.get("sectionFound"):
                    res["error"] = "%s: no element with class opt-%s" % (dev, key)
                    return res
                row = _row(m, w, d["viewport"]["height"])
                row["device"] = dev
                res["rows"].append(row)
            finally:
                ctx.close()
    res["ok"] = True
    return res


def measure(fragment_html, key, site, in_article=False, css_hrefs=None, callback_selector=None,
            widths=(390, 1280), shots=None, port_wrap=None, checks=True, reference_html=None, locked_id=None,
            locked_text=None, lock_words=False, locked_digest=None):
    """Render and measure; returns (exit_code, result_dict). Never raises for a measurement problem. `site` is the
    project's Site (load_site) or a fixture; in_article True uses its in_article block. locked_text (the section's
    exact text, no id), lock_words and locked_digest go to locked_check."""
    callback_selector = site.callback_selector if callback_selector is None else callback_selector
    res = {"key": key, "inArticle": bool(in_article), "callbackSelector": callback_selector, "widths": [],
           "warnings": [], "shots": [], "ok": False, "error": "", "checks": bool(checks)}
    docroot = site.docroot
    if in_article and not site.in_article:
        res["error"] = "--in-article, but the project's site-tools.json has no section-options in_article block"
        return 2, res
    host = site.in_article if in_article else None
    css_hrefs = list(css_hrefs if css_hrefs is not None else site.css_links)
    for h in css_hrefs:
        lp = local_path(h)
        if lp is None:
            res["warnings"].append("stylesheet %s is not local; not loaded" % h)
        elif not os.path.isfile(os.path.join(docroot, lp)):
            res["warnings"].append("stylesheet %s not found under the docroot" % h)
    local_css = ["/" + local_path(h) for h in css_hrefs if local_path(h) is not None]
    port_css, spec = "", None
    if port_wrap:
        res["portWrap"] = {"name": port_wrap, "rule": ""}
        try:
            if port_wrap not in site.port_wraps:
                raise ValueError("unknown --port-wrap %r (known: %s)" % (port_wrap, ", ".join(sorted(site.port_wraps)) or "none"))
            spec = site.port_wraps[port_wrap]
            if loads_sheet(local_css, spec["sheet"]):
                port_wrap_css(port_wrap, docroot, site.port_wraps)  # the linked sheet must carry the rule: raises when not
                res["portWrap"]["rule"] = "sheet-linked"
            else:
                port_css = port_wrap_css(port_wrap, docroot, site.port_wraps)
                res["portWrap"]["rule"] = "inlined"
        except ValueError as e:
            res["error"] = "port wrap not applied: %s" % e
            return 2, res
    try:
        frag = prepare_fragment(fragment_html, key, host)
    except Exception as e:  # noqa: BLE001
        res["error"] = "could not prepare the fragment: %s" % e
        return 2, res
    start = '<a id="__so_start" href="#" style="position:absolute;left:0;top:0;width:1px;height:1px">start</a>'
    pages = {HOST_PATH: host_page(start + frag, local_css, host, spec, port_css),
             CONTROL_PATH: host_page("", local_css, host, spec, port_css)}
    srv, base = serve(pages, docroot)
    try:
        # The browser helper prints which browser measured; stdout carries only the one JSON line, so it goes to stderr.
        with contextlib.redirect_stdout(sys.stderr), open_browser("section-options-measure", headless=True) as (browser, label):
            if browser is None:
                res["error"] = "no browser started (see the INSTRUMENT SUSPECT line)"
                return 2, res
            res["browser"] = label
            pg = browser.new_page()
            for w in widths:
                h = HEIGHTS.get(w, 900)
                pg.set_viewport_size({"width": w, "height": h})
                why = viewport_control(pg, base + CONTROL_PATH, w)
                if why:
                    res["error"] = why
                    return 2, res
                runs = []
                for _attempt in range(2):  # the stability control: two renders must agree
                    pg.goto(base + HOST_PATH, wait_until="load")
                    pg.evaluate("() => document.fonts ? document.fonts.ready.then(() => true) : true")
                    pg.wait_for_timeout(150)
                    m = pg.evaluate(MEASURE_JS, [key, callback_selector, TEL, site.callback_words, site.skip_words])
                    if m.get("innerWidth") != w:
                        res["error"] = "viewport changed under the measurement (innerWidth %s at %d)" % (m.get("innerWidth"), w)
                        return 2, res
                    if not m.get("sectionFound"):
                        res["error"] = "no element with class opt-%s in the fragment" % key
                        return 2, res
                    runs.append(m)
                differ = unstable_fields(runs[0], runs[1])
                if differ:
                    res["error"] = ("unstable: two renders of the same fragment at %d px disagreed (%s), so neither is "
                                    "a measurement" % (w, ", ".join("%s %s vs %s" % (k, runs[0].get(k), runs[1].get(k)) for k in differ)))
                    return 2, res
                row = _row(runs[0], w, h)
                res["widths"].append(row)
                if shots is not None:  # before the checks, which focus elements and inject a script
                    os.makedirs(shots, exist_ok=True)
                    top = pg.evaluate("(k) => { const s = document.querySelector('.opt-' + k); return s.getBoundingClientRect().top + window.scrollY }", key)
                    hgt = max(1, min(int(runs[0].get("sectionHeightPx") or 1), 16000))
                    p = os.path.join(shots, "opt-%s-%d.png" % (key, w))
                    pg.screenshot(path=p, full_page=True, clip={"x": 0, "y": int(top), "width": w, "height": hgt})
                    res["shots"].append(p)
                if checks:
                    row["axe"] = _axe(pg, key)
                    row["painted"] = _painted_check(pg, row["axe"].get("contrastUnscored") or []) if row["axe"].get("loaded") else []
                    row["focus"] = _focus_check(pg, key)
        if checks:
            res["webkit"] = _webkit_pass(site, key, base, callback_selector)
    finally:
        srv.shutdown()
    if checks:
        res["scripts"] = script_check(fragment_html)
        if reference_html is not None and (locked_id or locked_text is not None):
            res["locked"] = locked_check(fragment_html, reference_html, locked_id, site.locked, section_text=locked_text,
                                         words=lock_words, digest=locked_digest)
        else:
            res["locked"] = {"ok": False, "error": LOCKED_NOT_RUN, "today": 0, "missing": [], "by": "",
                             "words": bool(lock_words)}
    res["ok"] = True
    res["summary"] = summary_of(res)
    return 0, res


def summary_of(res):
    """The checks in a few flat fields a relay agent can copy without transcribing nested JSON: each list is
    human-readable strings, and each *Error field says why a check did not run ('' when it ran)."""
    rows = res.get("widths") or []
    s = {"axeViolations": [], "axeError": "", "contrastPaintedLow": [], "contrastPaintedError": "",
         "focusUnreached": [], "focusNoRing": [],
         "webkitOverflowPx": -1, "webkitMinFontPx": -1, "webkitError": "", "scriptErrors": [], "scriptError": "",
         "lockedMissing": [], "lockedError": "", "telWrapped": max([r.get("telWrapped") or 0 for r in rows] or [0]),
         "fontsFailed": sorted({f for r in rows for f in (r.get("fontsFailed") or [])})}
    if not res.get("checks"):
        for k in ("axeError", "contrastPaintedError", "webkitError", "scriptError", "lockedError"):
            s[k] = "checks skipped (--no-checks)"
        return s
    unmeasured = []
    for r in rows:
        ax = r.get("axe") or {}
        if not ax.get("loaded") or ax.get("error"):
            s["axeError"] = s["axeError"] or ax.get("error") or "axe did not run"
        for v in ax.get("violations") or []:
            s["axeViolations"].append("%s at %dpx (%d node%s: %s)" % (v["id"], r["width"], v["nodes"], "" if v["nodes"] == 1 else "s",
                                                                      ", ".join(v["targets"][:3])))
        for p in r.get("painted") or []:
            if "ratio" in p and p["ratio"] < 4.5:
                s["contrastPaintedLow"].append("%s at %dpx: about %.2f:1 painted (glyph pixel is a bound)" % (p["target"], r["width"], p["ratio"]))
            elif "ratio" not in p:
                # Codex 20261101-203844-4bb4ff #3: an unmeasured target is a check that did not run, never a pass
                unmeasured.append("%s at %dpx: %s" % (p.get("target"), r["width"], p.get("error") or "not measured"))
        f = r.get("focus") or {}
        s["focusUnreached"] += ["%s at %dpx" % (x, r["width"]) for x in f.get("unreached") or []]
        s["focusNoRing"] += ["%s at %dpx" % (x, r["width"]) for x in f.get("noRing") or []]
    if unmeasured:
        s["contrastPaintedError"] = "; ".join(unmeasured[:3]) + ("; and %d more" % (len(unmeasured) - 3)
                                                                 if len(unmeasured) > 3 else "")
    wk = res.get("webkit") or {}
    if wk.get("ok"):
        s["webkitOverflowPx"] = max(x.get("overflowPx") or 0 for x in wk["rows"])
        s["webkitMinFontPx"] = min(x.get("minFontPx") or 0 for x in wk["rows"])
    else:
        s["webkitError"] = wk.get("error") or "WebKit pass did not run"
    sc = res.get("scripts") or {}
    s["scriptErrors"] = list(sc.get("errors") or [])
    if not sc.get("checked"):
        s["scriptError"] = sc.get("error") or "not run"
    lk = res.get("locked") or {}
    s["lockedMissing"] = ["%s %s (today %d, option %d)" % (x["label"], x["item"], x["today"], x["option"]) for x in lk.get("missing") or []]
    if not lk.get("ok"):
        s["lockedError"] = lk.get("error") or "not run"
    return s


# ---------------------------------------------------------------- selftest (real browser)

def _fx(key, body, style=""):
    return "<style>%s</style>\n<section class=\"opt-%s\">%s</section>" % (style, key, body)


CB = '<a href="/contact.html#request-appointment">Request a Callback</a>'
CALL = '<a href="tel:555-555-0100">Call 555-555-0100</a>'  # an invented number


def selftest():
    fails, ran = [], []

    def check(label, cond, detail=""):
        # (detail,): a tuple detail must never turn a FAIL report into a crash that hides every later case
        print(("PASS " if cond else "FAIL ") + label + ("" if cond else "  [%s]" % (detail,)))
        ran.append(label)
        if not cond:
            fails.append(label)

    # pure: stylesheet hrefs from a reference head
    ref = ('<link rel="preload" href="/styles.css?v=1" as="style"><link rel="stylesheet" href="/styles.css?v=133">'
           "<link href='/redesign.css?v=3' rel='stylesheet'><link rel=\"icon\" href=\"/favicon.ico\">")
    hrefs = stylesheet_hrefs(ref)
    check("reference stylesheets: the two stylesheet links, in order, and not the preload or the icon",
          hrefs == ["/styles.css?v=133", "/redesign.css?v=3"], hrefs)
    check("local_path drops the query and the leading slash; an absolute URL is not local",
          local_path("/styles.css?v=133") == "styles.css" and local_path("https://x.test/a.css") is None)
    inactive = ('<!-- <link rel="stylesheet" href="/a.css"> --><script>var l = \'<link rel="stylesheet" href="/b.css">\';</script>'
                '<link rel="stylesheet" href="/c.css" disabled><link rel="stylesheet" media="print" href="/d.css">'
                '<link rel="stylesheet" media="screen and (min-width:600px)" href="/e.css">'
                '<link rel="stylesheet" media="(min-width:600px)" href="/f.css"><link rel="stylesheet" data-disabled="1" href="/g.css">')
    hrefs = stylesheet_hrefs(inactive)
    check("reference stylesheets: a link in a comment or a script, a disabled link and a print-only link style nothing on a screen; a media query does",
          hrefs == ["/e.css", "/f.css", "/g.css"], hrefs)
    check("loads_sheet: only the docroot's own redesign.css counts (its query ignored), not a redesign.css in another folder",
          loads_sheet(["/redesign.css?v=2"], "redesign.css") and not loads_sheet(["/missing/redesign.css"], "redesign.css"))

    docroot = tempfile.mkdtemp(prefix="so-measure-root-")
    spacer = '<div style="height:700px">spacer above the section</div>'  # absolute y != section-relative y
    # The hidden duplicates carry the callback's words, so the word rule cannot hide a scan that counts them.
    hidden_top = ('<a href="/contact.html#request-appointment" style="display:none">Request a Callback (hidden)</a>'
                  '<a href="/contact.html#request-appointment" style="visibility:hidden">Request a Callback (hidden 2)</a>'
                  '<span style="opacity:0"><a href="/contact.html#request-appointment">Request a Callback (faded)</a></span>')
    far = spacer + _fx("t", hidden_top + "<p>Top answer.</p>" + '<div style="height:1500px"></div>' + CB + " " + CALL)
    near = spacer + _fx("t", "<p>Top answer.</p>" + CB + " " + CALL)
    missing = _fx("t", "<p>Call us.</p>" + CALL)
    small = _fx("t", '<p>Body text.</p><p><span class="sm" style="font-size:10px">Fine print</span></p>'
                     '<span style="position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0,0,0,0);font-size:8px">screen reader only</span>'
                     '<svg width="40" height="20" viewBox="0 0 400 200"><text x="0" y="100" font-size="6">svg label</text></svg>'
                     + CB + CALL)
    wide = _fx("t", "<p>Wide.</p><div style=\"width:2000px;height:10px\"></div>" + CB + CALL)

    SITE = fixture_site(docroot)

    def run(frag, **kw):
        kw.setdefault("css_hrefs", [])
        kw.setdefault("checks", False)
        return measure(frag, "t", SITE, **kw)

    rc, r = run(far)
    rows = {row["width"]: row for row in r.get("widths", [])}
    check("far fixture measured at 390 and 1280 (rc 0, two rows)", rc == 0 and set(rows) == {390, 1280}, (rc, r.get("error")))
    for w in (390, 1280):
        row = rows.get(w, {})
        check("far fixture at %d: callback ~1,500 px into the SECTION (not ~2,200 from the page top)" % w,
              1450 <= (row.get("callbackPx") or 0) <= 1650, row.get("callbackPx"))
        check("far fixture at %d: the hidden, invisible and faded duplicates above it do not count" % w,
              row.get("callbackMatches") == 4 and row.get("callbackVisible") == 1, (row.get("callbackMatches"), row.get("callbackVisible")))
    rc, r = run(near)
    row = (r.get("widths") or [{}])[0]
    check("near fixture: callback under 100 px into the section (accepts-good)", rc == 0 and 0 <= (row.get("callbackPx") or -1) < 100, row.get("callbackPx"))
    check("near fixture: the call link is measured too", 0 <= (row.get("telPx") if row.get("telPx") is not None else -1) < 100, row.get("telPx"))
    rc, r = run(missing)
    row = (r.get("widths") or [{}])[0]
    check("missing fixture: no callback reads -1 (never 0), the call link still measures",
          rc == 0 and row.get("callbackPx") == -1 and (row.get("telPx") or -1) >= 0, (row.get("callbackPx"), row.get("telPx")))
    rc, r = run(small)
    row = (r.get("widths") or [{}])[0]
    check("small-text fixture: the smallest visible text is the 10px fine print",
          rc == 0 and row.get("minFontPx") == 10, (row.get("minFontPx"), row.get("minFontSample")))
    rc, r = run(near)
    row = (r.get("widths") or [{}])[0]
    check("near fixture: its smallest text is at least 12px (accepts-good for the size floor)",
          (row.get("minFontPx") or 0) >= 12, row.get("minFontPx"))
    rc, r = run(wide)
    rows = {x["width"]: x for x in r.get("widths", [])}
    check("wide fixture: the page scrolls sideways at 390 (overflow > 0)", rc == 0 and (rows.get(390, {}).get("overflowPx") or 0) > 0,
          rows.get(390, {}).get("overflowPx"))
    rc, r = run(near)
    check("near fixture: no sideways scroll at 390 or 1280 (accepts-good)", rc == 0 and all((x.get("overflowPx") or 0) == 0 for x in r["widths"]),
          [x.get("overflowPx") for x in r.get("widths", [])])
    rc, r = measure(near, "zz", SITE, css_hrefs=[], checks=False)
    check("a scope class the fragment lacks is exit 2 with a reason, never a measurement", rc == 2 and "opt-zz" in r.get("error", ""), r.get("error"))
    rc, r = run(near, in_article=True)
    check("in-article host: the fragment measures inside the article chain", rc == 0 and r.get("inArticle") is True, r.get("error"))
    shots = tempfile.mkdtemp(prefix="so-measure-shots-")
    rc, r = run(near, shots=shots)
    check("--shots writes one PNG per width", rc == 0 and len(r.get("shots", [])) == 2 and all(os.path.getsize(p) > 0 for p in r["shots"]),
          r.get("shots"))

    # ---- 2026-10-18 (#415(e)): Request a Callback by its words, beside the Verify button ----
    A = '<a href="/contact.html#request-appointment"%s>%s</a>'
    gap = '<div style="height:70px"></div>'

    def cb_row(body):
        rc_, r_ = run(_fx("t", body), widths=(390,))
        return rc_, (r_.get("widths") or [{}])[0]

    rc, row = cb_row(A % (' class="btn-solid"', "Verify My Coverage") + gap + CB + CALL)
    links = [(x.get("text"), x.get("px")) for x in row.get("callbackLinks") or []]
    check("callback by its words: a Verify button first with the same href is listed, and the callback is Request a Callback (the measured RED, 657 vs 727)",
          rc == 0 and 70 <= (row.get("callbackPx") or -1) < 140 and row.get("callbackText") == "Request a Callback"
          and row.get("callbackRule") == "callback-words" and len(links) == 2 and links[0][0] == "Verify My Coverage"
          and 0 <= links[0][1] < 30 and links[1] == ("Request a Callback", row.get("callbackPx")), (row.get("callbackPx"), row.get("callbackRule"), links))
    rc, row = cb_row(A % ("", "Book online") + gap + CB)
    check("callback by its words: another same-href link above it does not count as the callback",
          rc == 0 and row.get("callbackText") == "Request a Callback" and row.get("callbackRule") == "callback-words", (row.get("callbackText"), row.get("callbackRule")))
    rc, row = cb_row(A % ("", "Verify My Coverage") + gap + A % ("", "Ask us to call you"))
    check("callback by its words: with no callback words, the highest link that is not a Verify label",
          rc == 0 and row.get("callbackText") == "Ask us to call you" and row.get("callbackRule") == "not-verify" and (row.get("callbackPx") or -1) >= 70,
          (row.get("callbackText"), row.get("callbackRule"), row.get("callbackPx")))
    rc, row = cb_row("<p>Top.</p>" + A % ("", "Verify My Coverage"))
    check("callback by its words: one matching link is the callback whatever it says (the old behaviour)",
          rc == 0 and (row.get("callbackPx") if row.get("callbackPx") is not None else -1) >= 0 and row.get("callbackRule") == "only-match",
          (row.get("callbackPx"), row.get("callbackRule")))
    rc, row = cb_row(A % ("", "Verify My Coverage") + gap + A % ("", "Check your insurance coverage"))
    check("callback by its words: when every link is a Verify label there is no callback (-1), and both are listed",
          rc == 0 and row.get("callbackPx") == -1 and row.get("callbackRule") == "all-verify" and len(row.get("callbackLinks") or []) == 2,
          (row.get("callbackPx"), row.get("callbackRule"), row.get("callbackLinks")))
    rc, row = cb_row(A % ("", "Book online") + gap + A % (' aria-label="Request a callback"', '<svg width="20" height="20"></svg>'))
    check("callback by its words: an icon-only link is read by its aria-label",
          rc == 0 and row.get("callbackText") == "Request a callback" and row.get("callbackRule") == "callback-words", (row.get("callbackText"), row.get("callbackRule")))
    rc, row = cb_row(A % ("", "Book online") + gap
                     + A % (' aria-label="Request a callback"', '<svg width="20" height="20"><title>Phone</title><rect width="20" height="20"/></svg>'))
    check("callback by its words: an icon link's aria-label beats the hidden text inside it (an SVG <title>)",
          rc == 0 and row.get("callbackText") == "Request a callback" and row.get("callbackRule") == "callback-words" and (row.get("callbackPx") or -1) >= 70,
          (row.get("callbackText"), row.get("callbackRule"), row.get("callbackPx")))

    # ---- 2026-10-18 (#415(e)): the port width (--port-wrap fullspan) ----
    css = ("/* .fullspan-wrap .x{color:red} in a comment */ .unrelated{color:red}"
           ".fullspan-wrapper .rail-grid-main{grid-column:1}"
           "@media (min-width:961px){.fullspan-wrap .rail-grid-main{grid-column:2 / -1}.other{color:blue}}"
           "@media (max-width:960px){.rail-grid-wrap.fullspan-wrap{grid-template-rows:auto auto}}"
           "@keyframes k{from{opacity:0}}")
    rules = port_wrap_rules(css, "fullspan-wrap")
    check("port wrap: the rules naming .fullspan-wrap, inside their @media, never a comment, .fullspan-wrapper or a neighbour",
          rules == ["@media (min-width:961px){.fullspan-wrap .rail-grid-main{grid-column:2 / -1}}",
                    "@media (max-width:960px){.rail-grid-wrap.fullspan-wrap{grid-template-rows:auto auto}}"], rules)
    try:
        real_site = load_site()
    except ValueError:
        real_site = None
    if real_site and real_site.port_wraps:
        for wname in sorted(real_site.port_wraps):
            real = port_wrap_css(wname, real_site.docroot, real_site.port_wraps)
            check("port wrap: the project's real %s sheet yields its shared %s rule" % (real_site.port_wraps[wname]["sheet"], wname),
                  ("." + real_site.port_wraps[wname]["add"]) in real, real[:200])
    else:
        print("SKIP port wrap: no project with section-options port_wraps here, so no real sheet was read")
    with open(os.path.join(docroot, "styles.css"), "w", encoding="utf-8") as fh:  # the real grid, in short
        fh.write("body{margin:0}.rail-grid-wrap{max-width:1480px;margin:0 auto;padding:0 24px;display:grid;"
                 "grid-template-columns:220px minmax(0,1fr) 300px;gap:18px 32px}.rail-grid-main{grid-column:2;grid-row:1;min-width:0}"
                 "@media (max-width:960px){.rail-grid-wrap{grid-template-columns:1fr;padding:0 20px}.rail-grid-main{grid-column:1;grid-row:2}}")
    with open(os.path.join(docroot, "redesign.css"), "w", encoding="utf-8") as fh:
        fh.write(css)
    rc, r = run(near, css_hrefs=["/styles.css"], port_wrap="fullspan")
    wid = {x["width"]: x.get("sectionWidthPx") for x in r.get("widths", [])}
    check("port wrap: at 1280 the section takes the side card's column too (980 px, not the 648 px middle column); 350 at 390",
          rc == 0 and 975 <= (wid.get(1280) or 0) <= 985 and wid.get(390) == 350 and (r.get("portWrap") or {}).get("rule") == "inlined",
          (rc, r.get("error"), wid, r.get("portWrap")))
    rc, r = run(near, css_hrefs=["/styles.css", "/redesign.css"], port_wrap="fullspan", widths=(1280,))
    check("port wrap: a page that loads redesign.css itself gets no inlined copy and is still at the port width",
          rc == 0 and (r.get("portWrap") or {}).get("rule") == "sheet-linked" and 975 <= ((r.get("widths") or [{}])[0].get("sectionWidthPx") or 0) <= 985,
          (rc, r.get("portWrap"), r.get("widths")))
    bare = tempfile.mkdtemp(prefix="so-measure-norule-")
    with open(os.path.join(bare, "redesign.css"), "w", encoding="utf-8") as fh:
        fh.write(".fullspan-wrapper{color:red}")
    rc, r = measure(near, "t", fixture_site(bare), css_hrefs=[], port_wrap="fullspan", checks=False)
    check("port wrap: a sheet with no .fullspan-wrap rule is exit 2 with the reason, never a narrow render called the port",
          rc == 2 and "no rule naming .fullspan-wrap" in r.get("error", ""), (rc, r.get("error")))
    rc, r = measure(near, "t", fixture_site(bare), css_hrefs=["/redesign.css"], port_wrap="fullspan", checks=False)
    try:
        apply_port_wrap('<html><head><link rel="stylesheet" href="/redesign.css"></head><body><div class="rail-grid-wrap">A</div></body></html>',
                        "fullspan", bare, SITE.port_wraps)
        page_err = ""
    except ValueError as e:
        page_err = str(e)
    check("port wrap: a LINKED redesign.css without the rule is refused too (Measure exit 2; the page scrub raises), never called sheet-linked",
          rc == 2 and "no rule naming .fullspan-wrap" in r.get("error", "") and "no rule naming .fullspan-wrap" in page_err, (rc, r.get("error"), page_err))
    rc, r = run(near, port_wrap="dosier")
    check("port wrap: an unknown wrap is exit 2", rc == 2 and "unknown --port-wrap" in r.get("error", ""), (rc, r.get("error")))

    # the comparison page (harden-fragment-css.py --strip-scripts --port-wrap runs this)
    page = ('<!DOCTYPE html><html><head><link rel="stylesheet" href="/styles.css?v=1"><style>.cmp{}</style>\n</head><body>'
            '<!-- <div class="rail-grid-wrap"> --><div class="rail-grid-wrap"><div class="rail-grid-main">A</div></div>'
            "<div class='x rail-grid-wrap' data-note=\"a > b\"><p>B</p></div><div class=\"rail-grid-wrapper\">C</div>"
            '<script>var s = \'<div class="rail-grid-wrap">\';</script></body></html>')
    out, st = apply_port_wrap(page, "fullspan", docroot, SITE.port_wraps)
    block = out[out.find('<style id="cmp-port-width">'):out.find("</style>", out.find('<style id="cmp-port-width">'))]
    check("port wrap on the comparison page: the class goes on every real .rail-grid-wrap (not a comment, a script or .rail-grid-wrapper) and the rule goes before </head>",
          st == {"name": "fullspan", "hosts": 2, "classed": 2, "rule": "inlined"}
          and '<div class="rail-grid-wrap fullspan-wrap"><div class="rail-grid-main">A' in out
          and "<div class='x rail-grid-wrap fullspan-wrap' data-note=\"a > b\">" in out
          and '<!-- <div class="rail-grid-wrap"> -->' in out and 'class="rail-grid-wrapper"' in out
          and "var s = '<div class=\"rail-grid-wrap\">'" in out
          and 0 <= out.find('<style id="cmp-port-width">') < out.find("</head>")
          and ".fullspan-wrap .rail-grid-main{grid-column:2 / -1}" in block and ".unrelated" not in block, (st, out[:600]))
    out2, st2 = apply_port_wrap(out, "fullspan", docroot, SITE.port_wraps)
    check("port wrap on the comparison page: a second run changes nothing (no second class, no second rule)",
          out2 == out and st2 == {"name": "fullspan", "hosts": 2, "classed": 0, "rule": "present"}, st2)
    linked, st3 = apply_port_wrap(page.replace("/styles.css?v=1", "/redesign.css?v=9"), "fullspan", docroot, SITE.port_wraps)
    check("port wrap on the comparison page: a page that loads redesign.css gets the class and no inlined copy",
          st3["rule"] == "sheet-linked" and "cmp-port-width" not in linked and st3["classed"] == 2, st3)
    attrs = ('<!DOCTYPE html><html><head></head><body><div data-class="rail-grid-wrap" class="rail-grid-wrap">A</div>'
             '<div class=rail-grid-wrap>B</div><div title=\'x class="rail-grid-wrap"\' class="other">C</div></body></html>')
    out4, st4 = apply_port_wrap(attrs, "fullspan", docroot, SITE.port_wraps)
    check("port wrap on the comparison page: the real class attribute gets the class, quoted or not, never a data-class or text inside another attribute",
          st4 == {"name": "fullspan", "hosts": 2, "classed": 2, "rule": "inlined"}
          and '<div data-class="rail-grid-wrap" class="rail-grid-wrap fullspan-wrap">A' in out4
          and '<div class="rail-grid-wrap fullspan-wrap">B' in out4
          and '<div title=\'x class="rail-grid-wrap"\' class="other">C' in out4, (st4, out4[out4.find("<body>"):]))
    rules_seen = []
    for head in ('<!-- <link rel="stylesheet" href="/redesign.css"> -->', '<link rel="stylesheet" media="print" href="/redesign.css">',
                 '<link rel="stylesheet" href="/missing/redesign.css">'):
        _o, s = apply_port_wrap('<html><head>%s</head><body><div class="rail-grid-wrap">A</div></body></html>' % head, "fullspan", docroot, SITE.port_wraps)
        rules_seen.append(s["rule"])
    check("port wrap on the comparison page: a commented-out, print-only or other-folder redesign.css link loads no rule, so the rule is inlined",
          rules_seen == ["inlined", "inlined", "inlined"], rules_seen)
    # ---- the project config: another project's values are never a default ----
    try:
        Site(docroot, in_article={"prefix": ".a", "chain": ["div.article body"]})
        check("config: a host chain entry that is not tag.class is refused", False)
    except ValueError:
        check("config: a host chain entry that is not tag.class is refused", True)
    try:
        Site(docroot, locked=[{"label": "bad", "pattern": "(unclosed"}])
        check("config: a locked pattern that does not compile is refused", False)
    except ValueError:
        check("config: a locked pattern that does not compile is refused", True)
    bare_proj = tempfile.mkdtemp(prefix="so-measure-proj-")
    with open(os.path.join(bare_proj, sitetools.CONFIG_NAME), "w", encoding="utf-8") as fh:
        json.dump({"schema": 1, "site": {"docroot": "site", "sandbox_dir": "sandbox"}}, fh)
    try:
        load_site(bare_proj)
        check("config: a project with no section-options block is refused, never measured with another's markup", False)
    except ValueError as e:
        check("config: a project with no section-options block is refused, never measured with another's markup",
              "has not configured section-options" in str(e), e)
    rc, r = measure(near, "t", Site(docroot), in_article=True, css_hrefs=[], checks=False)
    check("config: --in-article in a project with no in_article block is exit 2, never another project's host chain",
          rc == 2 and "no section-options in_article block" in r.get("error", ""), (rc, r.get("error")))
    check("host chain: the article chain renders from the project's tag.class list",
          open_tags(["section.section.light", "div.container", "div.a.b"]) ==
          ('<section class="section light"><div class="container"><div class="a b">', "</div></div></section>"))
    one = {"callbackPx": 1, "telPx": 2, "minFontPx": 12, "overflowPx": 0, "sectionHeightPx": 300}
    check("stability: two renders that disagree on any measured number are named field by field; agreeing ones pass",
          unstable_fields(one, dict(one, telPx=9, sectionHeightPx=310)) == ["telPx", "sectionHeightPx"]
          and unstable_fields(one, dict(one)) == [])

    # ---- THE CHECKS (folded in from two projects' October option rounds) ----
    pairs = []
    try:
        from PIL import Image
        for fgc, bgc in (((255, 255, 255), (20, 20, 20)), ((120, 120, 120), (136, 136, 136))):
            bare_img, text_img = Image.new("RGB", (40, 20), bgc), Image.new("RGB", (40, 20), bgc)
            for x in range(10, 20):
                text_img.putpixel((x, 10), tuple(fgc))
                text_img.putpixel((x, 11), tuple((a + b) // 2 for a, b in zip(fgc, bgc)))  # an antialiased edge
            bufs = []
            for im in (text_img, bare_img):
                b = io.BytesIO()
                im.save(b, "PNG")
                bufs.append(b.getvalue())
            pairs.append(painted_pair(*bufs))
        check("painted pixels: white glyphs on near-black read about 18:1, mid-grey on grey under 1.5:1 (the extreme glyph pixel, not its antialiased edge)",
              pairs[0] and pairs[0][1] == [20, 20, 20] and pairs[0][0] == [255, 255, 255] and pairs[0][2] > 17
              and pairs[1] and pairs[1][2] < 1.5, pairs)
        # Codex 20261101-203844-4bb4ff #2: a black border present in BOTH shots must never be taken for the text
        bare_img, text_img = Image.new("RGB", (40, 20), (255, 255, 255)), Image.new("RGB", (40, 20), (255, 255, 255))
        for im in (bare_img, text_img):
            for x in range(40):
                im.putpixel((x, 0), (0, 0, 0))
                im.putpixel((x, 19), (0, 0, 0))
        for x in range(10, 20):
            text_img.putpixel((x, 10), (160, 160, 160))
        bufs = []
        for im in (text_img, bare_img):
            b = io.BytesIO()
            im.save(b, "PNG")
            bufs.append(b.getvalue())
        bordered = painted_pair(*bufs)
        check("painted pixels: a border identical in both shots is never taken for text (grey glyphs on white read "
              "about 2.5:1, not the border's 21:1)",
              bordered and bordered[0] == [160, 160, 160] and bordered[1] == [255, 255, 255] and bordered[2] < 3,
              bordered)
        why = []
        check("painted pixels: two identical shots measure nothing and say why (never a ratio)",
              painted_pair(bufs[1], bufs[1], why) is None and why and "no pixel changed" in why[0], why)
    except ImportError:
        print("SKIP painted pixels: PIL is not installed (python -m pip install pillow)")
    ref_page = ('<html><body><div id="s1"><div><form action="https://forms.example/f/abc" method="post">'
                '<input type="hidden" name="_subject" value="x"><input type="hidden" name="source" value="y">'
                '<div class="cf-turnstile"></div></form><a href="tel:555-555-0100">Call</a></div></div>'
                '<div id="other"><a href="tel:555-555-0199">Other</a></div></body></html>')
    check("element_by_id: the element with that id through its own end tag, nested same-name tags included",
          (element_by_id(ref_page, "s1") or "").endswith('<a href="tel:555-555-0100">Call</a></div></div>')
          and "555-0199" not in (element_by_id(ref_page, "s1") or "x0199"), element_by_id(ref_page, "s1"))
    check("element_by_id: an id that appears twice, or not at all, is None (never the first match)",
          element_by_id(ref_page + '<p id="s1">dup</p>', "s1") is None and element_by_id(ref_page, "nope") is None)
    full = _fx("t", '<form action="https://forms.example/f/abc"><input name="_subject" type="hidden"><input type="hidden" name="source">'
                    '<div class="x cf-turnstile"></div></form><a href="tel:555-555-0100">Call now</a>')
    lost = full.replace('<input type="hidden" name="source">', "")
    lk_full = locked_check(full, ref_page, "s1", DEFAULT_LOCKED)
    lk_lost = locked_check(lost, ref_page, "s1", DEFAULT_LOCKED)
    check("locked content: an option carrying every locked item of the section today has none missing (accepts-good)",
          lk_full["ok"] and lk_full["today"] == 5 and lk_full["missing"] == [], lk_full)
    check("locked content: an option that dropped a hidden field is caught, by name (rejects-bad)",
          lk_lost["ok"] and [(m["label"], m["item"]) for m in lk_lost["missing"]] == [("hidden field", "source")], lk_lost)
    lk_none = locked_check(full, ref_page, "absent-id", DEFAULT_LOCKED)
    check("locked content: a reference with no such element is a check that did not run, never nothing missing",
          not lk_none["ok"] and "no single element" in lk_none["error"], lk_none)
    # A section with NO id, named by its exact text (an article port's replaceText; one site's ten-signs shape: words
    # only, none of the default locked items). The reference is built CRLF at test time where a case needs it.
    long_p = "A long paragraph that runs well past sixty characters, so its label in the summary is cut short."
    sec = ('<section class="signs">\n  <h2>Ten signs you need help</h2>\n'
           '  <h3><span class="n">1.</span> Recurring&nbsp;costs</h3>\n'
           '  <p>Bills arrive &amp; pile up\n     every month.</p>\n'
           '  <ul><li>Late fees</li><li><p>Missed calls</p></li></ul>\n'
           '  <p>See <a href="https://example.org/guide">the guide</a> for more.\n'
           '  <figure><img src="/img/chart.png" alt="chart"><figcaption>The chart</figcaption></figure>\n'
           '  <p>' + long_p + '</p>\n'
           '  <script>var s = "<p>not visible</p>";</script><template><p>inert</p></template><style>p{}</style>\n'
           '  <a href="#top">Back to top</a>\n</section>')
    ref_lf = ('<html><body><header id="plain"><h1>Site</h1></header>\n<main>\n' + sec
              + '\n</main><footer><p>Foot</p></footer></body></html>')
    ref_crlf = ref_lf.replace("\n", "\r\n")
    keep = _fx("t", '\n<div class="kicker"><h2 class="big">Ten signs\n      you need help</h2></div>\n'
                    '<div class="sign"><span class="n">1.</span>Recurring costs</div>\n'
                    '<p>Bills arrive &amp; pile up every month.</p>\n'
                    '<ul>\n  <li>Late fees</li>\n  <li>Missed calls</li>\n</ul>\n'
                    '<p>See <a href="https://example.org/guide">the guide</a>\n for more.</p>\n'
                    '<figure><img src="/img/chart.png" alt=""><figcaption>The   chart</figcaption></figure>\n'
                    '<p>' + long_p + '</p>')

    def pairs(lk):
        return [(m["label"], m["item"]) for m in lk["missing"]]
    wi = word_items(sec)
    check("locked words: the blocks read: entities decoded, a no-break space and every whitespace removed, an li "
          "holding a p gives both, an unclosed <p> ends at the next block, script/template/style text and a # link "
          "are not items",
          wi[0] == {("heading", "Tensignsyouneedhelp"): 1, ("heading", "1.Recurringcosts"): 1,
                    ("paragraph", "Billsarrive&pileupeverymonth."): 1, ("list item", "Latefees"): 1,
                    ("list item", "Missedcalls"): 1, ("paragraph", "Missedcalls"): 1,
                    ("paragraph", "Seetheguideformore."): 1, ("text", "Thechart"): 1,
                    ("paragraph", squash(long_p)): 1, ("link", "https://example.org/guide"): 1,
                    ("image", "/img/chart.png"): 1}
          and wi[1][("paragraph", squash(long_p))] == long_p[:60] + "...", wi)
    lk1 = locked_check(keep, ref_crlf, None, DEFAULT_LOCKED, section_text=sec, words=True)
    check("locked by text: a CRLF reference and an LF section text find the section, and an option that re-indents "
          "it and re-tags a heading as a styled numeral keeps everything (accepts-good)",
          lk1["ok"] and lk1["by"] == "text" and lk1["words"] is True and lk1["today"] > 0 and lk1["missing"] == []
          and lk1["error"] == "", lk1)
    lk2 = locked_check(keep, ref_lf, None, DEFAULT_LOCKED, section_text=sec.replace("\n", "\r\n"), words=True)
    check("locked by text: an LF reference and a CRLF section text find the same section, same verdict (accepts-good)",
          lk2["ok"] and lk2["by"] == "text" and lk2["today"] > 0 and lk2["missing"] == [], lk2)
    lk3 = locked_check(keep.replace("\n<p>" + long_p + "</p>", ""), ref_lf, None, DEFAULT_LOCKED, section_text=sec,
                       words=True)
    check("locked words: a cut paragraph is named, by its first 60 characters (rejects-bad)",
          lk3["ok"] and pairs(lk3) == [("paragraph", long_p[:60] + "...")], lk3)
    lk4 = locked_check(keep.replace('<a href="https://example.org/guide">the guide</a>', "the guide"), ref_lf, None,
                       DEFAULT_LOCKED, section_text=sec, words=True)
    check("locked words: a dropped outbound link is named (rejects-bad)",
          lk4["ok"] and pairs(lk4) == [("link", "https://example.org/guide")], lk4)
    lk5 = locked_check(keep.replace('<img src="/img/chart.png" alt="">', ""), ref_lf, None, DEFAULT_LOCKED,
                       section_text=sec, words=True)
    check("locked words: a dropped image is named (rejects-bad)",
          lk5["ok"] and pairs(lk5) == [("image", "/img/chart.png")], lk5)
    twice = "the section text occurs %d times in the reference (line endings ignored); it must occur exactly once"
    lk6 = locked_check(keep, ref_lf, None, DEFAULT_LOCKED, section_text=sec.replace("Ten signs", "Nine signs"),
                       words=True)
    check("locked by text: a section text found 0 times refuses a verdict, with the count",
          not lk6["ok"] and lk6["error"] == twice % 0 and lk6["today"] == 0 and lk6["missing"] == [], lk6)
    lk7 = locked_check(keep, ref_lf.replace("</main>", sec + "</main>"), None, DEFAULT_LOCKED, section_text=sec,
                       words=True)
    check("locked by text: a section text found twice refuses a verdict, with the count",
          not lk7["ok"] and lk7["error"] == twice % 2 and lk7["today"] == 0 and lk7["missing"] == [], lk7)
    lk8 = locked_check(keep, ref_lf, None, DEFAULT_LOCKED, section_text="", words=True)
    check("locked by text: an empty section text refuses a verdict",
          not lk8["ok"] and lk8["error"] == "the section text is empty" and lk8["by"] == "text", lk8)
    lk9 = locked_check(keep, ref_lf, None, DEFAULT_LOCKED, section_text=sec, words=False)
    check("locked nothing to check: a text section with no default locked item and words off is not a pass, and the "
          "error names --lock-words",
          not lk9["ok"] and lk9["today"] == 0 and lk9["words"] is False
          and lk9["error"].startswith("nothing to check: the section today carries no locked item")
          and "pass --lock-words" in lk9["error"], lk9)
    lk10 = locked_check(keep, ref_lf, None, DEFAULT_LOCKED, section_text=sec, words=True)
    check("locked words: the same section with --lock-words is checked (accepts-good)",
          lk10["ok"] and lk10["today"] > 0 and lk10["error"] == "", lk10)
    lk11 = locked_check(keep, ref_lf, "plain", DEFAULT_LOCKED)
    check("locked nothing to check: an id element holding no locked item is not a pass either",
          not lk11["ok"] and lk11["by"] == "id" and lk11["error"].startswith("nothing to check:"), lk11)
    check("locked digest: FNV-1a 32 gives the known vectors",
          (fnv1a32(""), fnv1a32("a"), fnv1a32("foobar")) == ("811c9dc5", "e40c292c", "bf9cf968"),
          (fnv1a32(""), fnv1a32("a"), fnv1a32("foobar")))
    lk13 = locked_check(keep, ref_lf, None, DEFAULT_LOCKED, section_text=sec, words=True, digest=fnv1a32(sec))
    check("locked digest: the matching digest is accepted (accepts-good)",
          lk13["ok"] and lk13["error"] == "", lk13)
    lk14 = locked_check(keep, ref_lf, None, DEFAULT_LOCKED, section_text=sec, words=True, digest="00000000")
    check("locked digest: a wrong digest is refused, naming both digests",
          not lk14["ok"] and lk14["error"] == "the section text file does not hold the text the workflow was given "
          "(its digest %s, expected 00000000)" % fnv1a32(sec), lk14)
    lk15 = locked_check(full, ref_page, "s1", DEFAULT_LOCKED, section_text="text that is not in the page")
    check("locked precedence: --locked-id beats --locked-text-file when both are given",
          lk15["ok"] and lk15["by"] == "id" and lk15["today"] == 5 and lk15["missing"] == [], lk15)
    # Codex 20261112-112025-029ba3 #1: a heading and a paragraph with the same words are two occurrences to keep.
    same_sec = "<section>\n<h2>Call us today.</h2>\n<p>Call us today.</p>\n</section>"
    same_ref = "<html><body><main>" + same_sec + "</main></body></html>"
    lk16 = locked_check(_fx("t", "<p>Call us today.</p>"), same_ref, None, DEFAULT_LOCKED, section_text=same_sec,
                        words=True)
    check("locked words: two blocks with the same words need two occurrences: an option that cut one is named once, "
          "today 2 option 1 (rejects-bad)",
          lk16["ok"] and [(m["label"], m["item"], m["today"], m["option"]) for m in lk16["missing"]]
          == [("heading", "Call us today.", 2, 1)], lk16)
    lk17 = locked_check(_fx("t", '<div class="k">Call us today.</div>\n<p>Call us today.</p>'), same_ref, None,
                        DEFAULT_LOCKED, section_text=same_sec, words=True)
    check("locked words: an option that keeps both occurrences (one re-tagged) has nothing missing (accepts-good)",
          lk17["ok"] and lk17["missing"] == [], lk17)
    # Codex 20261112-112025-029ba3 #2: words moved out of sight are not kept.
    vis_sec = "<section>\n<h2>Ten signs</h2>\n<p>Bills arrive every month.</p>\n</section>"
    vis_ref = "<html><body><main>" + vis_sec + "</main></body></html>"
    moved = "<h2>Replacement content</h2>\n<div %s>\n<h2>Ten signs</h2>\n<p>Bills arrive every month.</p>\n</div>"
    gone = [("heading", "Ten signs"), ("paragraph", "Bills arrive every month.")]
    lk18 = locked_check(_fx("t", moved % "hidden"), vis_ref, None, DEFAULT_LOCKED, section_text=vis_sec, words=True)
    check("locked words: words moved under a hidden attribute are not visible, so they are named (rejects-bad)",
          lk18["ok"] and pairs(lk18) == gone, lk18)
    lk19 = locked_check(_fx("t", moved % 'class="x" style="color:red; display : none"'), vis_ref, None, DEFAULT_LOCKED,
                        section_text=vis_sec, words=True)
    check("locked words: words moved under an inline display:none are not visible, so they are named (rejects-bad)",
          lk19["ok"] and pairs(lk19) == gone, lk19)
    lk20 = locked_check(_fx("t", "<h2>Ten signs</h2>\n<p>Bills arrive every month.</p>\n<div hidden><p>A note</p></div>"
                             '<p style="display:block">Extra</p>'), vis_ref, None, DEFAULT_LOCKED,
                        section_text=vis_sec, words=True)
    check("locked words: visible words beside an unrelated hidden block and a display:block style are kept "
          "(accepts-good)", lk20["ok"] and lk20["missing"] == [], lk20)
    s8 = summary_of({"checks": True, "widths": [], "locked": lk8})
    check("summary: a text-path locked check that gave no verdict carries its reason in lockedError",
          s8["lockedError"] == "the section text is empty" and s8["lockedMissing"] == [], s8)
    sc_bad = script_check(_fx("t", "<p>x</p>") + "<script>let x = ;</script><script type=\"application/ld+json\">{\"a\": }</script>")
    sc_good = script_check(_fx("t", "<p>x</p>") + "<script>document.querySelectorAll('.opt-t p');</script>")
    if sc_bad.get("checked") or sc_bad.get("errors"):
        check("scripts: a JavaScript syntax error and broken JSON-LD are both reported",
              sc_bad["checked"] and len(sc_bad["errors"]) == 2, sc_bad)
        check("scripts: a valid script reports nothing (accepts-good)", sc_good["checked"] and sc_good["errors"] == [], sc_good)
    else:
        print("SKIP scripts: node is not on PATH (%s)" % sc_bad.get("error"))

    wrapfx = _fx("t", '<div style="width:70px;font-size:16px">' + CALL + '</div>'
                      '<div style="width:70px;font-size:16px;white-space:nowrap">' + CALL.replace("Call ", "") + "</div>")
    rc, r = run(wrapfx, widths=(390,))
    check("phone number wrap: a tel: link broken over two lines is counted, a nowrap one is not",
          rc == 0 and (r.get("widths") or [{}])[0].get("telWrapped") == 1, (rc, r.get("error"), (r.get("widths") or [{}])[0].get("telWrapped")))

    focusfx = _fx("t", '<a href="#a" class="plain">Plain link</a> <button type="button">Button</button>'
                       '<div inert><a href="#b">Inert link</a></div><a href="#c" tabindex="-1">Skipped</a>',
                  ".opt-t a.plain:focus,.opt-t a.plain:focus-visible{outline:none}")
    rc, r = run(focusfx, widths=(390,), checks=True)
    row = (r.get("widths") or [{}])[0]
    fo = row.get("focus") or {}
    check("focus: an element whose look does not change when Tab focuses it is listed; the button's ring is not",
          rc == 0 and any("Plain link" in x for x in fo.get("noRing", [])) and not any("Button" in x for x in fo.get("noRing", [])),
          (rc, r.get("error"), fo))
    check("focus: an element Tab never reaches is listed; tabindex=-1 is not a focusable to reach",
          any("Inert link" in x for x in fo.get("unreached", [])) and not any("Skipped" in x for x in fo.get("unreached", []) + fo.get("noRing", []))
          and fo.get("focusables") == 3, fo)

    lowfx = _fx("t", '<p class="lo">Faint words on white.</p><p class="gr">Words on a gradient.</p><a href="#x" class="tiny">x</a>',
                ".opt-t{background:#fff}.opt-t .lo{color:#bbb}.opt-t .gr{color:#777;background:linear-gradient(90deg,#888,#999)}"
                ".opt-t .tiny{display:inline-block;width:10px;height:10px;font-size:8px}")
    rc, r = run(lowfx, widths=(390,), checks=True)
    row = (r.get("widths") or [{}])[0]
    ax = row.get("axe") or {}
    if ax.get("loaded"):
        ids = [v["id"] for v in ax.get("violations") or []]
        check("axe: low-contrast text is a color-contrast violation", "color-contrast" in ids, ids)
        check("axe: text on a gradient is unscored by axe and its painted pixels are measured instead (G#389)",
              any("gr" in t for t in ax.get("contrastUnscored") or []) and any(p.get("ratio", 9) < 2 for p in row.get("painted") or []),
              (ax.get("contrastUnscored"), row.get("painted")))
        rc2, r2 = run(near, widths=(390,), checks=True)
        ax2 = ((r2.get("widths") or [{}])[0]).get("axe") or {}
        check("axe: the near fixture has no color-contrast violation (accepts-good)",
              rc2 == 0 and ax2.get("loaded") and "color-contrast" not in [v["id"] for v in ax2.get("violations") or []], ax2)
    else:
        print("SKIP axe: axe-core did not load (%s)" % ax.get("error"))
    unmeasured = summary_of({"checks": True, "widths": [{"width": 390, "axe": {"loaded": True}, "painted": [
        {"target": "#x", "error": "Pillow is not installed"}, {"target": "#y", "fg": [0, 0, 0], "bg": [255, 255, 255],
                                                              "ratio": 21.0}]}]})
    check("summary: a painted target that could not be measured is named in contrastPaintedError, not dropped "
          "(Codex 20261101-203844-4bb4ff #3)",
          unmeasured["contrastPaintedError"] == "#x at 390px: Pillow is not installed"
          and unmeasured["contrastPaintedLow"] == [], unmeasured)
    s = summary_of(r)
    check("summary: every check that ran is in the relay summary; one that did not run says why, never an empty list",
          isinstance(s["axeViolations"], list) and (bool(s["axeViolations"]) or bool(s["axeError"]))
          and s["lockedError"].startswith("not run"), s)
    try:
        dead = None
        with contextlib.redirect_stdout(io.StringIO()), open_browser("t", headless=True) as (b, _l):
            if b is not None:
                pg = b.new_page()
                pg.set_content("<html><head></head><body><section class='opt-t'>x</section></body></html>")
                dead = pg.evaluate(AXE_LOAD_JS, ["http://127.0.0.1:9/axe-missing.js", AXE_SRI])
        check("axe: a copy that cannot load is loaded false, so the summary says why instead of 0 violations",
              dead is False and summary_of({"checks": True, "widths": [{"width": 390, "axe": {"loaded": False, "error": "x"}}]})["axeError"] == "x",
              dead)
    except Exception as e:  # noqa: BLE001
        check("axe: a copy that cannot load is loaded false, so the summary says why instead of 0 violations", False, e)

    rc, r = run(wide, widths=(390,), checks=True)
    wk = r.get("webkit") or {}
    if wk.get("ok"):
        check("webkit: the wide fixture scrolls sideways on the iPhone profiles too, measured at their own widths",
              [x.get("width") for x in wk["rows"]] == [375, 390] and all((x.get("overflowPx") or 0) > 0 for x in wk["rows"]), wk)
        rc2, r2 = run(near, widths=(390,), checks=True)
        check("webkit: the near fixture does not scroll sideways in WebKit (accepts-good)",
              rc2 == 0 and all((x.get("overflowPx") or 0) == 0 for x in (r2.get("webkit") or {}).get("rows", [{"overflowPx": 1}])), r2.get("webkit"))
    else:
        check("webkit: a WebKit that does not start is reported with the fix, never a Chromium render",
              "playwright install webkit" in wk.get("error", "") and not wk.get("rows"), wk)
    print("section-options-measure selftest: %d failure(s) (%d cases)" % (len(fails), len(ran)))
    return 0 if not fails else 1


def fixture_site(docroot):
    """The selftest's project: one real site's markup shape (a realistic host chain and port wrap), no project's facts."""
    return Site(docroot, css_links=[],
                in_article={"prefix": ".article-body", "chain": ["section.section.light", "div.container",
                                                                 "div.article-body.prose-content"]},
                port_wraps={"fullspan": {"host": "rail-grid-wrap", "add": "fullspan-wrap", "main": "rail-grid-main",
                                        "sheet": "redesign.css", "outer": ["section.section.light"]}},
                cta={"callback_selector": 'a[href$="#request-appointment"]'})


def main(argv):
    if "--selftest" in argv:
        return selftest()
    if "--help" in argv or "-h" in argv:
        print(__doc__)
        return 0
    args = argv[1:]
    with_value = ("--key", "--reference", "--css", "--callback-selector", "--widths", "--port-wrap", "--root",
                  "--locked-id", "--locked-text-file", "--locked-text-digest")
    vals, pos, i = {}, [], 0
    while i < len(args):
        a = args[i]
        if a in with_value and i + 1 < len(args):
            vals[a] = args[i + 1]
            i += 2
            continue
        if a == "--shots":  # optional value
            if i + 1 < len(args) and not args[i + 1].startswith("--") and pos:
                vals[a] = args[i + 1]
                i += 2
            else:
                vals[a] = ""
                i += 1
            continue
        if a.startswith("--"):
            vals[a] = ""
        else:
            pos.append(a)
        i += 1

    def opt(name, default=None):
        return vals.get(name, default)

    key = opt("--key")
    if not pos or not key:
        print(json.dumps({"ok": False, "error": "usage: section-options-measure.py FRAGMENT --key K [...]"}))
        return 2
    try:
        site = load_site(opt("--root"))
    except ValueError as e:
        print(json.dumps({"ok": False, "error": "could not read the project's config: %s" % e}, ensure_ascii=True))
        return 2
    path = pos[0]
    try:
        with open(path, encoding="utf-8") as fh:
            html = fh.read()
    except OSError as e:
        print(json.dumps({"ok": False, "error": "cannot read %s: %s" % (path, e)}))
        return 2
    reference = opt("--reference")
    css, ref_html = None, None
    if reference:
        try:
            with open(reference, encoding="utf-8") as fh:
                ref_html = fh.read()
        except OSError as e:
            print(json.dumps({"ok": False, "error": "cannot read reference %s: %s" % (reference, e)}))
            return 2
        css = stylesheet_hrefs(ref_html)
    elif opt("--css"):
        css = [c for c in opt("--css").split(",") if c]
    text_file, locked_text = opt("--locked-text-file"), None
    if text_file is not None:
        try:
            with open(text_file, encoding="utf-8-sig") as fh:  # an editor's BOM is not part of the section's text
                locked_text = fh.read()
        except (OSError, UnicodeDecodeError) as e:
            print(json.dumps({"ok": False, "error": "cannot read locked text file %s: %s" % (text_file, e)}))
            return 2
    widths = tuple(int(x) for x in (opt("--widths") or "390,1280").split(",") if x.strip())
    shots = None
    if "--shots" in args:
        shots = opt("--shots") or shots_dir_for(path, key)
    if "--port-wrap" in args and not opt("--port-wrap"):
        print(json.dumps({"ok": False, "error": "--port-wrap needs a value (%s)" % ", ".join(sorted(site.port_wraps))}))
        return 2
    rc, res = measure(html, key, site, in_article="--in-article" in args, css_hrefs=css,
                      callback_selector=opt("--callback-selector"), widths=widths, shots=shots,
                      port_wrap=opt("--port-wrap"), checks="--no-checks" not in args, reference_html=ref_html,
                      locked_id=opt("--locked-id"), locked_text=locked_text, lock_words="--lock-words" in args,
                      locked_digest=opt("--locked-text-digest"))
    res["fragment"] = path
    print(json.dumps(res, ensure_ascii=True))
    return rc


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
