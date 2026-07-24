import type { ReactNode } from 'react'

interface AppShellProps {
  sidebar: ReactNode
  workspace: ReactNode
  inspector: ReactNode
}

export function AppShell({ sidebar, workspace, inspector }: AppShellProps) {
  return (
    <main className="app-shell">
      <aside className="app-sidebar">{sidebar}</aside>
      <section className="app-workspace">{workspace}</section>
      <aside className="app-inspector">{inspector}</aside>
    </main>
  )
}
