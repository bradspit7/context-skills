---
name: deep-audit
description: "Audit a broad project with a bounded verification budget. Use for /deep-audit or a directed project quality review where expensive checks need prioritization."
---

# Verify the highest-impact findings first

Follow `~/.claude/skills/deep-audit/SKILL.md` and the bookkeeping in its current `scout-then-verify.workflow.js` recipe. Use the Codex orchestrate skill for parallel work. Use the shared runnable where supported and authorized. Otherwise perform a read-only Codex review and label the fallback. Do not claim a Claude Workflow, particular model or independent review ran without evidence. Do not buy an external review to match a role.

1. List the substantive files and focus. Set the verification cap before dispatch. A cap of zero starts no verifiers. Scouting still costs work.
2. Give each candidate a stable key. Reconcile every scout result against the input, including duplicates, refutations and missing results. Use the shared retry and evidence rules. Rank confirmed candidates by impact before allocating verifier slots. Keep uninspected citation-only evidence as `needsReverify` and qualified items beyond the cap as `overflow`. Neither bucket is a verified defect or a failed verifier.
3. Check status before reporting. Missing or empty verdicts leave the audit `INCOMPLETE`, as do unresolved scout gaps. Resolve them within the cap where possible. Name remaining keys and coverage gaps separately from routine deferrals. Distinguish survivors from refuted findings, link the evidence and report residual risk. A review alone makes no changes.
