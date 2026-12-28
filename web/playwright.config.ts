import { defineConfig, devices } from '@playwright/test'
import process from 'node:process'

// The smoke runs against the stack in docker-compose.dev.yml: Caddy serving the
// build, the service on a store holding an invented week, and a stand-in
// identity provider.
const baseURL = process.env.DOIT_WEB_STACK_URL || 'http://localhost:8098'

export default defineConfig({
  testDir: './e2e',
  fullyParallel: false,
  forbidOnly: !!process.env.CI,
  workers: 1,
  reporter: [['list']],
  timeout: 30000,
  expect: { timeout: 10000 },
  use: {
    baseURL,
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
  },
  projects: [{ name: 'chromium', use: { ...devices['Desktop Chrome'] } }],
})
