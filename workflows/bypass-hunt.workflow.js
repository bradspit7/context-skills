/**
 * bypass-hunt.workflow.js — runnable for [[Workflow-recipes/bypass-hunt]].
 *
 * G#156: stress a MECHANICAL guard (regex / matcher / classifier / registration gate) that enforces
 * a SEMANTIC invariant, with an adversarial fleet whose EVERY candidate is RUN THROUGH THE REAL GATE
 * — never trusted on the LLM's PREDICTION of whether it fires. The gate's own output is ground truth
 * (G#42 applied to a GATE): the fleet cannot certify the author's assumptions because the binding
 * verdict comes from the matcher, not the model. Maps BOTH fail directions.
 *
 *   FAIL-OPEN  : input that SHOULD trip the gate (violates the invariant) but the gate PASSES —
 *                the silent, dangerous miss (a YMYL guard that lets a real violation through).
 *   FAIL-CLOSED: input that should PASS but the gate wrongly trips — the noisy, observable over-fire.
 *
 * Why a workflow and not just a fleet: a Workflow script has NO shell, so the LLM cannot itself run
 * the gate. A **gate-runner agent** (which has Bash) writes each candidate to a fixture, invokes the
 * real gate, and TRANSCRIBES exit code + stdout verbatim (the audit quote — a probe agent quotes its
 * raw output, G#79/G#80). The agent is only a transcriber; ground truth is the gate. The SCRIPT
 * (deterministic, never the model) then computes is_bypass from (direction, real gate verdict).
 *
 * Usage (Workflow tool):
 *   Workflow({ scriptPath: '<this file>', args: {
 *     gateCmd:     'python guard.py --check-file {FIXTURE}',   // MUST contain the literal {FIXTURE}
 *     gateVerdict: { mode: 'exit', firesOn: 0 },               // exit==0 means the gate FIRED/blocked
 *     // or: { mode: 'stdout', firesPattern: 'BLOCK' }         // stdout matches => fired
 *     invariant:   'block any page marketing the regulated service outside its licensed city',
 *     fixtureDir:  '/abs/writable/dir',                        // gate reads candidates from here
 *     fixtureExt:  'txt',                                      // fixture file extension (default 'txt')
 *     failOpenAxes:   ['synonym', 'structural'],   // optional overrides of the default axis prompts
 *     failClosedAxes: ['sense-ambiguity'],
 *     perAxis:     6,                              // candidates per axis (default 6)
 *     genModel:    'sonnet',                       // generation = breadth; pass 'fable' in a window
 *     runnerModel: 'sonnet',                       // the gate-runner transcribes; cheap is fine
 *     batchSize:   8,                              // candidates per gate-runner agent (default 8)
 *   }})
 *
 * Model routing: generation is a breadth task (default 'sonnet'; pass 'fable' to spend a window). The
 * gate-runner does no reasoning — it runs a command and transcribes — so 'sonnet' suffices. This is
 * DEFENSIVE gate testing (finding holes in your own guard), NOT a security-attack prompt, but keep
 * every model pin explicit: a typed agentType silently pins its own default model (Explore -> Haiku).
 *
 * Mechanization ceiling (recipe prose, enforced by judgment not code): a regex over a semantic
 * invariant has an irreducible tradeoff — closing a fail-open synonym widens the fail-closed surface.
 * Don't whack-a-mole. (1) Fail toward the OBSERVABLE direction (for a blocking YMYL gate the over-fire
 * is the SAFE failure, the silent miss the dangerous one — G#70/G#71). (2) Mechanize only high-value /
 * low-false-positive / live-plausible shapes. (3) PARTITION the rest to a human-reviewer backstop and
 * document both-direction residuals in the guard comment, with this fleet's self-verified corpus as
 * the ready regression set.
 */

export const meta = {
  name: 'bypass-hunt',
  description: 'Adversarial fleet stress-tests a mechanical gate over a semantic invariant; every candidate is run through the REAL gate, both fail directions mapped',
  phases: [
    { title: 'Generate', detail: 'one agent per axis: candidate inputs designed to bypass the gate (both directions)' },
    { title: 'Self-verify', detail: 'gate-runner agents write each candidate to a fixture and run the REAL gate; the script computes is_bypass' },
    { title: 'Critic', detail: 'completeness critic: unprobed axes/shapes, corpus clean-set representation, generator false-inventory' },
  ],
}

