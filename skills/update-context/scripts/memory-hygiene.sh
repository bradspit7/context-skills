#!/usr/bin/env bash
# memory-hygiene.sh — wrap-time FIXER for the mechanical hygiene classes session-evidence.sh
# detects. Detect (session-evidence.sh) stays separate from repair (this) on purpose: the
# detector runs read-only at Step 1; this runs at Step 5/7 when the wrap decides to fix.
# Ships because the strip/copy/verify rounds were hand-retyped at nearly every wrap across
# 4+ projects (2026-07-04 skill audit — highest-frequency manual ritual in the corpus).
#
# Usage: bash memory-hygiene.sh <memory_dir> [mirror_dir]
#   1. Strips trailing whitespace INSIDE YAML frontmatter of every *.md in <memory_dir>,
#      in place, idempotent. Scope matches session-evidence.sh's detector exactly —
#      markdown BODY lines are untouched (a hard break legitimately ends in two spaces).
#   2. Lists MEMORY.md index lines over 200 chars (line number + length). REPORT-ONLY:
#      trimming is a judgment MOVE (verify the detail lives in the topic file first).
#   3. With [mirror_dir]: syncs *.md (never *.md.bak) between live and the mirror, then
#      verifies byte parity. <memory_dir>/.restored-from names the commit the mirror was
#      last copied INTO live from (a restore step writes it; a dotfile, so it is never
#      mirrored or indexed). A live-only note is copied into the mirror (SYNCED). A note
#      both sides hold with different bytes is compared with its BASE, the last point both
#      sides were known equal (incident 2026-11-13, 40b8f48: a build changed a mirror note,
#      no bootstrap copied it into live, and a blind live -> mirror copy put the older note
#      back). The base is the note's last sync when <memory_dir>/.sync-base holds a line
#      for it under the current restore commit, else its blob at the restore commit:
#        only live changed     -- copied live -> mirror (SYNCED);
#        only the mirror changed -- copied mirror -> live (TO-LIVE): live is written;
#        both changed, or there is no base -- BOTH left as is, named on a CONFLICT line
#                         with a command that shows both (never a PARITY-FAIL);
#        not a plain file there, or it cannot be compared -- both left as is (UNKNOWN).
#      After the parity check, .sync-base (a dotfile, never mirrored) is rewritten ONCE, with
#      "<restore sha> TAB <note> TAB <git hash-object --no-filters of its bytes>" for every
#      note found equal live and in the mirror, whether this run copied it or it was equal
#      already. A CONFLICT resolved by hand leaves both sides equal; judged later from the
#      older base, a new edit reads CONFLICT and an edit back to that base reads unchanged,
#      so the other side's text is copied over it. The ids come from ONE git hash-object
#      --stdin-paths call over the mirror's copies, taken before the parity check compares
#      them, so a note that changes in between is not recorded. A note left as CONFLICT or
#      UNKNOWN, or not in parity (a failed copy), keeps its earlier line; a note live no
#      longer holds, and any line under another restore sha, is dropped. A re-run after the
#      wrap writes memory again therefore judges each note from the last point both sides
#      held the same bytes. A line under another restore sha is ignored on reading too, and
#      bootstrap deletes .sync-base whenever it restores live memory (a restore at the SAME
#      commit would otherwise leave records from before it). A record that cannot be
#      written is named on one WARN line, and the earlier record is left as it was.
#      No usable stamp (the reasons below): copied live -> mirror as before, plus one
#      NOT-RUN line saying the direction check did not run and why; nothing is recorded.
#      A mirror-only *.md (in the mirror, not in live) is classified against the same commit:
#        deleted live  -- present at that commit with the SAME bytes, so live received it and
#                         it is gone there: REMOVED from the mirror, named with its recovery
#                         command (git show <sha>:<path>);
#        arrived later -- absent from that commit's tree (a pull brought it after the restore):
#                         named, never deleted; the next restore copies it into live;
#        conflict      -- present at that commit but its bytes changed since: named, never
#                         deleted.
#      No stamp, a stamp that is not a full commit id, a commit the mirror's repository
#      does not have, or no git: the STRAY report, unchanged, plus one line saying why the
#      check did not run. Only a classified deletion is ever removed.
# Exits 1 when MEMORY.md index coverage fails (LOST-INDEX from a post-wrap MEMORY.md.*.bak,
# UNINDEXED topic file, or UNREADABLE-BACKUP / UNREADABLE-INDEX; UPGRADE-NEXT 2026-12-05);
# otherwise 0 (the wrap reads CONFLICT / PARITY-FAIL lines directly).
# Writes ONLY inside <memory_dir> (pass 1, and pass 3's TO-LIVE copies and .sync-base) and
# [mirror_dir] (pass 3).

