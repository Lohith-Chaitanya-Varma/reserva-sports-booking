import { createRequire } from 'module';
import path from 'path';
import { defineConfig } from 'vitest/config';
import react from '@vitejs/plugin-react';

const require = createRequire(path.resolve(__dirname, 'package.json'));

// Vitest's startup dependency probe (local-pkg/mlly) resolves `root` without a
// trailing slash, walking parent directories above the frontend package to
// ancestor paths that trigger EPERM in restricted environments. Verify `jsdom`
// directly within this workspace first so Vitest can skip that broken probe
// without silencing genuine missing-dependency errors.
try {
  require.resolve('jsdom/package.json');
  process.env.VITEST_SKIP_INSTALL_CHECKS ??= '1';
} catch {
  // Leave install check enabled if jsdom cannot be resolved locally.
}

export default defineConfig({
  plugins: [react()],
  resolve: {
    alias: {
      '@': path.resolve(__dirname, './src'),
    },
  },
  test: {
    environment: 'jsdom',
    globals: true,
    setupFiles: ['./src/test/setup.ts'],
    include: ['src/**/*.test.{ts,tsx}'],
    poolOptions: {
      forks: {
        minForks: 1,
        maxForks: 2,
      },
    },
  },
});
