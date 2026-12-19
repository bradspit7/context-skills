#!/usr/bin/env bash
# install.sh - seed this machine's Claude Code folders (and, opt-in, Codex and Antigravity)
# from this repo. See INSTALL.md for what goes where and how to undo it.
#
# Usage:
#   bash install.sh                      # dry run (the default): print every planned copy,
#                                        # backup and skip; write nothing
#   bash install.sh --apply              # write
#   bash install.sh --verify             # report drift between repo and live; exit 1 on drift
# Options (combine with any mode):
#   --with-global-rules   also install global/CLAUDE.md as ~/.claude/CLAUDE.md (replaces yours)
#   --with-codex          also install the Codex files (codex/README.md section 10)
#   --with-antigravity    also install antigravity/GEMINI.md as ~/.gemini/GEMINI.md
#   --wire-hooks          merge the hooks and statusLine of scripts/settings.example.json into
#                         ~/.claude/settings.json (backup first, your entries kept, no duplicates)
#
# Exit codes: 0 done (or no drift), 1 a step failed or --verify found drift, 2 bad arguments.
#
# How it works, and why:
#   - ONE-WAY. Files flow repo -> live only. A live file that differs from the repo is the
#     repo's to overwrite, but its bytes are kept first: a live-only edit nobody copied back
#     was once lost for good because the installer overwrote it with no copy kept.
#   - ADDITIVE. A live file the repo does not have is never deleted or reported.
#   - BACKUP BEFORE OVERWRITE. Every differing live file is copied to
#     ~/.claude/install-backups/<stamp>/<its path under $HOME> and the copy is compared with
#     `cmp` before the live file is touched. The backup path is derived once, into one variable
#     used for the copy and for any restore. A backup that cannot be written stops the run.
#   - RENAME, NEVER WRITE IN PLACE. bash reads a script by byte offset as it runs, so a `cp`
#     over a script another session is running makes that bash read on into the new bytes
#     (measured once: a running script died on a "syntax error" mid-word, and a probe ran the
#     new file's remaining commands). Each file is copied to a temp beside its target and
#     renamed over it. When the rename is refused (a process holds the file open) the target
#     keeps its old bytes, the file is reported LEFT and the run ends non-zero; it is never
#     retried as an in-place copy.
#   - LOUD SKIPS. Anything not installed (an opt-in not asked for, a folder this checkout
#     lacks, a held item, a hook whose script is missing) is named with its reason.
#   - DRY RUN BY DEFAULT, AND A TYPO NEVER WRITES. Only --apply writes. An unknown argument
#     exits 2 before anything runs: when a setup script falls through to its write path on an
#     unrecognised flag, a mistyped "--verfiy" silently performs a full install.
#   - PROPAGATION-HOLD. A file named PROPAGATION-HOLD at the repo root (or the file named by
#     INSTALL_HOLD_FILE) lists units that must NOT reach live, one per line:
#     `<key> [reason]`. Keys: a skill folder name, `codex-<name>` for a Codex skill, or one of
#     the reserved keys global-CLAUDE.md, global-AGENTS.md, agent-home-AGENTS.md,
#     global-GEMINI.md, codex-sanction-packet. A held unit is skipped loudly with its reason.
#     It exists because an installer is a one-way seed from whatever is checked out: measured
#     once, running it from a work-in-progress branch put an unreviewed helper and its routing
#     instructions into live. The hold keys on declared intent, not on the branch name. A hold
#     stops new writes; it does not roll live back.
#
# Runs under Windows git-bash and macOS/Linux bash (bash 3.2 or newer). Needs cmp; python for
# --wire-hooks and the site-tools manifest.

if [ -z "${BASH_VERSION:-}" ]; then
  echo "install.sh: run it with bash: bash install.sh [options]" >&2
  exit 2
fi
set -u
set -o pipefail

usage() {
  cat <<'USAGE'
usage: bash install.sh [--dry-run | --apply | --verify] [options]

modes (pick one; --dry-run is the default):
  --dry-run            print every planned copy, backup and skip; write nothing
  --apply              install: copy changed files, backing up every differing live file first
  --verify             compare repo and live; exit 1 on drift (a missing or differing file)

options:
  --with-global-rules  also install global/CLAUDE.md as ~/.claude/CLAUDE.md (REPLACES yours)
  --with-codex         also install the Codex files (see codex/README.md section 10)
  --with-antigravity   also install antigravity/GEMINI.md as ~/.gemini/GEMINI.md
  --wire-hooks         merge the hooks and statusLine of scripts/settings.example.json into
                       ~/.claude/settings.json (backup first, your entries kept, no duplicates)
  -h, --help           this text

An unknown argument exits 2 and runs nothing.
USAGE
}

# --- arguments: every one is checked before anything runs --------------------------------
MODE=""
WITH_GLOBAL=0
WITH_CODEX=0
WITH_ANTIGRAVITY=0
WIRE_HOOKS=0
WANT_HELP=0
for arg in "$@"; do
  case "$arg" in
    --dry-run|--apply|--verify)
      if [[ -n "$MODE" && "$MODE" != "${arg#--}" ]]; then
        echo "install.sh: --$MODE and $arg cannot be combined" >&2
        echo "" >&2
        usage >&2
        exit 2
      fi
      MODE="${arg#--}" ;;
    --with-global-rules) WITH_GLOBAL=1 ;;
    --with-codex) WITH_CODEX=1 ;;
    --with-antigravity) WITH_ANTIGRAVITY=1 ;;
    --wire-hooks) WIRE_HOOKS=1 ;;
    -h|--help) WANT_HELP=1 ;;
    *)
      echo "install.sh: unknown argument: $arg" >&2
      echo "" >&2
      usage >&2
      exit 2 ;;
  esac
done
if [[ "$WANT_HELP" -eq 1 ]]; then
  usage
  exit 0
fi
[[ -n "$MODE" ]] || MODE="dry-run"

# --- paths -------------------------------------------------------------------------------
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)" || { echo "install.sh: cannot resolve the repo folder" >&2; exit 1; }
if [[ -z "${HOME:-}" || ! -d "$HOME" ]]; then
  echo "install.sh: HOME is not set to an existing folder" >&2
  exit 1
fi
HOME_DIR="$(cd "$HOME" && pwd)" || { echo "install.sh: cannot enter HOME ($HOME)" >&2; exit 1; }
if [[ ! -d "$REPO/skills" ]]; then
  echo "install.sh: $REPO has no skills/ folder; run the install.sh of a full checkout of this repo" >&2
  exit 1
fi
if ! command -v cmp >/dev/null 2>&1; then
  echo "install.sh: cmp is required (diffutils) and was not found" >&2
  exit 1
fi

CLAUDE_HOME="$HOME_DIR/.claude"
CODEX_DIR="$HOME_DIR/.codex"
CODEX_AGENT_HOME="$HOME_DIR/.codex-openai"   # the separate home codex-ask.py runs Codex calls in
AGENTS_HOME="$HOME_DIR/.agents"              # Codex loads its skills from ~/.agents/skills
GEMINI_DIR="$HOME_DIR/.gemini"
BACKUP_ROOT="$CLAUDE_HOME/install-backups"
STAMP="$(date +%Y%m%d-%H%M%S)"
RUN_DIR=""        # this run's backup folder; claimed on the first write (--apply only)

HOLD_FILE_SET=0
if [[ -n "${INSTALL_HOLD_FILE:-}" ]]; then
  HOLD_FILE="$INSTALL_HOLD_FILE"
  HOLD_FILE_SET=1
