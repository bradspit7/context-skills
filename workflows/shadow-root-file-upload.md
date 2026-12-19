---
name: shadow-root-file-upload
category: Workflow-recipe
status: experimental
tags:
  - browser-automation
  - chrome-mcp
  - file-upload
  - web-components
source: "a website project session, 2026-11-05, filed to the central tooling repo"
home: first-party (personal)
license: unknown
cost: free
requires:
  - "[[MCPs/claude-in-chrome]]"
conflicts: []
aliases:
  - web-component-file-upload
  - shadow-dom-upload

# Workflow-recipe-specific
steps: 5
combines:
  - "[[MCPs/claude-in-chrome]]"
time-estimate: "a few calls per file"
---

# Upload a file to an input inside a shadow root

## What it is

A way to put a local file into a web-component site's upload field when the browser tools report no file input at all. A temporary visible input takes the file through `file_upload`, and a script hands it to the real input inside the shadow root.

## When to use

- `read_page` and `find` show an upload area but no file input, and `document.querySelector('input[type=file]')` returns nothing. Measured on business.apple.com, where the input lives in the shadow root of `APL-INPUT-UPLOAD`.
- Any web-component admin console with the same shape.

## When NOT to use

- `find` returns a file input: use `file_upload` with that ref directly.
- The page's input is reachable but the site has its own Download or Upload dialog that works by hand, and the user would rather do it. Never click the visible upload control to find out: it opens a native picker no tool can see or close.

## Install

Nothing beyond [[MCPs/claude-in-chrome]].

## Invocation / Usage

1. Walk `shadowRoot`s recursively in `javascript_tool` to confirm the real input exists, and keep a way to reach it.
2. Add a temporary visible `<input type=file aria-label="proxy file input">` to `document.body`. `find` now gives it a ref.
3. Call `file_upload` with that ref and the local path.
4. In `javascript_tool`, build a `DataTransfer` from the proxy's files, set `target.files`, dispatch `input` and `change` with `{bubbles: true, composed: true}`, then clear and hide the proxy. `composed` is what lets the events cross the shadow boundary.
5. Before clicking through the site's own dialogs, patch `HTMLInputElement.prototype.click` to return early for `type=file`, so nothing on the page can open a native picker.

## Example

A website project: several uploads (a logo, photos and cover images) to a business-listing service, the method working every time. This write-up has not been re-run from its text on a local test page.

## Pitfalls

- Re-read the page after the upload and confirm the site took the file. A `change` event firing says nothing about whether the site's own code accepted it.
- This drives a real account's live listing. The user's say-so for the upload still applies. Any Yes/No field on the same form needs the page-driven-write care too: pair each label with its own control (never a shared parent element) and confirm the whole form is in the intended state before Save, because on such a form a wrong Yes/No can only be flipped, not cleared.
- `javascript_tool` results that contain a URL query string come back as `[BLOCKED: Cookie/query string data]`, so return paths and values only.

## Alternatives

- The user uploads by hand, which is often quicker for one or two files.
