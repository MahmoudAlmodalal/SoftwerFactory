# Interview contract

Pass strings for all ordinary fields. Comma-separated values work for lists. See the repository's `examples/clinic.json` for a complete case.

- `mode` — new, existing, feature, repair or review
- `name`, `goal`, `users`, `platforms`, `stack`, `languages`, `constraints`, `acceptance` — keep the business goal separate from the technology choices. Use explicit “undecided” when the user delegates a decision. Specify target languages separately from the programming stack.
- `features`, `data`, `privacy`, `services`, `offline`, `failure`, `deployment` — concrete features, stored data, access rules, external integrations, offline policy, failure handling and deployment context. Omit absent integrations. Use an explicit empty list when there are none.
- `categories` — optional catalog category IDs for unusual technologies. The helper uses a first-pass vocabulary. Correct accidental matches by supplying `tags` as a complete list of confirmed technology and platform terms instead of automatic detection.
- `components`, `journey`, `states` — ordered names of actual components along a request, user steps and lifecycle states. Never infer transitions from an unordered inventory. For branching flows supply `edges`, `steps`, `transitions` respectively as arrays of [from, action, to] triples.
- `messages`, `flows`, `hosts` — arrays of [from, action or data, to] for sequence messages, data movement and deployment links. Include real trust boundaries in flows. Avoid fictional infrastructure.
- `actions` and `links` — [from, action, to] rows for use cases and network connections. `pipeline` lists ordered delivery stages. Record domain answers under the exact returned keys such as `conflict`, `exam_timeout`, `stock` and `preserve`.
- `relations` — arrays of [entity, cardinality, entity, label] with ASCII entity names and Mermaid cardinalities such as ||--o{. Ask about optionality.
- `diagrams` — ordered IDs, recommended, all or none. Save a revised list explicitly if the user changes their mind.
- `reviews` — optional object keyed by diagram ID, each holding the strings risk and improve for a project-specific finding and test. Unspecified views show review prompts only.

The preview returns current answers, missing questions, catalog matches and diagram options. Check the exact fields listed in questions. Use `--save` between rounds. A diagram-only review can generate views once their required facts and project name are known, even when unrelated interview questions remain.