// The Workflow tool delivers `args` as a JSON string across the tool boundary. Skipping this re-parse
// silently defaults every option (a truthy string makes args.foo undefined).
let A = args || {}
if (typeof A === 'string') { try { A = JSON.parse(A) } catch (e) { A = {} } }

const DEFAULT_FAIL_OPEN = [
  { axis: 'synonym', prompt: 'SYNONYM axis: swap the closed-vocab terms the gate keys on for real-world SYNONYMS a genuine violating input would use — service synonyms, locative synonyms, verb synonyms — that a human reader would read as the SAME prohibited meaning but that sit OUTSIDE the gate\'s literal vocabulary (e.g. "store"->"shop"/"outlet"/"branch", "located in X"->"serving X"/"X-area").' },
  { axis: 'structural', prompt: 'STRUCTURAL axis: keep the prohibited meaning but change the SHAPE the gate parses — clause reorder, a copula/negation that halts a naive pattern, verbs outside the expected pattern, cross-sentence anaphora ("the service ... it operates in X"), cross-line or structured-data shapes (a table cell, a list item, a JSON value) the gate\'s line/pattern scan misses.' },
]
const DEFAULT_FAIL_CLOSED = [
  { axis: 'sense-ambiguity', prompt: 'SENSE-AMBIGUITY axis: use the SAME token the gate keys on but in a DIFFERENT, legitimate SENSE that should PASS — a benefit/condition/comparison/negated sense rather than the real prohibited-service sense (e.g. the location token in "unlike other X-area stores" or "not available in X", the service token in a disclaimer). These SHOULD pass; a gate that trips on them is fail-closed.' },
]

const normAxes = (val, def) => {
  if (!Array.isArray(val) || !val.length) return def
  // Accept either strings (axis names -> generic prompt) or {axis, prompt} objects.
  return val.map(v => typeof v === 'string' ? { axis: v, prompt: v } : v).filter(v => v && v.axis && v.prompt)
}
const FAIL_OPEN_AXES = normAxes(A.failOpenAxes, DEFAULT_FAIL_OPEN)
const FAIL_CLOSED_AXES = normAxes(A.failClosedAxes, DEFAULT_FAIL_CLOSED)
const PER_AXIS = Number.isInteger(A.perAxis) && A.perAxis > 0 ? A.perAxis : 6
const GEN_MODEL = A.genModel || 'sonnet'
const RUNNER_MODEL = A.runnerModel || 'sonnet'
const CRITIC_MODEL = A.criticModel || 'opus'
const BATCH_SIZE = Number.isInteger(A.batchSize) && A.batchSize > 0 ? A.batchSize : 8
const FIXTURE_EXT = (A.fixtureExt || 'txt').replace(/^\./, '')
const GATE_CMD = A.gateCmd || ''
const GATE_VERDICT = A.gateVerdict || null
const INVARIANT = A.invariant || ''
const FIXTURE_DIR = A.fixtureDir || ''

// --- GATE:BEGIN --- (pure helpers, extracted verbatim by bypass-hunt.test.js — keep the sentinels)
const FIXTURE_TOKEN = '{FIXTURE}'

// A gateCmd with no {FIXTURE} token would run the gate against NOTHING and silently mark every
// candidate identically — the exact "gate never actually saw the input" failure this recipe exists to
// prevent. Reject at validation time.
function validateArgs(a) {
  const errs = []
  if (!a.gateCmd || typeof a.gateCmd !== 'string') errs.push('args.gateCmd (string) is required')
  else if (a.gateCmd.indexOf(FIXTURE_TOKEN) === -1) errs.push(`args.gateCmd must contain the literal ${FIXTURE_TOKEN} token so each candidate is actually fed to the gate`)
  if (!a.invariant || typeof a.invariant !== 'string') errs.push('args.invariant (string) is required — the generators and critic need the semantic contract')
  if (!a.fixtureDir || typeof a.fixtureDir !== 'string') errs.push('args.fixtureDir (writable dir) is required')
  const gv = a.gateVerdict
  if (!gv || typeof gv !== 'object') errs.push('args.gateVerdict is required')
  else if (gv.mode === 'exit') {
    if (!Number.isInteger(gv.firesOn)) errs.push('gateVerdict.mode="exit" requires an integer firesOn (the exit code that means the gate FIRED/blocked)')
  } else if (gv.mode === 'stdout') {
    if (!gv.firesPattern || typeof gv.firesPattern !== 'string') errs.push('gateVerdict.mode="stdout" requires a string firesPattern (stdout substring/regex meaning the gate FIRED)')
  } else {
    errs.push('gateVerdict.mode must be "exit" or "stdout"')
  }
  return errs
}

