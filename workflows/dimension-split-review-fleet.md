---
name: dimension-split-review-fleet
category: Workflow-recipe
status: experimental
tags:
  - review
  - multi-agent
  - verification
  - code-review
  - workflow-tool
source:
home: personal
license:
cost: "a review fleet per change: 1 agent per dimension + (votes x findings) verifiers; scales with diff size"
requires:
  - "[[Skills/orchestrate]]"
conflicts: []
aliases:
  - review-fleet
  - generic-review-fleet
  - workflow-review-fleet

# Workflow-recipe-specific
steps: 2
combines:
  - "[[Skills/orchestrate]]"
time-estimate: "minutes per change (agent wall-clock; ~9.5 min on a 528-line diff with 35 agents)"
---

# Dimension-split review fleet (generic, Workflow-tool-backed)

## What it is

A reusable Workflow-tool script (built on [[Skills/orchestrate]] patterns) that reviews a diff/target across several **independent lenses in parallel** (one agent per dimension), then **adversarially verifies every finding** (refute-by-default verifiers) and returns only the findings a **strict majority of the expected verifiers** explicitly decline to refute. A tie or a crashed verifier counts as refuted (a crash that *could* have flipped the verdict surfaces in `needsReverify`, never silently dropped). Returns `{ primary, secondary, needsReverify, refuted, confirmed, all }` (primary/secondary = the deduped, tiered survivors; confirmed = pre-dedup survivors; all = raw).

Reference implementation + dev/test home: the central tooling repo (where its unit tests + trial fixtures live; they are not published here). A **verbatim runnable copy is published next to this recipe** as `review-fleet.workflow.js` (in the source setup at `~/.claude/catalog/Workflow-recipes/review-fleet.workflow.js`), so any project on any machine can invoke it through the catalog's cross-machine sync — re-publish (`cp` from the dev copy) whenever the dev copy changes. It is the general-machinery cousin of [[Workflow-recipes/adversarial-mistype-reproduction-review]] — that one is the **write-path specialization** (reproduce the exact mistake a file-deciding change is meant to prevent); this one is the **general multi-lens code review** (correctness / write-path / security / reuse / tests, or any lens set you pass).

## When to use

- A code/diff review where issues can hide along several independent axes (a logic bug, a missing test, a security hole, a duplicated helper) and one reviewing pass would tunnel on one axis.
- You want findings **filtered through an adversarial gate** so plausible-but-wrong claims don't survive — the verify stage refutes by default.
- A diff large or unfamiliar enough that paralleling the review across lenses is worth the agent cost.
- **Adjudicating an *external* review** (Codex/reviewer feedback) — see **receive-review mode** below: it mechanizes the per-claim verification step of [[Skills/orchestrate]]-adjacent `superpowers:receiving-code-review` (independent skeptics check each pasted claim against the real code, free of implementer bias).

## When NOT to use

- The change is **write/file-deciding** (a matcher, attribution, an auto-registration gate, a foundational constant) — use [[Workflow-recipes/adversarial-mistype-reproduction-review]] instead; its "reproduce the mistake" framing is stronger than generic lenses for that class.
- A small, well-understood diff where a single skeptical pass (plain [[Skills/orchestrate]] Recipe 3) suffices — the fleet's per-finding verifier fan-out is overkill and, on a clean diff, mostly produces low-value coverage notes (see Trial results).
- **Production paths that handle sensitive personal data, or other high-stakes paths, from an unrelated session.** Run the fleet inside that project's own fully-gated session, not as a calibration target borrowed from elsewhere.

## Invocation

No install — it is a Workflow script in the repo. Call it with the Workflow tool:

