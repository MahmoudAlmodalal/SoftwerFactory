"""Subscription proposal adapters. Only a trusted caller can supply a runner."""

import difflib
import json
import os
import re
import subprocess
from pathlib import PurePosixPath

COMMANDS = {
    "codex": (
        "codex", "exec", "--ephemeral", "--skip-git-repo-check",
        "--ignore-user-config", "--sandbox", "read-only",
        "--disable", "shell_tool", "--disable", "unified_exec",
        "--disable", "multi_agent", "-c", 'web_search="disabled"', "--json", "-",
    ),
    "claude": (
        "claude",
        "--print",
        "--output-format",
        "json",
        "--tools",
        "",
        "--strict-mcp-config",
        "--no-session-persistence",
        "--setting-sources",
        "",
    ),
    "agy": (
        "agy", "--no-server", "--new-project", "--sandbox", "--disable-slash-commands",
        "--input-format", "stream-json", "--output-format", "stream-json",
    ),
    "opencode": (
        "opencode", "run", "--standalone", "--agent", "plan", "--format", "json",
    ),
}
FIELDS = ("id", "objective", "feature", "acceptance", "constraints")


def billing(host):
    return "free" if host == "opencode" else "subscription"


def command(host, model=None):
    argv = COMMANDS[host]
    if model is None and host in ("codex", "claude"):
        return argv
    pattern = {
        "opencode": r"opencode/[a-z0-9][a-z0-9.-]{0,90}-free",
        "agy": r"gemini-[a-z0-9][a-z0-9.-]{0,90}",
    }.get(host, r"[A-Za-z0-9][A-Za-z0-9._-]{0,95}")
    if not isinstance(model, str) or not re.fullmatch(pattern, model):
        raise ValueError("Missing or invalid model")
    if host == "codex":
        return (*argv[:-1], "--model", model, "-")
    return (*argv, "--model", model)


def wire_prompt(host, text):
    if host == "agy":
        return json.dumps({"event": "user", "message": {"content": text}},
                          ensure_ascii=False) + "\n"
    return text


def _single_turn(host, stream):
    events = [json.loads(line) for line in stream.splitlines() if line.strip()]
    if not events or not all(isinstance(e, dict) for e in events):
        raise ValueError("Missing host events")
    if host == "agy":
        if (events[0]["event"] != "init" or events[-1]["event"] != "result"
                or any(e["event"] != "step_update"
                       or e["step_update"]["step_type"] not in ("user_input", "agent_response", "checkpoint")
                       for e in events[1:-1])):
            raise ValueError("Unexpected Antigravity event")
        result = events[-1]["result"]
        if (result["status"] != "SUCCESS" or type(result["num_turns"]) is not int
                or result["num_turns"] != 1):
            raise ValueError("Expected one successful turn")
        message = result["response"]
        usage = result["usage"]
        counts = [usage["input_tokens"], usage["output_tokens"]]
        total = usage["total_tokens"]
    else:
        if [e["type"] for e in events] != ["step_start", "text", "step_finish"]:
            raise ValueError("Expected one OpenCode text step")
        if len({e["sessionID"] for e in events}) != 1:
            raise ValueError("Mixed sessions")
        message = events[1]["part"]["text"]
        finish = events[-1]["part"]
        if finish["reason"] != "stop" or type(finish["cost"]) not in (float, int) or finish["cost"] != 0:
            raise ValueError("Expected an unbilled completion")
        usage = finish["tokens"]
        counts = [usage["input"], usage["output"], usage["reasoning"],
                  usage["cache"]["read"], usage["cache"]["write"]]
        total = usage.get("total", sum(counts))
    if (not isinstance(message, str) or any(type(n) is not int or n < 0 for n in counts)
            or type(total) is not int or total <= 0 or total < sum(counts)):
        raise ValueError("Invalid measured usage")
    return message, total


