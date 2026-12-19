#!/usr/bin/env python
"""check-input-font-size.py -- verify every visible text-entry control on a static site computes >= 16px at phone width.

Shared website check built from one website project's 2026-11-14 measure_input_font.py audit script and
sitebrowser.py (beside this file). Read-only: HTML and local assets are served from disk via
request interception on a fake origin (http://site.test/), and every request to any other host is
aborted so nothing leaves this machine.

At phone viewport width (default 390x844, mobile + touch), iOS Safari zooms the page when a focused
text-entry control (<input> other than non-text types, <select>, <textarea>) computes below 16px.

Exclusions are strictly by rendered CSS/geometry, NEVER by field id, name, class, or label:
  - browser-resolved non-text <input> types: hidden, checkbox, radio, submit, button, reset, image, range, file, color
  - unrendered / hidden controls: display:none, computed visibility:hidden/collapse, opacity:0, or
    own rendered box <= 1px wide or tall
  - off-screen honeypots: rendered document box wholly left of x=0, wholly above y=0, or starting at
    or beyond 2x layout viewport width (below-the-fold controls at y >= viewport height ARE kept)
  - 1x1 / zero-area traps clipped by overflow:hidden/clip on the containing block chain

Exit codes:
  0   PASS (every visible text-entry control computes >= min-px, and > 0 controls found unless
      --allow-zero-controls was given)
  1   FAIL (one or more visible text-entry controls compute < min-px)
  2   INSTRUMENT SUSPECT / could not check / NO CONTROLS FOUND (no browser started, invalid or
      missing site-tools.json or docroot, 0 HTML pages, 0 visible controls without
      --allow-zero-controls, viewport width mismatch, or page load error)
  64  CLI usage error
"""
import argparse
import contextlib
import json
import math
import os
import sys
from pathlib import Path
from urllib.parse import quote, unquote, urlparse

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import sitebrowser  # noqa: E402
import sitetools  # noqa: E402

HOST = "site.test"
TAG = "check-input-font-size"
EXIT_OK, EXIT_FINDINGS, EXIT_SUSPECT, EXIT_USAGE = 0, 1, 2, 64

CONTENT_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".htm": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".mjs": "application/javascript; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".svg": "image/svg+xml",
}

MEASURE_JS = r"""
() => {
  const sel = 'input, select, textarea';
  const skipTypes = new Set([
    'hidden', 'checkbox', 'radio', 'submit', 'button', 'reset', 'image', 'range', 'file', 'color'
  ]);
  const viewport = document.compatMode === 'BackCompat' ? document.body : document.documentElement;
  const vw = viewport.clientWidth;
  const sx = window.scrollX || 0;
  const sy = window.scrollY || 0;
  const visible = [];
  let hiddenCount = 0;
  let offscreenCount = 0;

  // An out-of-flow box escapes overflow clips between it and its containing block.
  // Walk from the box being clipped so this also covers a positioned wrapper.
  function clippingParent(box) {
    const position = getComputedStyle(box).position;
    return position === 'absolute' || position === 'fixed' ? box.offsetParent : box.parentElement;
  }

  for (const el of document.querySelectorAll(sel)) {
    // Invalid type attributes (including padded values) render as text.
    const type = el.tagName === 'INPUT' ? el.type : el.tagName.toLowerCase();
    if (el.tagName === 'INPUT' && skipTypes.has(type)) continue;

    const cs = getComputedStyle(el);
    let hiddenByStyle = cs.visibility === 'hidden' || cs.visibility === 'collapse';
    for (let a = el; a; a = a.parentElement) {
      if (a.tagName === 'DETAILS' && !a.hasAttribute('open')) {
        const sum = a.querySelector(':scope > summary');
        if (!sum || !sum.contains(el)) { hiddenByStyle = true; break; }
      }
      const s = getComputedStyle(a);
      if (s.display === 'none' || parseFloat(s.opacity) === 0) {
        hiddenByStyle = true;
        break;
      }
    }
    if (hiddenByStyle) {
      hiddenCount += 1;
      continue;
    }

    const r = el.getBoundingClientRect();
    if (r.width <= 1 || r.height <= 1) {
      hiddenCount += 1;
      continue;
    }

    const docLeft = r.left + sx;
    const docRight = r.right + sx;
    const docBottom = r.bottom + sy;
    const docTop = r.top + sy;
    const offScreen = (docRight <= 0 || docBottom <= 0 || (vw > 0 && docLeft >= vw * 2));
    if (offScreen) {
      offscreenCount += 1;
      continue;
    }

    let visL = r.left, visT = r.top, visR = r.right, visB = r.bottom;
    for (let a = clippingParent(el); a && a !== document.body && a !== document.documentElement; a = clippingParent(a)) {
      const s = getComputedStyle(a);
      const clipX = (s.overflowX === 'hidden' || s.overflowX === 'clip');
      const clipY = (s.overflowY === 'hidden' || s.overflowY === 'clip');
      if (clipX || clipY) {
        const ar = a.getBoundingClientRect();
        if (clipX) {
          visL = Math.max(visL, ar.left);
          visR = Math.min(visR, ar.right);
        }
        if (clipY) {
          visT = Math.max(visT, ar.top);
          visB = Math.min(visB, ar.bottom);
        }
      }
    }
    const clippedOut = ((visR - visL) <= 1 || (visB - visT) <= 1);
    if (clippedOut) {
      offscreenCount += 1;
      continue;
    }

    const cls = (el.className && typeof el.className === 'string') ? el.className.trim() : '';
    visible.push({
      tag: el.tagName.toLowerCase(),
      type,
      id: el.id || '',
      name: el.getAttribute('name') || '',
      cls,
      fontPx: parseFloat(cs.fontSize),
      x: Math.round(docLeft),
      y: Math.round(docTop),
      w: Math.round(r.width),
      h: Math.round(r.height),
    });
  }

  return {
    controls: visible,
    hiddenCount,
    offscreenCount,
    innerWidth: window.innerWidth,
    screenWidth: (window.screen && window.screen.width) ? window.screen.width : window.innerWidth,
    sheets: document.styleSheets.length,
  };
}
"""


