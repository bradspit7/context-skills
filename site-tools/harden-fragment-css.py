#!/usr/bin/env python
"""harden-fragment-css.py -- parse-safe CSS ancestor-prefix transform for section-options fragments.

Shared website tool, installed at ~/.claude/site-tools/. The project's values come from its site-tools.json
(tools["section-options"]: in_article.prefix, port_wraps; site.docroot), never another project's. Merged
from one website project's scripts/harden-fragment-css.py, which added --port-wrap and the UTF-8 console
setup to two other projects' identical August copies; nothing in theirs is missing from it.

Why (#161; the "privacy-content color-bleed", measured 2026-07-02):
a module inlined inside .article-body.privacy-content gets its text REPAINTED by the
host's (0,1,1) text-color rules (.privacy-content h2/h3/p/li/a) because bare BEM module
selectors are only (0,1,0) -- on a dark band that computes navy-on-navy (invisible).
Fix = prefix every fragment selector with the ancestor class the module sits under
(.article-body ...) -> (0,2,0)+ beats (0,1,1) while preserving the designer's intended
colors. (A blanket color:inherit neutralizer is WRONG: at the specificity needed to beat
the host it also kills the module's own class colors.)

Also PREPENDS structural neutralizers for the non-color host leaks that don't ride class
specificity (li::before dot, h2 border-top band, li padding). Prepended -- not appended --
so the module's own equal-specificity rules still win on source order.

Usage (from the project root; the interpreter is "python", never "python3"):
  python "$HOME/.claude/site-tools/harden-fragment-css.py" FRAGMENT.html --scope opt-a [--prefix .article-body] [--dry-run]
  python "$HOME/.claude/site-tools/harden-fragment-css.py" --strip-scripts PAGE.html   (remove ALL <script> blocks in place)
  python "$HOME/.claude/site-tools/harden-fragment-css.py" --strip-scripts PAGE.html --port-wrap NAME [--docroot DIR]
  python "$HOME/.claude/site-tools/harden-fragment-css.py" --selftest

--prefix defaults to the project's in_article.prefix; with neither it is exit 2 (no project's prefix is
assumed for another). --root DIR names the project (default: the git top level of the working directory).

--strip-scripts is the deterministic page scrub (#161): an assembler agent INSTRUCTED to omit
fragment <script>s measurably leaked one (2026-07-02, an at-a-glance section run) -- an
instruction is not a gate; this is.

--port-wrap NAME (with --strip-scripts; added 2026-10-18, #415(e)) also shows each option at the
width it will ship at when the port removes the section's side card: section-options-measure.py's
apply_port_wrap() adds the port's class to every host wrapper (for example, .svc-aside-wrap gets .dossier-wrap)
and, when the page does not load the wrap's sheet, inlines the shared rule read from that sheet in the docroot.
NAME is one of the project's port_wraps. One run's assembler mirrored the three-column wrapper without it,
so every option sat in the ~640px middle column of a 1280 window (the port is about 980). The JSON adds
port_wrap_hosts (0 = no host to widen), port_wrap_classed and port_wrap_rule (inlined / present /
sheet-linked). A wrap it cannot apply is exit 2 and nothing is written. The function and its cases live in
section-options-measure.py (its --selftest and mutation battery).

Behavior:
- transforms selectors inside every <style>...</style> block; HTML + <script> untouched
- skips @keyframes / @font-face / @page / @property bodies verbatim
- recurses into @media / @supports / @container / @layer
- idempotent: selectors already starting with the prefix are left alone; the neutralizer
  block is marker-guarded (run twice == run once)
- prints a one-line JSON summary to stdout (ASCII-safe for cp1252 consoles)

Known limitation: '{' inside a selector-position comment or attribute-selector string is
not handled (never appears in section-options fragments).
"""
import sys
if hasattr(sys.stdout, "reconfigure"):  # cp1252 consoles crash on non-ASCII output (#244)
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

import argparse
import importlib.util
import json
import os
import re
import sys

MARKER = "/*harden-fragment-css:neutralizers*/"
RECURSE_AT = ("media", "supports", "container", "layer")
STYLE_RE = re.compile(r"(<style\b[^>]*>)(.*?)(</style>)", re.I | re.S)
SCRIPT_RE = re.compile(r"[ \t]*<script\b[^>]*>.*?</script>\r?\n?", re.I | re.S)


