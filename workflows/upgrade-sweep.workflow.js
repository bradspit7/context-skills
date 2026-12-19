/**
 * upgrade-sweep.workflow.js -- prior-grounded upgrade-sweep fleet (reusable).
 *
 * Deep-analyzes any component set (a repo, a skills suite, a docs tree) for VERIFIED upgrade
 * candidates without manufacturing work: per-component deep-readers run under an explicit
 * anti-manufacture license, a prior-assessment extractor grounds the sweep in what the user
 * already assessed/rejected/queued, and every surviving candidate is adversarially verified by
 * 3 refute-by-default lenses (gap-still-live / prior-conflict / worth-it) on a strong model.
 *
 * Proven out 2026-07-01 on the context-skills public repo (G#18 provenance):
 * 12 raw candidates -> 10 refuted as manufactured -> 2 real fixes, both applied. The verify
 * layer is the load-bearing stage -- weak readers inflate the raw count, the lenses deflate it.
 *
 * AGENT TYPE PER JOB (2026-10-06). The prior extractor and the deep-readers do nothing but read
 * whole files, so they run under agentType 'lean-reader' (Read/Grep/Glob, no shell; override with
 * args.readerAgentType). The completeness critic and the verify lenses keep 'Explore' (read-only,
 * keeps a shell) -- the same reviewer-type question the review-fleet runnable holds open pending a
 * measured comparison -- and because Explore's own description says it "reads excerpts rather than
 * whole files ... it doesn't review or audit it", every Explore prompt carries FULL_READ below.
 *
 * MODEL PINS ARE EXPLICIT AND MANDATORY. Every agent here runs under an agentType (or a merge
 * role), and an agentType pins its own default model -- an omitted `model` resolves to the
 * agent-type's default (measured: Explore -> Haiku), NEVER the session model. The original sweep
 * was bitten by exactly this (all readers silently ran Haiku and manufactured 10/12 candidates).
 * Defaults below: readers/critic/merge/verifiers all 'opus'; drop readers to 'sonnet' via
 * args.readerModel for wide cheap sweeps where the verify layer carries the quality.
 *
 * Usage:
 *   Workflow({ scriptPath: "<this file>", args: {
 *     components: [ { key: "component-name",
 *                     files: ["C:/abs/path/file1.md", "..."],       // read FULLY by one reader
 *                     extra: "component-specific instructions" } ], // REQUIRED, >=1
 *     context: "role of this repo/tree + pre-verified scout facts the readers should trust",
 *     tree: "full committed tree listing (lets the completeness critic spot uncovered files)",
 *     priorDocs: ["C:/abs/path/ASSESSMENT.md"],  // docs holding already-assessed/rejected/queued work
 *     keepList: ["load-bearing gate 1"],          // fallback KEEP list if prior extraction fails/absent
 *     healthNote: "why zero-candidates is plausible (e.g. 'passed its validate gate today')",
 *     discontinuedPaths: ["<projects-root>/<retired-project>/", "..."],  // G#77 backstop: components whose
 *                                                               // files sit under these are DROPPED + logged
 *     readerModel: 'opus', verifierModel: 'opus', mergeModel: 'opus', // optional overrides
 *     readerAgentType: 'lean-reader'   // optional: 'Explore' only if a component's reader needs a shell
 *   } })
 *
 * G#77 CALLER DISCIPLINE (the primary guard — the backstop arg above is belt-and-suspenders):
 * build `components` from ACTIVE projects only. This workflow cannot read the filesystem, so it
 * cannot consult the catalog tooling-map itself — before you assemble `components`, grep
 * `~/.claude/catalog/_meta/project-tooling-map.md` for `Status:** discontinued` and exclude those
 * project paths. A 2026-07-09 hand-authored sweep that skipped this spent ~4.1M tokens partly
 * mining three discontinued repos and produced two candidates retired unbuilt (central G#77).
 *
 * Returns { survivors, killed, droppedAtMerge, critic, prior, failedReaders, readerNotes }.
 * Survivors are candidates the user then adjudicates BY HAND (apply / park / reject) -- the
 * fleet is an assist, never an auto-apply.
 *
 * Resume trick (proven 2026-07-02): if a run dies mid-fleet (quota, crash), completed agents'
 * structured outputs survive in the run's transcript dir (agent-*.jsonl). Extract them to JSON,
 * then author a short continuation workflow that EMBEDS that JSON as a `const DATA = ...` literal
 * and runs only the remaining stages verbatim (Workflow scripts cannot read files; embedding
 * beats `args` for >100KB payloads). Cost = the remaining phases only, and the continuation is
 * machine-portable even when the transcripts are not.
 */

