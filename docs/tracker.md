# GitHub task workflow

`skills/agentc/scripts/tracker.py` exposes a Python interface for AC-08. Run
`python3 -B -m unittest discover -s tests -p 'test_tracker*.py'` for offline tests.
These simulate GitHub responses. They have made no remote changes.

## Operator setup

Use an authenticated `gh` installation for github.com. Scope the credential to
the intended repository and Project V2. Issue creation and updates require
Issues write, adding items requires project write, and branch, PR, merge and
cleanup operations need Contents and Pull requests write. Read Checks and
branch protection. Only a disposable fixture needs Administration write for
`protect()`, which replaces protection settings on both branches. This option
rejects the factory repository. Never designate a customer repository as disposable.

Use one trusted coordinator per repository. Give it a private state directory
outside the checkout and an operator-controlled authorization callback.
The callback receives the repository, project node ID, HTTP method, endpoint
and JSON payload. Only literal `True` permits the request. Match approvals to
the exact action, including the merge SHA. Denials and transport errors propagate.
Do not derive trusted publisher IDs, owner logins or permissions from task data.

With `skills/agentc/scripts` on the Python import path, a host can use this flow.

```python
from tracker import GitHub, Tracker

def setup(authorize, state_dir, project_node_id):
    api = GitHub("example/demo", project_node_id, authorize=authorize)
    return Tracker(state_dir, api, checks={"quality": 12345}, owners={"reviewer"})

def begin(flow, task):
    issue = flow.sync(task["id"], task["title"])
    if "conflict" in issue:
        return issue
    return flow.start(task["id"], "feat", sensitive=True)

def propose(flow, task_id):
    return flow.pull(task_id, "feat", scope="Export CSV", evidence="unit suite passed",
                     risks="large exports", missing="load test")
```

Replace the example values with the approved repository, GitHub App ID and
human reviewer logins. Pass one actionable planning task at a time. Skip
deferred tasks. `start` creates a remote branch from the current staging tip.
For a manual submission the developer checks it out, commits small changes such as
`feat(csv): export rows #7` using the returned issue number and pushes only
that task branch. The tracker checks commit messages and ancestry on GitHub
before opening the PR and before merge. The manual `pull` path expects an existing commit.
Reviewers judge whether the changes are small and coherent.

Call `flow.offline(task_id, "closed")` to queue a local state change on a synced
task. On reconnect, call `sync` again. If a conflict appears, display both
states. After explicit agreement pass the reviewed `conflict["updated"]`
as `accept_remote` to `sync`. The discarded local proposal remains in
`history`. This sync covers issue open/closed state and project membership.
Custom project fields are outside the interface.

## Submit a reviewed runtime patch

For broker-approved work, use the trusted coordinator's `Handoff.submit` after
`sync` and `start`. It supplies the runtime status and approved path list to
the tracker. Never pass a worker-provided receipt or file list as authority.
The low-level equivalent for an operator with the same verified evidence is

```python
record = flow.submit(
    task_id, project=project, state=reviewed_state,
    allowed_paths=approved_task["allowed_paths"],
    scope="Export CSV", evidence="Independent patch review passed",
    risks="Large exports", missing="Candidate CI",
)
head = flow.submitted_head(task_id, reviewed_patch_sha256)
```

This operation can write a commit and open a PR. The authorization callback
must inspect the GraphQL mutation, repository, branch, expected head and
proposed file contents. The input contains full base64 file contents and
must stay out of logs. Use an authorized repository with Contents and Pull
requests write access. The commit is bound to the staging tip recorded by
`start`. The runtime base and local HEAD must match that tip. The tracker
rebuilds the reviewed patch in a temporary bare Git repository, ignoring
uncommitted edits. Only additions and edits to regular non-executable files
on ordinary staging-based task branches are supported. Rebase dependent work
and repeat review before submitting it against a new staging tip.

The coordinator records the submission before calling GitHub's
`createCommitOnBranch` with `expectedHeadOid`. Retry the same task, revision
and patch after a lost response. A matching parent, tree and issue-linked
commit message allow recovery. A changed patch, unexpected head, missing
issue link or reset branch blocks the handoff. Keep the coordinator record
outside the checkout. No local branch, worktree or index is modified.
Submission leaves merge to the separate review and protection workflow.

