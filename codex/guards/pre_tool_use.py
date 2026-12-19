#!/usr/bin/env python
"""Adapt Codex PreToolUse to selected stateless checks. No transcript or event logs."""
import hashlib
import json
import os
from pathlib import Path
import re
import sys
from types import ModuleType

for stream in (sys.stdout, sys.stderr):
    stream.reconfigure(encoding="utf-8", errors="replace")

HERE = Path(__file__).resolve().parent
NETLIFY = frozenset("netlify-" + name + "-services-reader"
                    for name in ("project", "team", "observability", "deploy"))
GSC = frozenset(("list_sites", "search_analytics", "enhanced_search_analytics", "index_inspect"))
# Include the remaining mcp-server-gsc 0.3.0 tools when recognizing renamed servers.
GSC_NAMES = GSC | {"detect_quick_wins", "list_sitemaps", "get_sitemap", "submit_sitemap"}
# From the bundled guard-config.json (configure): the project folders, under the projects root, that may use each
# guarded server, and the Meta Ads server's key in mcp-read-allowlist.json with the pin of its reviewed read list.
SERVERS = ("meta_ads", "netlify", "gsc")
ROOTS = {}
META_ID = None
META_PIN = None
HEADER = re.compile(r"^\*\*\* (?:Update File|Delete File|Add File|Move to): (.+)$", re.M)
MCP_DENY = "Use the canonical MCP server, an approved project and a reviewed read-only tool."
BAD = "Continuity guard could not validate this call. Check the hook installation and input."
WORKTREE = ("Check the new worktree against the intended source commit with "
            "git merge-base --is-ancestor. A remote or default branch may lack local work.")


def unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("duplicate JSON key")
    return result


def parse(raw):
    return json.loads(raw.decode("utf-8-sig"), object_pairs_hook=unique)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def configure(files):
    """Load the reviewed settings. A server it does not list is never reachable through this guard."""
    global ROOTS, META_ID, META_PIN
    cfg = parse(files["guard-config.json"])
    servers = cfg["servers"]
    if not isinstance(servers, dict) or not set(servers) <= set(SERVERS) or not all(
            isinstance(names, list) and names and all(isinstance(n, str) and n for n in names)
            for names in servers.values()):
        raise ValueError("invalid guard config")
    roots = {server: tuple(names) for server, names in servers.items()}
    ROOTS = roots
    meta = cfg.get("meta_ads") or {}
    META_ID = meta.get("server_id") or None
    META_PIN = (meta.get("read_count"), meta.get("read_digest"))
    if "meta_ads" in ROOTS and not (META_ID and isinstance(META_PIN[0], int) and META_PIN[1]):
        raise ValueError("meta_ads needs its server_id and reviewed read pin")


def policy():
    data = (HERE / "manifest.json").read_bytes()
    if digest(data) != HERE.name:
        raise ValueError("manifest mismatch")
    manifest = parse(data)
    files = {}
    for name, expected in manifest["files"].items():
        path = HERE / name
        files[name] = path.read_bytes()
        if path.is_symlink() or digest(files[name]) != expected:
            raise ValueError("guard version mismatch")
    configure(files)
    return Path(manifest["projects"]), files


def shared(files, name):
    """Execute only this release's verified source, independent of timestamp pyc caches."""
    filename = name + ".py"
    module = ModuleType(name)
    module.__file__ = str(HERE / filename)
    sys.modules[name] = module
    exec(compile(files[filename], module.__file__, "exec"), module.__dict__)
    return module


def meta_reads(files):
    names = parse(files["mcp-read-allowlist.json"])["servers"][META_ID]["read_tools"]
    # Review the next list before widening Codex access. Claude's machine grants stay separate.
    if len(set(names)) != META_PIN[0] or digest("\n".join(sorted(names)).encode()) != META_PIN[1]:
        raise ValueError("unreviewed names")
    return names


def in_project(projects, cwd, server):
    path = Path(cwd)
    if not path.is_absolute() or not path.is_dir():
        return False
    actual = path.resolve(strict=True)
    for name in ROOTS[server]:
        root = projects / name
        if root.resolve() != root or not actual.is_relative_to(root):
            continue
        # A checkout nested in another project does not inherit its parent's access.
        while actual != root:
            if (actual / ".git").exists():
                return False
            actual = actual.parent
        return True
    return False


def protected_alias(parts):
    # Accept reads only under their exact canonical names. Match both the old UUID
    # and service-specific tool names when a server is renamed or plugin-namespaced.
    for part in parts:
        token = re.sub("[^a-z0-9]+", "_", part.casefold()).strip("_")
        flat = token.replace("_", "")
        if ((META_ID and META_ID.replace("-", "") in flat) or "metaads" in flat or "facebookads" in flat
                or "netlify" in flat or "searchconsole" in flat or "gsc" in token.split("_")
                or flat.startswith("gsc") or token in ("meta", "ads", "offer_report")
                or token.startswith(("ads_", "meta_mcp")) or token in GSC_NAMES):
            return True
    return False


