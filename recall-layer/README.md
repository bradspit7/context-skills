# Local memory recall layer — keyword (FTS) + semantic (Ollama)

A two-engine, fully-local recall layer over your Claude memory + notes. Nothing leaves the machine.

- **Keyword / FTS** (`build-search-index.py` → `search.db`) — SQLite FTS5, **pure stdlib, zero dependencies**. Matches the *words you type*.
- **Semantic / vector** (`semantic-index.py` → `semantic.db`) — local **Ollama** embeddings (`nomic-embed-text`, 768-dim) stored in **`sqlite-vec`**. Matches the *idea*, even with no shared words.

`/recall` runs both and interleaves; the two are otherwise independent. Stand up FTS first (no model, no pip) and use it standalone — semantic auto-joins later with zero rewiring once `semantic.db` exists.

> Ported from a macOS estate to be Windows/git-bash-portable: no hardcoded paths, corpus roots from config, venv autodetect. Provided as a give-back — adopt whole, in part (FTS-only is a legitimate stopping point), or as reference.

---

## The two engines & how they stay in sync

| | Keyword (FTS) | Semantic (vector) |
|---|---|---|
| Indexer | `tools/build-search-index.py` | `tools/semantic-index.py` |
| DB | `~/.claude/memory-sync/search.db` | `~/.claude/memory-sync/semantic.db` |
| Deps | **none** (stdlib `sqlite3` FTS5) | Ollama + a venv with `sqlite-vec==0.1.9` |
| Cost / cadence | seconds → rebuild often (on each memory write / wrap) | ~tens of seconds → rebuild on a daily schedule |
| Finds | exact words, `bm25` ranked | meaning / concept, cosine-nearest |

**They stay in sync by indexing the SAME corpus roots.** Both read roots in this priority:

1. `CLAUDE_FTS_ROOTS` env var — `os.pathsep`-separated dirs (Windows: `;`), e.g. `C:/Users/you/notes;C:/Users/you/vault`
2. `fts-roots.txt` next to the DBs (`~/.claude/memory-sync/fts-roots.txt`) — one dir per line, `#` comments allowed
3. fallback: every `~/.claude/projects/*/memory` directory

> **⚠ Read item 3 again before wiring an auto-recall hook — the default corpus is EVERY project, not the one you are sitting in.**
> With no `CLAUDE_FTS_ROOTS` and no `fts-roots.txt`, the index covers all of `~/.claude/projects/*/memory`. That is a
> deliberate and often useful default for on-demand `/recall` — you frequently *want* the answer you wrote down in another
> project. But the always-on hooks below (`semantic-recall.sh`, `fts-recall.py`) inject their top hits as context on ordinary
> prompts, so **one project's session will surface excerpts of another project's notes, by design**. If your projects include
> client work, anything under NDA, or material you keep separated for any reason, set explicit roots **before** wiring a hook:
>
> ```bash
> printf '%s\n' "$HOME/.claude/projects/<this-project-slug>/memory" > ~/.claude/memory-sync/fts-roots.txt
> ```
>
> The on-demand commands (`/recall`, `/memory-search`, `/semantic-search`) have the same reach — the difference is only that
> you invoked them. Scope is a property of the roots, never of which project you happen to be in.

Point both indexers at the identical roots and the two DBs cover the same corpus by construction. Both skip `.git/.obsidian/node_modules/.venv/__pycache__/vendor/worktrees` and `.bak/.tmp/.swp` files. A note is keyword-findable right after an FTS rebuild; semantic-findable after the next vector rebuild — so if recency matters, lean on FTS (its rebuilds are cheap).

### List in-repo memory as a root, and read what each root contributes

The fallback (item 3) reaches a project's memory only when it sits in `~/.claude/projects/<slug>/memory`, directly or through a junction into the repo. **A project that keeps its memory inside its repo (a `continuation/memory/` folder, say) is invisible until that folder is a root of its own.** Measured once: the configured roots reached 72 memory docs of one project (its harness memory dir is a junction into the repo), only 4 of a second project's 63 (the real corpus sat unread in the repo) and none of a third's, so `/recall` answered "no memory on this" for two live projects, which reads exactly like a real absence. Do not fix that with a junction when a project deliberately keeps out-of-repo notes (notes that must never ship in a client repo) apart from its in-repo memory: the junction merges the two. List the in-repo folder in `fts-roots.txt` instead. A root that is absent on this machine is reported, not fatal, so one roots file can name folders that are checked out on only some machines.

