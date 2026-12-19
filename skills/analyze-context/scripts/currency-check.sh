#!/usr/bin/env bash
# currency-check.sh — consolidated session-start currency gate for analyze-context.
# Read-only except `git fetch`. Prints a structured report; any line starting with
# FINDING or THRESHOLD requires action before synthesis. Always exits 0.
#
# Usage: bash currency-check.sh [--arrival] [primary-doc ...]
#   primary-doc defaults to: HANDOFF.md context/HANDOFF.md CONTEXT.md continuation/context.md
#   (first that exists is treated as "the doc" for drift comparison)
#   --arrival selects the arrival format when the handoff qualifies for a short briefing.

set -u

ARRIVAL=""
SAMEDAY_SINCE=""
if [ "${1:-}" = "--arrival" ]; then ARRIVAL=1; shift; fi
if [ $# -gt 0 ]; then DOCS=("$@"); else DOCS=(HANDOFF.md context/HANDOFF.md CONTEXT.md continuation/context.md); fi

echo "== MACHINE =="
hostname

# ---------- IDENTITY: a throwaway git identity -- EVERY mode, before the no-git split ----------
# A `git config user.*` run inside a throwaway LINKED worktree rewrites the main repo's identity (a
# linked worktree shares its config), and every later commit carries it: one project committed a
# whole session wrap as tmp-proof <tmp@proof.invalid> while this gate reported clean. The helper
# prints nothing unless the identity looks throwaway. Its line is a NOTE, never a FINDING (it must
# not stop the gate, only reach the briefing), so emit_carry_line and emit_arrival_surface name the
# section for the short paths whenever it printed. A git project with the helper missing is told so,
# never skipped.
IDN="$(dirname "${BASH_SOURCE[0]}")/identity-note.sh"
IDENTITY_OUT=""
if [ -f "$IDN" ]; then
  IDENTITY_OUT=$(bash "$IDN")
elif git rev-parse --git-dir >/dev/null 2>&1; then
  IDENTITY_OUT=$(printf '\n== IDENTITY ==\nIDENTITY: could not check -- analyze-context/scripts/identity-note.sh is not installed')
fi
if [ -n "$IDENTITY_OUT" ]; then printf '%s\n' "$IDENTITY_OUT"; fi

echo
echo "== PATTERN MARKERS =="
for m in HANDOFF.md context/HANDOFF.md CONTEXT.md CLAUDE.md continuation context coordination docs/decisions; do
  [ -e "$m" ] && echo "present: $m"
done
for pd in HANDOFF-*.md; do [ -e "$pd" ] && echo "present: $pd (multi-dev marker)"; done

# ---------- slim-path docket bound, MEASURED (inbox 2026-09-22, kernel A; amends G#566) ----------
# The static bound ("stop at the first Resolved/Archived/Closed heading") bounds nothing on a
# docket that marks status PER ROW -- closed rows interleaved with open ones, no closing heading
# ever written -- so the "open-item region" was the whole file (measured on one repo: 738,454 of
# 743,218 B, on a path budgeted at ~5K tokens). So measure each docket file the pickup doc names
# and print a CONCRETE read: the whole file at or under ~40KB; the open region when a closing
# heading ends it within ~40KB; otherwise the first ~40KB PLUS the rows the pickup doc names by
# id -- the id grep is what still reaches a newest row appended at the BOTTOM, the reason a bare
# leading slice was rejected before (G#253). No row parser: six row grammars are in use.
_is_docket_basename() {   # roadmap.md, docket.md, *-docket.md, *_docket.md, docket-*.md, docket_*.md
  local b rc=1 had
  b=${1##*/}
  shopt -q nocasematch && had=1 || had=0
  shopt -s nocasematch
  case "$b" in
    docket-inbox-*) rc=1 ;;                      # a transient cross-repo filing, not the docket
    roadmap.md|docket.md|*[-_]docket.md|docket[-_]*.md) rc=0 ;;
  esac
  [ "$had" = 1 ] || shopt -u nocasematch
  return $rc
}
emit_docket_bound() {   # $1 = the pickup doc
  local doc="$1" p seen=" " n=0
  [ -f "$doc" ] || return 0
  while IFS= read -r p; do
    p=${p#./}
    case "$seen" in *" $p "*) continue ;; esac
    seen="$seen$p "
    [ -f "$p" ] && _is_docket_basename "$p" || continue
    n=$((n + 1)); [ "$n" -le 3 ] || break
    # BINMODE=3: count CR bytes too (Windows gawk strips them on input otherwise).
    #
    # A closing heading ENDS the open region only when it starts the closed TAIL: no later heading
    # of the same or a higher level (fewer #) is open again. One project keeps a "Recently resolved"
    # section on line 44, ABOVE ~265KB of open sections; stopping at the FIRST closing heading told
    # the reader to read the 43-line preamble and zero open rows. So track a candidate closing
    # heading and drop it when an open section of its level or higher follows; a deeper sub-heading
    # inside a closed section stays part of it. The heading branch also prints the id grep: a
    # word-matched heading can be wrong ("## Closed-loop ideas"), the id grep does not depend on it.
    LC_ALL=C awk -v BINMODE=3 -v f="$p" -v doc="$doc" -v lim=40960 '
      { b = length($0) + 1; tot += b
        if (NR > 1 && $0 ~ /^#+[ \t]/) {
          match($0, /^#+/); lv = RLENGTH
          h = tolower($0)
          if (h ~ /(^|[^a-z])(resolved|archived|closed)([^a-z]|$)/) {
            if (!cand) { cand = NR; clev = lv; coff = tot - b; ct = $0; sub(/\r$/, "", ct) }
            else if (lv < clev) clev = lv
          } else if (cand && lv <= clev) {
            if (!eml) { eml = cand; emt = ct }
            cand = 0
          }
        }
        if (tot <= lim) { ll = NR; lb = tot }
      }
      END {
        if (tot <= lim) { printf "   MEASURED: %s is %d B -- at or under ~40KB: read it fully.\n", f, tot; exit }
        if (cand && coff <= lim) {
          printf "   MEASURED: %s is %d B -> read ONLY lines 1-%d (%d B), stopping at the \047%s\047 heading on line %d\n", f, tot, cand - 1, coff, ct, cand
          printf "      (no open section follows it), PLUS every row %s names by id (grep %s for each id);\n", doc, f
          printf "      REPORT the unread remainder as a number: %d B of %s not read.\n", tot - coff, f
          exit
        }
        printf "   MEASURED: %s is %d B with no Resolved/Archived/Closed heading ending its open region within ~40KB\n", f, tot
        if (eml) printf "      (the \047%s\047 heading on line %d does not end it: an open section follows it)\n", emt, eml
        if (ll >= 1) printf "      -> read ONLY lines 1-%d (%d B) PLUS every row %s names by id (grep %s for each id), never the rest;\n", ll, lb, doc, f
        else { lb = lim; printf "      -> read ONLY its first %d B (its first line alone is longer) PLUS every row %s names by id (grep %s for each id);\n", lim, doc, f }
        printf "      REPORT the unread remainder as a number: %d B of %s not read.\n", tot - lb, f
        printf "      (a docket that appends at the BOTTOM keeps its newest rows past this slice -- the id grep is what reaches them)\n"
      }' "$p"
  done < <(LC_ALL=C.UTF-8 grep -oiE '[A-Za-z0-9_./-]*(roadmap|docket)[A-Za-z0-9_.-]*[.]md' "$doc" 2>/dev/null)
}

# The state sections the SAME-DAY path carries. It used to have no carry line at all, so the RULED
# OUT section printed and then fell out of the one briefing a next-morning resume on the same
# machine gets -- the exact case the rulings exist for. The ARRIVAL path does not print this: the
# owner picked a short form that repeats none of these (emit_arrival_surface says what surfaces).
emit_carry_line() {
  echo "   Carry the UPGRADES, CI, RULED OUT, DEPLOY PARITY and SITE TOOLS sections this report printed, verbatim (whichever"
  echo "   were printed; on the no-git path they come after this block)."
  # Only when the IDENTITY section printed (under MACHINE, above): the short paths skip the reads
  # where a throwaway identity would otherwise surface, so the one line has to be carried by name.
  if [ -n "${IDENTITY_OUT:-}" ]; then
    echo "   Carry the IDENTITY section printed under MACHINE too, verbatim, and fix a throwaway identity in the"
    echo "   config file it names before the next commit."
  fi
  # Only when the WORKTREES section named a worktree (or could not check): nothing else the short paths
  # read would surface a stopped build helper's partial work.
  if [ "${WORKTREE_LINES_N:-0}" -gt 0 ]; then
    echo "   Carry the WORKTREES lines (NOTE worktree-... or could not check) too, verbatim: each names a linked"
    echo "   worktree holding work HEAD does not carry -- park a stopped build helper's (reflect-upgrades'"
    echo "   park-worktree.py), drop the rest, never commit one's files."
  fi
  # Only when the SIBLING REPOS section printed a line: a sibling repo the session-start sequence did not
  # pull surfaces nowhere else on the slim path.
  if [ "${SIBLING_LINES_N:-0}" -gt 0 ]; then
    echo "   Carry the SIBLING REPOS lines too, verbatim; one that is behind or not checked means this project's session-start sequence (its CLAUDE.md) did not run here: run it before other work."
  fi
  # Only when the TEST TIER section printed: nothing else the short paths read says how the last tier ended.
  if [ -n "${TEST_TIER_OUT:-}" ]; then
    echo "   Carry the TEST TIER lines too, verbatim; a RED last tier is an open item from before this session's changes."
  fi
}

# The docket half of the SAME-DAY read contract. The ARRIVAL path used to print it too and now
# reads no docket: it read about 10K tokens only to repeat them, and emit_open_facts gives the
# short form the counts it needs.
emit_docket_contract() {   # $1 = the pickup doc
  local doc="$1"
  echo "   PLUS the docket (open items by ID, one line each, preserving each row's status marker) from"
  echo "   $doc's own next-tasks/open-items section -- or the separate docket file it points to, if any."
  echo "   BOUND that docket file: wc -c first; at or under ~40KB read it fully, above that"
  echo "   read only its open-item region"
  echo "   (header + open/next-tasks, stopping at the Resolved/Archived/Closed heading"
  echo "   that starts the closed tail -- no open section after it; a Resolved section ABOVE open sections ends nothing;"
  echo "   where no such heading ends it within ~40KB -- a docket that marks status per row --"
  echo "   only its first ~40KB PLUS the rows $doc names by id)"
  echo "   and REPORT the unread remainder as a number. This line is the copy the reader"
  echo "   actually sees on the load-bearing downgrade path, so the bound has to live here too."
  emit_docket_bound "$doc"
}

# ---------- what the ARRIVAL path shows the owner, and what stops at this output ----------
# The owner picked a short arrival (2026-11-05): the old one printed 9,554 characters, mostly lines
# of no use to the reader. The sections still print, because the session needs them. Selection is by
# structure, not by a character ceiling: this says which lines surface, and nothing else is repeated.
emit_arrival_surface() {
  echo "   The UPGRADES, RULED OUT, CI, DEPLOY PARITY, SITE TOOLS and WORKTREES sections reach you in this output and stop here:"
  echo "   they bind you as usual and are not repeated at the owner. Only what needs the owner surfaces, in plain words, with no"
  echo "   machine id past the second line's first slot, commit sha or row id:"
  echo "     Do this line: a restart bootstrap asked for; a merge that stopped; the IDENTITY note."
  echo "     Open line: a red or unreadable CI; a REMOVED ruling; production behind its repo, from DEPLOY PARITY; the OPEN counts."
  # Only when the IDENTITY section printed: the short form has no other place it would surface.
  IDENTITY_CLAIM=${IDENTITY_OUT:-}
  case "$IDENTITY_CLAIM" in *"IDENTITY: could not check"*)
    IDENTITY_CLAIM=""
    echo "   The identity check did not run (its helper is missing): say that on the Open line, and restore the check before changing any config."
  esac
  if [ -n "${IDENTITY_CLAIM:-}" ]; then
    echo "   The IDENTITY section printed under MACHINE: say on the Do this line that commits would carry the wrong name,"
    echo "   and fix it in the config file it names before the next commit."
  fi
  # Only when the WORKTREES section named a worktree (or could not check).
  if [ "${WORKTREE_LINES_N:-0}" != 0 ]; then
    echo "   The WORKTREES lines count on the Open line; to clear them, park a stopped build helper's (reflect-upgrades'"
    echo "   park-worktree.py), drop the rest, never commit one's files."
  fi
  # Only when the FOLLOW-UPS section printed: a due date allows a check, it never lifts a hold.
  if [ -n "${FOLLOWUPS_OUT:-}" ]; then
    echo "   The FOLLOW-UPS section printed: put each due follow-up on the Open line in plain words. Check a due entry"
    echo "   right after the briefing, read-only, from its Evidence; a Then step that writes, sends or lifts a hold waits for the owner."
  fi
  # Only when a SIBLING REPOS line is behind or could not check: one at 0 needs nothing from the owner.
  if [ "${SIBLING_STALE_N:-0}" -gt 0 ]; then
    echo "   A SIBLING REPOS line is behind or not checked: say on the Do this line that the session-start pulls did not reach that repo, and run them before other work."
  fi
  # Only when the TEST TIER section printed RED (or could not check): a green last tier needs nothing from the owner.
  if [ -n "${TEST_TIER_RED:-}" ]; then
    echo "   The TEST TIER section printed RED or could not check: put it on the Open line in plain words, with its failing suites,"
    echo "   as a red result from before this session's changes."
  fi
}

