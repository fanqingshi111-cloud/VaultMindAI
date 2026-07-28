# VaultMind AI

[![CI](https://github.com/fanqingshi111-cloud/VaultMindAI/actions/workflows/ci.yml/badge.svg)](https://github.com/fanqingshi111-cloud/VaultMindAI/actions/workflows/ci.yml)

**AI proposes; deterministic policy protects; a human authorizes; KeeperHub MCP executes.**

VaultMind is an AI treasury operator console built for the DoraHacks Agents Onchain hackathon. An LLM (DeepSeek by default, or another OpenAI-compatible provider) compares two fixed Sepolia ETH candidates and recommends one with a reason; the human makes the final selection, a deterministic risk engine evaluates every policy rule, a KeeperHub REST dry-run proves the selected transfer shape without moving funds, and only after explicit review does a single KeeperHub MCP call move real Sepolia test ETH — with a complete, sanitized audit trail from recommendation to transaction hash.

```mermaid
flowchart LR
    A[LLM decision<br/>DeepSeek / OpenAI-compatible] --> B[Deterministic<br/>Risk Engine]
    B --> C[KeeperHub REST dry-run<br/>simulate only, no funds move]
    C --> D{Human review<br/>and confirmation}
    D -->|approved once| E[KeeperHub MCP<br/>execute_transfer]
    D -->|rejected| G[No execution]
    E --> F[Sepolia transaction hash<br/>+ SQLite audit trail]
```

## Demo video

**[Watch the final bilingual demo (1:58)](docs/assets/vaultmind-introduction-video-final.mp4)**

The Chinese-and-English walkthrough shows the DeepSeek candidate comparison,
human selection, deterministic policy checks, KeeperHub REST dry-run, Audit and
Execution views, explicit human review, and the verified Sepolia transaction on
Etherscan. The narration is based on [docs/demo-script.md](docs/demo-script.md),
and the public on-chain evidence is also listed below.

## Purpose and Route A boundary

VaultMind is a hackathon operator console for one deliberately narrow workflow: compare fixed `0.0001 ETH` and `0.0002 ETH` Sepolia candidates to the same allowlisted recipient, let the operator make the final selection, apply deterministic policy, run a no-write KeeperHub REST dry-run, and—only after explicit human confirmation—submit the selected transfer through KeeperHub MCP. Route A does not implement mainnet, ERC-20, protocol actions, x402, or MPP.

Sepolia is the accepted network for this hackathon demonstration. Use test ETH only; do not use production funds.

## Transport and security boundary

The two KeeperHub transports have separate jobs:

- The configured KeeperHub REST API is dry-run only. VaultMind sends `simulate: true` as a boolean and never uses this transport to submit a transaction or poll live status.
- KeeperHub MCP is the only live-write and live-status transport. It performs `execute_transfer` after all gates pass, then `get_direct_execution_status` when needed.

VaultMind never signs a transaction, holds wallet material, broadcasts through a node interface, or falls back from a failed MCP write to REST. The browser calls VaultMind only; it never receives KeeperHub credentials or authorization headers. Keep `.env`, API keys, private keys, recovery material, and raw error payloads out of Git, terminals used for presentation, slides, and logs.

## Architecture

```text
React dashboard
    -> same-origin VaultMind API routes
FastAPI orchestrator
    -> configurable LLM comparison of two server-owned candidates
    -> explicit human candidate selection
    -> deterministic itemized Risk Engine
    -> KeeperHub REST dry-run (simulate=true)
    -> guarded KeeperHub MCP live write + live status
    -> SQLite audit trail
```

## Candidate comparison

The executable candidate set is server-owned and deliberately small:

- `conservative`: `0.0001 ETH`, optimized for reserve preservation;
- `growth`: `0.0002 ETH`, available when the objective justifies the larger allocation.

Both use native ETH, Sepolia `11155111`, and the configured allowlisted recipient. The model may return only `HOLD`, `conservative`, or `growth`; it cannot invent transaction parameters. The dashboard highlights the AI recommendation, but the operator selects the candidate that is audited, simulated, reviewed, and—if separately confirmed—submitted through KeeperHub MCP.

## Prerequisites and setup

- Python 3.11 or newer
- Node.js and npm compatible with the checked-in lockfile
- A server-side KeeperHub API key
- A valid Sepolia recipient you control; for the supervised live demo, one supported KeeperHub-managed wallet with sufficient test ETH

Create the ignored local configuration file without committing it:

```powershell
Copy-Item .env.example backend\.env
```

Set the required values locally in `backend\.env`: `LLM_API_KEY`,
`LLM_PROVIDER`, `LLM_API_STYLE`, `LLM_BASE_URL`, `LLM_MODEL`,
`KEEPERHUB_API_KEY`, `DEMO_RECIPIENT_ADDRESS`,
`KEEPERHUB_DIRECT_API_URL=https://app.keeperhub.com/api`, and
`KEEPERHUB_LIVE_ENABLED=false`. Do not print the file or its values. The default
DeepSeek preset uses `chat_completions`, `https://api.deepseek.com`, and
`deepseek-v4-flash`. Any compatible provider can be selected by changing these
`LLM_*` values. OpenAI Responses remains available with `LLM_PROVIDER=openai`,
`LLM_API_STYLE=responses`, `LLM_BASE_URL=https://api.openai.com/v1`, and an
appropriate OpenAI model. The server, not the model, fixes the allowlisted
Sepolia route, and the deterministic risk engine remains authoritative. Without
an LLM key, VaultMind reports and uses a deterministic safety fallback.

## Install, test, and start

### Windows one-click launcher

After `backend\.env` has been configured, double-click `启动 VaultMind.cmd` in
the repository root. It starts the backend and frontend, forces live execution
off for that launcher session, and opens `http://127.0.0.1:5173/`.

Double-click `停止 VaultMind.cmd` when finished. The stop command only terminates
processes recorded by the launcher; it does not stop unrelated services that
were already using the VaultMind ports. Logs and PID state are stored under the
ignored `.vaultmind-runtime\` directory.

For a supervised real Sepolia demonstration, first stop the safe launcher and
double-click `启动 VaultMind 实盘演示.cmd`. The operator must type `SEPOLIA` before
the launcher enables live mode. The dashboard then shows a persistent warning.
This mode can move test ETH and must not be left unattended.

Run automated checks before a demo:

```powershell
Set-Location backend
python -m pytest -q -p no:cacheprovider

Set-Location ..\frontend
npm test -- --run
npm run build

Set-Location ..
powershell -ExecutionPolicy Bypass -File scripts\verify_no_direct_broadcast.ps1
```

Start the backend from its own directory so the ignored local configuration and SQLite path resolve there:

```powershell
Set-Location backend
python -m pip install -e ".[test]"
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

In a second terminal, start the dashboard:

```powershell
Set-Location frontend
npm ci
npm run dev
```

Open `http://localhost:5173`. Local development routes the dashboard's relative VaultMind API requests to FastAPI; it does not expose KeeperHub configuration to the browser.

## Readiness

Readiness is intentionally split. A dry-run needs
`simulation.configured=true`; the normal safe launcher keeps
`live_enabled=false`. A supervised live run additionally requires
`mcp.ready=true` and `missing_tools=[]`, and must be restarted through the
guarded live launcher. Only that explicitly selected mode reports
`live_enabled=true`; the dashboard still requires the operator to review and
confirm the exact transfer before the single MCP write.

```powershell
$health = Invoke-RestMethod http://127.0.0.1:8000/health
$health | ConvertTo-Json -Depth 5
```

MCP discovery must find all five tools:

- `tools_documentation`
- `execute_transfer`
- `get_direct_execution_status`
- `list_integrations`
- `get_wallet_integration`

The sender preflight requires exactly one supported non-Safe wallet with a valid EOA address. KeeperHub Safe Sender is unsupported for Route A and closes the live gate. Missing credentials, incompatible schemas, a failed dry-run, a failed risk check, ambiguous sender evidence, absent confirmation, or any MCP error also closes the live gate. There is no automatic write retry.

## REST dry-run

With the live flag still false, use this supervised dry-run request after checking readiness:

```powershell
$body = @{
    mode = "simulate"
    confirm_live_execution = $false
} | ConvertTo-Json

$simulation = Invoke-RestMethod `
    -Method Post `
    -Uri http://127.0.0.1:8000/agent/execute `
    -ContentType "application/json" `
    -Body $body

$simulation | ConvertTo-Json -Depth 10
```

Require `outcome=simulated_only`, Sepolia `11155111`, the expected recipient and small amount, a valid sender, a positive gas estimate, no execution ID, and no transaction hash. The audit records this as a REST dry-run; it is not a live write.

## Human-gated MCP live demonstration

This step can move test ETH. Do not enable live mode or invoke MCP `execute_transfer` until the supervising human has reviewed the exact fresh dry-run values and explicitly approved this request:

```text
Network: Ethereum Sepolia (11155111)
Amount: 0.0001 ETH
Full recipient: simulation.decision.target_address
Full sender: simulation.execution_receipt.sender_address
REST simulation: success
Would revert: false
Estimated gas units: simulation.execution_receipt.gas_estimate
Live transport: KeeperHub MCP execute_transfer
```

After approval only, stop the safe launcher and double-click
`启动 VaultMind 实盘演示.cmd`. Type `SEPOLIA`, select **Analyze**, run the REST
simulation, inspect the full recipient and sender in the review modal, acknowledge
the warning, and select **Execute via KeeperHub MCP** once. The server performs a
fresh REST dry-run before one MCP `execute_transfer` call and uses MCP for status
checks. A durable database claim prevents the same decision from being submitted
again after a restart. If the MCP response is interrupted, VaultMind reports an
unknown outcome and blocks retries; check Audit and Sepolia Etherscan instead.

## Verified Sepolia transaction evidence

- Acceptance transaction UTC timestamp: `2026-07-25T13:02:36Z`
- Decision ID: `fallback-0148f58c-8be3-4725-9341-0547a84691f7`
- MCP tool name: `execute_transfer`
- Amount: `0.0001 ETH`
- Transaction hash: `0x1d29c253b16098059834c06cee09e48dc0625bc0b3236046b4f8aec2441f072f`
- Public explorer link: https://sepolia.etherscan.io/tx/0x1d29c253b16098059834c06cee09e48dc0625bc0b3236046b4f8aec2441f072f
- The MCP response was interrupted after submission. VaultMind did not retry;
  public Sepolia internal-transaction evidence was matched on sender, recipient,
  value, and timestamp, then recorded as a separate reconciliation audit event.

Earlier integration evidence:

- Network: Ethereum Sepolia (`11155111`)
- UTC timestamp: `2026-07-24T11:57:24Z`
- MCP tool name: `execute_transfer`
- Transaction hash: `0x4c60c2d973518db16a50dc462ff1bd1185d66a2eb1a4003e87d5ceb25e6d618e`
- Public explorer link: https://sepolia.etherscan.io/tx/0x4c60c2d973518db16a50dc462ff1bd1185d66a2eb1a4003e87d5ceb25e6d618e

## Shutdown and reset

Double-click `停止 VaultMind.cmd` immediately after the supervised live demo. The
normal `启动 VaultMind.cmd` always returns the application to safe mode with live
execution disabled. Retain only public transaction facts and sanitized audit
evidence for judging; never copy a credential into a public artifact.

## Risk and audit controls

For an executable Route A decision, the engine evaluates every rule without short-circuiting:

- positive amount and sufficient available balance;
- maximum 30% allocation;
- at least 20% reserve remaining;
- confidence of at least `0.70`;
- Sepolia `11155111`, native `ETH`, and the exact configured recipient allowlist.

SQLite correlates decision, risk results, REST dry-run evidence, MCP submission/status evidence, and audit events. Stored evidence is sanitized; it records transport, tool name, schema hash, arguments, normalized receipt fields, and UTC timestamps without credential or authorization material.

## Roadmap beyond Route A

Route A is deliberately the smallest end-to-end slice that proves the full trust chain. The same gates extend naturally to:

- **Protocol actions (Route B):** discover Aave V3 supply parameters through KeeperHub `search_protocol_actions` and execute through `execute_protocol_action`, behind the same dry-run, risk-engine, and human-confirmation gates.
- **Live market data:** replace the deterministic market snapshot with a real price feed so LLM proposals react to observed conditions; the deterministic risk engine remains authoritative.
- **Richer policy:** per-recipient budgets, rate limits, and time-window rules as additional deterministic checks that fail closed.

## Known limitations

- This is a Sepolia hackathon MVP, not production custody or treasury automation.
- Only native ETH transfer is supported; all other assets, networks, and protocol actions fail closed.
- Portfolio and market data are deterministic demo inputs, not live financial data.
- Automated tests use fakes and do not prove hosted KeeperHub compatibility or a live-chain result.
