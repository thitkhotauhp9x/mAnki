import { defineConfig } from 'vitest/config';

export default defineConfig({
  test: {
    include: ['test/**/*.test.mjs'],
    environment: 'node',
    globals: false,
    clearMocks: true,
    restoreMocks: true,
    coverage: {
      provider: 'v8',
      include: ['src/audio-speed-controls.js'],
      exclude: ['test/**', 'scripts/**', 'dist/**'],
      reporter: ['text', 'html', 'json', 'json-summary'],
      reportsDirectory: './coverage',
      thresholds: {
        statements: 90,
        lines: 90,
        functions: 100,
        branches: 85
      }
    }
  }
});