else
  HOLD_FILE="$REPO/PROPAGATION-HOLD"
fi
HOLD_GLOBAL_KEYS=("global-CLAUDE.md" "global-AGENTS.md" "agent-home-AGENTS.md" "global-GEMINI.md" "codex-sanction-packet")

# --- output ------------------------------------------------------------------------------
if [[ -t 1 ]]; then
  C_RED=$'\e[31m'; C_YEL=$'\e[33m'; C_GRN=$'\e[32m'; C_OFF=$'\e[0m'
else
  C_RED=""; C_YEL=""; C_GRN=""; C_OFF=""
fi
line()  { printf '  %-8s %s\n' "$1" "$2"; }
head2() { printf '\n== %s\n' "$1"; }
warn()  { printf '  %s%-8s%s %s\n' "$C_YEL" "WARN" "$C_OFF" "$1"; }

N_FAIL=0
fail()  { printf '  %s%-8s%s %s\n' "$C_RED" "FAIL" "$C_OFF" "$1"; N_FAIL=$((N_FAIL + 1)); }

SKIPS=()
skip()  { printf '  %s%-8s%s %s\n' "$C_YEL" "SKIP" "$C_OFF" "$1"; SKIPS+=("$1"); }

TILDE=""
tildify() { # sets TILDE to $1 with the home folder shown as ~ (no subshell: this runs per file)
  case "$1" in
    "$HOME_DIR"/*) TILDE="~/${1#"$HOME_DIR"/}" ;;
    *) TILDE="$1" ;;
  esac
}

# --- counters and change labels ----------------------------------------------------------
N_NEW=0; N_REPLACED=0; N_SAME=0; N_DRIFT=0; N_HELD=0; N_LEFT=0
S_NEW=0; S_REPLACED=0; S_SAME=0; S_DRIFT=0
LEFT_FILES=()
SEEN_DST="|"
DST_SRCS=()
DST_RELS=()
EXAMPLES=()
CH_LIVE="|"; CH_RESTART="|"; CH_CODEX="|"; CH_AG="|"

section_begin() { head2 "$1"; S_NEW=0; S_REPLACED=0; S_SAME=0; S_DRIFT=0; }
section_end() {
  case "$MODE" in
    dry-run) printf '  %d to write (%d new, %d replaced), %d unchanged\n' $((S_NEW + S_REPLACED)) "$S_NEW" "$S_REPLACED" "$S_SAME" ;;
    apply)   printf '  %d written (%d new, %d replaced), %d unchanged\n' $((S_NEW + S_REPLACED)) "$S_NEW" "$S_REPLACED" "$S_SAME" ;;
    verify)  printf '  %d match, %d drift\n' "$S_SAME" "$S_DRIFT" ;;
  esac
}

# rc 0 when a RUNNING Claude Code session picks up a change to this label on its own. Only
# measured classes are live: hook and tool scripts start as a new process per call; skills
# reach a running session on their own; a new agent type is listed within about 10 minutes;
# the settings.json "hooks" key is re-read. The global CLAUDE.md is loaded once at session
# start; commands, rules, named workflows and every other settings.json key are unmeasured,
# so they stay RESTART on purpose. Codex and Antigravity changes always ask for a restart.
live_on_change() {
  case "$1" in
    "skill "*|"script "*|"agent "*|"recall "*|"site-tools"|"recipe"|"settings.json hooks") return 0 ;;
  esac
  return 1
}

# Each list is "|a|b|"; a label is added once. No subshells: this runs once per file.
note_changed() { # $1 = claude|codex|antigravity, $2 = label
  local l="$2"
  case "$1" in
    codex) case "$CH_CODEX" in *"|$l|"*) ;; *) CH_CODEX="$CH_CODEX$l|" ;; esac ;;
    antigravity) case "$CH_AG" in *"|$l|"*) ;; *) CH_AG="$CH_AG$l|" ;; esac ;;
    *)
      if live_on_change "$l"; then
        case "$CH_LIVE" in *"|$l|"*) ;; *) CH_LIVE="$CH_LIVE$l|" ;; esac
      else
        case "$CH_RESTART" in *"|$l|"*) ;; *) CH_RESTART="$CH_RESTART$l|" ;; esac
      fi ;;
  esac
}

pretty_list() { local s="${1#|}"; s="${s%|}"; printf '%s' "${s//|/, }"; }

# --- python (for --wire-hooks and the site-tools manifest) -------------------------------
# The first interpreter that RUNS, tested by running it: python, then python3, then py -3.
# On Windows python3 is never probed: there it is usually a Microsoft Store alias stub that
# opens the Store (or errors) instead of running anything.
PY=()
try_py() { command -v "$1" >/dev/null 2>&1 && "$@" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 8) else 1)' >/dev/null 2>&1; }
IS_WINDOWS=0
case "$(uname -s 2>/dev/null)" in MINGW*|MSYS*|CYGWIN*) IS_WINDOWS=1 ;; esac
if try_py python; then PY=(python)
elif [[ "$IS_WINDOWS" -eq 0 ]] && try_py python3; then PY=(python3)
elif try_py py -3; then PY=(py -3)
fi

# --- the propagation hold ----------------------------------------------------------------
# Emits "<key>\t<reason>" per entry. The [[:space:]] classes are load-bearing: a checkout on
# Windows can carry a stray CR, and a key that silently stops matching because of one
# invisible byte would fail OPEN past the hold, the one direction it must never fail.
hold_entries() {
  local ln name reason
  [[ -f "$HOLD_FILE" ]] || return 0
  while IFS= read -r ln || [[ -n "$ln" ]]; do
    ln="${ln#"${ln%%[![:space:]]*}"}"
    [[ -z "$ln" || "${ln:0:1}" == "#" ]] && continue
    name="${ln%%[[:space:]]*}"
    reason="${ln#"$name"}"
    reason="${reason#"${reason%%[![:space:]]*}"}"
    reason="${reason%"${reason##*[![:space:]]}"}"
    printf '%s\t%s\n' "$name" "${reason:-no reason declared}"
  done < "$HOLD_FILE"
}

held_reason() { # prints the reason and returns 0 when key $1 is held
  local want="$1" name reason
  while IFS=$'\t' read -r name reason; do
    if [[ "$name" == "$want" ]]; then printf '%s' "$reason"; return 0; fi
  done < <(hold_entries)
  return 1
}

HELD_LIST="|"
report_held() { # $1 = what is held, $2 = reason, $3 = live path that may already exist (optional)
  N_HELD=$((N_HELD + 1))
  HELD_LIST="$HELD_LIST$1|"
  line "HELD" "$1 -- not installed and not compared"
  printf '           reason: %s\n' "$2"
  tildify "$HOLD_FILE"
  printf '           declared in %s; remove the entry to resume.\n' "$TILDE"
  if [[ -n "${3:-}" && -e "$3" ]]; then
    printf '           The live copy exists and may hold content installed before this hold: a hold stops new writes, it does not roll live back.\n'
  fi
}

is_reserved_key() { local k; for k in "${HOLD_GLOBAL_KEYS[@]}"; do [[ "$1" == "$k" ]] && return 0; done; return 1; }

# A hold key must name ONE thing: a hold on a key shared by two units would freeze both,
# wider than declared, and nothing could tell which was meant. So an ambiguous naming fails
# the run whether or not a hold names it yet. A key naming nothing protects nothing and can
# never be cleared by acting on it, so it is reported.
check_holds() {
  local d n name reason
  for d in "$REPO"/codex/skills/*/; do
    [[ -d "$d" ]] || continue
    n="${d%/}"; n="${n##*/}"
    if [[ -d "$REPO/skills/codex-$n" ]]; then
      fail "hold key 'codex-$n' names both skills/codex-$n/ and codex/skills/$n/, so a hold on it would freeze both. Rename one of them."
    fi
    if is_reserved_key "codex-$n"; then
      fail "hold key 'codex-$n' is both a reserved key and the key of codex/skills/$n/. Rename the Codex skill."
    fi
  done
  for d in "$REPO"/skills/*/; do
    [[ -d "$d" ]] || continue
    n="${d%/}"; n="${n##*/}"
    if is_reserved_key "$n"; then
      fail "hold key '$n' is both a reserved key and the skill skills/$n/. Rename the skill."
    fi
  done
  [[ -f "$HOLD_FILE" ]] || return 0
  while IFS=$'\t' read -r name reason; do
    [[ -d "$REPO/skills/$name" ]] && continue
    [[ "$name" == codex-* && -d "$REPO/codex/skills/${name#codex-}" ]] && continue
    is_reserved_key "$name" && continue
    warn "the hold file names '$name', which is not a skill under skills/, a Codex skill (codex-<name>) or a reserved key (${HOLD_GLOBAL_KEYS[*]}): a stale entry? It holds nothing."
  done < <(hold_entries)
}

