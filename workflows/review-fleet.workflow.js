/**
 * review-fleet.workflow.js -- reusable dimension-split adversarial review fleet.
 *
 * [FABLE-REVIEW] Built with Opus 4.8 (2026-06-18). Fable should validate:
 *   (1) whether a single Fable pass should replace the fan-out for SMALL diffs (cost/latency),
 *   (2) the default dimension set below, (3) the refute-by-default majority-vote verify gate
 *       (too lenient? too strict?), (4) [DONE 2026-06-19 Trial 1] signal-to-noise on a real diff.
 *   Trials: fable5-audit/trials/. Trial 1 = specificity (clean diff). Trial 2 = sensitivity
 *   (seeded bugs) + dedup/tier stage. Trial 4 = verify-burst concurrency cap (clean run). Promotion
 *   to a standing rule stays for Fable.
 *   (5) RECEIVE-REVIEW mode: Trial 3 showed confident-but-wrong reviewer prose can anchor the
 *       verifiers into confirming a subtly-false claim. [HARDENED 2026-06-19 Trial 5] each claim is now
 *       split into observation vs claimed_consequence and the verifier refutes ONLY a consequence
 *       DEMONSTRABLE-false from the code (external-dependent -> benefit of the doubt). Final adjudication
 *       6/6 on the Trial 3 fixture. But Trial 5 showed failure in BOTH directions (false-confirm AND
 *       over-refute on a contested external fact) -- it stays an ASSIST, never auto-apply. For Fable:
 *       does a stronger model resist anchoring in both directions? is the "don't refute unless
 *       demonstrable-from-code" receive-mode asymmetry right?
 *   (6) [DONE 2026-06-19 Trial 4] verify-burst CONCURRENCY CAP + crashed-slot RETRY (CONCURRENCY/
 *       RETRIES below): the ~85-verifier burst that tripped the server rate-limit (Trial 2c: 40
 *       casualties / 14 needsReverify) now completes CLEAN at concurrency 6 (0 casualties, coverage
 *       OK, all real bugs in primary). Validate: is 6 the right default for a stronger/faster model?
 *
 * GENERAL / project-agnostic. Apply to any project (directed first at a project that handles sensitive personal data, a game project and a website project).
 *
 * TWO MODES:
 *   GENERATE (default) -- produce a fresh review: one agent per dimension finds issues, each verified.
 *   RECEIVE-REVIEW (pass args.review or args.findings) -- adjudicate an EXTERNAL review (Codex/reviewer).
 *     Mechanizes superpowers:receiving-code-review's verify step: independent skeptics check each
 *     pasted claim against the real code, free of the implementer's accept/defend bias. Verdicts map
 *     directly: confirmed = candidate-valid (you decide and apply -- NOT auto-act: Trial 3 showed a
 *     confident-but-subtly-false claim can still be confirmed); refuted = reject the reviewer's claim;
 *     needsReverify = adjudicate by hand. COMPLEMENTS the skill (which still owns YAGNI / architecture-
 *     fit / does-it-belong judgment + the final apply decision) -- it does not replace it.
 *     G#244: each finding also carries fix_direction -- the reviewer's PROPOSED FIX is graded SEPARATELY
 *       from the finding, so a confirmed (valid) finding whose fix would reintroduce a guarded-against
 *       failure is surfaced (fixConcern on the finding) instead of the bad fix riding through as "apply".
 *     G#107: pass reviewTarget:'design' when the review is OF A PROPOSED DESIGN/PLAN, not committed code --
 *       else verifiers false-refute a valid design critique on "the code doesn't do this yet" (the design
 *       isn't implemented). For a SMALL code-anchored design review, direct inspection is often cheaper
 *       than a fleet (orchestrate Recipe 3).
 *
 * Usage:
 *   // generate a review:
 *   Workflow({ scriptPath: "<this file>",
 *              args: { target: "git diff HEAD in C:/path/to/repo",
 *                      dimensions: ["lens A", "lens B"],   // optional; overrides defaults. A CUSTOM write-path
 *                                                          //   lens that wants G#163 TIME/IDENTITY/PROOF-SHAPE
 *                                                          //   axis enforcement must be the OBJECT form
 *                                                          //   { lens: "...", requireAxisDeclaration: true };
 *                                                          //   a plain string is NOT axis-enforced.
 *                      votes: 2,                            // optional; verifiers per finding
 *                      concurrency: 6, retries: 2,          // optional; verify-burst throttle (see below)
 *                      stageRetries: 1 } })                 // optional; auto-retry per non-verifier stage agent (G#32b)
 *   // adjudicate a pasted external review:
 *   Workflow({ scriptPath: "<this file>",
 *              args: { review: "<pasted Codex/reviewer prose>",   // OR findings: [{title,file,...}]
 *                      target: "git diff HEAD in C:/path/to/repo", votes: 3,
 *                      reviewTarget: 'design' } })                // G#107: 'design' when reviewing a PROPOSED
 *                                                                 //   design/plan (default 'code')
 *   // receive mode has NO lenses, so per-lens pins don't apply there: adjudicating a SECURITY-flavored
 *   // external review on a Fable session MUST pass verifierModel:'opus' (the verifier prompt embeds the
 *   // claim verbatim -> same cyber-classifier refusal exposure; a refusal fails safe to needsReverify,
 *   // but pinning avoids burning the run). Ratified by the 2026-07-01 dogfood fleet (3 verifiers, same conclusion).
 *   // The PARSE agent runs on reviewerModel and embeds the review verbatim too -- keep it off Fable for
 *   // security-flavored receive runs as well (a null parse now logs a COVERAGE HOLE, never a clean zero).
 *
 * CALLER (G#155 -- staged-bytes discipline): review a target's STAGED bytes, not working-tree drafts.
 *   Complete all edits -> `git add` -> verify the index (`git show :path` / `git diff --cached`) -> commit
 *   unchanged. A post-verdict edit RE-OPENS verification for that file: the fleet judged the bytes it read,
 *   and an edit after the verdict is unreviewed. (G#89 hardens the verifier itself to authenticate the
 *   reviewer's artifact quotes against real source; this line governs WHICH bytes the caller points it at.)
 *
 * SIZING (G#37, 2026-07-05 -- name the tier + trigger in the dispatch line).
 * STEP 0, BEFORE ANY TIER -- THE HEDGE TEST (G#69, measured 2026-07-09; hoisted ahead of the surface
 * test 2026-08-03 per G#353): does the target ship its own fresh tests + mutation checks + a seeded
 * positive? If YES it is HEDGED even on a contract surface -- the only unhedged axis is the tests
 * themselves. Run light AS the coverage lens: args: { dimensions: ["tests / coverage: are the
 * new tests non-vacuous -- would each fail on a broken engine; enumerate what they do NOT cover"],
 * votes: 2 }; escalate to the full fleet only if that lens confirms a hole. The measured full-fleet
 * run on such a diff (wf_22dbc61e-f22): 30 agents / ~1.76M tokens -> 0 confirmed primary; both real
 * findings (two vacuous coverage tests) came from the single tests/coverage lens.
 * The hedge test is NOT a rung -- it decides which rung you ENTER, which is why it must be read first:
 * a ladder written surface-first is matched and acted on before the carve-out is ever reached. Measured
 * (G#353, 2026-07-28): a 6-lens x votes:3 run over a self-tested 3340-line write-path diff burned
 * 133 agents / ~3 hours, was killed before synthesis, and produced ZERO acted-on findings -- the
 * dispatcher reasoned "genuinely-unaudited write path => rung 3" and never reached this clause when
 * it sat below the surface test. The user flagged the cost twice mid-run.
 * ONLY AN UNHEDGED TARGET IS SIZED BY SURFACE: the full fleet (default
 * DIMENSIONS x votes:3) is the ESCALATION tier, reserved for contract/safety surfaces and genuinely-
 * unaudited write-path work. Hedged / already-reviewed / prose-process diffs take the LIGHT tier through
 * this same script -- e.g. args: { dimensions: ["skeptical correctness+completeness review of the diff"],
 * votes: 1 } -- no separate tool. Measured on one heavy multi-project day: fleets ~=50% of total usage
 * (14 runs at ~1.3-5M tokens each); a full fleet whose trigger doesn't match the axis is cost, not rigor.
 *
 * CODEX RUNG (G#266, rewritten for G#852 2026-10-19): for SUB-CONTRACT review work (docs/process/
 * codifications/hedged code -- NOT genuinely-unaudited write paths or contract/safety surfaces, which
 * stay rung-3 full-fleet-LED with Codex only ADDED as `--kind review-deep`, never substituted), prefer
 * the Codex external lineage: `python ~/.claude/codex-ask.py --kind review --cwd <repo> --prompt-file
 * <write-up>`. codex-ask holds the user's rules (agents stop at 85% weekly Codex usage, the last 15%
 * is reserved for the user; GPT-6.1-Sol or GPT-6-Astra at xhigh, never lower) and REFUSES rather than downgrading --
 * on a refusal, use the Claude light tier here. Adjudicating what Codex returns: <=3-4 concrete
 * findings -> direct byte-anchored inspection (G#107), NOT a reflexive receive fleet; a larger/
 * ambiguous set -> pipe the prose into this script's RECEIVE-REVIEW mode (args.review), then record
 * `codex-ask.py --outcome`. Full ladder: global CLAUDE.md fleet standing parameters + catalog
 * MCPs/codex.md. Codex never implements; Claude adjudicates + implements.
 *
 * GROUND-TRUTH (G#42, 2026-07-05): a coverage/correctness lens must ENUMERATE every real instance in the
 * corpus ITSELF -- never hand it only the instances you already know and ask it to "find holes," or it
 * reproduces your blind spot (then "adversarially verified" certifies your framing, not the corpus). A
 * passing selftest + one non-vacuous example is NOT corpus coverage. Put "enumerate ground truth
 * independently; do not trust this prompt's inventory" into the coverage lens's own prompt / args.dimensions.
 *
 * ENUMERATE BY FILE AND BY MEDIUM, AND DECLARE WHAT YOU CANNOT PERCEIVE (G#343, 2026-08-03 -- G#42 fixed
 * WHOSE list the lens trusts; this fixes WHAT THE LENS CAN PERCEIVE AT ALL). A text-only lens reports
 * cleanly on a corpus whose worst item is a photograph, and the gap is invisible in its output. Measured:
 * a 5-lens / 69-agent adversarial sweep of a 19-file site (12 confirmed / 25 overstated / 26 refuted /
 * 0 fabricated quotes -- every lens and verifier working as designed) had actually covered 5 OF 19 FILES,
 * PROSE ONLY, and the two highest-severity items were things no lens could open: an <img> whose alt
 * asserted a named individual's identity onto stock imagery, and a page-class carve-out written for
 * article body copy that silently excluded a whole directory containing the worst textual claim
 * (repeated 5x, incl. meta description and JSON-LD).
 * NOTE THE HARD LIMIT IN THIS SCRIPT: every lens runs agentType REVIEWER (read-only) under the READONLY
 * prompt seal -- git/cat/grep/ls only -- so NO lens here can open an image, audio, video or binary. This
 * clause therefore ships a DECLARE-ONLY obligation, not a capability: the lens must REPORT the medium as
 * unexamined. Opening non-text media requires a differently-equipped agent, dispatched by the caller.
 * Any page-class or file-class carve-out in a lens prompt is itself a COVERAGE HOLE that must be NAMED in
 * the output, never a silent filter. (Sibling of G#384: an exemption switches off every check it spans.)
 *
 * COMPARATIVE FLEETS ARE BLIND TO WHAT BOTH ARTIFACTS SHARE (G#357, 2026-08-03). An A-VERSUS-B framing can
 * only validate or kill claims ABOUT DIFFERENCES; a shared TOTAL ABSENCE produces no difference, so no lens
 * raises it and the report still looks comprehensive. Measured: 7 lenses x 2 sites, 153 findings, 79
 * confirmed -- and no lens reported that BOTH properties had zero analytics of any kind (so every one of
 * the 79 findings was unmeasurable before and after) or that BOTH lacked required client-facing legal
 * notices; a single completeness critic found both afterward. RULE: any comparative review MUST include at
 * least one lens measuring ONE artifact against an EXTERNAL standard -- a requirements checklist, a spec, a
 * regulatory baseline, a category norm -- never against the other artifact. Wire it as a REQUIRED dimension
 * of the comparative contract, not an optional extra. And read an unusually LOW refutation rate in a
 * comparative fleet as a FRAMING SIGNAL to investigate, never as a quality signal to report.
 * Applies to any two-candidate evaluation: site A vs B, old vs new implementation, vendor bake-offs,
 * before/after migration audits, competing designs.
 *
 * THE CRITIC IS NOT ONLY FOR ZEROS (G#347, 2026-08-03 -- read this before the G#73 block below, which
 * it widens): the "gate the ZERO" framing made criticRequired fire exactly when there is nothing to
 * explain. The critic's raw material is refuted[], and a NON-zero run has MORE of it. Measured twice,
 * independently, on runs where the old trigger was FALSE: 6 confirmed (incl. 2 HIGH) -> the critic
 * resurrected a HIGH the panel had killed and named a missing modality; 11 confirmed -> byte-accurate
 * adjudicators still missed a defect no finding touched, and a killed finding was dismissed on a
 * reachability argument its own verifier had refuted. criticRequired therefore ALSO fires when the run
 * REFUTED a high/critical finding (a panel that killed a HIGH owes an explanation) or when the
 * designated write-path lens declared stateful_write_path -- both computable from existing schema
 * fields. criticReasons[] names which trigger fired.
 *
 * THREE REQUIRED WRITE-PATH AXES (G#161/G#163; the third added 2026-10-11 after a sensitive-data project's 2026-10-08 incident):
 * a designated lens that declares stateful_write_path=true must fill axis_coverage.time, .identity AND
 * .proof_shape, each substantive even at zero findings, or the run is INCOMPLETE (axisCoverageHole).
 * PROOF SHAPE exists because a sample proof certifies only the payload shapes it exercised: a live
 * vendor write was gated on a "body proven" flag flipped after one synthetic round trip plus captures
 * of the vendor's own saves, none carrying one optional field class, and the first real record that
 * carried it made the vendor create a DUPLICATE instead of updating -- with the identity key
 * byte-correct, so TIME and IDENTITY were both clean and a two-axis lens had nothing to report. The
 * field either lists the live population's optional field classes / payload shapes against the
 * proof's and names every class the proof never exercised, or states that no proof or sample gates
 * the write and what does. It is a required FIELD, not a prompt line, because the estate's measured
 * pattern is that an axis gets reported only when it is required.
 *
 * ZERO-CONFIRMED IS NOT CLEAN (G#73, measured 2026-07-09): refute-by-default verifiers systematically
 * under-report bugs whose harm is conditional on a rare-but-real user path -- a majority-refute is
 * evidence about the panel's REACHABILITY MODEL, not about the bug (a 52-agent run returned 15
 * candidates / 0 confirmed; the completeness critic then recovered a real form-bricking bug the panel
 * had refuted 3/3 on a true-but-irrelevant premise). This script does NOT run the critic itself: on
 * any 0-confirmed (or 0-primary) result the CALLER runs a completeness critic BEFORE accepting the
 * zero -- ask "which killed claims could the panel's verification method not reach; what did no lens
 * examine; did the dispatch prompt carry a false inventory?" Compose with status/deadLenses (G#78):
 * INCOMPLETE means un-adjudicated stages (re-run those first); 0-confirmed on a COMPLETE run still
 * needs the critic. The refuted[] array is the critic's raw material -- hand it over, don't discard it.
 * And GATE that caller-critic like any lens (G#136): a critic that crashes, returns null, or degrades to
 * a vacuous {examined:"test",findings:[]} is a coverage hole (re-dispatch once, then INCOMPLETE) -- a
 * dead/vacuous critic is the ABSENCE of the check, never a clean zero.
 *
 * PROVENANCE (G#58, 2026-07-09): a verifier adjudicating a claim about a figure's EVIDENCE BASE must
 * trace the figure to its ORIGINAL derivation -- same-session/same-source copies are ONE attestation
 * (correlated, not independent), so "corroborated in three project files" refutes nothing when all
 * three trace to one derivation (measured: 3/3 receive-mode verifiers counted three same-day copies
 * of one figure as corroboration -- the correlated-artifacts rule firing inside the fleet). Wired
 * into BOTH verifier prompts as PROVENANCE_RULE.
 *
 * REWRITE-CURRENCY (G#46, 2026-07-06): when the fleet verifies a REWRITE/compression of a source-of-
 * truth doc (a HANDOFF/CONTEXT rotation, a status/state file), a drop/coverage lens proves "nothing
 * lost" -- NOT "everything kept is still true." Add a lens that RE-DERIVES each carried current-state
 * claim (tracked/untracked, committed/uncommitted, ahead-count, config) from live git/config -- a
 * faithfully-preserved claim can still be false. Put "re-derive every carried claim from live state"
 * into the rewrite-verify lens's own prompt / args.dimensions.
 *
 * CODIFICATION REVIEW (G#164, 2026-07-14): when the TARGET is a RULE / DOC codification (a new or edited
 * CLAUDE.md rule, a skill instruction, a memory kernel) rather than code, the default CODE lenses do not
 * fit, and a fidelity / no-regression lens is NECESSARY BUT NOT SUFFICIENT: it certifies the kernel was
 * TRANSCRIBED faithfully, not that the kernel is SOUND or that the edit reached every sibling. Use these
 * THREE dimensions -- the fidelity lens KEPT, plus rule-soundness + sibling-doc propagation ADDED (measured:
 * 4 internal agents on a fidelity-heavy pass all passed the G#160 codification; an external review then
 * caught the rule was internally UNSOUND -- asymmetric, one-direction-only -- which fidelity cannot catch,
 * plus a sibling-doc drift it missed). The array below is the COMPLETE dimensions set -- copy it whole,
 * since args.dimensions OVERRIDES the defaults (L40); dropping the fidelity entry re-opens the wrong-
 * paraphrase hole:
 *   dimensions: [
 *     "fidelity / no-regression: verify the kernel was TRANSCRIBED faithfully into every touched copy -- " +
 *       "no dropped clause, no wrong paraphrase, and the operational part (reference code / gate / worked " +
 *       "example) still matches the prose summary. NECESSARY BUT NOT SUFFICIENT: the two lenses below cover " +
 *       "soundness + propagation, which faithful transcription cannot.",
 *     "rule-soundness: the target is a RULE/DOC codification, not code -- do NOT certify faithful " +
 *       "transcription of the kernel (that is the fidelity lens); attack the KERNEL ITSELF. Steelman the " +
 *       "OPPOSITE of the claim: test the stated direction AND its converse SEPARATELY -- require BOTH " +
 *       "directions to hold only when the rule claims equivalence/symmetry; otherwise use the converse to " +
 *       "hunt OVER-reach (fires where it should not), NOT as an automatic validity condition (many sound " +
 *       "rules are one-way implications). Is it internally consistent -- does the prose summary agree with " +
 *       "the operational part (reference code, the gate, the worked example)? Does it over-reach or under-" +
 *       "reach (miss cases it claims to cover)? Name the strongest case the rule gets WRONG.",
 *     "sibling-doc propagation: a claim edited in one doc but left stale in a sibling is the drift this " +
 *       "catches. INDEPENDENTLY enumerate every doc that could carry the same claim -- global CLAUDE.md, " +
 *       "memory files, the roadmap/HANDOFF resolved rows, skill copies + their mirrors/public copies -- and " +
 *       "grep each for the STABLE ID (e.g. G#164), the OLD claim's phrasing, AND the behavioral CONCEPT / " +
 *       "likely paraphrases (a literal old-phrase grep misses a paraphrased sibling -- G#62); confirm the " +
 *       "edit reached ALL of them in this same pass.",
 *   ]
 * The fidelity lens is the FIRST array entry, not a separate step -- a mirror copy garbled into a WRONG
 * paraphrase is neither unsound nor a stale sibling, and only fidelity catches it. Compose with the
 * ground-truth rule (G#42, a coverage lens enumerates the corpus itself) and the completeness critic on a
 * 0-confirmed OR 0-primary run (G#73/G#166). Sibling of the doc-drift discipline.
 *
 * Pipeline: findings (from per-dimension review, OR parsed from a pasted external review) are each
 * adversarially verified (refute-by-default); only findings a STRICT MAJORITY of the expected
 * verifiers explicitly do-not-refute survive. In receive mode a NUMBERED review also gets a
 * PARSE-COVERAGE GUARD (Trial 9; hardened 2026-07-02): the initial parse keeps each item's number
 * and must prove a {1..N} permutation (numberedCoverage); ANY unproven parse re-parses once with
 * the count pinned, and a still-unproven parse logs a COVERAGE HOLE -- a silent claim drop from
 * free prose is the same failure normalizeCoverage already blocks for pre-structured A.findings. All verifiers across all findings share ONE global
 * concurrency cap (CONCURRENCY, default 6) with crashed-slot RETRY (RETRIES, default 2 rounds at a
 * lower cap) -- this tames the verify burst that reliably tripped the server rate-limit (~85 verifier
 * agents through the runtime's ~14-wide pool sustained a peak request rate the server throttled) so a
 * run COMPLETES clean; a slot still crashed after retries surfaces its finding as needsReverify only where the crash could have flipped the majority, never silently refuted. A final synthesis agent then DEDUPS survivors across
 * lenses and TIERS them (primary = code defects or medium+ severity; secondary = low-severity
 * coverage/reuse notes) -- tiering, never dropping. A coverage check (source_ids) GUARANTEES the
 * synth maps every confirmed finding into exactly one issue, else it falls back to all-confirmed=
 * primary (nothing lost).
 * Returns { status, criticRequired, deadLenses, primary, secondary, needsReverify, refuted, confirmed, all,
 *   coverageHoles, verificationCoverage, headlineAdjudication }.
 *   status (G#78/G#90) = 'COMPLETE' | 'INCOMPLETE' -- GATE ON THIS FIRST: 'INCOMPLETE' means >=1 lens/stage never
 *   actually reported (dead lens, null/unproven parse), so counts from this run prove nothing -- "0 confirmed"
 *   on an INCOMPLETE run is a coverage hole, never a GO (a sensitive-data project, 2026-07-10: a dead coverage lens + a
 *   retry-cap-killed oracle lens aggregated to a false GO; re-running just those two lenses surfaced a MAJOR
 *   that 3/3 skeptics then failed to refute). A lens is dead when it has no credible result after retries +
 *   one degenerate re-dispatch -- and "credible" requires a substantive `examined` proof-of-work EVEN WHEN
 *   findings are attached (external review 2026-07-10 P1: a single placeholder finding previously excused the
 *   lens, the verifiers refuted it, and the run returned COMPLETE with 0 confirmed -- the same false GO in a
 *   findings-array disguise; a still-degenerate lens's findings ARE forwarded to verification, without
 *   coverage credit). status is ALSO 'INCOMPLETE' whenever needsReverify is NONEMPTY (G#90, hard rule, no
 *   fraction threshold: 104/151 verify slots once died mid-burst on a usage limit and the run read COMPLETE --
 *   an aggregate green over dead workers; the verify stage did not fully run, so the run must say so).
 *   verificationCoverage (G#90) = { expected, completed, exhausted, indeterminate } COUNTS over verifier
 *   slots (expected = findings x votes; exhausted = still-null after every retry round, cause-agnostic;
 *   indeterminate = completed-but-abstained) -- a heavily-partial verify burst is machine-visible here even
 *   before reading needsReverify. criticRequired (G#73/G#166/G#347, runtime-visible) = true on ANY 0-confirmed OR
 *   0-primary run, AND (G#347, 2026-08-03) on any run that REFUTED a high/critical finding or whose
 *   designated lens declared a stateful write path -- the critic's raw material is refuted[], which a
 *   NON-zero run has more of, not less, and it was measured resurrecting killed HIGHs on two runs where
 *   the old zero-only trigger was false. criticReasons[] names which trigger(s) fired.
 *   run: run the completeness critic before accepting the run (on INCOMPLETE, re-run dead stages first) -- and GATE the critic's own liveness like any lens: a crashed/null/vacuous critic is INCOMPLETE, never a clean pass (G#136). needsReverify =
 *   scopeExcluded (G#351) = the subset of refuted[] that EVERY live verifier judged real-but-pre-existing-
 *   and-not-worsened. These are NOT kills: the panel did not reject them, they are simply older than the
 *   diff under review. Read this bucket on any diff review -- without it they are indistinguishable from
 *   genuine refutations, which is how a live duplicate-order path once reached a report as 'killed'.
 *   gateDecision is deliberately UNCHANGED (it still keys only on refuted/abstain): widening the gate is
 *   what would re-create the collapse. Verifiers answer scope in the required `scope_verdict` field.
 *   verdict indeterminate because verifiers crashed (surfaced, never silently dropped); refuted = findings
 *   the gate rejected (in receive-review mode, these are the reviewer claims to push back on); coverageHoles
 *   = structured records of any un-adjudicated stage (null/refused parse, unproven numbered re-parse, dead
 *   lens) -- a NON-EMPTY array means the review was not fully adjudicated, never a clean zero.
 *   headlineAdjudication (G#401, receive mode) = null when no `headline` was supplied (the pass did not fire
 *   and owes nothing); otherwise { verdict, headline, distribution, upheldBy, buckets, reason } where verdict
 *   is 'UPHELD' | 'NOT-UPHELD' | 'UNADJUDICATED'. GRADE THE HEADLINE ON ITS OWN AXIS: a valid FINDING never
 *   authenticates the VERDICT built on it (G#243 one level up). The discriminating question is narrower than
 *   the findings -- did the artifact fail to do what IT CLAIMED to do? -- so a run can legitimately return
 *   several CONFIRMED findings and 'NOT-UPHELD', which means the findings are real AND the headline is wrong;
 *   report both, never one as a summary of the other. Requires `headline` (the review's overall verdict) AND
 *   `artifactClaims` (the artifact's own claim text: commit messages, docket row bodies, spec sections).
 *   'UNADJUDICATED' is the FAIL-CLOSED value and ALWAYS co-occurs with a coverageHole (=> status INCOMPLETE):
 *   missing artifactClaims, zero parsed findings, a dead classifier, or a bucket set that is not a proven
 *   {0..N-1} permutation. There is no path to 'UPHELD'/'NOT-UPHELD' except a proven-covered bucket pass, so
 *   a dead or vacuous classifier can never read as "headline upheld" (G#78/G#136).
 */
