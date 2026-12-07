import { defineConfig } from '@playwright/test';
import process from 'node:process';

const python = process.platform === 'win32' ? '.venv\\Scripts\\python.exe' : '.venv/bin/python';
export default defineConfig({
  testDir: './tests',
  timeout: 60000,
  workers: 1,
  outputDir: '../.runpilot/browser-results',
  reporter: 'list',
  use: {
    baseURL: 'http://127.0.0.1:8769',
    channel: process.env.RUNPILOT_BROWSER_CHANNEL || (process.platform === 'win32' ? 'chrome' : undefined),
    screenshot: 'only-on-failure',
  },
  webServer: {
    cwd: '../backend',
    command: python + ' tests/browser_server.py',
    url: 'http://127.0.0.1:8769/api/health',
    timeout: 60000,
    reuseExistingServer: false,
  },
});
