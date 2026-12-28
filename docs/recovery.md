# SQLite migration rehearsal

Use a closed, disposable copy of an approved SQLite database with a real `items` table. Supply a standalone regular file up to 16 MiB with no WAL, SHM or journal sidecars. The operator is responsible for producing a consistent offline snapshot. Never pass the live database, credentials or private records to a developer worker.

## Scope and approval

Use a trusted coordinator installation with the scripts on the Python path. Review the migration text, the snapshot and its provenance before approving the rehearsal. The revision binds the exact source path, file contents and SQL. A changed input needs fresh approval. The authorized operation applies only to disposable copies.

```python
import recovery

sql = "CREATE TABLE version_log(version INTEGER);"
target, revision = recovery.snapshot_scope(snapshot_path, sql)
policy.approve(owner, "rehearsal", target, revision)
report = recovery.rehearse_snapshot(policy, owner, snapshot_path, sql)
if report["status"] != "passed" or not recovery.verify_receipt(policy, report):
    raise RuntimeError("Migration rehearsal did not qualify")
```

The conservative additive path accepts simple table creation. Data writes, deletion and most schema changes additionally require the owner's separate `policy.approve(owner, "migration", target, revision)` after review. Database attachment, explicit PRAGMA statements and virtual table creation or removal remain disabled even with that approval.

## Recovery and evidence

The coordinator stores a temporary byte-for-byte backup under the private policy vault. An isolated worker opens a verified copy and checks integrity, foreign keys and the initial item count. A second worker migrates a fresh copy. The coordinator restores the backup into a new workspace and repeats the initial checks even after a failed or timed-out migration. Each worker has a three-second deadline. The database supplied by the operator remains untouched.

Only successful rehearsals produce a private receipt. The release can carry the receipt reference, revision, snapshot digest and before/after row counts. `recovery.verify_receipt(policy, migration)` checks those fields against the project vault. Retain the vault with the operator's protected release records. Temporary copies are discarded. This exercise neither stores a durable production backup nor grants permission to apply a production migration.

Test on Linux with the same isolation requirements as the runtime.

```sh
python3 -B -m unittest discover -s tests -p 'test*recovery*.py'
```
