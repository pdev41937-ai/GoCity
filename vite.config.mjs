import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';
import tailwindcss from '@tailwindcss/vite';

const apiOrigin = process.env.GOCITY_LOCAL_API_ORIGIN || 'http://127.0.0.1:8000';

export default defineConfig({
  build: { outDir: 'dist/client' },
  worker: { format: 'es' },
  optimizeDeps: { exclude: ['maplibre-gl'] },
  server: {
    host: '127.0.0.1',
    allowedHosts: ['terminal.local'],
    watch: { ignored: ['**/.tools/**', '**/qa/**', '**/backend/**', '**/*.db'] },
    proxy: {
      '/api': apiOrigin,
      '/ws': { target: apiOrigin.replace(/^http/, 'ws'), ws: true },
    },
  },
  plugins: [react(), tailwindcss()],
});
