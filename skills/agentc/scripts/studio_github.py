"""Operator-only Studio actions. No credentials, Git hooks or commands from workflows."""

import hashlib
import json
import os
import re
import subprocess
import tempfile
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import quote

import studio_permissions


class UnconfirmedWrite(ValueError):
    """The API may have accepted the request. Reconcile before any retry."""


@contextmanager
def _writing():
    try:
        yield
    except (ValueError, KeyError, TypeError, OSError) as exc:
        raise UnconfirmedWrite(f"Inspect remote state before retry. {exc}") from exc


def require(condition, message):
    if not condition:
        raise ValueError(message)


def _repo(value):
    require(
        isinstance(value, str)
        and re.fullmatch(
            r"[A-Za-z0-9][A-Za-z0-9-]{0,38}/[A-Za-z0-9_][A-Za-z0-9_.-]{0,99}", value
        ),
        "Expected GitHub owner/repository",
    )
    return value


class GitHub:
    """Transport for trusted coordinators. Authorize before calling."""

    def __init__(self, repo):
        self.repo = _repo(repo)

    def _call(self, endpoint, method, payload):
        command = [
            "gh",
            "api",
            "--hostname",
            "github.com",
            "--method",
            method,
            endpoint,
        ]
        if payload is not None:
            command += ["--input", "-"]
        try:
            result = subprocess.run(
                command,
                check=False,
                cwd="/",
                timeout=40,
                capture_output=True,
                text=True,
                env={**os.environ, "GH_PROMPT_DISABLED": "1", "GH_DEBUG": ""},
                input=json.dumps(payload) if payload is not None else "",
            )
            require(
                result.returncode == 0,
                "GitHub request failed. Check authentication and access.",
            )
            return json.loads(result.stdout) if result.stdout.strip() else {}
        except (OSError, subprocess.TimeoutExpired, json.JSONDecodeError) as exc:
            raise ValueError(
                "GitHub response unavailable. Reconcile remote state before retry."
            ) from exc

    def api(self, path, method="GET", payload=None):
        require(
            method in ("GET", "PATCH", "PUT", "POST")
            and not path.startswith("/")
            and ".." not in path
            and not re.search(r"[{}#\\\s]|%2e", path, re.IGNORECASE),
            "Invalid GitHub endpoint",
        )
        return self._call(
            "repos/" + self.repo + ("/" + path if path else ""), method, payload
        )

    def fetch(self, folder, sha):
        """Fetch the single approved SHA to a disposable, hook-free bare repository."""
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        env.update(
            GIT_ALLOW_PROTOCOL="https",
            GIT_CONFIG_NOSYSTEM="1",
            GIT_CONFIG_GLOBAL=os.devnull,
            GIT_TERMINAL_PROMPT="0",
            GH_PROMPT_DISABLED="1",
        )
        for args in (
            ["init", "--bare", "--template="],
            [
                "-c",
                "credential.helper=!gh auth git-credential",
                "fetch",
                "--no-tags",
                "--depth=1",
                "https://github.com/" + self.repo + ".git",
                _sha(sha),
            ],
        ):
            subprocess.run(
                ["git", "-c", "core.hooksPath=/dev/null", *args],
                check=True,
                cwd=folder,
                env=env,
                capture_output=True,
                timeout=90,
            )

    def push(self, root, branch, sha):
        """Publish one reviewed commit to a new ref. Ignore project hooks and remotes."""
        ref = "refs/heads/" + _branch(branch)
        objects = Path(root).resolve() / ".git/objects"
        require(
            objects.is_dir() and objects.resolve() == objects,
            "Expected local Git checkout",
        )
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        env.update(
            GIT_CONFIG_NOSYSTEM="1",
            GIT_CONFIG_GLOBAL=os.devnull,
            GIT_TERMINAL_PROMPT="0",
            GH_PROMPT_DISABLED="1",
        )
        with tempfile.TemporaryDirectory() as cwd:

            def git(*args):
                try:
                    return subprocess.run(
                        ["git", *args],
                        check=True,
                        cwd=cwd,
                        env=env,
                        capture_output=True,
                        text=True,
                        timeout=90,
                    ).stdout.strip()
                except (OSError, subprocess.SubprocessError) as exc:
                    raise ValueError(
                        "Git failed. Check the local SHA and remote ref before retry."
                    ) from exc

            git("init", "--bare", "--template=")
            env["GIT_OBJECT_DIRECTORY"] = str(objects)
            require(git("cat-file", "-t", _sha(sha)) == "commit", "Commit required")
            # Empty expected object ID is a compare-and-create, never an update.
            git(
                "-c",
                "credential.helper=!gh auth git-credential",
                "push",
                "--no-verify",
                "--force-with-lease=" + ref + ":",
                "https://github.com/" + self.repo + ".git",
                sha + ":" + ref,
            )

    def graphql(self, query, variables):
        result = self._call("graphql", "POST", {"query": query, "variables": variables})
        require(
            not result.get("errors") and result.get("data"),
            "GitHub GraphQL request failed",
        )
        return result["data"]