```js
Workflow({
  scriptPath: "~/.claude/catalog/Workflow-recipes/review-fleet.workflow.js",  // catalog-local, machine-stable (or the dev copy in the central tooling repo)
  args: {
    target: "git diff HEAD in C:/path/to/repo  (or: git show <sha> in <repo> -- tell the agents exactly how to fetch it)",
    dimensions: ["lens A", "lens B"],  // optional; omit to use the 5 defaults
    votes: 3,                           // optional; verifiers per finding (default 3)
    concurrency: 6,                     // optional; max concurrent verifier agents (default 6 — the rate-limit throttle)
    retries: 2,                         // optional; retry rounds for crashed verifier slots (default 2)
    stageRetries: 1,                    // optional; auto-retries per NON-verifier stage agent — lens/parse/normalize/synth (default 1; 2026-07-05: a 529'd or thrown stage agent re-runs once sequentially before its coverage-hole/fallback path fires — the human is never the retry loop)
    reviewerAgentType: "Explore",       // optional; read-only agentType for ALL lenses (default 'Explore')
    reviewerModel: "opus",              // optional; model for review/parse/synth agents (default: explicit 'opus' pin)
    verifierModel: "opus",              // optional; model for verifier agents (default: explicit 'opus' pin)
    reviewTarget: "code"                // optional, RECEIVE mode; "code" (default) or "design" — see Receive-review mode below. Fails CLOSED on any other value.
  }
})
```

**Model routing (2026-07-01, ratified via Trial 7; explicit-`opus` defaults since the agentType-pin fix, same day).** `reviewerModel` / `verifierModel` route the two roles independently (`model` sets both); **when unset, both default to an explicit `opus` pin — NOT session inheritance.** Every fleet agent runs under a read-only `agentType` (`Explore`), and an agentType carries its own default-model pin: an omitted model resolves to the agent-type's default (measured 2026-07-01: `Explore` → Haiku 4.5), never the session model — "inherit the session" is not an available behavior, so route a specific session model (e.g. a Fable trial) by passing it explicitly. A dimension may also be an object `{ lens, model }` — a per-lens pin that wins over the fleet-wide setting, for both the lens agent **and** that lens's verifiers (the verifier prompt embeds the finding verbatim). **The default security lens is pinned to `opus`:** Fable 5's cyber classifier false-positive-refuses security-lens prompts even on defensive review (`stop_reason 'refusal'`), and a refused lens returns null — which without the pin would masquerade as a clean zero-findings pass (the script now logs a `COVERAGE HOLE` for any null lens). Custom `A.dimensions` strings carry no pin — your call. Ratified pattern on a Fable session (windowed — only while Fable access lasts): **explicitly pass** `reviewerModel:'fable'` (Fable on the 4 non-refusing lenses), security lens + all verifiers on Opus (`verifierModel:'opus'`), so no finding is confirmed by the model that raised it. **Post-Fable canonical: pass no model args** — every agent runs on the explicit `opus` default, the security pin is redundant-but-harmless, and the gate is carried by angle-diverse refute-by-default verifiers + the human apply step; prefer a different-model verifier (e.g. Codex — calibrated on one machine 2026-07-05 by a bridge health-check script and validated as a third-lineage verifier candidate; native-MCP registration is per-machine, so confirm it is present on the host before relying on it, and whether it becomes a STANDING slot is still an open decision) whenever a second strong model is available.

`args` crosses the tool boundary as a **JSON string** — the script `JSON.parse`s it (see [[Skills/orchestrate]] Recipe 5 and the rule that Workflow `args` arrive as a JSON string). The `target` is a free-text instruction the review agents act on, so make it explicit about *which* repo and *how* to read the diff (the agents' cwd may differ from the target repo — tell them to use `git -C "<repo>"` or absolute paths).

## Receive-review mode (adjudicate an external review)

Pass `review` (pasted Codex/reviewer prose) or `findings` (pre-structured) and the fleet **skips generation** — it parses the review into findings and runs each through the same verify + synthesis gate:

```js
Workflow({ scriptPath: ".../review-fleet.workflow.js",
  args: { review: "<pasted Codex/reviewer prose>", target: "git diff HEAD in C:/path/to/repo", votes: 3 } })
```

**Design-target reviews (`reviewTarget: 'design'`).** When the pasted review critiques a **proposed design/plan** rather than committed code, pass `reviewTarget: 'design'` — the **parser and verifiers** then judge the design *as implemented as written*, so "the current code doesn't do this yet" is not treated as a refutation (without the flag a design critique false-refutes). An unrecognized `reviewTarget` **throws** (fail-closed), never silently defaulting to `code`. For a *small* code-anchored design review, direct inspection is often cheaper than the fleet.

**The reviewer's proposed FIX is graded separately.** Each receive verdict carries `fix_direction` (`sound` / `reintroduces_guarded_failure` / `worse_or_unnecessary` / `no_fix_proposed` / `cannot_assess`) — a finding can be **confirmed valid while its fix is a regression** (e.g. it reintroduces the exact failure the current code's conservatism guards against). A confirmed finding whose fix was flagged carries a `fixConcern` object — propagated onto the deduped `primary`/`secondary` issue too — so you never apply the reviewer's fix verbatim on the strength of the finding's validity.

