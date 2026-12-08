#!/usr/bin/env bash
# session-evidence.sh — consolidated end-of-session evidence gatherer for update-context.
# Read-only on the project: the only files it writes are its own captures, in the git dir, never the
# work tree. Prints a structured report. TRIAGE lines must each be classified in the audit artifact;
# THRESHOLD lines trigger the rotation / memory-hygiene pass. Exits 0, or 2 for an unknown argument.
#
# Usage: bash session-evidence.sh             the whole report, once per wrap; also saved to a capture
#        bash session-evidence.sh --hygiene   only the HYGIENE scan, for the re-check after the writes
#
# SE_CAPTURE_DIR moves the capture out of the git dir.

set -u

# A typo must not fall through to the whole report: it would cost the full run and read as the scan
# that was asked for (G#448).
case "$#:${1:-}" in
  0:) SE_MODE=full ;;
  1:--hygiene) SE_MODE=hygiene ;;
  *)
    echo "session-evidence.sh: unknown argument: $*" >&2
    echo "usage: bash session-evidence.sh [--hygiene]" >&2
    exit 2
    ;;
esac

# Emit the captured VALUE of every ACTIVE marker matching an ERE, one per line.
#
# G#505: there are now TWO inline markers (rotation-hold, rotation-threshold) and there
# will be more. The fence / blockquote / indented-code / inline-code awareness below is
# the hard part and is easy to get subtly wrong, so it lives in ONE operation both
# markers funnel through rather than being copied per marker (G#352). A second
# hand-copied scanner is exactly the artifact nothing compares and that drifts silently
# while its own callers keep passing (G#415).
#
# $1 = file, $2 = match ERE (applied to the comment body), $3 = ERE stripped from the
# front of each match to leave the captured value.
#
# Marker (HTML comment): <!-- rotation-hold: until YYYY-MM-DD reason -->
#
# FAIL-SAFE bias (the design axis this function turns on): the dangerous failure is a
# MISSED real marker -> a doc the author held gets rotated/archived = data loss. Over-holding
# (dropping a documented example) is merely a deferred rotation the operator can see and undo.
# So the marker match is PERMISSIVE (never miss a real one) and only HIGH-CONFIDENCE quotes are
# rejected:
#   - the comment body may contain '>' (only '-->' closes an HTML comment) and stray formatting
#     backticks -> both tolerated, so an '-> arrow' or a code-formatted date never drops a marker;
#   - only the HEAD 'until' date is read, so a date in the free-text reason cannot forge/mask a hold;
#   - a marker is treated as QUOTED (ignored) only when it sits in a fenced code block (CommonMark
#     rule: a CLOSING fence carries NO info string, so ```lang is content, not a close), a
#     blockquote, an indented code block (>=4 spaces or a tab -- the writer emits markers at the
#     top level, never indented), or is wrapped whole in inline-code backticks.
#
# $4 = 1 turns on full inline-code-span tokenizing (CommonMark: a run of N backticks opens a span
# that the next run of exactly N closes; an unmatched run is literal), so a comment anywhere INSIDE
# a span is quoted, not only one wrapped whole. Only the paired-region scan passes it. The hold and
# threshold scans keep the permissive default: for them a missed real marker is data loss, while
# for the region scan a false THRESHOLD on a quoted pair is the cost (a docket row quoting
# `<!-- X --> ... <!-- /X -->` in one span raised "restore it" when the row was archived).
_active_marker_values() {
  awk -v pat="$2" -v strip="$3" -v cs="${4:-0}" '
    # Index just past the backtick run that closes the span opened at t, or -N (N = the opener
    # length) when no run of exactly N follows on the line: an unmatched opener is literal text.
    function span_end(str, t,   n, p, q, r, L) {
      L = length(str)
      n = 0; while (substr(str, t + n, 1) == "`") n++
      p = t + n
      while (p <= L) {
        q = index(substr(str, p), "`")
        if (q == 0) break
        p = p + q - 1
        r = 0; while (substr(str, p + r, 1) == "`") r++
        if (r == n) return p + r
        p += r
      }
      return -n
    }
    # Collect the head "until" date of each ACTIVE marker on a line: print it directly when
    # buffer==0 (outside any fence), or hold it in buf[] when buffer==1 (inside a fence that has
    # not yet closed) so it can be dropped on a real close or flushed if the fence never closes.
    function scan(line, buffer,   rest, s, after, e, cmt, before, aft, d, t, k) {
      rest = line
      while ((s = index(rest, "<!--")) > 0) {
        if (cs && (t = index(rest, "`")) > 0 && t < s) {   # a code span may open before this comment
          k = span_end(rest, t)
          if (k > 0) rest = substr(rest, k)                 # skip the whole span, and any comment in it
          else rest = substr(rest, t - k)                   # unmatched opener: skip its backticks only
          continue
        }
        after = substr(rest, s + 4)
        e = index(after, "-->")
        if (e == 0) break                         # no closing --> : not a complete comment
        cmt = substr(after, 1, e - 1)             # body (may contain > and backticks)
        before = (s > 1) ? substr(rest, s - 1, 1) : ""
        aft = substr(rest, s + 4 + e + 2, 1)      # char immediately after -->
        if (before != "`" || aft != "`") {        # NOT wrapped whole in inline code
          gsub(/`/, "", cmt)                       # drop formatting backticks inside the comment
          if (match(cmt, pat)) {
            d = substr(cmt, RSTART, RLENGTH); sub(strip, "", d)
            if (buffer) buf[++bn] = d; else print d
          }
        }
        rest = substr(rest, s + 4 + e + 2)        # continue scanning after this comment
      }
    }
    {
      raw = $0
      if (match(raw, /^ {0,3}(`{3,}|~{3,})/)) {    # a fence line (open or close)
        m = substr(raw, RSTART, RLENGTH); sub(/^ +/, "", m)
        mc = substr(m, 1, 1); ml = length(m)
        if (!infence) {
          # CommonMark: a BACKTICK fence info string may not contain a backtick, so ```lang`x is
          # a paragraph, not a fence. Rejecting it as an opener keeps a marker below it LIVE
          # (fail-safe: never fence-suppress a real hold). Tilde fences allow ~ and ` in the info
          # string, so this check is scoped to backtick openers only. (no apostrophes in this awk.)
          if (mc == "`" && index(substr(raw, RSTART + RLENGTH), "`") > 0) { scan(raw, 0); next }
          infence = 1; ofc = mc; ofl = ml; bn = 0; next                    # open: start buffering
        }
        rest2 = substr(raw, RSTART + RLENGTH)
        if (mc == ofc && ml >= ofl && rest2 ~ /^[[:space:]]*$/) { infence = 0; bn = 0; next }  # bare CLOSE: buffered markers were truly fenced -> drop
        next                                       # info-string / mismatched line: still fenced
      }
      if (infence)                 { scan(raw, 1); next }   # inside an as-yet-unclosed fence: buffer
      if (raw ~ /^ {0,3}>/)        next            # blockquote  -> quoted
      if (raw ~ /^(    |\t)/)      next            # indented code block -> quoted
      scan(raw, 0)                                 # outside any fence: emit directly
    }
    END { if (infence) for (i = 1; i <= bn; i++) print buf[i] }  # UNCLOSED fence never really quotes -> flush (fail-safe: never miss a real marker)
  ' "$1" 2>/dev/null
}

# Emit the HEAD 'until' date of every ACTIVE rotation-hold marker in a file, one per line.
# Only the HEAD date is read, so a date in the free-text reason cannot forge or mask a hold.
_active_hold_dates() {
  _active_marker_values "$1" \
    'rotation-hold:[ \t]*until[ \t]+[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]' \
    '.*until[ \t]+'
}

# G#505: echo a doc's OWN declared rotation threshold for one key, else nothing.
# Marker (HTML comment): <!-- rotation-threshold: pickup-points 24 -->
#
# WHY a structured marker and not the header prose: the doc that motivated this declares
# its ceiling in an English sentence ("Rotate the TAIL (entries 4..N) ... when inline
# entries exceed ~24"). A detector that parses English rotation instructions is the
# needle-is-a-word trap the owed-review gate already shipped broken once (G#402), so the
# pin must be declared in a shape a machine can read exactly.
#
# A MALFORMED marker matches nothing, so the generic default applies and any real excess
# still raises a THRESHOLD. That is the visible direction: a spurious THRESHOLD is
# something the operator sees and can fix, whereas silently adopting a garbled ceiling
# would suppress a real rotation signal.
_declared_threshold() {
  [ -f "$1" ] || return 0
  _active_marker_values "$1" \
    "rotation-threshold:[ \t]*$2[ \t]+[0-9]+" \
    ".*$2[ \t]+" | head -1
}

# Echo the expiry date of the first UNEXPIRED active rotation-hold marker across the given
# files, else echo nothing. EVERY active marker's head date is evaluated, so an expired marker
# never hides a later active one.
_rotation_hold() {
  local today f d
  today=$(date +%Y-%m-%d 2>/dev/null) || return 0
  for f in "$@"; do
    [ -f "$f" ] || continue
    while IFS= read -r d; do
      [ -n "$d" ] || continue
      [[ "$d" < "$today" ]] && continue   # expired marker — check the next one
      printf '%s' "$d"; return 0          # first unexpired marker holds
    done < <(_active_hold_dates "$f")
  done
  return 0
}

# Repo-relative docket/roadmap homes. ONE definition, TWO consumers with different filters:
# the session-start READ PATH (this list + each memory dir's MEMORY.md) and the COHERENCE
# ledger scan (this list PLUS the HANDOFF, which is a legitimate source of resolved-row ids
# but must stay OUT of the read-path sum -- it carries its own HANDOFF_STRUCT_KB_LIMIT ceiling
# and its own rotation hold, and counting it twice would make one oversized HANDOFF fire two
# THRESHOLDs prescribing two different rotations).
#
# Why a shared function and not a second glob list: a measuring gate whose glob misses a home
# does not report an improvement, it reports its own blindness (G#228) -- and a roster that
# shares the implementation's boundary cannot fail (G#447). The read path had exactly that bug:
# its sum lived INSIDE `for MEMDIR in CANDIDATES` and looked only at "$MEMDIR"/roadmap.md, so a
# project whose docket sits at the REPO ROOT had its largest session-start artifact counted by
# nothing (measured: a 1,199,627 B root roadmap.md printed as a 10KB read path), and a project
# with NO memory dir never entered the loop at all -- printing silence rather than UNKNOWN.
# Requires CANDIDATES to be resolved (the MEMORY HEALTH pass), so call it no earlier.
#
# A `*docket*` SUBSTRING glob is not a docket test, and both directions were measured live:
# it MISSES `docs/DOCKET-ACTIVE.md` (a real project docket -- ALL-CAPS, and in a `docs/` home
# neither glob reached, so that project's session-start cost was reported as its MEMORY.md
# alone), and it ADMITS things that are not the docket and are not read at session start --
# a transient `DOCKET-INBOX-*.md` cross-repo filing, and an on-demand memory TOPIC file whose
# name merely mentions dockets (`docket_rederivation_2026-08-19.md`, 25KB, which the old sum
# was silently counting while this very check's text promised topic files are "NOT the cause").
# So: enumerate case-insensitively, then require a declared docket BASENAME. A project using
# some other name is not silently dropped -- it lands in the complement the read path prints.
#
# $2 = "strict" for a MEMORY DIR, where the PREFIX form is not admitted. A memory dir's other
# contents are on-demand TOPIC files by definition, and the two shapes are indistinguishable by
# name: `docs/DOCKET-ACTIVE.md` (a real project docket) and `continuation/memory/
# docket_rederivation_2026-08-19.md` (a 25KB one-off note) are both `docket<sep>*.md`. Location
# is the honest discriminator -- a project-level docket lives at a project home, so the prefix
# form is admitted there and not inside a memory dir. The SUFFIX forms (`* docket.md`,
# `*_docket.md`, `*-docket.md`) are admitted everywhere: the separator may be a SPACE, which the
# committed coherence suite pins with a real `my docket.md` fixture -- a first cut of this
# predicate dropped it, and that test is what caught it.
_is_docket_name() {
  local b had_ncm rc=1
  b=${1##*/}
  shopt -q nocasematch && had_ncm=1 || had_ncm=0
  shopt -s nocasematch
  case "$b" in
    docket-inbox-*) rc=1 ;;                                      # transient filing, not the docket
    roadmap.md|docket.md|*[-_" "]docket.md) rc=0 ;;
    docket[-_" "]*.md) [ "${2:-}" = strict ] || rc=0 ;;
  esac
  [ "$had_ncm" = 1 ] || shopt -u nocasematch
  return $rc
}
_docket_files() {
  local f d had_ncg
  shopt -q nocaseglob && had_ncg=1 || had_ncg=0
  shopt -s nocaseglob
  for f in roadmap.md docket.md ./*docket*.md ./*_docket.md \
           context/roadmap.md context/*docket*.md \
           continuation/roadmap.md continuation/*docket*.md \
           docs/roadmap.md docs/*docket*.md; do
    [ -f "$f" ] && _is_docket_name "$f" && printf '%s\n' "$f"
  done
  for d in ${CANDIDATES[@]+"${CANDIDATES[@]}"}; do
    for f in "$d/roadmap.md" "$d"/*docket*.md; do
      [ -f "$f" ] && _is_docket_name "$f" strict && printf '%s\n' "$f"
    done
  done
  [ "$had_ncg" = 1 ] || shopt -u nocaseglob
}

# Paired-marker names in a file, one token per line: `NAME` for <!-- NAME -->, `/NAME` for
# <!-- /NAME -->. Routed through _active_marker_values so a pair QUOTED in a fenced block,
# blockquote, indented code or ANY inline code span is documentation, not a region (G#352: one
# scanner, not a second copy). Colon markers (`next-goal-id: N`, `rotation-hold: ...`) never
# match: they are single markers that a wrap rewrites or removes on purpose.
_marker_pair_names() {
  _active_marker_values "$1" '^[ \t]*/?[A-Za-z][A-Za-z0-9_.-]*[ \t]*$' '^[ \t]+' 1 | tr -d ' \t\r'
}

