#!/usr/bin/env python
"""edit-guard.py -- the U3 PreToolUse hook for the Edit, MultiEdit and Write tools
(matcher `Edit|MultiEdit|Write`, MATCHER below).

bash-guard.py's sibling on the same card module (guard_cards.EDIT_CARDS):
  owner-grants-file         Edit, MultiEdit and Write, deny. The user's own list of allowed MCP
                            tools (mcp-owner-grants.json, anywhere) and the live read list
                            (.claude/mcp-read-allowlist.json) are the user's to change, in their
                            own terminal; the committed copy of the read list stays editable.
  edit-trailing-join        Edit/MultiEdit only. The Edit tool strips trailing whitespace
                            from new_string in non-markdown files, and the hook receives
                            new_string already trimmed, so an old_string ending in a space
                            beside a new_string that does not end in it joins the next word
                            ("Life.Don't"). The card reads the file and judges each edit.
  edit-tail-join            Edit/MultiEdit only, any file type. An empty new_string also
                            deletes the line break after old_string, so removing the tail
                            of a line joins the next line on (a website project 2026-11-12). The
                            card reads the file as the tool does (CRLF as LF) and advances
                            a MultiEdit as the tool does.
  playwright-route-default  Write, Edit and MultiEdit of a .py. A Playwright route handler
                            that cannot take (route, request): a defaulted second parameter
                            gets the Request, a keyword-only default raises TypeError
                            (UPGRADE-QUEUE 2026-10-14; Write since 2026-10-18, because both
                            measured incidents were new files -- G#86).

Same contract as bash-guard: a deny is JSON (`permissionDecision: deny`, exit 0), a warn
is additionalContext, a log hit prints nothing; every verdict is one metadata-only line in
~/.claude/run/rule-events/<session>.jsonl (never the file, the edit text or the content).
Fail OPEN: a card that raises is logged as `card-error`; any other error, and a missing
guard_cards.py / hooklib.py, exits 0 with nothing on stdout. The other cards ship `log`; the
replay arms them.

Fast path: a Write whose path does not end in WRITE_SUFFIXES and has no OWNER_MARK in it, nor
in the path it resolves to, is judged by no card, so the hook exits before importing the card
module (about half of a full run's cost; measured in the commit that added Write). Anything it
cannot read falls through to the full path.

Test knobs, honoured only with EDIT_GUARD_TEST=1: EDIT_GUARD_TEST_RAISE=<card_id>,
EDIT_GUARD_TEST_MODES=card:mode,...
ASCII-only (project hook rule).
"""
import json
import os
import re
import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

HOOK = "edit-guard"
# settings.example.json wires exactly this; the central tooling repo's test pins it to
# guard_cards.EDIT_GUARD_TOOLS and to the bootstrap script's wiring.
MATCHER = "Edit|MultiEdit|Write"
# The only suffixes a Write card judges; pinned equal to guard_cards.PW_ROUTE_SUFFIXES.
WRITE_SUFFIXES = (".py",)
# In every spelling of the two names owner-grants-file judges, 8.3 short names included.
OWNER_MARK = "mcp-"
POST_NON_ASCII_CARD = "edit-non-ascii"
POST_TOOLS = ("Write", "Edit", "MultiEdit")
POST_EDIT_TOOLS = ("Edit", "MultiEdit")
POST_READ_LIMIT = 4 * 1024 * 1024
POST_CHUNK_SIZE = 64 * 1024
POST_STREAM_MAX_EDITS = 64
POST_STREAM_MAX_WINDOW = POST_READ_LIMIT
POST_STREAM_STEP_CAP = 512 * 1024
POST_PRIOR_YES = "yes"
POST_PRIOR_NO = "no"
POST_PRIOR_UNKNOWN = "unknown"
POST_MAX_LINES = 5
POST_MAX_LINE_TOKENS = 4
_POSIX_DRIVE_RE = re.compile(r"^/([a-zA-Z])(?=/|$)")
_U_ESC_RE = re.compile(r"\\u([0-9a-fA-F]{4})")