export const meta = {
  name: 'review-fleet',
  description: 'Dimension-split adversarial review fleet: review a target across lenses in parallel, then adversarially verify each finding',
  phases: [
    { title: 'Parse', detail: 'receive-review mode: parse the external review into findings' },
    { title: 'Review', detail: 'generate mode: one agent per dimension' },
    { title: 'Verify', detail: 'adversarially verify each finding (refute-by-default)' },
    { title: 'Headline', detail: 'receive-review mode: adjudicate the review\'s overall VERDICT on its own axis (G#401)' },
    { title: 'Synthesize', detail: 'dedup survivors across lenses + tier primary/secondary' },
  ],
}

// The Workflow tool delivers `args` as a JSON STRING across the tool boundary -- parse it.
// (Robust to an already-parsed object too.) Skipping this silently defaults every option.
let A = args || {}
if (typeof A === 'string') { try { A = JSON.parse(A) } catch (e) { A = {} } }
const target = A.target || 'the current working-tree diff (run: git diff HEAD)'
const DIMENSIONS = A.dimensions || [
  'correctness bugs: logic errors, off-by-one, null/None handling, error paths, race conditions',
  { lens: 'write-path / data-correctness: anything that decides what gets written, filed, matched, or registered -- reproduce the exact mistake this code is meant to prevent; a green test suite is necessary, not sufficient. For any STATEFUL write path, EXPLICITLY construct and report on three adversarial axes even at zero findings (G#161): (a) TIME -- a predicate/decision evaluated at a different moment than the fact it encodes (billing-vs-readback, snapshot-vs-use, a batch crossing midnight/DST, a cached "now"); (b) IDENTITY -- a correlation/dedup/attribution key that is NON-UNIQUE (2+ records sharing a person id / email / name+dob, so one event mis-attributes to all); (c) PROOF SHAPE -- a sample proof certifies only the payload shapes it exercised: if the write is gated on a proof or sample (a "proven"/"verified" flag, a recorded round trip, captured saves, a fixture run, a dry run), list the optional field classes / payload shapes the LIVE population carries against the classes the proof payload carried, and name every class the proof never exercised (one live record carrying an unexercised optional field class can make the target create a duplicate instead of updating while the identity key is byte-correct); if no proof or sample gates the write, say so explicitly and name what it IS gated on instead. RECORD this in the structured output (G#163): you MUST return stateful_write_path as an EXPLICIT boolean (never omit it) -- set it true when the target has any stateful write path and then fill axis_coverage.time, axis_coverage.identity AND axis_coverage.proof_shape with your explicit reasoning on each axis (what you checked and the conclusion) EVEN AT ZERO FINDINGS; set it false (and omit axis_coverage) only when there is genuinely no stateful write path in the target.', requireAxisDeclaration: true },
  // Pinned to Opus 4.8: Fable 5's cyber classifier false-positive-refuses security-lens prompts even
  // on DEFENSIVE review (stop_reason 'refusal') -- see the per-lens model pin block below.
  { lens: 'security: authz/authn, injection, secret/PII/sensitive-personal-data exposure, unsafe deserialization, SSRF', model: 'opus' },
  'reuse / simplification: duplication, dead code, an existing helper that already does this',
  // G#346 (2026-08-03): PREDICATE PARITY -- a modality no other lens covers, because a RESTATED
  // predicate fails by producing a PLAUSIBLE VALUE rather than an error. It therefore survives a green
  // suite, a green mutation harness AND a multi-lens fleet: measured, a 49-agent 3-lens run missed a
  // stamp-provenance restatement and actively REFUTED it; the completeness critic recovered it.
  // correctness targets logic errors, write-path targets what gets written, reuse targets duplication
  // it can SEE -- none of them diffs a copy against the original it silently drifted from.
  'predicate parity: find every predicate/constant/format rule RESTATED from another module rather than imported -- comments that say so are the strongest lead ("restated here rather than imported", "mirrored byte-for-byte", "mirror the drop here"), but do not rely on them: also grep the ORIGINAL module for each rule and diff the two implementations. Report any divergence in behaviour, not just in text. A restatement fails by returning a PLAUSIBLE WRONG VALUE, never by raising, so a green test suite and a green mutation harness both pass over it; treat "the tests pass" as no evidence here. If you find no restatements, say which modules you diffed against which originals.',
  'tests / coverage: does a green suite actually prove the feature works end-to-end; missing edge cases; is the new state even reachable; for any COVERAGE claim, ENUMERATE every real instance in the corpus independently -- do NOT trust the inventory this prompt hands you (G#42). Enumerate by FILE and by MEDIUM, not by the class you assume the risk lives in (G#343): state how many files exist vs how many you actually opened, and DECLARE any medium you could not perceive -- you are read-only (git/cat/grep/ls), so images, audio, video and binaries are UNEXAMINED by you and must be reported as such, never silently skipped. Any page-class or file-class carve-out you apply is itself a coverage hole: name it in your output.',
]
const VOTES = A.votes || 3
// --- Verify-burst throttle (Trial 2 follow-up, 2026-06-19) ---
// Root cause of the rate-limit casualties: each verifier is a sub-agent making several model
// requests, and a bug-dense diff produces ~85 of them (Trial 2c: 87 agents). The runtime already
// caps concurrent agents at min(16, cpuCores-2) (~14), but ~14 multi-request agents sustained a peak
// request rate that tripped the SERVER rate-limit (transient, not a usage cap) -> crashed verifiers.
// Two levers in verifyAll: (1) PRIMARY -- route every verifier through ONE pool capped at CONCURRENCY
// (default 6, below the runtime's ~14), cutting peak concurrency (hence peak request rate) under the
// server's tolerance so a run COMPLETES clean; (2) MOP-UP -- retry crashed slots in later rounds at
// RETRY_CONCURRENCY (default 3). The retry rounds run sequentially AFTER round 0 drains, so they never
// add to its peak (this sequencing, NOT a timer, is all the spacing there is -- setTimeout/Date.now
// are unavailable here). A slot still crashed after RETRIES surfaces as needsReverify, never refuted.
// (A.concurrency above ~14 is additionally clamped by the runtime cap -- raising it cannot exceed it.)
const CONCURRENCY = A.concurrency || 6            // max concurrent verifier agents in round 0 (also <= runtime ~14)
const RETRY_CONCURRENCY = A.retryConcurrency || 3 // (lower) cap for retry rounds
const RETRIES = A.retries == null ? 2 : A.retries // retry rounds for crashed verifier slots
// --- Stage-agent auto-retry (G#32b, 2026-07-05) ---
// The verify burst has retried crashed slots since Trial 4, but every OTHER agent in the pipeline
// (lens reviews, parse/re-parse, normalize, synthesize) was ONE-SHOT: a 529/rate-limit death or a
// StructuredOutput-cap throw fell straight through to its COVERAGE-HOLE / fallback path, and the
// HUMAN was the retry loop (measured: hand-typed lens re-runs, 2026-07-04 skill audit, central-3:W4).
const STAGE_RETRIES = A.stageRetries == null ? 1 : A.stageRetries // extra attempts per non-verifier stage agent
// --- Read-only lenses (2026-06-26) ---
// EVERY agent here only reads/reasons/judges -- none should write. Spawn them with a READ-ONLY
// agentType so a reviewing agent cannot edit the artifact it is judging: prompt-level "review only"
// is not a guard when the agent holds Write/Edit (a write-capable completeness-critic once
// autonomously edited a live production file mid-gate). Default 'Explore' -- read-only (no Edit/
// Write/NotebookEdit) but KEEPS Bash for git/grep inspection, and composes with the `schema` option.
// Override via A.reviewerAgentType (e.g. a dedicated tools-restricted reviewer, 'Plan', or 'lean-reader').
// [FABLE-REVIEW] validate that a read-only lens reviews as well as the old default write-capable agent.
// [OPEN 2026-10-06] the DEFAULT type is unmeasured: Explore's own description says it "reads excerpts
// rather than whole files ... it doesn't review or audit it", yet it is the only built-in read-only
// type that keeps a shell (a lens reviewing a commit needs git show/diff; lean-reader has no shell).
// Until a seeded-eval comparison of lean-reader vs Explore decides it, the default stays Explore and
// FULL_READ below is the counterweight.
const REVIEWER = A.reviewerAgentType || 'Explore'
// Explore is read-only at the TOOL level (no Edit/Write/NotebookEdit) but KEEPS Bash, so seal the gate
// at the PROMPT level too -- the SKILL.md "fully sealed gate" clause. Appended to every lens prompt.
// FULL_READ rides inside the seal so every agent that gets the seal (every agent here) also gets the
// full-read contract (a dispatch-contract test in the central tooling repo pins it per call site).
const FULL_READ = ' FULL READS: read every file you judge or cite in full, to EOF -- continue from the reported offset whenever a read comes back truncated -- never only a grep hit, an excerpt, or a head/tail slice. Reading excerpts is a search habit and does not apply here; a verdict about a file you did not read in full is not a verdict, so name any such file instead of judging it.'
const READONLY = '\n\nYou are a READ-ONLY reviewer. Do NOT edit, create, or delete any file, and do NOT run mutating shell commands (no git reset/checkout/clean/commit/apply, no rm/mv/cp, no output redirection). Use only read-only inspection: git status/log/diff/show, cat, grep, ls. Report findings only; the orchestrator applies any fix.' + FULL_READ
// --- Per-role model routing (2026-07-01, A2; explicit-'opus' defaults same day, agentType-pin fix) ---
// Route review/verify agents to a specific model. `A.model` sets BOTH roles; `A.reviewerModel` /
// `A.verifierModel` override per role (verifier != judge is a binding rule -- keep the verifier model
// distinct from the reviewer/judge model for genuine lens diversity). The default is an EXPLICIT
// 'opus' pin, NOT session inheritance: every fleet agent runs under a read-only agentType (REVIEWER,
// above), and an agentType carries its own default-model pin -- an omitted/undefined model resolves
// to the AGENT-TYPE's default (measured 2026-07-01: 'Explore' -> Haiku 4.5), never the session model.
// "Inherit the session" is not an available behavior under an agentType; to route a specific session
// model (e.g. a Fable trial), pass it explicitly. Concrete driver for the security pin below: Claude
// Fable 5's cyber classifier false-positive-REFUSES the security lens on DEFENSIVE code review
// (stop_reason 'refusal'), so a security-adjacent review must NOT run on Fable -- pin the
// reviewer/verifier to Opus 4.8 (the ROUTING-MATRIX mitigation). Passing a model here is the
// per-agent equivalent of the fallbacks= beta.
const REVIEWER_MODEL = A.reviewerModel || A.model || 'opus'
const VERIFIER_MODEL = A.verifierModel || A.model || 'opus'
// --- Per-LENS model pins (2026-07-01, A2 -- companion to the role routing above) ---
// A dimension may be a plain string (lens text) or { lens, model }. A per-lens pin wins over the
// fleet-wide REVIEWER_MODEL/VERIFIER_MODEL (specific over general): the DEFAULT security lens is
// pinned to Opus 4.8 because a fleet-wide pin would be all-or-nothing -- pinning ALL five lenses to
// Opus to dodge the security-lens refusal would forfeit measuring the session model (Fable) as
// reviewer on the four lenses that don't refuse. The pin also applies to that lens's VERIFIERS
// (LENS_MODEL lookup in runVerifier): a verifier prompt quotes the security finding verbatim, so it
// trips the same classifier. User-supplied A.dimensions strings carry no pin -- their call.
const LENSES = DIMENSIONS.map(function (d) { return typeof d === 'string' ? { lens: d, model: undefined } : d })
const LENS_MODEL = {}
LENSES.forEach(function (l) { if (l.model) LENS_MODEL[l.lens] = l.model })
// Short display name for a lens ('security: authz...' -> 'security') -- log lines only.
function lensShortName(lensText) { return lensText.split(':')[0] }
const REFUTE_ANGLES = [
  'Try to make it NOT reproduce: find inputs or code paths where the claimed issue does not actually occur.',
  'Attack the fix: is the proposed fix wrong, unnecessary, or worse than leaving it alone?',
  'Check the premise: does the reviewer misunderstand the surrounding code or contract?',
]
// VERIFIER SCOPE RULE (G#76, a website project 2026-07-10 -- appended to EVERY verifier prompt): when the
// target is a DIFF, "pre-existing, not introduced by this change" is a false-negative GENERATOR as a
// terminal refutation. Measured 2x in one run: two findings were killed 0/3 and 1/3 on a factually
// CORRECT "the old code did this too" premise while the diff had widened the harm (a ~300ms silent
// window stretched to a 10s ceiling; a hidden-after-success glitch made visible and re-usable) --
// both warranted fixes that shipped in the same commit. Severity is a function of the diff even when
// the mechanism is not, so the verifier must weigh worsening, not just introduction.
const SCOPE_RULE = '\nSCOPE (when the target is a diff): "this defect is pre-existing / not introduced by this change" ' +
  'is NOT by itself a refutation. Ask instead: does this diff INCREASE the defect\'s exposure, frequency, or ' +
  'severity (e.g. widen a silent failure window, make a hidden broken state user-visible or re-usable, put an ' +
  'old flaw on a hot path)? Only a defect that is BOTH pre-existing AND not worsened by this diff is out of ' +
  'scope. ANSWER THIS IN THE `scope_verdict` FIELD, NEVER BY REFUTING (G#351): set scope_verdict=' +
  '"preexisting_not_worsened" and LEAVE refuted=false. `refuted` means the claim is WRONG; a real defect that ' +
  'is merely out of scope for this diff is NOT wrong, and refuting it makes it indistinguishable from a claim ' +
  'the panel actually killed. Use scope_verdict="in_scope" when the diff introduces or worsens it, and ' +
  '"not_a_diff_target" when the target is not a diff at all.'
// PROVENANCE RULE (G#58, a website project 2026-07-09 -- appended to EVERY verifier prompt): a receive-mode
// panel refuted an external provenance challenge by counting the project's OWN propagated copies of
// the disputed figure as corroboration -- all 3 verifiers cited "corroborated in three project
// files" where the three files were written the same day, in one session, from ONE derivation:
// three copies of one claim. That is the global correlated-artifacts rule ("shared generated-
// artifact consensus is not independent evidence") firing INSIDE the fleet, and it would
// false-refute a CORRECT provenance challenge whenever a project has propagated its own error into
// multiple files -- exactly the drift scenario the rule exists for.
const PROVENANCE_RULE = '\nPROVENANCE (when the claim disputes a figure\'s provenance or evidence base -- e.g. "this ' +
  'number exceeds the documented evidence", "where does this figure come from"): trace the disputed figure to its ' +
  'ORIGINAL derivation. Same-session / same-source copies of the figure -- however many files repeat it -- are ONE ' +
  'attestation, never corroboration: propagated artifacts are correlated, so N agreeing copies are N copies of one ' +
  'claim. Do NOT refute a provenance challenge by counting copies; refute it only by locating a genuinely independent ' +
  'derivation of the figure (and name it in your reason).'
