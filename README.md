# VaultMind AI

## Project purpose

VaultMind is a hackathon operator console for one deliberately narrow workflow: analyze a demo treasury, apply deterministic policy, simulate a small native ETH transfer, and—only after explicit human confirmation—submit it on Sepolia through KeeperHub MCP. Route A does not implement mainnet, ERC-20, or protocol actions.

## Why KeeperHub MCP is the sole execution layer

Both simulation and final submission call KeeperHub's hosted MCP tools. VaultMind does not sign transactions, hold wallet material, broadcast through a raw node interface, or fall back to a REST execution API. If MCP credentials, required tools, or compatible schemas are unavailable, readiness is false and execution fails closed.

## Architecture

```text
React dashboard
    -> same-origin VaultMind API routes
FastAPI orchestrator
    -> portfolio + market context
    -> deterministic Agent decision
    -> itemized Risk Engine
    -> KeeperHub MCP adapter
    -> SQLite audit trail
KeeperHub hosted MCP
    -> Sepolia native ETH
```

The browser never receives KeeperHub credentials. The orchestrator is the only component that can reach the MCP adapter, and it does so only after the decision and all risk checks have been recorded.

## Prerequisites

- Python 3.11 or newer
- Node.js and npm compatible with the checked-in `package-lock.json`
- A KeeperHub API key for MCP readiness and simulation
- For a live demo only: a KeeperHub-managed Sepolia vault with sufficient test ETH and a recipient address you control

Do not use production funds. Never place a real credential in a committed file.

## Environment variables

Copy the root sample into the backend working directory:

```powershell
Copy-Item .env.example backend\.env
```

| Variable | Purpose | Safe/default behavior |
| --- | --- | --- |
| `OPENAI_API_KEY` | Reserved for a future configured decision provider | Empty; the current app construction uses the deterministic fallback |
| `KEEPERHUB_API_KEY` | Server-only Bearer credential for hosted MCP | Empty; MCP readiness fails |
| `KEEPERHUB_MCP_URL` | Hosted MCP endpoint | `https://app.keeperhub.com/mcp` |
| `KEEPERHUB_LIVE_ENABLED` | Independent server-side live gate | `false` |
| `DEFAULT_CHAIN_ID` | Route A network | `11155111` |
| `DEMO_TOKEN_SYMBOL` | Route A asset | `ETH` |
| `DEMO_RECIPIENT_ADDRESS` | Transfer target and sole recipient allowlist entry | Empty; fallback decision is `HOLD` |
| `DATABASE_URL` | SQLAlchemy SQLite URL | `sqlite:///./vaultmind.db` |
| `KEEPERHUB_POLL_TIMEOUT_SECONDS` | Live status polling deadline | `30.0` |

The backend also supports `ENVIRONMENT=development|production` and `FRONTEND_ORIGIN`; development defaults to `http://localhost:5173`.

## Backend startup

```powershell
Set-Location backend
python -m pip install -e ".[test]"
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Run the process from `backend` so `backend\.env` and the default SQLite path resolve there. API documentation is available at `http://127.0.0.1:8000/docs`.

## Frontend startup

In a second terminal:

```powershell
Set-Location frontend
npm ci
npm run dev
```

Open `http://localhost:5173`. Local development routes the dashboard's relative API requests through the Vite proxy to FastAPI at `127.0.0.1:8000`. A production deployment must serve the built frontend and route `/health`, `/portfolio`, `/market`, `/agent/*`, `/executions`, and `/audit` to FastAPI on the same origin, or provide an equivalent reverse proxy.

## MCP readiness check

Start the backend, then run:

```powershell
$health = Invoke-RestMethod http://127.0.0.1:8000/health
$health | ConvertTo-Json -Depth 5
```

Proceed with simulation only when `mcp.ready` is `true`, `missing_tools` is empty, and the required tool list contains `tools_documentation`, `execute_transfer`, and `get_direct_execution_status`. `live_enabled` reports the independent server gate; it is not proof that a transaction is safe to submit.

## Simulation demo

Keep `KEEPERHUB_LIVE_ENABLED=false`. Configure only the KeeperHub key and a valid Sepolia recipient, restart the backend, then:

```powershell
$analysisBody = @{
    risk_profile = "MEDIUM"
    objective = "Preserve capital and validate a small Sepolia ETH transfer"
} | ConvertTo-Json

$analysis = Invoke-RestMethod `
    -Method Post `
    -Uri http://127.0.0.1:8000/agent/analyze `
    -ContentType application/json `
    -Body $analysisBody

$simulationBody = @{
    mode = "simulate"
    confirm_live_execution = $false
    confirmed_decision_id = $analysis.decision.id
} | ConvertTo-Json

$simulation = Invoke-RestMethod `
    -Method Post `
    -Uri http://127.0.0.1:8000/agent/execute `
    -ContentType application/json `
    -Body $simulationBody

$simulation | ConvertTo-Json -Depth 10
```

The expected safe outcome is `simulated_only`; the MCP invocation records `execute_transfer`, a strict boolean simulation value, and no live transaction hash.

## Live Sepolia transaction demo

This section can move test ETH. Complete it only during the supervised demo.

1. Verify the full `DEMO_RECIPIENT_ADDRESS`, vault balance, Sepolia network, and simulation result.
2. Change `KEEPERHUB_LIVE_ENABLED=true` locally and restart the backend.
3. Run **Analyze** again so the dashboard shows the exact decision to be confirmed.
4. Select **Live Execute** and inspect the full recipient in the modal.
5. Select **Confirm live execution** once. Do not retry automatically after a timeout or uncertain response.
6. Show the returned execution ID, status, transaction hash/link when present, and the correlated `/audit` entries.
7. Return `KEEPERHUB_LIVE_ENABLED=false` after the demo.

The server still requires all of: live mode, `confirm_live_execution=true`, the server live flag, an allowed risk evaluation, a successful MCP simulation, and the previously audited decision ID.

## Risk controls

For an executable Route A decision, the engine evaluates every rule and returns every result:

- amount is positive and does not exceed available balance;
- amount is no more than 30% of total balance;
- at least 20% of total balance remains available;
- confidence is at least `0.70`;
- chain is Sepolia `11155111`;
- asset is native `ETH`;
- recipient exactly matches the configured allowlist address.

Any failure blocks execution. `HOLD` requires no execution.

## Audit model

SQLite stores `schema_versions`, `agent_decisions`, `risk_evaluations`, `keeperhub_executions`, and `audit_events`. Records correlate on decision ID and retain sanitized MCP evidence: transport, tool name, schema hash, arguments, raw result evidence, execution ID, status, transaction hash/link, gas, error, retryability, and UTC timestamps. Credential aliases and authorization material are redacted before persistence.

## Tests

```powershell
Set-Location backend
python -m pytest -q -p no:cacheprovider

Set-Location ..\frontend
npm test -- --run
npm run build

Set-Location ..
powershell -ExecutionPolicy Bypass -File scripts\verify_no_direct_broadcast.ps1
```

The safety scan uses tracked filenames, never prints matching secret content, rejects a tracked `.env`, and rejects direct-broadcast or credential-shaped patterns outside its documented exclusions.

## Security boundary

- Live mode is disabled by default.
- Human confirmation is mandatory and displays the complete recipient.
- The frontend calls VaultMind only; KeeperHub authentication stays server-side.
- KeeperHub MCP is the only simulation, submission, and status transport.
- Missing or incompatible MCP capabilities disable execution; there is no REST or direct-node fallback.
- Route A is restricted to native ETH on Sepolia and one configured recipient.
- An uncertain submission is not retried automatically.
- Never commit `.env`, wallet recovery material, or API credentials.

## Known limitations

- This is a Sepolia hackathon MVP, not a production custody or treasury system.
- Only native ETH transfer is implemented; protocol actions and other assets/networks fail closed.
- The portfolio and market snapshot are deterministic demo data, not live balances or prices.
- Although `OPENAI_API_KEY` is sampled, the current app construction uses the deterministic fallback decision provider.
- Database initialization targets SQLite and uses a small schema-version record rather than a general migration framework.
- Live success requires compatible hosted KeeperHub schemas, a configured KeeperHub vault, test funds, and external network availability; automated tests use fakes and do not prove those conditions.
- Production hosting must supply same-origin routing for the frontend API paths.

## Hackathon checklist

- [ ] Safety scan passes and `.env` is not tracked.
- [ ] Backend and frontend tests pass; production frontend build succeeds.
- [ ] `/health` reports all three required MCP tools ready.
- [ ] Sepolia vault, test ETH, and complete allowlisted recipient are verified.
- [ ] Live flag remains false during setup and simulation.
- [ ] Analyze displays the structured decision and all risk checks.
- [ ] Simulation returns `simulated_only` with MCP evidence.
- [ ] Human reviews the full recipient before enabling and confirming live mode.
- [ ] Execution ID/hash and explorer link are correlated with the audit timeline.
- [ ] Live mode is disabled again after the demonstration.
