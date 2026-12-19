---
paths:
  - "**/test_*.py"
  - "**/test-*.py"
  - "**/*_test.*"
  - "**/*.test.*"
  - "**/*.spec.*"
  - "**/conftest.py"
  - "**/tests/**"
  - "**/mutations/**"
---
# Testing and guard-validation rules

Loaded when a test, conftest or mutation-harness file inside the project is read or edited. The
always-loaded global `CLAUDE.md` keeps, in its "Testing and gate validation" section, a one-line
kernel of each rule that also bites outside a test file: on a command, in production code, or on the
first write of a new test file. This file holds the full rules. Each one came from a measured
incident; where the incident matters to the rule, it is summarized in a sentence.

## Mutation-test a regression guard — a test you haven't watched fail is not a guard

After fixing a write-path defect the new test passes, but so would a test that asserts nothing. For any
test whose job is to prevent a *specific* regression (not to describe behaviour): **re-introduce the
defect, run only that test, confirm it fails with the message you expect, then restore**
(`cp file bak; <apply the old defect>; pytest -k newtest` → expect FAIL; `cp bak file` → PASS; about
30 s for the one-guard ritual). The harness discipline in `mutation-batteries.md` is a bigger
commitment, and its battery must be committed and re-runnable, not a scratchpad one-off.

