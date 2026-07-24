import type { ReactNode } from 'react'

export type IconName = 'plus' | 'settings' | 'close' | 'external'

const paths: Record<IconName, ReactNode> = {
  plus: <path d="M12 5v14M5 12h14" />,
  settings: <path d="M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8Zm8 4 2-1-2-4-2 .5L16 5l.5-2h-5L12 5 9.5 7.5 7 7 5 11l2 1-2 1 2 4 2.5-.5L12 19l-.5 2h5L16 19l2-2.5 2 .5 2-4-2-1Z" />,
  close: <path d="m6 6 12 12M18 6 6 18" />,
  external: <path d="M14 5h5v5M19 5l-9 9M18 13v6H5V6h6" />,
}

export function Icon({ name, size = 18 }: { name: IconName; size?: number }) {
  return (
    <svg
      aria-hidden="true"
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.7"
      strokeLinecap="round"
      strokeLinejoin="round"
    >
      {paths[name]}
    </svg>
  )
}
