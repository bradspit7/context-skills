#!/usr/bin/env python
"""compare-choices.py -- ONE comparison page for every option run: "Keep as is" first, every
option, then Codex's when a Codex call ran.

Every option run shows the user one page, built the way a project's options picker was
(a serve.py plus a compare/index.html):
per decision a "why", Choice / Page / Screen button rows, one frame per choice flipped by
visibility, a description box, "This one", "Open this in its own tab", and a fixed bottom bar with
"Your picks" and "Copy picks". Each frame is the REAL page with that choice applied. This script
generalizes that picker and fixes its one known defect: that picker served "Keep as is" from the
live site/ tree, so once the winner was applied it showed the NEW look under the keep label. Here
the base is FROZEN: a `git archive` of the pinned commit (or a recorded snapshot dir), so Keep as
is stays the pinned bytes however the live tree moves.

  python compare-choices.py serve MANIFEST [--port N] [--owner SESSION_ID]
  python compare-choices.py check MANIFEST [--live]
  python compare-choices.py picks MANIFEST
  python compare-choices.py --selftest

serve     Validate, freeze the base, probe the port and REFUSE if anything already answers there
          (a second Windows bind can share a port and serve the wrong site), then serve, ask the
          running server for its own comparison page, and print the link ONLY once that answered
          200 with the page (a link printed sooner could reach the user with nothing to click):
            COMPARISON PAGE: http://127.0.0.1:<port>/
          When it did not (no answer within 10 s, another status, other bytes), serve prints one
          plain line instead, COMPARE-CHOICES REFUSED: the comparison page did not answer at
          <url> (<what came back>), stops the server and exits 2. It prints no link then.
          After the link it prints one more line, for a session (never give it to the user):
            REVIEW (for a session checking the options; no pick controls): http://127.0.0.1:<port>/review
          /review lists every decision and every choice by name, each with the link "Open this in its
          own tab" opens (one per page where a decision has several), and holds no This one, no
          script and nothing that sends (2026-11-11: a session only CHECKING the comparison page
          clicked This one by a stale element reference, and the record announced that pick as the
          user's). A session that wants to look at the options opens that, never the picker. Like
          /, it is claimed only for a request that is not a frame's: a frame asking for /review gets
          the site's own path.
          `/` is the comparison page. `/v/<decision>/<choice>/<page>` is the real page from the
          frozen base (a folder choice: from its folder first) with the choice applied: its CSS in
          a <style> before </head>, its fragment swapped in, its JS and the helper script before
          </body>. Every other path is served from the frozen base the way a static host serves it
          (/x -> x.html, /d/ -> d/index.html), so root-absolute assets and links work. A path that
          names a directory without its trailing slash (/v/d/1/docs, /docs, /v/d/1) answers 301
          to the same path plus "/", choice prefix and query kept, so the directory page's
          RELATIVE references resolve inside it; a folder choice's map entry naming that
          directory's own index ({"/docs": "docs/index.html"}) is redirected the same way; the
          comparison page's frames already use the slash form. A folder choice's JavaScript stays
          inside the choice too: in every .js / .mjs file it serves and in its pages' inline
          scripts, the root-absolute specifier of a static import or re-export at a statement
          start (import "/js/x.js", import {a} from "/js/x.js", export * from "/js/x.js") and of a
          string-literal dynamic import (import("/js/x.js")) is rewritten into the choice's prefix,
          the way its HTML and CSS references are. That is what keeps ONE module one module: a
          browser keys a module by the URL it REQUESTED, so a state.js imported as "./state.js"
          and as "/js/state.js" must be requested at one URL, or it runs twice (two state objects,
          two inits). The rewrite is a pattern match, not a parser: import-shaped text at a line
          start inside a template literal or a block comment is rewritten as well. What it cannot
          see (a computed specifier, import(`/js/${n}.js`), new Worker("/w.js"), fetch("/x"), an
          import map's targets) is routed by its Referer: a root-absolute request outside /v/
          whose Referer is a FOLDER choice's page (/v/<decision>/<choice>/...) answers 307 to the
          same path inside that choice (folder first, then base, as a prefixed request), so it
          loads the folder's file and not the base's, at any import depth. A module reached both
          that way and by a rewritten path is still two instances. A page that sets
          referrerpolicy="no-referrer" ("origin" and "strict-origin" too, as an attribute or a
          <meta name="referrer">) sends no path in its Referer and DEFEATS the 307; `check` warns
          when a folder choice's page carries one. A url choice's frame points straight at its
          own server (Choice kinds). The helper
          waits for fonts, then scrolls `at=<selector>` to the middle with window.scrollTo (never
          scrollIntoView, which also scrolls the comparison page around the frame).
          THE PAGE FITS THE WINDOW. In a window 981 px wide or more (DESK in
          PAGE_CSS) the page itself never scrolls: a rail on the left holds the picker and the
          preview takes the rest, every decision a tab of its own. It opens on the manifest's first
          width over 600 px, the preview fills the height the window leaves, and only a frame wider
          than its room is scaled, which its strip says (a 1440 px page at 100% from about 1830 px
          wide; at 1366 about 73%). Flipping choices moves nothing but the preview, which holds its
          scroll position: a frame on show carries its place to the next one, and the others follow
          once a scroll settles, so what a scroll wakes in them (lazy images, reveal effects) has
          happened before they are shown. The position is carried in pixels, so below a section
          whose height differs between choices the same pixels show slightly different content. A
          url choice's page is another origin: it keeps its own position, which the page says. A
          narrower window keeps the stacked page, every decision in turn, and it scrolls.
          A PREVIEW NEVER SENDS (a preview frame can hold a live form that posts to
          production). Every frame carries sandbox="allow-scripts allow-same-origin"
          (FRAME_SANDBOX; no allow-forms, so no form in a preview submits, a url choice's
          included), and every HTML page this server serves for a choice or from the base,
          whatever asked for it (Sec-Fetch-Dest iframe, document or none), gets the WRITE GUARD at
          its start, before any script of its own: every submit cancelled, a script's
          form.submit() a no-op, every non-GET fetch / XMLHttpRequest and every sendBeacon
          refused, the method judged as the browser derives it (fetch: new Request(input,
          init).method, so an explicit null is the method "null", never GET). The guard goes just
          after the page's <head> start tag when its prolog holds one, else after <html>, else
          after the doctype, else at the start (guard_offset reads only the prolog, so a "<head>"
          in a title's text is never taken for the tag). The guard is what holds where the
          sandbox does not: a script's writes inside a frame, and a choice page in a tab of its
          own (the browser's "Open frame in new tab"), wherever a root-absolute link leads from
          there. "Open this in its own tab" opens /own/<decision>/<choice>?p=<page index>, a page
          of this server's own (no guard: like the comparison page it holds no form and sends
          nothing) whose one frame fills the window and frames the choice exactly as the
          comparison page does (FRAME_SANDBOX, the same frame URL), never the choice's page itself:
          a url choice's form stays off there too. Only an existing decision / choice / page index
          is claimed, and never for a frame; any other /own/ path is served from the base. The
          guard cannot reach a url choice's page (served by its dev server as is: there only its
          forms are off, which the page and its own tab say), a worker's own fetch, or a
          third-party iframe inside a page (that iframe inherits the sandbox, so its forms are
          off, but not its scripts' writes). allow-same-origin keeps a frame's page same-origin
          with the comparison page, so a page script COULD reach up and lift its own sandbox: this
          stops accidents, not a hostile page. The comparison page itself wears one dark look of
          its own (near-black, lime, a little violet) whatever the system's colour scheme and no
          client's colours or words, so it sits beside any project's pages, and so does a choice's
          own tab; a frame's page still sees the system's colour scheme, never that dark. Ctrl-C (or
          Ctrl-Break / SIGTERM) stops it and removes the frozen copy. Serve it from a process that
          outlives the turn (a Terminal-panel tab), since the user clicks after the turn ends.
          Such a tab has no session id, so pass --owner with the session's (THE USER'S PICKS).
check     Validate the manifest against the frozen base and exit. --live also starts the server
          in-process on a free port, GETs the comparison page and every choice x page frame URL
          (a url choice's on its own server), following redirects, and prints one row each
          (status, bytes, what was applied, URL); every row must answer 200. A url choice whose
          response forbids framing on the comparison page's origin (http://127.0.0.1:<port>, the
          manifest's port) is a WARNING that the frame would be blank though the row says 200:
          X-Frame-Options DENY / SAMEORIGIN, or a Content-Security-Policy frame-ancestors whose
          source list does not allow that origin ('none'; 'self', another origin; a host or port
          that is not it; every enforced policy must allow it). A source this check cannot
          evaluate warns that the frame MAY be refused, to be checked on the page.
picks     One line per decision, "<decision title>: <choice name>", or "not picked", and under it a
          line for each comment, "  comment on <choice name>: <text>". Exit 0. A bad manifest exits as check
          does (exit 2, its REFUSED lines). What it drops as stale it also takes out of the record.

THE USER'S PICKS. The user presses "This one" and the session knows on their next message, with
nothing pasted (the prompt hook compare-picks-hook.py tells it, where it is installed). On the machine
that serves the page only; localStorage still keeps a copy, so
a server that has gone loses nothing, and "Copy picks" still works. The page POSTs all its picks to
/picks after each pick and says in the bottom bar whether they were saved, or that they did not reach
Claude and to use Copy picks. Its load asks GET /picks: a pick the server has wins over localStorage.
Tabs of one browser share that copy: a tab reads what another saved as it lands, and again when it is shown,
so no tab sends picks or comments older than the browser last saved (a second browser or device keeps its
own copy, which this does not reach).
  The record: ~/.claude/run/compare-picks/<manifest id>-<hash>.json, where the hash is a short one of
  the manifest's real path, so two manifest files sharing an id share neither a record, nor a sidecar,
  nor the page's storage keys, which carry it too (COMPARE_PICKS_DIR overrides the folder only while
  COMPARE_PICKS_TEST=1). It is written atomically: manifest_id, title, manifest (the absolute
  path), project, picks {<decision id>: {choice_id, decision_title, choice_name, picked_at}}, updated (UTC),
  and owner_session: serve's --owner, else the CLAUDE_CODE_SESSION_ID serve runs under, else
  absent. A serve started from a terminal tab must pass --owner with the session's id (what that
  session's own shell has as CLAUDE_CODE_SESSION_ID): such a tab has no session id (measured
  2026-11-10, a run_in_terminal tab), so without it the page has no owner. A blank --owner is a
  usage error (exit 64) and writes nothing. The hook tells the picks to that session only; another session in
  the folder hears whose page it is and not to act, and a record with no owner goes to any session
  saying no owner is known. A serve restarted in another session makes the page that session's: the
  record no longer matches and is rewritten. The picks command keeps the owner it finds.
  project is the folder the hook matches a session's cwd against: the git toplevel of the manifest
  (walking up for .git), else of base.repo, else of the folder serve was started in, else the
  manifest's own folder. The middle two are there because a run may write its manifest outside the
  repo (design-variants does), where the manifest alone says nothing about the project.
  POST /picks is refused, 4xx with nothing written, unless the Origin is exactly this server's
  (http://127.0.0.1:<port> or http://localhost:<port>), a Referer if sent names the comparison page,
  the content type is JSON, the body is at most 64 KB, and it parses to an object whose every decision
  id and choice id is in this manifest. POST anywhere else answers 501, as a server with no POST does.
  Success replaces the record and prints COMPARE-CHOICES PICKED <decision id>=<choice name>, flushed,
  for each changed pick. A preview frame sends nothing: the write guard makes no exception for /picks.
  picked_at is when that pick was made, UTC, in updated's style (2026-11-11T14:02:33Z): the time of the
  POST that first named that choice for that decision. A later POST that leaves the pick as it was keeps
  its time, so the hook can say when each pick was made. A pick in a record written before picked_at
  existed keeps having none (it is never given a time it was not made at).
  UNDO (2026-11-11). Pressing This one on the choice that is already the pick clears it, and the page
  POSTs the picks without it, so the record ends with no pick for that decision; the status beside This
  one says so ("Press This one again to undo."). A second press on This one within 600 ms of the pick
  it made is a double-click and is ignored, so a double-click never ends with no pick. The status line
  has a fixed height, so the words changing moves no control.
  A rebuilt comparison never carries a pick to a different design: at serve start, and in the picks
  command, a pick counts only if the same decision still has that choice id under the same name. A
  dropped pick leaves the record too, so the hook cannot tell it. And the hook tells nothing while the
  manifest is missing or newer than the record (in whole seconds, as the record's date is), because it
  cannot check a pick against it: a serve restart or a new pick rewrites the record, and it resumes.
THE USER'S COMMENTS. Every option has a comment box of its own, whether or not the user picks it: one
  box beside This one, showing the option on show, and a mark on each option that has a comment. What the
  user types is saved as they pause and when they leave the box, and the session hears it with their
  picks, on their next message, and again when they change it. POST /comments carries all of them, {<decision id>: {<choice
  id>: <text>}}, refused exactly as POST /picks is, and also over MAX_COMMENT characters or for a text that
  is not a string. The record gains comments {<decision id>: {<choice id>: {text, decision_title,
  choice_name}}} beside picks, only while there is one, so a record with none is what it always was. A
  comment is dropped as a pick is: its decision no longer has that choice id under that name. The picks
  command prints them under their decision, and Copy picks appends them. They are the user's words as typed and
  go to the session as a quotation; allow-same-origin means a hostile preview page could forge one, as it
  could forge a pick (this stops accidents, not a hostile page).

THE MANIFEST (JSON). Relative paths resolve against the manifest's own folder.

  {
    "title": "Header and forms: two choices",        page heading and the "Copy picks" prefix
    "lede": "...",                                     optional; default: a plain how-to-pick line
    "id": "site-header",                               localStorage key for the picks
    "base": {"repo": "C:/path/to/site-repo",           the BASE: a pinned commit ...
             "pin": "0123abcd4567",                    a commit sha (never HEAD or a branch)
             "site_root": "site"},                     the served dir inside the repo
            (or {"snapshot_dir": "path/to/base-snapshot"}: design-variants' dirty-base case;
             omit "base" only when every choice is served by a url)
    "port": 8790,                                      optional; --port wins; default 8790
    "decisions": [
      {"id": "fields", "title": "Form box outlines",
       "why": "The empty boxes' outlines are too faint to see.",
       "pages": [{"name": "Request a consultation", "path": "/book", "q": "at=%23firstName"},
                 {"name": "Homepage", "path": "/"}],
       "widths": [{"name": "Phone", "w": 392}, {"name": "Desktop", "w": 1440, "h": 900}],
                                     optional; default Phone 392, Small phone 362, Desktop 1440
                                     (a frame wider than its room is scaled to fit); h defaults
                                     to 660 up to 600 px wide, 900 above. In a window that fits
                                     the page (above), a frame over 600 px wide takes the height
                                     the window leaves instead of h, and one up to 600 px wide
                                     takes h or that height, whichever is less
       "choices": [
         {"c": "1", "kind": "keep", "name": "Keep as is", "text": "No change."},
         {"c": "2", "kind": "css", "name": "Darker outline", "text": "One plain line.",
          "css": "html body .field input{border-color:#5C6570}", "recommended": true},
         {"c": "3", "kind": "fragment", "name": "New form", "text": "...",
          "fragment_file": "form.html", "replace_id": "booking-form"},
         {"c": "4", "kind": "url", "name": "Dev build", "text": "...",
          "url": "http://127.0.0.1:5174/"},
         {"c": "5", "kind": "folder", "name": "Codex's take", "text": "...",
          "folder": "~/.claude/run/codex/pages/<key>/site",
          "map": {"/book": "book.html"}, "codex_call": "20261030-120000-abc123"}]}]
  }

Choice kinds. `keep`: nothing is applied (only the helper script); it is always the first choice,
there is exactly one, and its name is "Keep as is" (the default when omitted; text defaults to
"No change."). `css`: `css` (a string) or `css_file`, injected in a <style> before </head>.
`fragment`: `fragment_file` plus exactly one of `replace_id` (the element with that id, start tag
through its matching end tag, found with html.parser tracking same-name depth) or `replace_text`
(an exact substring, line endings ignored on both sides: a CRLF reads as an LF, it is counted that
way, and the fragment is served in the page's own line endings; check warns when CR bytes are the only
difference); it must match EXACTLY once on every page of its decision. `folder`: the
choice's pages resolve inside `folder` first (`map` sends a page path to a file in the folder),
everything else falls back to the base; the root-absolute src/href/srcset/url() references of
what it serves are rewritten to stay inside the choice, so a stylesheet the folder changed is the
one the page loads. A plain folder copy of a page another model built is a folder choice (a
static site's; a dev-server project's Codex variant is a url choice carrying its codex_call). A
folder choice is static files: a page it serves whose script entry is a .ts / .tsx / .jsx / .mts /
.cts file is refused (this server hands it back as source, never as JavaScript), and so is any
choice served from the base whose page does that.
`url`: the frame points straight at a running server. `url` is an http://127.0.0.1:<port>/ or
http://localhost:<port>/ origin (anything else, a non-loopback host above all, is refused) and each
page path of the decision is appended to it; nothing is proxied or injected (no helper either, so
`at=` does not scroll it, and no write guard: its frame's sandbox switches its forms off, in its own
tab too, but its own scripts can still send, and the page says so). It is how a dev-server project
shows its sandboxes: a build step, or a
/src/main.tsx module entry that this static server would hand back as raw TSX, needs the
project's own dev server, one per sandbox. The keep choice of such a project carries a `url` too:
the baseline dev server, run from a frozen `git worktree add "$BASELINE_DIR" "$PINNED_COMMIT"`,
never the live tree. The tool cannot verify that server's bytes against the pin, so `check` prints
a WARNING saying so. A decision may mix kinds.
Any kind but keep and url may add `js` / `js_file` (injected before </body>). `recommended: true` marks
at most one choice per decision. `codex_call` names the Codex call that produced the choice; a
Codex choice comes last, and the page tags it "Codex". `text` is ONE plain line for the user
(at most 60 words): reviewer and verify counts go in the run's report, never on the page.

Required page facts. Before check or serve reports the page, it compares each local design's
HTML with Keep as is and the project's site-tools.json declarations. Missing facts are loud
FACTS MISSING lines, with the decision, page, choice, fact name and expected string. They do
not block the page. A declaration missing from Keep as is is BASE MISSING, never a clean pass.
A page with no declarations says "declares nothing, checked nothing".

Add site.required_strings to the existing project config, keyed by the page paths in this
manifest (a trailing slash is ignored; /book and /book.html are separate declaration keys):

  "site": {
    "docroot": "site", "sandbox_dir": "sandbox",
    "required_strings": {
      "/book": {
        "text": {"Phone": "555-0100", "Price": "$12.34", "Terms": "Cancel anytime"},
        "form_names": {"Booking form": "consultation"},
        "field_names": {"Email address": "email", "Message": "message", "Form marker": "form-name"}
      }
    }
  }

The optional manifest project_root selects the directory holding site-tools.json. Otherwise
base.repo wins, then the manifest's git root, then the working directory's git root, then the
manifest's directory. Set project_root for snapshots or URL runs kept outside the project.
Declarations are read from that current project config, not the frozen copy. The comparison
baseline is the frozen Keep as is page, never a moving working-tree page. Invalid config is
NOT CHECKED, not an empty declaration. URL choices have no local HTML and report NOT CHECKED.

Matching case-folds Unicode and collapses whitespace, including non-breaking spaces. HTML
entities are decoded; inline tags add no space, block tags separate words. Text is a literal
substring match; form and field names are whole name-attribute matches. Hidden inputs still
count as fields. Comments, head, script, style, template and noscript content do not count.
Text under hidden or inline display:none / visibility:hidden is excluded. This is a static
HTML check: stylesheets, JavaScript changes, generated content and browser visibility are not
evaluated. It does not check form actions, field values or which form owns a field.

Refusals (exit 2, one `COMPARE-CHOICES REFUSED <what>` line each; never a page missing a
choice). First the SHAPE: a container of the wrong shape (the top level, base, decisions, a
decision, pages, a page, choices, a choice, widths, a width, map; an explicit null is a wrong
shape, while an ABSENT decisions / pages / choices is the ordinary refusal) or a field of the wrong type
(every supplied field is type-checked before anything else reads it, the refusal naming the field:
a replace_id of 123 would otherwise pass check and answer 409, a js object 500). Every schema
refusal is reported, then the run STOPS, before the base is frozen or any file is read. Then:
no decisions; a decision whose first choice is not kind keep; more than one keep; a
keep not named "Keep as is"; a codex_call on a choice with no page source (a keep, a missing
folder, a missing fragment file, no css); a Codex choice that is not last; a missing file (a
css/js/fragment file, a folder, a map target, the snapshot dir, a page the base lacks); a
replace_id / replace_text matching zero or more than one time; a page whose script entry is a
.ts / .tsx / .jsx / .mts / .cts file (a dev-server project: url choices); a pin that is not a commit sha or
does not resolve; a site_root the pin lacks; duplicate decision or choice ids; a choice text
over 60 words; more than one recommended choice; an unknown key (a typo would otherwise apply
nothing and look like Keep as is); a url that is not an http loopback origin with a port; a url on
a kind other than url / keep; js on a url choice; a missing base while a choice serves from it. A
codex_call whose ~/.claude/run/codex/calls/<id> dir is absent is a WARNING only (it may live on
another machine), as are a keep choice's url and a folder choice's path-stripping referrer policy. So is
each path a manifest that a commit will carry (inside a git repo, not ignored) names outside that repo: a
folder, fragment, css or js file, or snapshot_dir, absolute or climbing out with ..; the commit does not carry
it, so the page will not serve on another machine (check and serve both print it, before any refusal).

Exit: 0 done, 2 refused / a live row not 200 / the port is taken / the served page did not answer
its own request (no link printed), 64 usage error. ASCII-only.
Guard (kept in the central tooling repo, not shipped here): tests/test-compare-choices.py; mutation
batteries tests/mutations/compare_choices.py and compare_picks.py.
"""
import argparse
import bisect
import calendar
import hashlib
import html
import html.parser
import importlib.util
import json
import mimetypes
import os
import re
import shutil
import signal
import socket
import socketserver
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import http.client
import http.server
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)
    sys.stderr.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)

EXIT_OK, EXIT_INVALID, EXIT_USAGE = 0, 2, 64
DEFAULT_PORT = 8790
MAX_WORDS = 60
KEEP_NAME = "Keep as is"
KINDS = ("keep", "css", "fragment", "folder", "url")
# The keys whose value is a path a choice is served from (check_portable: a committed manifest's paths must be in
# the commit too).
PORTABLE_KEYS = ("folder", "fragment_file", "css_file", "js_file")
LOOPBACK_HOSTS = ("127.0.0.1", "localhost")
# A directory path without its slash: the answer never depends on who asks, so 301 is right.
REDIRECT_SLASH = 301
# A root-absolute request routed into a folder choice by its Referer: the same path answers
# differently per Referer, so it must never be cached as permanent (307, and no-store).
REDIRECT_CHOICE = 307
REFERER_CHOICE = re.compile(r"^/v/([^/]+)/([^/]+)/")
# Referrer policies that send no PATH for a same-origin request, which the Referer routing needs.
PATH_STRIPPING = ("no-referrer", "origin", "strict-origin")
# A script entry this static server never serves as JavaScript (a .tsx goes out as
# application/octet-stream, the source as written): only a project's dev server transpiles it.
UNTRANSPILED = (".ts", ".tsx", ".jsx", ".mts", ".cts")
# The <script type> values a browser runs as JavaScript ("" is no type). Any other type (text/babel,
# importmap, application/json) is data the page's own code reads, so its src is no entry.
JS_SCRIPT_TYPES = ("", "module", "text/javascript", "application/javascript", "application/ecmascript",
                   "application/x-javascript", "application/x-ecmascript", "text/ecmascript",
                   "text/x-javascript", "text/x-ecmascript", "text/jscript", "text/livescript")
