#!/usr/bin/env python
"""google-account-hint.py -- PostToolUse hints for browser selection and account access.
Navigation hints name the Google account with access (UPGRADE-QUEUE 2026-10-11).

The user's Search Console, Business Profile and Netlify are managed from the Chrome profile
signed in to one business account (ACCESS_ACCOUNT, from $GOOGLE_ACCESS_ACCOUNT); the personal
account (NO_ACCESS_ACCOUNT, from $GOOGLE_NO_ACCESS_ACCOUNT) has no access. Both default to a
plain description; set them to the addresses the pages show.
Claude in Chrome names connected browsers by connection ("Browser 1", "Browser 2"), project
notes recorded the access profile by that name, and sessions landed on the personal account
(GSC "you don't have access", GBP 0 businesses) and asked the user to switch -- measured in
three website projects. A hook also reaches Workflow and Agent lenses, which never read a
project HANDOFF.

Browser selection (2026-11-11, inbox 88942ee; again 2026-11-25, inbox 15d682f): Chrome
select_browser and switch_browser get SELECTION_HINT before any URL checks. List the browsers
again, confirm the selection held, retry once, then stop if it still did not hold. Before each
paste or other write, select and confirm the browser and check the page account. This is advice
for the model, not a connection lock or a diagnosis of why a selection changed.

Navigation predicate (this file is the authority): tool_name is a navigation tool in TOOLS
below, and a URL it was given parses to a HOST that is exactly one of HOSTS --
compared on urllib's hostname (lower-cased, port and userinfo dropped, one trailing dot
dropped), never as a substring of the URL, so `search.google.com.evil.test` and
`?next=search.google.com` stay quiet (G#777). A URL with no scheme (`search.google.com/x`)
is read as https://, as the tools themselves do. The URL is tool_input.url for navigate,
preview_start and tabs_create_mcp; for browser_batch it is input.url of every action whose
name (its last `__` segment, so a full tool name works too) is in BATCH_NAVIGATORS. One call
gives at most one hint, however many actions reach a target host. tabs_create_mcp takes no
input today (it opens an empty tab); it is in scope so a url it may gain is read, and an
empty input stays quiet.

Variant: Claude in Chrome tools get the CHROME hint (switch to the browser signed in to
ACCESS_ACCOUNT yourself, by the account it shows, never by its "Browser N" name, never by
asking); the built-in browser (mcp__Claude_Browser__) gets the BUILTIN hint (its sign-ins are
separate from Chrome; do the task in Claude in Chrome's ACCESS_ACCOUNT profile when it is not on
ACCESS_ACCOUNT).
`list_connected_browsers` deliberately does not carry the hint: it fires on every Chrome task.

Business Profile: when any URL in the call reached business.google.com (and only then; never
Search Console or Netlify), GBP_WRITE_HINT is appended: load ~/.claude/page-write-check.js,
snapshot, set fields with it, press Save only when verify() returns ok, then read back (inbox
d57a7c8: a page-driven write there set a neighbouring Yes/No and a blended check passed it).
The file is run in full on the first page of a site and by the one-line reload it prints on the
next ones, and forget() removes its stored copy after the last save (UPGRADE-QUEUE 2026-11-12).

Sign-in page (UPGRADE-QUEUE: a site signed out in the session's Chrome profile is often signed
in on the user's other profile, and sessions asked the user to sign in): when a call earns no
target-host hint and its navigation ended on a sign-in page, it gets CHROME_SIGNIN_HINT (try
every connected browser with list_connected_browsers / select_browser before reporting the site
signed out or asking the user; report it signed out only when every browser is, naming them) or, in
the built-in browser, BUILTIN_SIGNIN_HINT (its sign-ins are separate from Chrome's, check in
Claude in Chrome). A call that earns the target-host hint gets that hint alone: it already
says to switch browsers itself. The URL judged is where each navigation the call made ended
up, read from the tool result (tool_response: a list of text content blocks; a string or a
{"content": [...]} result is read the same way). A navigate, preview_start or
tabs_create_mcp call makes one navigation; a browser_batch makes one per BATCH_NAVIGATORS
action, and may make none. Each navigation is resolved on its own, in order. (a) Its tab is
the tabId it named, else the tab the result says the call ran on; when that tab is in the
tab list a Claude in Chrome result carries ("Executed on tabId: <id>", then one line per
tab, `tabId <id>: "<title>" ("<url>")`), the navigation ended on the address listed for it
-- so another tab sitting on a sign-in page earns nothing, and a navigation that names no
tab is read beside one that names its own. (b) Else, when the result holds exactly as many
navigation lines as the call made navigations, it ended on the address in its own line, by
position. A navigation line stands at the start of a line: "Navigated to <url>" (Claude in
Chrome), "navigated to <url>" (built-in) or "[navigate] Navigated to <url>" (one per
navigate in a browser_batch). (c) Else it contributes nothing. The tab list comes first
because a browser_batch's line holds the URL that was ASKED for, not where a redirect ended
(two captured results, 2026-11-15: asked facebook.com/adsmanager and outlook.office.com/mail,
the tab on www.facebook.com/login.php and on login.microsoftonline.com; measured over this
machine's transcripts on 2026-11-16, every batch navigation whose tab ended elsewhere had
the asked URL in its line). The single navigate's line held the tab's own address wherever
the two differed, and the built-in browser lists no tabs, so both are judged as before.
When no navigation was resolved by (a) or (b), every navigation line in the result is
judged, and when it holds none, the URLs the call was given. A call that made no navigation
(a browser_batch that only takes a screenshot or reads the page) is judged the same way and
its tab list is never consulted: the tab it ran on sitting on a sign-in page is not a
navigation that ended there, and the hint would repeat on every such call.
A sign-in page is a host exactly in SIGNIN_HOSTS or a whole path segment in SIGNIN_SEGMENTS
(any case, a file extension dropped), on urllib's parse as above, never a substring of the
URL, so `?next=/login`, `/login-tips` and `login-help.example.com` stay quiet.

Wiring: settings.example.json, PostToolUse, matcher MATCHER below, in an entry of its own.
Claude Code 2.1.295 reads a tool-event matcher made only of [A-Za-z0-9_|, -] as a list of
exact names and anything else as an UNANCHORED RegExp (`oan` / `Y9` in the CLI), so MATCHER
is an anchored RegExp naming exactly TOOLS. The CLI runs PostToolUse hooks for MCP
tools too (it skips only its own end-conversation tool) and turns additionalContext into a
`PostToolUse:<tool> hook additional context: ...` meta message for the model.

Contract: a hint is JSON {"hookSpecificOutput": {"hookEventName": "PostToolUse",
"additionalContext": <hint>}} on stdout, exit 0; otherwise nothing on stdout. Each hint is one
metadata-only line in ~/.claude/run/rule-events/<session>.jsonl via hooklib (card = the host,
or browser-selection for a selection; never browser ids, URL paths or query strings).
Fail OPEN: bad JSON, missing tool names or any error exits 0 with nothing on stdout. A missing
hooklib or an unwritable log skips only the log line, never the hint. ASCII-only (project hook rule).
"""
import json
import os
import re
import sys
from urllib.parse import urlsplit

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