set -u

MEMDIR="${1:-}"
MIRROR="${2:-}"

if [ -z "$MEMDIR" ] || [ ! -d "$MEMDIR" ]; then
  echo "usage: memory-hygiene.sh <memory_dir> [mirror_dir]   (memory_dir missing or not a dir: '${MEMDIR}')"
  exit 0
fi

echo "== FRONTMATTER TRAILING-WS STRIP ($MEMDIR) =="
FIXED=0
for f in "$MEMDIR"/*.md; do
  [ -f "$f" ] || continue
  [ "$(sed -n '1p' "$f" 2>/dev/null | tr -d '\r')" = "---" ] || continue
  # closing fence line number (tolerates CRLF); frontmatter body = lines 2..END-1
  END=$(awk 'NR==1{next} {l=$0; sub(/\r$/,"",l)} l=="---"{print NR; exit}' "$f")
  [ -n "$END" ] && [ "$END" -gt 2 ] || continue
  # detection uses the SAME awk expression as session-evidence.sh's HYGIENE scan
  L=$(awk 'NR==1{infm=1;next} infm&&$0=="---"{exit} infm&&/[ \t]$/{printf "%s ",NR}' "$f" 2>/dev/null)
  if [ -n "$L" ]; then
    # Byte-preserving rewrite via awk temp+swap — NOT sed -i: MSYS GNU sed rewrites the
    # WHOLE file's line endings (CRLF->LF) in text mode, and BSD sed both needs `-i ''`
    # and reads \t in a bracket class as a literal 't' (review-fleet 2026-07-04, primary
    # #3/#4/#5). Each line keeps its own terminator: \r is detached, the strip runs on
    # the frontmatter body only, then \r is re-attached. BINMODE=3 forces binary I/O on
    # Windows gawk, which otherwise strips \r on INPUT (measured live — without it the
    # rewrite still flattened CRLF); elsewhere it is an ordinary ignored variable.
    TMP="${f}.hygtmp"
    awk -v BINMODE=3 -v end="$END" '{
      if (NR >= 2 && NR < end) {
        cr = sub(/\r$/, "") ? "\r" : ""
        sub(/[ \t]+$/, "")
        $0 = $0 cr
      }
      print
    }' "$f" > "$TMP" && mv "$TMP" "$f" || { rm -f "$TMP"; echo "ERROR   $f rewrite failed — file left untouched"; continue; }
    echo "FIXED   $f (line(s): $L)"
    FIXED=$((FIXED+1))
  fi
done
[ "$FIXED" -eq 0 ] && echo "(clean — no frontmatter trailing whitespace)"

IDX="$MEMDIR/MEMORY.md"
INDEX_BAD=0
echo
echo "== INDEX LINES >200 CHARS (report-only — a trim is a MOVE into the topic file, never a cut) =="
if [ -f "$IDX" ]; then
  # single pass prints matches AND the clean line (locale matches session-evidence.sh's
  # detector on purpose — the fixer must count exactly like the detector)
  LC_ALL=en_US.UTF-8 awk 'length > 200 {printf "LONG    line %d (%d chars): %.80s...\n", NR, length, $0; n++} END {if (!n) print "(clean — no over-length index lines)"}' "$IDX"
else
  echo "(no MEMORY.md index at $IDX)"
fi

# UPGRADE-NEXT 2026-12-05: when MEMORY.md (or a MEMORY.md*.bak backup) exists, report every
# index line present in a MEMORY.md.<stamp>[.<n>].bak newer than the last wrap commit and
# absent from live MEMORY.md, plus every topic *.md file in MEMDIR with no index link.
# Runs after mirror sync when MIRROR is given so TO-LIVE updates to MEMORY.md are visible.
check_index_coverage() {
  local py="" c mem_arg mir_arg rc=0
  if [ ! -e "$IDX" ] && [ ! -L "$IDX" ] && ! compgen -G "$MEMDIR/MEMORY.md"*.bak >/dev/null; then
    # Codex review 2026-12-07: topic notes with no MEMORY.md at all are named, never silent.
    # Report-only: a folder with no index is a state this script has always accepted (the
    # auto-memory system writes MEMORY.md with its first note; bootstrap --verify checks it).
    if compgen -G "$MEMDIR/*.md" >/dev/null; then
      echo
      echo "== INDEX COVERAGE ($MEMDIR) =="
      echo "NO-INDEX MEMORY.md is absent: no topic note here is indexed (report-only)"
    fi
    return 0
  fi
  echo
  echo "== INDEX COVERAGE ($MEMDIR) =="
  for c in python py python3; do
    if command -v "$c" >/dev/null 2>&1 && "$c" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 8) else 1)' >/dev/null 2>&1; then
      py="$c"; break
    fi
  done
  if [ -z "$py" ]; then
    echo "ERROR   MEMORY.md index coverage could not run: no Python 3.8+ on PATH"
    INDEX_BAD=1
    return 0
  fi
  if command -v cygpath >/dev/null 2>&1; then
    mem_arg=$(cygpath -m "$MEMDIR")
    mir_arg=$([ -n "$MIRROR" ] && cygpath -m "$MIRROR" || printf '')
  else
    mem_arg="$MEMDIR"
    mir_arg="$MIRROR"
  fi
  "$py" - "$mem_arg" "$mir_arg" <<'PYEOF' || rc=$?
import os
import re
import subprocess
import sys
import time
import urllib.parse

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

mem_dir = sys.argv[1]
mir_dir = sys.argv[2] if len(sys.argv) > 2 else ""

REPO_BINDING = {
    "GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE",
    "GIT_COMMON_DIR", "GIT_OBJECT_DIRECTORY", "GIT_ALTERNATE_OBJECT_DIRECTORIES",
}
git_env = {k: v for k, v in os.environ.items() if k.upper() not in REPO_BINDING}
git_env["GIT_TERMINAL_PROMPT"] = "0"
git_env["GIT_OPTIONAL_LOCKS"] = "0"

HANDOFF_PATHS = [
    "HANDOFF.md",
    "context/HANDOFF.md",
    "continuation/HANDOFF.md",
    "continuation/context.md",
    "CONTEXT.md",
]

MD_LINK_RE = re.compile(r"\[[^\]]*\]\(([^)]+)\)")
WIKI_LINK_RE = re.compile(r"\[\[([^\]|#]+)(?:[|#][^\]]*)?\]\]")
FENCE_RE = re.compile(r"^ {0,3}(`{3,}|~{3,})")


def extract_line_targets(line):
    out = []
    for m in MD_LINK_RE.finditer(line):
        raw = m.group(1).strip()
        if not raw or raw.startswith(("http://", "https://", "mailto:", "/")):
            continue
        tgt = raw.split("#", 1)[0]
        if not tgt:
            continue
        tgt = urllib.parse.unquote(tgt).replace("\\", "/")
        while tgt.startswith("./"):
            tgt = tgt[2:]
        if tgt.lower().endswith(".md"):
            out.append(tgt.lower())
    for m in WIKI_LINK_RE.finditer(line):
        raw = m.group(1).strip().replace("\\", "/")
        while raw.startswith("./"):
            raw = raw[2:]
        if not raw:
            continue
        out.append(raw.lower() if raw.lower().endswith(".md") else (raw.lower() + ".md"))
    return out


def parse_index_text(text):
    file_targets = set()
    keys = set()
    bullets = []
    in_fence = False
    fence_char = ""
    fence_len = 0
    for raw in text.splitlines():
        fm = FENCE_RE.match(raw)
        if fm:
            tok = fm.group(1)
            if not in_fence:
                in_fence = True
                fence_char = tok[0]
                fence_len = len(tok)
                continue
            rest = raw[fm.end():]
            if tok[0] == fence_char and len(tok) >= fence_len and not rest.strip():
                in_fence = False
            continue
        if in_fence:
            continue
        stripped = raw.strip()
        if not stripped or stripped.startswith("#"):
            continue
        line_targets = extract_line_targets(raw)
        for t in line_targets:
            file_targets.add(t)
        # Every index line counts, not only `- ` bullets: a numbered entry, a link outside a list
        # and a plain-text note are index content too (Codex review 2026-12-07, P2).
        bkeys = []
        if line_targets:
            for t in line_targets:
                bkeys.append(("file", t))
        else:
            norm_line = re.sub(r"\s+", " ", re.sub(r"^\s*(?:[-*+]+|\d+[.)])\s+", "", stripped))
            if norm_line:
                bkeys.append(("text", norm_line))
        if bkeys:
            keys.update(bkeys)
            bullets.append((stripped, bkeys))
    return file_targets, keys, bullets


def find_last_wrap_epoch():
    for cand in (mir_dir, mem_dir, os.getcwd()):
        if not cand or not os.path.isdir(cand):
            continue
        try:
            r = subprocess.run(
                ["git", "-C", cand, "rev-parse", "--show-toplevel"],
                capture_output=True, encoding="utf-8", errors="replace",
                env=git_env, timeout=30,
            )
        except (OSError, subprocess.SubprocessError):
            continue
        if r.returncode != 0 or not r.stdout.strip():
            continue
        top = r.stdout.strip()
        try:
            lg = subprocess.run(
                ["git", "-C", top, "log", "-1", "--format=%ct", "--"] + HANDOFF_PATHS,
                capture_output=True, encoding="utf-8", errors="replace",
                env=git_env, timeout=30,
            )
        except (OSError, subprocess.SubprocessError) as exc:
            return None, "could not query last wrap commit in %s (%s)" % (top, exc)
        if lg.returncode != 0:
            return None, "git log failed in %s (%s)" % (top, (lg.stderr or "").strip())
        stamp = lg.stdout.strip()
        return (int(stamp) if stamp.isdigit() else 0), None
    return 0, None


bad = False
last_wrap_epoch, wrap_err = find_last_wrap_epoch()
if wrap_err is not None:
    print("UNREADABLE-WRAP %s" % wrap_err)
    bad = True
    last_wrap_epoch = 0

idx_path = os.path.join(mem_dir, "MEMORY.md")
live_text = ""
if os.path.lexists(idx_path):
    if not os.path.isfile(idx_path):
        print("UNREADABLE-INDEX MEMORY.md is not a readable file")
        bad = True
    else:
        try:
            with open(idx_path, encoding="utf-8", errors="replace") as fh:
                live_text = fh.read()
        except OSError as exc:
            print("UNREADABLE-INDEX MEMORY.md could not be read: %s" % exc)
            bad = True

live_files, live_keys, _ = parse_index_text(live_text)

try:
    entries = sorted(os.listdir(mem_dir))
except OSError as exc:
    print("UNREADABLE-INDEX %s could not be listed: %s" % (mem_dir, exc))
    sys.exit(1)

parsed_baks = []
for fn in entries:
    if not (fn.startswith("MEMORY.md.") and fn.endswith(".bak")):
        continue
    m_plain = re.match(r"^MEMORY\.md\.(\d{8}-\d{6})\.bak$", fn)
    if m_plain is not None:
        parsed_baks.append((m_plain.group(1), 0, fn))
        continue
    m_n = re.match(r"^MEMORY\.md\.(\d{8}-\d{6})\.(\d+)\.bak$", fn)
    if m_n is not None:
        parsed_baks.append((m_n.group(1), int(m_n.group(2)), fn))
        continue
    print("UNREADABLE-BACKUP %s -- backup filename does not match MEMORY.md.<YYYYMMDD-HHMMSS>[.<n>].bak" % fn)
    bad = True

parsed_baks.sort(key=lambda item: (item[0], item[1], item[2]))
seen_lost = set()
for stamp_s, _seq, fn in parsed_baks:
    try:
        bak_epoch = int(time.mktime(time.strptime(stamp_s, "%Y%m%d-%H%M%S")))
    except (ValueError, OverflowError):
        print("UNREADABLE-BACKUP %s -- invalid timestamp %s" % (fn, stamp_s))
        bad = True
        continue
    if bak_epoch <= last_wrap_epoch:
        continue
    bpath = os.path.join(mem_dir, fn)
    try:
        with open(bpath, encoding="utf-8", errors="replace") as fh:
            btext = fh.read()
    except OSError as exc:
        print("UNREADABLE-BACKUP %s -- could not read (%s)" % (fn, exc))
        bad = True
        continue
    _, _, b_bullets = parse_index_text(btext)
    for raw_line, bkeys in b_bullets:
        missing_keys = [k for k in bkeys if k not in live_keys and k not in seen_lost]
        if missing_keys:
            seen_lost.update(missing_keys)
            print("LOST-INDEX %s: %s" % (fn, raw_line))
            bad = True

for fn in entries:
    if not fn.lower().endswith(".md") or fn.lower() == "memory.md":
        continue
    fpath = os.path.join(mem_dir, fn)
    if not os.path.isfile(fpath):
        continue
    if fn.lower() not in live_files:
        print("UNINDEXED %s -- topic file has no index link in MEMORY.md" % fn)
        bad = True

if not bad:
    print("(clean -- all topic files indexed and no post-wrap MEMORY.md backup lines lost)")
sys.exit(1 if bad else 0)
PYEOF
  if [ "$rc" -ne 0 ]; then
    INDEX_BAD=1
  fi
}

# git, run in the mirror's own repository. cd in a subshell rather than -C: under
# MSYS_NO_PATHCONV (needed so <sha>:<path> reaches git verbatim) a POSIX -C path would
# not be converted either. A GIT_DIR/GIT_WORK_TREE leaked from a hook would point the
# lookups at another repository, so they are dropped.
mgit() {
  ( cd "$MIRROR" 2>/dev/null || exit 128
    unset GIT_DIR GIT_WORK_TREE GIT_INDEX_FILE
    MSYS_NO_PATHCONV=1 git "$@" )
}

# The commit live memory was last restored from, checked against the mirror's repository.
# Sets RSHA (full id) and RPREFIX (the mirror's path inside its repo) and returns 0, or
# sets WHY and returns 1. A symbolic name ("HEAD", a branch) or an abbreviated id is
# refused: it would name whatever commit it points at NOW, not the one restored from.
restore_point() {
  RSHA=""; RPREFIX=""; WHY=""
  local f s
  f="$MEMDIR/.restored-from"
  if [ ! -f "$f" ]; then
    WHY="no .restored-from stamp in $MEMDIR, so nothing records which commit live memory was last restored from"
    return 1
  fi
  s=$(sed -n '1p' "$f" 2>/dev/null | tr -d '\r')
  case "$s" in
    ""|*[!0-9a-f]*) WHY="the .restored-from stamp does not hold a full commit id"; return 1 ;;
  esac
  if [ "${#s}" -ne 40 ] && [ "${#s}" -ne 64 ]; then
    WHY="the .restored-from stamp does not hold a full commit id"
    return 1
  fi
  if ! command -v git >/dev/null 2>&1; then
    WHY="git is not on PATH"
    return 1
  fi
  if ! RPREFIX=$(mgit rev-parse --show-prefix 2>/dev/null); then
    RPREFIX=""
    WHY="the mirror is not inside a git repository"
    return 1
  fi
  if ! mgit cat-file -e "$s^{commit}" 2>/dev/null; then
    WHY="the .restored-from stamp names $s, a commit the mirror's repository does not have"
    return 1
  fi
  RSHA="$s"
}

# restore_point, asked once per run (the direction check and the deletion check share it).
# Returns 0 with RSHA, RPREFIX and SHORT set, or 1 with WHY set.
RP=""
have_restore_point() {
  if [ -z "$RP" ]; then
    if restore_point; then
      RP=ok; SHORT=$(printf '%s' "$RSHA" | cut -c1-12)
    else
      RP=no
    fi
  fi
  [ "$RP" = ok ]
}

# A note's blob at the restore commit. Returns 0 with BOID set when that commit holds
# <name> as a plain file, 1 when its tree does not hold <name>, 2 (BWHY says why) when
# it cannot tell.
restore_blob() {
  local ent rc mode type rest
  BOID=""; BWHY=""
  ent=$(mgit ls-tree --full-tree "$RSHA" -- "$RPREFIX$1" 2>/dev/null)
  rc=$?
  if [ "$rc" -ne 0 ]; then
    BWHY="could not be looked up in $SHORT (git ls-tree exited $rc)"
    return 2
  fi
  [ -n "$ent" ] || return 1
  read -r mode type BOID rest <<< "$ent"
  case "$ent" in *"
"*) type="(several entries)" ;; esac
  if [ "$type" != "blob" ] || { [ "$mode" != "100644" ] && [ "$mode" != "100755" ]; }; then
    BWHY="is not a plain file at $SHORT ($mode $type)"
    return 2
  fi
}

# <file> against the blob BOID: 0 the same bytes, 1 different, 2 the comparison failed.
same_as_blob() {
  mgit cat-file blob "$BOID" 2>/dev/null | cmp -s - "$1"
  local ps=("${PIPESTATUS[@]}")
  if [ "${ps[0]}" -ne 0 ] || [ "${ps[1]}" -gt 1 ]; then
    return 2
  fi
  return "${ps[1]}"
}

# The id git gives <file>'s bytes as they are (no filters), the way a blob id is taken, so
# a recorded base and a restore blob are compared the same way. Run in the mirror's
# repository (its object format); the bytes go in on stdin, so a relative path still holds.
hash_of() {
  mgit hash-object --no-filters --stdin 2>/dev/null < "$1"
}

SYNCBASE="$MEMDIR/.sync-base"

# The id recorded for <note> by the last sync under the current restore commit, or nothing.
sync_base() {
  [ -f "$SYNCBASE" ] || return 0
  SB_SHA="$RSHA" SB_NOTE="$1" awk -F'\t' '{sub(/\r$/, "")}
    $1 == ENVIRON["SB_SHA"] && $2 == ENVIRON["SB_NOTE"] && $3 ~ /^[0-9a-f]+$/ {h = $3}
    END {if (h != "") print h}' "$SYNCBASE" 2>/dev/null
}

# The id of every live note's MIRROR copy, from ONE git call, for the record below. Run
# BEFORE the parity check compares each note, so a note recorded as in parity held these
# bytes when it was found equal (an edit in between fails the compare, and the note keeps
# its earlier line). --stdin-paths reads paths relative to the work tree's TOP, not to the
# mirror dir mgit runs in, hence RPREFIX; a path outside the repository would have to be
# native (a git-bash /c/... path read from stdin does not open). Sets SB_NOTES and SB_IDS
# (the same order) and SB_HASHED=1, or leaves SB_HASHED=0 when git failed or answered short.
SB_NOTES=(); SB_IDS=(); SB_HASHED=0
hash_mirror_notes() {
  local f n ids h
  for f in "$MEMDIR"/*.md; do
    n=${f##*/}
    [ -f "$f" ] && [ -f "$MIRROR/$n" ] && SB_NOTES+=("$n")
  done
  if [ "${#SB_NOTES[@]}" -eq 0 ]; then
    SB_HASHED=1; return
  fi
  ids=$(for n in "${SB_NOTES[@]}"; do printf '%s\n' "$RPREFIX$n"; done |
        mgit hash-object --no-filters --stdin-paths 2>/dev/null) || return
  while IFS= read -r h; do
    case "$h" in ""|*[!0-9a-f]*) return ;; esac
    SB_IDS+=("$h")
  done <<< "$ids"
  [ "${#SB_IDS[@]}" -eq "${#SB_NOTES[@]}" ] && SB_HASHED=1
}