The keyword indexer says what each root really contributed rather than whether it exists, because a root that exists and yields nothing is the failure it actually had:

- `--roots` prints `added`, `dup` and a status per root: `ok`; `dup-of` (healthy: every file it holds already arrived through another root, by junction or as a byte-identical copy); `EMPTY` (it holds no markdown at all: a configuration error); `MISSING`. Then a `TOTAL` line.
- `--rebuild` prints `ROOT <status>: <root>` on stderr for every root that is not `ok`, and its summary line counts the byte-identical copies it collapsed.

**The keyword index dedupes by resolved path, then by content.** A file reached through two roots (a junction) is indexed once. Separate files holding the same bytes (a committed memory mirror, `memory.pre-*` backup dirs) collapse to one pointer: the copy the harness loads (`~/.claude/projects/<slug>/memory/...`) if there is one, else the copy under the earliest root. Measured once: 148 such copies in a 1,205-doc corpus, and one recall probe spent 2 of its 3 slots on the same note through two paths. Same bytes means the same indexed body, so a collapse only drops a second pointer to identical text; an unreadable file is never grouped with anything. The semantic indexer does not collapse copies yet, so with overlapping roots `/semantic-search` can still return one note twice.

---

## Install — keyword half (do this first; zero deps)

```bash
# 1. install the indexer + choose your corpus roots
mkdir -p ~/.claude/memory-sync
cp tools/build-search-index.py ~/.claude/memory-sync/   # the /recall + /memory-search docs invoke it from here
printf '%s\n' "$HOME/.claude/projects" > ~/.claude/memory-sync/fts-roots.txt   # edit to your real roots

# 2. build the index (pure stdlib python — use a REAL python, NOT the MS Store python3 stub)
python ~/.claude/memory-sync/build-search-index.py --rebuild
python ~/.claude/memory-sync/build-search-index.py --roots          # sanity: files each root added, dups, ok/dup-of/EMPTY/MISSING
python ~/.claude/memory-sync/build-search-index.py --query "loss limit" --limit 5
```

Wire `commands/memory-search.md` and `commands/recall.md` into `~/.claude/commands/`. Re-run `--rebuild` whenever your notes change (tie it to your memory-write/wrap flow, or a scheduled task). That's the entire keyword layer.

## Install — semantic half (adds Ollama + one pip dep)

```bash
# 1. Ollama + the embedding model (Windows build; default port 11434)
ollama pull nomic-embed-text
ollama list                         # expect: nomic-embed-text:latest (~274 MB)

# 2. venv whose ONLY dependency is the vector store
python -m venv ~/.claude/memory-sync/.venv-semantic
~/.claude/memory-sync/.venv-semantic/Scripts/python.exe -m pip install sqlite-vec==0.1.9
# pip freeze of that venv should be exactly one line: sqlite-vec==0.1.9

# 3. install the semantic scripts where the schedule + smoke-test expect them
cp tools/semantic-index.py tools/run-semantic-rebuild.sh ~/.claude/memory-sync/

# 4. build the vector index (Ollama must be running)
SEMANTIC_PYTHON=~/.claude/memory-sync/.venv-semantic/Scripts/python.exe \
  bash ~/.claude/memory-sync/run-semantic-rebuild.sh
```

Wire `commands/semantic-search.md` into `~/.claude/commands/`. `/recall` upgrades itself to interleave `[fts]`/`[sem]`/`[both]` automatically once `semantic.db` exists.

### Schedule the semantic rebuild (Windows Task Scheduler ≈ launchd)

```bat
schtasks /create /tn "semantic-index" /sc daily /st 04:00 ^
  /tr "%USERPROFILE%\.claude\memory-sync\run-semantic-rebuild.sh"
```

