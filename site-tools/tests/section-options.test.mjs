// section-options.test.mjs -- the guard for the shared section-options workflow (workflows/section-options.js).
//
// Ported from one website project's .claude/workflows/tests/crash-safety.test.mjs (its section-options cases): the same
// harness (the workflow body wrapped in an async function with STUBBED agent/pipeline/phase/log/args globals and an
// agent() that returns a schema-shaped object per label, or THROWS for a designated unit), the same cases, with
// three changes the shared workflow brought:
//   - every run passes args.siteTools, a fixture project block (MAIN_TOOLS has the shape of one real site's values,
//     its facts invented; MAIN_DEC13 is MAIN_TOOLS with the wildcard palette text the user released on 2026-12-13;
//     OTHER_TOOLS is a made-up second project whose every value is distinct), and the cases prove the values come
//     from it;
//   - the stacked comparison page is gone, so the assertions on the old assembler prompt moved to result.compareManifest
//     (what compare-choices.py serves) and to the compare relay's prompt; the page-chrome cases went with the page;
//   - the checks folded in from two projects' October rounds (the verifier runs them first; Measure relays
//     their summary and turns it into cautions) and the compare step (digest, _so keys, skip, relay failure).
//
// Run:  node site-tools/tests/section-options.test.mjs                      (exit 0 = all pass)
//       SO_WORKFLOW=<path> node ...section-options.test.mjs                  (test another copy: the mutation battery)
//       node ...section-options.test.mjs --print-fixtures                    (the fixture blocks, for tests/test-section-options.py
//                                                                             to validate against roster.json's config spec)
//       node ...section-options.test.mjs --emit-next-step                    (a compareOk run's and a refused relay's nextStep,
//                                                                             for tests/test-section-options.py)
//       node ...section-options.test.mjs --emit-wildcard-verify FILE         (the Wildcard verify rendered from the JSON
//                                                                             sitetools.py printed, for tests/test-section-options.py)
// Guard of the guard: site-tools/tests/test-section-options-workflow-mutations.py.
// tests/test-section-options.py, named below, is a repo-level runner kept in the central tooling repo.

import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const HERE = path.dirname(fileURLToPath(import.meta.url))
const WF_FILE = process.env.SO_WORKFLOW ? path.resolve(process.env.SO_WORKFLOW) : path.resolve(HERE, '..', '..', 'workflows', 'section-options.js')

// ---- fixtures: two projects' section-options blocks ({site, tool}, the JSON `sitetools.py args section-options` prints, less its home) ----
const MAIN_MEM = 'continuation/memory'
const MAIN_TOOLS = {
  site: { docroot: 'public', sandbox_dir: 'sandbox' },
  tool: {
    design_context: {
      design_system: `${MAIN_MEM}/project_design_system.md`,
      visual_prefs: `${MAIN_MEM}/site-visual-prefs-wide-rich.md`,
      voice: `${MAIN_MEM}/site_human_voice.md`,
      critical_rule: { label: 'SIDE-STRIPE EXCEPTION', what: 'the side-stripe / left-accent-border exception' },
      visual_prefs_inline: 'roomy + layered, NOT narrow/plain/text-wall; sandstone-callout rhythm; --fg is PALE / --surface dark — do not "correct" the inversion',
      design_rules_hint: 'palette, the --fg is PALE / --surface is dark inversion (do NOT "correct" it), sandstone-callout rhythm on long content, section rhythm, hero treatment',
      contrast_note: 'contrast on sandstone/white surfaces (no white-on-sandstone button text)',
      rhythm_note: 'sandstone rhythm honored',
    },
    regulated: {
      page_kind: 'regulated',
      scope_files: [`${MAIN_MEM}/claims_products.md`, `${MAIN_MEM}/claims_service_scope.md`, `${MAIN_MEM}/claims_payment_scope.md`, `${MAIN_MEM}/claims_content_framing.md`],
      canon: `${MAIN_MEM}/canonical_facts.yaml`,
      rules: 'No financing-as-service, Premium-not-at-Northside, no installment-discount or introductory-offer language, "$99/month flat rate", "guaranteed results" banned, Express plan weekly/monthly only.',
      precedence: `Canon precedence (#211): those specific values are convenience copies. Authority order: the OWNING source file (named in ${MAIN_MEM}/canonical_facts.yaml's source: field for each fact — e.g. Premium-not-at-Northside is matrix-owned, not a claims_* file) > ${MAIN_MEM}/canonical_facts.yaml (a derived registry; its canonical: text is reference-only) > this embedded prose. On a registry-vs-source disagreement the owning source wins and the registry is the stale copy. If a regulated fact you'd emit disagrees with canon, take the value from its OWNING source file (never the stale convenience copy) and list the drift in selfReportedRisks.`,
      services_owner: `${MAIN_MEM}/project_location_services_matrix.md`,
    },
    css_links: ['/styles.css', '/redesign.css'],
    in_article: { prefix: '.article-body', chain: ['section.section.light', 'div.container', 'div.article-body.prose-content'],
      note: 'The host repaints text via (0,1,1) rules (.prose-content h2/h3/p/li/a force dark article colors — on a dark module band that computes dark-on-dark invisible) and leaks li::before dots + h2 border-top bands into inlined modules.' },
    port_wraps: { fullspan: { host: 'rail-grid-wrap', add: 'fullspan-wrap', main: 'rail-grid-main', sheet: 'redesign.css', outer: ['section.section.light'], remove: 'aside.rail-grid-aside',
      note: 'this section takes the side card\'s column too: about 980px wide in a 1280 window' } },
    cta: { callback_selector: 'a[href$="#request-info"]', callback_name: 'Request a Callback', call_name: 'Call' },
    wildcard: {
      house: 'light article panels inside a dark evergreen frame, Playfair Display type over Source Sans body, sandstone callout panels, small uppercase letter-spaced labels and eyebrows, and editorial "fullspan" layouts with a fact rail beside a narrative column',
      palette: 'BRAND COLOUR (fixed for every option, the Wildcard included: the user wants each option to look like it belongs to Example Brand): every colour you paint (text, grounds, borders, rules, shadows, gradients, SVG fills and strokes, dither and pattern fills) is one of DESIGN.md\'s colour tokens, or a tint, shade or transparency of one. The brand hues are pine, fernleaf, stone, fog and bark. Small green text on a light ground uses the AA text tokens accent-strong (links) or label-ink (labels), with accent-stronger for hover and focus, never pine. Grounds and body text use DESIGN.md\'s neutrals and text inks (paper, pale-panel, quiet-panel, the sandstones, the forest and moss greens, ink, copy-ink, text-ink, note-ink). A hue from anywhere else, the seed world\'s own colours included, is a defect. Read the values in DESIGN.md\'s front-matter colors: block and its "## Colors" section only; the rest of that file describes the house layout this option may leave. Carry the world\'s colour IDEA into these tokens (how few colours it uses, its contrast, flat or dithered fills), never its hues.',
      palette_tokens: ['pine', 'fernleaf', 'stone', 'fog', 'bark', 'accent-strong', 'accent-stronger', 'label-ink'],
    },
  },
}
// The main fixture's wildcard block as that site carries it since the user released its fixed palette on 2026-12-13
// ("get creative, and breath NEW life into the website"): the palette text allows new hues that keep the brand's
// identity, and the block has no palette_mode, so it still gets the token-only check until the site opts in with
// "project".
const MAIN_DEC13_PALETTE = 'BRAND (the user, 2026-12-13: the old fixed palette is released; "We need to stay on brand but we need to work outside the box, get creative, and breath NEW life into the website"). Every option, the Wildcard included, must still look like it belongs to Example Brand: a green-and-amber identity carried through the section, with any new colours used deliberately as a small coherent set. Hues outside DESIGN.md\'s tokens are allowed. Defects: colours that stop the section reading as Example Brand (no green or amber anywhere), a scattered one-off palette, large stark-white grounds, and any text under 4.5:1 contrast against what is painted behind it. DESIGN.md\'s colors: block lists the live site\'s current values (accent-strong and label-ink pass AA for small green text on light grounds); use them where they help, never as a limit.'
const withWildcard = (tools, extra) => ({ site: tools.site, tool: { ...tools.tool, wildcard: { ...tools.tool.wildcard, ...extra } } })
const MAIN_DEC13 = withWildcard(MAIN_TOOLS, { palette: MAIN_DEC13_PALETTE })
// The same block opted in: what the site writes to make its palette text the Wildcard's colour rule.
const MAIN_PROJECT = withWildcard(MAIN_DEC13, { palette_mode: 'project' })
// A second project, every value distinct (OTH-*), with no in_article, port_wraps or wildcard block and no canon.
const OTHER_TOOLS = {
  site: { docroot: 'site', sandbox_dir: 'design-lab' },
  tool: {
    design_context: { design_system: 'docs/OTH-design.md', visual_prefs: 'docs/OTH-prefs.md', voice: 'docs/OTH-voice.md',
      critical_rule: { label: 'OTH-CHROME RULE', what: 'the OTH-banned chrome list' }, contrast_note: 'OTH-contrast on teal panels', rhythm_note: 'OTH-rhythm honored' },
    regulated: { page_kind: 'OTH-finance', scope_files: ['docs/OTH-scope.md'], rules: 'OTH-RULE: never name a donor product.', services_owner: 'docs/OTH-services.md' },
    css_links: ['/oth-main.css'],
    cta: { callback_selector: 'a.oth-book', callback_name: 'Book a Visit', call_name: 'Phone us' },
  },
}
if (process.argv.includes('--print-fixtures')) {
  console.log(JSON.stringify({ main: MAIN_TOOLS, main_dec13: MAIN_DEC13, main_project: MAIN_PROJECT, other: OTHER_TOOLS }))
  process.exit(0)
}
// The main fixture's words and paths: none may reach any prompt, schema or manifest of a run with OTHER_TOOLS.
const MAIN_TOKENS = ['continuation/memory', 'project_design_system', 'site-visual-prefs', 'site_human_voice', 'SIDE-STRIPE', 'side-stripe',
  'prose-content', '.article-body', 'request-info', 'Request a Callback', 'REQUEST A CALLBACK', 'financing-as-service', 'Premium-not-at-Northside', 'canonical_facts',
  'fullspan', 'rail-grid', 'redesign.css', '/styles.css', 'Example Brand', 'sandstone', 'Playfair', 'evergreen', 'fernleaf', 'roomy + layered',
  'project_location_services_matrix', 'public/']

// ---- harness ----
// The harness's pipeline(): each item flows through all stages; a stage that throws drops the item to null and
// skips its remaining stages (mirrors the real runtime).
const stubPipeline = async (items, ...stages) =>
  Promise.all(items.map(async (it, i) => {
    let prev = it
    for (const s of stages) {
      try { prev = await s(prev, it, i) } catch { return null }
    }
    return prev
  }))
const stubParallel = async (thunks) => Promise.all(thunks.map(async (t) => { try { return await t() } catch { return null } }))

async function runWorkflow({ args, agentImpl, logs, file }) {
  let src = fs.readFileSync(file || WF_FILE, 'utf8')
  src = src.replace(/export\s+const\s+meta/, 'const meta') // the only `export` in a workflow file
  const wrapped = `export async function __run(__g){
    const { agent, parallel, pipeline, phase, log, budget } = __g; const args = __g.args;
    ${src}
  }`
  const mod = await import('data:text/javascript,' + encodeURIComponent(wrapped))
  return mod.__run({
    args, agent: agentImpl, parallel: stubParallel, pipeline: stubPipeline, phase() {},
    log(m) { if (logs) logs.push(String(m)) },
    budget: { total: null, spent: () => 0, remaining: () => Infinity },
  })
}

let failed = 0, passed = 0
function ok(cond, name) {
  if (cond) { passed++; console.log('  PASS', name) } else { failed++; console.log('  FAIL', name) }
}

// An implementation of FNV-1a 32 independent of the workflow's (Buffer for the UTF-8 bytes), pinned to the vectors.
const fnvRef = (s) => { let h = 0x811c9dc5; for (const b of Buffer.from(s, 'utf8')) { h ^= b; h = Math.imul(h, 0x01000193) >>> 0 } return h.toString(16).padStart(8, '0') }

const CLEAN_SUMMARY = { axeViolations: [], axeError: '', contrastPaintedLow: [], contrastPaintedError: '', focusUnreached: [], focusNoRing: [], webkitOverflowPx: 0, webkitMinFontPx: 14,
  webkitError: '', scriptErrors: [], scriptError: '', lockedMissing: [], lockedError: '', telWrapped: 0, fontsFailed: [] }
const okRows = (cb, tel, minFont, overflow, summary = CLEAN_SUMMARY) => ({ ok: true, error: '', browser: 'stub', clashOk: true, collisions: [], clashError: '',
  summary, widths: [390, 1280].map((width) => ({ width, viewportHeight: width === 390 ? 844 : 900, callbackPx: cb, telPx: tel, minFontPx: minFont, overflowPx: overflow })) })
const COMPARE_OK = { ok: true, compare: 'C:/repo/sandbox/test/compare.json', pin: 'a'.repeat(40), pages: ['/x.html'], rolloutPages: ['/x.html', '/y.html'],
  warnings: [], check: 0, checkTail: 'COMPARE-CHOICES OK', serve: 'python "$HOME/.claude/compare-choices.py" serve "C:/repo/sandbox/test/compare.json"', note: '' }
const SO_CTX = { designRules: 'DRULES-415', visualPrefs: 'VPREF-415', criticalRule: 'SSTRIPE-415', voiceRules: 'VOICE-415',
  impeccableBans: 'IBANS-415', productContext: 'PRODCTX-415', designBaseline: 'DSNBASE-415', craftFloor: 'CRAFTFL-415', sourcesOpened: [] }

const sectionArgs = { siteTools: MAIN_TOOLS, section: 'S', outDir: 'sandbox/test', preserve: 'keep this', replaceId: 'box',
  options: [{ key: 'a', name: 'A', brief: 'ba' }, { key: 'b', name: 'B', brief: 'bb' }], regulated: false, inArticle: false }

