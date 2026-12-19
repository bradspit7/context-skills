---
name: prior-grounded-upgrade-sweep
category: Workflow-recipe
status: experimental
tags:
  - audit
  - upgrade-analysis
  - multi-agent
  - verification
  - anti-manufacture
  - workflow-tool
source:
home: personal
license:
cost: "1 prior extractor + 1 reader per component + 2 merge-stage agents + (3 x merged candidates) verifiers; ~46 agents on a 7-component repo"
requires:
  - "[[Skills/orchestrate]]"
conflicts: []
aliases:
  - upgrade-sweep
  - upgrade-sweep-fleet

# Workflow-recipe-specific
steps: 3
combines:
  - "[[Skills/orchestrate]]"
  - "[[Workflow-recipes/dimension-split-review-fleet]]"
time-estimate: "~20-40 min wall-clock on a 7-component repo (46 agents)"
---

# Prior-grounded upgrade sweep (anti-manufacture, Workflow-tool-backed)

## What it is

A reusable Workflow-tool script that deep-analyzes a component set (a repo, a skills suite, a docs tree) for **verified upgrade candidates** while actively defending against the failure mode every "scan X for improvements" prompt has: **manufacturing work to look useful**. Three defenses are structural, not vibes:

1. **Anti-manufacture licensing** — every reader is told a zero-candidate result is valid and respected, and every candidate must carry verbatim `file:line` evidence that the gap exists *now*.
2. **Prior grounding** — an extractor agent reads the user's assessment docs (what was already rejected, what gates are load-bearing KEEPs, what's already queued) so a dedicated verify lens can kill re-proposals of already-adjudicated work.
3. **3-lens refute-by-default verification** — each merged candidate faces *gap-still-live* (is the quoted evidence real and meaningful?), *prior-conflict* (already rejected / relaxes a KEEP / duplicates queued work?), and *worth-it* (benefit clearly beats edit+sync+maintenance cost?) on a strong model; strict majority (2/3 non-refuted) survives; a crashed verifier is a logged coverage hole, never a silent confirm.

Pipeline: `Ground` (prior extractor + one deep-reader per component, all parallel) → `Merge` (index-based dedup adjudicator + completeness critic) → `Verify` (chunked 3-lens pool). Returns survivors + killed-with-reasons + merge-drops + critic gaps + reader notes. **Survivors are adjudicated by hand** — the fleet is an assist, never an auto-apply.

Runnable published next to this recipe: `~/.claude/catalog/Workflow-recipes/upgrade-sweep.workflow.js`. Provenance: generalized from a project-specific original in the central tooling repo (an upgrade analysis of this public repo).

## When to use

- Periodic health/upgrade audit of a repo or skill suite you maintain — especially one that is *probably fine* (the licensing keeps the noise floor honest).
- Before investing in a component: "what would actually be worth fixing here?" grounded against what you already decided.
- Any sweep where a prior assessment exists ("we looked at this in June and rejected X, Y") — the prior-conflict lens is the recipe's differentiator over a plain review fleet.
- Auditing *public/consumer-facing* copies of internal tooling (the proven-out case): readers explicitly ask "does this work on a machine that is NOT the maintainer's?"

## When NOT to use

- Reviewing a **diff/change** — that's [[Workflow-recipes/dimension-split-review-fleet]] (generate mode) or its write-path specialization [[Workflow-recipes/adversarial-mistype-reproduction-review]].
- Finding **do-now orchestration work** from a docket (`/ultracode-scan`) or **creative directions** from a vision layer (`/opportunity-scan`) — this recipe audits *artifact quality*, not work routing.
- A target with no prior assessment AND no health signal — the sweep still runs (prior lens goes thin), but expect the worth-it lens to carry more weight; consider a plain review fleet instead.
- Single-file or trivial targets — dispatch overhead exceeds the work.
- **A discontinued project.** Never build `components` from a repo marked `Status:** discontinued` in the catalog's project map (`_meta/project-tooling-map.md` in the source setup: a per-project tooling list, not published). A dead repo's *machine-level* kernels (shell traps, tooling bugs) stay valid, but this sweep emits *project-targeted* candidates, so mining a dead repo is dead work — a 2026-07-09 sweep spent ~4.1M tokens partly mining three discontinued repos and produced two candidates retired unbuilt. Grep the project map for `Status:** discontinued` and exclude those paths when assembling `components`; pass them as `discontinuedPaths` too for the workflow's belt-and-suspenders drop-and-log guard.

## Install

No install. Invoke the published runnable via the Workflow tool (requires a Claude Code surface with the Workflow tool; on surfaces without it, run the same structure as sequenced Agent-tool batches per [[Skills/orchestrate]]).

## Invocation / Usage

```
Workflow({ scriptPath: "~/.claude/catalog/Workflow-recipes/upgrade-sweep.workflow.js",
           args: {
  components: [                                     // REQUIRED: one deep-reader each
    { key: "skills-core",
      files: ["C:/repo/skills/a/SKILL.md", "C:/repo/skills/a/scripts/check.sh"],
      extra: "Check every behavioral claim SKILL.md makes about check.sh against the script itself." }
  ],
  context: "role of the tree + pre-verified scout facts readers should trust, incl. intentional divergences",
  tree: "committed tree listing (lets the completeness critic spot files no reader covered)",
  priorDocs: ["C:/repo/docs/ASSESSMENT.md"],        // what was already rejected/queued/KEPT
  keepList: ["gate that must never be relaxed"],    // fallback if prior extraction fails
  healthNote: "this repo passed its validate gate today",   // licenses the zero-result
  readerModel: 'opus'                                // or 'sonnet' for wide cheap sweeps
} })
```

