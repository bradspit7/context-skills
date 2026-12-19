---
name: noticeable-first-sweep
category: Workflow-recipe
status: experimental
tags:
  - audit
  - review
  - codex
  - ux
  - cost-control
source:
home: personal
license:
cost: "a pilot of 1-2 Codex calls (0-3 points of weekly quota) plus one Claude pass over the logs; no fleet"
requires:
  - "[[MCPs/codex]]"
conflicts: []
aliases:
  - useful-sweep
  - codex-sweep

# Workflow-recipe-specific
steps: 7
combines:
  - "[[MCPs/codex]]"
  - "[[Workflow-recipes/prior-grounded-upgrade-sweep]]"
time-estimate: "30-60 min for the pilot, including the user's answer"
---

# Noticeable-first sweep

## What it is

How to spend a reviewer's budget (Codex or anything else) on an open-ended look at a project, so the result is things the user wants and not a pile of rare edge cases. Input: a project with real run records. Output: at most 5 items, best first, each saying what a person sees today and what they would see after.

Order of value, from the user (they wanted results on their workflow, not just on visuals; this replaced an earlier order): **what makes the work faster, cheaper or less error-prone** (waits, wrong or confusing words, repeated hand steps, tokens spent in every session, work lost or redone), then **failures that have really happened**, then **promises the code breaks in normal use**, then **new ideas for how the work gets done**. A new screen, page, pane or restyle is not an upgrade on its own: offer one only when the user asks for it. Rare cases come last and cost almost nothing to list. The user sees every merged idea and the criteria used to rank them, never only a shortlist.

Run it with `/codex-sweep` (`~/.claude/skills/codex-sweep/SKILL.md`). The skill walks these steps and adds a second mode that grades a project's open docket rows against the bar in step 6. This recipe holds the rules; the skill points here.

## When to use

- "Spend my leftover Codex usage", "audit this project", "what should we improve", any sweep with no specific change behind it.
- Periodically on a tool people use every day.
- "Go through this docket": the bar in step 6 applied to rows already filed, with no Codex call needed for the grading.

## When NOT to use

- **Reviewing a specific change, above all one about to go live on a write path.** Rare cases matter there, because the next run is the first. Use the rung rules: `codex-ask.py --kind review` on sub-contract work, [[Workflow-recipes/dimension-split-review-fleet]] on contract and write-path surfaces. This recipe does not relax those.
- A bug you are chasing: `superpowers:systematic-debugging`.
- New directions from the project's own vision docs: `/opportunity-scan` (reuse it for the ideas half; give it the focus "what the user sees").
- A visual redesign: `design-variants`, or `critique` and `audit` for a Claude-side look at a screen.

## Install

`~/.claude/codex-ask.py` working on this machine, plus the `codex-sweep` skill as the way in. No fleet.

## Invocation / Usage

1. **Write the goal as an outcome, in one sentence.** "Use up quota" is not a goal. If quota really is expiring, see the burn rule in step 7.

2. **Census: what is really used?** Start with what the user typed in the last 30 days: their complaints, praise and requests are the most direct evidence of what they notice, and one cheap read-only helper can pull them out with exact quotes. Then, with no model needed, for each tool or route, from run logs: last real run, runs in the last 30 days, who reads the output. Leave out anything idle for 30 days or being retired. If you cannot tell, ask the user one question. Say which machines' logs you could not see. **If the project has no run records, say so**, write the brief from what does exist (its screens, docs and what the user has reported), and let every item's seen column read "can't tell". One measured prompt did this: the station machines' logs were not on the machine running the sweep, so the prompt said there were no usage counts.

3. **Reality brief, one page, no names and no secrets.** Claude reads the real records and counts: what failed and how often, what people did by hand more than once, how long runs take, what the run prints for a person, and the promises the tool makes in docs and on screens. **Count with a command, not by eye** (two test sessions read the same short log and each miscounted the refusals in it). **Prove each search can find a known real case before trusting a zero. Read 3 raw hits of any count you will quote**: in the measured run, one first join reported several cases that were really none, and one regex had dozens of false hits. **Count by run as well as by row:** one measured brief reported dozens of search failures that were all one short run on one night, and the reviewer proposed a fix for what looked like a repeating fault.

