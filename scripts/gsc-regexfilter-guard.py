#!/usr/bin/env python
"""gsc-regexfilter-guard.py -- PreToolUse guard for Search Console MCP calls:
  1. Deny a `search_analytics` call carrying a non-empty `regexFilter` (added 2026-10-01).
  2. Deny a `search_analytics`, `enhanced_search_analytics` or `index_inspect` call whose
     `siteUrl` targets a domain mapped in DOMAIN_PROPERTIES with the wrong property, or carries
     leading/trailing whitespace or a malformed `http(s)://sc-domain:` prefix (added 2026-12-02).

mcp-server-gsc v0.3.0 advertises `regexFilter` on search_analytics (dist/schemas.js:34) but
the handler builds its filters from pageFilter / queryFilter / countryFilter / deviceFilter
only (dist/index.js:197-209) and returns the property's UNFILTERED top rows with success, so
an empty local match reads as "no demand". `enhanced_search_analytics` is left alone for
`regexFilter`: it forwards regexFilter (dist/search-console.js:58).

For `siteUrl`, sessions send `sc-domain:example.com` while the account holds only the
URL-prefix property `https://example.com/` (measured on one site), causing permission failures and
mcp-server-gsc's `https://sc-domain:...` fallback error (dist/search-console.js:29). Only
domains explicitly read from a project source file sit in DOMAIN_PROPERTIES; unmapped domains
pass unchanged.

DOMAIN_PROPERTIES is configuration: a JSON object in the file GSC_DOMAIN_PROPERTIES_FILE names
(default ~/.claude/gsc-domain-properties.json), mapping each lowercase domain to the property the
account really holds, for example
  {"_example.com": "scripts/search-report.py:77 (SITE = https://example.com/)",
   "example.com": "https://example.com/"}
Keys starting with "_" are comments and are skipped. Every entry MUST cite its authoritative project
source file (the property its reporting script reads), in a "_<domain>" comment key holding
<file>:<line>, as above; never guess a domain's property. A missing or unreadable file is an
empty map: only the regexFilter deny and the whitespace and malformed-prefix checks apply.

Predicate (this file is the authority): tool_name is mcp__<server>__<tool> for one of
PROPERTY_TOOLS with a GSC-named <server> -- a `gsc` token once the name is split on `_` and
`-`, or `searchconsole` once they are removed. A token, not a substring, so `gscraper` is not
GSC (G#777). The regexFilter deny applies to search_analytics only: there it is denied when
tool_input.regexFilter is a non-empty string, whitespace included (the server drops that too);
"", null and an absent key are allowed. Every server name seen in the user's website projects'
.mcp.json files is `gsc`.

Wiring: the installer, PreToolUse, matcher MATCHER below. Claude Code 2.1.293 reads a
matcher made only of [A-Za-z0-9_|, -] as a list of exact names and anything else as an
UNANCHORED RegExp (`$rn` / `U3` in the CLI), so MATCHER is anchored and is a superset of the
predicate: it reaches every server's three tools and the predicate here decides.

Contract, as the U3 guards: a deny is JSON (permissionDecision "deny", exit 0); otherwise
nothing on stdout. Each deny is one metadata-only line in ~/.claude/run/rule-events/<session>
.jsonl via hooklib (never the filter or siteUrl text). Fail OPEN: bad JSON, missing fields or
any error exits 0 with nothing on stdout; a missing hooklib or an unwritable log skips only
the log line, never the deny. ASCII-only (project hook rule).
"""
import json
import os
import re
import sys
import urllib.parse

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

HOOK = "gsc-regexfilter-guard"
CARD = "gsc-regexfilter"
TOOL = "search_analytics"
PROPERTY_TOOLS = ("search_analytics", "enhanced_search_analytics", "index_inspect")
MATCHER = "^mcp__.+__(search_analytics|enhanced_search_analytics|index_inspect)$"
MESSAGE = ("search_analytics ignores regexFilter: use queryFilter or pageFilter with "
           "filterOperator includingRegex (no regex: prefix)")

# Explicit per-credential domain -> Search Console property map, read from configuration (see the
# docstring). Every entry MUST cite its authoritative project source file (a "_<domain>": "<file>:<line>"
# comment key beside it); never guess a domain's property.
DOMAIN_PROPERTIES_FILE = os.environ.get("GSC_DOMAIN_PROPERTIES_FILE") or os.path.join(
    os.path.expanduser("~"), ".claude", "gsc-domain-properties.json")


def _load_domain_properties(path):
    """The domain -> property map in `path`; {} when it is missing, unreadable or not an object (fail open)."""
    try:
        with open(path, encoding="utf-8-sig") as fh:
            data = json.load(fh)
    except Exception:  # noqa: BLE001 -- no map is the documented default
        return {}
    if not isinstance(data, dict):
        return {}
    return {k: v for k, v in data.items()
            if isinstance(k, str) and not k.startswith("_") and isinstance(v, str)}


DOMAIN_PROPERTIES = _load_domain_properties(DOMAIN_PROPERTIES_FILE)