Receive mode has **no lenses**, so per-lens pins don't apply: adjudicating a **security-flavored external review on a Fable session must pass `verifierModel:'opus'`** (same classifier exposure; a refusal fails safe to `needsReverify`, but pinning avoids burning the run — Trial 7, three verifiers converged on this independently).

Verdicts map onto `receiving-code-review`: **confirmed** = candidate-valid (you decide and apply — *not* auto-act; a confident-but-subtly-false claim can still be confirmed, see Trial 3), **refuted** = reject the claim, **needsReverify** = adjudicate by hand. It mechanizes the skill's *verify-each-claim* step with independent skeptics that never saw the code being defended (no implementer accept/defend bias), at a **smaller fan-out** than generate mode (only the N pasted findings get verified — Trial 3 ran 20 agents, no rate-limit).

**Ratified as the standing tool for multi-finding external reviews (2026-07-01)** — both lineages adjudicate the discriminating fixture 6/6 (Opus: Trial 5; Fable: Trial 8, all-Fable fleet, anchoring resisted in both directions, 20 agents / 1m13s). Trial 8 also exposed + fixed a thrown-verifier retry bypass (a throwing `agent()` left an array hole that `forEach` skipped, silently bypassing the crashed-slot retry; now caught in `mapLimit` + dense-slot iteration in `verifyAll`, mutation-proven in `concurrency-retry.test.js`).

**Statistically gated (2026-07-01, Trial 9 — the standing statistical gate).** Receive mode now has a model-independent statistical eval: a 12-claim two-fixture defect distribution run 3 orderings × 3 repeats and graded into false-confirm / over-refute / refusal / missing **rates with Wilson 95% bands** (the eval lives in the central tooling repo; its generic form is [[Workflow-recipes/llm-judge-gate]]). The campaign caught and fixed **three more receive-mode defects**, each measured to zero on re-run: a **silent numbered-parse drop** (12 claims in, 11 adjudicated — now guarded by a deterministic `{1..N}` permutation proof + pinned re-parse; a bare count check provably misses drop-behind-duplicate), **identifier-substitution anchoring** (verifiers confirmed a false "`_clampi` is dead code" claim by reasoning about lookalike `_clamp01` — verifier prompts now demand the verdict be about the EXACT named identifier), and **verdict-label drift** (verifiers whose *reasons* refuted a claim set `refuted=false`, answering "is the code fine?" instead of "does the claim survive?" — the verdict schemas now carry per-field `description`s pinning the question). Final all-Fable baseline: **PASS-WITH-DRIFT — false-confirm 0/45 (Wilson 0–7.9%), refusal 0/9, missing 0/108**, over-refute 2/63 scattered.