// SOURCE-AUTHENTICATION RULE (G#89 -- appended to BOTH external-review verifier prompts): authenticate the
// reviewer's artifact quotes against real source BEFORE judging. Absent => the observation is fabricated
// (invalid, however plausible the prose); unlocatable => unproven (abstain), never a silent confirm or a
// refute-on-inaccessibility. `f.artifact_quotes` (parsed upstream) tells the verifier exactly what to locate.
function SOURCE_AUTH_RULE(f) {
  const qs = (f && f.artifact_quotes) || []
  return '\nSOURCE-AUTHENTICATION (do this FIRST, before judging): locate each string this claim quotes ' +
    'from the artifact in the REAL source (grep/read the file). ' +
    (qs.length ? 'Artifact quotes to authenticate: ' + JSON.stringify(qs) + '. ' : 'This claim lists no artifact quotes; quote_evidence=[]. ') +
    'For EACH quote emit a quote_evidence entry: status="located" (found verbatim -- give source_path+location), ' +
    '"absent" (NOT in the source -- the observation is fabricated/misquoted, so the claim is INVALID however ' +
    'plausible its prose), or "unlocatable" (you could not access the source -- set abstain=true, do NOT refute ' +
    'on that basis; a human adjudicates). List every file you opened in sources_opened; an absence/novelty ' +
    'claim ("no equivalent exists", "in neither X nor Y") is only valid if the denied source is in sources_opened.'
}
// MECHANICAL-REPRO RULE (G#113, a sync project 2026-07-11 -- appended to EVERY verifier prompt): when the
// finding/fix's correctness is a DETERMINISTIC MECHANICAL question (shell/grep/regex/glob semantics,
// escaping, quoting, parse behavior, exit codes, string/number edge cases), the verifier RUNS a minimal
// repro and QUOTES the run -- model reasoning is NOT a valid substitute, because a plausible chain of
// reasoning about grep/regex/escaping is exactly what is wrong in these cases. Measured: a 6-Opus-agent
// fleet (~427K tokens) CONFIRMED a finding AND proposed a grep fix that a 5-second 9-fixture repro proved
// still false-passes (the cited trigger survived the proposed fix) -- the verifier reasoned about the grep
// instead of running it. Reserve reasoning for the JUDGMENT axes (severity, scope, YAGNI, fit). The repro
// must stay within the read-only guard: use stdin/pipes/process-substitution (e.g. `printf '%s\\n' a b |
// grep -c X`; `echo $?`), NOT fixture files written to disk and NOT output redirection -- most mechanical
// claims need no file at all. Sibling of G#34 (never adjudicate escape-sensitive shell behavior from a
// retyped one-liner -- run it) and the global "green tests are necessary but not sufficient" family.
const MECHANICAL_REPRO_RULE = '\nMECHANICAL REPRO (when the claim/fix turns on a DETERMINISTIC MECHANICAL ' +
  'question -- shell/grep/regex/glob semantics, escaping, quoting, parse behavior, exit codes, string/number ' +
  'edge cases): do NOT reason to a verdict. RUN a minimal repro and quote the exact command + its real output ' +
  'in your reason; the run is the evidence, model reasoning about the mechanic is not. Especially for a ' +
  'proposed FIX, feed the finding\'s OWN cited trigger through the fix and confirm it no longer fires -- a fix ' +
  'that survives its own trigger is refuted. Keep the repro read-only: stdin/pipes/process-substitution only ' +
  '(e.g. `printf \'%s\\n\' foo bar | grep -c baz`), never a file written to disk and never output redirection.'
// GROUNDING RULE (G#154, 2026-07-13 -- appended to the GENERATE-mode verifier prompt; the receive paths
// carry the equivalent inside SOURCE_AUTH_RULE): a verdict is valid only if the verifier actually OPENED
// the sources its verdict turns on. Measured 3x on LIVE (not dead) verifiers -- "cross-checked MEMORY.md /
// no analog there", "documented in neither lifecycle skill", "F5 landed" -- each asserted an absence/novelty
// WITHOUT opening the cited source (its own sources-opened list omitted it); the failure recurred inside the
// verifier built to catch it. G#78's dead-lens gate does not catch an ungrounded LIVE lens. Verifier-attested
// (sources_opened on VERDICT_SCHEMA below) + prompt-enforced here, NOT code-re-checked. Sibling of G#42 (a
// coverage lens enumerates ground truth) and G#62 (grep the CONCEPT in the real source, not the keyword).
const REMIT_RULE = '\nREMIT (G#656): the lens above is your REMIT. If you notice something real-looking ' +
  'OUTSIDE it -- especially a claim whose argument depends on facts you CANNOT CHECK from the artifact ' +
  '(how the business actually operates, who contacts whom, whether two operational statements can both ' +
  'be true, what the owner intended) -- do NOT report it as an ordinary finding. A scope sentence alone ' +
  'is what already failed: the working form names the DISPOSITION. Set out_of_remit:true on that ' +
  'finding, title it \"OUT-OF-SCOPE -- needs operational review\", give it severity \"low\", and propose ' +
  'NO rewrite in `fix` (state what you observed and what someone would have to know to settle it). Such ' +
  'an observation is surfaced to the caller SEPARATELY and never escalated as a finding -- the finding ' +
  'you were not equipped to make is the one most likely to be WRONG, even though every byte you quoted ' +
  'is real; what is wrong is the INFERENCE, in a domain you had no access to.'
const GROUNDING_RULE = '\nGROUNDING (G#154): your verdict is valid only if you actually OPENED the sources it ' +
  'turns on -- list every file you read or grepped in sources_opened. An ABSENCE / NOVELTY / REACHABILITY claim, ' +
  'in EITHER direction (refuting a finding via "X is not called/guarded/handled anywhere", "it is already handled ' +
  'elsewhere", "no equivalent exists" -- OR confirming one), is INVALID unless the source it denies is in ' +
  'sources_opened; grep the behavioral CONCEPT (not just the keyword) in the real source before asserting absence. ' +
  'Do not certify from reasoning a claim you did not ground in the source.'

// FIX-DIRECTION RULE (G#244, a sensitive-data project 2026-07-18 -- appended to receive-mode verifier prompts
// ONLY): a VALID finding does not imply a VALID fix. Measured: an external review's finding was byte-
// accurate (a real silent-strand), but its proposed fix ("resurface on ANY non-OK store read") would
// mass-resurface every auto-handled record on a single transient glitch -- reintroducing the exact flap
// the current conservative guard exists to prevent. A reviewer right about the DEFECT was wrong about the
// REPAIR; implementing the suggested fix verbatim would have SHIPPED a new defect. So the fix is graded on
// its OWN axis (fix_direction), and attacking the fix NEVER changes the `refuted` verdict on the finding.
// Receive-mode only: REFUTE_ANGLES is SHARED with generate mode (whose `fix` is the fleet's own suggestion,
// and whose VERDICT_SCHEMA has no fix_direction) -- so this const is concatenated ONLY on the receive paths.
const FIX_DIRECTION_RULE = '\nFIX DIRECTION (grade the reviewer\'s PROPOSED FIX on its OWN axis, SEPARATELY from ' +
  'whether the finding is valid): the finding can be VALID while its proposed fix is a regression. In fix_direction ' +
  'report "sound" (addresses the issue without a new defect), "reintroduces_guarded_failure" (the fix would ' +
  'reintroduce the exact failure the current code\'s conservatism deliberately guards against -- e.g. ' +
  '"resurface/retry on ANY error" where the narrow current guard exists to avoid a flap; check WHY the current code ' +
  'is conservative before endorsing a broader fix), "worse_or_unnecessary" (wrong, unnecessary, or worse than ' +
  'leaving it alone for any other reason), "no_fix_proposed" (the reviewer proposed no concrete fix), or ' +
  '"cannot_assess". Scrutinizing the fix must NEVER change your `refuted` verdict on the FINDING: a bad proposed ' +
  'fix does not refute a real finding, and a real finding does not launder a bad fix into apply-as-is.'
// (G#107's design-target framing is NOT a single appended rule -- it is delivered by rewriting the receive
// prompts in place: the CQ_* consequence fragments + _DESIGN schema, the OBS_INTRO/OBS_DEFAULT observation
// fragments, and the REVIEW_NOUN/REVIEW_LABEL/SPLIT_OBS_TARGET parse fragments, all defined near IS_DESIGN.)
// FIX_DIRECTION_FIELD (G#244): merged into BOTH receive verdict schemas so every external-review finding's
// PROPOSED FIX is graded separately from the finding. Generate-mode findings keep the plain VERDICT_SCHEMA
// (no fix_direction) -- the fix there is the fleet's own suggestion, out of this kernel's scope.
// SCOPE_VERDICT_FIELD (G#351, 2026-08-03). SCOPE_RULE is concatenated into EVERY verifier prompt and
// asks a SCOPE question ("is this defect pre-existing AND not worsened?") -- but until now no verdict
// schema had a field to ANSWER it, and the rule directed the answer into free-text `reason`. A verifier
// judging "real, but pre-existing and not worsened" therefore had no channel but `refuted: true`, and
// gateDecision bins on `refuted` alone -- so a REAL defect ruled merely out-of-scope landed in refuted[]
// indistinguishable from one the panel had actually killed. That is a VALIDITY verdict carrying a SCOPE
// judgment. Measured (G#351): three findings whose verifiers wrote "upheld -- the mechanism holds" and
// "NOT REFUTED. The finding holds, and I confirmed it by execution" were binned as killed; one was a live
// duplicate-order path, recovered only because a completeness critic re-derived it.
// The field separates the axes WITHOUT touching gateDecision: `refuted` keeps meaning "the claim is
// wrong", and scope_verdict says whether a NON-refuted defect is in scope for THIS diff. A finding
// refuted purely on scope is now machine-visible instead of silently indistinguishable.
const SCOPE_VERDICT_FIELD = {
  scope_verdict: { type: 'string', enum: ['in_scope', 'preexisting_not_worsened', 'not_a_diff_target'],
    description: 'SCOPE, judged SEPARATELY from validity (never a substitute for `refuted`). in_scope = the defect is introduced by, or worsened in exposure/frequency/severity by, this diff. preexisting_not_worsened = the defect is REAL but predates this diff AND this diff does not worsen it -- use this INSTEAD of refuting a defect you believe is real; refuted is for a claim that is WRONG. not_a_diff_target = the review target is not a diff, so the scope question does not apply.' },
}

const FIX_DIRECTION_FIELD = {
  fix_direction: { type: 'string', enum: ['sound', 'reintroduces_guarded_failure', 'worse_or_unnecessary', 'no_fix_proposed', 'cannot_assess'],
    description: 'Grade the reviewer\'s PROPOSED FIX, SEPARATELY from whether the finding is valid. reintroduces_guarded_failure = the fix would reintroduce the exact failure the current code\'s conservatism deliberately guards against (e.g. broadening a narrow guard so a transient glitch re-fires the gated action); worse_or_unnecessary = otherwise wrong/unneeded/worse than leaving it alone; no_fix_proposed = the reviewer proposed no concrete fix; cannot_assess = you could not judge it. A non-sound fix NEVER refutes a valid finding.' },
}

