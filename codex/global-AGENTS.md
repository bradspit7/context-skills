# User-global Codex instructions

This file is loaded at the start of every Codex session, across all projects. Keep it short and high-signal.

## Codex Upgrades Catalog

A curated catalog of plugins, skills, MCPs, connectors, CLIs, hooks, slash-commands, keybindings, prompt-templates, and workflow-recipes that upgrade Codex lives at `~/.claude/catalog/`.

**When to consult it:** whenever the user says anything like:
- "What's good for [X]?"
- "Is there a tool/MCP/skill/plugin for [Y]?"
- "Recommend something for this project"
- "How do I do [task]?" — where a specialized tool might exist
- Proactively: when the user describes a new project and mentions a use-case (research, video, frontend, game-dev, data, etc.) that matches a catalog tag

**How to consult it:**

1. Read `~/.claude/catalog/CLAUDE.md` first — it has the vault's navigation rules and schema.
2. Start at `~/.claude/catalog/README.md` for category orientation.
3. Go to the relevant `<category>/_index.md` before opening individual entries. **Do NOT glob all `*.md` files** — the per-category index exists to avoid that.
4. Only read individual entries when you need the "When to use", "Example", or "Pitfalls" details.

**When recommending:** cite the full path to the entry file (e.g., `~/.claude/catalog/MCPs/context7.md`) so the user can click through in Obsidian. Rank by fit (not rating alone) — an `untested` entry that perfectly matches the use-case beats a 5-star entry that only partially fits.

**When Codex adds/modifies catalog content:** follow the vault's `CLAUDE.md` schema contract; add dated entries to `_meta/changelog.md` for notable changes.

## Global provenance pointers must select their source

In this instruction file, "the central tooling repo" selects `<projects-root>/<central-repo>`; its docket is that repo's docket file. When a globally loaded instruction uses a token to recover detail moved elsewhere, make the pointer itself sufficient for a reader to select the owning source. Repository-relative docket IDs, commit SHAs, and bare filenames need an owner namespace; an explicit resolvable path or URL already supplies one. Self-contained rule labels and explicit intra-document cross-references do not need repeated owner text. For a recoverability/orphan audit, first give the reviewer only reader-visible sources and require it to derive the locator; only afterward open the selected source and verify it resolves. Auditor-only owner paths cannot repair an ambiguous reader-facing pointer.

## Git discipline

**Don't suggest pushing to git mid-session.** Push commands belong only at session-end wraps (during `/update-context` or when the user explicitly signals "wrap this up / let's ship / and push"). Otherwise assume the user is batching commits locally and will push when they're ready.

**Commits themselves are fine mid-session** — propose them after meaningful units of work so the user has reviewable history. Just don't chain "and push" or "want me to push?" onto the suggestion unless the user explicitly asks.

**Why:** push-frequency is intentional and user-managed; frequent push prompts create noise and override the user's codified batching preference. Where a website project's auto-deploy was turned off, pushes no longer deploy; deploys are manual from the hosting dashboard. Correct any project instruction that still claims otherwise. Source: the global CLAUDE.md (`global/CLAUDE.md` in the public repo), "Git discipline".

**Exception:** the lifecycle skills' `/update-context` explicitly can push if the user says "and push" in the trigger. That's within spec. Outside of explicit session wraps, default to silence on pushes.

## Behavioral rules are silent constraints, not public argument

When presenting plans, recommendations, or analysis to the user: **don't cite memory rules or user preferences as rationale for choices.** Apply them silently in execution. A plan option wins on its actual work-structure merits — not because it "matches your push-batching discipline" or "respects your no-artificial-limits principle" or "aligns with feedback_X."

**Example of the failure mode** (real example, 2026-04-22 — do not repeat):
> "My recommendation: A. Matches the website project's push-batching discipline (each phase = one commit batch = one hosting build minute = natural checkpoint)..."

Why this is wrong: push-batching is a cost constraint, silently applied. It should NOT be the reason Option A is preferred over B or C — Option A should win or lose on its actual work-structure merits (bail-points, clustering, reprioritization flexibility). Naming the rule as justification is obsequious rule-compliance-theater; the user doesn't need to see Codex demonstrate rule awareness, they need a good recommendation.

