#!/usr/bin/env python
"""test-section-options-workflow-mutations.py - prove the guards in section-options.test.mjs can FAIL.

Ported from one website project's scripts/test-section-options-mutations.py, which mutated that project's own
.claude/workflows/section-options.js against its crash-safety.test.mjs. Each mutant below re-introduces one defect
into the shared workflow (workflows/section-options.js) and only the named cases of
site-tools/tests/section-options.test.mjs may FAIL. That project's mutants are carried over where their guard
survived the merge (short title, honest contract intro, split-sentence verify, the impeccable context, the Wildcard,
the Measure stage and callbackMaxPx, the port width, the class clash, plain-word notes, the corrected pitch, the
cheapRelays trial); the comparison-page chrome mutants went with the page (merge ledger). New: the project block
(refused when absent, every value from it, no other project's value as a default), the checks the verifier runs first
and Measure relays (axe-core, painted contrast, focus, WebKit, scripts, locked content), and the compare manifest
(its shape, _so, the digest, the relay, the skip, a failed relay).

The real files are never written: the workflow and the test are copied into a private folder with
sitetools.private_tree() (never inside the installed ~/.claude/site-tools/), the COPY of the workflow is mutated, and
the copied test runs against it (SO_WORKFLOW). A mutant is KILLED only if node exits non-zero, every expected case
prints FAIL, and no OTHER case fails (discriminating). Every anchor must occur exactly once (a missing or ambiguous
anchor is a hard failure), a mutant that does not parse (node --check) is reported as such, never as a kill, and every
expected case must exist in the unmutated run's output (a case name no run prints can never fail). An unmutated copy
must pass first, and again last.

New with the locked-content check by text (a section with no id): the measure command's
--locked-text-file, its digest of the LF text and --lock-words, the one LOCKED_ON gate at every place that reads it, and
the refusal of a replaceTextFile that would break the shell command.

New with the wildcard block's palette_mode (the user, 2026-12-13): the opt-in gate forced on (and the default flipped to
"project"), the gate forced off, each place the mode switches (verify item 7 and its intro, the designer's seed line,
finalize), and the refusal of an unknown value.

SO_MUTANTS="name|name" runs only the rows whose name holds one of the |-separated substrings (it prints
"selected K of N rows" and its result line says FILTERED, which the slow tier refuses); unset, every row runs.

Run: python site-tools/tests/test-section-options-workflow-mutations.py      exit 0 = every mutant killed
"""
import concurrent.futures
import os
import shutil
import subprocess
import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

HERE = os.path.dirname(os.path.abspath(__file__))
SITE_DIR = os.path.dirname(HERE)
sys.path.insert(0, SITE_DIR)
import sitetools  # noqa: E402
TARGET = "section-options.js"
# The workflow beside site-tools/: workflows/ in the checkout, ~/.claude/workflows/ where bootstrap
# installs both (the test resolves its default the same way).
TARGET_PATH = os.path.join(os.path.dirname(SITE_DIR), "workflows", TARGET)
TEST = "section-options.test.mjs"
WORKERS = int(os.environ.get("SO_MUTATION_WORKERS", "4"))
NODE = shutil.which("node")

# The split-sentence clause in the verify prompt's item 5, in its parts (the original project's anchors, unchanged by the merge).
SPLIT_HEAD = ("SPLIT SENTENCES: compare EACH sentence the designer split out of, or reworded from, a source "
              "paragraph with the source sentence it came from${REFERENCE ? ` (in ${REFERENCE})` : ''}, and flag ")
SPLIT_I = ('(i) DANGLING PRONOUN OR CONNECTOR: a pronoun or pointer ("It", "This", "They", "Those adaptations") '
           'or a connector ("and", "but", "so", "because of this") whose antecedent or referent no longer precedes '
           'it inside the fragment (e.g. a card that opens "It was signed into law..." with no law named before it) '
           'is a defect, category voice, fix = restore the antecedent (name the noun in that sentence) or rejoin it '
           'to the sentence it depended on; and ')
SPLIT_II = ('(ii) LOST OR CHANGED HEDGE: a hedge or qualifier in the source sentence ("may", "can", "often", '
            '"about", "some", "usually") that the split or reworded sentence dropped or strengthened ("may cause" '
            '-> "causes", "about 2 hours" -> "2 hours") is a defect, category payload-fidelity, fix = restore the '
            'exact hedge of the source sentence (a lost hedge alone does not set payloadIntact=false unless that '
            'sentence is itself a LOCKED contract item)')
SPLIT_CASES_I = ["split-sentence verify (regulated:true) DANGLING", "split-sentence verify (regulated:false) DANGLING"]
SPLIT_CASES_II = ["split-sentence verify (regulated:true) LOST/CHANGED HEDGE",
                  "split-sentence verify (regulated:false) LOST/CHANGED HEDGE"]
WILD_FINALIZE = ("THIS IS THE WILDCARD OPTION (#415): it departs from the site's house layout on purpose. Fix only the "
                 "defects listed. Do NOT restore the site's house layout (${WILDCARD_HOUSE}) or its section order, word "
                 "count or layout rules, and do not add back a fact it chose to leave out unless a listed defect says a "
                 "STATED fact is wrong or a call or callback link is missing. It keeps ${PALETTE_BY_PROJECT ? `the "
                 "project's colour rule (quoted below): fix a palette defect with the smallest change that rule allows "
                 "that keeps text at 4.5:1, never by swapping a colour it allows for one of ${DESIGN_MD}'s tokens` : "
                 "`the brand colours: fix a palette defect with the nearest ${DESIGN_MD} colour token (its front-matter "
                 "colors: block) that keeps text at 4.5:1`}, and a reader defect by cutting or plaining the words it "
                 "names, never by restyling the world.${PALETTE_BY_PROJECT ? ` The project's colour rule: "
                 "${WILDCARD_PALETTE}` : ''}")
LEAK, VALUES = "no leak: a run", "project values:"
# The user, 2026-12-13: the wildcard block's palette_mode ("tokens" by default, "project" opt-in) and its cases.
PALETTE_GATE = "const PALETTE_BY_PROJECT = !!WC && PALETTE_MODE === 'project'"
PM_BYTES = "palette mode: a wildcard block with no palette_mode renders"
PM_VERIFY = "palette mode \"project\": the Wildcard verify's item 7"
PM_DESIGN = "palette mode \"project\": the Wildcard designer is told"
PM_FINAL = "palette mode \"project\": the Wildcard finalize fixes"
PM_REFUSE = "palette mode: an unknown wildcard.palette_mode"
# The locked-content check by text (a section with no id): the cases that also see an older row's defect.
LT_VERIFIER, LT_ERROR = "locked by text: the verifier is told", "locked by text: a Measure relay with a non-empty lockedError"
LT_NOSUMMARY, LT_SKIP = "locked by text: a Measure relay with no summary", "locked by text: replaceTextFile alone skips"
LW_FLAG = "locked words: lockWords puts --lock-words"

