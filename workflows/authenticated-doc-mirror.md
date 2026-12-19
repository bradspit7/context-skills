---
name: authenticated-doc-mirror
category: Workflow-recipe
status: stable
tags:
  - browser-automation
  - scraping
  - documentation
  - chrome-mcp
  - auth
source:
home: personal
license:
cost: "one Chrome-MCP session + a stdlib localhost receiver; ~zero tokens beyond the driving turns"
requires:
  - "[[MCPs/claude-in-chrome]]"
combines:
  - "[[MCPs/claude-in-chrome]]"
conflicts: []
aliases:
  - auth-walled-site-mirror
  - localhost-receiver-mirror
---

# Authenticated-session doc mirror (login-walled sites → local corpus)

**One-line:** mirror an auth-walled documentation/knowledge site that `WebFetch` and anonymous
`requests` cannot reach (login redirect) by driving the user's **already-logged-in browser**: an
in-page async `fetch()` worker pool runs with the session's own credentials and POSTs each page
to a tiny localhost receiver that writes the corpus to disk.

## When to use

- The target is a **whole gated doc site** (tens–hundreds of pages), not one page — for a single
  page just read it via the Chrome MCP directly.
- Anonymous access 302s to a login page (SSO, NDA-gated vendor portals) and no export/API exists.
- The user's browser is already authenticated and connected via the Chrome MCP.

## Mechanism

1. **Receiver:** start a stdlib `http.server` bound to `127.0.0.1` (loopback ONLY — never
   `0.0.0.0`) whose POST handler writes each page's HTML plus a text-stripped `.txt` beside it.
2. **Enumerate:** collect the page URL list in-page (nav tree / sitemap / index links) via the
   Chrome MCP `javascript_tool`.
3. **Worker pool:** inject an async pool (concurrency ~4-6) that `fetch()`es each URL **with
   `credentials: 'include'`** — the requests ride the session's own cookies, so every page the
   user can see, the pool can capture — extracts the content node (e.g. `#main-content`), and
   POSTs `{url, html}` to the receiver.
4. **Verify count:** pages-written must equal pages-enumerated; missing pages get one retry
   round, then a named hole (never a silent partial mirror).

## Validation

Measured once (2026-07-04): mirrored **all 214 pages** of a vendor's NDA-gated API documentation
(anonymous `Invoke-WebRequest` 302'd to login; the in-session pool captured every page cleanly),
enabling an official-API digest + a read-only MCP build the same day.

## Pitfalls

- **Loopback only.** The receiver takes unauthenticated POSTs — bound to anything but
  `127.0.0.1` it is an open write endpoint on the LAN.
- **Confidential corpus stays out of repos.** NDA-gated / third-party-confidential mirrors live
  in the session scratchpad (or an explicitly gitignored dir), never committed — treat the
  mirror like the credential that produced it.
- **Rate-respect:** keep pool concurrency modest; this rides a real user session on the
  vendor's infrastructure.
- **A strict-CSP web app can refuse the loopback POST: probe before building the pool.** On
  Outlook on the web (a website project, 2026-10-20) the in-page `fetch()` of the content worked
  (a 1.84 MB image), but the POST to `127.0.0.1:8765` failed with `TypeError: Failed to fetch`,
  and so did a bare `OPTIONS` fetch to the receiver. Cause unconfirmed: the page's CSP
  `connect-src`, or Chrome's private/local-network check. Send one `OPTIONS` fetch from the
  target page to the receiver first; if it fails, the recipe does not work on that site as written.
- **Under auto mode the transfer reads as exfiltration.** In the same session the next shell
  command (reading the receiver's log) was denied by the auto-mode classifier as "Browser JS
  Exfil". For a handful of files use the app's own Download control instead, with the user's OK
  (Outlook: open the inline image, then Download; it lands in `~/Downloads`), and keep the
  receiver for a bulk mirror the user has explicitly approved.
- **The loopback POST can hang rather than fail.** On a public https page (a website project, 2026-11-05, a public government site) `fetch('http://127.0.0.1:8799/', {mode:'no-cors'})` hung until `Runtime.evaluate` timed out at 45 s. Cause not isolated: the receiver was single-threaded `HTTPServer`, which one stray connection can block, and Chrome may also hold such a request on its local-network permission. It was not retried, so use `ThreadingHTTPServer` and give the probe its own timeout (`AbortSignal.timeout`), and treat a hang like the refusal above.
- **A PDF needs pdf.js in the tab.** Claude in Chrome's page tools cannot read one: `get_page_text` returned "No text content found" and `computer screenshot` timed out on the same public PDF. What worked first try, in the PDF's tab: `import('https://cdnjs.cloudflare.com/ajax/libs/pdf.js/4.0.379/pdf.min.mjs')`, set `workerSrc`, `fetch(location.href)` for the bytes, `getDocument({data}).promise`, join `getTextContent()` page by page into a `window` variable, then read 900-character slices with `browser_batch`, since `javascript_tool` results truncate near 1,000 characters (16 pages, 28,185 characters, about 13 calls per 12,000), or a regex for the sentences you need. Not re-run from this text. A disguised headless browser is bot-check circumvention and the permission layer refuses it, so don't take that route.
- **This complements, not replaces, the global "escalate to browser automation" rule** — it is
  the bulk-capture branch of that escalation (the global CLAUDE.md web-retrieval section points
  here).
