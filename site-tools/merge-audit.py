#!/usr/bin/env python
"""merge-audit.py -- before copies of a tool are merged: what can each copy do, which copy's
version of each feature did the merge keep, and did it keep everything?

The user, 2026-11-01: "make sure that we don't lose anything by merging them... more
mature/developed tools are taken into account instead of just making them all be the same
version without seeing which is more capable." Commit counts say how often a copy was touched,
not what it can do. This tool reads each copy's named FEATURES and a fingerprint of each one's
implementation:

  Python   CLI flags and subcommands (registered with add_argument/add_parser, or compared
           against: `a == "--x"`, `"--x" in argv`), selftest case labels (a case()/check()/ok()/
           expect() call, or the first string of each row of a case table inside a selftest or
           test function), public functions by qualified name (Class.method), module-level
           UPPERCASE settings
  JS       functions, the args keys a workflow reads (a.x / args.x), meta phase titles, agent
           labels, test() names -- comments stripped first
  Markdown headings, numbered steps (first eight words), bold-led bullets
  shell    functions, the scripts it invokes, --flags
  A docstring or comment that merely MENTIONS a name is not the feature.

  python merge-audit.py inventory LABEL=FILE LABEL=FILE [...]
      Per copy, counts by kind; every feature ONLY that copy has; features some copies lack;
      and DIVERGENT features (the same name implemented differently): the "which is more capable"
      reading, done before deciding what the merged version is built from.
  python merge-audit.py compare --merged FILE [--ledger LEDGER.json] LABEL=FILE [...]
      Fails while the ledger leaves anything unaccounted. The ledger maps "kind:name" to:
        "kept as <kind>:<name>"   renamed: the target must exist in the merged file (checked)
        "kept as <where>"         moved elsewhere (free text: listed, not checked)
        "dropped: <reason>"       lost on purpose: the user sees this list before deletion
        "chose <LABEL>: <reason>" for a DIVERGENT feature: whose version the merge kept; the
                                  merged implementation must equal that copy's (checked)
        "merged: <reason>"        for a DIVERGENT feature combined from several copies
      An absent feature needs kept/dropped; a divergent one needs chose/merged.
  python merge-audit.py --selftest

Exit 0 ok (compare: everything accounted for), 1 unaccounted / mismatched / stale ledger entry
or selftest failure, 2 invalid (a file that does not parse, a copy with no features, a bad
ledger), 64 usage.

Limits, stated: matching is by NAME, and a fingerprint only says two implementations differ, not
which is better. A feature can keep its name and implementation fingerprint while a constant it
reads weakens, and behaviour with no name is invisible. The capability read and each project's
own selftests and batteries carry those.
"""
import argparse
import ast
import copy
import hashlib
import json
import os
import re
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from sitetools import meta_object  # noqa: E402  (one copy, shared with site-tools-line.py)

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

EXIT_OK, EXIT_FAIL, EXIT_INVALID, EXIT_USAGE = 0, 1, 2, 64
CASE_FUNCS = {"case", "check", "ok", "expect", "t", "test", "arm", "pin", "assert_case", "check_case"}
FLAG = re.compile(r"^--?[A-Za-z][\w-]*$")
DISPOSITION = re.compile(r"^(kept as \S.*|dropped: \S.*|chose [^:\s]+: \S.*|merged: \S.*)$", re.S)
KEPT_AS_FEATURE = re.compile(r"^kept as ([a-z-]+):(.+)$", re.S)
CHOSE = re.compile(r"^chose ([^:\s]+): ", re.S)


class Invalid(Exception):
    pass


def _norm(s):
    return re.sub(r"\s+", " ", s).strip()


def _first_words(s, n=8):
    words = re.sub(r"[`*_]", "", s).split()
    return " ".join(words[:n]).lower()


def _fp(text):
    return hashlib.sha1(text.encode("utf-8")).hexdigest()[:12]


# ------------------------------------------------------------------ Python
def _impl(node):
    """Fingerprint of a definition's implementation, its docstring left out."""
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
        node = copy.deepcopy(node)
        body = node.body
        if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant) \
                and isinstance(body[0].value.value, str):
            node.body = body[1:] or [ast.Pass()]
    return _fp(ast.dump(node, annotate_fields=False, include_attributes=False))


