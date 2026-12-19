---
name: mutation-harness
category: Workflow-recipe
status: stable
tags:
  - testing
  - mutation-testing
  - regression-guard
  - verification
  - write-path
  - python
source: "the central tooling repo, tests/mutations/mutation_harness.py (+ example_real_guard.py; the sharding launcher tests/mutations/shard-battery.py, 2026-09-29); filed from a desktop-app project session 2026-08-06"
home: first-party (personal)
license: unknown
cost: "free: pure python stdlib, zero model calls"
requires:
  - "python 3.8+ (stdlib only)"
  - "git, for the authoritative restore check (optional; sha256 alone otherwise)"
conflicts: []
aliases: []

# Workflow-recipe-specific
steps: 4
combines:
  - "[[Workflow-recipes/fake-agent-integration-harness]]"
time-estimate: "10-20 min to port; minutes per run (a long battery: shard it, see below)"
---

# Mutation harness scaffold

Prove a regression guard actually guards: re-introduce the defect, confirm the test
fails, restore. This recipe is the **scaffold that enforces the clauses**, instead of
leaving them as prose an author has to recall.

## When to use

Any time you write a test whose job is to prevent a *specific* regression — not to
describe behaviour. The commit that adds such a test should name the mutation that makes
it fail; if you cannot name one, the test is describing behaviour, not guarding it.

Reach for the scaffold (rather than a 20-line ad-hoc script) when **any** of these hold:

- the target file might be CRLF-checked-out
- the anchor string could plausibly appear more than once
- you are running more than one or two mutations
- the guard is on a write path, where a false "KILLED" is expensive

## When NOT to use

- **A single one-off mutation on a file you just wrote.** The `cp file bak; edit; run;
  cp bak file` ritual is ~30 seconds and is still the right call. The scaffold is for
  batteries, not for one guard.
- **TDD's red phase.** That proves a test fails *before the feature exists* and is gone
  the moment the feature lands. This proves it fails *after the feature is removed* —
  the property that survives a future refactor.

## Why a scaffold and not a checklist

Measured: four ad-hoc harnesses in one session produced **three separate `ANCHOR
ERROR`s** — multi-line LF anchors matching **0 times** against CRLF-checked-out files,
and one anchor matching **twice** because the same interpolation appeared at both a main
and a retry handler. **Both failure modes were already written down in that project's
own memory file.** They recurred because the author did not re-read it.

A harness that merely calls `.replace()` reports all three as **passing mutations
against bytes it never modified** — "proven" guards, none of them tested, with a
clean-looking report. The failure is silent and it inverts the artifact's entire
purpose. *A control whose enforcement depends on recall fails on exactly the long
sessions that need it.*

## The clauses it enforces

| # | Clause | What it prevents |
|---|---|---|
| 1 | Anchor matches **exactly once** (optionally within a region) | 0 matches = mutating nothing; 2 matches = silently mutating a site you are not testing |
| 2 | The bytes **actually changed** | An inert replacement scores SURVIVED and reads as a dead guard |
| 3 | Convert the **anchor** to the file's line endings, never the file to the anchor's | Normalizing the file rewrites every line, so the mutated file no longer has production's line endings |
| 4 | Restoration verified by **sha256 + `git diff`** | `git diff` asks the only complete question — *what is different from HEAD?* — rather than a keyword you thought to grep |
| 5 | **Green baseline before AND after** | A red baseline makes every verdict meaningless: uniform failures read as 100% kills having proven nothing. The *after* arm shows the harness left no contamination |
| 6 | **Strand sentinel** | A `finally` does not run on SIGTERM, so a harness killed by a foreground timeout leaves its mutation in production source |
| 8 | **Every row reports as it finishes; long batteries shard** | A battery that printed its table only at the end (block-buffered stdout) lost every finished row when stopped, and a 241-row battery took 4 hours serially because every row edits one file in place |

Clause 6 is the scaffold's addition. The measured strand ran ~40 minutes, was found only
by a `git stash` bisection, and the environment was blamed first. The sentinel names the
file and in-flight mutation before any bytes change, and the next run **refuses to
start** while it exists.

## Run it in the background

These take minutes by design. A foreground tool timeout is the documented way to strand
a mutation. The scaffold cannot enforce this — it can only make the strand loud.

```bash
bash -c 'python tests/mutations/example_real_guard.py' &
```

## Long batteries: shard them over throwaway worktrees

Rows of one battery cannot run side by side in one checkout (each edits its target in place), so a big battery is
serial by construction: the central repo's rulings battery took **4 hours for 241 rows** (2026-09-29);
sharded six ways the same battery ran in **87 minutes**, every row once, all killed.
`tests/mutations/shard-battery.py` runs a battery in N detached git worktrees of HEAD at once and checks the result:

