---
name: <kebab-case-name>
category: Workflow-recipe
status: untested
rating: 
last-verified: YYYY-MM-DD
tags:
  - <use-case-tag>
source: 
home: unknown
license: 
cost: free
requires: []              # prerequisites (often same as combines, or strict subset)
conflicts: []
aliases: []

# Workflow-recipe-specific
steps: 3
combines:                 # wiki-links to ingredient entries (CLIs, Skills, MCPs, etc.)
  - "[[CLIs/some-cli]]"
  - "[[Skills/some-skill]]"
time-estimate: "5-10 min"
---

# <Display Name>

## What it is

<1-3 sentences. What end-to-end task does this recipe accomplish? What's the input, what's the output?>

## When to use

- <concrete trigger scenario>
- <another>

## When NOT to use

- <when a single-tool approach is sufficient>
- <scale limit>

## Install

Prerequisites — each ingredient entry must be installed:
- [[CLIs/some-cli]]
- [[Skills/some-skill]]

See each linked entry's Install section.

## Invocation

The recipe is a sequence, not a single invocation. Run the steps below.

## Steps

1. **<Step 1 name>** — <what to do>
   ```bash
   <command if applicable>
   ```
2. **<Step 2 name>** — <what to do>
3. **<Step 3 name>** — <what to do>

## Example

**Input:** <realistic starting state>

**Walkthrough:**
- Step 1: <what happens>
- Step 2: <what happens>
- Step 3: <what happens>

**Output:** <realistic ending state>

## Pitfalls

- <common failure mode between steps>
- <data format mismatch between ingredients>
- <version dependency>

## Alternatives

- [[Workflow-recipes/<simpler>]] — <when fewer steps work>
- Using a single tool that does it all — <when applicable>