def write_skips(raw):
    """True for a PreToolUse Write of a path no Write card judges, by its own name and by the
    name it resolves to through links (about 0.1 ms). Decided before the card module is
    imported; any doubt (unparsable stdin, a missing field, or PostToolUse) answers False."""
    try:
        p = json.loads(raw.decode("utf-8", errors="replace").lstrip("\ufeff"))
        if p.get("hook_event_name") == "PostToolUse":
            return False
        ti = p.get("tool_input")
        path = ti.get("file_path") if isinstance(ti, dict) else None
        return (p.get("tool_name") == "Write" and isinstance(path, str)
                and not path.lower().endswith(WRITE_SUFFIXES)
                and OWNER_MARK not in path.lower()
                and OWNER_MARK not in os.path.realpath(path).lower())
    except Exception:  # noqa: BLE001 -- any doubt goes to the full path
        return False


def _native_path(path):
    if path and os.name == "nt":
        return _POSIX_DRIVE_RE.sub(lambda m: m.group(1).upper() + ":", path)
    return path


def _resolve_path(path, cwd):
    path = _native_path(path)
    if not os.path.isabs(path) and cwd:
        path = os.path.join(_native_path(cwd), path)
    return path


def _utf8_trailing_incomplete(buf):
    """Split (ready, carry) at a non-EOF chunk boundary so a multi-byte UTF-8 sequence is
    never split across chunks."""
    n = len(buf)
    if n == 0 or buf[n - 1] < 0x80:
        return buf, b""
    k = n - 1
    limit = max(0, n - 4)
    while k > limit and 0x80 <= buf[k] <= 0xBF:
        k -= 1
    b0 = buf[k]
    need = 2 if 0xC2 <= b0 <= 0xDF else (3 if 0xE0 <= b0 <= 0xEF else (
        4 if 0xF0 <= b0 <= 0xF4 else 0))
    if need and (n - k) < need:
        return buf[:k], buf[k:]
    return buf, b""


def _scan_non_ascii_segment(raw_line, tokens, keep_tokens):
    """Scan one line segment for bytes >= 0x80. Returns (non_ascii_bytes, token_count)."""
    try:
        raw_line.decode("ascii")
        return 0, 0
    except UnicodeDecodeError:
        pass
    added_bytes = 0
    added_tokens = 0
    i = 0
    n = len(raw_line)
    while i < n:
        b0 = raw_line[i]
        if b0 < 0x80:
            i += 1
            continue
        step = 2 if 0xC2 <= b0 <= 0xDF else (3 if 0xE0 <= b0 <= 0xEF else (
            4 if 0xF0 <= b0 <= 0xF4 else 0))
        chunk = raw_line[i:i + step] if step else b""
        decoded = None
        if step and len(chunk) == step:
            try:
                ch = chunk.decode("utf-8")
                if len(ch) == 1 and ord(ch) >= 0x80:
                    decoded = ch
            except UnicodeDecodeError:
                decoded = None
        if decoded is not None:
            if keep_tokens and len(tokens) < POST_MAX_LINE_TOKENS:
                hx = " ".join("%02x" % b for b in chunk)
                tokens.append("U+%04X (%s)" % (ord(decoded), hx))
            added_bytes += step
            added_tokens += 1
            i += step
        else:
            if keep_tokens and len(tokens) < POST_MAX_LINE_TOKENS:
                tokens.append("0x%02x" % b0)
            added_bytes += 1
            added_tokens += 1
            i += 1
    return added_bytes, added_tokens


