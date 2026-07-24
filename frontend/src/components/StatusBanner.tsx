export function StatusBanner({
  message,
  tone,
}: {
  message: string
  tone: 'info' | 'warning' | 'error'
}) {
  return <div className={`status-banner ${tone}`} role={tone === 'error' ? 'alert' : 'status'}>{message}</div>
}