JS_TYPES = ("text/javascript", "application/javascript")
DEFAULT_WIDTHS = [{"name": "Phone", "w": 392}, {"name": "Small phone", "w": 362},
                  {"name": "Desktop", "w": 1440}]
DEFAULT_LEDE = ("Each frame is the real page with that choice applied. Choice 1 always keeps things "
                "as they are. Click a choice to flip between them (the up and down arrow keys do it too) and "
                "the preview stays where you scrolled it. Press This one for the one you want. Your picks "
                "collect in the bar at the bottom.")
ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
# The page keeps its state in plain JavaScript objects keyed by these ids, and every such object already
# answers to these names: a decision called "constructor" reads as picked before any click.
JS_OBJECT_NAMES = frozenset(("constructor", "hasOwnProperty", "isPrototypeOf", "propertyIsEnumerable",
                             "toLocaleString", "toString", "valueOf"))
SHA_RE = re.compile(r"^[0-9a-fA-F]{7,64}$")
CALL_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
TOP_KEYS = {"title", "lede", "id", "base", "port", "decisions", "project_root"}
BASE_KEYS = ({"repo", "pin", "site_root"}, {"snapshot_dir"})
DECISION_KEYS = {"id", "title", "why", "pages", "widths", "choices"}
PAGE_KEYS = {"name", "path", "q"}
WIDTH_KEYS = {"name", "w", "h"}
CHOICE_KEYS = {"c", "name", "text", "kind", "recommended", "codex_call", "css", "css_file", "js",
               "js_file", "fragment_file", "replace_id", "replace_text", "folder", "map", "url"}
APPLY_KEYS = ("css", "css_file", "js", "js_file", "fragment_file", "replace_id", "replace_text",
              "folder", "map")

# Every field's JSON type, checked before anything else reads the field. A wrong type used to pass
# `check` and fail only when the user opened the choice (replace_id 123 -> 409, js {} -> 500).
TYPE_OK = {
    "str": lambda v: isinstance(v, str),
    "int": lambda v: isinstance(v, int) and not isinstance(v, bool),
    "bool": lambda v: isinstance(v, bool),
    "str|int": lambda v: isinstance(v, str) or (isinstance(v, int) and not isinstance(v, bool)),
}
TYPE_WORD = {"str": "a string", "int": "an integer", "bool": "true or false",
             "str|int": "a string (or an integer)"}
BASE_TYPES = {"repo": "str", "pin": "str", "site_root": "str", "snapshot_dir": "str"}
PAGE_TYPES = {"name": "str", "path": "str", "q": "str"}
WIDTH_TYPES = {"name": "str", "w": "int", "h": "int"}
CHOICE_TYPES = {"c": "str|int", "name": "str", "text": "str", "recommended": "bool", "codex_call": "str",
                "css": "str", "css_file": "str", "js": "str", "js_file": "str", "fragment_file": "str",
                "replace_id": "str", "replace_text": "str", "folder": "str", "url": "str"}


def type_name(v):
    """What a JSON value is, in the words a refusal uses."""
    if v is None:
        return "null"
    if isinstance(v, bool):
        return "true/false"
    if isinstance(v, int):
        return "an integer"
    if isinstance(v, float):
        return "a number"
    if isinstance(v, str):
        return "a string"
    if isinstance(v, list):
        return "a list"
    if isinstance(v, dict):
        return "an object"
    return type(v).__name__


def url_served(c):
    """A choice whose frame points at its own server: kind url, or a dev-server project's keep."""
    return c.get("kind") == "url" or (c.get("kind") == "keep" and "url" in c)


def url_problem(u):
    """None when `u` is an http loopback origin with a port (http://127.0.0.1:5173/); else why not."""
    try:
        s = urllib.parse.urlsplit(u)
        port = s.port
    except ValueError as e:
        return "is not a URL (%s)" % e
    if not s.netloc:
        return "is not an http://127.0.0.1:<port>/ origin"
    host = (s.hostname or "").lower()
    if host not in LOOPBACK_HOSTS:
        return ("is not a loopback origin: a url choice's frame points at a local server "
                "(http://127.0.0.1:<port>/ or http://localhost:<port>/), never %r" % (s.hostname or s.netloc))
    if s.scheme != "http":
        return "must start with http:// (a local dev server; %s:// is refused)" % s.scheme
    if port is None:
        return "names no port (http://%s:<port>/)" % host
    if s.username is not None or s.password is not None or s.path not in ("", "/") or s.query or s.fragment:
        return ("must be an origin only (http://%s:%d/): each page path of the decision is appended to it"
                % (host, port))
    return None


REFERRER_ATTR = re.compile(r"""(?<![\w-])referrerpolicy\s*=\s*(["']?)([^"'\s>]*)\1""", re.I)
REFERRER_META = re.compile(r"""<meta\b[^>]*\bname\s*=\s*["']?referrer(?=["'\s/>])[^>]*>""", re.I)
META_CONTENT = re.compile(r"""\bcontent\s*=\s*(["'])(.*?)\1|\bcontent\s*=\s*([^"'\s>]+)""", re.I | re.S)


def referrer_strippers(text):
    """The referrer policies in an HTML page that send no path for a same-origin request (they
    defeat the Referer routing that keeps a folder choice's root-absolute JavaScript inside it)."""
    out = []
    for m in REFERRER_ATTR.finditer(text):
        v = m.group(2).strip().lower()
        if v in PATH_STRIPPING:
            out.append('referrerpolicy="%s"' % v)
    for m in REFERRER_META.finditer(text):
        cm = META_CONTENT.search(m.group(0))
        if cm:
            toks = [t.strip().lower() for t in (cm.group(2) if cm.group(1) else cm.group(3)).split(",") if t.strip()]
            if toks and toks[-1] in PATH_STRIPPING:   # the last policy the browser understands wins
                out.append('<meta name="referrer" content="%s">' % toks[-1])
    return out

CSS_OPEN = '<style id="compare-choices-css">'
HELPER_START = "<!-- compare-choices helper -->"
HELPER_END = "<!-- /compare-choices helper -->"
GUARD_START = "<!-- compare-choices guard -->"
GUARD_END = "<!-- /compare-choices guard -->"
# Every preview frame's sandbox. allow-scripts: the page's own scripts and the helper's at= scroll
# run. allow-same-origin: the page keeps its origin, which a module script's load, localStorage and
# a folder choice's Referer routing need (an opaque origin sends a cross-origin, path-less Referer).
# NOT allow-forms: a form in a preview never submits, a url choice's included, whatever its page
# does. Nor allow-popups, allow-modals, allow-top-navigation: a preview opens no window, no dialog,
# and never navigates the comparison page away.
FRAME_SANDBOX = "allow-scripts allow-same-origin"
FORMS_OFF = "Forms and sending are switched off in these previews, here and in their own tabs."
DEV_CAVEAT = "A dev-server preview switches off only its forms: its own scripts can still send."
DEV_PLACE = "It also keeps its own scroll position when you flip: this page cannot move it."
# What a choice's own tab says (it frames the choice with FRAME_SANDBOX, as the comparison page does).
OWN_NOTE = "Forms and sending are switched off in this preview."
OWN_DEV_NOTE = "A dev server's page: its forms are switched off, but its own scripts can still send."
# The write guard: injected at the start of every HTML page this server serves for a choice or from
# the base, whatever asked for it, so it runs before the page's own scripts can keep a native fetch.
# It covers what the sandbox lets through (a script's writes) and a choice page that ends up in a tab
# of its own (the browser's "Open frame in new tab", and wherever a root-absolute link leads from
# there), where there is no frame and so no sandbox. It cannot reach a url choice (a dev server's page
# is served as is), a worker's own fetch, or a third-party iframe inside the page. It sets
# window.__ccGuard once installed (the tests read it inside the frame).
GUARD_JS = """(function () {
  /* compare-choices: a preview never sends. Every form submit is cancelled (a script's form.submit()
     too) and every non-GET fetch, XMLHttpRequest and sendBeacon is refused. */
  var NOTE = "compare-choices: sending is switched off in previews";
  function say(what) { try { console.warn(NOTE + " (" + what + " refused)"); } catch (x) {} }
  /* `m` is the method the request will carry, already converted the way the browser converts it (an
     explicit null is the method "null", never GET) */
  function reads(m) { m = String(m).toUpperCase(); return m === "GET" || m === "HEAD"; }
  addEventListener("submit", function (e) { e.preventDefault(); e.stopImmediatePropagation(); say("a form"); }, true);
  if (window.HTMLFormElement) HTMLFormElement.prototype.submit = function () { say("form.submit()"); };
  var fetch0 = window.fetch, Request0 = window.Request;
  if (fetch0) window.fetch = function (input, init) {
    /* The arguments become ONE Request, and that Request is what is checked and what is sent: its
       method is the one Fetch itself derives, and nothing single-use in them (a headers iterator, a
       body stream) is read twice. Never replay the original arguments: building the Request has
       already used such an iterator up, so a POST whose iterator threw would go out as a valid POST
       with no headers, and a GET's iterator headers would vanish. Arguments that cannot become a
       Request reject with that error, and nothing is sent. With no Request at all, or no arguments
       (the native fetch's own error), the arguments go as they are. */
    if (!Request0 || !arguments.length) return fetch0.apply(this, arguments);
    var r;
    try { r = new Request0(input, init); } catch (x) { return Promise.reject(x); }
    if (!reads(r.method)) { say("fetch " + r.method); return Promise.reject(new TypeError(NOTE)); }
    return fetch0.call(this, r);
  };
  var XP = window.XMLHttpRequest && XMLHttpRequest.prototype;
  if (XP) {
    var open0 = XP.open, send0 = XP.send;
    XP.open = function (m) { this.__ccRead = reads(m); return open0.apply(this, arguments); };
    XP.send = function () {
      if (this.__ccRead === false) { say("XMLHttpRequest"); throw new DOMException(NOTE, "NetworkError"); }
      return send0.apply(this, arguments);
    };
  }
  if (window.Navigator && Navigator.prototype.sendBeacon)
    Navigator.prototype.sendBeacon = function () { say("sendBeacon"); return false; };
  window.__ccGuard = true;
})();"""
HELPER_JS = """(function () {
  var q = new URLSearchParams(location.search);
  window.__compareChoicesAt = go;
  function go() {
    var at = q.get('at'), e = null;
    try { e = at && document.querySelector(at); } catch (x) { e = null; }
    /* window.scrollTo, never scrollIntoView: inside a same-origin frame that also scrolls the comparison page */
    if (e) { document.documentElement.style.scrollBehavior = 'auto';
      var r = e.getBoundingClientRect(); window.scrollTo(0, r.top + scrollY - (innerHeight - r.height) / 2); }
  }
  /* __compareChoicesPlaced: the comparison page has put this frame where the frame on show is, and that wins */
  (document.fonts ? document.fonts.ready : Promise.resolve()).then(function () {
    setTimeout(function () { if (!window.__compareChoicesPlaced) go(); }, 60);
  });
})();"""

for _ext, _type in ((".css", "text/css"), (".js", "text/javascript"), (".mjs", "text/javascript"),
                    (".svg", "image/svg+xml"), (".woff2", "font/woff2"), (".woff", "font/woff"),
                    (".webp", "image/webp"), (".avif", "image/avif"), (".json", "application/json")):
    mimetypes.add_type(_type, _ext)


def emit(kind, msg):
    print("COMPARE-CHOICES %s %s" % (kind, msg), flush=True)


# --------------------------------------------------------------------------- paths and git

def resolve_ex(root, url_path):
    """(file, slashless): URL path -> file under root, the way a static host resolves it: /x ->
    x.html when that page exists (the page wins over a folder of the same name), /d/ ->
    d/index.html, / -> index.html; file is None when absent or outside root. `slashless` is True
    when the path names a directory WITHOUT its trailing slash (/d): a static host answers that
    with a redirect to /d/, because served at /d the index's relative references resolve one
    level up."""
    rel = urllib.parse.unquote(url_path).lstrip("/")
    root = Path(root).resolve()
    p = (root / rel).resolve()
    if p != root and root not in p.parents:
        return None, False
    if rel and not rel.endswith("/") and not rel.lower().endswith((".html", ".htm")):
        page = (root / (rel + ".html")).resolve()
        if root in page.parents and page.is_file():
            return page, False
    if p.is_dir():
        index = p / "index.html"
        if not index.is_file():
            return None, False
        return index, bool(rel) and not rel.endswith("/")
    return (p if p.is_file() else None), False


def resolve(root, url_path):
    """The file resolve_ex() names (None when absent or outside root)."""
    return resolve_ex(root, url_path)[0]


def inside(root, rel):
    """root/rel when it stays inside root, else None."""
    root = Path(root).resolve()
    p = (root / rel).resolve()
    return p if (p == root or root in p.parents) else None


def norm_page(path):
    """'/research/' and '/research' are one page; '/' stays '/'."""
    s = "/" + urllib.parse.unquote(path).strip("/")
    return s


def git(repo, *args):
    try:
        return subprocess.run(["git", "-C", str(repo)] + list(args), capture_output=True, text=True,
                              encoding="utf-8", errors="replace", timeout=120)
    except (OSError, subprocess.SubprocessError) as e:
        return subprocess.CompletedProcess(args, 127, "", str(e))


def inside_git_repo(path):
    p = os.path.realpath(path)
    while True:
        if os.path.exists(os.path.join(p, ".git")):
            return p
        parent = os.path.dirname(p)
        if parent == p:
            return None
        p = parent


def codex_calls_dir():
    """Where codex-ask keeps one dir per call; its own run_dir() when importable (it honours the
    test knob), else the default."""
    try:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import codex_budget  # noqa: E402
        return os.path.join(codex_budget.run_dir(), "calls")
    except Exception:  # noqa: BLE001
        return os.path.join(os.path.expanduser("~"), ".claude", "run", "codex", "calls")


# --------------------------------------------------------------------------- the user's picks

def picks_dir():
    """Where the picks records live. The folder knob counts only while COMPARE_PICKS_TEST=1 (tests set
    it; sessions do not), the way codex_budget.test_knob gates its own."""
    if os.environ.get("COMPARE_PICKS_TEST") == "1" and os.environ.get("COMPARE_PICKS_DIR"):
        return os.environ["COMPARE_PICKS_DIR"]
    return os.path.join(os.path.expanduser("~"), ".claude", "run", "compare-picks")


def write_atomically(path, obj):
    """`obj` as JSON at `path`: a temp file beside it, then a replace, so a reader never sees half of
    one. Windows refuses the replace while the hook has the file open, for a moment, so it retries."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix=os.path.basename(path) + ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as fh:
            json.dump(obj, fh, indent=1)
        for attempt in range(40):
            try:
                os.replace(tmp, path)
                return
            except PermissionError:
                if attempt == 39:
                    raise
                time.sleep(0.05)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def read_record(path):
    """(the record, a problem to report): a record that is absent is (None, None)."""
    try:
        with open(path, encoding="utf-8") as fh:
            rec = json.load(fh)
    except FileNotFoundError:
        return None, None
    except (OSError, ValueError, RecursionError) as e:
        return None, "the picks record %s cannot be read, so it counts as no picks: %s" % (path, e)
    if not isinstance(rec, dict):
        return None, "the picks record %s is not a JSON object, so it counts as no picks" % path
    return rec, None


def pick_entry(d, c):
    return {"choice_id": c["c"], "decision_title": d["title"], "choice_name": c["name"]}


def picks_still_true(plan, rec):
    """What a record says that is still true of this manifest, in the manifest's order, so a rebuilt
    comparison never carries a pick to a different design: the same decision still has that choice id
    under the same name. Everything else is dropped."""
    if not isinstance(rec, dict):
        return {}
    saved = rec.get("picks")
    saved = saved if isinstance(saved, dict) else {}
    out = {}
    for d in plan.m["decisions"]:
        p = saved.get(d["id"])
        if not isinstance(p, dict):
            continue
        c = plan.choice(d["id"], p.get("choice_id"))
        if c is not None and c["name"] == p.get("choice_name"):
            out[d["id"]] = pick_entry(d, c)
            if isinstance(p.get("picked_at"), str):
                out[d["id"]]["picked_at"] = p["picked_at"]
    return out


def stamp_picks(new, old, at):
    """Each of `new`'s picks gains picked_at: a pick naming the same choice as `old`'s keeps old's time (none,
    when old's had none), and any other pick is `at`, the time of the POST that made it."""
    for did, p in new.items():
        was = old.get(did) or {}
        if was.get("choice_id") != p["choice_id"]:
            p["picked_at"] = at
        elif isinstance(was.get("picked_at"), str):
            p["picked_at"] = was["picked_at"]
    return new


def json_object(raw):
    """The one JSON object a POST body must be; ValueError saying why it is not."""
    try:
        body = json.loads(raw.decode("utf-8"))
    except (ValueError, RecursionError):
        raise ValueError("the body is not JSON")
    if not isinstance(body, dict):
        raise ValueError("the body is not a JSON object")
    return body


def picks_from_body(plan, raw):
    """The picks a POST /picks body names, in the manifest's order; ValueError saying why it cannot
    count: every decision id and choice id must be in this manifest."""
    body = json_object(raw)
    for did, cid in body.items():
        if plan.decision(did) is None:
            raise ValueError("unknown decision %r" % did)
        if plan.choice(did, cid) is None:
            raise ValueError("unknown choice %r for decision %r" % (cid, did))
    return {d["id"]: pick_entry(d, plan.choice(d["id"], body[d["id"]])) for d in plan.m["decisions"] if d["id"] in body}


MAX_COMMENT = 2000


def comment_entry(d, c, text):
    return {"text": text, "decision_title": d["title"], "choice_name": c["name"]}


def comments_still_true(plan, rec):
    """What a record's comments say that is still true of this manifest, by picks_still_true's rule: the same
    decision still has that choice id under the same name. Everything else is dropped."""
    saved = rec.get("comments") if isinstance(rec, dict) else None
    saved = saved if isinstance(saved, dict) else {}
    out = {}
    for d in plan.m["decisions"]:
        said = saved.get(d["id"])
        said = said if isinstance(said, dict) else {}
        kept = {}
        for c in d["choices"]:
            e = said.get(c["c"])
            if (isinstance(e, dict) and e.get("choice_name") == c["name"]
                    and isinstance(e.get("text"), str) and e["text"].strip()):
                kept[c["c"]] = comment_entry(d, c, e["text"])
        if kept:
            out[d["id"]] = kept
    return out


def comments_from_body(plan, raw):
    """The comments a POST /comments body names, in the manifest's order; ValueError saying why it cannot
    count. An empty text is no comment, so clearing a box takes its comment out."""
    body = json_object(raw)
    for did, said in body.items():
        if plan.decision(did) is None:
            raise ValueError("unknown decision %r" % did)
        if not isinstance(said, dict):
            raise ValueError("decision %r does not hold an object of comments" % did)
        for cid, text in said.items():
            if plan.choice(did, cid) is None:
                raise ValueError("unknown choice %r for decision %r" % (cid, did))
            if not isinstance(text, str):
                raise ValueError("the comment on choice %r of decision %r is not a string" % (cid, did))
            if len(text) > MAX_COMMENT:
                raise ValueError("the comment on choice %r of decision %r is over %d characters" % (cid, did, MAX_COMMENT))
    out = {}
    for d in plan.m["decisions"]:
        kept = {}
        for c in d["choices"]:
            text = body.get(d["id"], {}).get(c["c"], "").strip()
            if text:
                kept[c["c"]] = comment_entry(d, c, text)
        if kept:
            out[d["id"]] = kept
    return out


def one_line(text):
    return " ".join(text.split())


def project_folder(plan):
    """The folder a session's cwd is matched against: see THE USER'S PICKS in the module docstring."""
    base = plan.m.get("base")
    repo = base.get("repo") if isinstance(base, dict) else None
    found = (inside_git_repo(str(plan.path))
             or (inside_git_repo(str(plan.abs(repo))) if repo else None)
             or inside_git_repo(os.getcwd())
             or str(plan.dir))
    return Path(found).as_posix()


SERVE_OWNER = None     # serve --owner, set by cmd_serve: it wins over CLAUDE_CODE_SESSION_ID in every record


def session_id_arg(text):
    """serve --owner's value: a blank one is a usage error, never a quietly ownerless page."""
    if not text.strip():
        raise argparse.ArgumentTypeError("--owner is blank: pass the session's id, or leave --owner out")
    return text.strip()


def build_record(plan, picks, updated, comments=None):
    rec = {"manifest_id": plan.m["id"], "title": plan.m["title"], "manifest": plan.path.as_posix(),
           "project": project_folder(plan), "picks": picks, "updated": updated}
    owner = SERVE_OWNER or os.environ.get("CLAUDE_CODE_SESSION_ID")
    if owner:           # absent outside a session (a terminal tab, no --owner): the hook says no owner is known
        rec["owner_session"] = owner
    if comments:        # absent when there are none: such a record is exactly what it always was
        rec["comments"] = comments
    return rec


UPDATED_FORMAT = "%Y-%m-%dT%H:%M:%SZ"


def utc_now():
    return time.strftime(UPDATED_FORMAT, time.gmtime())


def manifest_newer(plan, rec):
    """The manifest changed after the record's date, in whole seconds, as that date is. An unreadable
    date counts as older: the record is rewritten, which is the safe side."""
    try:
        return int(os.stat(str(plan.path)).st_mtime) > calendar.timegm(time.strptime(rec.get("updated"), UPDATED_FORMAT))
    except (OSError, TypeError, ValueError):
        return True


def manifest_store(plan):
    """<id>-<a short hash of the manifest's real path>: what the record, its sidecar and the page's
    storage keys are named after, so another manifest file with the same id is another comparison."""
    where = os.path.normcase(os.path.realpath(str(plan.path)))
    return "%s-%s" % (plan.m["id"], hashlib.sha256(where.encode("utf-8")).hexdigest()[:10])


def record_path(plan):
    return os.path.join(picks_dir(), manifest_store(plan) + ".json")


def load_picks(srv, plan):
    """At serve start: keep what an existing record says that is still true, and take what is not out
    of the record too, or the hook would go on telling it. A record older than its manifest gets a new
    date even with nothing to drop: this has just checked it, and the hook is silent until something does."""
    path = record_path(plan)
    rec, problem = read_record(path)
    if problem:
        emit("WARNING", problem)
    srv.picks = picks_still_true(plan, rec)
    srv.comments = comments_still_true(plan, rec)
    if not isinstance(rec, dict):
        return
    srv.picks_updated = rec.get("updated")
    new = build_record(plan, srv.picks, srv.picks_updated, srv.comments)
    if new != rec or manifest_newer(plan, rec):
        new["updated"] = srv.picks_updated = utc_now()
        try:
            write_atomically(path, new)
        except OSError as e:
            emit("WARNING", "the picks record %s could not be updated: %s" % (path, e))


# --------------------------------------------------------------------------- fragments