def _branch(name):
    require(
        isinstance(name, str)
        and re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_./-]{0,149}", name)
        and ".." not in name
        and all(
            p and not p.startswith(".") and not p.endswith((".", ".lock"))
            for p in name.split("/")
        ),
        "Invalid branch name",
    )
    return name


def _check_pins(pins, rows):
    from studio_quality import validate

    validate(rows)
    required = {
        (row["stage"], row["id"])
        for row in rows
        if row["required"] and row["runner"] == "github"
    }
    missing = {name for _, name in required} - pins.keys()
    require(not missing, "Trusted App ID required for: " + ", ".join(sorted(missing)))
    # Unclassified GitHub pins always guard both revisions.
    common = pins.keys() - {name for _, name in required}

    def selected(stage):
        return {k: v for k, v in pins.items() if k in common or (stage, k) in required}

    before, after = selected("pre"), selected("post")
    require(
        before and after, "Configure at least one trusted check before and after merge"
    )
    return before, after


def _prepare(settings, data, rows):
    require(settings.get("enabled") is True, "GitHub is disabled for this project")
    op = data["operation"]
    require(
        op in ("discover", "inspect", "push", "pr", "merge", "verify"),
        "Unknown GitHub action",
    )
    primary = _branch(settings.get("primary") or "main")
    staging = _branch(settings.get("staging") or "staging")
    plan = {
        "operation": op,
        "repo": _repo(settings["repo"]),
        "primary": primary,
        "staging": staging,
    }
    if op == "discover":
        return plan
    if op == "inspect":
        require(
            type(data["number"]) is int and data["number"] > 0, "Expected PR number"
        )
        return dict(plan, number=data["number"])
    strategy = settings.get("strategy", "direct")
    require(
        strategy in ("direct", "staging") and primary != staging,
        "Invalid branching strategy",
    )
    release = data.get("release") is True
    branch = _branch(data["branch"])
    if release:
        require(
            op != "push" and strategy == "staging" and branch == staging,
            "Invalid release",
        )
    else:
        require(branch not in {primary, staging}, "Use a dedicated task branch")
    plan.update(
        base=primary if release or strategy == "direct" else staging,
        branch=branch,
        head=_sha(data["head"]),
    )
    if op == "pr":
        require(
            isinstance(data["title"], str)
            and data["title"].strip()
            and isinstance(data.get("body", ""), str),
            "PR title and description required",
        )
        plan.update(title=data["title"], body=data.get("body", ""))
    if op in ("merge", "verify"):
        checks, owners = settings.get("checks"), settings.get("owners")
        require(
            isinstance(checks, dict)
            and checks
            and all(k and type(v) is int and v > 0 for k, v in checks.items()),
            "Specify required checks and trusted GitHub App IDs",
        )
        require(
            isinstance(owners, list)
            and owners
            and all(isinstance(o, str) and o for o in owners),
            "Configure trusted reviewers",
        )
        require(
            type(data["number"]) is int and data["number"] > 0, "Expected PR number"
        )
        method = "merge" if release else settings.get("method", "squash")
        if strategy == "staging" and not release:
            require(method == "squash", "Use squash for ordinary staging tasks")
        require(method in ("merge", "squash"), "Invalid merge method")
        before, after = _check_pins(checks, rows)
        plan.update(
            number=data["number"],
            local=[r for r in rows if r["runner"] == "local" and r["required"]],
            method=method,
            checks=before,
            post_checks=after,
            owners=owners,
            candidate=_sha(data.get("candidate")),
            base_sha=_sha(data.get("base_sha")),
        )
    return plan