// FINDING_SCHEMA (G#78, 2026-07-10 -- two changes from a sensitive-data project's dead-lens incident):
//  1. `examined` is a REQUIRED proof-of-work field: a lens that returns zero findings must say what it
//     inspected and why the target is clean FOR THIS LENS. A trivial value ("test", "n/a") marks the
//     lens DEGENERATE -> isDegenerateLens() -> one re-dispatch, then a dead-lens coverage hole. Without
//     it, a lens that never really ran is indistinguishable from a clean pass (that incident: a coverage lens
//     answered with the literal summary "test" + zero findings and the run aggregated to "GO").
//  2. Size caps (maxItems / maxLength) shrink schema pressure: a heavy probe prompt + an unbounded
//     schema is retry-cap-prone (3x "StructuredOutput retry cap (5) exceeded" in one session).
//     The caps + the "zero findings is valid" prompt line let a clean lens return SMALL and fast.
// G#163 axis fields (stateful_write_path + axis_coverage.{time,identity,proof_shape}) are SCHEMA-optional (the schema is shared
// across all lenses; a required field would add StructuredOutput retry-cap pressure to every lens).
// Enforcement is CODE-side and keyed to lens METADATA: axisCoverageHole(review, lens) requires them
// ONLY for the DESIGNATED write-path lens (requireAxisDeclaration:true), where an omitted/non-boolean
// classification is a coverage hole -- so the write-path lens cannot escape by omission (the G#163 v1
// gap, external review 2026-07-14) while non-designated lenses and non-stateful targets never false-fire.
const FINDING_SCHEMA = {
  type: 'object', additionalProperties: false, required: ['findings', 'examined'],
  properties: {
    examined: { type: 'string', maxLength: 900, description: 'What you ACTUALLY inspected for this lens (files, diff hunks, paths) -- ALWAYS required and substantive, whether or not you report findings -- and, if findings is empty, why the target is clean for this lens specifically. Concrete and specific; a placeholder here marks this lens dead and voids its coverage.' },
    findings: {
      type: 'array', maxItems: 30,
      items: {
        type: 'object', additionalProperties: false, required: ['title', 'file', 'severity', 'fix'],
        properties: {
          title: { type: 'string', maxLength: 200 },
          file: { type: 'string', maxLength: 300 },
          line: { type: 'string', maxLength: 80 },
          severity: { type: 'string', enum: ['low', 'medium', 'high', 'critical'] },
          fix: { type: 'string', maxLength: 700 },
          // G#656: a lens's stated scope is a PROMPT, not a GATE -- a bounded reviewer WILL report
          // real-looking observations from outside its lane, unmarked, at the same confidence and in
          // the same format as its in-scope work, because it does not know it stepped out. Optional,
          // but must be DECLARED to be settable (additionalProperties:false); absent/false is an
          // ordinary in-remit finding. When true the finding is partitioned out BEFORE verification.
          out_of_remit: { type: 'boolean', description: 'TRUE only if this observation falls OUTSIDE the lens you were given -- in particular if its argument depends on facts you cannot check from the artifact (how the business operates, who contacts whom, whether two operational statements can both hold). Leave absent for ordinary in-remit findings.' },
        },
      },
    },
    // G#161/G#163: TIME/IDENTITY/PROOF-SHAPE axis coverage for the DESIGNATED write-path lens (a dimension
    // with requireAxisDeclaration:true). Schema-OPTIONAL (the schema is shared across lenses; requiring the
    // fields would pressure every lens), but axisCoverageHole(review, lens) code-ENFORCES them for the
    // designated lens: an omitted/non-boolean classification, or stateful=true with any of the three axes
    // empty, pushes a coverage hole -> INCOMPLETE (never GO). Non-designated lenses may omit -- no obligation.
    // proof_shape deliberately carries NO maxLength: a StructuredOutput field cap killed 12 of 15 agents
    // in a measured fleet, and the G#236 `examined` deaths were the same mechanism. The pre-existing 500
    // caps on time/identity are left exactly as they were (not widened, not removed) by this change.
    stateful_write_path: { type: 'boolean', description: 'DESIGNATED write-path lens: REQUIRED as an explicit boolean -- true if the target contains a STATEFUL write path (code that decides what gets written, filed, matched, dedup\'d, or registered against persisted state, G#161), false if not. When true you MUST fill ALL THREE of axis_coverage.time, axis_coverage.identity AND axis_coverage.proof_shape below, even at zero findings. Non-designated lenses may omit this -- it carries no obligation for them.' },
    axis_coverage: {
      type: 'object', additionalProperties: false,
      description: 'REQUIRED (ALL THREE sub-fields -- time, identity, proof_shape -- each substantive) when the designated write-path lens sets stateful_write_path=true; omit otherwise. Your explicit per-axis reasoning EVEN AT ZERO FINDINGS (G#161/G#163).',
      properties: {
        time: { type: 'string', maxLength: 500, description: 'The TIME axis: is any predicate/decision evaluated at a DIFFERENT MOMENT than the fact it encodes (billing-vs-readback, snapshot-vs-use, a batch crossing midnight/DST, a cached "now")? State what you checked and the conclusion.' },
        identity: { type: 'string', maxLength: 500, description: 'The IDENTITY axis: is any correlation/dedup/attribution key NON-UNIQUE (2+ records sharing a person id / email / name+dob, so one event mis-attributes to all)? State what you checked and the conclusion.' },
        proof_shape: { type: 'string', description: 'The PROOF SHAPE axis -- a sample proof certifies only the payload shapes it exercised. Fill it with ONE of two things. (a) If the write is gated on a proof or sample (a "proven"/"verified" flag, a recorded round trip, captured saves, a fixture run, a dry run): list the optional field classes / payload shapes the LIVE population carries, list the classes the proof payload actually carried, and name EVERY class the proof never exercised -- even at zero findings (one live record with an unexercised optional field class can make the target create a duplicate instead of updating while the identity key is byte-correct). (b) If no proof or sample gates this write: say so explicitly ("no proof or sample gates this write") and state what the write IS gated on instead. No length cap: list the classes rather than summarising them.' },
      },
    },
  },
}
// G#236 (measured wf_a801aa95-af0, 2026-07-16): the shared 900-char `examined` cap KILLED both lenses
// of a light-tier axis-declaring run -- each completed its full analysis, then died through the
// StructuredOutput retry cap AND the one degenerate re-dispatch on repeated "/examined: must NOT have
// more than 900 characters" rejections (~376K tokens of real review lost to a field cap; the G#78
// "retry-cap death is schema pressure" clause observed live). Two-part fix: (1) the DESIGNATED axis
// lens (requireAxisDeclaration:true) gets a TIERED cap -- its mandatory classification + axis prose
// compete with `examined` for the same output budget; (2) EVERY lens's prompt states its actual cap
// and tells it to SELF-TRUNCATE rather than overflow (see mkLens) -- the tool layer can only reject a
// too-long report whole, never trim it, so the trim instruction must live model-side.
const EXAMINED_CAP = FINDING_SCHEMA.properties.examined.maxLength   // 900 -- single source, never restate
const EXAMINED_CAP_AXIS = 1800
function schemaForLens(l) {
  const s = JSON.parse(JSON.stringify(FINDING_SCHEMA))
  if (l && l.requireAxisDeclaration === true) s.properties.examined.maxLength = EXAMINED_CAP_AXIS
  return s
}
const VERDICT_SCHEMA = {
  type: 'object', additionalProperties: false, required: ['refuted', 'reason', 'scope_verdict'],
  properties: {
    // Field description = the semantic the model fills against (Trial 9: two verifiers whose prose
    // refuted a claim still set refuted=false -- they answered "is the code fine?" instead of "does
    // the claim survive?"; the description pins the question).
    refuted: { type: 'boolean', description: 'true = the reviewer\'s claim is WRONG or not a real issue (rejected); false = the claim AS WRITTEN survives adversarial scrutiny. This is about the CLAIM, not about whether the code is well-written.' },
    reason: { type: 'string' },
    scope_verdict: SCOPE_VERDICT_FIELD.scope_verdict,   // G#351: scope answered in a FIELD, not smuggled through `refuted`
  },
}
// RECEIVE-REVIEW parse schema (Trial 3 follow-up): splits each external claim into a NEUTRAL
// observation vs claimed_consequence and preserves the verbatim original_text. The split is the
// anti-anchoring lever -- the verifier checks whether the *consequence* actually follows, instead of
// being swayed by confident prose into endorsing a true observation's false consequence (Trial 3).
// claimed_consequence is OPTIONAL: an observation-only claim (dead code, a rename, a missing test) has
// no separable consequence, so the parser OMITS it and that claim is judged on its own merit by the
// generic verifier -- forcing a consequence onto every claim would force-refute the consequence-less
// ones (recall regression, review 2026-06-19).
const RECEIVE_FINDING_SCHEMA = {
  type: 'object', additionalProperties: false, required: ['findings'],
  properties: {
    findings: {
      type: 'array',
      items: {
        type: 'object', additionalProperties: false,
        required: ['title', 'file', 'severity', 'fix', 'observation', 'original_text', 'artifact_quotes'],
        properties: {
          title: { type: 'string' },
          file: { type: 'string' },
          line: { type: 'string' },
          severity: { type: 'string', enum: ['low', 'medium', 'high', 'critical'] },
          fix: { type: 'string' },
          observation: { type: 'string' },        // the NEUTRAL factual claim about the code (what the reviewer says IS there)
          claimed_consequence: { type: 'string' }, // OPTIONAL: the bug/impact asserted to FOLLOW; OMITTED for observation-only claims
          original_text: { type: 'string' },       // the reviewer's verbatim prose for this claim (preserved, may be overconfident)
          // G#89: the strings this claim quotes VERBATIM from the artifact -- the substrings the verifier
          // authenticates against real source (a fabricated/misquoted one invalidates the observation).
          artifact_quotes: { type: 'array', items: { type: 'string' },
            description: 'Every string this finding quotes VERBATIM from the artifact under review (a code token, a config line, a doc line the reviewer reproduces as-is). Extract the exact substrings presented as quotations FROM the target -- NOT the reviewer\'s own prose. Empty [] if the finding quotes nothing verbatim from the artifact.' },
        },
      },
    },
  },
}
// G#89/G#154: an external-review verdict must GROUND itself in source, not self-assert. Each quote the
// finding lifts from the artifact is authenticated by the VERIFIER against real source (it has read/grep
// tools) and its status reported here; the verifier also lists the sources it opened. (Auth is thus
// verifier-attested -- the enforce gates on the reported status, it does not independently re-grep.)
// Merged into BOTH receive verdict schemas (consequence + observation-only) so every external finding is
// source-authenticated (F1); generate-mode findings keep the plain VERDICT_SCHEMA (no auth fields).
const RECEIVE_SOURCE_AUTH_FIELDS = {
  sources_opened: { type: 'array', items: { type: 'string' },
    description: 'Every source file/ref you actually read or grepped to check this claim (repo-relative path, optionally :line). An absence/novelty claim ("no equivalent exists", "documented in neither X nor Y") is INVALID unless the source it denies is in this list.' },
  quote_evidence: { type: 'array',
    items: { type: 'object', additionalProperties: false,
      required: ['quote', 'status'],
      properties: {
        quote: { type: 'string', description: 'the artifact_quote you authenticated' },
        status: { type: 'string', enum: ['located', 'absent', 'unlocatable'],
          description: 'located = found verbatim in the real source; absent = NOT in the source (fabricated/misquoted); unlocatable = you could not access the source to check' },
        source_path: { type: 'string', description: 'file where located (empty if absent/unlocatable)' },
        location: { type: 'string', description: 'line/section where located (empty if absent/unlocatable)' },
      } },
    description: 'ONE entry per artifact_quote on the finding. If artifact_quotes is empty this is []. You MUST cover every artifact_quote -- a missing one counts as unauthenticated.' },
  abstain: { type: 'boolean', description: 'true = you could NOT authenticate the claim\'s load-bearing evidence (a quote is unlocatable / source unavailable), so you decline to confirm OR refute. NOT the same as refuted.' },
}
// G#154: the GENERATE-mode verdict also enumerates sources_opened (reuse the receive field's exact contract).
// A LIVE verifier's ungrounded absence/novelty claim is the failure G#78's dead-lens gate misses; the field
// captures the grounding, GROUNDING_RULE enforces it in the prompt. OPTIONAL (verifier-attested, NOT code-
// re-checked -- like the receive field), so it adds no StructuredOutput retry pressure to the generate burst.
// Assigned after RECEIVE_SOURCE_AUTH_FIELDS is defined; RECEIVE_OBSERVATION_VERDICT_SCHEMA (which spreads
// VERDICT_SCHEMA.properties) then re-merges the same field from RECEIVE_SOURCE_AUTH_FIELDS -- a harmless no-op.
VERDICT_SCHEMA.properties.sources_opened = RECEIVE_SOURCE_AUTH_FIELDS.sources_opened
// Receive-mode verifier verdict: `refuted` still gates (gateDecision unchanged), but the verifier
// also records whether the observation is accurate vs whether the consequence follows -- so a
// true-observation / false-consequence claim (the Trial 3 failure) is auditable, not just a boolean.
// G#89: the source-auth fields (RECEIVE_SOURCE_AUTH_FIELDS) are merged in below the literal.
const CONSEQUENCE_VERDICT_SCHEMA = {
  type: 'object', additionalProperties: false,
  required: ['observation_accurate', 'consequence_follows', 'refuted', 'reason'],
  properties: {
    // Field descriptions pin the SEMANTICS the model fills against (Trial 9 verdict-label drift: a
    // verifier whose reason said "the code PREVENTS the claimed bug" set consequence_follows=true --
    // it answered "is the code coherent?" instead of "does the reviewer's claimed bug occur?", and
    // two such votes false-confirmed a false claim through the majority gate).
    observation_accurate: { type: 'boolean', description: 'true = what the reviewer says IS in the code is actually there, for the EXACT identifiers/functions named in the claim.' },
    consequence_follows: { type: 'boolean', description: 'true = the reviewer\'s CLAIMED bug/impact actually occurs given this code; false = the code prevents or contradicts the claimed impact. This asks about the CLAIMED BUG -- if the code is fine and the claimed bug does NOT happen, this is false.' },
    refuted: { type: 'boolean', description: 'true = the claim is REJECTED (observation wrong OR consequence does not follow); false = the claim as written survives. About the CLAIM, never about code quality.' },
    reason: { type: 'string' },
  },
}
// G#89: merge the source-auth fields into the consequence verdict, and require quote_evidence + abstain.
// sources_opened stays optional in the schema -- it is VERIFIER-REPORTED and prompt-enforced (the code
// enforce gates on quote_evidence.status, NOT on sources_opened). Mutating the const's members is legal
// (const pins the binding, not the object) and runs at load, before runVerifier.
Object.assign(CONSEQUENCE_VERDICT_SCHEMA.properties, RECEIVE_SOURCE_AUTH_FIELDS, FIX_DIRECTION_FIELD, SCOPE_VERDICT_FIELD)   // G#244: fix_direction; G#351: scope_verdict
CONSEQUENCE_VERDICT_SCHEMA.required.push('quote_evidence', 'abstain', 'fix_direction')
// G#107: a DESIGN-target variant of the consequence verdict schema -- SAME fields, but observation_accurate and
// consequence_follows are reworded for a design/plan artifact so the FIELD DESCRIPTIONS (which pin the model's
// semantics -- Trial 9 verdict-label drift) do NOT contradict the design frame. Cloned from the fully-merged
// consequence schema, so it inherits the source-auth + fix_direction fields. Used by runVerifier only when
// REVIEW_TARGET_KIND==='design'. reconcileConsequence still applies (both fields present), unchanged.
const CONSEQUENCE_VERDICT_SCHEMA_DESIGN = JSON.parse(JSON.stringify(CONSEQUENCE_VERDICT_SCHEMA))
CONSEQUENCE_VERDICT_SCHEMA_DESIGN.properties.observation_accurate.description = 'true = the DESIGN actually specifies what the reviewer says it does (check the design text), and any claim it makes about the EXISTING code it builds on is true. About the design AS WRITTEN, not about whether the committed code already behaves this way.'
CONSEQUENCE_VERDICT_SCHEMA_DESIGN.properties.consequence_follows.description = 'true = the reviewer\'s CLAIMED defect actually occurs when the design is IMPLEMENTED AS WRITTEN; false = it provably would NOT occur even as implemented (the design\'s own mechanism prevents it). The current committed code NOT yet exhibiting the defect is EXPECTED for an unimplemented design and is NEVER a basis for false.'
// observation-only EXTERNAL findings (no claimed_consequence) still authenticate quotes (G#89 F1): the
// generic VERDICT_SCHEMA (refuted/reason) plus the same source-auth fields.
const RECEIVE_OBSERVATION_VERDICT_SCHEMA = {
  type: 'object', additionalProperties: false,
  required: ['refuted', 'reason', 'quote_evidence', 'abstain', 'fix_direction', 'scope_verdict'],   // G#244: fix_direction; G#351: scope_verdict
  properties: Object.assign({}, VERDICT_SCHEMA.properties, RECEIVE_SOURCE_AUTH_FIELDS, FIX_DIRECTION_FIELD),
}
// NORMALIZE_SCHEMA (review 2026-06-19 round 3): the A.findings normalize is a 1:1 transform, so each
// output must carry `source_index` = the 0-based index of the input it came from. That lets the caller
// enforce EXACTLY-one coverage (a permutation of 0..N-1) instead of a bare count check -- a count check
// passes even when the LLM drops finding A and duplicates B, which is a silent drop.
const NORMALIZE_SCHEMA = {
  type: 'object', additionalProperties: false, required: ['findings'],
  properties: {
    findings: {
      type: 'array',
      items: {
        type: 'object', additionalProperties: false,
        required: ['title', 'file', 'severity', 'fix', 'observation', 'original_text', 'artifact_quotes', 'source_index'],
        properties: {
          title: { type: 'string' },
          file: { type: 'string' },
          line: { type: 'string' },
          severity: { type: 'string', enum: ['low', 'medium', 'high', 'critical'] },
          fix: { type: 'string' },
          observation: { type: 'string' },
          claimed_consequence: { type: 'string' }, // optional, as in RECEIVE_FINDING_SCHEMA
          original_text: { type: 'string' },
          artifact_quotes: { type: 'array', items: { type: 'string' }, // G#89: verbatim artifact quotes, as in RECEIVE_FINDING_SCHEMA
            description: 'Every string this finding quotes VERBATIM from the artifact (as in RECEIVE_FINDING_SCHEMA). Empty [] if none; if the input finding has no verbatim quote, use [].' },
          source_index: { type: 'integer' },        // 0-based index of the input finding this entry normalizes
        },
      },
    },
  },
}
// ---------------------------------------------------------------------------------------------
// G#401 HEADLINE ADJUDICATION (doc leg c67383c 2026-08-09; runnable leg 2026-08-09f)
// ---------------------------------------------------------------------------------------------
// A review's HEADLINE is its own claim with its own test. A valid FINDING never authenticates the
// VERDICT built on it -- this is G#243 one level up (a verified quote authenticates only the BYTES,
// never the MECHANISM  ->  a valid FINDING never authenticates the VERDICT).
//
// The discriminating question is NARROWER than the findings: did the artifact fail to do what IT
// CLAIMED to do? A finding can be entirely VALID and still irrelevant to that question, because it
// attacks scope the artifact explicitly declared as REMAINING, or a tradeoff the artifact argued for
// ON THE RECORD.
//
// MEASURED (the case that produced the row): a review returned NO-GO on a five-row closeout with 8
// findings; all 19 citations byte-checked and 7 of 8 mechanisms were real -- but the bucket
// distribution was 4 NEW (all P3, NONE of them the harm its row claimed to close), 1 STATED-REMAINING
// (the row's own text carried it as needing its own design), 3 DELIBERATE-DOCUMENTED-TRADEOFF (one of
// them the very fail-open the row shipped on purpose). ZERO findings showed a row closed while the
// harm that row claimed to close remained. So the headline was WRONG while the findings were mostly
// RIGHT, and reporting either "the review is valid" or "the review is invalid" would have been false.
//
// WHY THE VERDICT IS DERIVED, NOT ASKED: letting the classifier return `headline_upheld` directly
// would re-create the very defect -- one agent's summary judgment standing in for the distribution.
// The agent buckets each finding; adjudicateHeadline() computes the verdict from the buckets in plain
// code. The agent supplies evidence, the code supplies the verdict.
const HEADLINE_BUCKETS = ['NEW', 'STATED-REMAINING', 'DELIBERATE-DOCUMENTED-TRADEOFF', 'ALREADY-REFUTED', 'SEPARATE-OPEN-ROW']
const HEADLINE_SCHEMA = {
  type: 'object', additionalProperties: false, required: ['buckets'],
  properties: {
    buckets: {
      type: 'array',
      // EXACTLY one entry per input finding -- coverage is proven as a {0..N-1} permutation
      // (headlineCoverage), never a bare count: a drop+duplicate keeps the count exact.
      items: {
        type: 'object', additionalProperties: false,
        required: ['source_index', 'bucket', 'contradicts_artifact_claim', 'reason'],
        properties: {
          source_index: { type: 'integer',
            description: '0-based index of the finding in the FINDINGS array you were given. Return EXACTLY ONE entry per input finding -- do not drop, merge, or duplicate any.' },
          bucket: { type: 'string', enum: HEADLINE_BUCKETS,
            description: 'This finding\'s relation to the ARTIFACT\'S OWN CLAIM TEXT (not to the code, and not to whether the finding is correct). NEW = the artifact\'s claim text does not address this at all. STATED-REMAINING = the artifact\'s own text carries this as still open / needing its own design / explicitly out of scope. DELIBERATE-DOCUMENTED-TRADEOFF = the artifact argued for this on the record as an intentional choice. ALREADY-REFUTED = the artifact\'s text already addresses this claim and refutes it. SEPARATE-OPEN-ROW = it belongs to a different tracked item, not to what this artifact claimed to do.' },
          contradicts_artifact_claim: { type: 'boolean',
            description: 'Answer ONLY this question: does this finding show that the artifact FAILED TO DO WHAT IT CLAIMED TO DO -- i.e. the specific harm the artifact claimed to close is still present? VALIDITY IS NOT THE QUESTION: a finding can be entirely valid, byte-accurate and real, and still be false here. SEVERITY IS NOT THE QUESTION either: a genuine critical defect the artifact never claimed to fix is false here. Set true ONLY when the artifact\'s own claim text says it closed X and this finding shows X is still open.' },
          reason: { type: 'string',
            description: 'One or two sentences. Quote or name the part of the artifact\'s claim text you judged against. If you set contradicts_artifact_claim=true, name the specific claim it contradicts.' },
        },
      },
    },
  },
}
// Coverage proof for the bucket pass: accept ONLY a {0..N-1} permutation -- each input finding
// bucketed exactly once. Mirrors normalizeCoverage's discipline (a bare count passes a drop+dup).
function headlineCoverage(buckets, inputLen) {
  if (!Array.isArray(buckets) || buckets.length !== inputLen) return false
  const seen = new Array(inputLen).fill(false)
  for (const b of buckets) {
    if (!b || !Number.isInteger(b.source_index)) return false
    const i = b.source_index
    if (i < 0 || i >= inputLen || seen[i]) return false
    if (HEADLINE_BUCKETS.indexOf(b.bucket) === -1) return false
    if (typeof b.contradicts_artifact_claim !== 'boolean') return false
    seen[i] = true
  }
  return true
}
// Derive the headline verdict from the DISTRIBUTION, in code. UPHELD requires at least one finding
// that is BOTH new to the artifact's claim text AND shows a claimed harm still standing. Everything
// else -- however valid, however severe -- leaves the headline NOT-UPHELD, which is exactly the
// measured case (4 NEW, 0 contradicting).
function adjudicateHeadline(buckets) {
  const distribution = {}
  HEADLINE_BUCKETS.forEach(function (b) { distribution[b] = 0 })
  buckets.forEach(function (b) { distribution[b.bucket] += 1 })
  const upheldBy = buckets.filter(function (b) { return b.bucket === 'NEW' && b.contradicts_artifact_claim === true })
  return { verdict: upheldBy.length ? 'UPHELD' : 'NOT-UPHELD', distribution: distribution, upheldBy: upheldBy }
}
// Dedup + tier synthesis (added 2026-06-19, Trial 1 follow-up). Semantic dedup is a judgment
// call (two lenses word the same gap differently), so it is an agent, not string-matching.
const SYNTH_SCHEMA = {
  type: 'object', additionalProperties: false, required: ['issues'],
  properties: {
    issues: {
      type: 'array',
      items: {
        type: 'object', additionalProperties: false,
        required: ['title', 'file', 'severity', 'tier', 'dimensions', 'source_ids', 'merged_count', 'fix'],
        properties: {
          title: { type: 'string' },
          file: { type: 'string' },
          line: { type: 'string' },
          severity: { type: 'string', enum: ['low', 'medium', 'high', 'critical'] },
          tier: { type: 'string', enum: ['primary', 'secondary'] },
          dimensions: { type: 'array', items: { type: 'string' } },
          source_ids: { type: 'array', items: { type: 'string' } },  // ids of the confirmed findings merged into this issue (coverage guarantee)
          merged_count: { type: 'integer' },
          fix: { type: 'string' },
        },
      },
    },
  },
}

