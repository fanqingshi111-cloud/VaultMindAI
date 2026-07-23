import type { Health, Market, Portfolio } from '../types'

interface Props {
  health: Health | null
  portfolio: Portfolio | null
  market: Market | null
}

export function Overview({ health, portfolio, market }: Props) {
  const simulationReady = health?.simulation?.configured === true
  const mcpReady = health?.mcp.ready === true
  return (
    <section className="panel overview" aria-labelledby="overview-title">
      <div className="panel-heading">
        <div>
          <p className="eyebrow">Treasury state</p>
          <h2 id="overview-title">Overview</h2>
        </div>
        <div aria-label="Execution readiness">
          <span className={`status ${simulationReady ? 'ok' : 'blocked'}`}>
            {simulationReady ? 'REST simulation ready' : 'REST simulation unavailable'}
          </span>{' '}
          <span className={`status ${mcpReady ? 'ok' : 'blocked'}`}>
            {mcpReady ? 'MCP live execution ready' : 'MCP live execution unavailable'}
          </span>
        </div>
      </div>
      <dl className="metrics">
        <div><dt>Available</dt><dd>{portfolio ? `${portfolio.available_balance} ${portfolio.base_asset}` : '—'}</dd></div>
        <div><dt>Reserved</dt><dd>{portfolio ? `${portfolio.reserved_balance} ${portfolio.base_asset}` : '—'}</dd></div>
        <div><dt>Risk profile</dt><dd>{portfolio?.risk_profile ?? '—'}</dd></div>
        <div><dt>Live execution</dt><dd>{health?.live_enabled ? 'Enabled' : 'Disabled'}</dd></div>
      </dl>
      <div className="opportunities">
        <span>Market signals</span>
        <strong>{market?.opportunities.length ?? 0}</strong>
        <small>{market ? new Date(market.timestamp).toLocaleString() : 'Loading snapshot…'}</small>
      </div>
      <div className="required-tools">
        <span>Required MCP tools</span>
        <ul>
          {(health?.mcp.required_tools ?? []).map((tool) => <li key={tool}>{tool}</li>)}
        </ul>
      </div>
    </section>
  )
}
