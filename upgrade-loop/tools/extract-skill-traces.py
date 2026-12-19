"""Skill-trace extraction — stage 1 of the 2026-07-04 skill-performance audit.

Sibling of extract-user-messages.py (June campaign). Differences:
 - WINDOW: only events whose own timestamp is on or after SINCE (post-June-harvest
   material), by transcript_window.py: a session resumed after weeks rewrites its
   file's mtime, and its older events stay out. A session with no event in the
   window is left out.
 - SIGNAL: interleaves skill/command/tool events with user messages so miners
   can judge skill performance (invocation -> behavior -> user reaction), not
   just mine corrections:
     SKILL-BODY  a skill's body injected (Skill tool or proactive fire)
     SKILL       explicit Skill tool_use (name + args)
     CMD         user-typed slash command
     SH          Bash/PowerShell tool_use (description | command head)
     WORKFLOW    Workflow tool_use (name/scriptPath)
     AGENT       Agent tool_use (type + description)
     USER        human-typed text (same cleaning as the June extractor), with messages
                 typed mid-turn tagged USER (queued) by the same reader
 - Per-session model census (opus vs fable vs haiku...) in the header.

Output: skill-traces/<project>[-partN].md + manifest.json, beside this script (the digests quote
what the user typed: keep that folder out of any commit; this folder's .gitignore does).
Re-runnable; overwrites. Top-level session files only (sidechains dropped).
"""
import json, os, re, glob, sys, collections, datetime
import importlib.util

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

HERE = os.path.dirname(os.path.abspath(__file__))

def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod

# The queued-prompt reader and the machine-traffic rules, imported, never retyped (G#415).
eum = _load("extract_user_messages", os.path.join(HERE, "extract-user-messages.py"))
if HERE not in sys.path:
    sys.path.append(HERE)
import transcript_window  # noqa: E402  (the shared event-time window, beside this file)

ROOT = os.path.expanduser("~/.claude/projects")
OUT = os.path.join(HERE, "skill-traces")
SINCE = "2026-06-10"            # window start (local day), on each event's own timestamp
# The session running the audit, left out of its own traces: session ids, comma-separated.
EXCLUDE_SESSIONS = {s.strip() for s in os.environ.get("SKILL_TRACES_EXCLUDE_SESSIONS", "").split(",") if s.strip()}
TRUNC_AT, TRUNC_TO = 2000, 1500
SPLIT_AT = 200_000              # split digests at session boundaries past this
CMD_RE = re.compile(r"<command-name>(/?[^<]+)</command-name>")
SKILL_DIR_RE = re.compile(r"Base directory for this skill:\s*\S*[\\/]skills[\\/]([A-Za-z0-9_-]+)")

NOISE_PREFIXES = (
    "<command-name>", "<command-message>", "<local-command-stdout>",
    "<system-reminder>", "Caveat: The messages below",
) + eum.MACHINE_PREFIXES

def user_text_blocks(msg):
    content = msg.get("content")
    if isinstance(content, str):
        yield content
        return
    if isinstance(content, list):
        for block in content:
            if isinstance(block, dict) and block.get("type") == "text":
                yield block.get("text", "")

def clean(text):
    text = text.strip()
    if not text:
        return None
    if any(text.startswith(p) for p in NOISE_PREFIXES):
        return None
    if text.startswith("Base directory for this skill:"):
        return None  # handled separately as SKILL-BODY marker
    if "<system-reminder>" in text:
        text = eum.REMINDER_RE.sub("", text).strip()
        if not text:
            return None
    if len(text) > TRUNC_AT:
        text = text[:TRUNC_TO] + f" ...[TRUNCATED {len(text)} chars total]"
    return text

def short_model(m):
    return (m or "?").replace("claude-", "").replace("-20251001", "")

