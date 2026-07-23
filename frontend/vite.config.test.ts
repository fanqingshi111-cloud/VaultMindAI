import { describe, expect, it } from 'vitest'

import config from './vite.config'

describe('Vite development API boundary', () => {
  it('proxies every VaultMind API route to the local FastAPI server', () => {
    expect(config).toMatchObject({
      server: {
        proxy: {
          '/health': { target: 'http://127.0.0.1:8000' },
          '/portfolio': { target: 'http://127.0.0.1:8000' },
          '/market': { target: 'http://127.0.0.1:8000' },
          '/agent': { target: 'http://127.0.0.1:8000' },
          '/executions': { target: 'http://127.0.0.1:8000' },
          '/audit': { target: 'http://127.0.0.1:8000' },
        },
      },
    })
  })
})
