import { defineConfig, loadEnv } from 'vite';
import react from '@vitejs/plugin-react';
import tailwindcss from '@tailwindcss/vite';
export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, '.', '');
  const target = env.KNOWLEDGEX_API_PROXY_TARGET || env.VITE_API_BASE_URL || 'http://127.0.0.1:8011';
  return {
    plugins: [react(), tailwindcss()],
    cacheDir: 'node_modules/.vite-knowledgex',
    server: { host: '127.0.0.1', port: 5188, strictPort: true, proxy: { '/api': target, '/health': target } },
  };
});
