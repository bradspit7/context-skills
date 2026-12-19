#!/usr/bin/env python3
"""Deterministic fixtures test for upgrade-ledger.py (G#21).
Run: python test-upgrade-ledger.py
Targets the installed ~/.claude/upgrade-ledger.py (this repo ships it in scripts/), or the copy
LEDGER_UNDER_TEST names (point it at a repo copy to test an uninstalled change)."""
import os
import shutil
import sys
import tempfile
import types
from types import SimpleNamespace

# Assertion names/output stay ASCII, but reconfigure stdout so a stray glyph in a name
# never crashes the run on a cp1252 (Windows) console -- the ledger's main() does the same.
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
# Load the ledger by compiling its SOURCE fresh every run -- never
# via __pycache__. A mutation test that flips a single SAME-SIZE byte (e.g. %B -> %s) and restores
# within the same second leaves a stale .pyc whose mtime+size still matches the source, so importlib
# silently runs the MUTANT after the restore (cost a long false-red hunt, G#102 review round-2).
# Source compile+exec has no bytecode cache, so the runtime always reflects the bytes on disk.
# LEDGER_UNDER_TEST points the suite at a COPY, so a mutation harness never has to rewrite
# live production source -- a harness killed by a signal (a foreground timeout, SIGTERM) skips
# its finally-block restore and strands the mutation in the tree (G#438). Mirrors the
# EVIDENCE_UNDER_TEST override the coherence suite already uses.
_LEDGER = os.environ.get("LEDGER_UNDER_TEST") or os.path.join(os.path.expanduser("~"), ".claude", "upgrade-ledger.py")
ul = types.ModuleType("upgrade_ledger")
ul.__file__ = _LEDGER
with open(_LEDGER, encoding="utf-8") as _fh:
    exec(compile(_fh.read(), _LEDGER, "exec"), ul.__dict__)

passed = failed = 0
def ok(cond, name, detail=""):
    global passed, failed
    if cond:
        passed += 1; print("  PASS", name)
    else:
        failed += 1; print("  FAIL", name, detail)

def collector():
    lines = []
    return lines, lambda *a: lines.append(" ".join(str(x) for x in a))

TMP = tempfile.mkdtemp(prefix="upgrade-ledger-test-")
RUN = os.path.join(TMP, "run")            # stands in for ~/.claude/run/upgrade-nudge
FAKE_REPO = os.path.join(TMP, "repo")
LEDGER = os.path.join(FAKE_REPO, "upgrade-loop", "ledger")
os.makedirs(FAKE_REPO)
HOST = ul.hostname()

print("record:")
lines, out = collector()
rc = ul.do_record(SimpleNamespace(layer="nudge", status="filed-central",
                                  candidate="G#21", reason="a\treason\nwith breaks",
                                  session="sess-1"), base_dir=RUN, out=out)
ok(rc == 0, "valid record exits 0")
rows = ul.read_rows(os.path.join(RUN, "responses.log"))
ok(len(rows) == 1, "one row appended")
f = rows[0].split("\t")
ok(len(f) == 8, "row has 8 TSV fields", str(len(f)))
ok(f[3] == "sess-1" and f[4] == "nudge" and f[5] == "filed-central" and f[6] == "G#21",
   "session/layer/status/candidate fields correct", str(f))
ok("\t" not in f[7] and f[7] == "a reason with breaks", "reason sanitized (tabs/newlines -> spaces)", f[7])
_, out2 = collector()
ok(ul.do_record(SimpleNamespace(layer="nudge", status="bogus", candidate="-", reason="x",
                                session="-"), base_dir=RUN, out=out2) == 2, "bad status exits 2")
ok(ul.do_record(SimpleNamespace(layer="nudge", status="zero", candidate="-", reason="",
                                session="-"), base_dir=RUN, out=out2) == 2, "zero without reason exits 2")
ok(ul.do_record(SimpleNamespace(layer="orbit", status="zero", candidate="-", reason="r",
                                session="-"), base_dir=RUN, out=out2) == 2, "bad layer exits 2")
ok(len(ul.read_rows(os.path.join(RUN, "responses.log"))) == 1, "rejected records append nothing")

print("sync (merge-union, idempotent, truncation-safe):")
with open(os.path.join(RUN, "fires.log"), "w", encoding="utf-8") as fh:
    fh.write("2026-07-01T10:00:00-04:00\tC:\\P\\alpha\t3 file edits\tsA\n"
             "2026-07-02T11:00:00-04:00\tC:\\P\\beta\t5 file edits, a commit\tsB\n")
_, out3 = collector()
ok(ul.do_sync(FAKE_REPO, base_dir=RUN, out=out3) == 0, "first sync exits 0")
snap_fires = os.path.join(LEDGER, "%s-fires.tsv" % HOST)
ok(len(ul.read_rows(snap_fires)) == 2, "snapshot has both fire rows")
ok(ul.do_sync(FAKE_REPO, base_dir=RUN, out=out3) == 0 and len(ul.read_rows(snap_fires)) == 2,
   "second sync idempotent (still 2 rows)")
# truncation safety: live log loses a row; snapshot must keep it
with open(os.path.join(RUN, "fires.log"), "w", encoding="utf-8") as fh:
    fh.write("2026-07-02T11:00:00-04:00\tC:\\P\\beta\t5 file edits, a commit\tsB\n")
ul.do_sync(FAKE_REPO, base_dir=RUN, out=out3)
ok(len(ul.read_rows(snap_fires)) == 2, "truncated live log does NOT shrink the snapshot")
ok(ul.merge_union(["2026-01-02\tx", "2026-01-01\ty"], []) ==
   ["2026-01-01\ty", "2026-01-02\tx"], "merge_union sorts by leading timestamp")

