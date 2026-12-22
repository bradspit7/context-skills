---
name: write-plan
description: "Turn an approved design or spec into an executable implementation plan at docs/superpowers/plans/. Drop-in replacement for superpowers:writing-plans. Use when a design is approved (usually via brainstorm) and the work is multi-step. Plans assume a zero-context executor — exact paths, complete code, and a per-task verify step drawn from the project's own verify loop."
---

# Write-plan — approved design to executable plan

Write plans a skilled developer with **zero context for this codebase** could execute: every file path exact, every code change shown, every task verified with a real command. The plan is the contract that lets a weaker model — or a future cold session — execute at full quality. This replaces `superpowers:writing-plans`; where they conflict, this wins.

**Save to:** `docs/superpowers/plans/YYYY-MM-DD-<feature-name>.md` (project conventions override).

## Before writing

1. **Spec in hand** — if there's no approved design, route to **brainstorm** first.
2. **Scope** — multiple independent subsystems = multiple plans; each plan ships working, verifiable software on its own.
3. **File map** — list every file created/modified and its single responsibility before cutting tasks. This locks decomposition. Follow the codebase's existing patterns; don't unilaterally restructure.
4. **Verify loop** — read the project's CLAUDE.md for the house verification commands. Plan steps verify with THE PROJECT'S loop, not a generic one: pytest-style TDD where that's house style; parse-validation + headless runs in Godot projects; the site's own pre-commit gate skill and link-the-changed-page habits in static-site work; `--verify` scripts where they exist. A plan whose verify steps don't match the project's reality will be skipped by its executor.
5. **Project law** — fold binding rules (branch discipline, no-push, ownership claims, sensitive-data/scope guards, append-only files) into the tasks they constrain, restated inline. The executor must not need to discover them.

## Plan header (mandatory)

```markdown
# [Feature Name] Implementation Plan

> **For executors:** run this plan with the `execute-plan` skill (coupled tasks, inline)
> or `orchestrate` (independent tasks, parallel subagents). Steps use `- [ ]` checkboxes.

**Goal:** [one sentence]
**Architecture:** [2-3 sentences]
**Spec:** [path to the design doc]
**Verify loop:** [the project's commands, copied here]
```

## Task structure

Each task: 2-5 minute steps, one action per step, checkbox-tracked.

````markdown
### Task N: [Component]

**Files:**
- Create: `exact/path/file.py`
- Modify: `exact/path/existing.py:123-145`

- [ ] **Step 1: Write the failing test / define the expected behavior**
  (actual test code or exact expected-behavior description — not "write tests")
- [ ] **Step 2: Verify it fails** — `<command>` → expected: FAIL with <message>
- [ ] **Step 3: Implement** — (the actual code, shown)
- [ ] **Step 4: Verify it passes** — `<command>` → expected: <output>
- [ ] **Step 5: Commit** — `git add <paths> && git commit -m "<message>" -- <paths>`
````

**Step 5 names its paths TWICE, and both halves are load-bearing.** A bare `git commit` commits the whole index, so anything a concurrent session staged between your `add` and your `commit` ships inside your commit — file-proven: with a sibling file staged, the bare form committed **2 files** and left the tree clean, while the `-- <paths>` form committed **1** and left the sibling still staged. The `git add` cannot be dropped in favour of the pathspec alone: a pathspec commit naming an untracked file exits **1** (`did not match any file(s) known to git`), and plan tasks routinely commit newly created files.

**Carve-out — a path with intentional partial staging (`git add -p`) must NOT use the pathspec form.** A pathspec commit re-reads the named path from the **working tree**, not the index: file-proven, with the index holding `v2` and the worktree `v3`, `git commit -- F` committed **v3** and left nothing unstaged, while the bare commit committed **v2**. So for such a path, verify with `git diff --cached --name-only` that the index holds exactly the intended set, then commit bare.

Where the house style isn't test-first (e.g., scene/asset work), steps 1-4 become: make the change → run the project verify loop → check the observable result (named explicitly: which scene, which page, which output line).

**Write-path tasks carry an independent review and mis-write check.** If a task decides what gets *written / filed / matched / registered* (a matcher, a registration/attribution gate, a foundational constant other code reads), add an explicit verification step before its commit step that reproduces the specific mis-write, mutation-tests its guard (both directions), and runs **independent review** on the diff: the executor's own review plus a deep review by an external second-opinion tool where your setup has one (on a different model than wrote the code where available), never one of the two alone (its ordinary review is enough when the task ships its own fresh tests, mutation checks and a seeded positive). When that tool cannot answer, one fresh read-only reviewer (`lean-reader`) told to refute takes its place beside a recorded review-debt entry, and the user decides before the change goes live. Plan orchestrate's write-path review fleet only on the user's yes. A green per-task test proves the data layer, not single-pass correctness.

## No placeholders — these are plan failures

- "TBD", "TODO", "implement later", "fill in details"
- "Add appropriate error handling / validation / edge cases"
- "Write tests for the above" without the actual tests
- "Similar to Task N" — repeat the content; tasks get read out of order
- Steps that say what without showing how
- References to types/functions no task defines

## Second opinion (start it before the self-review)

For a plan of more than a couple of small tasks, if your setup has an external second-opinion tool (for example a script that sends the draft to another model): once the draft is saved, run it on the plan file in the background, then run the self-review below while it runs. Present once it returns, or after about 20 minutes with a note that it is still running (fold a late answer in as a follow-up line). Check each point it raises against the real files and the spec, fix the plan where it holds, and give the user one line per disagreement: `it said X; I kept|changed it because Y`. If your tool records whether a call changed anything, record it. If it is unavailable or refuses, say so in one line and hand off without it. Skip it for a plan of one or two small tasks.

## Self-review (run on the finished plan, fix inline)

1. **Spec coverage** — every spec requirement maps to a task; gaps become tasks.
2. **Placeholder scan** — patterns above.
3. **Consistency** — names/signatures match across tasks; verify commands actually exist in this repo.
4. **Law check** — no task instructs something a project rule forbids.
5. **Write-path check** — every task that decides what gets *written / filed / matched / registered* carries its mis-write reproduction, guard mutation check, and independent review step on the current ladder; a missing one is a plan failure.

## Hand off

Commit the plan per project law, add a docket/HANDOFF pointer if the project keeps one, then recommend ONE executor in one line: **orchestrate** when tasks are mostly independent (parallel subagents, per-task review), **execute-plan** when tasks are coupled or sequential. State which and why in a sentence — don't present it as a menu.
