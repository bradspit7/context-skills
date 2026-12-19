export const meta = {
  name: 'section-options',
  description: 'The /overdrive N-option-sandbox flow as a reusable ritual for any website project with a site-tools.json section-options block: fan N (2-4) parallel design treatments of ONE page section out to Opus designers, adversarially verify EACH option (a11y / no-JS / duplicate-control / payload-&-SEO-fidelity / voice / theme, starting from the deterministic checks) and PATCH the real defects, re-check them by rendering (axe-core, WebKit iPhone profiles, focus, painted contrast, locked content, callback position), then write compare.json for the shared compare-choices.py page (Keep as is first, each option applied to the real page, Codex last) so the user picks. Returns the compare.json path + per-option summary. User-pick + integration into the real page happen OUTSIDE this workflow.',
  whenToUse: 'When a section needs a real visual rethink and you want the user to choose between distinct treatments instead of iterating one guess. Each option is a self-contained, scoped fragment that keeps the section\'s LOCKED function verbatim (form endpoint + hidden fields + attribution class + anti-spam slot + every SEO keyword/data point), so the chosen one lifts straight into the page. The per-option adversarial verify is what caught + fixed a <legend>-a11y bug and a no-JS location desync before the user ever scrolled. Pass the project block: args.siteTools = the JSON `python "$HOME/.claude/site-tools/sitetools.py" args section-options` prints (the run refuses without it). Optional: a Wildcard option in the brand colours but free of the house layout (args.wildcard, seeded by impeccable concept-seed) and a callback-position limit the Measure stage enforces (args.callbackMaxPx). Run it per section once the design-variants skill has picked a direction; the BEFORE launch steps in this file\'s header come first (the user picks the structures; Codex runs beside it).',
  phases: [
    { title: 'Context', detail: 'stage-0 reader: inject the project\'s design system + its critical rule + PRODUCT.md / DESIGN.md / impeccable craft floor as CONTENT (#206)' },
    { title: 'Design', detail: 'one Opus designer per option -> writes a scoped fragment file' },
    { title: 'Verify', detail: 'one adversarial skeptic per option: the deterministic checks first, then a11y / no-JS / payload / voice / theme' },
    { title: 'Finalize', detail: 'apply the confirmed defects -> re-write the patched fragment' },
    { title: 'Harden', detail: 'deterministic in-article specificity-prefix transform per fragment (the project\'s in_article prefix, #161)' },
    { title: 'Measure', detail: 'deterministic render per option (section-options-measure.py): callback and call-link position at 390 and 1280, smallest text, sideways scroll, two-render stability, axe-core, painted contrast, focus, WebKit iPhone profiles, script syntax, locked content; plus the class-clash report (section-options-portsim.py --clash-only)' },
    { title: 'Assemble', detail: 'write compare.json for compare-choices.py (digest-checked by section-options-compare.py): Keep as is, each option on the real page(s) it would land on, Codex last' },
  ],
}

// ---------------------------------------------------------------------------
// The shared section-options workflow. It lives once in the tooling repo's workflows/ and the installer
// ("bootstrap") copies it into ~/.claude/workflows/ (user scope). A project's own .claude/workflows/section-options.js with the same
// meta.name REPLACES this one in Claude Code, so no project keeps a copy; the SITE TOOLS briefing line names a
// shadowing copy that comes back. Merged by capability (the user's rule, 2026-11-01: take the most capable
// version of each feature and lose nothing): one website project's copy (a superset of two other projects'
// identical August copies), plus the checks those two projects' October option rounds built by
// hand, folded into Verify and Measure; the user's page is the shared compare-choices.py page. A merge ledger
// (kept in the central tooling repo) records what came from where, what was dropped, and why.
// Guards: site-tools/tests/section-options.test.mjs and its
// mutation battery site-tools/tests/test-section-options-workflow-mutations.py.
//
// Distilled from two 2026-06-25/26 /overdrive runs on one site's location hubs (one section, the user picked B;
// the callback box, the user picked A). Both ran the same inline flow: 3 parallel Opus designers -> per-option
// adversarial verify (which caught + patched A's <legend>-not-first-child a11y bug and C's no-JS location
// desync + duplicate visible control BEFORE the user saw them) -> a comparison page -> user picks a letter.
//
// Invoke (per section, once design-variants has picked a direction; the Workflow sandbox has no filesystem, so the
// main thread reads the project block first):
//   python "$HOME/.claude/site-tools/sitetools.py" args section-options   ->  JSON {site, tool, home}
//   Workflow({ name: "section-options", args: { siteTools: <that JSON>, section, outDir, preserve, options, ... } })
//
// args = {
//   siteTools: object   // REQUIRED. {site, tool, home} from `sitetools.py args section-options`: the home directory, the
//                       //   project's docroot and sandbox folder (site) and its tools["section-options"] block (tool): design_context (the
//                       //   design-system, visual-prefs and voice files, PRODUCT.md / DESIGN.md, its critical rule),
//                       //   regulated (scope files, canon, rules), css_links, in_article (prefix + host chain),
//                       //   port_wraps, cta (callback selector and name), wildcard (house layout + palette, and its
//                       //   palette_mode: "tokens" or "project", the user, 2026-12-13). No block, no run: another
//                       //   project's values are never a default (one project's August copy was another's byte for
//                       //   byte, palette and legal rules included).
//   section:   string   // REQUIRED. Plain-English name of what's being redesigned,
//                       //   e.g. "the Request-a-callback box on the location hubs".
//   title:     string   // optional. Short user-facing name for the compare page and the result. Default: the first
//                       //   clause of `section`, capped at ~60 chars (a paragraph-long brief made a ten-line title).
//   slug:      string   // optional. Output filename stem (default "section").
//                       //   Fragments go in "<outDir>/<slug>-options/opt-<key>.html".
//   outDir:    string   // REQUIRED. Folder under the project's sandbox folder (site.sandbox_dir) to write into,
//                       //   e.g. "sandbox/location-hub". compare.json goes in "<outDir>/compare.json".
//   reference: string   // optional but STRONGLY recommended. The current/locked markup the designers study +
//                       //   must preserve function from, e.g. a docroot page. Pass an anchor hint in `section`.
//   page:      string   // optional. The real page's URL path on the site (e.g. "/locations/x.html"), the page each
//                       //   option is shown on. Default: `reference`'s path inside the docroot; a reference outside
//                       //   the docroot needs `page`.
//   replaceId: string   // REQUIRED for the compare page (or replaceText) and the locked-content check (or
//                       //   replaceTextFile). The id of the element on the real page that an option replaces (the
//                       //   section's own id); it wins over replaceText and replaceTextFile. Every docroot
//                       //   page carrying that id exactly once is a page a rollout would touch; up to rolloutPages of
//                       //   them become compare pages (section-options-compare.py lists them all).
//   replaceText: string // optional. An exact substring to replace instead of replaceId (compare-choices' replace_text).
//                       //   Inline it feeds the compare page only: the measure tool cannot read it (see replaceTextFile).
//   replaceTextFile: string // optional, used only with no replaceId. A file (repo-relative or absolute, run from the
//                       //   project root) holding the exact replaceText, e.g. a saved section-today.html. With
//                       //   `reference` it turns on the locked-content check for a section with no id: the measure
//                       //   tool finds that text in the reference (CRLF read as LF, exactly once, else "could not
//                       //   run"). Given with replaceText too, Measure checks the file still holds that text (its
//                       //   digest). Alone it skips the compare page (section-options-compare.py takes replace_text
//                       //   inline). A path holding ", a backtick, $ or a newline refuses the run (it goes in a shell
//                       //   command).
//   lockWords: boolean  // optional (default false). The locked-content check also locks the section's words: each
//                       //   heading, paragraph, list item and other text block (whitespace ignored), each link and
//                       //   each image (--lock-words). Without it a section with no form, call or mail link, anti-spam
//                       //   widget or structured data has nothing to check, and says so ("could not run").
//   at:        string   // optional. The CSS selector each compare frame scrolls to (default [id^="<replaceId>"]:
//                       //   options keep the id with their key appended).
//   rolloutPages: number // optional (default 4). How many of the pages carrying replaceId the compare page shows.
//   codex:     object   // optional. Codex's whole-page take, run beside the workflow (codex-page.py sandbox):
//                       //   { folder, map?, call, name?, text? } -> the last compare choice, a folder choice. That
//                       //   folder is under ~/.claude/run/ on this machine only, so section-options-compare.py copies
//                       //   what the choice needs (its pages, its map targets, every file that differs from the
//                       //   pinned page's) into "<outDir>/codex-site/" and names that: commit it with compare.json and
//                       //   the run serves on either machine (2026-11-12: two runs were refused on the other).
//   preserve:  string   // REQUIRED. The LOCKED contract EVERY option must keep
//                       //   functional + verbatim: form action + hidden fields + attribution class + anti-spam slot +
//                       //   required fine-print + EVERY SEO keyword / data point / brand chip. This is the #1 thing the
//                       //   verify stage guards (and the locked-content check measures).
//   options:   [        // REQUIRED. 2-4 distinct design briefs (the user picks among these).
//     { key:'a', name:'Guided Callback', brief:'3 visual micro-steps in ONE form + progress meter + per-field checks + live "we'll call you" preview ...' },
//     { key:'b', name:'Reassurance Brief', brief:'editorial split + sticky "what happens next" rail ...' },
//     ...
//   ]
//   cssLinks:  string[] // optional. Stylesheet hrefs the Measure stage loads when there's no `reference` to mirror
//                       //   (default: the project's css_links). With a reference, its <head> stylesheet links are used.
//   regulated: boolean  // optional (default true when the project has a regulated block). Inject the YMYL
//                       //   regulated-claims scope files into the design + verify prompts (set false for a section
//                       //   that makes no regulated claims). regulated:true in a project with no regulated block
//                       //   refuses the run.
//   notes:     string   // optional. Any extra section-specific guidance for designers.
//   userTask / audienceState / successSignal / pageContext:
//              string   // optional (#206). TASK-FIRST brief — describe the reader's JOB, mindset,
//                       //   what "worked" means, and the page context, so options solve for the
//                       //   user's task instead of a tech-led gimmick. Injected ahead of the briefs.
//   inArticle: boolean  // optional (default TRUE when the project has an in_article block, else false — #161).
//                       //   In-article mode: the section will be inlined inside the project's article host (for
//                       //   example .article-body.prose-content), whose (0,1,1) host rules repaint bare module selectors
//                       //   (dark-on-dark bug, a 2026-07-02 port). Adds a deterministic per-fragment Harden stage
//                       //   (harden-fragment-css.py ancestor-prefixes every selector with the project's prefix ->
//                       //   (0,2,0) + prepends li::before/h2-border neutralizers), and Measure renders each option in the
//                       //   real host chain. Pass inArticle:false for non-article sections. inArticle:true in a project
//                       //   with no in_article block refuses the run.
//   craftFloor: string  // optional. Path to impeccable's craft floor (default: the project's design_context.craft_floor,
//                       //   else "~/.claude/skills/impeccable/reference/craft-floor.md"; the reader resolves ~).
//   model:     string   // optional (default 'opus'). Model pin applied to EVERY agent in the run.
//                       //   Drug or controlled-substance content, which another model refuses, MUST
//                       //   stay 'opus' (measured live 2026-07-01/02). Agents never inherit the
//                       //   session model here; the pin is always explicit.
//   wildcard:  object   // optional (#415). One extra option, key "w", labelled "Wildcard", built in parallel with
//                       //   the regular ones. It keeps true facts, the regulated-claims and legal guardrails (regulatedClause,
//                       //   canon precedence, the rules in `notes`), a working call link and callback link, phone
//                       //   readability (4.5:1 text, nothing under 12px, no sideways scroll), the BRAND COLOURS (the
//                       //   project's wildcard.palette rule; the user, 2026-10-19) and the reader's time (no word or
//                       //   step that exists only for the look; the first block answers the search with the call and
//                       //   callback links). It drops the house layout the project's wildcard.house describes; its
//                       //   designer gets no house-layout digest, and its verify and finalize skip the house-layout
//                       //   checks but check the palette (category palette). Needs the project's wildcard block (else
//                       //   skipped on the record, result.wildcard.skipped). The block's palette_mode (the user,
//                       //   2026-12-13, who released one site's fixed palette: "get creative, and breath NEW life into the
//                       //   website") sets what the colour checks hold it to: "tokens", the default when the field is
//                       //   left out, = DESIGN.md's colour tokens or a tint, shade or transparency of one (a hue from
//                       //   anywhere else is a defect, fixed with the nearest token); "project" = the project's own
//                       //   palette text is the colour rule, with no token-only sentence, no token list and no
//                       //   nearest-token fix. Text at 4.5:1 binds in both. Any other value refuses the run.
//                       //   { seed: string   REQUIRED: one CHALLENGER block from impeccable's concept-seed, verbatim,
//                       //                    run from the MAIN thread before launch (the Workflow sandbox has no fs):
//                       //                    node ~/.claude/skills/impeccable/scripts/concept-seed.mjs --scope surface --mode persuade
//                       //                    Read the printed CHALLENGERS block, not the exit code: on Windows node can
//                       //                    print the whole roll, then exit non-zero on a libuv UV_HANDLE_CLOSING assert
//                       //                    (measured 2026-11-09; impeccable's 2026-11 update removed the old
//                       //                    scripts/impeccable wrapper, and its ASSIGNED INDEX block is not the seed).
//                       //                    No seed => the wildcard is skipped and the run says so (result.wildcard.skipped).
//                       //     sourceId: string  the challenger's SOURCE ID (recorded in the result)
//                       //     name: string      optional working name (default "Wildcard")
//                       //     brief: string     optional extra steer from the main thread
//                       //     notes: string     optional; replaces `notes` for the wildcard (default: `notes`, whose
//                       //                       fact / regulated-claims / legal rules bind and whose layout rules do not) }
//   callbackMaxPx: number // optional (added 2026-10-18). The brief's limit: how far into the section (px)
//                       //   the first visible callback link may land. The Measure stage renders each option at 390 and
//                       //   1280; an option past it, or with no visible callback link, gets a visible caution naming
//                       //   the measured px. Unset = numbers reported, no caution.
//   callbackSelector: string // optional (default: the project's cta.callback_selector). Several links can match it (one site's
//                       //   service pages put a Verify button first with the callback's href), so Measure picks the
//                       //   callback by its words and lists every match by its words; callbackMaxPx is checked against
//                       //   that one.
//   portWrap:  string   // optional (added 2026-10-18, #415(e)). One of the project's port_wraps (for
//                       //   example 'fullspan'): the port removes the section's side card and its column goes to the section.
//                       //   Measure and the designers' renderer render at that width, and each compare frame applies
//                       //   the wrap (the host gets the class, the side card goes, the shared rule is inlined when the
//                       //   page lacks it). Unset = as before. Any other value refuses the run.
//   measure:   boolean  // optional (default true). false skips the Measure stage.
//   cheapRelays: boolean // optional (default false; run review F9, a trial). The one-command relay agents (harden,
//                       //   Measure, compare) run as agentType 'Explore' (no CLAUDE.md) with the explicit model pin;
//                       //   one that returns nothing, throws or reports its command failed is re-run once with the
//                       //   default agent type. result.relays counts ranCheap / fellBack.
//   hasForm:   boolean  // optional. Whether the section carries a lead form. Default: read from `preserve`
//                       //   ("Non-form section" / "no form" => false; form / endpoint / Turnstile / hidden field
//                       //   wording => true). A non-form run's lede no longer claims an endpoint or anti-spam slot.
// }
//
// Returns { compareFile, compareManifest, compareDigest, compareOk, serveCommand, options:[{key,name,pitch,fragment,
//   status,caution,pageCaution,defectsFixed,verdict}], ... }. The user's page text carries no reviewer counts
//   (compare-choices' user ruling): an option's `caution` in the result keeps them, its `pageCaution` (what the page
//   shows) names the kinds only.
// BEFORE launch (in the main thread, once design-variants has picked a direction): one agent ranks 5-7 structures for the section, the user picks
// three in plain prose and the briefs are written from those picks; for a wildcard, the main thread runs impeccable's
// concept-seed and passes one challenger block as args.wildcard.seed; Codex's whole-page take runs beside the workflow.
// User-pick is a HUMAN step: serve compare.json with compare-choices.py, the user picks, then lift that option's
// fragment into the real page and run its own gate (page-port-audit / ship-check).
//
// Scale note: design/verify/finalize are per-option, so N<=4 stays well under the
// ~12-concurrent-Opus server temp-limit. A much larger N would need wave-throttling.
// ---------------------------------------------------------------------------

let a = args || {}
if (typeof a === 'string') { try { a = JSON.parse(a) } catch (_e) { a = {} } }

// The project block. Every per-project value below comes from here (site-tools.json via `sitetools.py args
// section-options`); nothing falls back to another project's value. A missing block is refused further down,
// before any agent starts, so these reads must never throw on a missing one.
let ST = a.siteTools
if (typeof ST === 'string') { try { ST = JSON.parse(ST) } catch (_e) { ST = null } }
const isObj = (x) => !!x && typeof x === 'object' && !Array.isArray(x)
const SITE = isObj(ST) && isObj(ST.site) ? ST.site : null
const TOOL = isObj(ST) && isObj(ST.tool) ? ST.tool : null
const T = TOOL || {}
const DC = isObj(T.design_context) ? T.design_context : {}
const CL = isObj(T.regulated) ? T.regulated : null
const IA = isObj(T.in_article) ? T.in_article : null
const CTA = isObj(T.cta) ? T.cta : {}
const WC = isObj(T.wildcard) && typeof T.wildcard.house === 'string' && typeof T.wildcard.palette === 'string' ? T.wildcard : null
// The user (2026-12-13) released one site's fixed palette ("get creative, and breath NEW life into the website"), so the
// wildcard block's palette_mode picks the Wildcard's colour check: "tokens", the default when the field is left out,
// holds it to DESIGN.md's tokens as before; "project" makes the project's palette text the colour rule (opt-in, per
// project). Any other value is refused with the project block below, never read as either.
const PALETTE_MODES = ['tokens', 'project']
const PALETTE_MODE = isObj(T.wildcard) && T.wildcard.palette_mode !== undefined ? T.wildcard.palette_mode : 'tokens'
const CRIT = isObj(DC.critical_rule) && DC.critical_rule.label && DC.critical_rule.what ? DC.critical_rule : null
const normPath = (p) => String(p || '').replace(/\\/g, '/').replace(/^\.\/+/, '').replace(/\/{2,}/g, '/').replace(/\/+$/, '')
const DOCROOT = SITE ? normPath(SITE.docroot) : ''
const SANDBOX = SITE ? normPath(SITE.sandbox_dir) : ''

