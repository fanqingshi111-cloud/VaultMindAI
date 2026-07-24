import { render, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'

import { ObjectiveComposer } from './ObjectiveComposer'

describe('ObjectiveComposer', () => {
  it('renders one primary action at a time', () => {
    const props = {
      objective: 'Preserve capital',
      pending: null,
      disabledReason: null,
      onObjectiveChange: vi.fn(),
      onAnalyze: vi.fn(),
      onSimulate: vi.fn(),
      onReview: vi.fn(),
    } as const
    const { rerender } = render(<ObjectiveComposer {...props} nextAction="analyze" />)
    expect(screen.getByRole('button', { name: 'Analyze' })).toBeVisible()
    expect(screen.queryByRole('button', { name: 'Run Simulation' })).not.toBeInTheDocument()

    rerender(<ObjectiveComposer {...props} nextAction="simulate" />)
    expect(screen.getByRole('button', { name: 'Run Simulation' })).toBeVisible()
    expect(screen.queryByRole('button', { name: 'Analyze' })).not.toBeInTheDocument()

    rerender(<ObjectiveComposer {...props} nextAction="review" />)
    expect(screen.getByRole('button', { name: 'Review & Execute' })).toBeVisible()
  })

  it('explains why the current action is unavailable', () => {
    render(
      <ObjectiveComposer
        objective="Preserve capital"
        pending={null}
        nextAction="simulate"
        disabledReason="REST simulation is unavailable."
        onObjectiveChange={vi.fn()}
        onAnalyze={vi.fn()}
        onSimulate={vi.fn()}
        onReview={vi.fn()}
      />,
    )
    expect(screen.getByRole('button', { name: 'Run Simulation' })).toBeDisabled()
    expect(screen.getByText('REST simulation is unavailable.')).toBeVisible()
  })
})
