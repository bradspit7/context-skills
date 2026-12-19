# site-tools: shared tools for website work

The user builds and maintains several client sites with Claude and Codex. Each site
used to carry its own copy of these tools, and the copies drifted apart, each a little
different and none complete. Now each tool lives once, here, and each website
project keeps **one** file at its root, `site-tools.json`, with only its own values.
No tool falls back to another project's values: a missing or misspelt key is an
error (exit 2, "could not check"), never a silent default. Falling back to another
project's values is how the drift started.

This README walks the website-work flow end to end. For each step it names the
tool, its main command and what it needs. Every tool's own docstring (or
`--help`) is the full contract.

## Install

| What | Goes to |
|---|---|
| `site-tools/` (this folder, without `tests/`) | `~/.claude/site-tools/` |
| `workflows/section-options.js` | `~/.claude/workflows/section-options.js` |
| `scripts/compare-images.py`, `compare-picks-hook.py`, `codex-page.py`, `page-write-check.js`, `gsc-regexfilter-guard.py` | flat into `~/.claude/` |
| `skills/design-variants/scripts/compare-choices.py` | `~/.claude/compare-choices.py` (beside `compare-images.py`) |
| `codex/website/` | stays in the repo; run it from there (see [its README](../codex/website/README.md)) |

Then record the install, so the briefing can tell when it falls behind the repo:

```bash
python ~/.claude/site-tools/sitetools.py write-manifest --source <this repo> --into ~/.claude/site-tools
```

Messages that say "run bootstrap" mean: copy the files again and re-run
`write-manifest`.

Wire two hooks in `~/.claude/settings.json`:

- `compare-picks-hook.py` on `UserPromptSubmit` (it tells a session what the user
  picked on a comparison page);
- `gsc-regexfilter-guard.py` on `PreToolUse` with the matcher
  `^mcp__.+__(search_analytics|enhanced_search_analytics|index_inspect)$`, if you use
  a Search Console MCP server.

`codex-page.py` imports `codex_budget.py` and calls `codex-ask.py`, both from this
repo's `scripts/`, installed beside it.

What the tools need: Python 3 (`python`, never `python3` on Windows), `git`, and
for every render the Python `playwright` package with a browser
(`python -m playwright install chromium`; `webkit` too for the iPhone checks).
`node` runs the workflow's test and the measure tool's script-syntax check.
`sitebrowser.py` tries the bundled Chromium, then an installed Chrome, then
Edge, and says which one measured. When none starts, the result is
`INSTRUMENT SUSPECT` (exit 2), never a verdict.

## The project file: site-tools.json

```json
{"schema": 1,
 "site": {"docroot": "public", "sandbox_dir": "sandbox",
          "canonical_host": "https://www.example.com", "preview": "python scripts/preview.py"},
 "tools": {"section-options": {
   "design_context": {"design_system": "docs/design-system.md", "visual_prefs": "docs/visual-prefs.md",
                      "voice": "docs/voice.md", "critical_rule": {"label": "SIDE-STRIPE EXCEPTION",
                      "what": "the side-stripe / left-accent-border exception"}},
   "css_links": ["/styles.css"],
   "regulated": {"page_kind": "financial-services", "scope_files": ["docs/claims-scope.md"],
                 "canon": "docs/canonical_facts.yaml", "rules": "No guaranteed-return wording."},
   "in_article": {"prefix": ".article-body", "chain": ["section.section", "div.container", "div.article-body"]},
   "cta": {"callback_selector": "a[href$=\"#request-callback\"]", "callback_name": "Request a Callback"},
   "wildcard": {"house": "what the site's house layout looks like", "palette": "the brand colour rule"}}}}
```

- `site.docroot` (the published HTML folder) and `site.sandbox_dir` (where design
  experiments live, inside the repo) are required. `siblings`, `canonical_host`,
  `url_suffix`, `preview` and `required_strings` are optional.
- `tools` holds one block per tool that `roster.json` lists. Each tool's allowed
  keys, their types and which are required are in `roster.json` under
  `tools.<name>.config`; an unknown key is refused.
- `python ~/.claude/site-tools/sitetools.py check` validates the file.
  `python ~/.claude/site-tools/sitetools.py args section-options` prints what a
  workflow is given: `{site, tool, home}`.

### Regulated claims

A site whose pages make claims a regulator, a licensing body or the law constrains
(prices and payment terms, financial or legal statements, any regulated product
or service) adds a `regulated` block. With it, the section-options designers get
the scope files, the project's own rules and precedence text, and the fact
registry (`canon`). The verifiers cross-check every regulated claim or fact a
section states against the file that owns it (the registry only locates it). A
conflict between the registry and the locked contract becomes a blocker the user
must reconcile, never an automatic rewrite. `services_owner` names the file that
owns per-location service availability. A run passes `regulated: false` for a
section that makes no such claims; `regulated: true` in a project with no block
is refused.