# The sections' own routing lines say to carry them into the briefing (ci-verdict-line.sh,
# deploy-parity-line.sh, upgrade-status-line.sh, rulings.py). That is right on the full and slim
# paths and wrong on the arrival path, so --arrival drops those lines: a section saying "carry me"
# beside a block saying "do not" is two contradictory instructions, and the reader has to pick. The
# class is not known yet when the report prints, so a FULL class under --arrival loses them too; its
# placement comes from the skill's Step 1 bullets, which those lines only repeat. grep -a, because a
# section swallowed as "Binary file matches" is the one failure this filter must not have.
_arrival_unrouted() {
  if [ -n "$ARRIVAL" ]; then
    LC_ALL=C grep -avE '^\((a state line, not a FINDING|state lines, not FINDINGs) -- carry '
  else
    cat
  fi
}

# The counts behind the short form's Open line, printed on the ARRIVAL path only: it no longer reads
# the docket, so the numbers have to come from here. A part with nothing to say is not printed, and
# a count that could not be taken says so: a dropped helper must never read as a zero (G#444).
emit_open_facts() {
  local dc py="" c out rc n upn re src top wk em bt un wparts="" lines=() bad note rest re2 re3
  dc="$(dirname "${BASH_SOURCE[0]}")/docket_corpus.py"
  # `python` first: on Windows a bare `python3` can resolve to the Microsoft Store alias stub.
  for c in python python3 py; do
    if command -v "$c" >/dev/null 2>&1 && "$c" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)' >/dev/null 2>&1; then
      py="$c"; break
    fi
  done
  if [ ! -f "$dc" ]; then
    lines+=("OPEN docket: could not check -- docket_corpus.py is missing beside currency-check.sh")
  elif [ -z "$py" ]; then
    lines+=("OPEN docket: could not check -- no Python 3.9+ on PATH")
  else
    out=$("$py" "$dc" count 2>/dev/null); rc=$?
    out=${out//$'\r'/}
    if [ "$rc" -ne 0 ]; then
      lines+=("OPEN docket: could not check -- docket_corpus.py exited $rc (a crash, not a verdict)")
    elif [ -n "$out" ]; then
      lines+=("$out")
    fi
  fi
  # The queue count is the UPGRADES section's own, never a second reading of the file's grammar. The
  # git path already holds that section in REPORT; the no-git path prints it after this block.
  top=$(git rev-parse --show-toplevel 2>/dev/null) || top=$(pwd)
  if [ -f "$top/UPGRADE-QUEUE.md" ] || [ -f "$top/UPGRADE-NEXT.md" ]; then
    src=${REPORT:-$(emit_upgrade_status)}
    n=$(printf '%s\n' "$src" | LC_ALL=C sed -n 's/^upgrade queue: \([0-9][0-9]*\) item.*/\1/p' | head -1)
    # The up-next count ends the line but for its FULL and not-counted notes, so a title that merely
    # quotes ', up next 3' is not read as one.
    upn=""; re=", up next ([0-9]+)( -- FULL \(cap | \([0-9]+ '## ' heading|\$)"
    [[ "$(printf '%s\n' "$src" | LC_ALL=C grep -m1 '^upgrade queue: ')" =~ $re ]] && upn=${BASH_REMATCH[1]}
    bad=0; note=""; rest=$(printf '%s\n' "$src" | LC_ALL=C grep -m1 '^upgrade queue: ')
    re2="\(([0-9]+) '## ' heading\(s\) [^)]*not counted\)"
    while [[ "$rest" =~ $re2 ]]; do
      bad=$((bad + BASH_REMATCH[1])); rest=${rest#*"${BASH_REMATCH[0]}"}
    done
    [ "$bad" -gt 0 ] && note=", $bad heading(s) not counted"
    if [ -z "$n" ]; then
      LC_ALL=C grep -qs '^## ' "$top/UPGRADE-QUEUE.md" "$top/UPGRADE-NEXT.md" \
        && lines+=("OPEN queue: could not check -- UPGRADE-QUEUE.md has headings and the UPGRADES section printed no count")
    elif [ "$n" -gt 0 ] || [ -n "$upn" ] || [ "$bad" -gt 0 ]; then
      lines+=("OPEN queue: $n item(s)${upn:+, up next $upn}${note}")
    fi
  fi
  # The WORKTREES section's lines, counted by kind. Empty on the no-git path.
  wk=$(printf '%s\n' "${REPORT:-}" | grep -c '^NOTE worktree-work:')
  em=$(printf '%s\n' "${REPORT:-}" | grep -cE '^NOTE worktree-(emptied|prunable):')
  bt=$(printf '%s\n' "${REPORT:-}" | grep -c '^NOTE worktree-battery:')
  un=$(printf '%s\n' "${REPORT:-}" | grep -cE '^(NOTE worktree-unknown:|WORKTREES: could not check)')
  [ "$em" -gt 0 ] && wparts="$wparts, $em emptied or prunable"
  [ "$wk" -gt 0 ] && wparts="$wparts, $wk holding work"
  [ "$bt" -gt 0 ] && wparts="$wparts, $bt holding a mutation battery"
  [ "$un" -gt 0 ] && wparts="$wparts, $un could not check"
  [ -n "$wparts" ] && lines+=("OPEN worktrees: ${wparts#, }")
  # The follow-ups count is the FOLLOW-UPS section's own summary line, never a second reading of the files.
  if [ -n "${FOLLOWUPS_OUT:-}" ]; then
    re3='^follow-ups: ([0-9]+) due here, [0-9]+ later; ([0-9]+) due in other projects(; ([0-9]+) could not check)?$'
    if [[ "$(printf '%s\n' "$FOLLOWUPS_OUT" | head -1)" =~ $re3 ]]; then
      lines+=("OPEN follow-ups: ${BASH_REMATCH[1]} due here, ${BASH_REMATCH[2]} in other projects${BASH_REMATCH[3]:+, ${BASH_REMATCH[4]} could not check}")
    else
      lines+=("OPEN follow-ups: could not check -- the FOLLOW-UPS section printed no count")
    fi
  fi
  echo
  echo "== OPEN (counts for the arrival briefing's Open line; a part with nothing to say is not printed) =="
  if [ "${#lines[@]}" -gt 0 ]; then
    printf '%s\n' "${lines[@]}"
  else
    echo "OPEN: nothing counted"
  fi
}

# The one background agent an arrival starts. The block's ban is on READING helpers: a session starts
# its one build right after its briefing whenever the upgrade queue holds something worth building,
# arrivals included, because a wrap never builds. The first arrival after that change read a blanket
# "NO helper agents" here as covering the build too, and built nothing with five items queued. With no
# entry on either list there is nothing to promise. An empty queue with entries up next still has a
# build to start, and which case this is comes off the UPGRADES section's own line, as the OPEN count
# does; a heading that section cannot count still gets the general sentence.
emit_arrival_build() {
  local top
  top=$(git rev-parse --show-toplevel 2>/dev/null) || top=$(pwd)
  LC_ALL=C grep -qs '^## ' "$top/UPGRADE-QUEUE.md" "$top/UPGRADE-NEXT.md" || return 0
  echo "   ONE background agent still starts: a build, right after the briefing, when the upgrade queue holds"
  echo "   something worth building (reflect-upgrades Step 5); the Next line says so in a few words."
  case "$(printf '%s\n' "${REPORT:-$(emit_upgrade_status)}" | LC_ALL=C grep -m1 '^upgrade queue: ')" in
    "upgrade queue: 0 item(s), up next "*)
      echo "   The upgrade queue is empty, so take the next entry from up next: move its top one onto the queue,"
      echo "   then put it through the same check."
      ;;
  esac
}

# ---------- arrival-path unrun test tier open item ----------
# device-sync Step 3 starts a project's quick verify loop after the briefing when the pulled
# handoff carries the open item `quick tier not run on this wrap's commit` or
# `verify loop not run on <sha>`. Prose that merely talks about one (in a past/shipped/history
# section, quoted in meta-prose, or marked run / recorded / cleared) must not start a tier.
# $2 = 1 while FINDING lines stand: the line is still printed, held until they are resolved.
# $3 = the doc's name to print (a per-dev HANDOFF-<name>.md); empty says "the handoff".
emit_arrival_unrun_tier() {   # $1 = the pickup doc
  local doc="$1" held="${2:-}" name="${3:-}" label="START AFTER BRIEFING" top py="" c out
  [ -n "$held" ] && label="START AFTER BRIEFING (once the FINDINGs are resolved)"
  [ -f "$doc" ] || return 0
  LC_ALL=C grep -qiE 'quick|verify' "$doc" 2>/dev/null || return 0
  top=$(git rev-parse --show-toplevel 2>/dev/null) || top=$(pwd)
  for c in python python3 py; do
    if command -v "$c" >/dev/null 2>&1 && "$c" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 7) else 1)' >/dev/null 2>&1; then
      py="$c"; break
    fi
  done
  if [ -z "$py" ]; then
    echo "   $label: cannot tell whether $doc holds an unrun-tier open item (no Python 3 on PATH)"
    return 0
  fi
  out=$("$py" - "$doc" "$top/CLAUDE.md" "$label" "$name" <<'PYEOF'
import os, re, sys
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

doc_path, claude_path, label, name = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4]
says = name or "the handoff"
item = "the %s item" % name if name else "the handoff item"
try:
    text = open(doc_path, "r", encoding="utf-8", errors="replace").read()
except OSError as e:
    print("   %s: cannot tell whether %s holds an unrun-tier open item (%s)" % (label, doc_path, e))
    sys.exit(0)

text = re.sub(r"<!--.*?-->", "", text, flags=re.S)

HEAD_RE = re.compile(r"^(#{1,6})[ \t]+(.*?)\s*$")
PAST_HEAD_RE = re.compile(
    r"(?:^|[^a-z])(?:recently\s+shipped|shipped|history|archive|archived|closed|resolved)(?:[^a-z]|$)"
)
LIVE_HEAD_LEAD_RE = re.compile(
    r"^(?:open(?:\s+items?)?|active|current|pending|live|next(?:\s+session)?|todo|owed|still\s+open|unrun|blockers?)\b",
    re.I,
)
FENCE_RE = re.compile(r"^[ \t]*(`{3,}|~{3,})")
TABLE_ROW_RE = re.compile(r"^[ \t]*\|")
TABLE_DONE_CELL_RE = re.compile(
    r"^[ \t]*(?:done|resolved|closed|cleared|shipped|completed|\u2705)[ \t]*$", re.I
)
CHECKED_RE = re.compile(r"^[ \t]*[-*+][ \t]*\[[xX]\][ \t]+")

