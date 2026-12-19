#!/usr/bin/env node
/**
 * Integration harness for scout-then-verify.workflow.js.
 *
 * The unit test (scout-then-verify.test.js) extracts and executes only the gate block. This one
 * executes the ENTIRE workflow body with stubbed Workflow globals (agent / parallel / phase / log /
 * args), recording every agent invocation — so it can pin the things the gate test cannot reach:
 * prompt assembly + candidate preservation (P1a), benefit ordering, scout re-dispatch, verifier
 * accounting, cap:0, model routing, and the citation-only -> needsReverify diversion.
 *
 * Mechanism: read the runnable's real bytes, strip `export ` off `export const meta`, wrap the body
 * in an async IIFE, and run it via new Function with the globals injected — the same shape the
 * Workflow sandbox provides (top-level `return`, top-level `await`, injected globals).
 */
const fs = require('fs')
const path = require('path')

const wfPath = path.join(__dirname, 'scout-then-verify.workflow.js')
const raw = fs.readFileSync(wfPath, 'utf8')
const body = raw.replace(/^export\s+const\s+meta/m, 'const meta')
if (body === raw) { console.error('FAIL: could not find `export const meta` to unwrap'); process.exit(1) }

// parallel() never rejects: a thrown thunk resolves to null, index-aligned. Mirror that contract.
const parallel = thunks => Promise.all(thunks.map(t => Promise.resolve().then(t).catch(() => null)))

// Scripted fake agent. script[key] = { scout, verify }; scout may be an array to vary across the
// re-dispatch retry (call 1 = [0], call 2 = [1]). A missing/undefined response models a dead agent (null).
function makeStub(script) {
  const calls = []
  const counts = {}
  const agent = async (prompt, opts) => {
    const label = (opts && opts.label) || ''
    calls.push({ prompt, opts, label })
    const colon = label.indexOf(':')
    const role = label.slice(0, colon)
    const key = label.slice(colon + 1)
    const entry = script[key] || {}
    counts[label] = (counts[label] || 0) + 1
    if (role === 'scout') {
      const seq = entry.scout
      if (Array.isArray(seq)) return seq[Math.min(counts[label] - 1, seq.length - 1)] ?? null
      return seq === undefined ? null : seq
    }
    if (role === 'verify') return entry.verify === undefined ? null : entry.verify
    return null
  }
  return { agent, calls }
}

async function runWF(argObj, script) {
  const { agent, calls } = makeStub(script)
  const phases = [], logs = []
  const factory = new Function('agent', 'parallel', 'phase', 'log', 'args',
    'return (async () => {\n' + body + '\n})()')
  const result = await factory(agent, parallel, t => phases.push(t), m => logs.push(m), JSON.stringify(argObj))
  return { result, calls, phases, logs }
}

let failed = 0, total = 0
function chk(label, cond) { total++; if (!cond) failed++; console.log(`  ${cond ? 'ok  ' : 'FAIL'}  ${label}`) }
const verifyCalls = calls => calls.filter(c => c.label.startsWith('verify:'))
const scoutCalls = calls => calls.filter(c => c.label.startsWith('scout:'))

