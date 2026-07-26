import type { CandidateAnalysis } from '../types'

interface CandidateComparisonProps {
  candidates: CandidateAnalysis[]
  selectedDecisionId?: string
  disabled: boolean
  onSelect(candidate: CandidateAnalysis): void
}

export function CandidateComparison({
  candidates,
  selectedDecisionId,
  disabled,
  onSelect,
}: CandidateComparisonProps) {
  if (candidates.length === 0) return null
  const recommendation = candidates.find((candidate) => candidate.recommended)
  return (
    <section className="candidate-comparison" aria-labelledby="candidate-heading">
      <div className="candidate-heading-row">
        <div>
          <p className="eyebrow">AI comparison</p>
          <h2 id="candidate-heading">Choose the final transaction</h2>
        </div>
        <span>Human decision required</span>
      </div>
      {recommendation && (
        <p className="recommendation-rationale">
          <strong>AI rationale</strong>
          <span>{recommendation.decision.reason}</span>
        </p>
      )}
      <div className="candidate-grid" role="radiogroup" aria-label="Transaction candidates">
        {candidates.map((candidate) => {
          const selected = candidate.decision.id === selectedDecisionId
          return (
            <button
              key={candidate.candidate_id}
              type="button"
              role="radio"
              aria-checked={selected}
              className="candidate-card"
              disabled={disabled}
              onClick={() => onSelect(candidate)}
            >
              <span className="candidate-card-header">
                <strong>{candidate.label}</strong>
                {candidate.recommended && <span className="recommendation-badge">AI recommended</span>}
              </span>
              <span className="candidate-amount">
                {candidate.decision.amount} {candidate.decision.token}
              </span>
              <span className="candidate-thesis">{candidate.thesis}</span>
              <span className="candidate-meta">
                <span>{Math.round(candidate.decision.confidence * 100)}% confidence</span>
                <span className={candidate.risk_preview.allowed ? 'risk-pass' : 'risk-blocked'}>
                  {candidate.risk_preview.allowed ? 'Risk passed' : 'Risk blocked'}
                </span>
              </span>
              <span className="candidate-selection">
                {selected ? 'Selected for simulation' : 'Select this route'}
              </span>
            </button>
          )
        })}
      </div>
    </section>
  )
}