def is_past_heading(title):
    stripped = re.sub(r"\([^()]*\)", " ", title).strip()
    if LIVE_HEAD_LEAD_RE.match(stripped):
        return False
    return bool(PAST_HEAD_RE.search(stripped))

PHRASE_RE = re.compile(
    r"(?<![A-Za-z0-9_-])(?:"
    r"(?P<qt>[Qq]uick tier not run on this wrap(?:'|\u2019)s commit)(?![A-Za-z0-9_-])"
    r"|"
    r"(?P<vl>[Vv]erify loop not run on `?(?P<sha>[0-9a-fA-F]{7,40})`?)(?![A-Za-z0-9_-])"
    r")"
)

LABEL_WORDS = (
    r"(?:open(?:\s+items?)?|still\s+open|pending|todo|owed|next(?:\s+session)?|"
    r"verify|quick\s+tier|test\s+tier|blocker|not\s+run(?:\s+on\s+what\s+went\s+live)?)"
)
DATE_PRE = r"(?:(?:\d{4}-\d{2}-\d{2}|\d{2}-\d{2})(?:[ \t]*\([^()\n]{1,40}\))?[ \t]*(?:[:\u2014\u2013-][ \t]*|[ \t]+))"
ALLOWED_PRE_RE = re.compile(
    r"^[ \t]*"
    r"(?:(?:[-*+]|\d+[.)])[ \t]+)?"
    r"(?:\[[ ]\][ \t]+)?"
    r"(?:" + DATE_PRE + r")?"
    r"(?:" + LABEL_WORDS + r":[ \t]*)?"
    r"(?:" + DATE_PRE + r")?"
    r"[\*_` \t]*$",
    re.I,
)
META_POST_RE = re.compile(
    r"^[ \t]*[`\*]*[ \t]*(?:item|phrase|line|note|marker|string|text|rule|clause|entry|"
    r"open\s+item|should\s+have|would\s+have|had\b)\b",
    re.I,
)
# Only an affirmative status about this item can discharge it. A bare colour or
# an unqualified result can refer to another run. Report that ambiguity.
STATUS_LABEL_RE = re.compile(
    r"^(?:is\s+)?(?:resolved|done|cleared|folded|completed|superseded)\s*[:,]\s*(.*)$",
    re.I,
)
FUTURE_RE = re.compile(r"\b(?:when\s+you\s+arrive|will\s+run|run\s+next|next\s+session)\b", re.I)
LABEL_OPEN_RE = re.compile(
    r"^(?:not\s+(?:yet|run|done|fixed|cleared|resolved|tested)\b|nothing(?:\s+yet)?\b"
    r"|no\b(?!\s+longer\b)|never\b|none(?:\s+yet)?\b|nope\b|pending\b|outstanding\b"
    r"|unresolved\b|open\b|tbd\b|waiting\b|blocked\b|deferred\b|skipped\b|owed\b"
    r"|still\s+(?:open|owed|pending|unresolved|waiting|needed|unrun|red|failing)\b)",
    re.I,
)
LABEL_DONE_RE = re.compile(
    r"^(?:(?:still\s+)?(?:green|passed|passing)\b|(?:now\s+)?(?:ran|run|verified|tested)\b"
    r"|by\b|on\s+`?[0-9a-f]{7,40}\b|after\b|no\s+longer\s+open\b|not\s+needed\b|n/?a\b"
    r"|recorded\s+in\b|folded\b|cleared\b|completed\b|superseded\b|fixed\b|shipped\b|\u2705)",
    re.I,
)
# A positive word followed by a deferral or a contradiction ("Done: by Friday", "Resolved:
# ran out of time", "Done: green locally, CI still red") is not a completion: report it.
DEFER_RE = re.compile(
    r"\b(?:tomorrow|tonight|later|soon|eventually|next\s+(?:week|time|wrap|run|arrival)"
    r"|(?:mon|tues|wednes|thurs|fri|satur|sun)day|out\s+of\s+time|once|when|until|if"
    r"|still\s+(?:red|failing|open|owed|pending|unrun|waiting|running)|not\s+(?:yet|run)"
    r"|(?:result|outcome)s?\s+(?:(?:is|are)\s+)?(?:pending|unknown|not\s+(?:yet\s+)?(?:recorded|known|in))"
    r"|waiting|in\s+progress|unfinished|not\s+(?:finished|complete|completed))\b",
    re.I,
)
# A run "in the background" has finished only if the same clause names its result.
BACKGROUND_RE = re.compile(r"\bin\s+the\s+background\b", re.I)
RESULT_WORD_RE = re.compile(r"\b(?:green|passed|passing)\b|\d+\s*/\s*\d+|\b\d+\s+(?:passed|failed)\b|\u2705", re.I)

def deferred(s):
    return bool(DEFER_RE.search(s) or (BACKGROUND_RE.search(s) and not RESULT_WORD_RE.search(s)))

# A later clause of the same item reopens a completion only when it OPENS with a deferral about
# this run ("Still waiting on the result.", "Result pending."), never when it defers something
# else ("Full tier pending.") or negates one ("nothing pending").
LATER_DEFER_RE = re.compile(
    r"^(?:(?:the\s+)?(?:result|outcome)s?\s+(?:(?:is|are)\s+)?)?"
    r"(?:still\s+(?:waiting|running|pending|red|failing|open|owed|unrun)|pending|waiting|in\s+progress"
    r"|unfinished|unknown|not\s+(?:yet|run|finished|complete|completed|recorded|known))\b",
    re.I,
)
# "ran", "run", "by" and "after" name no result on their own ("Done: run started", "Done: after
# the merge"): they close only beside a commit or a result. The other LABEL_DONE_RE leads do.
WEAK_LEAD_RE = re.compile(r"^(?:now\s+)?(?:ran|run|by|after)\b", re.I)
RESULT_RE = re.compile(
    r"\b[0-9a-f]{7,40}\b|\b(?:green|passed|passing)\b|\d+\s*/\s*\d+"
    r"|\b\d+\s+(?:passed|failed|ran)\b|\u2705",
    re.I,
)
DONE_RE = re.compile(
    r"^(?:(?:is\s+)?(?:resolved|done|cleared|folded|completed|superseded)(?:$|\s+(?:by|on|after)\b)"
    r"|(?:since|already|marked|was)\s+run\b"
    r"|(?:now\s+run|ran|run)\s+on\s+`?[0-9a-f]{7,40}`?(?:$|[,:])"
    r"|recorded\s+in\s+(?:fold\s+)?commit\b|no\s+longer\s+open\b|\u2705)", re.I)
MAYBE_RE = re.compile(
    r"^(?:(?:it|this item|the (?:quick )?tier)\s+)?"
    r"(?:(?:is|was|now|may|be|possibly|probably|apparently)\s+)*"
    r"(?:green|passed|ran|run|recorded|done|resolved|completed|cleared)\b", re.I)

def completion(suffix):
    uncertain = False
    # A soft wrap can split a status or its negation. Only an explicit status
    # label on the next line opens a new clause without punctuation.
    suffix = re.sub(r"\n(?!(?:resolved|completed|cleared|done|superseded|folded):)", " ", suffix, flags=re.I)
    clauses = re.split(r"->|[;|\n]|\.(?=\s|$)", suffix)
    for ci, clause in enumerate(clauses):
        text = clause.strip(" \t,`")
        if not text:
            continue
        # A later clause of the same item that opens with a deferral ("Done: ran on abc1234. Still
        # waiting on the result.") contradicts the completion just as one in the same clause does.
        # Wrapping punctuation is not content: "(Still waiting on the result.)" opens with "Still".
        later_defer = any(LATER_DEFER_RE.match(c.lstrip(" \t,`()[]*_\"'\u2014\u2013-:")) for c in clauses[ci + 1:])
        # A label inside parentheses ("(done: ran on abc1234, green)") is still a label.
        labelled = text
        if labelled.startswith("("):
            labelled = labelled[1:].strip(" \t,`")
            if labelled.endswith(")") and "(" not in labelled:
                labelled = labelled[:-1].rstrip(" \t,`")
        lm = STATUS_LABEL_RE.match(labelled)
        if lm:
            rhs = lm.group(1).strip(" \t\u2014\u2013-,`")
            while rhs.startswith("(") and rhs.endswith(")"):
                rhs = rhs[1:-1].strip(" \t\u2014\u2013-,`")
            if rhs and "?" not in rhs and not FUTURE_RE.search(rhs):
                if LABEL_OPEN_RE.match(rhs):
                    continue
                if LABEL_DONE_RE.match(rhs):
                    if (deferred(rhs) or later_defer
                            or (WEAK_LEAD_RE.match(rhs) and not RESULT_RE.search(rhs))):
                        uncertain = True
                        continue
                    return "done"
            uncertain = True
            continue
        for part in re.split(r"[()]", text):
            status = part.strip(" \t,`")
            if not status:
                continue
            if DONE_RE.match(status) and "?" not in status and not FUTURE_RE.search(status):
                if deferred(text) or later_defer:
                    uncertain = True
                    continue
                return "done"
            if MAYBE_RE.match(status):
                uncertain = True
    return "uncertain" if uncertain else "open"

def logical_items(lines):
    parts = []
    bullet = re.compile(r"^[ \t]*(?:[-*+]|\d+[.)])[ \t]+")
    after_blank = False
    for line in lines:
        if not line.strip():
            after_blank = True
            continue
        separate = HEAD_RE.match(line) or FENCE_RE.match(line) or TABLE_ROW_RE.match(line) or line.lstrip().startswith(">")
        continuation = parts and bullet.match(parts[0]) and line[:1].isspace()
        if parts and (separate or bullet.match(line) or (after_blank and not continuation)):
            yield "\n".join(parts)
            parts = []
        if separate:
            yield line
        else:
            parts.append(line)
        after_blank = False
    if parts:
        yield "\n".join(parts)

def quoted_around(line, start, end):
    b, a = line[:start], line[end:]
    return any(b.endswith(o) and a.startswith(c)
               for o, c in (('"', '"'), ("'", "'"), ("\u201c", "\u201d"), ("\u2018", "\u2019")))

found_phrase = None
uncertain_phrase = None
fence = None
headings = []
for line in logical_items(text.splitlines()):
    fm = FENCE_RE.match(line)
    if fm:
        tok = fm.group(1)
        if fence is None:
            fence = (tok[0], len(tok))
            continue
        elif tok[0] == fence[0] and len(tok) >= fence[1]:
            fence = None
            continue
    if fence is not None:
        continue
    hm = HEAD_RE.match(line)
    if hm:
        lvl = len(hm.group(1))
        title = hm.group(2).lower()
        headings = [(l, p) for (l, p) in headings if l < lvl]
        headings.append((lvl, is_past_heading(title)))
        continue
    if any(p for _, p in headings):
        continue
    if CHECKED_RE.match(line) or line.lstrip().startswith(">"):
        continue
    clean = re.sub(r"~~.*?~~", "", line, flags=re.S)
    clean = re.sub(r"(\*\*|__)(.+?)\1", r"\2", clean, flags=re.S)
    clean = re.sub(r"(?<!\w)([*_])(?=\S)(.+?)(?<=\S)\1(?!\w)", r"\2", clean, flags=re.S)
    # Match across a Markdown soft wrap. Keep the same offsets in the original
    # text, where a newline can still introduce a separate completion status.
    clean = re.sub(r"[ \t]*\n[ \t]*", "\n", clean)
    flat = clean.replace("\n", " ")
    is_table = bool(TABLE_ROW_RE.match(line))
    matches = list(PHRASE_RE.finditer(flat))
    for pos, m in enumerate(matches):
        raw_match = m.group(0)
        if m.group("vl") and raw_match.count("`") == 1:
            b_tick = m.start() > 0 and clean[m.start() - 1] == "`"
            if not (b_tick and raw_match.endswith("`")):
                continue
        if quoted_around(clean, m.start(), m.end()):
            continue
        prefix_src = flat[:m.start()]
        if is_table:
            cells = prefix_src.split("|")
            if any(TABLE_DONE_CELL_RE.match(c) for c in cells[:-1]):
                continue
            prefix_src = cells[-1]
        pre = re.split(r";|[.!?]\s+", prefix_src)[-1]
        op = pre.rfind("(")
        if op >= 0 and op > pre.rfind(")"):
            pre = pre[op + 1:]
        # A second obligation can have its own resolution in this same bullet.
        end = matches[pos + 1].start() if pos + 1 < len(matches) else len(clean)
        post = clean[m.end():end]
        if "\u2705" in pre or not ALLOWED_PRE_RE.match(pre):
            continue
        if META_POST_RE.search(flat[m.end():end]):
            continue
        phrase = ("quick tier not run on this wrap's commit" if m.group("qt")
                  else "verify loop not run on " + m.group("sha"))
        state = completion(post)
        if state == "done":
            continue
        if state == "uncertain":
            uncertain_phrase = phrase
            continue
        found_phrase = phrase
        break
    if found_phrase:
        break