def _flag_consts(node):
    if isinstance(node, ast.Constant) and isinstance(node.value, str) and FLAG.match(node.value):
        yield node.value
    elif isinstance(node, (ast.Tuple, ast.List, ast.Set)):
        for e in node.elts:
            yield from _flag_consts(e)


def features_python(text, path):
    try:
        tree = ast.parse(text)
    except SyntaxError as exc:
        raise Invalid("%s does not parse as Python: %s" % (path, exc))
    out = {}
    selftest_funcs = []

    def visit(node, prefix):
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                q = prefix + child.name
                if not child.name.startswith("_"):
                    out[("function", q)] = _impl(child)
                if "selftest" in child.name or child.name.startswith("test"):
                    selftest_funcs.append(child)
                visit(child, q + ".")
            elif isinstance(child, ast.ClassDef):
                visit(child, prefix + child.name + ".")
            else:
                visit(child, prefix)

    visit(tree, "")
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            fn = node.func
            name = fn.attr if isinstance(fn, ast.Attribute) else fn.id if isinstance(fn, ast.Name) else ""
            strs = [a.value for a in node.args if isinstance(a, ast.Constant) and isinstance(a.value, str)]
            if name == "add_argument":
                for s in strs:
                    if FLAG.match(s):
                        out[("flag", s)] = None
                if strs and not strs[0].startswith("-"):
                    out[("argument", strs[0])] = None
            elif name == "add_parser" and strs:
                out[("subcommand", strs[0])] = None
            elif name in CASE_FUNCS:
                labels = [s for s in strs if len(s) >= 8]
                if labels:
                    out[("case", _norm(labels[0]))] = None
        elif isinstance(node, ast.Compare):
            for side in [node.left] + list(node.comparators):
                for s in _flag_consts(side):
                    if s.startswith("--"):
                        out[("flag", s)] = None
    for fn in selftest_funcs:  # case tables: the first string of each row of a literal table
        for node in ast.walk(fn):
            if isinstance(node, (ast.List, ast.Tuple)) and len(node.elts) >= 1:
                for row in node.elts:
                    if isinstance(row, (ast.Tuple, ast.List)) and row.elts \
                            and isinstance(row.elts[0], ast.Constant) and isinstance(row.elts[0].value, str) \
                            and len(row.elts[0].value) >= 8:
                        out[("case", _norm(row.elts[0].value))] = None
    for node in tree.body:
        if isinstance(node, (ast.Assign, ast.AnnAssign)) and node.value is not None:
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            for tgt in targets:
                if isinstance(tgt, ast.Name) and tgt.id.isupper() and len(tgt.id) > 1:
                    out[("setting", tgt.id)] = _impl(node.value)
    if selftest_funcs and not any(k == "case" for k, _ in out):
        out[("unassessed", "a selftest/test function with no recognized case labels")] = None
    return out


# ------------------------------------------------------------------ JS
def strip_js_comments(text):
    """Remove // and /* */ comments, leaving strings intact. A ' or " string cannot span a line,
    so an unclosed one (a quote inside a regex literal) is treated as an ordinary character."""
    out, i, n = [], 0, len(text)
    while i < n:
        c = text[i]
        if c in "'\"`":
            j = i + 1
            while j < n and text[j] != c and not (c != "`" and text[j] == "\n"):
                j += 2 if text[j] == "\\" else 1
            if j < n and text[j] == c:
                out.append(text[i:j + 1])
                i = j + 1
                continue
            out.append(c)
            i += 1
        elif text.startswith("//", i):
            j = text.find("\n", i)
            i = n if j < 0 else j
        elif text.startswith("/*", i):
            j = text.find("*/", i + 2)
            i = n if j < 0 else j + 2
        else:
            out.append(c)
            i += 1
    return "".join(out)


def _js_body(text, start):
    """Fingerprint of the brace-delimited body starting at the first '{' after `start` (or of
    the rest of the line for an expression-bodied arrow)."""
    brace = text.find("{", start)
    eol = text.find("\n", start)
    if brace < 0 or (0 <= eol < brace and "=>" in text[start:eol]):
        return _fp(_norm(text[start:eol if eol >= 0 else len(text)]))
    depth, i = 0, brace
    while i < len(text):
        c = text[i]
        if c in "'\"`":
            j = i + 1
            while j < len(text) and text[j] != c and not (c != "`" and text[j] == "\n"):
                j += 2 if text[j] == "\\" else 1
            i = j + 1
            continue
        if c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                return _fp(_norm(text[brace:i + 1]))
        i += 1
    return _fp(_norm(text[brace:]))