print("report (joins, dedup, streaks, malformed):")
# fresh fixture world
shutil.rmtree(TMP); os.makedirs(LEDGER); os.makedirs(RUN)
FIRES = [
    "2026-07-01T10:00:00-04:00\tC:\\P\\alpha\t3 file edits\tsA",          # exact join
    "2026-07-01T12:00:00-04:00\tC:\\P\\beta\t4 file edits\tsB",           # fallback join
    "2026-07-01T14:00:00-04:00\tC:\\P\\gamma\t6 file edits\tsC",          # ambiguous (2 candidates)
    "2026-07-02T09:00:00-04:00\tC:\\P\\alpha\t9 file edits, a commit\tsD",# no response
    "2026-07-02T10:00:00-04:00\tC:\\P\\alpha\t12 file edits\tsE",         # no response (streak=2)
]
RESPONSES = [
    "2026-07-01T10:30:00-04:00\t%s\tC:\\other\\place\tsA\tnudge\tfiled-central\tG#21\tvia session id" % HOST,
    "2026-07-01T12:30:00-04:00\t%s\tC:\\P\\beta\t-\twrap\tzero\t-\tnothing found" % HOST,
    "2026-07-01T14:30:00-04:00\t%s\tC:\\P\\gamma\t-\tnudge\tzero\t-\tcand one" % HOST,
    "2026-07-01T15:00:00-04:00\t%s\tC:\\P\\gamma\t-\tmanual\tdedup-existing\tG#9\tcand two" % HOST,
    "2026-07-02T20:00:00-04:00\t%s\tC:\\P\\delta\t-\twrap\tfiled-project\tDELTA-#4\torphan wrap reflection" % HOST,
]
with open(os.path.join(LEDGER, "%s-fires.tsv" % HOST), "w", encoding="utf-8") as fh:
    fh.write("\n".join(FIRES[:3]) + "\nBADLINE\n")                    # snapshot: 3 fires + malformed
with open(os.path.join(RUN, "fires.log"), "w", encoding="utf-8") as fh:
    fh.write("\n".join(FIRES) + "\n")                                  # live: all 5 (overlap = dedup test)
with open(os.path.join(RUN, "responses.log"), "w", encoding="utf-8") as fh:
    fh.write("\n".join(RESPONSES) + "\n")
with open(os.path.join(FAKE_REPO, "HANDOFF.md"), "w", encoding="utf-8") as fh:
    fh.write("- **G#21** \U0001f7e2 open row\n- **G#9** ✅ done row\n")

fires, responses, malformed = ul.gather(FAKE_REPO, RUN, HOST)
ok(len(fires) == 5, "5 unique fires after live+snapshot dedup (not 8)", str(len(fires)))
ok(malformed == 1, "malformed snapshot line counted", str(malformed))
fires, matched, amb_resp = ul.join(fires, responses)
by_sess = {f["session"]: f["match"] for f in fires}
ok(by_sess["sA"] == "exact", "session join is exact (despite cwd mismatch)", str(by_sess))
ok(by_sess["sB"] == "fallback", "cwd+date fallback join", str(by_sess))
ok(by_sess["sC"] == "ambiguous", "two same-day candidates -> ambiguous, never force-matched", str(by_sess))
ok(by_sess["sD"] == "no-response" and by_sess["sE"] == "no-response", "unanswered fires -> no-response")
ok(len(responses) - len(matched) == 3, "orphan responses = 3 (2 ambiguous-unconsumed + 1 wrap)", str(len(responses) - len(matched)))
ok(len(amb_resp) == 2, "ambiguous-unconsumed responses tracked separately", str(len(amb_resp)))

lines, out4 = collector()
_leg_kw = {"legacy": True} if "legacy" in ul.build_report.__code__.co_varnames else {}
ul.build_report(FAKE_REPO, base_dir=RUN, host=HOST, out=out4, **_leg_kw)
text = "\n".join(lines)
alpha = [ln for ln in lines if ln.strip().startswith("alpha")]
ok(len(alpha) == 1 and alpha[0].split()[-1] == "2", "alpha trailing no-response streak = 2", alpha[0] if alpha else "-")
ok("filed-central=1" in text and "zero=2" in text, "status distribution rendered")
ok("G#21" in text and "docket-row-state=open" in text, "filed candidate doc-state = open (marker lookup)")
ok("G#9" in text and "docket-row-state=done" in text, "strengthened/dedup ref doc-state = done")
ok("malformed line(s) SKIPPED" in text, "malformed count surfaced, never silent")
ok("fires carrying a commit: 1" in text, "signal distribution counts commit fires")

print("two-pass join regression (live-smoke bug 2026-07-02):")
# Two same-cwd/same-day fires; ONE response whose session id belongs to the LATER fire.
# The earlier fire's fallback must NOT steal it: later=exact, earlier=no-response.
RF = [
    {"time": "2026-07-02T10:00:00-04:00", "host": HOST, "cwd": "C:\\P\\omega", "signal": "4 file edits", "session": "sX"},
    {"time": "2026-07-02T11:00:00-04:00", "host": HOST, "cwd": "C:\\P\\omega", "signal": "6 file edits", "session": "sY"},
]
RESP_ROWS = [{"time": "2026-07-02T12:00:00-04:00", "host": HOST, "cwd": "C:\\P\\omega", "session": "sY",
       "layer": "nudge", "status": "zero", "candidate": "-", "reason": "later session answered"}]
rf, rm, _ra = ul.join([dict(f) for f in RF], RESP_ROWS)
ok(rf[1]["match"] == "exact", "later fire takes its session-id response (exact)", str([f["match"] for f in rf]))
ok(rf[0]["match"] == "no-response", "earlier fire does NOT fallback-steal it", str(rf[0]["match"]))

print("fallback never borrows another session's id-carrying response (Codex review 20261215-015407-247de5):")
# A fire whose session never answered; a later same-cwd/same-day wrap from a DIFFERENT session id.
RF2 = [{"time": "2026-12-14T19:53:14-05:00", "host": HOST, "cwd": "C:\\P\\zeta", "signal": "5 file edits",
        "session": "sF"}]
RESP_ROWS2 = [{"time": "2026-12-14T21:24:26-05:00", "host": HOST, "cwd": "C:\\P\\zeta", "session": "sG",
        "layer": "wrap", "status": "zero", "candidate": "-", "reason": "another session's wrap"}]