4. **Pilot: 1-2 calls on the surface the user sees most.** Use the cheapest kind that works, at default effort. Measured per call: `review` xhigh 0-1 points, `review-deep` xhigh about 1, ultra about 3, with no sign ultra paid for itself. Prompt:

       Review. Don't character limit yourself.
       READ-ONLY. <the project's no-run and no-open rules>
       GOAL: <one sentence>
       WHO USES THIS: <the census line>
       WHAT ACTUALLY HAPPENS (counts from real logs; nothing else here is evidence): <the brief>
       ALREADY DONE, do not propose these again; say where you disagree: <shipped or under way, with where to read it>
       USER RULINGS, do not propose against them: <the user's decisions, in their words where you have them>
       CODE: <files>
       WRITTEN PROMISES to check against the code: <quoted, with file>

       Tell me, in this order:
       1. What would the person using this notice and want changed: a wait, a confusing or wrong
          word, a number that misleads, a step they repeat by hand, tokens spent every session with
          nothing to show for them, or something it could do that they would be glad of. New ideas
          are welcome. Say what they would see afterwards.
       2. For each failure in the counts above that a code change could reduce: why it happens and
          the smallest change that would stop it.
       3. Any written promise the code breaks in ordinary use.

       Rules:
       - At most 5 items, best first. Fewer is fine. "Nothing worth changing" is a good answer.
       - Each item gives: what the person sees today (file:line) / what they would see after /
         tokens per session: saves, costs or none / effort S, M or L / "seen" with the count from
         above, or "not seen".
       - Leave out anything that needs a vendor reply nobody has seen, a typo, a crash, a race or
         an unusual combination, unless the counts show it. List those at the end as one line each,
         at most 5, with no detail.
       - No severity labels.

   Fill ALREADY DONE and USER RULINGS from the project's docket, handoff and memory before the call. Without them a reviewer proposes settled work again.

   Do not ask: "can X happen here?", "can this test fail?", "is this docket row still real?". Measured on 62 points: those three shapes took 55 points and produced nothing the user valued. "Does the code keep this written promise?" took 7 points and produced both things the user did value. (From the measured project's sweep post-mortem, its table of which prompt shapes earned their quota: 42 + 8 + 5 against 7. The points are measured; which shape each call belongs to is that session's judgment.)

5. **Sort before you verify.** Label each item by what must be true for it to matter: False today / Ordinary use / Seen in the records / Rare combination / Vendor reply never seen / Operator slip / Crash or race / Unreachable / Test gap / Dev hygiene. Drop the rest first, then byte-check and search the logs only for what is left. The measured run verified all 204 first, and the checking cost more Claude tokens than anything else. **The reviewer's "not seen" means only "not in the brief":** Claude checks those against the records too, because two "not seen" items in the measured pilot had plainly happened. **Check what is left against work already under way** (open branches, other sessions) before offering it: the brief cannot tell the reviewer about a screen being built that night. **Check each item against the code, then against real records, before offering it, and offer the smallest fix that stops the problem, whatever fix the reviewer proposed** (both measured under Pitfalls).

6. **Offer a short table, then apply the docket bar.** One row per item: what's wrong today / what they'd see after / tokens: saves, costs or none per session / size S, M or L / seen N times, not seen, or can't tell. A change a person would see goes on the comparison page (`python ~/.claude/compare-choices.py serve <manifest>`, Keep as is first), not pictures in chat. Nothing is built until the user says yes. Results go in a document in the project first; a docket row comes only after their yes.

   A docket row or list entry must pass the rule in `reflect-upgrades` Step 3: **a credible, worthwhile benefit to real work, a fix that can actually deliver it, and nothing simpler that would do the job better.** Evidence is something the user asked for, a step they repeat, a failure that happened, or a serious risk someone has shown is reachable. Being true is not enough, and neither is a saving only on a rare path.

   Something that doesn't pass goes in `UPGRADE-NOTES.md` or the sweep's report, findable, not owed a build. Optional, as one yes-or-no question and never a row, at most 3: whole-run harm that cannot be undone, plus a precedent of that class in the records, plus a fix of about 10 lines. The default answer is no.

   **Labels.** No P1/P2/P3 or "critical". Each item carries "who notices, and when" and "seen N times / not seen / can't tell". A reviewer's severity is ignored. "VALID" is not a status: true of the code is the start of the question, not the answer.

   **Growth limit.** At most 5 rows per sweep, one per item that cleared the bar and that the user said yes to. Never one row per call, and never letter every finding into a row. Everything else goes in the sweep's report as a one-line watch list, outside the docket.