def features_js(text, path):
    text = strip_js_comments(text)
    out = {}
    for m in re.finditer(r"\bfunction\s+([A-Za-z_$][\w$]*)\s*\(", text):
        out[("function", m.group(1))] = _js_body(text, m.end())
    for m in re.finditer(r"\b(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=\s*(?:async\s*)?(?:function\b|\([^)]*\)\s*=>|[A-Za-z_$][\w$]*\s*=>)", text):
        out[("function", m.group(1))] = _js_body(text, m.end())
    for m in re.finditer(r"\b(?:a|args)\.([A-Za-z_]\w*)", text):
        out[("arg", m.group(1))] = None
    meta = meta_object(text)
    if meta:
        for m in re.finditer(r"""\btitle\s*:\s*['"]([^'"]+)['"]""", meta):
            out[("phase", _norm(m.group(1)))] = None
    for m in re.finditer(r"""\blabel\s*:\s*['"`]([^'"`$]+)""", text):
        out[("agent-label", _norm(m.group(1)))] = None
    for m in re.finditer(r"""\b(?:test|it)\(\s*['"`]([^'"`]{8,})['"`]""", text):
        out[("case", _norm(m.group(1)))] = None
    return out


# ------------------------------------------------------------------ Markdown, shell
def features_md(text, path):
    out = {}
    body = re.sub(r"^---\n.*?\n---\n", "", text, count=1, flags=re.S)
    in_fence = False
    for line in body.splitlines():
        if line.lstrip().startswith("```"):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        m = re.match(r"^#{1,6}\s+(.+?)\s*#*\s*$", line)
        if m:
            out[("heading", _norm(m.group(1)).lower())] = None
            continue
        m = re.match(r"^\s*\d+[.)]\s+(.+)", line)
        if m:
            out[("step", _first_words(m.group(1)))] = None
            continue
        m = re.match(r"^\s*[-*]\s+\*\*(.+?)\*\*", line)
        if m:
            out[("bullet", _norm(m.group(1)).lower())] = None
    return out


def features_sh(text, path):
    out = {}
    code = "\n".join(l for l in text.splitlines() if not l.lstrip().startswith("#"))
    for m in re.finditer(r"^\s*(?:function\s+)?([A-Za-z_]\w*)\s*\(\)\s*\{", code, re.M):
        out[("function", m.group(1))] = None
    for m in re.finditer(r"\b((?:scripts|\.claude/hooks)/[\w./-]+\.(?:py|js|mjs|sh))\b", code):
        out[("invokes", m.group(1))] = None
    for m in re.finditer(r"(?<![\w-])(--[a-z][a-z0-9-]+)\b", code):
        out[("flag", m.group(1))] = None
    return out


def kind_of(path, text):
    ext = os.path.splitext(path)[1].lower()
    if ext == ".py":
        return "python"
    if ext in (".js", ".mjs", ".cjs"):
        return "js"
    if ext in (".md", ".markdown"):
        return "md"
    first = text.splitlines()[0] if text else ""
    if ext == ".sh" or (first.startswith("#!") and re.search(r"\b(ba|z|da)?sh\b", first)):
        return "sh"
    raise Invalid("%s: no feature reader for this file type" % path)


READERS = {"python": features_python, "js": features_js, "md": features_md, "sh": features_sh}


def features(path):
    """{(kind, name): implementation fingerprint or None} for one copy."""
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            text = fh.read()
    except OSError as exc:
        raise Invalid("%s: %s" % (path, exc))
    feats = READERS[kind_of(path, text)](text, path)
    if not [k for k in feats if k[0] != "unassessed"]:
        raise Invalid("%s: no features found (an empty or unreadable copy is not a comparison)" % path)
    return feats


def parse_copies(specs):
    copies = []
    for s in specs:
        if "=" not in s:
            raise Invalid("copy %r must be LABEL=FILE" % s)
        label, path = s.split("=", 1)
        if not label or any(label == c[0] for c in copies):
            raise Invalid("copy label %r is empty or repeated" % label)
        copies.append((label, path, features(path)))
    if not copies:
        raise Invalid("no copies given")
    return copies


