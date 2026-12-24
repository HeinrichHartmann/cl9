// cl9 ui frontend. `npm run build` writes the app into the Python package (src/cl9/ui/static),
// which `cl9 ui` serves without Node. `npm run dev` proxies /api and /files to a running
// `cl9 ui --port 8790` (override with CL9_UI_API=http://host:port).
import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'
import { fileURLToPath } from 'node:url'

const api = process.env.CL9_UI_API || 'http://127.0.0.1:8790'

export default defineConfig({
  plugins: [vue()],
  base: '/static/',
  build: {
    outDir: fileURLToPath(new URL('../src/cl9/ui/static', import.meta.url)),
    emptyOutDir: true,
    assetsDir: 'assets',
  },
  server: { proxy: { '/api': api, '/files': api } },
})
