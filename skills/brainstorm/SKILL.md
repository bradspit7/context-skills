---
name: brainstorm
description: "Use before any creative or feature work — new features, components, behavior changes, new projects — when requirements aren't fully pinned down. Drop-in replacement for superpowers:brainstorming (prose questions, one recommendation, no option menus, no choice-button UI). Fires on 'let's design', 'I want to build', 'how should we approach', or any build request that lacks an approved spec. Terminal state is an approved design — a spec handed to write-plan for multi-step work, or a direct implement for trivially small non-write-path work."
---

# Brainstorm — idea to approved design

Turn an idea into an approved design through short, evidence-grounded dialogue. This is a drop-in replacement for `superpowers:brainstorming`; where the two conflict, this wins.

<HARD-GATE>
No implementation skill, no code, no scaffolding until a design has been presented and the user has approved it. Applies to every project regardless of perceived simplicity — "simple" work is where unexamined assumptions burn the most time. The design itself can be three sentences; the gate still applies.
</HARD-GATE>

## Step 1 — Evidence before questions

Read the project context FIRST: CLAUDE.md, the handoff/docket layer, relevant memory entries, the code area in question, recent commits. Every question you can answer from the repo is a question you don't ask. Most "requirements questions" have answers sitting in the context layer.

Scope check while reading: if the request spans multiple independent subsystems, say so immediately and decompose into sub-projects (each gets its own spec → plan → execution cycle) before refining details of any one piece.

**A second model's own take, started now (any design longer than a few sentences, or any choice with a real cost; whenever your setup has such a tool).** If your setup has an external second-opinion tool (for example a script that hands a problem to another model), ask it for its own design before you form yours. As soon as you know the problem, and before you form a design, write it to a scratch file: the user's words, what done means, the constraints and hard limits you know, the open questions, and the evidence paths (files, docs, records) the other model may read. Put no design, lean or ranking of yours in it. Start the tool on that file in the background, asking for its own proposal, and keep reading and interviewing meanwhile. Write your own lean down before you open its answer. In a project that handles sensitive personal data, the call runs from a sealed copy of the code, without the data: keep personal names, records and data paths out of the problem file. A refusal (budget, unavailable) is one line in the design, which then says the second model's take is missing.

## Step 2 — Interview, the short way

