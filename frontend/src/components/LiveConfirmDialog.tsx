import { useEffect, useRef } from 'react'

interface Props {
  recipient: string
  pending: boolean
  onCancel(): void
  onConfirm(): void
}

export function LiveConfirmDialog({ recipient, pending, onCancel, onConfirm }: Props) {
  const dialogRef = useRef<HTMLDivElement>(null)
  const cancelRef = useRef<HTMLButtonElement>(null)

  useEffect(() => {
    const previouslyFocused = document.activeElement as HTMLElement | null
    cancelRef.current?.focus()
    return () => previouslyFocused?.focus()
  }, [])

  useEffect(() => {
    if (pending) dialogRef.current?.focus()
  }, [pending])

  function handleKeyDown(event: React.KeyboardEvent<HTMLDivElement>) {
    if (event.key === 'Escape' && !pending) {
      event.preventDefault()
      onCancel()
      return
    }
    if (event.key !== 'Tab') return
    const focusable = Array.from(
      dialogRef.current?.querySelectorAll<HTMLElement>('button:not(:disabled)') ?? [],
    )
    if (focusable.length === 0) {
      event.preventDefault()
      dialogRef.current?.focus()
      return
    }
    const first = focusable[0]
    const last = focusable[focusable.length - 1]
    if (event.shiftKey && document.activeElement === first) {
      event.preventDefault()
      last.focus()
    } else if (!event.shiftKey && document.activeElement === last) {
      event.preventDefault()
      first.focus()
    }
  }

  return (
    <div className="dialog-backdrop" role="presentation">
      <div
        ref={dialogRef}
        className="dialog"
        role="dialog"
        aria-modal="true"
        aria-labelledby="live-dialog-title"
        aria-describedby="live-dialog-description"
        tabIndex={-1}
        onKeyDown={handleKeyDown}
      >
        <p className="eyebrow danger">Irreversible action</p>
        <h2 id="live-dialog-title">Confirm live Sepolia transfer</h2>
        <p id="live-dialog-description">KeeperHub MCP will submit a real testnet transaction to this full recipient address:</p>
        <code className="recipient">{recipient}</code>
        <div className="dialog-actions">
          <button ref={cancelRef} type="button" className="button secondary" onClick={onCancel} disabled={pending}>Cancel</button>
          <button type="button" className="button danger-button" onClick={onConfirm} disabled={pending}>{pending ? 'Submitting…' : 'Confirm live execution'}</button>
        </div>
      </div>
    </div>
  )
}
