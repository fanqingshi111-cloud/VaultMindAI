import { useEffect, useRef } from 'react'

import type { Health } from '../types'
import { Icon } from './Icon'

interface SystemPanelProps {
  health: Health | null
  apiTarget: string
  onClose(): void
}

export function SystemPanel({ health, apiTarget, onClose }: SystemPanelProps) {
  const closeRef = useRef<HTMLButtonElement>(null)
  const decisionProvider = health && health.decision_provider !== 'deterministic'
    ? `${health.decision_provider} ${health.decision_model ?? ''}`.trim()
    : 'Deterministic safety fallback'
  useEffect(() => {
    const previous = document.activeElement as HTMLElement | null
    closeRef.current?.focus()
    return () => previous?.focus()
  }, [])
  return (
    <div className="dialog-backdrop" role="presentation">
      <section
        className="system-panel"
        role="dialog"
        aria-modal="true"
        aria-labelledby="system-title"
        onKeyDown={(event) => {
          if (event.key === 'Escape') onClose()
          if (event.key === 'Tab') {
            event.preventDefault()
            closeRef.current?.focus()
          }
        }}
      >
        <div className="panel-title-row">
          <div><p className="eyebrow">Read only</p><h2 id="system-title">System settings</h2></div>
          <button ref={closeRef} type="button" className="icon-button" aria-label="Close settings" onClick={onClose}><Icon name="close" /></button>
        </div>
        <dl className="detail-list">
          <div><dt>API target</dt><dd>{apiTarget}</dd></div>
          <div><dt>Network</dt><dd>Ethereum Sepolia · 11155111</dd></div>
          <div><dt>Live execution</dt><dd>{health?.live_enabled ? 'Enabled' : 'Disabled'}</dd></div>
          <div><dt>REST simulation</dt><dd>{health?.simulation.configured ? 'Ready' : 'Unavailable'}</dd></div>
          <div><dt>KeeperHub MCP</dt><dd>{health?.mcp.ready ? 'Ready' : 'Unavailable'}</dd></div>
          <div><dt>Decision provider</dt><dd>{decisionProvider}</dd></div>
        </dl>
      </section>
    </div>
  )
}
