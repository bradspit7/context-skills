#!/usr/bin/env node
/**
 * Pins the scout-then-verify vacuity gate + accounting BOTH directions — rejects-bad AND
 * accepts-good — by executing the block extracted from scout-then-verify.workflow.js's real bytes.
 *
 * Cases A and B were RED against the pre-fix gate shipped in scout-then-verify.md
 * (`length < 20 || /^(test|todo|tbd|n\/?a|[a-z])$/`): it dropped a legitimate terse citation and
 * passed 25 chars of pure placeholder junk into the rationed premium phase. Keep both green.
 *
 * The gate is write-path code — it decides which candidates are dropped before they can ever
 * reach the premium verifier. A silent false-drop reads as "triaged clean".
 */
const fs = require('fs')
const path = require('path')

const wfPath = path.join(__dirname, 'scout-then-verify.workflow.js')
const src = fs.readFileSync(wfPath, 'utf8')

// Sentinel-delimited extraction: unambiguous, unlike a first-column-brace heuristic.
const m = src.match(/\/\/ --- GATE:BEGIN ---[\s\S]*?\/\/ --- GATE:END ---/)
if (!m) {
  console.error('FAIL: could not extract the GATE block from scout-then-verify.workflow.js (sentinels missing?)')
  process.exit(1)
}
const gate = new Function(m[0] + '\nreturn { isVacuous, reconcile, hasExcerpt, verifyIsVacuous }')()
const { isVacuous, reconcile, hasExcerpt, verifyIsVacuous } = gate

// Spec-drift guards: if the runnable's durable defaults move, this test is stale — fail loudly.
if (!src.includes("const VERIFY_MODEL = A.verifyModel || 'opus'")) {
  console.error("FAIL: verifyModel no longer defaults to 'opus' — the durable default changed; update this test deliberately.")
  process.exit(1)
}
if (!src.includes('A.cap == null ? 4 : A.cap')) {
  console.error('FAIL: cap lost its `== null` guard — cap:0 (triage-only dry run) would be silently replaced by 4.')
  process.exit(1)
}
// cap:-1 makes confirmed.slice(0, -1) verify ALL BUT ONE candidate on the premium tier —
// the exact inversion of the rationing invariant. The runnable must reject it up front.
if (!src.includes('!Number.isInteger(CAP) || CAP < 0')) {
  console.error('FAIL: cap is not validated as a non-negative integer — cap:-1 would invert the ration.')
  process.exit(1)
}
// P1a: the verifier must be judged against the ORIGINAL candidate, not just the scout's compressed
// result. If the join is dropped, the binding refutation loses the claim. (Behavioral coverage of
// prompt assembly lives in the fake-agent integration harness; this is the fast structural guard.)
if (!src.includes('verifyPrompt(candidateByKey[c.key], c)')) {
  console.error('FAIL: verifier payload no longer joins the original candidate (candidateByKey) — P1a regressed.')
  process.exit(1)
}
if (!src.includes('needsReverify')) {
  console.error('FAIL: needsReverify bucket is gone — citation-only findings could bind without a readable verifier.')
  process.exit(1)
}

let failed = 0
let total = 0
function chk(label, cond) {
  total++
  if (!cond) failed++
  console.log(`  ${cond ? 'ok  ' : 'FAIL'}  ${label}`)
}