### roster.json

`roster.json` is the shipped example: replace its `projects` with your own
website checkouts (folder name and absolute path), and its `pending` and
`accepted_local` lists with your own files. `projects` doubles as the default
sibling list for the briefing line below.

## The flow

### 1. Section options: several candidate designs of one section

**Tool:** the `section-options` workflow (`~/.claude/workflows/section-options.js`),
run per section once the design-variants skill has picked a direction. The
workflow file's header lists the steps before launch and every argument.

**Main command:** in the main thread, read the project block, then start the
workflow with it:

```text
python "$HOME/.claude/site-tools/sitetools.py" args section-options
Workflow({ name: "section-options", args: { siteTools: <that JSON>, section, outDir, preserve,
           reference, replaceId, options: [{key, name, brief}, ...], ... } })
```

**Needs:** the project's `tools["section-options"]` block (the run refuses
without it); `outDir` inside the project's `sandbox_dir`; `preserve`, the
LOCKED contract every option keeps verbatim (form action, hidden fields,
anti-spam slot, fine print, every SEO keyword); 2-4 option briefs. The workflow
file's header documents every argument (`wildcard`, `callbackMaxPx`, `portWrap`,
`lockWords`, `codex`, `cheapRelays`, ...).

What it does, per option, in parallel:

1. **Context.** A read-only reader digests the design system, the critical rule,
   the visual preferences and voice, PRODUCT.md / DESIGN.md and the craft floor,
   and that digest is injected into every prompt as content.
2. **Design.** One designer per option writes a scoped fragment
   (`<outDir>/<slug>-options/opt-<key>.html`, every selector under `.opt-<key>`).
3. **Verify.** One adversarial reviewer per option runs the deterministic checks
   first, then hunts accessibility, no-JavaScript, duplicate-control, payload and
   SEO fidelity, voice and theme defects (and regulated claims, with the block).
4. **Finalize.** The confirmed defects are patched; a defect the user must decide
   stays open.
5. **Harden.** For an in-article section, `harden-fragment-css.py` prefixes every
   selector (step 4 below).
6. **Measure.** `section-options-measure.py` renders each final fragment in its
   own headless browser: where the first visible callback and call links land at
   390 and 1280 px, the smallest text, sideways scroll, two-render stability,
   axe-core, painted contrast, focus by Tab, WebKit iPhone profiles, script syntax
   and the locked-content check. `section-options-portsim.py --clash-only` reports
   class collisions with the sitewide stylesheets. The numbers become plain-word
   cautions in code: a missing link reads -1 and is never a pass.
7. **Assemble.** The workflow builds the comparison manifest in code;
   `section-options-compare.py` checks the relayed copy against a digest, pins
   the commit, fills in the pages that carry the section and runs
   `compare-choices.py check`. The result is `<outDir>/compare.json`.

An optional **Wildcard** option keeps true facts, the regulated and legal
guardrails, the call and callback links, phone readability and the brand
colours, and deliberately leaves the house layout. It needs the project's
`wildcard` block and a concept seed from the main thread.

Per-option tools you can also run by hand (from the project root):

```text
python ~/.claude/site-tools/section-options-measure.py FRAGMENT --key a [--in-article] [--reference REF.html --locked-id ID] [--shots]
python ~/.claude/site-tools/section-options-portsim.py FRAGMENT --reference PAGE --replace SEL [--remove SEL] [--port-wrap NAME]
```

The port simulation drops a fragment into the real page the way a port would and
measures what the port does to it (words, longest paragraph run, duplicate ids,
callback position). Measure exits 0 measured or 2 could not measure, never 1:
whether a number is acceptable is the workflow's call.

### 2. The comparison page and the user's picks

**Tool:** `compare-choices.py` (installed at `~/.claude/compare-choices.py`).

**Main command:**

```text
python ~/.claude/compare-choices.py serve <outDir>/compare.json
```

**Needs:** a checked `compare.json`; a Terminal tab that outlives the turn. Wait
for its `COMPARISON PAGE: http://127.0.0.1:<port>/` line and give the user that
exact link. A `COMPARE-CHOICES REFUSED` line means the page is not up: say so
plainly.

The page shows Keep as is first, then each option applied to the real page in
its own frame, Codex's take last. The user presses "This one" and may comment
on each option. `compare-picks-hook.py` then tells the session that owns the page
the picks and comments on the next prompt (other sessions in the folder get one
line saying not to act on them); `compare-choices.py picks <manifest>` lists them.
A pick that is later cleared is told as WITHDRAWN.

