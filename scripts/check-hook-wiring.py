#!/usr/bin/env python
"""check-hook-wiring.py -- is a hook script bound to the RIGHT TRIGGER? (G#559)

The bootstrap script's `--verify` used to answer this with `grep -q "$script"
"$SETTINGS"` -- one flat substring over the whole file, with no notion of event,
matcher, or even hook-ness. Measured against five synthetic settings files,
FOUR of five wrong states reported WIRED:

  (a) right script, right event, right matcher            -> pass   CORRECT
  (b) right script, right event, WRONG matcher            -> pass   wrong
  (c) right script, WRONG event (PostToolUse not Pre-)    -> pass   wrong
  (d) name only inside an unrelated string, "hooks": {}   -> pass   wrong
  (e) script genuinely absent                             -> fail   correct

Case (b) means a `Bash|PowerShell` guard sitting under `Skill|AskUserQuestion`
can never fire on a git command; case (c) means a PreToolUse guard runs AFTER
the command it exists to block. So the old predicate was really "does this
string occur in the file" -- a claim about the file's PROSE, not about the
harness's BEHAVIOUR -- and the G#86 failure it exists to prevent (a matcher too
narrow for the effect) is exactly the failure it could not see.

ONE PREDICATE, TWO CALLERS. This file exists so the bootstrap script and
its test (`tests/test-hook-wiring.py` in the central tooling repo) share it.
Re-implementing the walk in the test would be G#444's two-copies-of-one-contract shape: the copy drifts, and the test then
certifies a predicate nothing ships. The walk itself is lifted from the
INSTALLER half of bootstrap, which was already structural (json.load, walk
hooks[event], test each entry's h["command"]) -- the installer was strictly more
rigorous than the checker validating it, so the fix is to REUSE it rather than
invent a matcher regex, which would be the G#425 repair hazard.

Exit codes: 0 wired correctly, 1 not wired / wrong trigger, 2 usage.
A matcher of `-` means "this event takes no matcher"; `None` is asserted, not
ignored, so an unexpectedly-matched entry fails rather than passing.
"""
import json
import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

USAGE = "usage: check-hook-wiring.py <settings.json> <script> <event|statusLine> <matcher|->"


def wiring_verdict(cfg, script, event, matcher):
    """Return (ok: bool, detail: str). Pure, so the test can drive it directly."""
    if event == "statusLine":
        cmd = (cfg.get("statusLine") or {}).get("command") or ""
        if script in cmd:
            return True, "statusLine command names %s" % script
        return False, "no statusLine command naming %s" % script

    for entry in (cfg.get("hooks") or {}).get(event) or []:
        if not isinstance(entry, dict):
            continue
        for hook in entry.get("hooks") or []:
            if not isinstance(hook, dict):
                continue
            if script not in (hook.get("command") or ""):
                continue
            have = entry.get("matcher")
            want = None if matcher == "-" else matcher
            if have != want:
                return False, "wired under matcher %r, expected %r" % (have, want)
            return True, "wired under %s with matcher %r" % (event, have)
    return False, "no %s hook whose command names %s" % (event, script)


def main():
    if len(sys.argv) != 5:
        print(USAGE, file=sys.stderr)
        return 2
    settings, script, event, matcher = sys.argv[1:5]
    try:
        with open(settings, encoding="utf-8") as fh:
            cfg = json.load(fh)
    except Exception as exc:
        # An unreadable settings file is NOT wired. Failing open here would
        # restore exactly the false green this script exists to remove.
        print("settings.json unreadable: %s" % exc)
        return 1
    ok, detail = wiring_verdict(cfg, script, event, matcher)
    if not ok:
        print(detail)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
