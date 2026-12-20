#!/usr/bin/env python
"""section-options-portsim.py -- drop section-options option fragments into the real page the way a port would,
render the result, and report what the port does to the page; plus a class-clash report per fragment.

Shared website tool, installed at ~/.claude/site-tools/. Moved from one website project's
scripts/section-options-portsim.py. The project's values come from its site-tools.json (tools["section-options"]): the docroot, the
sitewide stylesheets the clash report reads (css_links), the port wraps (port_wraps), the in-article prefix
(in_article), the callback link (cta) and the reveal states the harness forces (reveal). A project with no such
block is refused (exit 2); no other project's markup is assumed. The examples below are one site's runs.

Why (portsim): every section-options port re-built this by hand. One run used an uncommitted scratch
portsim.py, and another port described the same hand-built step. Separately, one run's option C used
class="ql-caption", a class public/styles.css already styles sitewide; no workflow check caught it (the theme
reviewer did at port, and it was renamed ql-caption-card).

PORT MECHANICS (arguments, because they vary per port; read off a real port):
  --reference PAGE      the UNPORTED page, as a file: a docroot page, a sandbox copy such as
                        sandbox/page-pillar/reference-preport.html, or a `git show <sha>:<path>` extract.
                        It is served from the docroot at --serve-as (default: its own docroot path when it lives
                        under the docroot, else /__portsim__/<file name>), so root-relative links resolve.
  --replace SEL         the element(s) the fragment replaces. Every match is removed, and the fragment goes where
                        the first match (document order) was. A selector list or a `~` range spans several blocks:
                        one port replaced '.rail-grid-main > .article-body > *' (both opening H2 blocks).
  --remove SEL          element(s) deleted outright: the side card, 'aside.rail-grid-aside'. Repeatable.
  --add-class SEL=CLASS add CLASS to every match. Repeatable. --port-wrap NAME is the project's port wrap NAME as
                        an --add-class (for example .rail-grid-wrap=fullspan-wrap, the shared redesign.css hook that
                        gives the main column the removed card's place). When the reference does not load the wrap's
                        sheet (one site's service pages load only styles.css), that shared rule is read from the docroot's
                        copy and put in the composed pages' head, as the port must carry it (section-options-measure.py's
                        port_wrap_css; port.portWrap says which).
  Every selector is resolved on the pristine reference BEFORE any edit, and each must match at least one element:
  one that matches nothing is exit 2, because the run would measure the unported page and call it the port.

How the page is built: the reference is loaded once with JavaScript OFF, the edits are made with the browser's own
parser and selector engine, and the document is serialised; that composed page is then loaded normally (the page's
own scripts run, as on the live site). The fragment goes in the way section-options-measure.py prepares it (its
<script> blocks stripped, reveal base states neutralised, the in-article prefix applied in memory with
--in-article; idempotent on a hardened file). Both the composed pages and the reference baseline get the same two
harness edits: every element matching one of the project's `reveal` selectors gets that entry's class (for example
every .reveal is marked .revealed and every .u-reveal .is-in, the state a reader sees once it scrolls into view) and CSS
transitions and smooth scrolling are off, so nothing animates under the measurement.

MEASUREMENTS, per width (default 390x844, 1024x900, 1280x900), for each composed page and for the reference:
  h2s          every <h2> in --main (default main): id, text, y (px from the PAGE top), screens (y / viewport
               height), inSection, visible
  callback     the Request a Callback link among the VISIBLE matches of --callback-selector (default
               the project's cta.callback_selector) inside the option's section (on the reference: inside the elements
               the port replaces or removes), picked by its words (section-options-measure.py's CALLBACK_JS: a
               service page's Verify button comes first with the same href), with `rule` and `links` (every visible
               match by its words, y and px into the section)
  tel          the highest visible a[href^="tel:"] there
               Both carry y, screens, px into the section and link text; -1 / null when none is visible
  sectionWidthPx  the option section's rendered width
  targets      each --target LABEL=SELECTOR: the highest visible match anywhere in the page (one port reported the
               "legal answer")
  mainWords    the words of --main's rendered text (innerText, split on whitespace), with the change against the
               reference at the same width (absolute and %)
  longestRun   the longest run of back-to-back <p> siblings, in words, for the whole of --main and for the section
               alone, with the H2 it sits under
  minFontPx    the smallest computed font size of visible text in the section (and in --main), SVG text skipped
  duplicateIds every id that appears more than once in the page, and which of them the reference does not have
  overflowPx   how far the page scrolls sideways
Controls (exit 2, never a verdict): the browser's innerWidth equals the requested width and the empty host page does
not scroll sideways (section-options-measure.py's viewport_control), the reference and --main exist, every port
selector matches, and the option's scope element (.opt-<key>) is in the composed page.

CLASS CLASH (no browser; --clash-only runs only this): every class token in the fragment's markup that one of
the project's sitewide stylesheets (its css_links, read from the docroot; for example styles.css and redesign.css) also
styles, in two lists. `collisions` = classes the fragment's OWN
<style> styles AND a sitewide stylesheet styles too: the fragment thinks it owns the class but inherits the sitewide
rules for every property it does not override (the ql-caption case). `reused` = classes the markup uses that only the
sitewide CSS styles: a sitewide component used on purpose (informational). Whole class tokens only (.ql-caption never
matches .ql-caption-fig), and a class anywhere in a selector counts (compound, descendant, :is()/:not()). Selectors are
read by a CSS scanner, not a regex over the file: comments, strings and attribute selectors never yield a class,
@media/@supports/@container/@layer are entered, @keyframes/@font-face are skipped, declaration blocks are never read
as selectors. A sitewide stylesheet that cannot be read, or that yields no class at all, is exit 2: an empty
sitewide set would report every fragment clean.

Output: ONE line of JSON on stdout (ASCII); --human adds a readable table on stderr. Exit 0 = measured; 2 = could not
measure (the JSON says why); 1 only with --strict when any option has a non-empty `collisions` and everything was
measured. A clash finding is always in the default output.

Usage:
  python "$HOME/.claude/site-tools/section-options-portsim.py" FRAGMENT [FRAGMENT ...] --reference PAGE --replace SEL
         [--remove SEL]... [--add-class SEL=CLASS]... [--port-wrap NAME] [--key K] [--in-article]
         [--target LABEL=SELECTOR]... [--main SEL] [--widths 390,1024,1280] [--callback-selector SEL]
         [--docroot DIR] [--serve-as /path.html] [--root DIR] [--human] [--strict]
  python "$HOME/.claude/site-tools/section-options-portsim.py" FRAGMENT [...] --clash-only [--docroot DIR] [--root DIR] [--human] [--strict]
  python "$HOME/.claude/site-tools/section-options-portsim.py" --selftest   (runs tests/test-section-options-portsim-mutations.py's cases on this file)
The key defaults to the fragment's file name (opt-<key>.html). --docroot (default the project's site.docroot) is
where the stylesheets and assets are served from and where the sitewide sheets are read for the clash report: point
it at a `git archive <sha> <docroot>` extract to re-run a historical port against the CSS it had. --root names the
project (default: the git top level of the working directory).
"""
import contextlib
import html.parser
import importlib.util
import json
import os
import re
import subprocess
import sys

