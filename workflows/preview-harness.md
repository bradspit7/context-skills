---
name: preview-harness
category: Workflow-recipe
status: experimental
tags:
  - ui
  - verification
  - visual-regression
  - accessibility
  - contrast
  - desktop-gui
  - show-the-artifact
  - operator-usability
source: "the central tooling repo, filed from a desktop-app project session 2026-08-31; operator-usability axis from a second filing by the same project, 2026-09-11"
home: first-party (personal)
license: unknown
cost: "free: no model calls, no external services"
requires:
  - "a UI toolkit that can render headed on the dev machine (tkinter/customtkinter, Qt, a browser, etc.)"
  - "a display — this recipe is worthless in a non-compositing context, and says so out loud rather than degrading"
conflicts: []
aliases:
  - keypress-stepped-preview
  - screen-walker

# Workflow-recipe-specific
steps: 6
combines:
  - "[[Workflow-recipes/mutation-harness]]"
time-estimate: "~1-2 h to write once (~120 lines); seconds per run thereafter"
---

# Preview harness (keypress-stepped)

A ~120-line script that renders **every screen** of a UI with obviously-fake data, contacts
**no external system**, and advances on a **keypress** — so a human can actually look at
each surface. It exists to make *looking* cheap enough that it happens on every UI change,
and it names who reads each screen so the look asks whether that reader can act on it.

## What it is

The cheap enabler behind one rule: **a UI change is unverified until the surface has been
rendered and looked at.** A test suite is not weak evidence about whether a rendered
surface is legible — it is *structurally silent* about it. There is no coverage axis for
legibility, so adding assertions can never move it, and the suite's own correctness is
exactly what makes the gap feel closed.

The measured case (a desktop-app project, 2026-08-31): an operator GUI shipped with **14 passing tests,
each RED-proven**, including guards on the safety-critical behaviour. The first screenshot
showed white type on pale amber at **2.17:1** and on green at **2.71:1** against a **4.5:1**
floor — effectively unreadable. *Nothing in the suite was wrong.* Legibility was simply not
a property any of those 14 assertions touched.

**Rendering and legibility are necessary but not sufficient.** The second axis is per
column: *who reads this, what do they do with it, and can they do it from this cell alone,
without another lookup?* Measured again (same project, 2026-09-11): a build closed
with a read-only smoke test, and both the implementer and an independent reviewer rendered
the report to an image and looked; the reviewer returned GO with one P3. The carrier
column held an opaque vendor carrier code instead of the carrier's name. It was legible,
correctly masked and correctly laid out, and useless to the biller the sheet exists for.
Both looked and both passed it, because the question they asked was *"does it render?"*.
So the skeleton makes the reader and each column's action **required fields**: a `Screen`
that never named its reader does not construct, and the walk prints the question for every
column even when every answer is yes. An instruction to "also check usability" gets
skipped; a required field cannot be.

The harness turns "render the app, drive it to the state, squint at it" — a 90-second
manual chore nobody repeats — into one command.

## When to use

- Any change to a **rendered surface**: colours, spacing, fonts, layout, new screens, a
  theme swap, a component library upgrade.
- Any UI with **states that are annoying to reach by hand** — an error banner, a
  mid-run progress view, a "no results" empty state, a disabled/locked control.
- Any **data-bearing surface an operator acts on**: a worklist, a report, an export sheet,
  including a generated PDF reviewed as an image. Legibility is one question; whether the
  named reader can act on each column from that cell alone is a second, and only someone
  looking with that reader in mind can answer it.
- Before claiming a visual change landed. Pair it with a screenshot in the commit or
  the wrap; the screenshot *is* the evidence.
- When you are about to write "not visually verified" for the third session running.
  That standing deferral is the tell that this harness has not been built yet.

## When NOT to use

- **Non-visual changes.** A pure logic or data-layer change gets tests, not a walkthrough.
- **When the environment genuinely cannot render.** Then the correct output is the claim
  *"not visually verified"*, said out loud — never a green suite left to imply otherwise.
  But re-test that limitation before deferring again: a tooling constraint carried forward
  verbatim across sessions hardens into a gate on the work, and browser/rendering tooling
  changes without you.
- **As a substitute for the suite.** It is the *other* axis, not a replacement. Behaviour
  still needs assertions; the harness only shows that the pixels exist, read, and can be
  acted on by the named reader.