# Rewrite .sync-base ONCE, after the parity check (SB_IN names each note found equal live
# and in the mirror): a line under the current restore sha for each of those, with its id
# from hash_mirror_notes; the earlier line under that sha for every OTHER note live holds
# (left as CONFLICT or UNKNOWN, a failed copy, one that changed while this ran); nothing
# for a note live no longer holds, and nothing under another restore sha. Written to a
# temp file and moved into place; on failure the earlier record is left as it was.
record_bases() {
  local k n f lines="" new="" keep="" tmp
  tmp="$SYNCBASE.tmp"
  if [ "$SB_HASHED" -eq 1 ]; then
    for ((k = 0; k < ${#SB_NOTES[@]}; k++)); do
      n=${SB_NOTES[k]}
      case "$SB_IN" in *"/$n/"*) ;; *) continue ;; esac
      new="$new/$n/"
      printf -v lines '%s%s\t%s\t%s\n' "$lines" "$RSHA" "$n" "${SB_IDS[k]}"
    done
    for f in "$MEMDIR"/*.md; do
      n=${f##*/}
      [ -f "$f" ] || continue
      case "$new" in *"/$n/"*) ;; *) keep="$keep/$n/" ;; esac
    done
    if { [ ! -f "$SYNCBASE" ] ||
         SB_SHA="$RSHA" SB_KEEP="$keep" awk -F'\t' '{sub(/\r$/, "")}
           $1 == ENVIRON["SB_SHA"] && $2 != "" && index(ENVIRON["SB_KEEP"], "/" $2 "/") && $3 ~ /^[0-9a-f]+$/ {
             if (!($2 in line)) order[++n] = $2
             line[$2] = $0
           }
           END {for (i = 1; i <= n; i++) print line[order[i]]}' "$SYNCBASE"; } 2>/dev/null > "$tmp" &&
       printf '%s' "$lines" 2>/dev/null >> "$tmp" &&
       mv -f "$tmp" "$SYNCBASE" 2>/dev/null; then
      return 0
    fi
  fi
  rm -f "$tmp" 2>/dev/null
  echo "WARN    the sync base could not be recorded in $SYNCBASE: a re-run judges each note from its earlier line there, else from $SHORT, not from this run"
}

