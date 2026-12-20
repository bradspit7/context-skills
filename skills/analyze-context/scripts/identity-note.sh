#!/usr/bin/env bash
# identity-note.sh -- flag a THROWAWAY git identity before more commits carry it.
# Shared by analyze-context's currency gate (session start) and update-context's evidence script
# (the wrap), so neither depends on someone remembering to look. Read-only (git config and git log
# reads). Run from a project root; works from a linked worktree. Always exits 0.
#
# Why it exists: a proof script ran `git config user.name tmp-proof` and `git config user.email
# tmp@proof.invalid` inside a throwaway LINKED worktree. A linked worktree shares the main repo's
# config, so that rewrote the main repo's identity: every later commit was authored tmp-proof
# (twelve of them, across a session wrap), and neither the wrap nor the next session start noticed.
# A guard hook stops such a command; this is the detective half, for the one that got through.
#
# Prints NOTHING unless the identity the next commit will record looks throwaway, for the author and
# then the committer. That identity is git's own answer (`git var GIT_<ROLE>_IDENT`, with
# auto-detection off so a guessed identity never counts): it applies every override (GIT_AUTHOR_* /
# GIT_COMMITTER_* in the environment, author.* / committer.* config, user.*), git's handling of empty
# values, and the trimming git does before it records a name or email. Reading user.name / user.email
# alone missed every one of those. When git cannot answer (the name or the email is not set: git may
# still commit with a guessed other half), the script resolves each part in git's order itself.
# Throwaway means:
#   - the email ends in .invalid, or its domain is example.com, example.org, example.net or localhost;
#   - or the name, or the email's local part, holds a whole token tmp, temp, test, proof, dummy or
#     fake (tokens split on non-alphanumerics, any case: tmp-proof matches, contest does not).
# Then one section with one line: where it is set (the config file, via git config --show-origin,
# with the key when it is not user.*; the environment variable; or the GIT_CONFIG_PARAMETERS /
# GIT_CONFIG_KEY_<n> variables when the environment injects the config) and how many unpushed commits
# already carry it. It is a NOTE, never a FINDING: currency-check.sh counts '^FINDING' lines to stop
# the briefing, and this must not stop anything. No repo, or no identity configured: nothing
# (history is not the signal -- the config and environment are what author the next commit).
set -u

git rev-parse --git-dir >/dev/null 2>&1 || exit 0

# GIT_CONFIG points `git config` at another file, and `git commit` ignores it: an inherited one made
# this check read an identity the next commit never records (a false NOTE, or a missed one).
unset GIT_CONFIG

# Drop only a carriage return that ENDS a line (CRLF output). Git keeps one inside a name or email
# and trims only the ends, so deleting every \r changed the identity being judged: t\rest@ became
# test@ (a false NOTE), tmp\ra@ became tmpa@ (a missed one), and the history count read zero.
nocr() { awk '{ sub(/\r$/, ""); print }'; }

cfg() { git config --get "$1" 2>/dev/null | nocr; }