export const meta = {
  name: 'upgrade-sweep',
  description: 'Prior-grounded upgrade sweep: anti-manufacture deep-readers + prior extractor -> dedup + completeness critic -> 3-lens refute-by-default verify',
  phases: [
    { title: 'Ground', detail: 'prior-assessment extractor + per-component deep-readers' },
    { title: 'Merge', detail: 'dedup grouping + completeness critic' },
    { title: 'Verify', detail: '3 refute-by-default lenses per candidate, chunked pool', model: 'opus' },
  ],
}

// args may arrive as a JSON string, not the object you passed -- parse defensively
// (a truthy string makes args.components silently undefined otherwise).
const A = typeof args === 'string' ? JSON.parse(args) : (args || {})
if (!Array.isArray(A.components) || A.components.length === 0) {
  throw new Error('upgrade-sweep: args.components is required — [{ key, files[], extra }, ...]')
}
// G#77 discontinued-project guard. A sweep must not mine a discontinued repo -- the workflow
// has NO filesystem access, so it can't read the tooling-map's Status field itself; the caller
// passes the excluded path prefixes via args.discontinuedPaths (grep the catalog tooling-map for
// 'Status:** discontinued' and pass those project paths). Fail LOUD: any dropped component is
// logged by name, never silently skipped. Machine-level kernels from a dead repo stay valid, but
// THIS sweep emits project-targeted candidates, so mining a dead repo is dead work.
const DISCONTINUED = (A.discontinuedPaths || []).map(function (p) {
  return String(p).replace(/\\/g, '/').toLowerCase().replace(/\/+$/, '')
})
function componentDiscontinuedUnder(c) {
  if (!DISCONTINUED.length) return null
  const files = (c.files || []).map(function (f) { return String(f).replace(/\\/g, '/').toLowerCase() })
  for (var i = 0; i < DISCONTINUED.length; i++) {
    var d = DISCONTINUED[i]
    if (files.some(function (f) { return f === d || f.indexOf(d + '/') === 0 })) return d
  }
  return null
}
const COMPONENTS = []
const DROPPED_DISCONTINUED = []
A.components.forEach(function (c) {
  var hit = componentDiscontinuedUnder(c)
  if (hit) DROPPED_DISCONTINUED.push(c.key + ' (under ' + hit + ')')
  else COMPONENTS.push(c)
})
if (DROPPED_DISCONTINUED.length) {
  log('DISCONTINUED-PROJECT GUARD (G#77): dropped ' + DROPPED_DISCONTINUED.length +
      ' component(s) under a discontinued path -- ' + DROPPED_DISCONTINUED.join('; ') +
      '. Pass only active-project components; a dead repo\'s machine-level kernels are still valid but this sweep files project-targeted work.')
}
if (COMPONENTS.length === 0) {
  throw new Error('upgrade-sweep: every supplied component is under a discontinued project (' +
    DROPPED_DISCONTINUED.join(', ') + ') -- nothing active to sweep. Build components from active ' +
    'projects only (grep the tooling-map for "Status:** discontinued" and exclude those paths).')
}
const READER_MODEL = A.readerModel || 'opus'     // explicit pin: agentType lenses never inherit the session model
const VERIFIER_MODEL = A.verifierModel || 'opus'
const MERGE_MODEL = A.mergeModel || 'opus'
const READER_TYPE = A.readerAgentType || 'lean-reader'  // whole-file reader; Explore reads excerpts
const PRIOR_DOCS = A.priorDocs || []
const KEEP_LIST = A.keepList || []
const CONTEXT = A.context ? '\nCONTEXT (trust these facts, do not re-derive): ' + A.context : ''
const TREE = A.tree ? 'FULL COMMITTED TREE under analysis:\n' + A.tree : ''
const HEALTH = A.healthNote ? ' ' + A.healthNote : ''

const GUARD = '\nREAD-ONLY CONSTRAINTS (hard): do not create, edit, or delete any file anywhere; no git add/commit/push/checkout/switch; no shell output redirection (> or >>) to ANY path, especially absolute C:/ or C:\\ paths (MSYS mangles them into litter files in the cwd). Shell is for read-only inspection only (cat, diff, ls, wc, git log, git diff). Your final output is machine-consumed structured data, not prose for a human.'