def _scan_non_ascii_stream(fh):
    """Stream raw file bytes in bounded POST_CHUNK_SIZE chunks until EOF for any byte >= 0x80.
    Returns None when pure ASCII, else (total_bytes, total_lines, hit_lines) with at most
    POST_MAX_LINES entries in hit_lines."""
    lineno = 1
    total_bytes = 0
    total_lines = 0
    hit_lines = []
    cur_hit = False
    cur_tokens = []
    cur_ntok = 0
    carry = b""
    while True:
        raw_chunk = fh.read(POST_CHUNK_SIZE)
        eof = raw_chunk == b""
        if eof and not carry:
            if cur_hit:
                total_lines += 1
                if len(hit_lines) < POST_MAX_LINES:
                    hit_lines.append((lineno, cur_tokens, cur_ntok))
            break
        buf = carry + raw_chunk
        carry = b""
        try:
            buf.decode("ascii")
            ascii_ok = True
        except UnicodeDecodeError:
            ascii_ok = False
        if ascii_ok:
            if b"\n" in buf:
                if cur_hit:
                    total_lines += 1
                    if len(hit_lines) < POST_MAX_LINES:
                        hit_lines.append((lineno, cur_tokens, cur_ntok))
                    cur_hit = False
                    cur_tokens = []
                    cur_ntok = 0
                lineno += buf.count(b"\n")
            if eof:
                if cur_hit:
                    total_lines += 1
                    if len(hit_lines) < POST_MAX_LINES:
                        hit_lines.append((lineno, cur_tokens, cur_ntok))
                break
            continue
        if not eof:
            buf, carry = _utf8_trailing_incomplete(buf)
        segs = buf.split(b"\n")
        last = len(segs) - 1
        for idx, seg in enumerate(segs):
            if seg:
                b_cnt, t_cnt = _scan_non_ascii_segment(
                    seg, cur_tokens, len(hit_lines) < POST_MAX_LINES)
                if b_cnt:
                    cur_hit = True
                    total_bytes += b_cnt
                    cur_ntok += t_cnt
            if idx < last:
                if cur_hit:
                    total_lines += 1
                    if len(hit_lines) < POST_MAX_LINES:
                        hit_lines.append((lineno, cur_tokens, cur_ntok))
                    cur_hit = False
                    cur_tokens = []
                    cur_ntok = 0
                lineno += 1
        if eof:
            if cur_hit:
                total_lines += 1
                if len(hit_lines) < POST_MAX_LINES:
                    hit_lines.append((lineno, cur_tokens, cur_ntok))
            break
    if total_bytes == 0:
        return None
    return total_bytes, total_lines, hit_lines


def scan_non_ascii_file(disk_path):
    """Stream the complete file at `disk_path` for any byte >= 0x80."""
    with open(disk_path, "rb") as fh:
        return _scan_non_ascii_stream(fh)


def scan_non_ascii_bytes(data):
    """Scan raw file bytes for any byte >= 0x80. Returns None when pure ASCII, else
    (total_bytes, total_lines, [(lineno, shown_tokens, total_tokens), ...])."""
    import io
    return _scan_non_ascii_stream(io.BytesIO(data))


def _file_untouched_lines_ascii(disk_path, added):
    """Stream the complete file in POST_CHUNK_SIZE chunks; return True iff every byte on
    every 1-based line NOT in `added` is pure ASCII."""
    lineno = 1
    with open(disk_path, "rb") as fh:
        while True:
            chunk = fh.read(POST_CHUNK_SIZE)
            if not chunk:
                return True
            try:
                chunk.decode("ascii")
                lineno += chunk.count(b"\n")
                continue
            except UnicodeDecodeError:
                pass
            segs = chunk.split(b"\n")
            last = len(segs) - 1
            for idx, seg in enumerate(segs):
                if lineno not in added:
                    try:
                        seg.decode("ascii")
                    except UnicodeDecodeError:
                        return False
                if idx < last:
                    lineno += 1


def _decode_u_escapes(text):
    """Decode literal \\uXXXX escapes (pairing UTF-16 surrogates, skipping lone surrogates)."""
    if "\\u" not in text:
        return text
    out = []
    i = 0
    n = len(text)
    while i < n:
        m = _U_ESC_RE.match(text, i)
        if m:
            cp = int(m.group(1), 16)
            if 0xD800 <= cp <= 0xDBFF and i + 6 < n:
                m2 = _U_ESC_RE.match(text, i + 6)
                if m2:
                    cp2 = int(m2.group(1), 16)
                    if 0xDC00 <= cp2 <= 0xDFFF:
                        out.append(chr(0x10000 + ((cp - 0xD800) << 10) + (cp2 - 0xDC00)))
                        i += 12
                        continue
            if not (0xD800 <= cp <= 0xDFFF):
                out.append(chr(cp))
                i += 6
                continue
        out.append(text[i])
        i += 1
    return "".join(out)


def _edit_candidates(new, include_crlf):
    """Return deduplicated [(bytes, use_crlf), ...] candidate encodings of `new`."""
    cands = []
    if "\n" in new:
        if include_crlf:
            cands.append((new.replace("\n", "\r\n").encode("utf-8"), True))
        cands.append((new.encode("utf-8"), False))
    else:
        cands.append((new.encode("utf-8"), bool(include_crlf)))
    decoded = _decode_u_escapes(new)
    if decoded != new:
        if "\n" in decoded:
            if include_crlf:
                cands.append((decoded.replace("\n", "\r\n").encode("utf-8"), True))
            cands.append((decoded.encode("utf-8"), False))
        else:
            cands.append((decoded.encode("utf-8"), bool(include_crlf)))
    out = []
    seen = set()
    for nb, use_crlf in cands:
        if nb and nb not in seen:
            seen.add(nb)
            out.append((nb, use_crlf))
    return out


