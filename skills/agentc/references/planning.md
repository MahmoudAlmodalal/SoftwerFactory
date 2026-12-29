# Phase two

Use the normal project and input options. See [the sample patch](../../../examples/clinic-roadmap.json).

- features accepts a title, list of titles or list of objects with id, title, epic, acceptance and depends (IDs). Use distinct short ASCII IDs. Do not infer business priorities from dependency order. Stages group features that have no outstanding dependencies in earlier waves. Check actual write conflicts separately.
- routing accepts allowed (ordered subset of codex, claude, gemini, agy, opencode), models (agent to model ID), assign (role to allowed detected tool) and tokens (positive integer proposed cap). For example, use `{"allowed":["agy","codex"],"models":{"agy":"gemini-4-neon-low"},"tokens":50000}`. Discovery checks executable availability only. No model invocation happens here.
- Include failure for integrations and rollback for deployments. Inspect the review for gaps. Missing data must remain explicit. Never invent a recovery plan as an established fact.
- `--plan` or `--generate` creates a revision with PRD, roadmap, tasks, team, findings and optional gallery. Use explicit `--diagrams none` for a text-only request. Each request creates a separate snapshot. Read phase2.json for machine-readable routing, checks and hashes.
- `--feedback exported.json --input changes.json` checks the latest gallery revision and Mermaid hashes, records feedback and regenerates with the supplied changes. The program does not treat comments as instructions, approvals or patches.
- `--search TERM` checks local skill names. Only use `--online` for an authorized non-sensitive public term. Results are research leads. `--evaluate results.json` ranks supplied comparable trials, never approving the winner.
- Only after an explicit request to install named skills and independent attestation, run `--install id1,id2` against saved answers. No downloads or implicit changes to global tools. Missing approvals are blockers for installation only.
- `--probe-mcp NAME` starts a local stdio server from the user's configuration. Require prior authorization for that command and its possible external effects. It initializes and lists tools only. Report missing configuration and leave remote credentials outside the project.

Use the current preview's `design_contracts[view]` from the trusted host.
Each contract links the proposed Mermaid digest to scoped answers and observed
evidence. For independent review call `DecisionStore.review_contract(author,
reviewer, contract, report)` with authenticated identities. Record risk,
evidence, improvement, verification, disposition, cost, performance, security
and maintenance as text. Use `decide(owner, view, contract["revision"], action)`
for approve, revise or defer and `history(view, revision)` to audit these decisions.
Never derive an identity or an approval from a gallery export.

Use `--preview-plan --input -` before saving edits. Review `impact` for the
affected dependency closure, tests, budget, design changes and waves. Preserve
explicit feature IDs on title edits. A feature may specify `views` as a list
of relevant diagram IDs, defaulting to all selected views. The backlog shows
per-role token totals and a repair reserve of 20% of each build ceiling rounded
down. This reserve is already inside each ceiling. A pending approval is never
an execution grant. Resolve task blockers before requesting authorization.

Build tasks list `skill_pins` only for required skills active in both hosts.
The trusted coordinator calls `resolver.check_task(plan, root, home, task)` on
the reviewed task before dispatch. Replan on drift. Newly generated skill
comparisons include case content digests to detect mismatched trial inputs.

`--choose-connector FILE` takes `operation` (project, task, scope) and
`candidates` with unique IDs, kind, project, task, scopes, connected,
authorized, context_cost and reliability. It returns the selected ID, kind,
project, task and only the requested scope. Only the trusted coordinator may
supply live grants to `managers.dispatch`. Never use a preview as a grant or
retry an ambiguous result through another connector.