rf2, rm2, _ra2 = ul.join([dict(f) for f in RF2], RESP_ROWS2)
ok(rf2[0]["match"] == "no-response" and not rm2,
   "a fire is not answered by another session's id-carrying wrap", str((rf2[0]["match"], rm2)))
# The other direction: an id-less (legacy) response still fallback-answers it.
RR3 = [dict(RESP_ROWS2[0], session="-")]
rf3, rm3, _ra3 = ul.join([dict(f) for f in RF2], RR3)
ok(rf3[0]["match"] == "fallback" and rm3 == {0},
   "an id-less response on the same cwd and day still answers it by fallback", str((rf3[0]["match"], rm3)))

print("docket_row_state edge:")
ok(ul.docket_row_state(FAKE_REPO, "G#404") == "absent", "unknown ref -> absent")

print("fleet fixes (boundary refs, same-second determinism, basename collision):")
with open(os.path.join(FAKE_REPO, "HANDOFF.md"), "w", encoding="utf-8") as fh:
    fh.write("- **G#21** ✅ shipped row mentioning G#17 too\n- **G#2** \U0001f7e2 open residual row\n")
ok(ul.docket_row_state(FAKE_REPO, "G#2") == "open", "G#2 does not substring-match the G#21 line above it")
ok(ul.docket_row_state(FAKE_REPO, "G#1") == "absent", "G#1 does not match G#17/G#21 (boundary)")
ok(ul.docket_row_state(FAKE_REPO, "G#21") == "done", "G#21 still matches its own row")

print("G#102 docket lookup -- roadmap.md is canonical since the T3 rotation (retired glyph U+274C):")
# resolved/retired/deprioritized rows live in roadmap.md, NOT HANDOFF.md. The pre-G#102
# handoff_row_state read only HANDOFF.md, so every rotated ref reported 'absent'.
with open(os.path.join(FAKE_REPO, "roadmap.md"), "w", encoding="utf-8") as fh:
    fh.write("- **G#500** \U0001f7e2 open candidate row\n"
             "- **G#501** ✅ 2026-07-12 resolved this era\n"
             "- **G#502** ❌ 2026-07-12 retired unbuilt\n"
             "- **G#503** ⏸ deprioritized row\n"
             "- **G#504** \U0001f7e1 in-progress candidate\n")
with open(os.path.join(FAKE_REPO, "HANDOFF.md"), "w", encoding="utf-8") as fh:
    fh.write("- top-3 pointer: **G#500** \U0001f7e2 open\n- **G#601** ✅ handoff-only done row\n")
ok(ul.docket_row_state(FAKE_REPO, "G#501") == "done", "resolved roadmap row -> done (pre-G#102 read 'absent')")
ok(ul.docket_row_state(FAKE_REPO, "G#502") == "retired", "retired roadmap row (U+274C) -> retired")
ok(ul.docket_row_state(FAKE_REPO, "G#503") == "deferred", "deprioritized roadmap row -> deferred")
ok(ul.docket_row_state(FAKE_REPO, "G#504") == "directed", "yellow-circle roadmap row -> directed")
ok(ul.docket_row_state(FAKE_REPO, "G#500") == "open", "open roadmap row -> open (roadmap searched first)")
ok(ul.docket_row_state(FAKE_REPO, "G#601") == "done", "ref only in HANDOFF leader rows -> found via fallback doc")
ok(ul.docket_row_state(FAKE_REPO, "G#999") == "absent", "ref in neither doc -> absent")

# leader-vs-prose (the real-repo bug): a ref mentioned in ANOTHER row's prose is not its
# state, and an inline sub-marker in a row's prose never overrides the LEADING glyph (G#84).
with open(os.path.join(FAKE_REPO, "roadmap.md"), "w", encoding="utf-8") as fh:
    fh.write("- **G#700** \U0001f7e1 in-progress row whose prose refers to G#701's WHETHER\n"
             "- **G#701** ⏸ deprioritized -- its own row is the authority\n"
             "- **G#702** \U0001f7e2 open row whose prose says: fixed ✅ and retired ❌ earlier work\n")
ok(ul.docket_row_state(FAKE_REPO, "G#701") == "deferred",
   "ref's OWN deferred row wins over a directed row that mentions it in prose (was misread directed)")
ok(ul.docket_row_state(FAKE_REPO, "G#702") == "open",
   "leading open glyph wins over inline done/retired sub-markers in the same row's prose")

# F5: cover the FULL documented status-marker grammar, not just the current roadmap corpus.
with open(os.path.join(FAKE_REPO, "roadmap.md"), "w", encoding="utf-8") as fh:
    fh.write("- **G#800** \U0001f534 high-priority row\n"       # red circle
             "- **G#801** ⛔ dropped row\n"                 # no-entry
             "- **G#802** \U0001f4c5 scheduled row\n")          # calendar
ok(ul.docket_row_state(FAKE_REPO, "G#800") == "high", "red-circle -> high (documented grammar, not in corpus)")
ok(ul.docket_row_state(FAKE_REPO, "G#801") == "dropped", "no-entry -> dropped")
ok(ul.docket_row_state(FAKE_REPO, "G#802") == "scheduled", "calendar -> scheduled")

same_sec = ["2026-07-02T10:00:00-04:00\tzz", "2026-07-02T10:00:00-04:00\taa"]
ok(ul.merge_union(same_sec, []) == ul.merge_union(list(reversed(same_sec)), []) ==
   ["2026-07-02T10:00:00-04:00\taa", "2026-07-02T10:00:00-04:00\tzz"],
   "same-second rows sort deterministically (full-line lexical)")
labels = ul.project_labels(["c:/one/web", "c:/two/web", "c:/three/site"])
ok(labels["c:/three/site"] == "site" and labels["c:/one/web"] == "one/web" and labels["c:/two/web"] == "two/web",
   "shared basenames disambiguated with parent segment", str(labels))