- **The commit that adds the test names the mutation that makes it fail.** If you can't name one, the
  test describes behaviour rather than guarding it. **The claim needs its ARTIFACT in the same
  commit**: a *mutation-proven* / *RED-proven* message whose diff touches no harness or test file is
  UNPROVEN and reads as proven forever after (`git show --stat` settles it). A battery total (*"N
  harnesses, all rc=0"*) is perishable: re-derive it by summing each harness's OWN count on a re-run.
- **When the test STRENGTHENS an existing guard the mutation must also be DISCRIMINATING:** under it the
  *pre-existing* assertions still pass and **only the new assertion fails**. One that also breaks the old
  assertions proves the suite reacts, not that the new clause does. (Scoped to strengthening: for a
  redundantly-defended behaviour a single-layer mutation is *expected* to leave assertions passing; see
  *Reading a SURVIVOR* in `mutation-batteries.md`.)
- **The converse bites too: STRENGTHENING a guard makes it a WORSE accepts-good sibling for some OTHER
  mutation, and the obvious repair trades a real assertion for a quiet one.** A test hardened to
  assert more is sensitive to more mutations, so a mutation using it as its ACCEPTS-GOOD control can flip
  to NOT DISCRIMINATING through no fault of either the mutation or the change. Weakening the test back
  restores the battery to green AND removes the assertion that defeats a hardcoded implementation. **The
  guard stays strengthened; the SIBLING MOVES.** So a `NOT DISCRIMINATING` verdict reads THREE ways, in
  this order: do A and B share a value they should not (**fix the coupling**, the reading that reveals a
  real defect); did the sibling recently get **stronger** (move the sibling); or was the sibling
  genuinely **mis-chosen** (re-pick, the disposition that is always available and therefore the one to
  reach for last).
- **Mirror case: a PRE-EXISTING test your fix makes FAIL may be pinning the DEFECT.** State what its old
  assertion protected and show the replacement protects the same or more; never *adjust the test until
  the change passes*.
- **A THIRD disposition sits between those two, and its cheapest repair is the failure it exists to
  prevent: when a decision makes a guard's ILLUSTRATING EXAMPLE stop disagreeing, RE-POINT the guard.**
  The mirror case above governs a test defending an OLD BEHAVIOUR; here the test defends a
  STILL-CORRECT INVARIANT through a concrete example and only the EXAMPLE goes stale, so the test
  fails, the invariant is fine, and deleting the now-false assertion **silently removes a live guard**
  (and leaves the code looking as if it had EARNED the permission the guard forbade). The trap usually
  MOVES rather than disappears: a ruling that removes one instance of an ambiguity often creates
  another. **When a decision invalidates a guard's illustrating example, ask first whether the
  INVARIANT still holds; if it does, RE-POINT rather than delete, at the place the trap moved to, same
  invariant, same strength.** Cheap authoring test that prevents the class: **name the INVARIANT in the
  test's own name and treat the example as replaceable data**; a guard named for its example is one
  whose deletion looks reasonable when the example dies.
- **The same act on the DISPOSITION axis: removing a stale disposition ENTRY is not UNFENCING ITS
  SUBJECT.** When the row a disposition hangs off CLOSES, its subject usually still needs holding, so
  dependants are **re-homed to the live owner** rather than orphaned with the pointer. A dangling pointer
  can live in a **reason string**, free-text prose no symbol search reaches. A closed row is not
  automatically a closed obligation.
- **Distinct from `test-driven-development`'s red phase**, which proves the test fails *before the
  feature exists* and is gone once it lands: this proves it fails *after the feature is removed*, the
  property that survives a refactor.
- **The mirror DIRECTION governs a DEFERRED-defect guard**: a strict `xfail`, a `skipif` on a
  version that will one day be current, a canary asserting the bug still reproduces. Its whole value is
  going RED when someone fixes the thing, so its assertions must hold in **BOTH** the current and the
  fixed world, only the defect assertion differing. A precondition asserting the very fact the fix
  DELETES can never flip: the guard keeps failing for a *new* reason, stays xfail, and the row reads as
  pinned while nothing forces it. Prove it by mutating **TOWARD the fix**, a direction re-introducing the
  defect never exercises; any assertion above the defect assertion describing the mechanism being
  removed belongs in a comment, not an `assert`.
- Companion to green-tests-not-sufficient: that rule says the suite doesn't prove the feature works; this
  says it doesn't even prove the GUARD works.

Before writing a mutation battery or harness, read `~/.claude/rules/mutation-batteries.md`; it loads on
its own only once a file under `mutations/`, or a file named `*mutation*`, `*mutate*` or `*batter*`, is
opened. Read it too before adding or editing a mutation check INSIDE an ordinary test file (a
`--mutate` mode, a `MUTATIONS` list, a `mutate()` helper): a glob sees the file's name, never its
content, so this rule never loads for one. It holds the harness discipline: the four questions a
mutation run must survive, the ladder's closing notes and the Python mutation/restore harness rule.
The ladder's fourth closing note stays here, because it governs every test's assertions, not only a
battery's:

- **An assertion that CANNOT fail is invisible to this whole ladder — no mutation reaches it.** A remedy recurs across the **data-dependent** members: **give the fixture's premise its own assertion**, so the premise cannot rot silently. It does NOT reach the mechanical case-compare instance below, which is inert on the day it is written and needs a lint, not a premise arm (stated rather than swept, because a universal here would itself be an over-claim). The mechanical instance: `assert "MixedCase" not in text.lower()` normalizes only the *haystack*, so the literal's uppercase can never survive and the negative assertion always passes (mirror: `.upper()` against a lowercase literal). It is not a weak guard but an **inert** one, contributing nothing to any kill and flagged by a mutation harness only by coincidence. This shape needs no reasoning to find: run an AST lint for vacuous case-compares (write one and enroll it in your quick test tier; the setup this repo comes from keeps one, not published here) rather than hoping a mutation lands on it. Same family as any hand-written `check(... or True, ...)`. **Two limits:** it flags the literal only in the **needle** position (the mirror shape `x.lower() in "LIT"` is *always* satisfiable, since the empty string is a substring of every literal, so a branch flagging it could emit nothing but false positives); and it peels case-preserving wrappers (`x.lower().strip()`, subscripts) and reads f-string segments, while `.title()`/`.capitalize()`/`.swapcase()` stay **deliberately excluded**, their range not being substring-closed, so the fixed-point test would false-positive (`"bc"` *is* in `"Abc".capitalize()`). Five further members, different mechanisms, same inertness, and the lint reaches only the case-compare shape, never these:
  - **The needle's SUPPLIER.** `assert "--origin " in printed` is inert when the code under test concatenates a shared constant that *already contains* `--origin` as ordinary prose: the assertion matches the constant's own words, not the behaviour. It is invisible to the whole ladder unless a mutation happens to remove that specific concatenation, and a sibling test hardened against this exact vacuity, with a comment saying so, does not stop the next test walking in (a comment is not a mechanism). **The fix direction is a trap:** narrowing the needle until it stops matching can just as easily stop matching a genuine token (the same shape as narrowing a grep over `git show --name-only` output, `windows-authoring.md`), so assert the **constructed value** (`f"--origin {expected}"`, with `expected` derived from the same producer the code uses), never a bare marker. The incidental supplier can be a shared production constant, the **test name**, or a **`tmp_path` basename**: one rule, three named suppliers. **One-line authoring test, with an expiry** (the vacating prose can arrive LATER from a different string in a different function in a file you never opened): *does any shared constant, template, or docstring this path interpolates already contain my needle?*
  - **The wrong SUBJECT.** A guard inspecting its **own source text** is measuring the wrong artifact, inert in one direction and impossible in the other. A case meant to assert *"this gate does not read the sibling gate's allowlist"*, written as a self-grep (`src = Path(__file__).read_text(...)`, then `expect(..., "<the sibling's literal>" not in src)`), can **never pass**: the file contains that literal inside the assertion itself. **The mirror case is worse and silent:** a self-grep for a string the file happens not to contain passes vacuously forever, and **no mutation reaches it, because the predicate never consults the code under test**. Assert the **behaviour or the module's realised state** (absence of a symbol in `globals()`, absence of an import, or best a behavioural probe against the **real external artifact**). The repair is the reusable part: read the sibling's *real* allowlist file, apply the premise arm (**assert it is non-empty first**, so the following case cannot pass vacuously against an empty list), then assert a row allowlisted there is still reported here.
  - **The fixture that later BECAME a member.** The other two are inert the moment they are written; this one is **correct when written and killed later by data**, the test file untouched, so no diff and no AST lint can see it. A case whose fixture STANDS IN for a non-member, asserting the gate's behaviour toward an un-adjudicated key, quietly starts exercising the MEMBER path the day that key is legitimately added: the assertion still passes, now for the opposite reason, and the regression rides in on an ordinary, correct production change. Use a **synthetic** value that can never join the set, plus the premise arm (`assert unadjudicated not in CORRECTION_ONLY`). Governs allowlists, denylists, flag sets, skip lists, `KNOWN_FAILURES`, exemption maps, and fixture user-ids that later become real accounts. *Reading a SURVIVOR* (`mutation-batteries.md`) cannot reach it: the guard is not surviving a mutation, it is no longer being exercised at all.
  - **The lever that went INERT.** A test reaches the state it needs by **varying an input dimension** (a rung, a flag, a role, a locale, a status), and then a change makes that dimension inert, deliberately: a ruling, a simplification, a merged code path. Every fixture that used it as its LEVER now produces the same state twice, so the transition it existed to exercise never happens. The OR-gate rule (`mutation-batteries.md`) governs a fixture **born** unable to discriminate and the member case above one killed later by **DATA** (and there the fixture still exercises *a* path); **here it exercises NOTHING**: the guards were never removed, their PRECONDITION simply stopped being reachable. ***For an ACCEPTS-GOOD test (one asserting a bad thing did NOT happen), "the guarded operation never ran" and "the operation ran and behaved" are the SAME OBSERVATION***: it goes green either way, and only a mutation can tell them apart, because only a mutation makes the CORRECT behaviour differ from the ABSENT one. **Remedy, both halves. (1) AT THE CHANGE:** grep every test that VARIES the dimension and ask *"was this variation the LEVER that produced the state under test?"*, **not *"does it still pass?"***, which is the question that returns green. **(2) DURABLE:** a fixture depending on a TRANSITION asserts the transition HAPPENED as its own premise (`assert first.parent != second.parent` beside the setup), so an inert lever fails **loudly at the premise** instead of silently at the subject. **One-line authoring test: *if the state change my fixture sets up never occurred, would this test still pass?*** If yes, it needs a premise assertion.
  - **The absent OPERAND.** An ordering assertion over **sentinel-returning lookups** goes silent when an operand is deleted: `str.find` returns **-1**, `-1` is below every real index, so `assert text.find(A) < text.find(B)` **passes when A has been removed outright**. **It is inert only DIRECTIONALLY, and that is what hides it:** deleting the *later* operand, or both, goes loudly red (`10 < -1`), so a mutation battery that happens to hit B watches the check fire and certifies the assertion as covered. Any sentinel lookup carries it: JS `indexOf` (**-1**), PHP `strpos` (**`false`**, which compares below any real offset). **Remedy:** assert **each operand was FOUND before comparing** (`a >= 0 and b >= 0 and a < b`), each presence carrying its **own named check**, so a deletion fails under its own name instead of reordering into silence. It was caught by an external review, not by the mutation run: the exact inverse of the needle's-supplier case, and like it unreachable by the case-compare lint, so this prose is the whole net.

These authoring rules from `mutation-batteries.md` also bind an ordinary test, so their kernels stay
here: **to test ONE disjunct of an OR-gate, the fixture SILENCES the others** and states that
isolation as its own assertion (*if the branch I am testing were deleted, would this fixture still
pass?*); **a membership assertion over a multi-case report is a 1-of-N predicate wearing an N-of-N
label**, so assert the `FAIL <label>` count is 0 together with a floor on the PASS count, and print
`N pass / M fail`; and **count the OPERATION, not the RESIDUE**: an observable keyed coarser than the
events it separates (a filename stamped to the second) passes either way.

These bind an ordinary test too, the one-guard ritual above included (full text:
`mutation-batteries.md`). **Assert the observable the CALL SITE produces** (a recorded row, a raised
error, a skipped write), never an extracted helper's return value, in a committed test driving the
**REAL entry point** with fixtures that drive the **dominant real input**, not convenient extremes.
**Mutate the copy the test actually loads**: assert the mutated path is the imported path
(`module.__file__`), or a byte-identical mirror makes every mutation a false survivor. Give every
RED-phase probe its own instance of any **consume-on-success** fixture. **A bulk edit can un-RED the
test you just wrote**: a sweep over a test file (codemod, `sed -i`, replace-all, an LLM refactor)
"fixes" the very pattern a RED test preserves, so re-run every RED test it could have touched and
prefer hand-editing that file. **Compute a premise or isolation assertion from a PRIMITIVE,
never by calling the function under test**: a mutation then makes that assert raise and abort the
run where it owes a FAIL; use `len(html.unescape(t))`, not `display_len(t)`.
**Under `set -euo pipefail` "only the new assertion fails" cannot be shown**: the suite dies at its
first reachable failure, so read the kill SITE and confirm the message is the NEW assertion's (empty
stdout and stderr beside a non-zero rc is the tell: it died at a precondition), or make the suite
accumulate failures. **What a newly written test uniquely covers is measured, not
reasoned**: apply each plausible defect in the clauses it touches as a one-line mutation, run the
WHOLE test file, and compare the failing sets; an EMPTY set is a defect nothing catches.