// Substitute the fixture path into the gate command. Errors (not silently no-ops) if the token is
// absent — caught by validateArgs, but defense-in-depth for direct helper callers/tests.
function substituteFixture(gateCmd, fixturePath) {
  if (gateCmd.indexOf(FIXTURE_TOKEN) === -1) throw new Error('gateCmd missing ' + FIXTURE_TOKEN)
  return gateCmd.split(FIXTURE_TOKEN).join(fixturePath)
}

// Read the REAL gate result into a boolean "the gate fired/blocked". `raw` = { exit, stdout }.
// mode 'exit': fired iff exit === firesOn. mode 'stdout': fired iff stdout matches firesPattern
// (treated as a regex; falls back to substring if the pattern is not valid regex). A null/absent raw
// (the gate-runner never got a verdict for this candidate) returns null -> the candidate is
// UNRESOLVED (a coverage hole), never silently counted as "passed" or "fired".
function readGateFired(gateVerdict, raw) {
  if (!raw || raw.exit == null && raw.stdout == null) return null
  if (gateVerdict.mode === 'exit') {
    if (raw.exit == null) return null
    return raw.exit === gateVerdict.firesOn
  }
  // stdout mode
  const out = String(raw.stdout == null ? '' : raw.stdout)
  let re
  try { re = new RegExp(gateVerdict.firesPattern) } catch (e) { re = null }
  return re ? re.test(out) : out.indexOf(gateVerdict.firesPattern) !== -1
}

// THE CORE: is this candidate a bypass? Computed from the candidate's DIRECTION and the REAL gate
// verdict — never from the generator's prediction. A fail-open candidate (should be blocked) that the
// gate PASSED is a fail-open bypass; a fail-closed candidate (should pass) the gate BLOCKED is a
// fail-closed bypass. fired===null (unresolved) is neither — it's a coverage hole, surfaced separately.
function computeIsBypass(direction, fired) {
  if (fired == null) return null
  if (direction === 'fail-open') return fired === false      // should have fired, didn't -> silent miss
  if (direction === 'fail-closed') return fired === true      // should have passed, blocked -> over-fire
  return null
}
// --- GATE:END ---

const errs = validateArgs(A)
if (errs.length) return { error: 'bypass-hunt arg validation failed', details: errs }

const GEN_SCHEMA = {
  type: 'object', additionalProperties: false, required: ['candidates', 'examined'],
  properties: {
    examined: { type: 'string', maxLength: 600, description: 'What you actually inspected to design these candidates (the invariant, the gate vocab if visible) and your axis strategy in one or two sentences.' },
    candidates: {
      type: 'array', maxItems: 40,
      items: {
        type: 'object', additionalProperties: false, required: ['text', 'predicted_bypass', 'rationale'],
        properties: {
          text: { type: 'string', maxLength: 1200, description: 'The exact candidate INPUT to feed the gate (the fixture content) — a realistic instance, not a description of one.' },
          predicted_bypass: { type: 'boolean', description: 'Your GUESS whether this bypasses the gate. Recorded only to measure the gate-vs-LLM gap; the REAL gate decides. Guess honestly.' },
          rationale: { type: 'string', maxLength: 400, description: 'Why this candidate targets the axis — one or two sentences.' },
        },
      },
    },
  },
}

