# Interview contract

Pass strings for all ordinary fields. Comma-separated values work for lists. See the repository's `examples/clinic.json` for a complete case.

- `mode` — new, existing, feature, repair, migrate or review
- `conversation_language` — ar or en for the interview. For other languages translate the questions in the host. Keep interface languages and directions in `languages` (e.g. Arabic RTL, English LTR) and programming languages and frameworks in `stack`.
- `experience` — nontechnical for plain language or technical for engineering questions. For an owner without a stack, ask whether to compare options (`autonomy` set to delegate) or use their preference (manual). Supplying an existing stack skips this choice.
- `deferred` — a list of unanswered field names. Enter in the local wizard postpones an interview question. Supply the answer when ready or remove its key from this list to ask again.
- `name`, `goal`, `users`, `platforms`, `stack`, `languages`, `constraints`, `acceptance` — keep the business goal separate from technology choices. Use `autonomy` set to delegate to request options. A legacy stack of “undecided” also requests options unless autonomy is manual.
- `budget` — low prioritizes initial cost and standard allows for managed services. Keep actual spending limits in `constraints`. For delegated choices the `technology` preview compares illustrative web and mobile options. Review `unsupported` platforms and catalog `gaps` separately. No price or platform compatibility is verified. Save a `stack` only after the owner chooses.
- `research` — off by default. After explicit permission, allowed prepares a generic `research_query` using only recognized platform names. The preview sends nothing. Review the query with the owner before any external lookup.
- `features`, `data`, `privacy`, `services`, `offline`, `failure`, `deployment` — concrete features, stored data, access rules, external integrations, offline policy, failure handling and deployment context. Omit absent integrations. Use an explicit empty list when there are none.
- `categories` — optional catalog category IDs for unusual technologies. The helper uses a first-pass vocabulary. Correct accidental matches by supplying `tags` as a complete list of confirmed technology and platform terms instead of automatic detection.
- `components`, `journey`, `states` — ordered names of actual components along a request, user steps and lifecycle states. Never infer transitions from an unordered inventory. For branching flows supply `edges`, `steps`, `transitions` respectively as arrays of [from, action, to] triples.
- `messages`, `flows`, `hosts` — arrays of [from, action or data, to] for sequence messages, data movement and deployment links. Include real trust boundaries in flows. Avoid fictional infrastructure.
- `actions` and `links` — [from, action, to] rows for use cases and network connections. `pipeline` lists ordered delivery stages. Record domain answers under the exact returned keys such as `conflict`, `exam_timeout`, `stock` and `preserve`.
- `relations` — arrays of [entity, cardinality, entity, label] with ASCII entity names and Mermaid cardinalities such as ||--o{. Ask about optionality.
- `failure_checks` in the preview pairs each booking or exam decision with a proposed test. A null decision remains open even when deferred. Ask the owner who wins a conflict or what happens to unsynced answers. Confirm or revise the check before adding it to `acceptance`.
- `diagrams` — ordered IDs, recommended, all or none. Save a revised list explicitly if the user changes their mind.
- `reviews` — optional object keyed by diagram ID, each holding the strings risk and improve for a project-specific finding and test. Unspecified views show review prompts only.

The preview returns current answers, missing questions, catalog matches and diagram options. Check the exact fields listed in questions. Use `--save` between rounds. A diagram-only review can generate views once their required facts and project name are known, even when unrelated interview questions remain.

For existing projects, present each `observed.conflicts` item with its sources.
A difference may be intentional. Save the owner's choice as
`{"decisions":{"conflict-…":"preserve"}}` or `migrate` using the reported ID.
Merge prior choices when sending a patch. The requested stack stays visible even
when preserving the existing implementation. Revisit new IDs after changing inputs.

The optional `domain` selects a pack. Its `decisions` map shows unresolved
answers as null, including deferred ones. The wizard and brief surface the
proposed domain tests and any expert review requirement. The commerce pack
accepts the existing generic `stock` answer unless `commerce_stock` is supplied.
