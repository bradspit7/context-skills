---
name: youtube-video-analysis
category: Workflow-recipe
status: stable
tags:
  - video
  - youtube
  - research
  - transcripts
  - analysis
source: 
home: unknown
license: 
cost: free
requires:
  - "[[CLIs/yt-dlp]]"
  - "[[CLIs/python]]"
conflicts: []
aliases: []

# Workflow-recipe-specific
steps: 3
combines:
  - "[[CLIs/yt-dlp]]"
  - "[[CLIs/python]]"
time-estimate: "2-5 min per video"
---

# YouTube video analysis

## What it is

End-to-end recipe for turning one or many YouTube video URLs into analyzable plain text that Claude can reason over. Uses yt-dlp to fetch auto-captions (no browser/MCP needed) and a short Python script to strip VTT timing metadata + deduplicate rolling captions. Output: one `<video-id>.txt` per video with timestamped clean text, ready for synthesis.

Used to analyze the four Obsidian second-brain videos during this catalog's own design phase — ~15K words across 4 videos processed in under a minute.

## When to use

- Researching a topic via YouTube tutorials/talks
- Comparing multiple videos on the same topic (find common patterns vs standouts)
- Feeding video content into a reference/knowledge base (see `raw/clippings/` in this catalog)
- When WebFetch won't work (YouTube captions are JS-loaded, not in base HTML)

## When NOT to use

- Videos without captions (auto-generated or manual) — yt-dlp can't extract what doesn't exist; would need Whisper transcription (heavy install) or skip
- Videos behind auth/Premium — yt-dlp will fail; use [[MCPs/claude-in-chrome]] with your logged-in Chrome instead
- Real-time video analysis (livestreams) — this is batch, not streaming
- Non-YouTube platforms for which yt-dlp lacks an extractor

## Install

Prerequisites — each ingredient:
- [[CLIs/yt-dlp]] — `pip install --user yt-dlp`
- [[CLIs/python]] — already installed on this machine (3.11.9)

Optional: ffmpeg (for `--convert-subs srt` — if you want SRT rather than VTT). Not needed for this recipe (we work with VTT directly).

## Invocation

The recipe is a 3-step sequence. Run steps 1 + 2 in parallel per video, then run step 3 once over all outputs.

## Steps

### 1. Fetch captions for each video

```bash
python -m yt_dlp \
  --skip-download \
  --write-auto-subs --write-subs \
  --sub-langs "en.*" \
  --sub-format "vtt/best" \
  --no-simulate \
  -o "%(id)s" \
  "<YOUTUBE-URL>"
```

This writes `<video-id>.en.vtt` (and often `<video-id>.en-orig.vtt` which is identical).

**Important:** do NOT use `--print` without `--no-simulate` — `--print` implies `--simulate` which skips the caption download.

**Batch multiple videos:** fire parallel Bash commands (one per URL), each with its own yt-dlp invocation. They're independent and won't contend.

### 2. Deduplicate and clean VTT → plain text

YouTube auto-captions have heavy rolling-duplicate overhead. Run this Python script (adapt paths as needed):

```python
import re
from pathlib import Path

def clean_vtt(vtt_path):
    content = vtt_path.read_text(encoding='utf-8')
    lines = content.split('\n')
    out, seen = [], set()
    current_ts = ""
    for raw in lines:
        line = raw.strip()
        if not line or line == 'WEBVTT': continue
        if line.startswith(('Kind:', 'Language:', 'NOTE', 'STYLE')): continue
        if '-->' in line:
            current_ts = line.split(' --> ')[0].split('.')[0]
            continue
        text = re.sub(r'<[^>]+>', '', line).strip()
        text = re.sub(r'\s+', ' ', text)
        if not text or text in seen: continue
        seen.add(text)
        out.append((current_ts, text))
    return out

for vtt in Path(".").glob("*.en.vtt"):
    cleaned = clean_vtt(vtt)
    out_path = vtt.with_suffix('').with_suffix('.txt')
    body = "\n".join(f"[{ts}] {text}" for ts, text in cleaned)
    out_path.write_text(body, encoding='utf-8')
    print(f"{vtt.name}: {len(cleaned)} lines -> {out_path.name}")
```

Output: one `<video-id>.txt` per video with `[HH:MM:SS] text` lines.

### 3. Analyze

Pass the `.txt` files to Claude for synthesis. For large sets (>50K words total), consider:
- Having Claude read each file and extract key points (per-video), then synthesize across
- Dispatching parallel subagents via [[Skills/superpowers-dispatching-parallel-agents]] — one per video, return structured summaries

## Example

**Input:** 4 YouTube URLs about "Obsidian + Claude Code as a second brain."

**Walkthrough:**
- Step 1: 4 parallel yt-dlp calls → 4 `.en.vtt` files (~760KB total raw)
- Step 2: Python script → 4 `.txt` files (~15K words total, deduplicated)
- Step 3: Claude reads all 4, extracts common patterns vs standouts, writes comparison matrix

**Output:** 1.5-page synthesis across 4 videos covering common Karpathy-style structure + what each video adds on top. Total elapsed: ~3 minutes.

## Pitfalls

- **`--print` implies `--simulate`** — captions won't download. Use `--no-simulate` if combining `--print` with download flags.
- **ffmpeg warning on `--convert-subs srt`** — not needed; VTT is fine. Skip conversion.
- **JS-runtime warning** on recent yt-dlp — captions still work; install `deno` or a Node runtime via `--js-runtimes` if you hit extraction failures.
- **Auto-captions have long gaps** when speakers pause or music plays — timestamps are approximate, not frame-accurate.
- **Rolling-caption dedup** relies on exact-text match. If YouTube changes caption style to insert different padding per cue, the dedup heuristic may need adjustment.

## Alternatives

- **[[MCPs/playwright]]** — fallback when yt-dlp's extractor is broken for a specific URL (expand the transcript panel, scrape DOM). Much slower + more brittle.
- **[[MCPs/claude-in-chrome]]** — for Premium/auth-gated content your real Chrome can access.
- **Firecrawl** — general-purpose scraper; has YouTube support but less specialized than yt-dlp.
- **Whisper (via yt-dlp)** — when no captions exist. Adds 1-10GB model download + ffmpeg dependency.
