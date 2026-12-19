---
name: reflect-upgrades
description: "Review substantive session learnings for tools, skills, hooks, commands, connectors or rules. Use for /reflect-upgrades, during a Codex wrap, or before filing a cross-project lesson."
---

# Reflect on improvements from Codex

Read and follow `~/.claude/skills/reflect-upgrades/SKILL.md` at invocation. The shared procedure governs Steps 1–4 and 6, including the evidence and filing rules summarized below. Use Step 5 for eligibility, existing work, review and closing safeguards; its text is in `~/.claude/skills/reflect-upgrades/build-step.md`, so read that file whole before choosing, starting, checking, landing or parking a build. A reflection alone grants no authority for a new build, paid call or landing. No candidate means no build.

Never land a build while closing or start one at a wrap or departure. Follow the shared Step 5 disposition for each existing job this session owns, including preserving a Codex build still writing. Keep required Claude checks independent of Codex. Never certify your own work.

## Step 1 — Gather actual evidence

Use this Codex conversation, task outcomes, git history and working files. Include corrected mistakes, repeated friction, prior decisions and evidence of successful reuse. Distinguish work this session did from earlier sessions and unverifiable claims. For a reasoning miss, complete Step 2 before the shared append-only `SELF-AUDIT.md` procedure. Do not assume a Claude hook fired.

## Step 2 — Find existing remedies

Run `python "$HOME/.claude/skills/reflect-upgrades/scripts/capability-index.py" query "$mechanism"` for each distinct problem. Then search every project's docket, the central row bodies, pending filings and upgrade lists with `python "$HOME/.claude/skills/analyze-context/scripts/docket_corpus.py" search -i "$terms" --scope all`, using two or three terms for the mechanism. Check the relevant catalog indexes. Verify likely matches in the owning files and honor existing rulings. Treat a failed search as incomplete and check a known item before concluding there are no matches.

Record central matches through the ledger. Never edit a central docket or a pending inbox filing to add a sighting. Record project matches in the owning project.

## Step 3 — Filter (the anti-noise gate)

Finding something true does not mean owing it a build. Every candidate goes through:
1. **The rule** — recommend a build when the change has a credible, worthwhile benefit to real work,
   the fix can actually deliver that benefit, and a simpler response wouldn't do the job better.
   Answer three questions in plain words, from evidence already in the entry: *What real work improves,
   and what's the evidence?* *Why is this fix worth its full cost?* (could removing or simplifying
   something do it instead?) *How does an ordinary request get the benefit?* (a result someone would see,
   not just a new warning, a passing test or a sentence in a skill). Machinery is judged the same way.
   Do not invent work to look productive. A true lesson that fails is noted, not dropped (Step 4).
2. **Target project alive** — a remedy aimed at a discontinued project is dead work; any platform kernel
   in it still routes (a).
3. **The five fields are the build spec, not the test** — a lesson that passes names its current
   behaviour, implementation target, expected improvement, recurring cost and acceptance check, so a
   future session can build it.

## Step 4 — Route and file

Apply the shared first-match ladder, ownership rules, routes a–d and global rulebook threshold. For route b verify the actual second row with `docket_corpus.py state <project> <id>`. Keep sensitive incidents at mechanism level. Use the shared front matter and atomic `file-inbox.py --lesson` procedure for a new central filing in the central tooling repo. Central roadmap intake is frozen. A central filing needs a committed inbox path and short SHA.

Follow the shared entry form for all three lists, including `- **Better because:**` in plain words,
`- **Partial:**` when work is parked, and the optional `- **Needs own session:** <why>`.
- `UPGRADE-QUEUE.md` is the build list. File order is build order. The user's picks lead
  unless something is seriously broken right now. Use the shared priorities for the rest. That holds
  mid-session too: a new lesson takes its place in this order and is the next build only if it lands
  first. An entry moved down to make room is never the one being built.
- `UPGRADE-NEXT.md` is up next, in order. A lesson that passes the rule goes here, or into
  `UPGRADE-QUEUE.md` at its place if it beats what's there. A full list sends it here or to notes unless
  it beats an entry there, which then moves down here, and one that would land last always comes here. An
  empty `UPGRADE-QUEUE.md` with entries here moves the top
  one up, and that entry goes through the same rule.
- `UPGRADE-NOTES.md` is recorded, not owed a build: anything else, findable, with a one-line reason.
  Another sighting adds a date and is a reason to look again, not automatic approval.

An entry with the `- **Needs own session:**` bullet, or whose target a helper may not touch in a project
with live external writes or sensitive personal data (its live runners, write clients, personal-data or
secret guard, git hooks, harness
settings or config files), is not started by a helper, and "first" means the first entry a helper may
build. A briefing names it and offers it as its own user-started session (a session whose whole task it
is), or it moves to the project's docket so it stops using a list slot.

Record every surviving lesson in its assigned home. A handoff summary alone cannot replace a filing.

## Step 5 — Existing work and authorized builds

Apply the shared constraints above. Distinguish built, adopted and confirmed. Leave any unavailable check pending.

## Step 6 — Report and record the result

Use the shared outcomes and honesty labels, one plain line per lesson with any user action first. Link real receipts. For each actual reflection, including a zero result, run `python "$HOME/.claude/upgrade-ledger.py" record` with the shared arguments. Select the strongest outcome and tag each reference with its actual scope. Use `wrap` from update-context, `nudge` only for an actual nudge and `manual` otherwise. Use the actual thread ID for `--session` when available. Never invent a Claude session.

Follow shared Step 6 for later events, including `--event recurrence` if a deployed remedy failed. A failed filing or missing ledger remains incomplete.