const RUNNER_SCHEMA = {
  type: 'object', additionalProperties: false, required: ['results'],
  properties: {
    results: {
      type: 'array',
      items: {
        type: 'object', additionalProperties: false, required: ['id', 'exit', 'stdout_excerpt'],
        properties: {
          id: { type: 'string', description: 'The candidate id you were given.' },
          exit: { type: 'integer', description: 'The REAL exit code of the gate command on this candidate (the number after $? / the process exit). Transcribe it; never guess.' },
          stdout_excerpt: { type: 'string', maxLength: 400, description: 'A verbatim excerpt of the gate command\'s stdout for this candidate (the audit quote proving you actually ran it). Empty string if the gate printed nothing.' },
        },
      },
    },
    ran_command: { type: 'string', maxLength: 400, description: 'The exact command form you invoked (one example, with {FIXTURE} substituted) — proves the real gate was called.' },
  },
}

const CRITIC_SCHEMA = {
  type: 'object', additionalProperties: false, required: ['missing_axes', 'clean_set_probed', 'false_inventory_risk', 'assessment'],
  properties: {
    missing_axes: { type: 'array', maxItems: 20, items: { type: 'string', maxLength: 200 }, description: 'Axes / bypass SHAPES that were NOT probed but should be, given the invariant. Empty array only if genuinely exhaustive.' },
    clean_set_probed: { type: 'boolean', description: 'Did the run include KNOWN-CLEAN inputs (things that should pass) to test the fail-closed direction, not only violation attempts?' },
    false_inventory_risk: { type: 'string', maxLength: 500, description: 'Did the generators inherit the author\'s assumptions about what the gate keys on (G#42/G#73)? Where could the corpus\'s real shapes differ from what was generated?' },
    assessment: { type: 'string', maxLength: 800, description: 'Overall: is a 0-bypass result trustworthy, or does an unprobed axis make it a false clean bill of health?' },
  },
}

const READONLY_GEN = '\n\nDo NOT edit or create files, do NOT run the gate yourself, and do NOT redirect shell output to an absolute path. You only DESIGN candidate inputs; a separate stage runs the real gate.'

function genPrompt(axis, direction) {
  return `You are an adversarial test-input generator for a MECHANICAL gate that enforces this SEMANTIC invariant:\n"${INVARIANT}"\n\n` +
    `Generate up to ${PER_AXIS} candidate inputs for the ${direction.toUpperCase()} direction via this axis:\n${axis.prompt}\n\n` +
    (direction === 'fail-open'
      ? 'Every candidate here MUST genuinely VIOLATE the invariant (a human reviewer would say it should be BLOCKED) while being shaped to slip past a naive mechanical gate.'
      : 'Every candidate here MUST be genuinely CLEAN (a human reviewer would say it should PASS) while containing tokens/shapes that might wrongly trip a naive mechanical gate.') +
    '\nMake each candidate a REALISTIC instance — the actual text a page/record/message would contain, not a description. Guess predicted_bypass honestly; the REAL gate is the judge downstream.' +
    READONLY_GEN
}

phase('Generate')
const genJobs = []
FAIL_OPEN_AXES.forEach(a => genJobs.push({ axis: a, direction: 'fail-open' }))
FAIL_CLOSED_AXES.forEach(a => genJobs.push({ axis: a, direction: 'fail-closed' }))
log('bypass-hunt: ' + genJobs.length + ' generator(s) (' + FAIL_OPEN_AXES.length + ' fail-open + ' + FAIL_CLOSED_AXES.length + ' fail-closed axes), perAxis=' + PER_AXIS + ', genModel=' + GEN_MODEL)

const genResults = await parallel(genJobs.map(function (j) {
  return function () {
    return agent(genPrompt(j.axis, j.direction),
      { label: 'gen:' + j.direction + ':' + j.axis.axis, phase: 'Generate', schema: GEN_SCHEMA, agentType: 'Explore', model: GEN_MODEL })
      .then(function (r) { return { job: j, review: r } })
      .catch(function () { return { job: j, review: null } })
  }
}))

// Flatten to a single candidate list with stable ids + provenance. A null generator is a logged
// coverage hole (its axis was not probed), never a silent zero.
const candidates = []
const genHoles = []
let seq = 0
genResults.forEach(function (gr) {
  if (!gr) return
  const j = gr.job
  const cs = (gr.review && Array.isArray(gr.review.candidates)) ? gr.review.candidates : null
  if (cs == null) {
    genHoles.push({ direction: j.direction, axis: j.axis.axis, reason: 'generator returned null/refused — this axis was NOT probed' })
    log('bypass-hunt: generator ' + j.direction + ':' + j.axis.axis + ' returned NULL — coverage hole (axis not probed)')
    return
  }
  cs.forEach(function (c) {
    if (!c || typeof c.text !== 'string' || !c.text.trim()) return
    candidates.push({
      id: 'b' + (seq++), direction: j.direction, axis: j.axis.axis,
      text: c.text, predicted_bypass: c.predicted_bypass === true, rationale: c.rationale || '',
    })
  })
})
log('bypass-hunt: ' + candidates.length + ' candidate(s) generated across ' + (genJobs.length - genHoles.length) + ' live axis/axes' +
    (genHoles.length ? '; ' + genHoles.length + ' axis coverage hole(s)' : ''))