# One note both sides hold with different bytes, against its base (the last sync, else the
# restore commit): copy the side that changed since onto the side that did not; when both
# changed (or there is no base, or it cannot tell) write neither, name it, and add it to
# LEFT so the parity check does not report it.
direction() {
  local f m b lv mv lh mh base since cmpcmd
  f="$1"; m="$2"; b="$3"
  cmpcmd="git diff --no-index -- \"$f\" \"$m\""
  lv=1; mv=1
  base=$(sync_base "$b")
  if [ -n "$base" ]; then
    since="the last sync (live restored from $SHORT)"
  else
    since="$SHORT"
    restore_blob "$b"
    case $? in
      1) base="" ;;      # not in that commit and not synced since: no base, so both changed
      2) echo "UNKNOWN $b $BWHY: left as is in live and in the mirror (compare: $cmpcmd)"
         LEFT="$LEFT/$b/"; D_UNK=$((D_UNK+1)); return ;;
      *) base="$BOID" ;;
    esac
  fi
  if [ -n "$base" ]; then
    lh=$(hash_of "$f"); mh=$(hash_of "$m")
    if [ -z "$lh" ] || [ -z "$mh" ]; then
      echo "UNKNOWN $b could not be hashed to compare with its base: left as is in live and in the mirror (compare: $cmpcmd)"
      LEFT="$LEFT/$b/"; D_UNK=$((D_UNK+1)); return
    fi
    [ "$lh" = "$base" ] && lv=0
    [ "$mh" = "$base" ] && mv=0
  fi
  if [ "$lv" -eq 0 ]; then
    if cp "$m" "$f" && cmp -s "$m" "$f"; then
      echo "TO-LIVE $b changed in the mirror since $since and not live: copied mirror -> live"
      COPIED=$((COPIED+1)); D_TOL=$((D_TOL+1))
    else
      echo "ERROR   $b could not be copied mirror -> live"
    fi
    return
  fi
  if [ "$mv" -eq 0 ]; then
    if cp "$f" "$m" && cmp -s "$f" "$m"; then
      echo "SYNCED  $b"
      COPIED=$((COPIED+1)); D_SYN=$((D_SYN+1))
    else
      echo "ERROR   $b could not be copied live -> mirror"
    fi
    return
  fi
  echo "CONFLICT $b changed live and in the mirror since $since: left as is (compare: $cmpcmd)"
  LEFT="$LEFT/$b/"; D_CON=$((D_CON+1))
}