if not found_phrase:
    if uncertain_phrase:
        print("   %s: cannot tell whether %s is still open -- %s" % (label, item, uncertain_phrase))
    sys.exit(0)

CMD_START_RE = re.compile(
    r"^(?:[A-Za-z_][A-Za-z0-9_]*=\S+\s+)*"
    r"(?:bash|sh|python|py|pytest|npm|pnpm|yarn|npx|node|cargo|go|make|just|dotnet|gradle|\./\S+)(?:\s|$)"
)
PLACEHOLDER_RE = re.compile(r"<[A-Za-z][A-Za-z0-9_.-]*>")
SLASH_CMD_RE = re.compile(r"^/[A-Za-z0-9_-]+(?:\s|$)")

def valid_cmd(c):
    c = c.strip()
    if not c or "\n" in c or "\r" in c:
        return None
    if SLASH_CMD_RE.match(c) or PLACEHOLDER_RE.search(c):
        return None
    if not CMD_START_RE.match(c):
        return None
    return c

def extract_verify_cmd(path):
    if not os.path.isfile(path):
        return None, "no CLAUDE.md"
    try:
        ctext = open(path, "r", encoding="utf-8", errors="replace").read()
    except OSError:
        return None, "CLAUDE.md could not be read"
    ctext = re.sub(r"<!--.*?-->", "", ctext, flags=re.S)
    specific, general, fenced_cmds = [], [], []
    cfence = None
    in_verify_sec = False
    vsec_lvl = 0
    cur_fenced = []
    used_first_fence = False
    for raw in ctext.splitlines():
        ln = raw.rstrip("\r")
        fm = FENCE_RE.match(ln)
        if fm:
            tok = fm.group(1)
            if cfence is None:
                cfence = (tok[0], len(tok))
                cur_fenced = []
                continue
            elif tok[0] == cfence[0] and len(tok) >= cfence[1]:
                cfence = None
                if in_verify_sec and not used_first_fence:
                    used_first_fence = True
                    cmds = []
                    for fl in cur_fenced:
                        s = re.sub(r"[ \t]+#.*$", "", fl).strip()
                        if not s or s.startswith("#"):
                            continue
                        cmds.append(s)
                    if len(cmds) == 1:
                        vc = valid_cmd(cmds[0])
                        if vc:
                            fenced_cmds.append(vc)
                    elif len(cmds) > 1:
                        fenced_cmds.append("__AMBIGUOUS__")
                continue
        if cfence is not None:
            if in_verify_sec and not used_first_fence:
                cur_fenced.append(ln)
            continue
        hm = HEAD_RE.match(ln)
        if hm:
            lvl = len(hm.group(1))
            ht = hm.group(2).strip().lower()
            if in_verify_sec and lvl <= vsec_lvl:
                in_verify_sec = False
            if ht in ("verify loop", "quick verify loop", "quick test tier", "quick tier"):
                in_verify_sec = True
                vsec_lvl = lvl
                used_first_fence = False
            continue
        for rx in (
            r"(?:the\s+)?quick\s+(?:verify\s+loop|test\s+tier|tier|verify)\s*(?:is|:)\s*`([^`]+)`",
            r"`([^`]+)`\s+runs\s+the\s+(?:quick\s+(?:test\s+)?tier|suites)\s+alone",
            r"^\|\s*\*{0,2}quick\s+(?:verify(?:\s+loop)?|test\s+tier|tier)\*{0,2}\s*\|\s*`([^`]+)`",
        ):
            for pm in re.finditer(rx, ln, re.I):
                vc = valid_cmd(pm.group(1))
                specific.append(vc if vc else "__INVALID__")
        for rx in (
            r"(?:the\s+)?(?<!quick\s)verify\s+loop\s*(?:is|:)\s*`([^`]+)`",
            r"^\|\s*\*{0,2}verify\s+loop\*{0,2}\s*\|\s*`([^`]+)`",
        ):
            for pm in re.finditer(rx, ln, re.I):
                vc = valid_cmd(pm.group(1))
                general.append(vc if vc else "__INVALID__")
    for bucket in (specific, general, fenced_cmds):
        if not bucket:
            continue
        uniq = list(dict.fromkeys(bucket))
        if len(uniq) == 1 and uniq[0] not in ("__INVALID__", "__AMBIGUOUS__"):
            return uniq[0], None
        return None, "CLAUDE.md does not name one unambiguous command"
    return None, "CLAUDE.md does not name a quick verify command"

cmd, why = extract_verify_cmd(claude_path)
if cmd:
    print("   %s: %s -- %s says %s" % (label, cmd, says, found_phrase))
else:
    print("   %s: cannot tell this project's quick verify command (%s; none named) -- %s says %s" % (label, why, says, found_phrase))
PYEOF
)
  out=${out//$'\r'/}
  [ -n "$out" ] && printf '%s\n' "$out"
}

# ---------- arrival-path read bound for the PRIMARY doc, MEASURED ----------
# The arrival briefing reads the handoff whole at or under ~40KB. Above that it reads only the
# current-state portion: a handoff keeps current state at the top and rotated history below, so
# stop at the first History/Archive/Closed heading when one starts within ~40KB, else at the last
# whole line inside ~40KB. Either way the unread remainder is printed as a number.
emit_doc_bound() {   # $1 = the pickup doc
  local doc="$1"
  [ -f "$doc" ] || return 0
  # BINMODE=3: count CR bytes too (Windows gawk strips them on input otherwise).
  LC_ALL=C awk -v BINMODE=3 -v f="$doc" -v lim=40960 '
    { b = length($0) + 1; tot += b
      if (!hl && NR > 1 && $0 ~ /^#+[ \t]/) {
        h = tolower($0)
        if (h ~ /(^|[^a-z])(history|archive|archived|closed)([^a-z]|$)/) { hl = NR; hoff = tot - b; ht = $0; sub(/\r$/, "", ht) }
      }
      if (tot <= lim) { sl = NR; sb = tot }
    }
    END {
      if (tot <= lim) { printf "   MEASURED: %s is %d B -- at or under ~40KB: read it whole.\n", f, tot; exit }
      if (hl && hoff <= lim) {
        printf "   MEASURED: %s is %d B -> read ONLY its current-state portion, lines 1-%d (%d B), stopping at the \047%s\047 heading on line %d;\n", f, tot, hl - 1, hoff, ht, hl
        printf "      REPORT the unread remainder as a number: %d B of %s not read.\n", tot - hoff, f
        exit
      }
      printf "   MEASURED: %s is %d B with no History/Archive/Closed heading starting within ~40KB\n", f, tot
      if (sl >= 1) printf "      -> read ONLY lines 1-%d (%d B), its current-state top;\n", sl, sb
      else { sb = lim; printf "      -> read ONLY its first %d B (its first line alone is longer);\n", lim }
      printf "      REPORT the unread remainder as a number: %d B of %s not read.\n", tot - sb, f
    }' "$doc"
}