# --- files -------------------------------------------------------------------------------
# Every file of folder $1, relative and sorted, without bytecode caches or other litter.
tree_files() {
  (cd "$1" && find . \( -name __pycache__ -o -name node_modules -o -name .git \) -prune \
      -o -type f ! -name '*.pyc' ! -name '*.pyo' ! -name '.DS_Store' -print) \
    | sed 's|^\./||' | LC_ALL=C sort
}

ensure_run_dir() { # claim this run's backup folder: mkdir (never -p) is the claim, so a
  [[ -z "$RUN_DIR" ]] || return 0  # second run in the same second never writes into it
  local cand n=1 sha
  mkdir -p "$BACKUP_ROOT" 2>/dev/null || return 1
  cand="$BACKUP_ROOT/$STAMP"
  until mkdir "$cand" 2>/dev/null; do
    [[ "$n" -le 99 ]] || return 1
    cand="$BACKUP_ROOT/$STAMP.$n"
    n=$((n + 1))
  done
  RUN_DIR="$cand"
  sha="$(git -C "$REPO" rev-parse --short HEAD 2>/dev/null)" || sha=""
  {
    printf '# install.sh --apply, %s, from %s (commit %s)\n' "$STAMP" "$REPO" "${sha:-unknown}"
    printf '# One line per file written: new|replaced <TAB> live file <TAB> backup of the previous copy\n'
    printf '# Undo: copy each backup back over its live file; delete each "new" file.\n'
  } > "$RUN_DIR/install-log.txt" 2>/dev/null || return 1
  return 0
}

abort_run() {
  printf '\n%sSTOPPED%s %s\n' "$C_RED" "$C_OFF" "$1" >&2
  if [[ -n "$RUN_DIR" ]]; then
    tildify "$RUN_DIR"
    printf 'What this run had already written is listed in %s/install-log.txt, with the backups beside it.\n' "$TILDE" >&2
  else
    printf 'This run wrote nothing.\n' >&2
  fi
  exit 1
}

log_write() { # $1 = new|replaced, $2 = live file, $3 = backup (may be empty)
  printf '%s\t%s\t%s\n' "$1" "$2" "$3" >> "$RUN_DIR/install-log.txt" 2>/dev/null \
    || abort_run "could not append to $RUN_DIR/install-log.txt, so this run's undo record would be incomplete."
}

# Copy live file $1 to backup path $2 (derived once by the caller) and prove the copy is
# byte-identical. Returns non-zero on any failure; the caller then touches nothing.
backup_live_file() {
  local live="$1" bk="$2"
  [[ ! -e "$bk" ]] || return 1          # never write into an existing backup
  mkdir -p "${bk%/*}" 2>/dev/null || return 1
  cp -p "$live" "$bk" 2>/dev/null || return 1
  cmp -s "$live" "$bk" || return 1
  return 0
}

# THE one way a live file is written: identical files are never handed to it; the source is
# copied to a temp BESIDE the target (same folder, so the rename never crosses a volume) and
# renamed over it. rc 0 written, 1 error (nothing written), 3 LEFT (rename refused; target
# keeps its old bytes). Never retried as an in-place copy.
install_live_file() {
  local src="$1" dst="$2" dir tmp
  dir="${dst%/*}"
  mkdir -p "$dir" 2>/dev/null || return 1
  tmp="$dir/.${dst##*/}.install-new.$$"
  if ! cp "$src" "$tmp" 2>/dev/null; then
    rm -f "$tmp" 2>/dev/null
    return 1
  fi
  if mv -f "$tmp" "$dst" 2>/dev/null; then
    return 0
  fi
  rm -f "$tmp" 2>/dev/null
  return 3
}

# Claim destination $2 for source $1. A second source for the same live file is refused
# unless its bytes are identical to the first: two different sources would overwrite each
# other on every run.
claim_dst() {
  local src="$1" dst="$2" i
  case "$SEEN_DST" in
    *"|$dst|"*)
      for i in "${!DST_RELS[@]}"; do
        if [[ "${DST_RELS[$i]}" == "${dst#"$HOME_DIR"/}" ]]; then
          if cmp -s "${DST_SRCS[$i]}" "$src"; then
            return 1
          fi
          tildify "$dst"
          fail "two different sources in this repo map to $TILDE: ${DST_SRCS[$i]#"$REPO"/} and ${src#"$REPO"/}. The second is NOT installed; keep one source."
          return 1
        fi
      done
      return 1 ;;
  esac
  SEEN_DST="$SEEN_DST$dst|"
  DST_SRCS+=("$src")
  DST_RELS+=("${dst#"$HOME_DIR"/}")
  return 0
}