- **As an automated pass/fail gate.** It has no oracle. A human looking is the oracle. If
  you want a machine verdict on contrast specifically, compute it against the actually
  painted pixel — a resolver that cannot see every layer under the text should return
  *incomplete*, not a number.

## Install

Nothing to install. Copy the skeleton below into the project as
`tools/preview_harness.py` (or the project's equivalent scripts dir) and fill in the
screen registry.

## Invocation / Usage

```bash
python tools/preview_harness.py            # walk every screen, keypress to advance
python tools/preview_harness.py --only settings   # one screen, for a tight edit loop
python tools/preview_harness.py --list            # names and readers, no rendering
```

Six steps to build it:

1. **Enumerate the screens.** One entry per distinct rendered state, not per class — the
   error banner and the happy path are two entries.
2. **Name the reader of each screen and the action for each column.** `operator=` is a
   role (the biller, the front desk), never "the user"; `columns=` pairs each visible
   column or field with what that reader does with it. Both are required, so a screen
   cannot be registered without them. The walk prints one
   `actionable from this cell alone? y/n` line per column, and the person looking answers
   it. A screen with no data fields declares `columns=[]`, and the walk says so out loud.
3. **Write a fake-data factory per screen.** Values must be *obviously* fake
   (`ZZ-FAKE-0001`, `Customer Testcase`, `$0.00`) so a screenshot can never be mistaken
   for, or leak, real data. Give each fake record every field the real one carries (the
   code *and* the name), so the screen's choice of which to show is what gets reviewed.
4. **Sever every external call** at construction: no network, no DB, no filesystem writes
   outside a temp dir. The harness must be safe to run at any moment, on any branch.
5. **Advance on a keypress.** Not a timer. See Pitfalls.
6. **Print the screen name and each column's question to stdout as each renders**, so a
   screenshot taken later can be matched to the state that produced it, and so the
   per-column question is in front of whoever is looking.

## Example

```python
#!/usr/bin/env python
"""Keypress-stepped preview harness. Renders each screen with fake data; no I/O."""
import argparse, sys
from dataclasses import dataclass
from typing import Callable

if hasattr(sys.stdout, "reconfigure"):          # Windows consoles are cp1252
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")


@dataclass
class Screen:
    name: str
    note: str
    build: Callable          # (parent) -> widget, using FAKE data only
    operator: str            # WHO reads this screen and acts on it: a role, never "the user"
    columns: list            # [(column, action)]: what that reader DOES with each field


def fake_rows(n=3):
    # Every field the real record carries, code AND name, so the screen's choice shows.
    return [{"id": f"ZZ-FAKE-{i:04d}", "name": f"Testcase {i}", "total": "$0.00",
             "carrier_code": f"ZZ{i}", "carrier_name": "ZZ-FAKE FREIGHT CO"}
            for i in range(n)]


WORKLIST = [  # what the biller does with each visible column
    ("Customer",  "confirm it is the person on the invoice"),
    ("Carrier",   "call the carrier named on the label"),  # a code here is legible, useless
    ("Total",     "match it against the payment received"),
]

SCREENS = [
    Screen("main-idle",     "nothing loaded; both action buttons disabled",
           lambda p: MainView(p, rows=[], running=False),
           operator="biller", columns=[]),                  # no data fields yet: said aloud
    Screen("main-loaded",   "3 fake rows; primary button enabled",
           lambda p: MainView(p, rows=fake_rows(), running=False),
           operator="biller", columns=WORKLIST),
    Screen("main-running",  "mid-run; cancel must be absent, not merely greyed",
           lambda p: MainView(p, rows=fake_rows(), running=True),
           operator="biller", columns=WORKLIST),
    Screen("error-banner",  "amber banner — THIS is the contrast case that shipped broken",
           lambda p: MainView(p, rows=[], error="ZZ-FAKE failure text"),
           operator="biller", columns=[("Banner", "decide whether to retry or escalate")]),
]


def describe(s, i, n):
    """The text printed as a screen renders. Pure, so it can be checked with no window."""
    lines = [f"[{i+1}/{n}] {s.name} — {s.note}"]
    for column, action in s.columns:      # a QUESTION for the person looking, not a verdict
        lines.append(f"    {column} -> {s.operator}: {action}"
                     " | actionable from this cell alone? y/n")
    if not s.columns:
        lines.append("    (no columns declared: nothing on this screen for the"
                     f" {s.operator} to act on, so only legibility is being checked)")
    return lines


def walk(screens):
    import tkinter as tk
    root = tk.Tk()
    state = {"i": 0, "widget": None}

    def render():
        if state["widget"] is not None:
            state["widget"].destroy()
        s = screens[state["i"]]
        for line in describe(s, state["i"], len(screens)):
            print(line, flush=True)
        root.title(f"PREVIEW {state['i']+1}/{len(screens)}: {s.name}")
        state["widget"] = s.build(root)
        state["widget"].pack(fill="both", expand=True)

    def advance(_evt=None):
        state["i"] += 1
        if state["i"] >= len(screens):
            print("end of walk", flush=True)
            root.destroy()
            return
        render()

    # KEYPRESS, never a timer. Any key advances; Escape aborts the walk.
    root.bind("<Key>", advance)
    root.bind("<Escape>", lambda e: root.destroy())
    render()
    root.mainloop()


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--only", help="render just this screen name")
    ap.add_argument("--list", action="store_true",
                    help="print screen names and their readers, and exit")
    a = ap.parse_args()

    if a.list:
        for s in SCREENS:
            print(f"{s.name}\t{s.operator}\t{s.note}")
        return 0
    chosen = SCREENS
    if a.only:
        chosen = [s for s in SCREENS if s.name == a.only]
        if not chosen:                       # an unknown name must not silently walk all
            print(f"no such screen: {a.only!r}; try --list", file=sys.stderr)
            return 2
    walk(chosen)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
```

For a **web** surface the same shape applies: a route per state behind a
`?preview=<name>` flag with the data layer stubbed, walked with a keypress listener — or
driven by a browser MCP that screenshots each state. The rule that carries over is the
keypress, the fake data, and the severed I/O; the toolkit does not matter.

## Pitfalls

- **A timer instead of a keypress is the failure that actually happened.** The first
  attempt auto-advanced, and the user's verdict was *"it went way too quick for me to see
  anything."* An auto-advancing walk produces the *feeling* of having looked without the
  looking. Bind a key.
- **`--only <unknown>` must not fall through to walking everything.** A dispatcher whose
  default branch is more side-effectful than its named branches needs an explicit unknown
  guard and a distinct exit status; the skeleton above returns `2`.
- **Fake data must be visibly fake.** Realistic-looking placeholder data turns every
  screenshot into a potential disclosure and makes review harder, not easier.
- **Do not let the harness reach a real service.** If it can write, it will eventually be
  run against production by someone in a hurry. Sever the calls at construction, not with
  a flag.
- **A screenshot from a non-compositing pane is an honest failure, not a nil result.**
  If the capture errors, report *no visual evidence obtained* — never backfill with DOM or
  geometry measurements described as if they were visual confirmation.
- **Scroll-driven states need `scroll-behavior: auto`.** On the web, a harness that
  scrolls by re-issuing `scrollTo` against a smooth-scrolling page restarts the animation
  every tick and never reaches the state it is measuring.
- **Legible but not actionable passes a look-only review.** A code where a name belongs
  (an opaque vendor carrier code in a carrier column), a raw id where a label belongs,
  a UTC timestamp shown to a local-time reader: each clears legibility and contrast, and in
  the measured case the code cleared two independent looks, because both asked *"does it
  render?"*. Answer each column's question with the named reader in mind. If the fake
  record carries only the code, the harness cannot show that the screen picked the wrong
  field.
- **The harness has no oracle.** It reports nothing. Its whole output is a human having
  looked; if nobody looked, running it proved nothing. The per-column `y/n` lines are
  questions for that human, not results.

## Alternatives

- **Storybook / Ladle / Histoire** (web) — the mature, heavier version of exactly this
  idea. If the project already has one, use it and skip this recipe; it earns its keep
  where a component explorer is unavailable or disproportionate (desktop GUIs, CLIs with a
  TUI, one-off tools).
- **Percy / Chromatic / Playwright visual snapshots** — automated pixel diffing. Solves a
  *different* problem: catching unintended change against a baseline. It cannot tell you
  the baseline itself was unreadable, which is the failure this recipe addresses.
- **[[Workflow-recipes/mutation-harness]]** — the behaviour-axis counterpart. Between
  them: the mutation harness proves a guard actually guards, this proves a surface can
  actually be read.
