---
name: removed-a11y-signals-diff-check
category: Workflow-recipe
status: experimental
tags:
  - accessibility
  - code-review
  - frontend
  - web
  - regression
source: https://github.com/jakubkrehel/skills/blob/592aedc/skills/interface-review/removed-signals.md
home: community
license: MIT
cost: free
requires:
  - git
conflicts: []
aliases:
  - removed-signals
  - a11y-regression-diff-grep

# Workflow-recipe-specific
steps: 3
combines:
  - "[[Skills/ship-check]]"
time-estimate: "1-5 min per change"
---

# Removed accessibility signals: diff check

## What it is

A pre-ship check of what a change **deleted**. It greps only the removed (`-`) side of a diff for accessibility and rendering signals that quietly disappear: `aria-*`, `role=`, `alt=`, `<label>`/`for=`, focus styles and `tabindex`, `prefers-reduced-motion`/`prefers-contrast`, `lang=`/`dir=`, logical properties, text-wrapping and numeral settings. It then reads each hit's hunk, and drops removals that an equivalent replacement explains.

- **Input:** a base ref and a working tree or head ref.
- **Output:** a short list of lost signals to fix before shipping.

It is borrowed from one reference file of jakubkrehel/skills' `interface-review` skill. The rest of that repo was not adopted, because it overlaps [[Skills/impeccable]] and [[Skills/design-variants]].

This catches what the setup's other checks are structurally blind to. impeccable's `audit`/`critique` and the client sites' ship-check skills judge the *resulting* page. A label that was deleted leaves nothing behind in the result to flag.

## When to use

- As a step in a client site's ship-check, before shipping a change that edits markup or CSS. As of 2026-10-30, none of the user's three client-site ship-checks (nor one site's parity guard) looked for removed signals.
- Reviewing a redesign, a component swap or a bulk edit, where `<button>`-to-`<div>` or token swaps are likely.

## When NOT to use

- A change that touches no markup, CSS or user-facing strings.
- Judging accessibility of a page as it stands. Use impeccable's `audit`, which reads the result, not the diff.

## Install

Nothing to install. Copy the source file into the project's ship-check as a reference, and keep its MIT notice ("Copyright (c) 2026 Jakub Krehel", from the repo's `LICENSE`). Git and git-bash's grep are enough.

## Invocation

Run the steps below from the project root.

## Steps

1. **Grep the removed side.** Leave `<head-ref>` off to diff the working tree, including uncommitted work. Put exclusion pathspecs (generated output, vendored files) after `--`:
   ```bash
   git diff -U0 "$BASE" <head-ref> -- . <exclusions> \
     | grep -E '^-' | grep -vE '^--- (a/|/dev/null)' \
     | grep -E 'aria-|role=|alt=|htmlFor|for=|scope=|focus|outline|tabindex|prefers-|lang=|dir=|text-wrap|line-clamp|overflow-wrap|tabular-nums|font-feature|inset-|-inline|-block'
   ```
   Exit 1 with no output means nothing matched. That covers the patterns only, not steps 2-3.
2. **Read each hit in its hunk.** `-U0` hides the context on purpose. Re-open the hunk to see which element lost the signal. Drop a removal when an equivalent replacement explains it:
   - `aria-label` replaced by `aria-labelledby` pointing at visible text;
   - a `role` dropped because the element became native (`div role=button` became `<button>`);
   - `outline` replaced by a `box-shadow` ring on the same `:focus-visible`;
   - `tabindex="0"` dropped from a now natively focusable element;
   - a colour literal replaced by a same-value token;
   - a physical property replaced by its logical one;
   - a string moved into a translation catalogue.
3. **Read the hunks the grep cannot see.** These have no pattern:
   - deleted or shortened user-facing strings;
   - colour tokens swapped for a lighter one (measure the contrast pair);
   - semantic elements (`<button>`, `<a>`, `<nav>`, `<main>`, `<ul>`) replaced by `div`/`span` with no attribute on the line. Note that the pattern above does not include element names.

## Example

Repro run on 2026-10-30 (git 2.53.0.windows.2, git-bash GNU grep 3.0), in a throwaway repo:

- **Base:** `<button aria-label="Close">`, `<img alt="Logo">`, `.btn:focus-visible { outline: 2px solid; }`.
- **Edit:** the button became a `<div>`, `alt` was dropped, the focus rule was emptied, a paragraph's text changed, and an `aria-hidden` span was **added**.
- **Result:** step 1 printed exactly the three removed lines (button, img, focus rule). The added `aria-hidden` and the text change were not printed.
- **Control:** with the edit stashed, the same pipeline exited 1 with no output.

The text change is step 3's job.

## Pitfalls

- **False positives from broad tokens.**
  - `-inline`/`-block` match any removed `display: inline-block`.
  - `for=` and `dir=` match inside longer attribute names.
  - `focus` matches comments.

  Step 2's hunk read is where these are dropped. Do not narrow the pattern to silence them.
- **The grep misses element swaps.** A bare `<button>X</button>` replaced by `<div>X</div>` has no matching token, so it surfaces only through step 3.
- **Exclude generated output** (built HTML, sitemaps, vendored CSS) in the pathspec. Otherwise one template change floods the result with every generated page.
- The pattern uses no `-i` and a single `-E` alternation, so it is safe from git-bash grep 3.0's `-i` abort (global CLAUDE.md, grep-SIGABRT kernel). Keep it that way when editing it.
- Source is pinned at `592aedc`; upstream ships often (v1.17.0 on 2026-10-25). Re-read the upstream table before refreshing a copied version.

## Alternatives

- [[Skills/impeccable]] `audit` / `critique`: judge the rendered result for accessibility and craft. They complement this check rather than replace it.
- jakubkrehel/skills' full `interface-review` skill: a diff-scoped UI review that labels findings Introduced / Regression / Pre-existing. It hands off to that repo's six domain skills, so it only makes sense with the whole plugin installed (not adopted).