# place SRC DST HARNESS LABEL: plan, write or verify one file, by MODE.
place() {
  local src="$1" dst="$2" harness="$3" label="$4" bk rc
  case "$dst" in "$HOME_DIR"/*) ;; *) fail "refusing a destination outside the home folder: $dst"; return 0 ;; esac
  claim_dst "$src" "$dst" || return 0
  tildify "$dst"
  local shown="$TILDE"
  if [[ -L "$dst" ]]; then
    if [[ "$MODE" == verify ]]; then
      if cmp -s "$src" "$dst" 2>/dev/null; then N_SAME=$((N_SAME + 1)); S_SAME=$((S_SAME + 1))
      else line "DRIFT" "differs  $shown (a symlink)"; N_DRIFT=$((N_DRIFT + 1)); S_DRIFT=$((S_DRIFT + 1)); fi
    elif cmp -s "$src" "$dst" 2>/dev/null; then
      N_SAME=$((N_SAME + 1)); S_SAME=$((S_SAME + 1))
    else
      skip "$shown is a symlink: not replaced (that would cut the link). Update its target yourself."
    fi
    return 0
  fi
  if [[ -e "$dst" && ! -f "$dst" ]]; then
    fail "$shown exists and is not a file: not touched"
    return 0
  fi
  if [[ -f "$dst" ]] && cmp -s "$src" "$dst"; then
    N_SAME=$((N_SAME + 1)); S_SAME=$((S_SAME + 1))
    return 0
  fi
  case "$MODE" in
    verify)
      if [[ -f "$dst" ]]; then line "DRIFT" "differs  $shown"; else line "DRIFT" "missing  $shown"; fi
      N_DRIFT=$((N_DRIFT + 1)); S_DRIFT=$((S_DRIFT + 1))
      return 0 ;;
    dry-run)
      if [[ -f "$dst" ]]; then
        line "REPLACE" "$shown"
        tildify "$BACKUP_ROOT/$STAMP/${dst#"$HOME_DIR"/}"
        line "BACKUP" "$shown -> $TILDE"
        N_REPLACED=$((N_REPLACED + 1)); S_REPLACED=$((S_REPLACED + 1))
      else
        line "NEW" "$shown"
        N_NEW=$((N_NEW + 1)); S_NEW=$((S_NEW + 1))
      fi
      note_changed "$harness" "$label"
      return 0 ;;
  esac
  # --apply
  ensure_run_dir || abort_run "could not create a backup folder under $BACKUP_ROOT; nothing more is written."
  bk=""
  if [[ -f "$dst" ]]; then
    bk="$RUN_DIR/${dst#"$HOME_DIR"/}"
    if ! backup_live_file "$dst" "$bk"; then
      abort_run "could not make a byte-identical backup of $shown at $bk, so it was NOT overwritten."
    fi
  fi
  rc=0
  install_live_file "$src" "$dst" || rc=$?
  case "$rc" in
    0)
      if ! cmp -s "$src" "$dst"; then
        if [[ -n "$bk" ]]; then install_live_file "$bk" "$dst" >/dev/null 2>&1; fi
        abort_run "$shown does not match its source after the write; its previous bytes were put back from $bk."
      fi
      if [[ -n "$bk" ]]; then
        tildify "$bk"
        line "replaced" "$shown (previous copy: $TILDE)"
        log_write replaced "$dst" "$bk"
        N_REPLACED=$((N_REPLACED + 1)); S_REPLACED=$((S_REPLACED + 1))
      else
        line "wrote" "$shown"
        log_write new "$dst" ""
        N_NEW=$((N_NEW + 1)); S_NEW=$((S_NEW + 1))
      fi
      note_changed "$harness" "$label" ;;
    3)
      LEFT_FILES+=("$shown")
      N_LEFT=$((N_LEFT + 1))
      line "LEFT" "$shown is in use by another process: NOT replaced (the rename was refused; it keeps its old bytes). Re-run once that process is done." ;;
    *)
      fail "could not write $shown (a temp copy beside it could not be made); it keeps its old bytes" ;;
  esac
  return 0
}

# Install every file of folder $1 under $2.
place_tree() { # $1 = source folder, $2 = destination folder, $3 = harness, $4 = label
  local files rel
  if ! files="$(tree_files "$1")"; then
    fail "could not list ${1#"$REPO"/}: not installed"
    return 0
  fi
  while IFS= read -r rel; do
    [[ -n "$rel" ]] || continue
    place "$1/$rel" "$2/$rel" "$3" "$4"
  done <<< "$files"
}

# One held-or-placed file whose hold key is $5 (a global rulebook, a second destination).
place_held() { # $1 src, $2 dst, $3 harness, $4 label, $5.. hold keys (any one holds it)
  local src="$1" dst="$2" harness="$3" label="$4" key reason
  shift 4
  tildify "$dst"
  local shown="$TILDE"
  if [[ ! -f "$src" ]]; then
    skip "$shown: its source ${src#"$REPO"/} is not in this checkout"
    return 0
  fi
  for key in "$@"; do
    if reason="$(held_reason "$key")"; then
      report_held "$shown (hold key $key)" "$reason" "$dst"
      return 0
    fi
  done
  place "$src" "$dst" "$harness" "$label"
}

# --- the install map ---------------------------------------------------------------------
do_skills() {
  section_begin "skills -> ~/.claude/skills/"
  local d name reason n=0
  for d in "$REPO"/skills/*/; do
    [[ -d "$d" ]] || continue
    n=$((n + 1))
    name="${d%/}"; name="${name##*/}"
    if reason="$(held_reason "$name")"; then
      report_held "skill $name" "$reason" "$CLAUDE_HOME/skills/$name"
      continue
    fi
    place_tree "${d%/}" "$CLAUDE_HOME/skills/$name" claude "skill $name"
  done
  # An unmatched glob runs zero iterations: a run with no skills is a broken checkout, never
  # a clean install.
  [[ "$n" -gt 0 ]] || fail "no skill folders under $REPO/skills/ -- is this a full checkout?"
  section_end
}

do_scripts() {
  section_begin "scripts -> ~/.claude/ (flat)"
  local f base docs=""
  for f in "$REPO"/scripts/*; do
    [[ -f "$f" ]] || continue
    base="${f##*/}"
    case "$base" in
      *.pyc|*.pyo) continue ;;
      *.md) docs="$docs scripts/$base"; continue ;;
    esac
    # An example file installs under its OWN name (x.example.json stays x.example.json), so it
    # can never land on a real config; configuring the real one is the user's step.
    case "$base" in *.example.*) EXAMPLES+=("$base") ;; esac
    place "$f" "$CLAUDE_HOME/$base" claude "script $base"
  done
  # compare-choices.py runs from beside site-tools/ as well as from its skill.
  place_held "$REPO/skills/design-variants/scripts/compare-choices.py" "$CLAUDE_HOME/compare-choices.py" \
    claude "script compare-choices.py" design-variants
  [[ -z "$docs" ]] || line "note" "documentation stays in the repo, not installed:$docs"
  section_end
}

