# Workflow recipes

How the user runs multi-agent work: review fleets, scout-then-verify, LLM-judge gates, mutation
harnesses, preview harnesses and sweeps. Each recipe is a markdown write-up; several also ship a
runnable `*.workflow.js` for Claude Code's Workflow tool, and the runnables ship with tests that
need no model calls.

## Where they live

In the source setup these files are one category of the tool catalog (see `catalog/`), at
`~/.claude/catalog/Workflow-recipes/`. The recipes' own paths assume that location, so copy this
folder's files there, or launch a runnable from anywhere by its absolute `scriptPath`. Each recipe's
front matter follows the catalog schema (`catalog/_templates/workflow-recipe.md`), and its
`[[Folder/name]]` wiki-links point at entries in your own catalog (the catalog's entries are not
published here). Private curation fields (ratings and last-verified dates) were removed.

`G#NNN` tokens in the `.js` files are opaque provenance citations to the central tooling repo's
docket; every rule they cite is stated in full beside them.

## The recipes

One line each: what it does, then when to use it. Status is the recipe's own `status:` field.

- `adversarial-mistype-reproduction-review.md` (untested): a skeptic fleet where each agent tries
  to reproduce the exact mistake a change exists to prevent. Use on a change that decides what
  gets written, filed or matched, after its unit suite is green.
- `authenticated-doc-mirror.md` (stable): mirror a login-walled doc site through the
  already-logged-in browser, an in-page fetch pool posting to a localhost receiver. Use when a
  whole gated doc site, not one page, must become a local corpus.
- `auto-research-for-skills.md` (untested): improve a skill by running it N times against 3-5
  binary evals, mutating its markdown and keeping the best. Use on a heavily used skill that
  fails a predictable fraction of the time.
- `blind-substrate-containment.md` (experimental): keep agents on a frozen copy, with containment
  enforced and measured (sentinel echo, live-only leak scan). Use on any trial, A/B or
  before/after audit while the live tree sits in the session's working directory.
- `bypass-hunt.md` (experimental): stress-test a mechanical guard by running every adversarial
  candidate through the REAL gate, mapping fail-open and fail-closed holes. Use on a regex,
  matcher or classifier over a semantic invariant. Runnable `bypass-hunt.workflow.js`, test
  `bypass-hunt.test.js`.
- `dimension-split-review-fleet.md` (experimental): one reviewer per lens in parallel, then
  refute-by-default verifiers; only strict-majority survivors return. Receive mode adjudicates an
  external review claim by claim. Use on contract or write-path diffs that need more than one
  skeptical pass. Runnable `review-fleet.workflow.js`.
- `extract-then-judge.md` (experimental): cheap Sonnet readers and probes extract quote-grounded
  evidence; the premium model judges once, in the main loop. Use when a decision needs a large
  corpus read but only one premium judgment. Test `extract-then-judge.test.js` runs the recipe's
  vacuity gate from the markdown's own bytes.
- `fake-agent-integration-harness.md` (stable): test a Workflow runnable's whole body end to end
  with zero model calls, by stubbing `agent`/`parallel`/`phase`/`log`. Use on any runnable whose
  correctness matters beyond its pure helpers. Reference: `scout-then-verify.integration.test.js`.
- `large-surface-enumeration-sweep.md` (experimental): enumerate a large surface in one deep pass,
  verify every candidate on a different model under a cap, then gate for a human. Use on
  every-page or every-row audits.
- `llm-judge-gate.md` (experimental): turn a one-off LLM-judge eval into a K-orderings x N-repeats
  standing gate with Wilson bands and a deterministic verdict. Use whenever an LLM judge,
  classifier or matcher makes a write, file or match decision. Engine `grade-llm-judge.js` +
  `llm-judge-gate.workflow.js`; tests and a worked manifest in `llm-judge-gate/`.
- `mutation-harness.md` (stable): prove a regression guard guards: re-introduce the defect, watch
  the test fail, restore, check `git diff`; shard long batteries over throwaway worktrees. Use on
  every new guard.
- `noticeable-first-sweep.md` (experimental): spend an open-ended review budget on what the user
  will notice and on failures that really happened, with a 1-2 call pilot and at most 5 items. Use
  for "audit this project" with no specific change behind it.
