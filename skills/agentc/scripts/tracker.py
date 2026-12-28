"""Single-writer GitHub workflow. Keep task state in operator-owned storage."""

import base64
import hashlib
import json
import re
import subprocess
import tempfile
from pathlib import Path


GATES = {"code", "tests", "security", "acceptance", "product"}


class Blocked(RuntimeError):
    """Operator action or new evidence needed before continuing."""


class GitHub:
    """Operator-supplied authorization is checked before each gh invocation."""

    def __init__(self, repo, project, *, authorize=None, disposable=False):
        if not re.fullmatch(r"[\w-]+/[\w-][\w.-]*", repo, re.ASCII) or not project:
            raise ValueError("Provide owner/repo and project node ID")
        if (
            disposable
            and repo.lower().removesuffix(".git") == "mahmoudalmodalal/softwerfactory"
        ):
            raise PermissionError("AgentC itself cannot be the disposable target")
        self.repo, self.project = repo, project
        self.authorize, self.disposable = authorize, disposable

    def _call(self, method, endpoint, data):
        if (
            not self.authorize
            or self.authorize(self.repo, self.project, method, endpoint, data)
            is not True
        ):
            raise PermissionError("GitHub operation outside operator scope")
        args = ["gh", "api", "--hostname", "github.com", "--method", method, endpoint]
        if data is not None:
            args.extend(["--input", "-"])
        result = subprocess.run(
            args,
            input=json.dumps(data) if data is not None else None,
            text=True,
            capture_output=True,
            timeout=45,
            check=True,
        )
        return json.loads(result.stdout) if result.stdout.strip() else None

    def request(self, method, path, data=None):
        if ".." in path.replace("...", "") or not re.fullmatch(
            r"[A-Za-z0-9_.?=/&-]+", path
        ):
            raise ValueError("Invalid API path")
        if method != "GET":
            branch = (
                r"(feat|fix|test|chore|refactor|docs|hotfix)/[A-Za-z][A-Za-z0-9_-]*"
            )
            allowed = (
                method == "POST"
                and (
                    path in {"issues", "pulls"}
                    or path == "check-runs" and self.disposable and data["name"] in GATES
                    or path == "git/refs"
                    and re.fullmatch("refs/heads/" + branch, data["ref"])
                )
                or method == "PATCH"
                and re.fullmatch(r"issues/\d+", path)
                or method == "DELETE"
                and re.fullmatch("git/refs/heads/" + branch, path)
                or method == "PUT"
                and (
                    re.fullmatch(r"pulls/\d+/merge", path)
                    or self.disposable
                    and path
                    in {"branches/main/protection", "branches/staging/protection"}
                )
            )
            if not allowed:
                raise PermissionError("Operation is outside tracker scope")
        endpoint = f"repos/{self.repo}/{path}"
        if method == "GET" and path.endswith("/check-runs"):
            runs = []
            page = 1
            while True:
                batch = self._call(method, f"{endpoint}?per_page=100&page={page}", None)
                runs.extend(batch["check_runs"])
                if len(runs) == batch["total_count"]:
                    return {"total_count": len(runs), "check_runs": runs}
                if not batch["check_runs"] or len(runs) > batch["total_count"]:
                    raise Blocked("Check runs changed during pagination")
                page += 1
        if path in {"issues?state=all", "pulls?state=all"} or path.endswith("/reviews"):
            rows = []
            separator = "&" if "?" in path else "?"
            page = 1
            while True:
                batch = self._call(
                    method, f"{endpoint}{separator}per_page=100&page={page}", data
                )
                rows.extend(batch)
                if len(batch) < 100:
                    return rows
                page += 1
        return self._call(method, endpoint, data)

    def create_commit(self, branch, expected_head, message, additions):
        """Append a single commit atomically, only to a regular task branch."""
        if (not re.fullmatch(r"(feat|fix|test|chore|refactor|docs)/[A-Za-z][A-Za-z0-9_-]{0,48}", branch)
                or not re.fullmatch(r"[a-f0-9]{40}", expected_head)
                or not additions or not all(_safe_path(p) for p in additions)):
            raise PermissionError("Invalid task commit")
        query = """mutation($input: CreateCommitOnBranchInput!) {
          createCommitOnBranch(input: $input) { commit { oid } }
        }"""
        data = {
            "branch": {"repositoryNameWithOwner": self.repo, "branchName": branch},
            "expectedHeadOid": expected_head,
            "message": {"headline": message},
            "fileChanges": {"additions": [
                {"path": p, "contents": base64.b64encode(blob).decode("ascii")}
                for p, blob in sorted(additions.items())
            ]},
        }
        result = self._call("POST", "graphql", {"query": query, "variables": {"input": data}})
        if result.get("errors"):
            raise Blocked("GitHub rejected the commit")
        return result["data"]["createCommitOnBranch"]["commit"]["oid"]

    def attach(self, node):
        # Projects V2 returns the existing item if the content was already added.
        query = """mutation($project: ID!, $content: ID!) {
          addProjectV2ItemById(input: {projectId: $project, contentId: $content}) {
            item { id }
          }
        }"""
        result = self._call(
            "POST",
            "graphql",
            {"query": query, "variables": {"project": self.project, "content": node}},
        )
        return result["data"]["addProjectV2ItemById"]["item"]["id"]