class _IdFinder(html.parser.HTMLParser):
    """Every element whose id equals `target`: (start offset, end offset or None)."""
    VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param",
            "source", "track", "wbr"}

    def __init__(self, text, target):
        super().__init__(convert_charrefs=True)
        self.text, self.target = text, target
        self.lines = [0]
        for i, ch in enumerate(text):
            if ch == "\n":
                self.lines.append(i + 1)
        self.found = []          # [start, end] per element with the id
        self.open = None         # (tag, depth, index into found) of the element being closed

    def _off(self):
        line, col = self.getpos()
        return self.lines[line - 1] + col

    def handle_starttag(self, tag, attrs):
        start = self._off()
        if dict(attrs).get("id") == self.target:
            stt = self.get_starttag_text() or ""
            if tag in self.VOID:
                self.found.append([start, start + len(stt)])
            else:
                self.found.append([start, None])
                if self.open is None:
                    self.open = (tag, 1, len(self.found) - 1)
                return
        if self.open and tag == self.open[0] and tag not in self.VOID:
            self.open = (self.open[0], self.open[1] + 1, self.open[2])

    def handle_startendtag(self, tag, attrs):
        start = self._off()
        if dict(attrs).get("id") == self.target:
            self.found.append([start, start + len(self.get_starttag_text() or "")])

    def handle_endtag(self, tag):
        if self.open and tag == self.open[0]:
            depth = self.open[1] - 1
            if depth == 0:
                pos = self._off()
                end = self.text.find(">", pos)
                self.found[self.open[2]][1] = (end + 1) if end >= 0 else None
                self.open = None
            else:
                self.open = (self.open[0], depth, self.open[2])


def _lf_view(text):
    """`text` with every CRLF read as an LF (a CR not followed by an LF stays a character)."""
    return text.replace("\r\n", "\n")


def _page_offset(text, k):
    """The offset in `text` of offset `k` of its LF view: k plus the CRLFs whose LF falls before k there."""
    lfs = [m.start() - j for j, m in enumerate(re.finditer("\r\n", text))]
    return k + bisect.bisect_left(lfs, k)


def replace_text_counts(text, replace_text):
    """(count with line endings ignored, count byte for byte): check names both when they differ."""
    return (fragment_span(text, None, replace_text)[2],
            sum(1 for _m in re.finditer(re.escape(replace_text), text)))


def in_page_endings(fragment, page):
    """`fragment` in `page`'s own line endings: CRLF when the page holds more CRLF than bare LF, else LF."""
    fragment = fragment.replace("\r\n", "\n")
    crlf = page.count("\r\n")
    return fragment.replace("\n", "\r\n") if crlf > page.count("\n") - crlf else fragment


def fragment_span(text, replace_id=None, replace_text=None):
    """(start, end, count): the one span the fragment replaces, and how many matched. A replace_text
    matches with line endings ignored on both sides (a CRLF reads as an LF) and is counted that way: it is
    found in the page's LF view, as section-options-compare's element_count() counts it, and the span is
    mapped back to the page's own offsets, a CR inside it included (Codex 20261112-110507-aac549: a pattern
    run over the page let a CR kept in the replace_text take the page's CR)."""
    if replace_id is None and replace_text is None:
        return None, None, 0
    if replace_text is not None:
        view, needle = _lf_view(text), _lf_view(replace_text)
        hits = [(m.start(), m.end()) for m in re.finditer(re.escape(needle), view)]
        if len(hits) != 1:
            return None, None, len(hits)
        return _page_offset(text, hits[0][0]), _page_offset(text, hits[0][1]), 1
    p = _IdFinder(text, replace_id)
    try:
        p.feed(text)
        p.close()
    except Exception:  # noqa: BLE001
        pass
    found = p.found
    if len(found) != 1:
        return None, None, len(found)
    start, end = found[0]
    if end is None:
        return None, None, -1          # an element with no matching end tag
    return start, end, 1


# --------------------------------------------------------------------------- injection

def _escape_close(code, tag):
    return re.sub(r"</(%s)" % tag, r"<\\/\1", code, flags=re.I)


HTML_WS = "\t\n\f\r "


def _start_tag_end(text, i):
    """The offset just past the start tag whose name ends at `i`, read the way a browser's tokenizer
    reads it (a quoted attribute value may hold '>'), or -1 when the tag never closes."""
    n = len(text)
    while i < n:
        ch = text[i]
        if ch in HTML_WS or ch == "/":
            i += 1
        elif ch == ">":
            return i + 1
        else:
            # An attribute name (a leading '=' belongs to it), then an optional value.
            i += 1
            while i < n and text[i] not in HTML_WS and text[i] not in "/>=":
                i += 1
            j = i
            while j < n and text[j] in HTML_WS:
                j += 1
            if j < n and text[j] == "=":
                j += 1
                while j < n and text[j] in HTML_WS:
                    j += 1
                if j < n and text[j] in "\"'":
                    k = text.find(text[j], j + 1)
                    if k < 0:
                        return -1
                    i = k + 1
                else:
                    while j < n and text[j] not in HTML_WS and text[j] != ">":
                        j += 1
                    i = j
    return -1


def guard_offset(text):
    """Where the write guard goes: the earliest point of the page, where a browser runs it before
    any script of the page's own. Only the PROLOG is read: a BOM, whitespace, comments, the doctype
    (or a bogus comment, <?xml ...?>), and <html> and <head> start tags. The scan stops at the first
    token that is anything else (another element, an end tag, text), so it never reads inside a
    <title>, <textarea>, <script> or <style>, where "<head>" is TEXT (Codex 20261101-143130-551496 #3:
    html.parser reported a title's "<head>" as the tag, and the guard landed in the title's text, where
    no browser runs it; a regex over the whole page would do the same, G#426). The guard goes just
    after a <head> start tag the prolog holds, else after its last <html> start tag, else after its
    doctype, else at the start (after a BOM). Never before a doctype: that would put the page in quirks
    mode. Wherever it lands, a browser parses a <script> there into the head and runs it first."""
    at = 1 if text.startswith("\ufeff") else 0
    i, n = at, len(text)
    while i < n:
        if text[i] in HTML_WS:
            i += 1
        elif text.startswith("<!--", i):
            if text.startswith(">", i + 4) or text.startswith("->", i + 4):      # <!--> and <!---> are whole
                i += 5 if text.startswith(">", i + 4) else 6
                continue
            ends = [k for k in (text.find("-->", i + 4), text.find("--!>", i + 4)) if k >= 0]
            if not ends:
                break                   # an unclosed comment: the rest of the page is that comment
            k = min(ends)
            i = k + (3 if text.startswith("-->", k) else 4)
        elif text.startswith("<!", i) or text.startswith("<?", i):
            k = text.find(">", i + 2)  # the doctype, or a bogus comment, ends at its first '>'
            if k < 0:
                break
            if text[i + 2:i + 9].lower() == "doctype":
                at = k + 1
            i = k + 1
        elif text.startswith("<", i) and i + 1 < n and text[i + 1].isascii() and text[i + 1].isalpha():
            j = i + 1
            while j < n and text[j] not in HTML_WS and text[j] not in "/>":
                j += 1
            name = text[i + 1:j].lower()
            end = _start_tag_end(text, j) if name in ("html", "head") else -1
            if end < 0:
                break                   # another element (or a tag that never closes): content began
            at = i = end
            if name == "head":
                break
        else:
            break                       # an end tag, or text: the page's content has begun
    return at


def inject_guard(text):
    """The page with the write guard at its start (guard_offset), before any script of its own."""
    i = guard_offset(text)
    return text[:i] + GUARD_START + "<script>" + GUARD_JS + "</script>" + GUARD_END + text[i:]


def inject(text, css=None, js=None):
    """The page with the write guard first in its <head>, `css` in a <style> before the first
    </head>, and the helper (plus `js`) before the last </body>. Keep pages get the guard and the
    helper only."""
    if css:
        block = CSS_OPEN + _escape_close(css, "style") + "</style>"
        m = re.search(r"</head\s*>", text, re.I) or re.search(r"<body[\s>]", text, re.I)
        i = m.start() if m else 0
        text = text[:i] + block + text[i:]
    script = ""
    if js:
        script += '<script data-compare-choices="choice">' + _escape_close(js, "script") + "</script>"
    script += "<script>" + HELPER_JS + "</script>"
    block = HELPER_START + script + HELPER_END
    ends = list(re.finditer(r"</body\s*>", text, re.I))
    i = ends[-1].start() if ends else len(text)
    return inject_guard(text[:i] + block + text[i:])


class _Scripts(html.parser.HTMLParser):
    """Every <script> element of a page: [its attributes, content start offset, content end offset
    (None while unclosed)]. html.parser reads a script's content as text, so a "<script" inside a
    comment or a string is never taken for a tag, as a regex over the page would take it (G#426)."""

    def __init__(self, text):
        super().__init__(convert_charrefs=True)
        self.lines = [0]
        for i, ch in enumerate(text):
            if ch == "\n":
                self.lines.append(i + 1)
        self.found = []
        self.open = None             # index into found of the script being read

    def _off(self):
        line, col = self.getpos()
        return self.lines[line - 1] + col

    def handle_starttag(self, tag, attrs):
        if tag == "script":
            self.found.append([dict(attrs), self._off() + len(self.get_starttag_text() or ""), None])
            self.open = len(self.found) - 1

    def handle_startendtag(self, tag, attrs):
        if tag == "script":
            end = self._off() + len(self.get_starttag_text() or "")
            self.found.append([dict(attrs), end, end])

    def handle_endtag(self, tag):
        if tag == "script" and self.open is not None:
            self.found[self.open][2] = self._off()
            self.open = None


def scripts(text):
    p = _Scripts(text)
    try:
        p.feed(text)
        p.close()
    except Exception:  # noqa: BLE001
        pass
    return p.found


def runs_as_js(attrs):
    """Does a browser run this <script> as JavaScript (no type, a JavaScript type, or module)?"""
    return (attrs.get("type") or "").split(";")[0].strip().lower() in JS_SCRIPT_TYPES


def untranspiled_entries(text):
    """The src of every same-origin script a browser runs as JavaScript whose file is a .ts / .tsx /
    .jsx / .mts / .cts entry, which only a dev server serves as JavaScript. Another origin's src is
    left alone (esm.sh serves a .tsx as JavaScript), and so is a typed data script (text/babel)."""
    out = []
    for attrs, _start, _end in scripts(text):
        src = (attrs.get("src") or "").strip()
        if not src or not runs_as_js(attrs):
            continue
        try:
            u = urllib.parse.urlsplit(src)
        except ValueError:
            continue
        if not u.scheme and not u.netloc and urllib.parse.unquote(u.path).lower().endswith(UNTRANSPILED):
            out.append(src)
    return out


ATTR_URL = re.compile(r"""(\s(?:src|href|poster)\s*=\s*)(["']?)/(?![/\\])""", re.I)
SRCSET = re.compile(r"""(\ssrcset\s*=\s*)(["'])(.*?)\2""", re.I | re.S)
CSS_URL = re.compile(r"""(url\(\s*["']?)/(?![/\\])""", re.I)
CSS_IMPORT = re.compile(r"""(@import\s+["'])/(?![/\\])""", re.I)
# A root-absolute import specifier: a static import or re-export at a statement start (a line
# start, after ; { } or a block comment: import "/a.js"; import {x} from "/a.js"; export * from
# "/a.js"; minified import{x}from"/a.js" too) and a string-literal dynamic import anywhere
# (import("/a.js"), never obj.import("/a.js")). The span between the keyword and `from` stops at a
# quote, a backtick or a semicolon, so `var s = "x from '/a'"` is left alone. A computed specifier
# (a template literal, a variable) is not matched; the Referer 307 routes those.
JS_FROM = re.compile(r"""((?:^|[;{}]|\*/)\s*(?:import|export)\b[^;'"`]*?\bfrom\s*)(["'])/(?![/\\])""", re.M)
JS_BARE = re.compile(r"""((?:^|[;{}]|\*/)\s*import\s*)(["'])/(?![/\\])""", re.M)
JS_DYNAMIC = re.compile(r"""((?<![\w$.])import\s*\(\s*)(["'])/(?![/\\])""")


def rewrite_js(text, prefix):
    """A folder choice's root-absolute import specifiers kept inside it: "/js/a.js" ->
    "<prefix>js/a.js". A browser keys a module by the URL it requested, so this is what makes
    "./state.js" (relative to a module already inside the choice) and "/js/state.js" ONE module;
    redirecting "/js/state.js" to the same file would still instantiate it twice."""
    for rx in (JS_FROM, JS_BARE, JS_DYNAMIC):
        text = rx.sub(lambda m: m.group(1) + m.group(2) + prefix, text)
    return text


def rewrite_html(text, prefix):
    """Root-absolute references kept inside a folder choice: /css/a.css -> <prefix>css/a.css, and
    the import specifiers of its inline scripts (rewrite_js)."""
    for attrs, start, end in reversed(scripts(text)):
        if end is not None and end > start and not attrs.get("src") and runs_as_js(attrs):
            text = text[:start] + rewrite_js(text[start:end], prefix) + text[end:]
    text = ATTR_URL.sub(lambda m: m.group(1) + m.group(2) + prefix, text)

    def srcset(m):
        parts = []
        for cand in m.group(3).split(","):
            s = cand.lstrip()
            lead = cand[:len(cand) - len(s)]
            if s.startswith("/") and not s.startswith("//"):
                s = prefix + s[1:]
            parts.append(lead + s)
        return m.group(1) + m.group(2) + ",".join(parts) + m.group(2)
    text = SRCSET.sub(srcset, text)
    return rewrite_css(text, prefix)


def rewrite_css(text, prefix):
    text = CSS_URL.sub(lambda m: m.group(1) + prefix, text)
    return CSS_IMPORT.sub(lambda m: m.group(1) + prefix, text)


def read_text(path):
    return Path(path).read_bytes().decode("utf-8", "surrogateescape")


def to_bytes(text):
    return text.encode("utf-8", "surrogateescape")


# --------------------------------------------------------------------------- declared page facts

def fact_text(value):
    """Ignore case and whitespace, including non-breaking spaces."""
    return " ".join(value.casefold().split())


class PageFacts(html.parser.HTMLParser):
    """Text from static HTML and names on forms and controls."""
    VOID = frozenset("area base br col embed hr img input link meta param source track wbr".split())
    BLOCK = frozenset(("address article aside blockquote br dd div dl dt fieldset figcaption figure footer "
                       "form h1 h2 h3 h4 h5 h6 header hr li main nav ol p pre section table td th tr ul").split())
    INERT = frozenset(("head", "title", "script", "style", "template", "noscript"))
    HIDDEN_STYLE = re.compile(r"(?:^|;)\s*(?:display\s*:\s*none|visibility\s*:\s*(?:hidden|collapse))"
                              r"\s*(?:!important\s*)?(?:;|$)", re.I)

    def __init__(self, source):
        super().__init__(convert_charrefs=True)
        self.stack, self.parts = [], []
        self.names = {"form_names": set(), "field_names": set()}
        self.feed(source)
        self.close()
        self.text = fact_text("".join(self.parts))

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        parent_inert, parent_hidden = self.stack[-1][1:] if self.stack else (False, False)
        inert = parent_inert or tag in self.INERT
        hidden = (parent_hidden or inert or "hidden" in attrs
                  or bool(self.HIDDEN_STYLE.search(attrs.get("style") or "")))
        if not inert:
            group = "form_names" if tag == "form" else (
                "field_names" if tag in ("input", "select", "textarea", "button") else None)
            if group and attrs.get("name"):
                self.names[group].add(fact_text(attrs["name"]))
        if not hidden and tag in self.BLOCK:
            self.parts.append(" ")
        if tag not in self.VOID:
            self.stack.append((tag, inert, hidden))

    def handle_endtag(self, tag):
        visible = not self.stack or not self.stack[-1][2]
        for i in range(len(self.stack) - 1, -1, -1):
            if self.stack[i][0] == tag:
                del self.stack[i:]
                break
        if visible and tag in self.BLOCK:
            self.parts.append(" ")

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in self.VOID:
            self.handle_endtag(tag)

    def handle_data(self, data):
        if not self.stack or not self.stack[-1][2]:
            self.parts.append(data)

    def contains(self, group, value):
        value = fact_text(value)
        return value in self.text if group == "text" else value in self.names[group]


def load_required_strings(root):
    """Use the shared config loader in both the installed and repository layouts."""
    here = Path(__file__).resolve().parent
    for folder in (here / "site-tools", here.parent / "site-tools"):
        loader = folder / "sitetools.py"
        if loader.is_file():
            spec = importlib.util.spec_from_file_location("_compare_sitetools", loader)
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            return module.load(str(root))["site"].get("required_strings", {})
    raise ValueError("sitetools.py is missing; put the site-tools folder beside this script or its parent")


# --------------------------------------------------------------------------- the manifest