_TOKEN_SPLIT = re.compile(r"[_-]+")
_MALFORMED_SC_DOMAIN = re.compile(r"^https?://sc-domain:(.*)$", re.I)


def is_gsc_server(server):
    """True for a GSC-named MCP server segment: a `gsc` token, or `searchconsole`."""
    s = server.lower()
    if "gsc" in _TOKEN_SPLIT.split(s):
        return True
    return "searchconsole" in s.replace("_", "").replace("-", "")


def is_gsc_search_analytics(tool_name):
    """True for mcp__<GSC-named server>__search_analytics (never the enhanced tool)."""
    if not is_gsc_property_tool(tool_name):
        return False
    parts = tool_name.split("__")
    return len(parts) == 3 and parts[0] == "mcp" and parts[2] == TOOL


def is_gsc_property_tool(tool_name):
    """True for mcp__<GSC-named server>__<search_analytics|enhanced_search_analytics|index_inspect>."""
    if not isinstance(tool_name, str):
        return False
    parts = tool_name.split("__")
    if len(parts) != 3 or parts[0] != "mcp" or parts[2] not in PROPERTY_TOOLS:
        return False
    return is_gsc_server(parts[1])


def extract_domain(site_url):
    """Extract normalized apex/host candidate from sc-domain:<d> or http(s)://<host>/..."""
    low = site_url.lower()
    if low.startswith("sc-domain:"):
        host = low[len("sc-domain:"):].strip("/")
        if "/" in host:
            host = host.split("/", 1)[0]
        return host
    if "://" in site_url:
        parsed = urllib.parse.urlsplit(site_url)
        return (parsed.hostname or "").lower()
    return ""


def check_site_url(site_url):
    """Refusal reason when `site_url` is padded, malformed, or mismatches DOMAIN_PROPERTIES."""
    if not isinstance(site_url, str) or site_url == "":
        return None
    stripped = site_url.strip()
    if site_url != stripped:
        target = stripped or "<property>"
        dom = extract_domain(stripped)
        mapped = DOMAIN_PROPERTIES.get(dom) or (
            DOMAIN_PROPERTIES.get(dom[4:]) if dom.startswith("www.") else None
        )
        if mapped:
            target = mapped
        return "siteUrl has leading or trailing whitespace: pass %s without surrounding spaces" % target

    mal = _MALFORMED_SC_DOMAIN.match(site_url)
    if mal is not None:
        rest = mal.group(1).strip("/")
        dom = rest.lower()
        mapped = DOMAIN_PROPERTIES.get(dom) or (
            DOMAIN_PROPERTIES.get(dom[4:]) if dom.startswith("www.") else None
        )
        if mapped:
            return ("malformed Search Console siteUrl (https:// before sc-domain:): "
                    "for %s use %s" % (dom, mapped))
        return ("malformed Search Console siteUrl (do not prefix sc-domain: with http(s)://): "
                "use sc-domain:%s or https://%s/" % (rest or "<domain>", rest or "<domain>"))

    dom = extract_domain(site_url)
    if not dom:
        return None
    mapped = DOMAIN_PROPERTIES.get(dom)
    if mapped is None and dom.startswith("www."):
        mapped = DOMAIN_PROPERTIES.get(dom[4:])
    if mapped is not None and site_url != mapped:
        return ("Search Console account does not hold %s for this site: "
                "use %s instead" % (site_url, mapped))
    return None


def decide(payload):
    """Refusal message when this call must be denied, else None."""
    if not isinstance(payload, dict):
        return None
    tool_name = payload.get("tool_name")
    if not is_gsc_property_tool(tool_name):
        return None
    tool_input = payload.get("tool_input")
    if not isinstance(tool_input, dict):
        return None
    if is_gsc_search_analytics(tool_name):
        value = tool_input.get("regexFilter")
        if isinstance(value, str) and value != "":
            return MESSAGE
    site_reason = check_site_url(tool_input.get("siteUrl"))
    if site_reason is not None:
        return site_reason
    return None


def log_deny(payload):
    """One metadata-only rule event for a deny; any failure (no hooklib) is swallowed."""
    try:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import hooklib
    except Exception:  # noqa: BLE001 -- a half-run bootstrap must not cost the deny
        return
    def text(key):
        v = payload.get(key)
        return v if isinstance(v, str) else ""
    hooklib.rule_event(text("session_id"), text("cwd"), HOOK, CARD, "deny",
                       text("tool_use_id") or None)


def main():
    try:
        raw = sys.stdin.buffer.read()
        payload = json.loads(raw.decode("utf-8", errors="replace").lstrip("\ufeff"))
        message = decide(payload)
        if message is None:
            return 0
        sys.stdout.write(json.dumps({"hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": message,
        }}) + "\n")
        sys.stdout.flush()
    except Exception:  # noqa: BLE001 -- fail OPEN, see docstring
        return 0
    try:
        log_deny(payload)
    except Exception:  # noqa: BLE001 -- the deny is already written
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