7. **Budget and stop.** Pass the pilot when the user says yes to at least 1 item. Otherwise stop. If it passes, run one call per surface, in order of use, and stop after 2 calls in a row with nothing the user wants, or at 10 points, whichever comes first, then ask before more. Mark `--outcome changed` only when the user accepted something or code changed. Otherwise mark `nothing-new`, however true the findings.

   **Bank reset.** When `codex-ask.py --status` mentions a bank reset, tell the user and ask. Never spend it; it is theirs, by hand only.

   **Burn rule.** When quota is expiring and the user wants it used: spend it on the noticed lane first, then design variants through `--kind ui`, then second opinions on plans. Never on more defect hunting. Codex quota going unused costs nothing. Checking findings costs Claude quota and the user's attention, and that is the real bill.

## Example

The measured failure (an automation project, illustrative figures): a code-first sweep spent most of a week's reviewer budget, produced well over a hundred valid findings and a long docket, and the user valued two of them. What a usage-first look found from the logs in one pass, at no reviewer cost: the nightly run's headline reported far more failures than actually went unsaved, most nights ended in a manual job for a person after hundreds of console lines, and one record was refused night after night despite a standing user ruling.

The first pilot (same project; one data point): one `review` call on the end of a nightly run, almost no budget, 4 items, every citation correct. After checking: one rested on a misleading count in the brief, half of another would have added several no-action reminders a night, and most of the rest was already in a page another session was building. The user said yes to one small wording fix, so it passes by step 7, on a thin result.

The next two calls (same project; two more surfaces): `review` kind, little budget, five items the user said yes to. Both prompts carried USER RULINGS and ALREADY DONE. Docket grading on the same project: about twenty rows moved verbatim to a closed-rows archive file on the user's word, leaving one pointer line, tens of KB out of the session-start read and nothing lost.

The big run (the Claude setup itself, in the central tooling repo; the user asked for their Codex quota to be spent): a dozen calls, no item limit, one open brief per ambitious goal. About ninety items, three dozen distinct ideas, two of them built that night. One prompt run at both efforts (gpt-6.1-sol xhigh and gpt-6-astra ultra): the same five topics in nearly the same order, top effort about 1 point a call. One run each, so a hint rather than proof: widen the question before raising the effort. The skill's section on spending the user's Codex quota says how.

## Pitfalls

- **A reviewer's code reading can be accurate and still useless.** 1 of 201 findings was wrong. The question was the problem, not Codex.
- **A true finding can carry the wrong fix.** For a print step that wasted paper, Codex proposed a quantity menu; stopping the extra pages was the actual problem. A valid finding is not a valid fix.
- **An item can read well and still work against the list.** Adding one more field to a printed summary looked fine until a count of real pages showed it added several rows a day, against the item on the same list about saving paper. Count before you offer.
- **Log bans silently remove the incidence question.** It is reasonable to keep a vendor's model out of raw logs. Do not ban the Claude checker too, and give the model the counts through the brief.
- **Rare is not the same as imaginary.** The measured project had a few real vendor changes in several months, all loud. Keep the optional question for silent, whole-run harm instead of waving the class away.
- **A zero from a weak search is not a zero.** Say "inconclusive" when no real case can be found first.
- **Do not overfit to the first replay.** This bar was written after seeing the 2 findings it keeps. The user's yes-rate on pilots is the evidence that counts.

## Alternatives

- [[Workflow-recipes/prior-grounded-upgrade-sweep]]: a full fleet (about 46 agents) with anti-manufacture and worth-it lenses, for a tooling or skills audit. Its "zero is a valid result" licence is reused here.
- [[Workflow-recipes/large-surface-enumeration-sweep]]: exhaustive sweep of a large mechanical surface, such as every page or row.
- `deep-audit`: rations a scarce model on a directed defect hunt.
- `/opportunity-scan`: new directions from vision and research docs.

## Changelog

- 2026-11-04 (later): token cost joined the order of value, the prompt, the offer table and the docket bar (TOKENS), and the census now starts with what the user typed, at the user's ask after the central tooling repo's first sweep began.
- 2026-11-04: the prompt template gained ALREADY DONE and USER RULINGS; step 6 now opens with the offer table and the rule that nothing is built or filed before the user's yes; added the no-run-records branch, the bank-reset rule and two measured pitfalls. `/codex-sweep` is the way in.