class Plan(object):
    """A validated manifest: decisions with resolved paths, plus the frozen base."""

    def __init__(self, path):
        self.path = Path(path).resolve()
        self.dir = self.path.parent
        self.problems, self.warnings = [], []
        self.fact_reports = []
        self.m = None
        self.base = None          # the served root (the frozen copy or the snapshot dir)
        self.tmp = None           # the temp dir to remove on exit (pin bases only)
        self.base_label = ""
        self.halt = False         # a wrong shape or type: stop after the schema pass

    def refuse(self, msg):
        self.problems.append(msg)

    def shape(self, msg):
        """A container of the wrong shape, or a field of the wrong type: refused, and validate()
        stops once the schema pass has reported everything, before the base is frozen or any file
        is read (what follows would traverse it: `"decisions": 12` used to raise TypeError there,
        with no refusal printed)."""
        self.halt = True
        self.refuse(msg)

    def abs(self, p):
        p = Path(os.path.expanduser(str(p)))
        return p if p.is_absolute() else (self.dir / p)

    # -- load ---------------------------------------------------------------- #

    def load(self):
        try:
            self.m = json.loads(self.path.read_text(encoding="utf-8-sig"))
        except OSError as e:
            self.refuse("missing file: the manifest %s cannot be read (%s)" % (self.path, e.strerror))
            return False
        except ValueError as e:
            self.refuse("the manifest %s is not valid JSON: %s" % (self.path, e))
            return False
        if not isinstance(self.m, dict):
            self.refuse("the manifest is not a JSON object")
            return False
        self._schema()
        return True

    def _keys(self, obj, allowed, where):
        if not isinstance(obj, dict):
            self.shape("%s is not a JSON object (it is %s)" % (where, type_name(obj)))
            return False
        for k in sorted(set(obj) - set(allowed)):
            self.refuse("unknown key %r in %s (allowed: %s)" % (k, where, ", ".join(sorted(allowed))))
        return True

    def _typed(self, obj, types, where):
        """Refuse (and halt on) every supplied field whose JSON type is wrong, naming it. Returns
        the set of wrong fields so the checks after it do not refuse the same field twice."""
        bad = set()
        for k in sorted(types):
            if k in obj and not TYPE_OK[types[k]](obj[k]):
                self.shape("%s: %r must be %s, not %s" % (where, k, TYPE_WORD[types[k]], type_name(obj[k])))
                bad.add(k)
        return bad

    def _schema(self):
        m = self.m
        self._keys(m, TOP_KEYS, "the manifest")
        if not isinstance(m.get("title"), str) or not m.get("title", "").strip():
            self.refuse("the manifest needs a non-empty 'title'")
        if not isinstance(m.get("id"), str) or not ID_RE.match(m.get("id", "")):
            self.refuse("the manifest needs an 'id' of letters, digits, '-' or '_' (the picks' storage key)")
        if "lede" in m and not isinstance(m["lede"], str):
            self.refuse("'lede' must be a string")
        if "port" in m and (not isinstance(m["port"], int) or not 0 <= m["port"] <= 65535):
            self.refuse("'port' must be an integer 0-65535")
        if "project_root" in m and (not isinstance(m["project_root"], str) or not m["project_root"].strip()):
            self.shape("'project_root' must be a non-empty path string")
        base = m.get("base")
        if "base" in m:
            if not isinstance(base, dict):
                self.shape("'base' must be a JSON object ({\"repo\", \"pin\", \"site_root\"} or "
                           "{\"snapshot_dir\"}), not %s" % type_name(base))
            elif not self._typed(base, BASE_TYPES, "'base'") and not (
                    set(base) <= BASE_KEYS[0] and {"repo", "pin"} <= set(base) or set(base) == BASE_KEYS[1]):
                self.refuse("'base' must be {\"repo\", \"pin\", \"site_root\"} or {\"snapshot_dir\"}")
        decisions = m.get("decisions")
        # A SUPPLIED container of the wrong shape, an explicit null included, is a shape refusal
        # (validate() stops before the base is frozen); only an ABSENT key, or an empty list, is
        # the ordinary "no decisions".
        if "decisions" in m and not isinstance(decisions, list):
            self.shape("'decisions' must be a list of decisions, not %s" % type_name(decisions))
            return
        if not decisions:
            self.refuse("no decisions: the manifest needs at least one decision")
            return
        seen = set()
        for i, d in enumerate(decisions):
            where = "decision %d" % (i + 1)
            if not self._keys(d, DECISION_KEYS, where):
                continue
            did = d.get("id")
            if not isinstance(did, str) or not ID_RE.match(did):
                self.refuse("%s needs an 'id' of letters, digits, '-' or '_'" % where)
            elif did in JS_OBJECT_NAMES:
                self.refuse("%s can't use the id %r: the page's script would read it as already set" % (where, did))
            elif did in seen:
                self.refuse("duplicate decision id %r" % did)
            else:
                seen.add(did)
                where = "decision %r" % did
            for k in ("title", "why"):
                if not isinstance(d.get(k), str) or not d.get(k, "").strip():
                    self.refuse("%s needs a non-empty %r" % (where, k))
            self._pages(d, where)
            self._widths(d, where)
            self._choices(d, where)
        if "base" not in m:
            # A url choice brings its own server; every other choice is served from the base.
            users = ["%s/%s" % (d.get("id"), c.get("c")) for d in decisions if isinstance(d, dict)
                     for c in d.get("choices", []) if c.get("kind") in KINDS and not url_served(c)]
            if users:
                self.refuse("'base' is missing, and choice %s serve%s from the frozen base: give "
                            "{\"repo\", \"pin\", \"site_root\"} or {\"snapshot_dir\"}"
                            % (", ".join(users[:6]), "s" if len(users) == 1 else ""))

    def _pages(self, d, where):
        pages = d.get("pages")
        if "pages" in d and not isinstance(pages, list):       # null included; absent is below
            self.shape("%s: 'pages' must be a list of pages, not %s" % (where, type_name(pages)))
            d["pages"] = []
            return
        if not pages:
            self.refuse("%s needs at least one page" % where)
            d["pages"] = []
            return
        good = []
        for j, p in enumerate(pages):
            pw = "%s page %d" % (where, j + 1)
            if not self._keys(p, PAGE_KEYS, pw):
                continue
            bad = self._typed(p, PAGE_TYPES, pw)
            if "name" not in bad and not p.get("name", "").strip():
                self.refuse("%s needs a 'name'" % pw)
            if "path" not in bad and not p.get("path", "").startswith("/"):
                self.refuse("%s needs a 'path' starting with '/'" % pw)
            if "q" not in bad:
                p["q"] = p.get("q", "").lstrip("?")
            good.append(p)
        d["pages"] = good

    def _widths(self, d, where):
        widths = d.get("widths", DEFAULT_WIDTHS)
        if not isinstance(widths, list):
            self.shape("%s: 'widths' must be a list, not %s" % (where, type_name(widths)))
            widths = []
        elif not widths:
            self.refuse("%s: 'widths' must be a non-empty list" % where)
        out = []
        for j, w in enumerate(widths):
            ww = "%s width %d" % (where, j + 1)
            if not self._keys(w, WIDTH_KEYS, ww) or self._typed(w, WIDTH_TYPES, ww):
                continue
            h = w.get("h", 660 if isinstance(w.get("w"), int) and w["w"] <= 600 else 900)
            if not isinstance(w.get("name"), str) or not isinstance(w.get("w"), int) \
                    or not 200 <= w["w"] <= 3840 or not 200 <= h <= 4000:
                self.refuse("%s needs a 'name' and integer 'w' 200-3840 (optional 'h' 200-4000)" % ww)
                continue
            out.append({"name": w["name"], "w": w["w"], "h": h})
        d["widths"] = out or [dict(x, h=660 if x["w"] <= 600 else 900) for x in DEFAULT_WIDTHS]

    def _choice_fields(self, c, cw):
        """The choice's field types and its map's shape, before anything else reads them."""
        bad = self._typed(c, CHOICE_TYPES, cw)
        if "map" in c:
            if not isinstance(c["map"], dict):
                self.shape("%s: 'map' must be a JSON object {\"<page path>\": \"<file in the folder>\"}, not %s"
                           % (cw, type_name(c["map"])))
                bad.add("map")
            else:
                # JSON object keys are always strings; a value need not be.
                for k, v in sorted(c["map"].items(), key=lambda kv: str(kv[0])):
                    if not isinstance(k, str) or not isinstance(v, str):
                        self.shape("%s: 'map' entry %r -> %r must map a page path (a string) to a file in "
                                   "the folder (a string), not %s" % (cw, k, v, type_name(v)))
                        bad.add("map")
        return bad

    def _choices(self, d, where):
        chs = d.get("choices")
        if "choices" in d and not isinstance(chs, list):       # null included; absent is below
            self.shape("%s: 'choices' must be a list of choices, not %s" % (where, type_name(chs)))
            d["choices"] = []
            return
        if not chs:
            self.refuse("%s has no choices" % where)
            d["choices"] = []
            return
        good = []                       # (choice, the set of its fields of the wrong type)
        for j, c in enumerate(chs):
            cw = "%s choice %d" % (where, j + 1)
            if not self._keys(c, CHOICE_KEYS, cw):
                continue
            bad = self._choice_fields(c, cw)
            if "c" not in bad and isinstance(c.get("c"), int):
                c["c"] = str(c["c"])
            good.append((c, bad))
        d["choices"] = chs = [c for c, _bad in good]
        if not chs:
            return
        # Choice 1 always keeps things as they are, and there is only one of it.
        if chs[0].get("kind") != "keep":
            self.refuse("%s: the first choice must be kind keep (\"Keep as is\"), not %r"
                        % (where, chs[0].get("kind")))
        keeps = [c for c in chs if c.get("kind") == "keep"]
        if len(keeps) > 1:
            self.refuse("%s has more than one keep choice (%d)" % (where, len(keeps)))
        recs = [c for c in chs if c.get("recommended") is True]
        if len(recs) > 1:
            self.refuse("%s has more than one recommended choice (%s)"
                        % (where, ", ".join(str(c.get("c")) for c in recs)))
        seen_codex = False
        ids = set()
        for c, bad in good:
            cid = c.get("c")
            cw = "%s choice %r" % (where, cid)
            if "c" in bad:
                pass                    # refused, by name, in _typed
            elif not isinstance(cid, str) or not ID_RE.match(cid):
                self.refuse("%s choice %r needs a 'c' of letters, digits, '-' or '_'" % (where, cid))
            elif cid in JS_OBJECT_NAMES:
                self.refuse("%s choice can't use the id %r: the page's script would read it as already set" % (where, cid))
            elif cid in ids:
                self.refuse("%s: duplicate choice id %r" % (where, cid))
            else:
                ids.add(cid)
            kind = c.get("kind")
            if kind not in KINDS:
                self.refuse("%s: kind must be one of %s, not %r" % (cw, ", ".join(KINDS), kind))
                continue
            if kind == "keep":
                c.setdefault("name", KEEP_NAME)
                c.setdefault("text", "No change.")
                if "name" not in bad and c.get("name") != KEEP_NAME:
                    self.refuse("%s: the keep choice is always named \"%s\", not %r"
                                % (cw, KEEP_NAME, c.get("name")))
                extra = [k for k in APPLY_KEYS if k in c]
                if extra:
                    self.refuse("%s: a keep choice applies nothing; remove %s" % (cw, ", ".join(extra)))
            for k in ("name", "text"):
                if k not in bad and not c.get(k, "").strip():
                    self.refuse("%s needs a non-empty %r" % (cw, k))
            text = c.get("text", "") if "text" not in bad else ""
            if len(text.split()) > MAX_WORDS:
                self.refuse("%s: its text is %d words, over %d words (one plain line per choice; "
                            "reviewer and verify counts go in the run's report, never on the page)"
                            % (cw, len(text.split()), MAX_WORDS))
            if kind != "css" and ("css" in c or "css_file" in c):
                self.refuse("%s: css / css_file belong to kind css" % cw)
            if kind == "fragment" and ("replace_id" in c) == ("replace_text" in c):
                self.refuse("%s: a fragment needs exactly one of replace_id / replace_text" % cw)
            if kind != "fragment" and any(k in c for k in ("fragment_file", "replace_id", "replace_text")):
                self.refuse("%s: fragment_file / replace_id / replace_text belong to kind fragment" % cw)
            if kind != "folder" and ("folder" in c or "map" in c):
                self.refuse("%s: folder / map belong to kind folder" % cw)
            if "url" in c and kind not in ("url", "keep"):
                self.refuse("%s: 'url' belongs to kind url (or the keep choice of a dev-server project)" % cw)
            if kind == "url":
                if "url" not in c:
                    self.refuse("%s: a url choice needs a 'url' (http://127.0.0.1:<port>/)" % cw)
                for k in ("js", "js_file"):
                    if k in c:
                        self.refuse("%s: a url choice is its server's page as served, nothing is injected; "
                                    "remove %s" % (cw, k))
            if "url" in c and "url" not in bad and kind in ("url", "keep"):
                why = url_problem(c["url"])
                if why:
                    self.refuse("%s: url %r %s" % (cw, c["url"], why))
            # A Codex choice comes last; nothing that is not Codex's follows it.
            if "codex_call" in c:
                seen_codex = True
            elif seen_codex:
                self.refuse("%s: the Codex choice (codex_call) must be the last choice; %r follows it"
                            % (where, cid))

    # -- the base and the files ---------------------------------------------- #

    def freeze(self):
        """The frozen base: a git archive of the pin into a temp dir outside every repo, or the
        snapshot dir as is. Never the live working tree."""
        base = self.m.get("base") if isinstance(self.m, dict) else None
        if not isinstance(base, dict):
            return False
        if "snapshot_dir" in base:
            p = self.abs(base["snapshot_dir"])
            if not p.is_dir():
                self.refuse("missing file: base.snapshot_dir %s is not a directory" % p)
                return False
            self.base, self.base_label = p.resolve(), "snapshot %s" % p
            return True
        repo, pin = self.abs(base.get("repo", "")), str(base.get("pin", ""))
        site_root = str(base.get("site_root", "") or "").strip("/\\")
        if not SHA_RE.match(pin):
            self.refuse("base.pin %r is not a commit sha: a moving ref (HEAD, a branch) shows the winner "
                        "under Keep as is once the winner is committed" % pin)
            return False
        r = git(repo, "rev-parse", "--verify", "--quiet", pin + "^{commit}")
        if r.returncode != 0 or not r.stdout.strip():
            self.refuse("base.pin %s does not resolve to a commit in %s" % (pin, repo))
            return False
        sha = r.stdout.strip()
        tmp = Path(tempfile.mkdtemp(prefix="compare-choices-"))
        holder = inside_git_repo(str(tmp))
        if holder:
            shutil.rmtree(tmp, ignore_errors=True)
            self.refuse("the frozen base must be outside every git repo; %s is inside %s" % (tmp, holder))
            return False
        self.tmp = tmp
        tar = tmp / "base.tar"
        # The archive keeps the checkout's line endings on purpose (core.autocrlf applies): matching ignores them.
        a = subprocess.run(["git", "-C", str(repo), "archive", "--format=tar", "-o", str(tar), sha, "--",
                            site_root or "."], capture_output=True, text=True, encoding="utf-8",
                           errors="replace")
        if a.returncode != 0 or not tar.is_file():
            self.refuse("base.site_root %r does not exist at %s in %s: %s"
                        % (site_root, sha[:12], repo, (a.stderr or "").strip()[:200]))
            return False
        with tarfile.open(tar) as tf:
            if hasattr(tarfile, "data_filter"):
                tf.extractall(tmp / "tree", filter="data")
            else:
                tf.extractall(tmp / "tree")
        tar.unlink()
        root = (tmp / "tree" / site_root) if site_root else (tmp / "tree")
        if not root.is_dir():
            self.refuse("base.site_root %r is not a directory at %s" % (site_root, sha[:12]))
            return False
        self.base = root.resolve()
        self.base_label = "pin %s (%s) of %s" % (sha[:12], site_root or ".", repo)
        return True

    def cleanup(self):
        if self.tmp is not None:
            shutil.rmtree(self.tmp, ignore_errors=True)

    def _file(self, c, key, where):
        p = self.abs(c[key])
        if not p.is_file():
            self.refuse("missing file: %s %s %s" % (where, key, p))
            return None
        return p

    def check_files(self):
        """Every file a choice names exists, every page exists in the base, every fragment matches
        exactly once on every page of its decision, every Codex choice has a page source. Runs only
        after a schema pass with no wrong shape or type (validate() stops before it otherwise)."""
        calls = codex_calls_dir()
        for d in self.m.get("decisions") or []:
            where = "decision %r" % d.get("id")
            base_pages = {}
            # A decision whose every choice is served by its own url needs no page in the base
            # (a dev-server project may have no committed HTML entry at all).
            from_base = any(not url_served(c) for c in d.get("choices", []))
            for p in d.get("pages", []):
                if not from_base or not isinstance(p.get("path"), str) or self.base is None:
                    continue
                f = resolve(self.base, p["path"])
                if f is None or f.suffix.lower() not in (".html", ".htm"):
                    self.refuse("missing file: %s page %s does not exist in the base (%s)"
                                % (where, p["path"], self.base_label))
                else:
                    base_pages[p["path"]] = f
            for c in d.get("choices", []):
                self._check_choice(d, c, where, base_pages, calls)

    def _check_choice(self, d, c, where, base_pages, calls):
        kind = c.get("kind")
        cw = "%s choice %r" % (where, c.get("c"))
        source = False                  # does the choice have a page source of its own?
        for key in ("css_file", "js_file"):
            if key in c and isinstance(c[key], str):
                f = self._file(c, key, cw)
                source = source or (key == "css_file" and f is not None)
        if kind == "url":
            source = True               # its own server (url_problem() already vetted the origin)
        elif kind == "keep" and "url" in c:
            self.warnings.append(
                "%s: Keep as is is served by %s, a server this tool cannot verify: run it from a frozen "
                "`git worktree add \"$BASELINE_DIR\" \"$PINNED_COMMIT\"`, never the live tree; its bytes "
                "are not checked against the pin" % (cw, c["url"]))
        elif kind == "css":
            if isinstance(c.get("css"), str) and c["css"].strip():
                source = True
            if not source:
                self.refuse("%s: a css choice needs a non-empty 'css' or an existing 'css_file'" % cw)
        elif kind == "fragment" and isinstance(c.get("fragment_file"), str):
            f = self._file(c, "fragment_file", cw)
            source = f is not None
            rid, rtext = c.get("replace_id"), c.get("replace_text")
            if source and (isinstance(rid, str) or isinstance(rtext, str)):
                for path, page in base_pages.items():
                    page_text = read_text(page)
                    rt = rtext if isinstance(rtext, str) else None
                    _s, _e, n = fragment_span(page_text, rid if isinstance(rid, str) else None, rt)
                    # A replace_text is matched with line endings ignored; byte for byte it may count otherwise.
                    bytewise = n if rt is None else replace_text_counts(page_text, rt)[1]
                    what = ("replace_id %r" % rid) if isinstance(rid, str) else ("replace_text %r" % rtext)
                    if n == -1:
                        self.refuse("%s: %s has no matching end tag on %s" % (cw, what, path))
                    elif n != 1:
                        self.refuse("%s: %s matches %d times on %s%s (it must match exactly once)"
                                    % (cw, what, n, path,
                                       "" if bytewise == n else " (byte for byte: %d)" % bytewise))
                    elif bytewise != 1:
                        self.warnings.append(
                            "%s: replace_text matches %s once only with line endings ignored (byte for byte: "
                            "%d); it is served in the page's own line endings" % (cw, path, bytewise))
        elif kind == "fragment":
            self.refuse("%s: a fragment needs a 'fragment_file'" % cw)
        elif kind == "folder":
            folder = self.abs(c["folder"]) if isinstance(c.get("folder"), str) else None
            if folder is None or not folder.is_dir():
                self.refuse("missing file: %s folder %s is not a directory" % (cw, folder))
            else:
                source = True
                mp = c.get("map") if isinstance(c.get("map"), dict) else {}
                for page, target in sorted(mp.items()):
                    t = inside(folder, target)
                    if t is None or not t.is_file():
                        self.refuse("missing file: %s map %s -> %s is not a file in the folder"
                                    % (cw, page, target))
                mapped = {norm_page(k) for k in mp}
                for path in base_pages:
                    if norm_page(path) not in mapped and resolve(folder, path) is None:
                        self.warnings.append("%s serves page %s from the base (it is not in its folder)"
                                             % (cw, path))
                # The Referer routing that keeps its root-absolute JavaScript inside the choice needs
                # the page's path in the Referer; a path-stripping policy sends none.
                for path in base_pages:
                    f, _origin, _slashless = self.locate(c, path)
                    if f is not None and f.suffix.lower() in (".html", ".htm"):
                        for found in referrer_strippers(read_text(f)):
                            self.warnings.append(
                                "%s: page %s carries %s, so its root-absolute JavaScript requests (import "
                                "\"/x.js\", import(), workers) send no path in their Referer and load the "
                                "BASE's files, not this choice's" % (cw, path, found))
        # A dev-server project's page (a /src/main.tsx entry) served from static files: the browser
        # gets the .tsx source, not JavaScript, and runs nothing, and the frame looks like a blank
        # variant. A folder choice (another model's folder copy) is where this used to pass. A
        # folder choice with no folder was refused above; locate() needs one.
        if kind in KINDS and not url_served(c) and (kind != "folder" or (
                isinstance(c.get("folder"), str) and self.abs(c["folder"]).is_dir())):
            for path in base_pages:
                f, _origin, _slashless = self.locate(c, path)
                if f is None or f.suffix.lower() not in (".html", ".htm"):
                    continue
                for src in untranspiled_entries(read_text(f)):
                    self.refuse("%s: page %s (%s) loads the script entry %s, which this static server "
                                "hands back as source, never as JavaScript, so the frame runs nothing: a "
                                "dev-server project's choices are `url` choices, each on its own dev server"
                                % (cw, path, f, src))
        call = c.get("codex_call")
        if call is not None:
            if not isinstance(call, str) or not CALL_RE.match(call):
                self.refuse("%s: codex_call %r is not a call id" % (cw, call))
            elif not source:
                self.refuse("%s: codex_call %s names a choice with no page source (no folder, no fragment "
                            "file, no css): there is nothing of Codex's to show" % (cw, call))
            elif not os.path.isdir(os.path.join(calls, call)):
                self.warnings.append("%s: codex_call %s not found under %s (it may live on another machine)"
                                     % (cw, call, calls))

    def validate(self):
        """Load, then stop if the schema pass found a wrong shape or type; else freeze and check.
        True when nothing was refused."""
        if not self.load():
            return False
        if self.halt:
            return False            # every schema refusal is recorded; nothing below may traverse it
        self.check_portable()       # before the refusals below, so a machine that cannot serve it hears why
        self.freeze()
        self.check_files()          # with no base (a bad pin), the page checks are skipped
        if not self.problems:
            self.check_facts()
        return not self.problems

    def check_facts(self):
        """Report lost facts without blocking the comparison page."""
        base = self.m.get("base") or {}
        root = self.abs(self.m.get("project_root") or base.get("repo") or project_folder(self))
        config = root / "site-tools.json"
        try:
            required = load_required_strings(root) if config.exists() else {}
        except Exception as exc:
            self.fact_reports.append("NOT CHECKED %s: %s" % (config, one_line(str(exc))))
            return
        self.fact_reports.append("Static HTML text and name attributes only; CSS and JavaScript are not rendered.")
        kinds = {"text": "text", "form_names": "form name", "field_names": "field name"}
        for d in self.m["decisions"]:
            for p in d["pages"]:
                where = "decision %r page %s" % (d["id"], p["path"])
                facts = [(group, name, value) for path, groups in required.items()
                         if norm_page(path) == norm_page(p["path"])
                         for group, names in groups.items() for name, value in names.items()]
                if not facts:
                    self.fact_reports.append("%s declares nothing, checked nothing (%s)" % (where, config))
                    continue
                baseline = resolve(self.base, p["path"]) if self.base is not None else None
                if baseline is None or url_served(d["choices"][0]):
                    self.fact_reports.append("NOT CHECKED %s: Keep as is has no local HTML to compare" % where)
                    continue
                try:
                    before = PageFacts(read_text(baseline))
                except (OSError, ValueError) as exc:
                    self.fact_reports.append("NOT CHECKED %s: cannot read Keep as is (%s)" %
                                             (where, one_line(str(exc))))
                    continue
                base_missing = [(group, name, value) for group, name, value in facts
                                if not before.contains(group, value)]
                for group, name, value in base_missing:
                    self.fact_reports.append("BASE MISSING %s: %s %r (%r)" %
                                             (where, kinds[group], name, value))
                for c in d["choices"][1:]:
                    cw = "%s choice %r (%s)" % (where, c["c"], one_line(c["name"]))
                    if url_served(c):
                        self.fact_reports.append("NOT CHECKED %s: a URL choice has no local HTML" % cw)
                        continue
                    try:
                        status, body, ctype, _what = self.serve_choice(d["id"], c["c"], p["path"])
                        if status == REDIRECT_SLASH:
                            status, body, ctype, _what = self.serve_choice(d["id"], c["c"], p["path"] + "/")
                        if status != 200 or not ctype.startswith("text/html"):
                            raise ValueError("the design did not return HTML (status %s)" % status)
                        after = PageFacts(body.decode("utf-8", "replace"))
                    except (OSError, ValueError) as exc:
                        self.fact_reports.append("NOT CHECKED %s: %s" % (cw, one_line(str(exc))))
                        continue
                    missing = [(group, name, value) for group, name, value in facts
                               if not after.contains(group, value)]
                    for group, name, value in missing:
                        self.fact_reports.append("MISSING %s: %s %r (%r)" %
                                                 (cw, kinds[group], name, value))
                    if not missing:
                        if base_missing:
                            self.fact_reports.append("%s: design has all %d declared facts; Keep as is is missing %d" %
                                                     (cw, len(facts), len(base_missing)))
                        else:
                            self.fact_reports.append("OK %s: checked %d declared facts" % (cw, len(facts)))

    def check_portable(self):
        """A WARNING for each path a manifest that a commit will carry names outside the repo holding it.
        Measured once, at a device switch: two run manifests committed with another model's choice naming
        its folder under ~/.claude/run/ served on the machine that built them and were refused on the other
        one ("folder ... is not a directory"). The rule is about what a commit carries,
        so a relative path that climbs out of the repo counts as much as an absolute one; a manifest outside
        every repo, or one git ignores, is never committed and gets no warning."""
        top = inside_git_repo(str(self.path))
        if top is None:
            return
        rel = os.path.relpath(str(self.path), top).replace(os.sep, "/")
        if git(top, "check-ignore", "-q", "--", rel).returncode == 0:
            return
        named = []
        base = self.m.get("base")
        if isinstance(base, dict) and isinstance(base.get("snapshot_dir"), str):
            named.append(("base snapshot_dir", base["snapshot_dir"]))
        for d in self.m.get("decisions") or []:
            for c in d.get("choices") or []:
                for key in PORTABLE_KEYS:
                    if isinstance(c.get(key), str):
                        named.append(("decision %r choice %r %s" % (d.get("id"), c.get("c"), key), c[key]))
        top_n = os.path.normcase(os.path.realpath(top))
        for what, p in named:
            full = os.path.normcase(os.path.realpath(str(self.abs(p))))
            try:
                within = os.path.commonpath([full, top_n]) == top_n
            except ValueError:      # another drive
                within = False
            if not within:
                self.warnings.append(
                    "%s %s is outside the repo %s that holds this manifest: a commit does not carry it, so this "
                    "page will not serve on another machine (copy it into the repo beside the manifest and name "
                    "it by a relative path)" % (what, p, Path(top).as_posix()))

    def report(self):
        if self.base is not None:
            emit("base", "%s frozen=%s" % (self.base_label, self.base))
        for w in self.warnings:
            emit("WARNING", w)
        for p in self.problems:
            emit("REFUSED", p)
        for line in self.fact_reports:
            emit("FACTS", line)

    # -- the served pages ---------------------------------------------------- #

    def decision(self, did):
        for d in self.m["decisions"]:
            if d.get("id") == did:
                return d
        return None

    def choice(self, did, cid):
        d = self.decision(did)
        return next((x for x in (d or {}).get("choices", []) if x.get("c") == cid), None)

    def locate(self, c, url_path):
        """(file, origin, slashless) for a base-served choice's url_path: a folder choice's map,
        then its folder, then the frozen base. `slashless`: the path names a directory without its
        trailing slash (answered with a redirect, never the index served in place)."""
        f, origin, slashless = None, "base", False
        if c.get("kind") == "folder":
            folder = self.abs(c["folder"])
            mp = {norm_page(k): v for k, v in (c.get("map") or {}).items()}
            if norm_page(url_path) in mp:
                f = inside(folder, mp[norm_page(url_path)])
                f = f if (f is not None and f.is_file()) else None
                # A map entry naming the directory's own index ({"/docs": "docs/index.html"}) is that
                # directory's page: served at /docs its relative references resolve one level up,
                # so it gets the redirect resolve_ex() gives the unmapped directory.
                rel = urllib.parse.unquote(url_path).strip("/")
                if (f is not None and rel and not url_path.endswith("/")
                        and f.name.lower() in ("index.html", "index.htm") and f.parent == inside(folder, rel)):
                    slashless = True
            if f is None:
                f, slashless = resolve_ex(folder, url_path)
            if f is not None:
                origin = "folder"
        if f is None and self.base is not None:
            f, slashless = resolve_ex(self.base, url_path)
        return f, origin, slashless

    def frame_url(self, d, c, p):
        """The URL the comparison page's frame loads for choice c on page p: a url choice's own
        server with the page path appended, else /v/<decision>/<choice><path>, a directory path in
        its trailing-slash form so the user never sees the redirect."""
        q = ("?" + p["q"]) if p.get("q") else ""
        if url_served(c):
            return "http://%s%s%s" % (urllib.parse.urlsplit(c["url"]).netloc, p["path"], q)
        path = p["path"]
        _f, _origin, dir_page = self.locate(c, path)
        if dir_page:
            path += "/"
        return "/v/%s/%s%s%s" % (d["id"], c["c"], path, q)

    def urls(self):
        out = []
        for d in self.m["decisions"]:
            for c in d["choices"]:
                for p in d["pages"]:
                    out.append((d, c, p, self.frame_url(d, c, p)))
        return out

    def serve_choice(self, did, cid, url_path):
        """(status, body bytes, content type, what) for /v/<did>/<cid><url_path>. A 301 carries
        its target path (no query) in `what`."""
        c = self.choice(did, cid)
        if c is None:
            return 404, b"no such decision or choice", "text/plain; charset=utf-8", ""
        if url_served(c):
            return (404, ("this choice is served by %s itself; its frame points there, nothing is proxied"
                          % c["url"]).encode("utf-8"), "text/plain; charset=utf-8", "")
        kind = c["kind"]
        prefix = "/v/%s/%s/" % (did, cid)
        f, origin, slashless = self.locate(c, url_path)
        if slashless:
            # /v/d/1/docs -> /v/d/1/docs/: served in place, docs/index.html's relative theme.css
            # would resolve to /v/d/1/theme.css.
            return REDIRECT_SLASH, b"", "text/plain; charset=utf-8", prefix + url_path.lstrip("/") + "/"
        if f is None:
            return 404, b"not found", "text/plain; charset=utf-8", ""
        if f.suffix.lower() not in (".html", ".htm"):
            body = f.read_bytes()
            ctype = mimetypes.guess_type(f.name)[0] or "application/octet-stream"
            if kind == "folder" and ctype == "text/css":
                body = to_bytes(rewrite_css(body.decode("utf-8", "surrogateescape"), prefix))
            elif kind == "folder" and ctype in JS_TYPES:
                # Its imports requested inside the choice, at the same URL a relative import of the
                # same module reaches (rewrite_js): one module, one instance.
                body = to_bytes(rewrite_js(body.decode("utf-8", "surrogateescape"), prefix))
            return 200, body, _ctype(ctype), "%s asset" % origin
        text = read_text(f)
        if kind == "fragment":
            rid, rtext = c.get("replace_id"), c.get("replace_text")
            s, e, n = fragment_span(text, rid, rtext)
            if n != 1:
                return (409, ("this choice's fragment matches %d times on %s; it applies only where it "
                              "matches exactly once" % (n, url_path)).encode("utf-8"),
                        "text/plain; charset=utf-8", "")
            # The bytes outside the span are the page's; the fragment goes in in the page's own line endings.
            text = text[:s] + in_page_endings(read_text(self.abs(c["fragment_file"])), text) + text[e:]
        if kind == "folder":
            text = rewrite_html(text, prefix)
        css = None
        if kind == "css":
            css = c.get("css") or ""
            if c.get("css_file"):
                css = (css + "\n" if css else "") + read_text(self.abs(c["css_file"]))
        js = c.get("js") or ""
        if c.get("js_file"):
            js = (js + "\n" if js else "") + read_text(self.abs(c["js_file"]))
        return 200, to_bytes(inject(text, css, js or None)), "text/html; charset=utf-8", "%s/%s" % (kind, origin)

    def page(self):
        return build_page(self.m, self.frame_url, manifest_store(self)).encode("utf-8")

    def review_page(self):
        return build_review_page(self.m).encode("utf-8")

    def own_page(self, did, cid, p):
        """The own-tab page (build_own_page) for /own/<did>/<cid>?p=<p>, or None when the manifest has
        no such decision, choice or page index (the path is then served from the base like any other)."""
        d, c = self.decision(did), self.choice(did, cid)
        if d is None or c is None or not re.match(r"^\d{1,4}$", p) or int(p) >= len(d["pages"]):
            return None
        page = d["pages"][int(p)]
        return build_own_page(self.m, d, c, page, self.frame_url(d, c, page)).encode("utf-8")