**It is an assist, not an authority.** Trial 3 showed it could be **anchored by confident reviewer prose into confirming a *subtly*-false claim** (true observation, false consequence). **HARDENED (Trial 5, 2026-06-19):** each claim is now split into a neutral `observation` vs `claimed_consequence`, and the verifier validates the consequence separately — refuting ONLY a consequence **demonstrable-false from the code** (external-dependent → benefit of the doubt). On the Trial 3 discriminating set the final adjudication is **6/6 correct**. But Trial 5 also showed error in **both** directions before the fix (false-confirm AND over-refute on a *contested external fact* — a `str_to_var` security consequence that hinges on Godot internals the verifier can't see); the demonstrable-from-code rule mitigates but cannot eliminate this. So it stays an assist that **complements** `superpowers:receiving-code-review` (which still owns YAGNI / architecture-fit / does-it-belong judgment and the final decision). **Never auto-apply** confirmed findings; sanity-check them by hand, especially any whose consequence depends on facts outside the diff.

## The stages

**All lenses run read-only.** Every agent in the fleet — review, verify, parse, normalize, synthesize — is spawned with a read-only `agentType` (default `Explore`; override via `reviewerAgentType`). A reviewing agent needs no write tools, and a write-capable lens can "helpfully" edit the artifact it is judging (a completeness-critic on the default write-capable agent once autonomously edited a live production file mid-gate). The fleet only *reports*; you (the orchestrator) apply confirmed fixes deliberately afterward. (`Explore` keeps `Bash` for `git`/`grep` inspection, so every lens prompt also carries a baked-in read-only guard forbidding mutating shell commands — the gate is sealed at both the tool and the prompt level.)

1. **Review (parallel, one agent per dimension).** Each agent reviews the target through ONE lens only and returns structured findings (title, file, line, severity, one-line fix). Zero findings on a lens is a valid result.
2. **Verify (refute-by-default, `votes` verifiers per finding, globally throttled).** All findings are collected (a barrier after review), then **every** verifier across **every** finding flows through ONE concurrency-capped worker-pool (`mapLimit`, default `concurrency=6`) so the burst can't trip the server rate-limit. Each finding gets `votes` adversarial verifiers, each on a rotating refute angle (make-it-not-reproduce / attack-the-fix / check-the-premise), told to default to `refuted=true` when uncertain. A finding is **confirmed** only if `notRefuted > votes/2` (strict majority of the *expected* votes). Crashed verifier slots (rate-limit casualties) are **retried** in later, lower-concurrency rounds (`retries`, default 2); a slot still crashed after retries surfaces in `needsReverify`, never silently refuted. (The barrier replaced the old per-dimension `pipeline` verify — a global cap can only bound the burst once every finding is known.)

## Example

`target: "git show <sha> in <projects-root>/<game-project> -- a GDScript skill-effect redesign"`, default 5 dimensions, 3 votes → fleet returns `{ primary, secondary, needsReverify, refuted, confirmed, all }`. You then sanity-check the `primary`/`secondary` issues against the real code (each is candidate-valid, not auto-true), re-run anything in `needsReverify`, and scan `all` for anything the gate dropped that you think was real (false negatives).

## Trial results

Full, re-auditable evidence (all findings + every verifier verdict) lives in the central tooling repo's trial records (not published). **Trial 7 (2026-07-01):** first run on a **Fable 5 session** with mixed-model routing (Fable reviewers ×4, security lens + all verifiers on Opus) — dogfooded on the model-routing diff itself: 24 agents / 1.33M tokens / 5m12s, **no refusals, 0 crashed votes** at `concurrency=6`, 6 raw → 1 confirmed → 0 primary; the gate refuted 3 near-duplicate receive-mode claims on a correct code-trace.

**Trial 1 (specificity) — 2026-06-19, a game project's skill-effect redesign, 528-line GDScript diff that had already passed the project's own gate (`godot-ci-gate 187/187`, `gdscript-contract-reviewer CLEAN`).** Canonical config (5 default dimensions, 3 votes). Cost: 35 agents, ~2.3M subagent tokens, ~9.5 min wall-clock.

- **10 raw findings → 6 confirmed** (the gate refuted 4).
- **Gate calibration: good.** It refuted all 4 low-value/speculative findings — including 2 "bug" claims that were not real bugs (a design-choice quibble + a non-issue) and 2 weak reuse notes (one survived only 1/3, killed by strict majority). Strict-majority-of-3 + refute-by-default behaved as designed.
- **Specificity: strong.** 0 confirmed findings were factually wrong (strict-sense false-positive rate ~0%). **No missed defect was identified in manual adjudication — but the diff was clean, so recall is unmeasured, not proven** (see Trial 2).
- **Signal-to-noise: weak on a clean diff.** 5 of 6 confirmed were **low-severity test-coverage notes**; only 1 (medium) was genuinely worth acting on. And **2 of the 6 were the same gap** surfaced by two different lenses (write-path and tests) — the fleet did **not** dedup across dimensions.

These two weaknesses drove the dedup + low-severity tiering changes, validated in Trial 2.

**Trial 2 (sensitivity + dedup/tier) — 2026-06-19, seeded-bug GDScript fixture** (a seeded combat script, passed inline).

- **Sensitivity: strong.** The review stage found every planted real bug (inverted-armor, unsafe `str_to_var`+path-traversal, null-deref, framerate cooldown) plus 2 unplanted bugs, and **correctly refuted a mis-framed "bug"** that wasn't one.
- **Dedup: validated.** 12→9 (isolated) and 9→7 (integrated) — collapses the same gap reported by multiple lenses (the Trial-1 weakness, fixed).
- **Tiering: validated.** Real bugs → `primary`, low-value non-defect notes → `secondary`. (Edge not empirically triggered: the fleet rates real bugs ≥ medium, so a real bug never landed at "low" — the "low-sev real bug → primary" rule is design-asserted only.)
- **NEW caveat — gate fragile under load.** The verify burst (votes=3 × a bug-dense diff ≈ 85 concurrent verifiers) **reliably tripped a server rate-limit**; crashed verifiers count as refuted → **gate false-negatives** (different real bugs dropped on different runs). This is now the dominant trust-gate risk.

**Trial 4 (verify-burst concurrency cap — the rate-limit close-out) — 2026-06-19, same seeded fixture.**

- **The fix:** a global `mapLimit` worker-pool routes **every** verifier through ONE concurrency cap (default 6, below the runtime's ~14) + crashed-slot **retry**; generate mode moved to `parallel(reviews) → barrier → verifyAll`.
- **Clean run: 0 rate-limit casualties / 0 `needsReverify`** (vs Trial 2c's 40 / 14), coverage OK (exactly-one verified), all 4 real bugs in `primary`, 0 retry rounds even needed — the cap alone produced a clean completion.
- **Validated 3 ways:** unit `concurrency-retry.test.js` **18/18** (mutation-proven — no-cap and no-retry mutants each failed the right assertions); an **independent 5-lens code review** of the change found 0 confirmed defects; and the clean run above. The pure gate helpers were untouched → 13/13 regression holds.

**Trial 5 (receive-review observation/consequence hardening) — 2026-06-19.**

- **The fix:** each external claim is split into a neutral `observation` vs `claimed_consequence`; the verifier refutes ONLY a consequence demonstrable-false from the code (external-dependent → benefit of the doubt). Closes the Trial 3 false-confirm.
- **Result:** on the Trial 3 discriminating 6-claim set (4 true + 2 false) the final adjudication is **6/6** — the subtly-false "loses armor" claim refuted on merit; a security claim recovered from a first-run **over-refute** (the new failure mode the demonstrable-from-code rule fixed).
- **Three review rounds caught real regressions the green unit suites missed** (consequence-required force-refute, `A.findings` bypass, normalize count-only guard allowing drop+duplicate, missing observation-leg enforcement) — all fixed + unit-tested (`receive-consequence.test.js` 26/26). Sharp reminder that for a gate change, green tests are necessary but not sufficient — a green suite passed each of the three rounds.

**Trial 9 (statistical standing gate + three receive-mode hardenings) — 2026-07-01.** A 12-claim / 2-fixture / 3-ordering × 3-repeat campaign design (27 graded runs + a smoke run, ~1,100 agents / ~28M tokens total) turned the receive-mode eval into a rate-based gate — and each of its two FAIL rounds exposed a real fleet defect that the next round measured to zero: silent numbered-parse drop (incl. drop-behind-duplicate beating a count check), identifier-substitution anchoring, and verdict-label drift. Final all-Fable baseline: **PASS-WITH-DRIFT** (false-confirm 0/45, refusal 0/9, missing 0/108, over-refute 2/63 scattered). Deterministic floor after Trial 9: **130 unit assertions** across `gate-logic` / `receive-consequence` / `concurrency-retry` / `statistical-gate` suites.

**Verdict:** seed-tested + Trial 1 (specificity) + Trial 2 (sensitivity + dedup/tier) + Trial 3 (receive-review mode) + Trial 4 (verify-burst concurrency cap) + Trial 5 (receive observation/consequence hardening) + Trials 7–8 (model routing + receive anchoring A/B) + Trial 9 (statistical gate) — a `source_ids` **coverage guarantee**, a **`needsReverify`** state, a **global verifier concurrency cap + retry**, a **numbered-parse permutation guard**, **identifier-exactness**, and **schema-pinned verdict semantics**. **Ratified 2026-07-01 as the standing rule** (escalation-trigger threshold, per-role + per-lens model pins with the security lens → Opus, strict-majority-of-3 @ `concurrency=6`); receive mode is statistically gated and remains an assist, never an authority. Both former open calls are now closed: the Codex third-lineage verifier calibration ran 2026-07-05 (a sync project's bridge health check — Codex validated as a third-lineage verifier candidate; native MCP registered + verified live on one machine, registration per-machine), and the small-diff single-pass vs fan-out A/B landed as Trial 10 (2026-07-04). The one remaining Codex decision, whether it becomes a standing verifier slot, is still open.

## Pitfalls

- **On a clean, already-reviewed diff the fleet is expensive and noisy** — it will surface a pile of technically-true "add one more assertion" notes. Its value is concentrated in the one real gap; budget the agent cost accordingly, or gate it behind "only run on diffs that haven't been reviewed."
- **Cross-dimension dedup + exactly-one coverage guarantee** — the same gap can appear once per lens. A synthesis agent collapses these; a `source_ids` coverage check enforces that every confirmed finding maps into **exactly one** issue — a *missing*, *duplicated*, or *invented* id all force the fallback to all-confirmed=primary, so dedup can never silently drop or double-count a finding. (Presence-only was too weak — caught and fixed in review 2026-06-19.) Validated unit (13/13) + integrated.
- **Verify-burst rate-limit — fixed in Trial 4 (concurrency cap), but know the mechanism.** At votes=3 on a bug-dense diff the fleet fans out ~85 verifier agents; through the runtime's ~14-wide pool that sustained a request rate that reliably tripped a transient server rate-limit. **Now throttled:** every verifier shares one `mapLimit` pool capped at `concurrency` (default 6), and crashed slots **retry** in later rounds — the Trial 4 clean run completed with 0 casualties. Residual safety rails if a run under heavier account load still hits the limit: crashed slots retry, and any genuine residual surfaces in `needsReverify` (never silently refuted) — re-run those (or trust the union across runs). If a run still shows casualties, lower `concurrency` (e.g. 4).
- **Receive-review mode can be anchored by confident prose — in more ways than one.** A *subtly*-false claim can survive the verify gate as a true-observation/false-consequence (Trial 3), by **identifier substitution** (Trial 9: verifiers confirmed "`_clampi` is dead code" by reasoning about lookalike `_clamp01` in a sibling file), or by **verdict-label drift** (Trial 9: a verifier whose reason refuted the claim set `refuted=false` — it answered "is the code fine?"). All three are now mitigated in the script (observation/consequence split; identifier-exactness clauses; per-field schema descriptions) and measured at 0/45 false-confirms on the statistical gate — but receive-review stays an assist, not an authority: a human / `receiving-code-review` still sanity-checks confirmed claims, especially any whose consequence depends on facts outside the diff.
- **A numbered review's parse is guarded; an UNNUMBERED one is not.** The parse-coverage guard derives its expected count from the review's own `N.`/`N)` numbering — free prose without numbering has no deterministic count, so a silent claim drop there is still possible (a *null* parse — crashed/refused agent — does log a COVERAGE HOLE since 2026-07-02, so only a non-null lossy parse remains undetectable). When pasting a multi-finding review, keep (or add) the numbering. Hardened 2026-07-02: the `{1..N}` permutation proof now runs on the **initial** parse (which is told to keep item numbers), not just the pinned re-parse — an exact-count drop+split no longer passes unproven.
- **Specificity ≠ sensitivity.** A 0% false-positive trial on a clean diff says nothing about whether the fleet *catches* real bugs. Don't promote on specificity evidence alone.
- **`args` arrives as a JSON string** — the script parses it, but any sibling/derived script must do the same or every option silently defaults.
- **`target` is just text the agents act on** — if it doesn't say which repo and how to fetch the diff, agents review the wrong thing (the original build returned empty for exactly this reason).
- **The strict-majority-of-3 gate passes 2-1 splits** — a borderline finding with one substantive dissent still confirms. In Trial 1 the weakest confirmed finding survived 2/3 over a strong refutation. Read the `verdicts` on close calls.

## Alternatives

- [[Workflow-recipes/adversarial-mistype-reproduction-review]] — the write-path / file-deciding specialization (reproduce-the-exact-mistake lenses + gate-on-zero). Prefer it when a wrong decision causes a real-world mis-file/mis-write.
- A plain [[Skills/orchestrate]] Recipe 3 dimension-split review (no Workflow tool, no per-finding verifier fan-out) — when the diff is small and a single skeptical pass is enough.
- `/code-review` (built-in) — for a fast single-pass correctness+cleanup review without the multi-agent fan-out.
