# A repo that reads `ahead 0`

`update-context` Step 7 sends a wrap here when a repo this session committed in reads `ahead 0`. Any other wrap never needs this file. This text was moved word for word out of `SKILL.md`, so "Step N", "above" and "below" also point into that file.

---

**`ahead 0` is TWO different states and the table must say which.** *"Nothing to push"* and *"someone else already published my commits"* both render as `0`, and only the first is what the reader takes it to mean. The difference matters most for a commit deliberately held for the user's review — a public generalization, a redaction — which can be published while the wrap reports "not pushed" in perfect good faith. When a row reports ahead 0 **and this session made commits in that repo**, spend one command before writing the row: `git reflog show <upstream>` (e.g. `origin/main`). Read the entry that moved the ref past your commit:
- **`update by push`** — this CLONE pushed. If it was not this session, a concurrent session sharing the checkout published your work. (Measured four separate times on one shared checkout; where several sessions share a working tree this is the normal case, not an exotic one.)
- **`fetch …: fast-forward`** or **`pull: fast-forward`** — the commits arrived from ANOTHER clone, i.e. another machine published them.
Report the distinguishing fact, not the bare number: `ahead 0 (nothing to push)` versus `ahead 0 — <sha> reached <upstream> without this session pushing it`. An ahead-count is true only for the instant it was taken, so a wrap that needs to *guarantee* non-publication cannot get that guarantee from a shared active branch at all — it commits somewhere unshared, or says plainly that it cannot promise it.
