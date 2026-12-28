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