# Inbox 2026-09-23: a wrap's HANDOFF rewrite dropped the <!-- HIGH-ROWS --> pair a test reads,
# and nothing AFTER the final write compared the regions HEAD carried with the working copy (the
# quick tier had run before the rewrite; the suite then stayed red for three commits). For one
# TRACKED path: every <!-- NAME --> ... <!-- /NAME --> pair in the HEAD copy must still have both
# markers in the working copy, else one THRESHOLD naming the file, the region and what is missing.
# MARKDOWN files only: the fence/code-span rules that tell a region from a quoted example are
# markdown rules, and marker text in a .py/.sh source is a fixture or a comment, not a region.
_lost_marker_regions() {
  local f="$1" tmp headn wtn n miss
  case "$f" in
    *.[mM][dD]|*.[mM][aA][rR][kK][dD][oO][wW][nN]) ;;
    *) return 0 ;;
  esac
  tmp=$(mktemp 2>/dev/null) || return 0
  if ! MSYS_NO_PATHCONV=1 git show "HEAD:$f" > "$tmp" 2>/dev/null || ! grep -q -- '<!--' "$tmp" 2>/dev/null; then
    rm -f "$tmp"; return 0
  fi
  headn=$(_marker_pair_names "$tmp" | sort -u)
  rm -f "$tmp"
  [ -n "$headn" ] || return 0
  wtn=$(_marker_pair_names "$f" | sort -u)
  printf '%s\n' "$headn" | while IFS= read -r n; do
    case "$n" in ""|/*) continue ;; esac
    printf '%s\n' "$headn" | grep -qxF -- "/$n" || continue      # HEAD must carry the PAIR
    miss=""
    printf '%s\n' "$wtn" | grep -qxF -- "$n" || miss="opener"
    if ! printf '%s\n' "$wtn" | grep -qxF -- "/$n"; then
      if [ -n "$miss" ]; then miss="both"; else miss="closer"; fi
    fi
    [ -n "$miss" ] && echo "THRESHOLD $f lost the <!-- $n --> ... <!-- /$n --> marker region HEAD carries (missing: $miss) — a machine-read region the rewrite dropped; restore it before committing, or state in the audit that the removal is deliberate"
  done
}

# Review-debt ledger check (UPGRADE-NEXT 2026-12-02 / B55): reads the authoritative ledger at
# <git common dir>/land-build-reviews/ written by reflect-upgrades' land-build.py (2d30d396, dbe5e2a).
# Never scans prose and never creates a competing ledger or marker contract.
_review_debt_hygiene() {
  local cdir rev_root rev_native py c out rc
  cdir=$(git rev-parse --git-common-dir 2>/dev/null) || return 0
  [ -n "$cdir" ] || return 0
  case "$cdir" in
    /*|[A-Za-z]:[\\/]*) rev_root="$cdir/land-build-reviews" ;;
    *) rev_root="$(pwd)/$cdir/land-build-reviews" ;;
  esac
  [ -e "$rev_root" ] || [ -L "$rev_root" ] || return 0
  if command -v cygpath >/dev/null 2>&1; then rev_native=$(cygpath -w "$rev_root"); else rev_native="$rev_root"; fi
  if [ ! -d "$rev_root" ]; then
    echo "THRESHOLD review-debt ledger (${rev_native//\\//}) is not a directory — cannot verify outstanding review debt"
    return 0
  fi
  py=""
  for c in python python3 py; do
    if command -v "$c" >/dev/null 2>&1 && "$c" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 8) else 1)' >/dev/null 2>&1; then
      py="$c"; break
    fi
  done
  if [ -z "$py" ]; then
    echo "THRESHOLD review-debt ledger (${rev_native//\\//}) could not be checked — no Python 3.8+ on PATH"
    return 0
  fi
  out=$("$py" -c '
import json, os, sys
from pathlib import Path
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
def clean_one_line(v):
    return str(v).replace("\r", " ").replace("\n", " ").strip()
def short(v):
    s = clean_one_line(v) if v else ""
    return s[:8] if s else "?"
root = Path(sys.argv[1])
try:
    names = sorted(os.listdir(str(root)))
except OSError as exc:
    print("THRESHOLD review-debt ledger (%s) could not be listed (%s) — cannot verify outstanding review debt" % (root.as_posix(), clean_one_line(exc)))
    sys.exit(0)
owed, pending, unreadable = [], [], []
for name in names:
    e = root / name
    try:
        if not e.is_dir():
            continue
        state, rec = None, {}
        for fn, st in (("done.json", "done"), ("owed.json", "owed"), ("pending.json", "pending")):
            fp = e / fn
            if fp.is_file():
                rec = json.loads(fp.read_text(encoding="utf-8"))
                if not isinstance(rec, dict):
                    raise TypeError("its %s is not a JSON object" % fn)
                if st == "pending" and not (rec.get("temp") and os.path.isdir(str(rec.get("temp")))):
                    st = "lost"
                state = st
                break
        if state is None:
            raise ValueError("it holds no done.json, owed.json or pending.json")
        if state == "done":
            continue
        t = rec.get("owed_epoch") if state == "owed" else rec.get("pending_epoch")
        t = t if isinstance(t, (int, float)) and not isinstance(t, bool) else 0
        span = "%s..%s" % (short(rec.get("base")), short(rec.get("tip")))
        ep = e.as_posix()
        if state == "pending":
            pending.append((t, ep, span, "PENDING"))
        else:
            why = clean_one_line(rec.get("why") or "?") if state == "owed" else "VERDICT LOST"
            owed.append((t, ep, span, why or "?"))
    except Exception as exc:
        unreadable.append((e.as_posix(), "%s: %s" % (type(exc).__name__, clean_one_line(exc))))
owed.sort(key=lambda r: (r[0], r[1]))
pending.sort(key=lambda r: (r[0], r[1]))
for _t, ep, span, why in owed:
    print("THRESHOLD outstanding review debt: %s (%s, %s) — promote to HANDOFF entry point as blocking (or outside closing mode adjudicate and record --claude-review <entry> OUTCOME)" % (ep, span, why))
for _t, ep, span, _why in pending:
    print("THRESHOLD outstanding review debt: %s (%s, PENDING) — Codex verdict unread; run land-build.py --codex-result or promote to HANDOFF entry point as blocking" % (ep, span))
for ep, why in unreadable:
    print("THRESHOLD unreadable review-debt ledger entry: %s (%s) — inspect ledger before committing wrap" % (ep, why))
' "$rev_native" 2>/dev/null); rc=$?
  if [ "$rc" -ne 0 ]; then
    echo "THRESHOLD review-debt ledger (${rev_native//\\//}) could not be checked — scanner exited $rc"
    return 0
  fi
  [ -n "$out" ] && printf '%s\n' "$out"
}

# The HYGIENE scan. One definition, two entry points: the whole report's section and --hygiene (G#352).
_hygiene_section() {
  echo "== HYGIENE (conflict markers + frontmatter trailing whitespace + dropped marker regions in markdown, in the about-to-commit set, + outstanding review debt) =="
  # Change set this wrap will commit = tracked-modified UNION untracked. `git diff --check` alone
  # misses untracked NEW files (the exact class that shipped a `metadata:`-trailing-space memory file
  # uncaught), so we union both. Trailing-whitespace is scoped to YAML frontmatter (between the leading
  # `---` fences) on purpose: markdown BODY may legitimately end a line in two spaces (a hard break),
  # so a blanket trailing-ws check would false-positive in prose-heavy projects — frontmatter never
  # wants a trailing space, so this stays zero-false-positive across every project the mirror reaches.
  HYG_OUT=$( { git diff --name-only HEAD 2>/dev/null; git ls-files --others --exclude-standard 2>/dev/null; } | sort -u | while IFS= read -r f; do
    [ -f "$f" ] || continue
    # conflict markers: <<<<<<< / >>>>>>> are never markdown; skip lone ======= (setext underline)
    if grep -InE '^(<{7}|>{7})' "$f" >/dev/null 2>&1; then
      echo "THRESHOLD $f has a merge-conflict marker (<<<<<<< / >>>>>>>) — resolve before committing"
    fi
    if [ "$(sed -n '1p' "$f" 2>/dev/null | tr -d '\r')" = "---" ]; then
      L=$(awk 'NR==1{infm=1;next} infm&&$0=="---"{exit} infm&&/[ \t]$/{printf "%s ",NR}' "$f" 2>/dev/null)
      [ -n "$L" ] && echo "THRESHOLD $f frontmatter trailing whitespace (line(s): $L) — strip it; fails git diff --check (the 'metadata: ' class)"
    fi
    _lost_marker_regions "$f"
  done
  _review_debt_hygiene )
  if [ -n "$HYG_OUT" ]; then printf '%s\n' "$HYG_OUT"; else echo "(clean — no conflict markers, frontmatter trailing whitespace, dropped marker regions or outstanding review debt in the change set)"; fi
}

# Entry 10 (UPGRADE-NEXT 2026-12-02): when this session changed only context records (handoff,
# running-log context, docket/roadmap excluding DOCKET-INBOX-*, upgrade/follow-up/self-audit lists,
# or memory/*.md / MEMORY.md), emit the exact `bash bootstrap-laptop.sh --test --reading <files>`
# command for Step 7 to run in place of the full quick tier. Any script, hook, rule or skill change
# suppresses this section so the full verify-loop rule applies unchanged.
_is_context_record_path() {
  local p="${1#./}" b low
  p="${p//\\//}"
  low=$(printf '%s' "$p" | tr '[:upper:]' '[:lower:]')
  case "$low" in
    *.md) ;;
    *) return 1 ;;
  esac
  b="${low##*/}"
  case "$b" in
    docket-inbox-*) return 1 ;;
    handoff.md|handoff[-_]*.md|context.md|memory.md) return 0 ;;
    roadmap.md|roadmap[-_]*.md|docket.md|*[-_" "]docket.md|docket[-_" "]*.md) return 0 ;;
    upgrade-queue.md|upgrade-next.md|upgrade-notes.md|follow-ups.md|self-audit.md) return 0 ;;
  esac
  case "/$low" in
    */memory/*.md) return 0 ;;
  esac
  return 1
}

_reading_verify_section() {
  local last_hf all_paths p b names_raw sid low top
  local -a names=()
  git rev-parse --git-dir >/dev/null 2>&1 || return 0
  # The line names `bash bootstrap-laptop.sh`, which exists only in the repo that ships it; this
  # script runs at every project's wrap, so elsewhere the line would name a command that is not there.
  top=$(git rev-parse --show-toplevel 2>/dev/null) || return 0
  [ -f "$top/bootstrap-laptop.sh" ] || return 0
  last_hf=$(git log -1 --format=%H -- HANDOFF.md 2>/dev/null || true)
  # This session's own commits count wherever they sit (Codex review 2026-12-07, P2): in a shared
  # checkout another session's HANDOFF commit can land after this session committed a script, and
  # the window since the last handoff alone would then read "context records only". Each commit's
  # Claude-Session trailer names the session that made it (wrap-completeness.py reads it the same way).
  sid="${CLAUDE_CODE_SESSION_ID:-}"
  all_paths=$(
    {
      if [ -n "$last_hf" ]; then
        git diff --name-only --no-renames "$last_hf"..HEAD 2>/dev/null
      fi
      if [ -n "$sid" ]; then
        git log -n 500 --format='%H%x09%(trailers:key=Claude-Session,valueonly,separator=%x20)' 2>/dev/null \
          | awk -F'\t' -v s="$sid" 'index($2, s) { print $1 }' \
          | while IFS= read -r c; do
              git diff-tree --no-commit-id --name-only -r --no-renames "$c" 2>/dev/null
            done
      fi
      git diff --name-only --no-renames HEAD 2>/dev/null
      git diff --cached --name-only --no-renames 2>/dev/null
      git ls-files --others --exclude-standard 2>/dev/null
    } | sed '/^[[:space:]]*$/d' | sort -u
  )
  if [ -z "$all_paths" ] && [ -z "$last_hf" ] && git rev-parse --verify --quiet HEAD~1 >/dev/null 2>&1; then
    all_paths=$(git diff --name-only --no-renames HEAD~1..HEAD 2>/dev/null | sed '/^[[:space:]]*$/d' | sort -u)
  fi
  [ -n "$all_paths" ] || return 0
  while IFS= read -r p; do
    [ -n "$p" ] || continue
    if ! _is_context_record_path "$p"; then
      return 0
    fi
  done <<< "$all_paths"
  names_raw=$(
    while IFS= read -r p; do
      [ -n "$p" ] || continue
      p="${p//\\//}"
      low=$(printf '%s' "/$p" | tr '[:upper:]' '[:lower:]')
      # A memory topic note is a context record, but no suite names one, and a --reading run whose
      # every name is unmatched is INVALID (exit 1). MEMORY.md itself stays: suites read it.
      case "$low" in
        */memory/memory.md) ;;
        */memory/*.md) continue ;;
      esac
      printf '%s\n' "${p##*/}"
    done <<< "$all_paths" | sort -u
  )
  echo
  echo "== READING VERIFY =="
  if [ -z "$names_raw" ]; then
    echo "READING VERIFY (context records only): nothing to run -- only memory notes changed, and no suite reads them by name"
    return 0
  fi
  while IFS= read -r b; do
    [ -n "$b" ] && names+=("$b")
  done <<< "$names_raw"
  # Each name shell-quoted (Codex review 2026-12-07, P2): `my docket.md` stays one argument.
  echo "READING VERIFY (context records only): bash bootstrap-laptop.sh --test --reading$(printf ' %q' "${names[@]}")"
}