def _file_has_crlf(disk_path):
    """Stream the file in bounded chunks; True iff any CRLF byte pair occurs."""
    prev_cr = False
    with open(disk_path, "rb") as fh:
        while True:
            chunk = fh.read(POST_CHUNK_SIZE)
            if not chunk:
                return False
            if (prev_cr and chunk[0] == 0x0A) or b"\r\n" in chunk:
                return True
            prev_cr = chunk[-1] == 0x0D


def _iter_file_chunks(disk_path):
    """Yield raw file bytes in bounded POST_CHUNK_SIZE chunks until EOF."""
    with open(disk_path, "rb") as fh:
        while True:
            chunk = fh.read(POST_CHUNK_SIZE)
            if not chunk:
                return
            yield chunk


def _iter_replace_stream(chunks, needle, repl, replace_all, state):
    """Stream `chunks`, replacing `needle` with `repl` (first match unless `replace_all`).
    Supports arbitrary `len(needle)` with O(len(needle) + POST_STREAM_STEP_CAP) buffer."""
    try:
        L = len(needle)
        if L == 0:
            for chunk in chunks:
                if chunk:
                    yield chunk
            return
        keep = L - 1
        step = max(POST_CHUNK_SIZE, min(L, POST_STREAM_STEP_CAP))
        threshold = L + step
        buf = bytearray()
        matched = False
        for chunk in chunks:
            if not chunk:
                continue
            if matched and not replace_all:
                if buf:
                    yield bytes(buf)
                    buf.clear()
                yield chunk
                continue
            buf.extend(chunk)
            if len(buf) < threshold:
                continue
            off = 0
            out = []
            out_bytes = 0
            while len(buf) - off >= L:
                pos = buf.find(needle, off)
                if pos < 0:
                    break
                if pos > off:
                    piece = bytes(buf[off:pos])
                    out.append(piece)
                    out_bytes += len(piece)
                if repl:
                    out.append(repl)
                    out_bytes += len(repl)
                off = pos + L
                matched = True
                state["matched"] = True
                if not replace_all:
                    break
                if out_bytes >= POST_CHUNK_SIZE:
                    yield b"".join(out)
                    out.clear()
                    out_bytes = 0
            if matched and not replace_all:
                if off < len(buf):
                    out.append(bytes(buf[off:]))
                buf.clear()
                if out:
                    yield b"".join(out)
            else:
                avail = len(buf) - off
                if avail > keep:
                    end = len(buf) - keep
                    out.append(bytes(buf[off:end]))
                    del buf[:end]
                elif off > 0:
                    del buf[:off]
                if out:
                    yield b"".join(out)
        if buf:
            if matched and not replace_all:
                yield bytes(buf)
            else:
                off = 0
                out = []
                out_bytes = 0
                while len(buf) - off >= L:
                    pos = buf.find(needle, off)
                    if pos < 0:
                        break
                    if pos > off:
                        piece = bytes(buf[off:pos])
                        out.append(piece)
                        out_bytes += len(piece)
                    if repl:
                        out.append(repl)
                        out_bytes += len(repl)
                    off = pos + L
                    matched = True
                    state["matched"] = True
                    if not replace_all:
                        break
                    if out_bytes >= POST_CHUNK_SIZE:
                        yield b"".join(out)
                        out.clear()
                        out_bytes = 0
                if off < len(buf):
                    out.append(bytes(buf[off:]))
                if out:
                    yield b"".join(out)
    finally:
        if hasattr(chunks, "close"):
            chunks.close()


