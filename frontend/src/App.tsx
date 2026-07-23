import { useCallback, useEffect, useMemo, useState } from 'react'

import { apiClient } from './api'
import { AgentDecision } from './components/AgentDecision'
import { AuditTimeline } from './components/AuditTimeline'
import { LiveConfirmDialog } from './components/LiveConfirmDialog'
import { Overview } from './components/Overview'
import { TransactionExplorer } from './components/TransactionExplorer'
import type {
  AnalyzeResult,
  AuditEvent,
  ExecuteResult,
  ExecutionRecord,
  Health,
  Market,
  Portfolio,
  VaultMindApi,
} from './types'

interface Props {
  api?: VaultMindApi
}

export default function App({ api = apiClient }: Props) {
  const [health, setHealth] = useState<Health | null>(null)
  const [portfolio, setPortfolio] = useState<Portfolio | null>(null)
  const [market, setMarket] = useState<Market | null>(null)
  const [analysis, setAnalysis] = useState<AnalyzeResult | null>(null)
  const [result, setResult] = useState<ExecuteResult | null>(null)
  const [executions, setExecutions] = useState<ExecutionRecord[]>([])
  const [events, setEvents] = useState<AuditEvent[]>([])
  const [objective, setObjective] = useState('Preserve capital and validate a small Sepolia ETH transfer')
  const [pending, setPending] = useState<'analyze' | 'simulate' | 'live' | null>(null)
  const [confirming, setConfirming] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const refreshEvidence = useCallback(async () => {
    const [nextExecutions, nextEvents] = await Promise.all([api.executions(), api.audit()])
    setExecutions(nextExecutions)
    setEvents(nextEvents)
  }, [api])

  useEffect(() => {
    let active = true
    Promise.all([api.health(), api.portfolio(), api.market(), api.executions(), api.audit()])
      .then(([nextHealth, nextPortfolio, nextMarket, nextExecutions, nextEvents]) => {
        if (!active) return
        setHealth(nextHealth)
        setPortfolio(nextPortfolio)
        setMarket(nextMarket)
        setExecutions(nextExecutions)
        setEvents(nextEvents)
      })
      .catch((caught: unknown) => active && setError(caught instanceof Error ? caught.message : 'Unable to load dashboard'))
    return () => { active = false }
  }, [api])

  const liveBlockReason = useMemo(() => {
    if (!health?.simulation?.configured) return 'KeeperHub REST simulation is not configured.'
    if (!health?.mcp.ready) return 'KeeperHub MCP is not ready.'
    if (!health.live_enabled) return 'Live execution is disabled by backend configuration.'
    if (!analysis?.decision.requires_execution) return 'No executable decision is available.'
    if (!analysis.risk_preview.allowed) return analysis.risk_preview.blocked_reason ?? 'Risk evaluation blocked execution.'
    if (!analysis.decision.target_address) return 'The decision has no recipient address.'
    return null
  }, [analysis, health])

  async function runAnalyze() {
    setPending('analyze')
    setError(null)
    try {
      const nextAnalysis = await api.analyze({
        risk_profile: portfolio?.risk_profile ?? 'MEDIUM',
        objective,
      })
      setResult(null)
      setAnalysis(nextAnalysis)
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : 'Analysis failed')
    } finally {
      setPending(null)
    }
  }

  async function runExecution(mode: 'simulate' | 'live') {
    setPending(mode)
    setError(null)
    try {
      const nextResult = await api.execute({
        mode,
        confirm_live_execution: mode === 'live',
        ...(analysis ? { confirmed_decision_id: analysis.decision.id } : {}),
      })
      setResult(nextResult)
      setAnalysis({ decision: nextResult.decision, risk_preview: nextResult.risk_evaluation })
      await refreshEvidence()
      if (mode === 'live') setConfirming(false)
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : 'Execution failed')
    } finally {
      setPending(null)
    }
  }

  return (
    <main className="shell">
      <header className="topbar">
        <div>
          <p className="eyebrow">MCP-only treasury operator</p>
          <h1>VaultMind <span>Control Surface</span></h1>
        </div>
        <div className="network">
          <span className="network-dot" aria-hidden="true" />
          Sepolia · Chain 11155111
        </div>
      </header>

      {error && <div className="error-banner" role="alert">{error}</div>}

      <div className="dashboard-grid">
        <Overview health={health} portfolio={portfolio} market={market} />
        <section className="panel controls" aria-labelledby="controls-title">
          <div className="panel-heading">
            <div>
              <p className="eyebrow">Execution controls</p>
              <h2 id="controls-title">Operator actions</h2>
            </div>
          </div>
          <label htmlFor="objective">Treasury objective</label>
          <textarea id="objective" value={objective} onChange={(event) => setObjective(event.target.value)} rows={3} />
          <div className="action-row">
            <button type="button" className="button primary" onClick={runAnalyze} disabled={pending !== null || !objective.trim()}>
              {pending === 'analyze' ? 'Analyzing…' : 'Analyze'}
            </button>
            <button type="button" className="button secondary" onClick={() => runExecution('simulate')} disabled={pending !== null || health?.simulation?.configured !== true}>
              {pending === 'simulate' ? 'Simulating…' : 'Simulate'}
            </button>
            <button type="button" className="button live" onClick={() => setConfirming(true)} disabled={pending !== null || liveBlockReason !== null} aria-describedby="live-gate">
              Live Execute
            </button>
          </div>
          <p id="live-gate" className="gate-note">{liveBlockReason ?? 'Live gate satisfied. A separate confirmation is still required.'}</p>
        </section>

        <AgentDecision analysis={analysis} />
        <TransactionExplorer result={result} executions={executions} decisionId={analysis?.decision.id} />
        <AuditTimeline events={events} />
      </div>

      <footer>
        Browser boundary: this interface calls VaultMind API endpoints only. KeeperHub access remains server-side over MCP.
      </footer>

      {confirming && analysis?.decision.target_address && (
        <LiveConfirmDialog
          recipient={analysis.decision.target_address}
          pending={pending === 'live'}
          onCancel={() => setConfirming(false)}
          onConfirm={() => runExecution('live')}
        />
      )}
    </main>
  )
}
