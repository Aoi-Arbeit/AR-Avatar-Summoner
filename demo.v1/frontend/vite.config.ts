import { defineConfig, loadEnv } from 'vite'
import react from '@vitejs/plugin-react'
import { vrmCatalogPlugin } from './vrm-catalog-plugin'

export default defineConfig(({ mode }) => {
  // VRM_IMPORT_DIR: VRoid Studio の書き出し先。ここに置いた .vrm を public/models へ自動取り込み
  const env = loadEnv(mode, process.cwd(), '')
  return {
    plugins: [react(), vrmCatalogPlugin({ importDir: env.VRM_IMPORT_DIR })],
    server: {
      host: '0.0.0.0',
      allowedHosts: ['.trycloudflare.com'],
      port: 5173,
      proxy: {
        '/api': {
          target: 'http://localhost:8000',
          changeOrigin: true,
        },
      },
    },
  }
})
