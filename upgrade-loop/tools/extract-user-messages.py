"""Transcript-mining campaign, stage 1: mechanical extraction.

Shrinks ~1.2GB of session JSONL into per-project digests of what the USER
actually typed (corrections live there), plus a per-session slash-command
trace (workflow signal). Tool results, system reminders, command stdout,
and sidechain (subagent) traffic are noise and are dropped.

User text reaches a session file on two carriers, and each delivery is on one of them:
  type: user    typed at an idle prompt, or queued and delivered when the next turn starts
  attachment    {"attachment": {"type": "queued_command", "prompt": ...}}, typed while a turn
                runs and absorbed mid-turn. It never reappears as a type: user record, and
                mid-turn messages are where redirects and corrections cluster.
queue-operation records sit beside both and are bookkeeping, never a source: read as one they
would repeat nearly every queued message. Nothing dedupes on text, so the same words typed twice
stay twice. Shapes measured by tests/test-extract-user-messages.py in the source repo (not
published).

Output: extracts/<project>.md + manifest.json, beside this script (the digests quote what the user
typed: keep that folder out of any commit; this folder's .gitignore does).
Re-runnable; overwrites extracts. Top-level session files only.

It takes no arguments. --help prints this and exits 0, and anything else on the command line
exits 2; neither writes or overwrites a digest.
"""
import argparse
import json, os, re, glob, collections, sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

ROOT = os.path.expanduser("~/.claude/projects")
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "extracts")
TRUNC_AT = 2000      # messages longer than this get truncated...
TRUNC_TO = 1500      # ...to this many chars (head carries the intent)
CMD_RE = re.compile(r"<command-name>(/?[^<]+)</command-name>")

# Harness and peer traffic delivered through the user's carriers: never the user's words.
MACHINE_PREFIXES = ("<task-notification", "<cross-session-message", "<agent-message")

NOISE_PREFIXES = (
    "<command-name>", "<command-message>", "<local-command-stdout>",
    "<system-reminder>", "Caveat: The messages below",
    "Base directory for this skill:",   # skill bodies arrive as user-role messages
) + MACHINE_PREFIXES

# Anchored to a line start, where the harness writes a block: the opening literal can also be the
# user's own text, and a paired strip starting there would delete the words up to the next closer.
REMINDER_RE = re.compile(r"^[ \t]*(?:<system-reminder>.*?</system-reminder>[ \t]*)+",
                         re.DOTALL | re.MULTILINE)

def user_text_blocks(msg):
    """Yield human-typed text from a user message; skip tool_result/noise."""
    content = msg.get("content")
    if isinstance(content, str):
        yield content
        return
    if isinstance(content, list):
        for block in content:
            if isinstance(block, dict) and block.get("type") == "text":
                yield block.get("text", "")

def marked_machine(fields):
    """True when a record says the user did not type it: isMeta, or an origin other than human.

    Measured on type: user records 2026-11-04: 535 reached a digest with this mark, among them peer
    messages (their tag sits behind an opening sentence, so the text layer misses it), image notes,
    Stop hook text and workflow bodies. A record with no mark is read.
    """
    origin = fields.get("origin")
    return bool(fields.get("isMeta")) or (isinstance(origin, dict) and origin.get("kind") not in (None, "human"))

def queued_user_texts(obj):
    """The user's words in one transcript record, if it is a queued_command attachment.

    Reminder blocks come out here, before clean() sees the text: clean() drops a text that opens
    with a reminder, which is right for a type: user record (what follows is machine text) and
    would lose the user's words here. An unmarked record is read: the record layer drops only
    what it positively marks as machine, and the text layer in NOISE_PREFIXES catches the rest.
    """
    att = obj.get("attachment")
    if obj.get("isSidechain") or not isinstance(att, dict) or att.get("type") != "queued_command":
        return []
    if att.get("commandMode") == "task-notification":
        return []
    if marked_machine(att):
        return []
    prompt = att.get("prompt")
    if isinstance(prompt, str):
        blocks = [prompt]
    elif isinstance(prompt, list):
        blocks = [b["text"] for b in prompt if isinstance(b, dict) and b.get("type") == "text"
                  and isinstance(b.get("text"), str)]
    else:
        return []
    # One attachment is one message, however many text blocks carry it.
    text = "\n".join(filter(None, (REMINDER_RE.sub("", b).strip() for b in blocks)))
    return [text] if text else []

