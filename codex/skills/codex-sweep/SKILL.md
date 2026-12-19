---
name: codex-sweep
description: "Review a whole project or grade its docket. Use for /codex-sweep, 'what should we improve' or 'go through this docket'. Use a targeted review for a specific change or bug."
---

# Review the project or docket in Codex

Read and follow `~/.claude/skills/codex-sweep/SKILL.md` and its current catalog recipe, including mode selection, evidence, ranking, budget and stop rules. Apply these Codex differences.

- Work directly in this thread. Do not start a nested Codex bridge or another paid service. Only report real usage, calls, reviewers and outcomes. If a requested external review or spend mode cannot run, say so before changing scope. Leave resets to the user.
- Run `python "$HOME/.claude/skills/analyze-context/scripts/rulings.py" --all` from the project and read the rulings in its own records. Use actual activity and user requests for the census. Distinguish measured counts, estimates and unavailable logs. In Mode 1 save the dated review artifacts and show every merged idea with the ranking criteria and your recommendation, including the ones you would decline. Route requested visual comparisons to the Codex design-variants skill.
- In Mode 2 run both commands from the requested project. First discover the files with `python "$HOME/.claude/skills/analyze-context/scripts/docket_corpus.py" list --scope here --json`. Then enumerate rows with `python "$HOME/.claude/skills/analyze-context/scripts/docket_corpus.py" search -i "." --scope here --json`. Check the denominator, errors and actual files. Use the shared eligibility and grading rules, including unknown rows, split roadmaps and both active upgrade lists. Lead with “Graded N of M” and identify unread rows and missing logs.
- Preserve each ruling. Only move named rows after approval, following the shared archive, readback and lost-ruling checks. Permission to review covers review artifacts only. Apply subsequent authorization to the named work and respect frozen intake.
