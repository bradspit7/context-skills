# A wrap nobody asked for, or a second one

`update-context`'s *Refuse / scope down* section sends a wrap here when nobody asked for this wrap, or when this session already has a wrap commit. A first wrap the user asked for never needs this file. This text was moved word for word out of `SKILL.md`, so "Step N", "above" and "below" also point into that file.

---

**Wrap-completeness calibration — the missed-wrap and double-wrap boundaries (both are confirmed field failures, 2026-07-04 audit):**

- **Missed wrap:** substantive work + a session-ending signal ("that's it for today", "heading out", a machine-switch announcement) and no wrap invoked → offer it in ONE line ("Substantive work this session — wrap before you go?") rather than letting the session end silently. One missed wrap on real work cost a 3-day forensic recovery; the offer costs a line. Offer, never auto-fire — the user may be ending abruptly on purpose. A plain request is not a signal: "finish up and shut down" or "I'm done for the day" asks for the wrap, so run it with no offer.
- **Double wrap:** before firing *proactively*, check whether this session already produced a wrap commit — detect by **content, not message string**: any commit since session start (any branch, including a `<dev>/handoff-refresh-*` PR branch) touching the paths this skill's Step 4 writes (`git log --oneline --all --since="<session start>" -- HANDOFF*.md` plus the project's wiki/log, memory-mirror, and docket paths). A message grep ("Session update:") misses PR-flow projects' own commit conventions. One exists → a second proactive wrap needs NEW substantive work landed since that commit, and mid-task is never wrap time regardless (a proactive mid-task double-wrap is a confirmed failure mode, not thoroughness). A user-invoked re-wrap always proceeds — invocation is authorization — scoped to the delta since the last wrap commit.
