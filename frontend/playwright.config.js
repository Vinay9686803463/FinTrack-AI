import { defineConfig } from '@playwright/test'

if (!process.env.FINTRACK_TEST_INBOX || !/^http:\/\/127\.0\.0\.1:\d+\/api\/v1$/.test(process.env.VITE_API_BASE_URL)) {
  throw new Error('Run npm run test:e2e to provision the private database and mail capture.')
}

export default defineConfig({
  testDir: './e2e',
  workers: 1,
  retries: 0,
  timeout: 45000,
  reporter: 'list',
  use: {
    baseURL: 'http://127.0.0.1:5184',
    launchOptions: { executablePath: process.env.FINTRACK_CHROME || undefined },
    reducedMotion: 'reduce',
    trace: 'retain-on-failure',
  },
  webServer: {
    command: 'npm run build && node_modules/.bin/vite preview --host 127.0.0.1 --port 5184 --strictPort',
    url: 'http://127.0.0.1:5184',
    reuseExistingServer: false,
  },
})