# Regions where a literal "<script>" is TEXT, not a tag. A <script> cannot legally
# open inside either, so SCRIPT_RE must never be applied across them (#166b).
PROTECTED_RE = re.compile(r"<style\b[^>]*>.*?</style>|<!--.*?-->", re.I | re.S)


def strip_scripts(html):
    """Remove every real <script>...</script> block. Returns (new_html, count).

    #166b -- applying SCRIPT_RE to the whole document is DESTRUCTIVE. The assembler
    emits CSS comments that mention its own contract verbatim, e.g.
    "/* the comparison page strips <script>s */". That literal opens a match, and the
    non-greedy ".*?</script>" then runs FORWARD to the next REAL </script>, deleting
    every option's CSS and markup in between -- and the run still reports
    scripts_stripped:1, so it looks like a clean scrub while the user opens a blank
    comparison page. (Measured: a page reduced to
    "<html><head><style>/* the comparison page strips</body></html>".)

    So the strip runs only OUTSIDE <style> blocks and comments; those are copied
    through verbatim. Same defect class as ship-check-mechanical's faq_visible_text.
    """
    out, count, last = [], 0, 0
    for m in PROTECTED_RE.finditer(html):
        seg, n = SCRIPT_RE.subn("", html[last:m.start()])
        out.append(seg)
        count += n
        out.append(m.group(0))
        last = m.end()
    seg, n = SCRIPT_RE.subn("", html[last:])
    out.append(seg)
    count += n
    return "".join(out), count


# ---- #166(a): neutralize JS-resolved reveal BASE states -------------------------
# A reveal-on-scroll module ships a hidden base (opacity:0 / visibility:hidden, often
# with a translate offset) that only its IntersectionObserver resolves. The comparison
# page STRIPS fragment <script>s, so that base never resolves and the content is
# invisible -- also for off-screen/never-painted cards and headless capture. #161
# instructs designers not to do this; #166 makes it a GATE, because instruction != gate
# (the same lesson that added --strip-scripts after a measured leak).
#
# Precision matters: a bare opacity:0 is perfectly legitimate (hover affordances,
# decorative ::after, a closed panel). So a hidden declaration is removed ONLY when a
# PAIRED revealing rule exists -- i.e. another rule whose selector is this one plus a
# state token and which sets opacity:1 / visibility:visible. That pairing is the
# signature of a JS-resolved reveal and nothing else.
HIDE_DECL_RE = re.compile(
    r"(?:^|;)\s*(?:opacity\s*:\s*0(?:\.0+)?|visibility\s*:\s*hidden)\s*(?=;|$)", re.I)
SHOW_DECL_RE = re.compile(
    r"(?:^|;)\s*(?:opacity\s*:\s*1(?:\.0+)?|visibility\s*:\s*visible)\s*(?=;|$)", re.I)
OFFSET_DECL_RE = re.compile(
    r"(?:^|;)\s*transform\s*:\s*[^;]*\btranslate[xy3d]*\s*\([^)]*\)[^;]*(?=;|$)", re.I)
RESET_DECL_RE = re.compile(
    r"(?:^|;)\s*transform\s*:\s*(?:none|[^;]*translate[xy3d]*\s*\(\s*0[^)]*\))[^;]*(?=;|$)",
    re.I)
STATE_TOKEN_RE = re.compile(
    r"\.(?:is|in|has|js)-[a-z0-9_-]+"
    r"|\.(?:visible|revealed|shown|inview|in-view|animated|animate|loaded|active)\b"
    r"|\[data-[a-z0-9_-]+(?:\s*=\s*[^\]]*)?\]", re.I)


def _norm_sel(sel):
    return re.sub(r"\s+", " ", sel.strip()).lower()


def _strip_state(sel):
    return re.sub(r"\s+", " ", STATE_TOKEN_RE.sub("", sel)).strip()