def _sha(value):
    require(
        isinstance(value, str) and re.fullmatch(r"[0-9a-f]{40}", value),
        "Full commit SHA required",
    )
    return value


def _digest(plan):
    return hashlib.sha256(json.dumps(plan, sort_keys=True).encode()).hexdigest()


def request(root, home, action, data, *, github=None):
    plan = _prepare(
        data["settings"], data, data["saved"].get("studio", {}).get("checks", [])
    )
    digest = _digest(plan)
    if action == "github.prepare":
        return {"plan": plan, "digest": digest}
    require(
        action == "github.execute" and digest == data.get("digest"),
        "Review this action again",
    )
    studio = data["saved"].get("studio", {})
    require(
        studio.get("github") == data["settings"],
        "Save and review GitHub settings first",
    )
    return _run(
        root, home, plan, {"run": digest, "project": studio.get("permissions")}, github
    )


def _run(root, home, plan, context, github):
    op = "github." + plan["operation"]
    scopes = {
        name: context.get(name) for name in ("project", "agent", "stage", "element")
    }
    element = dict(scopes["element"] or {})
    if element.get(op) != "deny":
        element[op] = "each"
    scopes["element"] = element
    effects = [
        {"operation": "check", "target": row["id"]} for row in plan.get("local", [])
    ]
    if effects:
        effects.append({"operation": "github.fetch", "target": plan["repo"]})
    permission = studio_permissions.authorize(
        root,
        home,
        operation=op,
        target=json.dumps(plan, ensure_ascii=False, sort_keys=True),
        revision=_digest([plan, context.get("revision")]),
        run=context["run"],
        effects=effects,
        **scopes,
    )
    if not permission["allowed"]:
        return {"permission": permission}
    api = github or GitHub(plan["repo"])
    require(api.repo == plan["repo"], "Unexpected GitHub repository")
    repo = api.api("")
    require(repo["full_name"].lower() == api.repo.lower(), "Repository moved")
    if plan["operation"] == "discover":
        return {"result": _discover(api, repo, plan)}
    if plan["operation"] == "inspect":
        pr = api.api(f"pulls/{plan['number']}")
        require(
            pr["state"] == "open" and pr["mergeable"] and not pr["draft"],
            "PR is not ready. Check for conflicts or pending candidate generation.",
        )
        return {
            "result": {
                "number": plan["number"],
                "branch": pr["head"]["ref"],
                "head": pr["head"]["sha"],
                "base": pr["base"]["ref"],
                "base_sha": pr["base"]["sha"],
                "candidate": pr["merge_commit_sha"],
            }
        }
    head, branch = plan["head"], plan["branch"]
    require(branch != repo["default_branch"], "Refusing to publish the default branch")
    if plan["operation"] == "push":
        with _writing():
            api.push(root, branch, head)
            require(_tip(api, branch) == head, "Check remote ref before retry")
        return {"result": {"sha": head, "branch": branch}}
    if plan["operation"] == "pr":
        require(_tip(api, branch) == head, "Review the changed branch")
        with _writing():
            pr = api.api(
                "pulls",
                "POST",
                {
                    "head": branch,
                    "base": plan["base"],
                    "title": plan["title"],
                    "body": plan["body"],
                },
            )
            require(
                pr["head"]["sha"] == head,
                "PR changed during creation. Inspect the remote PR.",
            )
        return {"result": {"number": pr["number"], "sha": head}}
    return {"result": _merge(api, repo, plan, root, home)}


def _tip(api, name):
    return api.api("branches/" + quote(name, safe=""))["commit"]["sha"]


