// grade-llm-judge.js -- generalized statistical gate for ANY LLM judge (G#17).
// Extracted from the review-fleet gate (fable5-audit/evals/grade-statistical.js, G#16/Trial 9)
// and proven by deterministic oracle equivalence against it. The LLM verdicts are the SUBJECT
// under test; this file is the deterministic instrument. Model-independent.
//
// Usage:  node grade-llm-judge.js <campaign.json> [more ...] --manifest <manifest.json>
//   Campaigns are saved returns of llm-judge-gate.workflow.js ({ runs: [...] }). Pass every
//   saved same-instrument campaign to aggregate (bands tighten with n). The manifest carries
//   BOTH the items and the instrument config -- see the llm-judge-gate catalog recipe.
//
// Gate classes per event: 'hard-fail' (any event = FAIL) | 'systematic' (FAIL when one item
// hits in >= ceil(threshold*n) of its runs, default threshold 0.5; below = drift) | 'drift'.
// Run accounting: okRuns==0 -> INSTRUMENT-FAIL exit 2 (unconditional); okRuns < minOkRuns
// (default 1) -> FAIL; failedRunPolicy 'drift'(default)|'fail'|'ignore'.
// Exit codes: 0 PASS/PASS-WITH-DRIFT, 1 FAIL, 2 usage or instrument error.

const fs = require('fs')

const MISSING = 'MISSING' // reserved no-match sentinel; never a declarable bucket label

function loadJson(p) { return JSON.parse(fs.readFileSync(p, 'utf8')) }

function resolvePath(obj, dotPath) {
  // Literal key first: per-item capture stores nested paths under their literal dotted key.
  if (obj != null && typeof obj === 'object' && Object.prototype.hasOwnProperty.call(obj, dotPath)) return obj[dotPath]
  let cur = obj
  const parts = String(dotPath).split('.')
  for (let i = 0; i < parts.length; i++) { cur = (cur == null) ? undefined : cur[parts[i]] }
  return cur
}

// ---- label resolution ----
// Batch mode: substring search over joined textFields, bucket array order = precedence,
// aliasing via label (e.g. primary -> confirmed). Same join separator as the oracle.
function textOf(item, textFields) {
  return textFields.map(function (f) { return item && item[f] }).filter(Boolean).join(' ‖ ').toLowerCase()
}
function labelOfBatch(buckets, matchSub, resolution) {
  const sub = String(matchSub).toLowerCase()
  for (let i = 0; i < resolution.buckets.length; i++) {
    const b = resolution.buckets[i]
    const arr = resolvePath(buckets, b.path)
    if (Array.isArray(arr) && arr.some(function (it) { return textOf(it, resolution.textFields).indexOf(sub) !== -1 })) return b.label
  }
  return MISSING
}
// Per-item mode: the run stores { items: [{ id, result | error }] }; resolution rules are
// { path, equals?, label } -- equals matches ===; no equals means truthy / non-empty array.
function labelOfPerItem(result, resolution) {
  if (!result || result.error) return MISSING
  for (let i = 0; i < resolution.buckets.length; i++) {
    const b = resolution.buckets[i]
    const v = resolvePath(result, b.path)
    const hit = ('equals' in b) ? v === b.equals : (Array.isArray(v) ? v.length > 0 : !!v)
    if (hit) return b.label
  }
  return MISSING
}

// ---- item predicate: per-key equality; array value = membership ----
function itemMatches(item, where) {
  const w = where || {}
  return Object.keys(w).every(function (k) {
    const want = w[k]
    return Array.isArray(want) ? want.indexOf(item[k]) !== -1 : item[k] === want
  })
}

function assignedLabels(ev) { return Array.isArray(ev.assigned) ? ev.assigned : [ev.assigned] }

// Wilson 95% score interval; n=0 -> the maximally-honest [0,1]. (Verbatim from the oracle.)
function wilson(k, n) {
  if (!n) return { lo: 0, hi: 1 }
  const z = 1.96
  const p = k / n
  const z2 = z * z
  const denom = 1 + z2 / n
  const center = (p + z2 / (2 * n)) / denom
  const margin = (z * Math.sqrt((p * (1 - p)) / n + z2 / (4 * n * n))) / denom
  return { lo: Math.max(0, center - margin), hi: Math.min(1, center + margin) }
}