def _scan_rules(css, base=0):
    """[(body_start, body_end, prelude, body)] for every rule, recursing into at-rules."""
    rules = []
    i, n = 0, len(css)
    while i < n:
        if css.startswith("/*", i):
            j = css.find("*/", i + 2)
            i = n if j < 0 else j + 2
            continue
        if css[i] in "};":
            i += 1
            continue
        j = i
        while j < n and css[j] not in "{};":
            if css.startswith("/*", j):
                k = css.find("*/", j + 2)
                j = n if k < 0 else k + 2
                continue
            j += 1
        if j >= n:
            break
        if css[j] in ";}":
            i = j + 1
            continue
        prelude = css[i:j].strip()
        depth, k = 0, j
        while k < n:
            if css.startswith("/*", k):
                m = css.find("*/", k + 2)
                k = n if m < 0 else m + 2
                continue
            if css[k] == "{":
                depth += 1
            elif css[k] == "}":
                depth -= 1
                if depth == 0:
                    break
            k += 1
        body = css[j + 1:k]
        if prelude.startswith("@"):
            at = prelude[1:].split(None, 1)[0].lower() if len(prelude) > 1 else ""
            if at in RECURSE_AT:
                rules.extend(_scan_rules(body, base + j + 1))
        else:
            rules.append((base + j + 1, base + k, prelude, body))
        i = k + 1
    return rules


def _neutralize_css(css, stats):
    """Remove paired reveal-base hide/offset declarations. Returns new css."""
    rules = _scan_rules(css)
    revealing, resetting = [], []
    for _s, _e, prelude, body in rules:
        sels = [_norm_sel(p) for p in prelude.split(",") if p.strip()]
        if SHOW_DECL_RE.search(body):
            revealing.extend(sels)
        if RESET_DECL_RE.search(body):
            resetting.extend(sels)

    def paired(base_sel, candidates):
        for r in candidates:
            if r == base_sel:
                continue
            if r.startswith(base_sel) and r[len(base_sel):len(base_sel) + 1] in ".[:":
                return True
            if _strip_state(r) == base_sel and STATE_TOKEN_RE.search(r):
                return True
        return False

    edits = []
    for start, end, prelude, body in rules:
        sels = [_norm_sel(p) for p in prelude.split(",") if p.strip()]
        new_body = body
        if HIDE_DECL_RE.search(body) and any(paired(s, revealing) for s in sels):
            new_body, nh = HIDE_DECL_RE.subn("", new_body)
            stats["reveal_hidden_base_removed"] += nh
            if OFFSET_DECL_RE.search(new_body) and any(paired(s, resetting) for s in sels):
                new_body, no = OFFSET_DECL_RE.subn("", new_body)
                stats["reveal_offset_removed"] += no
        if new_body != body:
            edits.append((start, end, new_body))
    for start, end, new_body in sorted(edits, reverse=True):
        css = css[:start] + new_body + css[end:]
    return css


def neutralize_reveal_base(html, stats):
    """Apply _neutralize_css inside every <style> block. Idempotent."""
    return STYLE_RE.sub(
        lambda m: m.group(1) + _neutralize_css(m.group(2), stats) + m.group(3), html)


def _skip_ws_comments(css, i, out):
    n = len(css)
    while i < n:
        c = css[i]
        if c in " \t\r\n":
            out.append(c)
            i += 1
        elif css.startswith("/*", i):
            j = css.find("*/", i + 2)
            j = n if j == -1 else j + 2
            out.append(css[i:j])
            i = j
        else:
            break
    return i


def _find_block_end(css, i):
    """i points at '{'. Return index just past the matching '}' (string/comment aware)."""
    depth = 0
    n = len(css)
    while i < n:
        c = css[i]
        if c == "{":
            depth += 1
            i += 1
        elif c == "}":
            depth -= 1
            i += 1
            if depth == 0:
                return i
        elif c in ('"', "'"):
            q = c
            i += 1
            while i < n and css[i] != q:
                if css[i] == "\\":
                    i += 1
                i += 1
            i += 1
        elif css.startswith("/*", i):
            j = css.find("*/", i + 2)
            i = n if j == -1 else j + 2
        else:
            i += 1
    return n


def _split_selectors(sel):
    """Split a selector list on top-level commas (commas inside :is()/:not() kept)."""
    parts, depth, cur = [], 0, []
    for ch in sel:
        if ch == "(":
            depth += 1
            cur.append(ch)
        elif ch == ")":
            depth -= 1
            cur.append(ch)
        elif ch == "," and depth == 0:
            parts.append("".join(cur))
            cur = []
        else:
            cur.append(ch)
    parts.append("".join(cur))
    return parts


def _prefix_boundary_ok(stripped, prefix):
    """True when `stripped` already starts with `prefix` as a whole token."""
    if not stripped.startswith(prefix):
        return False
    rest = stripped[len(prefix):]
    return rest == "" or rest[0] in " .:#>[+~,("


