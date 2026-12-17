import { defineConfig, loadEnv } from 'vite';
import vue from '@vitejs/plugin-vue';

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, '.', '');
  return {
    base: mode === 'sandbox' ? '/test/' : '/',
    plugins: [vue()],
    preview: { port: 80, strictPort: true },
    server: {
      port: 80,
      strictPort: true,
      proxy: {
        // Only public versioned APIs are forwarded. /internal remains inaccessible.
        '^/api/m1/api/v1/': { target: env.M1_PROXY_TARGET || 'http://127.0.0.1:3101', rewrite: path => path.replace(/^\/api\/m1/, '') },
        '^/api/d/api/v1/': { target: env.D_PROXY_TARGET || 'http://127.0.0.1:3104', rewrite: path => path.replace(/^\/api\/d/, '') },
        '^/api/m2/v1/': { target: env.M2_PROXY_TARGET || 'http://127.0.0.1:3102' },
        '^/api/m3/v1/': { target: env.M3_PROXY_TARGET || 'http://127.0.0.1:3103' },
      },
    },
  };
});
