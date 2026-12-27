import vue from '@vitejs/plugin-vue'
import { defineConfig } from 'vitest/config'

// `task web:dev` serves the page from source, and passes /api and /.well-known
// to the compose stack's page, which hands them to the service. It starts the
// stack with DOIT_PUBLIC_URL set to this server, so a login lands back here.
const stack = process.env.DOIT_WEB_STACK_URL || 'http://localhost:8098'

export default defineConfig({
  plugins: [vue()],
  server: {
    // Fixed, because `task web:dev` names this address as where a login returns.
    port: 5173,
    strictPort: true,
    // The record schemas sit beside web/, and the field help is read from them.
    fs: { allow: ['.', '../schemas'] },
    proxy: {
      '/api': { target: stack, changeOrigin: false },
      '/.well-known': { target: stack, changeOrigin: false },
    },
  },
  test: {
    environment: 'jsdom',
    include: ['src/**/*.spec.ts'],
  },
})
