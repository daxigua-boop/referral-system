import react from '@vitejs/plugin-react';
import { defineConfig } from 'vite';

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    // Bind on all interfaces so the container-hosted dev server is reachable.
    host: true,
  },
  preview: {
    port: 4173,
    host: true,
  },
});