- `package-python-desktop-tool.md` (experimental): freeze a Python desktop app without silently
  relocating its data, with an import-closure roster and a frozen `--selftest` run from a foreign
  directory. Use on any first freeze.
- `preview-harness.md` (experimental): render every screen of a UI with fake data, stepped by
  keypress, naming each screen's reader and each column's action. Use before claiming a visual
  change landed.
- `prior-grounded-upgrade-sweep.md` (experimental): analyze a component set for verified upgrade
  candidates, grounded in what was already rejected, with defenses against manufactured work. Use
  for a standing repo or skill-suite health audit. Runnable `upgrade-sweep.workflow.js`.
- `removed-a11y-signals-diff-check.md` (experimental): grep only the deleted side of a diff for
  lost aria/alt/label/focus/reduced-motion signals, then read each hunk. Use before shipping a
  change that edits markup or CSS.
- `scout-then-verify.md` (experimental): ration a scarce premium model: Sonnet scouts triage every
  candidate, and a capped few premium verifiers see only the residue. Use on a discrete candidate
  list. Runnable `scout-then-verify.workflow.js` (also vendored by the `deep-audit` skill), tests
  `scout-then-verify.test.js` and `scout-then-verify.integration.test.js`.
- `shadow-root-file-upload.md` (experimental): put a local file into an upload field inside a
  shadow root without opening a native picker. Use when the browser tools report no file input.
- `transcript-corpus-mining.md` (untested): mine `~/.claude/projects/*/` transcripts for
  uncodified corrections, repeated workflows and hook-enforceable rules. Use periodically on the
  whole corpus.
- `youtube-video-analysis.md` (stable): YouTube URLs to clean timestamped text via yt-dlp captions
  and a VTT-cleaning script. Use to research or compare videos.

## Running the tests

All tests are plain node, no model calls, no dependencies. From this folder:

```bash
node bypass-hunt.test.js
node extract-then-judge.test.js
node grade-llm-judge.test.js
node scout-then-verify.test.js
node scout-then-verify.integration.test.js
node llm-judge-gate/test-grade-llm-judge.js
node llm-judge-gate/test-runner-fake-child.js
```

`llm-judge-gate/test-oracle-equivalence.js` also exists, but needs the frozen original gate from
the central tooling repo (see `llm-judge-gate/README.md`).

## Invoking a recipe that ships as a `.js` runnable

**Launch those by `scriptPath`, not by name.**

`Workflow({name: "..."})` resolved only built-in workflows when first measured: it did **not**
find a project-local `.claude/workflows/*.js`. Measured 2026-08-06: a recipe placed at
`<project>/.claude/workflows/section-options.js` returned

```
Workflow "section-options" not found. Available: deep-research, code-review
```

while `Workflow({scriptPath: "<absolute path to the .js>"})` worked first try. This is worth
stating because these recipes *are* stored as `.js` files, and the tool's own documentation
("built-in or from `.claude/workflows/`") reads as though by-name resolution works.

**Not over-claimed:** whether a *user-level* `~/.claude/workflows/` resolves by name was not
tested; only the project-local case above was measured.

**Update 2026-10-27: by-name resolution of a project-local workflow now works, but it runs a
SNAPSHOT, not the working copy.** Measured in two website projects (2026-10-15, on a laptop: the
persisted run script held none of an uncommitted edit and equalled `git show HEAD:<file>`;
relaunched by `scriptPath`, the edit ran; and 2026-08-12). Whether the snapshot is git HEAD or the
bytes at session start is not measured, so committing is not shown to refresh a running session.
For a workflow file you just edited, launch by `scriptPath`, then grep the run's persisted script
for a token from the edit before trusting its results. In the source setup a cross-project
dispatch hook hints this whenever a by-name call meets a workflow file with uncommitted changes.

**Second, separate trap on the same option:** a `scriptPath` file containing CR bytes is rejected
by the permission layer as *"script contains control characters"*. That is a different failure
from the name never resolving: on that error, check CR bytes first (`tr -cd '\r' < f | wc -c`).
Keep these files LF; a `.gitattributes` line such as `* text=auto eol=lf` stops a Windows checkout
from re-introducing CRLF.

## Adding a recipe

Copy `catalog/_templates/workflow-recipe.md`, fill the front matter (see `catalog/CLAUDE.md` for
the schema contract), and add its one-liner to this list.