```bash
python tests/mutations/shard-battery.py tests/mutations/<battery>.py --jobs 6    # in the background
```

To opt a battery in:
1. Declare `GROUPS` in one of the two shapes `anchor-check.py` reads — `(target, rows, fast)` or
   `(target, suite, rows)`, each row `(name, anchor, replacement, label)` with **unique names**.
2. Call `shard_groups([rows, ...])` from `mutation_harness` **first**, before the baseline and before building
   anything aligned to row order (a criterion yielding labels in table order, a runner indexed by call), and hand
   those the filtered rows.
3. Commit (the worktrees are HEAD; `--allow-dirty` tests HEAD anyway and prints each modified file it leaves out).

What the launcher guarantees, so a sharded run cannot quietly skip rows: it derives the whole roster from `GROUPS`
itself and fails on a row no shard announced, a row two shards announced, an announced row with no result, a result
nobody announced, a non-zero shard or any non-KILLED row. A mutant can only strand in a throwaway worktree (kept and
named); the checkout you launched from is never touched. A group smaller than the shard count stays whole on one
shard, since each shard that took one of its rows would pay that group's two baselines.

Two traps it already hit: **the shard variable must not leak** — `shard_groups` removes `MUTATION_SHARD` from the
environment and stamps its shard on each result line, because a suite that runs batteries of its own otherwise
shards them too; and **a fixture moved onto a longer list can inherit a word collision** that lets a plain share
check carry the item past the guard under test (a premise check on the fixture catches it).

## The kill criterion is NOT portable — this is the part people get wrong

The estate-validated criterion — *rc==1 exactly · every expected node id on a `FAILED`
line · a real assertion matched as `^E\s+(assert|AssertionError|Failed:)` · no
run-breaking exception type* — is the **pytest FORM**, not a universal rule.

`KillCriterion` is abstract on purpose. Porting carries the **obligation**, never the
tokens: *name what a firing guard actually emits in your runner's own output, and
require positive evidence of it — then distinguish that from the runner crashing.*

The shipped example demonstrates this: that repo's suites are plain scripts printing
`ok` / `FAIL` and exiting 1, with **no node ids and no `FAILED` lines**, so
`PytestKillCriterion` would classify every genuine kill as `ERROR`. Its
`EstateSuiteCriterion` is what answering the obligation looks like.

Two traps worth carrying across any port:

- **A kill should make the guard's predicate return `False`, not raise.** An
  exception-as-kill scores KILLED while the invariant stays untested — hence `ERROR` as
  a distinct verdict from `KILLED`.
- **pytest's assertion rewriting renders `assert a == b` with no exception name at
  all**, and an unraised `pytest.raises` as a `DID NOT RAISE` line. A criterion
  demanding the literal `AssertionError` rejects genuine kills.

## Reading a SURVIVOR

A survivor is **ambiguous, not vacuous**. Suspect, in order:

1. **The mutation never violated the stated invariant** — the common case.
2. The harness mutated a copy the test never loads.
3. Another branch legitimately subsumes the guard.
4. Only then: the guard is dead.

The shipped example carries a **deliberate expected survivor** as the worked case:
renaming a constant shared by a producer and its consumer survives, because changing it
changes both together — which is that guard working exactly as designed. The mutation
that actually tests it induces real **drift** (hardcode the producer's literal, leave the
consumer's constant alone). Jumping to disposition 4 there would delete a working guard.

## Pitfalls

- **Mutate the copy the test actually loads.** Assert the mutated path *is* the imported
  path (`module.__file__`). Where a mirror or installed copy is byte-identical today,
  the suite is green for the wrong reason and every mutation is a false survivor.
- **Python bytecode caches.** Load cache-independently — read the source and
  `compile(source, path, "exec")` into a fresh `ModuleType`. Deleting `__pycache__` is
  cleanup, not the correctness boundary.
- **Mutate each independent condition of an AND-joined gate separately.** A composite
  mutation proves one axis discriminates and leaves the rest uncovered. For OR-joined
  *redundant* layers the same per-axis remedy produces a false vacuous report — there,
  mutate all sufficient layers together.
- **When strengthening an existing guard, the mutation must be DISCRIMINATING:** under
  it the pre-existing assertions still pass and only the new one fails. A mutation that
  also breaks the old assertions proves the suite reacts, not that the new clause does.
- **`git diff` is the restoration check, not a grep.** A keyword grep searches for the
  shapes you expected; only `git diff` asks what is actually different.

## Related

- `fake-agent-integration-harness.md` — the same "test the harness itself" instinct, applied to agent integration.
- `review-fleet.workflow.js` — the multi-lens review pass; complementary, since a green mutation battery still does not prove the guard covers the right behaviour.