def main():
    os.makedirs(OUT, exist_ok=True)
    manifest = []
    window = transcript_window.Window(datetime.datetime.strptime(SINCE, "%Y-%m-%d").timestamp())
    for proj_dir in sorted(glob.glob(os.path.join(ROOT, "*"))):
        if not os.path.isdir(proj_dir):
            continue
        proj = os.path.basename(proj_dir)
        sessions = []
        for path in sorted(glob.glob(os.path.join(proj_dir, "*.jsonl"))):
            sid = os.path.basename(path)[:-6]
            if sid in EXCLUDE_SESSIONS:
                continue
            if not window.file_may_hold(path):
                continue
            mdate = datetime.date.fromtimestamp(os.path.getmtime(path)).isoformat()
            clock = window.clock(path)
            entries, commands = [], []
            models = collections.Counter()
            first_ts = None
            try:
                with open(path, encoding="utf-8", errors="replace") as f:
                    for line in f:
                        parsed = clock.see_line(line)   # every line: undated ones carry its time
                        if not clock.admits():
                            continue
                        if "<command-name>" in line:
                            for m in CMD_RE.findall(line):
                                if not m.strip().startswith("/clear"):
                                    commands.append(m.strip())
                        is_user = '"type":"user"' in line or '"type": "user"' in line
                        is_asst = '"type":"assistant"' in line or '"type": "assistant"' in line
                        is_queued = '"queued_command"' in line
                        if not (is_user or is_asst or is_queued):
                            continue
                        try:
                            obj = parsed if parsed is not None else json.loads(line)
                        except Exception:
                            continue
                        if obj.get("isSidechain"):
                            continue
                        ts = (obj.get("timestamp") or "")[:16]
                        msg = obj.get("message") or {}
                        if obj.get("type") == "attachment":
                            for raw in eum.queued_user_texts(obj):
                                text = clean(raw)
                                if text:
                                    first_ts = first_ts or ts
                                    entries.append((ts, "USER (queued)", text))
                        elif obj.get("type") == "user" and msg.get("role") == "user":
                            first_ts = first_ts or ts
                            for raw in user_text_blocks(msg):
                                m = SKILL_DIR_RE.search(raw[:200])
                                if m and raw.strip().startswith("Base directory for this skill:"):
                                    entries.append((ts, "SKILL-BODY", m.group(1)))
                                    continue
                                if eum.marked_machine(obj):
                                    continue
                                text = clean(raw)
                                if text:
                                    tag = ("USER (interrupt)"
                                           if "[Request interrupted" in text else "USER")
                                    entries.append((ts, tag, text))
                        elif obj.get("type") == "assistant":
                            mdl = msg.get("model")
                            if mdl:
                                models[short_model(mdl)] += 1
                            for block in msg.get("content") or []:
                                if not (isinstance(block, dict)
                                        and block.get("type") == "tool_use"):
                                    continue
                                name = block.get("name", "")
                                inp = block.get("input") or {}
                                if name == "Skill":
                                    entries.append((ts, "SKILL",
                                        f"{inp.get('skill')} args={str(inp.get('args', ''))[:60]}"))
                                elif name in ("Bash", "PowerShell"):
                                    d = " ".join((inp.get("description") or "").split())[:70]
                                    c = " ".join((inp.get("command") or "").split())[:90]
                                    entries.append((ts, "SH", f"{d} | {c}"))
                                elif name == "Workflow":
                                    nm = inp.get("name") or inp.get("scriptPath") or "inline-script"
                                    entries.append((ts, "WORKFLOW", str(nm)[:90]))
                                elif name == "Agent":
                                    entries.append((ts, "AGENT",
                                        f"{inp.get('subagent_type', 'gp')}: {str(inp.get('description', ''))[:70]}"))
            except Exception as e:
                print(f"ERR {path}: {e}", file=sys.stderr)
                continue
            if entries:
                sessions.append((first_ts or mdate, sid, mdate, commands, models, entries))
        if not sessions:
            continue
        sessions.sort()
        # render sessions, splitting at boundaries past SPLIT_AT
        parts, cur, cur_bytes = [], [], 0
        for sess in sessions:
            first_ts, sid, mdate, commands, models, entries = sess
            buf = [f"\n## session {sid[:8]} — {first_ts} (last activity {mdate})"]
            if models:
                buf.append("MODELS: " + ", ".join(f"{k}×{v}" for k, v in models.most_common()))
            if commands:
                buf.append("CMDS: " + " -> ".join(commands))
            for ts, tag, text in entries:
                if tag in ("USER", "USER (interrupt)", "USER (queued)"):
                    buf.append(f"\n[{ts}] {tag}:\n{text}")
                else:
                    buf.append(f"[{ts}] {tag}: {text}")
            blob = "\n".join(buf) + "\n"
            if cur and cur_bytes + len(blob) > SPLIT_AT:
                parts.append(cur)
                cur, cur_bytes = [], 0
            cur.append(blob)
            cur_bytes += len(blob)
        if cur:
            parts.append(cur)
        n_msgs = sum(len(e) for _, _, _, _, _, e in sessions)
        out_files = []
        for i, part in enumerate(parts):
            suffix = f"-part{i+1}" if len(parts) > 1 else ""
            out_path = os.path.join(OUT, f"{proj}{suffix}.md")
            with open(out_path, "w", encoding="utf-8", newline="") as out:
                out.write(f"# {proj} — skill-trace digest "
                          f"({len(sessions)} sessions in window >= {SINCE}"
                          f"{f', part {i+1}/{len(parts)}' if len(parts) > 1 else ''})\n")
                out.writelines(part)
            out_files.append({"path": out_path,
                              "bytes": os.path.getsize(out_path)})
        manifest.append({
            "project": proj,
            "sessions": len(sessions),
            "events": n_msgs,
            "files": out_files,
        })
    with open(os.path.join(OUT, "manifest.json"), "w", encoding="utf-8", newline="") as f:
        json.dump(manifest, f, indent=2)
    for m in manifest:
        sizes = " + ".join(f"{f['bytes']//1024}KB" for f in m["files"])
        print(f"{m['sessions']:4d} sess {m['events']:6d} events  {sizes:>16s}  {m['project']}")
    print(f"\nmanifest: {os.path.join(OUT, 'manifest.json')}")

if __name__ == "__main__":
    main()