def clean(text):
    text = text.strip()
    if not text:
        return None
    if any(text.startswith(p) for p in NOISE_PREFIXES):
        return None
    # strip an embedded system-reminder block but keep what surrounds it
    if "<system-reminder>" in text:
        text = REMINDER_RE.sub("", text).strip()
        if not text:
            return None
    if len(text) > TRUNC_AT:
        text = text[:TRUNC_TO] + f" ...[TRUNCATED {len(text)} chars total]"
    return text

def parse_args(argv):
    """Exit before anything is written: 0 after printing the usage for -h / --help, 2 for any other argument.

    Without this the script ignored its command line, so `--help` re-ran the extraction and overwrote extracts/."""
    ap = argparse.ArgumentParser(prog="extract-user-messages.py", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    return ap.parse_args(list(argv))

def main(argv=()):
    parse_args(argv)
    os.makedirs(OUT, exist_ok=True)
    manifest = []
    for proj_dir in sorted(glob.glob(os.path.join(ROOT, "*"))):
        if not os.path.isdir(proj_dir):
            continue
        proj = os.path.basename(proj_dir)
        sessions = []
        cwds = collections.Counter()
        for path in sorted(glob.glob(os.path.join(proj_dir, "*.jsonl"))):
            sid = os.path.basename(path)[:-6]
            entries, commands = [], []
            first_ts = None
            try:
                with open(path, encoding="utf-8", errors="replace") as f:
                    for line in f:
                        if "<command-name>" in line:
                            for m in CMD_RE.findall(line):
                                if not m.strip().startswith("/clear"):
                                    commands.append(m.strip())
                        if ('"type":"user"' not in line and '"type": "user"' not in line
                                and '"queued_command"' not in line):
                            continue
                        try:
                            obj = json.loads(line)
                        except Exception:
                            continue
                        if obj.get("type") == "attachment":
                            ts = (obj.get("timestamp") or "")[:16]
                            for raw in queued_user_texts(obj):
                                text = clean(raw)
                                if text:
                                    first_ts = first_ts or ts
                                    entries.append((ts, "USER (queued)", text))
                            continue
                        if obj.get("type") != "user" or obj.get("isSidechain"):
                            continue
                        if obj.get("cwd"):
                            cwds[obj["cwd"]] += 1
                        msg = obj.get("message") or {}
                        if msg.get("role") != "user":
                            continue
                        ts = (obj.get("timestamp") or "")[:16]
                        first_ts = first_ts or ts
                        if marked_machine(obj):
                            continue
                        for raw in user_text_blocks(msg):
                            text = clean(raw)
                            if text:
                                tag = ("USER (interrupt)"
                                       if "[Request interrupted" in text else "USER")
                                entries.append((ts, tag, text))
            except Exception as e:
                print(f"ERR {path}: {e}", file=sys.stderr)
                continue
            if entries:
                sessions.append((first_ts or "?", sid, commands, entries))
        if not sessions:
            continue
        sessions.sort()
        out_path = os.path.join(OUT, proj + ".md")
        n_msgs = 0
        with open(out_path, "w", encoding="utf-8", newline="") as out:
            out.write(f"# {proj} — user-message digest "
                      f"({len(sessions)} sessions)\n")
            for first_ts, sid, commands, entries in sessions:
                out.write(f"\n## session {sid[:8]} — {first_ts}\n")
                if commands:
                    out.write("COMMANDS: " + " -> ".join(commands) + "\n")
                for ts, tag, text in entries:
                    out.write(f"\n[{ts}] {tag}:\n{text}\n")
                    n_msgs += 1
        manifest.append({
            "project": proj,
            "sessions": len(sessions),
            "messages": n_msgs,
            "digest": out_path,
            "bytes": os.path.getsize(out_path),
            "cwd": cwds.most_common(1)[0][0] if cwds else None,
            "memory_dir": os.path.join(ROOT, proj, "memory"),
            "has_memory": os.path.isdir(os.path.join(ROOT, proj, "memory")),
        })
    with open(os.path.join(OUT, "manifest.json"), "w", encoding="utf-8", newline="") as f:
        json.dump(manifest, f, indent=2)
    for m in manifest:
        print(f"{m['sessions']:4d} sess {m['messages']:5d} msgs "
              f"{m['bytes']//1024:6d}KB  {m['project']}")
    print(f"\nmanifest: {os.path.join(OUT, 'manifest.json')}")

if __name__ == "__main__":
    main(sys.argv[1:])
