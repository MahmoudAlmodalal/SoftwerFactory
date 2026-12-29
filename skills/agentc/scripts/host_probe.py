"""Opt-in connectivity check. Only the fixed synthetic exercise can leave this process."""

import json
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

from subscription import command, proposal, wire_prompt, _response
from subscription_runner import _invoke


EXERCISE = (
    'Do not use tools or read files. Return one raw JSON object without markdown. '
    'Change the one line in the fictional demo.txt from red to blue. '
    'Return exactly {"files":{"demo.txt":"blue\\n"},"evidence":[]}.'
)


def probe(host, model):
    if host not in ("agy", "opencode"):
        raise ValueError("Unsupported probe")
    argv = command(host, model)
    report = dict(host=host, model=model, mode="probe", ready=False, state="blocked")
    binary = shutil.which(host)
    if not binary or not Path(binary).is_absolute():
        return dict(report, reason="missing_host")
    with tempfile.TemporaryDirectory() as tmp:
        env = dict(HOME=tmp, TMPDIR=tmp, PATH="/usr/bin:/bin", LANG="C.UTF-8")
        if host == "opencode":
            env["OPENCODE_CONFIG_CONTENT"] = json.dumps(
                dict(permission="deny", autoupdate=False, share="disabled"))
        else:
            # Antigravity needs the signed-in user's own profile for this fixed probe.
            env["HOME"] = str(Path.home())
        try:
            raw = _invoke([binary, *argv[1:]], tmp, env, wire_prompt(host, EXERCISE).encode(),
                          time.monotonic() + 90, 1024 * 1024, capture_failure=True)
            message, tokens = _response(host, raw)
            report["tokens"] = tokens
            if json.loads(message) != {"files": {"demo.txt": "blue\n"}, "evidence": []}:
                return dict(report, reason="unexpected_response")
            report["patch"] = proposal(message, tokens, {"demo.txt": "red\n"})["patch"]
        except subprocess.CalledProcessError as exc:
            if host == "opencode":
                for line in exc.output.splitlines():
                    try:
                        error = json.loads(line)
                        if error["type"] == "error" and error["error"]["type"] == "provider.free-limit":
                            return dict(report, reason="exhausted")
                    except (ValueError, KeyError, TypeError, RecursionError):
                        continue
            return dict(report, reason="host_failed")
        except (TimeoutError, subprocess.TimeoutExpired):
            return dict(report, reason="timeout")
        except (OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError):
            return dict(report, reason="unexpected_response")
    return dict(report, state="passed")