do_site_tools() {
  section_begin "site-tools -> ~/.claude/site-tools/"
  local st="$REPO/site-tools" files rel before_left="$N_LEFT" changed_before="$N_NEW/$N_REPLACED"
  if [[ ! -d "$st" ]]; then
    skip "site-tools/ is not in this checkout: the shared website tools are not installed"
    section_end
    return 0
  fi
  if ! files="$(tree_files "$st")"; then
    fail "could not list site-tools/: not installed"
    section_end
    return 0
  fi
  while IFS= read -r rel; do
    [[ -n "$rel" ]] || continue
    case "$rel" in tests/*) continue ;; esac   # the tools' own tests stay in the repo
    place "$st/$rel" "$CLAUDE_HOME/site-tools/$rel" claude "site-tools"
  done <<< "$files"
  section_end
  site_tools_manifest "$before_left" "$changed_before"
}

# Record the install in manifest.json, which a website session's briefing compares with the
# repo to tell when the install falls behind. Written when a site-tools file changed, when it
# is absent, or when it names another commit than this checkout's. With a site-tools file
# LEFT at its old bytes the manifest would claim a current install, so it is not written.
site_tools_manifest() { # $1 = N_LEFT before the section, $2 = new/replaced counts before it
  local tool="$CLAUDE_HOME/site-tools/sitetools.py" man="$CLAUDE_HOME/site-tools/manifest.json"
  local repo_head="" have="" why=""
  [[ -f "$REPO/site-tools/sitetools.py" ]] || return 0
  [[ "$MODE" != verify ]] || return 0
  repo_head="$(git -C "$REPO" rev-parse HEAD 2>/dev/null)" || repo_head=""
  if [[ "$N_NEW/$N_REPLACED" != "$2" ]]; then why="site-tools changed"
  elif [[ ! -f "$man" ]]; then why="no manifest yet"
  elif [[ "${#PY[@]}" -gt 0 ]]; then
    have="$("${PY[@]}" -I -B -c 'import json,sys; print(json.load(open(sys.argv[1], encoding="utf-8")).get("commit", ""))' "$man" 2>/dev/null)" || have="?"
    [[ "$have" == "$repo_head" ]] || why="the manifest names another commit"
  fi
  [[ -n "$why" ]] || return 0
  if [[ "$MODE" == dry-run ]]; then
    line "MANIFEST" "~/.claude/site-tools/manifest.json would be written ($why)"
    return 0
  fi
  if [[ "$N_LEFT" -ne "$1" ]]; then
    warn "site-tools manifest NOT written: a site-tools file was LEFT, so this install is not current (the next run writes it)"
    return 0
  fi
  if [[ "${#PY[@]}" -eq 0 ]]; then
    fail "site-tools manifest not written: no working python found"
    return 0
  fi
  if "${PY[@]}" "$tool" write-manifest --source "$REPO" --into "$CLAUDE_HOME/site-tools" >/dev/null; then
    line "wrote" "~/.claude/site-tools/manifest.json ($why)"
  else
    fail "site-tools manifest could not be written (python ~/.claude/site-tools/sitetools.py write-manifest)"
  fi
}

do_commands() {
  section_begin "commands -> ~/.claude/commands/"
  local f base n=0
  for f in "$REPO"/commands/*.md "$REPO"/project-scans/commands/*.md "$REPO"/recall-layer/commands/*.md; do
    [[ -f "$f" ]] || continue
    base="${f##*/}"
    [[ "$base" != README.md ]] || continue
    n=$((n + 1))
    place "$f" "$CLAUDE_HOME/commands/$base" claude "command /${base%.md}"
  done
  [[ "$n" -gt 0 ]] || skip "no commands/*.md in this checkout"
  section_end
}

do_flat_md() { # $1 = repo folder, $2 = live folder, $3 = label prefix, $4 = section title
  section_begin "$4"
  local f base n=0
  for f in "$REPO/$1"/*.md; do
    [[ -f "$f" ]] || continue
    base="${f##*/}"
    [[ "$base" != README.md ]] || continue   # the folder's own README is not an agent or a rule
    n=$((n + 1))
    place "$f" "$2/$base" claude "$3 ${base%.md}"
  done
  [[ "$n" -gt 0 ]] || skip "no $1/*.md in this checkout"
  section_end
}

# Layout from recall-layer/README.md: the hooks in ~/.claude/hooks/ (where the wiring
# invokes them), the indexers and the rebuild wrapper in ~/.claude/memory-sync/ (beside the
# databases, where /recall and /memory-search invoke them).
do_recall() {
  section_begin "recall-layer -> ~/.claude/hooks/ and ~/.claude/memory-sync/"
  local f n=0
  for f in "$REPO"/recall-layer/hooks/*; do
    [[ -f "$f" ]] || continue
    n=$((n + 1))
    place "$f" "$CLAUDE_HOME/hooks/${f##*/}" claude "recall ${f##*/}"
  done
  for f in "$REPO"/recall-layer/tools/*; do
    [[ -f "$f" ]] || continue
    n=$((n + 1))
    place "$f" "$CLAUDE_HOME/memory-sync/${f##*/}" claude "recall ${f##*/}"
  done
  [[ "$n" -gt 0 ]] || skip "recall-layer/ hooks and tools are not in this checkout"
  section_end
}

# workflows/: the recipes (markdown, their *.workflow.js runnables, tests and support folders)
# go to the catalog's Workflow-recipes/ folder, where the recipes' own paths expect them. A
# top-level .js that is not a recipe runnable or a test and declares `export const meta` is a
# named workflow for the Workflow tool, and goes to ~/.claude/workflows/.
do_workflows() {
  section_begin "workflows -> ~/.claude/catalog/Workflow-recipes/ and ~/.claude/workflows/"
  local wf="$REPO/workflows" files rel
  if [[ ! -d "$wf" ]]; then
    skip "workflows/ is not in this checkout: the workflow recipes and named workflows are not installed"
    section_end
    return 0
  fi
  if ! files="$(tree_files "$wf")"; then
    fail "could not list workflows/: not installed"
    section_end
    return 0
  fi
  while IFS= read -r rel; do
    [[ -n "$rel" ]] || continue
    case "$rel" in
      README.md) continue ;;   # this repo's index of the recipes, not a catalog entry
      */*|*.workflow.js|*.test.js) ;;
      *.js)
        if grep -q '^export const meta' "$wf/$rel"; then
          place "$wf/$rel" "$CLAUDE_HOME/workflows/$rel" claude "workflow ${rel%.js}"
          continue
        fi ;;
    esac
    place "$wf/$rel" "$CLAUDE_HOME/catalog/Workflow-recipes/$rel" claude "recipe"
  done <<< "$files"
  section_end
}

do_global_rules() {
  section_begin "global rulebook -> ~/.claude/CLAUDE.md (opt-in)"
  if [[ "$WITH_GLOBAL" -ne 1 ]]; then
    skip "~/.claude/CLAUDE.md (opt-in: add --with-global-rules; it REPLACES your own global rulebook, after a backup)"
  else
    place_held "$REPO/global/CLAUDE.md" "$CLAUDE_HOME/CLAUDE.md" claude "~/.claude/CLAUDE.md" global-CLAUDE.md
  fi
  section_end
}

do_codex() {
  section_begin "Codex -> ~/.codex/, ~/.codex-openai/, ~/.agents/skills/ (opt-in)"
  local f d name reason
  if [[ "$WITH_CODEX" -ne 1 ]]; then
    skip "Codex files (opt-in: add --with-codex; see codex/README.md section 10)"
    section_end
    return 0
  fi
  if [[ ! -d "$REPO/codex" ]]; then
    skip "codex/ is not in this checkout: nothing to install for Codex"
    section_end
    return 0
  fi
  [[ -d "$CODEX_DIR" ]] || line "note" "~/.codex does not exist yet (is the Codex CLI installed here?); the files are installed anyway"
  place_held "$REPO/codex/global-AGENTS.md" "$CODEX_DIR/AGENTS.md" codex "~/.codex/AGENTS.md" global-AGENTS.md
  place_held "$REPO/codex/agent-home-AGENTS.md" "$CODEX_AGENT_HOME/AGENTS.md" codex "~/.codex-openai/AGENTS.md" agent-home-AGENTS.md
  # Only the managed file names are touched; other agent files in ~/.codex/agents/ stay.
  for f in "$REPO"/codex/agents/*.toml; do
    [[ -f "$f" ]] || continue
    place "$f" "$CODEX_DIR/agents/${f##*/}" codex "Codex agent ${f##*/}"
  done
  # Each Codex skill is its own adaptation, never a text-transformed Claude copy. Its hold key
  # is codex-<name>, distinct from the bare name, so holding the Claude skill <name> never
  # freezes the Codex copy, and the reverse.
  for d in "$REPO"/codex/skills/*/; do
    [[ -d "$d" ]] || continue
    name="${d%/}"; name="${name##*/}"
    if reason="$(held_reason "codex-$name")"; then
      report_held "Codex skill $name (hold key codex-$name)" "$reason" "$AGENTS_HOME/skills/$name"
      continue
    fi
    place_tree "${d%/}" "$AGENTS_HOME/skills/$name" codex "Codex skill $name"
  done
  # One source, two destinations: the Codex update-context skill runs the SAME sanction-packet
  # helper the Claude skill ships, so it is seeded from that one source rather than kept as a
  # second committed copy that nothing compares. It is held by its own key, by the Codex
  # skill's key, and by the hold on the Claude skill that owns the source: a hold that stops
  # one writer of a file while another stays open has closed nothing.
  if [[ -d "$REPO/codex/skills/update-context" ]]; then
    place_held "$REPO/skills/update-context/scripts/sanction-packet.py" \
      "$AGENTS_HOME/skills/update-context/scripts/sanction-packet.py" codex "Codex skill update-context" \
      codex-sanction-packet codex-update-context update-context
  fi
  if [[ -f "$REPO/codex/codex-triggers.example.json" ]]; then
    EXAMPLES+=("codex-triggers.example.json")
    place "$REPO/codex/codex-triggers.example.json" "$CLAUDE_HOME/codex-triggers.example.json" claude "script codex-triggers.example.json"
  fi
  line "note" "not installed (they run from the repo): codex/skill_sources.py, codex/skill_parity.py, codex/wrap_verify.py, codex/guards/ (see codex/guards/README.md)"
  section_end
}