def _ctype(t):
    if t.startswith("text/") or t in ("application/javascript", "application/json", "image/svg+xml"):
        return t + "; charset=utf-8"
    return t


# --------------------------------------------------------------------------- the comparison page

# The user's pick, 2026-11-05: Codex's Compare tab, in a sci-fi mood, with the information first. One
# dark look of its own, whatever the system's colour scheme, and no client's colours or words: it sits
# beside any project's pages and wears none of them. Everything is here: no image, no font file, no
# script from anywhere else (the fonts are the ones Windows ships; any other system falls back).
# Every text pair is WCAG AA or better on the solid colour it sits on (tests/test-compare-choices.py
# computes them). Effects stay off the words: the glow and the dot grid paint only behind a frame, the
# neon line above the heading, the ring in the header's empty corner, the brackets at corners no word
# reaches. What moves is the glint on that line, the ring and one small dot, and prefers-reduced-motion
# stops them. No word ever fades in: a page nothing is ticking (a hidden pane, a tab in the background)
# holds a CSS animation at its first frame, so a fade from opacity 0 would leave the words dim until
# something else made the page paint. That is what Codex's mock did (.panel{animation:appear}). No colour
# transitions either: paint() presses the first choice just after load, so one would hold that same page
# showing nothing pressed.
# THEME_CSS is the one copy of the palette: the comparison page and a choice's own tab both start with it.
THEME_CSS = """
  :root { color-scheme:dark;
          --bg:#101212; --panel:#171A1A; --strip:#171C19; --sel:#222B1C; --seg-on:#343D31; --bar:#20271C; --stage:#0B0E0D;
          --ink:#EFF1E9; --muted:#B3BCB8; --lbl:#9AA6A1; --accent:#D5F977; --on-accent:#182014; --violet:#C3B1F2;
          --warn:#EAC48C; --edge:#6E7A74; --line:#303535;
          --display:"Bahnschrift", "DIN Alternate", "Arial Narrow", sans-serif;
          --body:"Corbel", "Segoe UI", system-ui, -apple-system, Roboto, "Helvetica Neue", Arial, sans-serif; }
  * { box-sizing:border-box; margin:0; padding:0; }
  button:focus-visible, a:focus-visible { outline:2px solid var(--accent); outline-offset:3px; }"""
PAGE_CSS = THEME_CSS + """
  html { scrollbar-gutter:stable; scroll-padding-bottom:calc(var(--bar-h, 96px) + 16px); scrollbar-color:#3A4340 var(--bg); }
  body { display:flex; flex-direction:column; min-height:100vh; background:var(--bg); color:var(--ink);
         font:16px/1.5 var(--body); font-variant-numeric:lining-nums; -webkit-font-smoothing:antialiased; }
  body::before { content:""; flex:none; height:2px; box-shadow:0 0 12px rgba(123,92,240,.6); background-repeat:no-repeat;
                 background-image:linear-gradient(90deg, transparent, #FFFFFF 50%, transparent), linear-gradient(90deg, var(--accent), #7B5CF0 45%, transparent 85%);
                 background-size:160px 100%, 100% 100%; background-position:-160px 0, 0 0; animation:cc-glint 8s linear infinite; }
  @keyframes cc-glint { to { background-position:100vw 0, 0 0; } }
  h1, h2 { font-family:var(--display); font-weight:600; }
  /* A frame takes its scheme from the element that embeds it, so without this the page's dark look
     turns a project's light page dark inside the comparison: not the page being judged. */
  iframe { color-scheme:light dark; }
  svg { width:16px; height:16px; flex:none; fill:none; stroke:currentColor; stroke-width:1.6; stroke-linecap:round; stroke-linejoin:round; }
  .vh { position:absolute; width:1px; height:1px; overflow:hidden; clip-path:inset(50%); white-space:pre; }

  header.top { width:100%; max-width:1450px; margin:0 auto; padding:30px 38px 0; display:flex; gap:12px 32px;
               justify-content:space-between; align-items:flex-start; }
  h1 { font-size:30px; line-height:1.2; letter-spacing:-.4px; }
  .lede { color:var(--muted); margin-top:8px; max-width:80ch; }
  .note { color:var(--muted); margin-top:4px; max-width:80ch; font-size:14px; }
  header.top > div:first-child { flex:1 1 auto; min-width:0; }
  .count { flex:none; padding-top:12px; color:var(--muted); font-size:14px; white-space:nowrap; }
  .count:empty { display:none; }
  /* Two rings turning about a spark, in the corner of the header that holds no word. */
  .core { flex:none; position:relative; width:104px; height:104px; margin:-4px 0; border-radius:50%;
          background:radial-gradient(circle, #D5F977 0 2px, rgba(123,92,240,.8) 3px, rgba(123,92,240,.2) 34%, transparent 64%); }
  .core::before, .core::after { content:""; position:absolute; border-radius:50%; }
  .core::before { inset:0; animation:cc-turn 22s linear infinite;
                  background:conic-gradient(from 20deg, transparent 0 6%, var(--accent) 6% 9%, transparent 9% 30%, #7B5CF0 30% 62%, transparent 62% 70%, #C3B1F2 70% 73%, transparent 73%);
                  -webkit-mask:radial-gradient(circle closest-side, transparent 0 92%, #000 93% 100%);
                  mask:radial-gradient(circle closest-side, transparent 0 92%, #000 93% 100%); }
  .core::after { inset:20px; animation:cc-turn 13s linear infinite reverse;
                 background:conic-gradient(from 200deg, #7B5CF0 0 22%, transparent 22% 40%, var(--accent) 40% 45%, transparent 45% 70%, #C3B1F2 70% 86%, transparent 86%);
                 -webkit-mask:radial-gradient(circle closest-side, transparent 0 87%, #000 88% 100%);
                 mask:radial-gradient(circle closest-side, transparent 0 87%, #000 88% 100%); }
  @keyframes cc-turn { to { transform:rotate(360deg); } }

  nav.jump { width:100%; max-width:1450px; margin:20px auto 0; padding:0 38px; display:flex; flex-wrap:wrap; gap:6px; }
  nav.jump:empty { display:none; }
  nav.jump a { display:flex; align-items:center; gap:10px; min-height:42px; padding:8px 14px; font-size:14px; color:var(--muted);
               text-decoration:none; border:1px solid transparent; border-radius:3px; }
  nav.jump a:hover { border-color:var(--edge); color:var(--ink); }
  nav.jump .jn { font:12px/1 var(--display); color:var(--lbl); }
  nav.jump a.done { background:var(--sel); border-color:#3B482E; color:var(--accent); }
  nav.jump a.done .jn { color:var(--accent); }

  #decisions { flex:1 0 auto; width:100%; max-width:1450px; margin:20px auto 0; padding:0 38px 10px; }
  section.dec { scroll-margin-top:8px; padding-bottom:30px; }
  .dec-head { display:grid; grid-template-columns:auto minmax(0,1fr); gap:16px; padding:24px 0 1px; border-top:1px solid var(--line); }
  .n { display:grid; place-items:center; width:36px; height:36px; font:17px/1 var(--display); color:var(--accent); background:#242B21;
       clip-path:polygon(0 0, 100% 0, 100% calc(100% - 9px), calc(100% - 9px) 100%, 0 100%); }
  h2 { font-size:25px; line-height:1.3; letter-spacing:-.3px; }
  .why { color:var(--muted); margin-top:6px; font-size:15px; max-width:80ch; }
  .why b { color:var(--ink); font-weight:600; }

  .layout { display:grid; grid-template-columns:minmax(0,1fr); gap:19px; align-items:start; }
  .rail { display:contents; }
  .controls { display:grid; grid-template-columns:minmax(0,1fr); gap:20px; align-items:start; }
  .views { flex:1 0 100%; padding-top:4px; }
  .row { display:flex; flex-wrap:wrap; gap:6px; align-items:center; }
  .row + .row { margin-top:16px; }
  .lbl { flex:0 0 100%; margin-bottom:4px; font:600 12px/1.4 var(--display); letter-spacing:.14em; text-transform:uppercase; color:var(--lbl); }

  button { font:inherit; cursor:pointer; color:var(--ink); background:var(--panel); border:1px solid var(--edge); border-radius:3px; }
  button:hover { border-color:var(--accent); }
  .choices { gap:8px; }
  .choice { display:grid; grid-template-columns:auto minmax(0,1fr) 14px; gap:10px; align-items:center; position:relative; width:100%;
            min-height:62px; padding:11px 12px; text-align:left; border-radius:4px; }
  .choice[aria-pressed="true"] { background:var(--sel); border-color:var(--accent); box-shadow:0 0 12px rgba(213,249,119,.22); }
  .cnum { display:grid; place-items:center; min-width:26px; height:26px; padding:0 5px; white-space:nowrap; font:13px/1 var(--display); color:var(--muted);
          border:1px solid var(--edge); border-radius:3px; }
  .choice[aria-pressed="true"] .cnum { background:var(--accent); border-color:var(--accent); color:var(--on-accent); }
  .cbody { display:flex; flex-wrap:wrap; gap:4px 6px; align-items:center; min-width:0; }
  .cname { flex:0 0 100%; font-size:15px; font-weight:700; line-height:1.3; overflow-wrap:anywhere; }
  .radio { width:13px; height:13px; border:1px solid var(--edge); border-radius:50%; }
  .choice[aria-pressed="true"] .radio { border:4px solid var(--accent); }
  .tag { display:inline-block; margin-left:6px; padding:0 6px; font:600 11px/1.6 var(--display); letter-spacing:.05em; text-transform:uppercase;
         color:var(--muted); border:1px solid currentColor; border-radius:3px; }
  .cbody .tag { margin-left:0; }
  .tag.codex { color:var(--violet); }
  .tag.recommended { color:var(--accent); }
  .mine { display:none; padding:0 6px; font:600 11px/1.6 var(--display); letter-spacing:.05em; text-transform:uppercase;
          color:var(--on-accent); background:var(--accent); border:1px solid var(--accent); border-radius:3px; }
  .choice.is-picked .mine { display:inline-block; }

  .desc { color:var(--muted); font-size:15px; line-height:1.55; }
  .desc b { color:var(--ink); font-weight:600; }
  .pick { display:grid; gap:10px; margin-top:14px; }
  .primary, #copy { display:inline-flex; align-items:center; justify-content:center; gap:9px; min-height:44px; padding:10px 16px; font-size:15px;
                    font-weight:700; color:var(--on-accent); background:var(--accent); border-color:var(--accent); }
  .primary, #copy { box-shadow:0 0 10px rgba(213,249,119,.22); }
  .primary:hover, #copy:hover { background:#E4FFA5; border-color:#E4FFA5; }
  .picked { color:var(--muted); font-size:14px; line-height:1.4; text-align:center; }
  /* The status beside This one: two lines whatever it says (the undo words take the second), so a click that changes
     it moves nothing. Only there: #copied, Copy picks' whole list and comments, grows to show all of it. */
  .pick .picked { line-height:1.4; height:2.8em; overflow:hidden; }
  .picked.on { color:var(--accent); font-weight:600; }
  .segment { min-height:36px; padding:7px 12px; font-size:14px; color:var(--muted); }
  .segment[aria-pressed="true"] { color:var(--ink); background:var(--seg-on); border-color:var(--accent); }
  .say { display:grid; gap:4px; margin-top:14px; }
  .say-head { display:flex; flex-wrap:wrap; justify-content:space-between; align-items:baseline; gap:2px 10px; font-size:14px; color:var(--muted); }
  .say-head label { font-weight:600; color:var(--ink); }
  .say-state { font-size:13px; color:var(--accent); }
  .say-state.bad { font-weight:600; color:var(--warn); }
  .say textarea { display:block; width:100%; min-height:64px; padding:8px 10px; resize:vertical; font:14px/1.4 var(--body); color:var(--ink);
                  background:var(--panel); border:1px solid var(--edge); border-radius:3px; }
  .say textarea::placeholder { color:var(--lbl); opacity:1; }
  .say textarea:hover { border-color:var(--accent); }
  .say textarea:focus-visible { outline:2px solid var(--accent); outline-offset:3px; }
  /* An option with a comment: a dot in its corner, which takes no room, so nothing moves when one appears. */
  .choice.has-say::after { content:""; position:absolute; top:4px; right:4px; width:7px; height:7px; border-radius:50%; background:var(--violet); }
  a.open { display:inline-flex; align-items:center; gap:7px; min-height:36px; margin-top:12px; font-size:14px; color:var(--muted);
           text-decoration:underline; text-decoration-color:var(--edge); text-underline-offset:3px; }
  a.open:hover { color:var(--accent); text-decoration-color:var(--accent); }

  .preview { position:relative; min-width:0; background:var(--stage); border:1px solid var(--line); border-radius:5px; }
  .preview::before, .preview::after { content:""; position:absolute; width:14px; height:14px; border:0 solid var(--accent); pointer-events:none; }
  .preview::before { top:-1px; left:-1px; border-width:2px 0 0 2px; }
  .preview::after { right:-1px; bottom:-1px; border-width:0 2px 2px 0; }
  .strip { display:flex; flex-wrap:wrap; justify-content:space-between; align-items:center; gap:4px 16px; padding:10px 18px; font-size:14px;
           color:var(--muted); background:var(--strip); border-bottom:1px solid var(--line); border-radius:5px 5px 0 0; }
  .strip strong { display:inline-flex; align-items:center; gap:9px; color:var(--ink); font-weight:600; }
  .dot { flex:none; width:6px; height:6px; border-radius:50%; background:var(--accent); animation:cc-pulse 2.4s ease-in-out infinite; }
  @keyframes cc-pulse { 50% { box-shadow:0 0 0 5px rgba(213,249,119,.2); } }
  .backdrop { display:flex; justify-content:center; align-items:flex-start; padding:24px 18px; overflow:hidden; background-color:var(--stage);
              background-image:radial-gradient(60% 55% at 50% 40%, rgba(123,92,240,.26), transparent 72%),
                               radial-gradient(rgba(150,170,140,.42) .7px, transparent .8px);
              background-size:auto, 16px 16px; }
  .shell { flex:none; padding:6px; background:#161C15; border:1px solid #57624F; border-radius:17px; box-shadow:0 0 28px rgba(123,92,240,.24); }
  .shell:focus-within { border-color:var(--accent); box-shadow:0 0 0 1px var(--accent), 0 0 28px rgba(123,92,240,.24); }
  .dec.wide .shell { border-radius:5px; }
  .stage { position:relative; overflow:hidden; background:var(--bg); border-radius:11px; }
  .dec.wide .stage { border-radius:2px; }
  .stage iframe { position:absolute; top:0; left:0; border:0; background:#fff; visibility:hidden; transform-origin:0 0; }
  .stage iframe.on { visibility:inherit; }
  .caption { padding:9px 18px; font-size:13px; text-align:center; color:var(--muted); background:var(--strip); border-top:1px solid var(--line);
             border-radius:0 0 5px 5px; }

  footer.bar { position:sticky; bottom:12px; z-index:5; align-self:center; width:calc(100% - 76px); max-width:1374px; margin:6px 0 12px;
               display:flex; flex-wrap:wrap; align-items:center; gap:8px 24px; padding:12px 16px; background:var(--bar);
               border:1px solid #586448; border-radius:4px; }
  .bar-head { order:1; flex:none; display:flex; flex-direction:column; }
  .bar-head b { font-weight:700; }
  .bar-head .cc-count { color:var(--muted); font-size:14px; }
  #picks { order:2; flex:1 1 300px; min-width:0; display:flex; flex-wrap:wrap; gap:4px 26px; font-size:14px; color:var(--muted); }
  .pick-item b { font-weight:600; }
  .pick-item.on b { color:var(--accent); }
  .pick-item small { display:block; font-size:13px; color:var(--ink); }
  #copied, #saved { font-size:14px; }
  #copied:empty, #saved:empty { display:none; }
  #copy { order:4; }
  #copied { order:5; flex:1 0 100%; color:var(--accent); font-weight:600; text-align:left; user-select:all; overflow-wrap:anywhere; }
  #saved { order:3; flex:0 1 340px; color:var(--muted); text-align:right; }
  #saved.bad { color:var(--warn); font-weight:600; }

  /* THE PAGE FITS THE WINDOW. A window is wider than a site's 1440 x 900 fold, so the spare room is at the side:
     the picker goes in a rail there and the preview keeps the whole height. Nothing here is taller than the
     window, so the page itself never scrolls. --fits is how the script knows this rule applies, so the width
     is written once (DESK). Nothing a click changes may move a control: the rail's list and This one sit
     above the words that vary, a long name cannot widen the strip, and "Your pick" takes no room. */
  @media (min-width:981px) {
    :root { --fits:1; --rail:clamp(256px, 20vw, 340px); }
    html { height:100%; overflow:hidden; scrollbar-gutter:auto; }
    body { display:grid; height:100vh; height:100dvh; min-height:0; overflow:hidden;
           grid-template-columns:var(--rail) minmax(0,1fr); grid-template-rows:auto auto auto minmax(0,1fr) auto; }
    body::before { grid-area:1 / 1 / 2 / -1; }
    header.top { grid-area:2 / 1 / 3 / -1; max-width:none; margin:0; padding:7px 12px 7px 10px; gap:14px; align-items:center; }
    header.top > div:first-child { display:grid; grid-template-columns:calc(var(--rail) - 10px) minmax(0,1fr); column-gap:10px; align-items:center; }
    h1 { font-size:18px; line-height:1.2; letter-spacing:-.2px; overflow-wrap:anywhere; }
    .words { font-size:13px; line-height:1.4; }
    .lede, .note { display:inline; margin:0; max-width:none; font-size:inherit; }
    .count { display:none; }
    .core { width:34px; height:34px; margin:0; }
    .core::after { inset:7px; }
    nav.jump { grid-area:3 / 1 / 4 / -1; max-width:none; margin:0; padding:0 10px 7px; gap:4px; }
    nav.jump a { min-height:32px; padding:4px 10px; font-size:13px; gap:8px; }
    nav.jump a[aria-current="true"] { border-color:var(--accent); color:var(--ink); }
    #decisions { grid-area:4 / 1 / 6 / -1; position:relative; flex:none; max-width:none; min-height:0; margin:0; padding:0; }
    section.dec { position:absolute; inset:0; padding:0 10px 10px; visibility:hidden; }
    section.dec.current { visibility:visible; }
    .layout { grid-template-columns:calc(var(--rail) - 10px) minmax(0,1fr); gap:10px; align-items:stretch; height:100%; }

    .rail { display:block; min-height:0; margin-bottom:calc(var(--bar-h, 96px) + 8px); padding-right:6px; overflow-y:auto; overscroll-behavior:contain;
            scrollbar-width:thin; scrollbar-gutter:stable; }
    .dec-head { gap:4px 8px; align-items:center; padding:2px 0 9px; border-top:0; }
    .dec-head > div { display:contents; }
    .n { width:26px; height:26px; font-size:13px; clip-path:polygon(0 0, 100% 0, 100% calc(100% - 7px), calc(100% - 7px) 100%, 0 100%); }
    h2 { font-size:17px; line-height:1.25; letter-spacing:-.2px; }
    .why { grid-column:1 / -1; margin:0; font-size:13px; line-height:1.4; max-width:none; }
    .controls { gap:9px; }
    .choices { gap:5px; }
    .lbl { margin-bottom:0; }
    .choice { gap:8px; min-height:42px; padding:6px 8px; }
    .cname { flex:0 1 auto; font-size:14px; }
    .cnum { min-width:24px; height:24px; font-size:12px; }
    .tag { font-size:10px; }
    /* "Your pick" on the list would add a line and push This one down under the user's cursor: the radio turns to a tick
       and the words stay for a screen reader, with "You picked Choice n." under the button. */
    .mine { position:absolute; width:1px; height:1px; padding:0; border:0; overflow:hidden; clip-path:inset(50%); white-space:nowrap; }
    .choice.is-picked .radio, .choice.is-picked[aria-pressed="true"] .radio { width:8px; height:13px; margin-left:3px; border:solid var(--accent); border-width:0 2px 2px 0; border-radius:0; transform:rotate(40deg) translate(-1px, -1px); }
    .summary { display:flex; flex-direction:column; gap:9px; }
    .pick { order:-1; gap:3px; margin:0; }
    .say { order:-1; gap:3px; margin:0; }
    .say-head { font-size:13px; }
    .say textarea { min-height:50px; padding:5px 7px; font-size:13px; line-height:1.35; }
    .primary { min-height:40px; padding:7px 14px; }
    .picked { font-size:13px; }
    .desc { font-size:13px; line-height:1.45; }

    .preview { display:flex; flex-direction:column; height:100%; min-height:0; }
    .strip { flex:none; justify-content:flex-start; gap:4px 12px; padding:5px 10px; font-size:13px; }
    .named { flex:1 1 150px; min-width:0; }
    .named strong { display:flex; }
    .named strong > span { min-width:0; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }
    .size { order:2; white-space:nowrap; }
    .views { display:contents; }
    .views .row { flex-wrap:wrap; gap:4px; margin:0; }
    .views .row { order:1; }
    .views .row.pages { order:4; }
    .views .lbl { flex:none; margin:0 2px 0 0; font-size:11px; }
    .segment { min-height:28px; padding:2px 9px; font-size:13px; }
    a.open { order:3; min-height:28px; margin:0; font-size:13px; white-space:nowrap; }
    .backdrop { flex:1 1 0; min-height:0; padding:6px; }
    .shell { padding:2px; border-radius:7px; }
    .dec.wide .shell { border-radius:4px; }
    .stage { border-radius:5px; }
    .caption { display:none; }

    footer.bar { grid-area:5 / 1 / 6 / 2; position:relative; bottom:auto; align-self:end; width:auto; max-width:none; margin:0 0 10px 10px; padding:7px 10px; gap:5px 10px; }
    .bar-head { flex:1 1 0; font-size:14px; }
    .bar-head .cc-count { font-size:13px; }
    #copy { order:2; min-height:34px; padding:4px 10px; font-size:13px; }
    #picks { order:3; flex:1 0 100%; gap:1px 12px; font-size:13px; }
    .pick-item small { display:inline; margin-left:4px; }
    #saved { order:4; flex:1 0 100%; font-size:13px; text-align:left; }
    #copied { order:5; font-size:13px; }
  }
  @media (max-width:980px) {
    header.top, nav.jump, #decisions { padding-left:22px; padding-right:22px; }
    footer.bar { width:calc(100% - 44px); }
    .core { display:none; }
    .controls { grid-template-columns:minmax(0,1fr) minmax(0,1fr); gap:20px; }
  }
  @media (max-width:680px) {
    header.top, nav.jump, #decisions { padding-left:16px; padding-right:16px; }
    header.top { padding-top:20px; }
    h1 { font-size:26px; }
    .count { display:none; }
    nav.jump { margin-top:14px; }
    nav.jump a { justify-content:center; min-width:44px; min-height:44px; padding:8px 10px; }
    nav.jump .jn { font-size:14px; }
    nav.jump .jt { position:absolute; width:1px; height:1px; overflow:hidden; clip-path:inset(50%); white-space:nowrap; }
    #decisions { margin-top:14px; padding-bottom:0; }
    section.dec { padding-bottom:22px; }
    .dec-head { gap:12px; padding:20px 0 1px; }
    .n { width:30px; height:30px; font-size:14px; }
    h2 { font-size:22px; }
    .controls { grid-template-columns:minmax(0,1fr); gap:16px; }
    .segment { min-height:44px; }
    a.open { min-height:44px; margin-top:6px; }
    .strip { padding:8px 12px; }
    .backdrop { padding:12px 8px; }
    .shell { padding:3px; border-radius:13px; }
    .caption { padding:8px 12px; }
    footer.bar { bottom:0; width:100%; margin:0; padding:8px 16px; gap:4px 12px; border-width:1px 0 0; border-radius:0; }
    .bar-head { flex:1 1 0; flex-direction:row; align-items:baseline; gap:8px; }
    #copy { order:2; padding:8px 12px; font-size:14px; }
    #picks { order:3; flex:1 0 100%; gap:0 14px; font-size:13px; }
    .pick-item small { display:none; }
    #copied { order:4; font-size:13px; }
    #saved { order:5; flex:1 0 100%; font-size:13px; text-align:left; }
  }
  @media (prefers-reduced-motion: reduce) {
    *, *::before, *::after { animation:none !important; }
  }
"""