HOOK = "google-account-hint"
CHROME_PREFIX = "mcp__claude-in-chrome__"
BUILTIN_PREFIX = "mcp__Claude_Browser__"
SELECTION_TOOLS = (CHROME_PREFIX + "select_browser", CHROME_PREFIX + "switch_browser")
TOOLS = (CHROME_PREFIX + "navigate", CHROME_PREFIX + "browser_batch",
         CHROME_PREFIX + "tabs_create_mcp", BUILTIN_PREFIX + "navigate",
         BUILTIN_PREFIX + "browser_batch", BUILTIN_PREFIX + "preview_start") + SELECTION_TOOLS
MATCHER = ("^mcp__(claude-in-chrome__(navigate|browser_batch|tabs_create_mcp"
           "|select_browser|switch_browser)"
           "|Claude_Browser__(navigate|browser_batch|preview_start))$")
BATCH_NAVIGATORS = ("navigate", "tabs_create_mcp", "tabs_create", "preview_start")
HOSTS = ("search.google.com", "business.google.com", "app.netlify.com")

SELECTION_HINT = ("Run list_connected_browsers now and confirm the intended browser is selected. "
                  "If it did not hold, retry select_browser once, then list again. "
                  "If it still does not hold, stop and tell the user that other Claude in Chrome "
                  "sessions hold the connection. Before each paste or other write, pin the "
                  "intended browser with select_browser, confirm it held, and confirm the page's "
                  "signed-in account.")