# git's own answer for ROLE (AUTHOR or COMMITTER): sets IN and IE, or returns 1 when git cannot
# answer. Output is "Name <email> <time> <zone>", and git has already removed any < > or newline.
ident() {
  local out
  out=$(git -c user.useConfigOnly=true var "GIT_${1}_IDENT" 2>/dev/null | nocr)
  [ -n "$out" ] || return 1
  out=${out% * *}
  IN=${out% <*}
  IE=${out##*<}; IE=${IE%>}
  return 0
}

# Where PART (NAME or EMAIL) of ROLE comes from, in git's order: sets RV (the value) and RS (its
# source: env:VAR or cfg:key; both empty when nothing sets it). Matches git on empty values, checked
# against git 2.53: a SET environment variable wins even when empty; an empty author.* / committer.*
# falls through to user.*; a set user.email, even an empty one, stops the $EMAIL fallback.
resolve() {
  local role=$1 part=$2 lrole lpart v isset
  lrole=$(printf '%s' "$role" | LC_ALL=C tr 'A-Z' 'a-z')
  lpart=$(printf '%s' "$part" | LC_ALL=C tr 'A-Z' 'a-z')
  eval "isset=\${GIT_${role}_${part}+x} v=\${GIT_${role}_${part}:-}"
  if [ -n "$isset" ]; then RV=$v; RS="env:GIT_${role}_${part}"; return; fi
  v=$(cfg "$lrole.$lpart")
  if [ -n "$v" ]; then RV=$v; RS="cfg:$lrole.$lpart"; return; fi
  if git config --get "user.$lpart" >/dev/null 2>&1; then RV=$(cfg "user.$lpart"); RS="cfg:user.$lpart"; return; fi
  if [ "$part" = EMAIL ] && [ -n "${EMAIL+x}" ]; then RV=$EMAIL; RS="env:EMAIL"; return; fi
  RV=""; RS=""
}

# The same clean-up git applies before it records a value (ident.c, checked against git 2.53): drop
# < > and newlines anywhere, then trim "crud" from both ends -- any byte up to a space (control
# characters and whitespace) and , : ; " ' \ -- but never a period, and never DEL. Trimming only
# whitespace kept a trailing comma on an address, so a throwaway address that git records
# without the comma passed unflagged. Byte-wise (LC_ALL=C), as git compares bytes.
CRUD_CHARS=',:;"'"'"'\'
DEL_CHAR=$(printf '\177')
is_crud() {
  case "$1" in
    "$DEL_CHAR") return 1 ;;
    [[:space:]]|[[:cntrl:]]) return 0 ;;
  esac
  case "$CRUD_CHARS" in *"$1"*) return 0 ;; esac
  return 1
}
tidy() {
  local LC_ALL=C v c
  v=$(printf '%s' "$1" | tr -d '<>\n')
  while [ -n "$v" ]; do
    c=${v%"${v#?}"}
    is_crud "$c" || break
    v=${v#?}
  done
  while [ -n "$v" ]; do
    c=${v#"${v%?}"}
    is_crud "$c" || break
    v=${v%?}
  done
  printf '%s' "$v"
}

# A whole token from the throwaway list, in any case.
has_token() {
  local t
  for t in $(printf '%s' "$1" | LC_ALL=C tr -c 'A-Za-z0-9' ' ' | LC_ALL=C tr 'A-Z' 'a-z'); do
    case "$t" in tmp|temp|test|proof|dummy|fake) return 0 ;; esac
  done
  return 1
}

email_bad() {
  local el lp dom
  [ -n "$1" ] || return 1
  el=$(printf '%s' "$1" | LC_ALL=C tr 'A-Z' 'a-z')
  case "$el" in
    *@*) lp=${el%@*}; dom=${el##*@} ;;
    *) lp=$el; dom="" ;;
  esac
  case "$el" in *.invalid) return 0 ;; esac
  case "$dom" in example.com|example.org|example.net|localhost) return 0 ;; esac
  has_token "$lp"
}

name_bad() { [ -n "$1" ] && has_token "$1"; }

# The throwaway PART is the key: where it is set is what to fix, and the commits carrying it are the
# ones to re-author. That is the email whenever the email is throwaway; otherwise the name, because
# counting a REAL email would count every legitimate commit its owner made. The author is checked
# first; a throwaway COMMITTER under a real author (committer.email, GIT_COMMITTER_*) is counted on
# the committer fields, where a count on the author fields would read zero.
FIELD=""
for ROLE in AUTHOR COMMITTER; do
  if ident "$ROLE"; then
    ID_NAME=$IN; ID_EMAIL=$IE
  else
    resolve "$ROLE" NAME;  ID_NAME=$(tidy "$RV")
    resolve "$ROLE" EMAIL; ID_EMAIL=$(tidy "$RV")
  fi
  F=a; [ "$ROLE" = COMMITTER ] && F=c
  if email_bad "$ID_EMAIL"; then
    resolve "$ROLE" EMAIL; SRC=$RS; VAL=$ID_EMAIL; FIELD="%${F}e"; break
  elif name_bad "$ID_NAME"; then
    resolve "$ROLE" NAME; SRC=$RS; VAL=$ID_NAME; FIELD="%${F}n"; break
  fi
done
[ -n "$FIELD" ] || exit 0