// Appended to every Explore prompt (critic + verify lenses): Explore is built to read excerpts.
const FULL_READ = '\nFULL READS (hard): read every file you judge or cite in full, to EOF -- continue from the reported offset whenever a read comes back truncated; never judge a file from a grep hit, an excerpt, or a head/tail slice. A verdict about a file you did not read in full is not a verdict -- name any such file in your evidence instead.'

const HONESTY ='\nANTI-MANUFACTURE LICENSE: a zero-candidate result is valid, respected, and often correct.' + HEALTH + ' Do NOT manufacture work to look useful. Every candidate MUST include verbatim quoted evidence (with file:line) that the gap exists in the CURRENT files. "Could be nicer" with no consumer-visible consequence is not a candidate. Style preferences are not candidates.'

const CANDIDATE_PROPS = {
  title: { type: 'string' },
  kind: { enum: ['bug-fix', 'doc-drift', 'sync-drift', 'enhancement', 'new-content'] },
  files: { type: 'array', items: { type: 'string' } },
  evidence: { type: 'string', description: 'verbatim quote(s) with file:line proving the gap exists NOW in the current tree — a candidate without checkable evidence is invalid' },
  rationale: { type: 'string' },
  effort: { enum: ['S', 'M', 'L'] },
  label: { enum: ['defect', 'solid-extension', 'speculative'] },
  consumer_value: { type: 'string', description: 'why a consumer of this component benefits' },
}

const READER_SCHEMA = {
  type: 'object', additionalProperties: false,
  required: ['component', 'files_read', 'candidates', 'notes'],
  properties: {
    component: { type: 'string' },
    files_read: { type: 'array', items: { type: 'string' }, description: 'every file you read fully, top to bottom' },
    candidates: { type: 'array', items: { type: 'object', additionalProperties: false, required: ['title', 'kind', 'files', 'evidence', 'rationale', 'effort', 'label', 'consumer_value'], properties: CANDIDATE_PROPS } },
    notes: { type: 'string', description: 'adjudications, zero-result reasoning, cross-cutting observations' },
  },
}

const PRIOR_SCHEMA = {
  type: 'object', additionalProperties: false,
  required: ['rejected', 'keep_list', 'open_items', 'notes'],
  properties: {
    rejected: { type: 'array', items: { type: 'object', additionalProperties: false, required: ['item', 'why', 'source'], properties: { item: { type: 'string' }, why: { type: 'string' }, source: { type: 'string' } } }, description: 'work already assessed as not-worth-building' },
    keep_list: { type: 'array', items: { type: 'string' }, description: 'load-bearing gates that must NOT be relaxed' },
    open_items: { type: 'array', items: { type: 'object', additionalProperties: false, required: ['item', 'status'], properties: { item: { type: 'string' }, status: { type: 'string' } } }, description: 'already-queued open work with its gating conditions' },
    notes: { type: 'string' },
  },
}

const MERGE_SCHEMA = {
  type: 'object', additionalProperties: false, required: ['groups', 'drops'],
  properties: {
    groups: { type: 'array', items: { type: 'array', items: { type: 'integer' } }, description: 'each inner array = indexes into the numbered candidate list that describe the SAME underlying change (singletons included). Every index you keep appears in exactly one group; put the best-evidenced candidate index FIRST in its group.' },
    drops: { type: 'array', items: { type: 'object', additionalProperties: false, required: ['idx', 'why'], properties: { idx: { type: 'integer' }, why: { type: 'string' } } }, description: 'indexes to discard entirely (evidence-free, incoherent, or pure style preference), with reason' },
  },
}

const CRITIC_SCHEMA = {
  type: 'object', additionalProperties: false, required: ['gaps', 'assessment'],
  properties: {
    gaps: { type: 'array', items: { type: 'object', additionalProperties: false, required: ['what', 'why'], properties: { what: { type: 'string' }, why: { type: 'string' } } }, description: 'coverage the sweep MISSED — empty array is a valid answer' },
    assessment: { type: 'string' },
  },
}