def describe_control(c):
    tag = c["tag"]
    head = "%s[type=%s]" % (tag, c["type"]) if tag == "input" else tag
    if c.get("id"):
        head += "#%s" % c["id"]
    parts = []
    if c.get("name"):
        parts.append('name="%s"' % c["name"])
    elif c.get("cls"):
        parts.append('class="%s"' % c["cls"][:60])
    return "%s (%s)" % (head, ", ".join(parts)) if parts else head


def fmt_px(val):
    if float(val).is_integer():
        return "%dpx" % int(val)
    return ("%.2f" % float(val)).rstrip("0").rstrip(".") + "px"


def resolve_docroot(root_arg, docroot_arg):
    """Return (label, docroot_path) or raise sitetools.ConfigError."""
    if docroot_arg is not None:
        p = Path(docroot_arg).resolve()
        if not p.is_dir():
            raise sitetools.ConfigError("docroot %s is not a directory" % p)
        return p.name, p
    proj = os.path.abspath(root_arg) if root_arg is not None else sitetools.find_root()
    if not proj or not os.path.isdir(proj):
        raise sitetools.ConfigError("could not determine project root (pass --root or --docroot)")
    cfg = sitetools.load(proj)
    rel_doc = cfg["site"]["docroot"]
    doc = Path(proj, rel_doc).resolve()
    proj_resolved = Path(proj).resolve()
    if proj_resolved not in doc.parents and doc != proj_resolved:
        raise sitetools.ConfigError("site.docroot %r escapes project root %s" % (rel_doc, proj_resolved))
    if not doc.is_dir():
        raise sitetools.ConfigError("site.docroot %s does not exist" % doc)
    return sitetools.project_name(proj), doc


