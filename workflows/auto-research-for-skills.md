---
name: auto-research-for-skills
category: Workflow-recipe
status: untested
tags:
  - skill-optimization
  - meta
  - evaluation
  - prompt-engineering
  - iteration
source: https://github.com/karpathy/autoresearch
home: community
license: MIT
cost: free
requires: []
conflicts: []
aliases:
  - autoresearch
  - skill-evals

# Workflow-recipe-specific
steps: 5
combines:
  - "[[Skills/anthropic-skills-skill-creator]]"
  - "[[Skills/find-skills]]"
time-estimate: "30 min to set up first eval, then runs autonomously"
---

# Auto-research for skills (Karpathy's pattern, applied)

## What it is

Skills are prompts, and prompts are noisy — the same skill fires reliably ~70% of the time and returns junk the other 30%. This recipe applies Andrej Karpathy's [autoresearch pattern](https://github.com/karpathy/autoresearch) to self-improve a skill autonomously. An agent runs the skill N times, scores each output against a binary-eval test suite, mutates the skill's markdown, repeats. Over a few dozen iterations the skill's reliability climbs measurably.

Karpathy's original case: autonomous optimization of nanochat training runs. The pattern generalizes to anything with an objective metric.

## When to use

- A skill you use repeatedly that fails a predictable fraction of the time
- A prompt template worth spending 20 cents × 50 iterations to make reliable
- Any SKILL.md that has clear pass/fail criteria you can encode as 3-5 binary questions
- Project-specific skills (like a game project's own `game-project` skill) where the eval criteria are "did it follow project conventions?" — highly encodable
- Prompt-template entries in this catalog that get heavy use

## When NOT to use

- One-off prompts you'll never reuse — the iteration cost doesn't amortize
- Skills where the "correct" output is subjective / taste-based — binary evals need objective criteria
- When you don't have a measurement mechanism (you can't eval code compilation without a compiler, can't eval image quality without vision-capable eval-agent, etc.)
- When the skill's failure mode is rare (<5%) — auto-research won't see enough variance to optimize against
- Before you have a baseline — run the skill ~10 times manually first to estimate the starting score

## Three ingredients (non-negotiable)

1. **Objective metric** — a *number*, not vibes. Score out of N. For skills: eval pass rate (how many of N runs passed all M binary checks).
2. **Measurement tool** — automated, no human-in-loop. For skills: an agent that reads each output + scores against the binary criteria.
3. **Thing to mutate** — for skills, the SKILL.md markdown (prompt body + trigger description).

## Eval design rules (learned the hard way)

- **Binary yes/no only.** Likert scales compound variance; answers swing 39/40 → 2/40 depending on model mood. Stick to pass/fail.
- **3-5 criteria, max.** More than 5 and the model learns to parrot eval keywords into the output without being genuinely good — the "student gaming the test" failure mode.
- **Criteria must be independently verifiable.** If two criteria overlap, one is redundant.
- **Avoid hyper-specific format rules** ("under 200 words", "no bullet points"). They trigger gamification — the model optimizes for the literal rule and drops actual quality.
- **Each criterion should be decidable by reading the output alone** — no context lookup, no cross-referencing, no external state.

## Install

Prerequisites — each ingredient:
- [[CLIs/python]] or [[CLIs/node]] — for the orchestrator script (Python recommended)
- A Claude Code session or any environment that can drive the skill under test
- A vision-capable model for eval-agent if the skill outputs images (use Claude Sonnet or Opus; Nick's video used Sonnet vision)
- Optional: Karpathy's repo cloned locally for reference: `git clone https://github.com/karpathy/autoresearch /tmp/autoresearch`

## Steps

### 1. Baseline the skill

Run the skill 10 times on representative inputs. Record outputs. Eyeball them to:
- Confirm the failure modes you suspected are real
- Identify 3-5 binary evals that would catch the failures
- Estimate a starting score (e.g., "2/4 criteria hit on average, 10/40 total")

### 2. Write the eval suite

Structure per criterion:

```markdown
## Eval criteria for <skill-name>

Each output is scored against these 4 binary questions. Max score per output = 4. Max score per batch of 10 = 40.

1. **<Criterion 1>**: <precise yes/no question>. Example: "Is all text in the diagram legible and grammatically correct?"
2. **<Criterion 2>**: …
3. **<Criterion 3>**: …
4. **<Criterion 4>**: …

Scoring agent: Claude Sonnet (vision if image outputs). Returns JSON: `{criterion_1: bool, criterion_2: bool, ..., total: int}`.
```

### 3. Write the driver prompt (equivalent to Karpathy's `program.md`)

```markdown
# Auto-research driver for <skill-name>

## Goal

Iteratively improve `~/.claude/skills/<skill-name>/SKILL.md` to maximize eval pass rate against the criteria in <eval-suite-path>.

## Loop

Every <interval> minutes OR every N iterations (whichever comes first):

1. Invoke the skill N times (default N=10) on the canonical test input set
2. For each output, invoke the eval-agent to score against the criteria — collect N scores
3. Compute total pass rate (sum of all criterion-hits / N×M)
4. Compare to the previous best:
   - If better: save the current SKILL.md as the new best. Log the mutation reasoning.
   - If worse or equal: discard, revert to previous best.
5. Propose a mutation to the SKILL.md. Focus on the criterion most commonly failed.
6. Write the mutation to disk. Loop.

## Stopping conditions

- Pass rate ≥ target (default: 95%)
- 50 iterations without improvement
- User interrupt

## Output artifacts

- `logs/<date>-run-<n>.json` — per-run scores + outputs
- `logs/mutations.md` — append-only log of every SKILL.md change + reasoning (this is the *really* valuable artifact per Karpathy; pass it to next-gen models)
- `SKILL.md.best` — the highest-scoring version
```

### 4. Run the loop

```bash
# Python driver example (pseudocode)
python auto_research_driver.py \
  --skill ~/.claude/skills/<name>/SKILL.md \
  --evals evals/<name>.md \
  --inputs inputs/test_cases.json \
  --n 10 \
  --max-iterations 50 \
  --target 0.95
```

Or hand the whole thing to Claude Code in one session and let it orchestrate: feed it the driver prompt + the eval suite + the skill file, and let it drive.

### 5. Inspect and adopt

After convergence:
- Diff `SKILL.md.best` against the original. Often the mutations are non-obvious improvements a human wouldn't have thought of.
- Review `logs/mutations.md` — this is the compound-over-time artifact. Keep it; pass to future model generations.
- Install the best version as the new canonical skill.

## Example

**Target skill:** [[Skills/game-project]] — a project-local skill for a Godot MOBA game project.

**Eval criteria (binary):**
1. Does the output correctly reference tabs (not spaces) when touching .gd files?
2. Does it use `get_node_or_null("/root/X")` when cross-autoload referencing (not bare identifiers)?
3. Does it use `Constants.Side.PLAYER` (not string "player") for side values?
4. Does it mention `EffectsManager.reset()` in before_each when the test instantiates entities?

**Test inputs** (8-10 representative tasks from that game project):
- "Add a new state to the Champion state machine"
- "Write a GUT test for the new Nexus vulnerability rule"
- "Refactor the LaneManager spawn timer to read from EffectsManager"
- etc.

**Loop result** (hypothetical): starting score 5/8, after 30 iterations → 8/8. Mutations tend to surface anti-pattern reminders at the top of SKILL.md.

## Pitfalls

- **Cost runaway:** 10 skill runs × 0.02/run = ~$0.20 per iteration; 50 iterations = ~$10. Budget accordingly, especially for expensive vision/reasoning models.
- **Eval-agent drift:** if your scoring agent is a different model than the skill-under-test, and it has its own quirks, you'll optimize for the eval-agent's blind spots. Pin model versions for the eval agent.
- **Gaming the metric:** the model will start parroting eval criteria back into the output. Counter by adding a 5th criterion: "Does it read like genuine expert output and not checklist-answering?"
- **Convergence plateaus:** if the skill stops improving at, say, 80% pass rate, the remaining failures may require architectural changes (new skill sections, different trigger patterns) the mutation agent won't propose. Intervene manually at that point.
- **Irreproducibility:** seed the model's temperature low for the eval agent; for the skill-under-test, high temperature is fine (it's what you'd see in real use).

## Alternatives

- **Manual iteration:** run the skill, eyeball the output, edit SKILL.md, repeat. Slower, more informed, doesn't require eval-agent infrastructure. Use when you only care about a specific failure mode.
- **[[Skills/anthropic-skills-skill-creator]]** — Anthropic's first-party skill-creation skill. Has its own eval-and-optimize workflow; less Karpathy-flavored but integrated with the Claude ecosystem.
- **Split-testing** via A/B (two versions of SKILL.md, route requests between them, measure). Lower iteration rate but production-friendly.

## Related reading

- [Karpathy's autoresearch repo](https://github.com/karpathy/autoresearch) — the canonical seed
- [WecoAI/awesome-autoresearch](https://github.com/WecoAI/awesome-autoresearch) — curated list of autoresearch applications (GPU kernels, template engines, tabular ML, and more)
- [PM's Guide to Karpathy's Autoresearch](https://www.news.aakashg.com/p/autoresearch-guide-for-pms) — less technical, framing for non-engineers
- Source video: [Nick Saraev on YouTube (2026-03-13, 16:32)](https://www.youtube.com/watch?v=qKU-e0x2EmE) — a cleaned transcript can be archived in the catalog's `raw/notes/` folder
