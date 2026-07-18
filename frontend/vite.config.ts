import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// Dev-Proxy: /api -> lokales FastAPI-Backend (dev.bat startet beides).
// Im gepackten Produkt (Phase 4) serviert das Backend das gebaute Frontend
// direkt - gleiche Origin, kein Proxy noetig.
export default defineConfig({
  plugins: [react()],
  server: {
    proxy: {
      '/api': 'http://127.0.0.1:8020',
    },
  },
})