Runs in the background; collect on the completion notification. Adjudicate `survivors` by hand: apply defects, park preference calls, reject with reasons (the same discipline as receiving any external review).

## Example

Proven out 2026-07-01 on the public `context-skills` repo (7 components, 46 agents): **12 raw candidates → 10 refuted as manufactured → 2 real fixes** (an undefined shell variable in a published command; a missing README section) — both applied upstream (`cf8cc83`). The verify layer carried the run: the readers had (accidentally) run on Haiku and manufactured at a 10/12 rate, and the Opus lenses killed every manufactured item while both real defects survived unanimously.

**Second validated run — first on a production repo that handles sensitive personal data (2026-07-02, 36 agents):** **8 raw → 7 survived the 3-lens verify → all 7 externally re-confirmed valid**, including **2 real production write-path bugs fixed same-day** (a silent same-name record drop; a monitoring-parser blind spot). Data containment held — no `logs/` reads, no personal names in any agent output — enforced by briefing the repo's own context rules into every reader prompt, not by tool restrictions alone. Notably the opposite reader-quality regime from run 1: strong readers produced a 7/8 survival rate vs run 1's 2/12.

**Pairing for "recurring problems" asks:** the sweep finds *current* defects; it does not see chronic themes. When the ask is "what keeps going wrong here," run a **history-miner agent** (git log + closed-docket/archive reader) alongside the sweep — sweep = present-state gaps, miner = recurrence patterns; the combination covered the full audit ask on that second run.

## Pitfalls

- **Model pins are mandatory, not optional.** Every agent here runs under an agentType, and an agentType resolves an omitted `model` to the *agent-type's* default (measured: Explore → Haiku) — never the session model. The original sweep was bitten exactly this way. The published runnable pins every role explicitly (default `'opus'`); if you fork it, never leave `model` unset under an agentType.
- **The agent type is picked per job.** The prior extractor and the deep-readers only read, so they run on `lean-reader` (whole-file reads, no shell; `readerAgentType` overrides it for a component whose reader needs a shell). The completeness critic and the three verify lenses stay on `Explore` with an explicit `model`, and every one of their prompts carries a line telling them to read every file they judge in full, because Explore's own description says it reads excerpts and does not review or audit. Whether those lenses should move to `lean-reader` is the same open, unmeasured question as the review-fleet runnable's default reviewer type.
- **`args` may arrive as a JSON string** — the runnable parses defensively; any fork must too, or every option silently defaults.
- **Weak readers don't make the sweep unsafe — they make it wasteful.** The verify layer demonstrably kills manufactured candidates, but every fake candidate costs 3 verifier agents. Cheap reader tiers suit wide sweeps where verify-cost amortizes; use a strong reader tier when the component set is small.
- **The prior docs are load-bearing for the prior-conflict lens.** With no `priorDocs`, that lens can only refute on the seeded `keepList` — re-proposals of previously-rejected work will leak through to worth-it.
- **Zero survivors is a common, correct outcome** on a healthy target. Do not re-run with looser licensing to "find something" — that defeats the anti-manufacture design.
- **Interrupted run (quota/crash)?** Completed agents' structured outputs survive in the run's transcript dir (`agent-*.jsonl`). Extract them to JSON and author a continuation workflow that **embeds the JSON as a `const DATA = ...` literal** (Workflow scripts cannot read files; embedding beats `args` for >100KB payloads), running only the remaining stages verbatim. Proven 2026-07-02: a 24-lens fleet killed at a quota limit resumed for the cost of Merge+Verify only, on a different machine than the one that ran the lenses.

## Alternatives

- [[Workflow-recipes/dimension-split-review-fleet]] — review a **diff** across lenses (generate mode) or adjudicate a pasted external review (receive mode). This recipe is its *standing-audit* cousin: no diff required, prior-grounded, anti-manufacture-licensed.
- [[Workflow-recipes/adversarial-mistype-reproduction-review]] — write-path specialization (reproduce the exact mis-write a change is meant to prevent).
- `/ultracode-scan` / `/opportunity-scan` (bootstrap-installed commands) — route *work*, don't audit artifacts.
- A single skeptical pass (one strong agent) — right-sized for a single file or when you already know where the problem is.

## Changelog

- **2026-10-06** — Agent type per job: the prior extractor and deep-readers now run on `lean-reader` instead of Explore (new `readerAgentType` arg); the critic and verify lenses stay on `Explore` with an explicit `model`, and every one of their prompts now tells them to read every file they judge in full. Pinned by a dispatch-contract test in the central tooling repo. Not re-run since the change.
- **2026-07-02 (PM)** — Second validated run recorded (filed cross-project): first run on a production repo that handles sensitive personal data — 36 agents, 8 raw → 7 survived → 7/7 externally confirmed, 2 real write-path bugs fixed same-day; data containment via context-rule briefing held. History-miner pairing note added for "recurring problems" asks.
- **2026-07-02** — Recipe published: generalized from the proven context-skills sweep; explicit per-role model pins baked in; resume-from-transcripts pattern documented after the 2026-07-02 suite-fleet recovery.