## A gate validates in both directions — and the validation is a committed test

- **A gate/validator's own validation pins BOTH directions — rejects-bad AND accepts-good — with a
  committed, re-runnable test, RED-proven against the pre-fix bytes.** Rejects-bad alone is half a
  validation: the gate itself is write-path code (green-tests-not-sufficient applied to the validator).
  **A prose/comment "validated" claim is not the artifact; the committed test is.** RED-vs-pre-fix-bytes
  is the discrimination proof (does the test tell fixed from broken?); the mutation-test rule above is
  its post-fix twin (does the guard notice its own removal?). Sibling of the coverage-lens ground-truth
  rule (that one governs what a *reviewer* is handed; this governs how the *gate's own validation* is
  scoped); the degraded-environment rule in the global `CLAUDE.md` governs what happens when the gate
  can't even run. (Measured: a vacuity gate "validated against the real junk object" shipped with its
  accepts-good direction INVERTED, and two same-day fixes "proven by an adversarial fixture" never
  committed the fixture.)
- **The DOMAIN a guard quantifies over is drawn from the RULE, never from the instances that failed**
  (the authoring-side complement of a fix verified only inside the defect's scope, and of a guard
  sharing the implementation's boundary). The instinct is to scope a guard to the
  instances that visibly broke; written instead as an **exhaustive sweep over the full cross-product
  the domain offers**, the same guard can surface a member that fails under **every** available
  pairing, and that changes the RULE, not merely the verdict. ***Observed-failure scoping cannot get
  there: the disqualified member was never a candidate for inspection.*** Pair it with an **inverse
  arm** (assert the rejected pairing WOULD fail), or the guard degrades into a blanket default (*"always
  use dark type"*), the opposite mistake and exactly this section's accepts-good half. (Measured: a
  contrast guard swept over every palette fill found a colour that cleared NEITHER text colour, so the
  rule became "that colour is a text colour only and never a button fill".)
- **The SUBTRACTIVE case validates both directions too**: a clean grep for the donor's
  identifiers validates **rejects-bad** and is structurally silent on **accepts-good** (a term the
  TARGET legitimately owns, wrongly stripped). So the test greps for donor tokens **and asserts that a
  known list of target-legitimate terms SURVIVED**. The full rule (build the list as
  `donor_identifiers − terms_the_target_legitimately_owns` before the scrub, class-level protection, a
  mandatory non-empty `deliberately_dropped` field) is a global `CLAUDE.md` kernel, because a scrub
  fan-out is not a test file.
- **A runtime verification that re-reads the QUERY KEY is the production twin of a non-discriminating
  fixture**: it is satisfied by construction. Its full rule is a global `CLAUDE.md` kernel; the
  test-side duty is the same question asked of any fixture: *if the WRONG record were returned, could
  this check produce a DIFFERENT answer?*

## Tests must never trigger blocking UI side effects

- **Any code path reachable from tests that can raise a blocking UI side effect** (a modal dialog
  `MessageBox*`, popup, sound, or OS notification) **ships with a test-environment stub** (e.g. a pytest
  autouse fixture in `conftest.py`) **and a guard test asserting the stub is installed, in the SAME
  commit that introduces the side effect**. A missing stub blocks the suite on human interaction
  and fires the side effect on the user's screen every run (measured: one suite run 8m42s against
  about 30 s, until someone clicked). Runtime counterpart, a popup stealing the *foreground* rather than
  a test blocking on one: the fullscreen-alert rule in `windows-authoring.md` (Python section).