do_antigravity() {
  section_begin "Antigravity -> ~/.gemini/GEMINI.md (opt-in)"
  if [[ "$WITH_ANTIGRAVITY" -ne 1 ]]; then
    skip "~/.gemini/GEMINI.md (opt-in: add --with-antigravity; it replaces your Antigravity global rules, after a backup)"
  else
    place_held "$REPO/antigravity/GEMINI.md" "$GEMINI_DIR/GEMINI.md" antigravity "~/.gemini/GEMINI.md" global-GEMINI.md
  fi
  section_end
}

# --- settings.json hook wiring (--wire-hooks) ---------------------------------------------
# Merges the "hooks" and "statusLine" of scripts/settings.example.json into
# ~/.claude/settings.json with a small python step, never by text editing:
#   - every existing entry is kept, and a hook is never added twice: a hook counts as present
#     when the same event already runs the same script (matched as a path component, never a
#     substring) under the same matcher. Under ANOTHER matcher yours is kept and the example's
#     is not added, because both would run and the guard would fire twice.
#   - a hook whose script is not installed is NOT wired: a hook command whose script is
#     missing fails on every call, and for PreToolUse python's exit 2 ("can't open file")
#     is a blocking error, so one such entry would block every matching tool call.
#   - an existing statusLine is kept; one is added only when there is none.
#   - "python" in a command becomes the interpreter this installer found, when that is not
#     "python" (e.g. python3 on a Mac).
#   - a settings.json that is not valid JSON, or whose hooks are not the expected shape, is
#     refused and left untouched.
# Exit codes: 0 nothing to add, 3 hooks to add, 4 statusLine (and maybe hooks) to add,
# 2 refused. In apply mode the merged file is written to $5, never to settings.json itself;
# the shell then backs settings.json up and renames the merged file over it.
wire_hooks() {
  head2 "hooks -> ~/.claude/settings.json"
  local example="$REPO/scripts/settings.example.json" settings="$CLAUDE_HOME/settings.json"
  local pymode out_tmp="none" rc=0 bk
  if [[ ! -f "$example" ]]; then
    skip "scripts/settings.example.json is not in this checkout: no hooks to wire"
    return 0
  fi
  if [[ "$WIRE_HOOKS" -ne 1 ]]; then
    if [[ "$MODE" == verify ]]; then
      line "note" "hook wiring not checked (add --wire-hooks to check it)"
    else
      skip "~/.claude/settings.json hooks and statusLine (opt-in: add --wire-hooks; backup first, your entries kept, no duplicates)"
      printf '           to wire them, run:  bash "%s/install.sh" --apply --wire-hooks\n' "$REPO"
    fi
    return 0
  fi
  if [[ "${#PY[@]}" -eq 0 ]]; then
    fail "--wire-hooks needs python (tried python, python3, py -3) and none runs: settings.json not changed"
    return 0
  fi
  if [[ -L "$settings" ]]; then
    skip "~/.claude/settings.json is a symlink: not rewritten (that would cut the link). Merge the hooks into its target by hand."
    return 0
  fi
  case "$MODE" in
    dry-run) pymode=plan ;;
    verify) pymode=verify ;;
    apply)
      pymode=apply
      mkdir -p "$CLAUDE_HOME" 2>/dev/null || { fail "cannot create $CLAUDE_HOME"; return 0; }
      out_tmp="$CLAUDE_HOME/.settings.json.install-merge.$$" ;;
  esac
  "${PY[@]}" -I -B - "$pymode" "$HOME_DIR" "$example" "$settings" "$out_tmp" "${PY[*]}" \
    ${DST_RELS[@]+"${DST_RELS[@]}"} <<'PYEOF' || rc=$?
import json, os, re, sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

MODE, HOME, EXAMPLE, SETTINGS, OUT, PYCMD = sys.argv[1:7]
PLANNED = set(sys.argv[7:])
HOME_REF = re.compile(r"(?:\$HOME|\$\{HOME\}|~)/([^\"'\s]+)")
VERB = {"plan": "WIRE", "apply": "wired", "verify": "DRIFT"}[MODE]


def say(tag, text):
    print("  %-8s %s" % (tag, text))


def refuse(msg):
    say("FAIL", "settings.json: %s -- nothing was changed" % msg)
    sys.exit(2)


def ident(h):
    """(script file name or None, command, script path under the home folder or None)"""
    cmd = h.get("command", "") if isinstance(h, dict) else ""
    cmd = cmd if isinstance(cmd, str) else ""
    m = HOME_REF.search(cmd)
    rel = m.group(1) if m else None
    return (rel.rsplit("/", 1)[-1] if rel else None), cmd, rel


def same_hook(existing_cmd, name, example_cmd):
    existing_cmd = existing_cmd if isinstance(existing_cmd, str) else ""
    if name:
        # the script's file name as a path component, never any substring
        pat = r"(?:^|[\s\"'/\\])" + re.escape(name) + r"(?:[\"'\s]|$)"
        return re.search(pat, existing_cmd) is not None
    return existing_cmd.strip() == example_cmd.strip()


def localize(cmd):
    if PYCMD != "python" and cmd.startswith("python "):
        return PYCMD + cmd[len("python"):]
    return cmd


def installed(rel):
    return rel is None or rel in PLANNED or os.path.isfile(os.path.join(HOME, *rel.split("/")))