PAGE_JS = r"""
(function () {
  var M = JSON.parse(document.getElementById("cc-data").textContent);
  var D = M.decisions, KEY = "compare-choices:" + M.store, NAMES = KEY + ":names", SAID = KEY + ":comments";
  var picks = {}, names = {}, said = {};
  try { said = JSON.parse(localStorage.getItem(SAID) || "{}") || {}; } catch (e) { said = {}; }
  try { picks = JSON.parse(localStorage.getItem(KEY) || "{}") || {}; } catch (e) { picks = {}; }
  try { names = JSON.parse(localStorage.getItem(NAMES) || "{}") || {}; } catch (e) { names = {}; }
  function chosen(d) { return d.choices.filter(function (c) { return c.c === picks[d.id]; })[0]; }
  function dropRenamed() {      /* a pick saved by an older build of this manifest: its choice was renamed */
    D.forEach(function (d) {
      var ch = chosen(d);
      if (ch && names[d.id] && names[d.id] !== ch.name) delete picks[d.id];
    });
  }
  dropRenamed();
  /* Only this manifest's decisions and choices: POST /picks refuses a whole body over one key it does not know. */
  function tidy() {
    var kept = {};
    D.forEach(function (d) { var ch = chosen(d); if (ch) kept[d.id] = ch.c; });
    picks = kept;
  }
  tidy();
  /* Set while this tab holds picks (or comments) it could not store: reread() then keeps its own. */
  var picksUnkept = false, saidUnkept = false;
  function save() {
    tidy();
    var n = {};                 /* this tab's own names follow its picks even when storage refuses them */
    D.forEach(function (d) { var ch = chosen(d); if (ch) n[d.id] = ch.name; });
    names = n;
    try {
      localStorage.setItem(KEY, JSON.stringify(picks));
      localStorage.setItem(NAMES, JSON.stringify(n));
      picksUnkept = false;
    } catch (e) { picksUnkept = true; }
  }
  var UNSAVED = "This didn't reach Claude. Press Copy picks and paste them to Claude.";
  var undid = false;
  function reached(ok) {
    var s = document.getElementById("saved");
    s.textContent = ok ? (undid ? "Undone and saved for Claude." : "Picked and saved for Claude.") : UNSAVED;
    s.className = ok ? "" : "bad";
  }
  /* All the picks, one request at a time: quick clicks cannot land out of order, and the last says how it went. */
  var sending = false, again = false, heard = false, waiting = false, touched = {};
  function send() {
    /* A POST replaces every pick, so none goes before the first GET has said what the server holds. */
    if (!heard) { waiting = true; return; }
    if (sending) { again = true; return; }
    sending = true;
    tidy();
    fetch("/picks", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(picks) })
      .then(function (r) { return r.ok; }, function () { return false; })
      .then(function (ok) {
        sending = false;
        if (again) { again = false; send(); } else { reached(ok); }
      });
  }
  /* The user's comments, {decision id: {choice id: {text, name}}}: a comment belongs to its option under that name, as a pick does. */
  function saidOn(d, c) { var e = said[d.id] && said[d.id][c.c]; return e && e.name === c.name && typeof e.text === "string" ? e.text : ""; }
  function keepSaid() { try { localStorage.setItem(SAID, JSON.stringify(said)); saidUnkept = false; } catch (e) { saidUnkept = true; } }
  function saidBody() {
    var out = {};
    D.forEach(function (d) {
      d.choices.forEach(function (c) { var t = saidOn(d, c); if (t.trim()) (out[d.id] = out[d.id] || {})[c.c] = t; });
    });
    return out;
  }
  /* As send() does for picks: one at a time, so the last to land is the newest, and none before the first GET. */
  var saying = false, sayAgain = false, sayWaiting = false, sayPending = false, sayTouched = {}, sayStates = [];
  function sendSaid() {
    if (!heard) { sayWaiting = true; return; }
    if (saying) { sayAgain = true; return; }
    saying = true; sayPending = false;
    /* keepalive, so a tab closed straight after typing still sends it */
    fetch("/comments", { method: "POST", keepalive: true, headers: { "Content-Type": "application/json" }, body: JSON.stringify(saidBody()) })
      .then(function (r) { return r.ok; }, function () { return false; })
      .then(function (ok) {
        saying = false;
        if (sayAgain) { sayAgain = false; sendSaid(); return; }
        sayStates.forEach(function (s) {
          s.textContent = ok ? "Saved for Claude." : UNSAVED;
          s.className = ok ? "say-state" : "say-state bad";
        });
      });
  }
  window.addEventListener("pagehide", function () { if (sayPending) sendSaid(); });
  function el(tag, attrs, text) {
    var e = document.createElement(tag);
    for (var k in attrs) e.setAttribute(k, attrs[k]);
    if (text) e.textContent = text;
    return e;
  }
  /* the server computes each frame URL: a directory page in its slash form, a url choice on its own server */
  function src(ch, i) { return ch.src[i]; }
  /* "Open this in its own tab" opens this server's own page framing the choice with the same sandbox,
     never the choice's page itself (in a tab of its own no sandbox applies, and a url choice's page
     carries no guard) */
  function own(ch, i) { return ch.own[i]; }
  function tags(parent, ch) {
    if (ch.codex) parent.appendChild(el("span", { "class": "tag codex" }, "Codex"));
    if (ch.recommended) parent.appendChild(el("span", { "class": "tag recommended" }, "Recommended"));
  }
  function icon(parent, shape) {
    parent.insertAdjacentHTML("beforeend", '<svg viewBox="0 0 24 24" aria-hidden="true">' + shape + "</svg>");
  }
  function two(n) { return (n < 10 ? "0" : "") + n; }
  var jump = document.getElementById("jump"), jumps = {};
  function renderBar() {
    var box = document.getElementById("picks"), done = 0;
    box.innerHTML = "";
    D.forEach(function (d) {
      var ch = chosen(d), item = el("span", { "class": picks[d.id] ? "pick-item on" : "pick-item" });
      item.appendChild(el("b", {}, d.n + ": " + (picks[d.id] ? "Choice " + picks[d.id] : "\u2013")));
      if (ch) item.appendChild(el("small", {}, ch.name));
      box.appendChild(item);
      if (picks[d.id]) done++;
      if (jumps[d.id]) jumps[d.id].classList.toggle("done", !!picks[d.id]);
    });
    document.querySelectorAll(".cc-count").forEach(function (c) { c.textContent = done + " of " + D.length + " picked"; });
  }
  var fits = [], paints = [], moves = {}, sections = {}, current = D[0].id;
  /* The stylesheet says when the page fits the window, so the width is written in one place. */
  function fitted() { return getComputedStyle(document.documentElement).getPropertyValue("--fits").trim() === "1"; }
  function show(id) {
    current = id;
    D.forEach(function (d) {
      sections[d.id].classList.toggle("current", d.id === id);
      if (jumps[d.id]) jumps[d.id].setAttribute("aria-current", String(d.id === id));
    });
  }

  D.forEach(function (d) {
    /* A desktop window opens on the first desktop width: that is the view the user came for. */
    var wideFirst = d.widths.map(function (w) { return w.w > 600; }).indexOf(true);
    var st = { c: d.choices[0].c, p: 0, w: fitted() && wideFirst > 0 ? wideFirst : 0, y: null };
    var sec = el("section", { "class": "dec", id: "d-" + d.id });
    sections[d.id] = sec;
    var head = el("div", { "class": "dec-head" });
    head.appendChild(el("span", { "class": "n" }, two(d.n)));
    var words = el("div", {});
    words.appendChild(el("h2", {}, d.title));
    var why = el("p", { "class": "why" });
    why.appendChild(el("b", {}, "Why it matters. ")); why.appendChild(document.createTextNode(d.why));
    words.appendChild(why);
    head.appendChild(words);
    var rowC = el("div", { "class": "row choices" }); rowC.appendChild(el("span", { "class": "lbl" }, "Choice"));
    var rowP = el("div", { "class": "row pages" }); rowP.appendChild(el("span", { "class": "lbl" }, "Page"));
    var rowW = el("div", { "class": "row" }); rowW.appendChild(el("span", { "class": "lbl" }, "Screen"));
    var desc = el("div", { "class": "desc" });
    var pick = el("div", { "class": "pick" });
    var pickBtn = el("button", { type: "button", "class": "primary" }, "This one");
    icon(pickBtn, '<path d="m5 12 4 4L19 6"/>');
    var pickTxt = el("span", { "class": "picked" });
    pick.appendChild(pickBtn); pick.appendChild(pickTxt);
    var open = el("a", { "class": "open", target: "_blank", rel: "noopener" }, "Open this in its own tab");
    icon(open, '<path d="M14 3h7v7m0-7L11 13M10 4H4v16h16v-6"/>');
    var say = el("div", { "class": "say" }), sayHead = el("div", { "class": "say-head" });
    var sayLbl = el("label", { "for": "say-" + d.id }), sayState = el("span", { "class": "say-state", role: "status" });
    /* One box for the decision, holding the comment of whichever option is on show. */
    var sayBox = el("textarea", { id: "say-" + d.id, rows: "2", maxlength: String(M.max_comment), placeholder: "Anything to say about this option? Claude will see it." });
    sayHead.appendChild(sayLbl); sayHead.appendChild(sayState);
    say.appendChild(sayHead); say.appendChild(sayBox);
    sayStates.push(sayState);
    var summary = el("div", { "class": "summary" });
    summary.appendChild(desc); summary.appendChild(pick); summary.appendChild(say);
    var views = el("div", { "class": "views" });
    if (d.pages.length > 1) views.appendChild(rowP);
    if (d.widths.length > 1) views.appendChild(rowW);
    views.appendChild(open);
    var controls = el("div", { "class": "controls" });
    controls.appendChild(rowC); controls.appendChild(summary);
    var name = el("strong", {}), size = el("span", { "class": "size" });
    var strip = el("div", { "class": "strip" });
    var named = el("span", { "class": "named" });
    named.appendChild(name); strip.appendChild(named); strip.appendChild(size); strip.appendChild(views);
    name.appendChild(el("i", { "class": "dot", "aria-hidden": "true" }));
    var nameTxt = el("span", {}); name.appendChild(nameTxt);
    var stage = el("div", { "class": "stage" });
    var shell = el("div", { "class": "shell" }); shell.appendChild(stage);
    var back = el("div", { "class": "backdrop" }); back.appendChild(shell);
    var preview = el("div", { "class": "preview" });
    preview.appendChild(strip); preview.appendChild(back);
    preview.appendChild(el("p", { "class": "caption" }, "Scroll inside to explore. Looking doesn\u2019t change your pick."));
    var rail = el("div", { "class": "rail" });
    rail.appendChild(head); rail.appendChild(controls);
    var layout = el("div", { "class": "layout" });
    layout.appendChild(rail); layout.appendChild(preview);
    sec.appendChild(layout);
    document.getElementById("decisions").appendChild(sec);
    if (D.length > 1) {
      var to = el("a", { href: "#d-" + d.id });
      to.appendChild(el("span", { "class": "jn" }, two(d.n)));
      to.appendChild(el("span", { "class": "jt" }, d.title));
      jump.appendChild(to); jumps[d.id] = to;
      /* While the page fits the window a decision is a tab: the page has nowhere to scroll to. */
      to.addEventListener("click", function (e) {
        show(d.id);
        if (fitted()) { e.preventDefault(); history.replaceState(null, "", "#d-" + d.id); }
      });
    }
    var frames = {}, loaded = {}, settle = 0;

    function fit() {
      var w = d.widths[st.w], wide = w.w > 600;
      sec.classList.toggle("wide", wide);
      /* In the rail the box and This one come first and the reason last: at a laptop's height it is what gives way. */
      var whyHome = fitted() ? summary : words;
      if (why.parentNode !== whyHome) whyHome.appendChild(why);
      /* the frame gets what the backdrop leaves inside its padding, less the shell's own edge */
      var cs = getComputedStyle(back);
      var room = back.clientWidth - parseFloat(cs.paddingLeft) - parseFloat(cs.paddingRight) - (shell.offsetWidth - stage.offsetWidth);
      var s = Math.min(1, Math.max(0.1, (wide ? room : Math.min(w.w, room)) / w.w));
      var h = w.h;
      if (fitted()) {
        /* All the height the window leaves, so a full view shows and the page never runs past the window. */
        var tall = Math.max(100, back.clientHeight - parseFloat(cs.paddingTop) - parseFloat(cs.paddingBottom) - (shell.offsetHeight - stage.offsetHeight));
        h = Math.floor(tall / s);
        if (!wide) h = Math.min(w.h, h);
      }
      stage.style.width = Math.round(w.w * s) + "px";
      stage.style.height = Math.floor(h * s) + "px";
      size.textContent = w.w + " \u00d7 " + h + (s < 1 ? " \u00b7 shown at " + Math.round(s * 100) + "% to fit" : "");
      Object.keys(frames).forEach(function (k) {
        var f = frames[k];
        f.style.width = w.w + "px"; f.style.height = h + "px";
        f.style.transform = s < 1 ? "scale(" + s + ")" : "";
      });
    }
    fits.push(fit);
    paints.push(paint);
    /* Where a frame is scrolled. A url choice's server is another origin, so its window answers neither of these. */
    function yOf(f) { try { return f.contentWindow.scrollY; } catch (e) { return null; } }
    /* "instant": a page with scroll-behavior:smooth would otherwise glide there, after the flip. */
    function place(f, y) { try { f.contentWindow.scrollTo({ top: y, behavior: "instant" }); } catch (e) {} }
    /* A page shorter than the place stops at its end, and that is not a new place: the next frame still takes the old one. */
    function stoppedShort(f, y) {
      try { return st.y !== null && y < st.y && y + f.contentWindow.innerHeight >= f.contentDocument.documentElement.scrollHeight - 1; }
      catch (e) { return false; }
    }
    /* Flipping keeps the place: the frame coming on takes the position of the one going off. */
    function flip(c) {
      if (c === st.c) return;
      var y = loaded[st.c] ? yOf(frames[st.c]) : null;
      if (y !== null) {
        if (!stoppedShort(frames[st.c], y)) st.y = y;
        place(frames[c], st.y);
      }
      st.c = c; paint();
    }
    /* Once a scroll settles the frames off show follow, so its lazy images and reveal effects have run by the flip. */
    function settled() {
      clearTimeout(settle);
      settle = setTimeout(function () {
        var y = yOf(frames[st.c]);
        if (y === null || stoppedShort(frames[st.c], y)) return;
        st.y = y;
        Object.keys(frames).forEach(function (k) { if (k !== st.c) place(frames[k], y); });
      }, 150);
    }
    function watch(f, c) {
      var first = true;
      f.addEventListener("load", function () {
        loaded[c] = true;
        try {
          f.contentWindow.addEventListener("scroll", function () { if (c === st.c) settled(); }, { passive: true });
          /* First load only: a link followed inside a preview opens at its own top. */
          if (first && st.y !== null) { f.contentWindow.__compareChoicesPlaced = true; place(f, st.y); }
        } catch (e) {}
        first = false;
      });
    }
    /* A new width lays the page out afresh, so each frame goes back to the part of it the manifest named. */
    function recentre() {
      Object.keys(frames).forEach(function (k) {
        try { var at = frames[k].contentWindow.__compareChoicesAt; if (at) at(); } catch (e) {}
      });
    }
    moves[d.id] = function (step) {
      var i = d.choices.map(function (x) { return x.c; }).indexOf(st.c), next = d.choices[i + step];
      if (!next) return;
      flip(next.c);
      rowC.querySelectorAll("button").forEach(function (b) { if (b.dataset.v === next.c) b.focus(); });
    };
    function load() {
      clearTimeout(settle);
      stage.innerHTML = ""; frames = {}; loaded = {}; st.y = null;
      d.choices.forEach(function (ch) {
        /* the sandbox before src, so the frame's first load is already sandboxed (no allow-forms) */
        var f = el("iframe", { title: "Choice " + ch.c + ": " + ch.name, loading: "lazy", sandbox: M.sandbox, src: src(ch, st.p) });
        frames[ch.c] = f; watch(f, ch.c); stage.appendChild(f);
      });
      fit(); paint();
    }
    function paint() {
      [[rowC, "c"], [rowP, "p"], [rowW, "w"]].forEach(function (r) {
        r[0].querySelectorAll("button").forEach(function (b) { b.setAttribute("aria-pressed", String(b.dataset.v === String(st[r[1]]))); });
      });
      var ch = d.choices.filter(function (x) { return x.c === st.c; })[0];
      desc.innerHTML = "";
      desc.appendChild(el("b", {}, "Choice " + ch.c + ": " + ch.name + ". "));
      desc.appendChild(document.createTextNode(ch.text));
      tags(desc, ch);
      nameTxt.textContent = "Choice " + ch.c + ": " + ch.name;
      Object.keys(frames).forEach(function (k) { frames[k].classList.toggle("on", k === st.c); });
      pickTxt.textContent = !picks[d.id] ? "Nothing picked yet." : "You picked Choice " + picks[d.id] + ". "
        + (picks[d.id] === st.c ? "Press This one again to undo." : "To undo, show it and press This one.");
      pickTxt.classList.toggle("on", !!picks[d.id]);
      rowC.querySelectorAll("button").forEach(function (b) { b.classList.toggle("is-picked", b.dataset.v === String(picks[d.id])); });
      open.href = own(ch, st.p);
      sayLbl.textContent = "Comment on Choice " + ch.c;
      var typed = saidOn(d, ch);
      if (sayBox.value !== typed) sayBox.value = typed;
      marks();
    }
    /* Which options have a comment, to the eye and to a screen reader. */
    function marks() {
      d.choices.forEach(function (c) {
        rowC.querySelectorAll("button").forEach(function (b) {
          if (b.dataset.v !== c.c) return;
          var has = !!saidOn(d, c).trim();
          b.classList.toggle("has-say", has);
          b.querySelector(".say-mark").textContent = has ? " Has a comment." : "";
        });
      });
    }
    var sayTimer = 0;
    function flushSaid() { if (sayTimer) { clearTimeout(sayTimer); sayTimer = 0; sendSaid(); } }
    sayBox.addEventListener("input", function () {
      var ch = d.choices.filter(function (x) { return x.c === st.c; })[0];
      (said[d.id] = said[d.id] || {})[ch.c] = { text: sayBox.value, name: ch.name };
      sayTouched[d.id + "\n" + ch.c] = true;
      sayPending = true;
      keepSaid(); marks();
      sayStates.forEach(function (s) { if (s.className === "say-state") s.textContent = ""; });
      clearTimeout(sayTimer);
      sayTimer = setTimeout(function () { sayTimer = 0; sendSaid(); }, 700);
    });
    sayBox.addEventListener("blur", flushSaid);
    d.choices.forEach(function (ch) {
      var b = el("button", { type: "button", "class": "choice" }); b.dataset.v = ch.c;
      /* Two boxes to the eye, one label to a screen reader: "2 \u00b7 Name". */
      b.appendChild(el("span", { "class": "cnum" }, ch.c));
      b.appendChild(el("span", { "class": "vh" }, " \u00b7 "));
      var body = el("span", { "class": "cbody" });
      body.appendChild(el("span", { "class": "cname" }, ch.name));
      tags(body, ch);
      body.appendChild(el("span", { "class": "mine" }, "Your pick"));
      b.appendChild(body);
      b.appendChild(el("span", { "class": "radio", "aria-hidden": "true" }));
      b.appendChild(el("span", { "class": "vh say-mark" }));
      b.addEventListener("click", function () { flip(ch.c); }); rowC.appendChild(b);
    });
    d.pages.forEach(function (p, i) {
      var b = el("button", { type: "button", "class": "segment" }, p.name); b.dataset.v = String(i);
      b.addEventListener("click", function () { if (st.p !== i) { st.p = i; load(); } }); rowP.appendChild(b);
    });
    d.widths.forEach(function (w, i) {
      var b = el("button", { type: "button", "class": "segment" }, w.name); b.dataset.v = String(i);
      b.addEventListener("click", function () { st.w = i; st.y = null; fit(); paint(); recentre(); }); rowW.appendChild(b);
    });
    /* This one on the choice already picked undoes it. A second press within 600 ms of the pick this button made
       is the rest of a double-click, never an undo. */
    var madeAt = -1e9;
    pickBtn.addEventListener("click", function () {
      var now = Date.now();
      if (picks[d.id] === st.c) {
        if (now - madeAt < 600) return;
        undid = true; touched[d.id] = true; delete picks[d.id]; save(); renderBar(); paint(); send(); return;
      }
      madeAt = now; undid = false;
      touched[d.id] = true; picks[d.id] = st.c; save(); renderBar(); paint(); send(); });
    load();
    if (window.ResizeObserver) new ResizeObserver(function () { if (fitted()) fit(); }).observe(back);
  });
  show((D.filter(function (d) { return location.hash === "#d-" + d.id; })[0] || D[0]).id);
  /* Up and down flip the choices while the page fits the window; in a stacked page they scroll it, as ever. */
  document.addEventListener("keydown", function (e) {
    if ((e.key !== "ArrowDown" && e.key !== "ArrowUp") || e.altKey || e.ctrlKey || e.metaKey || e.shiftKey || !fitted()) return;
    if (e.target && e.target.tagName === "TEXTAREA") return;        /* in a comment they move the caret */
    e.preventDefault();
    moves[current](e.key === "ArrowDown" ? 1 : -1);
  });
  window.addEventListener("resize", function () { fits.forEach(function (f) { f(); }); });
  fits.forEach(function (f) { f(); });
  /* A focused control scrolls clear of the bar: the page's scroll padding follows the bar's height. */
  var bar = document.querySelector("footer.bar");
  function barHeight() { document.documentElement.style.setProperty("--bar-h", bar.offsetHeight + "px"); }
  barHeight();
  if (window.ResizeObserver) new ResizeObserver(barHeight).observe(bar);

  document.getElementById("copy").addEventListener("click", function () {
    var t = M.title + " picks: " + D.map(function (d) { return d.n + "-" + (picks[d.id] || "?"); }).join(", ");
    var words = [];
    D.forEach(function (d) {
      d.choices.forEach(function (c) { var s = saidOn(d, c).trim(); if (s) words.push(d.n + "-" + c.c + ": " + s); });
    });
    if (words.length) t += "; comments: " + words.join("; ");
    var out = document.getElementById("copied");
    function shown() { out.textContent = t;
      try { var r = document.createRange(); r.selectNodeContents(out); var s = getSelection(); s.removeAllRanges(); s.addRange(r); } catch (e) {} }
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(t).then(function () { out.textContent = "Copied: " + t; }, shown);
    } else { shown(); }
  });
  renderBar();
  /* What the server holds wins, except on a decision the user has picked since asking: that click is newer. A pick
     only this browser holds is kept, and the bar says Claude has not got it. */
  function hear(held) {
    var any = false, onlyHere = false;
    if (held && held.picks) {
      D.forEach(function (d) {
        if (touched[d.id]) return;
        var p = held.picks[d.id];
        if (p) { picks[d.id] = p.choice_id; any = true; } else if (picks[d.id]) { onlyHere = true; }
      });
      save(); renderBar();
      /* As for picks: what the server holds wins, except on an option the user has typed in since asking. */
      D.forEach(function (d) {
        d.choices.forEach(function (c) {
          if (sayTouched[d.id + "\n" + c.c]) return;
          var e = held.comments && held.comments[d.id] && held.comments[d.id][c.c];
          if (e) { (said[d.id] = said[d.id] || {})[c.c] = { text: e.text, name: c.name }; } else if (saidOn(d, c).trim()) { sayWaiting = true; }
        });
      });
      keepSaid();
      paints.forEach(function (p) { p(); });
    }
    heard = true;
    if (sayWaiting) { sayWaiting = false; sendSaid(); }
    if (waiting) { waiting = false; send(); } else if (onlyHere) reached(false); else if (any) reached(true);
  }
  /* Each save sends all of this tab's picks (and all its comments), so a tab holding older ones put back a pick
     another tab of this browser had undone, as the user's answer (2026-11-11 review). What another tab saved is read back in
     as it lands, and again when this tab is shown, so no tab sends older than the browser last saved. A second
     browser or device keeps storage of its own, which this cannot see. Two things it protects: what it reads
     before this tab's first GET has answered counts as the user's own edit (touched), so that older answer cannot put back
     what another tab changed meanwhile; and picks or comments this tab could not store are kept, not replaced by
     the older ones storage still holds. */
  function reread() {
    var p0 = picks, n0 = names, s0 = said, had = {}, hadSaid = {};
    D.forEach(function (d) {
      var ch = chosen(d); had[d.id] = ch ? ch.c : "";
      d.choices.forEach(function (c) { hadSaid[d.id + "\n" + c.c] = saidOn(d, c); });
    });
    try { picks = JSON.parse(localStorage.getItem(KEY) || "{}") || {}; } catch (e) {}
    try { names = JSON.parse(localStorage.getItem(NAMES) || "{}") || {}; } catch (e) {}
    try { said = JSON.parse(localStorage.getItem(SAID) || "{}") || {}; } catch (e) {}
    if (picksUnkept) { picks = p0; names = n0; }
    if (saidUnkept) said = s0;
    dropRenamed(); tidy(); renderBar();
    if (!heard) D.forEach(function (d) {
      var ch = chosen(d); if ((ch ? ch.c : "") !== had[d.id]) touched[d.id] = true;
      d.choices.forEach(function (c) { var k = d.id + "\n" + c.c; if (saidOn(d, c) !== hadSaid[k]) sayTouched[k] = true; });
    });
    paints.forEach(function (p) { p(); });
  }
  window.addEventListener("storage", function (e) {
    if (e.key === null || e.key === KEY || e.key === NAMES || e.key === SAID) reread();
  });
  document.addEventListener("visibilitychange", function () { if (document.visibilityState === "visible") reread(); });
  fetch("/picks").then(function (r) { return r.ok ? r.json() : null; }).then(hear, function () { hear(null); });
})();
"""


