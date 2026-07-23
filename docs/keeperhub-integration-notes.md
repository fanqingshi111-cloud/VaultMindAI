# KeeperHub integration notes

## Hybrid boundary

VaultMind uses two deliberately separate KeeperHub paths. The REST API is a dry-run-only simulation client: its request body contains the boolean `simulate: true`, and it produces no live execution ID or transaction hash. MCP is the only Route A live-write and live-status transport. A REST error never falls back to a write, and an MCP error never falls back to REST.

The browser reaches only VaultMind's same-origin API. KeeperHub API keys, Bearer headers, local configuration, and raw credential-bearing errors remain server-side and are sanitized before audit storage or UI output.

## REST dry-run readiness

`GET /health` exposes `simulation.configured` separately from MCP readiness. A simulate-mode request may proceed only when the REST simulation client is configured; live mode cannot proceed on that fact alone. The simulation client accepts only native ETH on Sepolia `11155111`, the exact allowlisted recipient, and its strict boolean simulation value. It has no REST live-submit or status-polling helper.

## MCP live readiness

The hosted MCP connection uses the official MCP Python SDK v1 (`mcp>=1.27,<2`) over Streamable HTTP. At runtime it discovers and requires these five tools:

- `tools_documentation`
- `execute_transfer`
- `get_direct_execution_status`
- `list_integrations`
- `get_wallet_integration`

`/health` reports the required-tool list, `mcp.ready`, `missing_tools`, a safe error summary, and the independent `live_enabled` server gate. The adapter resolves only explicit aliases for the live transfer and status schemas; missing or ambiguous fields fail closed.

## Live flow

```text
decision -> every risk check -> REST dry-run (simulate=true)
-> human confirmation + live server gate + sender preflight
-> MCP execute_transfer -> MCP get_direct_execution_status -> sanitized audit
```

Each live request repeats the REST dry-run immediately before the MCP write. The write is reachable only with live mode, exact user confirmation, a previously audited decision ID, passing risk results, valid fresh dry-run evidence, MCP readiness, and the enabled local server gate. A timeout or uncertain MCP response does not authorize a retry or a transport change.

Sender preflight requires exactly one supported wallet integration and one valid EOA sender address. KeeperHub Safe Sender is unsupported for Route A; a Safe marker, missing sender, ambiguous integration, missing tool, schema incompatibility, or any transport/tool failure blocks the live gate.

## Evidence

The REST dry-run audit row is marked `keeperhub_rest`; MCP submission and status rows are marked `mcp`. MCP evidence retains sanitized `isError`, `content`, and `structuredContent`, plus the discovered schema hash and safe invocation arguments. Normalized receipts may expose execution ID, pending/running/completed/failed status, transaction hash/link, gas, safe error, retryability, and UTC timestamps. Explicit null gas remains null.

Route A is limited to a native Sepolia ETH transfer to the exact configured recipient. It does not require a mainnet transaction, x402, or MPP for the demo.