def check_docroot(
    docroot,
    label=None,
    min_px=16.0,
    width=390,
    height=844,
    allow_zero_controls=False,
    json_mode=False,
    _start=None,
    _emit=print,
):
    """Measure every .html page under `docroot`. Returns (exit_code, summary_dict)."""
    root = Path(docroot).resolve()
    label = label or root.name
    if not root.is_dir():
        msg = "%s: could not check -- docroot %s is not a directory" % (TAG, root)
        if not json_mode:
            _emit(msg)
        return EXIT_SUSPECT, {"label": label, "docroot": str(root), "status": "error", "error": msg}

    pages = sorted(
        p for p in root.rglob("*.html")
        if p.is_file() and not any(part in (".git", "node_modules", "__pycache__") for part in p.relative_to(root).parts)
    )
    if not pages:
        msg = "%s (%s): pages: 0 under %s -- nothing measured, not a pass" % (TAG, label, root)
        if not json_mode:
            _emit(msg)
        return EXIT_SUSPECT, {
            "label": label,
            "docroot": str(root),
            "status": "no_pages",
            "pages_found": 0,
            "pages_measured": 0,
            "visible_controls": 0,
            "findings": [],
        }

    def handler(route):
        u = urlparse(route.request.url)
        if u.hostname != HOST:
            return route.abort()
        rel = unquote(u.path).lstrip("/")
        try:
            f = (root / rel).resolve()
        except OSError:
            return route.fulfill(status=400, body="")
        if root not in f.parents and f != root:
            return route.fulfill(status=403, body="")
        if f.is_dir():
            f = f / "index.html"
        if not f.exists() and rel and (root / (rel + ".html")).exists():
            try:
                cand = (root / (rel + ".html")).resolve()
            except OSError:
                return route.fulfill(status=400, body="")
            if root not in cand.parents and cand != root:
                return route.fulfill(status=403, body="")
            f = cand
        if f.exists() and f.is_file():
            ct = CONTENT_TYPES.get(f.suffix.lower())
            return route.fulfill(path=str(f), content_type=ct) if ct else route.fulfill(path=str(f))
        return route.fulfill(status=404, body="")

    results, errors = [], []
    redir = contextlib.redirect_stdout(sys.stderr) if json_mode else contextlib.nullcontext()
    with redir:
        with sitebrowser.open_browser(TAG, _start=_start, engine="chromium", headless=True) as (browser, browser_label):
            if browser is None:
                return EXIT_SUSPECT, {
                    "label": label,
                    "docroot": str(root),
                    "status": "suspect",
                    "pages_found": len(pages),
                    "pages_measured": 0,
                    "visible_controls": 0,
                    "findings": [],
                }
            ctx = browser.new_context(
                viewport={"width": width, "height": height},
                is_mobile=True,
                has_touch=True,
                java_script_enabled=True,
            )
            try:
                ctx.route("**/*", handler)
                page = ctx.new_page()
                for f in pages:
                    rel = f.relative_to(root).as_posix()
                    try:
                        url = "http://%s/%s" % (HOST, quote(rel, safe="/"))
                        response = page.goto(url, wait_until="load", timeout=30000)
                        if response is None or not response.ok:
                            error = "no navigation response" if response is None else "HTTP %d" % response.status
                            errors.append({"page": rel, "error": error})
                            continue
                        data = page.evaluate(MEASURE_JS)
                        data["page"] = rel
                        results.append(data)
                    except Exception as exc:  # noqa: BLE001 -- recorded and fails closed
                        errors.append({"page": rel, "error": str(exc)[:300]})
            finally:
                ctx.close()

    bad_widths = sorted({r["screenWidth"] for r in results if r["screenWidth"] != width or r["innerWidth"] <= 0})
    visible_controls = sum(len(r["controls"]) for r in results)
    hidden_controls = sum(r["hiddenCount"] for r in results)
    offscreen_controls = sum(r["offscreenCount"] for r in results)
    findings = []
    for r in results:
        for c in r["controls"]:
            if not (c["fontPx"] >= 0) or c["fontPx"] < min_px:
                findings.append({"page": r["page"], **c})
    finding_pages = sorted({f["page"] for f in findings})

    summary = {
        "label": label,
        "docroot": str(root),
        "browser": browser_label,
        "viewport": "%dx%d" % (width, height),
        "min_px": min_px,
        "pages_found": len(pages),
        "pages_measured": len(results),
        "visible_controls": visible_controls,
        "excluded_hidden": hidden_controls,
        "excluded_offscreen": offscreen_controls,
        "below_min_count": len(findings),
        "below_min_pages": len(finding_pages),
        "errors": errors,
        "findings": findings,
    }

    if errors or bad_widths:
        summary["status"] = "suspect"
        if not json_mode:
            if bad_widths:
                _emit("%s (%s): INSTRUMENT SUSPECT -- viewport innerWidth read %s, expected %d" % (
                    TAG, label, bad_widths, width))
            for err in errors[:10]:
                _emit("  ERROR %s: %s" % (err["page"], err["error"]))
            _emit(
                "%s (%s): pages measured: %d/%d, controls: %d, errors: %d -- INCOMPLETE (not a pass)"
                % (TAG, label, len(results), len(pages), visible_controls, len(errors))
            )
        return EXIT_SUSPECT, summary

    if visible_controls == 0 and not allow_zero_controls:
        summary["status"] = "no_controls"
        if not json_mode:
            _emit(
                "%s (%s): pages measured: %d, controls: 0 (excluded hidden: %d, off-screen: %d), under %s: 0 -- "
                "NO CONTROLS FOUND (refusing to pass over nothing; pass --allow-zero-controls if intentional)"
                % (TAG, label, len(results), hidden_controls, offscreen_controls, fmt_px(min_px))
            )
        return EXIT_SUSPECT, summary

    if findings:
        summary["status"] = "fail"
        if not json_mode:
            for f in findings:
                _emit("  FAIL %s :: %s computed %s (< %s)" % (
                    f["page"], describe_control(f), fmt_px(f["fontPx"]), fmt_px(min_px)))
            _emit(
                "%s (%s): FAIL -- pages measured: %d, controls: %d (excluded hidden: %d, off-screen: %d), "
                "under %s: %d on %d page(s)"
                % (
                    TAG, label, len(results), visible_controls, hidden_controls, offscreen_controls,
                    fmt_px(min_px), len(findings), len(finding_pages),
                )
            )
        return EXIT_FINDINGS, summary

    summary["status"] = "pass"
    if not json_mode:
        _emit(
            "%s (%s): PASS -- pages measured: %d, controls: %d (excluded hidden: %d, off-screen: %d), under %s: 0"
            % (TAG, label, len(results), visible_controls, hidden_controls, offscreen_controls, fmt_px(min_px))
        )
    return EXIT_OK, summary


