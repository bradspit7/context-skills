# Codex user guards

Run these from the repo checkout that holds this folder and `scripts/`. The first command previews
installation.

```powershell
copy codex/guards/guard-config.example.json codex/guards/guard-config.json   # then edit it
python codex/guards/install.py
python codex/guards/install.py --apply
python codex/guards/install.py --verify
```

`--verify` checks the installed files and their wiring only. The behavioural test suite that
exercises each guard on real commands is not published here, so after installing, run one denied
and one allowed command by hand (for example a direct `codex exec` and `codex --version`) before
relying on the guards.

Open **Settings > Hooks** in Codex Desktop or **/hooks** in the CLI.
Review the user PreToolUse command ending in `continuity-guards/<version>/pre_tool_use.py`.
Confirm that Codex shows it as enabled and trusted, then restart Codex and check again.
Review each installed project hook separately in its own project.
A pending review means Codex can skip the guard.
See [Codex hook trust and tool coverage](https://developers.openai.com/codex/hooks/).

Verification compares the installed files, source, project root, settings and user hook
definition. It cannot attest to harness trust, a successful login or live service
authorization. Installation leaves trust records alone and never starts an agent. It snapshots
existing user hooks before replacing the JSON file, preserves other handlers and retains prior
version directories. A code, settings or packaged policy change creates a new command path for
review. A modified version directory stops installation. Inspect it before restoring a known
copy. Use `--home` for a different Codex directory, `--project-root` for the folder that holds
your project checkouts (default: `CODEX_GUARD_PROJECTS_ROOT`, else `~/projects`) and `--config`
for a settings file other than `codex/guards/guard-config.json`.

## What it bundles

The adapter loads the approved shell and edit checks, project dispatch checks, Search Console
validation and compatible worktree checks from a local snapshot of the repo's `scripts/`
folder: `guard_cards.py`, `hooklib.py`, `cross-project-dispatch-guard.py`,
`agent-worktree-base-guard.py`, `gsc-regexfilter-guard.py` and `mcp-read-allowlist.json`. Each
file is copied into a content-addressed version folder with a manifest of its SHA-256, and the
hook refuses to run a file whose bytes no longer match. Your `guard-config.json` is bundled the
same way.

## Settings (`guard-config.json`)

- `servers` names, for each guarded MCP server (`meta_ads`, `netlify`, `gsc`), the project
  folders under the projects root whose checkouts may use it. A server you leave out is never
  reachable through this hook.
- `meta_ads` pins the reviewed read list: `server_id` is the Meta Ads server's key in
  `mcp-read-allowlist.json`, and `read_count` and `read_digest` are the count and the SHA-256 of
  its `read_tools` names, sorted and joined with newlines. A change to those names fails the
  bundle check until you review the new list and update the pin. Leave `meta_ads` out of
  `servers` when you do not use that connector.

## Coverage

It reads exact Meta tool names from the reviewed source list. Machine-specific Claude MCP
grants (the user's own grant list) have no effect on Codex. No prompt, transcript, command, tool arguments or
project file contents are logged by the adapter. Failure messages use fixed labels.

| Server | Permitted projects | Tools |
| --- | --- | --- |
| meta_ads | as `servers.meta_ads` lists | the reviewed reads (the pinned list) |
| netlify | as `servers.netlify` lists | Project, team, observability and deploy readers |
| gsc | as `servers.gsc` lists | list_sites, search_analytics, enhanced_search_analytics, index_inspect |

Only exact tools under the named servers in the permitted physical checkout or a subfolder
pass these checks. A different clone, nested repo or linked worktree outside the approved
root needs separate review. The hook rejects recognizable server aliases and the known tool
names under other servers. The payload cannot identify a service whose server and tools have
both been renamed. Keep the project MCP tool lists in place even when the hook is trusted.
No service is enabled by this installer.

## Differences from Claude

- Codex labels unified execution as Bash. On Windows the adapter selects PowerShell semantics by default. It runs blocking shell cards including central Git, linked worktree identity, changes to the user's own MCP grant list (the `owner-grants` card) and nested Codex launches. Codex MCP setup commands remain available. Claude-specific shell length, idle transcript, log-only cards, rewrites and commit trailers are omitted.
- File patches are checked across add, update, delete and move headers. The blocking grant-list file policy (the `owner-grants-file` card) applies to source and destination. Separate project hooks cover generated website files.
- Agent dispatch checks use Codex message fields. The regular Codex spawn call has no Claude worktree isolation field. Explicit remote Git worktree starts and Codex default-branch worktree threads receive an ancestry reminder. Compatible isolated-agent and session payloads retain the stale-base check.
- Prompt mining, transcript refresh, browser hints, background reviews, automatic launches, rule-event telemetry, task lifecycle tracking and Claude-only skill routing are excluded. This hook never grants tool approval or rewrites a call.
- Codex provides a session working directory and limited tool arguments. Hosted tools, input to an existing terminal session, explicit network requests and independent programs can fall outside hook coverage. Treat this as a local check alongside scoped provider permissions.
- A nested Codex MCP run (`mcp__*codex*__codex` or `codex-reply`) is denied: it cannot check the agent budget.