## Windows test-path and fixture-byte traps

- **On Windows, never compare a path you built against a path the code resolved.** `%TEMP%` is an 8.3
  SHORT path whenever the account name exceeds eight characters (a CI runner's `runneradmin` gives
  `C:/Users/RUNNER~1/...`), so `Path(built) == Path(built).resolve()` is `False` while
  `os.path.samefile` is `True`, and the mismatch is structurally unreachable on a short-username dev
  machine: green locally, red only on CI, with an assertion that reads like a real wrong-directory bug.
  Resolve at ONE owner (a single `_temp_root()`-style helper for every `mkdtemp` site) or compare with
  `os.path.samefile`; re-run the WHOLE file after the fix, since resolving the roots can break a sibling
  containment assertion (a fix verified only inside the defect's scope is not verified). Authoring
  test: *does anything between my fixture and my assertion call `.resolve()`?* Repro without CI: make a
  long-named dir, take its short name via `kernel32.GetShortPathNameW`, point `TMP`/`TEMP` at it, run
  the suite.
- **The Write and Edit tools strip trailing whitespace from every line of a non-markdown file, and no
  hook can see it** (the recorded call already carries the trimmed content). A fixture that needs
  trailing spaces (a whitespace-hygiene test, a patch with blank context lines) is silently changed and
  its test can go vacuous; an Edit whose replacement ends in a space joins the next word. Write
  whitespace-significant bytes with Python byte I/O, never the Write or Edit tool, and assert the bytes
  after writing.
- **A test asserting a Win32 named kernel object's state ACROSS A RELEASE holds a keep-alive handle, or
  it cannot fail.** Closing the last handle to a named mutex, semaphore or event deletes the name, so
  an observer that re-opens it gets a FRESH object and reads "released" whether or not the release ran
  (measured: a release with `ReleaseMutex` deleted, only `CloseHandle` left, survived its mutation
  until a keep-alive went in). Before the release, open a second handle to the SAME object that never
  acquires it: for a mutex `CreateMutexW(None, False, name)`; for an event or semaphore
  `OpenEventW` / `OpenSemaphoreW` (`CreateMutexW` on their name returns NULL, `ERROR_INVALID_HANDLE`).
  Close it in `finally` after the observation, and observe from another thread or process: mutex
  ownership is per thread and recursive, so the owning thread re-acquires its own mutex. In production the bug
  shows only while another process happens to hold the name open.

## Write-path test mechanics

The rules below keep a kernel in the global `CLAUDE.md`'s "Green tests are necessary but not
sufficient" section; this is the test-file half: how the test is built.

- **The stubbed pipeline.** A pipeline or smoke test whose stub supplies the signal the code
  under test is supposed to produce proves plumbing and no-throw only. Feed a DISTINCTIVE input token
  and assert it appears in the captured intermediate the next stage consumes (the assembled prompt, the
  built payload), never only the final stubbed verdict: the durable fix in the measured case was a
  captured-prompt assertion that a distinctive fix string actually appears in the assembled prompt.
  Sibling of the non-discriminating-fixture trap and of the captured-output proof for a prompt rewrite.
- **The observable.** An accepts-good test that checks only the happy-path return certifies a
  path while its side effect is deleted: assert the log line, audit row, metric, notification, header or
  emitted file itself. Companion of the next bullet one level out: there the assertion proxies the
  answer, here the purpose.
- **The answer, not the pointer.** A guard test asserting that a refusal message CONTAINS a
  command, URL, report name or flag (`assert "--list-claims" in out`) passes whether or not that
  surface answers anything. Drive the named surface in the SAME state the refusal came from and assert
  it returns rows; where the answer is already in hand at the refusal site, render it inline and assert
  the ANSWER. Test both directions; the accepts-good direction is a REFUSAL TO POINT (no flag appended
  where it would be rejected without its companion argument). Two detection heuristics: (a) grep your
  own new tests for assertions whose matched string is a command, URL, report name or flag, each a
  pointer assertion until you execute the thing it names in the test's own state and see rows; (b) for
  each operator-facing message naming a next surface, ask whether that surface is non-empty and
  answerable in the exact state that emitted it. A surface empty BY CONSTRUCTION in that state (a report
  filtered to a population this row is not in; a workbook cell whose blankness IS the trigger) is the
  signature. This class regresses because the emptiness belongs to a different module: a fix round
  re-created it twice inside the fix whose thesis was that it keeps regressing.
- **The wiring test.** The tell is mechanical: the test drives the shared helper DIRECTLY and
  passes a neutral or empty argument for the very thing that distinguishes its callers. Assert
  `emitted when told to` AND `not emitted when not told to` at the helper, plus one call-site assertion
  per in-scope caller. The test is doing its job, the job was mis-specified, so neither the observable
  rule nor a mutation removing the emit reaches it (that mutation kills the test correctly).
- **The boundary, not the carrier.** For an env var handed to a child process,
  capture the env dict at the real `subprocess.Popen` call and assert the child would see the value,
  with the parent holding a DIFFERENT value (otherwise ambient inheritance satisfies the assertion;
  test: *if the delivery code were deleted, would this still pass?*). For an HTTP client, build the
  encoded body from the EXACT kwargs the fake received
  (`requests.Request(method, url, **kwargs).prepare().body`) and assert the wire shape: for a
  multipart form, exactly one `filename=`, on the file part; text fields bare; the boundary echoed in
  `Content-Type`; encode explicitly when part order or dispositions matter (ordinary fields passed in
  `files=` all get a `filename=`, and ASP.NET treats any part carrying one as a file). Distinct from the
  stubbed pipeline above: here nothing is stubbed, and the two real halves of a symmetric carrier
  certify each other.
- **The identity-join fixture.** Build both sides of a correlation as EQUAL-BUT-DISTINCT objects,
  assert `a is not b`, and assert the join still resolves; a fixture constructed the way production's
  happy path does it shares objects, so the identity holds by construction and the test proves nothing
  about the relation it names (measured: green across a 2,962-test suite and an 11-guard mutation
  harness, including a guard named for the very correlation it failed to test).
- **The source-pinned adjacency guard.** Locate the function by AST, find the statement that
  performs A, and assert the NEXT statement performs B; assert the guard's own premises too (exactly
  one such function, exactly one A), so a rename fails loudly instead of passing vacuously. Pair it with
  a mutation whose wedge is deliberately UNOBSERVABLE (an assignment that calls nothing), whose
  accepts-good sibling is the behavioural guard: file-proven, the behavioural guard passes that wedge
  and only the AST guard fails.