def _pick_stream_candidate(stream_factory, candidates):
    """Return the first (nb, use_crlf) in `candidates` that occurs in stream_factory(),
    or None if none match. Scans at most once with bounded buffer."""
    max_len = max(len(nb) for nb, _ in candidates)
    step = max(POST_CHUNK_SIZE, min(max_len, POST_STREAM_STEP_CAP))
    threshold = max_len + step
    keep = max_len - 1
    best = None
    buf = bytearray()
    gen = stream_factory()
    try:
        for chunk in gen:
            if not chunk:
                continue
            buf.extend(chunk)
            if len(buf) < threshold:
                continue
            limit = len(candidates) if best is None else best
            for idx in range(limit):
                if buf.find(candidates[idx][0]) >= 0:
                    best = idx
                    if best == 0:
                        return candidates[0]
                    break
            if len(buf) > keep:
                del buf[:len(buf) - keep]
    finally:
        gen.close()
    if buf:
        limit = len(candidates) if best is None else best
        for idx in range(limit):
            if buf.find(candidates[idx][0]) >= 0:
                best = idx
                break
    return candidates[best] if best is not None else None


def _stream_undo_edits(disk_path, raw_edits):
    """Bounded-memory streaming reverse undo of `raw_edits` for files exceeding
    POST_READ_LIMIT. Handles MultiEdit and replacements larger than POST_CHUNK_SIZE up to
    POST_STREAM_MAX_EDITS active edits and POST_STREAM_MAX_WINDOW combined needle bytes;
    returns POST_PRIOR_UNKNOWN if a streaming safety cap prevents inspection."""
    active = []
    for e in reversed(raw_edits):
        old = e["old_string"]
        new = e["new_string"]
        if new:
            active.append((old, new, bool(e.get("replace_all"))))
    if not active:
        return POST_PRIOR_NO
    any_non_ascii_new = False
    for _old, new, _ra in active:
        if not new.isascii() or not _decode_u_escapes(new).isascii():
            any_non_ascii_new = True
            break
    if not any_non_ascii_new:
        return POST_PRIOR_NO
    if len(active) > POST_STREAM_MAX_EDITS:
        return POST_PRIOR_UNKNOWN
    need_crlf = any("\n" in old or "\n" in new for old, new, _ra in active)
    has_crlf = _file_has_crlf(disk_path) if need_crlf else False
    plans = []
    total_window = 0
    for old, new, replace_all in active:
        cands = _edit_candidates(new, has_crlf)
        if not cands:
            continue
        total_window += max(len(nb) for nb, _ in cands)
        if total_window > POST_STREAM_MAX_WINDOW:
            return POST_PRIOR_UNKNOWN
        plans.append((old, cands, replace_all))
    if not plans:
        return POST_PRIOR_NO

    def make_stage(prev_factory, nb, old_b, replace_all, st):
        return lambda: _iter_replace_stream(prev_factory(), nb, old_b, replace_all, st)

    factory = lambda: _iter_file_chunks(disk_path)
    states = []
    for old, cands, replace_all in plans:
        if len(cands) == 1:
            nb, use_crlf = cands[0]
        else:
            picked = _pick_stream_candidate(factory, cands)
            if picked is None:
                continue
            nb, use_crlf = picked
        old_b = (old.replace("\n", "\r\n").encode("ascii")
                 if (use_crlf and "\n" in old) else old.encode("ascii"))
        st = {"matched": False}
        states.append(st)
        factory = make_stage(factory, nb, old_b, replace_all, st)
    if not states:
        return POST_PRIOR_NO
    for st in states:
        st["matched"] = False
    gen = factory()
    try:
        for chunk in gen:
            if not chunk.isascii():
                return POST_PRIOR_NO
    finally:
        gen.close()
    if not any(st["matched"] for st in states):
        return POST_PRIOR_NO
    return POST_PRIOR_YES


