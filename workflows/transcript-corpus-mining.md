---
name: transcript-corpus-mining
category: Workflow-recipe
status: untested
tags:
  - meta
  - self-improvement
  - multi-agent
  - transcripts
  - memory
source:
home: personal
license:
cost: "~1.8M subagent tokens per ~250-session corpus"
requires: []
conflicts: []
aliases:
  - transcript-mining
  - correction-mining

# Workflow-recipe-specific
steps: 4
combines:
  - "[[Skills/orchestrate]]"
time-estimate: "~30 min end-to-end on a 1.2GB corpus (mostly agent wall-clock)"
---

# Transcript-corpus mining (corrections → rules, rituals → skills, rules → hooks)

## What it is

A four-stage pipeline that mines a Claude Code transcript corpus (`~/.claude/projects/*/`) for three kinds of uncodified gold: user corrections whose implied rule never landed in any CLAUDE.md/memory/hook; repeated cross-session workflows that should become skills or commands; and prose rules a deterministic hook could enforce. Reference run: 2026-06-10 campaign in the central tooling repo (266 sessions / 1.2GB → 200 findings → 117 verified survivors → 3 global CLAUDE.md sections, 1 hook extension, 4 upgrade-prompt seed blocks, 1 new project prompt).

## The stages

1. **Mechanical extraction** (Python, no agents): parse session JSONL, keep only user-typed messages + per-session slash-command traces. Drop tool results, `<system-reminder>`s, command stdout, sidechain traffic, and skill bodies injected as user-role messages (`Base directory for this skill:` prefix). Truncate >2000-char messages to 1500 (heads carry intent). 1.2GB → ~1.4MB. Split oversized digests at session boundaries (~150-200KB/slice).
2. **Miner fan-out** (Workflow tool, schema-enforced, `lean-reader` agents with an explicit `model`; not Explore, whose own description says it reads excerpts rather than whole files): one miner per slice under the full-read contract with three-thirds verification quotes. Miners first read the project's codification surfaces (CLAUDE.md, AGENTS.md, memory dir, `.claude/`, global CLAUDE.md + skills listing) so `likely_uncodified` is a real first-pass call.
3. **Adversarial verify**: per project group, a skeptic agent re-greps every claim against the codification surfaces AND authenticates each quote against the digests (hallucination kill: 8/200 in the reference run). **Then measure verdict coverage mechanically and dispatch a top-up wave for skipped findings** — first-wave verifiers covered only ~53% of findings in the reference run.
4. **Route per the harvest rule**: generalizables → global rules/skills/hooks/catalog; applications → per-project upgrade-session prompts; concrete defects → named project handoffs.

## When to use

- A new, stronger model lands and you want to convert months of accumulated correction-heat into codified rules in one pass.
- A project keeps re-correcting the same behavior and you suspect the rule never got written anywhere.
- Before authoring per-project upgrade prompts — mined evidence beats recalled evidence.

## Pitfalls

- **Verdict labels drift semantically** even under a schema — verifiers wrote "confirmed" meaning "the pattern is real" when `where_codified` showed full coverage. Classify from evidence fields, never labels.
- **Verifier under-coverage is silent** — always join verdicts back to findings mechanically (fuzzy-match on pattern text) and count; re-dispatch the gap, don't average over it.
- Skill bodies and command payloads arrive as user-role messages in the JSONL — without the noise filter they dominate the digests.
- Miners over-claim workflows (two "batch multi-PR review" findings had zero digest evidence) — the adversarial wave is not optional.
- Extraction truncation can clip the tail of long pasted reviews; note it in the report rather than pretending full fidelity.