# The whole report. A function so one pipe can save it (see the end of this file).
_full_report() {
echo "== MACHINE =="
hostname
echo "$SE_CAPTURE_LINE"

if ! git rev-parse --git-dir >/dev/null 2>&1; then
  echo
  echo "== NO-GIT =="
  echo "Not a git repo. Evidence = conversation + file mtimes. Commit steps will be skipped."
  echo "Recently modified files (7 days, top 25):"
  find . -type f -mtime -7 -not -path '*/node_modules/*' -not -path '*/.git/*' 2>/dev/null | head -25
else
  echo
  echo "== BRANCH / LAST COMMIT =="
  echo "branch: $(git rev-parse --abbrev-ref HEAD)"
  echo "last:   $(git log -1 --format='%h %ai %s' 2>/dev/null || echo 'no commits yet')"

  echo
  echo "== STATUS (porcelain — EVERY path here must appear in the audit artifact) =="
  git status --porcelain
  [ -z "$(git status --porcelain)" ] && echo "(clean tree)"

  echo
  echo "== DIFFSTAT vs HEAD =="
  git diff --stat HEAD 2>/dev/null | tail -20

  echo
  echo "== UNTRACKED TRIAGE (already filtered by git's own ignore rules — every line needs a class) =="
  UNTRACKED=$(git ls-files --others --exclude-standard)
  if [ -n "$UNTRACKED" ]; then
    printf '%s\n' "$UNTRACKED" | sed 's/^/TRIAGE  /'
  else
    echo "(none)"
  fi

  echo
  _hygiene_section
  _reading_verify_section
fi

echo
echo "== ROTATION SIGNALS =="
# A project's pickup-point HEADER SHAPE and inline KEEP CEILING are both declarable.
# A running log that uses its own header format (one project writes '**Last Updated:**' /
# '**Prior:**') counts 0 against the literal 'PICKUP POINT' forever, so the rotation
# THRESHOLD can never fire and the miss reports as a clean zero. Declaring the ceiling
# matters too: a project that legitimately keeps ~24 entries inline would otherwise trade
# a permanent false zero for a permanent false alarm. Both defaults reproduce the generic
# contract byte-for-byte. Siblings: READPATH_KB_LIMIT, MAXLINE_LIMIT.
PICKUP_RE=${PICKUP_HEADER_RE:-PICKUP POINT}
for w in continuation/context.md CONTEXT.md; do
  [ -f "$w" ] || continue
  P=$(grep -cE "$PICKUP_RE" "$w" 2>/dev/null); P=${P:-0}
  L=$(wc -l < "$w" | tr -d ' ')
  # G#505 precedence: the DOC's own marker > project env > generic default. The doc-local
  # marker wins because it sits beside the content it governs — declaring the ceiling in
  # .claude/settings.json instead splits one decision across two files, and the reader of
  # the wiki cannot see the pin that governs it.
  PINNED=$(_declared_threshold "$w" 'pickup-points')
  if [ -n "$PINNED" ]; then PICKUP_KEEP=$PINNED; else PICKUP_KEEP=${PICKUP_KEEP_LIMIT:-3}; fi
  echo "$w: $L lines, $P pickup points"
  if [ "$P" -gt "$PICKUP_KEEP" ]; then
    echo "THRESHOLD $w holds $P pickup points (keep newest $PICKUP_KEEP inline) — rotate older to archive this run"
  elif [ -n "$PINNED" ]; then
    # Same fail-toward-visible shape as rotation-hold: the pin is still REPORTED, it is
    # just not re-adjudicated. Silence here would be cheaper and wrong — the next wrap
    # would have no way to see that a ceiling was ever declared.
    echo "INFO $w pinned at $PICKUP_KEEP pickup points by the doc's own header ($P inline) — no action this run"
  fi
done
if [ -f HANDOFF.md ]; then
  L=$(wc -l < HANDOFF.md | tr -d ' ')
  # -o counts occurrences (accretion happens on ONE physical header line); the colon excludes archive-pointer lines
  PS=$(grep -o 'Prior summary:' HANDOFF.md 2>/dev/null | wc -l | tr -d ' ')
  echo "HANDOFF.md: $L lines, $PS 'Prior summary:' occurrence(s)"
  [ "$PS" -gt 0 ] && echo "THRESHOLD HANDOFF.md header has accreted $PS prior-session summary block(s) — rotate ALL of them into the log/archive this run"
  # G#565 — the WRITE side of the machine stamp. The wrap AUTHORS this header; analyze-context's
  # routing gate READS it at every session start and, when it cannot extract a machine, forces a
  # FULL briefing instead of the slim path. Nothing ever checked that the header the wrap just
  # produced is readable by that gate, so a project could sit unparseable for its entire history
  # while both sides behaved exactly as designed (measured 2026-09-07: 4 of 9 live project
  # HANDOFFs, one for all ~190 of its commits; 63 of 118 FULL briefings in a 4-week window named
  # the missing stamp as their SOLE reason). A producer/consumer contract with a strict reader and
  # no write-side validator fails silently and in the expensive direction (G#382: the guard fires
  # only for headers that already declare themselves correctly).
  # The pattern is a VERBATIM copy of currency-check.sh's RC_STAMP grep class. A comment cannot
  # keep two copies in step (G#415), so tests/test-stamp-parity.py extracts BOTH at test time and
  # asserts them byte-identical.
  RC_STAMP_PAT='\*\*(Machine|Last write from):\*\* *`?[A-Za-z0-9_.-]+'
  if ! grep -qE "$RC_STAMP_PAT" HANDOFF.md 2>/dev/null; then
    echo "THRESHOLD HANDOFF.md carries no machine stamp that analyze-context can parse — every session start in this project pays a FULL briefing instead of the slim path, silently. Add or normalize the header line to '**Machine:** $(hostname 2>/dev/null)' (the label is required; a backticked value is fine, a machine named only inside an '**Updated:**' parenthetical or under an author-named label is NOT) this run"
  fi
  # G#565: this check USED to be skipped whenever a `continuation/` dir existed, on the stated
  # premise that "a running-log root HANDOFF is a deliberately-slim snapshot". That premise is
  # the very thing the measurement tests, and it is false where it matters most: measured
  # 2026-09-07, a running-log project's HANDOFF.md was 91,644 B against this 40KB ceiling and
  # was exempt from the only gate that would ever have flagged it. An exemption scoped by
  # DIRECTORY PRESENCE rather than by the reason it cites is the G#384 over-broad carve-out;
  # if the snapshot really is slim, the check is silent anyway and the carve-out bought nothing.
  if true; then
    HB=$(wc -c < HANDOFF.md | tr -d ' '); HKB=$(( HB / 1024 )); HLIMIT=${HANDOFF_STRUCT_KB_LIMIT:-40}
    if [ "$HKB" -gt "$HLIMIT" ]; then
      HOLD=$(_rotation_hold HANDOFF.md)
      if [ -n "$HOLD" ]; then
        echo "INFO HANDOFF.md ${HKB}KB — structural rotation on HOLD until ${HOLD}; no action this run"
      else
        echo "THRESHOLD HANDOFF.md ${HKB}KB (>${HLIMIT}KB) — structural rotation assessment due (extract durable wiki/setup tail to docs/, Step 5)"
      fi
    fi
  fi
fi
for pd in HANDOFF-*.md; do
  [ -e "$pd" ] || continue
  L=$(wc -l < "$pd" | tr -d ' ')
  echo "$pd: $L lines"
  [ "$L" -gt 600 ] && echo "THRESHOLD $pd exceeds 600 lines — archive-trim due (respect the project's trim convention)"
done
# Single-line accretion: rolling digests / SUPERSEDED chains hide tens of KB inside ONE
# physical line, evading every line-count check above. Max-line-length is the detector.
# Overridable for parity with its two sibling size checks (HANDOFF_STRUCT_KB_LIMIT,
# READPATH_KB_LIMIT): a project whose log format is deliberately one dense entry per
# physical line trips the literal every wrap with "acknowledge, do not act" as the only
# correct response — a THRESHOLD that can only ever be ignored trains the wrap to ignore
# THRESHOLDs. Declare a real ceiling in .claude/settings.json -> env instead.
MAXLINE_LIMIT=${MAXLINE_LIMIT:-4000}
for f in continuation/context.md CONTEXT.md HANDOFF.md context/HANDOFF.md HANDOFF-*.md; do
  [ -f "$f" ] || continue
  MAXLEN=$(LC_ALL=en_US.UTF-8 awk '{ if (length > m) m = length } END { print m+0 }' "$f")
  [ "$MAXLEN" -gt "$MAXLINE_LIMIT" ] && echo "THRESHOLD $f max line length ${MAXLEN} chars (>${MAXLINE_LIMIT}) — single-line accretion; rewrite that line to current state and archive the displaced history this run"
done

echo
echo "== MEMORY HEALTH =="
CANDIDATES=()
for d in continuation/memory context/memory; do [ -d "$d" ] && CANDIDATES+=("$d"); done
if git rev-parse --git-dir >/dev/null 2>&1; then
  MAIN_WT=$(git worktree list --porcelain | awk '/^worktree /{sub(/^worktree /,""); print; exit}')
else
  MAIN_WT=$(pwd)
fi
if command -v cygpath >/dev/null 2>&1; then NATIVE=$(cygpath -w "$MAIN_WT"); else NATIVE="$MAIN_WT"; fi
SLUG=$(printf '%s' "$NATIVE" | sed 's/[^A-Za-z0-9]/-/g')
[ -d "$HOME/.claude/projects/$SLUG/memory" ] && CANDIDATES+=("$HOME/.claude/projects/$SLUG/memory")

# Dedupe by canonical path: the out-of-repo ~/.claude/projects/<slug>/memory is commonly a
# junction to in-repo continuation/memory; realpath collapses them (MSYS inodes do NOT).
# Arrays keep every candidate a single token even when the path carries spaces (a spaced
# $HOME word-split the old string version and silently skipped the memory-hygiene pass).
# The `${arr[@]+"${arr[@]}"}` idiom guards empty-array expansion under `set -u` (macOS bash 3.2).
DEDUP=(); SEEN=""
for d in ${CANDIDATES[@]+"${CANDIDATES[@]}"}; do
  rp=$(realpath "$d" 2>/dev/null || printf '%s' "$d")
  key=$(printf '%s' "$rp" | tr ' ' '\001')   # squash spaces so the key is a single token
  case " $SEEN " in
    *" $key "*) : ;;
    *) SEEN="$SEEN $key"; DEDUP+=("$d") ;;
  esac
