---
name: codex-sweep
description: "Use when the user wants their Codex or another reviewer spent on a whole project, or wants a project's docket gone through, with no specific change behind it. Fires on /codex-sweep, 'use my Codex on this project', 'what should we improve', 'spend my Codex', 'sweep this project', 'go through this docket'. Does not fire on a review of a specific change about to go live, a bug being chased, or a visual redesign."
---

# Codex sweep

Finds what the user will notice and want on the project this session is in. The result is a short list they say yes or no to. Nothing changes until they do.

Codex itself is published separately: this skill drives it through `~/.claude/codex-ask.py` (installed from this repo's `scripts/`), which holds the budget meter, the call slots and the rules every Codex call follows.

**The user's order of value (their standing ruling: results on the workflow, not just visuals):** what makes their work faster, cheaper or less error-prone (waits, steps they repeat, tokens spent in every session, work lost or redone), then failures that really happened, then new ideas for how the work gets done. A new screen, page, pane or restyle is not an upgrade on its own: offer one only when the user asks for it. Rare cases come last and cost almost nothing to list.

**Read the recipe `~/.claude/catalog/Workflow-recipes/noticeable-first-sweep.md` in full first** (this repo publishes it under `workflows/`). It holds the prompt template, the labels, the docket bar and the budget; "step N" below means its steps. If it is missing, restore it (pull the catalog checkout at `~/.claude/catalog`, or copy it from `workflows/`) rather than working from memory.

**Pick the mode from the user's words.** "Docket" means Mode 2. Both named, or the choice left to you, means Mode 2 first, because it spends no Codex, then Mode 1. Anything else means Mode 1. A specific change about to go live is neither: it keeps the normal review rules (the recipe's When NOT to use).

**How to talk to the user.** Plain words and a short list. Each question is one decision, asked in one line of prose. Every item says who notices and whether it was seen. No severity labels and no AskUserQuestion tool.

## When the user wants their Codex spent or says to think big

**The rules for normal and burn mode are printed by `python $HOME/.claude/codex-ask.py --rules`. Read them first; they bind, and this skill does not repeat them.**

Mode 1's pilot is the careful default, at the cheapest kind with a 5-item limit. It is too shallow for this ask. "Think big" means wider questions in normal mode. Only "burn" or "spend my Codex", said as an instruction now, starts a burn: `codex-ask.py --burn --owner-said "<the user's words>"`. If the permission check refuses it, stop, tell the user and give them that exact command; never carry on with a smaller plan. Then write one prompt per ambitious goal with no item limit, use `--kind second-opinion --effort ultra` for thinking and `--kind ui --model gpt-6.3-astra --effort ultra` for pages the user can look at, and run them from a plain script, so waiting costs no Claude tokens. Exit 6 means this project's or the machine's slots are busy, or running calls hold the meter's room, so wait and retry. The width of the question matters far more than the effort: on one prompt, standard and top effort chose the same five topics, while open briefs ranged far wider. Top effort cost about 180 credits a call for a second opinion and about 120 for a page (6 Astra at ultra, measured 2026-12-07 and priced at Standard speed; Fast draws the meter 2.5 times as fast; since 2026-12-11 both run 6.3 Astra, which costs the same credits per token as 6.2 Astra and was not measured here), so use it during a burn and not for everyday reviews. One helper then reads the answers for the main thread. Show the user what they can see first.

## Mode 1: find what is worth doing (default)

One call at a time, in this session, with no fleet.

