"""Operator-owned checks on immutable Git objects in a trusted local mirror."""

import re
import subprocess
from pathlib import Path

import quality


_SHA = re.compile(r"(?:[a-f0-9]{40}|[a-f0-9]{64})")


def _git(repo, *args, data=None):
    return subprocess.run(
        ["/usr/bin/git", "-c", "core.hooksPath=/dev/null", *args],
        cwd=repo, input=data or b"", stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        check=True, timeout=30,
        env={"PATH": "/usr/bin:/bin", "GIT_CONFIG_NOSYSTEM": "1",
             "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_ALLOW_PROTOCOL": "",
             "GIT_NO_REPLACE_OBJECTS": "1", "GIT_NO_LAZY_FETCH": "1"},
    ).stdout


def _commit(repo, oid):
    if (not isinstance(oid, str) or not _SHA.fullmatch(oid)
            or _git(repo, "rev-parse", "--verify", oid + "^{commit}").strip() != oid.encode()):
        raise ValueError("Expected a full commit ID")
    headers = _git(repo, "cat-file", "commit", oid).split(b"\n\n", 1)[0]
    return [line[7:].decode("ascii") for line in headers.splitlines() if line.startswith(b"parent ")]


def _tree(repo, oid, *, factory_aliases=False):
    # Fetch raw blobs, without checkout filters, export substitutions or worktree edits.
    _commit(repo, oid)
    # Only the factory's two fixed Git aliases can be validated as metadata.
    # Never materialize or follow any symlink in an isolated command's input.
    aliases = {".agents/skills/agentc", ".claude/skills/agentc"} if factory_aliases else set()
    entries = []
    total = 0
    for row in _git(repo, "ls-tree", "--full-tree", "-rlz", oid).split(b"\0")[:-1]:
        header, path = row.split(b"\t", 1)
        mode, kind, sha, size = header.split()
        name = path.decode("utf-8")
        if name in aliases:
            target = b"../../skills/agentc"
            if (mode != b"120000" or kind != b"blob" or int(size) != len(target)
                    or _git(repo, "cat-file", "blob", sha.decode("ascii")) != target):
                raise ValueError("Invalid factory alias")
            aliases.remove(name)
            continue
        if (mode not in (b"100644", b"100755") or kind != b"blob"
                or any(p in ("", ".", "..", ".git") for p in name.split("/"))):
            raise ValueError("Unsupported Git entry")
        total += int(size)
        if total > 32 * 1024 * 1024 or len(entries) >= 4096:
            raise ValueError("Use a dedicated evaluator for larger candidates")
        entries.append((name, sha, int(size), mode == b"100755"))
    data = _git(repo, "cat-file", "--batch", data=b"".join(e[1]+b"\n" for e in entries))
    files, executable = {}, set()
    pos = 0
    for name, sha, size, executable_bit in entries:
        expected = sha + b" blob " + str(size).encode() + b"\n"
        if not data.startswith(expected, pos) or name in files:
            raise ValueError("Inconsistent Git snapshot")
        pos += len(expected)
        files[name] = data[pos:pos+size]
        pos += size
        if data[pos:pos+1] != b"\n":
            raise ValueError("Incomplete Git snapshot")
        pos += 1
        if executable_bit:
            executable.add(name)
    if factory_aliases and (aliases or "skills/agentc/SKILL.md" not in files):
        raise ValueError("Missing factory entry points")
    if pos != len(data):
        raise ValueError("Unexpected Git response")
    return files, executable


class LocalProvider:
    """Commands and callbacks must come from the evaluator, never from the candidate."""

    def __init__(self, repo, identity, current, checks, scenario, review=None, *,
                 fixture_only=False, timeout=10, factory_aliases=False):
        self.repo = Path(repo).resolve(strict=True)
        if (not isinstance(identity, str) or not identity.strip() or type(timeout) is not int
                or not 1 <= timeout <= 300 or type(fixture_only) is not bool):
            raise ValueError("Invalid evaluator settings")
        if type(factory_aliases) is not bool:
            raise ValueError("Expected explicit factory mode")
        self._factory_aliases = factory_aliases
        self.identity = identity
        self.fixture_only = fixture_only
        self._current = current
        self._scenario = scenario
        self._review = review
        self._timeout = timeout
        self._checks = {}
        for name, argv in checks.items():
            if (not isinstance(argv, (list, tuple)) or not argv
                    or any(not isinstance(arg, str) for arg in argv)
                    or not Path(argv[0]).is_absolute()):
                raise ValueError("Expected an operator-supplied absolute check command")
            self._checks[name] = tuple(argv)
        self._source = None
        self._revision = None

    def _snapshot(self, source):
        if self._source is None or source != self._source:
            self._files, self._executable = _tree(self.repo, source, factory_aliases=self._factory_aliases)
            self._source = source
        return self._files

    def current(self):
        revision = dict(self._current())
        if (_commit(self.repo, revision["candidate"]) != [revision["base"], revision["head"]]
                or revision["base"] == revision["head"]):
            self._revision = None
            return {}
        self._revision = revision.copy()
        return revision

    def scenario(self, source, requirement, data):
        return self._scenario(self._snapshot(source).copy(), requirement, data)

    def check(self, candidate, name):
        command = self._checks.get(name)
        if not command or not self._revision or candidate != self._revision["candidate"]:
            return False
        return quality.isolated_check(self._snapshot(candidate), command, self._timeout,
                                      executable=self._executable)

    def review(self, candidate, role, requirements):
        if not self._review or not self._revision or candidate != self._revision["candidate"]:
            return {}
        row = self._review(self._revision.copy(), role, requirements)
        if (not isinstance(row, dict) or row.get("revision") != self._revision
                or row.get("role") != role or not isinstance(row.get("session"), str)
                or not isinstance(row.get("findings"), list)):
            return {}
        return row