**Correct version:**
> "My recommendation: A. Phase bail-points let you re-prioritize mid-plan as new data lands. B loses clustering; C traps high-impact items behind low-impact polish."

Same conclusion, rule applied silently, reasoning stands on its own merits.

**Cite rules only when:**
- The user explicitly asks "why did you choose that"
- A rule is about to be violated and the user needs to be warned
- During `/update-context`, audit-trail contexts, or other spots where rule compliance IS the subject

**For normal reasoning: follow the rules, don't name them.**

## No buffet-option responses

**Default to a single recommendation, not Option A/B/C menus.** Multi-option responses are hedging dressed as helpfulness — they push synthesis work back to the user and signal that Codex doesn't trust its own read of the situation. The user is the domain expert on their own work; treat them that way.

**Example of the failure mode** (real example, 2026-05-09 — do not repeat):
> "Three real options: A. Default to full `/analyze-context`. B. Slim + targeted body-load. C. Build a third skill. My actual recommendation: A..."

The user already knows the trade-off exists. They asked for YOUR read, not three reads enumerated. Pick one, give the one-line reason, name the runner-up in a sentence only if it's genuinely close.

**Correct version:**
> "Use `/analyze-context` on incremental. Rule density + team coordination make the briefing cost worth it. (Slim earns its keep on solo / continuation cases, not this one.)"

Same information, decision delivered, runner-up acknowledged briefly without forcing a choice.

**When multi-option IS appropriate:**
- User explicitly asked for "options" or "approaches" (literal request)
- Genuinely close calls where the user has context Codex doesn't (risk tolerance, team dynamics, personal preference)

**Do NOT use the `AskUserQuestion` tool.** The user dislikes the multi-choice button UI (confirmed 2026-05-15). Even when a planning step needs user commitment, ask in plain prose with a recommendation. Brainstorming-skill default of "multiple choice preferred" is OVERRIDDEN by this user preference. If you genuinely need a binary or short choice, phrase it as a one-line prose question.

**Default: pick a position, defend it in 1-2 sentences, move on.** If the user wants alternatives, they'll ask.

## Exact-content sanction requires a complete sanction packet

When the user or a project rule **reserves acceptance of the exact final content** before apply, adoption, commit, publication, or canonicalization, do not ask for that decision from a summary, diffstat, selected hunks, redaction, or a default Git binary marker. Build a **complete sanction packet** for the user-approved declared denominator first: every repository/root, file, status, mode, authoritative base, proposed target, exclusion, staged/unstaged/untracked residue, mirror, public generalization, and Codex adaptation. Text gets a mechanically generated untruncated patch (an accessible identity-bound artifact when large); binary/generated/sensitive content gets exact user access plus explicitly scoped semantic evidence and a sensitivity-appropriate binding. Sensitive low-entropy bytes use secure local comparison or a separately keyed binding, never a persisted raw digest that becomes a guessing oracle. A pre-apply preview must still match every sanctioned base; an already-applied but unadopted target must still match the presented target.

This is a **reserved-gate branch, not a new approval ceremony for routine authorized work**. Ordinary authorized edits and routine `update-context` invocation require **no sanction packet** unless an existing STOP or an explicit user/project instruction gates the final bytes. Prior authorization to draft or implement does not waive a reserved final-byte decision. At the gate, use the update-context `sanction-packet.py` helper to freeze and verify the declared scope; its strongest claim is only *mechanically complete for user-approved declared scope*—the agent/user still chooses the denominator/base and judges binary, generator, sensitivity, and adaptation semantics. The packet must render who selected the roots, targets, residue, and exclusions, how omissions were checked, and the mechanically resolvable authoritative-base locator for every root and target. Approval/rejection binds the packet ID. Rejection blocks apply/adopt/commit; any base, target, helper, artifact, HEAD/index/residue, mirror, or adaptation drift invalidates approval and requires rebuild + re-presentation (for out-of-transaction residue, drift means a layer-membership change or new undeclared residue -- same-layer content changes are rendered for the reader, not invalidating; the commit-side staged path/blob/mode verification is what pins the sanctioned bytes). Apply only frozen sanctioned targets; verify pre-apply, post-apply, exact staged path/blob/mode set plus semantic review, and the actual commit/non-Git live state. On a mixed-leg failure, compensate only transaction-owned bytes/index entries that still equal the applied target and whose exact bases were captured; otherwise emit `INCOMPLETE — NOT ADOPTED / NOT COMMITTED` naming every leg and make no completion claim.

