"""Owner handoff of one independently reviewed Studio proposal to local Git."""

import json
import re
import subprocess
import tempfile
from pathlib import Path
from types import SimpleNamespace

import agentc
import host_cli
import runtime
import studio_permissions
import studio_run
import tracker
from customize import check
from design_gate import fingerprint
from policy import Policy


def _review(root, store, vault, run, key):
    (node,) = [n for n in run["graph"]["nodes"] if n["id"] == key]
    row = run["states"][key]
    check(
        run["status"] == row["status"] == "success" and node["kind"] == "agent",
        "Complete the guarded workflow first",
    )
    node = studio_run._route(node, row["attempt"])
    out = row["output"]
    check(
        out["reason"] == "passed"
        and out["task"] == key
        and re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]{0,63}", key),
        "Reviewed agent required",
    )
    objective = "\n".join([node["prompt"], *row["instructions"]])
    binding = fingerprint([run["id"], out["contextRevision"], row["attempt"], node, objective])
    check(
        out["plan"] == "studio-" + binding[:32] and run["graph"]["head"] == out["head"],
        "Proposal belongs to another run",
    )
    manifest = vault / f"studio-{key}.json"
    plan = host_cli._private_json(manifest)
    (task,) = plan["tasks"]
    check(
        plan["id"] == out["plan"]
        and task["id"] == key
        and task["allowed_paths"] == node["paths"] == out["paths"],
        "Guarded scope changed",
    )
    args = SimpleNamespace(
        project=root, store=store, manifest=manifest, actor="studio", action="status"
    )
    broker = host_cli._approved(args)
    check(
        broker and broker.plan == plan and broker.revision == out["revision"],
        "Expected current guarded approval",
    )
    proposal = studio_run.proposal(vault, plan["id"], key, out["revision"], out["sha256"])
    check(
        not proposal["truncated"]
        and all(out.get(k) == v for k, v in proposal.items())
        and runtime.digest(out["patch"].encode()) == out["sha256"]
        and "GIT binary patch" not in out["patch"],
        "Complete text preview required",
    )
    folder = vault / ("runtime-" + plan["id"])
    state = json.loads((folder / "state.json").read_text())
    receipt = state["tasks"][key]
    (entry,) = receipt["history"]
    check(
        state["accounting"] == "broker"
        and receipt["status"] == "passed"
        and entry["status"] == "review"
        and entry["patch"] == str(folder / (key + "-1.patch"))
        and entry["sha256"] == out["sha256"],
        "Expected a passed broker receipt",
    )
    for name in entry["files"]:
        path = root / name
        check(name in task["allowed_paths"] and path.resolve() == path, "Linked or unapproved path")
    policy = broker.approved_review(key, 1, entry["reservation"], out["sha256"])
    return node, proposal, entry["files"], policy


def _git(tmp, objects):
    env = {
        "PATH": "/usr/bin:/bin",
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CONFIG_GLOBAL": "/dev/null",
        "GIT_ALLOW_PROTOCOL": "",
        "GIT_NO_REPLACE_OBJECTS": "1",
        "GIT_LITERAL_PATHSPECS": "1",
    }

    def git(*args, data=None, write=False):
        destination = dict(env, GIT_OBJECT_DIRECTORY=str(objects)) if write else env
        return subprocess.run(
            ["git", "-c", "core.hooksPath=/dev/null", *args],
            cwd=tmp,
            env=destination,
            input=data,
            capture_output=True,
            timeout=30,
            check=True,
        ).stdout

    git("init", "--bare", "--template=")
    check(":" not in str(objects), "Invalid Git object path")
    env["GIT_ALTERNATE_OBJECT_DIRECTORIES"] = str(objects)
    return git


