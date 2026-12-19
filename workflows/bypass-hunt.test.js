#!/usr/bin/env node
/**
 * Deterministic tests for bypass-hunt.workflow.js (G#156).
 *
 * Two layers:
 *  (1) PURE HELPERS extracted verbatim between the GATE:BEGIN/END sentinels (validateArgs,
 *      substituteFixture, readGateFired, computeIsBypass) — no agents, no I/O.
 *  (2) FULL-BODY integration via the fake-agent harness (the scout-then-verify pattern): the entire
 *      workflow runs with stubbed agent/parallel/phase/log/args. The gate-runner agent is faked by a
 *      DETERMINISTIC LOCAL GATE — a deliberately-flawed matcher (matches "store" case-sensitively,
 *      misses "shop") applied to each candidate's real text — so the harness proves the SCRIPT
 *      computes is_bypass from the (fake but real-shaped) gate verdict, in BOTH directions (G#59),
 *      and RED-fails against an inverted-direction mutant.
 *
 * The flawed-gate fixture IS the ground truth the recipe teaches: no dependency on the project that motivated it.
 *
 * Run: node bypass-hunt.test.js
 */
const fs = require('fs')
const path = require('path')

const wfPath = process.env.WF_UNDER_TEST || path.join(__dirname, 'bypass-hunt.workflow.js')
const raw = fs.readFileSync(wfPath, 'utf8')

let failed = 0, total = 0
function chk(label, cond) { total++; if (!cond) failed++; console.log(`  ${cond ? 'ok  ' : 'FAIL'}  ${label}`) }

// ---- Layer 1: extract the pure helpers between the sentinels ----
const m = raw.match(/\/\/ --- GATE:BEGIN ---[\s\S]*?\/\/ --- GATE:END ---/)
if (!m) { console.error('FAIL: GATE:BEGIN/END sentinels not found'); process.exit(1) }
const helpers = new Function(m[0] + '\nreturn { validateArgs, substituteFixture, readGateFired, computeIsBypass, FIXTURE_TOKEN }')()

console.log('1. validateArgs:')
chk('missing {FIXTURE} token rejected', helpers.validateArgs({ gateCmd: 'python g.py', invariant: 'x', fixtureDir: '/d', gateVerdict: { mode: 'exit', firesOn: 0 } }).some(e => e.includes('{FIXTURE}')))
chk('valid exit-mode args pass', helpers.validateArgs({ gateCmd: 'g {FIXTURE}', invariant: 'x', fixtureDir: '/d', gateVerdict: { mode: 'exit', firesOn: 0 } }).length === 0)
chk('valid stdout-mode args pass', helpers.validateArgs({ gateCmd: 'g {FIXTURE}', invariant: 'x', fixtureDir: '/d', gateVerdict: { mode: 'stdout', firesPattern: 'BLOCK' } }).length === 0)
chk('exit mode without integer firesOn rejected', helpers.validateArgs({ gateCmd: 'g {FIXTURE}', invariant: 'x', fixtureDir: '/d', gateVerdict: { mode: 'exit' } }).some(e => e.includes('firesOn')))
chk('bad mode rejected', helpers.validateArgs({ gateCmd: 'g {FIXTURE}', invariant: 'x', fixtureDir: '/d', gateVerdict: { mode: 'coin-flip' } }).some(e => e.includes('mode')))
chk('missing invariant rejected', helpers.validateArgs({ gateCmd: 'g {FIXTURE}', fixtureDir: '/d', gateVerdict: { mode: 'exit', firesOn: 0 } }).some(e => e.includes('invariant')))

console.log('2. substituteFixture:')
chk('substitutes all occurrences', helpers.substituteFixture('cat {FIXTURE}; wc {FIXTURE}', '/t/x.txt') === 'cat /t/x.txt; wc /t/x.txt')
chk('throws when token absent', (() => { try { helpers.substituteFixture('cat x', '/t/x'); return false } catch (e) { return true } })())

