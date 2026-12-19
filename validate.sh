#!/usr/bin/env bash
# validate.sh - repo-level integrity gate for context-skills.
#
# Catches the drift classes that have actually bitten this repo:
#   1. SKILL.md frontmatter rot (missing name/description, over-1024-char
#      description that silently unregisters the skill, no --- delimiters). The
#      description is read the way YAML reads it: a folded (>) or literal (|)
#      block, a plain value continued on indented lines, or a quoted value. Reading
#      only the key's own line once let a 1,100-char folded description pass as 1.
#   2. docs/skill-list drift (a skill dir not mentioned in README.md / CLAUDE.md)
#   3. shell scripts that no longer parse (bash -n): every tracked *.sh, plus any
#      tracked file without that suffix whose #! line names bash or sh
#   4. python files that no longer compile; javascript that no longer parses
#      (node --check on *.js / *.mjs / *.cjs)
#   5. CRLF line endings where the format needs LF (see section 5)
#   6. the intentionally-duplicated probe-sync.sh / bucket-sync.py drifting
#      between the device-sync and device-handoff skills
#   7. behavioral tests (tests/*.py)
#   8. the bundled --selftests that run standalone and fast (listed in section 8)
#   9. unresolved instruction references: a private docket token (G# and digits)
#      in a published .md file
#
# Every file list comes from `git ls-files` filtered by suffix, so a new top-level
# folder (scripts/, rules/, workflows/, ...) is covered with no edit here.
#
# A check that cannot run on this machine (no python, no node) prints a SKIPPED line,
# and a test's skipped optional leg an UNVERIFIED line; the count of both is repeated
# above the verdict. A green gate never hides coverage it did not give.
#
# Unlike the lifecycle DIAGNOSTIC scripts (currency-check / session-evidence,
# which exit 0 and signal via FINDING/THRESHOLD lines), this is a GATE: it exits
# non-zero on any failure so it can back a pre-commit hook or CI. Pure bash plus
# the POSIX tools git-bash and macOS ship; runs on Windows git-bash and macOS.
set -u
cd "$(dirname "$0")"

# This gate covers the COMMITTED tree: file lists come from `git ls-files`, so a
# local scratch .md / copied .py / temp script / venv cannot fail an otherwise
# clean repo (important when this backs a pre-commit hook). Requires a git work tree.
if ! git rev-parse --is-inside-work-tree >/dev/null 2>&1; then
  printf 'validate: must run inside the context-skills git repo\n'; exit 2
fi
# Suffix filters over the tracked list, not git pathspecs: a pathspec's `*` stops at
# `/` when GIT_GLOB_PATHSPECS is set in the caller's environment, which would quietly
# shrink every list to the top folder. quotePath off keeps non-ASCII names readable.
TRACKED=$(git -c core.quotePath=false ls-files)
gate_files() { printf '%s\n' "$TRACKED" | grep -E -- "$1" || true; }

fail=0
skipped=0
FAIL()    { printf 'FAIL %s\n' "$1"; fail=1; }
OK()      { printf 'OK   %s\n' "$1"; }
note()    { printf '     %s\n' "$1"; }
SKIPPED() { printf 'SKIPPED %s\n' "$1"; skipped=$((skipped + 1)); }

# One scratch folder per run, removed on exit: py_compile bytecode (kept out of the
# tree) and the parsed description values of section 1.
VTMP=$(mktemp -d 2>/dev/null) || { VTMP="${TMPDIR:-/tmp}/validate_$$"; mkdir -p "$VTMP"; }
trap 'rm -rf "$VTMP"' EXIT
export PYTHONPYCACHEPREFIX="$VTMP/pycache"

# The tests and selftests build throwaway git repos. When this gate backs a git hook,
# git exports GIT_DIR, GIT_INDEX_FILE and friends; a child that inherits them runs its
# `git init` / `git add` against THIS repository instead of its own temp repo (from a
# linked worktree it can re-initialise the real one). The file lists above came from
# this repository on purpose; the children get an environment without those variables.
GIT_LOCAL_VARS=$(git rev-parse --local-env-vars 2>/dev/null)
run_clean() { ( for v in $GIT_LOCAL_VARS; do unset "$v"; done; "$@" ); }

