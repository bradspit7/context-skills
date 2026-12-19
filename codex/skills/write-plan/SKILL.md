---
name: write-plan
description: "Turn an approved design into a runnable implementation plan with exact paths, commands and acceptance checks. Use for /write-plan, requests for implementation plans or approved multi-step designs."
---

# Plan in Codex

Read and follow the current `~/.claude/skills/write-plan/SKILL.md` in full on every invocation. Use the shared location, header, task structure, self-review and handoff. If the design is missing, start with Codex brainstorm. Check AGENTS.md and project instructions, the intended checkout, starting revision and verification commands.

- When the shared second-opinion step applies, give the saved draft to a fresh Codex reader before self-review. Check every disagreement against the spec and project. Keep the shared timing and refusal handling. Disclose missing review. A Claude command in the procedure gives no authority to send a draft externally.
- Keep the independent review and mis-write checks ahead of each write-path commit. Observe project-specific reviewer requirements. Preserve partial staging. Where the project prohibits bare commits, isolate the intended changes instead of applying the shared bare-commit exception.
- Save and commit the plan as the project allows, record its project pointer where one is maintained and link it. Recommend one executor using the shared handoff rule. Use Codex execute-plan or Codex orchestrate if implementation is already authorized. A planning request alone ends at the plan.