OWN_PATH = re.compile(r"^/own/([^/]+)/([^/]+)/?$")


def own_url(d, c, i):
    """The URL "Open this in its own tab" opens for choice c on page i of decision d."""
    return "/own/%s/%s?p=%d" % (urllib.parse.quote(d["id"]), urllib.parse.quote(c["c"]), i)


def page_data(m, src, store):
    """What the page script needs: no file paths, no CSS, no file names; what the user reads, and
    each choice's frame URL per page (`src(d, c, p)`, Plan.frame_url) and own-tab URL per page. `store`
    names the page's storage keys (manifest_store: a hash, never the path)."""
    out = {"title": m["title"], "id": m["id"], "store": store, "sandbox": FRAME_SANDBOX, "max_comment": MAX_COMMENT, "decisions": []}
    for n, d in enumerate(m["decisions"], 1):
        out["decisions"].append({
            "id": d["id"], "n": n, "title": d["title"], "why": d["why"],
            "pages": [{"name": p["name"], "path": p["path"], "q": p.get("q", "")} for p in d["pages"]],
            "widths": d["widths"],
            "choices": [{"c": c["c"], "name": c["name"], "text": c["text"],
                         "recommended": c.get("recommended") is True, "codex": "codex_call" in c,
                         "src": [src(d, c, p) for p in d["pages"]],
                         "own": [own_url(d, c, i) for i in range(len(d["pages"]))]}
                        for c in d["choices"]],
        })
    return out


# A choice's own tab: a slim bar naming the choice, then the frame filling the rest of the window.
OWN_CSS = THEME_CSS + """
  html, body { height:100%; }
  body { display:flex; flex-direction:column; background:var(--bg); color:var(--ink);
         font:15px/1.45 var(--body); font-variant-numeric:lining-nums; -webkit-font-smoothing:antialiased; }
  header.own { flex:none; display:flex; flex-wrap:wrap; gap:4px 16px; align-items:baseline; padding:9px 16px; background:var(--strip);
               border-top:2px solid var(--accent); border-bottom:1px solid var(--line); }
  header.own b { font-family:var(--display); font-weight:600; color:var(--accent); }
  header.own .note { color:var(--muted); font-size:14px; }
  iframe.own { flex:1 1 auto; display:block; width:100%; min-height:0; border:0; background:#fff; }
"""


def build_own_page(m, d, c, p, src):
    """"Open this in its own tab": choice c on page p, framed exactly as the comparison page frames it
    (FRAME_SANDBOX, the same frame URL `src`) and filling the window, so a form in it never submits
    and a served choice's guard runs as in its frame. Never the choice's page itself: a page in a tab
    of its own has no sandbox, and a url choice's page carries no guard (Codex 20261101-143130-551496
    #1). Like the comparison page it carries no write guard: it holds no form and sends nothing."""
    name = "Choice %s: %s" % (c["c"], c["name"])
    note = OWN_DEV_NOTE if url_served(c) else OWN_NOTE
    return ("<!doctype html>\n<html lang=\"en\">\n<head>\n<meta charset=\"utf-8\">\n"
            "<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">\n"
            "<title>%s &middot; %s &middot; %s</title>\n<style>%s</style>\n</head>\n<body>\n"
            "<header class=\"own\"><b>%s</b><span>%s: %s</span><span class=\"note\">%s</span></header>\n"
            "<iframe class=\"own\" title=\"%s\" sandbox=\"%s\" src=\"%s\"></iframe>\n</body>\n</html>\n"
            % (html.escape(name), html.escape(p["name"]), html.escape(m["title"]), OWN_CSS,
               html.escape(name), html.escape(d["title"]), html.escape(p["name"]), html.escape(note),
               html.escape(name), FRAME_SANDBOX, html.escape(src)))


# The review page (a session's, never the user's): THEME_CSS and a list, no script and no control.
REVIEW_CSS = THEME_CSS + """
  body { margin:0; background:var(--bg); color:var(--ink); font:15px/1.5 var(--body); -webkit-font-smoothing:antialiased; }
  main { max-width:960px; margin:0 auto; padding:20px 16px 40px; }
  h1 { font:600 22px/1.25 var(--display); margin:0 0 6px; }
  .note { color:var(--muted); margin:0 0 18px; }
  section { border-top:1px solid var(--line); padding:14px 0 6px; }
  h2 { font:600 18px/1.3 var(--display); margin:0 0 4px; }
  .why { color:var(--muted); margin:0 0 10px; }
  ol { list-style:none; margin:0; padding:0; display:grid; gap:10px; }
  li b { color:var(--accent); font-weight:600; }
  li p { margin:2px 0 4px; color:var(--muted); }
  a { color:var(--ink); }
  a:focus-visible { outline:2px solid var(--accent); outline-offset:3px; }
"""
REVIEW_NOTE = ("For a session checking the options: every option by name, each with the page its own tab opens. "
               "Nothing here picks. The user picks on the comparison page.")


def build_review_page(m):
    """/review: every decision and choice by name with the own-tab link of each page (own_url), for a session
    that wants to look at the options. No script, no button, nothing that sends: a session's click on the
    comparison page itself is recorded as the user's pick."""
    out = []
    for d in m["decisions"]:
        rows = []
        for c in d["choices"]:
            tags = "".join(" (%s)" % t for t, on in (("Recommended", c.get("recommended") is True),
                                                     ("Codex", "codex_call" in c)) if on)
            links = ", ".join("<a href=\"%s\">%s</a>" % (html.escape(own_url(d, c, i)), html.escape(p["name"]))
                              for i, p in enumerate(d["pages"]))
            rows.append("<li><b>%s</b>%s<p>%s</p>Open: %s</li>"
                        % (html.escape("Choice %s: %s" % (c["c"], c["name"])), html.escape(tags),
                           html.escape(c.get("text") or ""), links))
        out.append("<section><h2>%s</h2><p class=\"why\">%s</p><ol>%s</ol></section>"
                   % (html.escape(d["title"]), html.escape(d.get("why") or ""), "\n".join(rows)))
    title = html.escape(m["title"])
    return ("<!doctype html>\n<html lang=\"en\">\n<head>\n<meta charset=\"utf-8\">\n"
            "<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">\n"
            "<title>Review &middot; %s</title>\n<style>%s</style>\n</head>\n<body>\n<main>\n"
            "<h1>%s</h1>\n<p class=\"note\">%s</p>\n%s\n</main>\n</body>\n</html>\n"
            % (title, REVIEW_CSS, title, html.escape(REVIEW_NOTE), "\n".join(out)))


def build_page(m, src, store):
    data = json.dumps(page_data(m, src, store), ensure_ascii=True).replace("</", "<\\/")
    title = html.escape(m["title"])
    lede = html.escape(m.get("lede") or DEFAULT_LEDE)
    # Always said, whatever the lede: and a url choice's page is its dev server's, which the write
    # guard cannot reach, so the line says what is left there.
    dev = any(url_served(c) for d in m["decisions"] for c in d["choices"])
    note = html.escape(FORMS_OFF + (" " + DEV_CAVEAT + " " + DEV_PLACE if dev else ""))
    return ("<!doctype html>\n<html lang=\"en\">\n<head>\n<meta charset=\"utf-8\">\n"
            "<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">\n"
            "<meta name=\"theme-color\" content=\"#101212\">\n"
            "<title>%s</title>\n<style>%s</style>\n</head>\n<body>\n"
            "<header class=\"top\">\n  <div>\n    <h1>%s</h1>\n    <div class=\"words\"><p class=\"lede\">%s</p> <p class=\"note\">%s</p></div>\n  </div>\n"
            "  <p class=\"count cc-count\"></p>\n  <div class=\"core\" aria-hidden=\"true\"></div>\n</header>\n"
            "<nav class=\"jump\" id=\"jump\" aria-label=\"Decisions\"></nav>\n"
            "<main id=\"decisions\"></main>\n"
            "<footer class=\"bar\">\n  <div class=\"bar-head\"><b>Your picks</b> <span class=\"cc-count\"></span></div>\n"
            "  <span id=\"picks\"></span>\n"
            "  <button type=\"button\" id=\"copy\">Copy picks<svg viewBox=\"0 0 24 24\" aria-hidden=\"true\">"
            "<rect x=\"8\" y=\"8\" width=\"13\" height=\"13\" rx=\"2\"/><path d=\"M16 8V3H3v13h5\"/></svg></button>\n"
            "  <span id=\"copied\" class=\"picked\"></span>\n"
            "  <span id=\"saved\" role=\"status\"></span>\n"
            "</footer>\n<script type=\"application/json\" id=\"cc-data\">%s</script>\n"
            "<script>%s</script>\n</body>\n</html>\n" % (title, PAGE_CSS, title, lede, note, data, PAGE_JS))


# --------------------------------------------------------------------------- the server

# The most a POST /picks body may be, and the most of a refused one read off the socket before answering
# (a server that closes on unread bytes can reset the connection and lose its own answer).
MAX_PICKS_BODY = 64 * 1024
MAX_DRAIN = 1024 * 1024
COMPARISON_PATHS = ("/", "/index.html")


class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        pass

    def send(self, code, body, ctype, what=""):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        if what:
            self.send_header("X-Compare-Choices", what)
        self.end_headers()
        self.wfile.write(body)

    def redirect(self, code, path, query=""):
        self.send_response(code)
        self.send_header("Location", path + (("?" + query) if query else ""))
        self.send_header("Content-Length", "0")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()

    def referer_choice(self, plan):
        """(decision, choice) when this request's Referer is a page of a FOLDER choice on this same
        server (/v/<decision>/<choice>/...); else None."""
        ref = self.headers.get("Referer")
        if not ref:
            return None
        r = urllib.parse.urlsplit(ref)
        if r.netloc.lower() != (self.headers.get("Host") or "").lower():
            return None
        m = REFERER_CHOICE.match(r.path)
        if not m:
            return None
        did, cid = urllib.parse.unquote(m.group(1)), urllib.parse.unquote(m.group(2))
        c = plan.choice(did, cid)
        return (did, cid) if c is not None and c.get("kind") == "folder" else None

    def picks_refusal(self, length, raw):
        """(status, why) when this POST /picks may not count; None when its body may be read."""
        port = self.server.server_address[1]
        # Exactly this server's own origin: a page anywhere else in the user's browser can send here.
        if self.headers.get("Origin") not in ("http://127.0.0.1:%d" % port, "http://localhost:%d" % port):
            return 403, "refused: this did not come from the comparison page"
        # A frame shares that origin. The write guard is what stops it, and a worker is beyond the guard.
        ref = self.headers.get("Referer")
        if ref and urllib.parse.urlsplit(ref).path not in COMPARISON_PATHS:
            return 403, "refused: a preview page sends nothing"
        if (self.headers.get("Content-Type") or "").split(";")[0].strip().lower() != "application/json":
            return 415, "refused: the body must be JSON (application/json)"
        if length is None:
            return 411, "refused: no Content-Length"
        if length > MAX_PICKS_BODY:
            return 413, "refused: the body is over 64 KB"
        if len(raw) < length:
            return 400, "refused: the body is shorter than its Content-Length"
        return None

    def do_POST(self):
        u = urllib.parse.urlsplit(self.path)
        try:
            try:
                length = int(self.headers.get("Content-Length", ""))
                length = length if length >= 0 else None
            except ValueError:
                length = None
            self.connection.settimeout(5)
            raw = self.rfile.read(min(length, MAX_DRAIN)) if length else b""
            if u.path not in ("/picks", "/comments"):
                return self.send_error(http.server.HTTPStatus.NOT_IMPLEMENTED, "Unsupported method (%r)" % self.command)
            why = self.picks_refusal(length, raw)
            if why:
                return self.send(why[0], why[1].encode("utf-8"), "text/plain; charset=utf-8")
            srv, plan = self.server, self.server.plan
            try:
                new = picks_from_body(plan, raw) if u.path == "/picks" else comments_from_body(plan, raw)
            except ValueError as e:
                return self.send(400, ("refused: %s" % e).encode("utf-8"), "text/plain; charset=utf-8")
            if u.path == "/comments":
                with srv.picks_lock:
                    updated = utc_now()
                    write_atomically(record_path(plan), build_record(plan, srv.picks, updated, new))
                    old, srv.comments, srv.picks_updated = srv.comments, new, updated
                    for d in plan.m["decisions"]:
                        for c in d["choices"]:
                            if old.get(d["id"], {}).get(c["c"]) != new.get(d["id"], {}).get(c["c"]):
                                emit("COMMENTED", "%s=%s" % (d["id"], c["name"]))
                return self.send(200, self.picks_json(), "application/json; charset=utf-8", "comments saved")
            with srv.picks_lock:
                updated = utc_now()
                new = stamp_picks(new, srv.picks, updated)
                write_atomically(record_path(plan), build_record(plan, new, updated, srv.comments))
                old, srv.picks, srv.picks_updated = srv.picks, new, updated
                for did in new:
                    if old.get(did, {}).get("choice_id") != new[did]["choice_id"]:
                        emit("PICKED", "%s=%s" % (did, new[did]["choice_name"]))
                for did in old:
                    if did not in new:
                        emit("PICKED", "%s=not picked" % did)
            return self.send(200, self.picks_json(), "application/json; charset=utf-8", "picks saved")
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            return None
        except socket.timeout:
            return self.send(408, b"refused: the body did not arrive", "text/plain; charset=utf-8")
        except Exception as e:  # noqa: BLE001
            return self.send(500, ("compare-choices: %s" % e).encode("utf-8"), "text/plain; charset=utf-8")

    def picks_json(self):
        srv = self.server
        return json.dumps({"manifest_id": srv.plan.m["id"], "title": srv.plan.m["title"], "picks": srv.picks,
                           "comments": srv.comments, "updated": srv.picks_updated}).encode("utf-8")

    def do_GET(self):
        plan = self.server.plan
        u = urllib.parse.urlsplit(self.path)
        try:
            if not u.path.startswith("/v/"):
                # A folder choice's page or JavaScript asks for a root-absolute path the rewrite
                # could not see (a computed import(), new Worker("/w.js"), fetch, an import map's
                # target): send it into the choice. A redirect, not the bytes in place: the
                # module's own URL is then inside the choice, so ITS imports resolve there too.
                routed = self.referer_choice(plan)
                if routed is not None:
                    return self.redirect(REDIRECT_CHOICE, "/v/%s/%s%s" % (routed[0], routed[1], u.path), u.query)
            # A frame that navigates to / (a logo link) gets the site's home page, not the picker.
            framed = self.headers.get("Sec-Fetch-Dest", "").lower() == "iframe"
            if u.path in ("/", "/index.html") and not framed:
                return self.send(200, self.server.page, "text/html; charset=utf-8", "comparison page")
            # A frame asking for /picks gets whatever the site has there, as for /.
            if u.path == "/picks" and not framed:
                return self.send(200, self.picks_json(), "application/json; charset=utf-8", "picks")
            # The review page, for a session checking the options: nothing on it picks. Never for a frame, as for /.
            if u.path == "/review" and not framed:
                return self.send(200, self.server.review, "text/html; charset=utf-8", "review")
            # "Open this in its own tab": the choice framed as the comparison page frames it. Only an
            # existing decision / choice / page index, and never for a frame (no frame in a frame).
            own = OWN_PATH.match(u.path)
            if own and not framed:
                q = urllib.parse.parse_qs(u.query).get("p", ["0"])[0]
                body = plan.own_page(urllib.parse.unquote(own.group(1)), urllib.parse.unquote(own.group(2)), q)
                if body is not None:
                    return self.send(200, body, "text/html; charset=utf-8", "own tab")
            parts = u.path.split("/", 4)
            if len(parts) >= 4 and parts[1] == "v" and parts[2] and parts[3]:
                if len(parts) == 4:                     # /v/<decision>/<choice> without its slash
                    return self.redirect(REDIRECT_SLASH, u.path + "/", u.query)
                code, body, ctype, what = plan.serve_choice(parts[2], parts[3], "/" + parts[4])
                if code == REDIRECT_SLASH:
                    return self.redirect(code, what, u.query)
                return self.send(code, body, ctype, what)
            f, base_slashless = resolve_ex(plan.base, u.path) if plan.base is not None else (None, False)
            if base_slashless:
                return self.redirect(REDIRECT_SLASH, u.path + "/", u.query)
            if f is None:
                return self.send(404, b"not found", "text/plain; charset=utf-8")
            ctype = mimetypes.guess_type(f.name)[0] or "application/octet-stream"
            if ctype == "text/html":
                # Every page this server serves is guarded, whatever asked for it: a preview frame that
                # followed a root-absolute link out of /v/ (a keep, css or fragment choice's links are
                # not rewritten), and a choice page in a tab of its own (the browser's "Open frame in
                # new tab") that did, where the navigation is top-level (Sec-Fetch-Dest: document) and
                # no sandbox applies (Codex 20261101-143130-551496 #2).
                return self.send(200, to_bytes(inject_guard(read_text(f))), _ctype(ctype), "base + guard")
            return self.send(200, f.read_bytes(), _ctype(ctype), "base")
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            return None
        except Exception as e:  # noqa: BLE001
            return self.send(500, ("compare-choices: %s" % e).encode("utf-8"), "text/plain; charset=utf-8")