def mcp(tool, args, cwd, projects, files):
    parts = tool.split("__")[1:]
    server = parts[0]
    if server in ROOTS:
        if (len(parts) != 2 or not isinstance(args, dict)
                or not in_project(projects, cwd, server)):
            return MCP_DENY
        name = parts[1]
        if server == "meta_ads":
            return None if name in meta_reads(files) else MCP_DENY
        if server == "netlify":
            return None if name in NETLIFY else MCP_DENY
        if name not in GSC:
            return MCP_DENY
        reason = shared(files, "gsc-regexfilter-guard").decide(
            {"tool_name": tool, "tool_input": args})
        if reason:
            return ("GSC rejected this filter or property. Use pageFilter or queryFilter "
                    "with includingRegex and the project's exact siteUrl.")
        return None
    if protected_alias(parts):
        return MCP_DENY
    if parts[-1] in ("codex", "codex-reply") and "codex" in server.lower():
        return "Nested Codex MCP runs cannot check the agent budget."
    if tool == "mcp__codex_app__create_thread":
        env = args.get("target", {}).get("environment", {})
        if env.get("type") == "worktree" and not env.get("startingState"):
            return {"additionalContext": WORKTREE}
    if tool == "mcp__ccd_session__start_session":
        if shared(files, "agent-worktree-base-guard").decide_session(
                {"tool_input": args, "cwd": cwd}):
            return "Worktree base is behind local HEAD. Include an ancestry check."
    if tool == "mcp__terminal__run_in_terminal":
        shared(files, "hooklib")
        cards = shared(files, "guard_cards")
        return card_reason(cards.evaluate_terminal(args, cwd))
    return None


def card_reason(verdicts):
    for verdict in verdicts:
        if verdict.action in ("deny", "card-error"):
            # Some source messages quote arguments. Return only known card IDs.
            return "Continuity guard blocked this call (" + verdict.card + ")."
    if any(v.action == "override" for v in verdicts):
        return {"additionalContext": "Central Git guard override was used."}
    return None


def shell(tool, args, cwd, files):
    command = args["command"]
    if not isinstance(command, str) or not command.strip():
        return BAD
    shared(files, "hooklib")
    cards = shared(files, "guard_cards")
    # Codex labels unified exec Bash on Windows even for the default PowerShell host.
    if os.name == "nt" and "bash" not in str(args.get("shell", "")).lower():
        tool = "PowerShell"
    # MCP configuration and sign-in commands do not start an agent.
    cards._CODEX_FREE = cards._CODEX_FREE | {"mcp"}
    skip = {"command-length", "idle-wait", "session-trailer", "session-trailer-explicit"}
    active = [row for row in cards.CARDS if row[2] == "deny" and row[0] not in skip]
    ctx = cards.Ctx(tool, command, cwd=cwd)
    result = card_reason(cards.evaluate(ctx, cards=active))
    if result:
        return result
    for call in ctx.git():
        words = [arg.value for arg in call.sub_args()]
        if (call.sub == "worktree" and words[:1] == ["add"] and
                words[-1].startswith(("origin/", "refs/remotes/"))):
            return {"additionalContext": WORKTREE}
    return None


def edit(tool, args, cwd, files):
    if tool == "apply_patch":
        text = args["command"].replace("\r\n", "\n").strip()
        if not text.startswith("*** Begin Patch\n") or not text.endswith("\n*** End Patch"):
            return BAD
        paths = HEADER.findall(text)
    else:
        paths = [args["file_path"]]
    if not paths:
        return BAD
    shared(files, "hooklib")
    cards = shared(files, "guard_cards")
    active = [row for row in cards.EDIT_CARDS if row[2] == "deny"]
    for path in paths:
        full = os.path.join(cwd, path.strip())
        ctx = cards.EditCtx("Write", full, [], cwd=cwd, content="")
        reason = card_reason(cards.evaluate(ctx, cards=active))
        if reason:
            return reason
    return None


def dispatch(tool, args, cwd, projects, files):
    if tool in ("spawn_agent", "followup_task"):
        args = dict(args, prompt=args.get("message", ""), subagent_type=args.get("agent_type"))
        tool = "Agent"
    payload = {"tool_name": tool, "tool_input": args, "cwd": cwd}
    cross = shared(files, "cross-project-dispatch-guard")
    os.environ[cross.ROOT_ENV] = str(projects)
    result = cross.decide(payload)
    if result and result[0]:
        return ("Blocked cross-project dispatch. Confirm any writes first. Mark a verified "
                "read or authorized dispatch with CU_CROSS_PROJECT_OK=<project folder>.")
    if args.get("isolation") == "worktree":
        if shared(files, "agent-worktree-base-guard").decide(payload):
            return "Worktree base is behind local HEAD. Include its full commit ID in the brief."
    return None


def decide(payload):
    if payload["hook_event_name"] != "PreToolUse":
        return BAD
    tool, args, cwd = payload["tool_name"], payload["tool_input"], payload["cwd"]
    if not isinstance(cwd, str) or not cwd:
        return BAD
    projects, files = policy()
    if tool.startswith("mcp__"):
        return mcp(tool, args, cwd, projects, files)
    if not isinstance(args, dict):
        return BAD
    if tool in ("Bash", "PowerShell"):
        return shell(tool, args, cwd, files)
    if tool in ("apply_patch", "Write", "Edit", "MultiEdit"):
        return edit(tool, args, cwd, files)
    if tool in ("spawn_agent", "followup_task", "Agent", "Task", "Workflow"):
        return dispatch(tool, args, cwd, projects, files)
    if tool == "AskUserQuestion":
        return "Ask the user in plain prose."
    return BAD


if __name__ == "__main__":
    try:
        if sys.argv[1:] == ["--check-bundle"]:
            _, package = policy()
            if "meta_ads" in ROOTS:
                meta_reads(package)
            sys.exit(0)
        decision = decide(parse(sys.stdin.buffer.read()))
    except Exception:
        if sys.argv[1:] == ["--check-bundle"]:
            sys.exit(1)
        decision = BAD
    if decision:
        response = (decision if isinstance(decision, dict) else
                    {"permissionDecision": "deny", "permissionDecisionReason": decision})
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", **response}}))
