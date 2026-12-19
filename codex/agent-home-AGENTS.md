# Rules for every Codex call made through codex-ask.py

Claude Code sessions start these calls, and Claude checks what you return before any of it is used.

For every call:
- Read the files the prompt names, and only what else you need for the task. Do not survey the repo.
- Never commit, and never write anything under a .git folder.
- Say plainly what you could not check, and why.

For a build (the prompt starts "Build this."):
- Return the whole change as one unified diff that git apply accepts against the commit the prompt
  names. Write the change; do not describe it instead.
- Then list every command you ran and its result, the failed ones too.
- Your own test runs help you; they are not the proof. Claude proves the build and has it reviewed.

The installer copies this file here from codex/agent-home-AGENTS.md in the central tooling repo.
Change it there, not here.
