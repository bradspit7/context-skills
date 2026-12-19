#!/usr/bin/env python
"""test-section-options-measure-mutations.py - prove section-options-measure.py's selftest can FAIL.

Ported from one website project's scripts/test-section-options-measure-mutations.py, with one mutant per check
folded in from two other projects' October option rounds (stability, axe, painted pixels, focus, WebKit, scripts, locked
content, phone-number wrap) and per project-config refusal.

Why (2026-10-18, "section-options measures where Request a Callback lands on a phone"): the measure
script renders a fragment in its own headless browser and reports where the first visible Request a Callback
and call links land inside the option's section, the smallest visible text and any sideways scroll. Each
mutant below re-introduces one way that measurement could lie, and only the matching selftest case may FAIL:

  - the link scan counts hidden duplicates (display:none / visibility:hidden / opacity:0)
  - the offset is taken from the page top instead of the section top
  - a missing link reads 0 (on the phone limit, a pass) instead of -1
  - the size scan counts 1px screen-reader text, or SVG text scaled by its viewBox
  - the sideways-scroll reading is dropped
  - a fragment without the scope class still "measures"
  - the reference's preload links are taken as stylesheets
  - (2026-10-18, #415(e)) the callback is the highest match again, so a service page's Verify button
    (first, same href) is read as Request a Callback; each step of the word rule dropped on its own
  - (#415(e)) the port host or its inlined .fullspan-wrap rule dropped, the rule read too wide or through a comment, a
    sheet without the rule measured anyway, and the comparison-page edit (harden-fragment-css.py --port-wrap runs
    apply_port_wrap) reaching comments and scripts or not idempotent
  - (Codex's review of 8e262310) a data-class or an unquoted class taken for the real class attribute; a commented-out,
    disabled, print-only or other-folder redesign.css link read as loaded; a linked sheet trusted to carry the rule;
    an icon link's hidden SVG <title> read before its aria-label
  - (a section with no id, named by its exact text) the locked-content check by text reads a CRLF on
    either side as a different text, takes a text found 0 or 2 times, reads 0 locked items as a pass, lets a wrong
    digest through or the text beat the id; the words tier drops paragraphs or stops ignoring whitespace

SO_MUTANTS="name|name" runs only the rows whose name holds one of the |-separated substrings (it prints
"selected K of N rows" and its result line says FILTERED, which the slow tier refuses); unset, every row runs.

The real script is never written: section-options-measure.py and what it imports (sitebrowser.py,
harden-fragment-css.py, sitetools.py, roster.json) are copied into a private folder with sitetools.private_tree()
(never inside the installed ~/.claude/site-tools/), the COPY is mutated, and the copy's own --selftest runs. A mutant is KILLED only if the selftest exits non-zero, every expected case prints FAIL, and no OTHER
case fails. Every anchor must occur exactly once. An unmutated copy must pass first, and again last.

Run: python site-tools/tests/test-section-options-measure-mutations.py      exit 0 = every mutant killed
"""
import concurrent.futures
import os
import subprocess
import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

HERE = os.path.dirname(os.path.abspath(__file__))
SITE_DIR = os.path.dirname(HERE)
sys.path.insert(0, SITE_DIR)
import sitetools  # noqa: E402
TARGET = "section-options-measure.py"
COPY = (TARGET, "sitebrowser.py", "harden-fragment-css.py", "sitetools.py", "roster.json")
WORKERS = int(os.environ.get("SO_MUTATION_WORKERS", "4"))

FAR = ["far fixture at 390: callback", "far fixture at 1280: callback"]
FAR_DUP = ["far fixture at 390: the hidden", "far fixture at 1280: the hidden"]
# 2026-10-18 (#415(e)): Request a Callback by its words, and the port width.
CBW = "callback by its words: "
CB_VERIFY_FIRST, CB_OTHER_ABOVE, CB_NOT_VERIFY = CBW + "a Verify button first", CBW + "another same-href", CBW + "with no callback words"
CB_ONLY, CB_ALL_VERIFY, CB_ARIA = CBW + "one matching link", CBW + "when every link", CBW + "an icon-only"
PW_RULES, PW_WIDE, PW_LINKED = "port wrap: the rules naming", "port wrap: at 1280 the section", "port wrap: a page that loads redesign.css itself"
PW_NORULE = "port wrap: a sheet with no .fullspan-wrap rule"
PAGE_CLASS, PAGE_AGAIN, PAGE_LINKED = ("port wrap on the comparison page: the class goes on", "port wrap on the comparison page: a second run",
                                       "port wrap on the comparison page: a page that loads redesign.css")