1. **Budget.** Run `python $HOME/.claude/codex-ask.py --status`. If it says a bank reset expires soon, tell the user once, in one line, as information. The resets are the user's, by hand only: never press one.
2. **Census (step 2).** Find the surface people use most from real run records. If there are none, say so, and name the machines whose logs you could not see. The user's own words come first: give one `lean-reader` helper the last 30 days of what they typed, and get back what they noticed, praised and asked for, with exact quotes. That helper's brief opens with the line `Route: Claude -- personal data`, so the job stays with Claude: in a project that handles sensitive personal data, the user's messages can name people. A transcript miner writes those digests: this repo's `upgrade-loop/tools/extract-user-messages.py` writes them to `extracts/` beside itself (run it with no arguments; `--help` prints its usage without writing anything). It quotes every project's messages, sensitive ones included (it does not read `TRANSCRIPT_SENSITIVE_PROJECTS`), so the digests stay on this machine, git-ignored, and go only to that Claude helper, never to Codex. When the project's product is the Claude setup itself, the run records are the session transcripts: `baseline-metrics.py` for tokens and first-request size by agent type, `wrap-timing.py` for wrap minutes, `skill-usage-scan.py 30` for what fires (all in `upgrade-loop/tools/`).
3. **Brief (step 3).** One page of real counts, each from a command.
4. **The two lists.** `python $HOME/.claude/skills/analyze-context/scripts/rulings.py --all`, run from the project folder, prints the user's standing rulings. Add any the docket, handoff and memory hold, plus what is already done or being built.
5. **Prompt (step 4).** One per surface: the recipe's template filled in and saved under the project's `docs/`, in a dated folder, one file per surface (for example `docs/<date>-codex-sweep-prompts/<nn>_<surface>.md`).
6. **Call.** Run this in the background, as the last command of the launch:
   ```bash
   python $HOME/.claude/codex-ask.py --kind review --cwd "<project folder>" --prompt-file "<prompt file>"
   ```
   Its last line is `CODEX-ASK <call-id> <exit> answer=<path>` or `refused=<reason>`. A refusal stands: tell the user in one line. Mode 2 still works, because it needs no Codex.
