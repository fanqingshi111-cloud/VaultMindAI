import type { AnalyzeResult, CandidateAnalysis, ExecuteResult } from '../types'
import { CandidateComparison } from './CandidateComparison'
import { DecisionSummary } from './DecisionSummary'
import { TransactionReceipt } from './TransactionReceipt'

interface AgentActivityProps {
  analysis: AnalyzeResult | null
  result: ExecuteResult | null
  pending: 'analyze' | 'simulate' | 'live' | null
  simulationReady: boolean
  selectedDecisionId?: string
  onSelectCandidate(candidate: CandidateAnalysis): void
  onSelectDecision(): void
  onSelectExecution(): void
}

export function AgentActivity(props: AgentActivityProps) {
  return (
    <div className="agent-activity" aria-live="polite">
      <div className="workspace-heading">
        <p className="eyebrow">Agent activity</p>
        <h1>Sepolia treasury operation</h1>
      </div>
      {!props.analysis && !props.pending && (
        <div className="welcome-state">
          <h2>What should VaultMind evaluate?</h2>
          <p>Describe the objective. Analysis cannot move funds.</p>
        </div>
      )}
      {props.pending === 'analyze' && <p className="activity-running">Analyzing portfolio, market context, and policy…</p>}
      {props.analysis && (
        <CandidateComparison
          candidates={props.analysis.candidates}
          selectedDecisionId={props.selectedDecisionId}
          disabled={props.pending !== null}
          onSelect={props.onSelectCandidate}
        />
      )}
      {props.analysis && <DecisionSummary analysis={props.analysis} onInspect={props.onSelectDecision} />}
      {props.pending === 'simulate' && <p className="activity-running">Running KeeperHub REST dry-run…</p>}
      {props.simulationReady && (
        <button type="button" className="activity-event" onClick={props.onSelectExecution}>
          <span className="status-dot success" />
          <span><strong>Simulation completed</strong><small>No funds moved</small></span>
        </button>
      )}
      {props.pending === 'live' && <p className="activity-running">Submitting via KeeperHub MCP…</p>}
      {props.result?.execution_receipt && (
        <TransactionReceipt receipt={props.result.execution_receipt} />
      )}
    </div>
  )
}