print("response-epoch segmentation (G#22 decision 2026-07-05: the 5% headline conflated")
print("pre-write-path fires with ignored ones; the report must segment, ae58b6d = epoch):")
shutil.rmtree(TMP); os.makedirs(LEDGER); os.makedirs(RUN)
EPOCH_FIRES = [
    "2026-06-20T10:00:00-04:00\tC:\\P\\alpha\t3 file edits\te1",   # pre (no write-path existed)
    "2026-07-02T11:00:00-04:00\tC:\\P\\alpha\t4 file edits\te2",   # transition day (mixed capability)
    "2026-07-02T20:00:00-04:00\tC:\\P\\alpha\t5 file edits\te3",   # transition day
    "2026-07-04T10:00:00-04:00\tC:\\P\\alpha\t6 file edits\te4",   # response-capable
]
with open(os.path.join(RUN, "fires.log"), "w", encoding="utf-8") as fh:
    fh.write("\n".join(EPOCH_FIRES) + "\n")
open(os.path.join(RUN, "responses.log"), "w", encoding="utf-8").close()
lines, out5 = collector()
ul.build_report(FAKE_REPO, base_dir=RUN, host=HOST, out=out5)
text = "\n".join(lines)
ok("pre=1" in text and "transition-day=2" in text and "response-capable=1" in text,
   "headline segments fires pre / transition-day / response-capable", text[:300])
seg = [ln for ln in lines if "response-capable" in ln]
ok(seg and "2026-07-02" in seg[0], "segmentation line names the epoch date", seg[0] if seg else "-")
ok(ul.RESPONSE_EPOCH == "2026-07-02", "epoch is a named constant, not a magic literal")

print("G#102 event write-path (candidate lifecycle -- separate from responses; enforces its contract):")
# Spec 2.5 rewrote this block in place: `event` takes a repo-qualified id and an explicit --owner
# (never the cwd), and writes only confirmed/recurrence/retracted -- a deploy is derived from an `Upgrade:`
# commit trailer. What the old block protected is kept: a 9-field row, the project namespace in
# field 2 (F1 -- now PROVEN to be the owner rather than merely non-empty), microsecond stamps
# (F4), sanitised free text, and every single-id reject (F2). The deployed-contract rejects are
# replaced by the stronger claim that a hand-typed deploy is refused outright (the contract now
# lives in the derived trailer deploy: mechanism, commit and sentence are always present).
shutil.rmtree(TMP, ignore_errors=True); os.makedirs(LEDGER); os.makedirs(RUN)
PARENT = os.path.join(TMP, "projects")
os.makedirs(os.path.join(PARENT, "proj")); os.makedirs(os.path.join(PARENT, "elsewhere"))
_prev_cwd = os.getcwd()
os.chdir(os.path.join(PARENT, "elsewhere"))     # a cwd-stamped row would name THIS project
lines, oute = collector()
rc = ul.do_event(SimpleNamespace(candidate="proj:G#102", event="recurrence", mechanism_key="docket-lookup",
                                 evidence_ref="wf_seen", commit="abc1234",
                                 success_signal="no recurrence", note="a\tnote\nwith breaks",
                                 owner="proj", projects_parent=PARENT, incident_date=None),
                 base_dir=RUN, out=oute)
os.chdir(_prev_cwd)
ok(rc == 0, "valid recurrence event exits 0")
erows = ul.read_rows(os.path.join(RUN, "events.log"))
ok(len(erows) == 1, "one event row appended")
ef = erows[0].split("\t") if erows else [""] * 9
ok(len(ef) == 9, "event row has 9 TSV fields (incl. project -- F1)", str(len(ef)))
ok(ef[2] == "G#102" and ef[3] == "recurrence" and ef[4] == "docket-lookup" and ef[5] == "wf_seen",
   "candidate/event/mechanism-key/evidence-ref fields correct", str(ef))
ok(ef[1] == os.path.join(PARENT, "proj") and ul.norm_cwd(ef[1]) != ul.norm_cwd(os.path.join(PARENT, "elsewhere")),
   "field 2 is the resolved --owner path, never the cwd (F1, spec 2.5)", ef[1])
ok("." in ef[0], "timestamp carries microsecond precision (F4)", ef[0])
ok("\t" not in ef[8] and ef[8] == "a note with breaks", "note sanitized (tabs/newlines -> spaces)", ef[8])
# F2 -- write-path enforces its own contract (each rejects with exit 2, appends nothing)
_, oute2 = collector()
def rej(**kw):
    base = dict(candidate="proj:G#7", event="recurrence", mechanism_key="-", evidence_ref="-",
                commit="-", success_signal="-", note="", owner="proj", projects_parent=PARENT,
                incident_date=None)
    base.update(kw)
    return ul.do_event(SimpleNamespace(**base), base_dir=RUN, out=oute2)
ok(rej(event="bogus") == 2, "bad event exits 2")
ok(rej(candidate="proj:G#7,G#8", event="confirmed", mechanism_key="k", commit="c1234567",
       evidence_ref="r", note="n") == 2,
   "comma-list candidate rejected (one candidate per lifecycle event -- F2)")
ok(rej(candidate="proj:G#60-G#66", note="n") == 2, "range candidate rejected (F2 / one-kernel-per-ID)")
ok(rej(candidate="proj:-", note="n") == 2, "empty candidate rejected")
ok(rej(candidate="notanid", note="n") == 2, "unqualified candidate rejected (<project>:<id> required)")
ok(rej(event="deployed", mechanism_key="k", commit="c1234567", success_signal="s") == 2,
   "deployed is not writable -- built is derived from an Upgrade: trailer (spec 2.5)")
ok(rej(event="recurrence") == 2, "recurrence WITHOUT evidence/note rejected (a recurrence claim needs evidence -- F2)")
ok(rej(event="recurrence", note="saw it recur in wf_x") == 0, "recurrence WITH a substantive note accepted")
ok(rej(event="observed", note="saw it recur in wf_x") == 2,
   "observed is refused even WITH a note (it was written for a catch AND a recurrence)")
ok(len(ul.read_rows(os.path.join(RUN, "events.log"))) == 2, "rejected events appended nothing (2 accepted recurrence)")