if hasattr(sys.stdout, "reconfigure"):  # cp1252 consoles crash on non-ASCII output (#244)
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_WIDTHS = (390, 1024, 1280)
DEFAULT_MAIN = "main"
REF_PATH = "__portsim_ref__.html"
TEST_FILE = os.path.join(HERE, "tests", "test-section-options-portsim-mutations.py")


def _measure():
    """section-options-measure.py (beside this file) as a module: its project-config reader, fragment preparation,
    local server, browser launch (sitebrowser: bundled Chromium, else installed Chrome, else Edge), viewport control
    and visibility rule are reused here."""
    spec = importlib.util.spec_from_file_location("section_options_measure", os.path.join(HERE, "section-options-measure.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# ---------------------------------------------------------------- class clash (pure)

RECURSE_AT = ("media", "supports", "container", "layer", "scope", "document", "starting-style")


def strip_comments(css):
    """CSS with every /* comment */ replaced by a space; a comment opener inside a string is left alone."""
    out, i, n = [], 0, len(css)
    while i < n:
        c = css[i]
        if c in "\"'":
            j = i + 1
            while j < n and css[j] != c and css[j] != "\n":
                j += 2 if css[j] == "\\" else 1
            out.append(css[i:j + 1])
            i = j + 1
        elif css.startswith("/*", i):
            j = css.find("*/", i + 2)
            i = n if j < 0 else j + 2
            out.append(" ")
        else:
            out.append(c)
            i += 1
    return "".join(out)


def _skip_string(s, i):
    """s[i] is a quote: the index just past the matching quote (escapes honoured; a newline ends a bad string)."""
    q, j, n = s[i], i + 1, len(s)
    while j < n and s[j] != q and s[j] != "\n":
        j += 2 if s[j] == "\\" else 1
    return j + 1


def _block_end(css, i):
    """css[i] is '{': the index just past its matching '}' (string aware)."""
    depth, n = 0, len(css)
    while i < n:
        c = css[i]
        if c in "\"'":
            i = _skip_string(css, i)
            continue
        if c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                return i + 1
        i += 1
    return n


def style_rules(css):
    """Every style rule's selector prelude, in order: at-rules that hold rules are entered, other at-rules
    (@keyframes, @font-face, @import ...) skipped, and nested rules inside a declaration block are found too.
    `css` must already be comment-free (strip_comments)."""
    out, i, n = [], 0, len(css)
    while i < n:
        while i < n and (css[i].isspace() or css[i] in ";}"):
            i += 1
        if i >= n:
            break
        j = i
        while j < n and css[j] not in "{;}":
            j = _skip_string(css, j) if css[j] in "\"'" else j + 1
        if j >= n:
            break
        if css[j] != "{":  # a block-less at-rule or a stray declaration
            i = j + 1
            continue
        prelude, end = css[i:j].strip(), _block_end(css, j)
        body = css[j + 1:end - 1]
        if prelude.startswith("@"):
            m = re.match(r"@(-[a-z]+-)?([a-z-]+)", prelude, re.I)
            if m and m.group(2).lower() in RECURSE_AT:
                out.extend(style_rules(body))
        else:
            out.append(prelude)
            if "{" in body:  # CSS nesting: rules inside the declaration block
                out.extend(style_rules(body))
        i = end
    return out


def _read_ident(s, i):
    """The CSS identifier starting at s[i] (escapes decoded) and the index past it; ('', i) when none starts here."""
    n, out, j = len(s), [], i
    while j < n:
        c = s[j]
        if c == "\\":
            if j + 1 >= n or s[j + 1] == "\n":
                break
            m = re.match(r"[0-9a-fA-F]{1,6}\s?", s[j + 1:j + 8])
            if m:
                try:
                    out.append(chr(int(m.group(0).strip(), 16)))
                except (ValueError, OverflowError):
                    out.append("�")
                j += 1 + len(m.group(0))
            else:
                out.append(s[j + 1])
                j += 2
            continue
        if c.isalnum() or c in "-_" or ord(c) > 127:
            out.append(c)
            j += 1
            continue
        break
    ident = "".join(out)
    if not ident or ident[0].isdigit() or (ident[0] == "-" and len(ident) > 1 and ident[1].isdigit()) or ident == "-":
        return "", i
    return ident, j


def selector_classes(sel):
    """Every class token in one selector prelude (a selector list is fine): '.a.b > .c:is(.d)' -> a, b, c, d.
    Attribute selectors and strings are skipped whole, and an id or an escaped character never starts a class."""
    out, i, n = [], 0, len(sel)
    while i < n:
        c = sel[i]
        if c in "\"'":
            i = _skip_string(sel, i)
        elif c == "[":
            j = i + 1
            while j < n and sel[j] != "]":
                j = _skip_string(sel, j) if sel[j] in "\"'" else j + 1
            i = j + 1
        elif c == "\\":
            i += 2
        elif c == "#":  # an id: read past it whole, so nothing inside it is mistaken for a class
            ident, j = _read_ident(sel, i + 1)
            i = j if ident else i + 1
        elif c == ".":
            ident, j = _read_ident(sel, i + 1)
            if ident:
                out.append(ident)
                i = j
            else:
                i += 1
        else:
            i += 1
    return out


def css_class_index(css):
    """{class: [selector, ...]} for every class token a stylesheet's selectors name, selectors in source order."""
    index = {}
    for prelude in style_rules(strip_comments(css)):
        for cls in selector_classes(prelude):
            sels = index.setdefault(cls, [])
            if not sels or sels[-1] != prelude:
                sels.append(prelude)
    return index


def styled_by(cls, index):
    """True when `index` (css_class_index) styles exactly this class token."""
    return cls in index


class _FragmentParser(html.parser.HTMLParser):
    """The class tokens of a fragment's markup and the text of its <style> blocks. <style> and <script> bodies are
    raw text to this parser, so a class="..." inside CSS, JS or an HTML comment is never markup."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.classes, self.css, self._in_style = [], [], False

    def handle_starttag(self, tag, attrs):
        for k, v in attrs:
            if k == "class" and v:
                self.classes.extend(v.split())
        if tag == "style":
            self._in_style = True

    def handle_startendtag(self, tag, attrs):
        for k, v in attrs:
            if k == "class" and v:
                self.classes.extend(v.split())

    def handle_endtag(self, tag):
        if tag == "style":
            self._in_style = False

    def handle_data(self, data):
        if self._in_style:
            self.css.append(data)


def fragment_parts(fragment_html):
    """(markup class tokens in first-seen order, the fragment's own CSS text)."""
    p = _FragmentParser()
    p.feed(fragment_html)
    p.close()
    seen, ordered = set(), []
    for c in p.classes:
        if c not in seen:
            seen.add(c)
            ordered.append(c)
    return ordered, "\n".join(p.css)


def class_clash(fragment_html, sitewide):
    """The class-clash report for one fragment. `sitewide` is [(file label, css text)] in order.
    collisions: markup classes the fragment's own <style> styles AND a sitewide sheet styles.
    reused:     markup classes only the sitewide sheets style. Both sorted, with the selectors behind each."""
    markup, own_css = fragment_parts(fragment_html)
    own = css_class_index(own_css)
    sheets = [(label, css_class_index(css)) for label, css in sitewide]
    collisions, reused, detail = [], [], {}
    owned = 0
    for cls in markup:
        hits = [(label, idx.get(cls, [])) for label, idx in sheets if styled_by(cls, idx)]
        mine = own.get(cls, []) if styled_by(cls, own) else []
        if not hits:
            owned += 1 if mine else 0
            continue
        (collisions if mine else reused).append(cls)
        sw = [{"file": label, "selector": s} for label, sels in hits for s in sels]
        detail[cls] = {"fragmentSelectors": mine[:3], "fragmentSelectorCount": len(mine),
                       "sitewideSelectors": sw[:3], "sitewideSelectorCount": len(sw)}
    return {
        "collisions": sorted(collisions),
        "reused": sorted(reused),
        "detail": detail,
        "markupClasses": len(markup),
        "fragmentStyledClasses": len(own),
        "ownedOnly": owned,
        "sitewideClasses": {label: len(idx) for label, idx in sheets},
    }


def sitewide_names(css_links):
    """The docroot-relative names of the project's local stylesheets (its css_links), in order."""
    M = _measure()
    return [M.local_path(h) for h in css_links if M.local_path(h)]


def read_sitewide(docroot, names):
    """[(name, css)] or raises ValueError naming the sheet that is missing or yields no class at all. No names at
    all is refused too: an empty sitewide set would report every fragment clean."""
    if not names:
        raise ValueError("the project's section-options css_links names no local stylesheet to read")
    out = []
    for name in names:
        path = os.path.join(docroot, name)
        try:
            with open(path, encoding="utf-8") as fh:
                css = fh.read()
        except OSError as e:
            raise ValueError("cannot read the sitewide stylesheet %s: %s" % (path, e))
        if not css_class_index(css):
            raise ValueError("the sitewide stylesheet %s yields no class selector at all (parser or file broken)" % path)
        out.append((name, css))
    return out


# ---------------------------------------------------------------- port simulation (browser)

COMPOSE_JS = r"""([frag, replace, remove, addClass, portCss, reveal]) => {
  const out = { errors: [], counts: {} };
  const all = (flag, sel) => {
    try { const m = Array.from(document.querySelectorAll(sel)); if (!m.length) out.errors.push(flag + ' ' + sel + ' matched nothing'); out.counts[flag + ' ' + sel] = m.length; return m; }
    catch (e) { out.errors.push(flag + ' ' + sel + ' is not a valid selector'); return []; }
  };
  // Resolve every selector on the pristine page first, so one edit cannot hide (or create) another's match.
  const rep = [], rem = [], cls = [];
  for (const s of replace) rep.push(...all('--replace', s));
  for (const s of remove) rem.push(...all('--remove', s));
  for (const [s, c] of addClass) cls.push([all('--add-class', s), c]);
  if (out.errors.length) return out;
  const uniq = Array.from(new Set(rep)).sort((a, b) => (a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING) ? -1 : 1);
  if (frag !== null) {
    if (!uniq.length) { out.errors.push('no --replace given: nowhere to put the fragment'); return out; }
    const t = document.createElement('template');
    t.innerHTML = frag;
    uniq[0].parentNode.insertBefore(t.content, uniq[0]);
    for (const el of uniq) el.remove();
    for (const el of rem) el.remove();
    for (const [els, c] of cls) {
      const live = els.filter((el) => el.isConnected);
      if (!live.length) out.errors.push('--add-class ' + c + ': every match was removed by the port');
      for (const el of live) el.classList.add(c);
    }
    // A port-wrap class the page's own stylesheets do not style: its shared rule, as the port will carry it.
    if (portCss) { const ps = document.createElement('style'); ps.id = 'cmp-port-width'; ps.textContent = portCss; document.head.appendChild(ps); }
  }
  // The harness edits, on the composed pages and the reference alike.
  for (const [sel, c] of reveal) for (const el of document.querySelectorAll(sel)) el.classList.add(c);
  const st = document.createElement('style');
  st.id = '__portsim_harness__';
  st.textContent = 'html{scroll-behavior:auto!important}*,*::before,*::after{transition:none!important}';
  document.head.appendChild(st);
  out.html = '<!DOCTYPE html>\n' + document.documentElement.outerHTML;
  return out;
}"""


def page_js(shown_js, callback_js):
    return r"""([key, cbSel, telSel, mainSel, targets, oldSels, cbWords, skipWords]) => {
  const out = { innerWidth: window.innerWidth, innerHeight: window.innerHeight };
  out.overflowPx = Math.max(0, document.documentElement.scrollWidth - document.documentElement.clientWidth);
""" + shown_js + callback_js + r"""  const main = document.querySelector(mainSel);
  out.mainFound = !!main;
  if (!main) return out;
  const sec = key ? document.querySelector('.opt-' + key) : null;
  out.sectionFound = !!sec;
  out.sectionWidthPx = sec ? Math.round(sec.getBoundingClientRect().width) : null;
  let region = [];
  if (key) { if (sec) region = [sec]; }
  else for (const s of oldSels) region.push(...document.querySelectorAll(s));
  region = region.filter((r) => !region.some((o) => o !== r && o.contains(r)));
  const inRegion = (el) => region.some((r) => r === el || r.contains(el));
  const vh = window.innerHeight;
  const Y = (el) => el.getBoundingClientRect().top + window.scrollY;
  const top = region.length ? Math.min(...region.map(Y)) : null;
  const scr = (y) => Math.round(y / vh * 100) / 100;
  const txt = (el) => (el.innerText || el.textContent || '').replace(/\s+/g, ' ').trim().slice(0, 70);
  const highest = (els) => {
    let best = null, n = 0, nv = 0;
    for (const el of els) { n++; if (!shown(el)) continue; nv++; const y = Y(el); if (best === null || y < best.y) best = { y, el }; }
    if (best === null) return { matches: n, visible: nv, y: -1, screens: null, inSectionPx: null, text: '' };
    return { matches: n, visible: nv, y: Math.round(best.y), screens: scr(best.y),
             inSectionPx: top === null ? null : Math.round(best.y - top), text: txt(best.el) };
  };
  // Request a Callback is picked by its words (pickCallback, from section-options-measure.py's CALLBACK_JS): service
  // pages can put a Verify button first with the same href. `links` lists every visible match, Verify included.
  const callbackOf = (els) => {
    const links = [];
    let n = 0;
    for (const el of els) { n++; if (!shown(el)) continue; links.push({ y: Y(el), text: linkText(el) }); }
    links.sort((p, q) => p.y - q.y);
    const inSec = (y) => (top === null ? null : Math.round(y - top));
    const { pick, rule } = pickCallback(links);
    const at = pick === null ? { y: -1, screens: null, inSectionPx: null, text: '' }
      : { y: Math.round(pick.y), screens: scr(pick.y), inSectionPx: inSec(pick.y), text: pick.text };
    return { matches: n, visible: links.length, ...at, rule,
             links: links.map((l) => ({ text: l.text, y: Math.round(l.y), inSectionPx: inSec(l.y) })) };
  };
  const inReg = (sel) => region.flatMap((r) => (r.matches(sel) ? [r] : []).concat(Array.from(r.querySelectorAll(sel))));
  out.regionCount = region.length;
  out.sectionTopPx = top === null ? null : Math.round(top);
  out.callback = callbackOf(inReg(cbSel));
  out.tel = highest(inReg(telSel));
  out.targets = {};
  for (const [label, sel] of targets) {
    let els;
    try { els = document.querySelectorAll(sel); } catch (e) { out.targets[label] = { error: 'not a valid selector: ' + sel }; continue; }
    out.targets[label] = highest(els);
  }
  const h2s = Array.from(main.querySelectorAll('h2'));
  out.h2s = h2s.map((h) => { const y = Y(h); return { id: h.id || '', text: txt(h), y: Math.round(y), screens: scr(y), inSection: inRegion(h), visible: shown(h) }; });
  const words = (s) => (s || '').split(/\s+/).filter(Boolean).length;
  out.mainWords = words(main.innerText);
  out.sectionWords = region.reduce((a, r) => a + words(r.innerText), 0);
  const under = (el) => {
    let h = null;
    for (const x of h2s) if (x.compareDocumentPosition(el) & Node.DOCUMENT_POSITION_FOLLOWING) h = x;
    return h ? (h.id ? '#' + h.id : txt(h)) : '(above the first H2)';
  };
  const longest = (count) => {
    let best = { words: 0, paragraphs: 0, under: '', inSection: false };
    for (const parent of [main, ...main.querySelectorAll('*')]) {
      let cur = 0, n = 0, first = null;
      for (const c of parent.children) {
        if (c.tagName === 'P' && count(c)) {
          if (!n) first = c;
          cur += words(c.innerText); n++;
          if (cur > best.words) best = { words: cur, paragraphs: n, first };
        } else { cur = 0; n = 0; first = null; }
      }
    }
    if (best.first) { best.under = under(best.first); best.inSection = inRegion(best.first); delete best.first; }
    return best;
  };
  out.longestRun = longest(() => true);
  out.longestRunSection = longest(inRegion);
  const minFont = (roots) => {
    let min = 0, sample = '';
    for (const root of roots) {
      const tw = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
      while (tw.nextNode()) {
        const t = tw.currentNode;
        if (!t.nodeValue.trim()) continue;
        const el = t.parentElement;
        if (!el || el.closest('svg, style, script, noscript, template')) continue;
        if (!shown(el)) continue;
        const fs = parseFloat(getComputedStyle(el).fontSize);
        if (!min || fs < min) { min = fs; sample = t.nodeValue.trim().slice(0, 40); }
      }
    }
    return { px: Math.round(min * 10) / 10, sample };
  };
  const ms = minFont(region), mm = minFont([main]);
  out.minFontPx = ms.px; out.minFontSample = ms.sample; out.minFontPxMain = mm.px; out.minFontSampleMain = mm.sample;
  const ids = {};
  for (const el of document.querySelectorAll('[id]')) ids[el.id] = (ids[el.id] || 0) + 1;
  out.duplicateIds = Object.keys(ids).filter((k) => ids[k] > 1).sort();
  return out;
}"""


def key_of(path):
    m = re.match(r"opt-([A-Za-z0-9_-]+)\.html?$", os.path.basename(path))
    return m.group(1) if m else None


def serve_path_for(reference_path, docroot):
    ap = os.path.abspath(reference_path)
    dr = os.path.abspath(docroot)
    if os.path.normcase(ap).startswith(os.path.normcase(dr) + os.sep):
        return "/" + os.path.relpath(ap, dr).replace(os.sep, "/")
    return "/__portsim__/" + os.path.basename(ap)


def _pct(a, b):
    return None if not b else round((a - b) * 100.0 / b, 1)


def simulate(fragments, reference_html, replace, site, remove=(), add_class=(), in_article=False, targets=(),
             main_sel=DEFAULT_MAIN, widths=DEFAULT_WIDTHS, callback_selector=None, docroot=None, serve_as=None):
    """Compose each (key, fragment_html) into the reference and measure. Returns (exit_code, result). `site` is the
    project's Site (section-options-measure.py load_site) or a fixture. Never raises for a measurement problem; a
    control that fails is exit 2 with the reason."""
    M = _measure()
    docroot = docroot or site.docroot
    cb_sel = callback_selector or site.callback_selector
    res = {"ok": False, "error": "", "warnings": [], "widths": list(widths), "callbackSelector": cb_sel,
           "port": {"replace": list(replace), "remove": list(remove), "addClass": ["%s=%s" % x for x in add_class],
                    "inArticle": bool(in_article), "main": main_sel},
           "reference": {}, "options": []}
    if not replace:
        res["error"] = "no --replace: the port needs the element(s) the fragment replaces"
        return 2, res
    if in_article and not site.in_article:
        res["error"] = "--in-article, but the project's site-tools.json has no section-options in_article block"
        return 2, res
    serve_as = serve_as or "/__portsim__/reference.html"
    if not re.match(r"^/[^:\\]*$", serve_as):  # git-bash rewrites a bare /path argument into C:/Program Files/Git/...
        res["error"] = ("--serve-as must be a root-relative URL path such as /services/page.html, got %r "
                        "(from git-bash, prefix the command with MSYS_NO_PATHCONV=1)" % serve_as)
        return 2, res
    css = M.stylesheet_hrefs(reference_html)
    for h in css:
        lp = M.local_path(h)
        if lp is None:
            res["warnings"].append("stylesheet %s is not local; not loaded" % h)
        elif not os.path.isfile(os.path.join(docroot, lp)):
            res["warnings"].append("stylesheet %s not found under the docroot" % h)
    local_css = ["/" + M.local_path(h) for h in css if M.local_path(h) is not None]
    # 2026-10-18 (#415(e)): --fullspan-wrap added the class, but one page loaded only styles.css, so
    # nothing styled it and the option stayed in the 648px middle column at 1280 (the port shipped at 980). A
    # port-wrap class the reference's sheets do not carry gets its shared rule (the project's port_wraps /
    # section-options-measure.py's port_wrap_css, read from the docroot's sheet) in the composed pages' head.
    port_css, res["port"]["portWrap"] = "", {}
    for name, spec in sorted(site.port_wraps.items()):
        if not any(c == spec["add"] for _s, c in add_class):
            continue
        rule_css = ""
        try:  # read even when the reference links the sheet: a linked sheet without the rule is the narrow column again
            rule_css = M.port_wrap_css(name, docroot, site.port_wraps)
        except ValueError as e:
            res["error"] = "--add-class %s: %s" % (spec["add"], e)
            return 2, res
        if M.loads_sheet(local_css, spec["sheet"]):
            res["port"]["portWrap"][name] = "sheet-linked"
            continue
        port_css += rule_css
        res["port"]["portWrap"][name] = "inlined"
    folder = serve_as.rsplit("/", 1)[0]
    prepared = []
    for key, frag_html in fragments:
        try:
            prepared.append((key, M.prepare_fragment(frag_html, key, site.in_article if in_article else None)))
        except Exception as e:  # noqa: BLE001
            prepared.append((key, None))
            res["warnings"].append("opt-%s: could not prepare the fragment: %s" % (key, e))
    rep, rem, cls = list(replace), list(remove), [list(x) for x in add_class]
    old_sels = rep + rem
    srv1, base1 = M.serve({serve_as: reference_html}, docroot)
    srv2 = None
    try:
        with contextlib.redirect_stdout(sys.stderr), M.open_browser("section-options-portsim", headless=True) as (browser, label):
            if browser is None:
                res["error"] = "no browser started (see the INSTRUMENT SUSPECT line)"
                return 2, res
            res["browser"] = "%s %s" % (label, getattr(browser, "version", "?"))
            # Pass 1: compose with JavaScript off. The reference pass (no fragment) resolves every port selector
            # first: one that matches nothing stops the run before any option is measured.
            ctx = browser.new_context(java_script_enabled=False)
            cp = ctx.new_page()
            composed, opt_err = {}, {}

            def compose(frag):
                cp.goto(base1 + serve_as, wait_until="load")
                return cp.evaluate(COMPOSE_JS, [frag, rep, rem, cls, port_css if frag is not None else "",
                                                [list(x) for x in site.reveal]])

            base_out = compose(None)
            res["port"]["matches"] = base_out.get("counts", {})
            if base_out.get("errors"):
                res["error"] = "; ".join(base_out["errors"])
                return 2, res
            composed[REF_PATH] = base_out["html"]
            for key, frag in prepared:
                if frag is None:
                    opt_err[key] = "could not prepare the fragment"
                    continue
                o = compose(frag)
                if o.get("errors"):
                    opt_err[key] = "; ".join(o["errors"])
                    continue
                composed["__portsim_%s__.html" % key] = o["html"]
            ctx.close()
            pages = {folder + "/" + name: page for name, page in composed.items()}
            pages[M.CONTROL_PATH] = M.host_page("", local_css, None)
            srv2, base2 = M.serve(pages, docroot)
            js = page_js(M.SHOWN_JS, M.CALLBACK_JS)
            pg = browser.new_page()

            def measure_page(path, key, w):
                pg.goto(base2 + folder + "/" + path, wait_until="load")
                pg.evaluate("() => document.fonts ? document.fonts.ready.then(() => true) : true")
                pg.wait_for_timeout(150)
                return pg.evaluate(js, [key, cb_sel, M.TEL, main_sel, [list(t) for t in targets], old_sels,
                                        site.callback_words, site.skip_words])

            ref_rows, opt_rows = [], {k: [] for k, _ in prepared}
            for w in widths:
                h = M.HEIGHTS.get(w, 900)
                pg.set_viewport_size({"width": w, "height": h})
                why = M.viewport_control(pg, base2 + M.CONTROL_PATH, w)
                if why:
                    res["error"] = why
                    return 2, res
                r = measure_page(REF_PATH, None, w)
                if r.get("innerWidth") != w:
                    res["error"] = "viewport changed under the measurement (innerWidth %s at %d)" % (r.get("innerWidth"), w)
                    return 2, res
                if not r.get("mainFound"):
                    res["error"] = "the reference has no element matching --main %s" % main_sel
                    return 2, res
                r["width"], r["viewportHeight"] = w, h
                ref_rows.append(r)
                for key, _frag in prepared:
                    name = "__portsim_%s__.html" % key
                    if key in opt_err:
                        continue
                    m = measure_page(name, key, w)
                    if m.get("innerWidth") != w:
                        opt_err[key] = "viewport changed under the measurement (innerWidth %s at %d)" % (m.get("innerWidth"), w)
                        continue
                    if not m.get("mainFound"):
                        opt_err[key] = "the composed page has no element matching --main %s" % main_sel
                        continue
                    if not m.get("sectionFound"):
                        opt_err[key] = "no element with class opt-%s in the composed page" % key
                        continue
                    m["width"], m["viewportHeight"] = w, h
                    m["mainWordsReference"] = r.get("mainWords")
                    m["mainWordsDelta"] = (m.get("mainWords") or 0) - (r.get("mainWords") or 0)
                    m["mainWordsDeltaPct"] = _pct(m.get("mainWords") or 0, r.get("mainWords") or 0)
                    m["newDuplicateIds"] = sorted(set(m.get("duplicateIds") or []) - set(r.get("duplicateIds") or []))
                    opt_rows[key].append(m)
            res["reference"] = {"servedAs": serve_as, "widths": ref_rows}
            for key, _frag in prepared:
                ok = key not in opt_err and len(opt_rows[key]) == len(widths)
                res["options"].append({"key": key, "ok": ok, "error": opt_err.get(key, ""), "widths": opt_rows[key] if ok else []})
    except Exception as e:  # noqa: BLE001 -- a crash is "could not measure" (exit 2), never exit 1 (the --strict finding)
        res["error"] = "the simulation crashed: %s" % (str(e).strip().splitlines() or [type(e).__name__])[0][:300]
        res["options"] = []
        return 2, res
    finally:
        srv1.shutdown()
        if srv2 is not None:
            srv2.shutdown()
    bad = [o["key"] for o in res["options"] if not o["ok"]]
    res["ok"] = not bad
    if bad:
        res["error"] = "could not measure option(s) %s: %s" % (", ".join(bad), "; ".join("%s: %s" % (o["key"], o["error"]) for o in res["options"] if not o["ok"]))
        return 2, res
    return 0, res


# ---------------------------------------------------------------- output

def _s(v):
    return "-" if v is None else ("%.1f" % v if isinstance(v, float) else str(v))


def _scr(t):
    if t and t.get("error"):
        return "invalid selector"
    if not t or t.get("y", -1) < 0:
        return "none visible"
    return "%.1f" % t["screens"]


def human(res, out=sys.stderr):
    p = res.get("port", {})
    w = out.write
    if p:
        w("port simulation: reference %s\n  replaced %s; removed %s; added %s; main %s%s\n" % (
            res.get("referencePath", "?"), ", ".join(p.get("replace", [])) or "-", ", ".join(p.get("remove", [])) or "-",
            ", ".join(p.get("addClass", [])) or "-", p.get("main"), "; in-article" if p.get("inArticle") else ""))
        w("  browser: %s; callback selector %s\n" % (res.get("browser", "?"), res.get("callbackSelector")))
    for x in res.get("warnings", []):
        w("  WARNING %s\n" % x)
    if res.get("error"):
        w("  COULD NOT MEASURE: %s\n" % res["error"])
    opts = [o for o in res.get("options", []) if o.get("ok") and o.get("widths")]
    ref = (res.get("reference") or {}).get("widths") or []
    for i, rr in enumerate(ref):
        cols = ["reference"] + ["opt-%s" % o["key"] for o in opts]
        rows_ = [o["widths"][i] for o in opts]
        w("\nwidth %d (viewport %d)%s\n" % (rr["width"], rr["viewportHeight"], "".join("  %-22s" % c for c in cols)))

        def line(label, ref_v, vals):
            w("  %-34s%-24s%s\n" % (label, ref_v, "".join("%-24s" % v for v in vals)))
        line("main words", "{:,}".format(rr["mainWords"]),
             ["{:,} ({:+.1f}%)".format(m["mainWords"], m["mainWordsDeltaPct"] or 0.0) for m in rows_])
        line("section width (px)", "-", [_s(m.get("sectionWidthPx")) for m in rows_])
        line("Request a Callback (screens)", _scr(rr["callback"]) + " (old)", [_scr(m["callback"]) for m in rows_])
        line("  its link text", (rr["callback"].get("text") or "-")[:22], [(m["callback"].get("text") or "-")[:22] for m in rows_])
        line("  picked by (visible links)", "%s (%s)" % (rr["callback"].get("rule", "-"), rr["callback"].get("visible")),
             ["%s (%s)" % (m["callback"].get("rule", "-"), m["callback"].get("visible")) for m in rows_])
        line("call link (screens)", _scr(rr["tel"]) + " (old)", [_scr(m["tel"]) for m in rows_])
        for label in (rr.get("targets") or {}):
            line("%s (screens)" % label, _scr(rr["targets"][label]), [_scr(m["targets"].get(label)) for m in rows_])
        line("longest p-run, section (words)", _s(rr["longestRunSection"]["words"]) + " (old)", [_s(m["longestRunSection"]["words"]) for m in rows_])
        line("longest p-run, page (words)", "%s %s" % (rr["longestRun"]["words"], rr["longestRun"]["under"]),
             ["%s %s" % (m["longestRun"]["words"], m["longestRun"]["under"]) for m in rows_])
        line("smallest text, section (px)", _s(rr["minFontPx"]), [_s(m["minFontPx"]) for m in rows_])
        line("sideways scroll (px)", _s(rr["overflowPx"]), [_s(m["overflowPx"]) for m in rows_])
        line("duplicate ids (new)", str(len(rr["duplicateIds"])), ["%d (%d new)" % (len(m["duplicateIds"]), len(m["newDuplicateIds"])) for m in rows_])
        for o, m in zip(opts, rows_):
            sec = ["%s %.1f%s" % (h["id"] or h["text"][:24], h["screens"], "" if h["visible"] else " (hidden)") for h in m["h2s"] if h["inSection"]]
            w("  opt-%s section H2s (screens): %s\n" % (o["key"], "; ".join(sec) or "none"))
        ref_by_id = {h["id"]: h for h in rr["h2s"] if h["id"]}
        moved = []
        for h in (rows_[0]["h2s"] if rows_ else []):
            if not h["inSection"] and h["id"] in ref_by_id:
                moved.append("#%s %.1f -> %s" % (h["id"], ref_by_id[h["id"]]["screens"],
                                                 " / ".join("%.1f" % next((x["screens"] for x in m["h2s"] if x["id"] == h["id"]), float("nan")) for m in rows_)))
        if moved:
            w("  H2s outside the section (reference -> options): %s\n" % "; ".join(moved))
    for o in res.get("options", []):
        c = o.get("clash")
        if not c:
            continue
        w("\nclass clash opt-%s (%d markup classes; sitewide %s)\n" % (
            o["key"], c["markupClasses"], ", ".join("%s %d classes" % kv for kv in c["sitewideClasses"].items())))
        for cls in c["collisions"]:
            d = c["detail"][cls]
            w("  COLLISION .%s: fragment %s; sitewide %s%s\n" % (
                cls, " | ".join(x[:70] for x in d["fragmentSelectors"]),
                " | ".join("%s %s" % (s["file"], s["selector"][:70]) for s in d["sitewideSelectors"]),
                "" if d["sitewideSelectorCount"] <= 3 else " (+%d more)" % (d["sitewideSelectorCount"] - 3)))
        w("  reused sitewide (informational): %s\n" % (", ".join(c["reused"]) or "none"))
        if not c["collisions"]:
            w("  collisions: none\n")


# ---------------------------------------------------------------- CLI

def _argv(args):
    multi = ("--replace", "--remove", "--add-class", "--target")
    single = ("--reference", "--key", "--main", "--widths", "--callback-selector", "--docroot", "--serve-as", "--root",
              "--port-wrap")
    flags = ("--in-article", "--human", "--strict", "--clash-only", "--selftest")
    vals, pos, i, bad = {k: [] for k in multi}, [], 0, []
    while i < len(args):
        a = args[i]
        if a in multi or a in single:
            if i + 1 >= len(args):
                bad.append("%s needs a value" % a)
                break
            if a in multi:
                vals[a].append(args[i + 1])
            else:
                vals[a] = args[i + 1]
            i += 2
            continue
        if a in flags:
            vals[a] = True
        elif a.startswith("--"):
            bad.append("unknown argument %s" % a)
        else:
            pos.append(a)
        i += 1
    return vals, pos, bad


def _pairs(items, flag, last=False):
    out = []
    for it in items:
        # --add-class SEL=CLASS splits at the LAST '=' (an attribute selector holds one; a class name never
        # does); --target LABEL=SELECTOR at the FIRST (the selector side may hold one).
        k, sep, v = it.rpartition("=") if last else it.partition("=")
        if not sep or not k.strip() or not v.strip():
            raise ValueError("%s needs LEFT=RIGHT, got %r" % (flag, it))
        out.append((k.strip(), v.strip()))
    return out


def main(argv):
    if "--help" in argv[1:] or "-h" in argv[1:]:
        print(__doc__)
        return 0
    vals, pos, bad = _argv(argv[1:])
    if vals.get("--selftest"):
        return subprocess.run([sys.executable, TEST_FILE, "--cases", os.path.abspath(__file__)]).returncode
    res = {"ok": False, "error": ""}
    if bad or not pos:
        res["error"] = "; ".join(bad) or "usage: section-options-portsim.py FRAGMENT [...] (--reference PAGE --replace SEL | --clash-only)"
        print(json.dumps(res, ensure_ascii=True))
        return 2
    if vals.get("--key") and len(pos) > 1:
        res["error"] = "--key names one fragment; with several, each key comes from its file name (opt-<key>.html)"
        print(json.dumps(res, ensure_ascii=True))
        return 2
    frags = []
    for path in pos:
        key = vals.get("--key") or key_of(path)
        if not key:
            res["error"] = "cannot tell the key of %s (name it opt-<key>.html or pass --key)" % path
            print(json.dumps(res, ensure_ascii=True))
            return 2
        try:
            with open(path, encoding="utf-8") as fh:
                frags.append((key, path, fh.read()))
        except OSError as e:
            res["error"] = "cannot read %s: %s" % (path, e)
            print(json.dumps(res, ensure_ascii=True))
            return 2
    seen = {}
    for key, path, _t in frags:
        if key in seen:
            res["error"] = ("two fragments have the key %r (%s and %s); each needs its own opt-<key>.html name"
                            % (key, seen[key], path))
            print(json.dumps(res, ensure_ascii=True))
            return 2
        seen[key] = path
    # The config is read after the arguments are checked: a refusal that needs no project must not wait on one.
    try:
        site = _measure().load_site(vals.get("--root"))
    except ValueError as e:
        res["error"] = "could not read the project's config: %s" % e
        print(json.dumps(res, ensure_ascii=True))
        return 2
    docroot = vals.get("--docroot") or site.docroot
    try:
        sitewide = read_sitewide(docroot, sitewide_names(site.css_links))
    except ValueError as e:
        res["error"] = "class clash not checked: %s" % e
        print(json.dumps(res, ensure_ascii=True))
        return 2
    clashes = {key: class_clash(text, sitewide) for key, _p, text in frags}
    if vals.get("--clash-only"):
        rc, res = 0, {"ok": True, "error": "", "mode": "clash-only", "docroot": docroot, "options": []}
        for key, path, _t in frags:
            res["options"].append({"key": key, "fragment": path, "ok": True, "clash": clashes[key]})
    else:
        reference = vals.get("--reference")
        if not reference:
            res["error"] = "--reference PAGE is required for the port simulation (or pass --clash-only)"
            print(json.dumps(res, ensure_ascii=True))
            return 2
        try:
            with open(reference, encoding="utf-8") as fh:
                ref_html = fh.read()
            add = _pairs(vals["--add-class"], "--add-class", last=True)
            targets = _pairs(vals["--target"], "--target")
            widths = tuple(int(x) for x in (vals.get("--widths") or ",".join(map(str, DEFAULT_WIDTHS))).split(",") if x.strip())
        except (OSError, ValueError) as e:
            res["error"] = str(e)
            print(json.dumps(res, ensure_ascii=True))
            return 2
        if vals.get("--port-wrap"):
            name = vals["--port-wrap"]
            if name not in site.port_wraps:
                res["error"] = "unknown --port-wrap %r (known: %s)" % (name, ", ".join(sorted(site.port_wraps)) or "none")
                print(json.dumps(res, ensure_ascii=True))
                return 2
            add.append(("." + site.port_wraps[name]["host"], site.port_wraps[name]["add"]))
        rc, res = simulate([(k, t) for k, _p, t in frags], ref_html, vals["--replace"], site, vals["--remove"], add,
                           in_article=bool(vals.get("--in-article")), targets=targets,
                           main_sel=vals.get("--main") or DEFAULT_MAIN, widths=widths,
                           callback_selector=vals.get("--callback-selector"), docroot=docroot,
                           serve_as=vals.get("--serve-as") or serve_path_for(reference, docroot))
        res["referencePath"] = reference
        by_key = {o["key"]: o for o in res.get("options", [])}
        for key, path, _t in frags:
            o = by_key.setdefault(key, {"key": key, "ok": False, "error": res.get("error", ""), "widths": []})
            if o not in res["options"]:
                res["options"].append(o)
            o["fragment"] = path
            o["clash"] = clashes[key]
    for o in res["options"]:
        o["collisions"] = list(o["clash"]["collisions"])
    res["collisions"] = sorted({"opt-%s:%s" % (o["key"], c) for o in res["options"] for c in o["collisions"]})
    print(json.dumps(res, ensure_ascii=True))
    if vals.get("--human"):
        human(res)
    if rc == 0 and vals.get("--strict") and res["collisions"]:
        return 1
    return rc


def entry(argv):
    """main(), with any crash reported as exit 2 (could not measure) and one JSON line: exit 1 is reserved for
    --strict collisions, so a traceback must never be read as a finding."""
    try:
        return main(argv)
    except Exception as e:  # noqa: BLE001
        print(json.dumps({"ok": False, "error": "crashed: %s: %s" % (type(e).__name__, str(e)[:300])}, ensure_ascii=True))
        return 2


if __name__ == "__main__":
    raise SystemExit(entry(sys.argv))