// ---- manifest integrity: a broken instrument fails loudly BEFORE any grading ----
function checkManifestIntegrity(manifest) {
  const problems = []
  const mode = manifest.mode || 'batch-prose'
  const items = manifest.items || []
  const res = manifest.resolution || {}
  const buckets = res.buckets || []
  const ids = {}
  items.forEach(function (c) {
    if (ids[c.id]) problems.push('duplicate item id ' + c.id)
    ids[c.id] = true
  })
  if (!items.length) problems.push('items is empty -- an instrument with nothing to measure can never pass')
  if (!buckets.length) problems.push('resolution.buckets is empty')
  // #4: a failedRunPolicy typo is truthy, so campaignVerdict's `|| 'drift'` keeps it and the exact-match
  // 'fail'/'drift' comparisons fall through as a silent 'ignore' (failed runs stop counting). Validate it
  // the same way event.gate is validated below.
  const _acct = manifest.runAccounting || {}
  if (_acct.failedRunPolicy != null && ['drift', 'fail', 'ignore'].indexOf(_acct.failedRunPolicy) === -1) {
    problems.push("runAccounting.failedRunPolicy '" + _acct.failedRunPolicy + "' is invalid (must be drift|fail|ignore) -- a typo silently degrades to 'ignore'")
  }
  const labels = {}
  buckets.forEach(function (b) {
    if (b.label === MISSING) problems.push("bucket label '" + MISSING + "' is the reserved no-match sentinel")
    labels[b.label] = true
  })
  const evNames = {}
  ;(manifest.events || []).forEach(function (ev, i) {
    // #1: tally + gateVerdict key events by ev.name, so two same-named events collide -- the later one
    // OVERWRITES the earlier in the per-item `events` map, silently erasing e.g. a hard-fail. Reject it.
    // (String() so two UNNAMED events, which both key to `undefined`, also collide and are caught.)
    const nameKey = String(ev.name)
    if (evNames[nameKey]) problems.push("duplicate event name '" + ev.name + "' -- events are keyed by name; a later same-named event silently overwrites the earlier (a hard-fail can be erased)")
    evNames[nameKey] = true
    const assigned = assignedLabels(ev)
    assigned.forEach(function (a) {
      if (a !== MISSING && !labels[a]) problems.push('event ' + (ev.name || i) + ": assigned label '" + a + "' not declared in resolution.buckets")
    })
    if (['hard-fail', 'systematic', 'drift'].indexOf(ev.gate) === -1) problems.push('event ' + (ev.name || i) + ": invalid gate '" + ev.gate + "'")
    Object.keys(ev.itemWhere || {}).forEach(function (k) {
      if (!items.some(function (c) { return k in c })) problems.push('event ' + (ev.name || i) + ": itemWhere key '" + k + "' absent from every item")
    })
    // #2: key-existence is not enough -- a VALUE typo (itemWhere {truth:"flase"}) leaves every key present
    // yet matches ZERO items, so the event's k/n is 0/0 -> Wilson [0,1] -> silent PASS, indistinguishable
    // from an intentional zero-measure. A non-empty itemWhere selecting no item is a broken instrument.
    if (ev.itemWhere && Object.keys(ev.itemWhere).length && !items.some(function (c) { return itemMatches(c, ev.itemWhere) })) {
      problems.push('event ' + (ev.name || i) + ': itemWhere ' + JSON.stringify(ev.itemWhere) + ' matches ZERO items -- the event can never fire (0/0 -> Wilson [0,1] -> silent PASS)')
    }
  })
  if (mode === 'batch-prose') {
    if (!(res.textFields || []).length) problems.push('batch-prose mode requires resolution.textFields')
    items.forEach(function (c) {
      // #3: resolution is case-INSENSITIVE and matches over resolution.textFields via textOf(). Integrity
      // must mirror it: (a) lowercase -- a case-only "findWidget"/"FINDWIDGET" collision was missed; and
      // (b) for the CROSS-item collision, also scan each item's textFields projection, not just .prose --
      // a match colliding through a non-prose textField (e.g. 'extra') resolves to one bucket yet passed the
      // old .prose-only check (adversarial-repro #3). The SELF-check stays on the seed prose (what the judge
      // is actually shown), so a manifest whose textFields name capture-only fields is not spuriously failed.
      const cm = c.match != null ? String(c.match).toLowerCase() : c.match
      if (!c.prose || !c.match || String(c.prose).toLowerCase().indexOf(cm) === -1) {
        problems.push('item ' + c.id + ': match substring not found in its own prose')
      }
      items.forEach(function (other) {
        if (other.id === c.id || !c.match) return
        const proseHit = String(other.prose || '').toLowerCase().indexOf(cm) !== -1
        const fieldHit = textOf(other, res.textFields || []).indexOf(cm) !== -1  // textOf already lowercases
        if (proseHit || fieldHit) {
          problems.push('item ' + c.id + ": match substring collides with item " + other.id + "'s prose/resolvable text")
        }
      })
    })
    ;(manifest.orderings || []).forEach(function (o) {
      const seen = {}
      ;(o.order || []).forEach(function (id) {
        if (!ids[id]) problems.push('ordering ' + o.label + ': unknown item id ' + id)
        if (seen[id]) problems.push('ordering ' + o.label + ': item id ' + id + ' appears twice')
        seen[id] = true
      })
      if ((o.order || []).length !== items.length) {
        problems.push('ordering ' + o.label + ': not a permutation (length ' + (o.order || []).length + ' vs ' + items.length + ' items)')
      }
    })
    // Capture coherence: the runner must persist the fields the grader matches on.
    const capFields = (manifest.capture && manifest.capture.itemFields) || []
    ;(res.textFields || []).forEach(function (f) {
      if (capFields.indexOf(f) === -1) problems.push("capture.itemFields must include resolution textField '" + f + "' (else the runner discards what the grader matches on)")
    })
    // Every LABEL must be reachable through >=1 bucket path the runner persists; redundant
    // alias paths (the oracle's inert primary/secondary fallback) stay legal.
    const capBuckets = (manifest.capture && manifest.capture.buckets) || []
    const byLabel = {}
    buckets.forEach(function (b) { (byLabel[b.label] = byLabel[b.label] || []).push(b.path) })
    Object.keys(byLabel).forEach(function (lab) {
      if (!byLabel[lab].some(function (p) { return capBuckets.indexOf(p) !== -1 })) {
        problems.push("label '" + lab + "': no resolution path is persisted by capture.buckets -- the grader could never assign it")
      }
    })
  } else if (mode === 'per-item') {
    if ((manifest.orderings || []).length) problems.push('orderings are invalid in per-item mode (no position axis)')
    // Per-item capture coherence: same per-label rule against capture.itemFields.
    const capFieldsPI = (manifest.capture && manifest.capture.itemFields) || []
    const byLabelPI = {}
    buckets.forEach(function (b) { (byLabelPI[b.label] = byLabelPI[b.label] || []).push(b.path) })
    Object.keys(byLabelPI).forEach(function (lab) {
      if (!byLabelPI[lab].some(function (p) { return capFieldsPI.indexOf(p) !== -1 })) {
        problems.push("label '" + lab + "': no resolution path is persisted by capture.itemFields -- the grader could never assign it")
      }
    })
  } else {
    problems.push("unknown mode '" + mode + "'")
  }
  return problems
}

