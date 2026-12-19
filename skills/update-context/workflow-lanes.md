# A Workflow run that did not complete

`update-context` Step 1 sends a wrap here when the evidence script's report has a `WORKFLOWS` section. A wrap whose report has none never needs this file. This text was moved word for word out of `SKILL.md`, so "Step N", "above" and "below" also point into that file.

---

A `WORKFLOWS` section appears when a Workflow run in this project's scope did not complete: report each `FINISHED` lane's verdict as that lane's result, and read each `NO RESULT` lane's cause line before any re-run. A wrap is closing mode, so it re-runs and fixes no lane here: each `NO RESULT` lane goes into the handoff as an open item, with its cause and what its re-run needs. A schema rejection (`StructuredOutput rejected`, unparseable JSON included) or a tool or API error kills the lane again on a re-run with the same schema and prompt, so the item says to fix that cause (the schema, the prompt, the tool) first; only a lane cut off with no recorded cause (`no terminal state recorded`, `no transcript`, `unknown`, `cause unavailable`) is re-run as it was, after the wrap. Never record the whole run as "killed, re-run".
