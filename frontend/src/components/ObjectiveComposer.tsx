export type OperatorAction = 'analyze' | 'simulate' | 'review' | null

interface ObjectiveComposerProps {
  objective: string
  pending: 'analyze' | 'simulate' | 'live' | null
  nextAction: OperatorAction
  disabledReason: string | null
  onObjectiveChange(value: string): void
  onAnalyze(): void
  onSimulate(): void
  onReview(): void
}

const labels = {
  analyze: 'Analyze',
  simulate: 'Run Simulation',
  review: 'Review & Execute',
} as const

export function ObjectiveComposer(props: ObjectiveComposerProps) {
  const action = props.nextAction
  const callback = action === 'analyze'
    ? props.onAnalyze
    : action === 'simulate'
      ? props.onSimulate
      : props.onReview
  return (
    <div className="objective-composer">
      <label htmlFor="objective">Treasury objective</label>
      <textarea
        id="objective"
        rows={3}
        value={props.objective}
        onChange={(event) => props.onObjectiveChange(event.target.value)}
      />
      <div className="composer-footer">
        <span className="composer-note">
          {props.disabledReason ?? (action === 'simulate' ? 'Simulation only · No funds moved' : null)}
        </span>
        {action && (
          <button
            type="button"
            className="primary-action"
            disabled={props.pending !== null || Boolean(props.disabledReason)}
            onClick={callback}
          >
            {props.pending ? 'Working…' : labels[action]}
          </button>
        )}
      </div>
    </div>
  )
}