def transform_css(css, prefix, scope, stats):
    out = []
    i = 0
    n = len(css)
    while i < n:
        i = _skip_ws_comments(css, i, out)
        if i >= n:
            break
        if css[i] == "@":
            m = re.match(r"@([-\w]+)", css[i:])
            name = m.group(1).lower() if m else ""
            name_core = re.sub(r"^-\w+-", "", name)  # strip vendor prefix
            j = i
            while j < n and css[j] not in "{;":
                j += 1
            if j >= n:
                out.append(css[i:])
                break
            if css[j] == ";":  # block-less at-rule (@import etc.) -- verbatim
                out.append(css[i:j + 1])
                i = j + 1
                continue
            end = _find_block_end(css, j)
            if name_core in RECURSE_AT:
                inner = css[j + 1:end - 1]
                out.append(css[i:j + 1])
                out.append(transform_css(inner, prefix, scope, stats))
                out.append("}")
            else:  # keyframes / font-face / page / property / unknown -- verbatim
                stats["skipped_at_rules"] += 1
                out.append(css[i:end])
            i = end
        else:
            j = i
            while j < n and css[j] != "{":
                j += 1
            if j >= n:
                out.append(css[i:])
                break
            sel = css[i:j]
            end = _find_block_end(css, j)
            body = css[j:end]
            new_parts = []
            for part in _split_selectors(sel):
                stripped = part.strip()
                if not stripped:
                    new_parts.append(part)
                    continue
                lead_ws = part[:len(part) - len(part.lstrip())]
                if _prefix_boundary_ok(stripped, prefix):
                    stats["already_prefixed"] += 1
                    new_parts.append(part)
                else:
                    if scope and ("." + scope) not in stripped:
                        stats["warnings"].append("unscoped selector prefixed: " + stripped[:80])
                    if re.match(r"^(html|body|:root)\b", stripped):
                        stats["warnings"].append("global selector neutralized by prefixing: " + stripped[:80])
                    stats["prefixed"] += 1
                    new_parts.append(lead_ws + prefix + " " + stripped)
            out.append(",".join(new_parts))
            out.append(body)
            i = end
    return "".join(out)


def neutralizer_block(prefix, scope, nl):
    s = (prefix + " ." + scope) if scope else prefix
    lines = [
        MARKER,
        s + " :is(h1,h2,h3,h4){border-top:0;padding-top:0}",
        s + " li{padding-left:0}",
        s + " li::before{content:none}",
    ]
    return nl.join(lines) + nl


def process_fragment(html, prefix, scope, stats):
    nl = "\r\n" if "\r\n" in html else "\n"
    first = [True]

    def repl(m):
        css = transform_css(m.group(2), prefix, scope, stats)
        if first[0]:
            first[0] = False
            if MARKER not in css:
                css = nl + neutralizer_block(prefix, scope, nl) + css
                stats["neutralizers_added"] = True
        return m.group(1) + css + m.group(3)

    out, count = STYLE_RE.subn(repl, html)
    stats["style_blocks"] = count
    if count == 0:
        stats["warnings"].append("no <style> block found - nothing transformed")
    return out


def new_stats():
    return {
        "prefixed": 0,
        "already_prefixed": 0,
        "skipped_at_rules": 0,
        "style_blocks": 0,
        "neutralizers_added": False,
        "warnings": [],
    }