def _discover(api, repo, plan):
    default = repo["default_branch"]
    rows = api.api("branches?per_page=100")
    names = {row["name"] for row in rows}
    staging = next(
        (
            n
            for n in [plan["staging"], "staging", "develop", "dev"]
            if n in names and n != default
        ),
        None,
    )
    branches = []
    for row in rows:
        name = row["name"]
        info = {"name": name, "protected": row["protected"]}
        if name in {default, plan["primary"], staging}:
            ref = quote(name, safe="")
            try:
                info["rules"] = [r["type"] for r in api.api("rules/branches/" + ref)]
                if row["protected"]:
                    rules = api.api(f"branches/{ref}/protection")
                    info["checks"] = {
                        r["context"]: r.get("app_id")
                        for r in (rules.get("required_status_checks") or {}).get(
                            "checks", []
                        )
                    }
                    info["reviews"] = (
                        rules.get("required_pull_request_reviews") or {}
                    ).get("required_approving_review_count", 0)
            except ValueError:
                info["protection_unavailable"] = True
        branches.append(info)
    methods = [
        m
        for m, field in [
            ("merge", "allow_merge_commit"),
            ("squash", "allow_squash_merge"),
        ]
        if repo.get(field)
    ]
    proposal = {
        "primary": default,
        "strategy": "staging" if staging else "direct",
        "staging": staging or plan["staging"],
        "method": "squash" if staging or "squash" in methods else "merge",
    }
    return {
        "branches": branches,
        "truncated": len(rows) == 100,
        "methods": methods,
        "proposal": proposal,
    }


def _checks(api, sha, pins):
    runs = api.api(f"commits/{sha}/check-runs?per_page=100")
    require(runs.get("total_count", 0) <= 100, "Too many check results to verify")
    result = {}
    for name, app in pins.items():
        matches = [
            r
            for r in runs["check_runs"]
            if r["name"] == name and (r.get("app") or {}).get("id") == app
        ]
        if len(matches) != 1 or matches[0]["status"] != "completed":
            result[name] = "pending"
        else:
            result[name] = (
                "passed" if matches[0]["conclusion"] == "success" else "failed"
            )
    return result


def _protect(api, plan):
    branches = {plan["base"], plan["primary"]}
    if plan["branch"] == plan["staging"]:
        branches.add(plan["staging"])
    for name in branches:
        rules = api.api("branches/" + quote(name, safe="") + "/protection")
        checks = rules.get("required_status_checks") or {}
        trusted = {r["context"]: r.get("app_id") for r in checks.get("checks", [])}
        reviews = rules.get("required_pull_request_reviews") or {}
        require(
            checks.get("strict")
            and plan["checks"].items() <= trusted.items()
            and reviews.get("dismiss_stale_reviews")
            and reviews.get("required_approving_review_count", 0) >= 1
            and not any((reviews.get("bypass_pull_request_allowances") or {}).values())
            and rules.get("allow_force_pushes", {}).get("enabled") is False
            and rules.get("allow_deletions", {}).get("enabled") is False
            and rules.get("enforce_admins", {}).get("enabled"),
            "Insufficient protection: " + name,
        )


def _review(api, plan, pr, path):
    reviews = api.api(path + "/reviews?per_page=100")
    require(len(reviews) < 100, "Too many reviews to verify")
    latest = {
        r["user"]["login"]: r
        for r in reviews
        if r["user"]["type"] == "User" and r["state"] != "COMMENTED"
    }
    require(
        any(
            login in plan["owners"]
            and login != pr["user"]["login"]
            and review["state"] == "APPROVED"
            and review["commit_id"] == plan["head"]
            for login, review in latest.items()
        ),
        "Current independent owner approval required",
    )


def _local_results(api, root, home, plan, stage, sha):
    import studio_quality

    rows = [r for r in plan["local"] if r["stage"] == stage]
    if not rows:
        return {}
    context = {
        "sha": sha,
        "checks": rows,
        "factory": Path(root).resolve() == Path(__file__).resolve().parents[3],
    }
    result = studio_quality.execute(root, home, {"phase": stage}, context)
    if result["status"] == "unavailable" and hasattr(api, "fetch"):
        try:
            with tempfile.TemporaryDirectory() as tmp:
                api.fetch(tmp, sha)
                result = studio_quality.execute(
                    Path(tmp), home, {"phase": stage}, context
                )
        except (OSError, subprocess.SubprocessError):
            pass  # Missing proof remains unavailable, including after a successful merge.
    return {row["id"]: row["status"] for row in result["results"]}


