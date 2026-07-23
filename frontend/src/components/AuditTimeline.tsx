import type { AuditEvent } from '../types'

export function AuditTimeline({ events }: { events: AuditEvent[] }) {
  return (
    <section className="panel audit-panel" aria-labelledby="audit-title">
      <div className="panel-heading">
        <div>
          <p className="eyebrow">Immutable trail</p>
          <h2 id="audit-title">Audit timeline</h2>
        </div>
        <span className="counter-badge">{events.length}</span>
      </div>
      {events.length === 0 ? <p className="empty">No recorded events.</p> : (
        <ol className="timeline">
          {events.map((event) => (
            <li key={event.id}>
              <time dateTime={event.created_at}>{new Date(event.created_at).toLocaleTimeString()}</time>
              <div>
                <strong>{event.event_type}</strong>
                <p>{event.message}</p>
                {event.decision_id && <code>decision: {event.decision_id}</code>}
                {event.correlation_id && <code>correlation: {event.correlation_id}</code>}
              </div>
            </li>
          ))}
        </ol>
      )}
    </section>
  )
}