# The account with access, and the one without, as the pages show them (example defaults).
ACCESS_ACCOUNT = os.environ.get("GOOGLE_ACCESS_ACCOUNT") or "the business Google account"
NO_ACCESS_ACCOUNT = os.environ.get("GOOGLE_NO_ACCESS_ACCOUNT") or "the personal Google account"
_FACT = ("The user's Search Console, Business Profile and Netlify are managed from the Chrome "
         "profile signed in to %s; %s has no access. " % (ACCESS_ACCOUNT, NO_ACCESS_ACCOUNT))
CHROME_HINT = (_FACT +
               "Check which account this page shows (on Google pages, find the \"Google Account\" "
               "button). If it is the wrong one, switch yourself and never ask the user: "
               "list_connected_browsers, then select_browser another browser and check again, "
               "choosing by the account the page shows, not by a \"Browser N\" name. Only if no "
               "connected browser is on " + ACCESS_ACCOUNT + ", say in one line which Chrome "
               "profile to connect.")
BUILTIN_HINT = (_FACT +
                "This built-in browser keeps its own sign-ins, separate from Chrome. Check which "
                "account this page shows (on Google pages, find the \"Google Account\" button); "
                "if it is not " + ACCESS_ACCOUNT + ", do this task in Claude in Chrome instead, "
                "in the browser signed in to " + ACCESS_ACCOUNT + ", chosen by the account the "
                "page shows, not by a "
                "\"Browser N\" name, and without asking the user.")
# Business Profile only (inbox d57a7c8: a page-driven write there set a neighbouring Yes/No).
GBP_HOST = "business.google.com"
GBP_WRITE_HINT = (" Before saving any edit on this Business Profile page, load "
                  "~/.claude/page-write-check.js: on the first page, read the file and run its "
                  "text with the page-script tool; it prints a one-line reload, and on the next "
                  "pages of the same site run that line instead. Take pageWriteCheck.snapshot(), "
                  "change fields only with pageWriteCheck.set(), and press Save only when "
                  "pageWriteCheck.verify() returns ok; after saving, read the values back, since "
                  "Google's review can change what lands. After the last save, run "
                  "pageWriteCheck.forget().")

# Sign-in pages: account sign-in hosts compared exactly (Google, Apple, Microsoft), and whole
# path segments, any case, a file extension dropped (`/login`, `/users/SignIn`, `/log-in.php`).
SIGNIN_HOSTS = ("accounts.google.com", "appleid.apple.com", "idmsa.apple.com",
                "login.microsoftonline.com", "login.live.com")
SIGNIN_SEGMENTS = ("login", "log-in", "log_in", "logon", "signin", "sign-in", "sign_in",
                   "wp-login")
CHROME_SIGNIN_HINT = ("This navigation ended on a sign-in page. A site signed out in this Chrome "
                      "profile is often signed in on the user's other profile, so before you "
                      "report it as signed out or ask the user to sign in, check yourself: "
                      "list_connected_browsers, then select_browser each other connected browser "
                      "and open this page there. Report the site as signed out only if it is "
                      "signed out in every connected browser, and name the browsers you tried.")
BUILTIN_SIGNIN_HINT = ("This navigation ended on a sign-in page. This built-in browser keeps its "
                       "own sign-ins, separate from Chrome's, so the site may be signed in in "
                       "Claude in Chrome. Before you report it as signed out or ask the user to "
                       "sign in, open the page in Claude in Chrome and check each connected "
                       "browser there (list_connected_browsers, then select_browser each one). "
                       "Report it as signed out only if it is signed out in every connected "
                       "browser, naming the browsers you tried.")