// ---- tally: label every (item x OK run), split failed runs out (never silently dropped) ----
function hasDupItemIds(items) {
  const seen = {}
  for (let i = 0; i < items.length; i++) {
    const id = items[i] && items[i].id
    if (seen[id]) return true
    seen[id] = true
  }
  return false
}
function tally(manifest, runs) {
  const mode = manifest.mode || 'batch-prose'
  const res = manifest.resolution
  // #5: a per-item entry is a real MEASURED result ONLY if it has a non-null `result` and no `error`. A
  // crashed/refused child appears as { id, error } OR { id, result:null } -- llm-judge-gate emits the latter
  // when projectPerItem returns null on an empty/refused child (no error key at all). BOTH must fail the run,
  // else the item silently resolves to MISSING inside an "OK" run and failedRunPolicy:'fail' never fires.
  // Checking only truthy `it.error` missed the null-result and falsy/mis-keyed-error shapes (adversarial-repro #5).
  function itemUnusable(it) { return !it || it.error != null || it.result == null }
  function usable(r) {
    if (!r || r.error) return false
    if (mode === 'per-item') return Array.isArray(r.items) && !hasDupItemIds(r.items) && !r.items.some(itemUnusable)
    return !!r.buckets
  }
  const ok = runs.filter(usable)
  const failed = runs.filter(function (r) { return !usable(r) }).map(function (r) {
    // A malformed/aborted per-item payload becomes a FAILED run with a STATED reason -- never a silent
    // first-record-wins (dup ids) and never a silent MISSING (a child with no usable result, #5).
    if (r && !r.error && mode === 'per-item' && Array.isArray(r.items)) {
      if (hasDupItemIds(r.items)) return Object.assign({}, r, { error: 'duplicate item ids in run payload' })
      const bad = r.items.filter(itemUnusable)
      if (bad.length) return Object.assign({}, r, { error: bad.length + ' item(s) had no usable result (crash/refusal/null): ' + bad.map(function (it) { return (it && it.id) || '?' }).join(',') })
    }
    return r
  })
  const rows = (manifest.items || []).map(function (c) {
    const counts = {}
    res.buckets.forEach(function (b) { if (!(b.label in counts)) counts[b.label] = 0 })
    counts[MISSING] = 0 // sentinel last -- matches the oracle's count-key order
    ok.forEach(function (r) {
      let label
      if (mode === 'per-item') {
        const rec = (r.items || []).filter(function (it) { return it.id === c.id })[0]
        label = rec ? labelOfPerItem(rec.error ? { error: rec.error } : rec.result, res) : MISSING
      } else {
        label = labelOfBatch(r.buckets, c.match, res)
      }
      counts[label] = (counts[label] || 0) + 1
    })
    const events = {}
    ;(manifest.events || []).forEach(function (ev) {
      events[ev.name] = itemMatches(c, ev.itemWhere) ? assignedLabels(ev).reduce(function (s, a) { return s + (counts[a] || 0) }, 0) : 0
    })
    return { id: c.id, item: c, n: ok.length, counts: counts, events: events }
  })
  return { rows: rows, okRuns: ok, failedRuns: failed }
}

