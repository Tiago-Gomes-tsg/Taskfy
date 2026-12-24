import { defineConfig } from 'vite'
import { ponte } from './ferramentas/ponte.js'

export default defineConfig({
  base: './',
  server: { host: '127.0.0.1', fs: { allow: ['..'] } },
  build: { target: 'es2022', chunkSizeWarningLimit: 1500 },
  plugins: [ponte({ folder: process.env.TASKFY_PONTE || '.ponte', discoveryPort: Number(process.env.TASKFY_DESCOBERTA || 47811) })],
})