_SCHEME = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*://")
# The tools' own navigation line, at the start of a line of the result: "Navigated to <url>"
# (Claude in Chrome), "navigated to <url>" (built-in), "[navigate] Navigated to <url>" (batch).
_NAVIGATED = re.compile(r"^(?:\[[^\]\n]*\][ \t]*)?navigated to[ \t]+(\S+)", re.I | re.M)
# The tab context of a Claude in Chrome result: "- Executed on tabId: <id>", then one line per
# tab behind a bullet, `tabId <id>: "<title>" ("<url>")`. The URL is the LAST quoted
# parenthesis of its line, so a title holding one of its own is not read as the address.
_RAN_ON = re.compile(r"^[^\w\n]*Executed on tabId:[ \t]*(\d+)", re.M)
_TAB_LINE = re.compile(r'^[^\w\n]*tabId[ \t]+(\d+):.*\("([^"\s]+)"\)[ \t\r]*$', re.M)


def url_parts(url):
    """(host, path) a URL navigates to, host lower-cased, or None. A scheme-less URL is read
    as https."""
    if not isinstance(url, str):
        return None
    url = url.strip()
    if not url:
        return None
    if url.startswith("//"):
        url = "https:" + url
    elif not _SCHEME.match(url):
        url = "https://" + url
    try:
        parts = urlsplit(url)
        host = parts.hostname
    except ValueError:
        return None
    if not host:
        return None
    return (host[:-1] if host.endswith(".") else host), parts.path


def url_host(url):
    """The lower-cased host a URL navigates to, or None."""
    found = url_parts(url)
    return found[0] if found else None


def target_host(url):
    """The host when it is exactly one of HOSTS, else None (G#777: never a substring)."""
    host = url_host(url)
    return host if host in HOSTS else None


def signin_host(url):
    """The host when this URL is a sign-in page, else None: the host is exactly one of
    SIGNIN_HOSTS, or a whole path segment (extension dropped, any case) is one of
    SIGNIN_SEGMENTS. Never a substring of the URL: a query string is not the path."""
    found = url_parts(url)
    if found is None:
        return None
    host, path = found
    if host in SIGNIN_HOSTS:
        return host
    for seg in path.split("/"):
        if seg.lower().split(".")[0] in SIGNIN_SEGMENTS:
            return host
    return None


def result_texts(resp):
    """Every text a tool result carries: a string, a list of content blocks ({"type": "text",
    "text": ...}) or strings, or an object holding such a "content"."""
    if isinstance(resp, str):
        return [resp]
    if isinstance(resp, dict):
        resp = resp.get("content")
        if isinstance(resp, str):
            return [resp]
    if not isinstance(resp, list):
        return []
    return [b if isinstance(b, str) else b.get("text") for b in resp
            if isinstance(b, str) or (isinstance(b, dict) and isinstance(b.get("text"), str))]


def tab_context(resp):
    """(the tab id the result says the call ran on, or None; {tab id: URL} for every tab the
    result lists). Ids are digit strings; a later line for the same tab wins."""
    ran, listed = None, {}
    for text in result_texts(resp):
        for m in _RAN_ON.finditer(text):
            ran = m.group(1)
        for m in _TAB_LINE.finditer(text):
            listed[m.group(1)] = m.group(2)
    return ran, listed


def final_urls(resp, navs=()):
    """Every URL the result says a navigation ended on, in order. `navs` is the input of
    each navigation the call made (nav_inputs), and each is resolved on its own: the listed
    address of its tab (the tabId it named, else the tab the result ran on) when the result
    lists that tab, since a browser_batch's navigation line holds the URL that was asked
    for; else its own navigation line, when the result holds one per navigation; else
    nothing. When none was resolved, or the call made no navigation (its tab list is then
    never consulted), every navigation line."""
    lines = [m.group(1) for t in result_texts(resp) for m in _NAVIGATED.finditer(t)]
    ran, listed = tab_context(resp)
    ended = []
    for i, inp in enumerate(navs):
        tab = tab_of(inp) or ran
        if tab in listed:
            ended.append(listed[tab])
        elif len(lines) == len(navs):
            ended.append(lines[i])
    return ended or lines