def selftest():
    P = ".article-body"
    failures = []
    total = [0]

    def check(label, cond):
        total[0] += 1
        if cond:
            print("PASS " + label)
        else:
            failures.append(label)
            print("FAIL " + label)

    # ---- #166(b): a literal <script> in a CSS comment must not eat the page ----
    poisoned = ('<html><head><style>/* the comparison page strips <script>s */\n'
                '.opt-a .card{color:red}</style></head>\n'
                '<body><section class="opt-a">REAL CONTENT</section>\n'
                '<script>observer()</script></body></html>')
    o, n = strip_scripts(poisoned)
    check("166b real <script> block still stripped", "observer()" not in o and n == 1)
    check("166b page BODY survives a <script> literal in a CSS comment",
          "REAL CONTENT" in o)
    check("166b CSS survives a <script> literal in a CSS comment",
          ".opt-a .card{color:red}" in o)
    check("166b the CSS comment itself is left verbatim",
          "/* the comparison page strips <script>s */" in o)
    o2, n2 = strip_scripts(o)
    check("166b strip is idempotent on the poisoned page", o2 == o and n2 == 0)
    o, n = strip_scripts('<!-- strips <script> blocks -->\n<p>KEEP</p><script>x()</script>')
    check("166b HTML-comment carrier does not eat the page",
          "KEEP" in o and "x()" not in o and n == 1)

    # ---- #166(a): reveal-base neutralization, BOTH directions ----
    def neu(css):
        st = {"reveal_hidden_base_removed": 0, "reveal_offset_removed": 0}
        return _neutralize_css(css, st), st

    # removes-bad: a paired JS-resolved reveal base is neutralized
    o, st = neu(".opt-a .card{opacity:0;transform:translateY(12px);transition:opacity .4s}"
                ".opt-a .card.is-visible{opacity:1;transform:none}")
    check("166a paired opacity:0 reveal base removed",
          "opacity:0" not in o.replace(" ", "") and st["reveal_hidden_base_removed"] == 1)
    check("166a paired translate offset removed too",
          "translateY" not in o and st["reveal_offset_removed"] == 1)
    check("166a the revealing rule itself is untouched",
          ".opt-a .card.is-visible{opacity:1;transform:none}" in o)
    check("166a unrelated declarations survive", "transition:opacity .4s" in o)

    o, st = neu(".opt-a .row{visibility:hidden}.opt-a .row[data-seen]{visibility:visible}")
    check("166a paired visibility:hidden base removed (attr state token)",
          "visibility:hidden" not in o.replace(" ", "") and st["reveal_hidden_base_removed"] == 1)

    o, st = neu(".opt-a.is-ready .card{opacity:1}.opt-a .card{opacity:0}")
    check("166a state token on an ANCESTOR still pairs",
          st["reveal_hidden_base_removed"] == 1)

    # keeps-good: an UNPAIRED hidden declaration is legitimate and must survive
    o, st = neu(".opt-a .tip{opacity:0}.opt-a .tip:hover{color:red}")
    check("166a unpaired opacity:0 (hover affordance) is NOT touched",
          "opacity:0" in o.replace(" ", "") and st["reveal_hidden_base_removed"] == 0)
    o, st = neu(".opt-a .deco::after{opacity:0;content:''}")
    check("166a lone decorative opacity:0 is NOT touched",
          "opacity:0" in o.replace(" ", "") and st["reveal_hidden_base_removed"] == 0)
    o, st = neu(".opt-a .sr-only{visibility:hidden}")
    check("166a lone visibility:hidden is NOT touched",
          "visibility:hidden" in o.replace(" ", "") and st["reveal_hidden_base_removed"] == 0)
    o, st = neu(".opt-a .card{color:red}")
    check("166a css with no reveal pattern is unchanged",
          o == ".opt-a .card{color:red}" and st["reveal_hidden_base_removed"] == 0)

    # nested at-rule + idempotence
    o, st = neu("@media (min-width:600px){.opt-a .c{opacity:0}.opt-a .c.is-in{opacity:1}}")
    check("166a reveal base inside @media is neutralized", st["reveal_hidden_base_removed"] == 1)
    o2, st2 = neu(o)
    check("166a neutralization is idempotent", o2 == o and st2["reveal_hidden_base_removed"] == 0)

    # end-to-end through neutralize_reveal_base (only inside <style>)
    st3 = {"reveal_hidden_base_removed": 0, "reveal_offset_removed": 0}
    h = neutralize_reveal_base(
        '<style>.opt-a .c{opacity:0}.opt-a .c.is-in{opacity:1}</style>'
        '<section><p>opacity:0</p></section>', st3)
    check("166a only <style> content is rewritten, body text left alone",
          st3["reveal_hidden_base_removed"] == 1 and "<p>opacity:0</p>" in h)

    # 1. basic prefix
    s = new_stats()
    out = transform_css(".opt-a .x{color:red}", P, "opt-a", s)
    check("basic-prefix", out == ".article-body .opt-a .x{color:red}" and s["prefixed"] == 1)

    # 2. selector list + :is() comma safety
    s = new_stats()
    out = transform_css(".opt-a .x,.opt-a :is(.y,.z){color:red}", P, "opt-a", s)
    check("list-and-is", out == ".article-body .opt-a .x,.article-body .opt-a :is(.y,.z){color:red}")

    # 3. @media recursion
    s = new_stats()
    out = transform_css("@media(max-width:720px){.opt-a .x{color:red}}", P, "opt-a", s)
    check("media-recurse", out == "@media(max-width:720px){.article-body .opt-a .x{color:red}}")

    # 4. @keyframes verbatim
    s = new_stats()
    src = "@keyframes spin{0%{transform:none}100%{transform:rotate(1turn)}}"
    out = transform_css(src, P, "opt-a", s)
    check("keyframes-verbatim", out == src and s["skipped_at_rules"] == 1)

    # 5. @font-face verbatim
    s = new_stats()
    src = "@font-face{font-family:X;src:url(x.woff2)}"
    out = transform_css(src, P, "opt-a", s)
    check("font-face-verbatim", out == src and s["skipped_at_rules"] == 1)

    # 6. idempotency
    s = new_stats()
    once = transform_css(".opt-a .x{color:red}", P, "opt-a", s)
    s2 = new_stats()
    twice = transform_css(once, P, "opt-a", s2)
    check("idempotent", twice == once and s2["prefixed"] == 0 and s2["already_prefixed"] == 1)

    # 7. content:"}" brace trap
    s = new_stats()
    out = transform_css('.opt-a .x::after{content:"}"}.opt-a .y{color:red}', P, "opt-a", s)
    check("string-brace-trap", out == '.article-body .opt-a .x::after{content:"}"}.article-body .opt-a .y{color:red}')

    # 8. root selector prefixed too (0,1,0 -> 0,2,0)
    s = new_stats()
    out = transform_css(".opt-a{display:block}", P, "opt-a", s)
    check("root-selector", out == ".article-body .opt-a{display:block}")

    # 9. unscoped selector warned but prefixed
    s = new_stats()
    out = transform_css(".rogue{color:red}", P, "opt-a", s)
    check("unscoped-warn", out == ".article-body .rogue{color:red}" and any("unscoped" in w for w in s["warnings"]))

    # 10. fragment: style transformed, HTML + script untouched, neutralizers prepended
    frag = '<style>.opt-a .x{color:red}</style>\n<section class="opt-a"><p>hi</p></section>\n<script>let x=1;</script>'
    s = new_stats()
    out = process_fragment(frag, P, "opt-a", s)
    check("fragment-html-untouched", '<section class="opt-a"><p>hi</p></section>' in out and "<script>let x=1;</script>" in out)
    check("fragment-neutralizers", MARKER in out and ".article-body .opt-a li::before{content:none}" in out and s["neutralizers_added"])
    check("fragment-css-prefixed", ".article-body .opt-a .x{color:red}" in out)

    # 11. fragment idempotency (marker guard: one neutralizer block after two runs)
    s2 = new_stats()
    out2 = process_fragment(out, P, "opt-a", s2)
    check("fragment-idempotent", out2 == out and out2.count(MARKER) == 1 and not s2["neutralizers_added"])

    # 12. comments preserved, whitespace preserved
    s = new_stats()
    out = transform_css("/* note */\n.opt-a .x{color:red}\n", P, "opt-a", s)
    check("comments-preserved", out == "/* note */\n.article-body .opt-a .x{color:red}\n")

    # 13. strip-scripts: removes all script blocks, leaves style + markup, counts
    page = '<style>.x{color:red}</style>\n<section><p>hi</p></section>\n<script>\nlet a=1;\n</script>\n<div>keep</div>\n<script src="x.js"></script>\n'
    out, n = strip_scripts(page)
    check("strip-scripts", n == 2 and "<script" not in out and "<style>.x{color:red}</style>" in out and "<div>keep</div>" in out)
    out2, n2 = strip_scripts(out)
    check("strip-scripts-idempotent", n2 == 0 and out2 == out)

    print("selftest: %d/%d passed" % (total[0] - len(failures), total[0]))
    return 0 if not failures else 1


