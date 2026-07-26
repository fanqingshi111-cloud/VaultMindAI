import { useEffect, useMemo, useRef, useState } from 'react'

import { ApiError, apiClient } from './api'
import { AgentActivity } from './components/AgentActivity'
import { AppShell } from './components/AppShell'
import { ContextInspector, type InspectorTab } from './components/ContextInspector'
import { ExecutionReview } from './components/ExecutionReview'
import { ObjectiveComposer, type OperatorAction } from './components/ObjectiveComposer'
import { StatusBanner } from './components/StatusBanner'
import { SystemPanel } from './components/SystemPanel'
import { TaskSidebar } from './components/TaskSidebar'
import type {
  AnalyzeResult,
  AuditEvent,
  CandidateAnalysis,
  ExecuteResult,
  ExecutionRecord,
  Health,
  Market,
  Portfolio,
  VaultMindApi,
} from './types'
import { derivePersistedTasks } from './workspace'

interface Props {
  api?: VaultMindApi
}

const UNKNOWN_LIVE_STATUS_MESSAGE = 'Execution status unknown. Check Audit before retrying.'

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
  const [activeInspectorTab, setActiveInspectorTab] = useState<InspectorTab>('context')
  const [selectedDecisionId, setSelectedDecisionId] = useState<string>()
  const [reviewing, setReviewing] = useState(false)
  const [settingsOpen, setSettingsOpen] = useState(false)
  const [liveStatusUnknown, setLiveStatusUnknown] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const requestGeneration = useRef(0)

  useEffect(() => {
    let active = true
    Promise.allSettled([
      api.health(),
      api.portfolio(),
      api.market(),
      api.executions(),
      api.audit(),
    ]).then(([healthResult, portfolioResult, marketResult, executionResult, auditResult]) => {
      if (!active) return
      if (healthResult.status === 'fulfilled') setHealth(healthResult.value)
      if (portfolioResult.status === 'fulfilled') setPortfolio(portfolioResult.value)
      if (marketResult.status === 'fulfilled') setMarket(marketResult.value)
      if (executionResult.status === 'fulfilled') setExecutions(executionResult.value)
      if (auditResult.status === 'fulfilled') setEvents(auditResult.value)
      if (
        healthResult.status === 'rejected'
        || portfolioResult.status === 'rejected'
        || marketResult.status === 'rejected'
        || executionResult.status === 'rejected'
        || auditResult.status === 'rejected'
      ) {
        setError('Some workspace data is unavailable. Loaded evidence is preserved.')
      }
    })
    return () => { active = false }
  }, [api])

  const tasks = useMemo(() => derivePersistedTasks(executions), [executions])
  const activeDecisionId = selectedDecisionId ?? analysis?.decision.id
  const selectedDecisionMatchesAnalysis = analysis?.decision.id === activeDecisionId
  const matchingSimulation = useMemo(
    () => executions
      .filter((row) =>
        row.decision_id === activeDecisionId
        && row.transport === 'keeperhub_rest'
        && row.tool_name === 'execute_transfer_simulation'
        && row.status === 'simulated',
      )
      .sort((left, right) =>
        right.created_at.localeCompare(left.created_at) || right.id - left.id,
      )[0],
    [activeDecisionId, executions],
  )

  const decisionHasLiveSubmission = useMemo(() => {
    if (!activeDecisionId) return false
    return executions.some((row) =>
      row.decision_id === activeDecisionId
      && row.transport === 'mcp'
      && row.tool_name === 'execute_transfer',
    )
  }, [activeDecisionId, executions])

  const nextAction: OperatorAction = !analysis
    ? 'analyze'
    : !selectedDecisionMatchesAnalysis
      || liveStatusUnknown
      || decisionHasLiveSubmission
      || !analysis.risk_preview.allowed
      || !analysis.decision.requires_execution
      ? null
      : !matchingSimulation
        ? 'simulate'
        : 'review'

  const liveBlockReason = useMemo(() => {
    if (!health?.simulation.configured) return 'REST simulation is not configured.'
    if (!health?.mcp.ready) return 'KeeperHub MCP is not ready.'
    if (!health.live_enabled) return 'Live execution is disabled by backend configuration.'
    if (!analysis?.decision.requires_execution) return 'No executable decision is available.'
    if (!selectedDecisionMatchesAnalysis) return 'Selected task does not match the displayed decision.'
    if (!analysis.risk_preview.allowed) return analysis.risk_preview.blocked_reason ?? 'Risk evaluation blocked execution.'
    if (decisionHasLiveSubmission) return 'This decision already has a live submission. Start a new task.'
    if (!analysis.decision.target_address) return 'The decision has no recipient address.'
    if (!matchingSimulation) return 'A successful simulation for this decision is required.'
    if (liveStatusUnknown) return 'Execution status unknown. Check Audit before retrying.'
    return null
  }, [analysis, decisionHasLiveSubmission, health, liveStatusUnknown, matchingSimulation, selectedDecisionMatchesAnalysis])

  function resetTask() {
    if (pending === 'live') return
    requestGeneration.current += 1
    setAnalysis(null)
    setResult(null)
    setSelectedDecisionId(undefined)
    setReviewing(false)
    setLiveStatusUnknown(false)
    setError(null)
    setPending(null)
    setObjective('Preserve capital and validate a small Sepolia ETH transfer')
    setActiveInspectorTab('context')
  }

  async function refreshEvidence(generation: number) {
    const [executionResult, auditResult] = await Promise.allSettled([
      api.executions(),
      api.audit(),
    ])
    if (generation !== requestGeneration.current) return false
    if (executionResult.status === 'fulfilled') setExecutions(executionResult.value)
    if (auditResult.status === 'fulfilled') setEvents(auditResult.value)
    if (executionResult.status === 'rejected' || auditResult.status === 'rejected') {
      setError('Evidence refresh incomplete. Previously loaded evidence is preserved.')
    }
    return true
  }

  async function runAnalyze() {
    const generation = requestGeneration.current + 1
    requestGeneration.current = generation
    setSelectedDecisionId(undefined)
    setResult(null)
    setReviewing(false)
    setLiveStatusUnknown(false)
    setPending('analyze')
    setError(null)
    try {
      const nextAnalysis = await api.analyze({
        risk_profile: portfolio?.risk_profile ?? 'MEDIUM',
        objective,
      })
      if (generation !== requestGeneration.current) return
      setAnalysis(nextAnalysis)
      setSelectedDecisionId(nextAnalysis.decision.id)
      setActiveInspectorTab('decision')
    } catch (caught) {
      if (generation !== requestGeneration.current) return
      setError(caught instanceof Error ? caught.message : 'Analysis failed')
    } finally {
      if (generation === requestGeneration.current) setPending(null)
    }
  }

  function selectCandidate(candidate: CandidateAnalysis) {
    if (pending !== null) return
    setAnalysis((current) => current ? {
      ...current,
      decision: candidate.decision,
      risk_preview: candidate.risk_preview,
    } : current)
    setSelectedDecisionId(candidate.decision.id)
    setResult(null)
    setReviewing(false)
    setLiveStatusUnknown(false)
    setError(null)
    setActiveInspectorTab('decision')
  }

  async function runSimulation() {
    const generation = requestGeneration.current + 1
    requestGeneration.current = generation
    setPending('simulate')
    setError(null)
    try {
      const nextResult = await api.execute({
        mode: 'simulate',
        confirm_live_execution: false,
        ...(analysis ? { confirmed_decision_id: analysis.decision.id } : {}),
      })
      if (generation !== requestGeneration.current) return
      setResult(nextResult)
      setAnalysis((current) => ({
        decision: nextResult.decision,
        risk_preview: nextResult.risk_evaluation,
        candidates: current?.candidates ?? [],
      }))
      setSelectedDecisionId(nextResult.decision.id)
      if (!await refreshEvidence(generation)) return
      setActiveInspectorTab('execution')
    } catch (caught) {
      if (generation !== requestGeneration.current) return
      setError(caught instanceof Error ? caught.message : 'Simulation failed')
    } finally {
      if (generation === requestGeneration.current) setPending(null)
    }
  }

  async function runLiveExecution(decisionId: string) {
    if (
      pending !== null
      || !analysis
      || decisionId !== analysis.decision.id
      || decisionId !== activeDecisionId
      || matchingSimulation?.decision_id !== decisionId
      || liveBlockReason !== null
    ) return
    const generation = requestGeneration.current + 1
    requestGeneration.current = generation
    setPending('live')
    setError(null)
    setLiveStatusUnknown(false)
    try {
      const nextResult = await api.execute({
        mode: 'live',
        confirm_live_execution: true,
        confirmed_decision_id: decisionId,
      })
      if (generation !== requestGeneration.current) return
      setResult(nextResult)
      setAnalysis((current) => ({
        decision: nextResult.decision,
        risk_preview: nextResult.risk_evaluation,
        candidates: current?.candidates ?? [],
      }))
      if (
        nextResult.outcome === 'unknown'
        || nextResult.execution_receipt?.status === 'unknown'
      ) {
        setLiveStatusUnknown(true)
        setReviewing(false)
        if (!await refreshEvidence(generation)) return
        setError(UNKNOWN_LIVE_STATUS_MESSAGE)
        setActiveInspectorTab('audit')
        return
      }
      if (!await refreshEvidence(generation)) return
      setReviewing(false)
      setActiveInspectorTab('execution')
    } catch (caught) {
      if (generation !== requestGeneration.current) return
      if (caught instanceof ApiError && (caught.status < 500 || caught.status === 503)) {
        // The server refused this request before any broadcast could happen.
        setReviewing(false)
        setError(caught.message)
        return
      }
      setLiveStatusUnknown(true)
      setReviewing(false)
      setError(UNKNOWN_LIVE_STATUS_MESSAGE)
      if (!await refreshEvidence(generation)) return
      setError(UNKNOWN_LIVE_STATUS_MESSAGE)
      setActiveInspectorTab('audit')
    } finally {
      if (generation === requestGeneration.current) setPending(null)
    }
  }

  return (
    <>
      <AppShell
        sidebar={
          <TaskSidebar
            health={health}
            tasks={tasks}
            activeDecisionId={activeDecisionId}
            currentTitle={objective.trim() || 'Untitled task'}
            newTaskDisabled={pending === 'live'}
            onNewTask={resetTask}
            onSelectTask={(decisionId) => {
              setReviewing(false)
              setSelectedDecisionId(decisionId)
              setActiveInspectorTab('execution')
            }}
            onOpenSettings={() => setSettingsOpen(true)}
          />
        }
        workspace={
          <>
            {health?.live_enabled && (
              <StatusBanner
                message="Sepolia live demo mode is enabled. Test ETH can move through KeeperHub MCP."
                tone="warning"
              />
            )}
            {error && <StatusBanner message={error} tone="error" />}
            <AgentActivity
              analysis={analysis}
              result={result}
              pending={pending}
              simulationReady={Boolean(matchingSimulation)}
              selectedDecisionId={activeDecisionId}
              onSelectCandidate={selectCandidate}
              onSelectDecision={() => setActiveInspectorTab('decision')}
              onSelectExecution={() => setActiveInspectorTab('execution')}
            />
            <ObjectiveComposer
              objective={objective}
              pending={pending}
              nextAction={nextAction}
              disabledReason={
                nextAction === 'analyze' && !objective.trim()
                  ? 'Enter a treasury objective.'
                  : nextAction === 'simulate' && !health?.simulation.configured
                    ? 'REST simulation is unavailable.'
                    : null
              }
              onObjectiveChange={setObjective}
              onAnalyze={runAnalyze}
              onSimulate={runSimulation}
              onReview={() => setReviewing(true)}
            />
          </>
        }
        inspector={
          <ContextInspector
            activeTab={activeInspectorTab}
            onTabChange={setActiveInspectorTab}
            health={health}
            portfolio={portfolio}
            market={market}
            analysis={analysis}
            result={result}
            executions={executions}
            events={events}
            selectedDecisionId={activeDecisionId}
          />
        }
      />
      {reviewing
        && analysis
        && matchingSimulation
        && selectedDecisionMatchesAnalysis
        && (
        <ExecutionReview
          analysis={analysis}
          simulation={matchingSimulation}
          liveBlockReason={liveBlockReason}
          pending={pending === 'live'}
          onCancel={() => setReviewing(false)}
          onConfirm={runLiveExecution}
        />
        )}
      {settingsOpen && (
        <SystemPanel
          health={health}
          apiTarget={window.location.origin}
          onClose={() => setSettingsOpen(false)}
        />
      )}
    </>
  )
}