# ---------- RESUME CLASS emitter — called by BOTH the git and no-git paths ----------
# G#359: this block used to live inside the git path only, so on a no-git project the
# section the skill's routing contract keys on was ABSENT ENTIRELY — and an absent class
# has no defined caller behaviour, so every no-git project paid the full deep read at
# every session start, forever, including on textbook same-day resumes. A capability
# advertised as "mechanical" that only one branch emits is not mechanical; it is
# conditional on an environment property the caller is never told about.
#
# It lives in ONE function rather than two copies on purpose: a second copy kept in step
# by a comment is exactly the drift this script would then be unable to detect in itself.
#
# Args: 1 doc · 2 age-in-hours ("" = unknown) · 3 reasons already accumulated
#       4 provenance phrase for the clean line · 5 basis caveat · 6 clock (git or mtime)
emit_resume_class() {
  RC_DOC="$1"; RC_AGE_H="$2"; RC_REASONS="$3"; RC_PROV="$4"; RC_BASIS="$5"
  local clock="$6" full_after_hours=8
  echo
  if [ -n "$ARRIVAL" ]; then
    echo "== RESUME CLASS (routing signal: full briefing vs the short arrival briefing) =="
  else
    echo "== RESUME CLASS (routing signal: full briefing vs the slim analyze-handoff path) =="
  fi
  # G#35 (2026-07-05): the stamp may sit MID-LINE in a combined header
  # (`**Updated:** ... · **Machine:** X · **Branch:** ...`) — extract the segment wherever
  # it appears instead of anchoring on line start. The old ^-anchored grep reported
  # "no machine stamp" against stamped combined headers, silently forcing FULL on every
  # resume in those projects (fail-safe held: cost-only, never a wrong slim read).
  # G#564 (2026-09-07): the same class again, one token further right -- the VALUE may be
  # backtick-wrapped (`**Machine:** `<host>` * **Branch:** `main``) -- measured on one project
  # in 34 of 34 of its history commits, which the old character class could not enter. Both the
  # grep and the sed learn an optional backtick. Deliberately NOT widened past the LABEL:
  # binding a machine token by POSITION in free prose would extract a MENTIONED machine
  # ("**Updated:** ... (<host-A> -- arrival sync from <host-B>)") and report the wrong host
  # as the writer.
  RC_STAMP=$(grep -m1 -oE '\*\*(Machine|Last write from):\*\* *`?[A-Za-z0-9_.-]+' "$RC_DOC" 2>/dev/null | sed -E 's/^\*\*(Machine|Last write from):\*\* *`?//')
  RC_HOST=$(hostname 2>/dev/null)
  RC_MULTIDEV=""
  for pd in HANDOFF-*.md; do [ -e "$pd" ] && RC_MULTIDEV=1 && break; done
  [ "${FINDINGS_N:-0}" -gt 0 ] && RC_REASONS="$RC_REASONS; ${FINDINGS_N} FINDING line(s) in the report (resolve source-of-truth first)"
  # Both short formats use the same clock. An UNDATEABLE doc can never yield a short class.
  # If the caller already explained why (the git path says "never committed", which is more
  # useful than a generic message) the reason list is non-empty and FULL is already forced,
  # so adding a second one would only be noise; if it did not, this fallback is what closes
  # the gate. Either way a short class is unreachable without a known age -- checked in that
  # order so the guarantee is structural rather than dependent on every caller remembering
  # to supply a reason.
  if [ -z "$RC_AGE_H" ]; then
    [ -z "$RC_REASONS" ] && RC_REASONS="$RC_REASONS; cannot date $RC_DOC"
  elif [ "$RC_AGE_H" -ge "$full_after_hours" ]; then
    RC_REASONS="$RC_REASONS; $RC_DOC last written ${RC_AGE_H}h ago (>=${full_after_hours}h)"
  fi
  [ -n "$RC_MULTIDEV" ] && RC_REASONS="$RC_REASONS; multi-dev pattern (per-dev files + feed need the full read)"
  if [ -z "$RC_STAMP" ]; then
    RC_WHERE="no machine stamp in $RC_DOC, so the writing machine is not recorded"
    [ "$clock" = mtime ] && RC_REASONS="$RC_REASONS; no machine stamp in $RC_DOC (cannot confirm same machine)"
  elif [ "$(printf '%s' "$RC_STAMP" | tr '[:upper:]' '[:lower:]')" = "$(printf '%s' "$RC_HOST" | tr '[:upper:]' '[:lower:]')" ]; then
    RC_WHERE="written on this machine ('$RC_STAMP')"
  else
    RC_WHERE="written on '$RC_STAMP' (this machine: '$RC_HOST')"
    # A stamp may be an alias. Without git, we cannot confirm the other machine's work arrived.
    [ "$clock" = mtime ] && RC_REASONS="$RC_REASONS; machine stamp '$RC_STAMP' != host '$RC_HOST' -- the writing machine is UNCONFIRMED"
  fi
  if [ -z "$RC_REASONS" ] && [ -n "$ARRIVAL" ]; then
    echo "ARRIVAL BRIEFING — gate clean (0 FINDINGs); ${RC_PROV}; ${RC_WHERE}; single-doc pattern.${RC_BASIS}"
    echo "=> UNLESS the user asked for a full briefing: take the ARRIVAL PATH:"
    echo "   read $RC_DOC whole if it is at or under ~40KB; above that read ONLY its current-state portion"
    echo "   (up to its first History/Archive/Closed heading) and REPORT the unread remainder as a number."
    emit_doc_bound "$RC_DOC"
    echo "   Do NOT read the docket: the OPEN section below holds the counts the Open line needs."
    echo "   Deliver ONLY the short form in analyze-context Step 1: where the handoff came from, Do this, Last done, Next,"
    echo "   Blocked, Open and the \"brief me\" line. Drop a line with nothing to say."
    if [ -n "${ARRIVAL_SINCE:-}" ]; then
      RC_SINCE_N=$(git rev-list --count "$ARRIVAL_SINCE"..HEAD 2>/dev/null)
      echo "   ${RC_SINCE_N} commit(s) landed after $RC_DOC was last written; the handoff does not describe them,"
      echo "   so the Last done line covers them in plain words, with no shas (newest first, first 10 shown):"
      git log -n 10 --format='     %h %s' "$ARRIVAL_SINCE"..HEAD 2>/dev/null
      [ "${RC_SINCE_N:-0}" -gt 10 ] && echo "     ... and $((RC_SINCE_N - 10)) more (git log --oneline ${ARRIVAL_SINCE:0:7}..HEAD)"
    fi
    emit_arrival_surface
    echo "   NO memory topic files, specs, archive or other deep reads; NO reading helpers or subagents;"
    echo "   NO claim-check pass; NO test or verify runs."
    # The one Step 4.5 row the arrival path keeps. A question about THIS machine's own past action
    # is the one open item an arrival on this machine can answer that the departing one could not:
    # its logs and transcripts are local by design. The row was filed from a device-sync arrival
    # that relayed such a question to the owner instead, so skipping it here would skip it on the
    # only run it was built for. It is a few greps in the main thread, not a deep read.
    echo "   ONE lookup still runs (analyze-context Step 4.5's this-machine row): an open item or blocker that"
    echo "   names a past action of THIS machine ('${RC_HOST:-unknown}'), or says a thing lives only on it, is checked"
    echo "   against this machine's runtime logs and that day's session transcripts first; ask the owner"
    echo "   only what they do not answer."
    echo "   Then offer the full briefing on request (\"brief me\")."
    emit_arrival_build
    emit_arrival_unrun_tier "$RC_DOC"
    emit_open_facts
  elif [ -z "$RC_REASONS" ]; then
    echo "SAME-DAY RESUME CANDIDATE — gate clean (0 FINDINGs); ${RC_PROV}; ${RC_WHERE}; single-doc pattern.${RC_BASIS}"
    echo "=> UNLESS the user asked for a full briefing: take the SLIM PATH (analyze-handoff contract):"
    echo "   read $RC_DOC fully, deliver the 3-line summary (last completed / next intended / blocker)"
    if [ -n "${SAMEDAY_SINCE:-}" ]; then
      RC_SD_N=$(git rev-list --count "$SAMEDAY_SINCE"..HEAD 2>/dev/null)
      echo "   ${RC_SD_N} commit(s) landed after $RC_DOC was last written; carry their subjects and any owed-work lines below into the slim briefing's blocker and docket lines (newest first, first 10 shown):"
      git log -n 10 --format='     %h %s' "$SAMEDAY_SINCE"..HEAD 2>/dev/null
      [ "${RC_SD_N:-0}" -gt 10 ] && echo "     ... and $((RC_SD_N - 10)) more (git log --oneline ${SAMEDAY_SINCE:0:7}..HEAD)"
      RC_OWED=$(git log -n 10 --format='%x1f%h%n%b' "$SAMEDAY_SINCE"..HEAD 2>/dev/null | tr -d '\r' | awk '
        /^\037/ { sha = substr($0, 2); next }
        {
          low = tolower($0)
          if (low ~ /(^|[^a-z])(next session|not re-run|not run|owed|todo|follow-up)([^a-z]|$)/) {
            line = $0
            sub(/^[[:space:]]+/, "", line)
            if (line != "") print "     owed (" sha "): " line
          }
        }')
      if [ -n "$RC_OWED" ]; then
        echo "   owed-work line(s) from post-handoff commit bodies (carry into blocker and docket):"
        printf '%s\n' "$RC_OWED"
      fi
    fi
    emit_docket_contract "$RC_DOC"
    emit_carry_line
    echo "   Then offer the full briefing on request. Skip the deep content reads (memory/specs/archive)."
  else
    echo "FULL BRIEFING — reason(s): ${RC_REASONS#; }"
    # The eight-hour cutoff changes the briefing length, not the work due
    # after it. A FINDING (an offline fetch included) holds the start until
    # the sources are resolved, and the line says so: silence read as nothing
    # owed. Under the multi-dev pattern each per-dev handoff can owe a tier.
    if [ -n "$ARRIVAL" ]; then
      local held=""
      [ "${FINDINGS_N:-0}" -eq 0 ] || held=1
      emit_arrival_unrun_tier "$RC_DOC" "$held"
      for pd in HANDOFF-*.md; do
        [ -f "$pd" ] && [ "$pd" != "$RC_DOC" ] && emit_arrival_unrun_tier "$pd" "$held" "$pd"
      done
    fi
  fi
}

# ---------- UPGRADES state lines — called by BOTH the git and no-git paths ----------
# Pending DOCKET-INBOX filings at this project's root, its UPGRADE-QUEUE.md, and the
# `Upgrade:` lines landed in the last 30 days. The helper prints nothing when there is
# nothing to report. Called from both paths for the same reason as emit_resume_class
# (G#359): a hub project with no git would otherwise never see a handback left at its root.
# Every project can have these, so a missing helper is LOUD everywhere, never a silent skip.
emit_upgrade_status() {
  local usl
  usl="$(dirname "${BASH_SOURCE[0]}")/upgrade-status-line.sh"
  if [ -f "$usl" ]; then
    bash "$usl" | _arrival_unrouted
  else
    echo
    echo "== UPGRADES =="
    echo "could not check: upgrade-status-line.sh is missing beside currency-check.sh"
  fi
}

# ---------- RULED OUT: the owner's standing rulings — called by BOTH the git and no-git paths ----------
# Killed options and do-not-re-propose blocks in this project's docket, HANDOFF and memory index,
# plus any a recent commit removed and nothing holds now. A briefing built from current state
# cannot otherwise show a decision whose whole content is that something will NOT happen.
# The helper prints nothing when there is no ruling; a missing helper is LOUD everywhere.
emit_rulings() {
  local rl
  rl="$(dirname "${BASH_SOURCE[0]}")/rulings-line.sh"
  if [ -f "$rl" ]; then
    bash "$rl" | _arrival_unrouted
  else
    echo
    echo "== RULED OUT (owner rulings - do not re-propose) =="
    echo "RULED OUT: could not check -- rulings-line.sh is missing beside currency-check.sh"
  fi
}

# ---------- FOLLOW-UPS: dated checks due here and in the other projects -- BOTH paths, every mode ----------
# FOLLOW-UPS.md at a project root holds one `## YYYY-MM-DD · <title>` entry per dated check (Check /
# Evidence / Then / Hold bullets). The reader prints this project's due entries in full and one line per
# other project with a due entry, so a quiet project nobody opens still resurfaces; nothing due prints
# nothing. It runs once, before the report, so the OPEN count and the arrival surface read the same
# output the section prints. A missing helper or a crash is LOUD, never an empty section (G#444).
run_followups() {
  local fu c py="" out rc top
  FOLLOWUPS_OUT=""
  fu="$(dirname "${BASH_SOURCE[0]}")/followups.py"
  if [ ! -f "$fu" ]; then
    FOLLOWUPS_OUT="could not check: followups.py is missing beside currency-check.sh"
    return 0
  fi
  for c in python python3 py; do
    if command -v "$c" >/dev/null 2>&1 && "$c" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)' >/dev/null 2>&1; then
      py="$c"; break
    fi
  done
  if [ -z "$py" ]; then
    FOLLOWUPS_OUT="could not check: no Python 3.9+ on PATH"
    return 0
  fi
  top=$(git rev-parse --show-toplevel 2>/dev/null) || top=$(pwd)
  out=$("$py" "$fu" due --root "$top" 2>&1); rc=$?
  out=${out//$'\r'/}
  if [ "$rc" -ne 0 ]; then
    FOLLOWUPS_OUT="could not check: followups.py exited $rc (a crash, not a verdict): $(printf '%s\n' "$out" | tail -1)"
  else
    FOLLOWUPS_OUT="$out"
  fi
}

# ---------- TEST TIER: this project's last test tier -- git path ----------
# A tier's result used to reach only the session that started it: a wrap's quick tier came back red 50
# minutes after its commit, and the session the owner was in by then had already read the handoff and
# never heard of the red. Every test tier that ends under the central bootstrap's tier lock now leaves a
# per-project record (machine_load.py beside the hooks; CURRENCY_MACHINE_LOAD names another copy), and
# this section prints it: one "last tier:" line, plus the failing suites when it is red. A project with no
# record, or a machine whose machine_load.py writes none, prints nothing; a crash is LOUD (G#444). It runs
# once, before the report, so the short paths' lines read the same output the section prints.
run_test_tier() {
  local ml c py="" out rc top
  TEST_TIER_OUT=""
  TEST_TIER_RED=""
  ml="${CURRENCY_MACHINE_LOAD:-$HOME/.claude/machine_load.py}"
  [ -f "$ml" ] || return 0
  # A machine_load.py from before the records writes none, so there is nothing to read.
  grep -q 'tier-last' "$ml" 2>/dev/null || return 0
  for c in python python3 py; do
    if command -v "$c" >/dev/null 2>&1 && "$c" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 7) else 1)' >/dev/null 2>&1; then
      py="$c"; break
    fi
  done
  if [ -z "$py" ]; then
    TEST_TIER_OUT="TEST TIER: could not check -- no Python 3 on PATH"; TEST_TIER_RED=1
    return 0
  fi
  top=$(git rev-parse --show-toplevel 2>/dev/null) || top=$(pwd)
  out=$("$py" "$ml" tier-last --cwd "$top" 2>&1); rc=$?
  out=${out//$'\r'/}
  if [ "$rc" -ne 0 ]; then
    TEST_TIER_OUT="TEST TIER: could not check -- machine_load.py tier-last exited $rc (a crash, not a verdict): $(printf '%s\n' "$out" | tail -1)"
    TEST_TIER_RED=1
    return 0
  fi
  TEST_TIER_OUT="$out"
  case "$out" in "last tier: RED"*) TEST_TIER_RED=1 ;; esac
}

emit_test_tier() {
  [ -n "${TEST_TIER_OUT:-}" ] || return 0
  {
    echo
    echo "== TEST TIER =="
    printf '%s\n' "$TEST_TIER_OUT"
    echo "(a state line, not a FINDING -- carry it verbatim into the briefing / handoff; RED or could not check is an open item, from before this session's changes)"
  } | _arrival_unrouted
}