def fmt(feat):
    return "%s:%s" % feat


def _unassessed(copies):
    for label, path, f in copies:
        if ("unassessed", "a selftest/test function with no recognized case labels") in f:
            print("UNASSESSED: %s (%s) has a selftest or test function but no case label this reader "
                  "recognizes: its tests are not in this comparison; read them by hand" % (label, path))


def divergent(copies):
    """{feat: {label: fingerprint}} for names two or more copies implement differently."""
    impls = {}
    for label, _, f in copies:
        for feat, fp in f.items():
            if fp is not None:
                impls.setdefault(feat, {})[label] = fp
    return {feat: by for feat, by in impls.items() if len(set(by.values())) > 1}


def inventory(copies):
    print("CAPABILITY INVENTORY (%d copies)" % len(copies))
    keys = [set(k for k in f if k[0] != "unassessed") for _, _, f in copies]
    kinds = sorted({k for ks in keys for k, _ in ks})
    for (label, path, f), ks in zip(copies, keys):
        c = {}
        for k, _ in ks:
            c[k] = c.get(k, 0) + 1
        print("  %-10s %4d features  %s   %s" % (label, len(ks),
              " · ".join("%s %d" % (k, c.get(k, 0)) for k in kinds), path))
    allf = set.union(*keys)
    print("  in every copy: %d of %d distinct features" % (len(set.intersection(*keys)), len(allf)))
    _unassessed(copies)
    for (label, _, _), ks in zip(copies, keys):
        others = set.union(set(), *(k2 for (l2, _, _), k2 in zip(copies, keys) if l2 != label))
        only = sorted(ks - others)
        print("\nONLY IN %s (%d):" % (label, len(only)))
        for feat in only:
            print("  " + fmt(feat))
    if len(copies) > 2:
        for (label, _, _), ks in zip(copies, keys):
            missing = sorted(feat for feat in allf - ks if sum(feat in k2 for k2 in keys) >= 2)
            print("\nMISSING FROM %s BUT IN 2+ OTHERS (%d):" % (label, len(missing)))
            for feat in missing:
                print("  " + fmt(feat))
    div = divergent(copies)
    print("\nDIVERGENT: the same name implemented differently (%d) -- decide whose version is stronger:" % len(div))
    for feat in sorted(div):
        groups = {}
        for label, fp in div[feat].items():
            groups.setdefault(fp, []).append(label)
        print("  %s  %s" % (fmt(feat), " | ".join("+".join(sorted(g)) for g in groups.values())))
    return EXIT_OK


def load_ledger(path):
    if not path:
        return {}
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError) as exc:
        raise Invalid("ledger %s: %s" % (path, exc))
    if not isinstance(data, dict):
        raise Invalid("ledger %s: must be an object of \"kind:name\": disposition" % path)
    for key, val in data.items():
        if not isinstance(val, str) or not DISPOSITION.match(val.strip()):
            raise Invalid("ledger %s: %r needs a disposition starting \"kept as\", \"dropped:\", "
                          "\"chose <LABEL>:\" or \"merged:\" (got %r)" % (path, key, val))
    return data