# Codex's review of 8e262310: the real class attribute, a sheet that is really loaded, and an icon link's label.
REF_INACTIVE, LOADS_EXACT = "reference stylesheets: a link in a comment", "loads_sheet: only the docroot's own"
PAGE_ATTR, PAGE_INACTIVE = "port wrap on the comparison page: the real class attribute", "port wrap on the comparison page: a commented-out"
PW_LINKED_NORULE, CB_HIDDEN = "port wrap: a LINKED redesign.css without the rule", CBW + "an icon link's aria-label beats"

MUTANTS = [
    ("link scan counts hidden duplicates",
     b"      if (!shown(el)) continue;\n      const y = el.getBoundingClientRect().top + window.scrollY - top;\n",
     b"      const y = el.getBoundingClientRect().top + window.scrollY - top;\n",
     FAR + FAR_DUP),
    ("offset taken from the page top, not the section top",
     b"const y = el.getBoundingClientRect().top + window.scrollY - top;",
     b"const y = el.getBoundingClientRect().top + window.scrollY;",
     FAR + ["near fixture: callback", "near fixture: the call link"]),
    ("a missing link reads 0 instead of -1",
     b"const px = (l) => (l ? Math.round(l.y) : -1);",
     b"const px = (l) => (l ? Math.round(l.y) : 0);",
     ["missing fixture", CB_ALL_VERIFY]),
    # #415(e): the callback is told from the Verify button by its words.
    ("the callback is the highest visible match again, its words ignored (the measured RED: Verify read as the callback)",
     b"const cbPick = pickCallback(cb.links);",
     b"const cbPick = { pick: topOf(cb.links), rule: 'position' };",
     [CB_VERIFY_FIRST, CB_OTHER_ABOVE, CB_NOT_VERIFY, CB_ONLY, CB_ALL_VERIFY, CB_ARIA, CB_HIDDEN]),
    ("a link whose words say callback is not preferred",
     b"    if (said.length) return { pick: topOf(said), rule: 'callback-words' };\n",
     b"",
     [CB_VERIFY_FIRST, CB_OTHER_ABOVE, CB_ARIA, CB_HIDDEN]),
    ("a Verify label is not set aside",
     b"const rest = links.filter((l) => !VERIFY_WORDS.test(l.text));",
     b"const rest = links;",
     [CB_NOT_VERIFY, CB_ALL_VERIFY]),
    ("a lone link is dropped unless its words say callback (the old behaviour lost)",
     b"    if (links.length <= 1) return { pick: links[0] || null, rule: links.length ? 'only-match' : 'none' };\n",
     b"",
     [CB_ONLY]),
    ("all-Verify links still yield a callback",
     b"    return { pick: null, rule: 'all-verify' };",
     b"    return { pick: topOf(links), rule: 'all-verify' };",
     [CB_ALL_VERIFY]),
    ("an icon-only link's aria-label is not read",
     b"    return (shownText || (el.getAttribute('aria-label') || '').trim()\n",
     b"    return (shownText\n",
     [CB_ARIA, CB_HIDDEN]),
    ("the hidden text inside an icon link is read before its aria-label (an SVG <title> stands in for the label)",
     b"const shownText = (el.innerText || '').replace",
     b"const shownText = (el.innerText || el.textContent || '').replace",
     [CB_HIDDEN]),
    # #415(e): the port width.
    ("the port host leaves out fullspan-wrap (the middle column again)",
     b'["div.%s.%s" % (spec["host"], spec["add"]), "div." + spec["main"]]',
     b'["div.%s" % spec["host"], "div." + spec["main"]]',
     [PW_WIDE, PW_LINKED]),
    ("the shared rule is not inlined for a page that loads only styles.css (the measured RED)",
     b"    port_style = '\\n<style id=\"%s\">%s</style>' % (PORT_STYLE_ID, port_css) if port_css else \"\"\n",
     b"    port_style = \"\"\n",
     [PW_WIDE]),
    ("every rule of the sheet is taken, not only the ones naming the class",
     b"        elif tok.search(prelude):\n",
     b"        else:\n",
     # a sheet with only .fullspan-wrapper now "has" a rule, so the missing-rule refusal never fires
     [PW_RULES, PAGE_CLASS, PW_NORULE, PW_LINKED_NORULE]),
    ("a brace inside a comment ends a prelude",
     b"            if css.startswith(\"/*\", j):\n                k = css.find(\"*/\", j + 2)\n                j = n if k < 0 else k + 2\n                continue\n",
     b"",
     # the inlined copy then opens an unclosed comment that swallows the real rule: 648 px again
     [PW_RULES, PW_WIDE]),
    ("a class named only in a comment selects the rule after it",
     b"        prelude = re.sub(r\"/\\*.*?\\*/\", \" \", css[i:j], flags=re.S).strip()\n",
     b"        prelude = css[i:j].strip()\n",
     # the .unrelated rule after the comment reaches the comparison page's inlined copy too
     [PW_RULES, PAGE_CLASS]),
    ("a sheet with no rule renders the narrow column and calls it the port",
     b"    if not rules:\n        raise ValueError",
     b"    if False:\n        raise ValueError",
     [PW_NORULE, PW_LINKED_NORULE]),
    ("a page that links redesign.css is never seen to (the rule copied anyway)",
     b"    return any(local_path(h) == sheet for h in css_hrefs)",
     b"    return False",
     [PW_LINKED, PAGE_LINKED, LOADS_EXACT]),
    # Codex's review of 8e262310, finding 2: a link that loads nothing on a screen was read as the sheet.
    ("a redesign.css in another folder counts as the docroot's own (its rule never inlined)",
     b"    return any(local_path(h) == sheet for h in css_hrefs)",
     b"    return any((local_path(h) or \"\").rsplit(\"/\", 1)[-1] == sheet for h in css_hrefs)",
     [LOADS_EXACT, PAGE_INACTIVE]),
    ("a stylesheet link inside a comment or a script is read as loaded",
     b"_PAGE_PROTECTED_RE.sub(\"\", reference_html)",
     b"reference_html",
     [REF_INACTIVE, PAGE_INACTIVE]),
    ("a disabled stylesheet link is read as loaded",
     b"        if re.search(r\"(?<![\\w-])disabled(?![\\w-])\", tag, re.I):\n            continue\n",
     b"",
     [REF_INACTIVE]),
    ("a print-only stylesheet link is read as loaded",
     b"        if re.search(r\"\\b(?:print|speech)\\b\", media, re.I) and not re.search(r\"\\b(?:screen|all)\\b\", media, re.I):\n            continue\n",
     b"",
     [REF_INACTIVE, PAGE_INACTIVE]),
    ("Measure trusts a linked redesign.css to carry the rule",
     b"                port_wrap_css(port_wrap, docroot, site.port_wraps)  # the linked sheet must carry the rule: raises when not\n",
     b"",
     [PW_LINKED_NORULE]),
    ("the page scrub trusts a linked redesign.css to carry the rule",
     b"        port_wrap_css(name, docroot, port_wraps)  # a linked sheet without the rule is the narrow column again: raises\n",
     b"",
     [PW_LINKED_NORULE]),
    # Codex's review of 8e262310, finding 1: the class attribute itself.
    ("the class attribute is matched by name suffix (a data-class is edited and the host called widened)",
     b"        if a.group(1).lower() == \"class\":",
     b"        if a.group(1).lower().endswith(\"class\"):",
     [PAGE_ATTR]),
    ("an unquoted class value is skipped (that host stays narrow)",
     b"            for g in (2, 3, 4):",
     b"            for g in (2, 3):",
     [PAGE_ATTR]),
    ("the comparison-page edit reaches comments and scripts",
     b"    for pm in _PAGE_PROTECTED_RE.finditer(page_html):",
     b"    for pm in []:",
     [PAGE_CLASS, PAGE_AGAIN, PAGE_LINKED]),  # every page-level case then counts the comment and script "hosts"
    ("a host that already has the class gets a second copy",
     b"        if spec[\"add\"] in cm[2].split():\n            return tag\n",
     b"",
     [PAGE_AGAIN]),
    ("the rule is inlined again on a page that already carries it",
     b"re.escape(PORT_STYLE_ID), html, re.I):",
     b"re.escape(PORT_STYLE_ID), html, re.I) and False:",
     [PAGE_AGAIN]),
    ("size scan counts 1px screen-reader text",
     b"    if (!shown(el)) continue;\n    const fs",
     b"    const fs",
     ["small-text fixture"]),
    ("size scan counts SVG text",
     b"if (!el || el.closest('svg')) continue;",
     b"if (!el) continue;",
     ["small-text fixture"]),
    ("sideways-scroll reading dropped",
     b"out.overflowPx = Math.max(0, document.documentElement.scrollWidth - document.documentElement.clientWidth);",
     b"out.overflowPx = 0;",
     # the WebKit pass reads the same MEASURE_JS, so its wide-fixture case goes blind with it
     ["wide fixture", "webkit: the wide fixture"]),
    ("a fragment without the scope class still measures",
     b'                    if not m.get("sectionFound"):\n',
     b'                    if False:\n',
     ["a scope class the fragment lacks"]),
    ("the reference's preload links taken as stylesheets",
     b"""        if not re.search(r\"\"\"\\brel\\s*=\\s*[\"']?[^\"'>]*\\bstylesheet\\b\"\"\", tag, re.I):\n            continue\n""",
     b"",
     ["reference stylesheets"]),
    # Unit 1b: the project config. Another project's values are never a default.
    ("a project with no section-options block is measured with defaults",
     b"    block = cfg[\"tools\"].get(TOOL)\n    if not block:\n",
     b"    block = cfg[\"tools\"].get(TOOL) or {\"css_links\": []}\n    if False:\n",
     ["config: a project with no section-options block"]),
    ("--in-article without the project's in_article block renders without a host",
     b"    if in_article and not site.in_article:\n",
     b"    if False:\n",
     ["config: --in-article in a project with no in_article block"]),
    ("a host chain entry is not checked",
     b"                if not _SEL_RE.match(sel):\n",
     b"                if False:\n",
     ["config: a host chain entry"]),
    # THE CHECKS folded in from two projects' October option rounds.
    ("two renders that disagree are taken as a measurement (the stability control dropped)",
     b"    return [k for k in CORE if first.get(k) != second.get(k)]\n",
     b"    return []\n",
     ["stability:"]),
    ("a dropped locked item is not reported",
     b"for (lab, item), n in sorted(want.items()) if have.get((lab, item), 0) < n]",
     b"for (lab, item), n in sorted(want.items()) if False]",
     ["locked content: an option that dropped"]),
    ("element_by_id takes the first of two elements with one id",
     b"    if f.hits != 1 or f.start is None or f.end is None:\n",
     b"    if f.start is None or f.end is None:\n",
     ["element_by_id: an id that appears twice"]),
    ("a JavaScript syntax error is not reported",
     b"            if r.returncode != 0:\n",
     b"            if False:\n",
     ["scripts: a JavaScript syntax error"]),
    ("a phone number split over two lines is not counted",
     b"    if (tops.size > 1) wrapped++;\n",
     b"    if (false) wrapped++;\n",
     ["phone number wrap:"]),
    ("an element with no focus ring is not listed",
     b"        elif seen[it[\"i\"]] == it[\"look\"]:\n",
     b"        elif False:\n",
     ["focus: an element whose look does not change"]),
    ("an element Tab never reaches is not listed",
     b"            res[\"unreached\"].append(it[\"label\"])\n",
     b"            pass\n",
     ["focus: an element Tab never reaches"]),
    ("an axe copy that failed to load reads as loaded (0 violations)",
     b"s.onerror = () => res(false);",
     b"s.onerror = () => res(true);",
     ["axe: a copy that cannot load"]),
    ("the painted glyph pixel is any pixel, not the one furthest from the background",
     b"    fg = max(glyphs, key=lambda p: sum((p[i] - bg[i]) ** 2 for i in range(3)))\n",
     b"    fg = text.getpixel((0, 0))\n",
     # the gradient case still reads under 2:1 with any pixel (the background against itself), so only the
     # pure painted-pixels cases can tell the furthest glyph pixel from an arbitrary one (pixel (0, 0) is the
     # bordered case's black border, which the border case also rejects)
     ["painted pixels: white glyphs", "painted pixels: a border identical"]),
    ("the glyph pixel is searched over the whole rendered shot, so a border reads as text (Codex 20261101-203844-4bb4ff #2)",
     b"    glyphs = [t for b, t in zip(bare.getdata(), text.getdata()) if b != t]\n",
     b"    glyphs = list(text.getdata())\n",
     # identical shots then still yield a ratio, so the say-why case dies too
     ["painted pixels: a border identical", "painted pixels: two identical shots"]),
    ("a painted target that could not be measured vanishes from the summary (Codex #3)",
     b"            elif \"ratio\" not in p:\n",
     b"            elif False:\n",
     ["summary: a painted target that could not be measured"]),
    ("the WebKit pass checks only one iPhone profile",
     b"        for dev in WEBKIT_DEVICES:\n",
     b"        for dev in WEBKIT_DEVICES[:1]:\n",
     # the near case asserts no overflow on every row, which one row satisfies too; the wide case pins both widths
     ["webkit: the wide fixture"]),
    # ---- the locked-content check by text (a section with no id), the words tier and nothing-to-check ----
    ("locked-text M1: the reference side's CRLF is not normalised",
     b"        n = lf(reference_html).count(text)\n",
     b"        n = reference_html.count(text)\n",
     ["locked by text: a CRLF reference and an LF section text"]),
    ("locked-text M2: the section-text side's CRLF is not normalised",
     b"        text = lf(section_text)\n",
     b"        text = section_text\n",
     ["locked by text: an LF reference and a CRLF section text"]),
    ("locked-text M3: a section text found twice is taken",
     b"        if n != 1:\n",
     b"        if n not in (1, 2):\n",
     ["locked by text: a section text found twice"]),
    ("locked-text M4: a section text found 0 times reads as a verdict",
     b"        if n != 1:\n",
     b"        if n > 1:\n",
     ["locked by text: a section text found 0 times"]),
    ("locked-text M5: today 0 reads as a pass (the nothing-to-check refusal dropped)",
     b"    if not res[\"today\"]:  # a check of nothing reads as a pass: refuse it\n",
     b"    if False:\n",
     ["locked nothing to check: a text section", "locked nothing to check: an id element"]),
    ("locked-text M6: the words tier drops paragraphs",
     b'"p": "paragraph", "li": "list item",',
     b'"li": "list item",',
     # the block-reading case pins every key, so it sees the paragraphs go too; the two hidden-words cases (Codex
     # 20261112-112025-029ba3 #2) pin the whole missing list, and the paragraph moved out of sight is no longer named
     ["locked words: a cut paragraph", "locked words: the blocks read",
      "locked words: words moved under a hidden attribute", "locked words: words moved under an inline display:none"]),
    ("locked-text M7: the words tier stops squashing whitespace",
     rb'    return re.sub(r"\s+", "", unicodedata.normalize("NFC", text).replace("\xa0", " "))' + b"\n",
     rb'    return unicodedata.normalize("NFC", text).replace("\xa0", " ")' + b"\n",
     # every case that compares a re-indented option's words fails (the dropped link and image cases pin the whole
     # missing list); the block-reading case pins the squashed keys
     ["locked by text: a CRLF reference and an LF section text", "locked by text: an LF reference and a CRLF section text",
      "locked words: a cut paragraph", "locked words: a dropped outbound link", "locked words: a dropped image",
      "locked words: the blocks read"]),
    ("locked-text M8: a wrong digest is accepted",
     b"        if digest is not None and fnv1a32(text) != digest.strip().lower():\n",
     b"        if False:\n",
     ["locked digest: a wrong digest"]),
    # Codex 20261112-112025-029ba3 #1 and #2 (fix-forward): both sides counted alike, and hidden words not kept.
    ("locked-text M10: the section side is counted by blocks again (one occurrence satisfies two blocks)",
     b"        w_need = word_counts(section, w_want)\n",
     b"        w_need = dict(w_want)\n",
     ["locked words: two blocks with the same words"]),
    ("locked-text M11: words under a hidden attribute read as visible",
     b' or "hidden" in a or ',
     b" or ",
     ["locked words: words moved under a hidden attribute"]),
    ("locked-text M12: words under an inline display:none read as visible",
     b' or bool(INLINE_HIDDEN_RE.search(a.get("style") or ""))\n',
     b"\n",
     ["locked words: words moved under an inline display:none"]),
    ("locked-text M9: --locked-text-file beats --locked-id",
     b"    if locked_id:\n        res[\"by\"] = \"id\"\n",
     b"    if locked_id and section_text is None:\n        res[\"by\"] = \"id\"\n",
     ["locked precedence: --locked-id beats"]),
]