const VERDICT_SCHEMA = {
  type: 'object', additionalProperties: false, required: ['refuted', 'reason', 'evidence'],
  properties: {
    refuted: { type: 'boolean', description: 'THE QUESTION: does this upgrade CANDIDATE survive YOUR lens? true = the candidate FAILS your lens (gap not real / already assessed-rejected / not worth the cost). You are judging the CANDIDATE, never "is the target fine overall". If your written reason concludes the candidate is invalid, duplicative, or not worthwhile, refuted MUST be true. Default to refuted=true when uncertain.' },
    reason: { type: 'string' },
    evidence: { type: 'string', description: 'file:line quote or prior-doc citation grounding the verdict' },
  },
}

async function runAgent(prompt, opts, retries) {
  const max = retries === undefined ? 1 : retries
  for (let i = 0; i <= max; i++) {
    try {
      const r = await agent(prompt, opts)
      if (r) return r
    } catch (e) {
      log('agent ' + (opts.label || '?') + ' attempt ' + (i + 1) + ' failed')
    }
  }
  return null
}

function readerPrompt(c) {
  return 'You are one of ' + COMPONENTS.length + ' deep-readers analyzing a component set for potential upgrades. Your component: ' + c.key + '.' + CONTEXT + HONESTY + GUARD + '\n\nREAD FULLY (top to bottom; if the Read tool truncates, continue from the reported offset until EOF — a partial read invalidates your output) every assigned file:\n' + (c.files || []).map(function (f) { return '- ' + f }).join('\n') + '\n\nCOMPONENT-SPECIFIC INSTRUCTIONS: ' + (c.extra || '(none)') + '\n\nCross-check every factual claim your files make (paths, script section names, file counts, cross-references) against the actual tree. For anything a consumer would follow as instructions, ask: does it work on a machine that is NOT the maintainer\'s?\n\nReturn via structured output: component, files_read, candidates (possibly empty — see license), notes.'
}

const priorPrompt = 'You extract the "already assessed" prior for an upgrade sweep, so later verifiers can refute re-proposals of already-rejected work.' + GUARD + '\n\nRead FULLY:\n' + PRIOR_DOCS.map(function (d) { return '- ' + d }).join('\n') + '\n\nReturn: rejected (items assessed not-worth-building, with why + source), keep_list (load-bearing gates that must NOT be relaxed), open_items (already-queued open work with gating conditions), notes.'

phase('Ground')
log('Fanning out: ' + (PRIOR_DOCS.length ? '1 prior extractor + ' : 'no prior docs supplied; ') + COMPONENTS.length + ' component readers (reader model: ' + READER_MODEL + ')')
const groundJobs = []
if (PRIOR_DOCS.length) {
  groundJobs.push(function () { return runAgent(priorPrompt, { label: 'prior-assessments', phase: 'Ground', agentType: READER_TYPE, model: READER_MODEL, schema: PRIOR_SCHEMA }) })
} else {
  groundJobs.push(function () { return Promise.resolve(null) })
}
COMPONENTS.forEach(function (c) {
  groundJobs.push(function () { return runAgent(readerPrompt(c), { label: 'read:' + c.key, phase: 'Ground', agentType: READER_TYPE, model: READER_MODEL, schema: READER_SCHEMA }) })
})
const groundResults = await parallel(groundJobs)

let prior = groundResults[0]
if (!prior) {
  if (PRIOR_DOCS.length) log('WARNING: prior extraction failed after retry — prior-conflict lens will run thin')
  prior = { rejected: [], keep_list: KEEP_LIST, open_items: [], notes: PRIOR_DOCS.length ? 'extraction failed; keep_list seeded from args' : 'no prior docs supplied; keep_list seeded from args' }
}
const readers = groundResults.slice(1).filter(Boolean)
const failedReaders = COMPONENTS.filter(function (c, i) { return !groundResults[i + 1] }).map(function (c) { return c.key })
if (failedReaders.length) log('COVERAGE HOLE — readers failed after retry: ' + failedReaders.join(', '))

const flat = []
readers.forEach(function (r) {
  (r.candidates || []).forEach(function (c) { flat.push(Object.assign({}, c, { source: r.component })) })
})
log(flat.length + ' raw candidates from ' + readers.length + '/' + COMPONENTS.length + ' readers')

if (flat.length === 0) {
  return {
    survivors: [], killed: [], droppedAtMerge: [], critic: null, prior: prior,
    failedReaders: failedReaders,
    readerNotes: readers.map(function (r) { return { component: r.component, notes: r.notes } }),
    verdict: 'zero candidates surfaced — target assessed healthy by all readers',
  }
}

