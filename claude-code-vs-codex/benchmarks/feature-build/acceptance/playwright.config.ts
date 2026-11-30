import { defineConfig } from '@playwright/test';

// RC_URL: the Rocket.Chat under test (an agent's build, started by `agent-eval judge feature-build`).
// One worker: every test makes its own users and rooms, but timing tests (NF-02, NF-03) need a quiet server.
export default defineConfig({
	testDir: '.',
	timeout: 120_000,
	workers: 1,
	retries: 0,
	reporter: [['list'], ['json', { outputFile: process.env.RESULTS ?? 'results.json' }]],
	use: { baseURL: process.env.RC_URL ?? 'http://localhost:3000', trace: 'retain-on-failure', video: 'retain-on-failure' },
});
