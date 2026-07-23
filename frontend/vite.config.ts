import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'
import { defineConfig } from 'vitest/config'

export default defineConfig({
  plugins: [react(), tailwindcss()],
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
  test: {
    environment: 'jsdom',
    setupFiles: './src/test/setup.ts',
  },
})