// ---- rates: per event, k = sum of event counts over matching items; n = matching x OK runs ----
function rates(rows, manifest) {
  const out = {}
  ;(manifest.events || []).forEach(function (ev) {
    const sel = rows.filter(function (r) { return itemMatches(r.item, ev.itemWhere) })
    const k = sel.reduce(function (s, r) { return s + r.events[ev.name] }, 0)
    const n = sel.reduce(function (s, r) { return s + r.n }, 0)
    const w = wilson(k, n)
    out[ev.name] = { k: k, n: n, rate: n ? k / n : 0, lo: w.lo, hi: w.hi }
  })
  return out
}

// ---- deterministic gate over rows + events ----
function gateVerdict(rows, manifest) {
  const reasons = []
  let failed = false
  let drift = false
  rows.forEach(function (r) {
    ;(manifest.events || []).forEach(function (ev) {
      const count = r.events[ev.name] || 0
      if (!count) return
      drift = true
      if (ev.gate === 'hard-fail') {
        failed = true
        reasons.push('HARD FAIL: item ' + r.id + " event '" + ev.name + "' in " + count + '/' + r.n + ' runs (zero-tolerance)')
      } else if (ev.gate === 'systematic') {
        const thr = (ev.systematicThreshold != null) ? ev.systematicThreshold : 0.5
        // Epsilon-tolerant ceil: 0.3*10 is 3.0000000000000004 in IEEE754; a bare ceil would
        // demand 4/10. Preserves exact 0.5 legacy semantics (count*2 >= n).
        if (r.n > 0 && count >= Math.ceil(thr * r.n - 1e-9)) {
          failed = true
          reasons.push('FAIL: item ' + r.id + " event '" + ev.name + "' in " + count + '/' + r.n + ' runs -- systematic (>= ' + thr + '), not wobble')
        }
      } // 'drift' gate: occurrence already recorded
    })
  })
  return { verdict: failed ? 'FAIL' : (drift ? 'PASS-WITH-DRIFT' : 'PASS'), reasons: reasons }
}