def prior_ascii_status(payload, disk_path):
    """Return POST_PRIOR_YES if an Edit/MultiEdit turned a previously pure-ASCII file into
    non-ASCII, POST_PRIOR_NO if the pre-edit file already had non-ASCII bytes (or edits did
    not introduce them), or POST_PRIOR_UNKNOWN when a >4 MiB minimal payload exceeds the
    bounded streaming undo limits (POST_STREAM_MAX_EDITS / POST_STREAM_MAX_WINDOW)."""
    resp = payload.get("tool_response")
    if not isinstance(resp, dict):
        resp = payload.get("toolUseResult")
    if isinstance(resp, dict):
        orig = resp.get("originalFile")
        if isinstance(orig, str):
            return POST_PRIOR_YES if orig.isascii() else POST_PRIOR_NO
        patch = resp.get("structuredPatch")
        if isinstance(patch, list) and patch:
            added = set()
            for hunk in patch:
                if not isinstance(hunk, dict):
                    return POST_PRIOR_NO
                ln = hunk.get("newStart")
                hlines = hunk.get("lines")
                if not isinstance(ln, int) or not isinstance(hlines, list):
                    return POST_PRIOR_NO
                for hline in hlines:
                    if not isinstance(hline, str) or not hline:
                        continue
                    tag = hline[0]
                    if tag == "-":
                        if not hline[1:].isascii():
                            return POST_PRIOR_NO
                    elif tag == "+":
                        added.add(ln)
                        ln += 1
                    elif tag == " ":
                        ln += 1
            if not added:
                return POST_PRIOR_NO
            return POST_PRIOR_YES if _file_untouched_lines_ascii(disk_path, added) else POST_PRIOR_NO
    ti = payload.get("tool_input")
    if not isinstance(ti, dict):
        return POST_PRIOR_NO
    tool = payload.get("tool_name")
    if tool == "Edit":
        raw_edits = [ti]
    elif tool == "MultiEdit" and isinstance(ti.get("edits"), list):
        raw_edits = [e for e in ti["edits"] if isinstance(e, dict)]
    else:
        return POST_PRIOR_NO
    if not raw_edits:
        return POST_PRIOR_NO
    for e in raw_edits:
        old = e.get("old_string")
        new = e.get("new_string")
        if not isinstance(old, str) or not isinstance(new, str) or not old.isascii():
            return POST_PRIOR_NO
    with open(disk_path, "rb") as fh:
        data = fh.read(POST_READ_LIMIT + 1)
    if len(data) > POST_READ_LIMIT:
        return _stream_undo_edits(disk_path, raw_edits)
    pre = data
    changed = False
    for e in reversed(raw_edits):
        old = e.get("old_string")
        new = e.get("new_string")
        if not new:
            continue
        has_crlf = b"\r\n" in pre
        for nb, use_crlf in _edit_candidates(new, has_crlf):
            if nb and nb in pre:
                old_b = (old.replace("\n", "\r\n").encode("ascii")
                         if (use_crlf and "\n" in old) else old.encode("ascii"))
                pre = pre.replace(nb, old_b) if e.get("replace_all") else pre.replace(nb, old_b, 1)
                changed = True
                break
    if not changed:
        return POST_PRIOR_NO
    return POST_PRIOR_YES if pre.isascii() else POST_PRIOR_NO


def post_non_ascii_message(path, is_ps1, scan, prior=POST_PRIOR_YES):
    total_bytes, total_lines, hit_lines = scan
    name = (os.path.basename(path) or path).encode("ascii", "backslashreplace").decode("ascii")
    parts = []
    for lineno, tokens, ntok in hit_lines[:POST_MAX_LINES]:
        detail = ", ".join(tokens)
        if ntok > len(tokens):
            detail += ", +%d more" % (ntok - len(tokens))
        parts.append("line %d: %s" % (lineno, detail))
    if total_lines > POST_MAX_LINES:
        parts.append("+%d more line(s)" % (total_lines - POST_MAX_LINES))
    where = "; ".join(parts)
    if is_ps1:
        return (
            "[edit-guard] non-ASCII bytes in %s (%d byte(s) on %d line(s): %s). "
            "PowerShell 5.1 reads a .ps1 without a BOM as ANSI; Edit and Write decode typed "
            "\\uXXXX escapes into literal characters. Emit non-ASCII via [char]0xNNNN or "
            "write ASCII escapes with a script."
            % (name, total_bytes, total_lines, where)
        )
    if prior == POST_PRIOR_UNKNOWN:
        return (
            "[edit-guard] non-ASCII bytes in %s (%d byte(s) on %d line(s): %s); "
            "prior pure-ASCII status could not be determined (file exceeds 4 MiB and "
            "minimal payload exceeds streaming undo limit). Edit and Write decode typed "
            "\\uXXXX escapes into literal characters; verify whether non-ASCII bytes "
            "are intended in this file."
            % (name, total_bytes, total_lines, where)
        )
    return (
        "[edit-guard] Edit left non-ASCII bytes in previously pure-ASCII %s "
        "(%d byte(s) on %d line(s): %s). Edit and Write decode typed \\uXXXX escapes into "
        "literal characters; if an ASCII escape was intended, write it with a script that "
        "builds the backslash."
        % (name, total_bytes, total_lines, where)
    )


