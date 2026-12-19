/// <reference types="vitest" />
import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

const backend = process.env.VITE_BACKEND_URL || 'http://127.0.0.1:8000'
const proxy = {
  '/api': { target: backend, changeOrigin: false },
  '/health': { target: backend, changeOrigin: false },
}
// Extra allowed Host headers for a dev preview tunnel, comma separated.
// Empty by default: only localhost and 127.0.0.1 are accepted.
const devAllowedHosts = (process.env.VITE_DEV_ALLOWED_HOSTS || '')
  .split(',')
  .map((item) => item.trim())
  .filter(Boolean)

export default defineConfig({
  plugins: [react()],
  server: { host: '0.0.0.0', port: 5173, proxy, allowedHosts: devAllowedHosts },
  preview: { host: '0.0.0.0', port: 4173, proxy, allowedHosts: devAllowedHosts },
  test: {
    environment: 'jsdom',
    setupFiles: './src/test/setup.ts',
    css: false,
    restoreMocks: true,
  },
})