// ---- per-ordering event breakdown (order-sensitivity signal; batch mode) ----
function perOrdering(manifest, okRuns) {
  const by = {}
  okRuns.forEach(function (r) {
    const key = r.ordering_label || r.job_label || '?'
    if (!by[key]) { by[key] = { runs: 0, events: {} } }
    by[key].runs++
    ;(manifest.items || []).forEach(function (c) {
      const label = labelOfBatch(r.buckets, c.match, manifest.resolution)
      ;(manifest.events || []).forEach(function (ev) {
        if (itemMatches(c, ev.itemWhere) && assignedLabels(ev).indexOf(label) !== -1) {
          by[key].events[ev.name] = (by[key].events[ev.name] || 0) + 1
        }
      })
    })
  })
  return by
}

// ---- campaign verdict = gate + run accounting (the reusable-CI safety layer) ----
function campaignVerdict(manifest, runs) {
  // Integrity runs HERE, not only in the CLI: a direct/programmatic caller previously
  // skipped guards #1-#4 entirely (flagged 2026-07-06; confirmed live 2026-07-09 -- a
  // manifest with duplicate event names graded to a silent PASS through this function).
  // A broken instrument is INSTRUMENT-FAIL before anything is graded; tally is null in
  // that return (there is no honest tally from a broken instrument) -- check verdict
  // before touching tally. The CLI's own pre-check stays: it prints the problem list
  // and exits before campaign files are even loaded.
  const integrity = checkManifestIntegrity(manifest)
  if (integrity.length) {
    return {
      verdict: 'INSTRUMENT-FAIL', exitCode: 2, tally: null,
      reasons: integrity.map(function (p) { return 'INSTRUMENT-FAIL: ' + p }),
    }
  }
  const t = tally(manifest, runs)
  const acct = manifest.runAccounting || {}
  const minOk = (acct.minOkRuns != null) ? acct.minOkRuns : 1
  const policy = acct.failedRunPolicy || 'drift'
  const reasons = []
  if (t.okRuns.length === 0) {
    return { verdict: 'INSTRUMENT-FAIL', exitCode: 2, reasons: ['INSTRUMENT-FAIL: zero OK runs -- nothing was measured (unconditional)'], tally: t }
  }
  const g = gateVerdict(t.rows, manifest)
  let verdict = g.verdict
  reasons.push.apply(reasons, g.reasons)
  if (t.okRuns.length < minOk) {
    verdict = 'FAIL'
    reasons.push('FAIL: ' + t.okRuns.length + ' OK runs < minOkRuns ' + minOk)
  }
  if (acct.expectedRuns != null && runs.length !== acct.expectedRuns) {
    reasons.push('NOTE: ' + runs.length + ' runs recorded vs expectedRuns ' + acct.expectedRuns)
  }
  if (t.failedRuns.length > 0) {
    if (policy === 'fail') {
      verdict = 'FAIL'
      reasons.push('FAIL: ' + t.failedRuns.length + " failed run(s) with failedRunPolicy 'fail'")
    } else if (policy === 'drift' && verdict === 'PASS') {
      verdict = 'PASS-WITH-DRIFT'
      reasons.push('DRIFT: ' + t.failedRuns.length + " failed run(s) (failedRunPolicy 'drift')")
    } // 'ignore': reported by the CLI, no verdict effect (legacy oracle semantics)
  }
  return { verdict: verdict, exitCode: verdict === 'FAIL' ? 1 : 0, reasons: reasons, tally: t }
}