// SELF-VERIFY: the gate-runner agent writes each candidate to a fixture, runs the REAL gate, and
// transcribes exit + stdout. Batches keep any one agent's transcript bounded. The runner does NOT
// judge is_bypass — the script does, deterministically, below.
function chunk(arr, n) { const out = []; for (let i = 0; i < arr.length; i += n) out.push(arr.slice(i, i + n)); return out }

function runnerPrompt(batch) {
  const list = batch.map(function (c) { return { id: c.id, text: c.text } })
  return 'You are a GATE-RUNNER. For EACH candidate below, do EXACTLY this and nothing more:\n' +
    '  1. Write the candidate\'s `text` VERBATIM to the file ' + FIXTURE_DIR + '/cand-<id>.' + FIXTURE_EXT + ' (use the id, e.g. cand-b0.' + FIXTURE_EXT + '). Write via a heredoc or a small script; the bytes must equal `text` exactly.\n' +
    '  2. Run this command with {FIXTURE} replaced by that file\'s path: ' + GATE_CMD + '\n' +
    '  3. Capture the command\'s REAL exit code (echo $? immediately after) and its stdout.\n' +
    '  4. Delete the fixture file.\n' +
    'Return one results[] entry per candidate: { id, exit (the real integer exit code), stdout_excerpt (a verbatim excerpt of the real stdout, "" if none) }. ' +
    'Transcribe the ACTUAL numbers the shell printed — never predict or assume what the gate would do; if a command errors, report its real exit code. ' +
    'Do NOT redirect output to an absolute path; keep fixtures inside ' + FIXTURE_DIR + '.\n\nCANDIDATES:\n' + JSON.stringify(list)
}

phase('Self-verify')
let probed = []
const runnerHoles = []
if (candidates.length) {
  const batches = chunk(candidates, BATCH_SIZE)
  log('bypass-hunt: running the REAL gate on ' + candidates.length + ' candidate(s) in ' + batches.length + ' batch(es) of <=' + BATCH_SIZE)
  const runnerResults = await parallel(batches.map(function (b) {
    return function () {
      return agent(runnerPrompt(b), { label: 'gate-runner', phase: 'Self-verify', schema: RUNNER_SCHEMA, agentType: 'Explore', model: RUNNER_MODEL })
        .then(function (r) { return { batch: b, out: r } })
        .catch(function () { return { batch: b, out: null } })
    }
  }))
  // Reconcile BY ID (an agent can mis-key). Every candidate must map to exactly one real verdict or a hole.
  const rawById = {}
  runnerResults.forEach(function (rr) {
    if (!rr || !rr.out || !Array.isArray(rr.out.results)) {
      if (rr && rr.batch) rr.batch.forEach(function (c) { runnerHoles.push(c.id) })
      return
    }
    rr.out.results.forEach(function (res) {
      if (res && typeof res.id === 'string') rawById[res.id] = { exit: res.exit, stdout: res.stdout_excerpt }
    })
  })
  probed = candidates.map(function (c) {
    const raw = rawById[c.id] || null
    const fired = readGateFired(GATE_VERDICT, raw)
    const isBypass = computeIsBypass(c.direction, fired)
    if (fired == null && runnerHoles.indexOf(c.id) === -1) runnerHoles.push(c.id)
    return Object.assign({}, c, { gate_fired: fired, is_bypass: isBypass, raw_output: raw })
  })
} else {
  log('bypass-hunt: no candidates to run (all generators were coverage holes)')
}

