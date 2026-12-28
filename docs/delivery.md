# Local release and maintenance rehearsal

Run from the repository root with the same Linux isolation prerequisites as the SQLite recovery tests.

```sh
python3 -m unittest discover -s tests -p 'test_delivery*.py'
```

The examples in [test_delivery.py](../tests/test_delivery.py) and [test_delivery_monitoring.py](../tests/test_delivery_monitoring.py) use temporary projects, synthetic quality results, a mocked tracker and an actual isolated SQLite migration rehearsal. They make no network requests. The fixture product is a static HTML version page. The Git-backed path also delivers the reviewed site files listed below. The rehearsal verifies its bytes and heading locally. It does not test a hosted service, a browser journey, GitHub permissions or a customer application.

## Release and handover

Use the coordinator with a configured project `Policy` and authenticated owner. Keep its vault outside the worker project. The coordinator supplies trusted evidence and callbacks. The library cannot authenticate a caller or establish that a supplied fixture report is truthful.

1. Call `delivery.prepare(version, quality, checks, recovery)` with the five passing gate results from the offline quality evaluator, the staging results and the successful `recovery.rehearse` report. Staging checks must mark integration, regression, performance, security and operations as `passed`. Destructive SQL requires its own migration grant. The package records the rehearsal reference and row counts.
2. Review the canonical JSON bytes. They contain the page, static configuration, release notes, manual test, license information, limitations and restore instructions. The metadata binds these files to checks and candidate revisions. Keep `delivery.digest(package)` separately. Call `delivery.install(package, digest, new_path)` to preview, install or restore into a fresh directory. The installer accepts only the fixed fixture schema and generated files.
3. For a simulated tracker task, call `merge = delivery.request_release(tracker, task, package, read_version)`. The tracker must already have a synced issue. Supply a trusted reader of the fixture version by commit SHA. The adapter checks the staging-to-main candidate and uses the tracker's protected merge path. Tests simulate the tracker responses. Use a fresh task for a different release.
4. After review, the owner grants `policy.approve(owner, "deploy", "test", digest)`. Call `delivery.Target(policy).deploy(owner, package, merge)`. The target records intent before merging, checks ancestry and version, rechecks permission, and reads back the deployed bytes before returning a receipt. The deployment ledger and installed site live in separate locations inside the project vault.
5. To simulate response loss use `interrupt=True`. Recreate the target and retry the identical deployment. A matching receipt avoids a second merge. Unmatched intent stops deployment and rollback for manual investigation. Inspect the tracker and local target before discarding an ambiguous rehearsal.
6. To return to an earlier healthy digest, approve `("rollback", "test", current + "->" + prior)` and call `target.rollback(owner, prior)`. This restores the static page only. The database trial has its own independent backup and restore.

## Local promotion and recovery

`delivery.Target(policy, health=probe)` installs a clean directory under
`policy.vault/releases/<digest>` for each approved artifact. The ledger selects
the active directory transactionally. Use `target.active_path()` to resolve it
after each promotion. Serve only that exact directory to a local test client.
Keep the vault and the parent directory private. The same readback checks
apply to generated fixtures and Git-backed packages.

The optional trusted callback `probe(path, release_digest)` must return literal
`True` before activation or rollback. Supply the same probe on restart. The
target compares every file and the full directory inventory with the approved
package before and after the probe. Failed checks preserve the prior active
release. Both `active_path()` and `live()` reject changed installations. Retain
all prior packages and release directories needed for rollback.

- After a verified merge, the target saves its receipt before installation.
  Retry `deploy` with the same package after a failed probe. The target reuses
  that receipt without calling merge again.
- If the merge response itself was lost, normal retry remains blocked.
  `target.reconcile(actor, package, lookup)` requires the same grant and
  pending release. The trusted, read-only `lookup(revision)` must independently
  verify the original tracker task, merged tree, handover source and version.
  Return a mapping with `merged` (commit SHA), ordered `parents` (base, head)
  and integer `version` only on conclusive evidence. Never pass a merge
  operation to this interface. Uncertain results leave the intent pending.
