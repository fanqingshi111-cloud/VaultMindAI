# VaultMind 90-second demo script

## 0-15: AI decisions need a reliable, observable execution layer.

**Say:** “An AI can suggest a treasury action, but the last mile needs deterministic controls and evidence. VaultMind turns one structured decision into a risk-gated, observable Sepolia workflow. KeeperHub MCP is the only execution layer.”

**Show:** The VaultMind control surface and the architecture line: Agent decision → Risk Engine → KeeperHub simulation → confirmed execution → audit.

## 15-30: Show the Sepolia vault, risk limits, and MCP readiness.

**Say:** “This demo is deliberately narrow: native ETH on Sepolia, chain 11155111, one allowlisted recipient, and live mode off by default. Readiness is based on runtime MCP discovery, not a mocked green badge.”

**Show:** Overview cards for the demo vault and `MEDIUM` risk profile; point to MCP ready and the three required tools. Mention the 30% allocation cap, 20% reserve floor, and 0.70 confidence floor.

## 30-45: Analyze and display the structured transfer decision.

**Action:** Select **Analyze**.

**Say:** “Analyze does not call KeeperHub and cannot move funds. It records a structured action, amount, native ETH asset, full recipient, chain, concise reason, confidence, and whether execution is required.”

**Show:** The resulting `TRANSFER` decision and its decision ID. Confirm the amount is the small Route A demo amount and the recipient matches the configured address.

## 45-60: Show itemized Risk Engine passes and MCP simulation.

**Action:** Select **Simulate**.

**Say:** “The Risk Engine evaluates every rule without short-circuiting. Only after every check passes does the backend call KeeperHub `execute_transfer` with a strict boolean simulation flag.”

**Show:** All itemized passes, the `simulated_only` outcome, transport `mcp`, tool name `execute_transfer`, and the absence of a live transaction hash.

## 60-75: Confirm Live Execute and show execute_transfer plus execution ID/hash.

**Precondition:** A supervised operator has verified the vault, test ETH, recipient, and fresh simulation, then enabled the backend live flag.

**Action:** Select **Live Execute**, read the complete recipient in the modal, then select **Confirm live execution** once.

**Say:** “No single UI click is enough. The server also requires live mode, exact confirmation, its independent live flag, the audited decision ID, risk approval, and successful simulation. The final write is a second KeeperHub MCP `execute_transfer` call.”

**Show:** `execute_transfer`, the execution ID and status, then the transaction hash when KeeperHub returns it. Do not retry automatically if the response is uncertain.

## 75-90: Open the Sepolia explorer and show the correlated audit timeline.

**Action:** Open the returned transaction link in the Sepolia explorer, then return to the audit timeline.

**Say:** “The explorer proves the testnet transaction. VaultMind correlates that hash with the original decision, every risk result, the simulation, the MCP schema hash and sanitized invocation evidence, submission, and final status.”

**Show:** The explorer network and hash, then the newest-first audit events for the same decision ID. End on: “AI proposes; deterministic policy and a human authorize; KeeperHub MCP executes and proves.”

## Demo safety reset

Immediately restore `KEEPERHUB_LIVE_ENABLED=false` and restart the backend. Retain the transaction link and sanitized audit record for judging; never copy credentials into slides, terminals, logs, or repository files.