;(async () => {
  const s = (key, verdict, benefit, evidence) => ({ key, verdict, benefit, evidence, confidence: 'high' })
  // Substantive by construction: the verify-side vacuity gate rejects an empty verdict, and a
  // one-token stub is indistinguishable from the premium tier returning nothing. These
  // scenarios test plumbing (accounting, ordering, routing), so their verdicts must clear the
  // gate on substance rather than by the gate being loosened for them.
  const v = (key, survives) => ({
    key, survives,
    final_verdict: survives ? 'real: the cited line does what the candidate claims'
                            : 'refuted: the cited line is already guarded upstream',
    reasoning: 'Re-derived from the scout evidence and attempted the strongest refutation.',
  })

  // ---- Scenario A: candidate preservation + ordering + routing + citation-only diversion ----
  console.log('A. main path:')
  const A = await runWF(
    { scoutTask: 'st', verifyTask: 'vt', candidates: [
      { key: 'low1', claim: 'LOW-CLAIM-TOKEN' },
      { key: 'high1', claim: 'HIGH-CLAIM-TOKEN' },
      { key: 'cite', claim: 'CITE-CLAIM-TOKEN' },
    ] },
    {
      low1: { scout: s('low1', 'confirmed', 'low', 'a.js:1 substantive excerpt here'), verify: v('low1', false) },
      high1: { scout: s('high1', 'confirmed', 'high', 'b.js:2 another real excerpt'), verify: v('high1', true) },
      cite: { scout: s('cite', 'confirmed', 'high', 'c.js:3') },   // citation-only: no excerpt
    })
  chk('scouts routed to sonnet + Explore', scoutCalls(A.calls).every(c => c.opts.model === 'sonnet' && c.opts.agentType === 'Explore'))
  chk('verifiers routed to the default opus', verifyCalls(A.calls).every(c => c.opts.model === 'opus'))
  chk('benefit ordering: high before low in the verify queue',
    JSON.stringify(verifyCalls(A.calls).map(c => c.label)) === JSON.stringify(['verify:high1', 'verify:low1']))
  const highPrompt = verifyCalls(A.calls).find(c => c.label === 'verify:high1').prompt
  chk('P1a: verifier payload carries the ORIGINAL candidate claim', highPrompt.includes('HIGH-CLAIM-TOKEN'))
  chk('P1a: verifier payload also carries the scout evidence', highPrompt.includes('b.js:2 another real excerpt'))
  chk('citation-only finding diverted to needsReverify', JSON.stringify(A.result.needsReverify) === JSON.stringify(['cite']))
  chk('citation-only finding never reached a binding verifier', !A.calls.some(c => c.label === 'verify:cite'))
  chk('only the surviving finding is a survivor', JSON.stringify(A.result.survivors.map(x => x.scout.key)) === JSON.stringify(['high1']))
  chk('both bindable findings were adjudicated — survived + refuted (accounting)', (A.result.adjudicated || []).length === 2)
  // G#137: `adjudicated` = a binding verdict was produced (survived OR refuted); it is NOT the clean set.
  // low1 was REFUTED (survives=false), so it belongs in adjudicated but must never appear as a survivor.
  chk('G#137: the refuted finding (low1) is adjudicated but NOT a survivor',
    (A.result.adjudicated || []).some(r => r.scout.key === 'low1') && !A.result.survivors.some(r => r.scout.key === 'low1'))
  // G#137 regression guard: the old `verified` name read as "confirmed/clean" while holding refuted items.
  // A consumer keying on `.verified` misread a flagged finding as clean — the name must be gone, not aliased.
  chk('G#137: no legacy `verified` field remains on the result', !('verified' in A.result))

  // ---- Scenario B: scout re-dispatch recovers a round-1 null ----
  console.log('B. re-dispatch:')
  const B = await runWF(
    { scoutTask: 'st', verifyTask: 'vt', candidates: [{ key: 'flap', claim: 'FLAP' }] },
    { flap: { scout: [null, s('flap', 'confirmed', 'high', 'f.js:1 real excerpt')], verify: v('flap', true) } })
  chk('scout re-dispatched exactly once (2 calls)', B.calls.filter(c => c.label === 'scout:flap').length === 2)
  chk('recovered scout logged in reconciliation', B.result.reconciliation.scout_redispatched.recovered.indexOf('flap') !== -1)
  chk('recovered scout produces a survivor', JSON.stringify(B.result.survivors.map(x => x.scout.key)) === JSON.stringify(['flap']))
  chk('no unrecovered holes', B.result.reconciliation.unrecovered_holes.length === 0)

  // ---- Scenario C: cap:0 triage-only dry run ----
  console.log('C. cap:0 dry run:')
  const C = await runWF(
    { scoutTask: 'st', verifyTask: 'vt', cap: 0, candidates: [{ key: 'k', claim: 'K' }] },
    { k: { scout: s('k', 'confirmed', 'high', 'k.js:1 real excerpt'), verify: v('k', true) } })
  chk('cap:0 dispatches zero verifiers', verifyCalls(C.calls).length === 0)
  chk('cap:0 still counts the confirmed scout', C.result.confirmed_count === 1)
  chk('cap:0 yields no survivors', C.result.survivors.length === 0)
  chk('cap:0 logs the triage-only skip', C.logs.some(l => l.includes('triage-only')))

  // ---- Scenario D: fable routing on the verifier ----
  console.log('D. fable routing:')
  const D = await runWF(
    { scoutTask: 'st', verifyTask: 'vt', verifyModel: 'fable', candidates: [{ key: 'k', claim: 'K' }] },
    { k: { scout: s('k', 'confirmed', 'high', 'k.js:1 real excerpt'), verify: v('k', true) } })
  chk('verifyModel:fable routes verifiers to fable', verifyCalls(D.calls).every(c => c.opts.model === 'fable'))
  chk('scouts stay on sonnet regardless of verify model', scoutCalls(D.calls).every(c => c.opts.model === 'sonnet'))

  // ---- Scenario E: cap:-1 rejected up front, nothing dispatched ----
  console.log('E. cap:-1 guard:')
  const E = await runWF({ scoutTask: 'st', verifyTask: 'vt', cap: -1, candidates: [{ key: 'k', claim: 'K' }] }, {})
  chk('cap:-1 returns an error object', !!(E.result && E.result.error))
  chk('cap:-1 dispatches no agents at all', E.calls.length === 0)

  // ---- Scenario F: reader verifier lets citation-only findings be judged ----
  console.log('F. reader verifier:')
  const F = await runWF(
    { scoutTask: 'st', verifyTask: 'vt', verifyAgentType: 'Explore', candidates: [{ key: 'cite', claim: 'C' }] },
    { cite: { scout: s('cite', 'confirmed', 'high', 'c.js:3'), verify: v('cite', true) } })
  chk('reader mode: nothing diverted to needsReverify', F.result.needsReverify.length === 0)
  chk('reader mode: citation-only finding IS verified', F.calls.some(c => c.label === 'verify:cite'))
  chk('reader mode: verifier carries the Explore agentType', F.calls.find(c => c.label === 'verify:cite').opts.agentType === 'Explore')

  // ---- Scenario G: a DEAD premium verifier is unresolved, not silently absent ----
  // Before this, a null verifier landed only in `reconciliation.verify_dropped` -- a field the
  // deep-audit SKILL's summarize step never told anyone to read -- so the candidate simply
  // vanished from every surface a consumer was pointed at.
  console.log('G. dead verifier:')
  const G = await runWF(
    { scoutTask: 'st', verifyTask: 'vt', candidates: [{ key: 'dead', claim: 'D' }] },
    { dead: { scout: s('dead', 'confirmed', 'high', 'd.js:9 real excerpt here'), verify: undefined } })
  chk('dead verifier: key lands in verify_unresolved.dropped',
      G.result.verify_unresolved.dropped.indexOf('dead') !== -1)
  chk('dead verifier: run reports INCOMPLETE', G.result.status === 'INCOMPLETE')
  chk('dead verifier: NOT merged into needsReverify (three causes, three remedies)',
      G.result.needsReverify.indexOf('dead') === -1)
  chk('dead verifier: produces no survivor', G.result.survivors.length === 0)

  // ---- Scenario H: a schema-valid but EMPTY survives:true is not a survivor ----
  // VERIFY_SCHEMA constrains only `type`, never minLength, so the premium tier could return
  // nothing and be believed. The gate is verify-side and separate from the scout's: both
  // isVacuous and hasExcerpt key on `evidence`, which VERIFY_SCHEMA has no field for.
  console.log('H. vacuous verdict:')
  const H = await runWF(
    { scoutTask: 'st', verifyTask: 'vt', candidates: [{ key: 'hollow', claim: 'H' }] },
    { hollow: { scout: s('hollow', 'confirmed', 'high', 'h.js:2 real excerpt here'),
                verify: { key: 'hollow', survives: true, final_verdict: '', reasoning: '' } } })
  chk('vacuous verdict: NOT a survivor', H.result.survivors.length === 0)
  chk('vacuous verdict: key lands in verify_unresolved.vacuous',
      H.result.verify_unresolved.vacuous.indexOf('hollow') !== -1)
  chk('vacuous verdict: run reports INCOMPLETE', H.result.status === 'INCOMPLETE')

  // accepts-good for `status`, and the G#422 blast-radius case: the field takes effect on EVERY
  // run, including the majority where nothing failed and the cap:0 sizing run that is DESIGNED to
  // adjudicate nothing. A naive "nothing adjudicated => INCOMPLETE" would mark the recommended
  // sizing step incomplete on every use and train callers to ignore the field.
  chk('healthy run reports COMPLETE despite a by-design nonempty needsReverify/overflow',
      A.result.status === 'COMPLETE')
  chk('cap:0 triage-only dry run is COMPLETE, not INCOMPLETE', C.result.status === 'COMPLETE')

  console.log(failed ? `\n${failed}/${total} FAILED` : `\nall ${total} pass`)
  process.exit(failed ? 1 : 0)
})().catch(e => { console.error('HARNESS ERROR:', e && e.stack || e); process.exit(1) })
