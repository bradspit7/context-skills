---
name: brainstorm
description: "Develop an approved design for a new project, feature or behavior change when the requirements are still open. Use for /brainstorm, design discussions and builds without an agreed design."
---

# Design in Codex

Read and follow the current `~/.claude/skills/brainstorm/SKILL.md` in full on every invocation. Use its evidence, questions, design, spec and handoff rules. Apply Codex's project instructions and tools as follows.

- Resolve questions from project evidence first. Ask only unresolved decisions in plain prose. Give one recommendation and require design approval before implementation. Honor approval already given.
- For Step 1's independent take, give a fresh read-only helper the problem file only (no design, lean or ranking of yours), record your own lean before reading its answer, and compare the two in Step 3 as the shared skill says. Never call `codex-ask.py` from Codex.
- Use Codex orchestrate for the shared heavyweight design exercise. For the separate second opinion in Step 3, give a fresh read-only reviewer the draft and evidence before presenting the design. Keep the shared thresholds, timing and refusal handling. Check disagreements against the project and explain their disposition. If capacity is unavailable, follow the shared fallback and disclose the gap. Never count self-review as independent or launch a paid external call from the Claude recipe.
- Use Step 4's spec rule and keep the write-path exception even for a one-file edit. Route planned work to Codex write-plan. Only Step 5's direct route may skip planning. Continue within the approved scope. Designing alone authorizes no publication or delivery.