def _response(host, stream):
    if host in ("agy", "opencode"):
        return _single_turn(host, stream)
    if host == "codex":
        events = [json.loads(line) for line in stream.splitlines()]
        allowed = {"thread.started", "turn.started", "item.completed", "turn.completed"}
        if any(e["type"] not in allowed for e in events) or any(
            e["type"] == "turn.completed" for e in events[:-1]
        ):
            raise ValueError
        messages = []
        for event in events:
            if event["type"] == "item.completed":
                if event["item"]["type"] != "agent_message":
                    raise ValueError
                messages.append(event["item"]["text"])
        result = events[-1]
        if result["type"] != "turn.completed":
            raise ValueError
        message = messages[-1]
    elif host == "claude":
        result = json.loads(stream)
        if (
            result["type"] != "result"
            or result["subtype"] != "success"
            or result["is_error"] is not False
        ):
            raise ValueError
        message = result["result"]
    else:
        raise ValueError("Unsupported host")
    usage = result["usage"]
    counts = [usage["input_tokens"], usage["output_tokens"]]
    if host == "claude":
        counts.extend(
            usage.get(k, 0)
            for k in ("cache_read_input_tokens", "cache_creation_input_tokens")
        )
    if any(type(n) is not int or n < 0 for n in counts) or not sum(counts):
        raise ValueError
    return message, sum(counts)


def ambiguous_billing():
    return any(
        key.endswith(("_API_KEY", "_AUTH_TOKEN", "_BASE_URL"))
        or key.startswith("CLAUDE_CODE_USE_")
        for key in os.environ
    )


def valid_path(path):
    if not isinstance(path, str) or not re.fullmatch(r"[\w./-]+", path):
        return False
    relative = PurePosixPath(path)
    return (
        not relative.is_absolute() and str(relative) == path and path != "."
        and not {"..", ".git", ".agentc-data"}.intersection(relative.parts)
        and not any(relative.is_relative_to(alias)
                    for alias in (".agents/skills/agentc", ".claude/skills/agentc"))
    )


def _scope(task, context, active_skills, project_remaining):
    if task.get("tool") not in COMMANDS or ambiguous_billing():
        raise PermissionError("Unsupported host or ambiguous billing")
    ceiling, used = task.get("token_ceiling"), task.get("tokens_used")
    if (
        not all(type(n) is int for n in (ceiling, used, project_remaining))
        or not 0 <= used < ceiling
        or project_remaining <= 0
    ):
        raise PermissionError("No verified budget")
    paths = task.get("allowed_paths")
    names = task.get("skills")
    artifacts = task.get("artifacts")
    if (
        not all(isinstance(task.get(k), str) and task[k].strip() for k in FIELDS)
        or not isinstance(artifacts, list)
        or "diff" not in artifacts
        or not all(isinstance(a, str) for a in artifacts)
    ):
        raise PermissionError("Expected a build task with a diff contract")
    if not isinstance(paths, list) or not paths or not isinstance(names, list):
        raise PermissionError("Missing scope")
    for path in paths:
        if (
            not valid_path(path)
            or path not in context
            or (context[path] is not None and (
                not isinstance(context[path], str) or "\0" in context[path]
            ))
        ):
            raise PermissionError("Unsafe or missing context")
    if any(
        not isinstance(name, str) or not isinstance(active_skills.get(name), str)
        for name in names
    ):
        raise PermissionError("Missing active skill")
    return min(ceiling - used, project_remaining)


def execute(task, context, active_skills, *, project_remaining, runner, retry=None, model=None):
    """Submit a bounded proposal. Never open, apply or execute returned files."""
    host = task["tool"]
    limit = _scope(task, context, active_skills, project_remaining)
    files = {path: context[path] for path in task["allowed_paths"]}
    contract = {k: task[k] for k in (*FIELDS, "artifacts", "allowed_paths")}
    argv = command(host, model)
    if model is not None:
        contract["model"] = model
    if retry is not None:
        contract["retry"] = retry
    prompt = json.dumps(
        {
            "task": contract,
            "context": files,
            "tokens": limit,
            "skills": {name: active_skills[name] for name in task["skills"]},
            "instruction": (
                "Return only JSON with evidence (list of strings) and the changes. "
                "Prefer edits: changed path to a list of {find, replace}, where each find "
                "is copied exactly from that file and occurs there once. Use files "
                "(changed path to full text) only for a new file or a rewrite. "
                "A null context entry authorizes creation of that exact file."
            ),
        },
        sort_keys=True,
        # Raw UTF-8 and no padding: escaped Arabic costs about a third more prompt.
        ensure_ascii=False,
        separators=(",", ":"),
    )
    prompt = wire_prompt(host, prompt)
    account = runner.reserve(host, prompt, limit)
    flags = {"approved", "bounded", "confirmed", "available"}
    if (
        not isinstance(account, dict)
        or set(account) != flags | {"auth"}
        or account["auth"] != billing(host)
        or not all(account[key] is True for key in flags)
    ):
        raise PermissionError(
            "Verified subscription, consent and hard reservation required"
        )
    report = _proposal(runner, host, prompt, limit, files, argv)
    return runner.finish(report) if hasattr(runner, "finish") else report


