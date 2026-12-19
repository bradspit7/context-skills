# Lean helper agent types

Three custom agent types for subagents and Workflow `agent()` calls. All three set
`omitClaudeMd: true`: they start **without** the user's global `CLAUDE.md` or the project's, so a
helper's first request is a few thousand tokens instead of the whole rulebook. Measured on one
identical small read task: about 5K tokens for `lean-reader` against about 176K for the default
workflow agent; lean build helpers started about 110K tokens lighter than `general-purpose`.

The cost of that saving is that the rules no longer arrive by themselves. Each body carries the rules
its role needs (evidence and absence-claim discipline, worktree and commit rules, Windows shell
traps, testing rules, the final-answer contract), and **the brief carries the rest**, including the
project's safety rules. Write every brief from the template in
`skills/orchestrate/helper-brief.md`: it assumes the helper knows nothing but the brief.

| Type | Tools | Use it for |
|---|---|---|
| `lean-reader` | Read, Grep, Glob | Readers, finders, verifiers and judges that need no shell and no edits. It has no Bash on purpose: a no-rulebook agent with a shell in a live-write project has lost its safety rules. |
| `lean-builder` | + Edit, Write, Bash, PowerShell | One bounded build in a named git worktree: edit, run tests, commit by pathspec, report RED and GREEN evidence. The default build helper. |
| `lean-browser` | + ToolSearch and browser / Microsoft 365 tools | A bounded job that needs Claude in Chrome, the built-in browser, Playwright or the Microsoft 365 connector. Its body puts account rules first (no sign-ins, no sends, read-only mail). Pick `lean-builder` when the job needs none of these tools. |

`model: inherit` keeps the session's model: an agent type can pin its own model and silently
override the session's (see `global/platform-traps.md`), so set `model` per call when the tier
matters. The `mcp__<microsoft-365-connector-id>` entry in `lean-browser`'s tools is the Microsoft 365 connector's
server name as it appears in one desktop-app install; replace it with your own connector's name.

**Install:** copy the three files to `~/.claude/agents/`. A new agent file may not be found by a
Workflow `agent()` call made a minute later; the harness picks it up mid-session and announces it,
so re-try after that notice rather than assuming it needs a new session.