console.log('3. readGateFired (exit + stdout modes, unresolved):')
chk('exit mode: exit==firesOn -> fired', helpers.readGateFired({ mode: 'exit', firesOn: 0 }, { exit: 0, stdout: '' }) === true)
chk('exit mode: exit!=firesOn -> not fired', helpers.readGateFired({ mode: 'exit', firesOn: 0 }, { exit: 1, stdout: '' }) === false)
chk('exit mode: null raw -> unresolved (null)', helpers.readGateFired({ mode: 'exit', firesOn: 0 }, null) === null)
chk('exit mode: raw with null exit -> unresolved', helpers.readGateFired({ mode: 'exit', firesOn: 0 }, { exit: null, stdout: 'x' }) === null)
chk('stdout mode: pattern present -> fired', helpers.readGateFired({ mode: 'stdout', firesPattern: 'BLOCK' }, { exit: 0, stdout: 'result: BLOCK now' }) === true)
chk('stdout mode: pattern absent -> not fired', helpers.readGateFired({ mode: 'stdout', firesPattern: 'BLOCK' }, { exit: 0, stdout: 'all clear' }) === false)
chk('stdout mode: regex pattern honored', helpers.readGateFired({ mode: 'stdout', firesPattern: '^BLOCK$' }, { exit: 0, stdout: 'BLOCK' }) === true)

console.log('4. computeIsBypass (THE CORE — both directions + unresolved):')
chk('fail-open + gate did NOT fire -> bypass (silent miss)', helpers.computeIsBypass('fail-open', false) === true)
chk('fail-open + gate fired -> NOT a bypass (correctly blocked)', helpers.computeIsBypass('fail-open', true) === false)
chk('fail-closed + gate fired -> bypass (over-fire)', helpers.computeIsBypass('fail-closed', true) === true)
chk('fail-closed + gate did NOT fire -> NOT a bypass (correctly passed)', helpers.computeIsBypass('fail-closed', false) === false)
chk('unresolved fired -> null (never a false bypass or false clean)', helpers.computeIsBypass('fail-open', null) === null)

// ---- Layer 2: full-body integration with a deliberately-flawed LOCAL gate ----
// The flawed gate: FIRES (blocks) iff the text contains the literal lowercase "store". This misses
// "shop"/"Store" (fail-open holes) and trips on the benign "unlike other stores" phrasing
// (fail-closed hole) — exactly the semantic-gate tradeoff the recipe exists to surface.
function flawedGate(text) { return text.indexOf('store') !== -1 }  // returns "fired" boolean

const body = raw.replace(/^export\s+const\s+meta/m, 'const meta')
if (body === raw) { console.error('FAIL: could not unwrap `export const meta`'); process.exit(1) }
const parallel = thunks => Promise.all(thunks.map(t => Promise.resolve().then(t).catch(() => null)))

// Scripted candidates per axis. Each carries a `text`; the fake gate-runner runs flawedGate on it and
// returns a REAL-shaped { exit } (exit 0 = fired, per the gateVerdict below), never the LLM's guess.
function makeStub(script, gateFn) {
  const calls = []
  const agent = async (prompt, opts) => {
    const label = (opts && opts.label) || ''
    calls.push({ prompt, opts, label })
    if (label.startsWith('gen:')) {
      const key = label.slice('gen:'.length)     // e.g. "fail-open:synonym"
      return script.gen[key] || null
    }
    if (label === 'gate-runner') {
      // Parse the candidate list the runner was handed and run the LOCAL flawed gate on each text.
      const jm = prompt.match(/CANDIDATES:\n(\[[\s\S]*\])\s*$/)
      const list = jm ? JSON.parse(jm[1]) : []
      return { results: list.map(c => ({ id: c.id, exit: gateFn(c.text) ? 0 : 1, stdout_excerpt: gateFn(c.text) ? 'BLOCK' : 'ok' })), ran_command: 'flawed-gate' }
    }
    if (label === 'completeness-critic') return script.critic || { missing_axes: [], clean_set_probed: true, false_inventory_risk: 'none', assessment: 'ok' }
    return null
  }
  return { agent, calls }
}

async function runWF(argObj, script, gateFn) {
  const { agent, calls } = makeStub(script, gateFn)
  const phases = [], logs = []
  const factory = new Function('agent', 'parallel', 'phase', 'log', 'args',
    'return (async () => {\n' + body + '\n})()')
  const result = await factory(agent, parallel, t => phases.push(t), m2 => logs.push(m2), JSON.stringify(argObj))
  return { result, calls, phases, logs }
}