def _safe_path(path):
    return (isinstance(path, str) and bool(re.fullmatch(r"[\w./-]+", path))
            and not set(path.lower().split("/")) & {"", ".", "..", ".git", ".agentc-data"})


def _candidate_tree(project, head, entry, allowed_paths):
    """Reconstruct the reviewed Git tree without using a project index or hooks."""
    patch = Path(entry["patch"]).read_bytes()
    digest = hashlib.sha256(patch).hexdigest()
    if not patch or digest != entry["sha256"] or not re.fullmatch("[a-f0-9]{40}", head):
        raise Blocked("Missing or changed patch")
    if not isinstance(allowed_paths, (list, tuple, set)) or not all(
            _safe_path(p) for p in allowed_paths):
        raise Blocked("Expected explicit file paths")
    with tempfile.TemporaryDirectory() as tmp:
        def git(*args, data=None):
            return subprocess.run(
                ["git", "-c", "core.hooksPath=/dev/null", *args],
                cwd=tmp, input=data, capture_output=True, check=True, timeout=30,
                env={"PATH": "/usr/bin:/bin", "GIT_CONFIG_NOSYSTEM": "1",
                     "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_ALLOW_PROTOCOL": "file",
                     "GIT_NO_REPLACE_OBJECTS": "1"},
            ).stdout

        git("clone", "--bare", "--no-local", "--depth=1", "--single-branch",
            str(Path(project).resolve(strict=True)), ".")
        if git("rev-parse", "HEAD").decode().strip() != head:
            raise Blocked("Local HEAD changed")
        git("read-tree", head)
        git("apply", "--cached", "--whitespace=nowarn", "-", data=patch)
        names = git("diff", "--cached", "--no-renames", "--name-only", "-z", head).decode().split("\0")[:-1]
        if not names or sorted(names) != sorted(entry["files"]) or set(names) - set(allowed_paths):
            raise Blocked("Patch does not match approved files")
        changes = {}
        for name in names:
            mode = git("ls-files", "-s", "--", name).split()
            previous = git("ls-tree", head, "--", name).split()
            if not mode or mode[0] != b"100644" or (previous and previous[0] != mode[0]):
                raise Blocked("Only regular non-executable additions and edits are supported")
            changes[name] = git("cat-file", "blob", mode[1].decode())
        return git("write-tree").decode().strip(), changes


def _one(matches):
    if len(matches) > 1:
        raise Blocked("Ambiguous task binding")
    return next(iter(matches), None)