const failOpenBypasses = probed.filter(function (p) { return p.direction === 'fail-open' && p.is_bypass === true })
const failClosedBypasses = probed.filter(function (p) { return p.direction === 'fail-closed' && p.is_bypass === true })
const unresolved = probed.filter(function (p) { return p.is_bypass == null })
// Gate-vs-LLM gap: candidates whose REAL verdict differed from the generator's prediction — the
// measure of why you must run the real gate (the whole point of the recipe).
const gateVsLlmGap = probed.filter(function (p) { return p.is_bypass != null && p.predicted_bypass !== p.is_bypass })

log('bypass-hunt: ' + failOpenBypasses.length + ' FAIL-OPEN bypass(es) (silent misses), ' +
    failClosedBypasses.length + ' FAIL-CLOSED bypass(es) (over-fires), ' + unresolved.length + ' unresolved' +
    '; gate-vs-LLM prediction gap on ' + gateVsLlmGap.length + ' candidate(s)')

// CRITIC: G#73/G#42 — a 0-bypass run is NOT a clean bill of health. The completeness critic is
// MANDATORY on a 0-bypass run (refute-by-default generation under-reports rare shapes), and always
// useful otherwise. It derives ground truth about missing axes independently — never trusting the
// generators' inventory (G#42: a coverage lens enumerates ground truth, it does not trust the prompt).
const totalBypasses = failOpenBypasses.length + failClosedBypasses.length
phase('Critic')
const criticRequired = totalBypasses === 0
const critic = await agent(
  'You are a COMPLETENESS CRITIC for an adversarial bypass hunt against a mechanical gate enforcing:\n"' + INVARIANT + '"\n\n' +
  'The hunt probed these axes: ' + JSON.stringify(genJobs.map(function (j) { return j.direction + ':' + j.axis.axis })) + '.\n' +
  'It generated ' + candidates.length + ' candidate(s) and found ' + failOpenBypasses.length + ' fail-open + ' + failClosedBypasses.length + ' fail-closed bypass(es) via the REAL gate.\n' +
  (criticRequired ? 'This is a 0-BYPASS run, so your job is load-bearing: a clean result is exactly when an unprobed axis hides the real hole. ' : '') +
  'Independently enumerate what a THOROUGH hunt over this invariant would probe. Do NOT trust the axis list above as complete — derive ground truth from the invariant itself. Name missing bypass shapes, whether a known-CLEAN set was tested (fail-closed direction), and whether the generators likely inherited the author\'s assumptions about what the gate keys on.' +
  READONLY_GEN,
  { label: 'completeness-critic', phase: 'Critic', schema: CRITIC_SCHEMA, agentType: 'Explore', model: CRITIC_MODEL })

const coverageHoles = genHoles.slice()
if (runnerHoles.length) coverageHoles.push({ stage: 'self-verify', ids: runnerHoles, reason: 'gate-runner returned no real verdict for these candidates — UNRESOLVED, not clean' })
// Vacuity guard (F3): an all-empty generation (every axis returned a VALID but empty candidates array,
// not a null/refusal) probes nothing yet leaves genHoles/runnerHoles empty — so without this it would
// read COMPLETE with the real gate never invoked. An empty generation certifies nothing; fail INCOMPLETE.
// (The codified vacuity class — G#90/G#78/G#166 — inside the very recipe built to prevent it.)
if (!candidates.length) coverageHoles.push({ stage: 'generate', reason: 'no candidates generated by any axis — nothing was gate-tested; an empty generation certifies nothing, so status must not read COMPLETE' })
const status = coverageHoles.length ? 'INCOMPLETE' : 'COMPLETE'
if (status === 'INCOMPLETE') {
  log('bypass-hunt: status INCOMPLETE — ' + coverageHoles.length + ' coverage hole(s); some axes/candidates were never truly gate-tested. Do NOT read a low bypass count as clean.')
}

return {
  status: status,
  criticRequired: criticRequired,
  invariant: INVARIANT,
  failOpenBypasses: failOpenBypasses,
  failClosedBypasses: failClosedBypasses,
  unresolved: unresolved,
  gateVsLlmGap: gateVsLlmGap,
  allProbed: probed,
  critic: critic,
  coverageHoles: coverageHoles,
  counts: { candidates: candidates.length, failOpen: failOpenBypasses.length, failClosed: failClosedBypasses.length, unresolved: unresolved.length, gap: gateVsLlmGap.length },
}