// ---- isVacuous: want === true means "is vacuous / must be dropped" ----
const cases = [
  // rejects-bad
  ['null agent is vacuous', null, true],
  ['undefined agent is vacuous', undefined, true],
  ['missing evidence is vacuous', { key: 'k' }, true],
  ['whitespace-only evidence is vacuous', { evidence: '   ' }, true],
  ['single placeholder token "test" is vacuous', { evidence: 'test' }, true],
  ['single letter "a" is vacuous', { evidence: 'a' }, true],
  ['bare number "1234" is vacuous', { evidence: '1234' }, true],
  ['B. all-placeholder junk past the length floor is vacuous  <-- was RED', { evidence: 'foo, bar, baz, xxx, lorem' }, true],
  // accepts-good
  ['A. terse real citation "x.py:1" is NOT vacuous  <-- was RED', { evidence: 'x.py:1' }, false],
  ['file:line:col citation is NOT vacuous', { evidence: 'src/gate.js:42:7' }, false],
  ['shell-path citation is NOT vacuous', { evidence: 'bin/scrub-gate.sh:255' }, false],
  ['substantive prose evidence is NOT vacuous', { evidence: 'src/gate.js:42 returns null on empty input' }, false],
  ['command output is NOT vacuous', { evidence: 'grep found 3 matches in orchestrate/SKILL.md' }, false],
  // A citation whose every token is a single letter / digit / placeholder word must STILL be
  // accepted — the citation shape is the evidence. `x.py:1` above passes only because the token
  // "py" escapes PLACEHOLDER; these do not, and were false-dropped before the short-circuit.
  ['all-single-letter citation "a.c:10" is NOT vacuous', { evidence: 'a.c:10' }, false],
  ['header citation "x.h:5" is NOT vacuous', { evidence: 'x.h:5' }, false],
  ['citation naming a file literally called test "test.c:1" is NOT vacuous', { evidence: 'test.c:1' }, false],
  // ...but a placeholder word with no citation shape is still junk.
  ['bare "test" (no citation shape) is still vacuous', { evidence: 'test' }, true],
]
console.log('isVacuous (both directions):')
for (const [label, obj, want] of cases) {
  const got = isVacuous(obj)
  chk(`${label} (want ${want}, got ${got})`, got === want)
}

// ---- hasExcerpt: is there inline content an inline-judging verifier can actually bind on? ----
// A bare citation is NOT vacuous (it passes triage) but is NOT bindable either — the verifier is
// not meant to open it, and must not be ASSUMED able to (G#80: the default agent() is not
// tool-free). hasExcerpt separates "substantive inline evidence" from "opaque pointer".
console.log('hasExcerpt (bindable vs citation-only):')
const exCases = [
  // citation-only -> NOT bindable (want false)
  ['bare "x.py:1" is citation-only, not bindable', { evidence: 'x.py:1' }, false],
  ['bare "src/gate.js:42:7" is citation-only, not bindable', { evidence: 'src/gate.js:42:7' }, false],
  ['bare "a.c:10" is citation-only, not bindable', { evidence: 'a.c:10' }, false],
  ['missing evidence is not bindable', { key: 'k' }, false],
  ['null is not bindable', null, false],
  // has an excerpt / substantive content -> bindable (want true)
  ['locator + excerpt is bindable', { evidence: 'src/gate.js:42 returns null on empty input' }, true],
  ['command output is bindable', { evidence: 'grep found 3 matches in orchestrate/SKILL.md' }, true],
  ['multi-line excerpt is bindable', { evidence: 'x.py:1\n  return None  # early exit' }, true],
]
for (const [label, obj, want] of exCases) {
  const got = hasExcerpt(obj)
  chk(`${label} (want ${want}, got ${got})`, got === want)
}
// The two gates are independent: a bare citation is bindable-false yet vacuous-false (real triage,
// just not judgeable inline). Prove they disagree on exactly that case, so neither collapses to the other.
chk('bare citation: NOT vacuous AND NOT bindable (the gates are distinct)',
  isVacuous({ evidence: 'x.py:1' }) === false && hasExcerpt({ evidence: 'x.py:1' }) === false)

// ---- reconcile: every agent accounted for, BY KEY ----
console.log('reconcile (accounting):')
const lines = []
const logFn = s => lines.push(s)

const good = { key: 'a', evidence: 'src/a.js:1 real finding', verdict: 'confirmed', benefit: 'high' }
const junk = { key: 'c', evidence: 'test' }
const r1 = reconcile([good, null, junk], ['a', 'b', 'c'], 'T', logFn)
chk('ok bucket holds only the substantive row', r1.ok.length === 1 && r1.ok[0].key === 'a')
chk('null agent lands in droppedKeys by key', r1.droppedKeys.length === 1 && r1.droppedKeys[0] === 'b')
chk('shape-valid junk lands in vacuousKeys by key', r1.vacuousKeys.length === 1 && r1.vacuousKeys[0] === 'c')
chk('dropped and vacuous are NOT conflated', r1.droppedKeys[0] !== r1.vacuousKeys[0])
chk('every input row is accounted for exactly once',
  r1.ok.length + r1.droppedKeys.length + r1.vacuousKeys.length === 3)
