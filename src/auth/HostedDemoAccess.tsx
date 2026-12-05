import { useEffect, useState, type FormEvent, type ReactNode } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { api, DEMO_ACCESS_EXPIRED, getDemoAccess, setDemoAccess } from '../api';
import { paperPlaneLogo } from '../brand';

export function HostedDemoAccess({ children }: { children: ReactNode }) {
  const client = useQueryClient();
  const [authorized, setAuthorized] = useState(false);
  const [checking, setChecking] = useState(() => Boolean(getDemoAccess()));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  useEffect(() => {
    const controller = new AbortController();
    function expire() {
      setAuthorized(false);
      client.clear();
      setError('Your demo invitation expired. Enter the access key again.');
    }
    window.addEventListener(DEMO_ACCESS_EXPIRED, expire);
    if (getDemoAccess()) {
      void api<{ hosted_demo?: boolean }>('/api/auth/options', { token: null, cache: 'no-store', signal: controller.signal })
        .then(options => {
          if (!controller.signal.aborted) setAuthorized(options.hosted_demo === true && Boolean(getDemoAccess()));
        })
        .catch(cause => {
          if (!controller.signal.aborted && cause.status !== 403) setError('The demo API could not be reached. Try again.');
        })
        .finally(() => { if (!controller.signal.aborted) setChecking(false); });
    }
    return () => {
      controller.abort();
      window.removeEventListener(DEMO_ACCESS_EXPIRED, expire);
    };
  }, [client]);

  async function unlock(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    setError('');
    setBusy(true);
    try {
      const health = await api<{ hosted_demo?: boolean }>('/api/health', { token: null, cache: 'no-store' });
      if (health.hosted_demo !== true) throw new Error('This site is not connected to the hosted demo API.');
      const grant = await api<{ access_token: string }>('/api/demo/access', {
        method: 'POST', token: null, body: { access_key: new FormData(form).get('access_key') },
      });
      setDemoAccess(grant.access_token);
      form.reset();
      setAuthorized(true);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'The demo API could not be reached. Try again.');
    } finally {
      setBusy(false);
    }
  }

  if (authorized) return children;
  return <main className="session-loading">
    <section className="card settings-card">
      <img className="role-header-logo" src={paperPlaneLogo} alt="GoCity Cruiser" />
      <h1>GoCity demo access</h1>
      {checking ? <p role="status">Checking demo access…</p> : <form className="stack" onSubmit={unlock}>
        <label>Demo access key<input name="access_key" type="password" autoComplete="off" maxLength={256} required /></label>
        {error && <p className="error" role="alert">{error}</p>}
        <button className="btn primary" disabled={busy}>{busy ? 'Checking access…' : 'Open demo'}</button>
      </form>}
    </section>
  </main>;
}