done
CANDIDATES=(${DEDUP[@]+"${DEDUP[@]}"})

if [ "${#CANDIDATES[@]}" -eq 0 ]; then
  echo "(no memory directory found — in-repo or out-of-repo)"
fi
# Session-start read-path = the files analyze-context loads EVERY session start (index + docket/roadmap).
# On-demand topic files are deliberately EXCLUDED: a large topic library is not a session-start cost and
# must NOT trigger a consolidation nag. (The old blunt total-bytes trigger re-fired right after a valid
# consolidation, because trimming the read-path barely moves a sum dominated by on-demand topic files.)
# env-overridable (like HANDOFF_STRUCT_KB_LIMIT): a project whose index+docket is inherently
# large-but-legitimate can raise its own ceiling instead of re-holding a rotation marker each expiry.
READPATH_KB_LIMIT=${READPATH_KB_LIMIT:-50}
for MEMDIR in ${CANDIDATES[@]+"${CANDIDATES[@]}"}; do
  COUNT=$(ls "$MEMDIR"/*.md 2>/dev/null | wc -l | tr -d ' ')
  KB=$(ls -l "$MEMDIR"/*.md 2>/dev/null | awk '{s+=$5} END {printf "%d", s/1024}')
  echo "$MEMDIR: $COUNT md files, ${KB}KB total (topic-file bulk; the session-start read path is reported once, below)"
  IDX="$MEMDIR/MEMORY.md"
  if [ -f "$IDX" ]; then
    # Dead index links. Detector covers the three forms a plain `](x.md)` grep misses —
    # [text](file.md#anchor), URL-encoded targets (%20), and Obsidian [[wiki-links]] —
    # ported 2026-07-05 from a delivered cross-estate session-evidence variant. Decode is
    # perl (ships with git-bash + macOS); a printf-%b route was rejected in review — %b
    # interprets stray backslashes in targets, and bash-3.2/BSD behavior is ambiguous.
    # No perl -> the raw target is checked undecoded (encoded links may false-flag; rare).
    grep -oE '\]\([^)]+\)' "$IDX" 2>/dev/null | sed 's/^](//; s/)$//' | sort -u | while IFS= read -r tgt; do
      case "$tgt" in http*|mailto:*|/*) continue ;; esac
      tgt=${tgt%%#*}                        # strip #anchor
      [ -n "$tgt" ] || continue             # pure-anchor link — same-file, never dead
      case "$tgt" in *%[0-9A-Fa-f][0-9A-Fa-f]*)
        tgt=$(printf '%s' "$tgt" | perl -pe 's/%([0-9A-Fa-f]{2})/chr(hex($1))/ge' 2>/dev/null || printf '%s' "$tgt") ;;
      esac                                  # decode %20 etc. only when %XX present
      case "$tgt" in *.md) ;; *) continue ;; esac
      [ -f "$MEMDIR/$tgt" ] || echo "THRESHOLD dead index link in MEMORY.md -> $tgt (fix or remove the index line this run)"
    done
    # Obsidian wiki-links: [[target]], [[target|alias]], [[target#anchor]]
    grep -oE '\[\[[^]|#]+' "$IDX" 2>/dev/null | sed 's/^\[\[//' | sort -u | while IFS= read -r tgt; do
      [ -n "$tgt" ] || continue
      if [ ! -f "$MEMDIR/$tgt" ] && [ ! -f "$MEMDIR/$tgt.md" ]; then
        echo "THRESHOLD dead index wiki-link in MEMORY.md -> [[$tgt]] (fix or remove the index line this run)"
      fi
    done
    # Index lines are pointers + hooks, not content: >200 chars means detail belongs in the topic file
    LONG=$(LC_ALL=en_US.UTF-8 awk 'length > 200' "$IDX" | wc -l | tr -d ' ')
    [ "${LONG:-0}" -gt 0 ] && echo "THRESHOLD $IDX has $LONG index line(s) over 200 chars — MOVE detail down into topic files this run (verify it lands there before shortening; a move, never a cut)"
  else
    [ "$COUNT" -gt 5 ] && echo "THRESHOLD $MEMDIR has $COUNT files but NO MEMORY.md index — create one this run"
  fi
done

# ---- session-start READ PATH: computed ONCE, over every home ------------------------------
# Was computed inside the per-memory-dir loop above and over "$MEMDIR"/roadmap.md only, so a
# root-level docket was counted by nothing and a project with no memory dir computed no figure
# at all. Both are fixed by moving the sum out here and sourcing it from _docket_files().
RP_FILES=(); RP_SEEN=""
while IFS= read -r f; do
  [ -n "$f" ] || continue
  rp=$(realpath "$f" 2>/dev/null || printf '%s' "$f")
  key=$(printf '%s' "$rp" | tr ' ' '\001')      # squash spaces so the key is a single token
  case " $RP_SEEN " in *" $key "*) continue ;; esac
  RP_SEEN="$RP_SEEN $key"; RP_FILES+=("$f")
done < <({ _docket_files; for d in ${CANDIDATES[@]+"${CANDIDATES[@]}"}; do [ -f "$d/MEMORY.md" ] && printf '%s\n' "$d/MEMORY.md"; done; })

RP_BYTES=0
for f in ${RP_FILES[@]+"${RP_FILES[@]}"}; do
  RP_BYTES=$(( RP_BYTES + $(wc -c < "$f" 2>/dev/null || echo 0) ))
done
READPATH_KB=$(( RP_BYTES / 1024 ))

if [ "${#RP_FILES[@]}" -eq 0 ]; then
  echo "session-start read-path: UNKNOWN — no index or docket/roadmap file discovered in any home (root, context/, continuation/, memory dirs). Not the same fact as 0KB; if this project has a docket, it is somewhere this scan does not look"
else
  echo "session-start read-path: ${READPATH_KB}KB from ${#RP_FILES[@]} file(s) — $(for f in "${RP_FILES[@]}"; do printf '%s %sB; ' "$f" "$(wc -c < "$f" 2>/dev/null || echo 0)"; done)"
  # G#493: a verdict names what it SCANNED and stays silent on what it SKIPPED, and the reader
  # multiplies the two lines only if the second one exists. So derive the complement -- tracked
  # docket-shaped files NOT in the start set (archive/, docs/, drafts/) -- and print UNKNOWN
  # rather than 0 when it cannot be derived, because 0 is the one value meaning "nothing skipped".
  # BYTES, not just a count. A count is the one shape of complement that a structural split
  # can hide behind: moving 450KB of docket bodies into a sibling file moves ONE file into
  # this line and drops its bytes from the sum, so the ceiling reports a large improvement
  # that is pure relocation. That is the G#385 attractive nuisance aimed at this very check --
  # the cheapest way to silence the READPATH THRESHOLD must never be "move bytes somewhere the
  # sum does not look". Naming the bytes is what makes a relocation visible as a relocation.
  # Also a real set difference (by realpath, against the same RP_SEEN keys the sum used) rather
  # than `total - |start set|`: RP_FILES legitimately contains files git does not track (the
  # out-of-repo memory-dir MEMORY.md), so the subtraction under-reported whenever it mattered.
  if git rev-parse --git-dir >/dev/null 2>&1; then
    CP_N=0; CP_BYTES=0; CP_NAMES=""
    while IFS= read -r f; do
      [ -n "$f" ] && [ -f "$f" ] || continue
      cprp=$(realpath "$f" 2>/dev/null || printf '%s' "$f")
      cpkey=$(printf '%s' "$cprp" | tr ' ' '\001')
      case " $RP_SEEN " in *" $cpkey "*) continue ;; esac
      CP_N=$(( CP_N + 1 ))
      CP_BYTES=$(( CP_BYTES + $(wc -c < "$f" 2>/dev/null || echo 0) ))
      [ "$CP_N" -le 6 ] && CP_NAMES="$CP_NAMES $f"
    done < <(git ls-files -- '*roadmap*.md' '*docket*.md' '*DOCKET*.md' 'MEMORY.md' '*/MEMORY.md' 2>/dev/null | sort -u)
    echo "  not in the start set: $CP_N other tracked docket/index-shaped file(s), $(( CP_BYTES / 1024 ))KB (${CP_BYTES}B) — archive, docs, drafts, on-demand candidate bodies. Visibility only, not a finding; a LARGE figure here beside a small read path means bytes were relocated, not retired"
    [ -n "$CP_NAMES" ] && echo "   ${CP_NAMES# }$( [ "$CP_N" -gt 6 ] && printf ' (+%d more)' $(( CP_N - 6 )) )"
  else
    echo "  not in the start set: UNKNOWN (no git; the complement cannot be derived here)"
  fi
fi

# Trigger on session-start READ-PATH bloat ONLY — never on on-demand topic-file bulk.
if [ "${READPATH_KB:-0}" -gt "$READPATH_KB_LIMIT" ]; then
  HOLD=$(_rotation_hold ${RP_FILES[@]+"${RP_FILES[@]}"})
  if [ -n "$HOLD" ]; then
    echo "INFO session-start read-path ${READPATH_KB}KB — docket rotation on HOLD until ${HOLD}; no action this run"
  else
    # TWO sanctioned responses, and naming only the first is what makes this class of check
    # untrustworthy: where the OPEN rows alone exceed the ceiling, "rotate the closed ones" is an
    # instruction that provably cannot clear the finding, and a THRESHOLD that can only ever be
    # ignored trains the wrap to ignore THRESHOLDs (the reasoning this file already applies to
    # MAXLINE_LIMIT). G#227: the env ceiling is the escape valve for a legitimately-large docket,
    # and it appeared in no operator-facing text until now.
    # NAME the weight and the destination (inbox 2026-09-16b): a closed ledger that merely
    # carried a docket FILENAME was summed with the live docket, the text never said which file
    # was heavy, so a project rotated live rows INTO that ledger -- bytes moved between two
    # counted files, the number could not move, and the ceiling was raised three times instead.
    RP_BIG=$(for f in ${RP_FILES[@]+"${RP_FILES[@]}"}; do printf '%s\t%s\n' "$(wc -c < "$f" 2>/dev/null | tr -d ' ')" "$f"; done \
      | sort -t "$(printf '\t')" -k1,1nr | head -2 | awk -F '\t' '{ printf "%s%s %sB", (NR > 1 ? ", " : ""), $2, $1 }')
    echo "THRESHOLD session-start read-path ${READPATH_KB}KB (>${READPATH_KB_LIMIT}KB: index + docket/roadmap, loaded every session start; largest counted: ${RP_BIG:-UNKNOWN}) — EITHER rotate this run (archive closed/resolved docket rows to a home OUTSIDE the counted set, e.g. an archive/ subdirectory -- a docket-named file in the project root, context/, continuation/, docs/ or a memory dir is counted again, so moving rows into one only moves bytes between two counted files; extract durable reference to docs/; Step 5 structural rotation, not just trimming), OR, if what remains after rotating everything closed is still over the ceiling, declare a real one: READPATH_KB_LIMIT in .claude/settings.json -> env. On-demand topic files are NOT the cause and rotating them will not move this number"
  fi
fi

echo
echo "== COHERENCE (HANDOFF forward sections vs the resolved ledger -- G#84) =="
# A wrap that APPENDS newer status above stale operational blocks (instead of REWRITING the
# whole doc) leaves resolved IDs listed as open in the HANDOFF's forward-looking sections and
# lets a stale ready-signal block survive below the fold -- three consecutive external reviews
# caught this same class. Deterministic backstop; a THRESHOLD here means "rewrite the stale
# section THIS run", like any rotation. Read-only. Degrades to a clean skip on any docket that
# lacks a G# resolved-ledger, so it is safe on every project the mirror reaches.
COH_HANDOFF=""
for f in HANDOFF.md context/HANDOFF.md; do [ -f "$f" ] && { COH_HANDOFF="$f"; break; }; done
if [ -z "$COH_HANDOFF" ]; then
  echo "(no HANDOFF.md -- coherence check n/a)"
else
  # Ledger + open-row sources (files that may carry resolved/retired rows AND open rows). An ARRAY,
  # so a docket filename containing a space is ONE element, not word-split into broken paths (P2-4).
  # Sources cover the in-repo homes AND the running-log (continuation/) + out-of-repo memory-dir
  # homes the old flat globs missed (NEW-6).
  # Same discovery as the read path (_docket_files, defined once at the top) plus the HANDOFF,
  # which belongs HERE and not there: it is a legitimate source of resolved-row ids for this scan,
  # while the read-path sum must exclude it because it carries its own ceiling and its own hold.
  # One function, two filters -- never two glob lists that drift (G#228/G#447).
  COH_DOCKETS=()
  while IFS= read -r f; do [ -n "$f" ] && COH_DOCKETS+=("$f"); done < <(_docket_files)
  [ -f "$COH_HANDOFF" ] && COH_DOCKETS+=("$COH_HANDOFF")
  # CLOSED = leading-ID rows that are resolved/retired -- detected by EITHER a dedicated resolved-
  # LEDGER section heading (Resolved/Retired/Archived/Closed/Dropped/Completed/Done) OR the row's
  # own leading status glyph (U+2705 check / U+274C cross / U+26D4 no-entry "dropped", matched as
  # UTF-8 octal so this script stays ASCII-clean). Leading-ID only: a narrative mention of a
  # resolved ID inside another row's prose is deliberately NOT counted (only an OPEN-ROW claim is
  # incoherent). closedsec resets per file (FNR==1) so a Resolved section in one file can't bleed
  # into the next.
  CLOSED=$(awk '
    # NEW-7: a table row subject is any dedicated cell whose TRIMMED content LEADS with a (bolded)
    # G# id -- returns the space-separated ids from every such cell (handles a non-first G# column
    # and a grouped "**G#a / G#b**" cell) while ignoring a G# mentioned mid-prose in a note cell.
    function tabsubj(line,   n,i,parts,cell,c2,out) {
      n=split(line,parts,"|"); out=""
      for(i=1;i<=n;i++){ cell=parts[i]; sub(/^[[:space:]]+/,"",cell); sub(/[[:space:]]+$/,"",cell); sub(/^\*\*/,"",cell)
        if(cell ~ /^G#[0-9]+/){ c2=cell; while(match(c2,/G#[0-9]+/)){ out=out" " (substr(c2,RSTART+2,RLENGTH-2)+0); c2=substr(c2,RSTART+RLENGTH) } } }
      return out
    }
    FNR==1 { closedsec=0 }
    /^#{1,6}[[:space:]]/ {
      h=tolower($0)
      # A dedicated resolved-LEDGER heading closes its rows by membership; an OPEN-keyword heading
      # ends it; a NEW top-level (##) heading also ends it. NEW-5: a backward-looking "## Recently
      # shipped" NARRATIVE is NOT a ledger -- a bullet there whose leading bold names a just-FILED
      # OPEN id ("- **... G#88 filed**") must NOT be mis-closed; it closes only via a leading glyph.
      # But a DEDICATED "## Shipped" ledger IS a closer, so match "recently shipped" FIRST (exclude),
      # then plain "shipped" (close). Deeper (###/####) descriptive sub-headings KEEP closedsec so
      # resolved rows nested beneath them are not lost (P2-3).
      if (h ~ /recently shipped/) closedsec=0
      else if (h ~ /resolved|retired|archived|closed|dropped|completed|done|shipped/) closedsec=1
      else if (h ~ /open candidate|open work|open item|pick[ -]?up|next task|next step|next session|entry point/) closedsec=0
      else if ($0 ~ /^##[[:space:]]/) closedsec=0
      next
    }
    match($0, /^[[:space:]]*-[[:space:]]*\*\*[^*]+\*\*/) {
      bold=substr($0,RSTART,RLENGTH); rest=substr($0,RSTART+RLENGTH); sub(/^[[:space:]]+/,"",rest)
      # A close glyph counts ONLY when it is the row LEADING status token (immediately after the
      # bold ID, per the documented marker convention) -- index()==1. A glyph deep in a row prose
      # ("...work done. done sub-step") is a sub-step note, not the row status, so it never closes
      # the row. The leading [^*]+ bold span carries the row subject id(s) -- iterating every G#
      # token in it catches a grouped **G#a / G#b / G#c** row while ignoring a prose mention (which
      # sits OUTSIDE the leading bold).
      if (closedsec || index(rest,"\342\234\205")==1 || index(rest,"\342\235\214")==1 || index(rest,"\342\233\224")==1) {
        tmp=bold; while (match(tmp,/G#[0-9]+/)) { print substr(tmp,RSTART+2,RLENGTH-2)+0; tmp=substr(tmp,RSTART+RLENGTH) }
      }
    }
    match($0, /^[[:space:]]*\|/) {
      # NEW-7: sanctioned TABLE docket row. The "G# column" may be ANY dedicated cell (tabsubj), not
      # only the first. A close glyph anywhere in the row also closes it (status lives in a cell).
      subj=tabsubj($0)
      if (subj!="" && (closedsec || index($0,"\342\234\205")>0 || index($0,"\342\235\214")>0 || index($0,"\342\233\224")>0)) {
        m=split(subj,arr," "); for(k=1;k<=m;k++) print arr[k]
      }
    }
  ' ${COH_DOCKETS[@]+"${COH_DOCKETS[@]}"} 2>/dev/null | sort -un | tr "\n" " ")

  # (a)+(b): scan the HANDOFF's FORWARD-looking sections ONLY (a resolved ID appearing as an
  # open row there is the recurring failure -- backward-looking "Recently shipped" legitimately
  # lists resolved IDs, so it is excluded by header); detect DUPLICATE ready-signal sections
  # (the portable detector proves at-most-one; update-context's authoring contract still asks for
  # exactly one -- SKILL.md -- but a missing section is an omission, not an incoherence to fire on).
  # The heading match is EXACT (anchored), not a substring: an arbitrary project's "## READY signal
  # timing fix" must NOT count, or it false-THRESHOLDs any non-convention HANDOFF (P1-1b).
  COH_OUT=$(awk -v CLOSEDLIST="$CLOSED" '
    function tabsubj(line,   n,i,parts,cell,c2,out) {
      n=split(line,parts,"|"); out=""
      for(i=1;i<=n;i++){ cell=parts[i]; sub(/^[[:space:]]+/,"",cell); sub(/[[:space:]]+$/,"",cell); sub(/^\*\*/,"",cell)
        if(cell ~ /^G#[0-9]+/){ c2=cell; while(match(c2,/G#[0-9]+/)){ out=out" " (substr(c2,RSTART+2,RLENGTH-2)+0); c2=substr(c2,RSTART+RLENGTH) } } }
      return out
    }
    BEGIN { nc=split(CLOSEDLIST,a," "); for(i=1;i<=nc;i++) if(a[i]!="") closed[a[i]+0]=1 }
    /^#{1,6}[[:space:]]/ {
      h=tolower($0)
      forward=(h ~ /docket|ready signal|pick[ -]?up|open work|open candidate|open item|next task|next step|next session|entry point|pending user decision|pending decision|files to read/)?1:0
      if (h ~ /^#{1,6}[[:space:]]+ready signal([[:space:]]+#+)?[[:space:]]*$/) rs++
      next
    }
    # P2-5 (accepted limitation, by design): the top "**One-line status:**" / "**Summary:**" PREAMBLE
    # prose (before any forward heading) is NOT scanned. It is prose, not a "- **G#N**" bullet / table
    # row, so scanning it would need to distinguish an open-claim from a backward-looking "Resolved
    # G#N" recap -- an unbounded heuristic the row grammar deliberately avoids (only an OPEN-ROW claim
    # is an incoherence; a narrative mention is permitted). A resolved id claimed as top item ONLY in
    # the status prose is an accepted false-negative; the operational docket stays authoritative.
    forward && match($0, /^[[:space:]]*-[[:space:]]*\*\*[^*]+\*\*/) {
      tmp=substr($0,RSTART,RLENGTH)   # leading bold span = the row subject (handles a grouped **G#a / G#b / G#c** row)
      while (match(tmp,/G#[0-9]+/)) { n=substr(tmp,RSTART+2,RLENGTH-2)+0; if ((n in closed) && !(n in seen)) { seen[n]=1; print "STALE " n } tmp=substr(tmp,RSTART+RLENGTH) }
    }
    forward && match($0, /^[[:space:]]*\|/) {
      subj=tabsubj($0); m=split(subj,arr," ")   # NEW-7: G# subject from ANY dedicated cell, not only the first
      for(k=1;k<=m;k++){ n=arr[k]+0; if ((n in closed) && !(n in seen)) { seen[n]=1; print "STALE " n } }
    }
    END { if (rs>1) print "RS " rs }
  ' "$COH_HANDOFF")

  COH_FINDINGS=$(printf '%s\n' "$COH_OUT" | while IFS= read -r ln; do
    case "$ln" in
      "STALE "*) echo "THRESHOLD HANDOFF forward section lists G#${ln#STALE } as an OPEN row, but it is resolved/retired in the docket ledger -- REWRITE the stale section (rotate, don't append) this run" ;;
      "RS "*)    echo "THRESHOLD HANDOFF has ${ln#RS } 'Ready signal' section(s) -- more than one current signal found; a stale block survived below the fold. Rewrite to one." ;;
    esac
  done)

  # (c): open-count recompute -- ONLY when a DEDICATED docket file exists (each open item is its
  # own row there; an inline HANDOFF docket groups IDs on one row and would mis-count), and only
  # on a confident numeric mismatch. Clearable: recomputing the stated count clears it.
  COH_PRIMARY=""
  for f in roadmap.md ./*docket*.md ./*_docket.md context/roadmap.md context/*docket*.md continuation/roadmap.md continuation/*docket*.md; do
    [ -f "$f" ] && { COH_PRIMARY="$f"; break; }
  done
  # NEW-6: a memory-dir-only docket home must reach the COUNT recompute too, not just the CLOSED scan
  # -- else a memory-dir docket misses the stale-count + self-contradiction checks. In-repo wins
  # (precedence above); fall back to the same CANDIDATES memory dirs COH_DOCKETS uses.
  if [ -z "$COH_PRIMARY" ]; then
    for d in ${CANDIDATES[@]+"${CANDIDATES[@]}"}; do
      for f in "$d/roadmap.md" "$d"/*docket*.md; do [ -f "$f" ] && { COH_PRIMARY="$f"; break 2; }; done
    done
  fi
  if [ -n "$COH_PRIMARY" ]; then
    # NEW-2 (member-of-set): the DISTINCT stated open-counts (identical repeats collapse via sort -un).
    # A comparative phrase ("from 9 ... to 2 open candidates") yields multiple values; head -1 would
    # pick the stale first one and false-fire, so we compare the recompute against the whole SET.
    COH_COUNTS=$(grep -oE '[0-9]+ open (candidate|item|goal|task)' "$COH_HANDOFF" 2>/dev/null | grep -oE '^[0-9]+' | sort -un)
    if [ -n "$COH_COUNTS" ]; then
      # RECOMP = genuinely-open G# rows in the docket's open section. Emits three space-separated
      # fields: <recomp> <valid> <contradictions>.
      #  - NEW-1a: a resolved id parked under the open heading is SUBTRACTED (it is in CLOSED), so the
      #    recompute counts only genuinely-open ids.
      #  - NEW-1b: such an id is ALSO reported as the docket's own open-vs-resolved self-contradiction.
      #  - P1-2: valid=1 marks that a recognized open section WAS parsed even when it holds zero rows,
      #    so a valid-but-EMPTY docket (recomp 0) is still compared against a stale nonzero claim
      #    instead of being skipped as if no section existed (the live docket-exhaustion risk).
      COH_CRES=$(awk -v CLOSEDLIST="$CLOSED" '
        function tabsubj(line,   n,i,parts,cell,c2,out) {
          n=split(line,parts,"|"); out=""
          for(i=1;i<=n;i++){ cell=parts[i]; sub(/^[[:space:]]+/,"",cell); sub(/[[:space:]]+$/,"",cell); sub(/^\*\*/,"",cell)
            if(cell ~ /^G#[0-9]+/){ c2=cell; while(match(c2,/G#[0-9]+/)){ out=out" " (substr(c2,RSTART+2,RLENGTH-2)+0); c2=substr(c2,RSTART+RLENGTH) } } }
          return out
        }
        BEGIN { nc=split(CLOSEDLIST,a," "); for(i=1;i<=nc;i++) if(a[i]!="") closed[a[i]+0]=1 }
        FNR==1 { opensec=0 }
        /^#{1,6}[[:space:]]/ {
          h=tolower($0)
          # a resolved/retired heading ends the open block; an open-keyword heading starts it (and
          # marks the section VALID); a NEW top-level (##) section ends it -- but deeper (###/####)
          # descriptive sub-headings (In progress / Blocked / High) keep opensec, so their rows count.
          if (h ~ /resolved|retired|archived|closed|dropped|shipped/) opensec=0
          else if (h ~ /open candidate|open work|open item|pick up here|next task|next step/) { opensec=1; valid=1 }
          else if ($0 ~ /^##[[:space:]]/) opensec=0
          next
        }
        opensec && match($0, /^[[:space:]]*-[[:space:]]*\*\*[^*]+\*\*/) {
          tmp=substr($0,RSTART,RLENGTH)
          while (match(tmp,/G#[0-9]+/)) {
            n=substr(tmp,RSTART+2,RLENGTH-2)+0
            if (n in closed) contra[n]=1; else ids[n]=1
            tmp=substr(tmp,RSTART+RLENGTH)
          }
        }
        opensec && match($0, /^[[:space:]]*\|/) {
          # NEW-7: count table docket rows too (any dedicated G# cell), else P1-2 (valid open section,
          # recompute 0) false-fires the count check on a sanctioned table docket.
          subj=tabsubj($0); m=split(subj,arr," ")
          for(k=1;k<=m;k++){ n=arr[k]+0; if (n in closed) contra[n]=1; else ids[n]=1 }
        }
        END { c=0; for(k in ids) c++; cc=0; for(k in contra) cc++; print c, valid+0, cc }
      ' "$COH_PRIMARY")
      read -r RECOMP RECOMP_VALID CONTRA <<EOF2
$COH_CRES
EOF2
      RECOMP="${RECOMP:-0}"; RECOMP_VALID="${RECOMP_VALID:-0}"; CONTRA="${CONTRA:-0}"
      # P1-2 + NEW-2: fire the count mismatch only when a valid open section was parsed AND the
      # recomputed genuine-open count matches NONE of the stated counts. grep -qx: single pattern,
      # no -i/-F (git-bash grep-3.0 SIGABRT-safe), whole-line numeric match ('1' never matches '10').
      # Blind spot (documented, accepted): member-of-set clears whenever RECOMP equals ANY stated
      # number, so a current-vs-historical count swap ("now 2, was 9" while the docket still holds 9)
      # is NOT caught -- the alternative (head -1 / tail -1) false-fires on the ordinary comparative.
      if [ "$RECOMP_VALID" = "1" ] && ! printf '%s\n' "$COH_COUNTS" | grep -qx "$RECOMP"; then
        COH_FINDINGS="${COH_FINDINGS:+$COH_FINDINGS
}THRESHOLD HANDOFF's stated open-count(s) [$(echo $COH_COUNTS)] match NONE of the docket's recomputed $RECOMP genuine-open G# row(s) in $COH_PRIMARY -- recompute the open-count from the docket this run (do not carry it)"
      fi
      # NEW-1b: the docket itself lists an id as OPEN that its own resolved/retired ledger marks closed.
      if [ "$CONTRA" -ge 1 ] 2>/dev/null; then
        COH_FINDINGS="${COH_FINDINGS:+$COH_FINDINGS
}THRESHOLD the docket ($COH_PRIMARY) lists $CONTRA G# id(s) as OPEN that its own resolved/retired ledger also marks closed -- an open-vs-resolved self-contradiction; resolve it this run"
      fi
    fi
  fi

  # (d) G#208: a commit that CLAIMS to have shipped/closed a G# row whose row marker is still OPEN.
  # Measured origin: a docket's own shipment log recorded 3 rows as shipped ("Phase 3a (68bcc23): #194
  # + #200-t1 + #201 ... ship-check clean") while all 3 ROWS stayed open in the SAME file; the
  # contradiction survived multiple sessions and two external-review passes, then sent a fresh
  # 25-agent session at work already done.
  #
  # ADVISORY (INFO), never THRESHOLD and never auto-flipping -- both constraints come from the row and
  # both are load-bearing: commits legitimately reference rows they do not close, and a row can be
  # RIGHT to stay open (a tier-1 fix shipping does not close a row whose tier-2 is pending; one of the
  # four measured fixes was genuinely incomplete). Auto-flipping here would reproduce the false-closure
  # mechanism G#460 was built to stop.
  #
  # PRECISION, deliberately, and it took two cuts: a BARE mention of an id is NOT a claim. An ingest
  # commit legitimately names every id it files (this repo's own ingest commits name 20+ open ids
  # each), so firing on bare mentions would make this a permanently-noisy line that gets ignored --
  # the disabled-gate failure this estate already documents.
  #
  # SAME-LINE co-occurrence of a verb and an id is ALSO too weak -- measured on this repo's own
  # history, it produced 22 findings of which the large majority were prose ("...unreferenced URL
  # (G#491); G#455 shipped the re-derivation..." puts `shipped` and G#491 on one physical line while
  # asserting nothing about G#491). The predicate is therefore ADJACENCY: a closure verb and the id
  # separated only by other ids, list separators, or a small filler set. That accepts the real
  # shapes -- "close G#459, G#412, G#234" (one verb, a list) and "G#123 RESOLVED" (verb after) --
  # and rejects prose where an unrelated clause sits between them.
  # Accepted false-negatives, stated rather than discovered later: a claim whose verb is on a
  # different line from the id, and one whose verb is separated from it by unlisted filler.
  # Verb matching runs in awk (tolower + punctuation-folded, so "closes:" and "(fixed)" both match),
  # never `grep -i`, which SIGABRTs on git-bash grep 3.0 with -F or 2+ patterns.
  #
  # SCOPE IS PRINTED, NOT IMPLIED (G#493): this reads COMMITTED history only (G#432 -- an uncommitted
  # fix is invisible to it) and only the most recent SE_COMMIT_WINDOW commits. The complement is
  # DERIVED and printed beside the verdict, and prints UNKNOWN rather than 0 if it cannot be derived,
  # because 0 is the one value meaning "nothing was skipped".
  SE_COMMIT_WINDOW="${SE_COMMIT_WINDOW:-200}"
  if git rev-parse --git-dir >/dev/null 2>&1; then
    # Every id that EXISTS as a docket row (leading-bold row subject or dedicated table cell). An id
    # named by a commit but absent from the docket is NOT reported: it is an unknown/foreign id
    # (another repo's numbering, a PR ref), not a stale row.
    COH_ALLROWS=$(awk '
      function tabsubj(line,   n,i,parts,cell,c2,out) {
        n=split(line,parts,"|"); out=""
        for(i=1;i<=n;i++){ cell=parts[i]; sub(/^[[:space:]]+/,"",cell); sub(/[[:space:]]+$/,"",cell); sub(/^\*\*/,"",cell)
          if(cell ~ /^G#[0-9]+/){ c2=cell; while(match(c2,/G#[0-9]+/)){ out=out" " (substr(c2,RSTART+2,RLENGTH-2)+0); c2=substr(c2,RSTART+RLENGTH) } } }
        return out
      }
      match($0, /^[[:space:]]*-[[:space:]]*\*\*[^*]+\*\*/) {
        tmp=substr($0,RSTART,RLENGTH)
        while (match(tmp,/G#[0-9]+/)) { print substr(tmp,RSTART+2,RLENGTH-2)+0; tmp=substr(tmp,RSTART+RLENGTH) }
      }
      match($0, /^[[:space:]]*\|/) { subj=tabsubj($0); m=split(subj,arr," "); for(k=1;k<=m;k++) print arr[k] }
    ' ${COH_DOCKETS[@]+"${COH_DOCKETS[@]}"} 2>/dev/null | sort -un | tr "\n" " ")

    COH_TOTALC=$(git rev-list --count HEAD 2>/dev/null || echo "")
    if [ -z "$COH_TOTALC" ]; then
      COH_SCANNED="UNKNOWN"; COH_SKIPPED="UNKNOWN"
    else
      COH_SCANNED="$COH_TOTALC"
      [ "$COH_TOTALC" -gt "$SE_COMMIT_WINDOW" ] && COH_SCANNED="$SE_COMMIT_WINDOW"
      COH_SKIPPED=$((COH_TOTALC - COH_SCANNED))
    fi
    COH_DIRTY=$(git status --porcelain 2>/dev/null | wc -l | tr -d ' ')
    echo "INFO commit-vs-open-row scope: HEAD $(git rev-parse --short HEAD 2>/dev/null || echo '?'), scanned $COH_SCANNED of ${COH_TOTALC:-UNKNOWN} commit(s), $COH_SKIPPED NOT scanned; ${COH_DIRTY:-0} uncommitted change(s) NOT included (committed history only)"

    COH_SHIPCLAIMS=$(git log -n "$SE_COMMIT_WINDOW" --format='%x01%h %s%n%b' 2>/dev/null | awk -v CLOSEDLIST="$CLOSED" -v ALLLIST="$COH_ALLROWS" '
      BEGIN {
        nc=split(CLOSEDLIST,a," "); for(i=1;i<=nc;i++) if(a[i]!="") closed[a[i]+0]=1
        na=split(ALLLIST,b," ");    for(i=1;i<=na;i++) if(b[i]!="") known[b[i]+0]=1
        nv=split("close closes closed closing fix fixes fixed resolve resolves resolved ship ships shipped land lands landed complete completes completed done",v," ")
        for(i=1;i<=nv;i++) isverb[v[i]]=1
        nf=split("the this that and plus also both all now row rows item items id ids docket",f," ")
        for(i=1;i<=nf;i++) isfill[f[i]]=1
      }
      # A token chain is CLAIMED when a verb reaches the id through nothing but other ids or filler.
      # "|" is a CLAUSE BREAK (";", ":", ".", "!", "?") and always disarms -- without it, prose like
      # "...(G#491); G#455 shipped..." chains across the semicolon and reports G#491, which is the
      # single largest false-positive source measured on the history of this repo.
      #
      # The two directions get DIFFERENT id-passthrough budgets, and the asymmetry is the point:
      #   backward (verb BEFORE id) -- "close G#459, G#412, G#234, G#142, G#143" -- a list after a
      #     verb is idiomatic and unambiguous, so an unlimited run of ids is allowed.
      #   forward  (verb AFTER id)  -- "G#295/G#296 RESOLVED" -- is far likelier to be prose that
      #     merely ends in a verb, so at most ONE intervening id is allowed. Measured: this is what
      #     rejects "(G#411-G#412) and G#412 shipped" (2 intervening ids) while keeping the real
      #     "G#295/G#296 RESOLVED" claim.
      function reaches(t, n, from, step, maxids,   j, tok, ids) {
        ids=0
        for (j=from+step; j>=1 && j<=n; j+=step) {
          tok=t[j]
          if (tok=="") continue
          if (tok=="|") return 0
          if (isverb[tok]) return 1
          if (isfill[tok]) continue
          if (tok ~ /^g#[0-9]+$/) { ids++; if (maxids>=0 && ids>maxids) return 0; continue }
          return 0
        }
        return 0
      }
      {
        line=$0
        # A record emitted by --format begins with \001<hash>; every other line is a body line
        # belonging to the most recent header seen, so a multi-line body attributes correctly.
        if (substr(line,1,1)=="\001") { line=substr(line,2); cur=line; sub(/ .*/,"",cur) }
        # A commit message that QUOTES a closure claim is not making one. Strip double-quoted
        # and backticked spans before tokenising. Found on the FIRST run of this gate against its
        # own history: the commit that SHIPPED this check quotes the example "G#295/G#296 RESOLVED"
        # in its body, and the gate read that quotation as a claim about two open rows. That is
        # the same disease as a needle matching its own documentation -- a detector firing on
        # prose ABOUT its subject -- and the fix is one structural rule (a quoted span is
        # somebody else words), never a growing list of excluded phrases.
        gsub(/"[^"]*"/, " ", line)
        gsub(/`[^`]*`/, " ", line)
        # Clause terminators become an explicit break token FIRST, then the rest folds to spaces.
        # "#" is kept so a G# id survives as one token, and "_" is kept so an identifier such as
        # resolve_ref_repo() stays whole instead of shedding a bare "resolve" that reads as a verb
        # (measured: that split alone produced two false positives on this repo).
        vt=tolower(line); gsub(/[;:.!?]/," | ",vt); gsub(/[^a-z0-9#_|]+/," ",vt)
        ntok=split(vt,tk," ")
        for (i=1;i<=ntok;i++) {
          if (tk[i] !~ /^g#[0-9]+$/) continue
          n=substr(tk[i],3)+0
          if (!(n in known) || (n in closed) || (n in seen)) continue
          if (reaches(tk,ntok,i,-1,-1) || reaches(tk,ntok,i,1,1)) { seen[n]=1; print cur " G#" n }
        }
      }')
    if [ -n "$COH_SHIPCLAIMS" ]; then
      printf '%s\n' "$COH_SHIPCLAIMS" | while IFS=' ' read -r ch cid; do
        [ -n "$cid" ] || continue
        echo "INFO commit $ch claims to have shipped/closed $cid, but its row marker is still OPEN -- verify, then either close the row or record why it stays open. ADVISORY: do NOT auto-flip; a commit may legitimately reference a row it does not close, and a tier-1 fix shipping does not close a row whose tier-2 is pending"
      done
    else
      echo "(no commit in the scanned window claims to have shipped/closed a still-open G# row)"
    fi
  fi

  [ -z "${CLOSED// /}" ] && echo "(no resolved-ledger G# rows detected -- open/closed ID cross-check skipped; ready-signal + count checks still ran)"
  if [ -n "$COH_FINDINGS" ]; then
    printf '%s\n' "$COH_FINDINGS"
  else
    echo "(coherence clean -- no resolved ID in a HANDOFF forward section; no duplicate ready signal; stated open-count consistent)"
  fi
fi

# == PLAN-DOC COHERENCE (G#211): a plan doc's TOP status header vs its own per-task execution records ==
# The doc that RECORDS the work (a per-task execution record) and the doc/section that ROUTES the next
# session (the plan's TOP status header) are different surfaces; a wrap that appends the record but
# leaves the header stale sends the next session to redo finished work -- record correct, router
# contradicts it, sometimes INSIDE THE SAME FILE (measured twice, Claude upgrades G#211: a header
# "Tasks 1-7 implemented" above a Task-8 execution record; a NO-GO/OPEN header above a Task-10 COMPLETE
# record). CONSERVATIVE FRONTIER CHECK, by design: fire ONLY when the topmost "Tasks 1-K
# implemented/done" claim counts FEWER tasks than the highest task that already carries an "execution
# record" heading below. Two properties keep the false-positive rate near zero: (1) it parses task
# NUMBERS, never status WORDS -- a doc that deliberately preserves an old NO-GO checkpoint beneath a
# corrected top status never fires; (2) it takes the MAX stated frontier across the accreted header
# checkpoints, so a stale lower checkpoint alongside a current higher one is not flagged. Encoding-
# robust ([^0-9]+ spans an en/em-dash of any bytes so "Tasks 1-10" and "Tasks 1–– 10" both parse).
# Read-only; degrades to a clean skip on any project with no plan docs. Independent of HANDOFF presence.
PLAN_FILES=()
while IFS= read -r pf; do [ -f "$pf" ] && PLAN_FILES+=("$pf"); done < <(
  find docs context continuation -type f -path '*plans*' -name '*.md' 2>/dev/null
)
PLAN_FINDINGS=""
for pf in ${PLAN_FILES[@]+"${PLAN_FILES[@]}"}; do
  PLAN_OUT=$(awk '
    # header region = every line before the FIRST "## " section heading (the preamble + status
    # blockquotes). K_claim = the HIGHEST "Tasks 1<sep>K" frontier whose completion word
    # (implemented|done|complete) FOLLOWS the range in the SAME CLAUSE (no . or ; between) -- so a mixed
    # "Tasks 1-7 pending; Task 8 complete" does not bind "complete" to the pending 1-7 range (F14/c), and
    # the leading [^a-z] stops "incomplete"/"unimplemented"/"undone" from counting as completion (F14/a).
    # Fenced ``` regions are skipped so an EXAMPLE record/status inside a code block is not parsed (F14/d).
    # The frontier VALUE is number-derived; the status word only GATES the extraction (not a polarity
    # parse). A single "#"-level title does not close the header region.
    /^```/ { infence = !infence; next }
    NR==1 { inhdr=1 }
    /^##[[:space:]]/ { if (!infence) inhdr=0 }
    inhdr && !infence {
      line=tolower($0)
      if (match(line, /task[s]?[^0-9]*1[^0-9]+[0-9]+[^.;]*[^a-z](implemented|done|complete)/)) {
        seg=substr(line,RSTART,RLENGTH)
        if (match(seg, /[0-9]+[^0-9]*$/)) { k=substr(seg,RSTART)+0; if (k>kclaim) kclaim=k; haveclaim=1 }
      }
    }
    # N_rec = the highest task number in a NON-fenced heading that says "execution record" AND is NOT marked
    # not-done. A record whose heading carries a not-done disposition (the repo convention
    # "### Task N execution record -- <disposition>", e.g. "-- WIP / NO-GO at device handoff") means the
    # work is legitimately incomplete, so the TOP header correctly NOT claiming it is COHERENT, not a
    # lag. (G#211/F12: reading record PRESENCE not DISPOSITION false-fired on coherent WIP device-handoff
    # checkpoints and would have ordered a rewrite that MANUFACTURES the incoherence this check prevents.)
    # Disposition is read from the heading suffix; over-exclusion fails SAFE for this advisory -- it can
    # only miss a real lag (under-fire), never manufacture a bad rewrite. A plain "## Task N:" DEFINITION
    # heading is not a record and is deliberately ignored.
    !infence && /^#{2,6}[[:space:]]/ {
      hl=tolower($0)
      if (hl ~ /execution record/ && hl !~ /wip|no-?go|failed|pending|block|abandon|incomplete|deferred|not (yet )?(done|complete|implemented)|in progress|todo/ && match(hl, /task[^0-9]*[0-9]+/)) {
        seg=substr(hl,RSTART,RLENGTH)
        if (match(seg, /[0-9]+/)) { r=substr(seg,RSTART)+0; if (r>nrec) nrec=r; haverec=1 }
      }
    }
    END { if (haveclaim && haverec && kclaim < nrec) print kclaim, nrec }
  ' "$pf")
  if [ -n "$PLAN_OUT" ]; then
    set -- $PLAN_OUT
    PLAN_FINDINGS="${PLAN_FINDINGS:+$PLAN_FINDINGS
}THRESHOLD plan doc ($pf) TOP status claims 'Tasks 1-$1 implemented' but a Task-$2 execution record exists below -- the routing header lags the record (rewrite the top status THIS run; append-record-and-update-routing are one commit, G#211)"
  fi
done
[ -n "$PLAN_FINDINGS" ] && printf '%s\n' "$PLAN_FINDINGS"

# == WORKFLOWS (queue 2026-09-28): the finished lanes of a Workflow run that never completed ==
# The Workflow tool notifies only when a WHOLE run completes. When its remaining lanes die (a machine
# switch, a usage limit), the lanes that already FINISHED stay unread in the run's journal, and a wrap
# that reads only the notification records every lane as "killed, re-run" (measured in another
# project: two lanes had returned FAIL before the cut, and their verdicts sat unread for six days).
# workflow-lanes.py prints, per in-scope run that did not complete, every lane WITH a result (label +
# verdict) and one NO RESULT line naming only the rest; it prints nothing when every in-scope run
# completed or there is none. Journals are parsed by orchestrate's task-output.py.
# SCOPE is handed over as explicit slug dirs -- this repo's main checkout and its linked worktrees,
# named the way the MEMORY HEALTH pass names the main checkout's -- because task-output.py's own
# find_journals() widens to EVERY project when cwd's has none (G#97). WINDOW: journals modified since
# the EARLIER of the last commit touching HANDOFF.md and SE_WORKFLOW_DAYS (default 7) days back.
# Its own function, sharing no variables with the sections around it.
_workflow_lanes_section() {
  local root helper py c wt native hct found=0 errf out rc why s j
  local -a slugs=() args=()
  root="${CLAUDE_PROJECTS_DIR:-$HOME/.claude/projects}"
  root=${root//\\//}       # a native C:\ path -> C:/ : one spelling for bash, Python and the scope line
  [ -d "$root" ] || return 0
  helper="$(dirname "${BASH_SOURCE[0]}")/workflow-lanes.py"
  if git rev-parse --git-dir >/dev/null 2>&1; then
    while IFS= read -r wt; do
      [ -n "$wt" ] || continue
      if command -v cygpath >/dev/null 2>&1; then native=$(cygpath -w "$wt"); else native="$wt"; fi
      slugs+=("$(printf '%s' "$native" | sed 's/[^A-Za-z0-9]/-/g')")
    done < <(git worktree list --porcelain 2>/dev/null | awk '/^worktree /{sub(/^worktree /,""); print}')
    hct=$(git log -1 --format=%ct -- HANDOFF.md 2>/dev/null)
  fi
  if [ "${#slugs[@]}" -eq 0 ]; then
    if command -v cygpath >/dev/null 2>&1; then native=$(cygpath -w "$(pwd)"); else native=$(pwd); fi
    slugs+=("$(printf '%s' "$native" | sed 's/[^A-Za-z0-9]/-/g')")
  fi
  # The QUOTED prefix is literal (a [ or space in $HOME is not a pattern); only the tail globs.
  for s in "${slugs[@]}"; do
    for j in "$root/$s"/*/workflows/wf_*.json; do [ -e "$j" ] && { found=1; break 2; }; done
  done
  [ "$found" -eq 1 ] || return 0                 # no Workflow run in this project at all: silent
  if [ ! -f "$helper" ]; then
    echo; echo "== WORKFLOWS =="; echo "WORKFLOWS: could not check -- workflow-lanes.py is missing beside session-evidence.sh"; return 0
  fi
  py=""
  # `python` first: on Windows a bare `python3` can resolve to the Microsoft Store alias stub.
  for c in python python3 py; do
    if command -v "$c" >/dev/null 2>&1 && "$c" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 8) else 1)' >/dev/null 2>&1; then
      py="$c"; break
    fi
  done
  if [ -z "$py" ]; then
    echo; echo "== WORKFLOWS =="; echo "WORKFLOWS: could not check -- no Python 3.8+ on PATH, and this project has Workflow run journals"; return 0
  fi
  args=(--projects-dir "$root" --days "${SE_WORKFLOW_DAYS:-7}" --handoff-epoch "${hct:-}")
  for s in "${slugs[@]}"; do args+=(--slug "$s"); done
  errf=$(mktemp 2>/dev/null || echo "${TMPDIR:-/tmp}/wf-lanes.$$")
  out=$("$py" "$helper" "${args[@]}" 2>"$errf"); rc=$?
  [ -n "$out" ] && printf '%s\n' "$out"
  if [ "$rc" -ne 0 ]; then
    why=$(grep -v '^[[:space:]]*$' "$errf" 2>/dev/null | tail -1 | tr -d '\r' | cut -c1-200)
    [ -n "$out" ] || { echo; echo "== WORKFLOWS =="; }
    echo "WORKFLOWS: could not check -- workflow-lanes.py exited $rc${why:+: $why}"
  fi
  rm -f "$errf"
}
_workflow_lanes_section

# WORKTREES: a linked worktree holding work HEAD does not carry -- above all a build helper this session
# started that has not returned: its partial diff sits there, untracked and machine-local, and a closed
# session or a restart strands it (measured once: a 9-file diff saved later by hand). Same helper as the
# briefing's; NOTE lines, never TRIAGE or THRESHOLD. update-context Step 5 snapshots this session's
# helper's worktree with reflect-upgrades' park-worktree.py before the audit artifact. A git project with
# the helper missing is told so, never skipped.
WTN="$(dirname "${BASH_SOURCE[0]}")/../../analyze-context/scripts/worktrees-note.sh"
if [ -f "$WTN" ]; then
  bash "$WTN" --header
elif git rev-parse --git-dir >/dev/null 2>&1; then
  echo
  echo "== WORKTREES =="
  echo "WORKTREES: could not check -- analyze-context/scripts/worktrees-note.sh is not installed"
fi

# IDENTITY: a throwaway git identity (tmp-proof <tmp@proof.invalid>, set by a proof script inside a
# linked worktree, which shares the main repo's config) authors every commit this wrap makes. Same
# helper as the briefing's; it prints nothing unless the identity looks throwaway, and its line is a
# NOTE for the handoff's Known issues. A git project with the helper missing is told so, never skipped.
IDN="$(dirname "${BASH_SOURCE[0]}")/../../analyze-context/scripts/identity-note.sh"
if [ -f "$IDN" ]; then
  bash "$IDN"
elif git rev-parse --git-dir >/dev/null 2>&1; then
  echo
  echo "== IDENTITY =="
  echo "IDENTITY: could not check -- analyze-context/scripts/identity-note.sh is not installed"
fi

# RULING LOSS: a status rewrite of a docket row (NEW -> BUILT) can delete the owner's
# do-not-re-propose block along with the speculation it replaces; the row still reads complete
# and nothing else compares before and after. One THRESHOLD per ruling that the HEAD copy of a
# changed standing file carries, or that a recent commit (the briefing's own window) removed, and
# that no standing source holds AS A RULING now (text surviving only in an archive, or under a
# retitled heading, is not kept). Update-context Step 7 re-runs it after the wrap's own writes.
# Same helper as the briefing's RULED OUT section; a git project with the helper missing is told
# so, never skipped.
RLL="$(dirname "${BASH_SOURCE[0]}")/../../analyze-context/scripts/rulings-line.sh"
if [ -f "$RLL" ]; then
  bash "$RLL" --lost
elif git rev-parse --git-dir >/dev/null 2>&1; then
  echo
  echo "== RULING LOSS (owner rulings in HEAD or in recent commits, gone from the briefing's sources) =="
  echo "RULING LOSS: could not check -- analyze-context/scripts/rulings-line.sh is not installed"
fi

# Production parity (projects declaring deploy-parity.json): the ONLY source for a production
# sentence in the handoff. The helper lives with analyze-context so both skills read production
# one way; a declaring project with a missing helper is told so, never skipped.
DPL="$(dirname "${BASH_SOURCE[0]}")/../../analyze-context/scripts/deploy-parity-line.sh"
if [ -f "$DPL" ]; then
  bash "$DPL"
elif [ -f "$(git rev-parse --show-toplevel 2>/dev/null)/deploy-parity.json" ]; then
  echo
  echo "== DEPLOY PARITY =="
  echo "production: could not check -- analyze-context/scripts/deploy-parity-line.sh is not installed"
fi

# CI verdict (projects declaring .github/workflows) and the UPGRADES state lines (pending
# DOCKET-INBOX filings, UPGRADE-QUEUE.md, Upgrade: lines landed in 30 days). Same helpers the
# briefing runs, so the wrap reads both the same way; a non-success CI line is an open item to
# carry into the handoff verbatim. Missing helpers are LOUD, never a silent skip.
CVL="$(dirname "${BASH_SOURCE[0]}")/../../analyze-context/scripts/ci-verdict-line.sh"
CI_TOP=$(git rev-parse --show-toplevel 2>/dev/null)
if [ -f "$CVL" ]; then
  bash "$CVL"
elif [ -n "$CI_TOP" ] && { compgen -G "$CI_TOP/.github/workflows/*.yml" >/dev/null \
                         || compgen -G "$CI_TOP/.github/workflows/*.yaml" >/dev/null; }; then
  echo
  echo "== CI =="
  echo "CI: could not check - analyze-context/scripts/ci-verdict-line.sh is not installed"
fi
USL="$(dirname "${BASH_SOURCE[0]}")/../../analyze-context/scripts/upgrade-status-line.sh"
if [ -f "$USL" ]; then
  bash "$USL"
else
  echo
  echo "== UPGRADES =="
  echo "could not check: analyze-context/scripts/upgrade-status-line.sh is not installed"
fi

echo
echo "== VERDICT =="
echo "Every TRIAGE line needs a class (commit/delete/leave-untracked). Every THRESHOLD line triggers"
echo "the rotation or hygiene pass in THIS run. Porcelain paths missing from the audit artifact = incomplete wrap."
echo "INFO lines are visibility-only (held or assessment); no mandatory action this run."
echo "$SE_CAPTURE_LINE"
}

if [ "$SE_MODE" = hygiene ]; then
  if git rev-parse --git-dir >/dev/null 2>&1; then
    _hygiene_section
  else
    echo "== HYGIENE =="
    echo "(not scanned -- not a git repo, so there is no change set to read)"
  fi
  exit 0
fi

# The capture. Wraps ran this report twice or more (measured from transcripts), partly because a first
# run cut by `| head -80` hid sections they then ran it again to see. So the report goes to a file
# whatever the caller does with stdout: only tee ignores SIGPIPE, so a closed pipe stops what the caller
# sees and neither the report nor the file. One file per run, because sessions share a checkout: a
# sibling's later run must not replace the report this wrap was told to read. Written to a temp name and
# moved to the printed path only when whole, because a killed run runs no cleanup: the printed path then
# fails loudly instead of returning part of a report. Whole means the file's last line, not tee's status,
# which a closed pipe can set. Captures and killed runs' temp files over 7 days old are cleared.
SE_CAPTURE_DIR=${SE_CAPTURE_DIR:-$(git rev-parse --absolute-git-dir 2>/dev/null)}
if [ -z "$SE_CAPTURE_DIR" ]; then
  SE_CAPTURE_LINE="CAPTURE: none (not a git repo) -- this output is the only copy of the report."
  _full_report
  exit 0
fi
SE_CAPTURE="$SE_CAPTURE_DIR/session-evidence-capture.$(date -u +%Y%m%dT%H%M%SZ).$$.txt"
SE_CAPTURE_TMP="$SE_CAPTURE.tmp"
if ! { : > "$SE_CAPTURE_TMP"; } 2>/dev/null; then
  SE_CAPTURE_LINE="CAPTURE: unavailable (cannot write in $SE_CAPTURE_DIR) -- this output is the only copy of the report."
  _full_report
  exit 0
fi
find "$SE_CAPTURE_DIR" -maxdepth 1 -name 'session-evidence-capture.*' -mtime +7 -exec rm -f {} + 2>/dev/null
SE_CAPTURE_LINE="CAPTURE: $SE_CAPTURE -- this whole report. Read a section from that file; do not run the script again for it."
_full_report | ( trap '' PIPE; tee "$SE_CAPTURE_TMP" 2>/dev/null )
if [ "$(tail -n 1 "$SE_CAPTURE_TMP" 2>/dev/null)" != "$SE_CAPTURE_LINE" ] || ! mv -f "$SE_CAPTURE_TMP" "$SE_CAPTURE" 2>/dev/null; then
  rm -f "$SE_CAPTURE_TMP"
  echo "session-evidence.sh: the capture was not saved: $SE_CAPTURE did not get the whole report" >&2
fi
exit 0
