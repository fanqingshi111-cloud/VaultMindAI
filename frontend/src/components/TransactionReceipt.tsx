import type { ExecutionReceipt } from '../types'

export function TransactionReceipt({ receipt }: { receipt: ExecutionReceipt }) {
  return <div>Transaction status: {receipt.status}</div>
}