# G#512: 'confirmed' carries the deploy's identity AND says what actually happened.
# Each reject omits exactly ONE required field, so a dropped requirement fails exactly
# one of these rather than the whole block.
_cbase = dict(event="confirmed", mechanism_key="k", commit="c1234567",
              evidence_ref="wf_x", note="the lint caught two unanchored needles")
ok(rej(**dict(_cbase, mechanism_key="-")) == 2, "confirmed WITHOUT --mechanism-key rejected")
ok(rej(**dict(_cbase, commit="-")) == 2, "confirmed WITHOUT --commit rejected")
ok(rej(**dict(_cbase, evidence_ref="-")) == 2, "confirmed WITHOUT --evidence-ref rejected")
ok(rej(**dict(_cbase, note="")) == 2,
   "confirmed WITHOUT --note rejected (a green suite is not evidence of benefit)")
ok(len(ul.read_rows(os.path.join(RUN, "events.log"))) == 2,
   "the four rejected confirmed events appended nothing")

print("G#102 event_status derivation (the efficacy contract):")
def _ev(t, name, mech="-", commit="-", evref="-"):
    return {"time": t, "candidate": "G#X", "event": name, "mechanism_key": mech,
            "evidence_ref": evref, "commit": commit, "success_signal": "-", "note": "-"}
ok(ul.event_status([_ev("2026-07-10", "filed"), _ev("2026-07-11", "deployed")]) == "deployed-awaiting-evidence",
   "filed -> deployed = deployed-awaiting-evidence")
ok(ul.event_status([_ev("2026-07-10", "filed"), _ev("2026-07-11", "deployed"), _ev("2026-07-20", "observed")])
   == "RECURRENCE-AFTER-DEPLOY (mechanism ineffective)", "observed AFTER deploy = recurrence (legacy name)")
ok(ul.event_status([_ev("2026-07-10", "filed"), _ev("2026-07-11", "deployed"), _ev("2026-07-20", "recurrence")])
   == "RECURRENCE-AFTER-DEPLOY (mechanism ineffective)", "recurrence AFTER deploy = recurrence")
ok(ul.event_status([_ev("2026-07-10", "observed"), _ev("2026-07-11", "deployed")]) == "deployed-awaiting-evidence",
   "observed BEFORE deploy is an early sighting, not a recurrence")
ok(ul.event_status([_ev("2026-07-11", "deployed"), _ev("2026-07-20", "rolled-back")])
   == "rolled-back (mechanism ineffective)", "rolled-back after deploy = ineffective")
ok(ul.event_status([_ev("2026-07-10", "filed"), _ev("2026-07-12", "rolled-back")]) == "rolled-back",
   "rolled-back with NO prior deploy = plain rolled-back (nothing was deployed to be ineffective)")
ok(ul.event_status([_ev("2026-07-10", "filed"), _ev("2026-07-11", "deployed"), _ev("2026-07-30", "retired")])
   == "retired", "retired wins as terminal close even after a deploy")
ok(ul.event_status([_ev("2026-07-10", "filed")]) == "filed", "no deploy -> last event name")
ok(ul.event_status([]) == "-", "empty -> dash")

# G#512 confirmed (the POSITIVE efficacy path). Discriminating mutations these pin --
# each makes exactly the named case(s) fail and leaves the rest green:
#   M1  drop --evidence-ref from the 'confirmed' required list in do_event   -> reject case 2
#   M2  in deploy_matches, return True when mechanism_key is "-"             -> case (g)
#   M3  in commits_match, return a == b only (drop prefix tolerance)         -> case (h)
#   M4  move the 'confirmed' branch ABOVE the observed/rolled-back branches  -> case (e)
#   M5  put the UNBOUND-CONFIRMED branch after `return names[-1]`            -> case (d)
#   M6  revert gather_events' sort key to e["time"] alone                    -> case (i)
print("G#512 confirmed: the positive-efficacy path (six transitions):")
_K, _C = "docket-lookup", "5e2b345"
ok(ul.event_status([_ev("2026-08-01", "deployed", _K, _C)]) == "deployed-awaiting-evidence",
   "(a) deploy alone still reads deployed-awaiting-evidence")
ok(ul.event_status([_ev("2026-08-01", "deployed", _K, _C),
                    _ev("2026-08-05", "confirmed", _K, _C, "wf_x")])
   == "confirmed (benefit observed)",
   "(b) confirmed matching the deploy's mechanism AND commit = benefit observed")
ok(ul.event_status([_ev("2026-08-01", "deployed", _K, _C),
                    _ev("2026-08-05", "confirmed", "other-mech", _C, "wf_x")])
   == "deployed-awaiting-evidence",
   "(c) confirmed naming a DIFFERENT mechanism does not bind -- benefit not established")
ok(ul.event_status([_ev("2026-08-01", "deployed", _K, _C),
                    _ev("2026-08-05", "confirmed", _K, "9999999", "wf_x")])
   == "deployed-awaiting-evidence",
   "(c2) confirmed naming a DIFFERENT commit does not bind")
ok(ul.event_status([_ev("2026-08-01", "filed"),
                    _ev("2026-08-05", "confirmed", _K, _C, "wf_x")])
   == "UNBOUND-CONFIRMED (no matching deploy)",
   "(d) confirmed with NO preceding deploy reads UNBOUND, never a silent last-event-name")
ok(ul.event_status([_ev("2026-08-01", "deployed", _K, _C),
                    _ev("2026-08-05", "confirmed", _K, _C, "wf_x"),
                    _ev("2026-08-09", "observed")])
   == "RECURRENCE-AFTER-DEPLOY (mechanism ineffective)",
   "(e) a recurrence AFTER the deploy WINS over a recorded benefit")
ok(ul.event_status([_ev("2026-08-01", "deployed", _K, _C),
                    _ev("2026-08-05", "confirmed", _K, _C, "wf_x"),
                    _ev("2026-08-09", "rolled-back", evref="wf_y"),
                    _ev("2026-08-12", "deployed", _K, "abcdef1")])
   == "deployed-awaiting-evidence",
   "(f) re-deploy after a failure starts a fresh window -- the earlier benefit does NOT carry")