// One capturing stub for every case. conf: verify / measure / pitch / compare per key or label, ctx, throwOn.
async function runSO(args, conf = {}, file) {
  const calls = [], logs = []
  const byLabel = {}, optsByLabel = {}
  const agentImpl = async (prompt, opts) => {
    const l = opts.label
    calls.push(l)
    byLabel[l] = prompt
    optsByLabel[l] = opts
    if (conf.throwOn && conf.throwOn === l) throw new Error('injected crash')
    const k = l.includes(':') ? l.slice(l.indexOf(':') + 1) : ''
    if (l === 'design-context') return conf.ctx || SO_CTX
    if (l.startsWith('design:')) return { key: k, scopeClass: 'opt-' + k, name: 'N' + k, pitch: (conf.designPitch && conf.designPitch[k]) || 'PITCH-' + k, fragmentFile: 'f', noJsBehavior: 'n', a11yNotes: 'a', selfReportedRisks: [], factsLeftOut: k === 'w' ? ['LEFTOUT-415'] : [] }
    if (l.startsWith('verify:')) return (conf.verify && conf.verify[k]) || { payloadIntact: true, verdict: 'PATCH-THEN-SHIP', defects: [
      { severity: 'minor', category: 'a11y', line: '1', quote: 'A11YQ-' + k, issue: 'i', fix: 'f' },
      { severity: 'minor', category: 'theme', line: '2', quote: 'THEMEQ-' + k, issue: 'i', fix: 'f' }] }
    if (l.startsWith('finalize:')) return { fragmentFile: 'f', applied: ['p1', 'p2'], stillOpen: [], pitch: (conf.pitch && conf.pitch[k]) || '' }
    if (l.startsWith('harden:')) return { fragmentFile: 'f', prefixed: 1, alreadyPrefixed: 0, warnings: [] }
    if (l.startsWith('measure:')) return conf.measure && k in conf.measure ? conf.measure[k] : okRows(60, 60, 14, 0)
    if (l === 'compare') return 'compare' in conf ? conf.compare : COMPARE_OK
    return {}
  }
  // A workflow that THROWS (an unguarded stage, a null block read) is a FAIL of the case that ran it, never a crash
  // of this file that hides every later case: the throw is recorded and the case's own assertions fail on it.
  let result, threw = null
  try { result = await runWorkflow({ args, agentImpl, logs, file }) } catch (e) { threw = (e && e.message) || String(e); result = { error: `THREW: ${threw}` } }
  const manifest = (result && result.compareManifest) || null
  const choiceOf = (key) => ((manifest && manifest.decisions && manifest.decisions[0] && manifest.decisions[0].choices) || []).find((c) => c.c === key) || null
  return { calls, logs, byLabel, optsByLabel, result, threw, manifest, choiceOf, lede: (manifest && manifest.lede) || '' }
}
const cleanV = { payloadIntact: true, verdict: 'SHIP-AS-IS', defects: [] }
const minorV = { payloadIntact: true, verdict: 'PATCH-THEN-SHIP', defects: [{ severity: 'minor', category: 'a11y', line: '1', quote: 'q', issue: 'i', fix: 'f' }] }
const brokenV = { payloadIntact: false, verdict: 'REWORK', defects: [{ severity: 'blocker', category: 'payload-fidelity', line: 'missing', quote: 'q', issue: 'i', fix: 'f' }] }
const optOf = (r, key) => ((r.result && r.result.options) || []).find((o) => o.key === key) || {}
const allText = (r) => [...Object.values(r.byLabel), ...Object.values(r.optsByLabel).map((o) => JSON.stringify(o.schema || {})), JSON.stringify(r.result || {})].join('\n')