const SECTION = a.section || ''
// The user reads TITLE on the compare page (its heading and the decision's title); SECTION is the designers' brief
// and can run to a paragraph (verbatim in an older sticky pick-bar it made a 175px+, ten-line bar on the #398 run).
function shortTitle(title, section) {
  const t = String(title || '').replace(/\s+/g, ' ').trim()
  if (t) return t
  const s = String(section || '').replace(/\s+/g, ' ').trim()
  // Cut by code point, never by UTF-16 unit: a .slice() through an emoji leaves a lone surrogate, which
  // JSON.stringify escapes and section-options-compare.py cannot hash back (Codex 20261101-203844-4bb4ff, finding 9).
  let first = s.split(/[.;:!?](?:\s|$)|\s[—–]\s|\s--\s|,\s/)[0].trim()
  const cps = Array.from(first)
  if (cps.length > 60) {
    const cut = cps.slice(0, 60).join('')
    const sp = cut.lastIndexOf(' ') // a space is one unit and never half of a pair, so cutting at it is safe
    first = (sp > 30 ? cut.slice(0, sp) : cut).replace(/[\s,(&+-]+$/, '') + '…'
  }
  return first || Array.from(s).slice(0, 60).join('')
}
const TITLE = shortTitle(a.title, SECTION)
const SLUG = (a.slug || 'section').replace(/[^a-z0-9-]/gi, '-').toLowerCase()
// Normalize to forward slashes + strip a leading ./ so the containment check below can't be
// dodged by "./sandbox", "sandbox\\x" (Windows), or "sandbox//x" — and so the derived paths are clean.
const OUTDIR = (a.outDir || '').replace(/\\/g, '/').replace(/^\.\/+/, '').replace(/\/{2,}/g, '/').replace(/\/+$/, '')
const REFERENCE = a.reference || ''
const PRESERVE = a.preserve || ''
const NOTES = a.notes || ''
// #206: task-first brief inputs — describe the reader's JOB, not just the visual gimmick, so
// designers solve for the user's task instead of a tech-led "add a progress meter" instruction.
const USER_TASK = a.userTask || ''
const AUDIENCE_STATE = a.audienceState || ''
const SUCCESS_SIGNAL = a.successSignal || ''
const PAGE_CONTEXT = a.pageContext || ''
// Regulated-claims scope: on by default when the project has a regulated block; regulated:true without one is
// refused below.
const REGULATED = typeof a.regulated === 'boolean' ? a.regulated : !!CL
// The project's sitewide stylesheets (the class-clash check reads the same list; Measure loads them when there is
// no reference to mirror), and args.cssLinks, which overrides what Measure loads (passed as --css).
const SITEWIDE_CSS = Array.isArray(T.css_links) ? T.css_links.filter((h) => typeof h === 'string' && h) : []
const CSS_OVERRIDE = Array.isArray(a.cssLinks) && a.cssLinks.length ? a.cssLinks.map(String) : null
// #161: in-article hardening ON by default when the project has an in_article block (one site's article ports).
// Non-article sections MUST pass inArticle:false; inArticle:true without the block is refused below.
const IN_ARTICLE = typeof a.inArticle === 'boolean' ? a.inArticle : !!IA
const IA_PREFIX = IA && typeof IA.prefix === 'string' ? IA.prefix : ''
const IA_CHAIN = IA && Array.isArray(IA.chain) ? IA.chain.filter((x) => typeof x === 'string' && x) : []
// The host the fragment is inlined into: the last link of the chain, shown as its class list (div.a.b -> .a.b).
const IA_HOST = IA_CHAIN.length ? (IA_CHAIN[IA_CHAIN.length - 1].replace(/^[a-z0-9-]*(?=\.)/i, '') || IA_CHAIN[IA_CHAIN.length - 1]) : 'the article host'
const IA_NOTE = IA && typeof IA.note === 'string' ? IA.note : ''
// The callback and call links, by the names the project gives them (cta.callback_name / call_name).
const CB_NAME = (typeof CTA.callback_name === 'string' && CTA.callback_name.trim()) || 'callback'
const CALL_NAME = (typeof CTA.call_name === 'string' && CTA.call_name.trim()) || 'call'
// Explicit model pin on every agent — never session-inherited (drug-content refusal safety;
// read-only agentTypes resolve an omitted model to the AGENT-TYPE default, not the session).
const MODEL = a.model || 'opus'
// #415: the optional wildcard. It needs the concept-seed challenger the main thread ran before launch; without
// it the wildcard is skipped on the record, never built unseeded.
const WILDCARD_ARG = a.wildcard ? (typeof a.wildcard === 'object' ? a.wildcard : {}) : null
const WILDCARD_SEED = WILDCARD_ARG ? String(WILDCARD_ARG.seed || '').trim() : ''
// The house layout it leaves and the palette it keeps are the project's (tools["section-options"].wildcard): a
// project without that block gets no Wildcard, on the record, never one built against another project's look.
const WILDCARD_ON = !!(WILDCARD_ARG && WILDCARD_SEED && WC)
const WILDCARD_SKIPPED = !WILDCARD_ARG ? null
  : !WC ? 'the project has no wildcard block (tools["section-options"].wildcard {house, palette} in site-tools.json), so there is no house layout to leave and no brand palette to keep'
  : !WILDCARD_SEED ? 'args.wildcard has no seed: run impeccable concept-seed from the main thread and pass one CHALLENGER block as wildcard.seed (the BEFORE launch steps in the section-options workflow\'s header)'
  : null
const WILDCARD_KEY = 'w'
// 2026-10-18: the Measure stage and its callback limit.
const MEASURE = a.measure !== false
const CALLBACK_MAX = typeof a.callbackMaxPx === 'number' && a.callbackMaxPx > 0 ? a.callbackMaxPx : null
const CALLBACK_SELECTOR = String(a.callbackSelector || CTA.callback_selector || '')
// 2026-10-18 (#415(e)): one site's first service-page run showed and measured every option in the reference's
// middle column (~640px at 1280; Measure's in-article host ~760) while the port shipped at ~980. The names are the
// project's port_wraps keys (host element class -> the class the port adds to it), the ones section-options-measure.py,
// -portsim.py and -compare.py read.
const PORT_WRAPS = isObj(T.port_wraps) ? T.port_wraps : {}
const PORT_WRAP_NAMES = Object.keys(PORT_WRAPS).filter((k) => isObj(PORT_WRAPS[k]) && PORT_WRAPS[k].host && PORT_WRAPS[k].add)
const PORT_WRAP = a.portWrap ? String(a.portWrap) : ''
const PW = PORT_WRAP_NAMES.includes(PORT_WRAP) ? PORT_WRAPS[PORT_WRAP] : null
// The intro used to claim an endpoint and an anti-spam slot for every run; six non-form runs rewrote it by hand.
const HAS_FORM = typeof a.hasForm === 'boolean'
  ? a.hasForm
  : (/\bnon-form\b|\bno form\b/i.test(PRESERVE) ? false : /\b(form|formspree|endpoint|turnstile|hidden fields?|anti-spam)\b/i.test(PRESERVE))
// Run review F9 (the user, 2026-10-18: "do what you recommend for the Cheaper helper steps"), a TRIAL, off by default.
// The one-command relay agents (harden, measure, compare) start with the full CLAUDE.md stack, ~86-126K cache-write
// tokens each, about a fifth of a run's cache writes. With cheapRelays they run as agentType 'Explore' (no
// CLAUDE.md) with the explicit MODEL pin, so drug content never meets a refusal-prone model. Explore is a
// read-only type and may decline a command that writes a file, so a relay that comes back null, throws, or reports
// its command failed is re-run ONCE with the default agent type: a refusal costs one retry, never a missing stage.
const CHEAP_RELAYS = a.cheapRelays === true
const relayStats = { ranCheap: 0, fellBack: 0, fellBackLabels: [] }
async function relayAgent(prompt, opts, failed) {
  if (!CHEAP_RELAYS) return agent(prompt, opts)
  let r = null
  try {
    r = await agent(prompt, { ...opts, agentType: 'Explore', model: MODEL })
  } catch (e) {
    r = null
  }
  if (r != null && !failed(r)) {
    relayStats.ranCheap++
    log(`section-options: relay ${opts.label} ran as Explore (cheapRelays)`)
    return r
  }
  relayStats.fellBack++
  relayStats.fellBackLabels.push(opts.label)
  log(`section-options: relay ${opts.label} ${r == null ? 'returned nothing or threw' : 'reported its command failed'} as Explore -> re-running once with the default agent type`)
  return agent(prompt, opts) // the one default-type retry
}
const hardenRelayFailed = (h) => !h || typeof h.prefixed !== 'number' || h.prefixed < 0
// Measure runs two commands and copies the checks' flat summary: a relay that lost any of the three failed.
const measureFailedRelay = (m) => !m || m.ok !== true || m.clashOk !== true || !isObj(m.summary)
// The compare relay prints ok true or false (false: the draft was refused, or compare-choices' check refused the
// result); a reply without a boolean ok is a relay that did not run the command.
const compareRelayFailed = (r) => !r || typeof r.ok !== 'boolean'

// #206/F2b/#197 (G#78): the stage-0 context reader and the compare relay run OUTSIDE the pipeline as bare
// `await agent()`, so a THROWN failure (not just a null return) would abort the whole workflow. The pipeline
// stages are already crash-contained by the harness; these two are not.
// safeAgent degrades any crash (throw OR null) to a labeled fallback so the run continues + flags it.
async function safeAgent(prompt, opts, fallback, run) {
  try {
    const r = await (run || agent)(prompt, opts)
    return r == null ? fallback : r
  } catch (e) {
    log(`section-options: agent "${(opts && opts.label) || '?'}" crashed (${(e && e.message) || e}) -> labeled fallback`)
    return fallback
  }
}

// The project block comes first: every path, rule and selector below is read from it, and a run without it
// would design against nobody's rules (or, as one project's August copy did, against another project's).
{
  const why = !SITE || !TOOL ? 'args.siteTools is missing or is not {site, tool}'
    : !DOCROOT || !SANDBOX ? 'args.siteTools.site has no docroot or sandbox_dir'
    : /^([A-Za-z]:|\/)/.test(SANDBOX) || SANDBOX.split('/').includes('..') ? `site.sandbox_dir "${SITE.sandbox_dir}" is not a folder inside the repo`
    : !Object.keys(T).length ? 'the project has no tools["section-options"] block in site-tools.json'
    : !DC.design_system || !DC.visual_prefs || !DC.voice ? 'the section-options block has no design_context {design_system, visual_prefs, voice}'
    : !PALETTE_MODES.includes(PALETTE_MODE) ? `the section-options block's wildcard.palette_mode is ${JSON.stringify(PALETTE_MODE)} (known: ${PALETTE_MODES.map((m) => `"${m}"`).join(', ')}; left out = "tokens")`
    : null
  if (why) {
    log(`section-options: REFUSED: ${why}. Pass args.siteTools = the JSON \`python "$HOME/.claude/site-tools/sitetools.py" args section-options\` prints in the project (add the project's section-options block to its site-tools.json first). No agent was started.`)
    return { error: `missing project block: ${why}`, compareFile: null }
  }
}
if (!SECTION || !OUTDIR || !Array.isArray(a.options) || !a.options.length) {
  log('section-options: requires args.section, args.outDir, and args.options[] (2-4 briefs). Nothing to do.')
  return { error: 'missing required args (section / outDir / options[])', compareFile: null }
}
// #198: `preserve` is doc-REQUIRED (the LOCKED contract EVERY option must keep verbatim) — it is the
// #1 thing the verify stage guards, so a missing value silently degrades every option to the weak
// "(none supplied)" fallback. Require it; for a genuinely non-form section, pass an explicit
// description of what must stay intact (or "(none — non-form section)" to opt out on the record).
if (!PRESERVE) {
  log('section-options: requires args.preserve — the LOCKED contract every option must keep verbatim (form action + hidden fields + attribution class + anti-spam slot + any fine print + every SEO keyword/data point). For a non-form section, pass "(none — non-form section)". Nothing to do.')
  return { error: 'missing required arg (preserve — the locked function/SEO contract)', compareFile: null }
}
// An explicit regulated:true or inArticle:true the project has no block for would run with no scope rules, or with
// no host to prefix against: refuse it rather than guess.
if (REGULATED && !CL) {
  log('section-options: REFUSED regulated:true — the project has no regulated block (tools["section-options"].regulated) to take the scope rules from. Add it, or pass regulated:false. Nothing to do.')
  return { error: 'regulated:true but the project has no regulated block', compareFile: null }
}
if (IN_ARTICLE && (!IA_PREFIX || !IA_CHAIN.length)) {
  log('section-options: REFUSED inArticle:true — the project has no in_article block {prefix, chain} (tools["section-options"].in_article). Add it, or pass inArticle:false. Nothing to do.')
  return { error: 'inArticle:true but the project has no in_article block', compareFile: null }
}
// A misspelt portWrap would silently show and measure every option at the narrow width again: refuse it.
if (PORT_WRAP && !PW) {
  log(`section-options: REFUSED portWrap "${PORT_WRAP}" — known: ${PORT_WRAP_NAMES.join(', ') || '(the project has no port_wraps)'} (or leave it unset). Nothing to do.`)
  return { error: `unknown portWrap "${PORT_WRAP}" (known: ${PORT_WRAP_NAMES.join(', ') || 'none'})`, compareFile: null }
}

// #163/#198: design sandboxes MUST live in the project's sandbox folder (site.sandbox_dir). One site's public/ is its
// Netlify publish dir (its CLAUDE.md forbids committing it), so a bake-off written there could not git-transport
// and stranded the next /device-handoff (the #162 run). The old guard was a `^public` DENYLIST, bypassable
// by "./public", "../up", an absolute path, or ANY non-sandbox dest (foo/, secrets/). This POSITIVELY CONFINES to the
// sandbox folder (fail-closed) — no path module in a Workflow, so normalize by string. OUTDIR is already
// backslash-normalized + leading-./-stripped above.
{
  const inSandbox = (p) => p === SANDBOX || p.startsWith(SANDBOX + '/')
  const isAbsolute = /^([A-Za-z]:|\/)/.test(OUTDIR) // C:/... , /abs (UNC \\ became // above -> leading /)
  const hasTraversal = OUTDIR.split('/').includes('..')
  if (isAbsolute || hasTraversal || !inSandbox(OUTDIR)) {
    // Suggest a safe steer: drop a leading docroot/, strip absolutes/.. segments, confine under the sandbox folder.
    let steer = OUTDIR.replace(/^[A-Za-z]:/, '').replace(/^\/+/, '')
    if (steer === DOCROOT || steer.startsWith(DOCROOT + '/')) steer = steer.slice(DOCROOT.length)
    steer = steer.split('/').filter((s) => s && s !== '..').join('/')
    if (!inSandbox(steer)) steer = steer ? `${SANDBOX}/${steer}` : SANDBOX
    log(`section-options: REFUSED outDir "${a.outDir}" — design sandboxes must live under the project's sandbox folder ${SANDBOX}/ (site.sandbox_dir; not the docroot ${DOCROOT}/, not an absolute path, no ".." traversal; roadmap #163/#198). Use "${steer}".`)
    return { error: `outDir must be under the project's sandbox folder ${SANDBOX}/ (got "${a.outDir}"); use "${steer}"`, compareFile: null }
  }
}

// Normalize + cap options to 2-4; assign keys a,b,c,d when missing.
const LETTERS = ['a', 'b', 'c', 'd']
const OPTS = a.options.slice(0, 4).map((o, i) => ({
  // Sanitize like SLUG/OUTDIR: a stray space/slash/dot/unicode in a key would break
  // BOTH the fragment path (opt-<key>.html) AND the CSS scope selector (.opt-<key>).
  key: (o.key || LETTERS[i]).toLowerCase().replace(/[^a-z0-9-]/g, '-'),
  name: o.name || `Option ${LETTERS[i].toUpperCase()}`,
  brief: o.brief || o.name || '',
}))
// De-dupe keys: two options sharing a key would write the SAME fragment file in
// parallel (stage-1 designers run concurrently -> corruption) AND two compare choices with one id
// (compare-choices refuses duplicate choice ids). Remap to a free letter.
// #415: the wildcard's key is reserved first, so a regular option keyed "w" is remapped, never collides. An option's
// key is also its compare choice id, so "keep" and "codex" (the compare page's own choices) are reserved too.
const RESERVED_KEYS = ['keep', 'codex']
const seenKeys = new Set(WILDCARD_ON ? [...RESERVED_KEYS, WILDCARD_KEY] : RESERVED_KEYS)
for (const o of OPTS) {
  if (!o.key || seenKeys.has(o.key)) {
    const free = LETTERS.find((l) => !seenKeys.has(l)) || `o${seenKeys.size + 1}`
    if (o.key !== free) log(`section-options: duplicate/invalid option key "${o.key}" remapped to "${free}"`)
    o.key = free
  }
  seenKeys.add(o.key)
}
if (WILDCARD_SKIPPED) log(`section-options: wildcard SKIPPED -- ${WILDCARD_SKIPPED}`)
if (WILDCARD_ON) {
  // Appended to the same pipeline as the regular options, so it designs, verifies and finalizes in parallel.
  OPTS.push({ key: WILDCARD_KEY, name: String(WILDCARD_ARG.name || 'Wildcard'), brief: String(WILDCARD_ARG.brief || ''), wildcard: true })
  log(`section-options: wildcard ON (seed ${WILDCARD_ARG.sourceId || '(no source id given)'}) -- one extra option, key "${WILDCARD_KEY}", built in parallel`)
}
if (OPTS.length < 2) {
  log('section-options: need at least 2 options to be worth a compare page. Nothing to do.')
  return { error: 'need >=2 options', compareFile: null }
}

const OPTS_DIR = `${OUTDIR}/${SLUG}-options`
// compare-choices' manifest sits beside the fragments' folder: its fragment_file paths are relative to it.
const COMPARE_FILE = `${OUTDIR}/compare.json`
const COMPARE_DRAFT = `${OUTDIR}/compare.draft.json`
// The section's element on the real page: what each option replaces on the compare page, and what the
// locked-content check reads in the reference (args.replaceText replaces an exact substring instead).
const REPLACE_ID = typeof a.replaceId === 'string' ? a.replaceId.trim() : ''
const REPLACE_TEXT = !REPLACE_ID && typeof a.replaceText === 'string' && a.replaceText ? a.replaceText : ''
// A section with no id: the file holding its exact text is what the measure tool reads (the sandbox has no
// filesystem, so the workflow never reads it). It goes in a shell command: a quote, backtick, $ or newline refuses.
const REPLACE_TEXT_FILE = !REPLACE_ID && typeof a.replaceTextFile === 'string' && a.replaceTextFile.trim() ? a.replaceTextFile.trim().replace(/\\/g, '/') : ''
const REPLACE_TEXT_FILE_BAD = /["`$\r\n]/.test(REPLACE_TEXT_FILE)
if (REPLACE_TEXT_FILE_BAD) {
  log(`section-options: REFUSED replaceTextFile ${JSON.stringify(REPLACE_TEXT_FILE)} — it goes in a shell command, so it must not hold a double quote, a backtick, $ or a newline. Rename the file. Nothing to do.`)
  return { error: 'replaceTextFile holds a double quote, a backtick, $ or a newline', compareFile: null }
}
const LOCK_WORDS = a.lockWords === true
// THE gate of the locked-content check: the measure command, the verifier's checks-first prompt, the final check
// names and both not-run branches all read this one constant, so they can never disagree.
const LOCKED_ON = !!(REFERENCE && (REPLACE_ID || REPLACE_TEXT_FILE))
// The file must still hold the inline text when both were given: the digest of the text with every CRLF read as LF
// (the line-ending rule the section-options tools share; fnv1a32 is a hoisted declaration further down).
const REPLACE_TEXT_DIGEST = REPLACE_TEXT_FILE && REPLACE_TEXT ? fnv1a32(REPLACE_TEXT.replace(/\r\n/g, '\n')) : ''
if (REFERENCE && REPLACE_TEXT && !REPLACE_TEXT_FILE) log('section-options: the locked-content check does not run: replaceText names the section inline, which the measure tool cannot read. Pass replaceTextFile (a file holding the same text, e.g. a saved section-today.html) to turn it on.')
if (REPLACE_TEXT_FILE && !REFERENCE) log('section-options: replaceTextFile is set, but the locked-content check needs args.reference (the page its text is found in): it does not run.')
const ROLLOUT_PAGES = Number.isInteger(a.rolloutPages) && a.rolloutPages >= 1 ? a.rolloutPages : 4

// Standing guardrail sources: the project's design_context (site-tools.json), never a default path.
const DESIGN_FILE = String(DC.design_system)
const VISUAL_PREFS = String(DC.visual_prefs)
const VOICE_FILE = String(DC.voice)
const VP_INLINE = typeof DC.visual_prefs_inline === 'string' ? DC.visual_prefs_inline : ''
const DESIGN_RULES_HINT = typeof DC.design_rules_hint === 'string' ? DC.design_rules_hint : ''
const CONTRAST_NOTE = typeof DC.contrast_note === 'string' && DC.contrast_note ? DC.contrast_note : 'text contrast at least 4.5:1 against the pixel actually painted behind it'
const RHYTHM_NOTE = typeof DC.rhythm_note === 'string' && DC.rhythm_note ? DC.rhythm_note : 'section rhythm honored'
const IMPECCABLE_FILE = typeof DC.impeccable === 'string' && DC.impeccable ? DC.impeccable : '.impeccable.md'
// Impeccable v4.6 design context (2026-10-18): PRODUCT.md + DESIGN.md (impeccable's own file names, at the repo
// root unless the project names others), plus the installed skill's craft floor (its quality floor and absolute
// bans). The skill lives outside the repo, under the home directory. The reader has no shell to ask where home is
// and a workflow has no Node access, so sitetools.py prints it beside {site, tool}. A block without it keeps the ~
// path, which the Read tool expands, and a miss is reported in craftFloor. args.craftFloor overrides the path.
const PRODUCT_FILE = typeof DC.product === 'string' && DC.product ? DC.product : 'PRODUCT.md'
const DESIGN_MD = typeof DC.design_md === 'string' && DC.design_md ? DC.design_md : 'DESIGN.md'
const CRAFT_FLOOR = a.craftFloor || DC.craft_floor || '~/.claude/skills/impeccable/reference/craft-floor.md'
const HOME_DIR = isObj(ST) && typeof ST.home === 'string' ? ST.home.trim().replace(/\\/g, '/').replace(/\/+$/, '') : ''
const CRAFT_FLOOR_PATH = String(CRAFT_FLOOR).replace(/^~(?=[\\/])/, () => HOME_DIR || '~')
// The project's critical rule (for example a side-stripe exception, or a list of banned and required chrome), the one rule
// most often missed, transcribed verbatim by the stage-0 reader. A project without one gets no such line.
const CRIT_LABEL = CRIT ? String(CRIT.label) : ''
const CRIT_WHAT = CRIT ? String(CRIT.what) : ''
// The regulated-claims scope: its files, fact registry (canon), rules and precedence, and the file that owns
// per-location service availability, all the project's own.
const SCOPE_FILES = CL && Array.isArray(CL.scope_files) ? CL.scope_files.join(', ') : ''
const CANON = CL && typeof CL.canon === 'string' ? CL.canon : '' // #211: the canon fact registry, referenced separately from SCOPE_FILES so the bare registry never lands in the verify stage without precedence context
const SERVICES_OWNER = CL && typeof CL.services_owner === 'string' ? CL.services_owner : ''

const refClause = REFERENCE ? `Study the CURRENT/locked markup in ${REFERENCE} first (read it FULLY, chunk past truncation) so your treatment drops into the real page and matches its theme.` : 'No reference markup was supplied — match the site theme from the design-system + visual-prefs files.'
// The project's rules and precedence text come from its regulated block; only the canon-vs-contract tail is shared.
const regulatedClause = REGULATED ? ` This is a YMYL ${CL.page_kind} page: honor the scope rules in ${SCOPE_FILES}${CANON ? ` and ${CANON}` : ''}.${CL.rules ? ` ${CL.rules}` : ''} Do not introduce any scope-violating copy.${CL.precedence ? ` ${CL.precedence}` : ''} Do NOT unilaterally rewrite a value the LOCKED FUNCTION CONTRACT pins verbatim — list that canon-vs-contract conflict in selfReportedRisks so the verifier raises it to the user. This fragment is lifted into a LIVE page, so a stale fact ships straight to production.` : ''
const notesClause = NOTES ? `\n\nSECTION-SPECIFIC NOTES: ${NOTES}` : ''
const inArticleClause = IN_ARTICLE ? `

IN-ARTICLE CONTEXT (#161): this section will be inlined INSIDE ${IA_HOST} on the production page (host chain: ${IA_CHAIN.join(' > ')}). ${IA_NOTE || 'The host\'s own article rules can repaint the text of an inlined module and leak list markers and heading borders into it.'} After your fragment is finalized, a DETERMINISTIC transform will ancestor-prefix every selector with ${IA_PREFIX} (raising it above the host's rules) and prepend structural neutralizers — so do NOT hand-manage specificity against the host. But DO: (1) keep every selector scoped under .opt-<key> as required; (2) use ::after — never ::before — for li-adjacent decorative connectors (the host's li::before is neutralized); (3) make the fragment fully readable in its static state: the Measure stage renders it with its scripts stripped, as a reader with JavaScript off sees it, so any reveal-on-scroll JS must be enhancement-only with the complete content visible before JS runs (no JS-set opacity:0 base state).` : ''

// #206: task-first brief — the JOB the section must do for the reader, injected ahead of the
// per-option visual briefs so designers solve for the user, not for the gimmick.
const taskClause = (USER_TASK || AUDIENCE_STATE || SUCCESS_SIGNAL || PAGE_CONTEXT) ? `

TASK-FIRST BRIEF (design for the USER'S JOB, not a visual gimmick):
${USER_TASK ? `- User's task: ${USER_TASK}\n` : ''}${AUDIENCE_STATE ? `- Audience state / mindset: ${AUDIENCE_STATE}\n` : ''}${SUCCESS_SIGNAL ? `- Success signal (what "worked" means): ${SUCCESS_SIGNAL}\n` : ''}${PAGE_CONTEXT ? `- Page context: ${PAGE_CONTEXT}\n` : ''}Your per-option brief below is the VISUAL treatment; the above is the JOB it must serve.` : ''

// Run review 2026-10-18: designers averaged 37 Browser-pane and 12 Playwright-MCP calls each, and the Design stage
// logged 98 pane errors (parallel agents share the pane's tabs; a hidden pane measures 0x0).
// section-options-measure.py renders one fragment in its own headless browser; the Measure stage runs it, and every
// agent is pointed at it. Every helper is the installed shared copy (bootstrap puts it in ~/.claude/site-tools/), run
// from the project root so it reads that project's site-tools.json.
const toolCmd = (name) => `python "$HOME/.claude/site-tools/${name}"`
const measureCmd = (key, shots) => `${toolCmd('section-options-measure.py')} "${OPTS_DIR}/opt-${key}.html" --key ${key}${IN_ARTICLE ? ' --in-article' : ''}${PORT_WRAP ? ` --port-wrap ${PORT_WRAP}` : ''}${REFERENCE ? ` --reference "${REFERENCE}"` : ''}${LOCKED_ON && REPLACE_ID ? ` --locked-id "${REPLACE_ID}"` : ''}${LOCKED_ON && !REPLACE_ID ? ` --locked-text-file "${REPLACE_TEXT_FILE}"${REPLACE_TEXT_DIGEST ? ` --locked-text-digest ${REPLACE_TEXT_DIGEST}` : ''}` : ''}${LOCKED_ON && LOCK_WORDS ? ' --lock-words' : ''}${!REFERENCE && CSS_OVERRIDE ? ` --css "${CSS_OVERRIDE.join(',')}"` : ''}${CALLBACK_SELECTOR ? ` --callback-selector '${CALLBACK_SELECTOR}'` : ''}${shots ? ' --shots' : ''}`
// Portsim: one run's option C used class="ql-caption", which the site's sitewide styles.css styles, and only the
// theme reviewer noticed at port. The class-clash report needs only the fragment, so the Measure relay runs it too.
const clashCmd = (key) => `${toolCmd('section-options-portsim.py')} "${OPTS_DIR}/opt-${key}.html" --clash-only`
const hardenCmd = (key) => `${toolCmd('harden-fragment-css.py')} "${OPTS_DIR}/opt-${key}.html" --scope opt-${key} --prefix "${IA_PREFIX}"`
const compareCmd = (digest) => `${toolCmd('section-options-compare.py')} "${COMPARE_DRAFT}" --digest ${digest} --out "${COMPARE_FILE}"`
const renderClause = (key) => `

TO SEE IT RENDERED, use a private headless browser: one command from the repo root (Bash; the interpreter is "python", never "python3"):
${measureCmd(key, true)}
It renders the fragment the way a page shows it with its scripts off${IN_ARTICLE ? ' (inside the article host chain, with the in-article prefix applied in memory)' : ''}${PW ? ` at the width it will ship at (the port gives the page's .${PW.host} the class .${PW.add}${PW.remove ? ` and removes its ${PW.remove}` : ''}${PW.note ? `: ${PW.note}` : ''})` : ''} at 390x844 and 1280x900 and prints one JSON line: where the first visible ${CB_NAME} link and call link land inside the section (px; -1 = none visible), the smallest text size, any sideways scroll, a flat summary of the rendered checks (axe-core, painted contrast, focus by Tab, WebKit on iPhone profiles, script syntax${LOCKED_ON ? ', locked content' : ''}), and the paths of two PNG screenshots you can open with the Read tool. Prefer it to the Browser pane and the Playwright MCP tools: every agent in this run shares those (they collide on tabs, and a hidden pane measures 0x0).`

// #206: DETERMINISTICALLY inject the design context as CONTENT, not file PATHS in prose. A designer
// agent may never open the design-system file, and the project's critical rule (for example a side-stripe exception)
// lives ONLY in that file — a file the flow never guaranteed was read. A stage-0 reader returns the
// load-bearing rules (incl. the critical rule verbatim), injected into every design + verify prompt.
phase('Context')
const CONTEXT_SCHEMA = {
  type: 'object',
  additionalProperties: false,
  required: ['designRules', 'visualPrefs', 'criticalRule', 'voiceRules', 'impeccableBans', 'productContext', 'designBaseline', 'craftFloor', 'sourcesOpened'],
  properties: {
    designRules: { type: 'string', description: `compact digest of the load-bearing design-system rules: ${DESIGN_RULES_HINT || 'palette, type, surfaces, section rhythm, hero treatment'}` },
    visualPrefs: { type: 'string', description: `user visual-prefs digest${VP_INLINE ? ` (${VP_INLINE})` : ''}` },
    criticalRule: { type: 'string', description: CRIT ? `${CRIT_WHAT}, transcribed as-closely-as-possible from ${DESIGN_FILE} (LLM-transcribed, NOT byte-verified — the Workflow sandbox has no fs, so a deterministic extract is not available) — the single rule most often missed; keep it faithful` : '"(no critical rule configured)": this project names none' },
    voiceRules: { type: 'string', description: 'human-voice ban-list digest: no "X, not Y" reversal, no inspirational closers, no marketing-speak' },
    impeccableBans: { type: 'string', description: `absolute bans / font reflex-rejects from ${IMPECCABLE_FILE} if present, else "(no ${IMPECCABLE_FILE} read)"` },
    productContext: { type: 'string', description: `${PRODUCT_FILE} digest: the users and their state, the job to be done, brand commitments (three words, voice), product principles, and the absences that must not be fabricated; "(${PRODUCT_FILE} not found)" if absent` },
    designBaseline: { type: 'string', description: `${DESIGN_MD} digest: its fixed Do's and Don'ts VERBATIM, the creative north star, and the user reactions on record, stating that everything else in ${DESIGN_MD} is a baseline an option may depart from; "(${DESIGN_MD} not found)" if absent` },
    craftFloor: { type: 'string', description: 'compact digest of impeccable\'s craft floor (the quality floor, the absolute bans, the reflexes no detector catches); "(craft floor not found at <path>)" if absent' },
    sourcesOpened: { type: 'array', items: { type: 'string' }, description: 'every file you actually opened, by the path you opened it at, with its line count; a file you could not open is listed as "NOT OPENED: <path> -- <reason>"' },
  },
}
const ctx = await safeAgent(`Read these files FULLY (chunk past truncation) and return a COMPACT but faithful digest of the load-bearing rules a section designer MUST honor. This content is injected verbatim into every design + verify prompt in this run — the designers may never open the files themselves, so anything you omit is invisible to them:
- ${DESIGN_FILE} — the design system.${CRIT ? ` INCLUDE ${CRIT_WHAT}, which is the single rule most often missed; quote it VERBATIM in criticalRule.` : ' (This project names no critical rule: return "(no critical rule configured)" in criticalRule.)'}
- ${VISUAL_PREFS} — the user's visual preferences.
- ${VOICE_FILE} — human-voice ban list.
- ${IMPECCABLE_FILE} at the repo root, if present — absolute bans + font reflex-rejects.
- ${PRODUCT_FILE} at the repo root — product truth: users, brand commitments, principles, absences.
- ${DESIGN_MD} at the repo root — the current visual system as a baseline. Quote its Do's and Don'ts VERBATIM in designBaseline.
- ${CRAFT_FLOOR_PATH} — impeccable's craft floor. Open it at exactly this path. If the file is missing, say so in craftFloor; do not substitute another file.
List every file you opened in sourcesOpened. Return the structured digest.`,
  // Read-only and without the rulebook: every file it needs is named above, so it needs neither a shell nor CLAUDE.md.
  { label: 'design-context', phase: 'Context', model: MODEL, agentType: 'lean-reader', schema: CONTEXT_SCHEMA },
  // Crash fallback (F2b: now catches a THROW too, not only a null return): fail toward telling the
  // designers to read the files themselves — never a silent blank, never an aborted workflow.
  { designRules: `(design-context reader CRASHED — designers MUST open ${DESIGN_FILE} + ${VISUAL_PREFS} themselves)`, visualPrefs: '', criticalRule: CRIT ? `(unread — CHECK ${DESIGN_FILE} for ${CRIT_WHAT} before shipping)` : '', voiceRules: '', impeccableBans: '', productContext: `(unread — designers MUST open ${PRODUCT_FILE} and ${DESIGN_MD} themselves)`, designBaseline: '', craftFloor: '', sourcesOpened: [], _crashed: true })
if (ctx._crashed) log(`section-options: WARNING — design-context reader crashed; design/verify prompts fall back to file PATHS (${DESIGN_FILE}). Designers must read the design system themselves.`)
const contextSources = Array.isArray(ctx.sourcesOpened) ? ctx.sourcesOpened : []
log(`section-options: design-context reader opened ${contextSources.length} file(s): ${contextSources.join(' | ') || '(none listed)'}`)
const contextBlock = `

INJECTED DESIGN CONTEXT — honor this; it is the CONTENT of the design-system / visual-prefs / voice files, read for you (do not assume you must re-read them, but you MAY):
- Design system: ${ctx.designRules}
- Visual prefs: ${ctx.visualPrefs}${CRIT ? `
- ${CRIT_LABEL} (LLM-transcribed from ${DESIGN_FILE} — treat as authoritative, but it is NOT byte-verified, so re-open the file if a rule looks off): ${ctx.criticalRule}` : ''}
- Human voice: ${ctx.voiceRules}
- Impeccable bans: ${ctx.impeccableBans}
- Product context (${PRODUCT_FILE}): ${ctx.productContext}
- Visual baseline (${DESIGN_MD}): ${ctx.designBaseline}
- Impeccable craft floor: ${ctx.craftFloor}
PRECEDENCE: the design-system rules${CRIT ? ` and the ${CRIT_LABEL} above` : ' above'}, ${DESIGN_MD}'s fixed Do's and Don'ts, and the regulated-claims scope rules all bind. The rest of ${DESIGN_MD} records the current look as a BASELINE: an option may depart from it on purpose, and its pitch says so. Where the craft floor's reflex-reject list names a brand-fixed face or element, the brand wins.`

// The regulated-claims cross-check both verify prompts carry. The project's own rules ride along so the verifier checks what
// the designer was told; the canon-vs-contract routing is shared.
const scopeRulesRef = REGULATED && CL.rules ? ` or the project's scope rules (${CL.rules})` : ''
const ownerSources = `the ${SCOPE_FILES} scope files${SERVICES_OWNER ? `; per-location service availability is owned by ${SERVICES_OWNER}` : ''}`
const canonCheck = !REGULATED ? ''
  : CANON
    ? `cross-check every regulated claim or fact THIS section asserts against its OWNING SOURCE file — use ${CANON} only to LOCATE each fact and follow its source: field to the authoritative file (${ownerSources}), then compare the section's value to THAT source, NOT to the registry's reference-only canonical: text (which may itself be stale). Only facts the section actually states — don't chase unrelated entries. A value contradicting its owning source is a defect (category canon-drift, fix = the owning-source value); a ${CANON}-vs-source mismatch is registry drift, not a fragment defect.`
    : `cross-check every regulated claim or fact THIS section asserts against its OWNING SOURCE file (${ownerSources}). Only facts the section actually states — don't chase unrelated entries. A value contradicting its owning source is a defect (category canon-drift, fix = the owning-source value).`

// compare-choices swaps an option in for the element with id=replaceId and scrolls each frame to [id^="<replaceId>"],
// so the option's own <section> keeps that id with its key appended (the port puts the plain id back).
function sectionIdRule(opt) {
  return REPLACE_ID ? `\n- Your <section class="opt-${opt.key}"> carries id="${REPLACE_ID}-${opt.key}": the page's own section id with your key appended (the compare page swaps your fragment in for the element with id="${REPLACE_ID}" and scrolls to it; the port puts the plain id back).` : ''
}

// The deterministic checks every verifier runs FIRST (two projects' October option rounds ran them by hand:
// axe-core, painted contrast, focus by Tab, WebKit on iPhone profiles, script syntax, the locked-content check). Its
// findings are defects unless the verifier shows one is wrong; the Measure stage re-runs it on the final fragment.
function checksFirst(opt) {
  const locked = LOCKED_ON
  return `0. THE DETERMINISTIC CHECKS FIRST: run, from the repo root (Bash; the interpreter is "python", never "python3"):
${measureCmd(opt.key, true)}
Its JSON line carries a flat "summary". Every entry in summary.axeViolations, summary.focusNoRing, summary.focusUnreached, summary.contrastPaintedLow and summary.scriptErrors is a defect (category a11y; console for scriptErrors) unless you can show it is wrong: quote what proves it in the verdict. summary.webkitOverflowPx above 0 is a sideways scroll on an iPhone (category a11y).${locked ? (opt.wildcard
    ? ` summary.lockedMissing lists items of the REGULAR options' locked contract this option does not carry: a missing tel: link there is a defect (check 2); the rest is NOT a defect for the Wildcard.`
    : ` Every entry in summary.lockedMissing is a contract drop (category payload-fidelity, severity blocker, payloadIntact=false).`) : ''} A non-empty axeError, webkitError, contrastPaintedError, scriptError${locked ? ' or lockedError' : ''} means that check did not run: say so in the verdict, never read it as a pass.`
}

// #415: the WILDCARD sees no house layout: none of contextBlock's design-system, visual-prefs, critical-rule,
// impeccable-bans or DESIGN.md digests, and no "Honor the site design system" line. It is told the house layout
// exists so it can steer away from it, and it keeps the copy rules (voice), product truth and impeccable's craft
// floor, none of which is the house look. The user, 2026-10-19, on the first real Wildcard (a black-and-white
// HyperCard stack): "shouldn't it at the very least follow the most simple branding rules like color?" and "it should
// not sacrafice user experience and brevity to make it look cooler". So it keeps the BRAND COLOURS and the READER'S
// TIME (WILDCARD_PALETTE, WILDCARD_READER); its verify checks both and skips only the house-layout checks; its
// finalize must not pull it back to the house layout. The house layout and the palette rule are the project's
// (tools["section-options"].wildcard): the palette rule names the token NAMES and the agents read their values from
// the project's DESIGN.md (the Workflow sandbox has no fs), so no hex value is copied anywhere to drift.
// The user (2026-12-13) released one site's fixed palette, and that site's palette rule now allows new hues that
// keep its brand identity; the token-only verify sentence ("a hue from anywhere else is a defect"), its token list and
// the nearest-token finalize fix pulled such a design back to the old tokens. So they hold only under the block's
// palette_mode "tokens" (the default: a block without the field renders byte for byte as before). Under "project" the
// project's palette text IS the colour rule at every place that held the Wildcard to the tokens: the designer's opening
// (what stays fixed, what DESIGN.md is opened for) and seed line (rule 5 was always the project's text), the verify's
// intro and item 7, and finalize. Text at 4.5:1 binds in both.
const WILDCARD_HOUSE = WC ? String(WC.house) : ''
const WILDCARD_PALETTE = WC ? String(WC.palette) : ''
const PALETTE_TOKENS = WC && Array.isArray(WC.palette_tokens) ? WC.palette_tokens.filter((x) => typeof x === 'string' && x) : []
const PALETTE_BY_PROJECT = !!WC && PALETTE_MODE === 'project'
// The user, 2026-10-19: no word cap ("we dont need to restrict it by saying it needs to be concise"); the rule is
// that the look never costs the reader.
const WILDCARD_READER = `THE READER BEFORE THE LOOK: the world shapes the structure, the graphics and the interaction; it never costs the reader time or clarity. No word count is set for this option, but no word, label or step may exist only to carry the world: no in-world narration, framing captions, decorative labels or menu text, no extra click, tap or scroll before a fact, and nothing the reader has to decode before reading it. Where the world and a quick, clear answer pull apart, the answer wins. The first block answers the reader's search question and carries the ${CALL_NAME} and ${CB_NAME} links.`
const WILDCARD_NOTES = WILDCARD_ARG && typeof WILDCARD_ARG.notes === 'string' && WILDCARD_ARG.notes.trim() ? WILDCARD_ARG.notes : NOTES
const wildcardContext = `

INJECTED CONTEXT FOR THE WILDCARD (copy rules and product truth, read for you; none of it is a style guide):
- Human voice (a copy rule for every option, not a look): ${ctx.voiceRules}
- Product truth (${PRODUCT_FILE}: who the readers are, what they need, what must never be invented): ${ctx.productContext}
- Impeccable craft floor (its quality floor and absolute bans; ignore any line in it that protects a brand face, since this option's type is free): ${ctx.craftFloor}`
const wildcardNotesLine = WILDCARD_NOTES ? `\n   SECTION NOTES (their fact, regulated-claims and legal rules bind; their layout, styling and word-count rules do NOT apply to this option, whose colours come from rule 5): ${WILDCARD_NOTES}` : ''
const cbWhere = CALLBACK_SELECTOR ? `a link matching ${CALLBACK_SELECTOR}` : "the section's own callback href"
// Verify item 7 under palette_mode "project" (the user, 2026-12-13): the project's palette text is the rule; no
// token-only sentence, no token list, and the 4.5:1 text contrast still binds.
const wildcardProjectColour = `Judge them by the project's colour rule below, the one the designer got as rule 5, and not by whether each is one of those tokens: a colour the rule allows is not a defect, and a colour it calls a defect is one, fix = the smallest change the rule allows that keeps text at 4.5:1. Text under 4.5:1 against what is painted behind it is a defect whatever the rule says. The project's colour rule: ${WILDCARD_PALETTE}`

function wildcardDesignPrompt(opt) {
  return `You are an elite frontend designer building the WILDCARD treatment of ONE section: ${SECTION}.

WHAT THE WILDCARD IS FOR: the user will see the regular options, built in this site's house layout, next to yours. The house layout exists: ${WILDCARD_HOUSE}. Deliberately do something else. Open to you: layout, section order, type, graphics, interaction, and which of the section's facts you carry here (the rest of the page still carries the others). Fixed: ${PALETTE_BY_PROJECT ? "the project's colour rule" : 'the brand colours'} and the reader's time (rules 5 and 6 below).

YOUR SEED: one outside visual world, dealt by impeccable's concept-seed${WILDCARD_ARG && WILDCARD_ARG.sourceId ? ` (catalog id ${WILDCARD_ARG.sourceId})` : ''}. Build the section AS this world carried into a web page: its material, type, composition and controls, with its palette carried ${PALETTE_BY_PROJECT ? "through the project's colour rule" : 'into the brand colours'} (rule 5). Translate it, do not caricature it, and keep it right for the reader below on a phone:
${WILDCARD_SEED}${opt.brief ? `\n\nEXTRA STEER FROM THE MAIN THREAD: ${opt.brief}` : ''}

Do NOT invoke the impeccable skill and do NOT open ${DESIGN_FILE}, ${VISUAL_PREFS} or .impeccable/: they describe the house layout you are steering away from. Open ${DESIGN_MD} only for ${PALETTE_BY_PROJECT ? 'its colours, read through the colour rule (rule 5)' : 'its colour tokens (rule 5)'}. You MAY invoke the frontend-design:frontend-design skill (Anthropic's) for craft.
${REFERENCE ? `Read ${REFERENCE} FULLY (chunk past truncation) for the section's FACTS, LINKS and HEADINGS only, not for its look.` : 'No reference markup was supplied: take the facts from the fact list below.'}

WHAT YOU MUST KEEP (the only fixed rules for this option):
1. TRUE FACTS: every fact, number, date, price, hedge and legal status you state matches the section or the page's own facts; never invent one, and never strengthen a hedge ("may" stays "may", "about 2 hours" stays "about 2 hours"). Leaving a fact out is allowed: list each fact, heading or jump-nav id of the section that you chose NOT to carry in factsLeftOut, so the port can place it.
2. REGULATED-CLAIMS AND LEGAL GUARDRAILS:${regulatedClause || ' (no regulated claims in this section: make none)'}${wildcardNotesLine}
3. A WORKING CALL LINK (an <a href="tel:..."> with the number the section uses) and a WORKING ${CB_NAME.toUpperCase()} LINK (${cbWhere}, the section's own href), both visible on a phone.
4. PHONE READABILITY: text contrast at least 4.5:1 against what is actually painted behind it; no text under 12px; no sideways scroll at 390px.
5. ${WILDCARD_PALETTE}
6. ${WILDCARD_READER}${wildcardContext}${taskClause}${inArticleClause}

THE SECTION'S FACT LIST (the regular options' locked contract; for you it is the SOURCE of true facts, NOT a must-include list):
${PRESERVE}

FONTS: any face. One the site does not ship is loaded by an @font-face rule inside your <style> (never @import); name it in your pitch (at port it gets self-hosted).

OUTPUT — write a SELF-CONTAINED, SCOPED fragment to the file ${OPTS_DIR}/opt-${opt.key}.html: exactly <style> (all CSS scoped under .opt-${opt.key}) + <section class="opt-${opt.key}"> + [optional] a reduced-motion-gated <script> scoped to .opt-${opt.key}.
HARD RULES (the same mechanics as every option):
- Scope EVERY selector under .opt-${opt.key}. scopeClass MUST be "opt-${opt.key}".
- Works fully with JS DISABLED; any JS is progressive enhancement, and prefers-reduced-motion gets the static, complete state.
- Every id you emit ends in "-${opt.key}", and every reference to it matches (for/id, aria-controls, aria-describedby, aria-labelledby, headers, list, href="#...").${sectionIdRule(opt)}
- Real <label>/<legend> a11y, a logical focus order and a visible focus ring.${renderClause(opt.key)}

Use the Write tool to create the file. Then return the structured metadata: scopeClass="opt-${opt.key}", your option's own name, a one-paragraph pitch for the compare page that names the world it comes from, the fragmentFile path, no-JS behavior, a11y notes, factsLeftOut, and any risks for the verifier.`
}

function wildcardVerifyPrompt(prev, opt) {
  return `You are an ADVERSARIAL reviewer of the WILDCARD option. It deliberately leaves this site's house layout (${WILDCARD_HOUSE}; also its section order, word count and layout rules) and may leave some of the section's facts to the rest of the page. Do NOT flag any of that, and do NOT use the category theme: the house-layout checks are skipped for this option on purpose. Its colours are NOT skipped: it must paint ${PALETTE_BY_PROJECT ? "by the project's colour rule" : 'in the brand palette'} (check 7, category palette), and its look must not cost the reader (check 8, category reader). Hunt only what it must keep.

OPTION: the Wildcard "${prev.design.name || opt.name}" — scoped .opt-${opt.key}
FILE: read ${OPTS_DIR}/opt-${opt.key}.html FULLY.
Designer's self-reported risks: ${(prev.design.selfReportedRisks || []).join(' | ') || '(none)'}
Designer's claimed no-JS behavior: ${prev.design.noJsBehavior || '(unstated)'}
Facts the designer says it left out (NOT defects): ${(prev.design.factsLeftOut || []).join(' | ') || '(none listed)'}

THE SECTION'S FACTS (the source of truth for what this option states; NOT a must-include list):
${PRESERVE}${REFERENCE ? `\nThe current section is in ${REFERENCE}.` : ''}

CHECK, in priority order — set payloadIntact=false if ANY stated fact is false or changed, or the call or callback link is missing or broken:
${checksFirst(opt)}
1. TRUTH (category payload-fidelity): every fact, number, date, price, hedge and legal status the fragment STATES matches the section's facts or the page; an invented or changed fact is a blocker; a dropped or strengthened hedge ("may cause" -> "causes") is a changed fact; a fact merely LEFT OUT is NOT a defect.
2. LINKS (category payload-fidelity): a working tel: call link and a working ${CB_NAME} link (${cbWhere}), both visible at 390px and 1280px; every other href points where the section's own links do.
3. REGULATED-CLAIMS AND LEGAL (category compliance or canon-drift):${REGULATED ? ` no scope violation per ${SCOPE_FILES}${scopeRulesRef}; ${canonCheck} A canon-vs-LOCKED-CONTRACT conflict is a blocker whose fix is "USER MUST RECONCILE canon vs the locked contract — do NOT auto-rewrite the locked value"` : ' make sure it makes no regulated claims'}${WILDCARD_NOTES ? `; and the fact, regulated-claims and legal rules in these notes (their layout rules do not apply): ${WILDCARD_NOTES}` : ''}.
4. READABILITY (category a11y): text contrast at least 4.5:1 against what is painted behind it, nothing under 12px, no sideways scroll at 390px; plus labels, a logical focus order, a visible focus ring and heading order. Measure instead of guessing: the check-0 command prints the smallest text size, any sideways scroll and where the call and callback links land at 390 and 1280, and saves two screenshots you can open with the Read tool.
5. NO-JS (category no-js): no field hidden, no JS-only control, submit reachable; a reader with JavaScript off sees the static state, so it must be complete (a JS-set opacity:0 base state is a defect). SCOPING: every selector under .opt-${opt.key}. CONSOLE: no JS that would throw on load.
6. VOICE (category voice): net-new copy free of the AI-tells in ${VOICE_FILE}: ${ctx.voiceRules}
7. BRAND COLOUR (category palette): open ${DESIGN_MD}'s front-matter colors: block and its "## Colors" section, then check every colour the fragment paints (CSS colour values, gradients, borders, shadows, SVG fills and strokes, dither and pattern fills). ${PALETTE_BY_PROJECT ? wildcardProjectColour : `Each must be one of those tokens or a tint, shade or transparency of one; a hue from anywhere else is a defect, fix = the nearest brand token that keeps text at 4.5:1.${PALETTE_TOKENS.length ? ` The brand tokens: ${PALETTE_TOKENS.join(', ')}.` : ''} The project's colour rule, as the designer got it: ${WILDCARD_PALETTE}`}
8. THE READER BEFORE THE LOOK (category reader): a word, label or step that exists only to carry the world (in-world narration, framing captions, decorative labels or menu text, an extra click, tap or scroll before a fact, text the reader has to decode) is a defect, fix = cut it or say it plainly. So is a first block that does not answer the reader's search question with the ${CALL_NAME} and ${CB_NAME} links, fix = put the answer and both links first. Length alone is not a defect.

Cite exact line + short verbatim quote for each defect. Default to NOT-a-defect unless you can quote the offending line. A false stated fact or a missing call or callback link is a MANDATORY defects[] entry (severity blocker) with payloadIntact=false, never only in the verdict prose. You are READ-ONLY: do NOT Write/Edit the fragment; all patching happens in the next stage. Return the structured verdict.`
}
// ---- Schemas ----
const DESIGN_SCHEMA = {
  type: 'object',
  additionalProperties: false,
  required: ['key', 'scopeClass', 'name', 'pitch', 'fragmentFile', 'noJsBehavior', 'a11yNotes', 'selfReportedRisks'],
  properties: {
    key: { type: 'string' },
    scopeClass: { type: 'string', description: 'the unique CSS scope class, must be "opt-<key>"' },
    name: { type: 'string', description: 'the option display name' },
    pitch: { type: 'string', description: '1-3 sentence pitch of the treatment for the compare page (one plain line the user reads beside the option)' },
    fragmentFile: { type: 'string', description: 'repo-relative path of the fragment file you WROTE' },
    noJsBehavior: { type: 'string', description: 'what the option looks like / does with JS disabled (must stay fully usable + submit)' },
    a11yNotes: { type: 'string', description: 'labels, focus order, reduced-motion fallback, contrast' },
    selfReportedRisks: { type: 'array', items: { type: 'string' }, description: 'anything you are unsure about for the verifier to scrutinize' },
    factsLeftOut: { type: 'array', items: { type: 'string' }, description: 'WILDCARD only (#415): each fact, heading or jump-nav id of the section this option chose not to carry, so the port can place it elsewhere; regular options leave this empty' },
  },
}

const VERIFY_SCHEMA = {
  type: 'object',
  additionalProperties: false,
  required: ['payloadIntact', 'verdict', 'defects'],
  properties: {
    payloadIntact: { type: 'boolean', description: 'true = every preserved field/endpoint/SEO datum from the contract is present + functional' },
    verdict: { type: 'string', description: 'one-line: SHIP-AS-IS / PATCH-THEN-SHIP / REWORK' },
    defects: {
      type: 'array',
      items: {
        type: 'object',
        additionalProperties: false,
        required: ['severity', 'category', 'line', 'quote', 'issue', 'fix'],
        properties: {
          severity: { type: 'string', enum: ['blocker', 'major', 'minor', 'nit'] },
          category: { type: 'string', enum: ['a11y', 'no-js', 'duplicate-control', 'payload-fidelity', 'seo-fidelity', 'voice', 'theme', 'compliance', 'canon-drift', 'console', 'other'] },
          line: { type: 'string' },
          quote: { type: 'string', description: 'short verbatim quote of the offending markup' },
          issue: { type: 'string' },
          fix: { type: 'string', description: 'the smallest concrete patch' },
        },
      },
    },
  },
}

// #415: the wildcard's verify files colour and reader findings under categories of their own, so the house-layout
// filter (liveDefects) can drop category theme and keep these. The regular VERIFY_SCHEMA is left as it was.
const WILDCARD_VERIFY_SCHEMA = JSON.parse(JSON.stringify(VERIFY_SCHEMA))
WILDCARD_VERIFY_SCHEMA.properties.defects.items.properties.category.enum.push('palette', 'reader')

const FINALIZE_SCHEMA = {
  type: 'object',
  additionalProperties: false,
  required: ['fragmentFile', 'applied', 'stillOpen'],
  properties: {
    fragmentFile: { type: 'string' },
    applied: { type: 'array', items: { type: 'string' }, description: 'one line per defect you patched (cite the category + what changed)' },
    stillOpen: { type: 'array', items: { type: 'string' }, description: 'any defect you deliberately did NOT patch + why (e.g. false positive)' },
    pitch: { type: 'string', description: 'the corrected compare-page pitch when a patch changed something the designer\'s pitch describes (layout, order, what sits where); empty string when the pitch is still true' },
  },
}

// The flat summary section-options-measure.py prints (summary_of): the checks folded in from two projects'
// October rounds, as strings a relay copies without transcribing nested JSON. Each *Error says why a check did not
// run ('' when it ran).
const MEASURE_SUMMARY_SCHEMA = {
  type: 'object',
  additionalProperties: false,
  required: ['axeViolations', 'axeError', 'contrastPaintedLow', 'contrastPaintedError', 'focusUnreached', 'focusNoRing', 'webkitOverflowPx', 'webkitMinFontPx', 'webkitError', 'scriptErrors', 'scriptError', 'lockedMissing', 'lockedError', 'telWrapped', 'fontsFailed'],
  properties: {
    axeViolations: { type: 'array', items: { type: 'string' } },
    axeError: { type: 'string' },
    contrastPaintedLow: { type: 'array', items: { type: 'string' } },
    contrastPaintedError: { type: 'string', description: '"" when every painted target was measured; otherwise why not (Pillow missing, a target not visible); "NOT IN THE JSON" when the line has no such field' },
    focusUnreached: { type: 'array', items: { type: 'string' } },
    focusNoRing: { type: 'array', items: { type: 'string' } },
    webkitOverflowPx: { type: 'number', description: '-1 when the WebKit pass did not run' },
    webkitMinFontPx: { type: 'number', description: '-1 when the WebKit pass did not run' },
    webkitError: { type: 'string' },
    scriptErrors: { type: 'array', items: { type: 'string' } },
    scriptError: { type: 'string' },
    lockedMissing: { type: 'array', items: { type: 'string' } },
    lockedError: { type: 'string' },
    telWrapped: { type: 'number' },
    fontsFailed: { type: 'array', items: { type: 'string' } },
  },
}

// 2026-10-18: the Measure stage relays section-options-measure.py's JSON line.
const MEASURE_SCHEMA = {
  type: 'object',
  additionalProperties: false,
  required: ['ok', 'widths', 'error', 'clashOk', 'collisions'],
  properties: {
    ok: { type: 'boolean', description: 'the JSON line\'s ok (false when the command exited non-zero)' },
    error: { type: 'string', description: 'the JSON line\'s error, or the stderr on failure; empty when ok' },
    browser: { type: 'string' },
    clashOk: { type: 'boolean', description: 'true only when the class-clash command exited 0 and its JSON line says "ok": true' },
    collisions: { type: 'array', items: { type: 'string' }, description: 'the class-clash JSON\'s options[0].collisions, verbatim (class names); [] when it lists none' },
    clashError: { type: 'string', description: 'the class-clash JSON\'s error, or its stderr, when clashOk is false; empty otherwise' },
    summary: { ...MEASURE_SUMMARY_SCHEMA, description: 'the JSON line\'s "summary" object, copied field by field: lists verbatim, numbers as printed, each *Error string as printed' },
    widths: {
      type: 'array',
      items: {
        type: 'object',
        additionalProperties: false,
        required: ['width', 'callbackPx', 'telPx', 'minFontPx', 'overflowPx'],
        properties: {
          width: { type: 'number' },
          viewportHeight: { type: 'number' },
          callbackPx: { type: 'number', description: 'px into the section; -1 = no visible link (relay -1 as -1)' },
          callbackText: { type: 'string', description: 'the words of the link callbackPx measured, verbatim; "" when none' },
          callbackLinks: {
            type: 'array',
            description: 'every visible link matching the callback selector, verbatim ({text, px}); a service page\'s Verify button can share the callback\'s href',
            items: { type: 'object', additionalProperties: false, required: ['text', 'px'], properties: { text: { type: 'string' }, px: { type: 'number' } } },
          },
          telPx: { type: 'number', description: 'px into the section; -1 = no visible link (relay -1 as -1)' },
          minFontPx: { type: 'number' },
          overflowPx: { type: 'number' },
        },
      },
    },
  },
}

const HARDEN_SCHEMA = {
  type: 'object',
  additionalProperties: false,
  required: ['fragmentFile', 'prefixed', 'alreadyPrefixed', 'warnings'],
  properties: {
    fragmentFile: { type: 'string' },
    prefixed: { type: 'number', description: 'selectors ancestor-prefixed by the transform (-1 = the command failed)' },
    alreadyPrefixed: { type: 'number', description: 'selectors the transform left alone (idempotency)' },
    warnings: { type: 'array', items: { type: 'string' }, description: 'transform warnings verbatim (unscoped/global selectors, missing <style>, stderr on failure)' },
  },
}

// The compare relay copies section-options-compare.py's one JSON line.
const COMPARE_SCHEMA = {
  type: 'object',
  additionalProperties: false,
  required: ['ok', 'note'],
  properties: {
    ok: { type: 'boolean', description: 'the JSON line\'s ok; false when the script printed a SECTION-OPTIONS-COMPARE REFUSED line or failed' },
    compare: { type: 'string', description: 'the JSON line\'s compare (the absolute compare.json path)' },
    pin: { type: 'string', description: 'the JSON line\'s pin (the commit sha Keep as is shows)' },
    pages: { type: 'array', items: { type: 'string' }, description: 'the JSON line\'s pages, verbatim' },
    rolloutPages: { type: 'array', items: { type: 'string' }, description: 'the JSON line\'s rolloutPages, verbatim' },
    warnings: { type: 'array', items: { type: 'string' }, description: 'the JSON line\'s warnings, verbatim' },
    check: { type: 'number', description: 'the JSON line\'s check (compare-choices\' exit code); -1 when it is null' },
    checkTail: { type: 'string', description: 'the JSON line\'s checkTail, verbatim' },
    serve: { type: 'string', description: 'the JSON line\'s serve command, verbatim' },
    portWrapUnhosted: { type: 'array', items: { type: 'string' }, description: 'the JSON line\'s portWrapUnhosted, verbatim: the shown pages whose replaced element has no port-wrap host around it ([] = every one has one); leave it out when the line says null or has no such field' },
    note: { type: 'string', description: '"" when the script printed its JSON line; otherwise the SECTION-OPTIONS-COMPARE REFUSED line, or the error output' },
  },
}

// #415: the defects a stage acts on. The wildcard's theme defects are dropped (its house-layout checks are skipped);
// its colour findings are category palette and are kept (the user, 2026-10-19: the brand colours bind it).
function liveDefects(b, opt) {
  const all = (b && b.verify && b.verify.defects) || []
  return (opt || (b && b.opt) || {}).wildcard ? all.filter((d) => !(d && d.category === 'theme')) : all
}

log(`section-options: "${SECTION}" -> ${OPTS.length} options [${OPTS.map((o) => o.key.toUpperCase()).join(', ')}] -> ${COMPARE_FILE}`)

// ---- Design -> Verify -> Finalize, per option (pipeline: no barrier between options) ----
const built = await pipeline(
  OPTS,
  // STAGE 1 — design (#415: the wildcard gets its own prompt, with no house layout)
  (opt) => agent(opt.wildcard ? wildcardDesignPrompt(opt) : `You are an elite frontend designer doing a /overdrive treatment of ONE section: ${SECTION}.

YOUR ASSIGNED TREATMENT — Option ${opt.key.toUpperCase()} "${opt.name}":
${opt.brief}

${refClause}
Honor the site design system (${DESIGN_FILE}) + the user's visual preferences (${VISUAL_PREFS}${VP_INLINE ? `: ${VP_INLINE}` : ''}) + human voice (${VOICE_FILE}: no "X, not Y" reversals, no inspirational closers, no marketing-speak).${contextBlock}${taskClause}${regulatedClause}${notesClause}${inArticleClause}

LOCKED FUNCTION CONTRACT — keep ALL of this verbatim + functional in your option (dropping any of it is a blocker):
${PRESERVE || '(none supplied — preserve every form field, endpoint, attribute, and SEO keyword/data point from the reference section)'}

OUTPUT — write a SELF-CONTAINED, SCOPED fragment to the file ${OPTS_DIR}/opt-${opt.key}.html. The fragment is NOT a full HTML document — it is exactly:
  <style> ...all CSS scoped under .opt-${opt.key}... </style>
  <section class="opt-${opt.key}"> ...the section markup... </section>
  [optional] <script> ...reduced-motion-gated, scoped to .opt-${opt.key}... </script>
HARD RULES:
- Scope EVERY selector under .opt-${opt.key} so the option never restyles the real page it is swapped into (and never collides with another option's CSS at port). scopeClass MUST be "opt-${opt.key}".
- Works fully with JS DISABLED — no field hidden from the payload, no control that only appears via JS, submit always reachable. Any JS is progressive enhancement only and must be wrapped so prefers-reduced-motion users get the static, fully-expanded state.
- No duplicate visible control bound to the same name (the classic bug: a decorative <select> + the real radios both claiming the field). Exactly one real control per payload field; its name/id matches the contract.
- NAMESPACE EVERY id THE SAME WAY: every id you emit ends in "-${opt.key}" (id="region-grid-${opt.key}"), and every reference to it matches — for/id, aria-controls, aria-describedby, aria-labelledby, headers, list/datalist, and any href="#...". CSS scoping does NOT namespace ids: the option is swapped into the real page, which keeps every other id it has, so an id the contract pins (or any id the rest of the page also uses) would appear twice — duplicate ids are invalid HTML and silently break every label click, every aria reference and every in-page anchor, for the user, mid-review. (Ported 2026-10-15 from two projects' #94 fix: a sibling run shipped four identical #town-filter on one page.) Namespacing at the source is the fix; nothing downstream renames anything.${sectionIdRule(opt)}
- Real <label>/<legend> a11y: a <legend> must be the FIRST child of its <fieldset>; every input has an associated label; focus order is logical; visible focus ring.
- Use the Write tool to create the file (it auto-creates the ${OPTS_DIR}/ parent directory). Then return the structured metadata (scopeClass="opt-${opt.key}", a one-paragraph pitch for the compare page, the fragmentFile path, no-JS behavior, a11y notes, and any risks you want the verifier to scrutinize).${renderClause(opt.key)}`,
    { label: `design:${opt.key}`, phase: 'Design', model: MODEL, schema: DESIGN_SCHEMA })
    .then((d) => ({ opt, design: d || null })),

  // STAGE 2 — adversarial verify (read-only skeptic)
  (prev, opt) => {
    if (!prev || !prev.design) return { opt, design: null, verify: null }
    return agent(opt.wildcard ? wildcardVerifyPrompt(prev, opt) : `You are an ADVERSARIAL reviewer of one design option. Be a skeptic — hunt the bugs the designer is blind to. This is the stage that, in prior runs, caught a <legend>-not-first-child a11y bug and a no-JS location desync + duplicate visible control BEFORE the user saw them.

OPTION: ${opt.key.toUpperCase()} "${opt.name}" — scoped .opt-${opt.key}
FILE: read ${OPTS_DIR}/opt-${opt.key}.html FULLY.
Designer's self-reported risks: ${(prev.design.selfReportedRisks || []).join(' | ') || '(none)'}
Designer's claimed no-JS behavior: ${prev.design.noJsBehavior || '(unstated)'}

LOCKED FUNCTION CONTRACT the option MUST preserve verbatim + functional:
${PRESERVE || '(every form field, endpoint, attribute, and SEO keyword/data point from the reference section)'}

CHECK, in priority order — set payloadIntact=false if ANY contract item is missing/broken:
${checksFirst(opt)}
1. PAYLOAD + SEO FIDELITY: every preserved form field (name/id/required), the form action/method, every hidden field, any attribution class, anti-spam slot or fine print the contract names, and EVERY SEO keyword / data point / brand chip from the contract is present + correct. A dropped field or dropped keyword is a blocker.
2. NO-JS: disable-JS mentally — is any field hidden, any control JS-only, is submit unreachable? Is there a duplicate visible control bound to one name? prefers-reduced-motion path present + fully-expanded? ALSO (#161): a reader with JavaScript off, and the Measure stage, see the fragment with its <script>s stripped — the static markup+CSS state must be the COMPLETE, fully-visible content (a JS-set opacity:0/hidden base state that only a script resolves is a defect, category no-js).
3. A11Y: <legend> first child of <fieldset>; label-for every input; logical focus order; visible focus ring; ${CONTRAST_NOTE}; no decorative-only control without an accessible name.
4. SCOPING: every selector under .opt-${opt.key}? any global selector that would leak into the real page it is swapped into?
5. VOICE/THEME/${REGULATED ? 'COMPLIANCE' : 'COPY'}: net-new chrome (eyebrows/headers/preview copy) free of AI-tells per ${VOICE_FILE}; SPLIT SENTENCES: compare EACH sentence the designer split out of, or reworded from, a source paragraph with the source sentence it came from${REFERENCE ? ` (in ${REFERENCE})` : ''}, and flag (i) DANGLING PRONOUN OR CONNECTOR: a pronoun or pointer ("It", "This", "They", "Those adaptations") or a connector ("and", "but", "so", "because of this") whose antecedent or referent no longer precedes it inside the fragment (e.g. a card that opens "It was signed into law..." with no law named before it) is a defect, category voice, fix = restore the antecedent (name the noun in that sentence) or rejoin it to the sentence it depended on; and (ii) LOST OR CHANGED HEDGE: a hedge or qualifier in the source sentence ("may", "can", "often", "about", "some", "usually") that the split or reworded sentence dropped or strengthened ("may cause" -> "causes", "about 2 hours" -> "2 hours") is a defect, category payload-fidelity, fix = restore the exact hedge of the source sentence (a lost hedge alone does not set payloadIntact=false unless that sentence is itself a LOCKED contract item); on-theme (no flat un-themed slab, ${RHYTHM_NOTE}) and NOT in violation of the INJECTED DESIGN CONTEXT below — especially ${CRIT ? `the ${CRIT_LABEL}` : "the design system's fixed rules"}${REGULATED ? `; no scope violation per ${SCOPE_FILES}${scopeRulesRef}; AND ${canonCheck} If the designer's self-reported risks name a canon-vs-LOCKED-CONTRACT conflict (or you find one), emit a blocker defect whose fix is "USER MUST RECONCILE canon vs the locked contract — do NOT auto-rewrite the locked value", so the finalize stage leaves it OPEN and it surfaces as an user-visible caution rather than being silently patched` : ''}.
6. CONSOLE: any JS that would throw (null refs, missing elements) on load?
${contextBlock}${renderClause(opt.key)}

Cite exact line + short verbatim quote for each defect. Default to NOT-a-defect unless you can quote the offending line. CONTRACT DROPS ARE MANDATORY defects[] ENTRIES: if any preserved field / hidden input / attribute / SEO keyword / data point is MISSING, you MUST emit it as a defects[] entry (category payload-fidelity or seo-fidelity, severity blocker, line "missing", quote the EXPECTED text) AND set payloadIntact=false — never report a drop only in the verdict prose. payloadIntact=false with an empty defects[] is invalid. You are READ-ONLY: do NOT Write/Edit the fragment — only read it and report; all patching happens in the next stage. Return the structured verdict.`,
      { label: `verify:${opt.key}`, phase: 'Verify', agentType: 'general-purpose', model: MODEL, schema: opt.wildcard ? WILDCARD_VERIFY_SCHEMA : VERIFY_SCHEMA })
      .then((v) => ({ ...prev, verify: v || null }))
  },

  // STAGE 3 — finalize (apply confirmed defects -> re-write the fragment)
  (prev, opt) => {
    if (!prev || !prev.design) return prev || { opt, design: null, verify: null, finalize: null }
    const fragmentFile = `${OPTS_DIR}/opt-${opt.key}.html`
    // Verify agent died -> do NOT silently treat as clean; flag it UNVERIFIED so an
    // user is never shown an option that skipped the adversarial pass.
    if (!prev.verify) {
      log(`section-options: option ${opt.key.toUpperCase()} — verify pass did not complete; marking UNVERIFIED`)
      return { ...prev, finalize: { fragmentFile, applied: [], stillOpen: ['verify pass did not complete — option is UNVERIFIED'] } }
    }
    // #415: the wildcard's house-layout checks are skipped by design, so a theme defect its verifier raised anyway
    // never reaches finalize (it would pull the option back to the house layout). Its palette and reader defects do.
    // Logged here and listed in its integration notes, never silent.
    const defects = liveDefects(prev, opt)
    const themeDropped = ((prev.verify.defects || []).length) - defects.length
    if (themeDropped > 0) log(`section-options: wildcard -- ${themeDropped} theme defect(s) from its verify NOT sent to finalize (house-layout checks are skipped for the wildcard; colour findings are category palette)`)
    const payloadBroken = prev.verify.payloadIntact === false
    // Short-circuit ONLY when genuinely clean: verify ran, found no defects, and did
    // not flag a payload break. A payloadIntact=false must still run a finalize pass
    // even if defects[] is empty (the gap is the whole reason the ritual exists).
    if (!defects.length && !payloadBroken) {
      return { ...prev, finalize: { fragmentFile, applied: [], stillOpen: [] } }
    }
    const defectList = defects.length
      ? defects.map((d, i) => `${i + 1}. [${d.severity} · ${d.category}] line ${d.line}: ${d.issue} | quote: "${d.quote}" | fix: ${d.fix}`).join('\n')
      : '(the verifier flagged payloadIntact=false but enumerated no specific defect — diff against the contract below and restore the gap yourself)'
    const payloadClause = payloadBroken
      ? `\n\nPAYLOAD BREAK: the verifier flagged payloadIntact=false. Diff the fragment against this LOCKED contract and RESTORE every missing field / hidden input / attribute / SEO keyword / data point before re-writing:\n${PRESERVE || '(every form field, endpoint, attribute, and SEO keyword/data point from the reference section)'}`
      : ''
    return agent(`Apply the confirmed defects to one design option, then re-write the patched fragment to the SAME file. Patch surgically — do NOT regenerate the whole fragment from scratch; edit only what each defect names, preserving everything else byte-for-byte (especially the locked form fields / endpoint / SEO content).

FILE: ${fragmentFile} — Read it FULLY first.
SCOPE CLASS: .opt-${opt.key} (keep all CSS scoped under it).

CONFIRMED DEFECTS to fix:
${defectList}${payloadClause}${opt.wildcard ? `

THIS IS THE WILDCARD OPTION (#415): it departs from the site's house layout on purpose. Fix only the defects listed. Do NOT restore the site's house layout (${WILDCARD_HOUSE}) or its section order, word count or layout rules, and do not add back a fact it chose to leave out unless a listed defect says a STATED fact is wrong or a call or callback link is missing. It keeps ${PALETTE_BY_PROJECT ? `the project's colour rule (quoted below): fix a palette defect with the smallest change that rule allows that keeps text at 4.5:1, never by swapping a colour it allows for one of ${DESIGN_MD}'s tokens` : `the brand colours: fix a palette defect with the nearest ${DESIGN_MD} colour token (its front-matter colors: block) that keeps text at 4.5:1`}, and a reader defect by cutting or plaining the words it names, never by restyling the world.${PALETTE_BY_PROJECT ? ` The project's colour rule: ${WILDCARD_PALETTE}` : ''}` : ''}

For each: make the smallest change that resolves it without breaking the locked function contract or the visual treatment. If on re-read a defect is a genuine FALSE POSITIVE (the offending line doesn't exist or is already correct), do NOT change the file for it — record it in stillOpen with the reason. A defect whose fix says it must NOT be auto-applied (e.g. an "USER MUST RECONCILE / do NOT auto-rewrite" canon-vs-locked-contract conflict) is likewise left unchanged and recorded in stillOpen verbatim — never force that change; the user resolves it. Use the Write/Edit tool to save the patched fragment back to ${fragmentFile}. Return what you applied vs left open.

THE PITCH the user reads on the compare page, as the designer wrote it: "${prev.design.pitch || ''}". If a patch changed anything it describes (what sits where, the order, what stacks on a phone), return the corrected pitch in pitch, in the same plain style; otherwise return an empty pitch.${renderClause(opt.key)}`,
      { label: `finalize:${opt.key}`, phase: 'Finalize', model: MODEL, schema: FINALIZE_SCHEMA })
      .then((f) => ({ ...prev, finalize: f || null }))
  },

  // STAGE 4 — harden (#161, in-article mode only): deterministic in-article specificity
  // transform with the project's prefix. Runs AFTER finalize so it covers patched CSS; Measure
  // and the compare page then show the hardened fragment. Also what makes the fragment lift
  // straight into the production article without a by-hand transform at integration.
  (prev, opt) => {
    if (!prev || !prev.design) return prev
    if (!IN_ARTICLE) return { ...prev, harden: null }
    return relayAgent(`Run ONE deterministic transform and relay its result. From the repo root, execute exactly (Bash tool; on Windows the interpreter is "python", never "python3"):

${hardenCmd(opt.key)}

It ancestor-prefixes every selector in the fragment's <style> with ${IA_PREFIX} — so the module's CSS beats the ${IA_HOST} host's own rules — and prepends li::before/h2-border neutralizers. It is idempotent and prints a one-line JSON summary to stdout. Relay that summary faithfully in the structured output (map prefixed->prefixed, already_prefixed->alreadyPrefixed, warnings->warnings). If the command exits non-zero, set prefixed=-1 and put the error output in warnings. Do NOT edit the file yourself; do NOT redirect output to any absolute path.`,
      { label: `harden:${opt.key}`, phase: 'Harden', effort: 'low', model: MODEL, schema: HARDEN_SCHEMA }, hardenRelayFailed)
      .then((h) => ({ ...prev, harden: h || null }))
  },

  // STAGE 5 — measure (2026-10-18): render the finalized (and hardened) fragment in its own
  // headless browser and record where the first visible callback and call links land, the smallest text and
  // any sideways scroll, at 390 and 1280. One site's verify agents reasoned about position from markup; its run 3
  // shipped callbacks 1,004-1,585 px into the section with no caution. The same command runs the checks the
  // verifier ran first (axe-core, painted contrast, focus, WebKit, scripts, locked content), so this is their
  // deterministic re-check on the FINAL fragment. The cautions are decided below, in code, from these numbers.
  (prev, opt) => {
    if (!prev || !prev.design) return prev
    if (!MEASURE) return { ...prev, measure: null }
    return relayAgent(`Run TWO deterministic checks and relay their results. From the repo root, execute exactly (Bash tool; the interpreter is "python", never "python3"), one after the other:

${measureCmd(opt.key, false)}

${clashCmd(opt.key)}

The first renders the fragment in its own headless browser at 390 and 1280, runs its checks, and prints ONE line of JSON on stdout. Relay it faithfully in the structured output: ok, error (empty when ok), browser, one widths[] row per measured width with width, viewportHeight, callbackPx, callbackText, callbackLinks (each {text, px}), telPx, minFontPx and overflowPx exactly as printed (-1 means no visible link: relay it as -1), and summary: the JSON's "summary" object copied field by field (axeViolations, axeError, contrastPaintedLow, contrastPaintedError, focusUnreached, focusNoRing, webkitOverflowPx, webkitMinFontPx, webkitError, scriptErrors, scriptError, lockedMissing, lockedError, telWrapped, fontsFailed; lists verbatim, numbers as printed; a string field the JSON does not carry is relayed as "NOT IN THE JSON", never as ""). If the command exits non-zero, set ok=false, put the JSON's error (or the stderr) in error, and still copy its summary when it printed one.
The second (no browser) prints ONE line of JSON listing the fragment's classes that the project's sitewide stylesheets (${SITEWIDE_CSS.join(', ') || 'its css_links'}) also style. Relay options[0].collisions verbatim as collisions (class names; [] when the list is empty) and set clashOk=true only when it exits 0 and its JSON says "ok": true; otherwise set clashOk=false, collisions=[] and put its error (or the stderr) in clashError. Run the second even when the first fails. Do NOT edit any file; do NOT redirect output to any absolute path.`,
      { label: `measure:${opt.key}`, phase: 'Measure', effort: 'low', model: MODEL, schema: MEASURE_SCHEMA }, measureFailedRelay)
      .then((m) => ({ ...prev, measure: m || null }))
  },
)

const ok = built.filter((b) => b && b.design)
const failed = OPTS.filter((o) => !ok.some((b) => b.opt.key === o.key)).map((o) => o.key)
if (failed.length) log(`section-options: ${failed.length} option(s) failed to build and were dropped: [${failed.join(', ')}] (a Write failure or a thrown stage drops an option to null)`)
const unverified = ok.filter((b) => !b.verify).map((b) => b.opt.key)
if (unverified.length) log(`section-options: WARNING — ${unverified.length} option(s) reached the compare page WITHOUT a completed verify pass: [${unverified.join(', ')}] — treat as UNVERIFIED`)
const unhardened = IN_ARTICLE ? ok.filter((b) => !b.harden || b.harden.prefixed < 0).map((b) => b.opt.key) : []
if (unhardened.length) log(`section-options: WARNING — in-article mode but ${unhardened.length} option(s) did NOT complete the harden transform: [${unhardened.join(', ')}] — the ${IA_HOST} host's rules WILL repaint these in preview/production (run ${hardenCmd('<key>')} by hand)`)

// #198: classify each surviving option HONESTLY — "verified" means a CLEAN verifier result, not
// merely "payload intact". An option is `verified` ONLY if verify ran, the payload is intact, AND
// verify found ZERO defects (and, in-article, hardening completed, and the rendered checks found nothing).
// Anything else — a crashed verify, an unpatched defect, a crashed finalize, a nonempty finalize.stillOpen, or
// defects the finalize pass merely CLAIMS it patched (this workflow has NO LLM re-verify stage, so a patch is never
// confirmed; Measure re-checks only the deterministic subset) — is blocked (worst case) or given a visible caution on
// the compare page. This is the reviewer's bar: unfixed defects, a missing finalize, or a nonempty stillOpen must
// never read as "verified".
// Run review 2026-10-18: 0 of 27 options in nine runs reached "verified" (every verify found 3-12 defects), so
// every option carried one of three stock notes, and five of six rollout runs rewrote them by hand to say what
// was found and fixed. The note now says it, in plain words, from the verify categories.
const KIND_WORDS = {
  a11y: 'accessibility', 'no-js': 'works-without-JavaScript', 'duplicate-control': 'duplicate control',
  'payload-fidelity': 'missing or changed content', 'seo-fidelity': 'missing keyword', voice: 'wording', theme: 'look',
  compliance: 'regulated-claims rule', 'canon-drift': 'fact check', console: 'script error', other: 'other',
  palette: 'brand colour', reader: 'slows the reader', // #415: the wildcard's two extra categories
}
function foundSummary(defects, payloadBroken) {
  const counts = {}
  for (const d of defects) {
    const k = KIND_WORDS[d && d.category] || 'other'
    counts[k] = (counts[k] || 0) + 1
  }
  const parts = Object.keys(counts).sort((x, y) => counts[y] - counts[x] || (x < y ? -1 : 1)).map((k) => `${counts[k]} ${k}`)
  if (!defects.length) return payloadBroken ? 'a missing-content problem' : 'no issues'
  return `${defects.length} issue${defects.length === 1 ? '' : 's'} (${parts.join(', ')})`
}
// What the compare PAGE says: the kinds, never the counts (compare-choices' user ruling, 2026-10-30: reviewer and
// verify counts go in the run's report, never on the page). foundSummary's counted wording stays in the result.
function foundKinds(defects, payloadBroken) {
  const counts = {}
  for (const d of defects) {
    const k = KIND_WORDS[d && d.category] || 'other'
    counts[k] = (counts[k] || 0) + 1
  }
  const kinds = Object.keys(counts).sort((x, y) => counts[y] - counts[x] || (x < y ? -1 : 1))
  if (!defects.length) return payloadBroken ? 'a missing-content problem' : 'no issues'
  return `${defects.length === 1 ? 'a problem' : 'problems'} (${kinds.join(', ')})`
}

// 2026-10-18: the Measure stage's numbers become user-visible cautions here, in code. A callback
// past callbackMaxPx, a missing callback (or, for the wildcard, a missing call link), text under 12px or a
// sideways scroll is named with the measured px. -1 means "no visible link" and is checked BEFORE the limit
// (G#328: a -1 compared against a limit would read as a pass).
const fmtPx = (n) => String(Math.round(n)).replace(/\B(?=(\d{3})+(?!\d))/g, ',')
const isNum = (x) => typeof x === 'number' && isFinite(x)
const screenOf = (w) => (w <= 600 ? 'a phone' : 'a wide screen')
// The final checks the Measure stage runs on every option, by the plain names the user reads. An option for which
// any of them could not run (an *Error in the summary, no summary at all, a crashed or switched-off Measure stage)
// is never "verified": it gets ONE user line saying the checks could not run, kept apart from "found a problem",
// and no count (Codex 20261101-203844-4bb4ff, finding 6).
const finalCheckNames = () => ['accessibility scan', 'Safari', 'painted contrast', 'script syntax', ...(LOCKED_ON ? ['locked content'] : [])]
const couldNotRun = (names) => `Some final checks could not run (${names.join(', ')}); see the run report.`
function measureFindings(b) {
  const owner = [], notes = []
  if (!MEASURE) {
    notes.push('MEASURE STAGE SWITCHED OFF (args.measure false): none of the final rendered checks ran')
    owner.push(couldNotRun(finalCheckNames()))
    return { owner, notes }
  }
  const wild = !!b.opt.wildcard
  const m = b.measure
  const rows = m && m.ok === true && Array.isArray(m.widths) ? m.widths : []
  const usable = rows.length > 0 && rows.every((r) => r && isNum(r.width) && isNum(r.callbackPx) && isNum(r.telPx) && isNum(r.minFontPx) && isNum(r.overflowPx))
  if (!usable) {
    notes.push(`NOT MEASURED (the Measure stage ${m ? `returned ${m.ok === true ? 'unreadable rows' : `an error: ${m.error || 'no detail'}`}` : 'did not complete'}); run ${measureCmd(b.opt.key, true)} by hand`)
    if (CALLBACK_MAX || wild) owner.push('Where its call and callback links land was not measured.')
    owner.push(couldNotRun(finalCheckNames()))
    return { owner, notes }
  }
  for (const r of rows) {
    const w = r.width
    // #415(e): the Verify button shares the callback's href on one site's service pages, so the note names the measured
    // link by its words and lists the other links the selector matched (the porter can see which button each is).
    const said = typeof r.callbackText === 'string' && r.callbackText ? ` ("${r.callbackText}")` : ''
    const others = (Array.isArray(r.callbackLinks) ? r.callbackLinks : [])
      .filter((l) => l && isNum(l.px) && !(l.px === r.callbackPx && l.text === r.callbackText))
    const otherNote = others.length ? ` (other links with its href: ${others.map((l) => `"${l.text}" ${fmtPx(l.px)} px`).join(', ')})` : ''
    notes.push(`at ${w}px the ${CB_NAME} link${said} ${r.callbackPx < 0 ? 'NOT VISIBLE' : `${fmtPx(r.callbackPx)} px`}${otherNote} and the call link ${r.telPx < 0 ? 'NOT VISIBLE' : `${fmtPx(r.telPx)} px`} into the section, smallest text ${r.minFontPx}px, sideways scroll ${fmtPx(r.overflowPx)} px`)
    if (r.callbackPx < 0) {
      if (CALLBACK_MAX || wild) owner.push(`No ${CB_NAME} link shows on ${screenOf(w)} (${w}px).`)
    } else if (CALLBACK_MAX && r.callbackPx > CALLBACK_MAX) {
      owner.push(`On ${screenOf(w)} (${w}px), the ${CB_NAME} link sits ${fmtPx(r.callbackPx)} px into this section, past the ${fmtPx(CALLBACK_MAX)} px the brief asked for.`)
    }
    if (wild && r.telPx < 0) owner.push(`No call link shows on ${screenOf(w)} (${w}px).`)
    if (r.minFontPx > 0 && r.minFontPx < 12) owner.push(`Some text is ${r.minFontPx}px on ${screenOf(w)} (${w}px); the floor is 12px.`)
    if (r.overflowPx > 0) owner.push(`The page scrolls sideways by ${fmtPx(r.overflowPx)} px on ${screenOf(w)} (${w}px).`)
  }
  checkFindings(m.summary, wild, owner, notes)
  return { owner, notes }
}

// The final summary's locked items a REGULAR option is missing ([] when none, or when there is no summary).
function lockedMissingOf(b) {
  const s = b && b.measure && isObj(b.measure.summary) ? b.measure.summary : null
  return s && Array.isArray(s.lockedMissing) ? s.lockedMissing.filter((x) => typeof x === 'string' && x) : []
}
// Why the final locked-content check gave no verdict ('' when it gave one, when it is off, or when there is no
// summary: a missing summary already gets its own could-not-run line).
function lockedErrorOf(b) {
  const s = b && b.measure && isObj(b.measure.summary) ? b.measure.summary : null
  return LOCKED_ON && s && typeof s.lockedError === 'string' ? s.lockedError : ''
}

// The rendered checks (the measure command's flat summary), on the FINAL fragment: Measure runs after finalize, so
// nothing has fixed what they find. User cautions for what the user can see or must decide (a sideways scroll or
// text under the floor on an iPhone, locked content missing from a regular option, a phone number split over two
// lines), engineer notes for the rest; any finding demotes "verified". A check that did not run (its *Error says
// why, or the field is not there at all) demotes it too, with its own user line: "could not run" is not "found".
function checkFindings(s, wild, owner, notes) {
  if (!isObj(s)) {
    notes.push(`CHECKS NOT RELAYED (axe-core, painted contrast, focus, WebKit, scripts${LOCKED_ON ? ', locked content' : ''}): the Measure relay brought back no summary`)
    owner.push(couldNotRun(finalCheckNames()))
    return
  }
  const list = (k) => (Array.isArray(s[k]) ? s[k].filter((x) => typeof x === 'string' && x) : [])
  if (isNum(s.webkitOverflowPx) && s.webkitOverflowPx > 0) owner.push(`On an iPhone (Safari's engine) the page scrolls sideways by ${fmtPx(s.webkitOverflowPx)} px.`)
  // Finding 7: the same 12px floor as Chromium's minFontPx (0 = no visible text found, -1 = WebKit did not run).
  if (isNum(s.webkitMinFontPx) && s.webkitMinFontPx > 0 && s.webkitMinFontPx < 12) owner.push(`On an iPhone (Safari's engine) some text is ${s.webkitMinFontPx}px; the floor is 12px.`)
  const lm = list('lockedMissing')
  if (lm.length && wild) notes.push(`LOCKED ITEMS THE WILDCARD DOES NOT CARRY (the regular contract's; place them at port): ${lm.join('; ')}`)
  else if (lm.length) {
    notes.push(`LOCKED CONTENT MISSING: ${lm.join('; ')}`)
    const plain = lm.map((x) => x.replace(/\s*\(today \d+, option \d+\)$/, ''))
    owner.push(`Locked content from today's section is missing: ${plain.slice(0, 3).join('; ')}${plain.length > 3 ? '; and more' : ''}.`)
  }
  if (isNum(s.telWrapped) && s.telWrapped > 0) owner.push('A phone number breaks over two lines.')
  const found = []
  for (const [k, what] of [['axeViolations', 'axe-core'], ['contrastPaintedLow', 'painted contrast under 4.5:1'], ['focusUnreached', 'Tab never reaches'], ['focusNoRing', 'no visible change on focus'], ['scriptErrors', 'script errors']]) {
    const xs = list(k)
    if (xs.length) found.push(`${what}: ${xs.join('; ')}`)
  }
  if (found.length) {
    notes.push(`RENDERED CHECKS FOUND (final fragment, not fixed): ${found.join(' | ')}`)
    owner.push('The rendered checks found accessibility or script problems in the final version; they are not fixed yet.')
  }
  // [plain name for the user, engineer name, the summary's error field]. A field that is not a string was not
  // reported, which is not a pass either.
  const notRun = [['accessibility scan', 'axe-core', s.axeError], ['Safari', 'WebKit', s.webkitError],
    ['painted contrast', 'painted contrast', s.contrastPaintedError], ['script syntax', 'scripts', s.scriptError]]
  if (LOCKED_ON) notRun.push(['locked content', 'locked content', s.lockedError])
  const nr = notRun.filter((x) => typeof x[2] !== 'string' || x[2])
  if (nr.length) {
    notes.push(`CHECKS THAT DID NOT RUN (not a pass): ${nr.map((x) => `${x[1]} (${typeof x[2] === 'string' ? x[2] : 'not reported'})`).join('; ')}`)
    owner.push(couldNotRun(nr.map((x) => x[0])))
  }
  if (isNum(s.webkitMinFontPx) && s.webkitMinFontPx >= 0) notes.push(`WebKit on iPhone profiles: smallest text ${s.webkitMinFontPx}px, sideways scroll ${fmtPx(Math.max(0, s.webkitOverflowPx || 0))} px`)
  const ff = list('fontsFailed')
  if (ff.length) notes.push(`fonts that failed to load: ${ff.join(', ')}`)
}

// Portsim: the class-clash report the Measure relay brings back. A collision (a class the fragment's
// own <style> styles that a sitewide stylesheet also styles, one run's ql-caption case) is named in the engineer note
// and in the run's summary (options[].collisions, classCollisions, a log line). A check that did not run is said
// out loud and returns null, never [] ("no collisions").
function clashFindings(b) {
  if (!MEASURE) return { collisions: null, notes: [] }
  const m = b.measure
  if (!m || m.clashOk !== true || !Array.isArray(m.collisions)) {
    return { collisions: null, notes: [`CLASS CLASH NOT CHECKED (${m ? (m.clashError || 'the relay did not report it') : 'the Measure stage did not complete'}); run ${clashCmd(b.opt.key)} by hand.`] }
  }
  const c = m.collisions.filter((x) => typeof x === 'string' && x)
  if (!c.length) return { collisions: [], notes: [] }
  return { collisions: c, notes: [`CLASS COLLISION: this fragment's own <style> styles ${c.map((x) => '.' + x).join(', ')}, which a sitewide stylesheet (${SITEWIDE_CSS.join(' or ') || "the project's css_links"}) also styles, so the option inherits those sitewide rules for every property it does not set. Rename it to a class of its own at port (one run's .ql-caption became .ql-caption-card) or confirm the sitewide rules are wanted; ${clashCmd(b.opt.key)} --human lists the selectors.`] }
}

for (const b of ok) {
  const verifyDied = !b.verify
  const payloadBroken = !!(b.verify && b.verify.payloadIntact === false)
  const defects = liveDefects(b)
  const found = foundSummary(defects, payloadBroken)
  const kinds = foundKinds(defects, payloadBroken)
  const fixedN = (b.finalize && Array.isArray(b.finalize.applied)) ? b.finalize.applied.length : 0
  const hasBlockerDefect = defects.some((d) => d && d.severity === 'blocker')
  const finalizeRan = !!b.finalize
  const stillOpen = (b.finalize && b.finalize.stillOpen) || []
  const hardenFailed = IN_ARTICLE && (!b.harden || b.harden.prefixed < 0)
  const hadFindings = payloadBroken || defects.length > 0 // verify surfaced something to fix
  // ownerCaution is the run's report (result options[].caution, counts included); pageCaution is what the compare
  // page shows (the same words with the counts left out).
  if ((payloadBroken || hasBlockerDefect) && !finalizeRan) {
    // WORST case: a contract break or a BLOCKER-severity defect that the finalize pass never ran on.
    b.status = 'blocked'
    b.ownerCaution = b.pageCaution = '' // never shown - blocked options are excluded from the page entirely
    b.integrationNotes = `Known-broken: verify found ${payloadBroken ? 'a contract/payload break' : 'a BLOCKER-severity defect'} and the finalize patch pass did NOT run, so it is unpatched. NOT shown; fix + re-run to include it.`
  } else if (verifyDied) {
    b.status = 'unverified'
    b.ownerCaution = b.pageCaution = 'Not yet checked: judge the look, but this one needs a review pass before it could ship.'
    b.integrationNotes = 'UNVERIFIED — the adversarial verify pass did not complete, so a11y / no-JS / contract fidelity were NOT checked. Re-verify before lifting it.'
  } else if (hadFindings && !finalizeRan) {
    b.status = 'caution'
    b.ownerCaution = `Judge the look only: review found ${found}, and they are not fixed yet.`
    b.pageCaution = `Judge the look only: review found ${kinds}, and they are not fixed yet.`
    b.integrationNotes = `CAUTION — verify found ${defects.length} defect(s)${payloadBroken ? ' + a contract break' : ''} and the finalize patch pass did not run, so they are UNPATCHED. Fix before lifting.`
  } else if (stillOpen.length > 0) {
    b.status = 'caution'
    b.ownerCaution = `Judge the look only: review found ${found}; ${fixedN} fixed, ${stillOpen.length} still need${stillOpen.length === 1 ? 's' : ''} a decision or a fix.`
    b.pageCaution = `Judge the look only: review found ${kinds}, and not all of them are fixed yet.`
    b.integrationNotes = `CAUTION — the finalize pass left ${stillOpen.length} item(s) OPEN: ${stillOpen.join('; ')}. Re-check/fix before lifting.`
  } else if (hadFindings) {
    // finalize ran + left nothing open, but there is NO re-verify stage — the patch is UNCONFIRMED,
    // not proven clean. A patched option is never "verified"; only a clean verify is.
    b.status = 'caution'
    b.ownerCaution = `Review found ${found}; all were fixed, and the fixes have not been re-checked.`
    b.pageCaution = `Review found ${kinds}; all were fixed, and the fixes have not been re-checked.`
    b.integrationNotes = `CAUTION — verify found ${defects.length} defect(s)${payloadBroken ? ' + a contract break' : ''}; the finalize pass reports them patched, but there is NO re-verification, so the fix is unconfirmed. Re-check the patched areas before lifting.`
  } else if (hardenFailed) {
    b.status = 'caution'
    b.ownerCaution = b.pageCaution = 'Colours may not be final on this one: a styling step did not finish.'
    b.integrationNotes = `CAUTION — in-article specificity hardening did not complete; the ${IA_HOST} host repaint may show. Re-run ${hardenCmd(b.opt.key)} before lifting.`
  } else {
    // verify ran, payload intact, ZERO defects (+ harden ok in-article) — a genuinely clean result.
    b.status = 'verified'
    b.ownerCaution = b.pageCaution = ''
    b.integrationNotes = ''
  }
  if (b.status !== 'blocked') {
    const mf = measureFindings(b)
    if (mf.owner.length) {
      if (b.status === 'verified') b.status = 'caution'
      b.ownerCaution = [b.ownerCaution, mf.owner.join(' ')].filter(Boolean).join(' ')
      b.pageCaution = [b.pageCaution, mf.owner.join(' ')].filter(Boolean).join(' ')
    }
    if (mf.notes.length) b.integrationNotes = [b.integrationNotes, `MEASURED: ${mf.notes.join('; ')}.`].filter(Boolean).join(' ')
    b.measureCautions = mf.owner
    const cf = clashFindings(b)
    b.collisions = cf.collisions
    if (cf.notes.length) b.integrationNotes = [b.integrationNotes, ...cf.notes].filter(Boolean).join(' ')
  }
  if (b.opt.wildcard) {
    const left = (b.design && Array.isArray(b.design.factsLeftOut)) ? b.design.factsLeftOut : []
    if (left.length) b.integrationNotes = [b.integrationNotes, `WILDCARD LEFT OUT (place these elsewhere at port): ${left.join('; ')}.`].join(' ').trim()
    // The theme findings finalize never saw. A colour finding filed under theme instead of palette would be dropped
    // with them, so the porter can see every one.
    const skipped = ((b.verify && b.verify.defects) || []).filter((d) => d && d.category === 'theme')
    if (skipped.length) b.integrationNotes = [b.integrationNotes, `WILDCARD HOUSE-LAYOUT FINDINGS NOT APPLIED (on purpose; any about colour should have been category palette): ${skipped.map((d) => `line ${d.line} "${d.quote}": ${d.issue}`).join('; ')}.`].join(' ').trim()
  }
  // #94 (ported 2026-10-15): the compare page is read by the USER, so `.caution` carries only the plain-English
  // ownerCaution; the engineer detail travels in integrationNotes (returned below).
  b.caution = b.ownerCaution
}
const blocked = ok.filter((b) => b.status === 'blocked').map((b) => b.opt.key)
if (blocked.length) log(`section-options: BLOCKED ${blocked.length} known-broken option(s) from the compare page: [${blocked.join(', ')}] (payload break OR blocker-severity defect, unpatched — finalize pass never ran) — fix + re-run to include them`)
const shown = ok.filter((b) => b.status !== 'blocked')
const classCollisions = {}
for (const b of shown) if (Array.isArray(b.collisions) && b.collisions.length) classCollisions[b.opt.key] = b.collisions
const clashKeys = Object.keys(classCollisions)
if (clashKeys.length) log(`section-options: CLASS COLLISION in ${clashKeys.map((k) => `opt-${k} (${classCollisions[k].map((x) => '.' + x).join(', ')})`).join('; ')}: the fragment restyles a class the sitewide CSS also styles; rename it at port or confirm (integrationNotes)`)
const clashUnchecked = shown.filter((b) => MEASURE && b.collisions == null).map((b) => b.opt.key)
if (clashUnchecked.length) log(`section-options: WARNING — the class-clash check did not run for [${clashUnchecked.join(', ')}]; run ${clashCmd('<key>')} by hand`)

if (shown.length < 2) {
  log(`section-options: fewer than 2 showable options (${ok.length} built, ${blocked.length} blocked as known-broken) — no compare page. Fix the blocked/failed options and re-run.`)
  return { error: 'fewer than 2 showable options survived', compareFile: null, blockedOptions: blocked, options: ok.map((b) => ({ key: b.opt.key, name: b.opt.name, status: b.status })) }
}

// ---- Assemble: the compare-choices manifest (barrier: every option finalized, hardened and measured) ----
// The user's page is the shared compare-choices.py page: each option in its own frame of the REAL page with its
// scripts running, Keep as is first and Codex last. So this stage builds no HTML: it builds the manifest in code and
// one relay agent hands it to section-options-compare.py, which checks the copy against a digest, fills in the base
// (the pinned commit) and the pages from the project, and runs compare-choices' own check. The stacked comparison
// page one project's copy assembled (its chrome, pick-bar, banners, script scrub and reveal neutralizer) is gone; the merge
// ledger lists each part and why.
phase('Assemble')
// #198: the lede no longer BLINDLY claims "all identical" — it says so only when every shown option
// is verified; otherwise it names the flagged ones so the user can't mistake an unverified option
// for a checked one.
// #415: the contract claims describe the REGULAR options only. The wildcard keeps a smaller contract (true facts,
// the regulated-claims rules, the call and callback links, phone readability, the brand colours) and gets a sentence of its own.
const regularShown = shown.filter((b) => !b.opt.wildcard)
const wildShown = shown.find((b) => b.opt.wildcard) || null
const allClean = regularShown.every((b) => b.status === 'verified')
const flaggedShown = regularShown.filter((b) => b.status !== 'verified')
// The contract warning is keyed on the CONTENT check, not the status label: a "caution" option whose
// verify found its payload intact (it was flagged for fixed-but-unconfirmed a11y/voice/theme defects)
// keeps the locked contract, and saying otherwise made the #398 intro tell the user all three options
// "may NOT preserve the locked contract" when every one was payload-intact. Unknown (verify died) and
// payloadIntact=false both still warn, and so does locked content the FINAL fragment's locked-content check found
// missing (Codex 20261101-203844-4bb4ff, finding 8: the intro said every option passed while one lacked its form action).
// A locked-content check that ran on the final fragment but gave no verdict (its lockedError: "nothing to check", a
// section text found 0 or 2 times, no such id) is not a pass either: Codex 20261112-112025-029ba3 #3, the intro said
// "Every option passed the locked-content check" over two options that each said it could not run.
const contractAtRisk = regularShown.filter((b) => !b.verify || b.verify.payloadIntact !== true || lockedMissingOf(b).length > 0 || !!lockedErrorOf(b))
const contractIntact = regularShown.filter((b) => !contractAtRisk.includes(b))
const riskWord = (b) => (!b.verify ? ' NOT CHECKED' : b.verify.payloadIntact !== true ? ' FAILED the content check'
  : lockedMissingOf(b).length ? ' is missing locked content' : ' could not be checked for locked content')
// Six non-form runs rewrote this by hand: a section with no lead form has no endpoint and no anti-spam slot.
const SAME_CONTRACT = HAS_FORM ? 'same endpoint, fields, anti-spam slot, and required content' : 'same required facts, links and headings'
const SAME_BEHAVIOUR = HAS_FORM ? 'All submit/behave identically' : 'All carry the same content'
const letters = (bs) => bs.map((b) => b.opt.key.toUpperCase()).join(', ')
// Plain text throughout (compare-choices prints the lede and each choice's text as text, so an HTML entity would
// show as typed).
let introClaim = ''
if (!regularShown.length) {
  introClaim = ''
} else if (contractAtRisk.length) {
  // Checked first: a content-check failure outranks every status label, so neither clean claim below can sit over it.
  introClaim = `Warning: ${contractAtRisk.length} of ${regularShown.length} option(s) (${contractAtRisk.map((b) => b.opt.key.toUpperCase() + riskWord(b)).join('; ')}) may NOT preserve the locked contract; re-verify before lifting one.${contractIntact.length ? ` ${letters(contractIntact)} passed the locked-content check (${SAME_CONTRACT}); only the layout and feel differ.` : ''}`
} else if (allClean) {
  introClaim = `${SAME_BEHAVIOUR} (${SAME_CONTRACT}); only the layout and feel differ.`
} else {
  introClaim = `Every option passed the locked-content check (${SAME_CONTRACT}); only the layout and feel differ. ${flaggedShown.length === 1 ? `Option ${letters(flaggedShown)} has a note` : `Options ${letters(flaggedShown)} have a note`} about smaller fixes.`
}
const wildIntro = !wildShown ? '' : ` The Wildcard keeps the brand colours but leaves the house layout on purpose, and may leave some of the section's facts to the rest of the page; it keeps every fact it states true,${REGULATED ? ' the regulated-claims rules,' : ''} the call and callback links, and phone readability${wildShown.verify && wildShown.verify.payloadIntact === true ? ' (its truth-and-links check passed)' : wildShown.verify ? ' (warning: it FAILED its truth-and-links check, see its note)' : ' (warning: NOT CHECKED)'}.`
const anySpam = HAS_FORM ? ' Anti-spam widgets are inert on the compare page (they activate on the live domain), and no form there sends.' : ''
const tagOf = (b) => (b.opt.wildcard ? 'Wildcard' : `Option ${b.opt.key.toUpperCase()}`)
// Four rollout runs hand-fixed a pitch that a finalize patch had made stale; finalize now returns the corrected one.
const pitchOf = (b) => (b.finalize && typeof b.finalize.pitch === 'string' && b.finalize.pitch.trim()) || b.design.pitch
const plainLine = (s) => String(s == null ? '' : s).replace(/\s+/g, ' ').trim()

// FNV-1a 32 over the UTF-8 bytes of a string, as 8 hex digits: section-options-compare.py computes the same over its
// compact re-serialization of the draft and refuses a draft that does not match, so an agent's copy that drifted on
// the way is never served. No TextEncoder or Buffer (the Workflow sandbox has neither for sure).
function fnv1a32(str){let h=0x811c9dc5;const add=(b)=>{h^=b;h=Math.imul(h,0x01000193)>>>0};for(const ch of str){const c=ch.codePointAt(0);if(c<0x80)add(c);else if(c<0x800){add(0xc0|(c>>6));add(0x80|(c&63))}else if(c<0x10000){add(0xe0|(c>>12));add(0x80|((c>>6)&63));add(0x80|(c&63))}else{add(0xf0|(c>>18));add(0x80|((c>>12)&63));add(0x80|((c>>6)&63));add(0x80|(c&63))}}return('0000000'+h.toString(16)).slice(-8)}

// The page the frames open first: args.page, else the reference's own URL path when it sits in the docroot (the
// URL compare-choices serves it at: /d/ for d/index.html).
function referencePage() {
  const ref = normPath(REFERENCE)
  if (!ref || !ref.startsWith(DOCROOT + '/')) return ''
  const rel = ref.slice(DOCROOT.length + 1)
  if (rel === 'index.html') return '/'
  if (rel.endsWith('/index.html')) return '/' + rel.slice(0, -'index.html'.length)
  return '/' + rel
}
// Codex's whole-page take (codex-page.py sandbox, run beside this workflow): the last choice, a folder choice. The
// draft names Codex's own folder; section-options-compare.py (the compare relay's command) copies it into
// <outDir>/codex-site/ and names that, since a workflow cannot write a file and the folder is on this machine only.
let codexSkipped = null
let codexChoice = null
if (a.codex != null) {
  const cx = isObj(a.codex) ? a.codex : null
  if (!cx || typeof cx.folder !== 'string' || !cx.folder || typeof cx.call !== 'string' || !cx.call) {
    codexSkipped = 'args.codex needs {folder, call} (the site folder codex-page.py sandbox built and its call id): the Codex choice was left off the compare page'
    log(`section-options: WARNING — ${codexSkipped}`)
  } else {
    codexChoice = { c: 'codex', kind: 'folder', name: plainLine(cx.name) || "Codex's take", text: plainLine(cx.text) || "Codex's own take on the whole page, built beside this run.", folder: cx.folder }
    if (isObj(cx.map)) codexChoice.map = cx.map
    codexChoice.codex_call = cx.call
  }
}
// One choice per shown option. `c` is the option's key: the port wrap's frame script finds the option by .opt-<c>.
// The user caution rides in _caution, which section-options-compare.py keeps whole at the end of the 60-word text.
const choices = [{ c: 'keep', kind: 'keep', name: 'Keep as is', text: 'No change.' }]
for (const b of shown) {
  const ch = { c: b.opt.key, kind: 'fragment', name: `${tagOf(b)}: ${plainLine(b.design.name || b.opt.name)}`, text: plainLine(pitchOf(b)) }
  if (b.pageCaution) ch._caution = plainLine(b.pageCaution)
  ch.fragment_file = `${SLUG}-options/opt-${b.opt.key}.html`
  choices.push(ch)
}
if (codexChoice) choices.push(codexChoice)
// The workflow's own keys for section-options-compare.py. An absent key is left out, never null (the script
// refuses an unknown or wrongly typed key).
const so = {}
if (REPLACE_ID) so.replace_id = REPLACE_ID
else if (REPLACE_TEXT) so.replace_text = REPLACE_TEXT
const firstPage = a.page ? String(a.page) : referencePage()
if (firstPage) so.page = firstPage
if (a.at) so.at = String(a.at)
so.rollout_pages = ROLLOUT_PAGES
if (PORT_WRAP) so.port_wrap = PORT_WRAP
if (REFERENCE) so.reference = REFERENCE
const lede = plainLine(`${shown.length} treatments of "${TITLE}", each applied to the real page. ${introClaim}${wildIntro}${anySpam} Keep as is shows the page as it is today.`)
const draft = {
  title: `${TITLE}: ${shown.length} options`,
  lede,
  id: `${SLUG}-options`,
  decisions: [{ id: SLUG, title: TITLE, why: `A redesign of this section: each choice is one treatment, shown in the real page${PW ? ' at the width the port gives it' : ''}.`, choices }],
  _so: so,
}
const draftText = JSON.stringify(draft)
const compareDigest = fnv1a32(draftText)
const compareSkipped = !REPLACE_ID && !REPLACE_TEXT
  ? (REPLACE_TEXT_FILE
    ? 'only args.replaceTextFile was given, and that file feeds the locked-content check only: section-options-compare.py takes replace_text inline, so pass args.replaceText too (the same text) or args.replaceId to get the page'
    : 'no args.replaceId (the id of the section\'s element on the real page) or args.replaceText, so compare-choices has nothing to swap each option in for')
  : null

let compare = null
if (compareSkipped) {
  log(`section-options: compare page SKIPPED — ${compareSkipped}. The fragments, the per-option results and compareManifest are still returned; re-run with replaceId to get the page.`)
} else {
  compare = await safeAgent(`Write ONE file and run ONE command, then relay what the command prints. You are in the project's repo root.

1. With the Write tool, create the file ${COMPARE_DRAFT} (give the Write tool its absolute path: the repo root, which is your working directory, joined with that relative path). Its ENTIRE content is the one line of JSON between the two marker lines below, copied character for character: no reformatting, no added or removed spaces, no changed escapes, no markers.
-----BEGIN DRAFT-----
${draftText}
-----END DRAFT-----

2. From the repo root, run exactly (Bash tool; the interpreter is "python", never "python3"):

${compareCmd(compareDigest)}

It checks the draft against the digest (a copy that changed on the way is refused, never served), fills in the page base and the pages from the project, writes ${COMPARE_FILE}, runs compare-choices' check on it, and prints ONE line of JSON. Relay that line faithfully in the structured output: ok, compare, pin, pages, rolloutPages, warnings, check (-1 when it is null), checkTail, serve and portWrapUnhosted (left out when the line has null or no such field), with note "". If it prints a line starting "SECTION-OPTIONS-COMPARE REFUSED" instead, set ok=false and put that whole line in note. If it fails any other way, set ok=false and put the error output in note. Do NOT edit the draft or ${COMPARE_FILE} yourself, do NOT re-run it with a different digest, and do NOT redirect output to any absolute path.`,
    { label: 'compare', phase: 'Assemble', effort: 'low', model: MODEL, schema: COMPARE_SCHEMA },
    // F2b: a crashed relay must not abort the run: the manifest is returned and the main thread writes it.
    { ok: false, note: 'COMPARE RELAY CRASHED — compare.json was not written; write result.compareManifest from the main thread (nextStep)', _crashed: true },
    (p, o) => relayAgent(p, o, compareRelayFailed))
}
const compareOk = compareSkipped ? null : !!(compare && compare.ok === true)
const compareNote = compare && typeof compare.note === 'string' ? compare.note : ''
const strList = (x) => (Array.isArray(x) ? x.filter((s) => typeof s === 'string') : [])
const comparePages = strList(compare && compare.pages)
const rolloutPages = strList(compare && compare.rolloutPages)
// #415(e), Codex 20261101-203844-4bb4ff finding 5: the port wrap's frame script runs quietly when a page has no host
// element around the section (it widens nothing), so the compare step reports the shown pages whose section has no
// host (portWrapUnhosted). The options count as shown at the port width only when compare.json was written and
// checked AND that list came back empty; a page in it, or no list at all, is said out loud (an older scrub warned when it
// could not establish that every option was widened).
const portWrapUnhosted = PW && compare && Array.isArray(compare.portWrapUnhosted) ? strList(compare.portWrapUnhosted) : null
const portWrapped = !!PW && compareOk === true && Array.isArray(portWrapUnhosted) && portWrapUnhosted.length === 0
const portWrapWarning = !PW || compareSkipped || portWrapped || compareOk !== true ? null
  : portWrapUnhosted === null
    ? `portWrap "${PORT_WRAP}": the compare step did not report whether each shown page has a .${PW.host} host around the section, so the options may show at the column width, not the port width`
    : `portWrap "${PORT_WRAP}": on ${portWrapUnhosted.join(', ')} the section has no .${PW.host} host around it, so the options show there at the column width, not the port width`
if (portWrapWarning) log(`section-options: WARNING — ${portWrapWarning}`)
const compareWarnings = [...strList(compare && compare.warnings), ...(codexSkipped ? [codexSkipped] : []), ...(portWrapWarning ? [portWrapWarning] : [])]
const serveCommand = compareSkipped ? null : (compare && typeof compare.serve === 'string' && compare.serve) || `python "$HOME/.claude/compare-choices.py" serve "${COMPARE_FILE}"`
if (compare && !compareOk) log(`section-options: WARNING — compare.json was NOT written and checked (${compareNote || (compare.checkTail ? `compare-choices check: ${compare.checkTail}` : 'the relay gave no detail')}); write result.compareManifest from the main thread (nextStep)`)
for (const w of strList(compare && compare.warnings)) log(`section-options: compare warning — ${w}`)

const totalFixed = shown.reduce((n, b) => n + ((b.finalize && b.finalize.applied) ? b.finalize.applied.length : 0), 0)
log(`section-options: ${compareOk ? `wrote ${COMPARE_FILE} (pages: ${comparePages.join(', ') || '(none listed)'}; ${rolloutPages.length} page(s) carry the section)` : `compare page NOT ready`} — ${shown.length} options${blocked.length ? ` (${blocked.length} blocked)` : ''}, ${totalFixed} defect(s) patched${IN_ARTICLE ? `, in-article hardening ${unhardened.length ? `INCOMPLETE on [${unhardened.join(', ')}]` : 'complete'}` : ''}.`)

const liftStep = `the user picks Keep as is or one option; lift that option's FRAGMENT FILE (${OPTS_DIR}/opt-<key>.html) into the real page${IN_ARTICLE ? ` (in-article fragments are already ${IA_PREFIX}-hardened, no by-hand CSS transform needed)` : ''}${REPLACE_ID ? ` with its section id put back to "${REPLACE_ID}"` : ''}${PW ? ` and apply the ${PORT_WRAP} port wrap` : ''}, and run its own gate (page-port-audit / ship-check) at integration.`
// Plain status and working links (2026-11-05): this run ends with a command, not a link, so "ready"
// could reach the user with nothing to click. compare-choices.py serve prints its COMPARISON PAGE line only after
// the running page answered a request of its own; the session waits for that line and passes on that exact link.
const linkStep = `Wait for it to print its "COMPARISON PAGE: http://127.0.0.1:<port>/" line (it prints that only after the page has answered a request of its own), then give the user that exact link in plain words. If it prints a line starting "COMPARE-CHOICES REFUSED" instead, the comparison page is not up: tell the user that in plain words with the reason that line gives, and give no link. Never call the options ready before the link has printed.`
const nextStep = compareSkipped
  ? `No compare page: ${compareSkipped}. Re-run with args.replaceId (the fragments are in ${OPTS_DIR}/); then ${liftStep}`
  : compareOk
    ? `Serve ${COMPARE_FILE} with compare-choices.py from a Terminal tab, which outlives this turn (the user clicks after it ends): ${serveCommand}.${portWrapWarning ? ` Tell the user first: ${portWrapWarning}.` : ''} ${linkStep} Then ${liftStep}`
    : `${COMPARE_FILE} was NOT written or did not pass compare-choices' check (${compareNote || 'see compareWarnings'}). From the repo root, write JSON.stringify(result.compareManifest) exactly to ${COMPARE_DRAFT}, run ${compareCmd(compareDigest)}, fix what it refuses, then serve it with ${serveCommand} from a Terminal tab. ${linkStep} Then ${liftStep}`

return {
  compareFile: compareSkipped ? null : COMPARE_FILE,
  compareManifest: draft,
  compareDigest,
  compareOk,
  compareSkipped,
  compareNote,
  comparePages,
  rolloutPages,
  compareWarnings,
  serveCommand,
  section: SECTION,
  optionsDir: OPTS_DIR,
  designContextSources: contextSources,
  inArticle: IN_ARTICLE,
  totalDefectsPatched: totalFixed,
  droppedOptions: failed,
  blockedOptions: blocked,
  unverifiedOptions: unverified,
  unhardenedOptions: unhardened,
  // #415: whether the wildcard ran, its seed, or why it was skipped.
  wildcard: { requested: !!WILDCARD_ARG, on: WILDCARD_ON, sourceId: (WILDCARD_ARG && WILDCARD_ARG.sourceId) || null, skipped: WILDCARD_SKIPPED, shown: !!wildShown },
  // Codex's take: used as the last compare choice, or why it was left off.
  codex: { given: a.codex != null, used: !!codexChoice, skipped: codexSkipped },
  callbackMaxPx: CALLBACK_MAX,
  // #415(e): null without portWrap. On the compare page the wrap is a frame script section-options-compare.py adds to
  // every option choice (host gets the class, the side card goes, the sheet's rule is inlined when the page lacks it).
  // widened is true only when compare.json was written and checked and every shown page has the host (unhosted []);
  // unhosted is the compare step's list (null = not reported), warning what the log and compareWarnings say.
  portWrap: PW ? { name: PORT_WRAP, host: PW.host, add: PW.add, remove: PW.remove || null, widened: portWrapped, unhosted: portWrapUnhosted, warning: portWrapWarning } : null,
  // Portsim: { <key>: [class, ...] } for every shown option with a class collision; {} when none.
  classCollisions,
  hasForm: HAS_FORM,
  // F9 trial: how many relay agents (harden, measure, compare) ran as Explore and how many needed the default-type retry.
  relays: { cheapRelays: CHEAP_RELAYS, ranCheap: relayStats.ranCheap, fellBack: relayStats.fellBack, fellBackLabels: relayStats.fellBackLabels },
  options: shown.map((b) => ({
    key: b.opt.key,
    name: b.design.name,
    wildcard: !!b.opt.wildcard,
    pitch: pitchOf(b),
    fragment: `${OPTS_DIR}/opt-${b.opt.key}.html`,
    status: b.status,
    caution: b.caution || null,
    pageCaution: b.pageCaution || null, // what the compare page shows (no reviewer counts)
    integrationNotes: b.integrationNotes || null, // engineer-facing detail; never shown on the user's page
    // #198: `verified` means the option passed a CLEAN verify (status === 'verified') — NOT merely
    // "verify ran". A consumer keying on `option.verified` must never see true for a caution/blocked
    // option. Use `verifyRan` if you only need to know the verify stage completed.
    verified: b.status === 'verified',
    verifyRan: !!b.verify,
    payloadIntact: b.verify ? b.verify.payloadIntact : null,
    verdict: b.verify ? b.verify.verdict : null,
    defectsFixed: (b.finalize && b.finalize.applied) || [],
    defectsLeftOpen: (b.finalize && b.finalize.stillOpen) || [],
    hardened: b.harden ? { prefixed: b.harden.prefixed, alreadyPrefixed: b.harden.alreadyPrefixed, warnings: b.harden.warnings } : null,
    a11yNotes: b.design.a11yNotes,
    noJsBehavior: b.design.noJsBehavior,
    factsLeftOut: (b.design && b.design.factsLeftOut) || [],
    measure: b.measure || null, // the Measure stage's rows and checks summary (added 2026-10-18); null when skipped or crashed
    measureCautions: b.measureCautions || [],
    collisions: b.collisions === undefined ? null : b.collisions, // the class-clash list; null = not checked (never read as [])
  })),
  nextStep,
}