Run the wrapper through git-bash. **Enable "Run task as soon as possible after a scheduled start is missed"** in the task's Settings — launchd catches a missed run on wake; Task Scheduler skips by default. The wrapper takes a `mkdir` lock, probes Ollama, and **soft-skips (exit 0) if Ollama is down**, so a missed embed never breaks the schedule.

## Optional — always-on auto-recall (`hooks/semantic-recall.sh`)

A `UserPromptSubmit` hook that injects the top semantic hits as context on every substantive prompt (so relevant past notes surface without invoking `/semantic-search`). Skips prompts under 25 chars and slash-commands; top-3; short HTTP timeout; **always exits 0 / fails silent**. The similarity floor is **single-sourced** in `tools/semantic-index.py` as `DEFAULT_MIN_SIMILARITY` (default 58); rows below it are **annotated `[below floor]`, not silently dropped**, so a near-miss stays visible (this injects the weak hit as context rather than hiding it — bounded to top-3). Recalled content is wrapped in an **untrusted-data fence** so it reads as data, not instructions. Needs `jq` + the semantic venv. Tunables via `RECALL_MIN_SIMILARITY` (overrides the shared floor) / `RECALL_MAX_RESULTS` / `RECALL_HTTP_TIMEOUT`. Wire it:

```json
"hooks": { "UserPromptSubmit": [ { "hooks": [ {
  "type": "command",
  "command": "bash \"$HOME/.claude/hooks/semantic-recall.sh\""
} ] } ] }
```

Note `$HOME`, not `%USERPROFILE%`: this command runs under **bash**, where `%USERPROFILE%` is a literal
string that never expands (it is `cmd.exe` syntax, correct only in the `schtasks` block above). If your
setup resolves neither, hardcode the absolute path — see the note under the keyword hooks below.

The on-demand `/recall` works fully without the hook — the hook is just the ambient version.

## Optional — always-on KEYWORD auto-recall + auto-refresh (`hooks/fts-recall.py`, `hooks/fts-refresh.py`)

The **no-Ollama counterpart** to `semantic-recall.sh`, for anyone running the FTS half only. Two pure-stdlib Python hooks (no `jq`, no venv, no Ollama):

- **`fts-recall.py`** (UserPromptSubmit) — surfaces FTS notes that share the prompt's *distinctive* terminology on every substantive prompt, no manual `/recall`. Fired naively, keyword match is noisy, so it gates on three things: a generic-word **stoplist**; **≥2 distinctive terms** (≤ `DF_MAX` docs) that **co-occur** within ~160 chars in a note; and **≥1 rare anchor** term (≤ `RARE_ANCHOR` docs). The rare-anchor gate is what stops rare-but-generic English words (e.g. "stricter") from dragging in unrelated notes. Skips prompts <25 chars and slash-commands; **always exits 0 / fails silent**. Tunables: `FTS_RECALL_DF_MAX` / `FTS_RECALL_RARE_ANCHOR` / `FTS_RECALL_MAX_RESULTS`; set `FTS_RECALL_LOG=1` to append an audit line per fire to `~/.claude/.fts-recall.log` (records the prompt snippet + the anchor term that triggered it — handy for spotting a generic word to add to the stoplist).
- **`fts-refresh.py`** (SessionStart) — rebuilds `search.db` only when a memory `.md` is newer than the index (mtime check, backgrounded). Event-driven freshness for the keyword half, so you don't have to wire `--rebuild` into your memory-write flow. The hook returns at once: a detached copy of itself runs the rebuild and waits on it, so a rebuild that **fails** is recorded rather than lost (a bare background launch of the indexer could never see it fail). A failure to start, a non-zero exit (`indexer-exit-<n>`) or an error in the hook itself becomes one **metadata-only** `card-error` row in `~/.claude/run/rule-events/<session>.jsonl` (override the folder with `CLAUDE_RULE_EVENTS_DIR`): time, host, project folder name, hook name and the reason, never a file path, exception text or memory content. It records through `hooklib.rule_event` when `hooklib.py` sits beside the hook (or in a repo checkout's `scripts/`), and writes the same row itself otherwise.