// --- Pure decision helpers (unit-tested in trials/gate-logic.test.js -- KEEP IN SYNC). ---
// gateDecision: refute-by-default, strict majority of EXPECTED votes confirms. A crashed/missing
// verifier (null) is NOT silently a real refute: if the finding failed to confirm ONLY because
// verifiers crashed (it could still have reached majority had they run), flag needsReverify
// instead of dropping it -- so an infra/rate-limit failure never silently sinks a real finding.
function gateDecision(votes, expected) {
  const live = votes.filter(Boolean)
  const crashed = votes.length - live.length
  // G#89: an ABSTAIN (a receive-mode verifier that could not authenticate the load-bearing evidence -- a
  // quote is unlocatable/uncovered) is NEITHER a confirm nor a refute. It is excluded from the confirming
  // count, but -- like a crash -- it counts toward whether the finding could STILL reach majority if
  // re-adjudicated, so an unresolved finding is re-verified rather than silently dropped (crash => retry,
  // abstain => needsReverify). A generate-mode verdict has no `abstain` field, so `abstain !== true` is
  // always true there and `confirming` equals the old `notRefuted` -- fully backward compatible.
  const abstained = live.filter(function (v) { return v && v.abstain === true }).length
  const confirming = live.filter(function (v) { return v && v.abstain !== true && v.refuted === false }).length
  // G#351: scope is reported ALONGSIDE the gate, never folded into it. gateDecision still keys ONLY
  // on refuted/abstain -- widening the gate itself is what would re-create the collapse this fixes.
  const scopedOut = live.length > 0 && live.every(function (v) { return v && v.scope_verdict === 'preexisting_not_worsened' })
  const confirmed = confirming > expected / 2
  const needsReverify = !confirmed && (confirming + crashed + abstained) > expected / 2
  return { confirmed: confirmed, needsReverify: needsReverify, crashed: crashed, abstained: abstained, scopedOut: scopedOut }
}
// isDegenerateLens (G#78; hardened per the 2026-07-10 external review P1): a lens result that is
// not credible evidence the dimension was reviewed. EVERY lens response -- with or without findings
// -- must carry a substantive `examined` proof-of-work. The first cut short-circuited on
// findings.length > 0 ("findings = real work"), which left a one-placeholder-finding response with
// examined:"test" fully excused: the verifiers refute the junk finding, coverageHoles stays empty,
// and the run returns COMPLETE with 0 confirmed -- that incident's false-GO wearing a findings-array
// disguise. (The original dead lens was the zero-findings variant of the same shape.)
// Null/missing findings is degenerate by definition. The 40-char floor is deliberately low: it
// catches placeholders ("test", "n/a", "done", "looks clean"), not honest but terse descriptions;
// the schema description demands specifics, so real lenses clear it easily. NOTE the caller keeps a
// still-degenerate lens's findings for adversarial verification (recall) -- degeneracy kills the
// lens's COVERAGE certification, never the evidence.
function isDegenerateLens(review) {
  if (!review || !Array.isArray(review.findings)) return true
  return String(review.examined || '').trim().length < 40
}
// axisCoverageHole (G#163; hardened 2026-07-14 after an external review; third axis 2026-10-11):
// MACHINE-ENFORCE the G#161 write-path TIME/IDENTITY/PROOF-SHAPE axes for the DESIGNATED write-path
// lens. The obligation keys on lens
// METADATA (`requireAxisDeclaration:true` on the dimension object) -- NOT on a model-supplied flag,
// and NOT on every lens. The first cut (G#163 v1) self-gated on an OPTIONAL `stateful_write_path` the
// lens could simply OMIT to escape: the write-path lens -- the lens this gate exists for -- could
// return no flag and pass COMPLETE, leaving the silent-coverage path G#161 targets WIDE OPEN (external
// review 2026-07-14, reproduced). It also attached the obligation to EVERY lens, so an unrelated
// correctness/security/test lens that set the flag inherited axis duties it was never asked
// for. Both fixed here by designation:
//   - A NON-designated lens (no `requireAxisDeclaration`) owes NOTHING -> return null immediately
//     (correctness/security/test lenses are never burdened; custom dimensions opt in via the same
//     metadata, so this stays custom-dimension-robust WITHOUT keying on brittle lens-name matching).
//   - The DESIGNATED lens MUST CLASSIFY: `stateful_write_path` must be an explicit boolean. Omitted or
//     non-boolean -> coverage hole (the model cannot silently skip the classification it was told to
//     make -- closing the v1 omission escape). `false` -> valid non-stateful pass (NO false-fire on a
//     non-stateful target). `true` -> ALL THREE axes required (TIME, IDENTITY, PROOF_SHAPE; >= AXIS_MIN
//     trimmed chars each, one shared floor) else a hole naming every short axis.
// PROOF_SHAPE (a sensitive-data project, 2026-10-08): a write gated on a sample proof is certified only for the payload
// shapes that proof exercised; the axis owes either the live-vs-proof field-class inventory or an
// explicit "no proof or sample gates this write" plus what does gate it.
// SCOPE OF ENFORCEMENT (honest per the review's F3): this enforces the axis-field CLASSIFICATION +
// SHAPE (an explicit boolean, and non-trivial-length axis strings when true), NOT the SEMANTIC QUALITY
// of the reasoning -- a 20-char floor cannot prove a real case was constructed on any axis. Semantic
// quality stays reviewer-attested, exactly like isDegenerateLens's proof-of-work floor. INCOMPLETE is
// the safe/observable direction. Returns null when clean, else a reason string. Pure, takes (review,
// lens); unit-tested in trials/gate-logic.test.js -- KEEP IN SYNC.
const AXIS_MIN = 20
function axisCoverageHole(review, lens) {
  if (!lens || lens.requireAxisDeclaration !== true) return null   // only the DESIGNATED write-path lens owes this
  if (!review) return null                                         // a null review is a dead lens, handled upstream
  if (typeof review.stateful_write_path !== 'boolean') {           // the designated lens MUST classify -- omission is not a pass
    return 'designated write-path lens did not return an explicit boolean stateful_write_path (omitted or non-boolean); ' +
      'G#161 requires the write-path lens to CLASSIFY the target -- true=stateful (then all three axes), false=not -- so omission cannot silently pass'
  }
  if (review.stateful_write_path === false) return null            // explicitly non-stateful -> valid pass, no axes owed
  const ax = review.axis_coverage || {}
  const missing = []
  if (String(ax.time || '').trim().length < AXIS_MIN) missing.push('TIME')
  if (String(ax.identity || '').trim().length < AXIS_MIN) missing.push('IDENTITY')
  if (String(ax.proof_shape || '').trim().length < AXIS_MIN) missing.push('PROOF_SHAPE')
  if (!missing.length) return null
  return 'designated write-path lens declared stateful_write_path=true but left the ' + missing.join(' and ') +
    ' axis empty/stub (< ' + AXIS_MIN + ' chars); G#161 requires an explicit case for each even at zero findings' +
    (missing.indexOf('PROOF_SHAPE') !== -1 ? ' (axis_coverage.proof_shape: list the live optional field classes against those the gating proof exercised, or state that no proof or sample gates the write)' : '')
}
// coverageProblems: enforce that the synthesis maps every confirmed finding into EXACTLY ONE issue.
// Returns three buckets -- missing (a confirmed id in no issue -> a dropped finding), duplicate (an id
// in >1 issue -> a double-counted finding), and unknown (a source_id that is not a real confirmed id
// -> the synth invented/mismapped). ANY non-empty bucket means the synth is untrustworthy and the
// caller must fall back to all-confirmed=primary. ("Presence-only" was too weak -- review 2026-06-19.)
function coverageProblems(confirmed, issues) {
  const valid = {}
  confirmed.forEach(function (f) { valid[f._id] = true })
  const count = {}
  const unknown = []
  let empty = 0
  ;(issues || []).forEach(function (it) {
    const ids = it.source_ids || []
    // #8: an issue with NO source_ids traces to no confirmed finding -- an INVENTED/untraceable issue. It
    // touches neither `count` nor `unknown`, so alongside otherwise-complete coverage it evaded all three
    // buckets and leaked into primary. Count it: any empty-source_ids issue fails coverage (forces fallback).
    if (ids.length === 0) empty++
    ids.forEach(function (id) {
      count[id] = (count[id] || 0) + 1
      if (!valid[id]) unknown.push(id)
    })
  })
  return {
    missing: confirmed.filter(function (f) { return !count[f._id] }).map(function (f) { return f._id }),
    duplicate: Object.keys(count).filter(function (id) { return count[id] > 1 }),
    unknown: unknown,
    empty: empty,
  }
}
// normalizeCoverage: trust the A.findings normalize output ONLY if its `source_index` values are
// EXACTLY the set {0..inputLen-1}, each once -- a permutation (review 2026-06-19 round 3). A bare
// count check is insufficient: dropping finding A and duplicating B keeps the count but silently
// loses A. This is the synth path's exactly-one coverage guard applied to the 1:1 normalize: a
// missing index (drop), a repeated index (duplicate), an out-of-range/invented index, an empty array,
// or a crashed (null) normalize all fail closed -> the caller keeps the ORIGINAL findings (still adjudicated
// via the source-authenticated EXTERNAL verifier path, NOT a generic verifier -- the Trial-3 split is lost but
// NO finding is; the caller also pushes a coverageHole -> INCOMPLETE, G#159).
function normalizeCoverage(findings, inputLen) {
  if (!findings || findings.length !== inputLen) return false
  const seen = new Array(inputLen)
  for (let k = 0; k < findings.length; k++) {
    const idx = findings[k] && findings[k].source_index
    if (typeof idx !== 'number' || idx < 0 || idx >= inputLen || seen[idx]) return false
    seen[idx] = true
  }
  for (let j = 0; j < inputLen; j++) { if (!seen[j]) return false }
  return true
}
// expectedNumberedCount: derive the expected finding count from a NUMBERED review's prose -- the max
// leading "N." / "N)" item number at a line start. 0 = unnumbered (guard inactive). The free-prose
// analogue of normalizeCoverage's exactly-one guard: Trial 9 (2026-07-01, the G#16 statistical-gate
// smoke run) caught a 12-claim numbered review losing a claim to a SILENT parse drop -- the A.review
// path had no coverage check at all (Trial 8's 6-claim prose never tripped it). Deterministic and
// fail-open: it only logs and triggers ONE pinned re-parse; it never drops or invents findings.
// leadingItemNumbers: the PRIMARY-level numbered-item numbers of a review, in order. A numbered item is a
// line whose first non-space content is `\d+.` or `\d+)`. Items indented MORE than the first numbered item
// are NESTED sub-list entries (e.g. "it should:\n  1) x\n  2) y" INSIDE one finding) and are EXCLUDED --
// they are not separate findings, so an inner enumeration is not miscounted (adversarial-repro round-3). The
// numbers are parseInt-normalized so '01' and '1' are the same item. The delimiter boundary is `(?!\d)` (a
// NON-digit must follow the . or )) -- this INCLUDES a no-space item like "2.[HIGH]" while EXCLUDING a decimal
// like "2.5" (G#159); expectedNumberedCount, numberingRestarts, AND numberedCoverage MUST share this exact
// definition, or the source-count and the parse-check disagree and a dropped no-space item slips silently.
function leadingItemNumbers(prose) {
  const re = /(?:^|\n)([ \t]*)(\d{1,3})[.)](?!\d)/g
  const out = []
  let baseIndent = null
  let m
  while ((m = re.exec(prose || ''))) {
    const indent = m[1].length
    if (baseIndent === null) baseIndent = indent
    if (indent > baseIndent) continue  // deeper indent = a nested sub-list item, not a top-level finding
    out.push(parseInt(m[2], 10))
  }
  return out
}
// expectedNumberedCount: the highest PRIMARY-level item number -- the expected finding count for a numbered
// review (0 = unnumbered, guard inactive). The free-prose analogue of normalizeCoverage's exactly-one guard.
function expectedNumberedCount(prose) {
  const nums = leadingItemNumbers(prose)
  let max = 0
  for (let i = 0; i < nums.length; i++) if (nums[i] > max) max = nums[i]
  return max
}
// numberingRestarts (#9, adversarial-repro round-2/3): true if a PRIMARY-level item number REPEATS (e.g. two
// sections each numbered 1.2.3.). expectedNumberedCount takes the MAX, which then UNDERCOUNTS a restarting
// review, so the {1..max} permutation proof passes on the FIRST section while a later section is silently
// dropped with an empty coverageHoles. When true the deterministic count is unreliable and the caller flags
// coverage UNVERIFIABLE. (A gap/late-start like 2.3.4. is caught by numberedCoverage, which demands 1..N each
// once; NESTED sub-lists are excluded by leadingItemNumbers so an inner enumeration is not a false restart.)
function numberingRestarts(prose) {
  const nums = leadingItemNumbers(prose)
  const seen = {}
  for (let i = 0; i < nums.length; i++) {
    if (seen[nums[i]]) return true
    seen[nums[i]] = true
  }
  return false
}
// dupTextPrefix: do two parsed findings share the same (normalized) original_text prefix? A bare
// COUNT check passes on drop+DUPLICATE -- observed live in Trial 9 run 5: the parse emitted one
// numbered claim twice and silently dropped another, keeping the count exact. Duplicates make the
// count meaningless, so their presence forces the pinned re-parse below.
function dupTextPrefix(findings) {
  const seen = {}
  for (let k = 0; k < (findings || []).length; k++) {
    const key = String((findings[k] && findings[k].original_text) || '').toLowerCase().replace(/\s+/g, ' ').slice(0, 60)
    if (key && seen[key]) return true
    if (key) seen[key] = true
  }
  return false
}
// numberedCoverage: TRUE permutation guard for a numbered-review parse -- every entry's
// original_text must BEGIN with its item number and the numbers must be EXACTLY {1..N}, each once
// (the free-prose analogue of normalizeCoverage; since 2026-07-02 the INITIAL parse is also told
// to keep the numbering, so the proof runs on it directly and the pinned re-parse is the fallback).
function numberedCoverage(findings, expectedN) {
  if (!findings || findings.length !== expectedN) return false
  const seen = new Array(expectedN)
  for (let k = 0; k < findings.length; k++) {
    const m = /^\s*(\d{1,3})[.)](?!\d)/.exec(String((findings[k] && findings[k].original_text) || ''))  // (?!\d) boundary shared with leadingItemNumbers (G#159)
    if (!m) return false
    const n = parseInt(m[1], 10)
    if (n < 1 || n > expectedN || seen[n - 1]) return false
    seen[n - 1] = true
  }
  return true
}

// MODE: "generate" produces a fresh review (one agent per dimension); "receive-review" adjudicates
// an EXTERNAL review (Codex/reviewer prose via A.review, or pre-structured A.findings) -- it
// mechanizes superpowers:receiving-code-review's verify step (independent skeptics check each
// pasted claim against the real code, free of the implementer's accept/defend bias).
const RECEIVE = !!(A.review || A.findings)
// G#401: the headline pass fires ONLY when the caller supplies the review's overall verdict. A review
// with no headline has no verdict to adjudicate, so the pass is silently absent -- every pre-G#401
// caller is unaffected. `artifactClaims` is the artifact's OWN claim text (commit messages, docket row
// bodies, spec sections): the thing the buckets are judged AGAINST.
const HEADLINE = (typeof A.headline === 'string' && A.headline.trim()) ? A.headline.trim() : null
const ARTIFACT_CLAIMS = (typeof A.artifactClaims === 'string' && A.artifactClaims.trim()) ? A.artifactClaims.trim() : null
// Fail CLOSED on mode confusion, same posture as the reviewTarget validation below: a headline handed
// to a GENERATE run has no external verdict to adjudicate, and silently ignoring it would leave the
// caller believing the pass ran (the G#382 self-declaring-guard trap). Abort loudly instead.
if (A.headline !== undefined && !RECEIVE) {
  throw new Error('review-fleet: `headline` is receive-review only (G#401) -- it adjudicates an EXTERNAL review\'s overall verdict, and a generate run has no external verdict. Pass `review` or `findings` too, or drop `headline`.')
}
if (A.headline !== undefined && HEADLINE === null) {
  throw new Error('review-fleet: `headline` was supplied but is empty/non-string (G#401) -- fail-closed: an empty headline must not silently skip the adjudication pass and read as "no verdict to check".')
}
// G#107: distinguish a review OF COMMITTED CODE from a review OF A PROPOSED DESIGN/PLAN. Default 'code'
// (backward compatible). On a 'design' target, design-awareness is delivered by REWRITING the receive prompts
// IN PLACE -- the parse fragments (REVIEW_NOUN/REVIEW_LABEL/SPLIT_OBS_TARGET), the consequence-path CQ_* frame
// + the _DESIGN verdict schema, and the observation-only OBS_INTRO/OBS_DEFAULT -- NOT by appending a rule.
// G#107 fail-CLOSED (external review 2026-07-18): a reviewTarget typo must NOT silently default to 'code'
// and recreate the design false-refute. Validate explicitly; an unrecognized value aborts the run loudly.
if (A.reviewTarget !== undefined && A.reviewTarget !== 'code' && A.reviewTarget !== 'design') {
  throw new Error("review-fleet: invalid reviewTarget " + JSON.stringify(A.reviewTarget) + " -- must be 'code' or 'design' (fail-closed: a typo must not silently default to 'code' and recreate the design false-refute, G#107)")
}
const REVIEW_TARGET_KIND = (A.reviewTarget === 'design') ? 'design' : 'code'
if (RECEIVE && REVIEW_TARGET_KIND === 'design') log('review-fleet: receive target-kind=DESIGN -- verifiers judge the design as-written, not whether committed code already has the defect (G#107)')
// G#107 (rewrite-in-place, not adjacency -- G#195): on a DESIGN target the consequence-path frame REPLACES the
// code-anchored phrasing (judge-the-code / "if the code prevents the bug -> refuted") rather than appending a
// contradicting override after it. The 'code' branch of each fragment is BYTE-IDENTICAL to the original prompt,
// so code-mode adjudication is unchanged; only a 'design' run sees the reframed text (+ the _DESIGN schema below).
const IS_DESIGN = REVIEW_TARGET_KIND === 'design'
// G#107 (external review 2026-07-18): design-awareness must reach the PARSE stage too, not only the verifier
// -- else a design critique is parsed into a "what IS in the code" observation before the design-aware
// verifier ever sees it. These label/frame fragments are 'code'-byte-identical to the originals.
const REVIEW_NOUN = IS_DESIGN ? 'review of a PROPOSED DESIGN/PLAN (not committed code)' : 'code review'
const REVIEW_LABEL = IS_DESIGN ? 'DESIGN/PLAN REVIEW' : 'CODE REVIEW'
const SPLIT_OBS_TARGET = IS_DESIGN ? 'what the DESIGN SPECIFIES (or what it asserts about the existing code it builds on)' : 'what IS in the code'
// Observation-only verifier frame (rewritten in place, not appended -- G#247/G#195): the 'code' branch is
// byte-identical to the original opening + default-refute posture.
const OBS_INTRO = IS_DESIGN
  ? 'a review of a PROPOSED DESIGN/PLAN (not committed code). Judge the claim against the DESIGN TEXT and the code it builds on -- "the current code does not do this yet" is the EXPECTED state of an unimplemented design and is NEVER a refutation.'
  : 'an EXTERNAL code review.'
const OBS_DEFAULT = IS_DESIGN
  ? ' Refute only if the design does not actually specify what the reviewer says (check the design text) or its claim about the existing code it builds on is demonstrably false.'
  : ' Default to refuted=true if uncertain.'
// Consequence-path OPENING noun (external review 2026-07-18 round 2): the opening sentence was still a static
// "an EXTERNAL code review" on a design run -- a residual competing frame ahead of CQ_KEY_RULE. 'code' branch
// byte-identical to the original opening.
const CQ_INTRO_NOUN = IS_DESIGN ? 'a review of a PROPOSED DESIGN/PLAN (not committed code)' : 'an EXTERNAL code review'
const CQ_FRAME = IS_DESIGN
  ? 'judge the DESIGN as specified -- not the reviewer\'s prose, and NOT whether the current committed code already exhibits the defect (an unimplemented design does not yet).'
  : 'judge the CODE, not the prose.'
const CQ_VERIFY_AGAINST = IS_DESIGN
  ? 'verify them INDEPENDENTLY against the DESIGN TEXT and the real code/contract the design builds on:'
  : 'verify them INDEPENDENTLY against the real code:'
const CQ_OBS_LABEL = IS_DESIGN
  ? 'OBSERVATION (what the reviewer says the DESIGN specifies, or its claim about the existing code it builds on): '
  : 'OBSERVATION (what the reviewer says is in the code): '
const CQ_KEY_RULE = IS_DESIGN
  ? '\nKEY RULE (design target -- two-sided): an ACCURATE OBSERVATION does NOT by itself make the claim valid; the ' +
    'claim is valid only if the CLAIMED CONSEQUENCE actually follows WHEN THE DESIGN IS IMPLEMENTED AS WRITTEN. Set ' +
    'consequence_follows=false ONLY when the claimed defect provably would NOT occur even as implemented (e.g. the ' +
    'design\'s own mechanism prevents it) -- NEVER because the current committed code lacks the defect (the design is ' +
    'unimplemented; the code\'s current state is EXPECTED and is NOT evidence against the claim). If correctly judging ' +
    'the consequence would require EXTERNAL facts you cannot verify, set consequence_follows=true (benefit of the ' +
    'doubt; a human adjudicates). FIELD SEMANTICS: observation_accurate asks whether the DESIGN (or its claim about ' +
    'the existing code) is as the reviewer states; consequence_follows asks whether the reviewer\'s claimed bug occurs ' +
    'when the design is built as written -- do NOT report "the current code is correct" as consequence_follows=false.'
  : '\nKEY RULE (two-sided -- avoids both failure modes): an ACCURATE OBSERVATION does NOT by itself make the claim ' +
    'valid; the claim is valid only if the CLAIMED CONSEQUENCE actually follows. BUT set consequence_follows=false ' +
    'ONLY when you can DEMONSTRATE it is false FROM THE CODE here (e.g. trace the values, as with armor accumulation). ' +
    'If correctly judging the consequence would require EXTERNAL library/runtime/framework facts you cannot verify ' +
    'from this code (e.g. whether a stdlib call is a security sink), do NOT mark it false on that basis -- set ' +
    'consequence_follows=true (benefit of the doubt; a human will adjudicate) and note the external dependency in ' +
    'your reason. Do NOT refute a true observation just because the prose is confident, and do NOT refute a security ' +
    'consequence you merely cannot confirm. FIELD SEMANTICS: consequence_follows asks whether the reviewer\'s ' +
    'CLAIMED BUG actually occurs -- if the code PREVENTS the claimed bug, that is consequence_follows=false and ' +
    'refuted=true; never report "the code is correct" as consequence_follows=true.'
log('review-fleet: mode=' + (RECEIVE ? 'receive-review' : 'generate') + ', target=' + (A.target ? 'custom' : 'DEFAULT (clean working-tree diff)') + ', dimensions=' + DIMENSIONS.length + ', votes=' + VOTES + ', concurrency=' + CONCURRENCY + ' (retry x' + RETRIES + ' @ ' + RETRY_CONCURRENCY + ')' + ', stageRetries=' + STAGE_RETRIES + ', reviewerModel=' + REVIEWER_MODEL + ', verifierModel=' + VERIFIER_MODEL + (Object.keys(LENS_MODEL).length ? ', lens-pins: ' + LENSES.filter(function (l) { return l.model }).map(function (l) { return lensShortName(l.lens) + '->' + l.model }).join(', ') : ''))