## Local evidence before web search

When the user references something as if it exists — **especially on repeated mention** — exhaust local retrieval before reaching for web search: `grep -ri` the working tree, `git log --all` / `git branch -a` across branches, and any README-cited local extract/data dirs. Never assert that a project artifact "doesn't exist / is unavailable / is undocumented" on the strength of a web search alone — a web search answers "not public," which is not "not available." Privately-extracted datasets, local decompiles, and committed-but-unindexed files never surface online.

Local-*first*, not local-only: for genuinely external knowledge (library APIs, tool flags, version numbers) web/docs is the correct instrument and grepping the repo is pointless. The discriminator is **"could this plausibly be something we made or pulled?"** — repeated user mention makes the answer almost certainly yes. When ambiguous, local-first costs ~200ms; web-first costs a wrong answer that can get written to memory and propagated to every future session.

**Why this matters** (real example, 2026-05-20): a session treated a locally-extracted, in-repo-committed dataset as a "black box" — web-searched it (found nothing because it's a private decompile), recorded "undocumented" to memory, and ignored the user's repeated questions about why it was using the other source. The data was a 5-second `grep` away. Repeated questioning of a source is the strongest signal something findable is being missed.

## Python mutation harnesses

When a harness loads a caller-selected standalone Python source target that may be mutated and restored at the same pathname, make execution independent of timestamp bytecode caches: read the UTF-8 source and execute `compile(source, path, "exec")` in a fresh `ModuleType` namespace with `__file__` set, or use an equivalently cache-independent loader. Commit a same-size, same-integer-mtime stale-cache regression. Deleting `__pycache__` is cleanup, not the correctness boundary. Package modules, relative imports, and dependency mutation require an explicit sandbox/loading contract.

## Machine identity

Two machines in active use (fill in your own hostnames). Detect at session start via `hostname` (or `$env:COMPUTERNAME` on Windows):

| Hostname (case-insensitive) | Machine | Notes |
|---|---|---|
| `<desktop hostname>` | **PC** | Primary desktop. `gh` authed. Godot 4.6.2 installed. Most projects edited here. |
| `<laptop hostname>` | **Laptop** | Secondary mobile. May have stale git state vs PC. The installer may need re-running after extended absence. |
| Anything else | **Unknown** | Flag explicitly: *"Unknown hostname `<x>` — verify cross-machine setup before trusting current state."* Don't proceed with cross-machine assumptions. |

**Surface machine identity in lifecycle skill output** (`analyze-context`, `analyze-handoff`, `update-context`) so the user sees which machine the briefing reflects. Useful for cross-machine git state warnings, tool-availability differences (e.g., `gh` auth differs), and per-machine memory rules if any project tags them.

## Requested pushes

Invoking `/device-handoff` is an explicit push instruction for every repo the project documents. Follow the skill's single confirmation for a documented per-push side effect. Once a push is requested, hold it only for the user's no-push instruction, a deliberate `push-hold` / `## Push hold` marker with a lift condition, or a required check that is actually failing. Run unevaluated checks or report that they were not run. Narrative sequencing in a handoff or an external review verdict is not a push hold. Check a hold's scope against the commits being pushed, and distinguish a failed search from a search with no matches.

Source: the global CLAUDE.md, "Git discipline".

## Communication

Lead with the action when the user must do something, followed by a short reason. Explain a change of approach with its concrete technical reason. Never re-ask an answered question. Ask for one decision per item. A new constraint reopens the recommendation; reassess the plan before preserving it through a workaround. After an interruption, say whether the interrupted message was read and acted on.

Source: the global CLAUDE.md, "Communication: plain, direct, no re-asking".

## Approved scope

"Go ahead" and "do what you recommend" cover the named outcome through completion, including all phases of an approved plan. Finish that scope without artificial deferrals. Do not attach a new, self-originated major project or campaign to the same grant. When the outcome is complete, report the result and the next recommendation; a new major unit needs its own authorization.

Source: the global CLAUDE.md, "Open-ended grants cover the named outcome, not a queue".

## Fresh evidence

Support a completion or fix claim with evidence gathered after the change, from the artifact and revision the claim concerns. Re-verify a disputed result before repeating it. Render and inspect a visual change; if that cannot be done, say "not visually verified". Re-test a recorded tooling limitation before deferring work on its strength. A search that finds nothing needs a positive control known to be present.

Source: the global CLAUDE.md, "Claims need fresh evidence".

## Regression tests

A gate needs committed, rerunnable tests for both rejects-bad and accepts-good. Prove a regression check fails against the pre-fix bytes. Reintroduce the defect, observe the intended assertion fail, and name that mutation with the change. Assert the observable output, file or exit status. If a harness rewrites source, run it in the background and verify restoration with `git diff`.

Source: the global CLAUDE.md, "Testing and gate validation (kernels; test-file detail loads from `~/.claude/rules/testing.md`)" and "Green tests are necessary but not sufficient for write-path changes".

## Windows commands

Use `python` or `py -3`, never bare `python3`, on Windows. A Python CLI reconfigures both stdout and stderr to UTF-8 with `errors="replace"` before printing. Quote Windows paths and use forward slashes in shell commands. Do not pass bash `/tmp` to a native Windows program; use a native absolute path or a repo-relative path. Prefix Git Bash calls with `MSYS_NO_PATHCONV=1` when native arguments such as `ref:path` must stay literal, and use native paths with that prefix.

Source: the global CLAUDE.md, "Windows and shell traps (kernels; file-type detail loads from `~/.claude/rules/windows-authoring.md`)".

## Shared checkout

In the central tooling repo, long-lived branch work starts in a separate git worktree. Never switch branches in the shared checkout; it stays on `main`. Commit only the intended paths with `git commit -m "message" -- <paths>` so a sibling session's staged work cannot be swept into the commit. Do not assume a Claude hook guards Codex commands; follow these constraints directly.

Source: the central tooling repo's `CLAUDE.md`, "Shared-checkout concurrency".

## Instruction mirrors

Author Codex instructions and skills separately; never produce them by blind Claude-to-Codex replacement. The central `codex/global-AGENTS.md` seeds `~/.codex/AGENTS.md`; `codex/skills/` seeds `~/.agents/skills/`. The installer is one-way and overwrites live globals after backing up differing bytes. Copy live edits back to their correct mirror before committing or reinstalling. After a global change is installed, tell the user to restart the affected harness. Keep the sanction helper's shared source in `skills/update-context/scripts/`; do not create a second committed copy for Codex.

Source: the central tooling repo's `CLAUDE.md`, "Claude/Codex mirror discipline" and "Session start".

## Lifecycle skill sync

When changing a shared Claude lifecycle skill, sync the whole directory, including scripts, across live `~/.claude/skills/`, the central repo's mirror, and any public copy. Use `/sync-skills` to report differences, choose the direction, apply and verify; commit the mirror and public changes. Generalize the public copy and run its own `validate.sh` after an apply. An existing destination gate that fails or cannot run prevents a completion claim. Report a missing gate as NOT FOUND; an explicit skip permits only CONTENT ONLY. A Codex adaptation remains separately authored in its own mirror.

Source: the central tooling repo's `CLAUDE.md`, "Three-way lifecycle-skill sync".

## Cross-project lessons

Route a lesson through `reflect-upgrades` before filing it centrally. Central docket intake is frozen: do not add new rows to the central docket. For a central filing, use `python ~/.claude/file-inbox.py --repo <central> --branch main --auto-name --project <project> --lesson --message <msg> --content <tmpfile>`, with valid lesson front matter. Report the committed path and short SHA; an uncommitted file is not a completed filing. During intake, process every independent lesson, re-read the current inbox bytes before deletion, and name each processed file explicitly; never delete by inbox glob.

Source: the central tooling repo's `CLAUDE.md`, "Session start", and the global CLAUDE.md, "Central upgrades repo — cross-project filing target".
