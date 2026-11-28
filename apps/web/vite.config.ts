import { defineConfig } from 'vitest/config';
import react from '@vitejs/plugin-react';
import tailwindcss from '@tailwindcss/vite';
export default defineConfig({
  plugins: [react(), tailwindcss()],
  base: './',
  build: { outDir: '../../themes/react', emptyOutDir: true, manifest: true },
  server: { proxy: { '/api': 'http://127.0.0.1:8081', '/token': 'http://127.0.0.1:8081', '/ws': { target:'ws://127.0.0.1:8081', ws:true } } },
  test: { environment: 'jsdom', setupFiles: ['./src/test-setup.ts'], exclude: ['e2e/**','node_modules/**'] },
});
