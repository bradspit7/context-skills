"""Transcript file discovery and the idle-wait classifier used by usage reports."""
import os
import re

IDLE_CMD = re.compile(r"^\s*(echo\s+['\"]?(wait|still|ok|done|\.)|sleep\b|start-sleep\b|timeout\s+/t|true\s*$|:\s*$)", re.I)
IDLE_TOOLS = {"TaskOutput", "BashOutput", "Monitor", "ScheduleWakeup"}


def call_tools(message):
    blocks = message.get("content")
    if not isinstance(blocks, list):
        return
    for block in blocks:
        if isinstance(block, dict) and block.get("type") == "tool_use":
            args = block.get("input")
            command = (args.get("command") or args.get("description")) if isinstance(args, dict) else ""
            yield block.get("name"), str(command or "")[:120]


def is_idle(tools):
    return any(name in IDLE_TOOLS or (name in ("Bash", "PowerShell") and IDLE_CMD.search(command))
               for name, command in tools)


def transcript_files(root, since, project=None, ordered=False):
    """Yield project and JSONL path. Surface directory and metadata read failures."""
    def raise_error(exc):
        raise exc

    order = sorted if ordered else iter
    for name in order(os.listdir(root)):
        folder = os.path.join(root, name)
        if not os.path.isdir(folder) or (project and project not in name):
            continue
        for directory, _, files in os.walk(folder, onerror=raise_error):
            for filename in order(files):
                if filename.endswith(".jsonl"):
                    path = os.path.join(directory, filename)
                    if os.path.getmtime(path) >= since:
                        yield name, path