# One mirror-only file, against the restore commit. Removes it ONLY when that commit holds
# it with the same bytes; every other outcome leaves it and names it.
classify() {
  local m b lk cs
  m="$1"; b="$2"
  restore_blob "$b"
  lk=$?
  if [ "$lk" -eq 1 ]; then
    echo "ARRIVED $b is not in $SHORT, the commit live memory was restored from: it reached the mirror later (a pull), so it is left in place and the next bootstrap copies it into live"
    N_ARR=$((N_ARR+1)); return
  fi
  if [ "$lk" -ne 0 ]; then
    echo "UNKNOWN $b $BWHY: left in place"
    N_UNK=$((N_UNK+1)); return
  fi
  same_as_blob "$m"
  cs=$?
  if [ "$cs" -eq 2 ]; then
    echo "UNKNOWN $b could not be compared with its blob at $SHORT: left in place"
    N_UNK=$((N_UNK+1)); return
  fi
  if [ "$cs" -eq 1 ]; then
    echo "CONFLICT $b was deleted live here but changed elsewhere since $SHORT: left in place (compare: git diff $SHORT -- $RPREFIX$b; remove it from the mirror by hand if the deletion should win)"
    N_CON=$((N_CON+1)); return
  fi
  rm -f "$m"
  if [ -e "$m" ]; then
    echo "ERROR   $b was deleted live but could not be removed from the mirror"
    N_UNK=$((N_UNK+1)); return
  fi
  echo "DELETED $b was deleted live (restored into live at $SHORT, unchanged since): removed from the mirror. Recover: git show $RSHA:$RPREFIX$b"
  N_DEL=$((N_DEL+1))
}