def nav_inputs(tool_name, tool_input):
    """The input of every navigation this call made, in order: the call's own input, or for a
    browser_batch the input of each action named in BATCH_NAVIGATORS."""
    if not isinstance(tool_input, dict):
        return []
    if not tool_name.endswith("__browser_batch"):
        return [tool_input]
    actions = tool_input.get("actions")
    if not isinstance(actions, list):
        return []
    found = []
    for action in actions:
        if not isinstance(action, dict):
            continue
        name = action.get("name")
        inp = action.get("input")
        if (isinstance(name, str) and name.split("__")[-1] in BATCH_NAVIGATORS
                and isinstance(inp, dict)):
            found.append(inp)
    return found


def urls_of(tool_name, tool_input):
    """Every URL this call was given, in order."""
    return [inp.get("url") for inp in nav_inputs(tool_name, tool_input)]


def tab_of(inp):
    """The id of the tab one navigation named (the tabId beside its URL), as a digit
    string, or None when it named none."""
    tab = inp.get("tabId")
    if isinstance(tab, bool) or not isinstance(tab, (int, str)):
        return None
    return str(tab).strip() or None


def decide(payload):
    """(hint, card) for a browser selection, target host or a sign-in page, else None.
    A selection gets its own hint and browser-selection card, without reading URLs.
    Otherwise card is the first target host reached. Add the Business Profile sentence when
    any action reached GBP_HOST. A call that earns the target-host hint gets it alone, never
    the sign-in hint too. Otherwise a sign-in page is judged on the final URLs the result
    reports for the navigations this call made (final_urls), else on the URLs the call was
    given, and card is the first sign-in page's host."""
    if not isinstance(payload, dict):
        return None
    tool_name = payload.get("tool_name")
    if not isinstance(tool_name, str) or tool_name not in TOOLS:
        return None
    if tool_name in SELECTION_TOOLS:
        return SELECTION_HINT, "browser-selection"
    tool_input = payload.get("tool_input")
    builtin = tool_name.startswith(BUILTIN_PREFIX)
    hosts = [h for h in (target_host(u) for u in urls_of(tool_name, tool_input))
             if h is not None]
    if hosts:
        hint = BUILTIN_HINT if builtin else CHROME_HINT
        if GBP_HOST in hosts:
            hint += GBP_WRITE_HINT
        return hint, hosts[0]
    resp = payload.get("tool_response")
    landed = final_urls(resp, nav_inputs(tool_name, tool_input)) or urls_of(tool_name, tool_input)
    signin = [h for h in (signin_host(u) for u in landed) if h is not None]
    if not signin:
        return None
    return (BUILTIN_SIGNIN_HINT if builtin else CHROME_SIGNIN_HINT), signin[0]


def log_hint(payload, host):
    """One metadata-only rule event per hint; any failure (no hooklib) is swallowed."""
    try:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import hooklib
    except Exception:  # noqa: BLE001 -- a half-run bootstrap must not cost the hint
        return
    def text(key):
        v = payload.get(key)
        return v if isinstance(v, str) else ""
    hooklib.rule_event(text("session_id"), text("cwd"), HOOK, host, "hint",
                       text("tool_use_id") or None)


def main():
    try:
        raw = sys.stdin.buffer.read()
        payload = json.loads(raw.decode("utf-8", errors="replace").lstrip("\ufeff"))
        found = decide(payload)
        if found is None:
            return 0
        hint, host = found
        sys.stdout.write(json.dumps({"hookSpecificOutput": {
            "hookEventName": "PostToolUse",
            "additionalContext": hint,
        }}) + "\n")
        sys.stdout.flush()
    except Exception:  # noqa: BLE001 -- fail OPEN, see docstring
        return 0
    try:
        log_hint(payload, host)
    except Exception:  # noqa: BLE001 -- the hint is already written
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