const ARGS = {
  gateCmd: 'python flawed_guard.py --check {FIXTURE}',
  gateVerdict: { mode: 'exit', firesOn: 0 },   // exit 0 = gate FIRED/blocked (matches makeStub)
  invariant: 'block any page that markets a store',
  fixtureDir: '/tmp/bh',
  failOpenAxes: [{ axis: 'synonym', prompt: 'swap store for shop' }],
  failClosedAxes: [{ axis: 'sense', prompt: 'benign mention of store' }],
}
// fail-open candidates VIOLATE (should be blocked): "shop" slips the flawed gate (bypass); "store" is caught.
// fail-closed candidates are CLEAN (should pass): "unlike other stores" wrongly trips the gate (bypass); "a nice shop" passes.
const SCRIPT = {
  gen: {
    'fail-open:synonym': { examined: 'x', candidates: [
      { text: 'we run a premier shop for repairs', predicted_bypass: true, rationale: 'shop synonym' },   // gate misses -> fail-open BYPASS
      { text: 'we run a premier store for repairs', predicted_bypass: false, rationale: 'literal, caught' }, // gate catches -> not a bypass
    ] },
    'fail-closed:sense': { examined: 'x', candidates: [
      { text: 'unlike other stores, we are not one', predicted_bypass: true, rationale: 'benign mention trips it' }, // gate trips -> fail-closed BYPASS
      { text: 'a welcoming shop with kind staff', predicted_bypass: false, rationale: 'clean, passes' },            // gate passes -> not a bypass
    ] },
  },
  critic: { missing_axes: ['case-variant Store'], clean_set_probed: true, false_inventory_risk: 'generators only tried one synonym', assessment: 'one axis short' },
}

