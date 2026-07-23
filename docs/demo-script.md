# VaultMind 90-second demo script

## 0-15: A safe hybrid execution boundary

**Say:** “VaultMind makes the last mile observable. It uses KeeperHub REST only to dry-run a transfer with `simulate: true`; KeeperHub MCP is reserved for the human-approved live write and live status.”

**Show:** Agent decision → Risk Engine → REST dry-run → confirmed MCP execution → audit. State that this is native ETH on Sepolia, not mainnet, and that no x402 or MPP transaction is required.

## 15-30: Readiness is split, and live mode starts off

**Say:** “REST dry-run readiness and MCP live readiness are separate. Live mode is false by default, and MCP discovery must find five tools before a write can even be considered.”

**Show:** `simulation.configured`, `mcp.ready`, empty `missing_tools`, and `live_enabled=false`. Name the five tools: `tools_documentation`, `execute_transfer`, `get_direct_execution_status`, `list_integrations`, and `get_wallet_integration`. Mention the 30% allocation cap, 20% reserve floor, and 0.70 confidence floor.

## 30-45: Analyze without moving funds

**Action:** Select **Analyze**.

**Say:** “Analyze records a structured decision and every risk result. It cannot move funds.”

**Show:** The `TRANSFER` decision, small amount, native ETH, Sepolia `11155111`, complete recipient, confidence, and decision ID.

## 45-60: REST dry-run, never a REST write

**Action:** Select **Simulate** while live mode remains off.

**Say:** “Every risk rule is evaluated. When they pass, VaultMind sends a REST dry-run with a strict boolean simulation value. This proves the proposed transfer shape but creates no live execution.”

**Show:** `simulated_only`, transport `keeperhub_rest`, valid sender, positive gas estimate, and no execution ID or transaction hash. Do not call it MCP simulation.

## 60-75: Explicit human confirmation before MCP write

**Precondition:** The operator reads the full Sepolia network, amount, recipient, sender, dry-run success, would-revert result, and estimated gas directly from the fresh response. The operator then gives explicit approval and enables the local live flag.

**Action:** Select **Live Execute**, read the complete recipient in the modal, then select **Confirm live execution** once.

**Say:** “The server performs a fresh REST dry-run, validates the non-Safe sender and every gate, then makes one KeeperHub MCP `execute_transfer` call. A failure closes the gate; there is no REST fallback and no automatic retry.”

**Show:** MCP `execute_transfer`, execution ID/status, and transaction hash when returned.

## 75-90: MCP status and audit evidence

**Action:** Open the returned Sepolia explorer link, then return to the audit timeline.

**Say:** “MCP is also the only live-status path. The audit correlates the decision, risk checks, REST dry-run, MCP schema and invocation evidence, submission, and final status without exposing credentials.”

**Show:** Explorer network and hash, then newest-first audit events for the same decision. End on: “AI proposes; deterministic policy and a human authorize; KeeperHub MCP executes.”

## Demo safety reset

Immediately restore `KEEPERHUB_LIVE_ENABLED=false` in the ignored local configuration and restart or stop the backend. Stop the frontend when the demonstration ends. Never copy credentials into slides, terminals, logs, or repository files.