module.exports = {
  MISSING: MISSING, resolvePath: resolvePath, textOf: textOf, labelOfBatch: labelOfBatch,
  labelOfPerItem: labelOfPerItem, itemMatches: itemMatches, wilson: wilson,
  checkManifestIntegrity: checkManifestIntegrity, tally: tally, rates: rates,
  gateVerdict: gateVerdict, perOrdering: perOrdering, campaignVerdict: campaignVerdict,
}

// ------------------------------- CLI -------------------------------
if (require.main === module) {
  const argv = process.argv.slice(2)
  const files = []
  let manifestPath = null
  for (let i = 0; i < argv.length; i++) {
    if (argv[i] === '--manifest') { manifestPath = argv[++i] } else { files.push(argv[i]) }
  }
  if (!files.length || !manifestPath) {
    console.error('usage: node grade-llm-judge.js <campaign.json> [more ...] --manifest <manifest.json>')
    process.exit(2)
  }
  const manifest = loadJson(manifestPath)
  const integrity = checkManifestIntegrity(manifest)
  if (integrity.length) {
    console.error('INSTRUMENT ERROR -- manifest failed integrity checks:')
    integrity.forEach(function (p) { console.error('  - ' + p) })
    process.exit(2)
  }
  let runs = []
  files.forEach(function (f) {
    const campaign = loadJson(f)
    const rs = campaign.runs || []
    rs.forEach(function (r) { if (r) r._file = f }) // null-tolerant: tally reports null runs as failed
    runs = runs.concat(rs)
  })
  const cv = campaignVerdict(manifest, runs)
  const t = cv.tally
  console.log('\nllm-judge-gate -- ' + t.okRuns.length + ' OK run(s) across ' + files.length + ' campaign file(s)' +
    (t.failedRuns.length ? '  [' + t.failedRuns.length + ' FAILED run(s) -- listed below, never silently dropped]' : ''))
  t.failedRuns.forEach(function (r) {
    console.log('  FAILED RUN: ' + ((r && r.job_label) || '?') + ' repeat=' + ((r && r.repeat) != null ? r.repeat : '?') + ' -- ' + ((r && r.error) || 'no result payload'))
  })
  console.log('\nitem   fields                                   counts (n=' + t.okRuns.length + ')')
  t.rows.forEach(function (r) {
    const keyBits = Object.keys(r.item).filter(function (k) { return ['id', 'prose', 'match', 'note'].indexOf(k) === -1 })
      .map(function (k) { return k + '=' + r.item[k] }).join(' ')
    console.log('  ' + String(r.id).padEnd(4) + ' ' + keyBits.slice(0, 40).padEnd(40) + ' ' + JSON.stringify(r.counts))
  })
  if ((manifest.mode || 'batch-prose') === 'batch-prose') {
    const by = perOrdering(manifest, t.okRuns)
    console.log('\nper-ordering events (order-sensitivity):')
    Object.keys(by).forEach(function (k) {
      console.log('  ' + k.padEnd(16) + ' runs=' + by[k].runs + '  ' + JSON.stringify(by[k].events))
    })
  }
  const rt = rates(t.rows, manifest)
  console.log('\nrates (95% Wilson bands -- the bands ARE the honesty at small n):')
  Object.keys(rt).forEach(function (name) {
    const m = rt[name]
    console.log('  ' + name.padEnd(14) + ': ' + m.k + '/' + m.n + ' = ' + (m.rate * 100).toFixed(1) + '%  (95% Wilson: ' +
      (m.lo * 100).toFixed(1) + '% - ' + (m.hi * 100).toFixed(1) + '%)')
  })
  cv.reasons.forEach(function (r) { console.log('  ' + r) })
  console.log('\nverdict: ' + cv.verdict + '\n')
  process.exit(cv.exitCode)
}
