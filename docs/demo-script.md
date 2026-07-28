# VaultMind two-minute demo guide

## 0–15 seconds: The trust boundary

**Say:** “VaultMind makes the last mile of an AI treasury action observable. An LLM proposes, deterministic policy protects, a human authorizes, and KeeperHub MCP executes.”

**Show:** The flow from LLM decision to Risk Engine, REST dry-run, human confirmation, MCP execution, and audit. State that the demo uses native test ETH on Sepolia, never mainnet funds.

## 15–35 seconds: Readiness and safe defaults

**Say:** “Simulation readiness and live MCP readiness are separate. Live mode starts disabled, and all required KeeperHub tools must be discovered before a write can be considered.”

**Show:** The DeepSeek model, `simulation.configured`, `mcp.ready`, an empty `missing_tools` list, and `live_enabled=false`.

## 35–60 seconds: Analyze without moving funds

**Action:** Select **Analyze**.

**Say:** “DeepSeek compares two fixed Sepolia candidates, recommends one with a reason, and leaves the final selection to the operator. The server—not the model—owns the network, asset, amounts, and allowlisted recipient. Analyze cannot move funds.”

**Show:** The `0.0001 ETH` conservative card, the `0.0002 ETH` growth card, the AI recommendation badge, the operator's selection, and itemized risk checks.

## 60–80 seconds: REST dry-run

**Action:** Select **Run Simulation** while live mode remains off.

**Say:** “KeeperHub REST is dry-run only. It validates the transfer shape, sender, revert result, and gas estimate without creating a transaction.”

**Show:** `simulated_only`, transport `keeperhub_rest`, a valid sender, a positive gas estimate, and no transaction hash.

## 80–105 seconds: Human-gated MCP execution

**Action:** Open the review dialog and show the full network, amount, sender, and recipient. For a prerecorded demo, use the existing verified transaction instead of sending another transfer.

**Say:** “A live write requires explicit human confirmation. The backend performs fresh checks, claims the decision once to prevent duplicates, and submits only through KeeperHub MCP.”

## 105–120 seconds: Public proof

**Action:** Open the Sepolia explorer link, then return to the audit timeline.

**Say:** “The explorer proves the onchain result, while the sanitized audit correlates the model decision, every risk check, the REST dry-run, the MCP invocation, and the final transaction evidence—without exposing credentials.”

**End on:** “VaultMind: AI proposes; deterministic policy protects; a human authorizes; KeeperHub MCP executes.”

## Demo safety reset

Use the safe launcher whenever a new live transfer is unnecessary. After any supervised live demo, stop the application and restart with `KEEPERHUB_LIVE_ENABLED=false`. Never show `.env`, API keys, wallet recovery material, or raw logs in the recording.