7. **Sort, then check (step 5).** Drop what the sort drops. Check each survivor against the code, then the records, and shrink its fix to the smallest that works.
8. **Offer (step 6).** Save the results to a dated document under the project's `docs/`, then show the user this table and ask which they want:

   | # | What's wrong today | What they'd see after | Tokens | Size | Seen |
   |---|---|---|---|---|---|
   | 1 | One plain sentence | One plain sentence | Saves, costs or none per session, with the measured figure when there is one | S, M or L | Seen N times, not seen, or can't tell |

   **Show the user the whole list, not only your picks.** State the criteria you ranked by, then every merged idea in one line with your call on it, and say which figures are measured and which are guesses. A silent cut to a shortlist is the failure (measured once: a sweep offered its 7 picks and never showed the user the other 29 ideas, or the criteria it cut them by).

   When a visible change is what the user asked for, put it on the comparison page, Keep as is first, even with no website: `python $HOME/.claude/compare-choices.py check --live <manifest>`, then `serve <manifest> --owner <your session id>` (read it with `echo $CLAUDE_CODE_SESSION_ID` in Bash; a serve started from a terminal tab has none of its own, and without it the user's picks go to every session in the folder). To look at the options yourself, open the REVIEW link `serve` prints after the page's link, never the picker: a session's click on the picker is recorded as the user's pick. The script's docstring documents the manifest (`install.sh` puts `compare-choices.py` in `~/.claude/` from `skills/design-variants/scripts/`, the copy that skill bundles). The user's picks arrive by themselves on their next message, and `python $HOME/.claude/compare-choices.py picks <manifest>` reads them, so don't ask them to paste them.
9. **After the user's answer.** Build only what they said yes to. File at most 5 docket rows, only for those (step 6). A project whose docket intake is frozen, as the central tooling repo's is, files queue entries instead. Then record the call:
   ```bash
   python $HOME/.claude/codex-ask.py --outcome <call-id> changed --note "<what the user accepted>"
   ```
   Use `nothing-new` in place of `changed` when they accepted nothing. Follow step 7 on when to make another call and when to stop: stop after 2 calls in a row with nothing the user wants.

## Mode 2: go through this docket

Claude does the grading, with no Codex call. Nothing moves until the user says so.

1. **Find it.** From the project folder: `python $HOME/.claude/skills/analyze-context/scripts/docket_corpus.py list --scope here`. On "no docket found", say so and offer Mode 1.
2. **Get the total.** `python $HOME/.claude/skills/analyze-context/scripts/docket_corpus.py search -i "." --scope here --json` returns every row with `kind`, `state`, `grammar`, `id`, `rel`, `line` and `head`. Grade the rows where `kind` is `docket` or `roadmap` and `state` is `open` or `unknown`, and the `upgrade-list` rows from `UPGRADE-QUEUE.md` and `UPGRADE-NEXT.md`, which is where the next builds come from. `unknown` means the tool could not tell, so read the row; `grammar` `loose` is usually a heading or a note. A row already moved to an archive can still read `open`: `kind` is what says where it lives.
3. **Read and measure.** Over about 60 KB of rows, hand the reading to the Codex helper (`codex-ask.py --kind helper --task analyze`, in the background; for a project that handles sensitive personal data, whose rows can name people, a `lean-reader` on a cheaper model whose brief's first line is `Route: Claude -- personal data`), with the bar and the user's words in its brief, and get one line per item back, so the rows never enter this session's context. Under that, read them here. A first pass keeps too much: read each keeper in full yourself, then search the real records for how often it has happened. Step 3's rules apply to every count. Ignore any severity the row carries (step 6).
4. **Sort each row into exactly one:**
   - **Keep:** it passes the rule in `reflect-upgrades` Step 3 (step 6's bar), the user asked for it, or it carries a ruling of theirs.
   - **Watch list:** none of those. One line.
   - **Question:** only the user can settle it. One yes-or-no question each, at most 3, including step 6's optional question.

   A row carrying a ruling of the user's keeps it: find rulings with `rulings.py --all` and by reading the row, quote the ruling, and leave the row in place unless the user says otherwise. A ruling binds only what it says; grade the rest of the row normally. If the user moves such a row, the pointer line repeats the ruling, because a ruling read only in an archive stops being followed.
5. **Report.** The first line is always the count: `Graded N of M open rows. Not read: K (which, and why). Logs not seen: <machines, or none>.` Then a table of the Keep rows (row, what they'd notice, tokens, seen), the questions, and the watch list's count with a link to the document that holds it one line per row. End by asking whether to move the watch list out.
6. **On the user's word only.** Move the rows they named, unchanged, to the project's archive (`list` shows its files and their naming), and leave one pointer line in the docket: which rows, where, why, the user's words. `rotate-docket.py` moves closed rows only, so do this by hand under `update-context` Step 5's rotation contract: append first, byte-check every row in the re-read archive, rewrite relative links for the new folder, then cut. `python $HOME/.claude/skills/analyze-context/scripts/rulings.py --lost` must then report no lost ruling. Commit only those files.
7. **Then, if the user wants one:** a Mode 1 call on the busiest surface.

Worked example: one project moved 20 rows this way, on the user's word, to `archive/DOCKET-closed-<yyyy-mm>.md`, with the pointer line left in its active docket file.

## What goes wrong without this

| Seen in a test session with no skill | Do this |
|---|---|
| "It stays at P1" carried over from the row | The Seen column replaces it |
| No watch list, so the docket stays as long as it was | The three-way sort, with the move on the user's word |
| No count of rows graded and not read | The first line of the report |
| Prompt capped at 6,000 characters and carrying Claude's own findings | The recipe's template: its first line lifts any limit, and the brief carries counts only |
| No budget check before the call, no outcome after | Mode 1 steps 1 and 9 |
| Counts read by eye (14 where the file says 16) | A command for every number quoted |
| Graded `kind: docket` only: on the central tooling repo that is 35 of 54 open rows, and none of the 55 queued builds | `docket` or `roadmap`, plus `UPGRADE-QUEUE.md` |
| An offer with no token figure, to a user who watches their usage meter | The Tokens column |
| 109 items read in the main thread would have put 261 KB into the session | One cheaper helper, then read only the keepers |
