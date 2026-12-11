import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';
import basicSsl from '@vitejs/plugin-basic-ssl';

// VITE_HTTPS=1 → self-signed HTTPS for testing on phones in the LAN (camera / WebXR need HTTPS).
export default defineConfig({
  plugins: [react(), ...(process.env.VITE_HTTPS ? [basicSsl()] : [])],
  server: {
    proxy: { '/api': { target: process.env.API_PROXY ?? 'http://localhost:8000', changeOrigin: true } },
  },
  build: { target: 'es2022', chunkSizeWarningLimit: 1500 },
});