def _lines(text):
    # Only LF delimits Git patch records, unlike str.splitlines().
    return re.findall(r"[^\n]*\n|[^\n]+$", text)


def _proposal(runner, host, prompt, limit, files, argv):
    try:
        message, tokens = _response(host, runner.run(argv, prompt, limit))
    except (
        ValueError,
        TypeError,
        KeyError,
        IndexError,
        RecursionError,
        OSError,
        subprocess.SubprocessError,
    ):
        return {"status": "unknown", "tokens": limit}
    if tokens > limit:
        return {"status": "unknown", "tokens": tokens}
    return proposal(message, tokens, files)


# Fixed reasons for a rejected proposal. They never quote the host's reply,
# so operators and later attempts can see them without leaking content.
REJECTIONS = (
    "not_json", "wrong_shape", "unknown_path", "no_change",
    "edit_not_found", "edit_not_unique", "edit_on_new_file",
)


def _apply_edits(edits, files, whole):
    """Apply exact find/replace edits. Return (texts, None) or (None, reason)."""
    if not isinstance(edits, dict):
        return None, "wrong_shape"
    out = {}
    for path, steps in edits.items():
        if path not in files or path in whole:
            return None, "unknown_path"
        text = files[path]
        if text is None:
            return None, "edit_on_new_file"
        if not isinstance(steps, list) or not steps:
            return None, "wrong_shape"
        for step in steps:
            if (not isinstance(step, dict) or set(step) != {"find", "replace"}
                    or not isinstance(step["find"], str) or not step["find"]
                    or not isinstance(step["replace"], str)):
                return None, "wrong_shape"
            find, replace = step["find"], step["replace"]
            found = text.count(find)
            if found == 0 and "\r\n" in text and "\r" not in find and "\n" in find:
                # Agents answer with LF; a CRLF file would never match.
                find = find.replace("\n", "\r\n")
                replace = replace.replace("\r\n", "\n").replace("\n", "\r\n")
                found = text.count(find)
            if found != 1:
                return None, "edit_not_found" if found == 0 else "edit_not_unique"
            text = text.replace(find, replace, 1)
        out[path] = text
    return out, None


# A reply that is one fenced JSON block and nothing else. Agents often fence
# JSON even when asked not to; rejecting it wastes a whole paid run.
_FENCED = re.compile(r"\A\s*```(?:json)?[ \t]*\n(.*)\n[ \t]*```\s*\Z", re.S)


def _unfence(message):
    if isinstance(message, str):
        match = _FENCED.match(message)
        if match:
            # Two blocks leave a fence inside the body, which then fails JSON.
            return match.group(1)
    return message


def proposal(message, tokens, files):
    """Build a diff only for exact paths present in the supplied context."""
    def blocked(reason):
        return {"status": "blocked", "tokens": tokens, "reason": reason}

    try:
        result = json.loads(_unfence(message))
    except (ValueError, TypeError, RecursionError):
        return blocked("not_json")
    if (
        not isinstance(result, dict)
        or "evidence" not in result
        or not set(result) - {"evidence"}
        or not set(result) <= {"files", "edits", "evidence"}
        or not isinstance(result.get("files", {}), dict)
        or not isinstance(result["evidence"], list)
        or not all(isinstance(item, str) for item in result["evidence"])
    ):
        return blocked("wrong_shape")
    changed = dict(result.get("files", {}))
    edits, reason = _apply_edits(result.get("edits", {}), files, changed)
    if reason:
        return blocked(reason)
    changed.update(edits)
    if not changed:
        return blocked("no_change")
    patch = []
    for path, text in changed.items():
        if path not in files:
            return blocked("unknown_path")
        if (not isinstance(text, str) or "\0" in text
                or (files[path] is None and not text)):
            return blocked("wrong_shape")
        if text == files[path]:
            return blocked("no_change")
        try:
            text.encode("utf-8")
        except UnicodeError:
            return blocked("wrong_shape")
        for line in difflib.unified_diff(
            _lines(files[path] or ""),
            _lines(text),
            "/dev/null" if files[path] is None else "a/" + path,
            "b/" + path,
        ):
            patch.append(
                line
                if line.endswith("\n")
                else line + "\n\\ No newline at end of file\n"
            )
    return {
        "status": "review",
        "files": sorted(changed),
        "patch": "".join(patch),
        "evidence": result["evidence"],
        "tokens": tokens,
    }