def main():
    try:
        with open(EXAMPLE, encoding="utf-8-sig") as fh:
            example = json.load(fh)
    except (OSError, ValueError) as exc:
        refuse("cannot read scripts/settings.example.json (%s)" % type(exc).__name__)
    ex_hooks = example.get("hooks") if isinstance(example, dict) else None
    if not isinstance(ex_hooks, dict):
        refuse("scripts/settings.example.json has no hooks object")

    settings = {}
    if os.path.exists(SETTINGS):
        try:
            with open(SETTINGS, encoding="utf-8-sig") as fh:
                text = fh.read()
        except OSError as exc:
            refuse("it cannot be read (%s)" % type(exc).__name__)
        if text.strip():
            try:
                settings = json.loads(text)
            except ValueError:
                refuse("it is not valid JSON; fix it by hand first")
        if not isinstance(settings, dict):
            refuse("its top level is not a JSON object")
    before = json.dumps(settings, sort_keys=True)
    hooks = settings.get("hooks")
    if hooks is not None and not isinstance(hooks, dict):
        refuse('its "hooks" value is not an object')

    n_add = n_have = n_kept = n_skip = 0
    statusline_added = False
    for event, ex_entries in ex_hooks.items():
        if not isinstance(ex_entries, list):
            continue
        current = (hooks or {}).get(event, [])
        if not isinstance(current, list):
            refuse('its hooks.%s value is not a list' % event)
        pairs = []
        for entry in current:
            if isinstance(entry, dict) and isinstance(entry.get("hooks"), list):
                for h in entry["hooks"]:
                    if isinstance(h, dict):
                        pairs.append((entry.get("matcher") or "", h.get("command", "")))
        ex_matchers = {}
        for entry in ex_entries:
            if isinstance(entry, dict) and isinstance(entry.get("hooks"), list):
                for h in entry["hooks"]:
                    if isinstance(h, dict):
                        name, cmd, _ = ident(h)
                        ex_matchers.setdefault(name or cmd, set()).add(entry.get("matcher") or "")
        for entry in ex_entries:
            if not isinstance(entry, dict) or not isinstance(entry.get("hooks"), list):
                continue
            matcher = entry.get("matcher") or ""
            where = event + (" [%s]" % matcher if matcher else "")
            new_hooks = []
            for h in entry["hooks"]:
                if not isinstance(h, dict):
                    continue
                name, cmd, rel = ident(h)
                shown = name or cmd
                if any(m == matcher and same_hook(c, name, cmd) for m, c in pairs):
                    n_have += 1
                    continue
                others = sorted({m for m, c in pairs
                                 if same_hook(c, name, cmd) and m not in ex_matchers.get(name or cmd, set())})
                if others:
                    n_kept += 1
                    say("KEPT", "%s: %s already runs under matcher %s; yours is kept and the example's "
                        "is not added (both would run)" % (where, shown, ", ".join(repr(o) for o in others)))
                    continue
                if not installed(rel):
                    n_skip += 1
                    say("SKIP", "%s: %s is not wired: ~/%s is not installed, and a hook whose script is "
                        "missing fails on every call (a PreToolUse one blocks the tool)" % (where, shown, rel))
                    continue
                nh = dict(h)
                nh["command"] = localize(cmd)
                new_hooks.append(nh)
                pairs.append((matcher, nh["command"]))
                n_add += 1
                say(VERB, "%s: %s" % (where, shown))
            if new_hooks:
                if hooks is None:
                    hooks = settings["hooks"] = {}
                added_entry = {k: v for k, v in entry.items() if k != "hooks"}
                added_entry["hooks"] = new_hooks
                hooks.setdefault(event, []).append(added_entry)

    ex_sl = example.get("statusLine")
    if isinstance(ex_sl, dict):
        name, cmd, rel = ident(ex_sl)
        current = settings.get("statusLine")
        if current is None:
            if installed(rel):
                nsl = dict(ex_sl)
                nsl["command"] = localize(cmd)
                settings["statusLine"] = nsl
                statusline_added = True
                n_add += 1
                say(VERB, "statusLine: %s" % (name or cmd))
            else:
                n_skip += 1
                say("SKIP", "statusLine is not set: ~/%s is not installed" % rel)
        elif isinstance(current, dict) and same_hook(current.get("command", ""), name, cmd):
            n_have += 1
        else:
            n_kept += 1
            say("KEPT", "statusLine: yours is kept (it differs from the example's)")

    say("", "settings.json: %d to add, %d already present, %d of yours kept, %d not wired"
        % (n_add, n_have, n_kept, n_skip))
    if json.dumps(settings, sort_keys=True) == before:
        return 0
    if MODE == "apply":
        with open(OUT, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(settings, fh, indent=2, ensure_ascii=False)
            fh.write("\n")
    return 4 if statusline_added else 3


sys.exit(main())
PYEOF
  case "$rc" in
    0)
      line "ok" "settings.json: nothing to add" ;;
    3|4)
      case "$MODE" in
        verify)
          N_DRIFT=$((N_DRIFT + 1))
          line "DRIFT" "settings.json lacks hooks from scripts/settings.example.json (listed above)" ;;
        dry-run)
          if [[ -f "$settings" ]]; then
            N_REPLACED=$((N_REPLACED + 1))
            line "REPLACE" "~/.claude/settings.json (merged)"
            tildify "$BACKUP_ROOT/$STAMP/.claude/settings.json"
            line "BACKUP" "~/.claude/settings.json -> $TILDE"
          else
            N_NEW=$((N_NEW + 1))
            line "NEW" "~/.claude/settings.json"
          fi
          note_changed claude "settings.json hooks"
          [[ "$rc" -ne 4 ]] || note_changed claude "settings.json statusLine" ;;
        apply)
          merge_into_settings "$settings" "$out_tmp" "$rc" ;;
      esac ;;
    2)
      N_FAIL=$((N_FAIL + 1)) ;;
    *)
      fail "the settings.json merge step failed (python exit $rc): settings.json not changed" ;;
  esac
  [[ "$out_tmp" == none ]] || rm -f "$out_tmp" 2>/dev/null
  return 0
}

merge_into_settings() { # $1 = settings.json, $2 = merged temp beside it, $3 = python rc
  local settings="$1" merged="$2" bk=""
  ensure_run_dir || { rm -f "$merged"; abort_run "could not create a backup folder under $BACKUP_ROOT; settings.json not changed."; }
  if [[ -f "$settings" ]]; then
    bk="$RUN_DIR/.claude/settings.json"
    if ! backup_live_file "$settings" "$bk"; then
      rm -f "$merged"
      abort_run "could not make a byte-identical backup of ~/.claude/settings.json at $bk, so it was NOT changed."
    fi
  fi
  if ! mv -f "$merged" "$settings" 2>/dev/null; then
    rm -f "$merged" 2>/dev/null
    LEFT_FILES+=("~/.claude/settings.json")
    N_LEFT=$((N_LEFT + 1))
    line "LEFT" "~/.claude/settings.json is in use: NOT changed (the rename was refused). Re-run later."
    return 0
  fi
  if ! "${PY[@]}" -I -B -c 'import json,sys; json.load(open(sys.argv[1], encoding="utf-8"))' "$settings" >/dev/null 2>&1; then
    if [[ -n "$bk" ]]; then install_live_file "$bk" "$settings" >/dev/null 2>&1; fi
    abort_run "the merged ~/.claude/settings.json did not parse; the previous file was put back from $bk."
  fi
  if [[ -n "$bk" ]]; then
    tildify "$bk"
    line "replaced" "~/.claude/settings.json (previous copy: $TILDE)"
    log_write replaced "$settings" "$bk"
    N_REPLACED=$((N_REPLACED + 1))
  else
    line "wrote" "~/.claude/settings.json"
    log_write new "$settings" ""
    N_NEW=$((N_NEW + 1))
  fi
  note_changed claude "settings.json hooks"
  [[ "$3" -ne 4 ]] || note_changed claude "settings.json statusLine"
}

# --- run ---------------------------------------------------------------------------------
case "$MODE" in
  dry-run) printf 'install.sh: DRY RUN -- nothing is written. Add --apply to install.\n' ;;
  apply)   printf 'install.sh: APPLY -- installing.\n' ;;
  verify)  printf 'install.sh: VERIFY -- comparing the repo with live; nothing is written.\n' ;;