def selected_rows():
    """SO_MUTANTS, a |-separated list of name substrings, runs only the rows whose name holds one of them (a quick
    re-run of new rows); unset or empty, every row runs exactly as before. A filtered run's result line says FILTERED,
    and the slow tier (the central tooling repo's tests/test-section-options-mutations.py) refuses any output that does."""
    spec = os.environ.get("SO_MUTANTS", "")
    if not spec:
        return MUTANTS, ""
    keys = [k for k in spec.split("|") if k]
    rows = [m for m in MUTANTS if any(k in m[0] for k in keys)]
    print("selected %d of %d rows (SO_MUTANTS=%s)" % (len(rows), len(MUTANTS), spec))
    return rows, " (FILTERED: %d of %d rows)" % (len(rows), len(MUTANTS))


def run_copy(mutate=None):
    with sitetools.private_tree([os.path.join(SITE_DIR, f) for f in COPY]) as sd:
        if mutate:
            path = os.path.join(sd, TARGET)
            with open(path, "rb") as fh:
                src = fh.read()
            old, new = mutate
            src_lf = src.replace(b"\r\n", b"\n")
            n = src_lf.count(old)
            if n != 1:
                raise SystemExit("ANCHOR ERROR: %r occurs %d times in %s (need exactly 1)" % (old[:80], n, TARGET))
            mutant = src_lf.replace(old, new)
            assert mutant != src_lf
            try:
                compile(mutant.decode("utf-8"), path, "exec")
            except SyntaxError as e:
                raise SystemExit("MUTANT DOES NOT PARSE: %r (%s)" % (old[:80], e))
            with open(path, "wb") as fh:
                fh.write(mutant)
        p = subprocess.run([sys.executable, os.path.join(sd, TARGET), "--selftest"], capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=600, cwd=sd)
        fails = [ln.strip()[len("FAIL "):] for ln in p.stdout.splitlines() if ln.strip().startswith("FAIL ")]
        passes = sum(1 for ln in p.stdout.splitlines() if ln.strip().startswith("PASS "))
        return p.returncode, fails, passes, p.stdout + p.stderr