For a round whose options are **images** (ads, social posts, covers), write one
spec and run `python ~/.claude/compare-images.py serve SPEC`: it builds an
ordinary compare-choices manifest, with the same page, picks and refusals.

After the pick, lift the chosen option's fragment file into the real page and run
the project's own gate.

### 3. The Codex page step

**Tool:** `codex-page.py`. Codex gets two jobs on substantial page work: the FULL
ASSIGNMENT when a page is created or substantially redesigned, and a rendered
ACCEPTANCE REVIEW after Claude integrates the picked version. Codex itself is
only started through `codex-ask.py`.

**Main commands:**

```text
python ~/.claude/codex-page.py classify [--repo DIR] [--base REF]
python ~/.claude/codex-page.py sandbox --page FILE [--into site|integrated]
python ~/.claude/codex-page.py shots (--root DIR --path page.html | --url URL) --out PREFIX
```

- `classify` says which changed pages are new or substantially redesigned
  (`CODEX-PAGE FIRE pages=N`) and which are copy-level (`CODEX-PAGE SKIP`), and
  names any Codex call already logged for each page, so a page never gets a second
  full assignment. Its thresholds were calibrated on the user's website history.
- `sandbox` copies one page and every local asset it references into a plain
  folder outside any git repo (`~/.claude/run/codex/pages/<key>/`), with a
  `BRIEF.md` (assignment) or `REVIEW.md` (review) skeleton, and prints the `next:`
  commands, ending in the `codex-ask.py --kind ui` or `--kind review` call.
- `shots` takes the desktop (1440) and mobile (390) screenshots Codex gets: the
  first screen, then numbered 2400 px segments (at most 12, and a `TRUNCATED`
  line says what was left out). A page that answers 4xx/5xx is exit 2, never a
  screenshot.

**The BLOCKED / NOT-BLOCKED lines.** `shots` lets requests go only to the page's
own origin, Google Fonts and any `--allow-host`; everything else (a captcha
widget, a map iframe, a tracking pixel, a socket) is aborted before it leaves,
so the page reaches `load` and a widget that retries forever goes quiet. Two
lines report it, both always printed, 0 included:

```text
CODEX-PAGE BLOCKED <n> request(s): <host> x<k>, ...
CODEX-PAGE NOT-BLOCKED <n> redirect hop(s) left the allowlist: <host> x<k>, ...
```

BLOCKED counts what was stopped (a blocked iframe renders as an empty box).
NOT-BLOCKED counts redirect hops off the allowlist that the browser followed:
the request route sees only a request's first URL, so these are reported, not
stopped. The allowlist keeps renders quiet; it is not a security boundary.
`--lockdown` hardens a render of a page nobody vetted (Chromium's sandbox on,
WebRTC removed, a connect-src policy), and is still not a proof that nothing
can leave.

**Needs:** a git checkout; Playwright with Chromium; `codex_budget.py` and
`codex-ask.py` beside it; for an unusual docroot name, `--site-root` or
`CODEX_PAGE_SITE_ROOTS` (comma-separated folders tried first; default
`public,site,docs,www,dist`).

Codex's side of website work (instruction pointer, skill wrappers, the hook
adapter that runs each checkout's own hooks) is installed by
[`codex/website/install.py`](../codex/website/README.md).

### 4. CSS hardening of a fragment

**Tool:** `harden-fragment-css.py`.

**Main commands:**

```text
python "$HOME/.claude/site-tools/harden-fragment-css.py" FRAGMENT.html --scope opt-a [--prefix .article-body] [--dry-run]
python "$HOME/.claude/site-tools/harden-fragment-css.py" --strip-scripts PAGE.html [--port-wrap NAME]
```

**Needs:** the project's `in_article.prefix` (or `--prefix`); with neither, exit 2.

A module inlined inside an article gets its text repainted by the host's
`(0,1,1)` text-colour rules, because bare module selectors are only `(0,1,0)`
(measured: dark text on a dark band). The transform prefixes every fragment
selector with the article class, so the module's own colours win, and prepends
structural neutralizers for the host's list markers and heading borders.
`--strip-scripts` is the deterministic scrub of a comparison page: an assembler
told to omit scripts once leaked one, and an instruction is not a gate. It
never strips across a `<style>` block or a comment, since a literal
`<script>` inside one once deleted every option on the page. Idempotent; one JSON
summary line.

### 5. The font-size and merge audits

**Tool:** `check-input-font-size.py`.

```text
python ~/.claude/site-tools/check-input-font-size.py --root . [--json]
python ~/.claude/site-tools/check-input-font-size.py --docroot public [--min-px 16 --width 390 --height 844]
```

