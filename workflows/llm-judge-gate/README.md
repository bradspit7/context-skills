# llm-judge-gate — generalized LLM-judge statistical validator

Turn an n=1 "does the judge sort tricky cases right?" eval into a K-orderings x N-repeats
rate-with-bands standing gate, for ANY LLM judge / classifier / adjudicator.

**Canonical engine (single source of truth — the engine files live beside the recipe, one folder up):**
- `workflows/grade-llm-judge.js` — deterministic grader (rates, Wilson 95% bands, event gate
  classes, run accounting, manifest integrity self-checks)
- `workflows/llm-judge-gate.workflow.js` — campaign runner (batch-prose K×N / per-item modes,
  capture projection, crashed-child-as-failed-run)
- Recipe + manifest contract: `workflows/llm-judge-gate.md`

In the source setup these three live in the catalog's recipe folder,
`~/.claude/catalog/Workflow-recipes/`.

**This directory:** tests + worked example. The tests load the engine copies one folder up by
default — no dev copies, no drift. Set `WORKFLOW_RECIPES_DIR` to test an installed copy instead
(for example `~/.claude/catalog/Workflow-recipes`).

## Run the tests

From `workflows/`:

```bash
node llm-judge-gate/test-grade-llm-judge.js       # unit floor (grader semantics)
node llm-judge-gate/test-runner-fake-child.js     # runner body vs scripted fake child (no LLM)
node llm-judge-gate/test-oracle-equivalence.js    # generic == frozen Trial-9 gate, byte-exact
```

The oracle-equivalence test needs the frozen original gate and its four saved campaigns
(`fable5-audit/evals/` and `fable5-audit/trials/` in the central tooling repo). They are not
published, so outside that repo this test stops at its first `require` with `MODULE_NOT_FOUND`.

## Validation status (honesty label)

- Grader: **validated-by-equivalence** against the ratified Trial-9 oracle on all four saved
  campaigns, per-campaign + one multi-file aggregation-path check (195 assertions); plus the
  46-assertion unit floor.
- Runner batch-prose: fake-child-proven (assembly, projection, error paths; 28 assertions);
  not yet driven by a live campaign under the generic file.
- Runner per-item: fake-child-proven only; **unproven live** until its first real consumer.

## Provenance

Trial 9 of the review fleet built its statistical standing gate (4 real fleet defects found and
re-measured to zero). The engine was then extracted into this generic form; the frozen original
stays in the central tooling repo as the review fleet's own instrument AND as this tool's oracle.
The design went through an external 7-finding review, adjudicated by the review fleet.