def compare(merged_path, copies, ledger):
    merged = features(merged_path)
    labels = {l for l, _, _ in copies}
    owners = {}
    for label, _, f in copies:
        for feat in f:
            if feat[0] != "unassessed":
                owners.setdefault(feat, []).append(label)
    absent = sorted(feat for feat in owners if feat not in merged)
    div = {feat: by for feat, by in divergent(copies).items() if feat in merged}
    problems, kept, dropped, chosen = [], [], [], []
    for feat in absent:
        d = ledger.get(fmt(feat))
        if d is None:
            problems.append("UNACCOUNTED %s  [%s]  in an old copy, not in the merged version"
                            % (fmt(feat), ", ".join(owners[feat])))
        elif d.startswith("dropped:"):
            dropped.append((feat, d))
        elif d.startswith("kept as"):
            m = KEPT_AS_FEATURE.match(d)
            if m and (m.group(1), m.group(2).strip()) not in merged:
                problems.append("KEPT-AS TARGET MISSING %s -> %s:%s is not in the merged version"
                                % (fmt(feat), m.group(1), m.group(2).strip()))
            else:
                kept.append((feat, d, bool(m)))
        else:
            problems.append("WRONG DISPOSITION %s  an absent feature needs \"kept as\" or \"dropped:\" (got %r)"
                            % (fmt(feat), d))
    for feat in sorted(div):
        by = div[feat]
        same_as = sorted(l for l, fp in by.items() if fp == merged[feat])
        d = ledger.get(fmt(feat))
        versions = "; ".join("%s=%s" % (l, by[l]) for l in sorted(by))
        if d is None:
            problems.append("DIVERGENT, NO CHOICE RECORDED %s  (%s; merged %s)"
                            % (fmt(feat), versions, ("= " + "+".join(same_as)) if same_as else "is its own"))
            continue
        m = CHOSE.match(d)
        if m:
            if m.group(1) not in labels:
                problems.append("CHOICE NAMES NO COPY %s  chose %r; copies are %s"
                                % (fmt(feat), m.group(1), ", ".join(sorted(labels))))
            elif m.group(1) not in same_as:
                problems.append("CHOICE DOES NOT MATCH THE MERGED CODE %s  ledger chose %s, merged equals %s"
                                % (fmt(feat), m.group(1), "+".join(same_as) or "no copy"))
            else:
                chosen.append((feat, d))
        elif d.startswith("merged:"):
            chosen.append((feat, d))
        else:
            problems.append("WRONG DISPOSITION %s  a divergent feature needs \"chose <LABEL>:\" or \"merged:\" (got %r)"
                            % (fmt(feat), d))
    known = {fmt(f) for f in absent} | {fmt(f) for f in div}
    for key in sorted(k for k in ledger if k not in known):
        problems.append("STALE LEDGER ENTRY %s  matches no absent or divergent feature" % key)
    new = sorted(k for k in merged if k not in owners and k[0] != "unassessed")
    print("MERGE AUDIT: %s against %s" % (merged_path, ", ".join(sorted(labels))))
    print("  old features %d · absent from merged %d (kept elsewhere %d, dropped %d) · divergent %d "
          "(choices recorded %d) · new in merged %d · PROBLEMS %d"
          % (len(owners), len(absent), len(kept), len(dropped), len(div), len(chosen), len(new), len(problems)))
    _unassessed(copies)
    if chosen:
        print("\nCHOICES (whose version of each divergent feature the merge kept):")
        for feat, d in chosen:
            print("  %s  %s" % (fmt(feat), d))
    if kept:
        print("\nKEPT ELSEWHERE:")
        for feat, d, checked in kept:
            print("  %s  %s%s" % (fmt(feat), d, "" if checked else "  (free text: not checked)"))
    if dropped:
        print("\nDROPPED (show the user before deleting the old copies):")
        for feat, d in dropped:
            print("  %s  [%s]  %s" % (fmt(feat), ", ".join(owners[feat]), d))
    if problems:
        print("\nPROBLEMS:")
        for p in problems:
            print("  " + p)
    return EXIT_FAIL if problems else EXIT_OK


