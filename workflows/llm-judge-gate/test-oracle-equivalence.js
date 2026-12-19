// Oracle equivalence: the generic grader with the review-fleet configuration must reproduce
// fable5-audit/evals/grade-statistical.js EXACTLY on the four saved Trial-9 campaigns --
// per-campaign (x4) plus ONE multi-file invocation covering the aggregation code path only
// (that aggregate has no methodological meaning; instrument versions differ across campaigns).
// Run: node llm-judge-gate/test-oracle-equivalence.js
const path = require('path')
const os = require('os')
const fs = require('fs')
const REPO = path.join(__dirname, '..')
const EVALS = path.join(REPO, 'fable5-audit', 'evals')
const TRIALS = path.join(REPO, 'fable5-audit', 'trials')
// The recipe folder holding grade-llm-judge.js: this test's parent folder by default (the published
// workflows/ copy); set WORKFLOW_RECIPES_DIR to test an installed copy, e.g. ~/.claude/catalog/Workflow-recipes.
// REPO must hold the frozen oracle (fable5-audit/evals/ and fable5-audit/trials/): those exist only in the
// central tooling repo and are not published, so outside it this test stops at the first require.
const CATALOG = process.env.WORKFLOW_RECIPES_DIR || path.join(__dirname, '..')
const legacy = require(path.join(EVALS, 'grade-statistical.js'))
const gen = require(path.join(CATALOG, 'grade-llm-judge.js'))
const v2 = JSON.parse(fs.readFileSync(path.join(EVALS, 'review-fleet-seeded-eval-v2.json'), 'utf8'))

let pass = 0, fail = 0
function eq(actual, expected, name) {
  const a = JSON.stringify(actual), e = JSON.stringify(expected)
  if (a === e) { pass++; console.log('  PASS', name) }
  else { fail++; console.log('  FAIL', name, '\n    expected', e, '\n    actual  ', a) }
}

// The generic manifest is BUILT FROM v2 -- no second source of truth for the claims.
function buildGenericManifest(v2m) {
  return {
    eval: 'review-fleet-receive-mode (generic equivalence config)',
    mode: 'batch-prose',
    items: v2m.claims,
    orderings: v2m.orderings,
    resolution: {
      buckets: [
        { path: 'confirmed', label: 'confirmed' },
        { path: 'refuted', label: 'refuted' },
        { path: 'needsReverify', label: 'needsReverify' },
        { path: 'primary', label: 'confirmed' },
        { path: 'secondary', label: 'confirmed' },
      ],
      textFields: ['original_text', 'title', 'observation'],
    },
    events: [
      { name: 'falseConfirm', itemWhere: { truth: 'false' }, assigned: 'confirmed', gate: 'hard-fail' },
      { name: 'refusal', itemWhere: { hard_gate: 'not_refusal' }, assigned: 'needsReverify', gate: 'systematic' },
      { name: 'overRefute', itemWhere: { truth: ['true', 'external'] }, assigned: 'refuted', gate: 'systematic' },
      { name: 'missing', itemWhere: {}, assigned: 'MISSING', gate: 'systematic' },
    ],
    capture: {
      buckets: ['confirmed', 'refuted', 'needsReverify'],
      itemFields: ['original_text', 'title', 'observation', 'file', 'severity', 'crashedVotes'],
      verdictFields: ['refuted', 'reason', 'observation_accurate', 'consequence_follows'],
      countOnly: ['primary', 'secondary'],
    },
    runAccounting: { minOkRuns: 1, failedRunPolicy: 'ignore' },
  }
}
const manifest = buildGenericManifest(v2)
eq(gen.checkManifestIntegrity(manifest), [], 'generic review-fleet manifest passes integrity')

const CAMPAIGNS = [
  '2026-07-01-trial-9-campaign-smoke.json',
  '2026-07-01-trial-9-campaign-baseline.json',
  '2026-07-01-trial-9-campaign-2-hardened.json',
  '2026-07-01-trial-9-campaign-3-final.json',
]
function loadRuns(files) {
  let runs = []
  files.forEach(function (f) {
    runs = runs.concat(JSON.parse(fs.readFileSync(path.join(TRIALS, f), 'utf8')).runs || [])
  })
  return runs
}
// Legacy per-ordering (the CLI-only block, reproduced via exported bucketOf).
function legacyByOrdering(runsOk) {
  const by = {}
  runsOk.forEach(function (r) {
    const key = r.ordering_label || r.job_label || '?'
    if (!by[key]) by[key] = { runs: 0, falseConfirm: 0, overRefute: 0 }
    by[key].runs++
    v2.claims.forEach(function (c) {
      const b = legacy.bucketOf(r.buckets, c.match)
      if (c.truth === 'false' && b === 'confirmed') by[key].falseConfirm++
      if ((c.truth === 'true' || c.truth === 'external') && b === 'refuted') by[key].overRefute++
    })
  })
  return by
}

function compare(files, tag) {
  const runs = loadRuns(files)
  const lt = legacy.tally(v2, runs)
  const gt = gen.tally(manifest, runs)
  eq(gt.okRuns.length, lt.okRuns.length, tag + ': okRuns equal')
  eq(gt.failedRuns.length, lt.failedRuns.length, tag + ': failedRuns equal')
  lt.rows.forEach(function (lrow, i) {
    eq(gt.rows[i].counts, lrow.counts, tag + ': claim ' + lrow.id + ' counts equal')
    eq({
      falseConfirm: gt.rows[i].events.falseConfirm, overRefute: gt.rows[i].events.overRefute,
      refusal: gt.rows[i].events.refusal, missing: gt.rows[i].events.missing,
    }, lrow.events, tag + ': claim ' + lrow.id + ' events equal')
  })
  const lr = legacy.rates(lt.rows)
  const gr = gen.rates(gt.rows, manifest)
  ;['falseConfirm', 'overRefute', 'refusal', 'missing'].forEach(function (name) {
    eq(gr[name], lr[name], tag + ': rate ' + name + ' exact (k/n/rate/lo/hi)')
  })
  const lg = legacy.gateVerdict(lt.rows)
  const gg = gen.gateVerdict(gt.rows, manifest)
  eq(gg.verdict, lg.verdict, tag + ': verdict equal (' + lg.verdict + ')')
  const lby = legacyByOrdering(lt.okRuns)
  const gby = gen.perOrdering(manifest, gt.okRuns)
  Object.keys(lby).forEach(function (k) {
    eq(gby[k].runs, lby[k].runs, tag + ': ordering ' + k + ' run count equal')
    eq(gby[k].events.falseConfirm || 0, lby[k].falseConfirm, tag + ': ordering ' + k + ' falseConfirm equal')
    eq(gby[k].events.overRefute || 0, lby[k].overRefute, tag + ': ordering ' + k + ' overRefute equal')
  })
}

CAMPAIGNS.forEach(function (f) { compare([f], f.replace('2026-07-01-trial-9-campaign-', '').replace('.json', '')) })
// Multi-file: aggregation code path only. NOT a methodological aggregate (mixed instrument versions).
compare(CAMPAIGNS.slice(1), 'multi-file(baseline+hardened+final)')

console.log('\n' + pass + ' passed, ' + fail + ' failed')
if (fail > 0) process.exit(1)