chk('reconcile logs its tally', lines.some(l => l.indexOf('3 in -> 1 ok / 1 null(dropped) / 1 vacuous') !== -1))
chk('reconcile names the dropped key in the log', lines.some(l => l.indexOf('DROPPED') !== -1 && l.indexOf('b') !== -1))
chk('reconcile names the vacuous key in the log', lines.some(l => l.indexOf('VACUOUS') !== -1 && l.indexOf('c') !== -1))

// positional key beats a mis-reported agent key — accounting identity must not be forgeable
const liar = { key: 'WRONG', evidence: 'test' }
const r2 = reconcile([liar], ['real'], 'T2', logFn)
chk('positional key is authoritative over a mis-reported agent key', r2.vacuousKeys[0] === 'real')

// The SUBSTANTIVE liar: a mis-keyed row that survives the vacuity gate reaches the ok bucket.
// If ok keeps the agent-reported key, the real candidate vanishes from every bucket and the
// forged key can double-spend the premium tier. The vacuous-liar case above does NOT cover this.
const substantiveLiar = { key: 'WRONG', evidence: 'src/x.js:9 real finding', verdict: 'confirmed', benefit: 'high' }
const r5 = reconcile([substantiveLiar], ['real'], 'T5', logFn)
chk('ok row carries the positional key, not the agent-reported one', r5.ok[0].key === 'real')
chk('substantive liar is accounted for exactly once, under its real key',
  r5.ok.length === 1 && r5.droppedKeys.length === 0 && r5.vacuousKeys.length === 0)
chk('reconcile does not mutate the caller-supplied agent row', substantiveLiar.key === 'WRONG')

// a non-array raw (an upstream crash) must not throw and must account nothing as ok
const r3 = reconcile(null, ['a'], 'T3', logFn)
chk('non-array raw yields empty ok, no throw', r3.ok.length === 0 && r3.droppedKeys.length === 0)

// a clean sweep logs zero holes
const r4 = reconcile([good], ['a'], 'T4', logFn)
chk('clean sweep produces no dropped/vacuous keys', r4.droppedKeys.length === 0 && r4.vacuousKeys.length === 0)

// ---- verifyIsVacuous: the VERIFY-side gate, both directions (G#59) ----------------
// The accepts-good arm is the one that matters. Reusing the scout-side gate here was the
// tempting fix and is file-proven to false-drop 100% of GOOD verdicts: isVacuous/hasExcerpt
// both key on `r.evidence`, and VERIFY_SCHEMA has no such field, so a substantive verdict and
// the empty defect score IDENTICALLY vacuous -- non-discriminating (G#416).
chk('empty final_verdict + empty reasoning is vacuous (the shipped defect)',
    verifyIsVacuous({ key: 'k', survives: true, final_verdict: '', reasoning: '' }) === true)
chk('a null verifier is vacuous', verifyIsVacuous(null) === true)
chk('missing fields are vacuous', verifyIsVacuous({ key: 'k', survives: true }) === true)
chk('a placeholder-only verdict is vacuous',
    verifyIsVacuous({ survives: true, final_verdict: 'tbd', reasoning: 'todo n/a' }) === true)
chk('a SUBSTANTIVE verdict is NOT vacuous  <-- the arm that stops a 100% false-drop',
    verifyIsVacuous({ survives: true,
                      final_verdict: 'Real: no caller reads reconciliation.',
                      reasoning: 'Tried to refute by grepping every caller; none reads it.' }) === false)
chk('a substantive REFUTATION is NOT vacuous either (both verdict directions survive the gate)',
    verifyIsVacuous({ survives: false,
                      final_verdict: 'Refuted: the cited guard already covers this path.',
                      reasoning: 'The upstream branch returns before the cited line is reached.' }) === false)
// The scout gate must NOT be reachable for a verify payload -- pinning that they are distinct.
chk('the scout gate scores a GOOD verify verdict as vacuous (why a separate predicate exists)',
    isVacuous({ key: 'k', survives: true, final_verdict: 'Real: the line does X.',
                reasoning: 'Re-derived independently.' }) === true)