**Needs:** the docroot (from `site-tools.json` or `--docroot`) and a browser. At
phone width, iOS Safari zooms the page when a focused text-entry control computes
below 16 px. Every visible `<input>`, `<select>` and `<textarea>` on every page is
measured; exclusions go by rendered CSS and geometry (hidden, off-screen
honeypots, clipped traps), never by id, name or class. Pages are served from disk
on a fake origin and every other request is aborted. Exit 0 pass, 1 a control
below the minimum, 2 could not check (including zero controls found, unless
`--allow-zero-controls`).

**Tool:** `merge-audit.py`, before copies of one tool are merged.

```text
python ~/.claude/site-tools/merge-audit.py inventory LABEL=FILE LABEL=FILE ...
python ~/.claude/site-tools/merge-audit.py compare --merged FILE --ledger LEDGER.json LABEL=FILE ...
```

**Needs:** the copies. The user's rule: merge by capability and lose nothing,
not by commit count. `inventory` lists each copy's named features (CLI flags,
selftest case labels, public functions, settings, workflow args, headings) with a
fingerprint of each implementation: what only one copy has, and which features
diverge. `compare` fails until a ledger accounts for every feature the merged
file lacks (`kept as`, `dropped: <reason>`, which the user sees before the old
copies are deleted) and every divergent one (`chose <LABEL>`, `merged:`).

### 6. The page-write check before a live form save

**Tool:** `page-write-check.js`, run inside the browser page (Claude in Chrome's
page-script tool, or Playwright `evaluate`).

**Main commands:** load the file's whole text once per site, then on every page:

```js
var before = pageWriteCheck.snapshot(opts);              // one "Label: value" line per field
pageWriteCheck.set('Wheelchair accessible entrance', 'Yes', opts);   // refuses on 0 or 2+ matches
pageWriteCheck.verify(before, {'Wheelchair accessible entrance': 'Yes'}, opts);
```

**Needs:** a page whose form you are about to save on a live site. Press Save
ONLY when `verify()` returns `ok: true`; after Save, read the result back. Why: a
live write once climbed from a label to the first ancestor holding a matching
control, which held several fields, so a neighbouring Yes/No was set, and a
pre-Save check that printed one blended string was read as a pass. The check pairs
each label with its OWN control, refuses a field it cannot read, and compares the
whole form's structured state against the intended change. On the next pages of
the same site, run its short reload line instead of the whole file;
`pageWriteCheck.forget()` after the last save.

## Around the flow

- **`site-tools-line.py`** prints the briefing's one line about these tools in a
  website project (the analyze-context skill's `currency-check.sh` runs it): a
  still-local copy of a central tool, a project workflow shadowing the central
  one, a new fork shared with a sibling project, files pending consolidation,
  and whether the install is behind the repo. Silent in a project that
  `roster.json` does not list and that has no `site-tools.json`.
- **`gsc-regexfilter-guard.py`** denies a Search Console `search_analytics` call
  with a `regexFilter` (the server ignores it and returns UNFILTERED rows, so an
  empty local match reads as "no demand"), and a `siteUrl` that is padded,
  malformed (`https://sc-domain:`) or not the property the account holds. The
  domain-to-property map is configuration: `GSC_DOMAIN_PROPERTIES_FILE` (default
  `~/.claude/gsc-domain-properties.json`), for example
  `{"example.com": "https://example.com/"}`; take each entry from the project's own
  source, never a guess. It fails open.
- **`sitetools.py`** also gives mutation batteries `private_copy()` /
  `private_tree()`: a battery mutates a private copy, never the installed tool
  every project runs.

## Tests

Run from the repo root:

```text
node site-tools/tests/section-options.test.mjs
python site-tools/tests/test-section-options-workflow-mutations.py
python site-tools/tests/test-section-options-measure-mutations.py
python site-tools/tests/test-section-options-portsim-mutations.py
python site-tools/tests/test-section-options-compare-mutations.py
```

The node test runs the workflow against stubbed agents with two fixture
projects: a main one (the shape of a real site, its facts invented) and a
made-up second one, and proves no value of one ever reaches a run of the other.
Each `test-*-mutations.py` battery re-introduces one defect at a time into a
private copy and requires exactly the named cases to fail. The measure and
portsim batteries render in a real browser and take several minutes. Each
tool's `--selftest` is the quick check:
`sitetools.py`, `sitebrowser.py`, `site-tools-line.py`, `merge-audit.py`,
`harden-fragment-css.py`, `section-options-compare.py`,
`section-options-measure.py` and `section-options-portsim.py`.
