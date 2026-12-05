import React from 'react';
import { createRoot } from 'react-dom/client';
import { BrowserRouter } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import App from './App.jsx';
import { HOSTED_DEMO } from './api';
import { HostedDemoAccess } from './auth/HostedDemoAccess';

const client = new QueryClient({ defaultOptions: { queries: { staleTime: 1500, retry: 1 } } });
createRoot(document.getElementById('root')).render(
  <React.StrictMode>
    <QueryClientProvider client={client}><BrowserRouter>
      {HOSTED_DEMO ? <HostedDemoAccess><App /></HostedDemoAccess> : <App />}
    </BrowserRouter></QueryClientProvider>
  </React.StrictMode>,
);

if (import.meta.env.PROD && 'serviceWorker' in navigator) {
  window.addEventListener('load', () => navigator.serviceWorker.register('/service-worker.js').catch(() => {}));
}
