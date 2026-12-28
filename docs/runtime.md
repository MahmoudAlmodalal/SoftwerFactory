# Task coordination

Only the operator invokes the coordinator. Supply a trusted actor and fixed private
store outside all projects. Run the coordinator from a trusted installation.
A worker must never receive these credentials or write access to this installation.

1. Call `runtime.py plan --project PATH --actor OWNER --store STORE --manifest JSON`.
   Review the returned HEAD, ready tasks and revision with the manifest.
2. Use `Policy(store, project).configure(owner, policy_version)` when setting
   up policy. Independent design review and an owner decision must exist for
   each entry of each task's `views` mapping. Approve every task by calling
   `DecisionStore(policy).authorize(owner, task["id"], task)` on the complete
   manifest row. Approve the run with `policy.approve(owner, "run", plan_id, revision)`.
   Dependency, deletion and production approvals remain separate.
3. Replace `plan` with `run`, `status`, `pause --task ID`, `resume` or
   `cancel --task ID`. Inspect each task's status, history and missing
   approvals. A denied task spends nothing. Re-approve and resume after
   review. A changed manifest or HEAD requires reconciliation and a newly
   approved revision. Never reset the attempt ledger to bypass limits.

## Build manifest and handoff

`runtime.from_backlog(backlog, plan_id="example", budget=100, parallel=2,
views={"overview": "v1"}, attempts={"F-build": [{"worker":"codex", "cost":40,
"review_cost":10}, {"worker":"claude", "cost":40, "alternative":"simplify", "review_cost":10}]})`
projects the approved planning graph onto build rows. Set explicit scope,
acceptance, skills with digest pins, constraints and token ceilings first.
For offline fixtures use a worker label other than a host name with a
pre-approved Python `code` string instead. Each task inherits only the verified
patches of its dependencies. Conflicting patches block before worker launch.
Aliases for the factory skill are withheld from workers and restored afterwards.

For the built-in SQLite broker, see [setup and accounting](subscriptions.md).
Call `runtime.runtime(args, broker=broker, active_skills=skills, review=lookup)`.
The broker settles measured worker usage and keeps review allocations until
a verdict. Its ledger persists across plan revisions within a project.

For a separate, operator-supplied runner the trusted operator calls
`runtime.runtime(args, runner=runner, active_skills=runtime.ActiveSkills(plan, home), review=lookup)`
with the same argument namespace as the CLI. See [runner contract](subscriptions.md).
Use an isolated, concurrency-safe reservation service. A host receives only
scoped UTF-8 files and explicit nulls for authorized new files. The manifest's cost and review cost are reserved
up front, even for rejected output. Actual usage is in the receipt.
A proposal stays in review until a later resume invokes
`lookup(task_id, patch_sha256)`. The trusted lookup returns `passed` or
`repair` only for the current independently evaluated candidate. Return
`None` for missing evidence. A lookup must read a prior result without
starting paid work. Only approved alternatives may retry. Keep fixtures
and production workers in separate manifests. Fixture success only proves
execution and must never authorize a merge.

Use the original discovery plan and trusted operator home for `ActiveSkills`.
The worker receives only the requested instructions after the entire package,
including references, is revalidated against project pins and current approvals.
For offline execution on Linux, use Landlock ABI 3+ or bubblewrap with private
namespaces, the system Python interpreter and libseccomp. Both modes deny
network and process creation inside single-process jobs.

For subscription tasks, call `quality.seal` before approval. Key the public
requirement by feature ID with the exact acceptance text. Set the build
row's `acceptance_pin` to the returned `acceptance` digest before computing the
manifest revision. Missing or changed cases stop dispatch before reservation.
Only the operator and evaluator access the private contract.