emit_followups() {
  [ -n "${FOLLOWUPS_OUT:-}" ] || return 0
  {
    echo
    echo "== FOLLOW-UPS =="
    echo "(state lines, not FINDINGs -- carry them into the briefing; check each due entry right after it, read-only)"
    printf '%s\n' "$FOLLOWUPS_OUT"
  } | _arrival_unrouted
}

# ---------- SIBLING REPOS: the other repos this project's CLAUDE.md pulls at session start -- BOTH paths ----------
# Some projects start every session by pulling OTHER repos too (a `cd <path> && git pull` block in their
# CLAUDE.md), and this gate fetched only the current one. One project's session start pulls two other
# repos: four sessions in a row ran this gate instead of that sequence, and in the fourth a sibling
# really was behind while the report said nothing about it. So each sibling the CLAUDE.md pulls is
# fetched (its upstream's remote only, bounded) and gets one line: how far behind it is, or why it could
# not be checked (two when one folder is pulled both plainly and with its own target). It tells; it never pulls, merges or touches a sibling's working tree.
# Its lines are state lines, never FINDINGs: a sibling behind does not make this project's handoff
# wrong, its remedy is the session-start sequence the CLAUDE.md already mandates, and some sibling
# repos drift ahead on their own (web edits), so a FINDING would turn routine same-day resumes into full
# briefings. emit_carry_line and emit_arrival_surface name the section on the short paths.
# CLAUDE.md text is never eval'd: quotes are stripped, `~` and $HOME are expanded here, and any other
# shell variable is reported, not expanded. Called from both paths for the same reason as
# emit_resume_class (G#359). A CLAUDE.md naming no sibling prints no section at all.
SIB_Q="'"
SIB_PATH_RE="(\"[^\"]*\"|${SIB_Q}[^${SIB_Q}]*${SIB_Q}|[^[:space:]&;|\"${SIB_Q}]+)"
SIB_CD_RE="^[[:space:]]*cd[[:space:]]+${SIB_PATH_RE}[[:space:]]*&&[[:space:]]*git[[:space:]]+pull([[:space:];&|].*)?\$"
SIB_GITC_RE="^[[:space:]]*git[[:space:]]+-C[[:space:]]+${SIB_PATH_RE}[[:space:]]+pull([[:space:];&|].*)?\$"
# git pull options whose value may come as the next word (`--depth 1`): that word is the option's value, not
# a remote or branch. Every entry REQUIRES a value; an option missing from this list makes its value read as a
# target, which says could not check (the visible direction), while a no-value option wrongly listed here would
# swallow a real target and answer with the upstream's count, so add only options that require one.
SIB_PULL_VALUE_OPTS=" --depth --deepen --shallow-since --shallow-exclude -j --jobs --upload-pack -o --server-option --negotiation-tip --refmap -s --strategy -X --strategy-option --cleanup "
# Guarded pulls declare one checkout per continuation line. Parse as data, never shell.
SIB_SYNC_RE="^[[:space:]]*--sync-repo[[:space:]]+${SIB_PATH_RE}([[:space:]].*)?\$"
SIB_GUARD="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)/../../device-sync/scripts/guarded-pull.py"
SIB_MAX=8

# One sibling, in a subshell that cds into it (never `git -C` with a /c/... path: MSYS rewrites it).
# Prints exactly one line. The fetch's output goes to /dev/null, never through $(...): a transport child
# that outlives a killed git would hold a captured pipe open and hang the gate.
_sib_check() {   # $1 = the path as written, $2 = its folder, $3 = the fetch bound in seconds
  (
    unset GIT_DIR GIT_WORK_TREE GIT_INDEX_FILE GIT_COMMON_DIR GIT_OBJECT_DIRECTORY GIT_NAMESPACE GIT_PREFIX
    cd "$2" 2>/dev/null || { echo "SIBLING $1: could not check -- no such folder"; exit 0; }
    if [ "$#" -gt 3 ]; then
      # Preserve the prior tracking tip on a rewind, including during a briefing.
      python "$SIB_GUARD" --check-remote "$3" --sync-repo . "$4" "$5" "$6" </dev/null >/dev/null 2>&1 || {
        echo "SIBLING $1: could not check -- verify declared target, fetch and history"; exit 0
      }
    fi
    b=$(git symbolic-ref --quiet --short HEAD 2>/dev/null) || { echo "SIBLING $1: could not check -- detached HEAD"; exit 0; }
    # The remote is decided BEFORE fetching: no upstream, no fetch.
    r=$(git config "branch.$b.remote" 2>/dev/null)
    if [ -z "$r" ] || [ -z "$(git config "branch.$b.merge" 2>/dev/null)" ]; then
      echo "SIBLING $1: could not check -- no upstream for $b"; exit 0
    fi
    if [ "$#" -gt 3 ]; then
      rc=0  # The guard already fetched this one declared branch.
    elif [ -n "$SIB_HAVE_TIMEOUT" ]; then
      GIT_TERMINAL_PROMPT=0 timeout "$3" git fetch --quiet "$r" </dev/null >/dev/null 2>&1; rc=$?
    else
      # No `timeout` command: a watchdog polls the background fetch and kills it at the bound.
      GIT_TERMINAL_PROMPT=0 git fetch --quiet "$r" </dev/null >/dev/null 2>&1 &
      pid=$!; t0=$SECONDS; rc=""
      while kill -0 "$pid" 2>/dev/null; do
        if [ $((SECONDS - t0)) -ge "$3" ]; then kill "$pid" 2>/dev/null; rc=124; break; fi
        sleep 0.2 2>/dev/null || sleep 1
      done
      [ -n "$rc" ] || { wait "$pid"; rc=$?; }
    fi
    if [ "$rc" -eq 124 ]; then echo "SIBLING $1: could not check -- fetch timed out after $3s"; exit 0; fi
    if [ "$rc" -ne 0 ]; then echo "SIBLING $1: could not check -- fetch failed (rc=$rc)"; exit 0; fi
    up=$(git rev-parse --abbrev-ref "@{upstream}" 2>/dev/null) && n=$(git rev-list --count "HEAD..@{upstream}" 2>/dev/null) \
      || { echo "SIBLING $1: could not check -- no upstream for $b"; exit 0; }
    echo "SIBLING $1: behind $n ($b vs $up)"
  ) 2>/dev/null
}

