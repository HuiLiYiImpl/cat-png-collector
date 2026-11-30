import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'

const apiHost = `http://127.0.0.1:${process.env.CAT_API_PORT || 18765}`
const proxy = Object.fromEntries(['/api', '/media'].map((path) => [path, apiHost]))

export default defineConfig({
  plugins: [vue()],
  server: { proxy },
  preview: { proxy },
})