# Pick a python that actually runs (on Windows, `python3` is a Store stub that
# does not execute; prefer real `python`). Test by running it, not just locating.
PY=""
for c in python python3; do
  if command -v "$c" >/dev/null 2>&1 && "$c" -c 'import sys' >/dev/null 2>&1; then PY="$c"; break; fi
done
NODE=""
if command -v node >/dev/null 2>&1 && node --version >/dev/null 2>&1; then NODE=node; fi

# Prints the YAML value of the top-level `description:` key of the frontmatter on
# stdin, byte for byte (the caller counts its characters). Handles: a plain value,
# also continued on indented lines (folded with single spaces, a blank line kept as a
# line break); a single- or double-quoted value, also across lines; a literal (|) or
# folded (>) block with the chomping (+ -) and indentation (1-9) indicators. Escapes
# in a double-quoted value count as the one character they stand for. A whitespace-
# only line inside a block reads as empty. Exit 2: no key. Exit 3: a quoted value that
# never closes. Exit 4: a block header it cannot read.
# (No apostrophe may appear in this program, comments included: it is single-quoted.)
DESC_AWK='
function rep(c, k,    r) { r = ""; while (k-- > 0) r = r c; return r }
function blank(s) { return s ~ /^[ \t]*$/ }
function block(style, hdr, i,    chomp, m, h, j, k, cnt, last, out, prev, empt, sp) {
  chomp = "clip"; m = 0
  sub(/[ \t]+#.*$/, "", hdr); sub(/[ \t]+$/, "", hdr)
  while (hdr != "") {
    h = substr(hdr, 1, 1); hdr = substr(hdr, 2)
    if (h == "-") chomp = "strip"
    else if (h == "+") chomp = "keep"
    else if (h ~ /[1-9]/) m = h + 0
    else return 4
  }
  cnt = 0
  for (j = i + 1; j <= n; j++) {
    if (!blank(L[j]) && L[j] !~ /^ /) break
    B[++cnt] = L[j]
  }
  if (m == 0) for (k = 1; k <= cnt; k++) if (!blank(B[k])) { m = match(B[k], /[^ ]/) - 1; break }
  last = 0
  for (k = 1; k <= cnt; k++) {
    if (blank(B[k])) { B[k] = ""; continue }
    if (match(B[k], /[^ ]/) - 1 < m) { cnt = k - 1; break }
    B[k] = substr(B[k], m + 1); last = k
  }
  out = ""; prev = 0; empt = 0
  for (k = 1; k <= last; k++) {
    if (B[k] == "") { empt++; continue }
    if (prev == 0) out = rep("\n", empt) B[k]
    else if (style == "|") out = out rep("\n", empt + 1) B[k]
    else {
      sp = (B[prev] ~ /^[ \t]/ || B[k] ~ /^[ \t]/)
      if (sp) out = out rep("\n", empt + 1) B[k]
      else if (empt) out = out rep("\n", empt) B[k]
      else out = out " " B[k]
    }
    prev = k; empt = 0
  }
  if (last == 0) out = ""
  else if (chomp == "clip") out = out "\n"
  else if (chomp == "keep") out = out "\n" rep("\n", cnt - last)
  printf "%s", out
  return 0
}
function quoted(q, s, i,    out, j, k, ch, e, empt, escnl) {
  out = ""; j = i; escnl = 0
  while (1) {
    k = 1
    while (k <= length(s)) {
      ch = substr(s, k, 1)
      if (ch == q && q == "\047") {
        if (substr(s, k + 1, 1) == "\047") { out = out "\047"; k += 2; continue }
        printf "%s", out; return 0
      }
      if (ch == q) { printf "%s", out; return 0 }
      if (ch == "\\" && q == "\"") {
        e = substr(s, k + 1, 1)
        if (e == "") { escnl = 1; k++; continue }
        if (e == "x") { out = out "?"; k += 4; continue }
        if (e == "u") { out = out "?"; k += 6; continue }
        if (e == "U") { out = out "?"; k += 10; continue }
        out = out (e == "n" ? "\n" : (e == "t" ? "\t" : e)); k += 2; continue
      }
      out = out ch; k++
    }
    if (!escnl) sub(/[ \t]+$/, "", out)
    empt = 0
    while (++j <= n && blank(L[j])) empt++
    if (j > n) return 3
    s = L[j]; sub(/^[ \t]+/, "", s)
    if (escnl) { out = out rep("\n", empt); escnl = 0 }
    else out = out (empt ? rep("\n", empt) : " ")
  }
}
function plain(v, i,    out, j, t, empt) {
  if (v ~ /^#/) v = ""
  sub(/[ \t]+#.*$/, "", v); sub(/[ \t]+$/, "", v)
  out = v; empt = 0
  for (j = i + 1; j <= n; j++) {
    if (blank(L[j])) { empt++; continue }
    if (L[j] !~ /^[ \t]/) break
    t = L[j]; sub(/^[ \t]+/, "", t)
    if (t ~ /^#/) break
    sub(/[ \t]+#.*$/, "", t); sub(/[ \t]+$/, "", t)
    if (out == "") out = t
    else out = out (empt ? rep("\n", empt) : " ") t
    empt = 0
  }
  printf "%s", out
  return 0
}
{ sub(/\r$/, ""); L[++n] = $0 }
END {
  for (i = 1; i <= n; i++) if (L[i] ~ /^description:([ \t]|$)/) break
  if (i > n) exit 2
  v = L[i]; sub(/^description:[ \t]*/, "", v)
  c = substr(v, 1, 1)
  if (c == "|" || c == ">") exit block(c, substr(v, 2), i)
  if (c == "\"" || c == "\047") exit quoted(c, substr(v, 2), i)
  exit plain(v, i)
}
'

# 1. frontmatter present and well-formed
for d in skills/*/; do
  s=$(basename "$d"); f="${d}SKILL.md"
  if [ ! -f "$f" ]; then FAIL "skill '$s': no SKILL.md"; continue; fi
  if [ "$(sed -n '1p' "$f")" != "---" ]; then FAIL "$s/SKILL.md: missing opening --- frontmatter"; continue; fi
  close=$(awk 'NR>1 && /^---$/{print NR; exit}' "$f")
  if [ -z "$close" ]; then FAIL "$s/SKILL.md: no closing --- frontmatter delimiter"; continue; fi
  fm=$(sed -n "2,$((close-1))p" "$f")
  printf '%s\n' "$fm" | grep -q '^name:'        || FAIL "$s/SKILL.md: frontmatter missing 'name:'"
  printf '%s\n' "$fm" | grep -q '^description:' || { FAIL "$s/SKILL.md: frontmatter missing 'description:'"; continue; }
  # description length: Claude Code silently UNREGISTERS a skill whose frontmatter
  # description: exceeds 1024 CHARACTERS (not bytes) - no error is shown. The value is
  # the parsed YAML value (DESC_AWK above; a folded or literal block keeps its final
  # line break unless chomped with -). Count codepoints locale-free (total bytes minus
  # UTF-8 continuation bytes 0x80-0xBF) so multibyte em-dashes are not over-counted
  # into a false failure. The 950 band is an advisory early-warning (note only).
  sed -n "2,$((close-1))p" "$f" | LC_ALL=C awk "$DESC_AWK" > "$VTMP/desc"; arc=$?
  case "$arc" in
    0)
      dnb=$(LC_ALL=C wc -c < "$VTMP/desc" | tr -d ' ')
      dnc=$(LC_ALL=C tr -cd '\200-\277' < "$VTMP/desc" | LC_ALL=C wc -c | tr -d ' ')
      dlen=$((dnb - dnc))
      if [ "$dlen" -gt 1024 ]; then
        FAIL "$s/SKILL.md: description is $dlen chars (>1024) - Claude Code silently unregisters it"
      elif [ "$dlen" -ge 950 ]; then
        note "WARN $s/SKILL.md: description $dlen chars - approaching the 1024 cap (advisory)"
      fi ;;
    3) FAIL "$s/SKILL.md: description is a quoted value that never closes - its length cannot be checked" ;;
    4) FAIL "$s/SKILL.md: description block header not readable (expected | or > with optional + - 1-9) - its length cannot be checked" ;;
    *) FAIL "$s/SKILL.md: description could not be read (parser exit $arc) - its length cannot be checked" ;;
  esac
done

# 2. every skill dir is named in both README.md and CLAUDE.md (catches list drift)
for d in skills/*/; do
  s=$(basename "$d")
  grep -qF "$s" README.md || FAIL "README.md does not mention skill '$s'"
  grep -qF "$s" CLAUDE.md || FAIL "CLAUDE.md does not mention skill '$s'"
done

# Tracked files whose first line is a #! line, read in one awk pass (FNR==1 per file).
# Used by sections 3 and 5: an extensionless hook script is still a script.
SHEBANG=$(gate_files '.' | tr '\n' '\000' | LC_ALL=C xargs -0 awk 'FNR == 1 { if (/^#!/) print FILENAME "\t" $0; nextfile }' 2>/dev/null)

# 3. shell scripts parse: every *.sh, and any other tracked file whose #! names bash or sh
while IFS= read -r f; do
  [ -n "$f" ] || continue
  bash -n "$f" 2>/dev/null || FAIL "bash -n failed: $f"
done < <(gate_files '\.sh$'
         printf '%s\n' "$SHEBANG" | awk -F '\t' '$1 !~ /\.sh$/ && $2 ~ /^#![^ ]*\/(env[ \t]+)?(ba)?sh([ \t]|$)/ { print $1 }')

# 4. python compiles; javascript parses
py_files=$(gate_files '\.py$')
if [ -n "$py_files" ]; then
  if [ -n "$PY" ]; then
    while IFS= read -r f; do
      "$PY" -m py_compile "$f" 2>/dev/null || FAIL "py_compile failed: $f"
    done <<< "$py_files"
  else
    SKIPPED "py_compile: no working python on PATH - $(printf '%s\n' "$py_files" | wc -l | tr -d ' ') .py file(s) not compiled"
  fi
fi
js_files=$(gate_files '\.(js|mjs|cjs)$')
if [ -n "$js_files" ]; then
  if [ -n "$NODE" ]; then
    while IFS= read -r f; do
      if ! err=$(node --check "$f" 2>&1); then
        FAIL "node --check failed: $f"
        printf '%s\n' "$err" | head -5 | sed 's/^/     /'
      fi
    done <<< "$js_files"
  else
    SKIPPED "node --check: no working node on PATH - $(printf '%s\n' "$js_files" | wc -l | tr -d ' ') .js file(s) not parsed"
  fi
fi

# 5. no CRLF where the format needs LF. Counts CR bytes with `tr` rather than `grep -U`:
#    grep -U intermittently mis-handles a \r pattern under MSYS git-bash (false
#    positives on clean files), so a validator must not depend on it. The formats:
#    *.sh (bash reads the \r as part of each command; bash -n still parses clean), any
#    file with a #! line (a #! line ending in \r names an interpreter that does not
#    exist), *.py, *.js / *.mjs / *.cjs (also: a CRLF workflow script passed by
#    scriptPath is refused as "script contains control characters"), and *.md (the
#    repo-wide LF rule; section 1 reads the frontmatter delimiters as exactly ---).
#    .gitignore, .gitattributes and .json read CRLF correctly and are not checked here.
while IFS= read -r f; do
  [ -n "$f" ] || continue
  [ "$(tr -cd '\r' < "$f" | wc -c)" -gt 0 ] && FAIL "CRLF line endings: $f"
done < <({ gate_files '\.(sh|py|md|js|mjs|cjs)$'; printf '%s\n' "$SHEBANG" | cut -f1; } | sort -u)

# 6. duplicated device-sync/device-handoff scripts stay byte-identical
for dup in probe-sync.sh bucket-sync.py; do
  A=skills/device-sync/scripts/$dup
  B=skills/device-handoff/scripts/$dup
  if [ -f "$A" ] || [ -f "$B" ]; then
    if [ -f "$A" ] && [ -f "$B" ]; then
      cmp -s "$A" "$B" && OK "$dup byte-identical across device-sync/device-handoff" \
                       || FAIL "$dup DIFFERS between device-sync and device-handoff"
    else
      FAIL "$dup is bundled in only one of device-sync/device-handoff"
    fi
  fi
done

# 7. behavioral tests (fixture-based -- the net the structural checks 1-6 cannot give).
#    Committed tests/*.py run when a working python is present; each exits non-zero on
#    failure. Needs bash on PATH for the currency-check subprocess (git-bash on Windows) --
#    the same shell validate.sh itself runs in, so that is already satisfied here.
tests=$(gate_files '^tests/.*\.py$')
if [ -n "$tests" ] && [ -z "$PY" ]; then
  SKIPPED "behavioral tests: no working python on PATH - $(printf '%s\n' "$tests" | wc -l | tr -d ' ') test file(s) not run"
elif [ -n "$tests" ]; then
  while IFS= read -r t; do
    out=$(run_clean "$PY" "$t" 2>&1); rc=$?
    if [ "$rc" -eq 0 ]; then
      OK "behavioral test: $t"
      # A test can PASS while skipping an optional leg (e.g. the jq-gated semantic-recall path on
      # a box with no jq executable). Surface each skip as UNVERIFIED so a green gate never hides
      # skipped coverage -- but do NOT fail this portable base gate on an optional dependency. A
      # jq-equipped box runs the same leg and these lines simply do not appear.
      while IFS= read -r s; do
        [ -n "$s" ] && { note "UNVERIFIED (optional leg skipped): $s"; skipped=$((skipped + 1)); }
      done < <(printf '%s\n' "$out" | grep '^SKIP ' || true)
    else
      FAIL "behavioral test: $t"
      printf '%s\n' "$out" | sed 's/^/     /'   # show the failure output (was suppressed)
    fi
  done <<< "$tests"
fi

# 8. bundled --selftests: each script's own offline battery, run from the repo root.
#    Listed: the selftests that need no private setup, leave nothing behind (their
#    fixtures live in a temp folder they remove) and finished in under 10 s when timed
#    on a Windows desktop (2026-12-19: check-harness-scripts 1.4 s, compare-choices 0.4 s,
#    rotate-handoff 0.3 s, rotate-docket 6.2 s, docket_corpus 4.3 s; in a clean clone of the
#    merged tree: line-ending-profile 1 s, harden-fragment-css 0 s, merge-audit 1 s,
#    section-options-compare 7 s, site-tools-line 5 s, sitetools 1 s; the upgrade-loop tools
#    0-1 s each). UPGRADE_LOOP_SCRIPTS points the upgrade-loop tools at this repo's own
#    scripts/ and hook, so the gate tests these bytes, never an installed copy.
#    A listed script that is no longer tracked FAILS: a rename must not drop coverage
#    silently. A tracked script that defines --selftest but is in neither list prints an
#    UNCLASSIFIED line, so a new selftest is never silently unrun. The scan reads the
#    bundled scripts only: this gate and tests/ quote the pattern without defining one.
SELFTESTS='
skills/design-variants/references/check-harness-scripts.sh
skills/design-variants/scripts/compare-choices.py
skills/update-context/scripts/rotate-handoff.py
skills/update-context/scripts/rotate-docket.py
skills/analyze-context/scripts/docket_corpus.py
scripts/line-ending-profile.py
site-tools/harden-fragment-css.py
site-tools/merge-audit.py
site-tools/section-options-compare.py
site-tools/site-tools-line.py
site-tools/sitetools.py
upgrade-loop/tools/amend-row.py
upgrade-loop/tools/close-row.py
upgrade-loop/tools/conservation-check.py
upgrade-loop/tools/count-docket.py
upgrade-loop/tools/file-row.py
upgrade-loop/tools/fresh-session.py
upgrade-loop/tools/nudge-replay.py
upgrade-loop/tools/owed-review-scan.py
upgrade-loop/tools/rotate-docket.py
upgrade-loop/tools/rotate-prose.py
upgrade-loop/tools/rule-inventory.py
upgrade-loop/tools/split-candidates.py
upgrade-loop/tools/wrap-timing.py
'
# Not run here, each with its reason (path, then the reason):
SELFTESTS_EXCLUDED='
skills/analyze-context/scripts/deploy-parity.py  30 s when timed; starts local HTTP servers and real git repos
site-tools/section-options-portsim.py  10 s when timed; its mutation battery in site-tools/tests/ covers it
'
export UPGRADE_LOOP_SCRIPTS="$PWD/scripts"
for f in $SELFTESTS; do
  if ! printf '%s\n' "$TRACKED" | grep -qxF -- "$f"; then
    FAIL "selftest listed in validate.sh is not tracked: $f"; continue
  fi
  case "$f" in
    *.py) if [ -z "$PY" ]; then SKIPPED "selftest $f: no working python on PATH"; continue; fi
          out=$(run_clean "$PY" "$f" --selftest 2>&1); rc=$? ;;
    *)    out=$(run_clean bash "$f" --selftest 2>&1); rc=$? ;;
  esac
  if [ "$rc" -eq 0 ]; then
    OK "selftest: $f ($(printf '%s\n' "$out" | grep -v '^[[:space:]]*$' | tail -1))"
  else
    FAIL "selftest: $f (exit $rc)"
    printf '%s\n' "$out" | tail -30 | sed 's/^/     /'
  fi
done
classified=$(printf '%s\n%s\n' "$SELFTESTS" "$SELFTESTS_EXCLUDED" | awk 'NF { print $1 }')
while IFS= read -r f; do
  [ -n "$f" ] || continue
  printf '%s\n' "$classified" | grep -qxF -- "$f" && continue
  note "UNCLASSIFIED selftest, not run by this gate (list it in SELFTESTS or SELFTESTS_EXCLUDED): $f"
  skipped=$((skipped + 1))
done < <(gate_files '\.(py|sh)$' | grep -vE '^(validate\.sh|tests/.*)$' | tr '\n' '\000' \
         | xargs -0 grep -lE -- '(add_argument|argv).*--selftest|--selftest.?\)' 2>/dev/null)

# 9. unresolved instruction references. A published .md is an instruction a stranger
#    reads; a private docket token (G# and digits) in one points at a record the reader
#    cannot open, so the instruction loses its reason. State the rationale instead.
#    Scripts may keep the tokens: README.md ("Provenance markers") explains them as
#    opaque citations whose rationale is written out beside each. README.md itself is
#    exempt because it documents the token form with an example.
#    One grep over every file (-H: a batch of one still prints its name): file:line:token.
while IFS= read -r hit; do
  [ -n "$hit" ] || continue
  f=${hit%%:*}; rest=${hit#*:}
  FAIL "unresolved instruction reference ${rest#*:} at $f:${rest%%:*} (a private docket token in a published .md)"
done < <(gate_files '\.md$' | grep -vx 'README.md' | tr '\n' '\000' | xargs -0 grep -HnoE -- 'G#[0-9]+' 2>/dev/null)

if [ "$skipped" -gt 0 ]; then
  printf '\n     %s check(s) SKIPPED, UNVERIFIED or UNCLASSIFIED above: this verdict does not cover them\n' "$skipped"
fi
if [ "$fail" -eq 0 ]; then printf '\nvalidate: PASS\n'; exit 0; else printf '\nvalidate: FAILED\n'; exit 1; fi