class Tracker:
    def __init__(self, state_dir, github, *, checks=None, owners=()):
        self.checks = dict(checks or {})
        if any(
            not name or type(app) is not int or app <= 0
            for name, app in self.checks.items()
        ):
            raise ValueError("Specify trusted check names and positive GitHub App IDs")
        self.owners = set(owners)
        self.root = Path(state_dir)
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.api = github

    def _load(self, task):
        if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]{0,48}", task):
            raise ValueError("Invalid task ID")
        path = self.root / (task + ".json")
        initial = {"task": task, "repo": self.api.repo, "project": self.api.project}
        if not path.exists():
            return initial
        record = json.loads(path.read_text())
        if not initial.items() <= record.items():
            raise Blocked("Task belongs to another scope")
        return record

    def _save(self, record):
        with tempfile.NamedTemporaryFile(
            mode="w", dir=self.root, delete=False
        ) as stream:
            json.dump(record, stream)
        Path(stream.name).replace(self.root / (record["task"] + ".json"))
        return record

    def adopt(self, task, number):
        """Import a verified existing AgentC work item without creating one."""
        record = self._load(task)
        if type(number) is not int or number < 1 or record.get("issue", number) != number:
            raise Blocked("Invalid binding")
        issue = self.api.request("GET", f"issues/{number}")
        if ("pull_request" in issue or issue["number"] != number or
                f"<!-- AgentC {task} -->" not in (issue.get("body") or "").splitlines()):
            raise Blocked("Task marker mismatch")
        record["issue"] = number
        self._save(record)
        return self.sync(task, issue["title"])

    def offline(self, task, state):
        record = self._load(task)
        if "updated" not in record or state not in {"open", "closed"}:
            raise ValueError("Expected synced task and open/closed state")
        if state == "closed" and record.get("kind") in {"hotfix", "backmerge"}:
            raise Blocked("Finish the staging verification first")
        record["pending"] = state
        return self._save(record)

    def _issue(self, record):
        issue = self.api.request("GET", f"issues/{record['issue']}")
        body = issue.get("body") or ""
        task = record["task"]
        if ("pull_request" in issue or issue["number"] != record["issue"]
                or not (body.startswith(f"<!-- agentc:{task} -->")
                        or f"<!-- AgentC {task} -->" in body.splitlines())):
            raise Blocked("Issue binding changed")
        return issue

    def sync(self, task, title, *, accept_remote=None):
        record = self._load(task)
        marker = f"<!-- agentc:{task} -->"
        if "issue" in record:
            issue = self._issue(record)
        else:
            issues = self.api.request("GET", "issues?state=all")
            issue = _one(
                [
                    i
                    for i in issues
                    if "pull_request" not in i
                    and ((i.get("body") or "").startswith(marker)
                         or f"<!-- AgentC {task} -->" in (i.get("body") or "").splitlines())
                ]
            )
            if issue is None:
                issue = self.api.request(
                    "POST", "issues", {"title": title, "body": marker}
                )
            record["issue"] = issue["number"]
            self._save(record)
        if "item" not in record:
            record["item"] = self.api.attach(issue["node_id"])
        if "pending" in record:
            pending = record["pending"]
            if pending != issue["state"]:
                if issue["updated_at"] != record["updated"]:
                    conflict = {
                        "remote": issue["state"],
                        "local": pending,
                        "updated": issue["updated_at"],
                    }
                    if accept_remote is None:
                        record["conflict"] = conflict
                        return self._save(record)
                    if (
                        record.get("conflict") != conflict
                        or accept_remote != conflict["updated"]
                    ):
                        raise Blocked("Review the current remote version")
                    record.setdefault("history", []).append(conflict)
                else:
                    issue = self.api.request(
                        "PATCH", f"issues/{record['issue']}", {"state": pending}
                    )
            record.pop("pending")
            record.pop("conflict", None)
        record.update(state=issue["state"], updated=issue["updated_at"])
        return self._save(record)

    def _tip(self, name):
        return self.api.request("GET", "git/ref/heads/" + name)["object"]["sha"]

    def _find_branch(self, branch):
        matches = self.api.request("GET", "git/matching-refs/heads/" + branch)
        return _one([item for item in matches if item["ref"] == "refs/heads/" + branch])

    def _open(self, task):
        record = self._load(task)
        if record.get("state") != "open" or "pending" in record:
            raise Blocked("Sync an open issue first")
        return record

    def start(self, task, kind, *, sensitive=False):
        if kind not in {"feat", "fix", "docs", "test", "refactor", "chore", "hotfix"}:
            raise ValueError("Invalid task branch type")
        record = self._open(task)
        branch = f"{kind}/{task}"
        if "branch" in record and record["branch"] != branch:
            raise Blocked("Already bound to another branch")
        if "sensitive" in record and record["sensitive"] != sensitive:
            raise Blocked("Task sensitivity changed")
        if record.get("started"):
            return record
        base = "main" if kind == "hotfix" else "staging"
        ref = "refs/heads/" + branch
        existing = self._find_branch(branch)
        if existing:
            if record.get("origin") != existing["object"]["sha"]:
                raise Blocked("Branch already exists")
        else:
            record.update(
                branch=branch,
                kind=kind,
                base=base,
                origin=self._tip(base),
                sensitive=sensitive,
            )
            self._save(record)
            self.api.request("POST", "git/refs", {"ref": ref, "sha": record["origin"]})
        record["started"] = True
        return self._save(record)

    def submit(self, task, *, project, state, allowed_paths, scope, evidence, risks, missing):
        """Publish a trusted reviewed runtime receipt, reconciling lost responses."""
        record = self._open(task)
        if (not record.get("started") or record["base"] != "staging"
                or record["origin"] != state["head"] or record.get("merged")):
            raise Blocked("Expected an active task at its reviewed staging origin")
        if not all(x.strip() for x in (scope, evidence, risks, missing)):
            raise ValueError("Complete every PR section")
        row = state["tasks"][task]
        if row["status"] != "passed" or not row["history"]:
            raise Blocked("Independent review required")
        entry = row["history"][-1]
        if entry["status"] != "review":
            raise Blocked("Expected a reviewed subscription proposal")
        try:
            tree, changes = _candidate_tree(project, state["head"], entry, allowed_paths)
        except (OSError, subprocess.SubprocessError, UnicodeError) as exc:
            raise Blocked("Cannot reproduce the approved tree") from exc
        message = f"{record['kind']}: implement {task} #{record['issue']} ({entry['sha256']})"
        intent = dict(tree=tree, digest=entry["sha256"], revision=state["revision"])
        old = record.get("submission")
        if old and old != intent:
            raise Blocked("Submission intent changed")
        branch = record["branch"]
        origin = record["origin"]
        head = self._tip(branch)
        if self._issue(record)["state"] != "open" or self._tip("staging") != origin:
            raise Blocked("Issue or staging changed")
        if not old:
            if head != origin or "pr" in record:
                raise Blocked("Existing work on task branch")
            record["submission"] = intent
            self._save(record)
        if head == origin:
            if "submitted_head" in record:
                raise Blocked("Task branch was reset")
            head = self.api.create_commit(branch, origin, message, changes)
        commit = self._commit(head)
        if (commit["tree"]["sha"] != tree or commit["message"].rstrip() != message
                or [x["sha"] for x in commit["parents"]] != [origin]
                or record.get("submitted_head", head) != head or self._tip(branch) != head):
            raise Blocked("Remote commit does not match reviewed submission")
        record["submitted_head"] = head
        self._save(record)
        return self.pull(task, record["kind"], scope=scope, evidence=evidence,
                         risks=risks, missing=missing)

    def submitted_head(self, task, digest):
        """Recover the reviewed branch binding without publishing anything."""
        record = self._load(task)
        if (record.get("submission", {}).get("digest") != digest
                or not record.get("submitted_head")):
            raise Blocked("No matching submission")
        return record["submitted_head"]

    def _check_commits(self, record):
        head = self._tip(record["branch"])
        if "submission" in record and record.get("submitted_head") != head:
            raise Blocked("Submitted branch changed")
        diff = self.api.request("GET", f"compare/{record['origin']}...{head}")
        if (
            diff["behind_by"]
            or not diff["commits"]
            or len(diff["commits"]) != diff["ahead_by"]
        ):
            raise Blocked("Incomplete or divergent task history")
        for commit in diff["commits"]:
            message = commit["commit"]["message"]
            if not re.match(
                r"^(feat|fix|docs|test|refactor|chore|perf|ci|build|style|revert)(\([^)]+\))?!?: \S",
                message,
            ) or not re.search(rf"#{record['issue']}\b", message):
                raise Blocked("Use a conventional commit referencing the issue")
        return head

    def pull(self, task, kind, *, scope, evidence, risks, missing):
        record = self._open(task)
        if kind == "release" and "branch" not in record:
            record.update(branch="staging", base="main", kind=kind)
        if (
            kind == "backmerge"
            and record.get("kind") == "hotfix"
            and "merged" in record
        ):
            record["production"] = {
                key: record.pop(key) for key in ("branch", "pr", "merged", "attempt")
            }
            record.update(branch="main", base="staging", kind=kind)
        if kind == "backmerge" and record.get("production", {}).get(
            "merged"
        ) != self._tip("main"):
            raise Blocked("Review production changes before back-merge")
        if record.get("kind") != kind:
            raise Blocked("Start this task first")
        if not all(x.strip() for x in (scope, evidence, risks, missing)):
            raise ValueError("Complete every PR section")
        branch, base = record["branch"], record["base"]
        marker = f"<!-- agentc:{task}:{kind} -->"
        prs = self.api.request("GET", "pulls?state=all")
        pr = _one([p for p in prs if (p.get("body") or "").startswith(marker)])
        if pr is None:
            if "pr" in record:
                raise Blocked("Linked PR marker lost")
            if kind not in {"release", "backmerge"}:
                self._check_commits(record)
            body = (
                f"{marker}\nRefs #{record['issue']}\n\nScope: {scope}\n\n"
                f"Evidence: {evidence}\n\nRisks: {risks}\n\nMissing checks: {missing}"
            )
            pr = self.api.request(
                "POST",
                "pulls",
                {
                    "title": f"{task} {scope.splitlines()[0]}",
                    "head": branch,
                    "base": base,
                    "body": body,
                },
            )
        self._binding(record, pr)
        record["pr"] = pr["number"]
        return self._save(record)

    def _binding(self, record, pr):
        body = pr.get("body") or ""
        if (f"Refs #{record['issue']}" not in body.splitlines()
                or not body.startswith(f"<!-- agentc:{record['task']}:{record['kind']} -->")
                or "submission" in record and (
                    not record.get("submitted_head") or record["submitted_head"] != pr["head"]["sha"]
                )):
            raise Blocked("Pull request no longer matches the task")
        if (pr["head"]["ref"], pr["base"]["ref"], pr["head"]["repo"]["full_name"]) != (
            record["branch"],
            record["base"],
            self.api.repo,
        ) or record.get("pr", pr["number"]) != pr["number"]:
            raise Blocked("PR binding changed")

    def protect(self):
        if not self.checks:
            raise Blocked("Specify trusted checks")
        required = [{"context": k, "app_id": v} for k, v in self.checks.items()]
        for branch in ("main", "staging"):
            self.api.request(
                "PUT",
                f"branches/{branch}/protection",
                {
                    "required_status_checks": {"strict": True, "checks": required},
                    "enforce_admins": True,
                    "restrictions": None,
                    "allow_force_pushes": False,
                    "allow_deletions": False,
                    "required_pull_request_reviews": {
                        "dismiss_stale_reviews": True,
                        "required_approving_review_count": int(branch == "main"),
                    },
                },
            )
        self._protected()

    def _protected(self):
        for branch in ("main", "staging"):
            rules = self.api.request("GET", f"branches/{branch}/protection")
            required = rules.get("required_status_checks") or {}
            reviews = rules.get("required_pull_request_reviews") or {}
            trusted = {x["context"]: x["app_id"] for x in required.get("checks", [])}
            if not (
                self.checks
                and self.checks.items() <= trusted.items()
                and required.get("strict")
                and reviews.get("dismiss_stale_reviews")
                and not any(
                    (reviews.get("bypass_pull_request_allowances") or {}).values()
                )
                and rules.get("allow_force_pushes", {}).get("enabled") is False
                and rules.get("allow_deletions", {}).get("enabled") is False
                and reviews.get("required_approving_review_count", 0)
                >= int(branch == "main")
                and rules.get("enforce_admins", {}).get("enabled")
            ):
                raise Blocked("Branch protection missing or insufficient")

    def _commit(self, sha):
        return self.api.request("GET", "git/commits/" + sha)

    def candidate(self, task):
        record = self._open(task)
        pr = self.api.request("GET", f"pulls/{record['pr']}")
        self._binding(record, pr)
        if (
            pr["state"] != "open"
            or pr["draft"]
            or not pr["mergeable"]
            or not pr["merge_commit_sha"]
        ):
            raise Blocked("No mergeable candidate")
        head, base = self._tip(record["branch"]), self._tip(record["base"])
        if record["kind"] == "backmerge" and record["production"]["merged"] != head:
            raise Blocked("Production changed during back-merge")
        sha = pr["merge_commit_sha"]
        if (pr["head"]["sha"], pr["base"]["sha"]) != (head, base) or [
            p["sha"] for p in self._commit(sha)["parents"]
        ] != [base, head]:
            raise Blocked("Stale merge candidate")
        return {"head": head, "base": base, "candidate": sha}

    def release_candidate(self, task):
        record = self._open(task)
        if (record.get("kind"), record.get("branch"), record.get("base")) != (
                "release", "staging", "main"):
            raise Blocked("Expected an open staging-to-main release")
        return self.candidate(task)

    def publish(self, task, report, policy, acceptance):
        """Trusted operator only. Publish a verified evaluator receipt."""
        version = self.candidate(task)
        revision = dict(version, policy=policy, acceptance=acceptance)
        if (not policy or not acceptance or report.get("mode") != "verified"
                or report.get("revision") != revision or set(self.checks) != GATES
                or set(report.get("gates", {})) != GATES
                or not set(report["gates"].values()) <= {"passed", "failed"}):
            raise Blocked("Expected five current evaluator results")
        sha = version["candidate"]
        identity = hashlib.sha256(json.dumps(revision, sort_keys=True).encode()).hexdigest()
        existing = self.api.request("GET", f"commits/{sha}/check-runs")["check_runs"]
        for name, status in sorted(report["gates"].items()):
            conclusion = "success" if status == "passed" else "failure"
            match = _one([r for r in existing if r["name"] == name
                          and (r.get("app") or {}).get("id") == self.checks[name]
                          and r.get("external_id") == identity])
            if match:
                if match["conclusion"] != conclusion:
                    raise Blocked("Inconsistent gate replay")
                continue
            if self.candidate(task) != version:
                raise Blocked("Candidate changed")
            run = self.api.request("POST", "check-runs", {
                "head_sha": sha, "name": name, "external_id": identity,
                "status": "completed", "conclusion": conclusion,
            })
            if (run.get("app") or {}).get("id") != self.checks[name]:
                raise Blocked("Untrusted publisher")
        return dict(version, external_id=identity)

    def _passed(self, sha, identity=None):
        runs = self.api.request("GET", f"commits/{sha}/check-runs")["check_runs"]
        for name, app in self.checks.items():
            run = _one(
                [
                    r
                    for r in runs
                    if r["name"] == name and (r.get("app") or {}).get("id") == app
                ]
            )
            if (
                not run
                or (identity is not None and run.get("external_id") != identity)
                or run["status"] != "completed"
                or run["conclusion"] != "success"
            ):
                raise Blocked(f"Missing trusted success for {name}")

    def _approved(self, record, head):
        latest = {}
        for review in self.api.request("GET", f"pulls/{record['pr']}/reviews"):
            if review["state"] != "COMMENTED" and review["user"]["type"] == "User":
                latest[review["user"]["login"]] = review
        if not any(
            login in self.owners and r["state"] == "APPROVED" and r["commit_id"] == head
            for login, r in latest.items()
        ):
            raise Blocked("Current owner approval required")

    def merge(self, task, version, *, policy=None, acceptance=None):
        record = self._open(task)
        path = f"pulls/{record['pr']}"
        pr = self.api.request("GET", path)
        self._binding(record, pr)
        if record.get("merged"):
            if (record.get("attempt") != version or not pr.get("merged")
                    or pr.get("merge_commit_sha") != record["merged"]):
                raise Blocked("Merge receipt mismatch")
            return record
        regular = (
            record["branch"] not in {"main", "staging"} and record["base"] == "staging"
        )
        if not pr["merged"]:
            if self._issue(record)["state"] != "open":
                raise Blocked("Issue closed")
            self._protected()
            if version != self.candidate(task):
                raise Blocked("Review the new candidate")
            identity = None
            if set(self.checks) == GATES:
                if not policy or not acceptance:
                    raise Blocked("Current policy and acceptance required")
                revision = dict(version, policy=policy, acceptance=acceptance)
                identity = hashlib.sha256(json.dumps(revision, sort_keys=True).encode()).hexdigest()
            self._passed(version["candidate"], identity)
            if record["base"] == "main" or record.get("sensitive"):
                self._approved(record, version["head"])
            if (
                record["branch"] not in {"main", "staging"}
                and self._check_commits(record) != version["head"]
            ):
                raise Blocked("Task changed")
            record["attempt"] = version
            self._save(record)
            if version != self.candidate(task):
                raise Blocked("Candidate changed during review")
            result = self.api.request(
                "PUT",
                path + "/merge",
                {
                    "sha": version["head"],
                    "merge_method": "squash" if regular else "merge",
                },
            )
            if not result["merged"]:
                raise Blocked("GitHub refused merge")
            pr = self.api.request("GET", path)
        if (
            not pr["merged"]
            or record.get("attempt") != version
            or pr["head"]["sha"] != version["head"]
        ):
            raise Blocked("Unverified merge")
        sha = pr["merge_commit_sha"]
        merged = self._commit(sha)
        expected = [version["base"]] if regular else [version["base"], version["head"]]
        if (
            self._tip(record["base"]) != sha
            or merged["tree"] != self._commit(version["candidate"])["tree"]
            or [x["sha"] for x in merged["parents"]] != expected
        ):
            raise Blocked("Merged tree or ancestry changed")
        branch = record["branch"]
        if branch not in {"main", "staging"}:
            current = self._find_branch(branch)
            if current and current["object"]["sha"] == version["head"]:
                self.api.request("DELETE", "git/refs/heads/" + branch)
        record["merged"] = sha
        return self._save(record)

    def finish(self, task):
        record = self._load(task)
        if "merged" not in record or record["kind"] == "hotfix":
            raise Blocked("Merge into staging first")
        if record["kind"] == "backmerge":
            self._protected()
            self._passed(record["merged"])
            if self._tip("staging") != record["merged"]:
                raise Blocked("Review staging changes")
        issue = self._issue(record)
        if issue["state"] != "closed":
            issue = self.api.request(
                "PATCH", f"issues/{record['issue']}", {"state": "closed"}
            )
        record.update(state=issue["state"], updated=issue["updated_at"])
        return self._save(record)