// mapLimit: run `fn` over `items` with at most `limit` concurrent invocations. A worker-pool over a
// shared cursor -- exactly min(limit, items.length) workers, each pulling the next index until the
// queue drains. Results are index-aligned with items. Built ONLY from parallel() (no Date.now/
// setTimeout -- those are unavailable in the workflow sandbox). This is the single global throttle:
// routing every verifier agent through one mapLimit caps the WHOLE burst, which nested per-finding
// parallel() calls could not do.
// stageAgent: run ONE non-verifier stage agent (lens / parse / re-parse / normalize / synthesize)
// with auto-retry. agent() resolving null (crash, 529, refusal) or THROWING (StructuredOutput retry
// cap) is retried up to STAGE_RETRIES more times, SEQUENTIALLY -- a retry never adds to the burst
// that killed the first attempt. Still null after all attempts -> return null; the caller's existing
// COVERAGE-HOLE / fallback path fires exactly as before, so this only REMOVES hand-typed re-runs, it
// never weakens a guard. NOTE a REFUSAL also returns null: a refusal-prone prompt (e.g. a security
// lens routed onto Fable) burns its retries and still lands in the hole -- the model pins above are
// the fix for that class; the retry is for transient infra deaths.
async function stageAgent(mk, what) {
  for (let attempt = 0; attempt <= STAGE_RETRIES; attempt++) {
    if (attempt > 0) log('review-fleet: ' + what + ' crashed/refused -- auto-retry ' + attempt + '/' + STAGE_RETRIES)
    let r = null
    try { r = await mk() } catch (e) { r = null }
    if (r != null) return r
  }
  return null
}

async function mapLimit(items, limit, fn) {
  const results = new Array(items.length)
  let cursor = 0
  const workers = Math.max(1, Math.min(limit, items.length))
  await parallel(Array.from({ length: workers }, function () {
    return async function () {
      while (true) {
        const i = cursor++
        if (i >= items.length) return
        // CATCH a THROWN fn (Trial 8, 2026-07-01): agent() can THROW (e.g. a subagent that never calls
        // StructuredOutput), not just return null. Uncaught, the throw killed this worker -- shrinking
        // the pool for the rest of the round AND leaving results[i] an array HOLE (never assigned).
        // Normalize to null so the slot is a first-class crash the caller can retry.
        try { results[i] = await fn(items[i], i) } catch (e) { results[i] = null }
      }
    }
  }))
  return results
}

// reconcileConsequence (extracted from the old runVerifier `.then`, review 2026-06-19 round 3 / #6):
// CODE-ENFORCE the consequence validity rule BOTH WAYS -- a claim is valid IFF observation_accurate AND
// consequence_follows. EITHER false MUST refute; BOTH true MUST NOT refute (an incoherent
// {obs:true,conseq:true,refuted:true} otherwise counts as a refute vote and sinks a surviving claim).
// Pure; now shared by the consequence source-auth path (called from enforceReceiveVerdict when clean).
function reconcileConsequence(v) {
  if (!v) return v
  if ((v.observation_accurate === false || v.consequence_follows === false) && v.refuted !== true) {
    return Object.assign({}, v, { refuted: true })
  }
  if (v.observation_accurate === true && v.consequence_follows === true && v.refuted !== false) {
    return Object.assign({}, v, { refuted: false })
  }
  return v
}
// enforceReceiveVerdict (G#89): CODE-ENFORCE source authentication on an external-review verdict, ahead of
// (and independent of) the model's own booleans. Every decision keys ONLY on quote_evidence entries whose
// quote matches a real artifact_quote (a stray/mis-keyed entry can neither refute nor abstain a finding).
// A matched artifact quote reported UNAMBIGUOUSLY "absent" (EVERY entry for it 'absent'; a quote with more than
// one distinct status is CONFLICTED -> abstain, never refute -- G#159) invalidates the observation -> refute,
// however plausible the prose. A matched "unlocatable" quote, or an artifact_quote with NO matching
// quote_evidence entry (na-bypass: a padded/mismatched quote_evidence -- right count, WRONG quotes -- does
// NOT authenticate), means the load-bearing evidence was not authenticated -> ABSTAIN (gateDecision treats
// abstain as neither confirm nor refute), never a silent confirm and never a refute-on-inaccessibility. Only
// when every artifact_quote is located does reconcileConsequence get the final say. Pure + testable.
// NOTE: source authentication is VERIFIER-ATTESTED -- the verifier (which has read/grep tools) locates each
// quote in the real source and reports the status here; this code gates on that reported status. `sources_opened`
// is verifier-reported (the SOURCE_AUTH_RULE prompt asks the verifier to list what it opened and to treat an
// absence/novelty claim as invalid unless the denied source is listed); it is NOT re-checked here.
function enforceReceiveVerdict(v, f) {
  if (!v) return v
  v = Object.assign({}, v)
  const qs = (f && f.artifact_quotes) || []
  const ev = v.quote_evidence || []
  // Quote match tolerates leading/trailing whitespace in the verifier's echo (full-fleet review 2026-07-13,
  // c0/c3): a reformatted echo of a genuinely-authenticated quote must not read as uncovered -> false-abstain.
  // Content must still match, so a mismatched/padded quote still fails to cover (the na-bypass stays closed).
  const qmatch = function (a, b) { return String(a).trim() === String(b).trim() }
  // Only entries keyed to a REAL artifact_quote can refute/abstain -- SYMMETRIC with `uncovered` (full-fleet
  // review 2026-07-13, c1): scanning ALL entries let a stray/mis-keyed 'absent' force-refute (or 'unlocatable'
  // force-abstain) a finding whose real quotes were all located.
  const relevant = ev.filter(function (e) { return e && qs.some(function (q) { return qmatch(q, e.quote) }) })
  // Per-quote status resolution (G#159; hardened 2026-07-13 rev.2 after a 2nd external review): resolve EACH
  // quote to a single status. A quote is CLEANLY absent only if EVERY entry for it says 'absent'; a quote
  // reported with MORE THAN ONE distinct status (absent+located, absent+unlocatable, located+unlocatable --
  // ANY disagreement) is CONFLICTED -> abstain that quote, NEVER let one 'absent' among contradictory statuses
  // force a DESTRUCTIVE refute. Only an unambiguously all-absent quote stays a fabrication signal (refute); its
  // precedence over a different quote's uncertainty is preserved (cleanAbsent is checked before the abstain branch).
  const statusesFor = function (q) {
    return relevant.filter(function (e) { return qmatch(q, e.quote) }).map(function (e) { return e.status })
  }
  const cleanAbsent = qs.some(function (q) { const s = statusesFor(q); return s.indexOf('absent') !== -1 && s.every(function (x) { return x === 'absent' }) })
  const conflicted = qs.some(function (q) { const s = statusesFor(q); return s.filter(function (x, i) { return s.indexOf(x) === i }).length > 1 })
  const anyUnlocatable = relevant.some(function (e) { return e.status === 'unlocatable' })
  // na-bypass guard (per-string, not count): every artifact_quote must be MATCHED by a quote_evidence entry;
  // a padded/mismatched quote_evidence (right count, WRONG quotes) leaves some quote uncovered -> abstain.
  const uncovered = qs.some(function (q) { return !ev.some(function (e) { return e && qmatch(q, e.quote) }) })
  if (cleanAbsent) {                                // unambiguously fabricated/misquoted -> the claim is invalid
    if ('observation_accurate' in v) v.observation_accurate = false
    v.refuted = true; v.abstain = false
    return v
  }
  if (anyUnlocatable || uncovered || conflicted) {  // couldn't cleanly authenticate load-bearing evidence -> abstain
    v.abstain = true
    return v                                        // do NOT force refuted; gateDecision treats abstain as neither
  }
  // clean path: preserve a verifier's OWN abstain (G#159) -- a verdict that authenticated every quote yet set
  // abstain=true has DECLINED; do not force a confirm out of a decline. Only clear an unset/false abstain.
  if (v.abstain !== true) v.abstain = false
  return ('observation_accurate' in v) ? reconcileConsequence(v) : v
}

// runVerifier: ONE adversarial refute-by-default verifier vote for finding `f` via refute-angle `i`.
// EXTERNAL-review claims (dim === 'external-review') are SOURCE-AUTHENTICATED (G#89): the verifier locates
// each artifact_quote in the real source before judging, and enforceReceiveVerdict turns a fabricated quote
// into a refute and an unauthenticatable one into an abstain. A claim WITH a CONSEQUENCE additionally judges
// OBSERVATION vs CLAIMED CONSEQUENCE separately (Trial 3 anti-anchoring); an observation-only external claim
// authenticates its quotes and is judged on merit; generate-mode findings keep the original generic prompt.
function runVerifier(f, dim, i) {
  // Per-lens pin wins over the fleet-wide verifier model: the verifier prompt embeds the finding
  // verbatim, so a security-lens finding trips the same classifier the lens pin exists to dodge.
  const vModel = LENS_MODEL[dim] || VERIFIER_MODEL
  const isExternal = dim === 'external-review'
  if (f && f.claimed_consequence) {
    // consequence path (receive mode only -- claimed_consequence is set solely on parsed external findings)
    return agent(
      'You are an adversarial verifier adjudicating ONE claim from ' + CQ_INTRO_NOUN + '. The reviewer may be ' +
      'wrong, and may be CONFIDENTLY wrong -- ' + CQ_FRAME + ' ' + REFUTE_ANGLES[i % REFUTE_ANGLES.length] +
      '\n\nThe claim has two separable parts; ' + CQ_VERIFY_AGAINST + '\n' +
      '  ' + CQ_OBS_LABEL + (f.observation || f.title) + '\n' +
      '  CLAIMED CONSEQUENCE (the bug/impact they assert FOLLOWS): ' + f.claimed_consequence + '\n' +
      '  PROPOSED FIX (the reviewer\'s suggested remedy -- grade THIS in fix_direction, SEPARATELY from the finding): ' + (f.fix || '(none proposed -> fix_direction=no_fix_proposed)') + '\n' +
      (f.original_text ? '  (reviewer verbatim wording -- may be overconfident; do NOT be anchored by its tone: ' + f.original_text + ')\n' : '') +
      '\nIDENTIFIER-EXACTNESS (Trial 9): judge the EXACT identifiers/functions/files the claim names. A ' +
      'similar-but-differently-named element having the claimed property does NOT make the observation accurate -- ' +
      'if you catch yourself reasoning about a different identifier than the one named, the claim as written is ' +
      'wrong: mark observation_accurate=false and note the nearby true finding in your reason.' +
      CQ_KEY_RULE + SCOPE_RULE + PROVENANCE_RULE + MECHANICAL_REPRO_RULE + SOURCE_AUTH_RULE(f) + FIX_DIRECTION_RULE + '\n\nTarget: ' + target + '\n\nReport observation_accurate, ' +
      'consequence_follows, refuted (refuted MUST be true whenever observation_accurate is false OR ' +
      'consequence_follows is false), and fix_direction, plus quote_evidence, sources_opened, and abstain, with a one-line reason.' + READONLY,
      { label: 'verify', phase: 'Verify', schema: IS_DESIGN ? CONSEQUENCE_VERDICT_SCHEMA_DESIGN : CONSEQUENCE_VERDICT_SCHEMA, agentType: REVIEWER, model: vModel }
    ).then(function (v) { return enforceReceiveVerdict(v, f) })
  }
  if (isExternal) {
    // observation-only EXTERNAL claim (no separable consequence): authenticate quotes + judge on merit (G#89 F1)
    return agent(
      'You are an adversarial verifier adjudicating ONE observation-only claim from ' + OBS_INTRO + ' ' +
      REFUTE_ANGLES[i % REFUTE_ANGLES.length] + OBS_DEFAULT + '\n\nClaim: ' +
      (f.observation || f.title) +
      '\n  PROPOSED FIX (grade THIS in fix_direction, SEPARATELY from the finding): ' + (f.fix || '(none proposed -> fix_direction=no_fix_proposed)') +
      (f.original_text ? '\n(reviewer verbatim: ' + f.original_text + ')' : '') +
      '\nIDENTIFIER-EXACTNESS (Trial 9): judge the EXACT identifiers/files named -- a similar-but-differently-named ' +
      'element having the claimed property does NOT confirm the claim.' + SOURCE_AUTH_RULE(f) + SCOPE_RULE +
      PROVENANCE_RULE + MECHANICAL_REPRO_RULE + FIX_DIRECTION_RULE + '\n\nTarget: ' + target + '\n\nReport refuted, fix_direction, quote_evidence, sources_opened, abstain, and a one-line reason.' + READONLY,
      { label: 'verify', phase: 'Verify', schema: RECEIVE_OBSERVATION_VERDICT_SCHEMA, agentType: REVIEWER, model: vModel }
    ).then(function (v) { return enforceReceiveVerdict(v, f) })
  }
  return agent(
    'You are an adversarial verifier. ' + REFUTE_ANGLES[i % REFUTE_ANGLES.length] +
    ' Default to refuted=true if uncertain.\n\nFinding: ' + JSON.stringify(f) +
    '\nTarget: ' + target + '\n\nRead the real code. Is this a real, reproducible issue worth fixing? ' +
    'IDENTIFIER-EXACTNESS (Trial 9): verify the claim EXACTLY as written -- if it names a specific identifier, ' +
    'function, file, or line, your verdict must be about THAT exact named target. A similar-but-differently-named ' +
    'element having the claimed property does NOT confirm this claim (a verdict reached by silently substituting a ' +
    'lookalike identifier is how a false "dead code" claim gets confirmed and a live function deleted). If the named ' +
    'target does not have the claimed property, refute -- and mention any nearby true finding in your reason instead.' + SCOPE_RULE + PROVENANCE_RULE + MECHANICAL_REPRO_RULE + GROUNDING_RULE + READONLY,
    { label: 'verify', phase: 'Verify', schema: VERDICT_SCHEMA, agentType: REVIEWER, model: vModel }
  )
}

// verifyAll: verify EVERY finding (VOTES verifiers each) under ONE global concurrency cap, retrying
// only the crashed verifier slots. `items`: [{ finding, dim }]. Round 0 runs all VOTESxN slots at
// CONCURRENCY; each subsequent round re-runs only the slots that crashed, at RETRY_CONCURRENCY,
// until none remain or RETRIES is exhausted. Returns the gated findings in the exact shape the rest
// of the pipeline expects (confirmed / needsReverify / crashedVotes / verdicts) -- gateDecision is
// unchanged, so a slot still null after all retries counts as crashed -> needsReverify, never refuted.
async function verifyAll(items) {
  const votesByFinding = items.map(function () { return new Array(VOTES) })
  let pending = []
  items.forEach(function (_it, fi) { for (let vi = 0; vi < VOTES; vi++) pending.push({ fi: fi, vi: vi }) })
  const total = pending.length
  for (let round = 0; round <= RETRIES && pending.length; round++) {
    const conc = round === 0 ? CONCURRENCY : RETRY_CONCURRENCY
    if (round > 0) log('review-fleet: verify retry round ' + round + ' -- re-running ' + pending.length +
                       ' crashed verifier slot(s) at concurrency ' + conc)
    const slots = pending
    const res = await mapLimit(slots, conc, function (t) {
      return runVerifier(items[t.fi].finding, items[t.fi].dim, t.vi)
    })
    pending = []
    // Iterate the DENSE slots array, never `res` (Trial 8, 2026-07-01): if a slot's worker died before
    // assigning results[k], res has a HOLE there -- and Array.prototype.forEach SKIPS holes, so
    // iterating `res` silently drops exactly the crashed slot from the retry queue (observed live:
    // crashedVotes=1 with zero retry rounds). slots is dense, so every k is visited; a hole in res[k]
    // reads as undefined == null and retries. Defense-in-depth with the mapLimit try/catch above.
    slots.forEach(function (t, k) {
      const r = res[k]
      votesByFinding[t.fi][t.vi] = (r == null ? null : r)
      if (r == null) pending.push(t)
    })
  }
  if (pending.length) {
    log('review-fleet: ' + pending.length + ' of ' + total + ' verifier slot(s) still crashed after ' +
        RETRIES + ' retr' + (RETRIES === 1 ? 'y' : 'ies') + ' -- each surfaces its finding as needsReverify ONLY where the ' +
        'crash could have flipped the majority; a finding already decided by its live votes stays confirmed or refuted (#7)')
  }
  // G#90 (measured on a sensitive-data project, wf_b623e7cb: 104 of 151 verify slots died on a usage limit, 47 verdicts
  // completed, and the run still read as a clean full run): verification-coverage COUNTS -- counts,
  // not an enum (external-review refinement 2026-07-11). expected = every slot this run owed
  // (findings x VOTES); completed = slots that returned a verdict; exhausted = slots still null after
  // every retry round (usage-limit death, crash, refusal -- cause-AGNOSTIC here: the cause split
  // belongs in diagnostics, never the correctness gate); indeterminate = completed verdicts that
  // ABSTAINED (receive-mode conflicted-observation path; generate verdicts have no abstain field).
  // Explicit index iteration, never .flat()/.forEach over possibly-sparse rows (the Trial-8 hole-skip
  // class): an unassigned slot reads as undefined == null -> exhausted, exactly right.
  let completedSlots = 0, exhaustedSlots = 0, indeterminateSlots = 0
  votesByFinding.forEach(function (votes) {
    for (let vi = 0; vi < VOTES; vi++) {
      const v = votes[vi]
      if (v == null) exhaustedSlots++
      else { completedSlots++; if (v.abstain === true) indeterminateSlots++ }
    }
  })
  const gated = items.map(function (it, fi) {
    const votes = votesByFinding[fi]
    const d = gateDecision(votes, VOTES)
    const live = votes.filter(Boolean)
    // G#244: surface a PROPOSED-FIX concern SEPARATELY from the finding verdict -- a finding can be
    // confirmed (valid) while verifiers flag its reviewer-proposed fix as a regression. Receive-mode
    // verdicts carry fix_direction; generate-mode verdicts do not (=> fixConcern stays null). Advisory
    // surfacing for the human adjudicator, NEVER a gate (gateDecision is unchanged, refuted is untouched).
    const fixFlags = live.filter(function (v) { return v && (v.fix_direction === 'reintroduces_guarded_failure' || v.fix_direction === 'worse_or_unnecessary') })
    // A 'cannot_assess' is NOT "sound" -- surface it as UNVETTED (a confirmed finding whose fix nobody could
    // vet still must not be applied verbatim, G#244's own thesis) rather than collapsing it into "no concern".
    const fixUnvetted = live.filter(function (v) { return v && v.fix_direction === 'cannot_assess' }).length
    const fixConcern = (fixFlags.length || fixUnvetted) ? { flagged: fixFlags.length, unvetted: fixUnvetted, of: live.length, directions: fixFlags.map(function (v) { return v.fix_direction }) } : null
    return Object.assign({}, it.finding, {
      dimension: it.dim, confirmed: d.confirmed, needsReverify: d.needsReverify,
      scopedOut: d.scopedOut,   // G#351: every live verifier called it real-but-out-of-scope
      crashedVotes: d.crashed, abstainedVotes: d.abstained, verdicts: live, fixConcern: fixConcern,
    })
  })
  return { gated: gated, coverage: { expected: total, completed: completedSlots, exhausted: exhaustedSlots, indeterminate: indeterminateSlots } }
}