def log_post_event(payload):
    """One metadata-only rule event for a PostToolUse non-ASCII report; fail-open if hooklib
    is absent or unwritable (never drops the report)."""
    try:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import hooklib
        sid = payload.get("session_id") if isinstance(payload.get("session_id"), str) else ""
        cwd = payload.get("cwd") if isinstance(payload.get("cwd"), str) else ""
        tid = payload.get("tool_use_id") if isinstance(payload.get("tool_use_id"), str) else None
        hooklib.rule_event(sid, cwd, HOOK, POST_NON_ASCII_CARD, "warn", tid or None)
    except Exception:  # noqa: BLE001 -- logging never drops the PostToolUse report
        return


def handle_post_tool_use(raw):
    """Handle PostToolUse Write/Edit/MultiEdit payloads (UPGRADE-NEXT 2026-10-21): key on the
    FILE bytes on disk after the write. Returns True if the payload was a PostToolUse event
    (handled here), False to continue into the PreToolUse path."""
    try:
        payload = json.loads(raw.decode("utf-8", errors="replace").lstrip("\ufeff"))
    except Exception:  # noqa: BLE001 -- malformed stdin falls through to fail-open path
        return False
    if not isinstance(payload, dict) or payload.get("hook_event_name") != "PostToolUse":
        return False
    try:
        tool = payload.get("tool_name")
        if tool not in POST_TOOLS:
            return True
        ti = payload.get("tool_input")
        path = ti.get("file_path") if isinstance(ti, dict) else None
        if not isinstance(path, str) or not path:
            return True
        cwd = payload.get("cwd") if isinstance(payload.get("cwd"), str) else ""
        disk_path = _resolve_path(path, cwd)
        scan = scan_non_ascii_file(disk_path)
        if scan is None:
            return True
        is_ps1 = disk_path.lower().endswith(".ps1")
        if is_ps1:
            prior = None
        else:
            if tool not in POST_EDIT_TOOLS:
                return True
            prior = prior_ascii_status(payload, disk_path)
            if prior == POST_PRIOR_NO:
                return True
        msg = post_non_ascii_message(disk_path, is_ps1, scan, prior)
        sys.stdout.write(json.dumps({"hookSpecificOutput": {
            "hookEventName": "PostToolUse",
            "additionalContext": msg,
        }}) + "\n")
        sys.stdout.flush()
        log_post_event(payload)
    except Exception:  # noqa: BLE001 -- fail OPEN on missing file or any I/O error
        return True
    return True


def main():
    try:
        raw = sys.stdin.buffer.read()
    except Exception:  # noqa: BLE001 -- fail OPEN, see docstring
        return 0
    if write_skips(raw):
        return 0
    if handle_post_tool_use(raw):
        return 0
    try:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import guard_cards
        import io
    except Exception as _exc:  # noqa: BLE001 -- any import failure must fail open
        print("edit-guard: guard_cards.py / hooklib.py could not be imported (%s) -- failing "
              "OPEN, nothing checked; re-run the installer to install them"
              % type(_exc).__name__, file=sys.stderr)
        return 0
    try:
        payload = guard_cards.read_payload(io.BytesIO(raw))
        if payload is None:
            return 0
        tool_input = payload.get("tool_input")
        cwd = payload.get("cwd") if isinstance(payload.get("cwd"), str) else ""
        ctx = guard_cards.EditCtx.from_tool_input(payload.get("tool_name"), tool_input, cwd)
        if ctx is None or (not ctx.edits and ctx.content is None):
            return 0
        raise_card, modes = guard_cards.test_knobs("EDIT_GUARD")
        verdicts = guard_cards.evaluate(ctx, modes=modes, raise_card=raise_card,
                                        cards=guard_cards.EDIT_CARDS)
        guard_cards.log_verdicts(payload, HOOK, verdicts)
        out = guard_cards.reply(verdicts, tool_input)
        if out is not None:
            sys.stdout.write(json.dumps(out) + "\n")
        return 0
    except Exception:  # noqa: BLE001 -- fail OPEN, see docstring
        return 0


if __name__ == "__main__":
    sys.exit(main())