def _tree(git, head, patch, files, allowed):
    check(re.fullmatch("[0-9a-f]{40}", head), "Expected a Git commit")
    git("read-tree", head)
    git("apply", "--cached", "--whitespace=nowarn", "-", data=patch.encode())
    names = (
        git("diff", "--cached", "--no-renames", "--name-only", "-z", head).decode().split("\0")[:-1]
    )
    check(names and names == files and set(names) <= set(allowed), "Changed file scope")
    for name in names:
        check(tracker._safe_path(name), "Unsafe Git path")
        mode = git("ls-files", "-s", "--", name).split()
        previous = git("ls-tree", head, "--", name).split()
        check(
            mode and mode[0] == b"100644" and (not previous or previous[0] == mode[0]),
            "Only regular, non-executable additions and edits are supported",
        )
    return git("write-tree").decode().strip()


def _commit(git, tmp, objects, head, tree, key):
    sha = (
        git(
            "-c",
            "user.name=AgentC Studio",
            "-c",
            "user.email=studio@agentc.invalid",
            "commit-tree",
            tree,
            "-p",
            head,
            "-m",
            f"Implement reviewed task {key}",
        )
        .decode()
        .strip()
    )
    # Import only the loose objects created in our isolated repository, commit last.
    names = [p.parent.name + p.name for p in (Path(tmp) / "objects").glob("??/*")]
    for oid in sorted(names, key=lambda name: name == sha):
        target = objects / oid[:2] / oid[2:]
        check(target.resolve() == target, "Linked Git object")
        kind = git("cat-file", "-t", oid).decode().strip()
        raw = git("cat-file", kind, oid)
        written = git("hash-object", "-w", "-t", kind, "--stdin", data=raw, write=True)
        check(written.decode().strip() == oid, "Git object mismatch")
    return {"sha": sha, "tree": tree, "head": head}


def _consent(root, home, run, node, revision, tree, saved):
    scopes = [
        run["_studio"].get("permissions"),
        node.get("agentPermissions"),
        node.get("permissions"),
        node.get("elementPermissions"),
        saved.get("studio", {}).get("permissions"),
    ]
    # A global or local automatic rule can never skip this one-time grant.
    rules = {"handoff.commit": "each"}
    for scope in scopes:
        for name, mode in (scope or {}).items():
            if mode == "deny":
                rules[name] = mode
    return studio_permissions.authorize(
        root,
        home,
        operation="handoff.commit",
        target=f"{node['id']} · {tree}",
        revision=revision,
        run=run["id"],
        project=rules,
    )


def request(root, home, action, data):
    check(
        action in ("handoff.preview", "handoff.commit") and "patch" not in data,
        "Expected a stored proposal",
    )
    run_id, key = data["id"], data["node"]
    check(re.fullmatch(r"[0-9]+-[0-9a-f]{12}", run_id), "Invalid run")
    store = studio_run._store(root, home)
    vault = Policy(store, root).vault
    objects = root / ".git/objects"
    check(objects.is_dir() and objects.resolve() == objects, "Standalone checkout required")
    try:
        with agentc.project_lock(vault), tempfile.TemporaryDirectory() as tmp:
            run = host_cli._private_json(vault / f"run-{run_id}.json")
            check(run["id"] == run_id, "Wrong run")
            node, proposal, files, policy = _review(root, store, vault, run, key)
            git = _git(tmp, objects)
            tree = _tree(git, proposal["head"], proposal["patch"], files, node["paths"])
            revision = fingerprint([run_id, run["revision"], key, proposal, files, tree, policy])
            if action == "handoff.preview":
                return dict(proposal, tree=tree, files=files, revision=revision)
            check(
                data.get("revision") == revision and data.get("confirm") is True,
                "Confirm the exact preview first",
            )
            permission = _consent(root, home, run, node, revision, tree, data.get("saved") or {})
            if not permission["allowed"]:
                return {"permission": permission}
            check(
                _review(root, store, vault, run, key) == (node, proposal, files, policy),
                "Review changed",
            )
            return _commit(git, tmp, objects, proposal["head"], tree, key)
    except subprocess.SubprocessError as exc:
        raise ValueError("Could not reproduce the reviewed Git tree") from exc