// #9: machine-readable coverage-hole surface. Every place that logs a "COVERAGE HOLE" (a null/refused
// parse, an unproven numbered re-parse, a null lens) ALSO pushes a structured entry here, so a
// programmatic consumer of the return can distinguish "the review was NOT fully adjudicated" from a
// legitimate clean zero -- the log alone let an UNNUMBERED null-parse return an all-empty result that
// masqueraded as a clean zero-findings adjudication.
const coverageHoles = []
// G#78: the lens ROSTER gate. Every lens that produced no credible result -- null after retries,
// schema-death, or a degenerate zero-findings-with-placeholder-proof -- is recorded here by short
// name. A run with deadLenses.length > 0 returns status:'INCOMPLETE' and must NEVER be read as a
// clean pass: "no surviving findings" from a lens that never ran is a coverage hole, not a GO
// (a sensitive-data project, 2026-07-10: 4-of-5 lenses returned, the dead one WAS the date-of-birth coverage lens, and the run
// aggregated to a false GO that re-running the dead lens immediately overturned with a MAJOR).
const deadLenses = []
let flat
// G#90: filled by verifyAll's coverage counts; the all-zero init only survives a run that never
// reached verification (e.g. clean zero findings -- nothing owed, nothing exhausted).
let verificationCoverage = { expected: 0, completed: 0, exhausted: 0, indeterminate: 0 }
// G#401: null when no headline was supplied (the pass did not fire and owes nothing). Otherwise it is
// ALWAYS an object carrying an explicit verdict -- and the initial value is the FAIL-CLOSED one, so
// every path that fails to produce a real adjudication leaves 'UNADJUDICATED' standing rather than
// falling through to a permissive default. There is deliberately no code path that can set 'UPHELD'
// or 'NOT-UPHELD' except a proven-covered bucket pass.
let headlineAdjudication = null
// G#347b (repaired 2026-08-03 after external review): the stateful-write-path critic trigger is a
// TARGET-level classification carried on the LENS RESPONSE (FINDING_SCHEMA.properties, L529), NOT a
// property of any individual finding. The first cut read `flat.some(f => f.stateful_write_path)` --
// but `flat` holds FINDING objects, whose schema is additionalProperties:false over
// [title,file,line,severity,fix], and the lens stage discarded the top-level flag when it returned
// only {dim, findings}. So no schema-valid output could ever put the flag where the aggregation
// looked, and the trigger was UNREACHABLE: dead code shipped inside a row closed as complete.
// It is hoisted to this scope because `reviews` is block-scoped to the generate branch below.
// Any lens's EXPLICIT true counts, not just the designated one's: the obligation is the designated
// lens's (G#163), but a non-designated lens that affirmatively declares a stateful write path is
// giving real signal, and firing the critic is the OBSERVABLE direction -- an unfired critic is the
// silent failure this trigger exists to prevent. RECEIVE mode has no lenses, so it stays false.
let statefulWritePathDeclared = false
// G#656: out-of-remit observations, partitioned out of the verify set and surfaced separately so the
// caller can route them to someone who knows the operation instead of acting on them as findings.
const outOfRemit = []
if (RECEIVE) {
  // RECEIVE-REVIEW: confirmed = candidate-valid (you decide and apply by hand); refuted = reject the
  // reviewer's claim; needsReverify = adjudicate by hand. Each claim is split into a NEUTRAL observation
  // vs claimed_consequence; the verifier validates the CONSEQUENCE separately and refutes ONLY a
  // consequence demonstrably false from the code (Trial 3 anti-anchoring + Trial 5 don't-over-refute).
  // It remains an ASSIST, never auto-apply -- sanity-check confirmed claims.
  const SPLIT_INSTRUCTION =
    'The reviewer may be CONFIDENTLY WRONG: treat each claim below as an UNPROVEN assertion to be tested, not an ' +
    'established fact. Do NOT adopt the reviewer\'s certainty and do NOT inflate severity to match confident wording -- ' +
    'every claim is independently verified downstream (matters most for a different-lineage reviewer e.g. Codex).\n' +
    'For each claim, SEPARATE two things as NEUTRAL, individually-testable assertions (strip the reviewer\'s ' +
    'confidence/certainty -- we test each independently):\n' +
    '  - observation: the factual claim about ' + SPLIT_OBS_TARGET + ' (e.g. "_kill_stack is reassigned each call").\n' +
    '  - claimed_consequence: the bug/impact asserted to FOLLOW from it (e.g. "so accumulated armor is lost"). ' +
    'OMIT claimed_consequence entirely when the claim asserts NO separable downstream consequence (dead code, a ' +
    'rename, a missing test) -- those are judged on their own merit, not on a consequence.\n' +
    'Also capture title, file, line (if given), a best-estimate severity (low/medium/high/critical), the proposed ' +
    'fix, and original_text (the reviewer\'s verbatim wording for this claim).\n' +
    '  - artifact_quotes (G#89): the exact strings this claim quotes VERBATIM from the artifact under review -- code ' +
    'tokens, config lines, or doc lines the reviewer reproduces as-is (NOT the reviewer\'s own prose). These are ' +
    'authenticated against the real source downstream, so extract them precisely; use [] if the claim quotes nothing verbatim.'
  let incoming = A.findings || null
  if (!incoming) {
    phase('Parse')
    // PARSE-COVERAGE GUARD (Trial 9, 2026-07-01; hardened 2026-07-02): for a NUMBERED review, a
    // silent parse drop is the exact failure the A.findings path already guards via normalizeCoverage
    // but this free-prose path did not (run 1: 12 claims in, 11 out, nobody noticed). A bare COUNT
    // check is NOT enough (run 5 duplicated one claim and dropped another, keeping the count exact) --
    // and count+duplicate-prefix is STILL not enough: an exact-count drop+split (or merge+split)
    // passes both unproven. So the INITIAL parse is told to keep each item's number in original_text,
    // numberedCoverage proves a true {1..N} permutation on it directly, and ANY proof failure forces
    // ONE pinned re-parse. A parse still unproven after that is a logged COVERAGE HOLE, never silent.
    const expectedN = expectedNumberedCount(A.review)
    const NUMBERING_PIN = expectedN > 0
      ? ' The review is NUMBERED (items 1..' + expectedN + '): each entry\'s original_text MUST BEGIN with its ' +
        'item number exactly as written in the review (e.g. "7. [HIGH] ...") followed by that item\'s verbatim prose.'
      : ''
    const parsed = await stageAgent(function () { return agent(
      'Extract EACH distinct finding from the ' + REVIEW_NOUN + ' below (one entry per distinct claim). Do NOT invent or ' +
      'merge. ' + SPLIT_INSTRUCTION + NUMBERING_PIN + '\n\n' + REVIEW_LABEL + ':\n' + A.review + READONLY,
      { label: 'parse-review', phase: 'Parse', schema: RECEIVE_FINDING_SCHEMA, agentType: REVIEWER, model: REVIEWER_MODEL }
    ) }, 'parse-review agent')
    // a NULL parse (crashed or refused agent) must never masquerade as a clean zero-claims review --
    // the generate path already logs the analogous null lens as a hole (fleet finding, 2026-07-02)
    if (parsed == null) {
      log('review-fleet: parse-review agent returned NULL (crashed or refused) -- COVERAGE HOLE: the external review was NOT adjudicated; an empty result here is not zero claims')
      coverageHoles.push({ stage: 'parse', reason: 'parse-review returned null (crashed/refused) -- external review NOT adjudicated; an empty result is not zero claims' })
    }
    incoming = (parsed && parsed.findings) || []
    if (expectedN > 0 && !numberedCoverage(incoming, expectedN)) {
      log('review-fleet: numbered-review parse unproven (' + incoming.length + ' entries for ' + expectedN + ' numbered items' +
          (dupTextPrefix(incoming) ? ', duplicate texts detected' : '') + ') -- re-parsing once with the count pinned')
      const reparsed = await stageAgent(function () { return agent(
        'Extract EACH distinct finding from the ' + REVIEW_NOUN + ' below. The review is NUMBERED and contains EXACTLY ' +
        expectedN + ' numbered findings (1..' + expectedN + '): return EXACTLY ' + expectedN + ' entries, one per ' +
        'numbered item, in the review\'s order. Do NOT invent, merge, or skip any numbered item -- even if two ' +
        'items look related or redundant, they are SEPARATE claims. Each entry\'s original_text MUST BEGIN with its ' +
        'item number exactly as written in the review (e.g. "7. [HIGH] ...") followed by that item\'s verbatim prose. ' +
        SPLIT_INSTRUCTION + '\n\n' + REVIEW_LABEL + ':\n' + A.review + READONLY,
        { label: 'reparse-review', phase: 'Parse', schema: RECEIVE_FINDING_SCHEMA, agentType: REVIEWER, model: REVIEWER_MODEL }
      ) }, 'reparse-review agent')
      const rf = (reparsed && reparsed.findings) || []
      if (numberedCoverage(rf, expectedN)) {
        incoming = rf
        log('review-fleet: pinned re-parse verified -- exactly-one coverage of all ' + expectedN + ' numbered claims')
      } else {
        if (rf.length > incoming.length) incoming = rf
        log('review-fleet: parse coverage UNPROVEN after the pinned re-parse (' + incoming.length + '/' + expectedN +
            ' entries) -- COVERAGE HOLE: one or more numbered claims may be missing or duplicated (surfaced, not silent)')
        coverageHoles.push({ stage: 'parse', reason: 'numbered-review parse unproven after pinned re-parse: ' + incoming.length + '/' + expectedN + ' numbered claims covered (some may be missing or duplicated)' })
      }
    }
    // #9 (adversarial-repro): an UNNUMBERED free-prose review has NO deterministic claim count, so a NON-null
    // parse that silently drops a claim (3 in the prose -> 2 out) leaves numberedCoverage inactive and would
    // otherwise return an empty coverageHoles indistinguishable from a full parse. We cannot COUNT unnumbered
    // claims, but we CAN flag that coverage is UNVERIFIABLE -- so it never masquerades as proven-complete.
    // (Numbered reviews get the {1..N} permutation proof above; pre-structured A.findings gets normalizeCoverage.)
    if (expectedN === 0 && parsed != null) {
      coverageHoles.push({ stage: 'parse', reason: 'UNNUMBERED free-prose review: parse coverage is NOT verifiable (no N. numbering to prove a {1..N} permutation) -- a silent claim drop cannot be ruled out. Number the review findings for a coverage guarantee.' })
    }
    // #9 round-2: a NUMBERED review whose numbering RESTARTS across sections (1.2.3. / 1.2.3.) makes
    // expectedNumberedCount undercount (it takes the max), so the permutation proof can pass on the first
    // section while a later one drops silently. Flag it UNVERIFIABLE too, so the return never masquerades
    // as fully adjudicated (the true count of restarting numbering is not deterministically recoverable).
    if (expectedN > 0 && parsed != null && numberingRestarts(A.review)) {
      coverageHoles.push({ stage: 'parse', reason: 'numbered review has RESTARTING/irregular numbering (a leading item number repeats across sections) -- expectedNumberedCount takes the MAX and UNDERCOUNTS, so the {1..N} proof can pass on the first section while a later one is dropped. Coverage NOT verifiable; use a single continuous 1..N numbering across the whole review.' })
    }
  } else if (incoming.some(function (f) { return !f || f.claimed_consequence == null })) {
    // pre-structured A.findings that lack the split -> normalize through the SAME split so the
    // anti-anchoring verifier path applies; otherwise A.findings bypasses the Trial 3 fix (review 2026-06-19).
    phase('Parse')
    const norm = await stageAgent(function () { return agent(
      'Normalize EACH pre-structured review finding below into the split form -- EXACTLY ONE output entry per ' +
      'input finding, preserving its title/file/line/severity/fix, and set source_index to the 0-based index of ' +
      'the input finding it corresponds to (the input is a JSON array; the first finding is index 0). Do NOT drop, ' +
      'merge, or duplicate any input. ' + SPLIT_INSTRUCTION + ' If a finding has no verbatim prose, set original_text ' +
      'to its own description/title.\n\nFINDINGS (JSON array, 0-indexed):\n' + JSON.stringify(incoming) + READONLY,
      { label: 'normalize-findings', phase: 'Parse', schema: NORMALIZE_SCHEMA, agentType: REVIEWER, model: REVIEWER_MODEL }
    ) }, 'normalize-findings agent')
    // COVERAGE GUARD (review 2026-06-19 round 3): accept ONLY a normalize whose source_index values are a
    // permutation of 0..N-1 (each input mapped exactly once -- catches the drop+duplicate that a bare count
    // check misses). On any failure, keep the ORIGINAL findings (generic verifier path -- split lost, NEVER a
    // finding) and LOG the downgrade so it is visible, not silent. On success, restore input order.
    if (norm && normalizeCoverage(norm.findings, incoming.length)) {
      const ordered = new Array(incoming.length)
      norm.findings.forEach(function (f) { ordered[f.source_index] = f })
      incoming = ordered
    } else {
      // G#159: a normalize FAILURE drops the Trial-3 observation/consequence split for these findings (they
      // still take the source-authenticated EXTERNAL verifier path -- NOT a "generic" verifier -- but without
      // the split's anti-anchoring). Every OTHER unproven-parse path pushes a coverageHole -> INCOMPLETE; this
      // one only logged, so a run could report COMPLETE with the split silently dropped (and, for a quote-less
      // finding, vacuous auth). Push a hole so the degraded adjudication is surfaced (G#78 fail-closed family).
      log('review-fleet: normalize-findings ' + (norm && norm.findings ? 'coverage failed (' + norm.findings.length + ' out for ' + incoming.length + ' in; not an exactly-one mapping)' : 'failed') +
          ' -> keeping original A.findings (still source-authenticated external verifier path); Trial-3 split NOT applied -- COVERAGE HOLE')
      coverageHoles.push({ stage: 'normalize', reason: 'normalize-findings coverage failed/crashed -- the Trial-3 observation/consequence split was NOT applied to the kept-original findings; adjudication is degraded, not a clean COMPLETE' })
    }
  }
  log('receive-review: ' + incoming.length + ' finding(s) to adjudicate from the external review -- verifying at concurrency ' + CONCURRENCY)
  phase('Verify')
  const vr = await verifyAll(incoming.map(function (f) { return { finding: f, dim: 'external-review' } }))
  flat = vr.gated
  verificationCoverage = vr.coverage
  // ---- G#401 HEADLINE ADJUDICATION ------------------------------------------------------------
  // Fires only when the caller supplied the review's overall verdict. Gated like any lens
  // (G#78/G#136): EVERY failure path below leaves verdict 'UNADJUDICATED' AND pushes a coverageHole,
  // which forces status INCOMPLETE -- so a dead, refused, or vacuous classifier can never read as
  // "headline upheld", and equally can never read as "headline refuted".
  //
  // The buckets are computed over `incoming` (EVERY claim the reviewer made), not over the confirmed
  // set: ALREADY-REFUTED is one of the five buckets, so a refuted finding is still bucket-bearing.
  // The classifier is deliberately NOT told the panel's verdicts -- its axis is the finding's relation
  // to the ARTIFACT'S CLAIM TEXT, and handing it the panel's conclusions would anchor it onto the
  // findings axis, which is the exact conflation G#401 exists to separate.
  if (HEADLINE) {
    phase('Headline')
    headlineAdjudication = { verdict: 'UNADJUDICATED', headline: HEADLINE, distribution: null, upheldBy: [], buckets: [], reason: null }
    const headlineHole = function (reason) {
      headlineAdjudication.reason = reason
      coverageHoles.push({ stage: 'headline', reason: 'G#401 headline adjudication UNADJUDICATED: ' + reason + ' -- the review\'s overall VERDICT was not checked. Do NOT read this run as upholding OR as refuting it.' })
      log('review-fleet: headline UNADJUDICATED -- ' + reason)
    }
    if (!ARTIFACT_CLAIMS) {
      headlineHole('no `artifactClaims` supplied, so there is nothing to bucket against (the buckets are each finding\'s relation to the ARTIFACT\'S OWN claim text -- commit messages, docket row bodies, spec sections -- not to the code)')
    } else if (incoming.length === 0) {
      headlineHole('the review parsed to ZERO findings, so there is no bucket distribution to answer the headline from')
    } else {
      const hb = await stageAgent(function () { return agent(
        'You are adjudicating a review\'s OVERALL VERDICT -- not its findings. The findings have already been ' +
        'verified separately; whether each one is CORRECT is NOT your question and you must not re-litigate it.\n\n' +
        'THE VERDICT UNDER TEST (the review\'s headline claim):\n' + HEADLINE + '\n\n' +
        'THE ARTIFACT\'S OWN CLAIM TEXT (what the artifact SAID it did -- this is what you judge against):\n' +
        ARTIFACT_CLAIMS + '\n\n' +
        'THE REVIEW\'S FINDINGS (JSON array, 0-indexed):\n' +
        JSON.stringify(incoming.map(function (f, i) { return { index: i, title: f && f.title, severity: f && f.severity, observation: f && f.observation, claimed_consequence: f && f.claimed_consequence, original_text: f && f.original_text } })) + '\n\n' +
        'For EACH finding, return exactly one entry giving its relation to the artifact\'s claim text ' +
        '(`bucket`) and the separate, narrower judgment `contradicts_artifact_claim`.\n\n' +
        'THE DISCRIMINATING QUESTION, which is NARROWER than "is this finding real": did the artifact FAIL TO ' +
        'DO WHAT IT CLAIMED TO DO? A finding can be entirely valid, byte-accurate, and severe, and still NOT ' +
        'bear on that question -- because it attacks scope the artifact EXPLICITLY DECLARED AS REMAINING, or a ' +
        'tradeoff the artifact ARGUED FOR ON THE RECORD, or work tracked as a SEPARATE open item. Those are ' +
        'real defects and they are not evidence the headline is right.\n\n' +
        'Do NOT try to make the buckets support the headline, and do NOT try to make them refute it. You are ' +
        'not being asked for a verdict at all -- the verdict is computed from your distribution afterwards. ' +
        'Bucket honestly, finding by finding, and say in `reason` which part of the claim text you judged against.' +
        READONLY,
        { label: 'headline-adjudicate', phase: 'Headline', schema: HEADLINE_SCHEMA, agentType: REVIEWER, model: VERIFIER_MODEL }
      ) }, 'headline-adjudicate agent')
      if (hb == null) {
        headlineHole('the classifier returned null (crashed/refused) on every attempt -- a dead classifier is not a headline check (G#78: a stage that never reported is a coverage hole, never a clean result)')
      } else if (!headlineCoverage(hb.buckets, incoming.length)) {
        headlineHole('bucket coverage FAILED -- ' + ((hb.buckets && hb.buckets.length) || 0) + ' entr(ies) returned for ' + incoming.length +
          ' finding(s). A valid pass buckets EVERY finding EXACTLY ONCE (a {0..N-1} permutation of source_index) with a legal bucket and an explicit boolean; a bare count check would pass a drop+duplicate')
      } else {
        const adj = adjudicateHeadline(hb.buckets)
        headlineAdjudication = { verdict: adj.verdict, headline: HEADLINE, distribution: adj.distribution, upheldBy: adj.upheldBy, buckets: hb.buckets, reason: null }
        log('review-fleet: headline ' + adj.verdict + ' -- ' + HEADLINE_BUCKETS.map(function (b) { return adj.distribution[b] + ' ' + b }).join(', ') +
            '; ' + adj.upheldBy.length + ' finding(s) show a claimed harm still standing' +
            (adj.verdict === 'NOT-UPHELD'
              ? '. The findings may still be valid and worth fixing -- NOT-UPHELD is a verdict about the HEADLINE only (G#401)'
              : '. At least one finding shows the artifact did not do what it claimed'))
      }
    }
  }
} else {
  // GENERATE: one agent per dimension produces findings; then ALL findings verify together under the
  // global concurrency cap. The review->verify barrier is REQUIRED: the throttle can only bound the
  // whole burst once every finding is known (per-dimension verify could not cap total concurrency).
  // Reviews are cheap (DIMENSIONS.length agents); the verify burst is the expensive part we tame.
  phase('Review')
  const reviews = await parallel(LENSES.map(function (l) {
    return async function () {
      const short = lensShortName(l.lens)
      // G#236: the designated axis lens gets the tiered `examined` cap; every lens is told its actual
      // cap and to self-truncate -- the schema layer can only reject an overflowing report whole.
      const examinedCap = (l.requireAxisDeclaration === true) ? EXAMINED_CAP_AXIS : EXAMINED_CAP
      const mkLens = function (nudge) { return agent(
        'Review the target through THIS LENS ONLY: ' + l.lens + '\n\nTarget: ' + target +
        '\n\nRead the actual code/diff first. Report concrete findings, each with file (and line if known), severity, and a one-line fix. `examined` is ALWAYS required and substantive -- state specifically what you inspected (files, hunks, paths), findings or not. Returning ZERO findings is a valid, good result -- do not invent issues -- but then `examined` must also say why the target is clean for this lens. Keep every field concise (a sentence or two); report at most ~15 findings -- past that, keep the highest-severity ones and note the overflow in `examined`. `examined` has a HARD ' + examinedCap + '-character schema cap: keep it a terse inventory of what you inspected (files/hunks/paths plus a one-line clean-rationale), NOT your full analysis -- if you are about to exceed it, cut content and end with " [truncated]" rather than overflow; an overflowing report is REJECTED whole and can kill this lens (G#236).' +
        ' GROUNDING (G#154): an ABSENCE / coverage finding ("X is missing / not handled / present nowhere / used by nothing") is valid only if you actually inspected the source it denies -- name that source in `examined` and grep the behavioral concept before claiming absence; do not assert a gap you did not ground.' +
        REMIT_RULE +
        (nudge || '') + READONLY,
        { label: 'review', phase: 'Review', schema: schemaForLens(l), agentType: REVIEWER, model: l.model || REVIEWER_MODEL }
      ) }
      // stageAgent retries a crashed lens INSIDE this thunk -- one sequential re-run while the other
      // lenses proceed; never a burst.
      let review = await stageAgent(function () { return mkLens() }, 'lens "' + short + '"')
      // G#78: a DEGENERATE result (placeholder proof-of-work in `examined` -- with OR without
      // findings; the literal "test" was the live shape both ways) is a dead lens wearing a valid
      // return shape. The death mode is usually schema/retry-cap pressure, not a real zero -- so
      // re-dispatch ONCE before declaring it dead.
      let lensDead = false
      if (review != null && isDegenerateLens(review)) {
        log('review-fleet: lens "' + short + '" returned a DEGENERATE result (no substantive proof-of-work in `examined`; ' + (((review.findings) || []).length) + ' finding(s) attached) -- re-dispatching once (G#78)')
        const retry = await stageAgent(function () { return mkLens(
          '\n\nNOTE: a previous attempt at this lens returned no substantive `examined` -- that is not acceptable. Fill `examined` with the SPECIFIC files/hunks you actually inspected (and, if you report zero findings, why each is clean for this lens).'
        ) }, 'lens "' + short + '" (degenerate re-dispatch)')
        if (retry != null && !isDegenerateLens(retry)) {
          review = retry
        } else {
          // Still degenerate after the nudge: the lens is DEAD for COVERAGE purposes -- its dimension
          // was not credibly reviewed, so the run must be INCOMPLETE -- but any findings it did emit
          // are still worth adversarial verification (recall preserved; the verifiers gate them, and
          // the P1 hole was precisely that a placeholder finding EXCUSED the lens instead). Keep
          // whichever attempt carried more findings.
          lensDead = true
          const aF = (review && review.findings) || []
          const bF = (retry && retry.findings) || []
          if (bF.length > aF.length) review = retry
        }
      }
      // A null or still-degenerate review here is a lens that crashed/refused/placeholder'd through
      // EVERY attempt -- never a clean pass for its dimension. Log the coverage hole AND enroll it in
      // the dead-lens roster so the run's status fails closed (no-silent-caps; G#78: INCOMPLETE,
      // never GO) -- even when its unproven findings still flow to the verifiers below.
      if (lensDead || review == null || review.findings == null) {
        const salvaged = (review && review.findings && review.findings.length) || 0
        deadLenses.push(short)
        log('review-fleet: lens "' + short + '" is DEAD (null/refused/degenerate on all attempts) -- COVERAGE HOLE for this dimension, NOT a clean zero; the run is INCOMPLETE' +
            (salvaged ? ' (its ' + salvaged + ' unproven finding(s) still go to adversarial verification)' : ''))
        coverageHoles.push({ stage: 'review', lens: short, reason: 'lens returned null/refused/degenerate on all attempts (incl. one degenerate re-dispatch) -- this dimension was NOT credibly reviewed; not a clean zero (G#78: a dead lens makes the run INCOMPLETE, never GO' + (salvaged ? '; ' + salvaged + ' salvaged finding(s) forwarded to verification without coverage credit' : '') + ')' })
      } else {
        // G#163: on a LIVE (credibly-reviewed, non-dead) lens, machine-enforce the G#161 write-path
        // axes (TIME, IDENTITY, PROOF_SHAPE) -- but ONLY for the DESIGNATED lens (l.requireAxisDeclaration), via axisCoverageHole's
        // lens-metadata gate. A dead lens already logged its own hole above; re-flagging it here would
        // double-count, so this runs ONLY in the else (the if-condition's negation guarantees a live
        // review with a findings array). For the designated lens: an omitted/non-boolean classification,
        // or stateful=true with an empty axis, is a coverage hole -> INCOMPLETE (closing the v1 omission
        // escape); a non-designated lens returns null (no obligation). NO re-dispatch (INCOMPLETE is the
        // safe/observable direction; the write-path prompt makes an explicit classification the default).
        const axisHole = axisCoverageHole(review, l)
        if (axisHole) {
          log('review-fleet: lens "' + short + '" -- ' + axisHole + ' (G#163 axis coverage hole -> INCOMPLETE)')
          coverageHoles.push({ stage: 'review', lens: short, axis: true, reason: axisHole })
        }
      }
      // G#347b: carry the TARGET-level classification out of the lens stage. Dropping it here is
      // exactly what made the critic trigger unreachable -- findings cannot carry it (their schema
      // is additionalProperties:false and declares no such property).
      return { dim: l.lens, findings: (review && review.findings) || [], stateful_write_path: !!(review && review.stateful_write_path === true) }
    }
  }))
  // G#347b: reduce the per-lens declarations to the run-level flag the critic gate reads.
  statefulWritePathDeclared = reviews.filter(Boolean).some(function (rv) { return rv.stateful_write_path === true })
  const toVerify = []
  // G#656 dispatcher-side half: an out-of-remit observation is NOT escalated as a finding. Partition it
  // out BEFORE the verify burst -- a verifier cannot settle it either (being unsettleable from the
  // artifact IS what put it out of remit), so verifying it spends budget to produce a verdict nobody
  // should act on, at the same confidence as verdicts that were earned.
  reviews.filter(Boolean).forEach(function (rv) {
    rv.findings.forEach(function (f) {
      if (f && f.out_of_remit === true) outOfRemit.push({ finding: f, dim: rv.dim })
      else toVerify.push({ finding: f, dim: rv.dim })
    })
  })
  if (outOfRemit.length) log('review-fleet: ' + outOfRemit.length + ' OUT-OF-REMIT observation(s) partitioned out of the verify set (G#656) -- surfaced separately, NOT escalated as findings; each needs someone who knows the operation: ' +
      outOfRemit.map(function (o) { return lensShortName(o.dim) + ': ' + ((o.finding && o.finding.title) || '(untitled)') }).join('; '))
  log('review-fleet: ' + toVerify.length + ' raw finding(s) across ' + DIMENSIONS.length +
      ' lenses -> verifying at concurrency ' + CONCURRENCY)
  phase('Verify')
  const vr = await verifyAll(toVerify)
  flat = vr.gated
  verificationCoverage = vr.coverage
}
// G#668: publish the VERDICT DISTRIBUTION, not only the headline count. An option that is true on
// nearly every input carries ~0 bits while still READING AS MEASUREMENT downstream, so a modal share
// above ~50% is a fact about the VERDICT VOCABULARY rather than a finding about the target. Floor at
// 4 adjudicated rows: below that a modal share is an artifact of the denominator, not a smell.
function verdictDistribution(rows) {
  const d = { confirmed: 0, refuted: 0, needsReverify: 0, scopedOut: 0 }
  rows.forEach(function (f) {
    if (f.confirmed) d.confirmed++
    else if (f.needsReverify) d.needsReverify++
    else if (f.scopedOut) d.scopedOut++
    else d.refuted++
  })
  const total = rows.length
  let modal = null, modalShare = 0
  Object.keys(d).forEach(function (k) {
    if (total && d[k] / total > modalShare) { modalShare = d[k] / total; modal = k }
  })
  return { counts: d, total: total, modal: modal,
           modalShare: total ? Math.round(modalShare * 100) / 100 : 0,
           designSmell: !!(total >= 4 && modalShare > 0.5) }
}
const confirmedRaw = flat.filter(function (f) { return f.confirmed })
confirmedRaw.forEach(function (f, i) { f._id = 'c' + i })  // stable ids for the coverage guarantee
const needsReverify = flat.filter(function (f) { return f.needsReverify })
log('Review fleet: ' + confirmedRaw.length + ' confirmed of ' + flat.length + ' raw findings (pre-dedup)' +
    (needsReverify.length ? '; ' + needsReverify.length + ' NEEDS-RE-VERIFY (verifiers crashed or abstained -- not refuted on merit)' : ''))