def _measure():
    """section-options-measure.py beside this file: it owns the project-config reader and the port wraps."""
    here = os.path.dirname(os.path.abspath(__file__))
    spec = importlib.util.spec_from_file_location("section_options_measure", os.path.join(here, "section-options-measure.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def main():
    ap = argparse.ArgumentParser(description="Ancestor-prefix a section-options fragment's CSS (#161).")
    ap.add_argument("fragment", nargs="?", help="fragment .html file to transform in place")
    ap.add_argument("--scope", default="", help="option scope class, e.g. opt-a (leading dot ok)")
    ap.add_argument("--prefix", default="", help="ancestor class to prefix (default: the project's in_article.prefix)")
    ap.add_argument("--dry-run", action="store_true", help="report only; do not write")
    ap.add_argument("--strip-scripts", action="store_true", help="remove ALL <script> blocks from the file instead of transforming CSS (comparison-page scrub); also neutralizes JS-resolved reveal base states (#166a)")
    ap.add_argument("--no-neutralize-reveal", action="store_true", help="debug only: keep JS-resolved reveal base states during --strip-scripts (leaves content invisible)")
    ap.add_argument("--port-wrap", default="", help="with --strip-scripts: show each option at its port width (one of the project's port_wraps; the shared rule is inlined when the page does not load the wrap's sheet)")
    ap.add_argument("--docroot", default="", help="with --port-wrap: where the wrap's sheet is read from (default: the project's site.docroot)")
    ap.add_argument("--root", default="", help="the project root (default: the git top level of the working directory)")
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args()

    if args.selftest:
        sys.exit(selftest())

    if not args.fragment:
        ap.error("fragment path required (or --selftest)")
    if args.port_wrap and not args.strip_scripts:
        ap.error("--port-wrap is part of the comparison-page scrub: pass it with --strip-scripts")

    if args.strip_scripts:
        try:
            with open(args.fragment, "r", encoding="utf-8", newline="") as f:
                html = f.read()
        except OSError as e:
            print(json.dumps({"error": str(e)}, ensure_ascii=True))
            sys.exit(2)
        out, n = strip_scripts(html)
        # #166(a): once the scripts are gone, any JS-resolved reveal base state can
        # never resolve -- so neutralizing it is part of the SAME scrub, not an option
        # the caller has to remember. Escape hatch kept for debugging only.
        rstats = {"reveal_hidden_base_removed": 0, "reveal_offset_removed": 0}
        if not args.no_neutralize_reveal:
            out = neutralize_reveal_base(out, rstats)
        pstats = None
        if args.port_wrap:
            try:
                measure_mod = _measure()
                site = measure_mod.load_site(args.root or None)
                out, pstats = measure_mod.apply_port_wrap(out, args.port_wrap, args.docroot or site.docroot,
                                                          site.port_wraps)
            except (OSError, ValueError, ImportError) as e:  # sitetools.ConfigError is a ValueError
                print(json.dumps({"file": args.fragment, "error": "port wrap not applied, nothing written: %s" % e},
                                 ensure_ascii=True))
                sys.exit(2)
        if not args.dry_run and out != html:
            with open(args.fragment, "w", encoding="utf-8", newline="") as f:
                f.write(out)
        summary = {"file": args.fragment, "scripts_stripped": n, "dry_run": bool(args.dry_run)}
        summary.update(rstats)
        if pstats is not None:
            summary.update({"port_wrap": pstats["name"], "port_wrap_hosts": pstats["hosts"],
                            "port_wrap_classed": pstats["classed"], "port_wrap_rule": pstats["rule"]})
        print(json.dumps(summary, ensure_ascii=True))
        sys.exit(0)

    scope = args.scope.lstrip(".")
    prefix = args.prefix
    if not prefix:
        try:
            site = _measure().load_site(args.root or None)
        except (OSError, ValueError, ImportError) as e:
            print(json.dumps({"file": args.fragment, "error": "no --prefix given and the project's config could not "
                              "be read: %s" % e}, ensure_ascii=True))
            sys.exit(2)
        if not site.in_article:
            print(json.dumps({"file": args.fragment, "error": "no --prefix given and the project's site-tools.json has "
                              "no section-options in_article block (the prefix is that site's markup)"},
                             ensure_ascii=True))
            sys.exit(2)
        prefix = site.in_article["prefix"]
    prefix = prefix if prefix.startswith(".") else "." + prefix

    try:
        with open(args.fragment, "r", encoding="utf-8", newline="") as f:
            html = f.read()
    except OSError as e:
        print(json.dumps({"error": str(e)}, ensure_ascii=True))
        sys.exit(2)

    stats = new_stats()
    out = process_fragment(html, prefix, scope, stats)

    if not args.dry_run and out != html:
        with open(args.fragment, "w", encoding="utf-8", newline="") as f:
            f.write(out)

    summary = {"file": args.fragment, "prefix": prefix, "scope": scope, "dry_run": bool(args.dry_run)}
    summary.update(stats)
    print(json.dumps(summary, ensure_ascii=True))
    sys.exit(0)


if __name__ == "__main__":
    main()
