import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import process from 'node:process'
import { defineConfig } from 'vite'

const localServer = { port: 5174, strictPort: true }

export default defineConfig({
  plugins: [react(), tailwindcss()],
  cacheDir: process.env.FINTRACK_TEST_INBOX ? 'node_modules/.vite-browser-tests' : undefined,
  server: localServer,
  preview: localServer,
  build: {
    rolldownOptions: {
      output: { codeSplitting: { groups: [{ name: 'http', test: /node_modules\/axios\// }] } },
    },
  },
  test: {
    environment: 'jsdom',
    include: ['src/**/*.test.{js,jsx}'],
    setupFiles: ['./src/test/setup.js'],
  },
})