// The verdict word must not stand in for the reasoning. The gate once judged final_verdict and
// reasoning JOINED, so a one-word verdict over empty reasoning cleared the length floor and became
// a SURVIVOR: the silent direction, a finding certified real with nothing behind it.
chk('a bare verdict word over EMPTY reasoning is vacuous  <-- was RED (became a survivor)',
    verifyIsVacuous({ survives: true, final_verdict: 'Confirmed', reasoning: '' }) === true)
chk('a long verdict over whitespace-only reasoning is vacuous  <-- was RED',
    verifyIsVacuous({ survives: false,
                      final_verdict: 'Refuted: the cited guard already covers this path.',
                      reasoning: '   ' }) === true)
chk('the length floor still applies to the reasoning on its own',
    verifyIsVacuous({ survives: true, final_verdict: 'Real: the line does X.', reasoning: 'ok' }) === true)
// The token test was ASCII-only, so a reasoning written in another script kept only its embedded
// ASCII words -- here the single word "null", a placeholder -- and a real verdict was thrown out.
chk('a substantive NON-ENGLISH reasoning is NOT vacuous  <-- was RED',
    verifyIsVacuous({ survives: true, final_verdict: '確認',
                      reasoning: 'この関数は空の入力でnullを返す' }) === false)
chk('an accented-Latin reasoning is NOT vacuous',
    verifyIsVacuous({ survives: false, final_verdict: 'Réfuté',
                      reasoning: 'déjà vérifié à la ligne précédente' }) === false)
// The scout gate tokenizes the same way and had the same hole (same invariant, so same fix).
chk('scout: substantive NON-ENGLISH evidence is NOT vacuous  <-- was RED',
    isVacuous({ evidence: 'この関数は空の入力でnullを返す' }) === false)
chk('scout: all-placeholder junk is still vacuous after the tokenizer change',
    isVacuous({ evidence: 'foo, bar, baz, xxx, lorem' }) === true)
// The tokenizer and the placeholder list must agree in every script, or junk outside ASCII reads
// as a real answer (the first Unicode tokenizer let each of these become a SURVIVOR).
chk('digits in another script are a placeholder, as ASCII digits are (Arabic-Indic)',
    verifyIsVacuous({ survives: true, final_verdict: 'tbd', reasoning: '١٢٣٤٥٦٧٨' }) === true)
chk('full-width digits are a placeholder',
    verifyIsVacuous({ survives: true, final_verdict: 'tbd', reasoning: '１２３４５６７８' }) === true)
chk('bare accent marks with no letter are not a word',
    verifyIsVacuous({ survives: true, final_verdict: 'tbd', reasoning: '\u0301'.repeat(8) }) === true)
chk('single non-ASCII letters are placeholders, as single ASCII letters are',
    verifyIsVacuous({ survives: true, final_verdict: 'tbd', reasoning: 'é ñ ø å ü' }) === true)
chk('scout: digits in another script are still vacuous evidence',
    isVacuous({ evidence: '١٢٣٤٥٦٧٨' }) === true)

// ---- SHORT_CITATION must admit a Windows drive-letter path -----------------------
// A bare `C:/repo/file.md:52` previously scored NOT-a-citation, so hasExcerpt returned true,
// the finding was classed `bindable`, it burned a premium CAP slot, and the verifier -- ordered
// to refuse evidence it cannot open -- returned a BINDING REFUTATION. A real finding killed,
// silently, on the only path shape this estate produces.
chk('a bare Windows drive-letter citation is a citation, not an excerpt',
    hasExcerpt({ evidence: 'C:/repo/file.md:52' }) === false)
// String.raw, because a plain literal turns \r and \f into control characters -- the citation
// under test would then not be the citation the estate actually produces.
chk('a backslash Windows citation likewise',
    hasExcerpt({ evidence: String.raw`C:\repo\file.md:52` }) === false)
chk('a POSIX citation still is (no regression)', hasExcerpt({ evidence: '/c/repo/file.md:52' }) === false)
chk('a Windows citation WITH a real excerpt is still bindable',
    hasExcerpt({ evidence: 'C:/repo/file.md:52 returns null on empty input' }) === true)

console.log(failed ? `\n${failed}/${total} FAILED` : `\nall ${total} pass`)
process.exit(failed ? 1 : 0)