# (the defect the mutant re-introduces, anchor text, replacement, the cases that must FAIL)
MUTANTS = [
    # ---- the project block: required, refused before any agent ----
    ("a missing project block is no longer refused",
     "  if (why) {\n    log(`section-options: REFUSED: ${why}.",
     "  if (false) {\n    log(`section-options: REFUSED: ${why}.",
     ["siteTools: absent", "siteTools: a project with no", "siteTools: a site with no sandbox_dir", "siteTools: a design_context without",
      PM_REFUSE]),
    ("a project with an empty section-options block is not named as such",
     ": !Object.keys(T).length ? 'the project has no tools",
     ": false ? 'the project has no tools",
     ["siteTools: a project with no"]),
    ("a sandbox_dir outside the repo is accepted",
     ": /^([A-Za-z]:|\\/)/.test(SANDBOX) || SANDBOX.split('/').includes('..') ? ",
     ": false ? ",
     ["siteTools: a site with no sandbox_dir"]),
    ("the JSON text sitetools.py prints is not parsed",
     "if (typeof ST === 'string') { try { ST = JSON.parse(ST) } catch (_e) { ST = null } }\n",
     "",
     ["siteTools: the JSON text", "cheaper reader: a Windows home"]),
    ("outDir is no longer confined to the project's sandbox folder",
     "if (isAbsolute || hasTraversal || !inSandbox(OUTDIR)) {",
     "if (isAbsolute || hasTraversal) {",
     ["outDir: another project's"]),
    ("the steer keeps the docroot in the path",
     "    if (steer === DOCROOT || steer.startsWith(DOCROOT + '/')) steer = steer.slice(DOCROOT.length)\n",
     "",
     ["outDir: another project's"]),
    ("outDir is confined to the main fixture's 'sandbox/' again",
     "const inSandbox = (p) => p === SANDBOX || p.startsWith(SANDBOX + '/')",
     "const inSandbox = (p) => /^sandbox(\\/|$)/.test(p)",
     ["outDir: another project's", "outDir: a folder under", LEAK, VALUES, "defaults: with no regulated block"]),
    # ---- every value from the block, no other project's as a default ----
    ("the critical rule's label is the main fixture's again",
     "- ${CRIT_LABEL} (LLM-transcribed from",
     "- SIDE-STRIPE EXCEPTION (LLM-transcribed from",
     [LEAK, "project values: the reader opens"]),
    ("the reader is told the main fixture's critical rule, not the project's",
     " INCLUDE ${CRIT_WHAT}, which is the single rule most often missed;",
     " INCLUDE the side-stripe / left-accent-border exception, which is the single rule most often missed;",
     [LEAK, "project values: the reader opens"]),
    ("the project's regulated rules are dropped from the design prompt",
     ".${CL.rules ? ` ${CL.rules}` : ''} Do not introduce any scope-violating copy.",
     ". Do not introduce any scope-violating copy.",
     ["project values: the regulated clause"]),
    ("the verifier is not shown the project's scope rules",
     "const scopeRulesRef = REGULATED && CL.rules ? ` or the project's scope rules (${CL.rules})` : ''",
     "const scopeRulesRef = ''",
     ["project values: the regulated clause"]),
    ("the services owner is the main fixture's matrix again",
     "${SERVICES_OWNER ? `; per-location service availability is owned by ${SERVICES_OWNER}` : ''}`",
     "; per-location service availability is owned by continuation/memory/project_location_services_matrix.md`",
     [LEAK, "project values: the regulated clause"]),
    ("the contrast note is the main fixture's again",
     "${CONTRAST_NOTE}; no decorative-only control",
     "contrast on sandstone/white surfaces (no white-on-sandstone button text); no decorative-only control",
     [LEAK, "project values: verify item 3"]),
    ("the rhythm note is the main fixture's again",
     "on-theme (no flat un-themed slab, ${RHYTHM_NOTE})",
     "on-theme (no flat un-themed slab, sandstone rhythm honored)",
     [LEAK, "project values: verify item 3"]),
    ("inArticle defaults on without an in_article block",
     "const IN_ARTICLE = typeof a.inArticle === 'boolean' ? a.inArticle : !!IA",
     "const IN_ARTICLE = typeof a.inArticle === 'boolean' ? a.inArticle : true",
     [LEAK, VALUES]),
    ("regulated defaults on without a regulated block",
     "const REGULATED = typeof a.regulated === 'boolean' ? a.regulated : !!CL",
     "const REGULATED = typeof a.regulated === 'boolean' ? a.regulated : true",
     ["defaults: with no regulated block"]),
    ("regulated:true runs with no regulated block",
     "if (REGULATED && !CL) {",
     "if (false) {",
     ["regulated:true with no regulated"]),
    ("inArticle:true runs with no in_article block",
     "if (IN_ARTICLE && (!IA_PREFIX || !IA_CHAIN.length)) {",
     "if (false) {",
     ["inArticle:true with no in_article"]),
    ("the Wildcard is built without the project's wildcard block",
     "const WILDCARD_ON = !!(WILDCARD_ARG && WILDCARD_SEED && WC)",
     "const WILDCARD_ON = !!(WILDCARD_ARG && WILDCARD_SEED)",
     ["project values: no in_article"]),
    ("the callback selector defaults to the main fixture's",
     "const CALLBACK_SELECTOR = String(a.callbackSelector || CTA.callback_selector || '')",
     "const CALLBACK_SELECTOR = String(a.callbackSelector || 'a[href$=\"#request-appointment\"]')",
     [LEAK, "project values: the callback selector"]),
    ("the callback's name is the main fixture's",
     "const CB_NAME = (typeof CTA.callback_name === 'string' && CTA.callback_name.trim()) || 'callback'",
     "const CB_NAME = 'Request a Callback'",
     [LEAK, "project values: the callback selector"]),
    ("the sitewide stylesheets are the main fixture's",
     "const SITEWIDE_CSS = Array.isArray(T.css_links) ? T.css_links.filter((h) => typeof h === 'string' && h) : []",
     "const SITEWIDE_CSS = ['/styles.css', '/redesign.css']",
     [LEAK, "project values: the callback selector"]),
    ("the port wraps are the main fixture's hardcoded table again",
     "const PORT_WRAPS = isObj(T.port_wraps) ? T.port_wraps : {}",
     "const PORT_WRAPS = { fullspan: { host: 'rail-grid-wrap', add: 'fullspan-wrap' } }",
     ["portWrap: Measure and the verifier", "portWrap: result.portWrap names"]),
    ("the project's own PRODUCT.md path is ignored",
     "const PRODUCT_FILE = typeof DC.product === 'string' && DC.product ? DC.product : 'PRODUCT.md'",
     "const PRODUCT_FILE = 'PRODUCT.md'",
     ["impeccable context: a project that names its own"]),
    ("the project's own craft floor path is ignored",
     "const CRAFT_FLOOR = a.craftFloor || DC.craft_floor || ",
     "const CRAFT_FLOOR = a.craftFloor || ",
     ["impeccable context: a project that names its own"]),
    ("the reference's page is looked up outside the project's docroot rules (no page derived)",
     "const firstPage = a.page ? String(a.page) : referencePage()",
     "const firstPage = a.page ? String(a.page) : ''",
     ["manifest: _so carries", "manifest: replaceText stands in", "project values: the compare page opens"]),
    # ---- commands: the installed shared helpers ----
    ("the helpers run from a project scripts/ copy again",
     "const toolCmd = (name) => `python \"$HOME/.claude/site-tools/${name}\"`",
     "const toolCmd = (name) => `python scripts/${name}`",
     ["commands: every helper", "commands: harden passes", "measure: one Measure agent", "clash: the Measure relay runs", "digest: the relay runs"]),
    ("harden is not given the project's prefix",
     "--scope opt-${key} --prefix \"${IA_PREFIX}\"`",
     "--scope opt-${key}`",
     ["commands: harden passes"]),
    ("harden gets the main fixture's prefix whatever the project",
     "--scope opt-${key} --prefix \"${IA_PREFIX}\"`",
     "--scope opt-${key} --prefix \".article-body\"`",
     ["commands: harden passes"]),
    ("the designers are told the main fixture's article host, not the project's",
     "this section will be inlined INSIDE ${IA_HOST} on the production page (host chain: ${IA_CHAIN.join(' > ')}).",
     "this section will be inlined INSIDE .article-body.prose-content on the production page.",
     ["commands: harden passes"]),
    ("Measure loses the locked-content check",
     "${LOCKED_ON && REPLACE_ID ? ` --locked-id \"${REPLACE_ID}\"` : ''}",
     "",
     # the lockWords case's id half reads --locked-id "box" --lock-words
     ["commands: Measure runs the locked-content check", "checks first: the regular verifier", LW_FLAG]),
    ("args.cssLinks never reaches Measure",
     "${!REFERENCE && CSS_OVERRIDE ? ` --css \"${CSS_OVERRIDE.join(',')}\"` : ''}",
     "",
     ["commands: args.cssLinks reaches Measure"]),
    ("Measure gets --css even with a reference to mirror",
     "${!REFERENCE && CSS_OVERRIDE ? ` --css",
     "${CSS_OVERRIDE ? ` --css",
     ["commands: args.cssLinks reaches Measure"]),
    ("Measure runs the locked-content check with no reference",
     "${LOCKED_ON && REPLACE_ID ? ` --locked-id",
     "${REPLACE_ID ? ` --locked-id",
     ["commands: no --locked-id"]),
    # ---- the checks the verifier runs first ----
    ("the verifier is not told to run the deterministic checks first",
     "CHECK, in priority order — set payloadIntact=false if ANY contract item is missing/broken:\n${checksFirst(opt)}\n",
     "CHECK, in priority order — set payloadIntact=false if ANY contract item is missing/broken:\n",
     ["checks first: the regular verifier", LT_VERIFIER]),
    ("a summary finding is not a defect",
     "is a defect (category a11y; console for scriptErrors) unless you can show it is wrong",
     "may be worth a look",
     ["checks first: the regular verifier"]),
    ("a missing locked item is not a contract drop",
     " Every entry in summary.lockedMissing is a contract drop (category payload-fidelity, severity blocker, payloadIntact=false).",
     "",
     ["checks first: the regular verifier", LT_VERIFIER]),
    ("the Wildcard's verifier treats an item it chose not to carry as a contract drop",
     "${locked ? (opt.wildcard\n",
     "${locked ? (false\n",
     ["checks first: the wildcard verifier"]),
    ("a check that did not run may read as a pass",
     " A non-empty axeError, webkitError, contrastPaintedError, scriptError${locked ? ' or lockedError' : ''} means that check did not run: say so in the verdict, never read it as a pass.",
     "",
     ["checks first: the regular verifier", LT_VERIFIER]),
    # ---- Measure relays the summary; it becomes cautions ----
    ("the Measure relay is not asked for the summary",
     ", and summary: the JSON's \"summary\" object copied field by field (",
     ", and (",
     ["measure: the relay is asked for the summary"]),
    ("the Measure schema has no summary",
     "    summary: { ...MEASURE_SUMMARY_SCHEMA, description:",
     "    summaryX: { ...MEASURE_SUMMARY_SCHEMA, description:",
     ["measure: the relay is asked for the summary"]),
    ("a Measure relay that lost the summary is not retried",
     "m.clashOk !== true || !isObj(m.summary)",
     "m.clashOk !== true",
     ["cheapRelays: a Measure relay whose class check"]),
    ("a Measure relay whose class check failed is not retried (a Codex review, finding 4)",
     "m.ok !== true || m.clashOk !== true || ",
     "m.ok !== true || ",
     ["cheapRelays: a Measure relay whose class check"]),
    ("a sideways scroll in WebKit is silent",
     "if (isNum(s.webkitOverflowPx) && s.webkitOverflowPx > 0) owner.push(",
     "if (false) owner.push(",
     ["checks: a sideways scroll in WebKit"]),
    ("missing locked content is no user caution",
     "    owner.push(`Locked content from today's section is missing:",
     "    notes.push(`Locked content from today's section is missing:",
     ["checks: missing locked content"]),
    ("a locked item the Wildcard does not carry becomes a user caution",
     "if (lm.length && wild) notes.push(",
     "if (lm.length && false) notes.push(",
     ["checks: a locked item the Wildcard"]),
    ("a phone number split over two lines is silent",
     "if (isNum(s.telWrapped) && s.telWrapped > 0) owner.push(",
     "if (false) owner.push(",
     ["checks: a phone number split"]),
    ("an axe or focus finding does not demote verified",
     "    owner.push('The rendered checks found accessibility or script problems",
     "    notes.push('The rendered checks found accessibility or script problems",
     ["checks: an axe or focus finding"]),
    ("an axe or focus finding is not listed",
     "    if (xs.length) found.push(`${what}: ${xs.join('; ')}`)",
     "    if (false) found.push(`${what}: ${xs.join('; ')}`)",
     ["checks: an axe or focus finding"]),
    ("a check that did not run is silent in the engineer note",
     "    notes.push(`CHECKS THAT DID NOT RUN (not a pass)",
     "    void (`CHECKS THAT DID NOT RUN (not a pass)",
     ["checks: a check that did not run", "checks: WebKit, painted contrast and script syntax", "checks: a check whose error field",
      LT_ERROR]),
    ("a relay with no summary reads as clean",
     "  if (!isObj(s)) {\n    notes.push(",
     "  if (!isObj(s)) {\n    if (false) notes.push(",
     ["checks: a Measure relay that brought back no summary"]),
    ("the summary is never read",
     "  checkFindings(m.summary, wild, owner, notes)\n",
     "",
     ["checks:", LT_ERROR, LT_NOSUMMARY]),
    # ---- the compare manifest ----
    ("Keep as is is not the first choice",
     "const choices = [{ c: 'keep', kind: 'keep', name: 'Keep as is', text: 'No change.' }]",
     "const choices = []",
     ["manifest: Keep as is first", "manifest: Codex's take", "keys: an option keyed"]),
    ("a choice's c is not its option key",
     "const ch = { c: b.opt.key, kind:",
     "const ch = { c: 'opt-' + b.opt.key, kind:",
     ["wildcard: the compare page labels", "brand wildcard: its user note names", "callbackMaxPx: a callback 1,500",
      "notes: the compare page gets", "pitch: finalize sees", "manifest: Keep as is first", "manifest: a pitch is one plain line"]),
    ("_caution is attached to every option",
     "  if (b.pageCaution) ch._caution = plainLine(b.pageCaution)",
     "  ch._caution = plainLine(b.pageCaution)",
     ["manifest: Keep as is first", "callbackMaxPx: a callback 1,500", "clash: a collision is an engineer finding"]),
    ("the page caution carries the reviewer counts",
     "  if (b.pageCaution) ch._caution = plainLine(b.pageCaution)",
     "  if (b.ownerCaution) ch._caution = plainLine(b.ownerCaution)",
     ["notes: the compare page gets", "brand wildcard: its user note names"]),
    ("the page's kinds wording counts the problems",
     "  return `${defects.length === 1 ? 'a problem' : 'problems'} (${kinds.join(', ')})`",
     "  return `${defects.length} problems (${kinds.join(', ')})`",
     ["notes: the compare page gets", "brand wildcard: its user note names"]),
    ("fragment_file is not relative to compare.json's folder",
     "ch.fragment_file = `${SLUG}-options/opt-${b.opt.key}.html`",
     "ch.fragment_file = `${OPTS_DIR}/opt-${b.opt.key}.html`",
     ["manifest: Keep as is first"]),
    ("a pitch is not folded to one plain line",
     "text: plainLine(pitchOf(b)) }",
     "text: pitchOf(b) }",
     ["manifest: a pitch is one plain line"]),
    ("Codex's take is not the last choice",
     "if (codexChoice) choices.push(codexChoice)",
     "if (codexChoice) choices.splice(1, 0, codexChoice)",
     ["manifest: Keep as is first", "manifest: Codex's take"]),
    ("a Codex take with no call id is used anyway",
     "  if (!cx || typeof cx.folder !== 'string' || !cx.folder || typeof cx.call !== 'string' || !cx.call) {",
     "  if (!cx || typeof cx.folder !== 'string' || !cx.folder) {",
     ["codex: a Codex take with no call id"]),
    ("Codex's map key is written even when none was given",
     "    if (isObj(cx.map)) codexChoice.map = cx.map\n",
     "    codexChoice.map = isObj(cx.map) ? cx.map : null\n",
     ["codex: no map given"]),
    ("_so.at is written as null when absent",
     "if (a.at) so.at = String(a.at)",
     "so.at = a.at ? String(a.at) : null",
     ["manifest: replaceText stands in", "manifest: no null"]),
    ("replace_text rides along with replace_id",
     "else if (REPLACE_TEXT) so.replace_text = REPLACE_TEXT",
     "if (a.replaceText) so.replace_text = a.replaceText",
     ["manifest: replaceId wins"]),
    ("args.page is ignored",
     "const firstPage = a.page ? String(a.page) : referencePage()",
     "const firstPage = false ? String(a.page) : referencePage()",
     ["manifest: replaceId wins"]),
    ("an index page is not its folder's URL",
     "  if (rel.endsWith('/index.html')) return '/' + rel.slice(0, -'index.html'.length)\n",
     "",
     ["manifest: replaceText stands in"]),
    ("the docroot's own index page is not '/'",
     "  if (rel === 'index.html') return '/'\n",
     "",
     ["manifest: replaceText stands in"]),
    ("rollout_pages ignores args.rolloutPages",
     "so.rollout_pages = ROLLOUT_PAGES",
     "so.rollout_pages = 4",
     ["manifest: _so carries"]),
    ("the port wrap is not passed to the compare step",
     "if (PORT_WRAP) so.port_wrap = PORT_WRAP\n",
     "",
     ["portWrap: the compare manifest asks"]),
    ("the reference is not passed to the compare step",
     "if (REFERENCE) so.reference = REFERENCE\n",
     "",
     ["manifest: _so carries", "manifest: replaceText stands in", "project values: the compare page opens"]),
    ("the draft carries a base of its own",
     "  _so: so,\n}",
     "  _so: so,\n  base: null,\n}",
     ["manifest: title, lede, id", "manifest: no null"]),
    ("the relay's draft is not the compact JSON the digest was taken over",
     "const draftText = JSON.stringify(draft)",
     "const draftText = JSON.stringify(draft, null, 1)",
     ["digest: the relay is handed", "digest: compareDigest is FNV", "digest: 2-, 3- and 4-byte"]),
    ("the digest hashes a 2-byte character as one byte",
     "if(c<0x80)add(c);else if(c<0x800)",
     "if(c<0x100)add(c);else if(c<0x800)",
     ["digest: compareDigest is FNV", "digest: 2-, 3- and 4-byte"]),
    ("the digest gets a 3-byte character's lead byte wrong",
     "else if(c<0x10000){add(0xe0|(c>>12))",
     "else if(c<0x10000){add(0xe1|(c>>12))",
     ["digest: compareDigest is FNV", "digest: 2-, 3- and 4-byte"]),
    ("the digest gets a 4-byte character's lead byte wrong",
     "else{add(0xf0|(c>>18))",
     "else{add(0xf8|(c>>18))",
     ["digest: compareDigest is FNV", "digest: 2-, 3- and 4-byte"]),
    ("the digest is not kept unsigned",
     "h=Math.imul(h,0x01000193)>>>0",
     "h=Math.imul(h,0x01000193)",
     ["digest: compareDigest is FNV", "digest: 2-, 3- and 4-byte"]),
    ("the relay is handed a re-typed draft",
     "${draftText}\n-----END DRAFT-----",
     "${JSON.stringify(draft, null, 1)}\n-----END DRAFT-----",
     ["digest: the relay is handed"]),
    ("the relay's command carries no digest",
     " --digest ${digest} --out \"${COMPARE_FILE}\"`",
     " --out \"${COMPARE_FILE}\"`",
     ["digest: the relay runs", "relay refused"]),
    ("the relay is not told what a refusal looks like",
     "If it prints a line starting \"SECTION-OPTIONS-COMPARE REFUSED\" instead, set ok=false and put that whole line in note. ",
     "",
     ["digest: the relay runs"]),
    ("the compare step runs with nothing to replace",
     "const compareSkipped = !REPLACE_ID && !REPLACE_TEXT\n",
     "const compareSkipped = false\n",
     ["skip:", LT_SKIP]),
    ("a skipped compare step is not logged",
     "  log(`section-options: compare page SKIPPED",
     "  void (`section-options: compare page SKIPPED",
     ["skip:", LT_SKIP]),
    ("a failed relay reads as compare.json written",
     "const compareOk = compareSkipped ? null : !!(compare && compare.ok === true)",
     "const compareOk = compareSkipped ? null : !!compare",
     ["relay refused", "portWrap: a compare step that did not complete", "relay crashed"]),
    ("a failed relay does not hand the main thread the manifest",
     "write JSON.stringify(result.compareManifest) exactly to ${COMPARE_DRAFT}, run ${compareCmd(compareDigest)}, fix what it refuses, then",
     "re-run the workflow, then",
     ["relay refused"]),
    ("a failed relay is not logged",
     "if (compare && !compareOk) log(",
     "if (false) log(",
     ["relay refused"]),
    ("the compare relay is not crash-safe",
     "  compare = await safeAgent(",
     "  compare = await (async (p, o, f, run) => run(p, o))(",
     ["relay crashed"]),
    ("the compare relay skips the cheapRelays path",
     "    (p, o) => relayAgent(p, o, compareRelayFailed))",
     "    undefined)",
     ["cheapRelays on:", "cheapRelays: a relay that reports failure", "cheapRelays: a compare relay with no boolean ok"]),
    ("a compare reply with no boolean ok is not a failed relay",
     "const compareRelayFailed = (r) => !r || typeof r.ok !== 'boolean'",
     "const compareRelayFailed = (r) => !r",
     ["cheapRelays: a compare relay with no boolean ok"]),
    ("the lede carries HTML entities again",
     "introClaim = `${SAME_BEHAVIOUR} (${SAME_CONTRACT}); only the layout and feel differ.`",
     "introClaim = `${SAME_BEHAVIOUR} (${SAME_CONTRACT}) &mdash; only the layout &amp; feel differ.`",
     ["plain text:"]),
    ("the reserved choice ids are not reserved",
     "const RESERVED_KEYS = ['keep', 'codex']",
     "const RESERVED_KEYS = []",
     ["keys: an option keyed"]),
    # ---- carried over from the original project's battery ----
    ("the title is the section brief verbatim",
     "const TITLE = shortTitle(a.title, SECTION)",
     "const TITLE = SECTION",
     ["no args.title: the compare page heading", "no args.title: the lede", "args.title wins", "title: an emoji at the 60-character cut"]),
    ("the contract warning is keyed on the status label again",
     "const contractAtRisk = regularShown.filter(",
     "const contractAtRisk = (() => flaggedShown)(",
     ["intact but flagged", "one payload break"]),
    ("verify item 5 loses the whole split-sentence clause", SPLIT_HEAD + SPLIT_I + SPLIT_II + "; ", "",
     SPLIT_CASES_I + SPLIT_CASES_II),
    ("the split-sentence clause loses part (i), the dangling pronoun/connector check", SPLIT_I, "", SPLIT_CASES_I),
    ("the split-sentence clause loses part (ii), the lost/changed hedge check", SPLIT_II, "", SPLIT_CASES_II),
    ("the context block loses the PRODUCT.md, DESIGN.md and craft-floor digests",
     "\n- Product context (${PRODUCT_FILE}): ${ctx.productContext}\n- Visual baseline (${DESIGN_MD}): "
     "${ctx.designBaseline}\n- Impeccable craft floor: ${ctx.craftFloor}",
     "",
     ["impeccable context: the PRODUCT.md, DESIGN.md and craft-floor digests reach"]),
    ("the context block loses the precedence clause",
     "\nPRECEDENCE: the design-system rules${CRIT ?",
     "\nthe design-system rules${CRIT ?",
     ["impeccable context: every design and verify prompt carries the precedence clause"]),
    ("the stage-0 reader is no longer told to open PRODUCT.md",
     "- ${PRODUCT_FILE} at the repo root — product truth",
     "- (product file skipped) — product truth",
     ["impeccable context: the stage-0 reader", "impeccable context: a project that names its own"]),
    ("the context reader is not crash-safe (F2b)",
     "const ctx = await safeAgent(",
     "const ctx = await (async (p, o) => agent(p, o))(",
     ["a THROWN design-context reader", "the run still builds"]),
    ("the context reader goes back to the type that loads the rulebook",
     "phase: 'Context', model: MODEL, agentType: 'lean-reader', schema: CONTEXT_SCHEMA",
     "phase: 'Context', model: MODEL, agentType: 'general-purpose', schema: CONTEXT_SCHEMA",
     ["cheaper reader: the context reader is dispatched"]),
    ("the context reader loses its model pin",
     "phase: 'Context', model: MODEL, agentType: 'lean-reader'",
     "phase: 'Context', agentType: 'lean-reader'",
     ["cheaper reader: the context reader is dispatched", "cheaper reader: a run's model pin"]),
    ("the reader is told to ask a shell for the home path again",
     "impeccable's craft floor. Open it at exactly this path.",
     "impeccable's craft floor. Resolve ~ yourself (run \\`echo $HOME\\` in Bash).",
     ["cheaper reader: the reader is told to run nothing"]),
    ("the home path never reaches the craft floor",
     "const CRAFT_FLOOR_PATH = String(CRAFT_FLOOR).replace(/^~(?=[\\\\/])/, () => HOME_DIR || '~')",
     "const CRAFT_FLOOR_PATH = String(CRAFT_FLOOR)",
     ["cheaper reader: the craft floor reaches", "cheaper reader: a Windows home"]),
    ("a block with no home breaks the craft floor path",
     "() => HOME_DIR || '~')",
     "() => HOME_DIR)",
     ["cheaper reader: a block with no home", "impeccable context: the stage-0 reader"]),
    ("the home path is put in front of a path the project named",
     "const CRAFT_FLOOR_PATH = String(CRAFT_FLOOR).replace(/^~(?=[\\\\/])/, () => HOME_DIR || '~')",
     "const CRAFT_FLOOR_PATH = HOME_DIR ? HOME_DIR + '/' + String(CRAFT_FLOOR).replace(/^~[\\\\/]/, '') : String(CRAFT_FLOOR)",
     ["cheaper reader: a craft floor path that does not start with ~"]),
    ("a Windows home keeps its backslashes",
     "ST.home.trim().replace(/\\\\/g, '/').replace(/\\/+$/, '')",
     "ST.home.trim().replace(/\\/+$/, '')",
     ["cheaper reader: a Windows home"]),
    ("a home's trailing slash doubles in the path",
     "ST.home.trim().replace(/\\\\/g, '/').replace(/\\/+$/, '')",
     "ST.home.trim().replace(/\\\\/g, '/')",
     ["cheaper reader: a Windows home"]),
    ("a verifier moves to the read-only type with the reader",
     "phase: 'Verify', agentType: 'general-purpose', model: MODEL",
     "phase: 'Verify', agentType: 'lean-reader', model: MODEL",
     ["cheaper reader: only the reader moved"]),
    ("the wildcard designer gets the regular house-style prompt",
     "(opt) => agent(opt.wildcard ? wildcardDesignPrompt(opt) : `You are",
     "(opt) => agent(`You are",
     ["wildcard: the concept-seed challenger", "wildcard: its designer is told", "wildcard: its designer gets NO house-style",
      "wildcard: its designer keeps true facts", "wildcard: a regular option keyed", "brand wildcard: rule 5",
      "brand wildcard: its designer is told the look never costs", "no leak (positive control)", PM_DESIGN]),
    ("the house-style digests leak into the wildcard designer's prompt",
     "${wildcardContext}${taskClause}${inArticleClause}",
     "${contextBlock}${taskClause}${inArticleClause}",
     ["wildcard: its designer gets NO house-style"]),
    ("the wildcard designer is not told the house layout exists",
     "The house layout exists: ${WILDCARD_HOUSE}. Deliberately do something else. ",
     "",
     ["wildcard: its designer is told"]),
    ("the concept-seed challenger never reaches the wildcard designer",
     "${WILDCARD_SEED}${opt.brief ?",
     "${opt.brief ?",
     ["wildcard: the concept-seed challenger", "wildcard: a regular option keyed"]),
    ("a wildcard with no seed is built anyway",
     "const WILDCARD_ON = !!(WILDCARD_ARG && WILDCARD_SEED && WC)",
     "const WILDCARD_ON = !!(WILDCARD_ARG && WC)",
     ["wildcard: no seed"]),
    ("the wildcard's regulated clause is dropped",
     "2. REGULATED-CLAIMS AND LEGAL GUARDRAILS:${regulatedClause || ' (no regulated claims in this section: make none)'}",
     "2. REGULATED-CLAIMS AND LEGAL GUARDRAILS: (none)",
     ["wildcard: its designer keeps true facts"]),
    ("the wildcard verify uses the regular theme-checking prompt",
     "return agent(opt.wildcard ? wildcardVerifyPrompt(prev, opt) : `You are an ADVERSARIAL",
     "return agent(`You are an ADVERSARIAL",
     ["wildcard: its verify skips", "brand wildcard: its verify checks every painted colour",
      "brand wildcard: its verify checks the reader-first rule", PM_VERIFY]),
    ("theme defects reach the wildcard's finalize",
     "return (opt || (b && b.opt) || {}).wildcard ? all.filter((d) => !(d && d.category === 'theme')) : all",
     "return all",
     ["wildcard: a theme defect", "brand wildcard: its palette and reader defects reach", "brand wildcard: its user note names"]),
    ("the wildcard finalize may pull it back to the house layout",
     WILD_FINALIZE,
     "Fix only the defects listed.",
     ["wildcard: its finalize is told", "brand wildcard: its finalize no longer protects", PM_FINAL]),
    ("the old palette-dropping paragraph is back in the wildcard designer's prompt",
     "Open to you: layout, section order, type, graphics, interaction, and which of the section's facts you carry here "
     "(the rest of the page still carries the others). Fixed: ${PALETTE_BY_PROJECT ? \"the project's colour rule\" : 'the brand colours'} and the reader's time (rules 5 and 6 below).",
     "Do not reproduce that palette, those faces used that way, sandstone callouts, that label look or the fullspan layout. "
     "Everything about the look is open to you: palette, type, layout, section order, word count, and which of the "
     "section's facts you carry here (the rest of the page still carries the others).",
     ["brand wildcard: the captured design prompt no longer tells it to drop the palette", PM_DESIGN]),
    ("the wildcard designer loses the brand-colour rule",
     "\n5. ${WILDCARD_PALETTE}",
     "",
     ["brand wildcard: rule 5"]),
    ("the wildcard designer loses the reader-first rule",
     "\n6. ${WILDCARD_READER}",
     "",
     ["brand wildcard: its designer is told the look never costs"]),
    ("the wildcard verify loses the brand-colour check",
     "\n7. BRAND COLOUR (category palette): open",
     "\n7. COLOUR NOTE: open",
     ["brand wildcard: its verify checks every painted colour"]),
    ("the wildcard verify loses the project's palette tokens",
     "${PALETTE_TOKENS.length ? ` The brand tokens: ${PALETTE_TOKENS.join(', ')}.` : ''}",
     "",
     ["brand wildcard: its verify checks every painted colour"]),
    ("the wildcard verify loses the reader-first check",
     "\n8. THE READER BEFORE THE LOOK (category reader): a word",
     "\n8. READER NOTE: a word",
     ["brand wildcard: its verify checks the reader-first rule"]),
    ("the wildcard verify gets the regular schema (no palette or reader category)",
     "schema: opt.wildcard ? WILDCARD_VERIFY_SCHEMA : VERIFY_SCHEMA })",
     "schema: VERIFY_SCHEMA })",
     ["brand wildcard: only the wildcard's verify schema"]),
    ("the wildcard schema aliases the regular one (its categories leak into every verify)",
     "const WILDCARD_VERIFY_SCHEMA = JSON.parse(JSON.stringify(VERIFY_SCHEMA))",
     "const WILDCARD_VERIFY_SCHEMA = VERIFY_SCHEMA",
     ["brand wildcard: only the wildcard's verify schema"]),
    ("the wildcard's palette defects are dropped with the theme ones",
     "all.filter((d) => !(d && d.category === 'theme'))",
     "all.filter((d) => !(d && (d.category === 'theme' || d.category === 'palette')))",
     ["brand wildcard: its palette and reader defects reach", "brand wildcard: its user note names"]),
    ("the wildcard finalize still protects a non-brand palette",
     "Do NOT restore the site's house layout (${WILDCARD_HOUSE}) or its",
     "Do NOT restore the site's palette, house layout (${WILDCARD_HOUSE}) or its",
     ["brand wildcard: its finalize no longer protects", "wildcard: its finalize is told"]),
    ("the skipped house-layout findings are not listed for the porter",
     "    if (skipped.length) b.integrationNotes = ",
     "    if (false) b.integrationNotes = ",
     ["brand wildcard: a theme finding its finalize never saw"]),
    ("a palette finding has no plain word in the user note",
     "  palette: 'brand colour', reader: 'slows the reader',",
     "  reader: 'slows the reader',",
     ["brand wildcard: its user note names"]),
    ("the lede says the Wildcard drops the house style again",
     "keeps the brand colours but leaves the house layout on purpose, and may leave",
     "drops the site's house style on purpose and may leave",
     ["wildcard: the lede says"]),
    # ---- the user, 2026-12-13: the wildcard block's palette_mode ("tokens" by default, "project" opt-in) ----
    # PM_BYTES is the byte-identity check (no field renders as "tokens" does, and not as "project"); PM_VERIFY is the
    # acceptance check (the main fixture's 2026-12-13 block with "project": item 7 quotes its palette text, no token-only sentence).
    # Under a gate forced on, the two brand wildcard cases die beside PM_BYTES: they read wildArgs, the main fixture's block with no
    # palette_mode, and they are the token-only rule's own guards. No other case reads a palette_mode run.
    ("palette mode: the opt-in is on for every wildcard block (a block with no palette_mode loses the token-only rule)",
     PALETTE_GATE,
     "const PALETTE_BY_PROJECT = !!WC",
     [PM_BYTES, "brand wildcard: its verify checks every painted colour", "brand wildcard: its finalize no longer protects"]),
    ("palette mode: palette_mode left out reads as \"project\" (the opt-in became an opt-out)",
     "T.wildcard.palette_mode !== undefined ? T.wildcard.palette_mode : 'tokens'",
     "T.wildcard.palette_mode !== undefined ? T.wildcard.palette_mode : 'project'",
     [PM_BYTES, "brand wildcard: its verify checks every painted colour", "brand wildcard: its finalize no longer protects"]),
    ("palette mode: the opt-in is off (palette_mode \"project\" still renders the token-only rule)",
     PALETTE_GATE,
     "const PALETTE_BY_PROJECT = false",
     [PM_VERIFY, PM_DESIGN, PM_FINAL, PM_BYTES]),
    ("palette mode: verify item 7 ignores palette_mode (the token-only sentence and the token list stay)",
     "dither and pattern fills). ${PALETTE_BY_PROJECT ? ",
     "dither and pattern fills). ${false ? ",
     [PM_VERIFY]),
    ("palette mode: the verify's intro still tells a \"project\" Wildcard to paint in the brand palette",
     "it must paint ${PALETTE_BY_PROJECT ? ",
     "it must paint ${false ? ",
     [PM_VERIFY]),
    ("palette mode: the designer is still told to carry its seed's palette into the brand colours",
     "with its palette carried ${PALETTE_BY_PROJECT ? ",
     "with its palette carried ${false ? ",
     [PM_DESIGN]),
    ("palette mode: the designer is still told the brand colours are what stays fixed",
     "Fixed: ${PALETTE_BY_PROJECT ? ",
     "Fixed: ${false ? ",
     [PM_DESIGN]),
    ("palette mode: the designer still opens DESIGN.md only for its colour tokens",
     "only for ${PALETTE_BY_PROJECT ? ",
     "only for ${false ? ",
     [PM_DESIGN]),
    ("palette mode: finalize still fixes a \"project\" palette defect with the nearest token",
     "It keeps ${PALETTE_BY_PROJECT ? `the project's colour rule",
     "It keeps ${false ? `the project's colour rule",
     [PM_FINAL]),
    ("palette mode: an unknown palette_mode is not refused",
     ": !PALETTE_MODES.includes(PALETTE_MODE) ? ",
     ": false ? ",
     [PM_REFUSE]),
    ("the brand-colour rule leaks into the regular designers' prompts",
     "${contextBlock}${taskClause}${regulatedClause}${notesClause}${inArticleClause}",
     "${contextBlock}${taskClause}${regulatedClause}${notesClause}${inArticleClause}\n${WILDCARD_PALETTE}",
     ["brand wildcard: the regular options' prompts"]),
    ("a regular verify prompt changes when the wildcard is on",
     "6. CONSOLE: any JS that would throw (null refs, missing elements) on load?",
     "6. CONSOLE: any JS that would throw (null refs, missing elements) on load?${WILDCARD_ON ? ' ' : ''}",
     ["brand wildcard: the regular options' prompts"]),
    ("the wildcard is labelled Option W",
     "const tagOf = (b) => (b.opt.wildcard ? 'Wildcard' : `Option ${b.opt.key.toUpperCase()}`)",
     "const tagOf = (b) => `Option ${b.opt.key.toUpperCase()}`",
     ["wildcard: the compare page labels"]),
    ("the lede says nothing about the wildcard",
     "${introClaim}${wildIntro}${anySpam}",
     "${introClaim}${anySpam}",
     ["wildcard: the lede says"]),
    ("the wildcard's key is not reserved",
     "const seenKeys = new Set(WILDCARD_ON ? [...RESERVED_KEYS, WILDCARD_KEY] : RESERVED_KEYS)",
     "const seenKeys = new Set(RESERVED_KEYS)",
     ["wildcard: a regular option keyed"]),
    ("the measure command loses --in-article",
     "--key ${key}${IN_ARTICLE ? ' --in-article' : ''}",
     "--key ${key}",
     ["measure: one Measure agent"]),
    ("a callback past callbackMaxPx raises no caution (the queue item's RED)",
     "} else if (CALLBACK_MAX && r.callbackPx > CALLBACK_MAX) {",
     "} else if (false) {",
     ["callbackMaxPx: a callback 1,500", "callbackMaxPx: a clean-verify option over the limit"]),
    ("a missing callback (-1) reads as a pass",
     "    if (r.callbackPx < 0) {\n      if (CALLBACK_MAX || wild)",
     "    if (false) {\n      if (CALLBACK_MAX || wild)",
     ["callbackMaxPx: no visible callback (-1)"]),
    ("a crashed Measure stage is silent to the user",
     "    if (CALLBACK_MAX || wild) owner.push('Where its call and callback links land was not measured.')\n",
     "",
     ["measure: a crashed Measure stage"]),
    ("the wildcard's missing call link is silent",
     "    if (wild && r.telPx < 0) owner.push(`No call link shows on ${screenOf(w)} (${w}px).`)\n",
     "",
     ["measure: a wildcard with no visible call link"]),
    ("text under 12px is silent",
     "    if (r.minFontPx > 0 && r.minFontPx < 12) owner.push(",
     "    if (false) owner.push(",
     ["measure: text under 12px"]),
    ("a sideways scroll is silent",
     "    if (r.overflowPx > 0) owner.push(",
     "    if (false) owner.push(",
     ["measure: a sideways scroll"]),
    ("an option with a measured caution stays verified",
     "      if (b.status === 'verified') b.status = 'caution'\n",
     "",
     ["callbackMaxPx: a clean-verify option over the limit", "checks: a sideways scroll in WebKit", "checks: an axe or focus finding",
      "checks: a check that did not run", "checks: WebKit, painted contrast and script syntax", "checks: a check whose error field",
      "checks: a Measure relay that brought back no summary", "checks: a crashed Measure stage", "checks: text under 12px in WebKit",
      LT_ERROR]),
    ("designers are not offered the private renderer",
     "any risks you want the verifier to scrutinize).${renderClause(opt.key)}`",
     "any risks you want the verifier to scrutinize).`",
     ["render: designers and verifiers", "project values: the callback selector"]),
    ("the Measure relay loses the class-clash command",
     "${measureCmd(opt.key, false)}\n\n${clashCmd(opt.key)}\n",
     "${measureCmd(opt.key, false)}\n",
     ["clash: the Measure relay runs", "commands: every helper"]),
    ("a collision (or an unchecked clash) never reaches the engineer note",
     "    if (cf.notes.length) b.integrationNotes = [b.integrationNotes, ...cf.notes].filter(Boolean).join(' ')\n",
     "",
     ["clash: a collision is named", "clash: a clash check that failed"]),
    ("a clash check that failed reads as no collisions",
     "  if (!m || m.clashOk !== true || !Array.isArray(m.collisions)) {",
     "  if (!m || !Array.isArray(m.collisions)) {",
     ["clash: a clash check that failed"]),
    ("the run's summary drops classCollisions",
     "for (const b of shown) if (Array.isArray(b.collisions) && b.collisions.length) classCollisions[b.opt.key] = b.collisions\n",
     "",
     ["clash: a collision is named"]),
    ("the per-option note goes back to the stock sentence",
     "b.ownerCaution = `Review found ${found}; all were fixed, and the fixes have not been re-checked.`",
     "b.ownerCaution = 'Issues were found and fixed; the fix has not been re-checked.'",
     ["notes: the per-option note", "brand wildcard: its user note names"]),
    ("a non-form section is read as a form section",
     "(/\\bnon-form\\b|\\bno form\\b/i.test(PRESERVE) ? false : ",
     "(false ? false : ",
     ["intro: a non-form section"]),
    ("the corrected pitch never reaches the page",
     "const pitchOf = (b) => (b.finalize && typeof b.finalize.pitch === 'string' && b.finalize.pitch.trim()) || b.design.pitch",
     "const pitchOf = (b) => b.design.pitch",
     ["pitch: finalize sees the pitch"]),
    ("finalize is not shown the pitch",
     "THE PITCH the user reads on the compare page, as the designer wrote it: \"${prev.design.pitch || ''}\".",
     "THE PITCH:",
     ["pitch: finalize sees the pitch"]),
    ("cheapRelays is ignored (relays never run as Explore)",
     "const CHEAP_RELAYS = a.cheapRelays === true",
     "const CHEAP_RELAYS = false",
     ["cheapRelays on:", "cheapRelays: a relay that reports failure", "cheapRelays: a Measure relay whose class check",
      "cheapRelays: a compare relay with no boolean ok"]),
    ("cheapRelays is forced on (the default call changes)",
     "const CHEAP_RELAYS = a.cheapRelays === true",
     "const CHEAP_RELAYS = true",
     ["cheapRelays off or absent"]),
    ("a failed Explore relay gets no default-type retry",
     "  return agent(prompt, opts) // the one default-type retry",
     "  return r // the one default-type retry",
     ["cheapRelays: a relay that reports failure", "cheapRelays: a Measure relay whose class check",
      "cheapRelays: a compare relay with no boolean ok"]),
    ("Measure renders a portWrap option at the in-article width again (no --port-wrap)",
     "${PORT_WRAP ? ` --port-wrap ${PORT_WRAP}` : ''}${REFERENCE ? ` --reference",
     "${REFERENCE ? ` --reference",
     ["portWrap: Measure and the verifier's renderer"]),
    ("the renderer no longer says it renders at the port width",
     "${PW ? ` at the width it will ship at (the port gives the page's .${PW.host} the class .${PW.add}"
     "${PW.remove ? ` and removes its ${PW.remove}` : ''}${PW.note ? `: ${PW.note}` : ''})` : ''}",
     "",
     ["portWrap: Measure and the verifier's renderer"]),
    ("a compare step that did not complete, or a page with no host, reads as widened",
     "widened: portWrapped, unhosted:",
     "widened: true, unhosted:",
     ["portWrap: a compare step that did not complete", "portWrap: a shown page with no host"]),
    ("an unknown portWrap runs anyway (at the narrow width)",
     "if (PORT_WRAP && !PW) {",
     "if (false) {",
     ["portWrap: an unknown value"]),
    ("portWrap is looked up on the object, so an Object prototype name passes",
     "const PW = PORT_WRAP_NAMES.includes(PORT_WRAP) ? PORT_WRAPS[PORT_WRAP] : null",
     "const PW = PORT_WRAPS[PORT_WRAP] || null",
     ["portWrap: an unknown value"]),
    ("the engineer note does not name the measured link by its words",
     "const said = typeof r.callbackText === 'string' && r.callbackText ?",
     "const said = false ?",
     ["callback by its words: the engineer note"]),
    ("the engineer note does not list the other links with the callback's href (the Verify button)",
     "const otherNote = others.length ?",
     "const otherNote = false ?",
     ["callback by its words: the engineer note"]),
    ("the Measure relay is not asked for callbackText and callbackLinks",
     "callbackPx, callbackText, callbackLinks (each {text, px}), telPx",
     "callbackPx, telPx",
     ["callback by its words: the Measure relay"]),
    ("the canon-vs-contract tail is dropped from the regulated clause (#211)",
     " Do NOT unilaterally rewrite a value the LOCKED FUNCTION CONTRACT pins verbatim — list that canon-vs-contract "
     "conflict in selfReportedRisks so the verifier raises it to the user.",
     "",
     ["regulated:true design prompt routes"]),
    ("the verifier loses the owning-source cross-check (#211)",
     "AND ${canonCheck} If the designer's",
     "AND If the designer's",
     ["regulated:true verify prompt compares", "regulated:true verify prompt emits", "project values: the regulated clause"]),
    ("finalize may auto-apply a user-reconcile defect (#211)",
     "A defect whose fix says it must NOT be auto-applied",
     "A defect whose fix says so",
     ["regulated:true finalize prompt"]),
    ("the regulated clause is no longer regulated-gated",
     "const regulatedClause = REGULATED ? ",
     "const regulatedClause = true ? ",
     ["regulated:false design prompt", "defaults: with no regulated block"]),
    ('(finding 6) a check that could not run leaves the option verified',
     '    owner.push(couldNotRun(nr.map((x) => x[0])))',
     '    notes.push(couldNotRun(nr.map((x) => x[0])))',
     ['checks: a check that did not run', 'checks: WebKit, painted contrast and script syntax', 'checks: a check whose error field',
      LT_ERROR]),
    ('(finding 3) painted contrast that could not run is not a check that did not run',
     "    ['painted contrast', 'painted contrast', s.contrastPaintedError], ",
     '    ',
     ['checks: WebKit, painted contrast and script syntax', 'checks: a check whose error field']),
    ('(finding 6) an error field missing from the summary reads as a check that ran',
     "const nr = notRun.filter((x) => typeof x[2] !== 'string' || x[2])",
     "const nr = notRun.filter((x) => typeof x[2] === 'string' && x[2])",
     ['checks: a check whose error field']),
    ('(finding 6) the locked-content check counts as not run with no reference to check against',
     "  if (LOCKED_ON) notRun.push(['locked content', 'locked content', s.lockedError])",
     "  notRun.push(['locked content', 'locked content', s.lockedError])",
     ['checks: with no reference the locked-content check']),
    ('(finding 6) a Measure relay with no summary leaves the option verified',
     'the Measure relay brought back no summary`)\n    owner.push(couldNotRun(finalCheckNames()))\n',
     'the Measure relay brought back no summary`)\n',
     ['checks: a Measure relay that brought back no summary', LT_NOSUMMARY]),
    ('(finding 6) a crashed Measure stage leaves the option verified',
     "land was not measured.')\n    owner.push(couldNotRun(finalCheckNames()))\n",
     "land was not measured.')\n",
     ['checks: a crashed Measure stage']),
    ('(finding 6) measure:false leaves every option verified',
     "none of the final rendered checks ran')\n    owner.push(couldNotRun(finalCheckNames()))\n",
     "none of the final rendered checks ran')\n",
     ['checks: a crashed Measure stage']),
    ('(finding 6) the could-not-run line counts the checks',
     "const couldNotRun = (names) => `Some final checks could not run (${names.join(', ')}); see the run report.`",
     'const couldNotRun = (names) => `Some final checks could not run (${names.length} of them); see the run report.`',
     ['checks: a check that did not run', 'checks: WebKit, painted contrast and script syntax', 'checks: a Measure relay that brought back no summary', 'checks: a crashed Measure stage',
      LT_ERROR, LT_NOSUMMARY]),
    ('(finding 7) text under 12px in WebKit is silent',
     'if (isNum(s.webkitMinFontPx) && s.webkitMinFontPx > 0 && s.webkitMinFontPx < 12) owner.push(',
     'if (false) owner.push(',
     ['checks: text under 12px in WebKit']),
    ("(finding 7) WebKit's 0 (no visible text) reads as 0px text",
     's.webkitMinFontPx > 0 && s.webkitMinFontPx < 12',
     's.webkitMinFontPx >= 0 && s.webkitMinFontPx < 12',
     ['checks: text under 12px in WebKit']),
    ('(finding 8) locked content missing from the final fragment does not put the contract at risk',
     ' || lockedMissingOf(b).length > 0 || !!lockedErrorOf(b))',
     ' || !!lockedErrorOf(b))',
     ['locked content missing in the final fragment']),
    ("(finding 8) an option missing locked content is said to have failed the verifier's check",
     "? ' is missing locked content' :",
     "? ' FAILED the content check' :",
     ['locked content missing in the final fragment']),
    # Codex 20261112-112025-029ba3 #3: a final locked-content check that gave no verdict is not a pass in the lede.
    ('(Codex 029ba3 #3) a locked check that gave no verdict does not put the contract at risk',
     ' || !!lockedErrorOf(b))',
     ')',
     ['locked content unchecked: a final locked-content check that gave no verdict']),
    ('(Codex 029ba3 #3) a lockedError counts even with the locked check off',
     '  return LOCKED_ON && s && typeof s.lockedError',
     '  return s && typeof s.lockedError',
     ['locked content unchecked: a check that gave its verdict, or one that is off']),
    ('(finding 5) a page with no host still reads as widened',
     'const portWrapped = !!PW && compareOk === true && Array.isArray(portWrapUnhosted) && portWrapUnhosted.length === 0',
     'const portWrapped = !!PW && compareOk === true',
     ['portWrap: a shown page with no host']),
    ('(finding 5) no host report at all reads as every page hosted',
     '&& Array.isArray(portWrapUnhosted) && portWrapUnhosted.length === 0',
     '&& (portWrapUnhosted || []).length === 0',
     ['portWrap: a shown page with no host']),
    ('(finding 5) an unhosted page is not logged',
     'if (portWrapWarning) log(',
     'if (false) log(',
     ['portWrap: a shown page with no host']),
    ('(finding 5) an unhosted page is not in compareWarnings',
     ', ...(portWrapWarning ? [portWrapWarning] : [])]',
     ']',
     ['portWrap: a shown page with no host']),
    ('(finding 5) nextStep does not tell the user about an unhosted page',
     "${portWrapWarning ? ` Tell the user first: ${portWrapWarning}.` : ''}",
     '',
     ['portWrap: a shown page with no host']),
    ('(finding 5) the compare relay is not asked for portWrapUnhosted',
     'checkTail, serve and portWrapUnhosted (left out when the line has null or no such field)',
     'checkTail and serve',
     ['portWrap: result.portWrap names']),
    ('(finding 9) the title is cut by UTF-16 unit again',
     "const cut = cps.slice(0, 60).join('')",
     'const cut = first.slice(0, 60)',
     ['title: an emoji at the 60-character cut']),
    ('(finding 9) the empty-clause fallback is cut by UTF-16 unit again',
     "return first || Array.from(s).slice(0, 60).join('')",
     'return first || s.slice(0, 60)',
     ['title: an emoji at the 60-character cut']),
    ('(finding 3) the verifier is not told a painted-contrast error means the check did not run',
     'A non-empty axeError, webkitError, contrastPaintedError, scriptError',
     'A non-empty axeError, webkitError, scriptError',
     ['checks first: the regular verifier']),
    ('(finding 3) the Measure schema does not require contrastPaintedError',
     "'contrastPaintedLow', 'contrastPaintedError', 'focusUnreached'",
     "'contrastPaintedLow', 'focusUnreached'",
     ['measure: the relay is asked for the summary']),
    ('(finding 3) the Measure relay is not asked to copy contrastPaintedError',
     'contrastPaintedLow, contrastPaintedError, focusUnreached',
     'contrastPaintedLow, focusUnreached',
     ['measure: the relay is asked for the summary']),
    ('(finding 3) a field the measure JSON does not carry may be relayed as empty (a pass)',
     '; a string field the JSON does not carry is relayed as "NOT IN THE JSON", never as ""',
     '',
     ['measure: the relay is asked for the summary']),
    # A redundantly defended behaviour: the intro checks the content-check warning BEFORE the all-clean claim, AND a
    # missing locked item demotes the option. Either layer alone holds the lede (so each single-layer mutant above
    # leaves the lede case passing); this one removes both, as a list of (anchor, replacement) pairs.
    ("(finding 8) the all-clean claim outranks the contract warning, and a missing locked item does not demote",
     [("} else if (contractAtRisk.length) {", "} else if (contractAtRisk.length && !allClean) {"),
      ("    owner.push(`Locked content from today's section is missing:", "    notes.push(`Locked content from today's section is missing:")],
     None,
     ["locked content missing in the final fragment", "checks: missing locked content"]),
    # ---- a section with no id: replaceTextFile turns the locked-content check on, lockWords locks its words ----
    ("locked-text W1: the measure command loses --locked-text-file",
     " --locked-text-file \"${REPLACE_TEXT_FILE}\"",
     "",
     ["locked by text: replaceTextFile with a reference and no replaceId puts"]),
    ("locked-text W2: the not-run branch goes back to REFERENCE && REPLACE_ID (the gate ignores replaceTextFile)",
     "  if (LOCKED_ON) notRun.push(['locked content', 'locked content', s.lockedError])",
     "  if (REFERENCE && REPLACE_ID) notRun.push(['locked content', 'locked content', s.lockedError])",
     ["locked by text: a Measure relay with a non-empty lockedError"]),
    ("locked-text W2b: the final check names go back to REFERENCE && REPLACE_ID",
     "...(LOCKED_ON ? ['locked content'] : [])]",
     "...(REFERENCE && REPLACE_ID ? ['locked content'] : [])]",
     ["locked by text: a Measure relay with no summary"]),
    ("locked-text W2c: the checks-first prompt goes back to REFERENCE && REPLACE_ID",
     "  const locked = LOCKED_ON\n",
     "  const locked = !!(REFERENCE && REPLACE_ID)\n",
     ["locked by text: the verifier is told"]),
    ("locked-text W3: the digest is taken without reading CRLF as LF",
     r"fnv1a32(REPLACE_TEXT.replace(/\r\n/g, '\n'))",
     "fnv1a32(REPLACE_TEXT)",
     ["locked digest: replaceText inline with replaceTextFile"]),
    ("locked-text W4: --lock-words is never passed",
     "${LOCKED_ON && LOCK_WORDS ? ' --lock-words' : ''}",
     "",
     ["locked words: lockWords puts --lock-words"]),
    ("locked-text W5: a replaceTextFile holding a double quote is not refused",
     "if (REPLACE_TEXT_FILE_BAD) {",
     "if (false) {",
     ["locked by text: a replaceTextFile holding"]),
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


def mutate(src, old, new):
    """The mutant bytes, or raise: every anchor must occur exactly once and the bytes must change. `old` is one
    anchor (with `new` its replacement) or a list of (anchor, replacement) pairs applied in order."""
    src_lf = src.replace(b"\r\n", b"\n")
    pairs = old if isinstance(old, (list, tuple)) else [(old, new)]
    mutant = src_lf
    for a, r in pairs:
        o, n = a.encode("utf-8"), r.encode("utf-8")
        c = mutant.count(o)
        if c != 1:
            raise LookupError("ANCHOR ERROR: %r occurs %d times in %s (need exactly 1)" % (a[:90], c, TARGET))
        before = mutant
        mutant = mutant.replace(o, n)
        if mutant == before:
            raise LookupError("NO-OP MUTANT: %r" % a[:90])
    return mutant


def run_copy(mut=None):
    """(verdict, rc, fails, passes, output) for one private copy; verdict is 'ran', 'anchor' or 'noparse'."""
    with sitetools.private_tree([TARGET_PATH, os.path.join(HERE, TEST)]) as sd:
        path = os.path.join(sd, TARGET)
        if mut:
            with open(path, "rb") as fh:
                src = fh.read()
            try:
                mutant = mutate(src, mut[0], mut[1])
            except LookupError as e:
                return "anchor", None, [], 0, str(e)
            with open(path, "wb") as fh:
                fh.write(mutant)
            chk = subprocess.run([NODE, "--check", path], capture_output=True, text=True, encoding="utf-8", errors="replace")
            if chk.returncode != 0:
                return "noparse", chk.returncode, [], 0, chk.stderr[-800:]
        env = dict(os.environ, SO_WORKFLOW=path)
        env.pop("SO_BASELINE", None)
        p = subprocess.run([NODE, os.path.join(sd, TEST)], capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=600, cwd=sd, env=env)
        lines = p.stdout.splitlines()
        fails = [ln.strip()[len("FAIL "):] for ln in lines if ln.strip().startswith("FAIL ")]
        passes = sum(1 for ln in lines if ln.strip().startswith("PASS "))
        return "ran", p.returncode, fails, passes, p.stdout + p.stderr


def main():
    if not NODE:
        print("result: node is not on PATH - no mutant verdict is possible")
        return 2
    rows, filtered = selected_rows()
    if not rows:
        print("result: 0/0 mutations killed (discriminating)%s; SO_MUTANTS SELECTED NO ROW" % filtered)
        return 2
    verdict, rc, fails, passes, out = run_copy()
    print("baseline (unmutated copy): rc=%s, %d pass / %d fail" % (rc, passes, len(fails)))
    if verdict != "ran" or rc != 0 or fails or passes == 0:
        print(out[-2500:])
        print("result: BASELINE NOT GREEN - no mutant verdict is meaningful")
        return 2
    # Ownership: every expected case must be a case the unmutated run prints (G#492: a name no run prints can never
    # FAIL, so the mutant would read NOT PROVEN while accusing a working guard).
    baseline_cases = [ln.strip()[len("PASS "):] for ln in out.splitlines() if ln.strip().startswith("PASS ")]
    orphans = sorted({e for _, _, _, expect in MUTANTS for e in expect if not any(c.startswith(e) for c in baseline_cases)})
    if orphans:
        print("ORPHAN expected case(s), printed by no baseline run: %s" % orphans)
        print("result: 0/%d mutations killed (discriminating); ORPHANED EXPECTATIONS" % len(MUTANTS))
        return 2
    killed = 0
    with concurrent.futures.ThreadPoolExecutor(max_workers=WORKERS) as pool:
        results = list(pool.map(lambda m: run_copy((m[1], m[2])), rows))
    for (name, old, new, expect), (verdict, rc, fails, passes, out) in zip(rows, results):
        if verdict == "anchor":
            print("  NOT PROVEN  %s: %s" % (name, out))
            continue
        if verdict == "noparse":
            print("  NOT PROVEN  %s: MUTANT DOES NOT PARSE (node --check): %s" % (name, out.strip()[-300:]))
            continue
        missing = [e for e in expect if not any(f.startswith(e) for f in fails)]
        extra = [f for f in fails if not any(f.startswith(e) for e in expect)]
        if rc != 0 and not missing and not extra:
            killed += 1
            print("  KILLED  %s -> FAIL: %s (%d case(s) failed, %d others pass)" % (name, "; ".join(expect), len(fails), passes))
        else:
            print("  NOT PROVEN  %s: rc=%s; expected-but-passing=%s; unexpected FAIL=%s" % (name, rc, missing, extra))
            if rc != 0 and not fails:
                print(out[-1500:])
    verdict, rc, fails, passes, out = run_copy()
    closing_ok = verdict == "ran" and rc == 0 and not fails and passes > 0
    print("closing baseline (unmutated copy): rc=%s, %d pass / %d fail" % (rc, passes, len(fails)))
    print("result: %d/%d mutations killed (discriminating)%s%s" % (killed, len(rows), filtered,
                                                                     "" if closing_ok else "; CLOSING BASELINE NOT GREEN"))
    return 0 if killed == len(rows) and closing_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