// G#244: a CONFIRMED finding whose reviewer-proposed FIX was flagged is valid but its fix is suspect --
// surface it so the adjudicator does not apply the reviewer's fix verbatim (fixConcern rides each finding
// in `confirmed`/`all`). Generate-mode findings have no fix_direction, so fixConcern is always null there.
const fixConcerns = confirmedRaw.filter(function (f) { return f.fixConcern })
if (fixConcerns.length) log('review-fleet: ' + fixConcerns.length + ' CONFIRMED finding(s) with a FLAGGED-or-UNVETTED proposed fix (G#244: finding valid, fix suspect/unvetted -- do NOT apply the reviewer fix verbatim): ' +
    fixConcerns.map(function (f) { const c = f.fixConcern; return (f.title || f._id) + ' [' + (c.directions.length ? c.directions.join('/') : 'unvetted x' + c.unvetted) + ']' }).join('; '))

// --- Dedup + tier (Trial 1 follow-up): collapse the same gap reported by multiple lenses,
// and split into primary (code defects OR medium+ severity) vs secondary (low-severity
// coverage/reuse notes). TIERING, NOT DROPPING -- a real low-severity BUG stays primary;
// nothing is discarded, so recall is unaffected. Falls back to "all confirmed = primary"
// if the synthesis agent is skipped or dies.
let primary = confirmedRaw
let secondary = []
let synth = null
if (confirmedRaw.length >= 1) {
  phase('Synthesize')
  synth = await stageAgent(function () { return agent(
    'You are a review synthesizer. Below are confirmed review findings (each already adversarially verified as real). Do TWO things and DROP NOTHING:\n' +
    '1) DEDUP: cluster findings that describe the SAME underlying issue into one issue, even if worded differently or raised by different lenses (e.g. the same uncovered code path reported once as a write-path gap and once as a test-coverage gap = ONE issue). Merge their source dimensions into the dimensions[] array and set merged_count to how many raw findings collapsed in.\n' +
    '2) TIER each unique issue: tier="primary" if it is a CODE DEFECT (a real correctness / write-path / data-correctness / security bug) OR its severity is medium/high/critical; tier="secondary" only if it is a low-severity test-coverage / reuse / style NOTE on otherwise-correct code. IMPORTANT: a real low-severity BUG is still "primary" -- only non-defect low-severity notes go to "secondary". Keep severities as reported.\n' +
    'COVERAGE (mandatory): every input finding has an "id". Each id MUST appear in exactly one output issue\'s source_ids[]. You may merge several ids into one issue, but you may NOT drop any id. Set merged_count = source_ids.length.\n\n' +
    'Confirmed findings JSON (with ids):\n' + JSON.stringify(confirmedRaw.map(function (f) {
      return { id: f._id, title: f.title, file: f.file, line: f.line, severity: f.severity, dimension: f.dimension, fix: f.fix }
    })) + READONLY,
    { label: 'synthesize', phase: 'Synthesize', schema: SYNTH_SCHEMA, agentType: REVIEWER, model: REVIEWER_MODEL }
  ) }, 'synthesize agent')
}
// G#244 (external review 2026-07-18): synthesized issues LOSE fixConcern (SYNTH_SCHEMA has no fix-validity
// field, and the synth agent is not trusted to carry it). Re-attach it DETERMINISTICALLY from each issue's
// source_ids -> the confirmed findings' fixConcern (thread-the-identifier, G#57), so a primary/secondary
// issue whose reviewer-proposed fix a verifier flagged carries the warning -- not just confirmed/all.
const confirmedById = {}
confirmedRaw.forEach(function (f) { confirmedById[f._id] = f })
function attachFixConcern(issue) {
  const cs = (issue.source_ids || []).map(function (id) { return confirmedById[id] && confirmedById[id].fixConcern }).filter(Boolean)
  if (!cs.length) return issue
  const directions = []
  let flagged = 0, unvetted = 0, of = 0
  cs.forEach(function (c) { flagged += (c.flagged || 0); unvetted += (c.unvetted || 0); of += (c.of || 0); (c.directions || []).forEach(function (d) { if (directions.indexOf(d) === -1) directions.push(d) }) })
  return Object.assign({}, issue, { fixConcern: { flagged: flagged, unvetted: unvetted, of: of, directions: directions, sources: cs.length } })
}
if (synth && synth.issues) {
  const cov = coverageProblems(confirmedRaw, synth.issues)
  const covOK = cov.missing.length === 0 && cov.duplicate.length === 0 && cov.unknown.length === 0 && cov.empty === 0
  if (covOK) {
    primary = synth.issues.filter(function (i) { return i.tier === 'primary' }).map(attachFixConcern)
    secondary = synth.issues.filter(function (i) { return i.tier !== 'primary' }).map(attachFixConcern)
    log('Synthesis: ' + synth.issues.length + ' unique issues (' + primary.length + ' primary / ' +
        secondary.length + ' secondary) from ' + confirmedRaw.length + ' confirmed; coverage OK -- exactly-one mapping verified')
  } else {
    // COVERAGE GUARANTEE FAILED (missing dropped / duplicate double-counted / unknown invented id):
    // do not trust a partial or mismapped dedup -- fall back to all-confirmed=primary, nothing lost.
    primary = confirmedRaw
    secondary = []
    synth = null
    log('Synthesis COVERAGE FAILED -> FALLBACK to all-confirmed=primary (nothing dropped). ' +
        'missing=[' + cov.missing.join(',') + '] duplicate=[' + cov.duplicate.join(',') + '] unknown=[' + cov.unknown.join(',') + '] empty=' + cov.empty)
  }
} else if (confirmedRaw.length >= 1) {
  log('Synthesis skipped/failed -> returning all ' + confirmedRaw.length + ' confirmed as primary (no dedup/tier)')
}
const refuted = flat.filter(function (f) { return !f.confirmed && !f.needsReverify })
// G#351: findings every live verifier judged REAL-but-out-of-scope. Without this they sit inside
// refuted[] indistinguishable from genuine kills -- the exact collapse that let a live duplicate-
// order path reach a report as 'killed'. A caller reviewing a diff should read this bucket:
// these are defects the panel did NOT reject, they are simply older than the change under review.
const scopeExcluded = refuted.filter(function (f) { return f && f.scopedOut === true })
// G#78: FAIL CLOSED on any un-adjudicated stage. status is the single field a caller must gate on
// BEFORE reading counts: 'INCOMPLETE' means one or more lenses/stages never actually reported (dead
// lens, null/unproven parse, unverifiable free-prose coverage), so "0 confirmed" from this run is a
// coverage hole, not a clean bill of health -- that project's false-GO was produced by a caller counting
// confirmed.length===0 while the dead coverage lens sat silently absent from every bucket.
// G#90 extends the same family from lens-death to VERIFY-SLOT death: status is also INCOMPLETE
// whenever needsReverify is NONEMPTY (a hard rule, deliberately not a "large fraction" threshold --
// external-review refinement 2026-07-11). Measured: 104 of 151 verify slots died mid-burst on a usage
// limit, findings gated correctly to needsReverify, yet status read COMPLETE -- an aggregate green
// over dead workers. A finding whose verdict is indeterminate-because-verifiers-crashed means the
// verify stage did not fully run; hand-adjudicate needsReverify (or re-run) before trusting counts.
// criticRequired stays orthogonal (the 0-confirmed/0-primary axis) -- do not overload it.
const status = (coverageHoles.length || needsReverify.length) ? 'INCOMPLETE' : 'COMPLETE'
if (status === 'INCOMPLETE') {
  log('review-fleet: status INCOMPLETE -- ' + coverageHoles.length + ' coverage hole(s)' +
      (deadLenses.length ? '; DEAD LENSES: ' + deadLenses.join(', ') : '') +
      (needsReverify.length ? '; ' + needsReverify.length + ' finding(s) NEEDS-RE-VERIFY (G#90: verify slots crashed/abstained -- verificationCoverage ' +
        verificationCoverage.completed + '/' + verificationCoverage.expected + ' completed, ' +
        verificationCoverage.exhausted + ' exhausted, ' + verificationCoverage.indeterminate + ' indeterminate)' : '') +
      '. Do NOT read this run as a pass: re-run the dead/unproven stage(s) (a lens re-run is cheap) and hand-adjudicate any needsReverify before trusting any zero (G#78/G#90)')
}
// G#73, made runtime-visible (external review 2026-07-10: "caller runs a critic" was documentation
// only): criticRequired=true on ANY 0-confirmed OR 0-primary run. The 0-primary half (F2/G#166,
// external review 2026-07-14) closes the hole that let a valid finding slip through G#163 v1: a
// secondary-only run confirms >=1 finding yet 0 PRIMARY defects -- a de-facto zero for the primary
// question, exactly when the completeness critic is load-bearing -- so the return says so as a field,
// not just a header note. primary.length===0 subsumes confirmedRaw.length===0 (an empty confirmed set
// leaves primary empty via the L1162 init); the explicit first clause is kept for read-clarity. On
// INCOMPLETE runs the FIRST duty is re-running the dead/unproven stages; the critic gates the zero either way.
//
// G#347 (2026-08-03) WIDENS this beyond the zero. The framing above -- "gate the ZERO" -- made the
// flag fire exactly when there is nothing to explain, and the critic's raw material is `refuted[]`,
// which a NON-zero run has MORE of, not less. Measured twice, independently, both non-zero:
//   * 2026-07-27, flag false (6 confirmed incl. 2 HIGH): the critic, run anyway because the project's
//     plan mandated it unconditionally, RESURRECTED a HIGH the panel had killed and named a missing
//     modality. Single most valuable agent in a 51-agent review; third consecutive critic-catch there.
//   * 2026-08-02, flag false (11 confirmed): per-finding adjudicators were byte-accurate yet missed a
//     defect no finding touched, and one killed finding was dismissed on a reachability argument its
//     OWN verifier had refuted -- the parent set shipped the understated severity anyway.
// Both of the row's proposed widenings are wired, because both are computable from fields already on
// the schemas and each catches a different failure:
//   (a) KILLED-A-HIGH -- a panel that refuted a high/critical finding owes an explanation. `severity`
//       is a required enum on each FINDING ITEM (the `severity:` line inside FINDING_SCHEMA's
//       findings[].items), and `refuted` holds finding objects, so this needs no new plumbing.
//   (b) STATEFUL WRITE PATH -- G#161's rare-path under-reporting is worst exactly here, and G#163
//       already forces the designated lens to return `stateful_write_path` as an explicit boolean.
//       CAUTION, this is where the first cut went wrong: that boolean lives on the TOP-LEVEL lens
//       response, NOT on a finding item -- so unlike (a) it DOES need plumbing, and reading it off
//       `flat` made the trigger unreachable. It now arrives via `statefulWritePathDeclared`, which
//       the generate branch reduces from the lens responses. Do not "simplify" it back onto `flat`.
//       (Both bullets deliberately name the FIELD rather than a line number: the original comment
//       cited L441/L451, both of which had already drifted, and the wrong one was load-bearing.)
// criticRequired stays a single boolean (callers gate on it); `criticReasons` carries WHICH trigger
// fired, so a caller can tell "gate the zero" from "explain the kill" without re-deriving it.
const HIGH_SEVERITIES = { high: true, critical: true }
const refutedHigh = refuted.filter(function (f) { return f && HIGH_SEVERITIES[f.severity] === true })
const statefulWritePath = statefulWritePathDeclared
const criticReasons = []
if (confirmedRaw.length === 0) criticReasons.push('0-confirmed (G#73)')
if (primary.length === 0) criticReasons.push('0-primary (G#166)')
if (refutedHigh.length) criticReasons.push(refutedHigh.length + ' refuted high/critical finding(s) (G#347a: a panel that KILLED a HIGH owes an explanation)')
if (statefulWritePath) criticReasons.push('stateful write path declared by the designated lens (G#347b)')
const criticRequired = criticReasons.length > 0
if (criticRequired) {
  log('review-fleet: criticRequired=true -- ' + criticReasons.join('; ') +
      '. Run the completeness critic before accepting this run' +
      (status === 'INCOMPLETE' ? ' (and re-run the dead/unproven stages FIRST -- this run is INCOMPLETE)' : ''))
}
const verdicts = verdictDistribution(flat)
if (verdicts.designSmell) log('review-fleet: VERDICT DISTRIBUTION design smell (G#668) -- "' + verdicts.modal +
    '" is ' + Math.round(verdicts.modalShare * 100) + '% of ' + verdicts.total + ' adjudicated finding(s). ' +
    'A verdict true on nearly every input carries ~0 bits while still reading as measurement downstream. ' +
    'This is a fact about the VERDICT VOCABULARY, not about the target.')
return { status: status, verdictDistribution: verdicts, outOfRemit: outOfRemit, criticRequired: criticRequired, criticReasons: criticReasons, deadLenses: deadLenses, primary: primary, secondary: secondary, needsReverify: needsReverify, refuted: refuted, scopeExcluded: scopeExcluded, confirmed: confirmedRaw, all: flat, coverageHoles: coverageHoles, verificationCoverage: verificationCoverage, headlineAdjudication: headlineAdjudication }
