import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// https://vite.dev/config/
export default defineConfig({
  plugins: [react()],
  server: {
    proxy: {
      '/statements': 'http://127.0.0.1:8000',
      // #RELEASE 3: Forward merchant spending requests to the API.
      '/merchants': 'http://127.0.0.1:8000',
    },
  },
})