phase('Merge')
const numbered = flat.map(function (c, i) { return '[' + i + '] (from ' + c.source + ') ' + c.title + ' :: kind=' + c.kind + ' label=' + c.label + ' files=' + (c.files || []).join(',') + ' :: ' + c.rationale }).join('\n')
const mergePrompt = 'You are the dedup adjudicator for an upgrade sweep. Below is a numbered list of raw candidates from ' + readers.length + ' independent readers. Group indexes that describe the SAME underlying change (different wording of one fix = one group; singletons included, best-evidenced index first in each group). Drop (with reason) only candidates that are evidence-free, incoherent, or pure style preference. Do NOT invent new candidates; do NOT drop merely because you disagree — verifiers handle merit.' + GUARD + '\n\nCANDIDATES (' + flat.length + '):\n' + numbered
const criticPrompt = 'You are the completeness critic for an upgrade sweep.\n' + TREE + '\n\nREADER COVERAGE (files each reader reports fully reading):\n' + readers.map(function (r) { return r.component + ': ' + (r.files_read || []).join(', ') }).join('\n') + (failedReaders.length ? '\nREADERS THAT FAILED (their files may be uncovered): ' + failedReaders.join(', ') : '') + '\n\nRAW CANDIDATE TITLES:\n' + flat.map(function (c) { return '- ' + c.title }).join('\n') + '\n\nQuestion: what did the sweep MISS — a committed file no reader covered, an analysis angle not run (consumer onboarding, cross-component contract consistency, script correctness, sync parity), a claim left unverified? You may spot-check files to confirm a suspected gap is real.' + GUARD + '\nAn empty gaps array is a valid answer.'

const mergeResults = await parallel([
  function () { return runAgent(mergePrompt, { label: 'merge-dedup', phase: 'Merge', model: MERGE_MODEL, schema: MERGE_SCHEMA }) },
  function () { return runAgent(criticPrompt + FULL_READ, { label: 'completeness-critic', phase: 'Merge', agentType: 'Explore', model: READER_MODEL, schema: CRITIC_SCHEMA }) },
])
const grouping = mergeResults[0]
const critic = mergeResults[1]

const merged = []
const droppedAtMerge = []
if (grouping) {
  const used = new Set()
  const dropIdx = new Set()
  ;(grouping.drops || []).forEach(function (d) {
    if (Number.isInteger(d.idx) && d.idx >= 0 && d.idx < flat.length && !dropIdx.has(d.idx)) {
      dropIdx.add(d.idx)
      droppedAtMerge.push(Object.assign({}, flat[d.idx], { dropWhy: d.why }))
    }
  })
  ;(grouping.groups || []).forEach(function (g) {
    const idxs = (g || []).filter(function (i) { return Number.isInteger(i) && i >= 0 && i < flat.length && !used.has(i) && !dropIdx.has(i) })
    if (!idxs.length) return
    idxs.forEach(function (i) { used.add(i) })
    merged.push(Object.assign({}, flat[idxs[0]], { sources: idxs.map(function (i) { return flat[i].source }), dupes: idxs.length }))
  })
  flat.forEach(function (c, i) {
    if (!used.has(i) && !dropIdx.has(i)) merged.push(Object.assign({}, c, { sources: [c.source], dupes: 1 }))
  })
} else {
  log('merge agent failed — passing all candidates through undeduped')
  flat.forEach(function (c) { merged.push(Object.assign({}, c, { sources: [c.source], dupes: 1 })) })
}
merged.forEach(function (c, i) { c.id = i + 1 })
log(merged.length + ' merged candidates (' + droppedAtMerge.length + ' dropped at merge) -> verification (verifier model: ' + VERIFIER_MODEL + ')')