esac
printf '  repo:   %s\n  home:   %s\n' "$REPO" "$HOME_DIR"
if [[ "${#PY[@]}" -gt 0 ]]; then
  printf '  python: %s\n' "${PY[*]}"
else
  warn "no working python found (tried python, python3, py -3): the installed hooks and tools need one, and --wire-hooks cannot run"
fi

# A hold file that was named but cannot be read must stop the run: reading it as "no holds"
# would fail OPEN, the one direction a hold must never fail.
if [[ "$HOLD_FILE_SET" -eq 1 && ! -f "$HOLD_FILE" ]]; then
  printf 'install.sh: INSTALL_HOLD_FILE names %s, which does not exist; nothing was done.\n' "$HOLD_FILE" >&2
  exit 1
fi
if [[ -f "$HOLD_FILE" && ! -r "$HOLD_FILE" ]]; then
  printf 'install.sh: the hold file %s cannot be read; nothing was done.\n' "$HOLD_FILE" >&2
  exit 1
fi
if [[ -f "$HOLD_FILE" ]]; then
  tildify "$HOLD_FILE"
  printf '  holds:  %s (%d entries)\n' "$TILDE" "$(hold_entries | wc -l | tr -d ' ')"
else
  printf '  holds:  none\n'
fi
check_holds

do_skills
do_scripts
do_site_tools
do_commands
do_flat_md agents "$CLAUDE_HOME/agents" agent "agents -> ~/.claude/agents/"
do_flat_md rules "$CLAUDE_HOME/rules" rule "rules -> ~/.claude/rules/"
do_recall
do_workflows
do_global_rules
do_codex
do_antigravity
wire_hooks

# --- report ------------------------------------------------------------------------------
head2 "summary"
if [[ "${#SKIPS[@]}" -gt 0 ]]; then
  printf '  Skipped (%d):\n' "${#SKIPS[@]}"
  for s in "${SKIPS[@]}"; do printf '    - %s\n' "$s"; done
fi
if [[ "$N_HELD" -gt 0 ]]; then
  printf '  PROPAGATION HOLD ACTIVE -- live intentionally differs from the repo for: %s\n' "$(pretty_list "$HELD_LIST")"
fi

next_steps() {
  local e real
  printf '\n  Next:\n'
  for e in ${EXAMPLES[@]+"${EXAMPLES[@]}"}; do
    real="${e/.example./.}"
    case "$e" in
      settings.example.json) ;;
      *) [[ -e "$CLAUDE_HOME/$real" ]] || printf '    - ~/.claude/%s is an example only: read its notes, then make your own %s where they say.\n' "$e" "$real" ;;
    esac
  done
  if [[ -d "$REPO/recall-layer" ]]; then
    printf '    - recall: choose your corpus roots in ~/.claude/memory-sync/fts-roots.txt (by default every project'"'"'s memory is indexed and the auto-recall hook can surface one project'"'"'s notes in another; see recall-layer/README.md), then build the index: python ~/.claude/memory-sync/build-search-index.py --rebuild\n'
  fi
  if [[ "$WITH_CODEX" -eq 1 ]]; then
    printf '    - Codex: create the agent home'"'"'s sign-in and config.toml by hand (codex/README.md section 10, step 1); fill in your hostnames in the machine table of codex/global-AGENTS.md and re-run.\n'
  fi
  printf '    - Register connectors (MCP servers) and plugins yourself; this installer does not.\n'
  printf '    - Check the install any time: bash "%s/install.sh" --verify\n' "$REPO"
}

case "$MODE" in
  verify)
    total=$((N_SAME + N_DRIFT))
    printf '\n  verify: %d files match, %d drift, %d held (not compared), %d skipped\n' "$N_SAME" "$N_DRIFT" "$N_HELD" "${#SKIPS[@]}"
    if [[ "$total" -eq 0 ]]; then
      printf '  %sINVALID%s nothing was compared, so this is not a passing check.\n' "$C_RED" "$C_OFF"
      exit 1
    fi
    if [[ "$N_DRIFT" -gt 0 || "$N_FAIL" -gt 0 ]]; then
      printf '  %sDRIFT%s live differs from the repo. bash install.sh --apply (with the same options) re-installs; each differing live file is backed up first.\n' "$C_RED" "$C_OFF"
      exit 1
    fi
    printf '  %sok%s live matches the repo.\n' "$C_GRN" "$C_OFF"
    exit 0 ;;
  dry-run)
    printf '\n  dry run: %d to write (%d new, %d replaced, each replaced file backed up first), %d unchanged, %d held, %d skipped\n' \
      $((N_NEW + N_REPLACED)) "$N_NEW" "$N_REPLACED" "$N_SAME" "$N_HELD" "${#SKIPS[@]}"
    [[ "$CH_RESTART" == "|" ]] || printf '  After --apply: RESTART Claude Code (it loads these at session start): %s\n' "$(pretty_list "$CH_RESTART")"
    [[ "$CH_CODEX" == "|" ]] || printf '  After --apply: RESTART Codex: %s\n' "$(pretty_list "$CH_CODEX")"
    [[ "$CH_AG" == "|" ]] || printf '  After --apply: RESTART Antigravity: %s\n' "$(pretty_list "$CH_AG")"
    printf '  Nothing was written. Run again with --apply to install.\n'
    next_steps
    [[ "$N_FAIL" -eq 0 ]] || exit 1
    exit 0 ;;
esac

# --apply
if [[ $((N_NEW + N_REPLACED)) -eq 0 && "$N_LEFT" -eq 0 && "$N_FAIL" -eq 0 ]]; then
  printf '\n  Nothing to do: all %d files already match the repo.\n' "$N_SAME"
else
  printf '\n  apply: %d written (%d new, %d replaced), %d unchanged, %d held, %d skipped\n' \
    $((N_NEW + N_REPLACED)) "$N_NEW" "$N_REPLACED" "$N_SAME" "$N_HELD" "${#SKIPS[@]}"
  if [[ -n "$RUN_DIR" ]]; then
    tildify "$RUN_DIR"
    printf '  Backups and the log of this run: %s/ (install-log.txt lists every file written)\n' "$TILDE"
  fi
fi
[[ "$CH_RESTART" == "|" ]] || printf '  %sRESTART Claude Code%s -- this run changed what it loads at session start: %s\n' "$C_YEL" "$C_OFF" "$(pretty_list "$CH_RESTART")"
[[ "$CH_CODEX" == "|" ]] || printf '  %sRESTART Codex%s -- this run changed: %s\n' "$C_YEL" "$C_OFF" "$(pretty_list "$CH_CODEX")"
[[ "$CH_AG" == "|" ]] || printf '  %sRESTART Antigravity%s -- this run changed: %s\n' "$C_YEL" "$C_OFF" "$(pretty_list "$CH_AG")"
[[ "$CH_LIVE" == "|" ]] || printf '  Live now, no restart needed: %s\n' "$(pretty_list "$CH_LIVE")"
next_steps
if [[ "$N_LEFT" -gt 0 ]]; then
  fail "LEFT $N_LEFT live file(s) as they were because another process held them open: ${LEFT_FILES[*]}"
fi
if [[ "$N_FAIL" -gt 0 ]]; then
  printf '\n  %sinstall finished with %d failed step(s): see the FAIL lines above%s\n' "$C_RED" "$N_FAIL" "$C_OFF" >&2
  exit 1
fi
exit 0