ok(ul.event_status([_ev("2026-08-01", "deployed"),
                    _ev("2026-08-05", "confirmed")]) == "deployed-awaiting-evidence",
   "(g) a '-' mechanism/commit on BOTH sides must NOT match (the fixture-default trap)")
ok(ul.event_status([_ev("2026-08-01", "deployed", "-", "abc1234"),
                    _ev("2026-08-05", "confirmed", "-", "abc1234", "wf_x")])
   == "deployed-awaiting-evidence",
   "(g2) a '-' MECHANISM refuses even when the commits match -- isolates the mechanism "
   "guard, which (g) cannot reach because commits_match refuses '-' first (G#416)")
ok(ul.event_status([_ev("2026-08-01", "deployed", _K, "163236f"),
                    _ev("2026-08-05", "confirmed", _K, "163236f1a2b3c4d5", "wf_x")])
   == "confirmed (benefit observed)",
   "(h) a full sha CONFIRMS a short-sha deploy (corpus deploys all carry short shas)")
ok(ul.commits_match("163236f", "163236f1a2b3") and not ul.commits_match("-", "-")
   and not ul.commits_match("abc", "abc"),
   "commits_match: prefix-tolerant, never matches '-' or a <7-char stub")

print("G#102 F4 ordering: a distinct-microsecond observed-BEFORE-deploy is NOT a recurrence:")
shutil.rmtree(TMP, ignore_errors=True); os.makedirs(LEDGER); os.makedirs(RUN)
ORD = [
    "2026-07-12T10:00:00.100000-04:00\tC:\\P\\proj\tG#9\tobserved\t-\t-\t-\t-\tearly sighting",
    "2026-07-12T10:00:00.200000-04:00\tC:\\P\\proj\tG#9\tdeployed\tk\t-\tabc\tsig\t-",
]
with open(os.path.join(RUN, "events.log"), "w", encoding="utf-8") as fh:
    fh.write("\n".join(ORD) + "\n")
oevs, _ = ul.gather_events(FAKE_REPO, RUN, HOST)
ok([e["event"] for e in oevs] == ["observed", "deployed"], "microsecond order preserved (observed then deployed)")
ok(ul.event_status(oevs) == "deployed-awaiting-evidence", "observed-before-deploy is NOT a recurrence (F4)")

# G#512 (i): SAME-microsecond ordering. Windows clock granularity puts two back-to-back
# do_event calls into ONE microsecond, and the pre-fix sort then fell through to the whole
# row's lexical order -- which puts "confirmed" BEFORE "deployed", leaving `after` empty so
# a genuinely bound confirmation read deployed-awaiting-evidence. Measured as a FLAKY suite
# (run 1 red, run 2 green) the hour `confirmed` was added: it is the first event name that
# sorts below "deployed". These rows share a timestamp deliberately -- the tie-break must
# come from EVENTS order, not the alphabet.
_same_rows = [
    '2026-08-20T10:00:00.500000-04:00\tC:\\P\\proj\tG#9\tconfirmed\tk\tref\tabc1234\t-\tit caught one',
    '2026-08-20T10:00:00.500000-04:00\tC:\\P\\proj\tG#9\tdeployed\tk\t-\tabc1234\tsig\t-',
]
with open(os.path.join(RUN, "events.log"), "w", encoding="utf-8") as fh:
    fh.write("\n".join(_same_rows) + "\n")
_sevs, _smal = ul.gather_events(FAKE_REPO, RUN, HOST)
ok(_smal == 0 and len(_sevs) == 2, "(i0) both same-timestamp rows parsed",
   "%d rows, %d malformed" % (len(_sevs), _smal))
ok([e["event"] for e in _sevs] == ["deployed", "confirmed"],
   "(i) same-microsecond rows tie-break by LIFECYCLE order, not the alphabet",
   str([e["event"] for e in _sevs]))
ok(ul.event_status(_sevs) == "confirmed (benefit observed)",
   "(i2) a same-microsecond deploy+confirm still binds (the flake this fixes)")

print("G#102 F1 cross-project: the same G# in two projects stays two lifecycles:")
XP = [
    "2026-07-12T09:00:00.000001-04:00\tC:\\P\\epsilon\tG#7\tdeployed\tk\t-\tc1\tsig1\t-",
    "2026-07-12T09:00:00.000002-04:00\tC:\\P\\central\tG#7\tdeployed\tk\t-\tc2\tsig2\t-",
]
with open(os.path.join(RUN, "events.log"), "w", encoding="utf-8") as fh:
    fh.write("\n".join(XP) + "\n")
xevs, _ = ul.gather_events(FAKE_REPO, RUN, HOST)
byproj = {}
for e in xevs:
    byproj.setdefault((ul.norm_cwd(e["project"]), e["candidate"]), []).append(e)
ok(len(byproj) == 2, "two projects' G#7 form two distinct lifecycles, not one (F1)", str(sorted(byproj)))

print("G#102 events ride the sync loop, gather dedups + counts malformed, report renders project + evidence:")
_, outs = collector()
ok(ul.do_sync(FAKE_REPO, base_dir=RUN, out=outs) == 0, "sync with an events.log exits 0")
snap_events = os.path.join(LEDGER, "%s-events.tsv" % HOST)
ok(len(ul.read_rows(snap_events)) == 2, "events snapshot created by --sync")
with open(snap_events, "a", encoding="utf-8") as fh:
    fh.write("BADEVENTLINE\n")                                     # malformed must be counted, not silent
gev, gmal = ul.gather_events(FAKE_REPO, RUN, HOST)
ok(len(gev) == 2 and gmal == 1, "gather_events dedups live+snapshot and counts malformed", "%d/%d" % (len(gev), gmal))
linesr, outr = collector()
ul.build_report(FAKE_REPO, base_dir=RUN, host=HOST, out=outr)
rtext = "\n".join(linesr)
ok("candidate lifecycle" in rtext and "deployed-awaiting-evidence" in rtext,
   "report renders the candidate-lifecycle section with the derived status", rtext[-400:])
