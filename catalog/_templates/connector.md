---
name: <kebab-case-name>
category: Connector
status: untested
rating: 
last-verified: YYYY-MM-DD
tags:
  - <use-case-tag>
source: https://
home: official
license: unknown
cost: free
requires: []
conflicts: []
aliases: []

# Connector-specific
service: <service-name>        # GitHub | Slack | Linear | Notion | Google-Drive | etc.
auth-method: oauth             # oauth | token | api-key
scope: account-wide            # account-wide | per-workspace | per-repo
---

# <Display Name>

## What it is

<1-3 sentences. What service does this connect to? What does it enable Claude to do?>

## When to use

- <concrete trigger>
- <scenario>

## When NOT to use

- <permission/data-access concern>
- <when a local CLI would be safer>

## Install

<OAuth flow from Claude Code settings, OR API key steps, OR CLI-backed setup>

1. <step 1>
2. <step 2>

**Required permissions:** <list OAuth scopes or API token permissions>

## Invocation

<How Claude uses the connector — tool names exposed, typical prompts>

## Example

<Realistic example>

## Pitfalls

- <rate-limit issue>
- <permission scope gotcha>
- <revocation/refresh issue>

## Alternatives

- [[MCPs/<service-mcp>]] — <if the service is also available as MCP>
- [[CLIs/<service-cli>]] — <official CLI alternative>