def build_parser():
    ap = argparse.ArgumentParser(
        prog="check-input-font-size.py",
        description=(
            "Check that every visible text-entry control (<input>, <select>, <textarea>) on every "
            "HTML page of a site computes at least 16px at phone viewport width (390x844), preventing "
            "iOS Safari tap-to-zoom. Read-only; external requests are aborted."
        ),
    )
    ap.add_argument("--root", help="Project root holding site-tools.json (uses site.docroot)")
    ap.add_argument("--docroot", help="Static HTML folder to scan directly (mutually exclusive with --root)")
    ap.add_argument("--min-px", type=float, default=16.0, help="Finite positive minimum font-size in px (default: 16)")
    ap.add_argument("--width", type=int, default=390, help="Viewport width in px (default: 390)")
    ap.add_argument("--height", type=int, default=844, help="Viewport height in px (default: 844)")
    ap.add_argument(
        "--allow-zero-controls",
        action="store_true",
        help="Exit 0 instead of 2 when HTML pages exist but 0 visible text-entry controls are found",
    )
    ap.add_argument("--json", action="store_true", help="Emit JSON summary on stdout")
    return ap


def main(argv=None):
    ap = build_parser()
    try:
        args = ap.parse_args(argv)
    except SystemExit as exc:
        return EXIT_USAGE if exc.code else EXIT_OK
    if args.root is not None and args.docroot is not None:
        sys.stderr.write("%s: pass either --root or --docroot, not both\n" % TAG)
        return EXIT_USAGE
    if not math.isfinite(args.min_px) or args.min_px <= 0 or args.width <= 0 or args.height <= 0:
        sys.stderr.write("%s: --min-px, --width, and --height must be finite and positive\n" % TAG)
        return EXIT_USAGE
    try:
        label, docroot = resolve_docroot(args.root, args.docroot)
    except sitetools.ConfigError as exc:
        msg = "%s: could not check -- %s" % (TAG, exc)
        if args.json:
            print(json.dumps({"status": "error", "error": msg}))
        else:
            print(msg)
        return EXIT_SUSPECT

    rc, summary = check_docroot(
        docroot,
        label=label,
        min_px=args.min_px,
        width=args.width,
        height=args.height,
        allow_zero_controls=args.allow_zero_controls,
        json_mode=args.json,
    )
    if args.json:
        print(json.dumps(summary, indent=2))
    return rc


if __name__ == "__main__":
    sys.exit(main())
