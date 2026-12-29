# Subscription guard

[LocalGuard](../skills/agentc/scripts/guard.py) connects the [local broker](subscriptions.md) to a trusted Linux execution backend. It keeps the raw host CLI out of the coordinator's launch path for guarded jobs. The operator must supply a standalone executable that **enforces** filesystem and network isolation, account identity and a hard token ceiling for the host and all descendants. No backend for a particular subscription provider is bundled. Without those guarantees, leave the guard unset and the broker will decline dispatch.

## Configuration

Import from a trusted installation and supply the absolute path and pre-approved SHA-256 digest of the backend. Get both from an operator-controlled source outside all projects. Never derive an approved pin from a worker's files. The backend must be a regular executable without group or world write access. The guard copies it to a private temporary directory, checks the bytes against the pin on each invocation, and runs the verified copy with an empty working directory and a minimal environment. It must work independently of its original path.

```python
from guard import LocalGuard
from broker import LocalBroker

guard = LocalGuard(approved_executable, approved_sha256)
broker = LocalBroker(policy, actor, plan, approved_revision, hosts, guard)
```

Follow the broker's approval and runtime workflow. Changing the backend path, protocol version or pin requires fresh approval. The coordinator does not start any host directly if the guard refuses a launch. Do not configure the test double in a real installation.

## Launcher protocol

One invocation accepts one UTF-8 JSON object on stdin and returns one JSON object on stdout with exit code zero. Each request contains `protocol="agentc.guard.v1"`, `action`, a fresh random `nonce` and a `scope` object. The reply must include `digest`, the lowercase SHA-256 hex digest of the exact bytes received on stdin. This binds the response to the request. Trust comes from the pinned executable and its protected operating environment.

Scope always includes `host`, `account`, `binary`, `sha256`, `profile`, `tokens` and the adapter's fixed `argv`. For permit and launch, scope also includes `id` (reservation), `task`, `revision`, `attempt` and `prompt_sha256`.

| Action | Backend responsibility | Additional response fields |
|---|---|---|
| `inspect` | Check the actual pinned host, profile, subscription login, remaining quota and enforcement capabilities. | `account`, `auth="subscription"`, booleans `confirmed`, `available`, `bounded`, `isolated` |
| `permit` | Revalidate and bind the full scope to a single-use ticket. No paid work. Do not acquire the coordinator database lock. | `allowed=true`, `ticket` (32–256 ASCII letters, digits, underscores or hyphens) |
| `launch` | Atomically redeem the ticket for the identical scope. Recheck the binary, login, account and prompt digest inside the protected boundary before delivery. | `complete=true`, `tokens` (total integer usage) and `stream` (raw host output as a string) |

Inspect and permit carry no prompt and allow two seconds and 16 KiB of output each. Launch additionally receives `ticket`, `prompt`, `timeout_seconds` and `output_limit`. Supply the prompt only on the host's stdin. Execute the pinned binary using the adapter arguments after the first item of `argv`. Prevent API billing and external configuration. Enforce the token cap **before** usage can exceed it. Timeouts and post-run accounting alone cannot do this.

The approved model travels in the exact `argv` passed to all three actions.
For Antigravity (`agy`), forward the single NDJSON user event unchanged and
return the stream ending in a successful result with measured usage. For
OpenCode, require an independently verified free model with `auth="free"`
instead of subscription authentication. Restrict the process to that model
and refuse paid fallback. The suffix `-free` alone cannot establish eligibility.
Both require guarded launch. The separate `hosts probe` command accepts only
a built-in synthetic request and grants no dispatch permission.

The in-memory ticket expires after 30 seconds and is consumed on the first launch attempt. The backend must independently reject replay across processes, expire unused tickets and stop all descendants on timeout or loss of the parent. Never log prompts, raw replies, credentials or tickets. If the backend cannot prove final usage, the runner holds the reservation for [reconciliation](subscriptions.md). The same applies to a mismatched digest, malformed output or disagreement with the host's measured usage.

## Offline verification

```sh
python3 -B -m unittest discover -s tests -p test_guard.py
```

The synthetic backend verifies both CLI response formats, rejection of missing guarantees and changed pins, single use, and uncertain usage without making network calls. These tests do not qualify real subscriptions.