// --emit-draft CODEX_FOLDER: one main-fixture run's compare relay input, for tests/test-section-options.py to feed the
// REAL section-options-compare.py (the boundary: what the relay is told to write and run, never this file's reading
// of it). Prints {draftText, digest, draftPath, outPath} parsed from the relay prompt.
if (process.argv.includes('--emit-draft')) {
  const folder = process.argv[process.argv.indexOf('--emit-draft') + 1]
  const longPitch = Array.from({ length: 70 }, (_, i) => `w${i}`).join(' ') + ' café \u{1F680}'
  const r = await runSO({ ...sectionArgs, inArticle: true, reference: 'public/locations/x.html', codex: { folder, call: '20261101-000000-emit' } },
    { verify: { a: minorV, b: cleanV }, designPitch: { a: longPitch } })
  const C = r.byLabel.compare || ''
  const draftText = (C.split('-----BEGIN DRAFT-----\n')[1] || '').split('\n-----END DRAFT-----')[0]
  const m = C.match(/section-options-compare\.py" "([^"]+)" --digest ([0-9a-f]{8}) --out "([^"]+)"/)
  console.log(JSON.stringify({ draftText, digest: m ? m[2] : null, draftPath: m ? m[1] : null, outPath: m ? m[3] : null }))
  process.exit(draftText && m ? 0 : 1)
}

// --emit-next-step: what a run tells the main thread to do next, for tests/test-section-options.py (added
// 2026-11-05, plain status and working links): a compareOk run and a run whose compare relay refused, each with its
// compareOk, serveCommand and nextStep.
if (process.argv.includes('--emit-next-step')) {
  const pick = (r) => ({ compareOk: r.result.compareOk, serveCommand: r.result.serveCommand, nextStep: r.result.nextStep })
  const okRun = await runSO(sectionArgs)
  const refusedRun = await runSO(sectionArgs, { compare: { ok: false, note: 'SECTION-OPTIONS-COMPARE REFUSED no page under public carries id="box" exactly once' } })
  console.log(JSON.stringify({ ok: pick(okRun), refused: pick(refusedRun) }))
  process.exit(typeof okRun.result.nextStep === 'string' && typeof refusedRun.result.nextStep === 'string' ? 0 : 1)
}

// --emit-wildcard-verify FILE: FILE holds the JSON text `sitetools.py args section-options` printed for a project. One
// run with that text, unparsed, as args.siteTools and the Wildcard on prints {error, calls, verify}: the run's error, how
// many agents started and the Wildcard verify prompt, for tests/test-section-options.py's palette_mode boundary (the user,
// 2026-12-13: what sitetools.py accepts is what the workflow renders from).
if (process.argv.includes('--emit-wildcard-verify')) {
  const file = process.argv[process.argv.indexOf('--emit-wildcard-verify') + 1]
  const r = await runSO({ ...sectionArgs, siteTools: fs.readFileSync(file, 'utf8'), wildcard: { seed: 'SEED-EMIT', sourceId: 'x' } })
  console.log(JSON.stringify({ error: (r.result && r.result.error) || null, calls: r.calls.length, verify: r.byLabel['verify:w'] || '' }))
  process.exit(0)
}

console.log(`section-options.test.mjs (workflow: ${WF_FILE})`)

console.log('the project block (args.siteTools) is required, and refused before any agent starts:')
{
  const none = await runSO({ ...sectionArgs, siteTools: undefined })
  ok(/missing project block: args\.siteTools is missing/.test((none.result || {}).error || '') && none.calls.length === 0,
     'siteTools: absent => refused with no agent started (never another project\'s values)')
  const empty = await runSO({ ...sectionArgs, siteTools: { site: MAIN_TOOLS.site, tool: {} } })
  ok(/no tools\["section-options"\] block/.test((empty.result || {}).error || '') && empty.calls.length === 0,
     'siteTools: a project with no section-options block (sitetools.py prints tool {}) => refused')
  const noSb = await runSO({ ...sectionArgs, siteTools: { site: { docroot: 'public' }, tool: MAIN_TOOLS.tool } })
  const outSb = await runSO({ ...sectionArgs, siteTools: { site: { docroot: 'public', sandbox_dir: '../elsewhere' }, tool: MAIN_TOOLS.tool } })
  ok(/no docroot or sandbox_dir/.test((noSb.result || {}).error || '') && /is not a folder inside the repo/.test((outSb.result || {}).error || '')
       && noSb.calls.length === 0 && outSb.calls.length === 0,
     'siteTools: a site with no sandbox_dir, or one outside the repo, => refused')
  const noVoice = await runSO({ ...sectionArgs, siteTools: { site: MAIN_TOOLS.site, tool: { ...MAIN_TOOLS.tool, design_context: { design_system: 'a.md', visual_prefs: 'b.md' } } } })
  ok(/no design_context/.test((noVoice.result || {}).error || '') && noVoice.calls.length === 0,
     'siteTools: a design_context without its three files => refused')
  const asString = await runSO({ ...sectionArgs, siteTools: JSON.stringify(MAIN_TOOLS) })
  ok(!asString.result.error && asString.calls.includes('design-context'),
     'siteTools: the JSON text sitetools.py prints is accepted as well as the parsed object (accepts-good)')
}

console.log('the project\'s values reach the prompts, and no other project\'s do:')
{
  const o = await runSO({ ...sectionArgs, siteTools: OTHER_TOOLS, outDir: 'design-lab/run1', regulated: undefined, inArticle: undefined, reference: 'site/oth/page.html',
    wildcard: { seed: 'SEED-OTH', sourceId: 'x' } })
  const text = allText(o)
  const leaked = MAIN_TOKENS.filter((t) => text.includes(t))
  ok(!o.result.error && o.calls.includes('design:a') && leaked.length === 0,
     `no leak: a run with another project's block carries none of the main fixture's words or paths (${leaked.length ? `leaked: ${leaked.join(', ')}` : 'checked ' + MAIN_TOKENS.length + ' tokens'})`)
  // The scan's positive control (an absence claim needs a probe proven able to find what it looks for): the same scan
  // over a run with the main fixture's block, every main-fixture block switched on, finds every one of those tokens.
  const mainRun = await runSO({ ...sectionArgs, regulated: true, inArticle: true, portWrap: 'fullspan', reference: 'public/locations/x.html',
    wildcard: { seed: 'SEED-MAIN', sourceId: 'x' } })
  const missed = MAIN_TOKENS.filter((t) => !allText(mainRun).includes(t))
  ok(!mainRun.result.error && missed.length === 0,
     `no leak (positive control): the same scan over a run with the main fixture's own block finds every token${missed.length ? ` (not found: ${missed.join(', ')})` : ''}`)
  const D = o.byLabel['design:a'] || '', V = o.byLabel['verify:a'] || '', R = o.byLabel['design-context'] || ''
  ok(R.includes('docs/OTH-design.md') && R.includes('docs/OTH-prefs.md') && R.includes('docs/OTH-voice.md') && R.includes('INCLUDE the OTH-banned chrome list')
       && D.includes('- OTH-CHROME RULE (LLM-transcribed from docs/OTH-design.md') && V.includes('especially the OTH-CHROME RULE'),
     'project values: the reader opens the project\'s design files and transcribes ITS critical rule, under ITS label')
  ok(/This is a YMYL OTH-finance page: honor the scope rules in docs\/OTH-scope\.md\. OTH-RULE: never name a donor product\./.test(D)
       && V.includes('docs/OTH-services.md') && V.includes('OTH-RULE: never name a donor product.') && /OWNING SOURCE file \(the docs\/OTH-scope\.md scope files/.test(V),
     'project values: the regulated clause is the project\'s page kind, scope files, rules and services owner (a project with no canon gets the owning-source check without one)')
  ok(V.includes('OTH-contrast on teal panels') && V.includes('OTH-rhythm honored'),
     'project values: verify item 3 carries the project\'s contrast note and item 5 its rhythm note')
  ok(o.result.inArticle === false && !o.calls.some((l) => l.startsWith('harden:')) && o.result.wildcard.on === false
       && /no wildcard block/.test(o.result.wildcard.skipped || '') && !o.calls.includes('design:w'),
     'project values: no in_article block => inArticle defaults off (no harden); no wildcard block => the Wildcard is skipped on the record')
  ok((o.byLabel['measure:a'] || '').includes("--callback-selector 'a.oth-book'") && (o.byLabel['measure:a'] || '').includes('/oth-main.css')
       && /first visible Book a Visit link/.test(D),
     'project values: the callback selector, its name and the sitewide stylesheets are the project\'s')
  ok(o.manifest && o.manifest._so.page === '/oth/page.html' && o.manifest._so.reference === 'site/oth/page.html',
     'project values: the compare page opens the reference\'s own URL inside the project\'s docroot')
}

console.log('outDir is confined to the project\'s sandbox folder (site.sandbox_dir):')
{
  const OT = { ...sectionArgs, siteTools: OTHER_TOOLS, regulated: false }
  const wrong = await runSO({ ...OT, outDir: 'sandbox/x' })
  const doc = await runSO({ ...OT, outDir: 'site/x' })
  const trav = await runSO({ ...OT, outDir: 'design-lab/../x' })
  const abs = await runSO({ ...OT, outDir: 'C:/design-lab/x' })
  ok(/under the project's sandbox folder design-lab\//.test((wrong.result || {}).error || '') && /use "design-lab\/sandbox\/x"/.test(wrong.result.error)
       && /use "design-lab\/x"/.test((doc.result || {}).error || '') && /sandbox folder/.test((trav.result || {}).error || '') && /sandbox folder/.test((abs.result || {}).error || '')
       && [wrong, doc, trav, abs].every((r) => r.calls.length === 0),
     'outDir: another project\'s "sandbox/", the docroot, a ".." or an absolute path is refused with a steer into site.sandbox_dir')
  const good = await runSO({ ...OT, outDir: 'design-lab\\run2' })
  ok(!good.result.error && good.result.compareFile === 'design-lab/run2/compare.json',
     'outDir: a folder under site.sandbox_dir (backslashes normalized) is accepted, and compare.json goes in it (accepts-good)')
}

console.log('a flag the project has no block for is refused:')
{
  const OT = { ...sectionArgs, siteTools: { site: OTHER_TOOLS.site, tool: { ...OTHER_TOOLS.tool, regulated: undefined } }, outDir: 'design-lab/x' }
  const cl = await runSO({ ...OT, regulated: true })
  const ia = await runSO({ ...OT, regulated: false, inArticle: true })
  ok(/regulated:true but the project has no regulated block/.test((cl.result || {}).error || '') && cl.calls.length === 0,
     'regulated:true with no regulated block => refused (never run without scope rules)')
  ok(/inArticle:true but the project has no in_article block/.test((ia.result || {}).error || '') && ia.calls.length === 0,
     'inArticle:true with no in_article block => refused (no host to prefix against)')
  const def = await runSO({ ...sectionArgs, regulated: undefined, inArticle: undefined })
  ok(def.result.inArticle === true && def.calls.includes('harden:a') && /Canon precedence \(#211\)/.test(def.byLabel['design:a'] || ''),
     'defaults: with the blocks present, regulated and inArticle default ON (accepts-good)')
  const noCl = await runSO({ ...OT, regulated: undefined })
  ok(!noCl.result.error && noCl.calls.includes('design:a') && !/YMYL/.test(noCl.byLabel['design:a'] || '') && !/OWNING SOURCE/.test(noCl.byLabel['verify:a'] || ''),
     'defaults: with no regulated block, regulated defaults OFF and the run goes ahead without scope rules (accepts-good)')
}

console.log('commands run the installed shared helpers, with the project\'s values:')
{
  const r = await runSO({ ...sectionArgs, inArticle: true, reference: 'public/locations/x.html' })
  const prompts = Object.values(r.byLabel).join('\n')
  ok(!/python scripts\//.test(prompts) && /python "\$HOME\/\.claude\/site-tools\/section-options-measure\.py"/.test(prompts)
       && /python "\$HOME\/\.claude\/site-tools\/section-options-portsim\.py"/.test(prompts) && /python "\$HOME\/\.claude\/site-tools\/harden-fragment-css\.py"/.test(prompts)
       && /python "\$HOME\/\.claude\/site-tools\/section-options-compare\.py"/.test(prompts),
     'commands: every helper is python "$HOME/.claude/site-tools/<tool>.py", never a project scripts/ copy')
  const ownPrefix = await runSO({ ...sectionArgs, inArticle: true,
    siteTools: { site: MAIN_TOOLS.site, tool: { ...MAIN_TOOLS.tool, in_article: { prefix: '.post-body', chain: ['main.site', 'div.post-body'] } } } })
  ok((ownPrefix.byLabel['harden:a'] || '').includes('harden-fragment-css.py" "sandbox/test/section-options/opt-a.html" --scope opt-a --prefix ".post-body"')
       && /inlined INSIDE \.post-body on the production page \(host chain: main\.site > div\.post-body\)/.test(ownPrefix.byLabel['design:a'] || ''),
     'commands: harden passes the project\'s in_article prefix, and the designers are told the project\'s host chain')
  ok((r.byLabel['measure:a'] || '').includes('--reference "public/locations/x.html" --locked-id "box"'),
     'commands: Measure runs the locked-content check (--locked-id) when there is a reference and a replaceId')
  const noRef = await runSO({ ...sectionArgs, inArticle: true })
  const noId = await runSO({ ...sectionArgs, inArticle: true, reference: 'public/locations/x.html', replaceId: undefined, replaceText: '<section id="box">' })
  ok(!(noRef.byLabel['measure:a'] || '').includes('--locked-id') && !(noId.byLabel['measure:a'] || '').includes('--locked-id'),
     'commands: no --locked-id without a reference or without a replaceId (accepts-good)')
  const css = await runSO({ ...sectionArgs, cssLinks: ['/a.css', '/b.css'] })
  const cssRef = await runSO({ ...sectionArgs, cssLinks: ['/a.css'], reference: 'public/locations/x.html' })
  ok((css.byLabel['measure:a'] || '').includes(' --css "/a.css,/b.css"') && !(cssRef.byLabel['measure:a'] || '').includes('--css') && !(noRef.byLabel['measure:a'] || '').includes('--css'),
     'commands: args.cssLinks reaches Measure as --css when there is no reference to mirror (none otherwise: the project\'s css_links are its default)')
}

console.log('section-options.js (F2b context-reader throw is caught, not aborting):')
{
  const r = await runSO(sectionArgs, { throwOn: 'design-context' })
  ok(r.threw === null && !r.result.error && r.calls.includes('design:a'), 'a THROWN design-context reader does NOT abort the workflow (F2b: safeAgent catches the throw)')
  ok(!!r.manifest && r.result.compareOk === true, 'the run still builds and hands over the compare manifest after the context-reader crash')
}

console.log('section-options.js (#211 regulated:true canon-enforcement prompt-flow):')
{
  const r = await runSO({ ...sectionArgs, regulated: true }, { verify: { a: minorV, b: minorV } })
  const D = ['a', 'b'].map((k) => r.byLabel['design:' + k] || '').join('\n---\n')
  const V = ['a', 'b'].map((k) => r.byLabel['verify:' + k] || '').join('\n---\n')
  const F = ['a', 'b'].map((k) => r.byLabel['finalize:' + k] || '').join('\n---\n')
  ok(/Canon precedence \(#211\)/.test(D) && /OWNING source file/.test(D),
     'regulated:true design prompt carries the project\'s canon-precedence clause (owning-source > registry > prose order)')
  ok(/canon-vs-contract conflict in selfReportedRisks/.test(D),
     'regulated:true design prompt routes a locked-contract-vs-canon conflict to selfReportedRisks')
  ok(/OWNING SOURCE file/.test(V) && /registry drift/.test(V),
     'regulated:true verify prompt compares vs the OWNING SOURCE (not registry text), treats registry-vs-source as drift (F2)')
  ok(/canon-drift/.test(V) && /USER MUST RECONCILE/.test(V),
     'regulated:true verify prompt emits canon-drift + routes a canon-vs-contract conflict to a user-reconcile blocker')
  ok(/must NOT be auto-applied/.test(F) && /stillOpen/.test(F),
     'regulated:true finalize prompt leaves a user-reconcile defect in stillOpen (user-visible, not silently patched)')
  const off = await runSO(sectionArgs)
  ok(!!off.byLabel['design:a'] && !/Canon precedence \(#211\)/.test(off.byLabel['design:a']) && !/YMYL/.test(off.byLabel['design:a']),
     'regulated:false design prompt does NOT carry the canon-precedence clause (wiring is regulated-gated)')
}

console.log('section-options.js (2026-10-15, now on the compare manifest: short title, honest intro):')
{
  const LONG = 'the plans & pricing page opening (customer answers + the overview), from the end of the hero through the old What Are Plans and Tiers? wall: a short customer-answers block, the conversion sections moved up, and the 688-word wall split into components built from its own facts'
  const pLong = await runSO({ ...sectionArgs, section: LONG }, { verify: { a: cleanV, b: cleanV } })
  const t1 = (pLong.manifest && pLong.manifest.decisions[0].title) || ''
  ok(t1.length > 0 && t1.length <= 61 && LONG.startsWith(t1.replace(/…$/, '')) && pLong.manifest.title === `${t1}: 2 options`,
     `no args.title: the compare page heading carries a capped first clause of the section brief (got ${t1.length} chars), never the ${LONG.length}-char brief`)
  ok(!pLong.lede.includes(LONG) && !JSON.stringify(pLong.manifest).includes(LONG),
     'no args.title: the lede and the rest of the manifest use the short title too')
  const pTitled = await runSO({ ...sectionArgs, section: LONG, title: 'Pricing page opening' }, { verify: { a: cleanV, b: cleanV } })
  ok(pTitled.manifest.title === 'Pricing page opening: 2 options' && pTitled.manifest.decisions[0].title === 'Pricing page opening',
     'args.title wins for the heading and the decision title')
  // Codex 20261101-203844-4bb4ff finding 9: a cut through an emoji left a lone surrogate, which JSON.stringify escapes
  // and section-options-compare.py cannot hash. Both cuts (the first clause, and the fallback when it is empty) count
  // code points.
  const LONE = /[\ud800-\udbff](?![\udc00-\udfff])|(?<![\ud800-\udbff])[\udc00-\udfff]/
  const emo = await runSO({ ...sectionArgs, section: 'a'.repeat(59) + '\u{1F600} and more words after it' })
  const emo2 = await runSO({ ...sectionArgs, section: '. ' + 'b'.repeat(57) + '\u{1F600} and more' })
  const t1e = emo.manifest.decisions[0].title, t2e = emo2.manifest.decisions[0].title
  ok(!LONE.test(t1e) && !LONE.test(t2e) && t1e === 'a'.repeat(59) + '\u{1F600}…' && t2e === '. ' + 'b'.repeat(57) + '\u{1F600}'
       && !/\\ud[89ab]/i.test(JSON.stringify(emo.manifest)) && !/\\ud[89ab]/i.test(JSON.stringify(emo2.manifest)),
     'title: an emoji at the 60-character cut is kept whole (cut by code point, never through a surrogate pair)')
  const pShort = await runSO({ ...sectionArgs, section: 'the pricing page opening', hasForm: true }, { verify: { a: cleanV, b: cleanV } })
  ok(pShort.manifest.decisions[0].title === 'the pricing page opening', 'a section that is already short is used unchanged (accepts-good)')
  ok(/All submit\/behave identically/.test(pShort.lede) && !/may NOT preserve/.test(pShort.lede),
     'all options clean: the "identical" claim, no contract warning')
  const pIntact = await runSO(sectionArgs, { verify: { a: minorV, b: minorV } })
  ok(!/may NOT preserve/.test(pIntact.lede) && /Every option passed the locked-content check/.test(pIntact.lede),
     'intact but flagged (payloadIntact on both, minor defects patched): NO contract warning (the #398 false alarm)')
  const pBroken = await runSO(sectionArgs, { verify: { a: brokenV, b: minorV } })
  ok(/1 of 2 option\(s\) \(A FAILED the content check\) may NOT preserve the locked contract/.test(pBroken.lede) && /B passed the locked-content check/.test(pBroken.lede),
     'one payload break: the warning names ONLY that option and says the other passed (rejects-bad)')
  // Codex 20261101-203844-4bb4ff finding 8: the final fragment's locked-content check counts too.
  const pLocked = await runSO(sectionArgs, { verify: { a: cleanV, b: cleanV }, measure: { a: okRows(60, 60, 14, 0, { ...CLEAN_SUMMARY, lockedMissing: ['form action /f/x (today 1, option 0)'] }) } })
  ok(/1 of 2 option\(s\) \(A is missing locked content\) may NOT preserve the locked contract/.test(pLocked.lede) && !/Every option passed/.test(pLocked.lede) && /B passed the locked-content check/.test(pLocked.lede),
     'locked content missing in the final fragment: the lede warns about that option and never says every option passed (rejects-bad)')
  // Codex 20261112-112025-029ba3 #3: a final locked-content check that ran but gave no verdict is not a pass either.
  const NOTHING = { ...CLEAN_SUMMARY, lockedError: 'nothing to check: the section today carries no locked item (form action, hidden field, call or mail link, anti-spam widget, structured data or a project pattern)' }
  const refArgs = { ...sectionArgs, reference: 'public/locations/x.html' }
  const pUnchecked = await runSO(refArgs, { verify: { a: cleanV, b: cleanV }, measure: { a: okRows(60, 60, 14, 0, NOTHING), b: okRows(60, 60, 14, 0, NOTHING) } })
  ok(/2 of 2 option\(s\) \(A could not be checked for locked content; B could not be checked for locked content\) may NOT preserve the locked contract/.test(pUnchecked.lede)
       && !/Every option passed|All submit|All carry/.test(pUnchecked.lede),
     'locked content unchecked: a final locked-content check that gave no verdict on every option makes the lede warn, never "every option passed" (rejects-bad)')
  const pChecked = await runSO(refArgs, { verify: { a: cleanV, b: cleanV } })
  const pOffRef = await runSO(sectionArgs, { verify: { a: cleanV, b: cleanV }, measure: { a: okRows(60, 60, 14, 0, NOTHING), b: okRows(60, 60, 14, 0, NOTHING) } })
  ok(!/may NOT preserve/.test(pChecked.lede) && !/may NOT preserve/.test(pOffRef.lede),
     'locked content unchecked: a check that gave its verdict, or one that is off (no reference), puts no warning in the lede (accepts-good)')
  ok([pLong, pShort, pIntact, pBroken].every((r) => !/&[a-z#0-9]+;|<\/?b>/.test(r.lede) && !/&[a-z#0-9]+;/.test(JSON.stringify(r.manifest.decisions))),
     'plain text: the lede and every choice carry no HTML entity or tag (compare-choices prints text as text)')
}

console.log('section-options.js (2026-10-15: verify checks every sentence a designer split out of a source paragraph):')
{
  // Item 5 of the verify prompt names both checks. Captured under regulated:true AND regulated:false, because item 5 is
  // built differently in each.
  const item5Of = (p) => (p.match(/^5\. VOICE\/THEME\/.*$/m) || [''])[0]
  for (const regulated of [true, false]) {
    const mode = `regulated:${regulated}`
    const r = await runSO({ ...sectionArgs, regulated }, { verify: { a: cleanV, b: cleanV } })
    const vs = ['a', 'b'].map((k) => r.byLabel['verify:' + k] || '')
    const items = vs.map(item5Of)
    const inItem5Once = vs.every((p) => p.length > 0) && items.every((s) => s.startsWith(`5. VOICE/THEME/${regulated ? 'COMPLIANCE' : 'COPY'}:`))
      && vs.every((p) => (p.match(/SPLIT SENTENCES/g) || []).length === 1)
      && items.every((s) => /SPLIT SENTENCES: compare EACH sentence the designer split out of, or reworded from, a source paragraph with the source sentence it came from/.test(s))
    ok(inItem5Once && items.every((s) => /\(i\) DANGLING PRONOUN OR CONNECTOR:/.test(s)
         && /whose antecedent or referent no longer precedes it inside the fragment/.test(s)
         && /category voice, fix = restore the antecedent/.test(s)),
       `split-sentence verify (${mode}) DANGLING PRONOUN/CONNECTOR: item 5 flags a split sentence whose pronoun/connector lost its antecedent (category voice, fix restores the antecedent)`)
    ok(inItem5Once && items.every((s) => /\(ii\) LOST OR CHANGED HEDGE:/.test(s)
         && /dropped or strengthened/.test(s)
         && /category payload-fidelity, fix = restore the exact hedge of the source sentence/.test(s)),
       `split-sentence verify (${mode}) LOST/CHANGED HEDGE: item 5 flags a split sentence whose source hedge was dropped or strengthened (category payload-fidelity, fix restores the hedge)`)
  }
}

console.log('section-options.js (2026-10-18: the impeccable v4.6 design context reaches the designers and verifiers):')
{
  const r = await runSO(sectionArgs, { verify: { a: cleanV, b: cleanV }, ctx: { ...SO_CTX, productContext: 'PRODCTX-7731', designBaseline: 'DSNBASE-7731', craftFloor: 'CRAFTFL-7731', sourcesOpened: ['PRODUCT.md (118 lines)'] } })
  const both = ['a', 'b'].flatMap((k) => [r.byLabel['design:' + k] || '', r.byLabel['verify:' + k] || ''])
  const r0 = r.byLabel['design-context'] || ''
  ok(/^- PRODUCT\.md at the repo root/m.test(r0) && /^- DESIGN\.md at the repo root/m.test(r0) && r0.includes('~/.claude/skills/impeccable/reference/craft-floor.md'),
     'impeccable context: the stage-0 reader is told to open PRODUCT.md, DESIGN.md and the craft floor')
  ok(both.every((p) => p.includes('PRODCTX-7731') && p.includes('DSNBASE-7731') && p.includes('CRAFTFL-7731')),
     'impeccable context: the PRODUCT.md, DESIGN.md and craft-floor digests reach every design and verify prompt')
  ok(both.every((p) => p.includes("PRECEDENCE: the design-system rules and the SIDE-STRIPE EXCEPTION above, DESIGN.md's fixed Do's and Don'ts, and the regulated-claims scope rules all bind.") && p.includes('the brand wins')),
     'impeccable context: every design and verify prompt carries the precedence clause (fixed rules bind; the rest of DESIGN.md is a baseline; the brand beats a craft-floor reflex-reject)')
  ok(Array.isArray(r.result.designContextSources) && r.result.designContextSources.length === 1 && r.result.designContextSources[0] === 'PRODUCT.md (118 lines)',
     'impeccable context: the run returns the files the reader says it opened')
  const own = await runSO({ ...sectionArgs, craftFloor: undefined, siteTools: { site: MAIN_TOOLS.site, tool: { ...MAIN_TOOLS.tool, design_context: { ...MAIN_TOOLS.tool.design_context, product: 'docs/PRODUCT-X.md', craft_floor: 'docs/CRAFT-X.md' } } } })
  ok((own.byLabel['design-context'] || '').includes('- docs/PRODUCT-X.md at the repo root') && (own.byLabel['design-context'] || '').includes('docs/CRAFT-X.md'),
     'impeccable context: a project that names its own PRODUCT.md or craft floor gets those paths')
}

console.log('section-options.js (2026-11-05: the context reader starts read-only, without the rulebook):')
{
  const HOME_FIXTURE = 'C:/Users/fixture-home'
  const FLOOR_AT_HOME = `${HOME_FIXTURE}/.claude/skills/impeccable/reference/craft-floor.md`
  const r = await runSO({ ...sectionArgs, siteTools: { ...MAIN_TOOLS, home: HOME_FIXTURE } })
  const opts = r.optsByLabel['design-context'] || {}
  const p = r.byLabel['design-context'] || ''
  ok(opts.agentType === 'lean-reader' && opts.model === 'opus',
     'cheaper reader: the context reader is dispatched as lean-reader with its model named (agent types pin the model)')
  ok(p.length > 0 && !/echo \$HOME/.test(p) && !/\bBash\b/.test(p),
     'cheaper reader: the reader is told to run nothing (a read-only type has no shell)')
  ok(p.includes(FLOOR_AT_HOME) && !p.includes('~/.claude/'),
     'cheaper reader: the craft floor reaches the reader at the home path sitetools.py prints')
  const win = await runSO({ ...sectionArgs, siteTools: JSON.stringify({ ...MAIN_TOOLS, home: 'C:\\Users\\fixture-home\\' }) })
  ok((win.byLabel['design-context'] || '').includes(FLOOR_AT_HOME),
     'cheaper reader: a Windows home with backslashes and a trailing slash still makes one clean path')
  const noHome = await runSO(sectionArgs)
  ok((noHome.byLabel['design-context'] || '').includes('- ~/.claude/skills/impeccable/reference/craft-floor.md'),
     'cheaper reader: a block with no home keeps the ~ path whole (Read expands it; a miss is reported in craftFloor)')
  const own = await runSO({ ...sectionArgs, craftFloor: 'docs/CRAFT-X.md', siteTools: { ...MAIN_TOOLS, home: HOME_FIXTURE } })
  ok((own.byLabel['design-context'] || '').includes('- docs/CRAFT-X.md') && !(own.byLabel['design-context'] || '').includes(HOME_FIXTURE),
     'cheaper reader: a craft floor path that does not start with ~ is left as the project named it')
  const pinned = await runSO({ ...sectionArgs, model: 'sonnet' })
  ok((pinned.optsByLabel['design-context'] || {}).model === 'sonnet',
     'cheaper reader: a run\'s model pin still reaches the reader')
  ok(r.optsByLabel['design:a'] && r.optsByLabel['design:a'].agentType === undefined && (r.optsByLabel['verify:a'] || {}).agentType === 'general-purpose',
     'cheaper reader: only the reader moved; the designers and verifiers keep the types their commands need')
}

// ---- #415 + 2026-10-18: wildcard, Measure stage, plain-word notes, non-form intro, corrected pitch ----
// Distinctive tokens: the house-style digests (DRULES/VPREF/SSTRIPE/IBANS/DSNBASE-415) must reach the regular prompts
// and NEVER the wildcard's; the copy/product/craft digests (VOICE/PRODCTX/CRAFTFL-415) reach both; the seed
// (SEEDTOKEN-4471) reaches only the wildcard.
const SEED = 'CHALLENGERS block: SEEDTOKEN-4471 an orienteering map and legend, contours rule the truth'
const wildArgs = { ...sectionArgs, regulated: true, inArticle: true, reference: 'sandbox/test/ref.html',
  options: [{ key: 'a', name: 'A', brief: 'ba' }, { key: 'b', name: 'B', brief: 'bb' }, { key: 'c', name: 'C', brief: 'bc' }],
  wildcard: { seed: SEED, sourceId: 'notation-diagram-systems-orienteering-map' } }

console.log('section-options.js (#415: the wildcard option):')
{
  const r = await runSO(wildArgs)
  const W = r.byLabel['design:w'] || ''
  const regular = ['a', 'b', 'c'].map((k) => r.byLabel['design:' + k] || '')
  const firstVerify = r.calls.findIndex((l) => l.startsWith('verify:'))
  ok(!!r.byLabel['design:w'] && firstVerify > 0 && r.calls.indexOf('design:w') < firstVerify && ['a', 'b', 'c'].every((k) => r.calls.indexOf('design:' + k) < firstVerify),
     'wildcard: one extra option keyed w, designed in the SAME pipeline as A-C (its design starts before any verify, so wall-clock barely moves)')
  ok(W.includes('SEEDTOKEN-4471') && W.includes('notation-diagram-systems-orienteering-map') && regular.every((p) => !p.includes('SEEDTOKEN-4471')),
     'wildcard: the concept-seed challenger reaches the wildcard designer verbatim, and no regular designer')
  ok(W.includes('The house layout exists: ' + MAIN_TOOLS.tool.wildcard.house) && /Deliberately do something else/.test(W),
     'wildcard: its designer is told the project\'s house layout exists and to deliberately do something else')
  ok(['DRULES-415', 'VPREF-415', 'SSTRIPE-415', 'IBANS-415', 'DSNBASE-415'].every((t) => !W.includes(t)) && !W.includes('Honor the site design system')
       && regular.every((p) => p.includes('DRULES-415') && p.includes('Honor the site design system')),
     'wildcard: its designer gets NO house-style digest and no "Honor the site design system" line (the regular designers still do)')
  ok(W.includes('VOICE-415') && W.includes('PRODCTX-415') && W.includes('CRAFTFL-415') && /Canon precedence \(#211\)/.test(W) && /OWNING source file/.test(W)
       && /WORKING CALL LINK/.test(W) && /WORKING REQUEST A CALLBACK LINK/.test(W) && /at least 4\.5:1/.test(W) && /no text under 12px/.test(W),
     'wildcard: its designer keeps true facts, the regulated clause + canon precedence, the call and callback links, phone readability, the voice/product/craft digests')
  const WV = r.byLabel['verify:w'] || ''
  ok(/do NOT use the category theme/.test(WV) && ['DRULES-415', 'SSTRIPE-415', 'DSNBASE-415'].every((t) => !WV.includes(t))
       && /1\. TRUTH/.test(WV) && /2\. LINKS/.test(WV) && /canon-drift/.test(WV) && /USER MUST RECONCILE/.test(WV) && /4\. READABILITY/.test(WV) && WV.includes('LEFTOUT-415'),
     'wildcard: its verify skips the house-layout checks and keeps truth, links, regulated-claims canon drift and readability')
  const WF = r.byLabel['finalize:w'] || '', AF = r.byLabel['finalize:a'] || ''
  ok(WF.includes('A11YQ-w') && !WF.includes('THEMEQ-w') && AF.includes('THEMEQ-a'),
     "wildcard: a theme defect from the wildcard's verify never reaches its finalize (a regular option's still does)")
  ok(/THIS IS THE WILDCARD OPTION/.test(WF) && WF.includes(`Do NOT restore the site's house layout (${MAIN_TOOLS.tool.wildcard.house}) or its section order, word count or layout rules`) && !/THIS IS THE WILDCARD OPTION/.test(AF),
     'wildcard: its finalize is told not to pull it back to the house layout')
  ok((r.choiceOf('w') || {}).name === 'Wildcard: Nw' && (r.choiceOf('a') || {}).name === 'Option A: Na',
     'wildcard: the compare page labels it "Wildcard", the others "Option X"')
  ok(/The Wildcard keeps the brand colours but leaves the house layout on purpose/.test(r.lede) && /its truth-and-links check passed/.test(r.lede),
     'wildcard: the lede says what the Wildcard leaves and keeps (the brand colours among them), apart from the regular options\' contract claim')
  const wo = optOf(r, 'w')
  ok(wo.wildcard === true && (wo.factsLeftOut || [])[0] === 'LEFTOUT-415' && r.result.wildcard.on === true && r.result.wildcard.sourceId === 'notation-diagram-systems-orienteering-map',
     'wildcard: the result marks it, carries its factsLeftOut and the seed id')
  const none = await runSO({ ...wildArgs, wildcard: { sourceId: 'x' } })
  ok(!none.byLabel['design:w'] && none.result.wildcard.requested === true && none.result.wildcard.on === false && /no seed/.test(none.result.wildcard.skipped || ''),
     'wildcard: no seed => skipped on the record (result.wildcard.skipped), never built unseeded (rejects-bad)')
  const off = await runSO({ ...wildArgs, wildcard: undefined })
  ok(!off.byLabel['design:w'] && off.result.wildcard.requested === false && !/Wildcard/.test(off.lede) && !off.choiceOf('w'),
     'wildcard: not requested => no extra option and no Wildcard wording (accepts-good)')
  const clash = await runSO({ ...wildArgs, options: [{ key: 'w', name: 'Regular W', brief: 'x' }, { key: 'b', name: 'B', brief: 'y' }] })
  const designs = clash.calls.filter((l) => l.startsWith('design:'))
  ok(designs.length === 3 && new Set(designs).size === 3 && designs.includes('design:w') && (clash.byLabel['design:w'] || '').includes('SEEDTOKEN-4471'),
     'wildcard: a regular option keyed "w" is remapped, so the two never share a fragment file')
  const reserved = await runSO({ ...sectionArgs, options: [{ key: 'keep', name: 'K', brief: 'x' }, { key: 'codex', name: 'X', brief: 'y' }] })
  const ids = reserved.manifest.decisions[0].choices.map((c) => c.c)
  ok(new Set(ids).size === ids.length && ids.filter((c) => c === 'keep').length === 1 && !reserved.calls.includes('design:keep') && !reserved.calls.includes('design:codex'),
     'keys: an option keyed "keep" or "codex" is remapped, so no compare choice id repeats')
}

console.log('section-options.js (#415, the user, 2026-10-19: the Wildcard keeps the brand colours and the reader\'s time):')
{
  const cv = { payloadIntact: true, verdict: 'PATCH-THEN-SHIP', defects: [
    { severity: 'minor', category: 'theme', line: '2', quote: 'THEMEQ-w', issue: 'LAYOUT-415', fix: 'f' },
    { severity: 'minor', category: 'palette', line: '3', quote: 'PALQ-w', issue: 'i', fix: 'f' },
    { severity: 'minor', category: 'reader', line: '4', quote: 'READQ-w', issue: 'i', fix: 'f' }] }
  const r = await runSO(wildArgs, { verify: { w: cv } })
  const W = r.byLabel['design:w'] || '', WV = r.byLabel['verify:w'] || '', WF = r.byLabel['finalize:w'] || ''
  ok(W.length > 0 && !/reproduce that palette/i.test(W) && !/open to you: palette/i.test(W) && !/section order, word count, and which/.test(W)
       && !/do NOT open DESIGN\.md/.test(W),
     'brand wildcard: the captured design prompt no longer tells it to drop the palette ("Do not reproduce that palette" is gone)')
  const rule5 = (W.match(/^5\. .*$/m) || [''])[0]
  ok(rule5 === '5. ' + MAIN_TOOLS.tool.wildcard.palette,
     'brand wildcard: rule 5 of its designer prompt is the project\'s palette rule, verbatim')
  const rule6 = (W.match(/^6\. THE READER BEFORE THE LOOK.*$/m) || [''])[0]
  ok(/No word count is set for this option/.test(rule6) && /no word, label or step may exist only to carry the world/.test(rule6)
       && /the answer wins/.test(rule6) && /first block answers the reader's search question and carries the Call and Request a Callback links/.test(rule6),
     'brand wildcard: its designer is told the look never costs the reader (no word cap; nothing only for the world; the first block answers with the project\'s call and callback links)')
  const v7 = (WV.match(/^7\. BRAND COLOUR \(category palette\).*$/m) || [''])[0]
  const v8 = (WV.match(/^8\. THE READER BEFORE THE LOOK \(category reader\).*$/m) || [''])[0]
  ok(/front-matter colors: block/.test(v7) && /a hue from anywhere else is a defect/.test(v7) && v7.includes('The brand tokens: pine, fernleaf, stone, fog, bark, accent-strong, accent-stronger, label-ink.')
       && v7.includes(MAIN_TOOLS.tool.wildcard.palette) && /Its colours are NOT skipped/.test(WV) && !/\(palette, faces/.test(WV),
     'brand wildcard: its verify checks every painted colour against the tokens and the project\'s colour rule (category palette), and no longer lists the palette as skipped')
  ok(/exists only to carry the world/.test(v8) && /first block that does not answer/.test(v8) && /Length alone is not a defect/.test(v8),
     'brand wildcard: its verify checks the reader-first rule (category reader), and length alone is not a defect')
  const enumOf = (s) => { try { return s.properties.defects.items.properties.category.enum } catch { return [] } }
  const wEnum = enumOf((r.optsByLabel['verify:w'] || {}).schema), aEnum = enumOf((r.optsByLabel['verify:a'] || {}).schema)
  ok(['palette', 'reader'].every((c) => wEnum.includes(c)) && aEnum.length === 11 && !aEnum.includes('palette') && !aEnum.includes('reader'),
     'brand wildcard: only the wildcard\'s verify schema carries the palette and reader categories (the regular schema keeps its 11)')
  ok(WF.includes('PALQ-w') && WF.includes('READQ-w') && !WF.includes('THEMEQ-w'),
     'brand wildcard: its palette and reader defects reach its finalize; a house-layout theme defect still does not')
  ok(/departs from the site's house layout on purpose/.test(WF) && !/Do NOT restore the site's palette/.test(WF) && /fix a palette defect with the nearest DESIGN\.md colour token/.test(WF),
     'brand wildcard: its finalize no longer protects a non-brand palette and fixes a palette defect with a brand token')
  const wo = optOf(r, 'w')
  const notes = wo.integrationNotes || ''
  ok(/WILDCARD HOUSE-LAYOUT FINDINGS NOT APPLIED/.test(notes) && notes.includes('THEMEQ-w') && notes.includes('LAYOUT-415'),
     'brand wildcard: a theme finding its finalize never saw is listed in its integration notes, so a colour finding misfiled under theme stays visible')
  ok(/2 issues \(1 brand colour, 1 slows the reader\)/.test(wo.caution || '') && /^Review found problems \(brand colour, slows the reader\);/.test((r.choiceOf('w') || {})._caution || ''),
     'brand wildcard: its user note names the brand-colour and reader findings in plain words (counted in the report, kinds only on the page)')
  // The regular options: byte-identical prompts with the wildcard on and off, and none of its rules in them.
  const off = await runSO({ ...wildArgs, wildcard: undefined })
  const regLabels = Object.keys(r.byLabel).filter((l) => /:[abc]$/.test(l) || l === 'design-context')
  const same = regLabels.length >= 16 && regLabels.every((l) => off.byLabel[l] === r.byLabel[l])
  ok(same && regLabels.every((l) => !/BRAND COLOUR|THE READER BEFORE THE LOOK|category palette|category reader|WILDCARD/.test(r.byLabel[l])),
     'brand wildcard: the regular options\' prompts (design, verify, finalize, harden, measure, and the context reader) are byte-identical with the wildcard on and off, and carry none of its rules')
  // Optional: byte-identity with an EARLIER copy of this workflow, for a change meant to leave the regular options
  // alone. SO_BASELINE=<path to an older central section-options.js> node <this file>.
  if (process.env.SO_BASELINE) {
    const base = await runSO(wildArgs, { verify: { w: cv } }, path.resolve(process.env.SO_BASELINE))
    const differ = regLabels.filter((l) => base.byLabel[l] !== r.byLabel[l])
    ok(regLabels.length >= 16 && differ.length === 0,
       `brand wildcard: the ${regLabels.length} regular prompts are byte-identical to ${path.basename(process.env.SO_BASELINE)}'s${differ.length ? ` (differ: ${differ.join(', ')})` : ''}`)
  } else {
    console.log('  SKIP brand wildcard: no SO_BASELINE file given, so no byte comparison with an earlier copy')
  }
}

// The user (2026-12-13) released the main fixture's fixed palette and rewrote its palette text (MAIN_DEC13), but the verify's hardcoded
// token-only sentence and the nearest-token finalize fix pulled a new design back to the old tokens. wildcard.palette_mode
// "project" (opt-in, per project) makes the project's palette text the colour rule; left out or "tokens", nothing changes.
console.log('section-options.js (the user, 2026-12-13: the wildcard block\'s palette_mode, "tokens" by default or "project"):')
{
  // A palette and a reader defect, so the Wildcard's finalize runs and its palette paragraph can be read.
  const pv = { payloadIntact: true, verdict: 'PATCH-THEN-SHIP', defects: [
    { severity: 'minor', category: 'palette', line: '3', quote: 'PALQ-w', issue: 'i', fix: 'f' },
    { severity: 'minor', category: 'reader', line: '4', quote: 'READQ-w', issue: 'i', fix: 'f' }] }
  const runMode = (tools, mode) => runSO({ ...wildArgs, siteTools: mode === undefined ? tools : withWildcard(tools, { palette_mode: mode }) }, { verify: { w: pv } })
  // Everything a run hands out or returns: every prompt with its schema, every log line, and the result.
  const whole = (r) => [...Object.keys(r.byLabel).sort().map((l) => `${l}\n${r.byLabel[l]}\n${JSON.stringify((r.optsByLabel[l] || {}).schema || {})}`),
    r.logs.join('\n'), JSON.stringify(r.result)].join('\n----\n')
  const wildRan = (r) => ['design:w', 'verify:w', 'finalize:w'].every((l) => !!r.byLabel[l]) && !(r.result && r.result.error)
  const fixtures = [['main', MAIN_TOOLS], ['main 2026-12-13', MAIN_DEC13]]
  const runs = {}
  for (const [name, tools] of fixtures) runs[name] = { none: await runMode(tools), tokens: await runMode(tools, 'tokens'), project: await runMode(tools, 'project') }
  // The byte-identity check: no field is "tokens" (the default), and "project" is a real change from it.
  const same = Object.entries(runs).flatMap(([name, m]) => [
    ...(Object.values(m).every(wildRan) ? [] : [`${name}: a Wildcard did not run`]),
    ...(whole(m.none) === whole(m.tokens) ? [] : [`${name}: no palette_mode differs from "tokens"`]),
    ...(whole(m.none) !== whole(m.project) ? [] : [`${name}: no palette_mode renders the same as "project"`])])
  ok(same.length === 0,
     `palette mode: a wildcard block with no palette_mode renders every prompt, schema, log line and result byte for byte as "tokens" does, and not as "project" (the main fixture's block before and after 2026-12-13)${same.length ? ` (${same.join('; ')})` : ''}`)
  // The acceptance check: the main fixture's 2026-12-13 block with palette_mode "project".
  const P = runs['main 2026-12-13'].project
  const WV = P.byLabel['verify:w'] || ''
  const v7 = (WV.match(/^7\. .*$/m) || [''])[0]
  const missV = [
    ...(WV.length ? [] : ['the Wildcard verify did not run']),
    ...(!WV.includes('a hue from anywhere else is a defect') ? [] : ['the verify still says "a hue from anywhere else is a defect"']),
    ...(!/Each must be one of those tokens|nearest brand token/.test(v7) ? [] : ['item 7 still holds it to the tokens']),
    ...(!v7.includes('The brand tokens:') ? [] : ['item 7 still lists the brand tokens']),
    ...(v7.endsWith("The project's colour rule: " + MAIN_DEC13_PALETTE) ? [] : ["item 7 does not end with the project's palette text as its colour rule"]),
    ...(/keeps text at 4\.5:1\. Text under 4\.5:1 against what is painted behind it is a defect whatever the rule says\./.test(v7) ? [] : ['item 7 lost the 4.5:1 text contrast']),
    ...(WV.includes("Its colours are NOT skipped: it must paint by the project's colour rule (check 7, category palette)") ? [] : ["the verify's intro still holds it to the brand palette"])]
  ok(missV.length === 0,
     `palette mode "project": the Wildcard verify's item 7 quotes the project's palette text as its colour rule, with no "a hue from anywhere else is a defect" and no token list, and keeps text at 4.5:1 (the main fixture's 2026-12-13 block)${missV.length ? ` (${missV.join('; ')})` : ''}`)
  const W = P.byLabel['design:w'] || ''
  ok(W.includes("with its palette carried through the project's colour rule (rule 5)") && !W.includes('carried into the brand colours')
       && W.includes("Fixed: the project's colour rule and the reader's time (rules 5 and 6 below).") && !W.includes('Fixed: the brand colours')
       && W.includes('only for its colours, read through the colour rule (rule 5).') && !W.includes('only for its colour tokens'),
     'palette mode "project": the Wildcard designer is told to carry its seed\'s palette through the project\'s colour rule (rule 5), not into the brand colours, that the colour rule (not the brand colours) is what stays fixed, and to open DESIGN.md for its colours read through that rule, not only for its tokens')
  const WF = P.byLabel['finalize:w'] || ''
  ok(WF.includes("It keeps the project's colour rule (quoted below): fix a palette defect with the smallest change that rule allows that keeps text at 4.5:1, never by swapping a colour it allows for one of DESIGN.md's tokens")
       && WF.includes("never by restyling the world. The project's colour rule: " + MAIN_DEC13_PALETTE) && !/nearest DESIGN\.md colour token/.test(WF),
     'palette mode "project": the Wildcard finalize fixes a palette defect by the project\'s colour rule (quoted), never with the nearest token, and keeps text at 4.5:1')
  // Fail loud at the project block, Wildcard requested or not; the accepts-good half is every run above.
  const badModes = ['colours', 'Project', '', null, 1, ['project']]
  const refused = await Promise.all(badModes.flatMap((m) => [runMode(MAIN_DEC13, m), runSO({ ...sectionArgs, siteTools: withWildcard(MAIN_DEC13, { palette_mode: m }) })]))
  const notRefused = refused.filter((r) => !(r.calls.length === 0 && /^missing project block: the section-options block's wildcard\.palette_mode is /.test((r.result && r.result.error) || '')
    && r.logs.some((l) => /^section-options: REFUSED: the section-options block's wildcard\.palette_mode is .*No agent was started\.$/.test(l))))
  ok(refused.length === 12 && notRefused.length === 0 && (refused[0].result.error || '').includes('wildcard.palette_mode is "colours" (known: "tokens", "project"; left out = "tokens")')
       && Object.values(runs).every((m) => Object.values(m).every(wildRan)),
     `palette mode: an unknown wildcard.palette_mode ("colours", "Project", "", null, 1, a list) is refused with the project block before any agent starts, Wildcard requested or not; none, "tokens" and "project" run (accepts-good)${notRefused.length ? ` (${notRefused.length} of ${refused.length} not refused)` : ''}`)
  // Optional: byte-identity with an EARLIER copy of this workflow. SO_BASELINE=<path to an older section-options.js>.
  if (process.env.SO_BASELINE) {
    const differ = []
    for (const [name, tools] of fixtures) {
      const base = await runMode(tools, undefined)
      const old = await runSO({ ...wildArgs, siteTools: tools }, { verify: { w: pv } }, path.resolve(process.env.SO_BASELINE))
      const labels = [...new Set([...Object.keys(base.byLabel), ...Object.keys(old.byLabel)])]
      if (!wildRan(old) || whole(old) !== whole(base)) differ.push(`${name}: ${labels.filter((l) => old.byLabel[l] !== base.byLabel[l]).join(', ') || 'logs or result'}`)
    }
    ok(differ.length === 0,
       `palette mode: a block with no palette_mode renders every prompt, schema, log line and result byte for byte as ${path.basename(process.env.SO_BASELINE)} does (the main fixture's block before and after 2026-12-13)${differ.length ? ` (differ: ${differ.join('; ')})` : ''}`)
  } else {
    console.log('  SKIP palette mode: no SO_BASELINE file given, so no byte comparison of the Wildcard with an earlier copy')
  }
}

console.log('section-options.js (2026-10-18: the Measure stage and callbackMaxPx):')
{
  const base = { ...sectionArgs, inArticle: true, reference: 'sandbox/test/ref.html', callbackMaxPx: 600 }
  const r = await runSO(base, { verify: { a: cleanV, b: cleanV }, measure: { a: okRows(1500, 1520, 14, 0), b: okRows(60, 60, 14, 0) } })
  ok((r.byLabel['measure:a'] || '').includes('python "$HOME/.claude/site-tools/section-options-measure.py" "sandbox/test/section-options/opt-a.html" --key a --in-article --reference "sandbox/test/ref.html"'),
     'measure: one Measure agent per option runs the script with the fragment, key, --in-article and --reference')
  const oa = optOf(r, 'a'), ob = optOf(r, 'b')
  ok(/the Request a Callback link sits 1,500 px into this section, past the 600 px the brief asked for/.test(oa.caution || '') && /1,500 px/.test((r.choiceOf('a') || {})._caution || '')
       && !/sits/.test(ob.caution || '') && !('_caution' in (r.choiceOf('b') || {})),
     'callbackMaxPx: a callback 1,500 px into the section gets a caution naming 1,500 px (on the page too); one at 60 px gets none (the queue item\'s RED)')
  ok(oa.status === 'caution' && ob.status === 'verified' && !/All carry the same content/.test(r.lede),
     'callbackMaxPx: a clean-verify option over the limit is no longer "verified", so the lede does not call every option clean')
  const miss = await runSO(base, { verify: { a: cleanV, b: cleanV }, measure: { a: okRows(-1, 40, 14, 0) } })
  ok(/No Request a Callback link shows on a phone \(390px\)/.test(optOf(miss, 'a').caution || ''),
     'callbackMaxPx: no visible callback (-1) is a caution, never a pass (G#328: -1 is below every limit)')
  const crash = await runSO(base, { verify: { a: cleanV, b: cleanV }, measure: { a: null } })
  ok(/was not measured/.test(optOf(crash, 'a').caution || '') && /NOT MEASURED/.test(optOf(crash, 'a').integrationNotes || ''),
     'measure: a crashed Measure stage under callbackMaxPx is a user caution, and the engineer note says NOT MEASURED')
  const nolimit = await runSO({ ...base, callbackMaxPx: undefined }, { verify: { a: cleanV, b: cleanV }, measure: { a: okRows(1500, 1500, 14, 0) } })
  ok(!/sits/.test(optOf(nolimit, 'a').caution || '') && optOf(nolimit, 'a').status === 'verified' && /1,500 px/.test(optOf(nolimit, 'a').integrationNotes || ''),
     'measure: with no callbackMaxPx the numbers are recorded but no caution is raised (accepts-good)')
  const small = await runSO(base, { verify: { a: cleanV, b: cleanV }, measure: { a: okRows(60, 60, 10, 0) } })
  ok(/Some text is 10px on a phone \(390px\); the floor is 12px/.test(optOf(small, 'a').caution || ''),
     'measure: text under 12px is a user caution')
  const wide = await runSO(base, { verify: { a: cleanV, b: cleanV }, measure: { a: okRows(60, 60, 14, 37) } })
  ok(/The page scrolls sideways by 37 px on a phone \(390px\)/.test(optOf(wide, 'a').caution || ''),
     'measure: a sideways scroll is a user caution')
  const wnotel = await runSO({ ...wildArgs, callbackMaxPx: undefined }, { measure: { w: okRows(40, -1, 14, 0) } })
  ok(/No call link shows on a phone \(390px\)/.test(optOf(wnotel, 'w').caution || ''),
     'measure: a wildcard with no visible call link gets a caution even without callbackMaxPx (its contract keeps the phone link)')
  const D = r.byLabel['design:a'] || '', V = r.byLabel['verify:a'] || ''
  ok([D, V].every((p) => p.includes('section-options-measure.py') && p.includes('--shots') && /Prefer it to the Browser pane/.test(p)),
     'render: designers and verifiers are pointed at the private headless renderer instead of the shared Browser pane')
}

console.log('the rendered checks: the verifier runs them first, Measure relays them, and they become cautions:')
{
  const base = { ...sectionArgs, inArticle: true, reference: 'public/locations/x.html' }
  const r = await runSO(base, { verify: { a: cleanV, b: cleanV } })
  const V = r.byLabel['verify:a'] || ''
  const item0 = (V.split('\n1. PAYLOAD')[0] || '').split('0. THE DETERMINISTIC CHECKS FIRST')[1] || ''
  ok(item0.includes('section-options-measure.py') && item0.includes('--locked-id "box"')
       && ['axeViolations', 'focusNoRing', 'focusUnreached', 'contrastPaintedLow', 'scriptErrors'].every((f) => item0.includes('summary.' + f))
       && /is a defect \(category a11y; console for scriptErrors\) unless you can show it is wrong/.test(item0)
       && /summary\.lockedMissing is a contract drop \(category payload-fidelity, severity blocker, payloadIntact=false\)/.test(item0)
       && /never read it as a pass/.test(item0) && /A non-empty axeError, webkitError, contrastPaintedError, scriptError or lockedError means that check did not run/.test(item0),
     'checks first: the regular verifier runs the measure command first and treats every summary finding as a defect (a missing locked item as a contract drop)')
  const W = await runSO({ ...wildArgs, reference: 'public/locations/x.html' })
  const WV = W.byLabel['verify:w'] || ''
  ok(/0\. THE DETERMINISTIC CHECKS FIRST/.test(WV) && /a missing tel: link there is a defect \(check 2\); the rest is NOT a defect for the Wildcard/.test(WV) && !/lockedMissing is a contract drop/.test(WV),
     'checks first: the wildcard verifier runs them too, and is told a locked item it chose not to carry is not a defect (a missing tel: link is)')
  const M = r.byLabel['measure:a'] || '', MS = (r.optsByLabel['measure:a'] || {}).schema || {}
  ok(/summary: the JSON's "summary" object copied field by field/.test(M) && MS.properties && MS.properties.summary
       && ['axeViolations', 'lockedMissing', 'telWrapped', 'webkitOverflowPx', 'contrastPaintedError'].every((f) => MS.properties.summary.properties[f] && MS.properties.summary.required.includes(f))
       && /contrastPaintedLow, contrastPaintedError, focusUnreached/.test(M) && /relayed as "NOT IN THE JSON", never as ""/.test(M),
     'measure: the relay is asked for the summary, and its schema carries every summary field')
  const S = (o) => ({ ...CLEAN_SUMMARY, ...o })
  const wk = await runSO(base, { verify: { a: cleanV, b: cleanV }, measure: { a: okRows(60, 60, 14, 0, S({ webkitOverflowPx: 22 })) } })
  ok(/On an iPhone \(Safari's engine\) the page scrolls sideways by 22 px/.test(optOf(wk, 'a').caution || '') && optOf(wk, 'a').status === 'caution' && optOf(wk, 'b').status === 'verified',
     'checks: a sideways scroll in WebKit is a user caution, and the option is no longer verified')
  const lk = await runSO(base, { verify: { a: cleanV, b: cleanV }, measure: { a: okRows(60, 60, 14, 0, S({ lockedMissing: ['form action /f/x (today 1, option 0)'] })) } })
  ok(/Locked content from today's section is missing: form action \/f\/x\./.test(optOf(lk, 'a').caution || '') && /LOCKED CONTENT MISSING: form action \/f\/x \(today 1, option 0\)/.test(optOf(lk, 'a').integrationNotes || ''),
     'checks: missing locked content is a user caution (the counts stay in the engineer note)')
  const wlk = await runSO({ ...wildArgs, reference: 'public/locations/x.html' }, { measure: { w: okRows(60, 60, 14, 0, S({ lockedMissing: ['form action /f/x (today 1, option 0)'] })) } })
  ok(!/Locked content/.test(optOf(wlk, 'w').caution || '') && /LOCKED ITEMS THE WILDCARD DOES NOT CARRY/.test(optOf(wlk, 'w').integrationNotes || ''),
     'checks: a locked item the Wildcard does not carry is an engineer note, not a user caution')
  const tw = await runSO(base, { verify: { a: cleanV, b: cleanV }, measure: { a: okRows(60, 60, 14, 0, S({ telWrapped: 1 })) } })
  ok(/A phone number breaks over two lines\./.test(optOf(tw, 'a').caution || ''),
     'checks: a phone number split over two lines is a user caution')
  const ax = await runSO(base, { verify: { a: cleanV, b: cleanV }, measure: { a: okRows(60, 60, 14, 0, S({ axeViolations: ['color-contrast at 390px (1 node: .x)'], focusNoRing: ['a.cta at 390px'] })) } })
  const axa = optOf(ax, 'a')
  ok(axa.status === 'caution' && /RENDERED CHECKS FOUND \(final fragment, not fixed\): axe-core: color-contrast at 390px/.test(axa.integrationNotes || '') && /no visible change on focus: a\.cta at 390px/.test(axa.integrationNotes || '')
       && /The rendered checks found accessibility or script problems in the final version/.test(axa.caution || '') && !/\d/.test((ax.choiceOf('a') || {})._caution || ''),
     'checks: an axe or focus finding is listed for the porter, demotes "verified", and the page says so without counts')
  // Codex 20261101-203844-4bb4ff finding 6: a final check that could not run never leaves an option "verified". The
  // user line says the checks could not run (not that it found a problem) and carries no count; the engineer note
  // names each check and why.
  const CANNOT = /^Some final checks could not run \(([a-z ,]+)\); see the run report\.$/i
  const nr = await runSO(base, { verify: { a: cleanV, b: cleanV }, measure: { a: okRows(60, 60, 14, 0, S({ axeError: 'cdnjs unreachable', lockedError: 'reference has no #box' })) } })
  const nra = optOf(nr, 'a')
  ok(/CHECKS THAT DID NOT RUN \(not a pass\): axe-core \(cdnjs unreachable\); locked content \(reference has no #box\)/.test(nra.integrationNotes || '')
       && nra.status === 'caution' && nra.verified === false && (CANNOT.exec(nra.pageCaution || '') || [])[1] === 'accessibility scan, locked content'
       && !/found|\d/.test(nra.pageCaution || '') && optOf(nr, 'b').status === 'verified',
     'checks: a check that did not run is said in the engineer note, and the option is no longer verified: one user line says the checks could not run (no "found", no count)')
  const each = await Promise.all([['webkitError', 'WebKit not installed', 'Safari'], ['contrastPaintedError', 'Pillow is not installed', 'painted contrast'],
    ['scriptError', 'node not found', 'script syntax']].map(async ([f, why, name]) => {
    const x = await runSO(base, { verify: { a: cleanV, b: cleanV }, measure: { a: okRows(60, 60, 14, 0, S({ [f]: why })) } })
    return optOf(x, 'a').status === 'caution' && (CANNOT.exec(optOf(x, 'a').pageCaution || '') || [])[1] === name && (optOf(x, 'a').integrationNotes || '').includes(why)
  }))
  ok(each.every(Boolean), `checks: WebKit, painted contrast and script syntax that could not run each demote the option, named in the user line (${each.map((v) => (v ? 'ok' : 'MISSED')).join(', ')})`)
  const unreported = await runSO(base, { verify: { a: cleanV, b: cleanV }, measure: { a: okRows(60, 60, 14, 0, S({ contrastPaintedError: undefined })) } })
  ok(optOf(unreported, 'a').status === 'caution' && /painted contrast \(not reported\)/.test(optOf(unreported, 'a').integrationNotes || ''),
     'checks: a check whose error field is not in the summary at all was not reported, which is not a pass either')
  const noLockRef = await runSO({ ...sectionArgs }, { verify: { a: cleanV, b: cleanV }, measure: { a: okRows(60, 60, 14, 0, S({ lockedError: 'not run' })) } })
  ok(optOf(noLockRef, 'a').status === 'verified' && !optOf(noLockRef, 'a').pageCaution,
     'checks: with no reference the locked-content check was never asked for, so its "not run" does not demote the option (accepts-good)')
  const ns = await runSO(base, { verify: { a: cleanV, b: cleanV }, measure: { a: { ...okRows(60, 60, 14, 0), summary: undefined } } })
  ok(/CHECKS NOT RELAYED/.test(optOf(ns, 'a').integrationNotes || '') && optOf(ns, 'a').status === 'caution'
       && (CANNOT.exec(optOf(ns, 'a').pageCaution || '') || [])[1] === 'accessibility scan, Safari, painted contrast, script syntax, locked content',
     'checks: a Measure relay that brought back no summary is said, and the option is no longer verified')
  const crashed = await runSO(base, { verify: { a: cleanV, b: cleanV }, measure: { a: null } })
  const off = await runSO({ ...base, measure: false }, { verify: { a: cleanV, b: cleanV } })
  ok(optOf(crashed, 'a').status === 'caution' && CANNOT.test(optOf(crashed, 'a').pageCaution || '')
       && ['a', 'b'].every((k) => optOf(off, k).status === 'caution' && CANNOT.test(optOf(off, k).pageCaution || '')) && /MEASURE STAGE SWITCHED OFF/.test(optOf(off, 'a').integrationNotes || ''),
     'checks: a crashed Measure stage, or one switched off with measure:false, leaves no option verified')
  // Finding 7: WebKit's smallest text gets Chromium's 12px floor (0 = no visible text found, as in Chromium).
  const wkSmall = await runSO(base, { verify: { a: cleanV, b: cleanV }, measure: { a: okRows(60, 60, 14, 0, S({ webkitMinFontPx: 8 })), b: okRows(60, 60, 14, 0, S({ webkitMinFontPx: 0 })) } })
  ok(/On an iPhone \(Safari's engine\) some text is 8px; the floor is 12px\./.test(optOf(wkSmall, 'a').caution || '') && optOf(wkSmall, 'a').status === 'caution'
       && optOf(wkSmall, 'b').status === 'verified',
     'checks: text under 12px in WebKit is a user caution like Chromium\'s (0, no visible text, is not)')
}

console.log('section-options.js (2026-10-18, #415(e): service-page options shown and measured at their port geometry):')
{
  const base = { ...sectionArgs, inArticle: true, reference: 'sandbox/test/ref.html', callbackMaxPx: 844 }
  const pw = await runSO({ ...base, portWrap: 'fullspan' }, { verify: { a: cleanV, b: cleanV }, compare: { ...COMPARE_OK, portWrapUnhosted: [] } })
  const off = await runSO(base, { verify: { a: cleanV, b: cleanV } })
  const PM = pw.byLabel['measure:a'] || '', PV = pw.byLabel['verify:a'] || ''
  ok(PM.includes('--port-wrap fullspan') && PV.includes('--port-wrap fullspan') && /at the width it will ship at \(the port gives the page's \.rail-grid-wrap the class \.fullspan-wrap and removes its aside\.rail-grid-aside/.test(PV)
       && !(off.byLabel['measure:a'] || '').includes('--port-wrap') && !/--port-wrap|will ship at/.test(off.byLabel['verify:a'] || ''),
     'portWrap: Measure and the verifier\'s renderer run at the port width (--port-wrap fullspan); without portWrap neither does')
  ok(pw.manifest._so.port_wrap === 'fullspan' && !('port_wrap' in off.manifest._so),
     'portWrap: the compare manifest asks section-options-compare.py for the port wrap\'s frame script; without portWrap it does not')
  ok(JSON.stringify(pw.result.portWrap) === '{"name":"fullspan","host":"rail-grid-wrap","add":"fullspan-wrap","remove":"aside.rail-grid-aside","widened":true,"unhosted":[],"warning":null}' && off.result.portWrap === null
       && /portWrapUnhosted/.test(pw.byLabel.compare || '') && !pw.result.compareWarnings.length,
     'portWrap: result.portWrap names the project\'s wrap, widened once compare.json was written and checked and every shown page has its host')
  // compare-choices' check refused the written compare.json (ok false) while every shown page has the host: only
  // compareOk stands between this and "widened".
  const failedRelay = await runSO({ ...base, portWrap: 'fullspan' }, { compare: { ...COMPARE_OK, ok: false, check: 2, checkTail: 'COMPARE-CHOICES REFUSED x', portWrapUnhosted: [] } })
  ok(failedRelay.result.portWrap.widened === false && failedRelay.result.compareOk === false,
     'portWrap: a compare step that did not complete is never read as widened')
  // Codex 20261101-203844-4bb4ff finding 5: the frame script widens nothing on a page with no host, quietly, so a page
  // in portWrapUnhosted (or no list at all) is never read as widened and is said in the log, the result and nextStep.
  const unhosted = await runSO({ ...base, portWrap: 'fullspan' }, { compare: { ...COMPARE_OK, portWrapUnhosted: ['/locations/y.html'] } })
  const unknown = await runSO({ ...base, portWrap: 'fullspan' }, { compare: COMPARE_OK })
  ok(unhosted.result.portWrap.widened === false && JSON.stringify(unhosted.result.portWrap.unhosted) === '["/locations/y.html"]'
       && unhosted.result.compareWarnings.some((w) => /on \/locations\/y\.html the section has no \.rail-grid-wrap host/.test(w))
       && unhosted.logs.some((l) => /WARNING .*no \.rail-grid-wrap host/.test(l)) && /Tell the user first: portWrap "fullspan": on \/locations\/y\.html/.test(unhosted.result.nextStep)
       && unknown.result.portWrap.widened === false && unknown.result.portWrap.unhosted === null && unknown.result.compareWarnings.some((w) => /did not report whether each shown page has/.test(w)),
     'portWrap: a shown page with no host (or no host report at all) is never widened, and the log, compareWarnings and nextStep say so')
  const typo = await runSO({ ...base, portWrap: 'dosier' })
  const proto = await runSO({ ...base, portWrap: 'toString' })
  ok(/unknown portWrap "dosier"/.test((typo.result || {}).error || '') && typo.calls.length === 0
       && /unknown portWrap "toString"/.test((proto.result || {}).error || '') && proto.calls.length === 0,
     'portWrap: an unknown value (a typo, or an Object prototype name) refuses the run before any agent starts')
  const rows = { ...okRows(60, 60, 14, 0), widths: [{ width: 390, viewportHeight: 844, callbackPx: 727, callbackText: 'Request a Callback',
    callbackLinks: [{ text: 'Verify My Coverage', px: 657 }, { text: 'Request a Callback', px: 727 }], telPx: 727, minFontPx: 12, overflowPx: 0 }] }
  const named = await runSO(base, { verify: { a: cleanV, b: cleanV }, measure: { a: rows } })
  ok((optOf(named, 'a').integrationNotes || '').includes('at 390px the Request a Callback link ("Request a Callback") 727 px (other links with its href: "Verify My Coverage" 657 px) and the call link 727 px'),
     'callback by its words: the engineer note names the measured link and lists the Verify button beside it (657 vs 727 on option A of one run)')
  const MS = (named.optsByLabel['measure:a'] || {}).schema || {}
  const rowProps = (((MS.properties || {}).widths || {}).items || {}).properties || {}
  ok(/callbackPx, callbackText, callbackLinks \(each \{text, px\}\), telPx/.test(named.byLabel['measure:a'] || '') && 'callbackText' in rowProps && 'callbackLinks' in rowProps,
     'callback by its words: the Measure relay is asked for callbackText and callbackLinks, and its schema carries both')
}

console.log('section-options.js (portsim: the class-clash report in the Measure stage):')
{
  const base = { ...sectionArgs, inArticle: true, reference: 'sandbox/test/ref.html' }
  const withClash = (collisions, clashOk = true, clashError = '') => ({ ...okRows(60, 60, 14, 0), clashOk, collisions, clashError })
  const r = await runSO(base, { verify: { a: cleanV, b: cleanV }, measure: { a: withClash(['ql-caption', 'btn-solid']), b: withClash([]) } })
  const M = r.byLabel['measure:a'] || ''
  ok(M.includes('section-options-measure.py" "sandbox/test/section-options/opt-a.html" --key a')
     && M.includes('python "$HOME/.claude/site-tools/section-options-portsim.py" "sandbox/test/section-options/opt-a.html" --clash-only')
     && M.includes('sitewide stylesheets (/styles.css, /redesign.css)'),
     'clash: the Measure relay runs the class-clash command on the same fragment it measures, against the project\'s sitewide sheets')
  const oa = optOf(r, 'a'), ob = optOf(r, 'b')
  ok(/CLASS COLLISION: this fragment's own <style> styles \.ql-caption, \.btn-solid/.test(oa.integrationNotes || '')
     && JSON.stringify(oa.collisions) === '["ql-caption","btn-solid"]'
     && JSON.stringify(r.result.classCollisions) === '{"a":["ql-caption","btn-solid"]}',
     'clash: a collision is named in the option\'s engineer note, its collisions field and the run\'s classCollisions (the ql-caption RED)')
  ok(!/CLASS COLLISION|CLASS CLASH/.test(ob.integrationNotes || '') && Array.isArray(ob.collisions) && ob.collisions.length === 0
     && !('b' in (r.result.classCollisions || {})),
     'clash: an option with no collision gets no note and an empty list (accepts-good)')
  ok(oa.status === 'verified' && !/ql-caption/.test(oa.caution || '') && !('_caution' in (r.choiceOf('a') || {})),
     'clash: a collision is an engineer finding, not a user caution (a clean option stays verified)')
  const un = await runSO(base, { verify: { a: cleanV, b: cleanV }, measure: { a: withClash([], false, 'cannot read the sitewide stylesheet'), b: { ...okRows(60, 60, 14, 0), clashOk: undefined, collisions: undefined } } })
  const ua = optOf(un, 'a'), ub = optOf(un, 'b')
  ok(/CLASS CLASH NOT CHECKED \(cannot read the sitewide stylesheet\)/.test(ua.integrationNotes || '') && ua.collisions === null
     && /CLASS CLASH NOT CHECKED/.test(ub.integrationNotes || '') && ub.collisions === null,
     'clash: a clash check that failed or was never relayed is said, and is null, never read as no collisions')
}

console.log('section-options.js (run review 2026-10-18: notes, intro and pitch need no hand fixes):')
{
  const two = (v) => ({ a: v, b: v })
  const mixed = { payloadIntact: true, verdict: 'PATCH-THEN-SHIP', defects: [
    { severity: 'minor', category: 'a11y', line: '1', quote: 'q', issue: 'i', fix: 'f' },
    { severity: 'minor', category: 'a11y', line: '2', quote: 'q', issue: 'i', fix: 'f' },
    { severity: 'nit', category: 'voice', line: '3', quote: 'q', issue: 'i', fix: 'f' }] }
  const r = await runSO(sectionArgs, { verify: two(mixed) })
  ok(/Review found 3 issues \(2 accessibility, 1 wording\); all were fixed, and the fixes have not been re-checked/.test(optOf(r, 'a').caution || ''),
     'notes: the per-option note says what review found, by kind, and that the fixes were not re-checked')
  ok((r.choiceOf('a') || {})._caution === 'Review found problems (accessibility, wording); all were fixed, and the fixes have not been re-checked.' && optOf(r, 'a').pageCaution === (r.choiceOf('a') || {})._caution,
     'notes: the compare page gets the same note with the kinds and no counts (compare-choices\' user ruling)')
  const nonForm = await runSO({ ...sectionArgs, preserve: 'Non-form section (no form endpoint, hidden fields or anti-spam slot). LOCKED: the H2s.' }, { verify: two(cleanV) })
  const form = await runSO({ ...sectionArgs, preserve: 'Formspree action /f/x + the hidden fields + the Turnstile slot' }, { verify: two(cleanV) })
  ok(!/anti-spam slot, and required content/.test(nonForm.lede) && !/Anti-spam widgets are inert/.test(nonForm.lede) && /same required facts, links and headings/.test(nonForm.lede)
       && /same endpoint, fields, anti-spam slot, and required content/.test(form.lede) && /Anti-spam widgets are inert/.test(form.lede),
     'intro: a non-form section claims no endpoint or anti-spam slot; a form section still does')
  const p = await runSO(sectionArgs, { verify: two(mixed), pitch: { a: 'PITCHFIX-88' } })
  ok((p.choiceOf('a') || {}).text === 'PITCHFIX-88' && optOf(p, 'a').pitch === 'PITCHFIX-88' && (p.choiceOf('b') || {}).text === 'PITCH-b'
       && (p.byLabel['finalize:a'] || '').includes('"PITCH-a"'),
     'pitch: finalize sees the pitch, and a pitch it corrects reaches the compare choice and the result (an uncorrected one stays)')
}

console.log('the compare manifest (Assemble): what compare-choices.py serves, digest-checked:')
{
  const r = await runSO({ ...sectionArgs, inArticle: true, reference: 'public/locations/x.html', at: '#box-a', rolloutPages: 2,
    codex: { folder: 'C:/run/codex/site', call: '20261101-120000-abc123', map: { '/locations/x.html': 'x.html' } } },
  { verify: { a: cleanV, b: minorV } })
  const m = r.manifest || {}
  const d = (m.decisions || [])[0] || {}
  ok(JSON.stringify(Object.keys(m)) === '["title","lede","id","decisions","_so"]' && !('base' in m) && JSON.stringify(Object.keys(d)) === '["id","title","why","choices"]' && !('pages' in d)
       && m.id === 'section-options' && d.id === 'section',
     'manifest: title, lede, id, one decision and _so, with no base and no pages (section-options-compare.py fills both and refuses a draft that has them)')
  const cs = d.choices || []
  ok(JSON.stringify(cs[0]) === '{"c":"keep","kind":"keep","name":"Keep as is","text":"No change."}'
       && JSON.stringify(Object.keys(cs[1])) === '["c","kind","name","text","fragment_file"]' && cs[1].c === 'a' && cs[1].kind === 'fragment' && cs[1].fragment_file === 'section-options/opt-a.html'
       && JSON.stringify(Object.keys(cs[2])) === '["c","kind","name","text","_caution","fragment_file"]' && cs[2].c === 'b',
     'manifest: Keep as is first, then one fragment choice per option whose c IS its key (the port wrap finds .opt-<c>), _caution only when there is one')
  ok(JSON.stringify(cs[3]) === '{"c":"codex","kind":"folder","name":"Codex\'s take","text":"Codex\'s own take on the whole page, built beside this run.","folder":"C:/run/codex/site","map":{"/locations/x.html":"x.html"},"codex_call":"20261101-120000-abc123"}' && cs.length === 4,
     'manifest: Codex\'s take is the last choice, a folder choice with its call id (and its map when given)')
  ok(JSON.stringify(m._so) === '{"replace_id":"box","page":"/locations/x.html","at":"#box-a","rollout_pages":2,"reference":"public/locations/x.html"}',
     'manifest: _so carries replace_id, the reference\'s own page, at and rollout_pages, and leaves out what was not given (never null)')
  const plain = await runSO({ ...sectionArgs, reference: 'sandbox/test/ref.html', replaceId: undefined, replaceText: '<section id="box">' })
  const idx = await runSO({ ...sectionArgs, reference: 'public/d/index.html' })
  ok(JSON.stringify(plain.manifest._so) === '{"replace_text":"<section id=\\"box\\">","rollout_pages":4,"reference":"sandbox/test/ref.html"}'
       && idx.manifest._so.page === '/d/' && (await runSO({ ...sectionArgs, reference: 'public/index.html' })).manifest._so.page === '/',
     'manifest: replaceText stands in for replaceId; a reference outside the docroot gives no page; an index page is its folder\'s URL')
  const both = await runSO({ ...sectionArgs, replaceText: 'XYZ' })
  const pg = await runSO({ ...sectionArgs, reference: 'public/locations/x.html', page: '/locations/other.html' })
  ok(both.manifest._so.replace_id === 'box' && !('replace_text' in both.manifest._so) && pg.manifest._so.page === '/locations/other.html',
     'manifest: replaceId wins over replaceText, and args.page wins over the reference\'s page')
  ok([m, plain.manifest, idx.manifest, both.manifest].every((x) => !/null|undefined/.test(JSON.stringify(x))), 'manifest: no null anywhere in the draft')
  const C = r.byLabel.compare || ''
  const between = (C.split('-----BEGIN DRAFT-----\n')[1] || '').split('\n-----END DRAFT-----')[0]
  ok(between === JSON.stringify(m),
     'digest: the relay is handed JSON.stringify(manifest) verbatim')
  ok(C.includes(`python "$HOME/.claude/site-tools/section-options-compare.py" "sandbox/test/compare.draft.json" --digest ${r.result.compareDigest} --out "sandbox/test/compare.json"`) && /SECTION-OPTIONS-COMPARE REFUSED/.test(C),
     'digest: the relay runs section-options-compare.py with that digest, from the draft to compare.json, and knows its refusal line')
  ok(fnvRef('') === '811c9dc5' && fnvRef('a') === 'e40c292c' && fnvRef('foobar') === 'bf9cf968' && fnvRef('\u00e9') === '1e9de8c1',
     'digest: the test\'s own FNV-1a reference matches the published vectors')
  const uni = await runSO({ ...sectionArgs, title: 'Caf\u00e9 \u{1F600} box' }, { designPitch: { a: 'na\u00efve \u2014 \u{1F680} pitch', b: '  line one\n  line two  ' } })
  ok(uni.result.compareDigest === fnvRef(JSON.stringify(uni.manifest)) && JSON.stringify(uni.manifest).includes('\u{1F680}'),
     'digest: 2-, 3- and 4-byte UTF-8 characters hash the way section-options-compare.py hashes them')
  ok((uni.choiceOf('b') || {}).text === 'line one line two', 'manifest: a pitch is one plain line on the page (newlines and edge spaces folded)')
  // Over many manifests, not one: a digest bug that only shows when the hash's top bit is set (a signed result) passes
  // any single manifest half the time.
  const runs = [r, plain, idx, both, pg, uni, await runSO({ ...sectionArgs, section: 'x' }), await runSO({ ...sectionArgs, title: 'Another title' }),
    await runSO({ ...sectionArgs, notes: 'n' }, { verify: { a: brokenV, b: minorV } }), await runSO({ ...sectionArgs, slug: 'callback-box' })]
  const off = runs.filter((x) => !x.manifest || x.result.compareDigest !== fnvRef(JSON.stringify(x.manifest)))
  ok(runs.length >= 10 && off.length === 0,
     `digest: compareDigest is FNV-1a 32 over the UTF-8 of JSON.stringify(manifest), on every run (${runs.length - off.length} of ${runs.length})`)
  ok(r.result.compareOk === true && r.result.compareFile === 'sandbox/test/compare.json' && r.result.serveCommand === COMPARE_OK.serve
       && JSON.stringify(r.result.comparePages) === '["/x.html"]' && JSON.stringify(r.result.rolloutPages) === '["/x.html","/y.html"]'
       && Array.isArray(r.result.compareWarnings) && r.result.compareManifest === r.manifest && /Serve sandbox\/test\/compare\.json with compare-choices\.py from a Terminal tab/.test(r.result.nextStep),
     'result: compareFile, compareOk, comparePages, rolloutPages, compareWarnings and serveCommand come back, and nextStep says to serve it from a Terminal tab')
  ok(['comparisonPage', 'scriptsStripped', 'scrubStripped', 'revealBasesNeutralized'].every((k) => !(k in r.result)) && !r.calls.includes('assemble') && !r.calls.includes('scrub'),
     'result: the stacked-page fields are gone, and no assembler or scrub agent runs')
  const refused = await runSO(sectionArgs, { compare: { ok: false, note: 'SECTION-OPTIONS-COMPARE REFUSED no page under public carries id="box" exactly once' } })
  ok(refused.result.compareOk === false && /REFUSED no page/.test(refused.result.compareNote) && !!refused.result.compareManifest
       && refused.result.nextStep.includes('write JSON.stringify(result.compareManifest) exactly to sandbox/test/compare.draft.json') && refused.result.nextStep.includes(`--digest ${refused.result.compareDigest}`)
       && refused.logs.some((l) => /compare\.json was NOT written/.test(l)),
     'relay refused: compareOk false, the refusal is in compareNote and the log, and nextStep hands the main thread the manifest and the command')
  let resolved = true, crashed = null
  try { crashed = await runSO(sectionArgs, { throwOn: 'compare' }) } catch { resolved = false }
  ok(resolved && crashed.result.compareOk === false && !!crashed.result.compareManifest && Array.isArray(crashed.result.options) && crashed.result.options.length === 2,
     'relay crashed: a THROWN compare relay does not abort the run; the manifest and every option come back')
  const skip = await runSO({ ...sectionArgs, replaceId: undefined })
  ok(!skip.calls.includes('compare') && skip.result.compareFile === null && skip.result.compareOk === null && /no args\.replaceId/.test(skip.result.compareSkipped || '')
       && skip.logs.some((l) => /compare page SKIPPED/.test(l)) && skip.result.options.length === 2 && !!skip.result.compareManifest && skip.result.serveCommand === null,
     'skip: with no replaceId or replaceText the compare step is skipped and says why (result and log), and everything else still comes back')
  const badCodex = await runSO({ ...sectionArgs, codex: { folder: 'C:/run/codex/site' } })
  ok(!badCodex.choiceOf('codex') && /args\.codex needs \{folder, call\}/.test(badCodex.result.codex.skipped || '') && badCodex.result.compareWarnings.some((w) => /args\.codex needs/.test(w)),
     'codex: a Codex take with no call id is left off, and the run says why')
  const noCodex = await runSO(sectionArgs)
  ok(!noCodex.choiceOf('codex') && noCodex.result.codex.given === false, 'codex: none given => no Codex choice (accepts-good)')
  const noMap = await runSO({ ...sectionArgs, codex: { folder: 'F', call: 'C1', name: 'Codex X', text: 'Its take.' } })
  ok(JSON.stringify(noMap.choiceOf('codex')) === '{"c":"codex","kind":"folder","name":"Codex X","text":"Its take.","folder":"F","codex_call":"C1"}',
     'codex: no map given => no map key (never null), and its own name and text are used')
}

console.log('section-options.js (run review F9: cheapRelays, the cheaper relay-agent trial):')
{
  // The harden, Measure and compare relays: with cheapRelays they run as Explore with the explicit model pin; without
  // it the call is the old one; an Explore relay that fails, throws or returns nothing gets exactly one default-type
  // retry, counted.
  const relayRun = async (args, failExplore = {}) => {
    const calls = []
    const agentImpl = async (prompt, opts) => {
      const l = opts.label
      calls.push({ label: l, opts })
      const k = l.includes(':') ? l.slice(l.indexOf(':') + 1) : ''
      if (opts.agentType === 'Explore' && l in failExplore) {
        if (failExplore[l] === 'throw') throw new Error('Explore declined to run a writing command')
        return failExplore[l]
      }
      if (l === 'design-context') return SO_CTX
      if (l.startsWith('design:')) return { key: k, scopeClass: 'opt-' + k, name: 'N' + k, pitch: 'P', fragmentFile: 'f', noJsBehavior: 'n', a11yNotes: 'a', selfReportedRisks: [] }
      if (l.startsWith('verify:')) return cleanV
      if (l.startsWith('finalize:')) return { fragmentFile: 'f', applied: [], stillOpen: [], pitch: '' }
      if (l.startsWith('harden:')) return { fragmentFile: 'f', prefixed: 1, alreadyPrefixed: 0, warnings: [] }
      if (l.startsWith('measure:')) return okRows(60, 60, 14, 0)
      if (l === 'compare') return COMPARE_OK
      return {}
    }
    const result = await runWorkflow({ args, agentImpl })
    return { calls, result }
  }
  const isRelay = (c) => /^(harden|measure):|^compare$/.test(c.label)
  const rargs = { ...sectionArgs, inArticle: true, model: 'PINMODEL-415' }
  const on = await relayRun({ ...rargs, cheapRelays: true })
  const onR = on.calls.filter(isRelay)
  ok(onR.length === 5 && onR.every((c) => c.opts.agentType === 'Explore' && c.opts.model === 'PINMODEL-415')
       && on.calls.filter((c) => !isRelay(c)).every((c) => c.opts.agentType !== 'Explore')
       && on.result.relays.cheapRelays === true && on.result.relays.ranCheap === 5 && on.result.relays.fellBack === 0,
     'cheapRelays on: harden, Measure and compare run as Explore with the explicit model pin (5 of 5 ran cheap); no other agent changes')
  const oldShape = (c) => JSON.stringify(Object.keys(c.opts)) === '["label","phase","effort","model","schema"]'
    && c.opts.effort === 'low' && c.opts.model === 'PINMODEL-415' && c.opts.schema && Array.isArray(c.opts.schema.required)
  const absent = await relayRun(rargs)
  const off = await relayRun({ ...rargs, cheapRelays: false })
  ok([absent, off].every((r) => r.calls.filter(isRelay).length === 5 && r.calls.filter(isRelay).every(oldShape)
       && r.result.relays.cheapRelays === false && r.result.relays.ranCheap === 0 && r.result.relays.fellBack === 0),
     'cheapRelays off or absent: every relay makes the old call (opts exactly label, phase, effort, model, schema; no agentType)')
  const fail = await relayRun({ ...rargs, cheapRelays: true }, {
    'harden:a': { fragmentFile: 'f', prefixed: -1, alreadyPrefixed: 0, warnings: ['declined'] },
    'measure:b': 'throw',
    compare: null,
  })
  const n = (l) => fail.calls.filter((c) => c.label === l).length
  const retried = fail.calls.filter((c) => isRelay(c) && c.opts.agentType !== 'Explore').map((c) => c.label).sort()
  ok(n('harden:a') === 2 && n('measure:b') === 2 && n('compare') === 2 && n('harden:b') === 1 && n('measure:a') === 1
       && retried.join() === 'compare,harden:a,measure:b'
       && fail.result.relays.fellBack === 3 && fail.result.relays.ranCheap === 2
       && fail.result.relays.fellBackLabels.slice().sort().join() === 'compare,harden:a,measure:b'
       && fail.result.unhardenedOptions.length === 0 && fail.result.compareOk === true,
     'cheapRelays: a relay that reports failure, throws or returns nothing as Explore gets exactly ONE default-type retry, counted as a fallback, and the stage still completes')
  // Codex review, finding 4: Measure runs two commands, so a relay whose render worked (ok true) but
  // whose class check did not (clashOk false), or that lost the checks' summary, is a failed relay too.
  const clashFail = await relayRun({ ...rargs, cheapRelays: true }, {
    'measure:a': { ...okRows(60, 60, 14, 0), clashOk: false, collisions: [], clashError: 'class clash not checked' },
    'measure:b': { ...okRows(60, 60, 14, 0), summary: undefined },
  })
  const cn = (l) => clashFail.calls.filter((c) => c.label === l).length
  ok(cn('measure:a') === 2 && cn('measure:b') === 2 && clashFail.result.relays.fellBack === 2
       && clashFail.result.relays.fellBackLabels.slice().sort().join() === 'measure:a,measure:b',
     'cheapRelays: a Measure relay whose class check failed (clashOk false) or that lost the summary gets the ONE default-type retry too')
  const cmpBad = await relayRun({ ...rargs, cheapRelays: true }, { compare: { note: 'ran nothing' } })
  ok(cmpBad.calls.filter((c) => c.label === 'compare').length === 2 && cmpBad.result.compareOk === true,
     'cheapRelays: a compare relay with no boolean ok is a failed relay and gets the retry')
}

// A section with NO id (an article port names it by its exact text): replaceTextFile turns the locked-content check
// on through the measure tool, which reads the file (one site wrote a page-specific fidelity checker for seven runs).
console.log('a section with no id: replaceTextFile turns the locked-content check on, lockWords locks its words:')
{
  const S = (o) => ({ ...CLEAN_SUMMARY, ...o })
  const CANNOT_RUN = /^Some final checks could not run \(([a-z ,]+)\); see the run report\.$/i
  const FILE = 'sandbox/test/section-today.html'
  const tf = { ...sectionArgs, replaceId: undefined, reference: 'public/locations/x.html', replaceTextFile: 'sandbox\\test\\section-today.html' }
  const r = await runSO(tf, { verify: { a: cleanV, b: cleanV } })
  const M = r.byLabel['measure:a'] || ''
  ok(M.includes(`--reference "public/locations/x.html" --locked-text-file "${FILE}"`) && !M.includes('--locked-id') && !M.includes('--locked-text-digest'),
     'locked by text: replaceTextFile with a reference and no replaceId puts --locked-text-file "<path>" (forward slashes) on the Measure command, and no --locked-id')
  const V = r.byLabel['verify:a'] || ''
  const item0 = (V.split('\n1. PAYLOAD')[0] || '').split('0. THE DETERMINISTIC CHECKS FIRST')[1] || ''
  ok(/Every entry in summary\.lockedMissing is a contract drop \(category payload-fidelity, severity blocker, payloadIntact=false\)/.test(item0)
       && /scriptError or lockedError means that check did not run/.test(item0),
     'locked by text: the verifier is told every lockedMissing entry is a contract drop and a non-empty lockedError a check that did not run')
  const nr = await runSO(tf, { verify: { a: cleanV, b: cleanV }, measure: { a: okRows(60, 60, 14, 0, S({ lockedError: 'the section text occurs 0 times in the reference (line endings ignored); it must occur exactly once' })) } })
  ok((CANNOT_RUN.exec(optOf(nr, 'a').pageCaution || '') || [])[1] === 'locked content' && optOf(nr, 'a').status === 'caution'
       && /CHECKS THAT DID NOT RUN \(not a pass\): locked content \(the section text occurs 0 times/.test(optOf(nr, 'a').integrationNotes || '')
       && optOf(nr, 'b').status === 'verified',
     'locked by text: a Measure relay with a non-empty lockedError gives the user "could not run (locked content)", never a pass')
  const ns = await runSO(tf, { verify: { a: cleanV, b: cleanV }, measure: { a: { ...okRows(60, 60, 14, 0), summary: undefined } } })
  ok((CANNOT_RUN.exec(optOf(ns, 'a').pageCaution || '') || [])[1] === 'accessibility scan, Safari, painted contrast, script syntax, locked content',
     'locked by text: a Measure relay with no summary names locked content among the final checks that could not run')
  const w = await runSO({ ...tf, lockWords: true })
  const wid = await runSO({ ...sectionArgs, reference: 'public/locations/x.html', lockWords: true })
  const wNoRef = await runSO({ ...tf, reference: undefined, lockWords: true })
  ok((w.byLabel['measure:a'] || '').includes(' --lock-words') && (wid.byLabel['measure:a'] || '').includes('--locked-id "box" --lock-words')
       && !M.includes('--lock-words') && !(wNoRef.byLabel['measure:a'] || '').includes('--lock-words'),
     'locked words: lockWords puts --lock-words on the Measure command (named by id or by text); absent, or with no locked check, none')
  const crlf = '<h2>Ten signs</h2>\r\n<p>One</p>'
  const dg = await runSO({ ...tf, replaceText: crlf })
  const want = fnvRef(crlf.replace(/\r\n/g, '\n'))
  ok((dg.byLabel['measure:a'] || '').includes(` --locked-text-digest ${want}`) && want !== fnvRef(crlf)
       && dg.calls.includes('compare'),
     'locked digest: replaceText inline with replaceTextFile gives --locked-text-digest of its LF form, even when the inline text is CRLF (the compare page still runs)')
  ok(!r.calls.includes('compare') && r.result.compareFile === null && /only args\.replaceTextFile was given/.test(r.result.compareSkipped || '')
       && /feeds the locked-content check only/.test(r.result.compareSkipped || '') && /takes replace_text inline/.test(r.result.compareSkipped || '')
       && r.logs.some((l) => /compare page SKIPPED/.test(l)),
     'locked by text: replaceTextFile alone skips the compare page and says plainly that the file feeds the locked-content check only')
  const bad = await Promise.all(['sandbox/te"st.html', 'sandbox/te`st.html', 'sandbox/$HOME.html', 'sandbox/a\nb.html'].map((f) => runSO({ ...tf, replaceTextFile: f })))
  ok(bad.every((b) => b.calls.length === 0 && /replaceTextFile holds a double quote/.test((b.result && b.result.error) || '') && b.result.compareFile === null
       && b.logs.some((l) => /REFUSED replaceTextFile/.test(l))),
     'locked by text: a replaceTextFile holding ", a backtick, $ or a newline refuses the run before any agent runs')
  const noRef = await runSO({ ...tf, reference: undefined })
  ok(!(noRef.byLabel['measure:a'] || '').includes('--locked-text-file') && noRef.logs.some((l) => /replaceTextFile is set, but the locked-content check needs args\.reference/.test(l)),
     'locked by text: with no reference there is no --locked-text-file, and the log says the check needs reference')
  const inl = await runSO({ ...sectionArgs, replaceId: undefined, reference: 'public/locations/x.html', replaceText: '<h2>Ten signs</h2>' })
  ok(inl.logs.filter((l) => /the locked-content check does not run/.test(l) && /replaceTextFile/.test(l)).length === 1 && !(inl.byLabel['measure:a'] || '').includes('--locked'),
     'locked by text: inline replaceText alone logs once that the locked-content check does not run and that replaceTextFile turns it on')
}

console.log(`section-options.test.mjs: ${passed} pass / ${failed} fail`)
process.exit(failed ? 1 : 0)