ok("epsilon:G#7" in rtext and "central:G#7" in rtext, "report labels each lifecycle by (project, candidate) (F1)", rtext[-400:])
ok("success-signal=sig1" in rtext or "success-signal=sig2" in rtext, "report surfaces the deploy success signal (F2)")
ok("malformed event line(s) SKIPPED" in rtext, "malformed event count surfaced in the report, never silent")

print("G#102 F6 commit_count matches a ref in the commit BODY, not just the subject:")
import subprocess as _sp
GITREPO = os.path.join(TMP, "gitrepo"); os.makedirs(GITREPO)
def _git(*a):
    return _sp.run(["git", "-C", GITREPO, *a], capture_output=True, text=True, encoding="utf-8", errors="replace")
if _git("init", "-q").returncode == 0:
    _git("config", "user.email", "t@t"); _git("config", "user.name", "t")
    with open(os.path.join(GITREPO, "f.txt"), "w") as fh:
        fh.write("x")
    _git("add", "-A")
    _cm = _git("commit", "-q", "-m", "subject line with no ref\n\nthe body mentions G#103 and G#10 here")
    _raw = _sp.run(["git","-C",GITREPO,"log","-z","--fixed-strings","--grep","G#103","--format=%H%x1f%B"],
                   capture_output=True, text=True, encoding="utf-8", errors="replace")
    _git("commit", "-q", "-m", "subject line with no ref\n\nthe body mentions G#103 and G#10 here")
    ok(ul.commit_count(GITREPO, "G#103") == 1, "commit_count finds a ref that appears ONLY in the body (F6)")
    ok(ul.commit_count(GITREPO, "G#10") == 1, "boundary-safe on the full message (G#10 != G#103)")
    ok(ul.commit_count(GITREPO, "G#999") == 0, "absent ref -> 0")
else:
    ok(True, "F6 commit_count test SKIPPED (git unavailable in this env)")

# ---------------------------------------------------------------------------
# G#112 -- per host x project first-response windowing of the no-response streak.
#
# Both directions (G#59): a pre-instrumentation stretch must be EXCLUDED from the
# streak (rejects-bad), and a pair that has NEVER responded must keep every fire and
# be MARKED (accepts-good for the trap -- windowing at a nonexistent first response
# would empty that project's window and print the worst rubber-stamper as clean).
print("\nG#112 per-pair first-response windowing:")

def _fire(t, cwd, match, host=HOST):
    return {"time": t, "host": host, "cwd": cwd, "signal": "s", "session": "x", "match": match}

def _resp(t, cwd, host=HOST):
    return {"time": t, "host": host, "cwd": cwd, "session": "x",
            "layer": "nudge", "status": "filed-central", "candidate": "G#1", "reason": "r"}

WIRED = "C:/proj/wired"        # first response 2026-07-05
NEVER = "C:/proj/never"        # no response, ever

# The shape of the artifact measured in one project: a long pre-instrumentation no-response run,
# then a wired window that is almost entirely answered.
_pre = [_fire("2026-07-03T09:00:00-04:00", WIRED, "no-response"),
        _fire("2026-07-04T09:00:00-04:00", WIRED, "no-response"),
        _fire("2026-07-04T18:00:00-04:00", WIRED, "no-response")]
_post = [_fire("2026-07-05T09:00:00-04:00", WIRED, "exact"),
         _fire("2026-07-06T09:00:00-04:00", WIRED, "exact"),
         _fire("2026-07-07T09:00:00-04:00", WIRED, "no-response")]
_responses = [_resp("2026-07-05T09:30:00-04:00", WIRED)]

epochs = ul.first_response_epochs(_responses)
ok(epochs.get((HOST, ul.norm_cwd(WIRED))) == "2026-07-05",
   "first_response_epochs keys on (host, project) and takes the EARLIEST response DATE")
ok(ul.first_response_epochs([]) == {}, "no responses -> no epochs (never guesses a boundary)")
# The boundary must be a DATE, not the response instant: the 09:00 fire below is answered by
# the 09:30 response, so an instant-granular window would drop the first PROOF of instrumentation.
ok(len(epochs[(HOST, ul.norm_cwd(WIRED))]) == 10,
   "the boundary is date-granular, so the fire its own first response answered survives")

# Every list index below is guarded: a mutant that empties one of these lists must produce a
# FAIL, never an IndexError. A propagating exception is indistinguishable from a crashed mutant
# to a harness reading exit codes, and it also aborts the remaining assertions in this block.
def _row(lines_, prefix):
    m = [l for l in lines_ if l.strip().startswith(prefix)]
    return (m[0] if len(m) == 1 else "")

def _col(line, i):
    f = line.split()
    return f[i] if line and -len(f) <= i < len(f) else "<none>"

lines, out = collector()
ul.per_project_table(_pre + _post, "hdr", out, epochs=epochs)
_w = _row(lines, "wired")
ok(_w != "", "windowed table prints the wired project once", str(lines))
# 3 pre-instrumentation fires excluded, leaving 3.
ok(_col(_w, 1) == "3", "pre-instrumentation fires are excluded from the count", _w)
ok(_col(_w, -1) == "2026-07-05",
   "the boundary is PRINTED beside the streak, never quoted without it", _w)
ok("*" not in _w, "a pair WITH a recorded response is not marked as a fallback", _w)

# RED-vs-unwindowed control: the same fires with epochs=None must show the artifact.
# Without this arm the assertions above could pass against a table that never windowed.
lines_u, out_u = collector()
ul.per_project_table(_pre + _post, "hdr", out_u, epochs=None)
_wu = _row(lines_u, "wired")
ok(_col(_wu, 1) == "6",
   "control: unwindowed, the SAME fires read 6 fires (the artifact the windowing removes)", _wu)

