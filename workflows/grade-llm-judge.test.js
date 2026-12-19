#!/usr/bin/env node
// Direct-call regression for grade-llm-judge.js's exported surface.
//
// Pins the 2026-07-09 fix: campaignVerdict() must run checkManifestIntegrity() itself.
// Before the fix only the CLI invoked integrity, so a programmatic caller with a broken
// manifest (duplicate event names, zero-match itemWhere, ...) skipped guards #1-#4 and
// could grade a malformed instrument to a silent PASS (flagged 2026-07-06, T8).
'use strict'
const path = require('path')
const g = require(path.join(__dirname, 'grade-llm-judge.js'))

let failed = 0, total = 0
function chk(label, cond) {
  total++
  if (!cond) failed++
  console.log(`  ${cond ? 'ok  ' : 'FAIL'}  ${label}`)
}

const validManifest = {
  mode: 'per-item',
  items: [{ id: 'i1', truth: 'bug' }],
  resolution: { buckets: [{ path: 'verdict', equals: 'confirmed', label: 'confirmed' }] },
  capture: { itemFields: ['verdict'] },
  events: [{ name: 'missed', gate: 'hard-fail', assigned: 'MISSING', itemWhere: { truth: 'bug' } }],
}
const goodRun = { items: [{ id: 'i1', result: { verdict: 'confirmed' } }] }

// A manifest that is guard-#1 broken (duplicate event names: the later silently
// overwrites the earlier in tally's per-item events map -- a hard-fail can be erased).
const brokenManifest = JSON.parse(JSON.stringify(validManifest))
brokenManifest.events = [
  { name: 'missed', gate: 'hard-fail', assigned: 'MISSING', itemWhere: { truth: 'bug' } },
  { name: 'missed', gate: 'drift', assigned: 'confirmed' },
]

// 1. Sanity: the broken manifest IS integrity-broken.
const probs = g.checkManifestIntegrity(brokenManifest)
chk('checkManifestIntegrity flags the duplicate event name',
  probs.some(p => p.indexOf('duplicate event name') !== -1))

// 2. THE regression: a direct campaignVerdict call on the broken manifest must be
//    INSTRUMENT-FAIL exit 2 -- pre-fix it graded straight through to PASS.
const cvBroken = g.campaignVerdict(brokenManifest, [goodRun])
chk('campaignVerdict(broken) is INSTRUMENT-FAIL', cvBroken.verdict === 'INSTRUMENT-FAIL')
chk('campaignVerdict(broken) exitCode 2', cvBroken.exitCode === 2)
chk('campaignVerdict(broken) reasons carry the integrity problem',
  (cvBroken.reasons || []).some(r => r.indexOf('duplicate event name') !== -1))
chk('campaignVerdict(broken) produced no tally (nothing was graded)', cvBroken.tally === null)

// 3. The good path is unchanged: valid manifest + clean run grades to PASS.
const cvGood = g.campaignVerdict(validManifest, [goodRun])
chk('campaignVerdict(valid) verdict PASS', cvGood.verdict === 'PASS')
chk('campaignVerdict(valid) exitCode 0', cvGood.exitCode === 0)
chk('campaignVerdict(valid) tally present', !!cvGood.tally && cvGood.tally.okRuns.length === 1)

// 4. Zero-runs INSTRUMENT-FAIL (pre-existing behavior) still fires on a VALID manifest.
const cvEmpty = g.campaignVerdict(validManifest, [])
chk('campaignVerdict(valid, no runs) INSTRUMENT-FAIL preserved',
  cvEmpty.verdict === 'INSTRUMENT-FAIL' && (cvEmpty.reasons || []).some(r => r.indexOf('zero OK runs') !== -1))

// 5. A hard-fail event still fails a graded campaign (gate semantics untouched).
const missRun = { items: [{ id: 'i1', result: { verdict: 'refuted-nonsense' } }] }
const cvMiss = g.campaignVerdict(validManifest, [missRun])
chk('hard-fail event still FAILs a valid campaign', cvMiss.verdict === 'FAIL' && cvMiss.exitCode === 1)

console.log(failed ? `\n${failed}/${total} FAILED` : `\nall ${total} pass`)
process.exit(failed ? 1 : 0)