- Snapshot rehearsals preserve `snapshot_sha256` in the artifact. Deployment
  checks the project recovery receipt as well as the migration audit event.
  The bundle includes neither the SQLite image nor customer rows.

[Integration tests](../tests/test_delivery_integration.py) exercise Git-backed
packages, lost merge responses, failed health checks, rollback and file
tampering on disposable local targets. Merge evidence in those tests is
synthetic. No hosted deployment is performed.

## Maintenance

Create a separate `monitoring.Monitor(policy, owner, target.live, ("availability",), 60)` per project and grant `policy.approve(owner, *monitor.scope)`. Signals are limited to availability and latency. Retention is in seconds from the first incident. Expired tickets are removed on access. The SQLite store in the coordinator vault survives restart. Schedule monitor.purge() to erase expired tickets even after revocation. Revocation via `policy.revoke(owner, *monitor.scope)` stops ingestion. Event details are discarded and repeats update a count.

Route fixes through ordinary tracker review and release approval. Call `monitor.repair(ticket, diagnosis, pull_request, digest)` with the coordinator-verified repair PR number and the new healthy release digest. The digest links to the approved package and its gate results. The monitor trusts the supplied PR association. Only a fresh healthy observation of the same signal on that release closes the ticket.

Pass one project's measurement rows at a time to `monitoring.report`. Keep permission decisions and project selection in the coordinator. Only numeric totals and predefined defect and detection categories leave this function. Do not share raw observations. `Experiments.trial` compares paired boolean results on controlled cases for a local batch size from 1 to 4. Any lost pass retains the earlier setting. `revert()` restores a previously applied value. Wider changes require independent human review outside this fixture. No shared defaults, policy or evaluation infrastructure are modified.

## Staging a Git-backed static site

For a disposable target, call `delivery.stage(repository, version, quality, recovery, run_checks)` with a verified gate report and the project's recovery receipt. Keep the coordinator and its evidence outside the candidate checkout. The Git commit must contain regular UTF-8 files under `handover/` matching `delivery.SITE_FILES` (1 MiB each maximum), including the complete self-contained source page with an exact `<h1>Release 2</h1>` marker for version 2. Document dependencies, licenses, restore steps and the user journey there. Only the generated static configuration and approved files are included. Review these files for secrets and private evaluator data independently. Filename filtering and simple pattern checks cannot guarantee sanitization.

The coordinator's callback tests the staged bytes in an isolated target and returns `{"release": delivery.digest(package), "checks": ...}` with all five staging outcomes. Only proceed on a successful return from stage. Inspect NOTES.md locally, grant the exact digest and pass `repository=` to request_release. Its trusted read_version callback must have local Git objects available for both reviewed candidate and merged commit. A source mismatch stops deployment. Test interruption and rollback as above. This scope excludes real production and backend migrations beyond the SQLite rehearsal.

Use `monitor.sync(ticket, tracker)` only with an authorized project tracker. Each incident keeps one durable task ID. Repeated events update its local count. Only a generic signal title and opaque marker go to GitHub. Remote issue retention requires separate review. For linked incidents, supply `verify(task, issue, pull_request, release)` to repair. The coordinator must check the approved deployment receipt and the merged repair with independent gates and return True. A fresh healthy observation enables the next sync to finish the tracked task. Unlinked tickets remain a local simulation.

If the gate policy ID is a human-readable version (for example v1), pass the original ID via `policy=` to request_release. Its hash must match the release, and the tracker checks both policy and acceptance against the trusted candidate statuses. Digest IDs can be carried directly.

عند تفعيل موقع موثّق يفحص الهدف تطابق بصمة السياسة الحالية مع الحزمة قبل الدمج
وعند التفعيل وبعد فحص السلامة. لا تكفي إعادة تفويض النشر عند تغيير السياسة.
أعد فحص المرشّح وإعداد الحزمة، وسوِّ نتيجة أي دمج سابق قبل بدء نشر آخر.
يبقى التراجع إلى إصدار سليم سابق خاضعاً لتفويض التراجع المستقل.
