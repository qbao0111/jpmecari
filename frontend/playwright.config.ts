import { defineConfig } from '@playwright/test';
import path from 'node:path';

const root = path.resolve(process.cwd(), '..');
const py = path.join(root, '.venv', process.platform === 'win32' ? 'Scripts/python.exe' : 'bin/python');

// Uses the Microsoft Edge already installed on Windows (no browser download, keeps C: free).
export default defineConfig({
  testDir: 'tests/e2e',
  timeout: 60_000,
  workers: 1,
  use: { baseURL: 'http://127.0.0.1:8799', channel: process.env.PW_CHANNEL ?? 'msedge', headless: true },
  webServer: {
    command: `"${py}" "${path.join(root, 'scripts', 'e2e_server.py')}"`,
    url: 'http://127.0.0.1:8799/api/health',
    reuseExistingServer: false,
    timeout: 60_000,
    env: { PYTHONUTF8: '1', MH_PORT: '8799' },
  },
});
