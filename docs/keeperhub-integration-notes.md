# KeeperHub MCP integration notes

## Connection boundary

VaultMind connects to the hosted endpoint `https://app.keeperhub.com/mcp` with the official MCP Python SDK v1 (`mcp>=1.27,<2`). The transport is Streamable HTTP. Authentication is server-side Bearer authentication created from `KEEPERHUB_API_KEY`; the browser never receives the key or an authorization header.

The application uses `httpx.AsyncClient`, `streamable_http_client`, and `ClientSession`, initializes the session, then discovers tools at runtime with `tools/list`. It does not freeze an undocumented KeeperHub request shape into frontend or orchestration code.

## Required capabilities

Readiness requires all three tools:

- `tools_documentation`
- `execute_transfer`
- `get_direct_execution_status`

After discovery, VaultMind calls `tools_documentation` and retains the discovered transfer and status schemas. It resolves only explicit aliases for network, recipient, amount, simulation, and execution ID. Missing or ambiguous aliases fail readiness.

The `execute_transfer` simulation field must exist and its JSON Schema type must be exactly `boolean`. VaultMind sends the boolean value `true` for simulation and `false` for a live submission. A string or numeric substitute is never accepted. For Route A, the network value is either `sepolia` or chain ID `11155111`, according to the single discovered field; the asset is native ETH, so no token address is added.

## Invocation flow

```text
tools/list
-> validate required tools and schemas
-> tools_documentation
-> execute_transfer (simulation)
-> independent live gates and human confirmation
-> execute_transfer (live)
-> get_direct_execution_status (when non-terminal)
```

Simulation and live calls are separate MCP invocations. The live call is reachable only after deterministic risk approval, a successful simulation, request mode `live`, exact human confirmation, the server live flag, and a previously audited decision ID. Status polling stops at a terminal state or the configured timeout; a timeout is not rewritten as a chain failure and does not authorize an automatic retry.

## Evidence and normalization

Each invocation attaches sanitized `tool_name` and arguments. KeeperHub tool output retains sanitized MCP evidence fields:

- `isError`
- `content`
- `structuredContent`

Normalized receipts expose execution ID, `simulated|pending|running|completed|failed` status, transaction hash, transaction link, gas used in wei, error, and manual-retry guidance. The audit execution row also records `transport=mcp`, the tool name, the discovered schema hash, sanitized arguments, and sanitized raw result. Explicit null gas remains null.

## Fail-closed behavior

The adapter returns not-ready or failed receipts for missing credentials, initialization failure, absent required tools, invalid or ambiguous schemas, tool errors, or transport failures. It never invents an execution ID or transaction hash.

There is no REST execution fallback and no direct-node broadcast path. If hosted MCP is unavailable or incompatible, simulation and live execution are disabled. Route A additionally rejects every action except a native Sepolia ETH transfer to the exact configured recipient.

## Operational checks

Use `GET /health` to inspect the required tool list, readiness, missing tools, a safe error summary, and the independent live-enabled flag. Do not log environment contents, Bearer values, or raw authorization headers. Before a supervised live demo, compare the full recipient address, verify testnet funds, complete a fresh simulation, and keep only one submission in flight for the audited decision.
