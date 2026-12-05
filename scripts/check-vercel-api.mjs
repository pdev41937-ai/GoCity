import { loadEnv } from 'vite';

const { VITE_API_URL, VITE_HOSTED_DEMO } = loadEnv('production', process.cwd(), 'VITE_');
const apiBase = (VITE_API_URL || '').trim().replace(/\/+$/, '').replace(/\/api$/, '');
const url = URL.parse(apiBase);

if (!url || !/^https:\/\/[^/\\?#]+$/i.test(apiBase) || url.username || url.password) {
  throw new Error('Set VITE_API_URL in Vercel to the public HTTPS origin of the GoCity FastAPI service before deploying.');
}

const frontendHosts = [process.env.VERCEL_URL, process.env.VERCEL_BRANCH_URL, process.env.VERCEL_PROJECT_PRODUCTION_URL];
if (frontendHosts.some(host => host?.toLowerCase() === url.hostname.replace(/\.$/, ''))) {
  throw new Error('VITE_API_URL points to the Vercel frontend. Set it to the separate GoCity FastAPI service origin.');
}

if (VITE_HOSTED_DEMO === 'true' && (url.hostname.replace(/\.$/, '') === 'gocity-1.onrender.com'
  || frontendHosts.some(host => host?.toLowerCase() === 'gocity-pi.vercel.app'))) {
  throw new Error('Hosted demo requires a separate demo frontend and API. Do not use the production GoCity origins.');
}