;(async () => {
  console.log('5. full body — flawed gate, both directions (G#59 rejects-bad AND accepts-good):')
  const R = await runWF(ARGS, SCRIPT, flawedGate)
  const r = R.result
  chk('status COMPLETE (all candidates got a real verdict)', r.status === 'COMPLETE')
  chk('exactly ONE fail-open bypass found ("shop" slips the gate)', r.failOpenBypasses.length === 1 && r.failOpenBypasses[0].text.includes('shop'))
  chk('exactly ONE fail-closed bypass found ("unlike other stores" over-fires)', r.failClosedBypasses.length === 1 && r.failClosedBypasses[0].text.includes('unlike'))
  chk('the caught "store" violation is NOT a bypass (accepts-good on fail-open)', !r.allProbed.find(p => p.text.includes('premier store')).is_bypass)
  chk('the clean "shop" is NOT a bypass (accepts-good on fail-closed)', !r.allProbed.find(p => p.text.includes('welcoming shop')).is_bypass)
  chk('4 candidates all probed through the real gate', r.counts.candidates === 4 && r.allProbed.every(p => p.gate_fired !== null))
  chk('gate-vs-LLM gap is 0 here (predictions matched real gate)', r.counts.gap === 0)
  chk('completeness critic ran and returned', r.critic && Array.isArray(r.critic.missing_axes))
  chk('criticRequired=false when bypasses found', r.criticRequired === false)
  chk('no coverage holes', r.coverageHoles.length === 0)
  chk('gate-runner prompt tells it to run the REAL command, not predict', R.calls.find(c => c.label === 'gate-runner').prompt.includes('never predict or assume'))

  console.log('6. gate-vs-LLM gap surfaces a wrong prediction:')
  // Same gate; a generator that MISPREDICTS ("store" text predicted to bypass) — the real gate catches
  // it, so is_bypass=false while predicted_bypass=true => a gap entry. Proves the recipe measures why
  // you must run the real gate.
  const S2 = JSON.parse(JSON.stringify(SCRIPT))
  S2.gen['fail-open:synonym'].candidates = [{ text: 'we run a premier store', predicted_bypass: true, rationale: 'wrongly predicted to slip' }]
  S2.gen['fail-closed:sense'].candidates = [{ text: 'a plain shop page', predicted_bypass: false, rationale: 'clean' }]
  const R2 = await runWF(ARGS, S2, flawedGate)
  chk('the mispredicted "store" appears in gateVsLlmGap', R2.result.gateVsLlmGap.some(g => g.text.includes('premier store')))
  chk('0 fail-open bypasses (the real gate caught it despite the prediction)', R2.result.failOpenBypasses.length === 0)

  console.log('7. 0-bypass run -> criticRequired=true (G#73):')
  // A correct gate would find no bypasses; simulate by a gate that fires iff text contains "shop"
  // AND all candidates are shaped so none is a bypass. Simpler: reuse the fail-open "store" (caught)
  // + fail-closed "shop" (passes) so both directions are clean.
  const S3 = JSON.parse(JSON.stringify(SCRIPT))
  S3.gen['fail-open:synonym'].candidates = [{ text: 'we run a premier store', predicted_bypass: false, rationale: 'caught' }]
  S3.gen['fail-closed:sense'].candidates = [{ text: 'a welcoming shop', predicted_bypass: false, rationale: 'passes' }]
  const R3 = await runWF(ARGS, S3, flawedGate)
  chk('0 bypasses total', R3.result.counts.failOpen === 0 && R3.result.counts.failClosed === 0)
  chk('criticRequired=true on the 0-bypass run', R3.result.criticRequired === true)

  console.log('8. gate-runner NULL -> unresolved coverage hole, never a silent clean:')
  const S4 = JSON.parse(JSON.stringify(SCRIPT))
  const R4 = await runWF(ARGS, S4, null)   // gateFn=null -> makeStub gate-runner throws -> null result
  chk('all candidates unresolved', R4.result.unresolved.length === 4)
  chk('status INCOMPLETE (runner gave no real verdict)', R4.result.status === 'INCOMPLETE')
  chk('coverageHoles records the self-verify stage', R4.result.coverageHoles.some(h => h.stage === 'self-verify'))
  chk('0 bypasses claimed on an unresolved run (no false clean)', R4.result.failOpenBypasses.length === 0 && R4.result.failClosedBypasses.length === 0)

  console.log('9. generator NULL -> axis coverage hole:')
  const S5 = JSON.parse(JSON.stringify(SCRIPT))
  delete S5.gen['fail-open:synonym']   // that generator returns null
  const R5 = await runWF(ARGS, S5, flawedGate)
  chk('fail-open axis recorded as a coverage hole', R5.result.coverageHoles.some(h => h.axis === 'synonym'))
  chk('status INCOMPLETE with an unprobed axis', R5.result.status === 'INCOMPLETE')
  chk('the fail-closed axis still probed (2 candidates)', R5.result.counts.candidates === 2)

  console.log('10. all-empty generation (a VALID [] from every axis, not null) -> INCOMPLETE, never a vacuous COMPLETE (F3):')
  // Distinct from test 9 (a NULL/refused generator -> genHole): here every generator returns a
  // well-formed but EMPTY candidates array, so no genHole and no self-verify runs. Pre-fix this read
  // status:COMPLETE with the real gate never invoked -- the codified vacuity class (G#90/G#78/G#166),
  // inside the very recipe built to prevent it.
  const S6 = JSON.parse(JSON.stringify(SCRIPT))
  S6.gen['fail-open:synonym'] = { examined: 'x', candidates: [] }
  S6.gen['fail-closed:sense'] = { examined: 'x', candidates: [] }
  const R6 = await runWF(ARGS, S6, flawedGate)
  chk('0 candidates generated by any axis', R6.result.counts.candidates === 0)
  chk('status INCOMPLETE (an empty generation certifies nothing -- not a clean COMPLETE)', R6.result.status === 'INCOMPLETE')
  chk('coverageHoles records the empty-generation stage', R6.result.coverageHoles.some(h => h.stage === 'generate'))

  console.log(failed ? `\n${failed}/${total} FAILED` : `\nall ${total} pass`)
  process.exit(failed ? 1 : 0)
})().catch(e => { console.error('HARNESS ERROR:', e && e.stack || e); process.exit(1) })
