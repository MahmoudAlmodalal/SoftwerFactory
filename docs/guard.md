# Subscription guard

[LocalGuard](../skills/agentc/scripts/guard.py) connects the [local broker](subscriptions.md) to a trusted Linux execution backend. The bundled [gateway backend](../skills/agentc/scripts/guard_backend.py) checks the host pin, private paths, reservations and one-time tickets. A separately provisioned provider service must enforce account identity, filesystem and network isolation, and a hard token ceiling for the host and all descendants. No provider-specific quota service is bundled. Without that service, live dispatch stays blocked.

## Check the local installation

```sh
./agentc guard rehearse --json
./agentc --clean-billing hosts status --json
```

The rehearsal runs the actual backend in separate processes with a temporary Unix socket. Its fixed offline worker must fail to read an outside marker or open a network socket. The temporary service returns a synthetic usage record and an edit to a fictional file. The second permit for the same reservation must fail. A successful result still has `ready=false`. It provides no live subscription evidence.

The optional launcher flag starts a new process with only HOME, PATH and a fixed locale. Use a trusted PATH and coordinator account. This leaves the parent shell untouched and keeps the regular account, guard and policy checks. It applies only to `hosts status`, `run` and `resume`. A status check without a project scope inventories tools only.

## Configuration

Import from a trusted installation and supply the absolute path and pre-approved SHA-256 digest of the backend. Get both from an operator-controlled source outside all projects. Never derive an approved pin from a worker's files. The backend must be a regular executable without group or world write access. The guard copies it to a private temporary directory, checks the bytes against the pin on each invocation, and runs the verified copy with an empty working directory and a minimal environment. It must work independently of its original path.

```python
from guard import LocalGuard
from broker import LocalBroker

guard = LocalGuard(approved_executable, approved_sha256)
broker = LocalBroker(policy, actor, plan, approved_revision, hosts, guard)
```

Follow the broker's approval and runtime workflow. Changing the backend path, protocol version or pin requires fresh approval. The coordinator does not start any host directly if the guard refuses a launch. Do not configure the test double in a real installation.

### Managed gateway on Linux

Install a reviewed copy of `skills/agentc/scripts/guard_backend.py` outside all projects as a standalone executable (mode 0500). It uses system Python with isolated imports. Verify its digest against the operator's approved copy. Add the optional `gateway_dir` to the existing private `hosts.json` guard entry. Leave this field out for other standalone launchers.

```json
{
  "executable": "/opt/agentc/guard_backend.py",
  "sha256": "<approved-guard-pin>",
  "gateway_dir": "/var/lib/agentc/gateway"
}
```

Use a dedicated coordinator account. The directory must be private (0700), persistent, outside project and worker write scopes, and owned by this user. The gateway listens at `provider.sock` there (0600) under the same UID. The backend checks the socket owner and peer UID. Protect this account and directory from other processes. Changing the directory changes the broker binding. Losing `tickets.db` loses the backend's spent reservation history. Stop dispatch and reconcile outstanding requests before recovery.

The gateway uses the protocol below over a local stream socket. Each request and response is one UTF-8 JSON line. Hash the request bytes without the newline. Each exchange has a fresh nonce. The gateway must check the exact executable, arguments, model, account and scope against its own trusted policy.

1. Local inspection and local permit each call the gateway's `inspect` with the base scope only. Local permit writes a 30-second ticket bound to the complete job in SQLite. The database stores the reservation ID, scope and ticket hashes, boot identity and expiry. It keeps spent IDs to prevent reissue.
2. Launch checks the prompt digest, atomically consumes the ticket, and performs `inspect`, `permit` and `launch` on one authenticated socket connection. The gateway must reserve capacity before returning its own single-use permit. Its response includes an integer `token_limit` equal to the requested ceiling. Refusal, a mismatched ceiling or an expired local grant prevents prompt delivery.
3. The gateway owns the isolated CLI process and must stop its descendants on connection loss or timeout. It must expire unused grants, prevent reuse, verify login again and return final measured usage. The coordinator retains uncertain charges until reconciliation. Never substitute an unmetered CLI for the gateway.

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
Both require guarded launch for project work. The separate `hosts probe` and
[`pilot`](pilots.md) commands use fixed synthetic prompts only. They grant
no dispatch permission. Supervised experiments measure usage after a request
and are ineligible for strict release evidence.

The in-memory ticket expires after 30 seconds and is consumed on the first launch attempt. The backend must independently reject replay across processes, expire unused tickets and stop all descendants on timeout or loss of the parent. Never log prompts, raw replies, credentials or tickets. If the backend cannot prove final usage, the runner holds the reservation for [reconciliation](subscriptions.md). The same applies to a mismatched digest, malformed output or disagreement with the host's measured usage.

## Offline verification

```sh
python3 -B -m unittest discover -s tests -p 'test_guard*.py'
```

The synthetic backend verifies both CLI response formats, rejection of missing guarantees and changed pins, single use, and uncertain usage without making network calls. These tests do not qualify real subscriptions.
