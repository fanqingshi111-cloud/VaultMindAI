# VaultMind REST Simulation + MCP Execution Design

**Date:** 2026-07-23  
**Status:** Approved in conversation; awaiting written-spec review  
**Scope:** Route A only — one risk-gated native ETH transfer on Ethereum Sepolia (`11155111`)

## 1. Decision and superseded constraint

VaultMind will use KeeperHub's Direct Execution REST API only for a non-signing,
non-broadcast dry-run. The one real blockchain write and all subsequent direct
execution status checks will continue to use KeeperHub's hosted MCP server.

This design supersedes only the earlier requirement that simulation itself must
be an MCP `execute_transfer` call. It does not relax any of these constraints:

- every real blockchain write must be a KeeperHub MCP tool call;
- no REST broadcast, raw RPC broadcast, `web3.py` submission, `ethers.Wallet`,
  private key, or seed phrase is allowed;
- live execution remains disabled unless every deterministic risk check passes;
- live execution requires an immediately preceding successful dry-run;
- Route A permits only native Sepolia ETH to the single configured recipient;
- any unavailable, ambiguous, malformed, or incompatible dependency fails closed.

The change is necessary because runtime discovery on 2026-07-23 showed that the
hosted MCP `execute_transfer` schema exposes `chain_id`, `to_address`, `amount`,
`token_address`, and `idempotency_key`, but no strict boolean `simulate` field.
KeeperHub's documented REST endpoint supports a strict boolean `simulate: true`
dry-run without signing or broadcasting.

## 2. Selected architecture

```text
Agent decision
  -> deterministic Risk Engine
  -> KeeperHub REST POST /api/execute/transfer with simulate: true
  -> strict response and request-binding validation
  -> live gates
  -> KeeperHub MCP execute_transfer exactly once
  -> KeeperHub MCP get_direct_execution_status
  -> SQLite audit + public Sepolia evidence
```

The REST simulator and MCP adapter receive the same typed `ExecutionRequest`.
They independently map that request to their transport-specific field names,
which prevents UI or caller payloads from supplying different economic terms.

## 3. Components

### 3.1 KeeperHub REST simulator

Add a narrowly scoped `KeeperHubSimulationClient`. Its only write-shaped HTTP
operation is a dry-run request to:

```text
POST https://app.keeperhub.com/api/execute/transfer
```

For the approved native Sepolia route, the body is:

```json
{
  "chainId": "11155111",
  "recipientAddress": "0x...",
  "amount": "0.0001",
  "simulate": true
}
```

`simulate` must be the JSON boolean `true`. `tokenAddress` is omitted for native
ETH. The client uses the existing organization-scoped `kh_` key as a Bearer
credential, but the credential and Authorization header may never enter a model,
log, exception response, audit payload, or test snapshot.

The client accepts an injected `httpx.AsyncClient` or transport so unit tests
never contact KeeperHub.

### 3.2 KeeperHub MCP adapter

The MCP adapter remains the sole live-write adapter. Runtime discovery requires:

- `tools_documentation`;
- `execute_transfer`;
- `get_direct_execution_status`;
- `list_integrations` to discover the organization wallet integration;
- `get_wallet_integration` for the live sender preflight.

The transfer schema mapper accepts only one unambiguous alias for each semantic:

- network: `chain_id`, `chainId`, or `network`;
- recipient: `to_address`, `recipientAddress`, or `recipient`;
- amount: `amount`;
- idempotency: `idempotency_key` or `idempotencyKey`, when exposed.

No `simulate` property is required or sent through MCP. Native ETH omits the
token address. A live call includes the decision-derived idempotency key whenever
the discovered schema supports it. Status polling accepts the discovered
`execution_id` or `executionId` field.

### 3.3 Sender preflight

KeeperHub documents that REST simulation uses the organization's EOA even when a
Safe is configured as the active Sender. To prevent the dry-run from validating
a different sender than the live write, Route A permits only the default Turnkey
EOA path.

Before opening the live gate, VaultMind first calls the read-only MCP
`list_integrations` tool, which takes no arguments. It selects exactly one
organization wallet integration using explicit wallet-type metadata, then calls
`get_wallet_integration` with that integration's discovered `integrationId`.
VaultMind compares the returned active sender with the REST simulation's `from`
address to prove that the live sender is the same EOA. Zero wallet candidates,
multiple wallet candidates, a configured Safe Sender, a sender mismatch, or a
response that cannot establish the sender unambiguously blocks live execution.
The sender address and integration type are public audit evidence; integration
configuration and credentials may not be persisted or returned.

### 3.4 Orchestrator

The orchestrator sequence is:

1. Load or create the typed decision.
2. Run all deterministic risk checks without short-circuiting.
3. Build one typed `ExecutionRequest`.
4. Call the REST simulator.
5. Validate the simulation and bind it to the request.
6. Return `simulated_only` when live gates are closed.
7. For live mode, confirm the sender preflight.
8. Require request mode `live`, `confirm_live_execution=true`, a previously
   audited confirmed decision ID, and `KEEPERHUB_LIVE_ENABLED=true`.
9. Acquire the per-decision live lock and mark the decision submitted before the
   MCP write.
10. Call MCP `execute_transfer` once.
11. Poll MCP `get_direct_execution_status` until terminal state or timeout.
12. Persist every transition and sanitized transport result.