emit_sibling_repos() {
  local root self line raw shown pre rest dir cdir wdir why s dup t a args skip explicit n=0 more=0 hdr="" seen=() words=() identity=() SIB_HAVE_TIMEOUT=""
  root=$(git rev-parse --show-toplevel 2>/dev/null) || root=$(pwd)
  [ -f "$root/CLAUDE.md" ] || return 0
  t=${CURRENCY_SIBLING_TIMEOUT:-15}
  case "$t" in ''|*[!0-9]*) t=15 ;; esac
  t=$((10#$t)); [ "$t" -ge 1 ] || t=15
  command -v timeout >/dev/null 2>&1 && SIB_HAVE_TIMEOUT=1
  # The project's own repository, by git common dir: its own `cd <this repo> && git pull` line and a
  # linked worktree of it are never listed. -ef, not a string compare: Windows paths differ in case.
  self=$(cd "$root" 2>/dev/null && s=$(git rev-parse --git-common-dir 2>/dev/null) && cd "$s" && pwd -P)
  while IFS= read -r line || [ -n "$line" ]; do
    line=${line%$'\r'}
    identity=()
    if [[ $line =~ $SIB_CD_RE ]] || [[ $line =~ $SIB_GITC_RE ]]; then
      raw=${BASH_REMATCH[1]}; args=${BASH_REMATCH[2]}
    elif [[ $line =~ $SIB_SYNC_RE ]]; then
      raw=${BASH_REMATCH[1]}; args=""
      read -r -a words <<< "${BASH_REMATCH[2]}"
      identity=("${words[0]:-}" "${words[1]:-}" "${words[2]:-}")
    else
      continue
    fi
    # What follows `pull`: a flag is fine (with its value, SIB_PULL_VALUE_OPTS), and so is a command chained
    # after it (`;`, `&&`, `|`, glued to the last word or not), but a remote or branch named
    # on the line is a target the gate does not check. That line says could not check, never the configured
    # upstream's count for a pull that goes somewhere else.
    explicit=""; skip=""
    args=${args%%[;&|]*}   # a command chained after the pull ends it, whether or not a space comes first
    read -r -a words <<< "$args"
    for a in ${words[@]+"${words[@]}"}; do
      if [ -n "$skip" ]; then skip=""; continue; fi
      case "$a" in
        '#'*) break ;;
        -*) case "$SIB_PULL_VALUE_OPTS" in *" $a "*) skip=1 ;; esac ;;
        *) explicit=1; break ;;
      esac
    done
    case "$raw" in
      \"*\"|\'*\') shown=${raw:1:${#raw}-2} ;;
      *) shown=$raw ;;
    esac
    pre=""; rest=$shown
    case "$rest" in
      "~"|'$HOME'|'${HOME}') pre=$HOME; rest="" ;;
      "~/"*) pre=$HOME; rest=${rest:1} ;;
      '$HOME/'*) pre=$HOME; rest=${rest:5} ;;
      '${HOME}/'*) pre=$HOME; rest=${rest:7} ;;
    esac
    why=""; dir=""; cdir=""
    [ "${#identity[@]}" -eq 0 ] || explicit="checked ${identity[*]}"
    case "$rest" in *'$'*) why="the path uses a shell variable the gate does not expand" ;; esac
    if [ -z "$why" ]; then
      dir=$pre$rest
      case "$dir" in /*|[A-Za-z]:[/\\]*) ;; *) dir="$root/$dir" ;; esac
      if [ ! -d "$dir" ]; then
        why="no such folder"
      else
        cdir=$(cd "$dir" 2>/dev/null && unset GIT_DIR GIT_WORK_TREE GIT_COMMON_DIR \
          && s=$(git rev-parse --git-common-dir 2>/dev/null) && cd "$s" && pwd -P)
        if [ -z "$cdir" ]; then
          why="not a git repository"
        else
          [ -n "$self" ] && [ "$cdir" -ef "$self" ] && continue
          # De-duplicated by the checked-out folder, not the common dir: two linked worktrees of one sibling
          # repo hold their own branches and upstreams, so each gets its own line; one folder named twice gets one.
          # Keyed on the kind of pull too: a folder pulled plainly AND with its own target gets both lines, so a
          # plain pull's count can never stand in for the target the gate did not check, in either order.
          wdir=$(cd "$dir" 2>/dev/null && unset GIT_DIR GIT_WORK_TREE GIT_COMMON_DIR \
            && s=$(git rev-parse --show-toplevel 2>/dev/null) && cd "$s" && pwd -P)
          [ -n "$wdir" ] || wdir=$dir
          dup=""
          for s in ${seen[@]+"${seen[@]}"}; do
            [ "${s%%|*}" = "x$explicit" ] && [ "$wdir" -ef "${s#*|}" ] && dup=1 && break
          done
          [ -n "$dup" ] && continue
          seen+=("x$explicit|$wdir")
        fi
      fi
    fi
    [ -z "$why" ] && [ "$explicit" = 1 ] && why="the pull names its own remote or branch, which the gate does not check"
    if [ "$n" -ge "$SIB_MAX" ]; then more=$((more + 1)); continue; fi
    n=$((n + 1))
    if [ -z "$hdr" ]; then
      hdr=1
      echo
      echo "== SIBLING REPOS (other repos this project's CLAUDE.md pulls at session start) =="
      # The routing line keeps the other sections' "(state lines, not FINDINGs -- carry " form, which
      # _arrival_unrouted drops under --arrival; the arrival path routes these lines itself.
      echo "(state lines, not FINDINGs -- carry them into the briefing; a sibling behind or not checked means this project's session-start sequence (its CLAUDE.md) did not run here: run it before other work)"
    fi
    if [ -n "$why" ]; then
      echo "SIBLING $shown: could not check -- $why"
    else
      _sib_check "$shown" "$dir" "$t" ${identity[@]+"${identity[@]}"}
    fi
  done < "$root/CLAUDE.md"
  [ "$more" -gt 0 ] && echo "SIBLING REPOS: could not check $more more (the gate checks at most $SIB_MAX sibling repos)"
  return 0
}

# Counts the short paths key on: every SIBLING line, and those behind (N > 0) or not checked.
count_sibling_lines() {   # $1 = captured output holding the SIBLING REPOS section
  SIBLING_LINES_N=$(printf '%s\n' "$1" | grep -c '^SIBLING ')
  SIBLING_STALE_N=$(printf '%s\n' "$1" | grep -cE '^SIBLING .*(: behind [1-9][0-9]* \(|could not check)')
}

# ---------- no-git fallback ----------
if ! git rev-parse --git-dir >/dev/null 2>&1; then
  echo
  echo "== NO-GIT =="
  echo "Not a git repo. Staleness must be judged from file mtimes + in-content dates:"
  for f in "${DOCS[@]}"; do
    # mtime chain is GNU-first then BSD: GNU `date -r <file>` / `stat -c`; macOS/BSD
    # `date -r` wants an epoch (fails on a filename) and `stat -c` is illegal, so both
    # fall through to BSD `stat -f`. (Per a 2026-06-10 field report, Bug 2.)
    [ -f "$f" ] || continue
    echo "  $f  last-modified: $(date -r "$f" '+%Y-%m-%d %H:%M' 2>/dev/null || stat -c '%y' "$f" 2>/dev/null || stat -f '%Sm' -t '%Y-%m-%d %H:%M' "$f" 2>/dev/null)"
    # Epoch age (same GNU-first-then-BSD fallback chain) so ">7 days" becomes a machine
    # verdict, not a prose aside the reader may skip. Age alone is NOT divergence evidence
    # (the git path blocks on divergence, never on age) — so this is a NOTE the briefing
    # header must surface, never a blocking FINDING; in-content dates arbitrate currency.
    # (Review-fleet 2026-07-05: a FINDING here halted every session start of any healthy
    # low-activity no-git project.)
    F_EPOCH=$(date -r "$f" '+%s' 2>/dev/null || stat -c '%Y' "$f" 2>/dev/null || stat -f '%m' "$f" 2>/dev/null)
    if [ -n "$F_EPOCH" ]; then
      AGE_D=$(( ($(date +%s) - F_EPOCH) / 86400 ))
      [ "$AGE_D" -gt 7 ] && echo "NOTE stale-doc-nogit: $f last modified ${AGE_D}d ago (>7d, no git to verify) — flag staleness in the briefing header; confirm currency from in-content dates"
    fi
  done
  # G#359: emit the SAME routing signal here. The primary doc is the first that exists,
  # matching the git path's $DOC selection; age comes from mtime rather than a commit,
  # which is the only dating evidence a no-git project has. There is deliberately NO
  # commits-behind analogue — a project with no history cannot have work land "after the
  # wrap" in any observable way, so the gate is dropped rather than faked, and the class
  # line says so instead of implying a check that did not run.
  # The SIBLING REPOS section prints here too (G#359), and is counted before the class block reads it.
  SIBLING_OUT=$(emit_sibling_repos | _arrival_unrouted)
  if [ -n "$SIBLING_OUT" ]; then printf '%s\n' "$SIBLING_OUT"; fi
  count_sibling_lines "$SIBLING_OUT"
  run_followups
  NG_DOC=""
  for f in "${DOCS[@]}"; do [ -f "$f" ] && NG_DOC="$f" && break; done
  if [ -n "$NG_DOC" ]; then
    NG_EPOCH=$(date -r "$NG_DOC" '+%s' 2>/dev/null || stat -c '%Y' "$NG_DOC" 2>/dev/null || stat -f '%m' "$NG_DOC" 2>/dev/null)
    NG_AGE_H=""
    [ -n "${NG_EPOCH:-}" ] && NG_AGE_H=$(( ($(date +%s) - NG_EPOCH) / 3600 ))
    emit_resume_class "$NG_DOC" "$NG_AGE_H" "" \
      "$NG_DOC last modified ${NG_AGE_H:-?}h ago (mtime — no git)" \
      " Basis: mtime + machine stamp only; no commits-behind check exists without git." mtime
  fi
  emit_upgrade_status
  emit_rulings
  emit_followups
  echo
  echo "== VERDICT =="
  echo "No git history to verify currency against. Any NOTE above => flag staleness in the briefing header; in-content dates are the staleness evidence."
  exit 0
fi

DOC=""
for f in "${DOCS[@]}"; do [ -f "$f" ] && DOC="$f" && break; done

# $DOC is the PRIMARY (first-found) doc — LAG, HEADER, and RESUME CLASS stay single-doc by
# design. But a divergent-fork survey must cover EVERY present doc: a project can carry a stale
# CONTEXT.md fork while HANDOFF.md (surveyed as primary) is clean, and first-found-only would
# never look at it. PRESENT_DOCS is the full survey set.
PRESENT_DOCS=()
for f in "${DOCS[@]}"; do [ -f "$f" ] && PRESENT_DOCS+=("$f"); done

# Every report section runs inside ONE captured function so the RESUME CLASS block at the
# bottom can count FINDING lines MECHANICALLY — they are emitted inside while-loop subshells,
# so a flag variable could never see them, and a prose-only "if no FINDINGs above" gate lets
# the classifier headline contradict a finding (review-fleet 2026-07-04, primary #2).
# Output is printed verbatim after capture; section behavior is unchanged.
emit_report() {
echo
echo "== FETCH =="
# Hardened per a 2026-06-10 field report: GIT_TERMINAL_PROMPT=0 (a credential
# prompt would hang session start forever), timeout when available, and a failed
# fetch surfaces as a FINDING (stale remote view invalidates the currency gate)
# instead of silently passing as "no new branches".
if command -v timeout >/dev/null 2>&1; then
  FETCH_OUT=$(GIT_TERMINAL_PROMPT=0 timeout 30 git fetch --all 2>&1)
else
  FETCH_OUT=$(GIT_TERMINAL_PROMPT=0 git fetch --all 2>&1)
fi
FETCH_RC=$?
if [ "$FETCH_RC" -ne 0 ]; then
  echo "FINDING fetch-failed (rc=$FETCH_RC — offline / auth / timeout): remote view is STALE; branch survey + upstream checks below are unreliable"
fi
NEWBR=$(printf '%s\n' "$FETCH_OUT" | grep -i 'new branch' || true)
if [ -n "$NEWBR" ]; then printf '%s\n' "$NEWBR" | sed 's/^/FINDING new-remote-branch: /'; elif [ "$FETCH_RC" -eq 0 ]; then echo "fetched; no new branches"; fi

echo
echo "== WORKTREES =="
CUR_WT=$(git rev-parse --show-toplevel)
CUR_TS=$(git log -1 --format=%ct HEAD 2>/dev/null || echo 0)
git worktree list --porcelain | awk '/^worktree /{sub(/^worktree /,""); print}' | while read -r wt; do
  [ "$wt" = "$CUR_WT" ] && continue
  TS=$(git -C "$wt" log -1 --format=%ct HEAD 2>/dev/null || echo 0)
  if [ "$TS" -gt "$CUR_TS" ]; then
    echo "FINDING newer-sibling-worktree: $wt  ($(git -C "$wt" log -1 --format='%h %ai' HEAD 2>/dev/null))"
  fi
done
# The loop above sees only a NEWER commit, so a stopped build helper's uncommitted partial diff printed
# nothing (measured once: a restart stranded a helper's 9-file diff, saved later by hand). The shared
# helper names every linked worktree holding work HEAD does not carry, an emptied or prunable one, and a
# stranded mutation battery. Its lines are NOTEs, never FINDINGs; emit_carry_line carries them on the
# slim path and emit_open_facts counts them on the arrival path. A missing helper is told so, never skipped.
WTN="$(dirname "${BASH_SOURCE[0]}")/worktrees-note.sh"
if [ -f "$WTN" ]; then
  bash "$WTN"
else
  echo "WORKTREES: could not check -- analyze-context/scripts/worktrees-note.sh is not installed"
fi
echo "(current worktree: $CUR_WT)"

echo
echo "== UPSTREAM =="
UP=$(git log HEAD..@{upstream} --oneline 2>/dev/null | head -5)
if [ -n "$UP" ]; then printf '%s\n' "$UP" | sed 's/^/FINDING unpulled-upstream: /'; else echo "no upstream drift (or no upstream configured)"; fi

# The other repos this project's CLAUDE.md pulls at session start (state lines; prints nothing when none).
emit_sibling_repos

if [ -n "$DOC" ]; then
  echo
  echo "== BRANCH SURVEY (every present doc) =="
  # Union of: 10 most-recently-committed refs + any ref committed in the last 24h.
  # Supersession test, not recency: a branch doc-blob is silent only if that exact content
  # appears somewhere in HEAD's history of the doc (covers squash-merges); any blob outside
  # HEAD's history is a divergent fork REGARDLESS OF AGE. (A timestamp guard here silently
  # converted "divergent fork older than HEAD's copy" into "ignore" — an unmerged fork >7
  # days old was permanently invisible while the survey printed the all-clear below.)
  NOW=$(date +%s); TH=$((NOW - 86400))
  # Precompute the surveyed ref set ONCE and report how many refs the window LEFT OUT — a
  # divergent fork on an 11th-oldest branch is outside the window and invisible; the reader
  # must know the survey was partial (0 excluded = the window covered every ref).
  ALL_REFS=$(git for-each-ref --sort=-committerdate refs/heads refs/remotes --format='%(refname:short) %(committerdate:unix)' | grep -v '/HEAD$')
  SURVEYED=$(printf '%s\n' "$ALL_REFS" | awk -v t="$TH" 'NR<=10 || $2>t {print $1}' | sort -u)
  TOTAL_N=$(printf '%s\n' "$ALL_REFS" | grep -c .)
  SURVEYED_N=$(printf '%s\n' "$SURVEYED" | grep -c .)
  EXCLUDED_N=$(( TOTAL_N - SURVEYED_N ))
  echo "refs surveyed: $SURVEYED_N of $TOTAL_N (window = 10 most-recent refs + any committed in the last 24h); $EXCLUDED_N older ref(s) NOT surveyed for divergence"
  for D in "${PRESENT_DOCS[@]}"; do
    CUR_HASH=$(git ls-tree HEAD -- "$D" 2>/dev/null | awk '{print $3}')
    if [ -z "$CUR_HASH" ]; then
      # $D is on disk but absent from HEAD's tree: untracked/uncommitted on this branch.
      # Two distinct cases (review-fleet 2026-07-05): a surveyed ref carrying a committed copy
      # means two sources genuinely COMPETE -> one conflict FINDING (suppressing the per-branch
      # divergence noise). No carrier anywhere -> a single local copy with nothing to arbitrate
      # -> advisory NOTE only; an untracked-but-only copy must never halt a session (RESUME
      # CLASS already routes an untracked PRIMARY doc to the full briefing non-blockingly).
      CARRIERS=0
      for br in $SURVEYED; do
        git ls-tree "$br" -- "$D" 2>/dev/null | grep -q . && CARRIERS=$((CARRIERS+1))
      done
      if [ "$CARRIERS" -gt 0 ]; then
        echo "FINDING doc-untracked-conflict: $D is on disk but absent from HEAD's tree while $CARRIERS surveyed ref(s) carry a committed copy — competing sources; resolve which is authoritative (per-branch divergence findings suppressed as noise)"
      else
        echo "NOTE doc-untracked: $D is on disk with no committed copy on any surveyed ref — single local copy, not a source conflict; mtime + in-content dates are its currency evidence"
      fi
      continue
    fi
    HIST_BLOBS=$(git log -m --no-abbrev --no-renames --raw --format= HEAD -- "$D" 2>/dev/null | awk '$4 !~ /^0+$/ {print $4}' | sort -u)
    printf '%s\n' "$SURVEYED" | while read -r br; do
      [ -n "$br" ] || continue
      H=$(git ls-tree "$br" -- "$D" 2>/dev/null | awk '{print $3}')
      if [ -n "$H" ] && [ "$H" != "$CUR_HASH" ] && ! printf '%s\n' "$HIST_BLOBS" | grep -qx "$H"; then
        echo "FINDING divergent-branch-doc: $br carries $D content absent from HEAD's history  ($(git log -1 --format='%h %ai' "$br" -- "$D" 2>/dev/null))"
      fi
    done
  done
  echo "(silence above = no surveyed branch carries a present doc's content outside HEAD's history)"

  # --- Per-dev handoff drift (S1) — NON-BLOCKING NOTEs by design ---
  # Per-dev HANDOFF-<dev>.md files had ZERO currency check before this: the primary loop above
  # only iterates the shared-doc set (DOCS never globs HANDOFF-*). They are surveyed here with
  # the SAME supersession test, but emitted as NOTE, never FINDING — on a multi-dev repo a
  # teammate's branch legitimately carries their own newer per-dev content, so a FINDING would
  # STOP-storm normal divergence (S1). A NOTE surfaces "a newer copy of <file> lives on <ref>"
  # so the resumer (analyze-context, which resolves the dev identity) can act on its OWN file,
  # without halting synthesis. Scoped inside the primary-DOC block so $SURVEYED/$PRESENT_DOCS
  # are defined; a repo with per-dev files but NO shared doc still gets the RESUME-CLASS
  # multi-dev FULL-briefing force plus analyze-context's direct per-dev reads.
  PERDEV_DOCS=()
  for pd in HANDOFF-*.md; do [ -f "$pd" ] && PERDEV_DOCS+=("$pd"); done
  if [ "${#PERDEV_DOCS[@]}" -gt 0 ]; then
    echo
    echo "== PER-DEV HANDOFF DRIFT (non-blocking; multi-dev divergence is normal) =="
    for D in "${PERDEV_DOCS[@]}"; do
      # skip a per-dev file already surveyed as a primary doc (explicit-arg invocation) — avoid a
      # confusing double-report (FINDING from the primary loop + NOTE here).
      skip=""; for pdd in "${PRESENT_DOCS[@]}"; do [ "$pdd" = "$D" ] && skip=1 && break; done
      [ -n "$skip" ] && continue
      CUR_HASH=$(git ls-tree HEAD -- "$D" 2>/dev/null | awk '{print $3}')
      if [ -z "$CUR_HASH" ]; then
        echo "NOTE perdev-untracked: $D is on disk but not committed on HEAD — local per-dev copy; mtime + in-content dates are its currency evidence"
        continue
      fi
      HIST_BLOBS=$(git log -m --no-abbrev --no-renames --raw --format= HEAD -- "$D" 2>/dev/null | awk '$4 !~ /^0+$/ {print $4}' | sort -u)
      printf '%s\n' "$SURVEYED" | while read -r br; do
        [ -n "$br" ] || continue
        H=$(git ls-tree "$br" -- "$D" 2>/dev/null | awk '{print $3}')
        if [ -n "$H" ] && [ "$H" != "$CUR_HASH" ] && ! printf '%s\n' "$HIST_BLOBS" | grep -qx "$H"; then
          echo "NOTE perdev-divergent: $br carries $D content absent from HEAD's history  ($(git log -1 --format='%h %ai' "$br" -- "$D" 2>/dev/null)) — if $D is YOURS a newer copy exists there; a teammate's divergence is normal"
        fi
      done
    done
    echo "(silence above = no surveyed branch carries per-dev handoff content outside HEAD's history)"
  fi

  echo
  echo "== RECENT $DOC COMMITS — all refs, 7 days, reachability vs HEAD =="
  git log --all --since='7 days ago' --format='%h %ai %s' -- "$DOC" 2>/dev/null | head -10 | while read -r line; do
    SHA=${line%% *}
    if git merge-base --is-ancestor "$SHA" HEAD 2>/dev/null; then
      echo "ok       $line"
    else
      echo "FINDING not-reachable-from-HEAD: $line"
    fi
  done

  echo
  echo "== LAG =="
  # `git log -- <untracked-path>` exits 0 with EMPTY output, so an `|| echo` fallback is
  # dead code — test the output, not the exit code, or an uncommitted doc prints a blank.
  LAST_DOC=$(git log -1 --format='%ai (%h)' -- "$DOC" 2>/dev/null)
  echo "$DOC last commit:   ${LAST_DOC:-never committed — $DOC is on disk but has no history reachable from HEAD (untracked/uncommitted; check BRANCH SURVEY for other refs)}"
  echo "repo HEAD commit:  $(git log -1 --format='%ai (%h)' 2>/dev/null)"
  LAST_DOC_SHA=$(git log -1 --format=%H -- "$DOC" 2>/dev/null)
  if [ -n "$LAST_DOC_SHA" ]; then
    echo "commits since last $DOC touch: $(git rev-list --count "$LAST_DOC_SHA"..HEAD 2>/dev/null)"
  fi

  echo
  echo "== HEADER STAMPS (advisory only — never proof of currency; truncated to 200 chars) =="
  grep -m6 -E '^\*\*(Updated|Last write from|Machine|Branch|Author|Summary):' "$DOC" 2>/dev/null | cut -c1-200 || echo "(no structured header stamps found)"
else
  echo
  echo "== NO PRIMARY DOC ON DISK =="
  # cwd has no handoff doc — check whether any ref carries one (wrong-branch / fresh-clone signal).
  # Iterate the full supported doc set (not just root HANDOFF.md) so a doc that lives only under
  # context/ — or as CONTEXT.md / continuation/context.md — on another ref is still detected.
  git for-each-ref --sort=-committerdate refs/heads refs/remotes --format='%(refname:short)' | head -10 | while read -r br; do
    for D in "${DOCS[@]}"; do
      if git ls-tree "$br" -- "$D" 2>/dev/null | grep -q .; then
        echo "FINDING doc-exists-elsewhere: $br carries $D but the current checkout does not"
      fi
    done
  done
fi

echo
echo "== MEMORY DIR (out-of-repo convention) =="
MAIN_WT=$(git worktree list --porcelain | awk '/^worktree /{sub(/^worktree /,""); print; exit}')
if command -v cygpath >/dev/null 2>&1; then NATIVE=$(cygpath -w "$MAIN_WT"); else NATIVE="$MAIN_WT"; fi
SLUG=$(printf '%s' "$NATIVE" | sed 's/[^A-Za-z0-9]/-/g')
echo "expected: ~/.claude/projects/$SLUG/memory/"
if [ "$MAIN_WT" != "$CUR_WT" ]; then
  echo "NOTE: running in a LINKED WORKTREE — memory keys off the MAIN checkout path above, not this worktree's path."
fi
if [ -d "$HOME/.claude/projects/$SLUG/memory" ]; then
  echo "exists: yes ($(ls "$HOME/.claude/projects/$SLUG/memory" 2>/dev/null | wc -l | tr -d ' ') files)"
else
  echo "exists: no"
fi

# Production parity for a project that declares a deploy target (deploy-parity.json); prints
# nothing otherwise. A missing helper must be LOUD for a declaring project, never silent.
DPL="$(dirname "${BASH_SOURCE[0]}")/deploy-parity-line.sh"
if [ -f "$DPL" ]; then
  bash "$DPL"
elif [ -f "$CUR_WT/deploy-parity.json" ]; then
  echo
  echo "== DEPLOY PARITY =="
  echo "production: could not check -- deploy-parity-line.sh is missing beside currency-check.sh"
fi

# CI verdict for a project that declares GitHub Actions workflows; prints nothing otherwise.
# Same contract as the parity line: a state, never a FINDING; a missing helper is LOUD for a
# declaring project.
CVL="$(dirname "${BASH_SOURCE[0]}")/ci-verdict-line.sh"
if [ -f "$CVL" ]; then
  bash "$CVL"
elif compgen -G "$CUR_WT/.github/workflows/*.yml" >/dev/null \
     || compgen -G "$CUR_WT/.github/workflows/*.yaml" >/dev/null; then
  echo
  echo "== CI =="
  echo "CI: could not check - ci-verdict-line.sh is missing beside currency-check.sh"
fi

# This project's last test tier (state lines; prints nothing when it has no record).
emit_test_tier

# Shared tools installed centrally (~/.claude/site-tools/): when the install exists, its own line
# script decides, and it prints nothing for a project it does not list that has no
# site-tools.json. A project that declares site-tools.json with nothing installed is LOUD.
STL="$HOME/.claude/site-tools/site-tools-line.py"
if [ -f "$STL" ]; then
  STL_PY=""
  for c in python py python3; do
    if command -v "$c" >/dev/null 2>&1 && "$c" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)' >/dev/null 2>&1; then
      STL_PY="$c"; break
    fi
  done
  if [ -n "$STL_PY" ]; then
    "$STL_PY" "$STL" --root "$CUR_WT" || true
  elif [ -f "$CUR_WT/site-tools.json" ]; then
    echo
    echo "== SITE TOOLS =="
    echo "SITE TOOLS: could not check -- no Python 3.9+ on PATH"
  fi
elif [ -f "$CUR_WT/site-tools.json" ]; then
  echo
  echo "== SITE TOOLS =="
  echo "SITE TOOLS: could not check -- this project declares site-tools.json but ~/.claude/site-tools/ is not installed (run bootstrap in the central repo)"
fi

emit_upgrade_status
emit_rulings
emit_followups
}

run_followups
run_test_tier
REPORT=$(emit_report | _arrival_unrouted)
printf '%s\n' "$REPORT"
FINDINGS_N=$(printf '%s\n' "$REPORT" | grep -c '^FINDING')
WORKTREE_LINES_N=$(printf '%s\n' "$REPORT" | grep -cE '^(NOTE worktree-|WORKTREES: could not check)')
count_sibling_lines "$REPORT"

if [ -n "$DOC" ]; then
  # The commit time travels with the handoff. Later commits supply the short formats' lists.
  LAST_DOC_SHA=$(git log -1 --format=%H -- "$DOC" 2>/dev/null)
  DOC_EPOCH=$(git log -1 --format=%ct -- "$DOC" 2>/dev/null)
  BEHIND_N=$(git rev-list --count "${LAST_DOC_SHA:-HEAD}"..HEAD 2>/dev/null)
  GIT_REASONS=""
  AGE_H=""
  if [ -z "${DOC_EPOCH:-}" ]; then
    GIT_REASONS="$GIT_REASONS; $DOC has no commit history (never committed)"
  elif [ -z "$(git ls-tree --name-only HEAD -- "$DOC")" ]; then
    GIT_REASONS="$DOC is absent from HEAD (cannot date this copy)"
  else
    AGE_H=$(( ($(date +%s) - DOC_EPOCH) / 3600 ))
  fi
  if [ -n "$ARRIVAL" ]; then
    [ "${BEHIND_N:-0}" -gt 0 ] && ARRIVAL_SINCE="$LAST_DOC_SHA"
  else
    [ "${BEHIND_N:-0}" -gt 0 ] && SAMEDAY_SINCE="$LAST_DOC_SHA"
  fi
  emit_resume_class "$DOC" "$AGE_H" "$GIT_REASONS" \
    "last $DOC commit ${AGE_H:-?}h ago; ${BEHIND_N:-0} commit(s) since" "" git
fi

echo
echo "== VERDICT =="
echo "Any FINDING line above => STOP: resolve source-of-truth with the user BEFORE reading content files."
if [ -n "$ARRIVAL" ]; then
  echo "No FINDING lines => follow the RESUME CLASS above (ARRIVAL BRIEFING: only the short read it lists; FULL BRIEFING: the full content reads). Re-run this script after any git switch/pull/reset."
else
  echo "No FINDING lines => proceed to content reads (RESUME CLASS above says full vs slim). Re-run this script after any git switch/pull/reset."
fi