def selftest():
    fails = []

    def case(cond, label):
        print("  %s %s" % ("PASS" if cond else "FAIL", label))
        if not cond:
            fails.append(label)

    tmp = tempfile.mkdtemp(prefix="merge-audit-selftest-")
    try:
        def write(name, text):
            p = os.path.join(tmp, name)
            with open(p, "w", encoding="utf-8") as fh:
                fh.write(text)
            return p

        def audit(merged, olds, ledger=None):
            return compare(merged, parse_copies(["%s=%s" % (chr(65 + i), p) for i, p in enumerate(olds)]),
                           ledger or {})

        a = write("a.py", "import argparse\nLIMIT = 3\ndef scan():\n    pass\n"
                          "def _helper():\n    pass\n"
                          "ap = argparse.ArgumentParser()\nap.add_argument('--strict')\n"
                          "case('refuses a single-quoted href', 1, 1)\n")
        b = write("b.py", "import argparse\nLIMIT = 3\nWIDTH = 390\ndef scan():\n    pass\n"
                          "def measure():\n    pass\n"
                          "ap = argparse.ArgumentParser()\nap.add_argument('--strict')\n"
                          "ap.add_argument('--webkit')\ncheck(True, 'catches a page that scrolls sideways')\n")
        fa = features(a)
        case(("flag", "--strict") in fa and ("setting", "LIMIT") in fa and ("function", "scan") in fa
             and ("case", "refuses a single-quoted href") in fa, "python: flags, settings, functions, case labels")
        case(("function", "_helper") not in fa, "python: private helpers are not features")
        merged_ok = write("m_ok.py", open(b, encoding="utf-8").read() + "case('refuses a single-quoted href', 1, 1)\n")
        merged_bad = write("m_bad.py", open(a, encoding="utf-8").read())
        case(audit(merged_ok, [a, b]) == EXIT_OK, "accepts-good: a merged version holding the union")
        case(audit(merged_bad, [a, b]) == EXIT_FAIL, "rejects-bad: B's --webkit, WIDTH, measure and its case are lost silently")
        led = {"flag:--webkit": "kept as the engine option in the config",
               "setting:WIDTH": "dropped: widths come from site-tools.json",
               "function:measure": "kept as function:scan",
               "case:catches a page that scrolls sideways": "kept as a battery case"}
        case(audit(merged_bad, [a, b], led) == EXIT_OK, "accepts-good: every absence dispositioned")
        case(audit(merged_bad, [a, b], {**led, "flag:--gone": "dropped: x"}) == EXIT_FAIL,
             "rejects-bad: a ledger entry that matches no absence (stale or misspelt)")
        case(audit(merged_bad, [a, b], {**led, "function:measure": "kept as function:measure_page"}) == EXIT_FAIL,
             "rejects-bad: 'kept as <kind>:<name>' whose target is not in the merged version")
        bad_ledger = write("bad-ledger.json", json.dumps({"flag:--webkit": "removed"}))
        try:
            load_ledger(bad_ledger)
            case(False, "refuses: a disposition without a known form")
        except Invalid:
            case(True, "refuses: a disposition without a known form")

        # Codex 20261101-151450-fa8509 P1: a mention is not the feature.
        js_old = write("f.js", "function measureFocus() { return 42; }\n")
        js_cmt = write("f2.js", "// function measureFocus() { return 42; }\nfunction other() { return 1; }\n")
        case(audit(js_cmt, [js_old]) == EXIT_FAIL, "rejects-bad: a JS function surviving only in a comment is absent")
        py_reg = write("r.py", "import argparse\nap = argparse.ArgumentParser()\nap.add_argument('--webkit')\ndef main():\n    pass\n")
        py_doc = write("r2.py", '"""--webkit"""\ndef main():\n    pass\n')
        case(audit(py_doc, [py_reg]) == EXIT_FAIL, "rejects-bad: a flag surviving only in a docstring is absent")
        py_cmp = write("r3.py", "import sys\ndef main():\n    if '--webkit' in sys.argv:\n        pass\n")
        case(("flag", "--webkit") in features(py_cmp), "python: a flag compared against argv is a flag")
        # P2: qualified names. Identical bodies, so only the qualified name can tell them apart
        # (with different bodies the divergence check would catch it too, and hide this one).
        ga = write("g1.py", "class URLGate:\n    def check(self):\n        return 'checked'\n")
        gb = write("g2.py", "class FocusGate:\n    def check(self):\n        return 'checked'\n")
        case(audit(ga, [ga, gb]) == EXIT_FAIL, "rejects-bad: losing FocusGate.check is not hidden by URLGate.check")
        # P2: a case table inside a selftest.
        tab = write("t.py", "def selftest():\n    cases = [\n        ('refuses single quoted broken href', '<a>'),\n    ]\n"
                            "    for label, html in cases:\n        check(scan(html), label)\n")
        tab_gone = write("t2.py", "def selftest():\n    pass\n")
        case(("case", "refuses single quoted broken href") in features(tab), "python: a case-table row is a case")
        case(audit(tab_gone, [tab]) == EXIT_FAIL, "rejects-bad: a case table emptied out")
        case(("unassessed", "a selftest/test function with no recognized case labels") in features(tab_gone),
             "a selftest with no recognizable case is flagged UNASSESSED")
        # P1: whose version of a same-named feature the merge kept.
        sa = write("sa.py", "def scan():\n    return 1\n")
        sb = write("sb.py", "def scan():\n    return 2\n")
        case(audit(sb, [sa, sb]) == EXIT_FAIL, "rejects-bad: a divergent feature with no recorded choice")
        case(audit(sb, [sa, sb], {"function:scan": "chose B: B's scanner has the WebKit pass"}) == EXIT_OK,
             "accepts-good: the choice recorded and matching the merged code")
        case(audit(sb, [sa, sb], {"function:scan": "chose A: A is stronger"}) == EXIT_FAIL,
             "rejects-bad: a recorded choice the merged code does not match")
        case(audit(sb, [sa, sb], {"function:scan": "chose Z: none"}) == EXIT_FAIL,
             "rejects-bad: a choice naming no copy")
        case(audit(sb, [sa, sb], {"function:scan": "dropped: no"}) == EXIT_FAIL,
             "rejects-bad: a divergent feature given an absent-feature disposition")
        jsa = write("ja.js", "function build() { return 1 }\n")
        jsb = write("jb.js", "function build() {\n  // reworded comment\n  return 1\n}\n")
        case(divergent(parse_copies(["A=" + jsa, "B=" + jsb])) == {},
             "accepts-good: whitespace and comments alone are not a divergence")

        js = write("w.js", "export const meta = {\n  name: 'x',\n  phases: [{ title: 'Design' }, { title: 'Verify' }],\n}\n"
                           "const OUT = a.outDir\nfunction assemble() {}\nconst run = async (o) => o\n"
                           "agent(p, { label: 'verify:a11y' })\n")
        case({("phase", "Design"), ("arg", "outDir"), ("function", "assemble"), ("function", "run"),
              ("agent-label", "verify:a11y")} <= set(features(js)), "js: phases, args, functions, agent labels")
        case(strip_js_comments("x = /['\"]/.test(s) // c\ny = 1") == "x = /['\"]/.test(s) \ny = 1",
             "js: a quote inside a regex literal does not swallow the rest of the file")
        md = write("s.md", "---\nname: x\n---\n# Ship check\n## Phase 1\n1. Run the fast battery now please\n"
                           "- **Preview link** first\n```\n# not a heading\n```\n")
        fm = set(features(md))
        case({("heading", "ship check"), ("heading", "phase 1"), ("step", "run the fast battery now please"),
              ("bullet", "preview link")} <= fm and ("heading", "not a heading") not in fm,
             "markdown: headings, steps, bold bullets; fenced code skipped")
        sh = write("pre-commit.sh", "#!/usr/bin/env bash\nrun_gate() { :; }\npython scripts/check-x.py --strict\n# --old-flag\n")
        fs = set(features(sh))
        case({("function", "run_gate"), ("invokes", "scripts/check-x.py"), ("flag", "--strict")} <= fs
             and ("flag", "--old-flag") not in fs, "shell: functions, invoked scripts, flags; comments skipped")
        for name, text, label in (("e.py", "\n", "invalid: a copy with no features"),
                                  ("x.py", "def (:\n", "invalid: a copy that does not parse")):
            try:
                features(write(name, text))
                case(False, label)
            except Invalid:
                case(True, label)
        try:
            parse_copies(["A=" + a, "A=" + b])
            case(False, "invalid: a repeated copy label")
        except Invalid:
            case(True, "invalid: a repeated copy label")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print("merge-audit selftest: %d failure(s)" % len(fails))
    return EXIT_FAIL if fails else EXIT_OK


def main(argv=None):
    ap = argparse.ArgumentParser(description="Compare copies of a tool by feature before merging them.")
    ap.add_argument("--selftest", action="store_true")
    sub = ap.add_subparsers(dest="cmd")
    p = sub.add_parser("inventory")
    p.add_argument("copies", nargs="+", metavar="LABEL=FILE")
    p = sub.add_parser("compare")
    p.add_argument("--merged", required=True)
    p.add_argument("--ledger")
    p.add_argument("copies", nargs="+", metavar="LABEL=FILE")
    a = ap.parse_args(argv)
    if a.selftest:
        return selftest()
    try:
        if a.cmd == "inventory":
            return inventory(parse_copies(a.copies))
        if a.cmd == "compare":
            return compare(a.merged, parse_copies(a.copies), load_ledger(a.ledger))
    except Invalid as exc:
        print("INVALID: %s" % exc)
        return EXIT_INVALID
    ap.print_usage()
    return EXIT_USAGE


if __name__ == "__main__":
    sys.exit(main())