def _merge(api, repo, plan, root, home):
    path = f"pulls/{plan['number']}"
    pr = api.api(path)
    head, base, candidate = plan["head"], plan["base_sha"], plan["candidate"]
    require(
        pr["head"]["repo"]["full_name"].lower() == api.repo.lower()
        and pr["head"]["ref"] == plan["branch"]
        and pr["head"]["sha"] == head
        and pr["base"]["ref"] == plan["base"],
        "PR binding changed",
    )
    commit = api.api("git/commits/" + candidate)
    require(
        [p["sha"] for p in commit["parents"]] == [base, head], "Stale candidate parents"
    )
    if plan["operation"] == "merge":
        require(
            not re.search(r"<!--\s*agentc:", pr.get("body") or "", re.IGNORECASE),
            "Use the tracker to merge its bound PRs",
        )
        require(
            repo.get(
                "allow_merge_commit"
                if plan["method"] == "merge"
                else "allow_squash_merge"
            ),
            "Merge method disabled",
        )
        require(
            pr["state"] == "open"
            and not pr["draft"]
            and pr["mergeable"]
            and pr["merge_commit_sha"] == candidate
            and pr["base"]["sha"] == base,
            "Review a fresh, mergeable candidate",
        )
        _protect(api, plan)
        _review(api, plan, pr, path)
        local = _local_results(api, root, home, plan, "pre", candidate)
        require(
            all(v == "passed" for v in local.values()),
            "Local candidate checks: " + json.dumps(local),
        )
        results = _checks(api, candidate, plan["checks"])
        require(
            set(results.values()) == {"passed"},
            "Candidate checks: " + json.dumps(results),
        )
        require(
            _tip(api, plan["branch"]) == head
            and _tip(api, plan["base"]) == base
            and api.api(path) == pr,
            "Candidate changed during review",
        )
        with _writing():
            merged = api.api(
                path + "/merge", "PUT", {"sha": head, "merge_method": plan["method"]}
            )
            require(
                merged.get("merged") is True, "Merge unconfirmed. Verify before retry."
            )
            pr = api.api(path)
            require(
                merged.get("sha") == pr["merge_commit_sha"], "Merge receipt mismatch"
            )
    require(
        pr["merged"]
        and pr["head"]["sha"] == head
        and pr["base"]["ref"] == plan["base"],
        "Unverified merge. Inspect the remote PR.",
    )
    sha = _sha(pr["merge_commit_sha"])
    actual = api.api("git/commits/" + sha)
    parents = [base, head] if plan["method"] == "merge" else [base]
    require(
        actual["tree"] == commit["tree"]
        and [p["sha"] for p in actual["parents"]] == parents
        and _tip(api, plan["base"]) == sha,
        "Merged tree, ancestry or tip changed: " + sha,
    )
    checks = _checks(api, sha, plan["post_checks"])
    local = _local_results(api, root, home, plan, "post", sha)
    outcomes = set(checks.values()) | set(local.values())
    passed = outcomes == {"passed"}
    report = {
        "sha": sha,
        "github_checks": checks,
        "local_checks": local,
        "status": "passed" if passed else "open",
        "number": plan["number"],
        "branch": plan["base"],
    }
    if "failed" in outcomes:
        report["proposals"] = {
            "fix": f"Review a follow-up PR against {sha}",
            "revert": f"Review a PR reverting {sha}",
        }
    return report


def execute(root, home, node, context):
    """Workflow boundary. Never auto-retry an ambiguous external write."""
    try:
        plan = _prepare(
            context["studio"].get("github", {}),
            node["github"],
            context["studio"].get("checks", []),
        )
    except (KeyError, TypeError, ValueError) as exc:
        return {"status": "failure", "output": str(exc), "used": 0}
    try:
        response = _run(root, home, plan, context, None)
    except (ValueError, KeyError, TypeError) as exc:
        status = "unknown" if isinstance(exc, UnconfirmedWrite) else "failure"
        return {"status": status, "output": str(exc), "used": 0}
    if "permission" in response:
        permission = response["permission"]
        status = "pending" if permission["reason"] == "pending" else "failure"
        return {
            "status": status,
            "output": permission,
            "permission": permission,
            "used": 0,
        }
    report = response["result"]
    status = "success"
    if report.get("status") == "open":
        status = "failure" if report.get("proposals") else "unknown"
    return {"status": status, "output": report, "used": 0}