The live request always performs a fresh REST dry-run in the same request. A
previous simulation result is never reused to authorize a later live write.

## 4. Strict simulation validation

Simulation passes only if all conditions are true:

- the HTTP request succeeds;
- `success` is exactly boolean `true`;
- `status` is exactly `simulated`;
- `wouldRevert` is exactly boolean `false`;
- `executionId` and `transactionHash` are absent;
- `to` equals the configured recipient, case-insensitively;
- `value` equals the requested native ETH amount converted exactly to wei;
- `gasEstimate` is a positive base-10 integer;
- `from` is a valid 20-byte EVM address;
- sender preflight can bind `from` to the active Turnkey EOA before live mode.

The simulator returns a failed receipt and authorizes no MCP write for any
timeout, transport error, HTTP error, authentication error, rate limit, revert,
malformed JSON, missing field, wrong type, address mismatch, amount mismatch,
unexpected execution identifier, unexpected transaction hash, or ambiguous
sender. No automatic simulation retry occurs. An operator may explicitly start
a new request after correcting the cause.

## 5. Configuration and readiness

Add a configurable simulation endpoint with the safe default:

```dotenv
KEEPERHUB_DIRECT_API_URL=https://app.keeperhub.com/api
```

The live flag remains:

```dotenv
KEEPERHUB_LIVE_ENABLED=false
```

`GET /health` reports the two capabilities separately:

- REST simulation configuration/readiness;
- MCP live execution readiness and required tools.

Configured REST simulation is not represented as proof that the remote service
is currently reachable. The actual dry-run response remains the only simulation
success evidence. The frontend enables Live Execute only when both routes are
configured/compatible and all existing decision, risk, recipient, and live-gate
requirements are satisfied.

## 6. Audit and UI evidence

The existing execution audit model is extended at the service boundary to record
the transport explicitly. Records use:

```text
transport=keeperhub_rest  operation=execute_transfer_simulation
transport=mcp             operation=execute_transfer
transport=mcp             operation=get_direct_execution_status
```

The existing `tool_name` storage column may retain its name for migration
compatibility, but documentation and UI label it as an operation for REST
records. The schema-hash column stores a deterministic hash of the local,
versioned REST simulation request/response contract for REST records and the
runtime-discovered tool schema for MCP records.

REST evidence includes only sanitized arguments, response fields, gas estimate,
sender, recipient, amount in wei, status, error, and timestamp. MCP evidence
continues to include the discovered schema hash, sanitized invocation, execution
ID, status, transaction hash/link, gas used, error, and timestamp.

The Transaction Explorer distinguishes:

- KeeperHub REST Dry-Run;
- KeeperHub MCP Live Submission;
- KeeperHub MCP Status.

## 7. Error handling and no-fallback rules

- REST simulation failure returns `failed` and makes zero MCP write calls.
- REST simulation success with closed live gates returns `simulated_only`.
- MCP discovery or sender-preflight incompatibility leaves live readiness false.
- An uncertain MCP write is never automatically retried.
- Polling timeout preserves the last known status, marks the receipt retryable
  for monitoring, and does not authorize another submission.
- No code path may convert the REST simulator into a broadcast client.
- No code path may fall back from MCP live execution to REST live execution.

## 8. Test strategy

Implementation follows red-green-refactor TDD.

Unit and integration tests cover:

- exact REST URL, method, Bearer placement, and strict boolean `simulate: true`;
- omission of `tokenAddress` for native ETH;
- exact Decimal-to-wei conversion;
- successful response normalization;
- timeout, `401`, `429`, revert, malformed JSON, and field-mismatch failures;
- credential and authorization redaction;
- current hosted MCP snake_case transfer schema discovery;
- absence of an MCP `simulate` argument;
- no-argument `list_integrations` discovery followed by
  `get_wallet_integration(integrationId=...)`;
- Safe Sender, sender mismatch, and ambiguous wallet-integration blocking;
- REST failure causing zero MCP live calls;
- every live gate independently blocking submission;
- a fresh dry-run in the same live request;
- concurrent and repeated decision IDs producing at most one MCP live call;
- separate REST and MCP audit records;
- API response and frontend transport labels;
- the complete backend suite, frontend suite/build, forbidden-broadcast scan,
  secret scan, and `git diff --check`.

Network access is not used by automated tests. After all automated verification
passes, supervised live verification proceeds in two human-gated stages:

1. run one real REST dry-run while the live flag is false;
2. show the full network, amount, recipient, sender, simulation result, and gas
   estimate, then request explicit approval before one MCP Sepolia submission.

## 9. Completion criteria

The design is complete when:

- automated tests prove fail-closed behavior and transport separation;
- the runtime REST dry-run succeeds against the configured Sepolia route;
- the operator separately approves the displayed live transaction;
- exactly one MCP `execute_transfer` write is submitted;
- MCP status reaches a truthful terminal state;
- the public Sepolia hash matches the local decision, simulation, recipient,
  amount, audit timeline, and transaction link;
- only public transaction evidence is committed, with the local `.env` ignored.

## 10. References

- KeeperHub Direct Execution API:
  https://docs.keeperhub.com/api/direct-execution
- KeeperHub MCP Server:
  https://docs.keeperhub.com/ai-tools/mcp-server
- KeeperHub Hackathon Quickstart:
  https://docs.keeperhub.com/quickstart
