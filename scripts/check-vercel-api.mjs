import { loadEnv } from 'vite';

const { VITE_API_URL } = loadEnv('production', process.cwd(), 'VITE_API_URL');
const apiBase = (VITE_API_URL || '').trim().replace(/\/+$/, '').replace(/\/api$/, '');
const url = URL.parse(apiBase);

if (!url || !/^https:\/\/[^/\\?#]+$/i.test(apiBase) || url.username || url.password) {
  throw new Error('Set VITE_API_URL in Vercel to the public HTTPS origin of the GoCity FastAPI service before deploying.');
}