```bash
cp hooks/fts-recall.py hooks/fts-refresh.py ~/.claude/hooks/   # the wiring below invokes them from here
```

```json
"hooks": {
  "UserPromptSubmit": [ { "hooks": [ {
    "type": "command", "command": "python \"$HOME/.claude/hooks/fts-recall.py\"", "shell": "bash"
  } ] } ],
  "SessionStart": [ { "hooks": [ {
    "type": "command", "command": "python \"$HOME/.claude/hooks/fts-refresh.py\"", "shell": "bash",
    "async": true
  } ] } ]
}
```

**Wire `fts-refresh.py` with `"async": true` and `fts-recall.py` without it.** `fts-refresh.py` only observes: it prints nothing and changes nothing the session reads, so running it in the background costs the session no start-up time (Claude Code enforces no `timeout` on an async hook, so leave that field off). `fts-recall.py` must stay synchronous: its recall output is context the session reads with the very prompt that triggered it, and an async hook's output arrives only on the next turn.

**Two Windows gotchas, both learned the hard way — the working configuration hardcodes absolute paths for
each.** (1) `"shell": "bash"` means `%USERPROFILE%` never expands; it is `cmd.exe` syntax and arrives as a
literal. Use `$HOME`, or an absolute path. (2) Use a **real** `python` — bare `python3` on Windows resolves
to a Microsoft Store *App Execution Alias* stub that opens the Store instead of running anything, and a hook
firing on every prompt will do that every time. Installing Python does not fix it; the alias is the problem.

The most robust form on Windows is fully absolute on both halves, which is what a long-running setup
converges to anyway:

```json
{ "type": "command", "shell": "bash",
  "command": "C:/Users/<you>/AppData/Local/Programs/Python/Python311/python.exe C:/Users/<you>/.claude/fts-recall.py" }
```

Composes with `semantic-recall.sh` — run keyword now, add semantic later, or both.

---

## Known Windows gaps (verify these — they couldn't be tested from macOS)

1. **`sqlite-vec` Windows wheel.** On macOS the wheel ships `vec0.dylib`; the Windows wheel *should* ship `vec0.dll` (the loader uses a bare stem and SQLite appends the platform suffix). After `pip install`, confirm `...\.venv-semantic\Lib\site-packages\sqlite_vec\vec0.dll` exists. If missing, the 0.1.9 wheel didn't bundle the Windows binary — grab a newer `sqlite-vec` or place `vec0.dll` manually.
2. **`sqlite3.enable_load_extension`** must be available in your Python (some python.org Windows builds compile it out). 10-second check:
   ```
   python -c "import sqlite3; sqlite3.connect(':memory:').enable_load_extension(True)"
   ```
   If it raises `AttributeError`/"not authorized", use a Python whose `sqlite3` supports loadable extensions (conda is known-good).
3. **Microsoft Store `python3` stub.** Build the venv with a real python.org/conda interpreter, not the Store stub (it silently no-ops). Invoke the venv's `Scripts\python.exe` by full path.
4. **`jq` + `curl` on the git-bash PATH** — the rebuild wrapper and the auto-recall hook need them. Without them, skip the hook and use on-demand commands.
5. **Ollama liveness is a hard runtime dep** for the semantic half only. Down → semantic returns nothing and `/recall` degrades to FTS-only; the wrapper soft-skips.

## Smoke test (semantic half)

```bash
# extension loads (gap #2)
~/.claude/memory-sync/.venv-semantic/Scripts/python.exe -c \
  "import sqlite3,sqlite_vec; c=sqlite3.connect(':memory:'); c.enable_load_extension(True); sqlite_vec.load(c); print(c.execute('select vec_version()').fetchone())"
# expect: ('v0.1.9',)

# query round-trip (after a rebuild)
~/.claude/memory-sync/.venv-semantic/Scripts/python.exe \
  ~/.claude/memory-sync/semantic-index.py --query "test recall" --limit 5
# expect: [NN% match] <path> lines
```

If the version tuple prints, you're ~90% home — the rest is pointing the command docs at the venv python.
