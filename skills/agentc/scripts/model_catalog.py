"""Local model identifiers for Studio. Listings do not prove login or entitlement."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time

import subscription
from subscription_runner import _invoke

FALLBACK = {
    "codex": [
        "gpt-6.3-astra", "gpt-6.2-astra", "gpt-6.2-sol", "gpt-6.1-terra",
        "gpt-6.1-sol", "gpt-6-astra", "gpt-6-sol", "gpt-6-luna", "gpt-5.6-luna",
    ],
    "claude": ["sonnet", "opus", "haiku"],
    "opencode": ["opencode/mimo-v2.6-flash-free", "opencode/deepseek-v4.1-flash-free"],
    "agy": [
        f"gemini-{family}-{effort}"
        for family in ("4-neon", "4-hydrogen", "4-carbon", "helium")
        for effort in ("low", "medium", "high", "xhigh")
        if (family, effort) != ("4-carbon", "xhigh")
    ] + ["gemini-pro-orchestrator", "gemini-pro-orchestrator-neon"],
}


def _choices(host, values):
    result = {}
    for model in values:
        if not isinstance(model, str):
            continue
        try:
            subscription.command(host, model)
        except ValueError:
            continue
        result[model] = None
    return list(result)


def _read(cache, limit):
    try:
        if not cache.is_file() or cache.resolve() != cache or cache.stat().st_uid != os.getuid():
            return {}
        with cache.open("rb") as stream:
            raw = stream.read(limit + 1)
        data = json.loads(raw) if len(raw) <= limit else {}
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError, RuntimeError):
        return {}


def _codex(home):
    data = _read(home / ".codex/models_cache.json", 4_194_304)
    if not isinstance(data.get("models"), list):
        return []
    return _choices("codex", (
        item.get("slug") for item in data["models"]
        if isinstance(item, dict) and item.get("visibility", "list") == "list"
    ))


def _list_models(host, home):
    binary = shutil.which(host)
    if not binary or not Path(binary).is_absolute():
        return []
    try:
        with tempfile.TemporaryDirectory() as tmp:
            env = dict(HOME=tmp, TMPDIR=tmp, PATH="/usr/bin:/bin", LANG="C.UTF-8", NO_COLOR="1")
            if host == "agy":
                # Antigravity lists models from the operator's signed-in profile.
                env["HOME"] = str(home)
            else:
                env["OPENCODE_CONFIG_CONTENT"] = json.dumps(
                    dict(permission="deny", autoupdate=False, share="disabled"))
            raw = _invoke([binary, "models"], tmp, env, b"", time.monotonic() + 5, 262144)
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return []
    return _choices(host, (line.split()[0] for line in raw.splitlines() if line.strip()))


LIST_HOSTS = ("agy", "opencode")
_session_only = {}


def _write(cache, listings):
    tmp = None
    try:
        if cache.resolve() != cache or cache.is_symlink():
            raise OSError("Linked cache")
        for folder in (cache.parent.parent, cache.parent):
            folder.mkdir(mode=0o700, exist_ok=True)
            info = folder.stat()
            unsafe = 0o022 if folder == cache.parent else 0o002
            if info.st_uid != os.getuid() or info.st_mode & unsafe:
                raise OSError("Unsafe cache directory")
        with tempfile.NamedTemporaryFile("w", dir=cache.parent, delete=False) as out:
            tmp = Path(out.name)
            json.dump(listings, out)
        tmp.replace(cache)
    finally:
        if tmp:
            tmp.unlink(missing_ok=True)


def catalog(home: Path, refresh=False):
    home = Path(home)
    cache = home / ".cache/agentc/models.json"
    data = _session_only.get(home)
    if data is None:
        data = _read(cache, 1_048_576)
    local = {host: _choices(host, data[host]) for host in LIST_HOSTS
             if isinstance(data.get(host), list)}
    stale = data.get("stale", [])
    if not isinstance(stale, list):
        stale = []
    if refresh:
        stale = []
        for host in LIST_HOSTS:
            models = _list_models(host, home)
            if models:
                local[host] = models
            elif local.get(host):
                stale.append(host)
        snapshot = dict(local, stale=stale) if stale else local.copy()
        try:
            _write(cache, snapshot)
            _session_only.pop(home, None)
        except (OSError, RuntimeError):
            _session_only[home] = snapshot
    local["codex"] = _codex(home)
    result = {}
    for host, defaults in FALLBACK.items():
        models = local.get(host)
        source = "local" if models else "fallback"
        if models and host in LIST_HOSTS and host in stale:
            source = "stale"
        result[host] = dict(models=list(models or defaults), source=source,
                            required=host in LIST_HOSTS)
    return result


def validate_model(host, model, home):
    if not isinstance(host, str) or host not in subscription.COMMANDS:
        raise ValueError("Unknown agent")
    subscription.command(host, model)
    if model is not None and model not in catalog(home)[host]["models"]:
        raise ValueError(f"Unknown {host} model. Refresh models or choose a listed model.")
