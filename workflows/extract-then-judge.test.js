#!/usr/bin/env node
// Regression test for the vacuity gate embedded in extract-then-judge.md.
//
// Executes the gate extracted from the .md's REAL bytes (never a retyped copy), pinning BOTH
// directions: rejects-garbage (the 2026-07-09 founding junk object) AND accepts-good (a reader
// conforming to READER_SCHEMA, whose verification_quotes are OBJECTS). The accepts-good direction
// is the one the first shipped version inverted — every well-formed reader was flagged vacuous.
'use strict'
const fs = require('fs')
const path = require('path')

const md = fs.readFileSync(path.join(__dirname, 'extract-then-judge.md'), 'utf8')

// Extract from the PLACEHOLDER const through isVacuous's column-0 closing brace.
const m = md.match(/const PLACEHOLDER[\s\S]*?\nfunction isVacuous[\s\S]*?\n\}\n/)
if (!m) { console.error('FAIL: could not extract the vacuity-gate block from extract-then-judge.md'); process.exit(1) }
const isVacuous = new Function(m[0] + '\nreturn isVacuous')()

// Specs mirror the recipe's own call sites; the grep below keeps them from drifting.
const PROBE_VSPEC = { strings: { answer: 40 }, arrays: { evidence: 12 } }
const READER_VSPEC = { arrays: { claims: 8, verification_quotes: 12 } }
if (!md.includes('verification_quotes:12')) {
  console.error('FAIL: recipe call site no longer uses verification_quotes:12 — update READER_VSPEC here to match')
  process.exit(1)
}

const goodClaims = Array.from({ length: 8 }, (_, i) => `substantive claim number ${i + 1} grounded in a real file`)

const cases = [
  ['founding junk probe is vacuous',
    { question: 'test', answer: 'test', evidence: ['a', 'b'] }, PROBE_VSPEC, true],
  ['substantive probe is NOT vacuous',
    { question: 'does X exist', answer: 'Yes: the gate rejects shape-valid placeholder returns before the judge sees them.', evidence: ['orchestrate/SKILL.md:81 states the vacuity duty', 'extract-then-judge.md defines isVacuous'] },
    PROBE_VSPEC, false],
  ['well-formed reader (object quotes) is NOT vacuous  <-- the inverted direction',
    { claims: goodClaims, verification_quotes: [
      { third: 'top', line: 12, quote: 'the rigid prompt is pinned byte-exact' },
      { third: 'middle', line: 240, quote: 'Check C is now direction-aware' },
      { third: 'bottom', line: 401, quote: 'one pure ADOPT out of 37' },
    ] }, READER_VSPEC, false],
  ['reader with empty-quote objects is vacuous',
    { claims: goodClaims, verification_quotes: [{ third: 'top', line: 1, quote: '' }] }, READER_VSPEC, true],
  ['reader with placeholder claims is vacuous',
    { claims: ['test', ...goodClaims.slice(1)], verification_quotes: [{ third: 'top', line: 1, quote: 'a real verbatim quote from the file' }] }, READER_VSPEC, true],
  ['reader with empty quotes array is vacuous',
    { claims: goodClaims, verification_quotes: [] }, READER_VSPEC, true],
  ['null return is vacuous', null, READER_VSPEC, true],
  ['non-object return is vacuous', 'looks fine to me', READER_VSPEC, true],
  ['numeric array items fold to empty text and are vacuous',
    { claims: goodClaims, verification_quotes: [42] }, READER_VSPEC, true],
]

let failed = 0
for (const [label, obj, spec, want] of cases) {
  const got = isVacuous(obj, spec)
  const ok = got === want
  if (!ok) failed++
  console.log(`  ${ok ? 'ok  ' : 'FAIL'}  ${label} (want ${want}, got ${got})`)
}
console.log(failed ? `\n${failed}/${cases.length} FAILED` : `\nall ${cases.length} pass`)
process.exit(failed ? 1 : 0)
