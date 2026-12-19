#!/usr/bin/env python
"""test-section-options-portsim-mutations.py - the cases for section-options-portsim.py, and proof they can FAIL.

Ported from one website project's scripts/test-section-options-portsim-mutations.py. Its two incident cases read
that site's real option C and public/styles.css; here they read a synthetic fixture with the same class shape
(tests/fixtures/ql-caption/), since a central battery holds no project's files. The site values the cases need (port
wrap, reveal states, callback selector) come from a fixture Site, never from a project's config.

Why (portsim): the port simulation (drop an option fragment into the real page the way a port would and
measure it) and its class-clash report (one run's option C used class="ql-caption", which public/styles.css styles
sitewide; nothing in the workflow caught it). The cases below cover:

  class clash, pure: the incident file names ql-caption as a collision and no ql-caption-* class the sitewide CSS
  does not style; a sitewide class the fragment only USES is `reused`, never a collision; one it also restyles is
  a collision; whole class tokens only, in both directions; a class in a compound, descendant, :is() or @media
  selector counts; a class inside a CSS comment, a string or an attribute selector, or inside an HTML comment or
  <script>, is not a token; a sitewide sheet that is missing or yields no class refuses (never an empty "clean")
  port simulation, real browser on a synthetic page: --replace / --remove / --add-class do what a port does, the
  words and the longest run of back-to-back paragraphs are counted, a duplicate id the fragment brings in is named,
  a selector that matches nothing and a missing scope class are exit 2

Each mutant re-introduces one way the tool could lie, and only the cases named for it may FAIL:
  - the whole-token boundary dropped (a grep for ".ql-caption" also matches ".ql-caption-fig")
  - reused merged into collisions
  - CSS comments read as selectors
  - selectors tokenised by a naive regex (attribute values and strings yield classes)
  - a brace inside a CSS string ends the rule early
  - a --replace that matches nothing is not refused
  - the paragraph run is not broken by a non-<p> sibling
  - (2026-10-18, #415(e)) the callback is the highest match again, so a Verify link with the same href
    above it is read as Request a Callback; --fullspan-wrap adds the class but not the rule a page without
    redesign.css lacks (the measured page stayed 648 px wide at 1280); a missing rule is measured anyway

The real tool is never written: section-options-portsim.py and what it imports (section-options-measure.py,
sitebrowser.py, harden-fragment-css.py, sitetools.py, roster.json) are copied into a private folder with
sitetools.private_tree() (never inside the installed ~/.claude/site-tools/), the COPY is mutated, and this file's
cases run against the copy (--cases). A mutant is KILLED only if the run exits non-zero, every expected case prints FAIL,
and no OTHER case fails. Every anchor must occur exactly once. An unmutated copy must pass first, and again last.

Run: python site-tools/tests/test-section-options-portsim-mutations.py                           exit 0 = every case passes on
                                                         an unmutated copy and every mutant is killed
     python site-tools/tests/test-section-options-portsim-mutations.py --cases TOOL              run the cases against TOOL
     (the tool's own --selftest runs the cases against itself; the same flag here does that too)
"""
import contextlib
import importlib.util
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

HERE = os.path.dirname(os.path.abspath(__file__))
SITE_DIR = os.path.dirname(HERE)
sys.path.insert(0, SITE_DIR)
import sitetools  # noqa: E402
TARGET = "section-options-portsim.py"
COPY = (TARGET, "section-options-measure.py", "sitebrowser.py", "harden-fragment-css.py", "sitetools.py", "roster.json")
FIXTURE = os.path.join(HERE, "fixtures", "ql-caption")
INCIDENT = os.path.join(FIXTURE, "opt-c.html")
# The fixture project's values: one real site's markup shape (a realistic port wrap and reveal states), no project's facts.
PORT_WRAPS = {"fullspan": {"host": "wrap", "add": "fullspan-wrap", "main": "col", "sheet": "redesign.css"}}
REVEAL = [[".reveal", "revealed"], [".u-reveal", "is-in"]]
CTA = {"callback_selector": 'a[href$="#request-info"]'}