- **The construct-keyed structural guard.** Derive the inventory from the construct, not a
  token: `found = {every _finish("X") literal reachable by AST}`, then `assert found == set(duty)`
  against a declared classification table, so a member added later FAILS until someone classifies it.
  A docstring claiming future-proofing ("a tenth remediation added later is covered") is exactly
  backwards for a token-keyed guard. Distinct from a guard sharing the implementation's boundary: there
  the guard enumerates within the implementation's scope; here within the author's vocabulary.
- **The byte-identity mechanism for a copied construct.** Extract each copied construct's source
  from the real production file at test time, assert byte-identity with the copy, and add a
  not-vacuous check per construct, so a renamed or
  reshaped production symbol fails loudly rather than turning the guard into a green no-op.
- **The test's own temp repo.** A test or selftest that runs git in its own temp repo builds every git
  child's env without the variables `git rev-parse --local-env-vars` names, compared case-insensitively:
  a hook run from a linked worktree exports `GIT_DIR` and `GIT_INDEX_FILE`, its children inherit them,
  and they override `git -C <dir>`, so the temp repo's `git init` re-initialises the real repository
  (with no work tree named it writes `core.bare=true` into the shared config) and its `git add -A`
  stages into the real index. It refuses a copy that already holds a `.git`, file or directory, before
  `git init` (a linked worktree's `.git` is a one-line `gitdir:` pointer to the real repository) and
  checks after it that `git rev-parse --absolute-git-dir` is the copy's own `.git`
  (`os.path.samefile`), and its regression arm commits from a LINKED worktree through a hook: a plain
  clone exports no `GIT_DIR` to its hooks, so an arm built there cannot fail. Put this in one shared
  helper (the central tooling repo keeps it as `git_child_env.py`, installed flat as
  `~/.claude/git_child_env.py`, with `git_child_env()` and `init_own_repo()`).

## Verification test mechanics

The global `CLAUDE.md`'s "Claims need fresh evidence" and neighbouring-question sections keep the
rules; these are the parts that bite while writing a fixture, a harness or a checker's own test.

- **The derivative content fixture.** A derivative's test guards the CONTENT, not the shape:
  give the fixture the trigger (for the image case, an EXIF `Orientation` tag), paint a marker band
  along one edge, and assert the band lands on the **expected** edge, not merely that the output is
  portrait or a sane size. Settle the direction with a repro before trusting the guard:
  `Orientation=6` is rotate-90°-CW, so a TOP band lands on the **RIGHT**, and a direction-wrong guard
  looks exactly like a real defect. `exif_transpose` must precede `resize`/`save`, since saving with no
  `exif=` argument drops the tag.
- **A test asserting `exits 0` against a print-only gate is a tautology.** It pins nothing and
  goes red the moment the gate gains a real status; that is the gate working, not the test failing, so
  retarget it rather than delete it (see the mirror case above), asserting the derived status in
  both directions per the both-directions rule (a seeded failing check exits non-zero, a clean run
  exits 0).
- **A scroll-driven browser sweep forces `scroll-behavior: auto`.** With
  `html { scroll-behavior: smooth }` live, `window.scrollTo(0, y)` animates, and a loop that advances a
  counter and re-calls it every few ms restarts the animation each tick, so the real position never
  moves. Set `scroll-behavior: auto` for the sweep's duration and restore it after, or step on the
  REAL position (`window.scrollY`); a sweep reporting 100% of its population in the failure state is
  a harness to debug before it is a finding.
- **A reference-integrity checker's test pins both directions.** A severed anchor (the ref
  still occurs, fewer times) must be named and must NOT be miscounted as LOST; an unchanged
  anchor/pointer pair must report nothing.
- **A markdown insertion's test is structural.** Assert list membership and nesting depth
  around every insertion point; string-presence and inventory checks pass while a bullet has been
  promoted out of its list.