def main():
    rows, filtered = selected_rows()
    if not rows:
        print("result: 0/0 mutations killed (discriminating)%s; SO_MUTANTS SELECTED NO ROW" % filtered)
        return 2
    rc, fails, passes, out = run_copy()
    print("baseline (unmutated copy): rc=%d, %d pass / %d fail" % (rc, passes, len(fails)))
    if rc != 0 or fails or passes == 0:
        print(out[-2500:])
        print("result: BASELINE NOT GREEN - no mutant verdict is meaningful")
        return 2
    killed = 0
    # Each mutant runs a full browser selftest (~50 s); they are independent private copies, so four run at once.
    with concurrent.futures.ThreadPoolExecutor(max_workers=WORKERS) as pool:
        results = list(pool.map(lambda m: run_copy((m[1], m[2])), rows))
    for (name, old, new, expect), (rc, fails, passes, out) in zip(rows, results):
        missing = [e for e in expect if not any(f.startswith(e) for f in fails)]
        extra = [f for f in fails if not any(f.startswith(e) for e in expect)]
        if rc != 0 and not missing and not extra:
            killed += 1
            print("  KILLED  %s: %d expected case(s) FAIL, %d others pass" % (name, len(fails), passes))
        else:
            print("  NOT PROVEN  %s: rc=%d; expected-but-passing=%s; unexpected FAIL=%s" % (name, rc, missing, extra))
            if rc != 0 and not fails:
                print(out[-1500:])
    rc, fails, passes, out = run_copy()
    print("closing baseline (unmutated copy): rc=%d, %d pass / %d fail" % (rc, passes, len(fails)))
    closing_ok = rc == 0 and not fails and passes > 0
    print("result: %d/%d mutations killed (discriminating)%s%s" % (killed, len(rows), filtered,
                                                                     "" if closing_ok else "; CLOSING BASELINE NOT GREEN"))
    return 0 if killed == len(rows) and closing_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