# The fix belongs where the value is set: a config file, or the environment that exports it (editing
# a config file cannot override an exported variable).
FIX="fix the config (unset it or set the real identity) before committing"
case "$SRC" in
  env:*)
    ORIGIN="the ${SRC#env:} environment variable"
    FIX="unset or correct that variable where it is exported before committing"
    ;;
  cfg:*)
    KEY=${SRC#cfg:}
    # -z: the origin comes NUL-terminated and never C-quoted. Git prints the repo config RELATIVE
    # to the worktree top (.git/config) from the main checkout, absolute from a linked worktree, so
    # a relative path is anchored on the top: the NOTE names a file the reader can open from anywhere.
    ORIGIN=$(git config --show-origin -z --get "$KEY" 2>/dev/null | tr '\0' '\n' | head -n 1 | tr -d '\r')
    case "$ORIGIN" in
      file:*)
        ORIGIN=${ORIGIN#file:}
        case "$ORIGIN" in
          /*|[A-Za-z]:[\\/]*) ;;
          *) TOP=$(git rev-parse --show-toplevel 2>/dev/null) && [ -n "$TOP" ] && ORIGIN="$TOP/$ORIGIN" ;;
        esac
        ;;
      "") ORIGIN="an unknown config source" ;;
      "command line"*)
        # Config the ENVIRONMENT injects: GIT_CONFIG_PARAMETERS (what a parent `git -c` exports)
        # or GIT_CONFIG_COUNT with GIT_CONFIG_KEY_<n> / GIT_CONFIG_VALUE_<n>. Git calls both
        # "command line", and no config file can override them, so name the variables and say how
        # to fix them where they are exported. GIT_CONFIG_PARAMETERS wins when both set the key
        # (git 2.53), so it is asked first -- and asked of GIT ITSELF, with the counted variables
        # hidden: its text holds values too, and a search of it took an unrelated value naming the
        # key (an alias, say) for the key's source.
        LKEY=$(printf '%s' "$KEY" | LC_ALL=C tr 'A-Z' 'a-z')
        ORIGIN=""
        if [ -n "${GIT_CONFIG_PARAMETERS:-}" ]; then
          PO=$(unset GIT_CONFIG_COUNT; git config --show-origin -z --get "$KEY" 2>/dev/null | tr '\0' '\n' | head -n 1)
          case "$PO" in
            "command line"*)
              ORIGIN="the GIT_CONFIG_PARAMETERS environment variable"
              FIX="unset or correct that variable where it is exported before committing"
              ;;
          esac
        fi
        if [ -z "$ORIGIN" ]; then
          n=${GIT_CONFIG_COUNT:-0}
          case "$n" in ''|*[!0-9]*) n=0 ;; esac
          i=0; HIT=""
          while [ "$i" -lt "$n" ]; do
            eval "k=\${GIT_CONFIG_KEY_$i:-}"
            # The last matching entry wins in git, so keep looking.
            [ "$(printf '%s' "$k" | LC_ALL=C tr 'A-Z' 'a-z')" = "$LKEY" ] && HIT=$i
            i=$((i + 1))
          done
          if [ -n "$HIT" ]; then
            ORIGIN="the GIT_CONFIG_KEY_$HIT / GIT_CONFIG_VALUE_$HIT environment variables"
            # Never "unset that variable": with GIT_CONFIG_COUNT still counting the pair, git
            # refuses to run at all (missing config key/value, exit 128).
            FIX="correct GIT_CONFIG_VALUE_$HIT where it is exported before committing (unsetting one pair while GIT_CONFIG_COUNT still counts it stops git running: drop the whole set, or renumber and lower the count)"
          fi
        fi
        if [ -z "$ORIGIN" ]; then
          ORIGIN="the GIT_CONFIG_PARAMETERS or GIT_CONFIG_COUNT environment variables"
          FIX="correct the value where those variables are exported before committing"
        fi
        CMDLINE=1
        ;;
      *) ORIGIN=${ORIGIN%:} ;;
    esac
    # Name the key when it is not user.*, or when the environment injected it: a reader looking for
    # user.email would not find it.
    case "$KEY" in
      user.*) [ -z "${CMDLINE:-}" ] || ORIGIN="$ORIGIN ($KEY)" ;;
      *) ORIGIN="$ORIGIN ($KEY)" ;;
    esac
    ;;
esac

# %ae / %an / %ce / %cn are the RAW fields: the .mailmap-applied forms (%aE / %aN ...) could rewrite
# exactly the commits being counted. Only a line-ending \r is dropped, as for the value itself.
if git rev-parse -q --verify '@{u}' >/dev/null 2>&1; then
  N=$(git log --format="$FIELD" '@{u}..HEAD' 2>/dev/null | nocr | grep -cxF -- "$VAL")
  CARRY="${N:-0} unpushed commit(s) carry it"
else
  N=$(git log -n 20 --format="$FIELD" HEAD 2>/dev/null | nocr | grep -cxF -- "$VAL")
  CARRY="no upstream -- ${N:-0} of the last 20 commits carry it"
fi

# A kept \r is shown as the two characters \r, so the NOTE stays one line on screen and to a reader.
show() { printf '%s' "${1//$'\r'/\\r}"; }

echo
echo "== IDENTITY =="
echo "NOTE throwaway git identity: $(show "${ID_NAME:-(unset)}") <$(show "${ID_EMAIL:-(unset)}")> set in $ORIGIN -- $CARRY; $FIX, and re-author the unpushed ones if needed"
exit 0