class Server(socketserver.ThreadingTCPServer):
    daemon_threads = True
    allow_reuse_address = False

    def server_bind(self):
        # Windows lets a second SO_REUSEADDR bind share a port; claim it exclusively.
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        socketserver.TCPServer.server_bind(self)


def port_answers(port):
    with socket.socket() as s:
        s.settimeout(0.3)
        return s.connect_ex(("127.0.0.1", port)) == 0


def make_server(plan, port):
    srv = Server(("127.0.0.1", port), Handler)
    srv.plan, srv.page = plan, plan.page()
    srv.review = plan.review_page()
    srv.picks_lock = threading.Lock()
    srv.picks, srv.comments, srv.picks_updated = {}, {}, None
    return srv


# --------------------------------------------------------------------------- commands

def cmd_check(args):
    plan = Plan(args.manifest)
    try:
        ok = plan.validate()
        plan.report()
        if not ok:
            return EXIT_INVALID
        urls = plan.urls()
        emit("CHECK OK", "decisions=%d choices=%d pages=%d urls=%d" % (
            len(plan.m["decisions"]), sum(len(d["choices"]) for d in plan.m["decisions"]),
            sum(len(d["pages"]) for d in plan.m["decisions"]), len(urls)))
        if not args.live:
            return EXIT_OK
        return live(plan, urls)
    finally:
        plan.cleanup()


CSP_SCHEME_SOURCE = re.compile(r"^([a-z][a-z0-9+.-]*):$", re.I)
CSP_HOST_SOURCE = re.compile(r"^(?:(?P<scheme>[a-z][a-z0-9+.-]*)://)?(?P<host>\*|(?:\*\.)?[a-z0-9-]+(?:\.[a-z0-9-]+)*)"
                             r"(?::(?P<port>\d+|\*))?(?P<path>/\S*)?$", re.I)
DEFAULT_PORTS = {"http": 80, "https": 443}


def origin_text(o):
    return "%s://%s:%s" % (o[0], o[1], o[2] if o[2] is not None else "<port>")


def _scheme_ok(source_scheme, scheme):
    """CSP scheme matching: a source's http also allows an https ancestor."""
    return source_scheme == scheme or (source_scheme == "http" and scheme == "https")


def ancestor_allowed(source, ancestor, resource):
    """Does one frame-ancestors source allow the ancestor origin (scheme, host, port), the framed
    response being from `resource` (its origin, for 'self' and a scheme-less source)? True / False,
    or None when this check cannot evaluate it: a keyword frame-ancestors has no use for, an IPv6
    host, a path, a port it cannot know (serve picks one when the manifest's port is 0)."""
    s = source.lower()
    if s == "*":
        return ancestor[0] in ("http", "https")
    if s == "'self'":
        return ancestor == resource if ancestor[2] is not None or ancestor[1] != resource[1] else None
    if s.startswith("'"):
        return None
    m = CSP_SCHEME_SOURCE.match(s)
    if m:
        return _scheme_ok(m.group(1), ancestor[0])
    m = CSP_HOST_SOURCE.match(s)
    if not m or (m.group("path") or "/") != "/":
        return None
    scheme, host, port = m.group("scheme"), m.group("host"), m.group("port")
    if not _scheme_ok(scheme or resource[0], ancestor[0]):
        return False
    if host != "*" and host != ancestor[1] and not (host.startswith("*.") and ancestor[1].endswith(host[1:])):
        return False
    if port == "*":
        return True
    if ancestor[2] is None:
        return None
    return ancestor[2] == (int(port) if port else DEFAULT_PORTS.get(ancestor[0]))


def frame_ancestors(headers):
    """The source list of each enforced policy's frame-ancestors directive (its first one): every
    Content-Security-Policy header, each comma-separated policy in it. Report-Only enforces nothing."""
    get_all = getattr(headers, "get_all", None)
    values = (get_all("Content-Security-Policy") if get_all else [headers.get("Content-Security-Policy")]) or []
    out = []
    for value in values:
        for policy in (value or "").split(","):
            for directive in policy.split(";"):
                parts = directive.split()
                if parts and parts[0].lower() == "frame-ancestors":
                    out.append(parts[1:])
                    break
    return out


def framing_refused(headers, ancestor, resource):
    """(refused, unsure) for a url choice's response, framed on the comparison page whose origin is
    `ancestor`: what forbids the frame (it would be blank), or ''; else what this check cannot
    evaluate (the frame MAY be refused), or ''. Every enforced policy must allow the ancestor; a
    source list of 'none' (or none at all) allows nothing."""
    xfo = (headers.get("X-Frame-Options") or "").strip().lower()
    if xfo in ("deny", "sameorigin"):
        return "X-Frame-Options: %s" % xfo.upper(), ""
    unsure = ""
    for sources in frame_ancestors(headers):
        rule = "a Content-Security-Policy frame-ancestors %s" % (" ".join(sources) or "(no source)")
        verdicts = [ancestor_allowed(x, ancestor, resource) for x in sources if x.lower() != "'none'"]
        if True in verdicts:
            continue
        if None in verdicts:
            unsure = unsure or rule
            continue
        return "%s, which does not allow %s" % (rule, origin_text(ancestor)), ""
    return "", unsure


def live(plan, urls):
    srv = make_server(plan, 0)
    port = srv.server_address[1]
    origin = "http://127.0.0.1:%d" % port
    t = threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": 0.2}, daemon=True)
    t.start()
    rows = [("comparison page", "/")] + [("%s/%s %s" % (d["id"], c["c"], c["kind"]), u) for d, c, p, u in urls]
    good, warnings = 0, []
    # The origin the user's comparison page will have: `serve` on the manifest's port (port 0:
    # one serve picks, unknown here), not this check's own throwaway port.
    ancestor = ("http", "127.0.0.1", plan.m.get("port", DEFAULT_PORT) or None)
    try:
        emit("LIVE", "GET each URL on %s, following redirects; a url choice's on its own server "
                     "(status, bytes, applied, url)" % origin)
        for label, u in rows:
            full = u if u.startswith("http://") else origin + u
            final, blocked, unsure = full, "", ""
            try:
                with urllib.request.urlopen(full, timeout=30) as r:
                    status, body, what, final = r.status, r.read(), r.headers.get("X-Compare-Choices", ""), r.geturl()
                    if u.startswith("http://"):
                        fu = urllib.parse.urlsplit(final)
                        scheme = fu.scheme.lower()
                        resource = (scheme, (fu.hostname or "").lower(), fu.port or DEFAULT_PORTS.get(scheme))
                        blocked, unsure = framing_refused(r.headers, ancestor, resource)
            except urllib.error.HTTPError as e:
                status, body, what = e.code, e.read(), ""
            except OSError as e:
                status, body, what = 0, b"", str(e)
            good += status == 200
            if blocked:
                warnings.append("%s answers 200 but carries %s: its frame on the comparison page (%s) would "
                                "be blank" % (u, blocked, origin_text(ancestor)))
            elif unsure:
                warnings.append("%s answers 200 but carries %s, which this check cannot evaluate: its frame on "
                                "the comparison page (%s) MAY be refused; open the page and check that frame"
                                % (u, unsure, origin_text(ancestor)))
            shown = u if final == full else "%s -> %s" % (u, final[len(origin):] if final.startswith(origin) else final)
            print("  %3d  %8d  %-22s %s" % (status, len(body), what or label, shown), flush=True)
    finally:
        srv.shutdown()
        srv.server_close()
    for w in warnings:
        emit("WARNING", w)
    if good == len(rows):
        emit("LIVE OK", "%d/%d answered 200" % (good, len(rows)))
        return EXIT_OK
    emit("LIVE FAILED", "%d/%d answered 200" % (good, len(rows)))
    return EXIT_INVALID


def _interrupt(signum, frame):
    raise KeyboardInterrupt


# serve's own request for the comparison page before it prints the link. Short: the page's bytes are
# built before the server starts, so answering them reads nothing.
ANSWER_TIMEOUT = 10


def page_answer_problem(srv, timeout=ANSWER_TIMEOUT):
    """None when the running server answers GET / with 200 and its own comparison page bytes; else,
    in plain words, what came back instead. http.client rather than urllib: no proxy from the
    environment and no redirect followed, so the answer is this server's own."""
    conn = http.client.HTTPConnection("127.0.0.1", srv.server_address[1], timeout=timeout)
    try:
        conn.request("GET", "/")
        r = conn.getresponse()
        body = r.read()
    except (OSError, http.client.HTTPException) as e:
        return "no answer: %s: %s" % (type(e).__name__, e)
    finally:
        conn.close()
    if r.status != 200:
        return "HTTP %d %s" % (r.status, r.reason)
    if body != srv.page:
        return "HTTP 200, but with %d bytes that are not the comparison page" % len(body)
    return None


def cmd_picks(args):
    plan = Plan(args.manifest)
    try:
        if not plan.validate():
            plan.report()
            return EXIT_INVALID
        path = record_path(plan)
        rec, problem = read_record(path)
        if problem:
            print("COMPARE-CHOICES WARNING %s" % problem, file=sys.stderr, flush=True)
        kept = picks_still_true(plan, rec)
        said = comments_still_true(plan, rec)
        # What it drops leaves the record too, or the hook would go on telling it. No lock against a server's
        # write: a click in the instant between the read and this write is lost until that page's next click
        # sends its whole set again. Accepted (2026-11-05): it takes this command and a click in the same moment.
        if isinstance(rec, dict) and (kept != rec.get("picks") or said != (rec.get("comments") or {})):
            rec.update(picks=kept, updated=utc_now())
            rec.pop("comments", None)
            if said:
                rec["comments"] = said
            try:
                write_atomically(path, rec)
            except OSError as e:
                print("COMPARE-CHOICES WARNING the picks record %s could not be updated: %s" % (path, e),
                      file=sys.stderr, flush=True)
        for d in plan.m["decisions"]:
            p = kept.get(d["id"])
            print("%s: %s" % (d["title"], p["choice_name"] if p else "not picked"), flush=True)
            for c in d["choices"]:
                e = said.get(d["id"], {}).get(c["c"])
                if e:
                    print("  comment on %s: %s" % (c["name"], one_line(e["text"])), flush=True)
        return EXIT_OK
    finally:
        plan.cleanup()


def cmd_serve(args):
    global SERVE_OWNER
    SERVE_OWNER = getattr(args, "owner", None)
    plan = Plan(args.manifest)
    try:
        ok = plan.validate()
        plan.report()
        if not ok:
            return EXIT_INVALID
        port = args.port if args.port is not None else plan.m.get("port", DEFAULT_PORT)
        if port and port_answers(port):
            print("COMPARE-CHOICES REFUSED: something already answers on port %d; stop it first or pass "
                  "--port." % port, flush=True)
            return EXIT_INVALID
        try:
            srv = make_server(plan, port)
        except OSError as e:
            emit("INVALID", "cannot listen on 127.0.0.1:%d: %s" % (port, e))
            return EXIT_INVALID
        load_picks(srv, plan)
        for name in ("SIGTERM", "SIGBREAK"):
            if hasattr(signal, name):
                try:
                    signal.signal(getattr(signal, name), _interrupt)
                except (ValueError, OSError):
                    pass
        with srv:
            url = "http://127.0.0.1:%d/" % srv.server_address[1]
            refused = []

            def announce():
                # The link is printed only once the running page answered it: a page that did not
                # is said in plain words and the server stops, so "ready" never reaches the user
                # with nothing to click. A status line that cannot be written (an
                # output that closed) also stops it: nobody can see the link, and a server left running
                # here would skip the cleanup in finally (Codex 20261107-204146-1e8890).
                try:
                    problem = page_answer_problem(srv)
                    if problem is None:
                        print("COMPARISON PAGE: %s   (Ctrl-C stops it)" % url, flush=True)
                        print("REVIEW (for a session checking the options; no pick controls): %sreview" % url, flush=True)
                        return
                    refused.append(problem)
                    print("COMPARE-CHOICES REFUSED: the comparison page did not answer at %s (%s), so it is not "
                          "up and there is no link to give." % (url, problem), flush=True)
                except Exception as e:
                    refused.append("the status line could not be written: %s: %s" % (type(e).__name__, e))
                finally:
                    if refused:
                        srv.shutdown()
            threading.Thread(target=announce, daemon=True).start()
            try:
                srv.serve_forever(poll_interval=0.3)
            except KeyboardInterrupt:
                pass
        return EXIT_INVALID if refused else EXIT_OK
    finally:
        plan.cleanup()
        if plan.tmp is not None:
            emit("stopped", "removed %s" % plan.tmp)


# --------------------------------------------------------------------------- selftest

def selftest():
    """In-process: a snapshot base, a keep / css / fragment manifest, the refusals that need no
    git, and the served bytes."""
    results = []

    def ok(cond, label):
        results.append((bool(cond), label))

    tmp = Path(tempfile.mkdtemp(prefix="compare-choices-selftest-"))
    try:
        site = tmp / "site"
        site.mkdir()
        page = ('<!doctype html><html><head><title>t</title></head><body>'
                '<div id="a"><div>in</div></div><p>KEEP-ME</p></body></html>')
        (site / "index.html").write_text(page, encoding="utf-8", newline="")
        (tmp / "f.html").write_text("<div id=\"a\">NEW</div>", encoding="utf-8")
        man = {"title": "Selftest", "id": "selftest", "base": {"snapshot_dir": "site"},
               "decisions": [{"id": "d", "title": "D", "why": "W", "pages": [{"name": "Home", "path": "/"}],
                              "choices": [{"c": "1", "kind": "keep"},
                                          {"c": "2", "kind": "css", "name": "C", "text": "t", "css": "p{x:1}"},
                                          {"c": "3", "kind": "fragment", "name": "F", "text": "t",
                                           "fragment_file": "f.html", "replace_id": "a"}]}]}

        def plan_for(m):
            p = tmp / "m.json"
            p.write_text(json.dumps(m), encoding="utf-8")
            pl = Plan(p)
            pl.validate()
            return pl
        pl = plan_for(man)
        ok(not pl.problems, "the selftest manifest validates")
        s, e, n = fragment_span(page, "a")
        ok(n == 1 and page[s:e] == '<div id="a"><div>in</div></div>', "fragment_span tracks nested depth")
        code, body, _t, _w = pl.serve_choice("d", "1", "/")
        t = body.decode("utf-8")
        i, j = t.find(HELPER_START), t.find(HELPER_END)
        t = t[:i] + t[j + len(HELPER_END):]
        g, h = t.find(GUARD_START), t.find(GUARD_END)
        ok(code == 200 and 0 < g < h and t[:g] + t[h + len(GUARD_END):] == page
           and t[:g].endswith("<head>"), "keep = the base bytes plus the helper, and the write guard first in <head>")
        ok(guard_offset('<!-- <head> --><!doctype html><html lang="en"><head id="h"><script>var s="<head>"</script>')
           == len('<!-- <head> --><!doctype html><html lang="en"><head id="h">')
           and guard_offset("<!doctype html><html><title>t</title>") == len("<!doctype html><html>")
           and guard_offset("<!DOCTYPE html><p>x") == len("<!DOCTYPE html>") and guard_offset("<p>x") == 0,
           "the guard goes after <head> (not a commented or quoted one), else <html>, else the doctype")
        ok(guard_offset("<!doctype html><html><title>A <head> example</title><script>x</script>")
           == len("<!doctype html><html>")
           and guard_offset("<html><textarea><head></textarea>") == len("<html>")
           and guard_offset("<!doctype html><script>var s = '<head>';</script>") == len("<!doctype html>")
           and guard_offset('<html data-x="a>b" lang=en><head>') == len('<html data-x="a>b" lang=en><head>')
           and guard_offset("\ufeff<!-- c --><!doctype html>\n<head>") == len("\ufeff<!-- c --><!doctype html>\n<head>")
           and guard_offset("<!--><head>") == len("<!--><head>") and guard_offset("\ufeff<p>") == 1
           and guard_offset("<!-- c --><p><head>") == 0,
           "a <head> in a title's or textarea's text, or in a script, is no start tag; a quoted '>' is no tag "
           "end; never before a doctype or a BOM")
        code, body, _t, _w = pl.serve_choice("d", "2", "/")
        ok(b"p{x:1}" in body and CSS_OPEN.encode() in body, "css choice carries its style")
        code, body, _t, _w = pl.serve_choice("d", "3", "/")
        ok(b"NEW" in body and b"<div>in</div>" not in body and b"KEEP-ME" in body, "fragment swapped")
        bad = json.loads(json.dumps(man))
        bad["decisions"][0]["choices"].reverse()
        ok(any("first choice must be kind keep" in p for p in plan_for(bad).problems), "keep-first refusal")
        bad = json.loads(json.dumps(man))
        bad["decisions"][0]["choices"][1]["text"] = " ".join(["w"] * (MAX_WORDS + 1))
        ok(any("over 60 words" in p for p in plan_for(bad).problems), "61-word refusal")
        good = json.loads(json.dumps(man))
        good["decisions"][0]["choices"][1]["text"] = " ".join(["w"] * MAX_WORDS)
        ok(not plan_for(good).problems, "60 words pass")
        page_html = pl.page().decode("utf-8")
        ok("Copy picks" in page_html and "http://" not in page_html and "https://" not in page_html,
           "the page carries Copy picks and no external URL")
        (site / "docs").mkdir()
        (site / "docs" / "index.html").write_text(page, encoding="utf-8", newline="")
        ok(resolve_ex(site, "/docs") == ((site / "docs" / "index.html").resolve(), True)
           and resolve_ex(site, "/docs/")[1] is False and resolve_ex(site, "/")[1] is False,
           "a directory path without its slash is flagged for the redirect, with it is not")
        code, _b, _t, where = pl.serve_choice("d", "1", "/docs")
        ok(code == REDIRECT_SLASH and where == "/v/d/1/docs/", "/v/d/1/docs answers 301 to /v/d/1/docs/")
        ok(url_problem("http://127.0.0.1:5173/") is None and url_problem("http://localhost:3000") is None
           and "loopback" in (url_problem("http://example.com:3000/") or "")
           and url_problem("http://127.0.0.1/") and url_problem("http://127.0.0.1:5173/app"),
           "url: a loopback origin with a port passes; another host, no port, a path are refused")
        ok(referrer_strippers('<meta name="referrer" content="no-referrer">') and
           referrer_strippers('<script referrerpolicy=strict-origin src=x>') and not
           referrer_strippers('<meta name="referrer" content="no-referrer-when-downgrade">'),
           "a path-stripping referrer policy is found; no-referrer-when-downgrade is not one")
        bad = json.loads(json.dumps(man))
        bad["decisions"] = 12
        pb = plan_for(bad)
        ok(pb.halt and pb.base is None and any("'decisions'" in p for p in pb.problems),
           "a container of the wrong shape halts before the base is frozen")
        bad = json.loads(json.dumps(man))
        bad["decisions"][0]["choices"][2]["replace_id"] = 123
        pb = plan_for(bad)
        ok(pb.halt and any("'replace_id' must be a string" in p for p in pb.problems),
           "a field of the wrong type is refused by name, and halts")
        bad = json.loads(json.dumps(man))
        bad["decisions"] = None
        pb = plan_for(bad)
        ok(pb.halt and pb.base is None and any("'decisions' must be a list" in p for p in pb.problems),
           "an explicit null container halts before the base is frozen")
        (tmp / "fold" / "docs").mkdir(parents=True)
        (tmp / "fold" / "docs" / "index.html").write_text(page, encoding="utf-8", newline="")
        fc = {"kind": "folder", "folder": str(tmp / "fold"), "map": {"/docs": "docs/index.html"}}
        ok(pl.locate(fc, "/docs")[2] is True and pl.locate(fc, "/docs/")[2] is False,
           "a map entry naming a directory's index is flagged for the slash redirect")
        ok(rewrite_js('import a from "/x.js";\nimport("/y.js");\nimport "./z.js";\nvar s = "/w.js";', "/v/d/2/")
           == 'import a from "/v/d/2/x.js";\nimport("/v/d/2/y.js");\nimport "./z.js";\nvar s = "/w.js";',
           "rewrite_js: root-absolute import specifiers into the choice; relative ones and strings stay")
        ok(untranspiled_entries('<script type="module" src="/src/main.tsx"></script><script type="text/babel" '
                                'src="a.jsx"></script><script src="/a.js"></script>') == ["/src/main.tsx"],
           "a .tsx module entry is found; a text/babel script and a .js entry are not")
        anc, res = ("http", "127.0.0.1", 8790), ("http", "127.0.0.1", 5173)

        def framed(policy):
            return framing_refused({"Content-Security-Policy": policy}, anc, res)
        ok(framed("frame-ancestors 'none'")[0] and framed("frame-ancestors 'self'")[0]
           and framed("frame-ancestors http://127.0.0.1:*") == ("", "") and framed("frame-ancestors *") == ("", "")
           and framed("frame-ancestors http://127.0.0.1:8790") == ("", "")
           and framed("frame-ancestors http://127.0.0.1:8791")[0]
           and framed("frame-ancestors 'unsafe-eval'") == ("", framed("frame-ancestors 'unsafe-eval'")[1])
           and framed("frame-ancestors 'unsafe-eval'")[1],
           "frame-ancestors: 'none', 'self' and another port refuse; 127.0.0.1:*, * and the port allow; "
           "an unknown keyword is unsure")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    for good_, label in results:
        print("  %s %s" % ("ok  " if good_ else "FAIL", label))
    passed = sum(1 for g, _ in results if g)
    print("SELFTEST %s %d/%d" % ("PASS" if passed == len(results) else "FAIL", passed, len(results)))
    return 0 if passed == len(results) else 1


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["--selftest"]:
        return selftest()
    ap = argparse.ArgumentParser(prog="compare-choices.py", description="One comparison page for an option run.")
    sub = ap.add_subparsers(dest="cmd")
    s = sub.add_parser("serve", help="serve the comparison page; its link is printed once the page answered")
    s.add_argument("manifest")
    s.add_argument("--port", type=int, default=None)
    s.add_argument("--owner", type=session_id_arg, default=None, metavar="SESSION_ID",
                   help="the session the picks go to (wins over CLAUDE_CODE_SESSION_ID); a terminal tab has none")
    c = sub.add_parser("check", help="validate the manifest (--live: and GET every URL)")
    c.add_argument("manifest")
    c.add_argument("--live", action="store_true")
    k = sub.add_parser("picks", help="print the user's picks, one line per decision")
    k.add_argument("manifest")
    try:
        args = ap.parse_args(argv)
    except SystemExit as e:
        return EXIT_USAGE if e.code else EXIT_OK
    if args.cmd == "serve":
        return cmd_serve(args)
    if args.cmd == "check":
        return cmd_check(args)
    if args.cmd == "picks":
        return cmd_picks(args)
    ap.print_usage()
    return EXIT_USAGE


if __name__ == "__main__":
    sys.exit(main())