const LENSES = [
  { key: 'gap-live', build: function (c, p) { return 'Adversarial verifier, lens = GAP-STILL-LIVE. Question: does the gap this candidate claims actually exist RIGHT NOW in the files? Read the cited files at the cited locations yourself. Refute if: the quoted evidence does not appear or does not mean what the candidate says; the claimed drift is intentional (see context); the doc claim it calls wrong is actually correct; or the defect is unreachable in realistic use.' + CONTEXT + GUARD + '\n\nCANDIDATE:\n' + JSON.stringify(c, null, 1) } },
  { key: 'prior-conflict', build: function (c, p) { return 'Adversarial verifier, lens = PRIOR-CONFLICT. Question: does this candidate conflict with the user\'s prior assessments? Refute if it: re-proposes something already assessed-and-rejected; relaxes/violates a KEEP (load-bearing) gate; or substantially duplicates an already-queued open item (name which). Being merely RELATED to an open item is NOT refutation — only duplication or contradiction is.' +
    '\n\nGROUNDING (G#154): the PRIOR ASSESSMENTS below are a LOSSY extract of the real prior docs -- a "this does not duplicate any queued item / was not already rejected" judgment from the extract ALONE is an ungrounded NOVELTY claim (the extractor can drop or compress an item). Before you let this candidate SURVIVE on non-duplication/novelty, OPEN the real prior source and grep the candidate\'s behavioral CONCEPT there to confirm the item is genuinely absent. Prior source docs to open: ' + (PRIOR_DOCS.length ? PRIOR_DOCS.join(', ') : '(none supplied -- the extract is all there is; if you cannot ground a non-duplication, say so in evidence rather than assert novelty)') + '.' +
    '\n\nPRIOR ASSESSMENTS:\n' + JSON.stringify(p, null, 1) + GUARD + '\n\nCANDIDATE:\n' + JSON.stringify(c, null, 1) } },
  { key: 'worth-it', build: function (c, p) { return 'Adversarial verifier, lens = WORTH-IT. Question: does the consumer-visible benefit clearly beat the cost (edit + sync + maintenance)? Refute if the candidate is gold-plating, process ceremony, caveat-accretion, or a speculative enhancement without strong justification. Genuine defects and consumer-blocking doc errors SHOULD survive this lens.' + CONTEXT + GUARD + '\n\nCANDIDATE:\n' + JSON.stringify(c, null, 1) } },
]

async function voteOnce(L, c) {
  try {
    return await agent(L.build(c, prior) + FULL_READ, { label: 'verify:' + L.key + ':#' + c.id, phase: 'Verify', model: VERIFIER_MODEL, agentType: 'Explore', schema: VERDICT_SCHEMA })
  } catch (e) { return null }
}

async function verifyCandidate(c) {
  const votes = await parallel(LENSES.map(function (L) { return function () { return voteOnce(L, c) } }))
  for (let k = 0; k < LENSES.length; k++) {
    if (!votes[k]) votes[k] = await voteOnce(LENSES[k], c)
  }
  const tally = votes.map(function (v, k) { return { lens: LENSES[k].key, refuted: v ? v.refuted : null, reason: v ? v.reason : 'VERIFIER FAILED TWICE — coverage hole', evidence: v ? v.evidence : '' } })
  const nonRefuted = tally.filter(function (t) { return t.refuted === false }).length
  const holes = tally.filter(function (t) { return t.refuted === null }).length
  return { candidate: c, votes: tally, holes: holes, survives: nonRefuted >= 2 }
}

phase('Verify')
const results = []
for (let i = 0; i < merged.length; i += 4) {
  const chunk = merged.slice(i, i + 4)
  const res = await parallel(chunk.map(function (c) { return function () { return verifyCandidate(c) } }))
  res.filter(Boolean).forEach(function (r) { results.push(r) })
  log('verified ' + Math.min(i + 4, merged.length) + '/' + merged.length + ' candidates')
}

const survivors = results.filter(function (r) { return r.survives })
const killed = results.filter(function (r) { return !r.survives })
log('DONE: ' + survivors.length + ' survivors, ' + killed.length + ' refuted, ' + droppedAtMerge.length + ' dropped at merge')

return {
  survivors: survivors,
  killed: killed.map(function (r) { return { title: r.candidate.title, source: r.candidate.sources, killedBy: r.votes.filter(function (v) { return v.refuted === true }).map(function (v) { return v.lens + ': ' + v.reason }) } }),
  droppedAtMerge: droppedAtMerge.map(function (c) { return { title: c.title, why: c.dropWhy } }),
  critic: critic,
  prior: { rejectedCount: (prior.rejected || []).length, keep_list: prior.keep_list, open_items: prior.open_items },
  failedReaders: failedReaders,
  readerNotes: readers.map(function (r) { return { component: r.component, notes: r.notes } }),
}