- **Prose questions only. Never the AskUserQuestion tool / choice-button UI.** If a choice is genuinely binary, ask it as a one-line prose question with your lean stated.
- **~2-4 questions total** before you synthesize. Default to one question per message — answers reshape later questions. Batch only when the evidence has already pinned scope and the remaining 2-3 unknowns are independent (no answer would change what you'd ask next); a batch is parallel one-line prose questions about different decisions, never alternatives for one decision — that's an option menu in disguise. If you're past four, you're interviewing instead of reading evidence.
- **Ask about scope, success criteria, preferences, naming, pacing — not deep internals.** When the user defers on technical detail ("trust you", "whatever you think"), that's a green light to decide, paired with a duty to self-verify — not a prompt to keep asking. Flag only the technical forks with real scope/cost consequences.
- Don't re-ask anything the context layer already answers.

## Step 3 — Converge to ONE design

- Explore alternatives privately; present **one recommended design** with the reasoning that makes it win. Name a runner-up in a single sentence only when it's genuinely close. Never present an A/B/C menu unless the user explicitly asked for options.
- **Heavyweight fan-out** — only when the design is heavyweight (multi-subsystem, novel architecture, or the user says "go deep"; otherwise explore inline as above): run the private exploration as an orchestrate read-fan-out — 3-5 independent generate-only design alternatives (blind, no self-ranking) → name the kill-criteria for THIS design first (pattern fit, verification cost, scope/YAGNI) → independent refuters, killing only on an unrebutted criterion violation (uncertainty = a RISK flag, not a kill) → one completeness pass ("what did we miss?") before synthesis. The whole fan-out completes before any user contact — the output is still exactly one recommended design. No subagent capacity → disciplined inline pass; degrade, never abort, never a reason to skip the HARD-GATE. _(First 2-3 firings run unratified: note token cost and whether the refuters actually killed or reshaped anything; tighten the gate if it fired on a design that didn't need it.)_
- Present the whole design in one message, sections scaled to their complexity (a few sentences when straightforward; more when nuanced). Cover: shape/architecture, components and boundaries, data flow, error handling, how it will be verified. Lead with the shape; internals expand on request.
- **Show the second model's own take beside yours.** The design you present says, in a few lines: what the second model recommended, where the two designs differ or agree (name the actual choice and the constraint that decides it), and what you kept or changed and why. If it is still running when your design is ready, present it marked provisional, say its take is pending, and ask for approval once the comparison is in, unless the user says to go ahead without it; a late answer that changes the design is presented again before any build. If your tool records how an answer was used, record it (used, corrected-minor, corrected-serious, rejected).
- **Second opinion on the draft (heavyweight or write-path designs).** Where this repo's Codex workflow is installed (`codex/README.md`), write the draft design to a scratch file and start `python $HOME/.claude/codex-ask.py --kind second-opinion --cwd <repo> --prompt-file <draft>` with Bash `run_in_background`, as the last command of the launch; with another second-opinion tool, run that the same way; with none, skip this. While it runs, finish your evidence checks; present once it returns, or after about 20 minutes with a note that it is still running (fold a late answer in as a follow-up line). Check each point it raises against the real files, fold in what holds, and give the user one line: what it disagreed with and what you did about it. Then record `codex-ask.py --outcome <id> changed|nothing-new`. A refusal (budget, no reading) is one line; present without it.
- Design the **complete** approved scope. Sequencing by dependency is fine; "phase 2 later" framing is not — either it's in the design or it's cut.
- YAGNI ruthlessly. Units small enough to hold in context, boundaries clean enough that internals can change without breaking consumers.
- In existing codebases: follow established patterns; fold in targeted improvements only where existing problems touch this work. No drive-by refactors.

- **Show drafts by recipient and content, never a bare count:** when presenting outreach, email, or reply drafts for approval (whether written in files or composed directly in mail or messaging tools), show each draft's recipient and its actual content (or first lines when long) before asking for approval — never ask on a bare count ("10 drafts ready — approve?"), with no mandatory pitch table or card.

One approval round on the whole design — not per-section sign-off. Revise and re-present if the user redirects.

## Step 4 — Write the spec (when it earns its keep)

On approval, write the design to `docs/superpowers/specs/YYYY-MM-DD-<topic>-design.md` (project conventions override the location) — **unless the approved work is headed straight to Step-5 implement-directly** (trivially small, single-file, and NOT write-path / filed / matched / registered logic). In that narrow case the approved Step-3 design in this conversation IS the durable record: skip the dated file and go to Step 5, citing the approved design in the implementation commit. Write the spec whenever the work is multi-step (write-plan-bound), spans sessions, touches **write-path / filed / matched / registered logic** (no size exemption — the same carve-out Step 5 makes, whether that work routes to independent review or to write-plan), or a zero-context executor / future session would otherwise have to reconstruct the design from scratch — the file is cheap and durable exactly there. When you write it, self-review once, fixing inline:

1. **Placeholders** — no TBD/TODO/vague requirements.
2. **Internal consistency** — no section contradicts another; architecture matches feature claims.
3. **Scope** — one implementation plan's worth, or flag for decomposition.
4. **Ambiguity** — any requirement readable two ways gets pinned to one.

When you wrote the spec: commit per project law (commit yes; never push unprompted), tell the user where it lives, and ask them to flag anything they want changed — then proceed to Step 5 in the same message. When you skipped it, proceed straight to Step 5. The design approval in Step 3 is the authorization; the spec-flag ask is non-blocking, and you revise only if they actually flag something.

## Step 5 — Hand off

Multi-step work → invoke **write-plan**. Trivially small approved work (single edit, one file) → implement directly, citing the approved design — unless the edit decides what gets **written / filed / matched / registered**: write-path logic gets no size exemption; run mis-write verification and independent review on the current review ladder before committing, or take the plan route. No other skill is the successor to brainstorm.

## Self-checks (the historical failure modes)

- Asking the user something `grep` could answer — read first.
- Presenting a non-trivial design with no second-model take of its own when your setup has the tool, or one never compared with yours (the user called it a major red flag).
- Option menus / "three approaches" essays — converge, recommend, move.
- Batching questions whose answers interact — if one answer can moot another, they go one per message.
- Approval theater — one design gate, one spec gate, done.
- Offering drafts for approval as a bare count ("10 drafts ready") — show each recipient and the draft's content (or first lines) before asking.
- Designing only "phase 1" of an approved whole — design it all.
- Writing code mid-brainstorm — the hard gate is hard.