# THE STREAK ITSELF must discriminate, and the fixture above does NOT test that: a streak counts
# from the END, so pre-window fires cannot change it unless the post-window fires are ALSO
# unanswered. That is exactly the measured project's shape (a reported 10-fire streak that was
# mostly pre-instrumentation), so it needs its own fixture -- an earlier version asserted
# "streak is 1, not 4" when an unwindowed run also reports 1, i.e. it was true and tested
# nothing (G#416).
_streak_fires = [_fire("2026-07-03T09:00:00-04:00", WIRED, "no-response"),
                 _fire("2026-07-04T09:00:00-04:00", WIRED, "no-response"),
                 _fire("2026-07-04T18:00:00-04:00", WIRED, "no-response"),
                 _fire("2026-07-06T09:00:00-04:00", WIRED, "no-response"),
                 _fire("2026-07-07T09:00:00-04:00", WIRED, "no-response")]
lines_s, out_s = collector()
ul.per_project_table(_streak_fires, "hdr", out_s, epochs=epochs)
_ws = _row(lines_s, "wired")
lines_su, out_su = collector()
ul.per_project_table(_streak_fires, "hdr", out_su, epochs=None)
_wsu = _row(lines_su, "wired")
ok(_col(_ws, -2) == "2", "windowed streak counts only the capable window (2)", _ws)
ok(_col(_wsu, -1) == "5", "control: unwindowed, the SAME fires report a streak of 5", _wsu)

# THE TRAP: a project that has never responded keeps every fire and is MARKED.
_never = [_fire("2026-07-10T09:00:00-04:00", NEVER, "no-response"),
          _fire("2026-07-11T09:00:00-04:00", NEVER, "no-response")]
lines2, out2 = collector()
ul.per_project_table(_never, "hdr", out2, epochs=epochs)
_nv = _row(lines2, "never")
ok(_nv != "" and "*" in _nv,
   "a never-responded project is still PRESENT and is marked with *", str(lines2))
ok(_col(_nv, -2) == "2",
   "its streak is NOT suppressed by the missing epoch", _nv)
ok(any("worst case, not a clean one" in l for l in lines2),
   "the legend explains the * rather than leaving a bare glyph")
# The fallback must never NARROW the window either -- both fires survive.
ok(_col(_nv, 1) == "2", "the fallback keeps every fire (no silent narrowing)", _nv)

# A second host for the same project is windowed independently.
_two = [_fire("2026-07-03T09:00:00-04:00", WIRED, "no-response", host="OtherHost"),
        _fire("2026-07-06T09:00:00-04:00", WIRED, "exact")]
ok(ul.first_response_epochs([_resp("2026-07-05T09:30:00-04:00", WIRED),
                             _resp("2026-07-02T09:00:00-04:00", WIRED, host="OtherHost")]) ==
   {(HOST, ul.norm_cwd(WIRED)): "2026-07-05",
    ("OtherHost", ul.norm_cwd(WIRED)): "2026-07-02"},
   "the same project on two hosts gets two independent boundaries")

# The unwindowed (context) table keeps its original shape -- no 'since' column.
lines3, out3 = collector()
ul.per_project_table(_pre, "hdr", out3)
ok(not any("since (window)" in l for l in lines3),
   "the ALL-fires context table is unchanged (no window column)")

# --- G#512 full path: do_event -> gather_events -> build_report, isolated world ------
print("G#512 full path (write -> gather -> report) on a fresh fixture world:")
TMP2 = tempfile.mkdtemp(prefix="upgrade-ledger-g512-")
RUN2 = os.path.join(TMP2, "run")
REPO2 = os.path.join(TMP2, "repo")
PARENT2 = os.path.join(TMP2, "projects")
os.makedirs(os.path.join(REPO2, "upgrade-loop", "ledger"))
os.makedirs(os.path.join(PARENT2, "central"))
_, out512 = collector()
_k2, _c2 = "vacuity-lint", "163236f"
# The deploy is a LEGACY row (spec 2.5 made `deployed` read-only: new deploys are derived from
# Upgrade: trailers). The confirmation is written through do_event with an explicit --owner, so
# this is also the proof that a new confirmation binds to a legacy deploy of the same project.
os.makedirs(RUN2)
with open(os.path.join(RUN2, "events.log"), "w", encoding="utf-8") as fh:
    fh.write("2026-08-01T10:00:00.000001-04:00\t%s\tG#452\tdeployed\t%s\t-\t%s\t"
             "a digit-leading needle lands unanchored\t-\n" % (os.path.join(PARENT2, "central"), _k2, _c2))
ok(len(ul.read_rows(os.path.join(RUN2, "events.log"))) == 1, "fresh world: legacy deploy row present")
ok(ul.do_event(SimpleNamespace(candidate="central:G#452", event="confirmed", mechanism_key=_k2,
                               evidence_ref="tests/lint-vacuous-case-compare.py",
                               commit=_c2, success_signal="-",
                               note="caught two unanchored needles written hours earlier",
                               owner="central", projects_parent=PARENT2, incident_date=None),
               base_dir=RUN2, out=out512) == 0,
   "fresh world: a complete confirmed is ACCEPTED (accepts-good, not only rejects-bad)")
_ev512, _mal512 = ul.gather_events(REPO2, RUN2, HOST)
ok(len(_ev512) == 2 and _mal512 == 0, "fresh world: both rows gathered", "%d/%d" % (len(_ev512), _mal512))
ok(ul.event_status(_ev512) == "confirmed (benefit observed)",
   "fresh world: the WRITTEN rows derive to confirmed (not just hand-built dicts)")
_lines512, _out512r = collector()
ul.build_report(REPO2, base_dir=RUN2, host=HOST, out=_out512r)
_r512 = "\n".join(_lines512)
ok("confirmed (benefit observed)" in _r512, "report renders the confirmed status", _r512[-300:])
ok("confirmed: tests/lint-vacuous-case-compare.py" in _r512,
   "report surfaces the benefit EVIDENCE REF, not just the status", _r512[-300:])
ok("confirmed (benefit observed)=1" in _r512,
   "report tallies confirmed separately from awaiting (G#512's own ask)", _r512[-300:])
shutil.rmtree(TMP2, ignore_errors=True)

shutil.rmtree(TMP, ignore_errors=True)
print("\n%d passed, %d failed" % (passed, failed))
sys.exit(1 if failed else 0)