## Review and merge

Record `version = flow.candidate(task_id)` for the PR. Publish trusted check
runs on `version["candidate"]`, GitHub's test merge of the returned base and
head. Run `flow.merge(task_id, version)` when ready. It checks both protected
branches, current parents, publisher identities, results and applicable
owner approvals. On `Blocked`, review the cause before retrying. Reuse the
same task ID and version after an interrupted merge. Keep the task branch
exclusive during cleanup. GitHub's REST ref deletion has no expected-SHA
argument, and merge pins the head while strict branch protection must guard
concurrent base changes. Issue read and update are also separate requests.
Serialize writers and reconcile ambiguous responses before retrying.

* Regular task PRs squash into staging. Sensitive tasks need an owner review.
* For releases, sync a separate task and call `pull` with kind `release`
  directly. Supply integration, regression and rollback evidence. The host
  controls release readiness. Production needs an owner review and a merge commit.
* For urgent fixes use `hotfix` in `start` and `pull`. After production merge,
  call `pull` with `backmerge` on the same task and review a new candidate.
  Resolve conflicts before retrying. Both PRs preserve merge commits.
  Avoid auto-closing keywords in PRs and commits. Call `flow.finish(task_id)`
  to close the issue after trusted checks pass on the resulting staging tip.

## Remaining live verification

An authorized disposable repository with main and staging, a Project V2
and a trusted check publisher is required to verify actual API permissions,
timeout visibility, project deduplication, rejection of direct pushes, stale
check enforcement, review dismissal, Git ancestry and cleanup. Use
`disposable=True` only for that fixture and explicitly authorize each
protection update. The offline suite cannot certify those server behaviors.

## Existing work and trusted checks

For a known AgentC issue use `flow.adopt("T44", 58)`. A mismatched marker or
previous binding blocks import. Initial sync also recognizes the historical
`<!-- AgentC T44 -->` marker. Review issue identity before importing.

For a disposable repository use the exact check names `code`, `tests`,
`security`, `acceptance`, `product` with trusted GitHub App IDs and a
separate publisher credential with Checks write. Only an operator holding
the evaluator result may call `flow.publish(task, report, policy, acceptance)`.
Never deserialize worker claims into this interface. Pass the current operator
pins to `flow.merge(task, version, policy=policy, acceptance=acceptance)`.
The external check ID binds the pins to the candidate. Publication reconciles
a lost response by looking for that ID before retrying.

## حالة التذاكر والفروع وطلبات الدمج

شغّل الأمر من بيئة المنسق الموثوق. استخدم مجلد حالة المتتبّع الخاص الخارجي
بصلاحية `0700` والمخصّص لمستودع ومشروع واحدين.

```sh
./agentc github status --project "$PROJECT" --state "$TRACKER_STATE" \
  --repo "$REPO" --project-id "$PROJECT_NODE_ID" --json
```

يعرض الأمر آخر ارتباط محلي لكل مهمة ويبيّن وجود تعارض أو تعديل معلّق.
استخدم `--task T44` لتحديد مهمة، واحذف `--json` للتقرير العربي.
لا يستدعي الوضع الافتراضي GitHub. تبقى حالة عضوية Project V2 محلية.
لقراءة حالة التذكرة والفرع وطلب الدمج من GitHub أضف
`--live --task T44 --store "$STORE" --actor "$ACTOR"` بعد مراجعة الربط
وتفويضه من المنسق. يُستدعى التالي فقط بعد مصادقة المالك وموافقته على
قراءة المهمة المحددة.

```python
from quality_cli import status_scope
policy.approve(actor, *status_scope(flow._load("T44")))
```

يلزم تثبيت هوية المستخدم ومسارات التخزين في المضيف كما في بقية أوامر المنسق.
يتحقق الأمر من التفويض قبل كل قراءة ولا يعدّل التذاكر أو سجل المتتبّع.
تغيير المستودع أو المشروع أو رقم التذكرة أو الفرع أو رقم طلب الدمج يتطلب
تفويضاً مطابقاً من جديد. يوقف المتتبّع المزامنة عند فقد علامة المهمة،
والدمج عند تغيّر رابط التذكرة أو إغلاقها. بعد فقد رد الإغلاق يقرأ الحالة
مجدداً قبل أي طلب تعديل.
