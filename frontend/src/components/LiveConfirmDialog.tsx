interface Props {
  recipient: string
  pending: boolean
  onCancel(): void
  onConfirm(): void
}

export function LiveConfirmDialog({ recipient, pending, onCancel, onConfirm }: Props) {
  return (
    <div className="dialog-backdrop" role="presentation">
      <div className="dialog" role="dialog" aria-modal="true" aria-labelledby="live-dialog-title" aria-describedby="live-dialog-description">
        <p className="eyebrow danger">Irreversible action</p>
        <h2 id="live-dialog-title">Confirm live Sepolia transfer</h2>
        <p id="live-dialog-description">KeeperHub MCP will submit a real testnet transaction to this full recipient address:</p>
        <code className="recipient">{recipient}</code>
        <div className="dialog-actions">
          <button type="button" className="button secondary" onClick={onCancel} disabled={pending}>Cancel</button>
          <button type="button" className="button danger-button" onClick={onConfirm} disabled={pending}>{pending ? 'Submitting…' : 'Confirm live execution'}</button>
        </div>
      </div>
    </div>
  )
}