if [ -n "$MIRROR" ]; then
  echo
  echo "== MIRROR SYNC ($MEMDIR -> $MIRROR) =="
  if [ ! -d "$MIRROR" ]; then
    echo "mirror dir does not exist: $MIRROR (create it first; nothing copied)"
  else
    COPIED=0
    LEFT=""      # /<note>/ for each note the direction check left as is (CONFLICT, UNKNOWN)
    D_SYN=0; D_TOL=0; D_CON=0; D_UNK=0; D_BLIND=0
    for f in "$MEMDIR"/*.md; do
      [ -f "$f" ] || continue
      b=$(basename "$f")
      cmp -s "$f" "$MIRROR/$b" 2>/dev/null && continue
      if [ -f "$MIRROR/$b" ] && have_restore_point; then
        direction "$f" "$MIRROR/$b" "$b"
        continue
      fi
      # live-only, or both differ with no usable restore commit: live -> mirror, as before
      [ -f "$MIRROR/$b" ] && D_BLIND=$((D_BLIND+1))
      if cp "$f" "$MIRROR/$b" && cmp -s "$f" "$MIRROR/$b"; then
        echo "SYNCED  $b"
        COPIED=$((COPIED+1))
      else
        echo "ERROR   $b could not be copied live -> mirror"
      fi
    done
    if [ "$D_BLIND" -gt 0 ]; then
      echo "NOT-RUN direction check: $WHY. The $D_BLIND note(s) above that differ live and in the mirror were copied live -> mirror without asking which side is newer (a mirror edit since then is overwritten: check git diff before committing)."
    fi
    if [ $((D_SYN+D_TOL+D_CON+D_UNK)) -gt 0 ]; then
      echo "direction check (live restored from $SHORT): $D_SYN copied live -> mirror, $D_TOL copied mirror -> live, $D_CON conflict(s), $D_UNK unknown"
    fi
    [ "$COPIED" -eq 0 ] && [ -z "$LEFT" ] && echo "(already in parity — nothing copied)"
    # With a usable restore point, every note found equal below is recorded as its new base,
    # including one that was equal before this run (a CONFLICT resolved by hand); nothing
    # is recorded without one.
    have_restore_point && hash_mirror_notes
    BAD=0
    SB_IN=""     # /<note>/ for each note found equal live and in the mirror
    for f in "$MEMDIR"/*.md; do
      [ -f "$f" ] || continue
      b=$(basename "$f")
      case "$LEFT" in *"/$b/"*) continue ;; esac
      if cmp -s "$f" "$MIRROR/$b"; then
        SB_IN="$SB_IN/$b/"
      else
        echo "PARITY-FAIL $b"; BAD=1
      fi
    done
    [ "$RP" = ok ] && record_bases
    # Mirror-only files: a deletion in live, or a file that reached the mirror after live
    # was last restored from it? Only the restore commit can tell them apart (pass 3 above).
    NONLY=0
    for m in "$MIRROR"/*.md; do
      [ -f "$m" ] || continue
      [ -f "$MEMDIR/$(basename "$m")" ] || NONLY=$((NONLY+1))
    done
    if [ "$NONLY" -gt 0 ]; then
      if have_restore_point; then
        N_DEL=0; N_ARR=0; N_CON=0; N_UNK=0
        for m in "$MIRROR"/*.md; do
          [ -f "$m" ] || continue
          b=$(basename "$m")
          [ -f "$MEMDIR/$b" ] || classify "$m" "$b"
        done
        echo "deletion check (live restored from $SHORT): $N_DEL removed, $N_ARR arrived later, $N_CON conflict(s), $N_UNK unknown"
      else
        for m in "$MIRROR"/*.md; do
          [ -f "$m" ] || continue
          b=$(basename "$m")
          [ -f "$MEMDIR/$b" ] || echo "STRAY   $b exists only in the mirror (deleted live? remove by hand if intended)"
        done
        echo "NOT-RUN deletion check: $WHY. The STRAY file(s) above are left in place."
      fi
    fi
    check_index_coverage
    if [ "$BAD" -eq 0 ]; then
      if [ -n "$LEFT" ]; then
        echo "parity: NOT YET -- every other note is in parity; the note(s) named CONFLICT or UNKNOWN above still differ live and in the mirror (left as is)"
      elif [ "$INDEX_BAD" -ne 0 ]; then
        echo "parity: FAIL -- MEMORY.md index coverage incomplete (see LOST-INDEX / UNINDEXED above)"
      else
        echo "parity: OK"
      fi
    fi
  fi
else
  check_index_coverage
fi

echo
echo "== DONE =="
echo "If memory files get written AFTER this run (the auto-memory normalizer re-adds trailing"
echo "whitespace on every write), re-run this before the wrap commit — it is idempotent."
exit "$INDEX_BAD"