def load(path):
    spec = importlib.util.spec_from_file_location("portsim_under_test", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def boundary_oracle(cls, css):
    """An independent check of "does this sheet style .cls": the class followed by a non-identifier character in
    the comment-free text. Cruder than the tool (it does not skip strings or attribute values), never a substring."""
    text = re.sub(r"/\*.*?\*/", " ", css, flags=re.S)
    return re.search(r"\." + re.escape(cls) + r"(?![\w-])", text) is not None


def frag(markup, style=""):
    return "<style>%s</style>\n<section class=\"opt-t\">%s</section>" % (style, markup)


# ---------------------------------------------------------------- the cases

def run_cases(tool_path):
    T = load(tool_path)
    fails, ran = [], []

    def check(label, cond, detail=""):
        print(("PASS " if cond else "FAIL ") + label + ("" if cond else "  [%s]" % (detail,)))
        ran.append(label)
        if not cond:
            fails.append(label)

    def clash(markup, style, sitewide_css):
        try:  # a mutant that crashes must FAIL its own cases, never hide every later one
            return T.class_clash(frag(markup, style), [("site.css", sitewide_css)])
        except Exception as e:  # noqa: BLE001
            return {"collisions": ["CRASH: %s" % e], "reused": ["CRASH"]}

    M = T._measure()

    def fixture_site(docroot):
        return M.Site(docroot, css_links=["/styles.css"], port_wraps=PORT_WRAPS, cta=CTA, reveal=REVEAL)

    # 1. the incident's class shape (a synthetic fixture of one site's option C)
    sitewide = T.read_sitewide(FIXTURE, ["styles.css"])
    with open(INCIDENT, encoding="utf-8") as fh:
        c = T.class_clash(fh.read(), sitewide)
    check("incident: opt-c names ql-caption as a collision (its <style> styles it, the sitewide styles.css styles .ql-caption)",
          "ql-caption" in c["collisions"], c["collisions"])
    with open(INCIDENT, encoding="utf-8") as fh:
        markup, _css = T.fragment_parts(fh.read())
    wrong = [k for k in markup if k.startswith("ql-caption-") and (k in c["collisions"] + c["reused"])
             != any(boundary_oracle(k, css) for _n, css in sitewide)]
    check("incident: no ql-caption-* class is reported unless the sitewide CSS really styles it (independent oracle)",
          not wrong and any(k.startswith("ql-caption-") for k in markup), wrong)

    # 2. the two lists
    r = clash('<span class="shared">x</span><b class="own">y</b>', ".opt-t .own{color:red}", ".shared{color:red}")
    check("reused, not a collision: a sitewide class the fragment uses but does not restyle",
          r["reused"] == ["shared"] and r["collisions"] == [], (r["reused"], r["collisions"]))
    r = clash('<span class="shared">x</span>', ".article-body .opt-t .shared{color:blue}", ".shared{color:red}")
    check("collision: a sitewide class the fragment's own <style> restyles too",
          r["collisions"] == ["shared"] and r["reused"] == [], (r["collisions"], r["reused"]))
    r = clash('<span class="mine">x</span>', ".opt-t .mine{color:blue}", ".other{color:red}")
    check("accepts-good: a class only the fragment styles is in neither list", r["collisions"] == [] and r["reused"] == [],
          (r["collisions"], r["reused"]))

    # 3. whole tokens, both directions
    r = clash('<figure class="ql-caption-fig">x</figure>', ".opt-t .ql-caption-fig{margin:0}", ".ql-caption{font-size:13px}")
    check("token boundary: sitewide .ql-caption does not make ql-caption-fig a collision or reused",
          r["collisions"] == [] and r["reused"] == [], (r["collisions"], r["reused"]))
    r = clash('<div class="ql-caption">x</div>', ".opt-t .ql-caption{margin:0}", ".ql-caption-fig{font-size:13px}")
    check("token boundary: sitewide .ql-caption-fig does not make ql-caption a collision or reused",
          r["collisions"] == [] and r["reused"] == [], (r["collisions"], r["reused"]))
    for label, site in (("a compound selector", ".x.ql-caption{color:red}"),
                        ("a descendant selector", ".ql-row--highlight .ql-caption{color:red}"),
                        ("an :is() list", ":is(.a,.ql-caption)>span{color:red}"),
                        ("an @media block", "@media (max-width:720px){.ql-caption{grid-column:1/-1}}"),
                        ("an escaped class", ".ql\\-caption{color:red}")):
        r = clash('<div class="ql-caption">x</div>', ".opt-t .ql-caption{margin:0}", site)
        check("token counts: sitewide .ql-caption inside %s is a collision" % label, r["collisions"] == ["ql-caption"], r["collisions"])

    # 4. not a token
    r = clash('<i class="ghost">x</i>', ".opt-t .ghost{margin:0}", "/* .ghost{color:red} */ .real{color:red}")
    check("not a token: a class inside a CSS comment (with braces) is not styled sitewide",
          r["collisions"] == [] and r["reused"] == [], (r["collisions"], r["reused"]))
    r = clash('<i class="ghost">x</i><i class="b">y</i>', ".opt-t .ghost{margin:0}",
              '.a::after{content:".ghost{"}.c::before{content:"} .ghost {"}.b{color:red}')
    check("not a token: a class inside a CSS string is not styled, and the rule after the string still parses",
          r["collisions"] == [] and r["reused"] == ["b"], (r["collisions"], r["reused"]))
    r = clash('<i class="ghost">x</i>', ".opt-t .ghost{margin:0}",
              '[data-x=".ghost"] .real{color:red}[title=\'a .ghost b\']{color:red}a[href$=".ghost"]{color:red}')
    check("not a token: a class inside an attribute selector value is not styled sitewide",
          r["collisions"] == [] and r["reused"] == [], (r["collisions"], r["reused"]))
    r = clash('<!-- <i class="ghost"> --><i class="real">x</i><script>var s = \'<b class="ghost">\';</script>', "",
              ".ghost{color:red}.real{color:red}")
    check("not a token: a class inside an HTML comment or a <script> is not markup",
          r["reused"] == ["real"] and r["collisions"] == [], (r["reused"], r["collisions"]))
    r = clash('<i class="kf">x</i>', ".opt-t .kf{margin:0}", "@keyframes kf{from{opacity:0}to{opacity:1}}@font-face{font-family:x}")
    check("not a token: a @keyframes name or its from/to steps are not classes", r["collisions"] == [], r["collisions"])

    # 4b. argument parsing (Codex review of dc8a97df, finding 3)
    check("args: --add-class splits SEL=CLASS at the last '=', so an attribute selector survives",
          T._pairs(['[data-layout="narrow"]=fullspan-wrap'], '--add-class', last=True) == [('[data-layout="narrow"]', 'fullspan-wrap')],
          T._pairs(['[data-layout="narrow"]=fullspan-wrap'], '--add-class', last=True))
    check("args: --target LABEL=SELECTOR still splits at the first '=' (the selector may hold one)",
          T._pairs(['wide=[data-layout="wide"]'], '--target') == [('wide', '[data-layout="wide"]')],
          T._pairs(['wide=[data-layout="wide"]'], '--target'))

    # 4c. two fragments with one key (Codex review of dc8a97df, finding 1): refused, never merged
    dupdir = tempfile.mkdtemp(prefix="portsim-dup-")
    try:
        paths = []
        for sub, style in (("one", ".opt-c .ql-caption{color:red}"), ("two", "")):
            os.makedirs(os.path.join(dupdir, sub))
            p = os.path.join(dupdir, sub, "opt-c.html")
            with open(p, "w", encoding="utf-8") as fh:
                fh.write(frag('<section class="opt-c"><p class="ql-caption">x</p></section>', style))
            paths.append(p)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = T.main(["portsim", paths[0], paths[1], "--clash-only", "--strict"])
        out = json.loads(buf.getvalue().strip().splitlines()[-1])
        check("refuses: two fragments with the same key are exit 2 naming both, never one shared clash report",
              rc == 2 and "'c'" in out.get("error", "") and not out.get("options"), (rc, out.get("error")))
    finally:
        shutil.rmtree(dupdir, ignore_errors=True)

    # 5. a sitewide sheet that cannot vouch for anything refuses
    empty = tempfile.mkdtemp(prefix="portsim-empty-")
    try:
        with open(os.path.join(empty, "styles.css"), "w", encoding="utf-8") as fh:
            fh.write("body{margin:0}")
        try:
            T.read_sitewide(empty, ["styles.css"])
            refused = False
        except ValueError as e:
            refused = "styles.css" in str(e)
        check("refuses: a sitewide sheet with no class selector (or a missing one) is an error, never an empty 'clean'", refused)
        try:
            T.read_sitewide(empty, [])
            refused = False
        except ValueError as e:
            refused = "names no local stylesheet" in str(e)
        check("refuses: a project naming no sitewide stylesheet is an error, never every fragment clean", refused)
    finally:
        shutil.rmtree(empty, ignore_errors=True)

    # 6. the port simulation, real browser, synthetic page
    docroot = tempfile.mkdtemp(prefix="portsim-root-")
    try:
        # #415(e): the reference loads no redesign.css, so the fullspan-wrap rule must come from the docroot's copy.
        with open(os.path.join(docroot, "redesign.css"), "w", encoding="utf-8") as fh:
            fh.write(".unrelated{color:red}@media (min-width:1px){.fullspan-wrap .col{grid-column:2 / -1}}")
        ref = ('<!DOCTYPE html><html lang="en"><head><meta charset="UTF-8">'
               '<meta name="viewport" content="width=device-width, initial-scale=1.0"><title>ref</title>'
               '<style>.u-reveal{opacity:0;transform:translateY(14px)}.u-reveal.is-in{opacity:1;transform:none}'
               '.wrap{display:grid;grid-template-columns:60px 200px 80px;column-gap:0}.col{grid-column:2;min-width:0}.card{grid-column:3}</style>'
               '</head><body>'
               '<main><div class="wrap"><div class="col"><h2 id="old">Old heading</h2><p>one two three four five</p></div>'
               '<aside class="card"><p>Card words here</p><a href="/contact.html#request-info">Request a Callback</a></aside></div>'
               '<h2 id="later">Later</h2><p>a b c d e f g h i j</p><p>k l m n o p q r s t</p><h3>Break</h3><p>u v w</p>'
               '</main></body></html>')
        fragment = ('<style>.opt-t .own{color:#123}</style><section class="opt-t"><h2 id="new-t">New heading</h2>'
                    '<p class="own">alpha beta gamma</p><p>delta epsilon</p><span id="later">dup</span> '
                    '<a href="/contact.html#request-info">Verify</a> '
                    '<span class="u-reveal"><a href="/contact.html#request-info">Request a Callback</a></span> '
                    '<a href="tel:5555550100">Call</a></section>')
        rc, res = T.simulate([("t", fragment)], ref, [".col > *"], fixture_site(docroot), [".card"], [(".wrap", "fullspan-wrap")],
                             targets=[("card", ".card"), ("wrapped", ".wrap.fullspan-wrap"), ("old-h2", "#old")],
                             widths=(390,))
        opt = (res.get("options") or [{}])[0]
        m = (opt.get("widths") or [{}])[0]
        r0 = ((res.get("reference") or {}).get("widths") or [{}])[0]
        check("port: the synthetic port measures (rc 0, one row per width)", rc == 0 and opt.get("ok") is True and bool(m),
              (rc, res.get("error")))
        t = m.get("targets", {})
        check("port: --remove deletes the card and --add-class adds fullspan-wrap; the replaced H2 is gone",
              (t.get("card") or {}).get("matches") == 0 and (t.get("wrapped") or {}).get("matches") == 1
              and (t.get("old-h2") or {}).get("matches") == 0
              and (r0.get("targets", {}).get("card") or {}).get("matches") == 1,
              {k: (v or {}).get("matches") for k, v in t.items()})
        h2 = {h["id"]: h for h in m.get("h2s", [])}
        check("port: the fragment's H2 is in the section, the page's later H2 is not",
              h2.get("new-t", {}).get("inSection") is True and h2.get("later", {}).get("inSection") is False, list(h2))
        # reference main words: 2 + 5 + 3 (card p) + 3 (link) + 1 + 10 + 10 + 1 + 3 = 38; replaced/removed: 2+5+3+3 = 13
        # composed: 38 - 13 + fragment (2 + 3 + 2 + 1 + 1 + 3 + 1 = 13) = 38
        check("port: main words are the reference's minus what the port removed plus the fragment's (38 -> 38)",
              r0.get("mainWords") == 38 and m.get("mainWords") == 38 and m.get("mainWordsDelta") == 0,
              (r0.get("mainWords"), m.get("mainWords"), m.get("mainWordsDelta")))
        check("port: the longest run of back-to-back paragraphs is 20 words under #later, broken by the <h3>",
              (m.get("longestRun") or {}).get("words") == 20 and (m.get("longestRun") or {}).get("under") == "#later",
              m.get("longestRun"))
        check("port: the section's own run is its two paragraphs (5 words)",
              (m.get("longestRunSection") or {}).get("words") == 5, m.get("longestRunSection"))
        check("port: a duplicate id the fragment brings in is named as new",
              m.get("newDuplicateIds") == ["later"] and r0.get("duplicateIds") == [], (m.get("newDuplicateIds"), r0.get("duplicateIds")))
        rc_ns, res_ns = T.simulate([("t", fragment)], ref, [".col > *"], M.Site(docroot, css_links=["/styles.css"], port_wraps=PORT_WRAPS, cta=CTA),
                                   [".card"], [(".wrap", "fullspan-wrap")], widths=(390,))
        m_ns = (((res_ns.get("options") or [{}])[0]).get("widths") or [{}])[0]
        check("port: the project's reveal states are what the harness settles (with none configured, the .u-reveal callback stays hidden)",
              rc_ns == 0 and (m_ns.get("callback") or {}).get("visible") == 1 and (m.get("callback") or {}).get("visible") == 2,
              (rc_ns, (m_ns.get("callback") or {}).get("visible")))
        check("port: the section's callback and call links are found, below the section top (the callback inside a .u-reveal)",
              (m.get("callback") or {}).get("visible") == 2 and (m.get("tel") or {}).get("visible") == 1
              and (m.get("callback") or {}).get("inSectionPx", -1) > 0, (m.get("callback"), m.get("tel")))
        cb = m.get("callback") or {}
        check("port: Request a Callback is told from the Verify link above it (same href) by its words, and both are listed (#415(e))",
              cb.get("text") == "Request a Callback" and cb.get("rule") == "callback-words"
              and [x.get("text") for x in cb.get("links") or []] == ["Verify", "Request a Callback"], cb)
        check("port: a port-wrap class the reference's sheets do not style gets its shared rule from the docroot's redesign.css (280 px, not the 200 px column; #415(e))",
              278 <= (m.get("sectionWidthPx") or 0) <= 282 and (res.get("port") or {}).get("portWrap") == {"fullspan": "inlined"},
              (m.get("sectionWidthPx"), (res.get("port") or {}).get("portWrap")))
        rc, res = T.simulate([("t", fragment)], ref, [".col > *", ".nothing-here"], fixture_site(docroot), [".card"], [], widths=(390,))
        check("refuses: a --replace that matches nothing is exit 2 naming it, never a measurement of the unported page",
              rc == 2 and ".nothing-here matched nothing" in res.get("error", "") and not res.get("options"), (rc, res.get("error")))
        rc, res = T.simulate([("zz", fragment)], ref, [".col > *"], fixture_site(docroot), [], [], widths=(390,))
        check("refuses: a fragment without its scope class (opt-zz) is exit 2 for that option",
              rc == 2 and "opt-zz" in res.get("error", ""), (rc, res.get("error")))
        bare = tempfile.mkdtemp(prefix="portsim-norule-")
        try:
            rc, res = T.simulate([("t", fragment)], ref, [".col > *"], fixture_site(bare), [".card"], [(".wrap", "fullspan-wrap")],
                                 widths=(390,))
            check("refuses: a port-wrap class with no shared rule to inline is exit 2, never the narrow column called the port",
                  rc == 2 and "redesign.css" in res.get("error", "") and not res.get("options"), (rc, res.get("error")))
            # Codex's review of 8e262310: a reference that LINKS a redesign.css without the rule was called sheet-linked.
            with open(os.path.join(bare, "redesign.css"), "w", encoding="utf-8") as fh:
                fh.write(".fullspan-wrapper .col{grid-column:2 / -1}")
            ref_linked = ref.replace("<title>ref</title>", '<title>ref</title><link rel="stylesheet" href="/redesign.css">')
            rc, res = T.simulate([("t", fragment)], ref_linked, [".col > *"], fixture_site(bare), [".card"], [(".wrap", "fullspan-wrap")],
                                 widths=(390,))
            check("refuses: a reference that links a redesign.css without the shared rule is exit 2 too, never 'sheet-linked'",
                  rc == 2 and "no rule naming .fullspan-wrap" in res.get("error", "") and not res.get("options"), (rc, res.get("error")))
        finally:
            shutil.rmtree(bare, ignore_errors=True)
    finally:
        shutil.rmtree(docroot, ignore_errors=True)
    print("cases: %d/%d passed" % (len(ran) - len(fails), len(ran)))
    return 0 if not fails else 1


# ---------------------------------------------------------------- the mutants

MUTANTS = [
    ("the whole-token boundary dropped (a grep for .ql-caption also matches .ql-caption-fig)",
     b"    return cls in index\n",
     b"    return any(k == cls or k.startswith(cls) for k in index)\n",
     ["token boundary: sitewide .ql-caption-fig"]),
    ("reused merged into collisions",
     b"        (collisions if mine else reused).append(cls)\n",
     b"        collisions.append(cls)\n",
     ["reused, not a collision", "not a token: a class inside a CSS string", "not a token: a class inside an HTML comment"]),
    ("CSS comments read as selectors",
     b"    for prelude in style_rules(strip_comments(css)):\n",
     b"    for prelude in style_rules(css):\n",
     ["not a token: a class inside a CSS comment"]),
    ("selectors tokenised by a naive regex (attribute values and strings yield classes)",
     b"    out, i, n = [], 0, len(sel)\n    while i < n:\n        c = sel[i]\n        if c in \"\\\"'\":\n",
     b"    return re.findall(r\"\\.(-?[_a-zA-Z][\\w-]*)\", sel)\n    out, i, n = [], 0, len(sel)\n    while i < n:\n        c = sel[i]\n        if c in \"\\\"'\":\n",
     ["not a token: a class inside an attribute selector", "token counts: sitewide .ql-caption inside an escaped class"]),
    ("a brace inside a CSS string ends the rule early",
     b"        if c in \"\\\"'\":\n            i = _skip_string(css, i)\n            continue\n        if c == \"{\":\n",
     b"        if c == \"{\":\n",
     ["not a token: a class inside a CSS string"]),
    ("a --replace that matches nothing is not refused",
     b"if (!m.length) out.errors.push(flag + ' ' + sel + ' matched nothing'); ",
     b"",
     ["refuses: a --replace that matches nothing"]),
    ("the project's reveal states are not settled (a .u-reveal is left hidden)",
     b"  for (const [sel, c] of reveal) for (const el of document.querySelectorAll(sel)) el.classList.add(c);\n",
     b"",
     # the #415(e) case reads the same .u-reveal callback, so it goes blind with it
     ["port: the project's reveal states", "port: the section's callback and call links are found",
      "port: Request a Callback is told from the Verify link"]),
    ("--add-class splits at the first '=' (an attribute selector breaks)",
     b"        k, sep, v = it.rpartition(\"=\") if last else it.partition(\"=\")\n",
     b"        k, sep, v = it.partition(\"=\")\n",
     ["args: --add-class splits SEL=CLASS at the last '='"]),
    ("two fragments with one key are not refused",
     b"        if key in seen:\n",
     b"        if False:\n",
     ["refuses: two fragments with the same key"]),
    ("the paragraph run is not broken by a non-<p> sibling",
     b"        } else { cur = 0; n = 0; first = null; }\n",
     b"        } else { }\n",
     ["port: the longest run of back-to-back paragraphs"]),
    # 2026-10-18 (#415(e)): one run's two portsim REDs.
    ("the callback is the highest visible match again (the Verify link read as Request a Callback)",
     b"  out.callback = callbackOf(inReg(cbSel));\n",
     b"  out.callback = highest(inReg(cbSel));\n",
     ["port: Request a Callback is told from the Verify link"]),
    ("--fullspan-wrap adds the class but not the rule the page lacks (648 px at 1280 on the measured page, not 980)",
     b"    if (portCss) { const ps",
     b"    if (false) { const ps",
     ["port: a port-wrap class the reference's sheets do not style"]),
    ("a port-wrap class with no rule to inline is measured anyway",
     b"            res[\"error\"] = \"--add-class %s: %s\" % (spec[\"add\"], e)\n            return 2, res\n",
     b"            pass\n",
     ["refuses: a port-wrap class with no shared rule", "refuses: a reference that links a redesign.css without"]),
    # Codex's review of 8e262310: a linked sheet was trusted to carry the rule.
    ("a reference that links redesign.css is not checked for the rule (called sheet-linked, measured narrow)",
     b"            rule_css = M.port_wrap_css(name, docroot, site.port_wraps)\n",
     b"            rule_css = \"\" if M.loads_sheet(local_css, spec[\"sheet\"]) else M.port_wrap_css(name, docroot, site.port_wraps)\n",
     ["refuses: a reference that links a redesign.css without"]),
]


def run_copy(mutate=None):
    with sitetools.private_tree([os.path.join(SITE_DIR, f) for f in COPY]) as sd:
        path = os.path.join(sd, TARGET)
        if mutate:
            with open(path, "rb") as fh:
                src = fh.read().replace(b"\r\n", b"\n")
            old, new = mutate
            n = src.count(old)
            if n != 1:
                raise SystemExit("ANCHOR ERROR: %r occurs %d times in %s (need exactly 1)" % (old[:80], n, TARGET))
            mutant = src.replace(old, new)
            try:
                compile(mutant.decode("utf-8"), path, "exec")
            except SyntaxError as e:
                raise SystemExit("MUTANT DOES NOT PARSE: %r (%s)" % (old[:80], e))
            with open(path, "wb") as fh:
                fh.write(mutant)
        p = subprocess.run([sys.executable, os.path.abspath(__file__), "--cases", path], capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=400)
        fails = [ln.strip()[len("FAIL "):] for ln in p.stdout.splitlines() if ln.strip().startswith("FAIL ")]
        passes = sum(1 for ln in p.stdout.splitlines() if ln.strip().startswith("PASS "))
        return p.returncode, fails, passes, p.stdout + p.stderr


def main(argv):
    if "--cases" in argv:
        i = argv.index("--cases")
        if i + 1 >= len(argv):
            print("usage: test-section-options-portsim-mutations.py --cases TOOL.py")
            return 2
        return run_cases(os.path.abspath(argv[i + 1]))
    if "--selftest" in argv:
        return run_cases(os.path.join(SITE_DIR, TARGET))
    rc, fails, passes, out = run_copy()
    print("baseline (unmutated copy): rc=%d, %d pass / %d fail" % (rc, passes, len(fails)))
    if rc != 0 or fails or passes == 0:
        print(out[-2500:])
        print("result: BASELINE NOT GREEN - no mutant verdict is meaningful")
        return 2
    killed = 0
    for name, old, new, expect in MUTANTS:
        rc, fails, passes, out = run_copy((old, new))
        missing = [e for e in expect if not any(f.startswith(e) for f in fails)]
        extra = [f for f in fails if not any(f.startswith(e) for e in expect)]
        if rc != 0 and not missing and not extra:
            killed += 1
            print("  KILLED  %s: %d expected case(s) FAIL, %d others pass" % (name, len(fails), passes))
            for f in fails:
                print("          FAIL %s" % f[:150])
        else:
            print("  NOT PROVEN  %s: rc=%d; expected-but-passing=%s; unexpected FAIL=%s" % (name, rc, missing, extra))
            if rc != 0 and not fails:
                print(out[-1500:])
    rc, fails, passes, out = run_copy()
    print("closing baseline (unmutated copy): rc=%d, %d pass / %d fail" % (rc, passes, len(fails)))
    closing_ok = rc == 0 and not fails and passes > 0
    print("result: %d/%d mutations killed (discriminating)%s" % (killed, len(MUTANTS), "" if closing_ok else "; CLOSING BASELINE NOT GREEN"))
    return 0 if killed == len(MUTANTS) and closing_ok else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
