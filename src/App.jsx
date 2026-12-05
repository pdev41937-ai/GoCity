import { lazy, Suspense, useEffect, useState } from 'react';
import { Bell, CarFront, CircleHelp, ClipboardCheck, CreditCard, FileText, Gauge, House, LogOut, MapPin, Menu, Package, Settings, ShieldCheck, Truck, UserRound, UsersRound, Wallet, WifiOff, X } from 'lucide-react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Link, Navigate, NavLink, Route, Routes, useLocation, useNavigate, useParams } from 'react-router-dom';
import { API_BASE, HOSTED_DEMO, getToken, setToken, api } from './api';
import { AuthLayout, Language, Logo, useAuthOptions } from './Auth';
import { ChangePassword, EmailEnrollment, LegacyAuth } from './auth/LegacyAuth';
import { driverSignInPath, internationalPhone } from './auth/mobile';
import { RoleSelectionPage } from './roles/RoleSelectionPage';
import { mobileAuthBasePath, roleForLoginPath } from './roles/paths';
import { BookingPage, BookingRoute, Empty, ErrorText, isActive, statusName, Tracking } from './Booking';
import { AdminDashboard, DriverDashboard } from './Operations';
import { money, titleCase } from './brand';
import { LocaleProvider, useLocale } from './locale';
import './styles.css';

const MobileAuth = lazy(() => import('./auth/MobileAuth').then(module => ({ default: module.MobileAuth })));
const MobileForm = lazy(() => import('./auth/MobileAuth').then(module => ({ default: module.MobileForm })));

const menu = {
  user: [['Home', '/app', House], ['Book Ride', '/app/ride', CarFront], ['Delivery', '/app/delivery', Package], ['My Trips', '/app/trips', FileText], ['Payments', '/app/payments', CreditCard], ['Saved Addresses', '/app/addresses', MapPin], ['Notifications', '/app/notifications', Bell], ['Settings', '/app/settings', Settings], ['Support', '/app/support', CircleHelp]],
  driver: [['Home', '/driver', House], ['Earnings', '/driver/earnings', Wallet], ['My Trips', '/driver/trips', FileText], ['Verification', '/driver/onboarding', ShieldCheck], ['Subscriptions', '/driver/subscriptions', CreditCard], ['Notifications', '/driver/notifications', Bell], ['Settings', '/driver/settings', Settings], ['Support', '/driver/support', CircleHelp]],
  admin: [['Overview', '/admin', Gauge], ['Users', '/admin/users', UsersRound], ['Drivers', '/admin/drivers', UserRound], ['Document Verification', '/admin/verification', ClipboardCheck], ['Live Rides', '/admin/rides', CarFront], ['Deliveries', '/admin/deliveries', Package], ['Vehicles', '/admin/vehicles', Truck], ['Fare Management', '/admin/fares', Wallet], ['Subscriptions', '/admin/subscriptions', CreditCard], ['Booking History', '/admin/bookings', FileText], ['Revenue', '/admin/revenue', Wallet], ['Support', '/admin/support', CircleHelp], ['Audit Log', '/admin/audit', FileText], ['Settings', '/admin/settings', Settings]],
};
const homePath = role => role === 'user' ? '/app' : `/${role}`;
function stored(key, fallback) { try { return JSON.parse(localStorage.getItem(key)) ?? fallback; } catch { return fallback; } }
function usePreference(key, fallback) {
  const [value, setValue] = useState(() => stored(key, fallback));
  useEffect(() => { localStorage.setItem(key, JSON.stringify(value)); }, [key, value]);
  return [value, setValue];
}

function Portal({ profile, signOut, signInMobile, dark, setDark, language, setLanguage, refreshProfile }) {
  const t = useLocale();
  const client = useQueryClient();
  const [expanded, setExpanded] = useState(false);
  const [online, setOnline] = useState(navigator.onLine);
  const route = useLocation();
  const authOptions = useAuthOptions({ enabled: route.pathname.startsWith(`${homePath(profile.role)}/settings`) });
  const base = homePath(profile.role);
  const items = menu[profile.role];
  const primary = items.slice(0, profile.role === 'user' ? 4 : 3);
  const section = items.find(([, path]) => path === route.pathname)?.[0] || (route.pathname.includes('tracking') ? 'Live tracking' : 'GoCity Cruiser');
  const [addresses, setAddresses] = usePreference(`gocity-addresses-${profile.id}`, []);
  const [emergency, setEmergency] = usePreference(`gocity-emergency-${profile.id}`, '');
  const profileSettings = { profile, dark, setDark, language, setLanguage, refreshProfile, signOut, emergency, setEmergency, base, authOptions, signInMobile };

  useEffect(() => { setExpanded(false); }, [route.pathname]);
  useEffect(() => {
    const update = () => setOnline(navigator.onLine);
    window.addEventListener('online', update); window.addEventListener('offline', update);
    return () => { window.removeEventListener('online', update); window.removeEventListener('offline', update); };
  }, []);
  useEffect(() => {
    if (HOSTED_DEMO || profile.role === 'admin') return;
    let stopped = false;
    let socket;
    let timer;
    let delay = 1000;
    const url = new URL('/ws/bookings', API_BASE || window.location.origin);
    url.protocol = url.protocol === 'https:' ? 'wss:' : 'ws:';
    function connect() {
      if (stopped) return;
      socket = new WebSocket(url);
      socket.onopen = () => socket.send(getToken() || '');
      socket.onmessage = () => {
        delay = 1000;
        for (const key of ['bookings', 'driver-state', 'notifications']) client.invalidateQueries({ queryKey: [key] });
      };
      socket.onclose = event => {
        if (stopped || [4401, 4403].includes(event.code)) return;
        timer = setTimeout(connect, delay);
        delay = Math.min(15000, delay * 2);
      };
    }
    connect();
    return () => { stopped = true; clearTimeout(timer); socket?.close(); };
  }, [client, profile.role]);

  function links(entries) { return entries.map(([label, path, Icon]) => <NavLink end key={path} to={path} onClick={() => setExpanded(false)}><Icon size={19} /> <span>{t(label)}</span></NavLink>); }

  return <div className="portal">
    <aside className={`sidebar${expanded ? ' expanded' : ''}`}>
      <Link className="sidebar-brand" to={base}><Logo /></Link>
      <nav aria-label={t("Portal navigation")}>{links(items)}</nav>
      <button className="sidebar-logout" onClick={signOut}><LogOut size={19} /> {t("Sign out")}</button>
    </aside>
    {expanded && <button className="nav-scrim" onClick={() => setExpanded(false)} aria-label={t("Close navigation")} />}
    <header className="portal-header">
      <Link className="mobile-brand" to={base}><Logo /></Link>
      <span className="portal-section">{t(section)}</span>
      <div className="header-actions">
        {profile.role !== 'admin' && <span className="header-location"><MapPin size={17} /> {t("Ahmedabad")}</span>}
        {profile.role !== 'admin' && <Link className="icon-btn" aria-label={t("Notifications")} to={`${base}/notifications`}><Bell size={20} /></Link>}
        <Link className="avatar" aria-label={t("Account settings")} to={`${base}/settings`}>{profile.photo_url ? <img src={profile.photo_url} alt="" /> : profile.name.slice(0, 1).toUpperCase()}</Link>
      </div>
    </header>
    <main className="portal-main">
      {!online && <p className="notice offline" role="status"><WifiOff size={17} /> {t("You are offline. Reconnect to refresh live data.")}</p>}
      <Routes>
        {profile.role === 'user' && <>
          <Route index element={<BookingPage key="home" kind="ride" home dark={dark} addresses={addresses} />} />
          <Route path="ride" element={<BookingPage key="ride" kind="ride" dark={dark} addresses={addresses} />} />
          <Route path="delivery" element={<BookingPage key="delivery" kind="delivery" dark={dark} addresses={addresses} />} />
          <Route path="tracking/:reference" element={<TrackingRoute dark={dark} profile={profile} emergency={emergency} />} />
          <Route path="trips" element={<Trips profile={profile} />} />
          <Route path="payments" element={<Payments profile={profile} />} />
          <Route path="addresses" element={<Addresses addresses={addresses} setAddresses={setAddresses} />} />
        </>}
        {profile.role === 'driver' && <>{['home', 'trips', 'earnings', 'onboarding', 'subscriptions'].map(page => <Route key={page} index={page === 'home'} path={page === 'home' ? undefined : page} element={<DriverDashboard page={page} profile={profile} dark={dark} />} />)}</>}
        {profile.role === 'admin' && <>{['home', 'users', 'drivers', 'verification', 'rides', 'deliveries', 'vehicles', 'fares', 'support', 'audit', 'subscriptions', 'revenue', 'bookings'].map(page => <Route key={page} index={page === 'home'} path={page === 'home' ? undefined : page} element={<AdminDashboard page={page} dark={dark} />} />)}</>}
        <Route path="settings" element={<AccountSettings {...profileSettings} />} />
        <Route path="settings/password" element={authOptions.isPending ? <div className="skeleton" role="status" />
          : authOptions.isSuccess && authOptions.data.mobile_auth !== 'sms'
            ? <ChangePassword backUrl={`${base}/settings`} signOut={signOut} />
            : <Navigate to={`${base}/settings`} replace />} />
        {profile.role !== 'admin' && <><Route path="notifications" element={<Notifications />} /><Route path="support" element={<Support />} /></>}
        <Route path="*" element={<Navigate to={base} replace />} />
      </Routes>
    </main>
    <nav className="mobile-nav" aria-label={t("Quick navigation")}>{links(primary)}<button aria-expanded={expanded} onClick={() => setExpanded(!expanded)}>{expanded ? <X size={19} /> : <Menu size={19} />}<span>{t('More')}</span></button></nav>
  </div>;
}

function useTrips(profile) {
  return useQuery({ queryKey: ['bookings', profile.id], queryFn: () => api('/api/bookings'), refetchInterval: 4500 });
}
function TrackingRoute({ dark, profile, emergency }) {
  const t = useLocale();
  const { reference } = useParams();
  const query = useTrips(profile);
  const booking = query.data?.find(item => item.id === reference);
  if (query.isPending) return <div className="skeleton" role="status" aria-label={t("Loading booking")} />;
  if (query.isError && !booking) return <><ErrorText error={query.error} /><button className="btn secondary" onClick={() => query.refetch()}>{t("Retry")}</button></>;
  return booking ? <><ErrorText error={query.error} /><Tracking key={reference} booking={booking} dark={dark} refresh={query.refetch} emergency={emergency} /></> : <Empty title={t("Booking not found")}><Link to="/app/trips">{t("View your trips")}</Link></Empty>;
}

function Payments({ profile }) {
  const t = useLocale();
  const query = useQuery({ queryKey: ['my-payments', profile.id], queryFn: () => api('/api/payments'), refetchInterval: 5000 });
  const rows = query.data || [];
  return <section className="card settings-card wider stack">
    <h1>{t("Payments")}</h1>
    <ErrorText error={query.error} />
    {query.isPending && <div className="skeleton" role="status" aria-label={t("Loading payments")} />}
    {query.isSuccess && !rows.length && <Empty title={t("No online payments to show")} />}
    <div className="trip-list">{rows.filter(row => row.booking_reference).map(row =>
      <Link key={row.id} to={`/app/tracking/${row.booking_reference}`} className="trip-row">
        <div><strong>{row.booking_reference}</strong><small>{t(titleCase(row.status))}</small></div>
        <strong>{money(row.amount_paise / 100)}</strong>
      </Link>)}</div>
  </section>;
}

function Trips({ profile }) {
  const t = useLocale();
  const query = useTrips(profile);
  const [filter, setFilter] = useState('All');
  const rows = (query.data || []).filter(row => filter === 'All' || (filter === 'Active' ? isActive(row) : titleCase(row.service) === filter));
  return <section className="card settings-card wider"><h1>{t("My trips")}</h1>
    <div className="chips filters">{['All', 'Active', 'Ride', 'Delivery'].map(label => <button key={label} className={filter === label ? 'selected' : ''} aria-pressed={filter === label} onClick={() => setFilter(label)}>{t(label)}</button>)}</div>
    {query.isPending && <div className="skeleton" role="status" aria-label={t("Loading bookings")} />}
    <ErrorText error={query.error} />
    {query.isError && <button className="btn secondary" onClick={() => query.refetch()}>{t("Retry")}</button>}
    {!query.isPending && !query.isError && !rows.length && <Empty title={t("No trips to show")} />}
    <div className="trip-list">{rows.map(row => <Link key={row.id} to={`/app/tracking/${row.id}`} className="trip-row"><div><strong>{t(row.option)}</strong><small>{row.id} · {new Date(row.created).toLocaleDateString('en-IN')}</small><BookingRoute booking={row} /></div><div><strong>{money(row.price)}</strong><small>{t(statusName(row.status))}</small></div></Link>)}</div>
  </section>;
}
function Addresses({ addresses, setAddresses }) {
  const t = useLocale();
  return <section className="card settings-card"><h1>{t("Saved addresses")}</h1><p className="muted">{t("Addresses are saved to this browser.")}</p>
    <form className="stack" onSubmit={e => { e.preventDefault(); const form = e.currentTarget; const data = new FormData(form); setAddresses([...addresses, { label: data.get('label').trim(), address: data.get('address').trim(), id: crypto.randomUUID() }]); form.reset(); }}>
      <label>{t("Label")}<input name="label" required maxLength={32} placeholder={t("Home or Work")} /></label><label>{t("Address")}<input name="address" required minLength={3} maxLength={255} /></label><button className="btn primary">{t("Save address")}</button>
    </form>
    {addresses.map(item => <div className="section-heading address-row" key={item.id}><div><strong>{item.label}</strong><p>{item.address}</p></div><button className="text-btn" onClick={() => setAddresses(addresses.filter(address => item.id !== address.id))}>{t("Remove")}</button></div>)}
  </section>;
}
function Notifications() {
  const t = useLocale();
  const query = useQuery({ queryKey: ['notifications'], queryFn: () => api('/api/notifications'), refetchInterval: 12000 });
  return <section className="card settings-card"><h1>{t("Notifications")}</h1>{query.isPending && <div className="skeleton" role="status" aria-label={t("Loading notifications")} />}<ErrorText error={query.error} />{query.isError && <button className="btn secondary" onClick={() => query.refetch()}>{t("Retry")}</button>}{query.data?.length === 0 && <Empty title={t("You’re all caught up")} />}{query.data?.map(item => <article className="notification" key={item.id}><Bell size={18} /><div><strong>{item.title}</strong><p>{item.message}</p></div></article>)}</section>;
}

function SharedTrip() {
  const t = useLocale();
  const token = useLocation().hash.slice(1);
  const query = useQuery({ queryKey: ['shared-trip', token], enabled: !!token, retry: false, refetchInterval: 8000, queryFn: () => api('/api/shared/' + encodeURIComponent(token), { token: null }) });
  return <main className="shared-page card settings-card"><Logo /><h1>{t("Shared trip status")}</h1>
    {!token && <Empty title={t("This trip link is incomplete")} />}
    {token && query.isPending && <div className="skeleton" role="status" aria-label={t("Loading shared trip")} />}
    <ErrorText error={query.error} />
    {query.data && <p><strong>{t(statusName(query.data.status))}</strong> · {t(query.data.option)}</p>}
  </main>;
}

function Support() {
  const t = useLocale();
  const client = useQueryClient();
  const tickets = useQuery({ queryKey: ['support-tickets'], queryFn: () => api('/api/support') });
  const create = useMutation({ mutationFn: body => api('/api/support', { method: 'POST', body }), onSuccess: () => client.invalidateQueries({ queryKey: ['support-tickets'] }) });
  const entries = [['How do fares work?', 'GoCity estimates the fare using the booked vehicle category and calculated road distance. You can review the fare before booking.'], ['How do I cancel a booking?', 'Open My Trips, select the active booking and choose Cancel booking before the trip starts.'], ['How do driver applications work?', 'Open Verification in the driver portal to submit your details and see the result of the manual review.']];
  return <section className="card settings-card"><h1>{t("Help and support")}</h1>{entries.map(([label, detail]) => <details key={label}><summary>{t(label)}</summary><p>{t(detail)}</p></details>)}
    <h2>{t("Contact support")}</h2>
    <form className="stack" onSubmit={e => { e.preventDefault(); const form = e.currentTarget; create.mutate(Object.fromEntries(new FormData(form)), { onSuccess: () => form.reset() }); }}>
      <label>{t("Subject")}<input name="subject" required minLength={3} maxLength={120} /></label>
      <label>{t("Message")}<textarea name="message" required minLength={5} maxLength={2000} /></label>
      <ErrorText error={create.error} />
      {create.isSuccess && <p className="notice" role="status">{t("Support ticket submitted.")}</p>}
      <button className="btn primary" disabled={create.isPending}>{t("Submit ticket")}</button>
    </form>
    <h2>{t("My tickets")}</h2>
    <ErrorText error={tickets.error} />
    {tickets.isPending && <div className="skeleton" role="status" aria-label={t("Loading tickets")} />}
    {tickets.data?.length === 0 && <Empty title={t("No support tickets")} />}
    {tickets.data?.map(ticket => <details key={ticket.id}><summary>{ticket.subject} · {t(titleCase(ticket.status))}</summary><p>{ticket.message}</p></details>)}
  </section>;
}
function AccountSettings({ profile, refreshProfile, signOut, dark, setDark, language, setLanguage, emergency, setEmergency, base, authOptions, signInMobile }) {
  const t = useLocale();
  const update = useMutation({ mutationFn: body => api('/api/auth/me', { method: 'PATCH', body }), onSuccess: refreshProfile });
  const sessions = useQuery({ queryKey: ['account-sessions', profile.id], queryFn: () => api('/api/auth/sessions') });
  const logoutAll = useMutation({ mutationFn: () => api('/api/auth/logout-all', { method: 'POST' }), onSuccess: () => signOut(true) });
  return <div className="settings-layout"><section className="card settings-card">
    <h1>{t("Account settings")}</h1>
    <div className="avatar large">{profile.photo_url ? <img src={profile.photo_url} alt="" /> : profile.name.slice(0, 1).toUpperCase()}</div>
    <form className="stack" onSubmit={e => { e.preventDefault(); const values = new FormData(e.currentTarget); update.mutate({ name: values.get('name'), language }); }}>
      <label>{t("Full name")}<input name="name" required minLength={2} maxLength={100} defaultValue={profile.name} /></label>
      <label>{t("Mobile number")}<input value={internationalPhone(profile.phone)} readOnly /></label>
      <Language value={language} onChange={setLanguage} />
      <label className="checkbox"><input type="checkbox" checked={dark} onChange={e => setDark(e.target.checked)} /> {t("Dark mode")}</label>
      <ErrorText error={update.error} />{update.isSuccess && <p className="notice" role="status">{t("Profile saved.")}</p>}
      <button className="btn primary" disabled={update.isPending}>{t("Save profile")}</button>
    </form>
    {profile.role === 'user' && <details><summary>{t("Emergency contact")}</summary>
      <form className="stack phone-change" onSubmit={e => { e.preventDefault(); setEmergency(new FormData(e.currentTarget).get('contact')); }}>
        <label>{t("Trusted contact mobile number")}<input type="tel" name="contact" pattern="[0-9]{10}" maxLength={10} defaultValue={emergency} /></label>
        <p>{t("Saved in this browser. During a trip, GoCity can open your dialer to call this contact.")}</p>
        <button className="btn secondary">{t("Save contact")}</button>
      </form>
    </details>}
  </section><section className="card settings-card">
    <h2>{t("Account security")}</h2>
    {authOptions.data?.mobile_auth === 'pilot' && <details>
      <summary>{t(profile.phone_verified ? 'Update verified mobile number' : 'Verify your mobile number')}</summary>
      <MobileForm flow="enroll" initialPhone={profile.phone} available={!!authOptions.data.mobile_sms_available}
        onVerified={refreshProfile} onSession={signInMobile} />
    </details>}
    {authOptions.isSuccess && authOptions.data.mobile_auth !== 'sms' && <>
      <EmailEnrollment profile={profile} refreshProfile={refreshProfile} options={authOptions} />
      <Link className="btn secondary sign-out" to={`${base}/settings/password`}><ShieldCheck size={18} /> {t("Change password")}</Link>
    </>}
    <h2>{t("Active sessions")}</h2>
    <ErrorText error={sessions.error || logoutAll.error} />
    {sessions.data?.length === 0 && <p className="muted">{t("No active sessions to show.")}</p>}
    {sessions.data?.map((item, index) => <div className="address-row" key={index}><span>{t(item.current ? 'This session' : 'Other session')}</span><small>{new Date(item.created_at).toLocaleString('en-IN', { dateStyle: 'short', timeStyle: 'short' })}</small></div>)}
    <div className="actions"><button className="btn secondary" onClick={signOut}><LogOut size={18} /> {t("Sign out")}</button><button className="btn secondary" onClick={() => logoutAll.mutate()} disabled={logoutAll.isPending}>{t("Sign out everywhere")}</button></div>
  </section></div>;
}

export default function App() {
  const [language, setLanguage] = usePreference('gocity-language', 'en');
  return <LocaleProvider language={language}>
    <Suspense fallback={<div className="session-loading" role="status"><Logo /></div>}>
      <AppRoutes language={language} setLanguage={setLanguage} />
    </Suspense>
  </LocaleProvider>;
}

function AppRoutes({ language, setLanguage }) {
  const t = useLocale();
  const client = useQueryClient();
  const navigate = useNavigate();
  const { pathname } = useLocation();
  const [role, setRole] = usePreference('gocity-role', 'user');
  const [dark, setDark] = usePreference('gocity-dark', false);
  const [token, updateToken] = useState(getToken);
  const [authLanding, setAuthLanding] = useState(null);
  const user = useQuery({ queryKey: ['session', token], enabled: !!token, retry: false, queryFn: () => api('/api/auth/me', { token }) });
  useEffect(() => { document.documentElement.dataset.theme = dark ? 'dark' : 'light'; }, [dark]);
  useEffect(() => { document.documentElement.lang = language; }, [language]);
  useEffect(() => {
    if (pathname === authLanding) setAuthLanding(null);
  }, [authLanding, pathname]);
  useEffect(() => {
    if (user.error && [401, 403].includes(user.error.status)) {
      setToken(null); updateToken(null); setAuthLanding(null); client.clear();
    }
  }, [client, user.error]);

  function signOut(alreadyRevoked) {
    const previous = getToken();
    setToken(null);
    updateToken(null);
    setAuthLanding(null);
    client.clear();
    navigate('/', { replace: true });
    if (previous && alreadyRevoked !== true) api('/api/auth/logout', { method: 'POST', token: previous }).catch(() => {});
  }
  function signIn(nextToken, account, remember, destination = homePath(account.role)) {
    client.clear();
    client.setQueryData(['session', nextToken], account);
    setToken(nextToken, remember);
    setAuthLanding(destination);
    updateToken(nextToken);
    if (account.role !== 'admin') setRole(account.role);
    if (account.language) setLanguage(account.language);
    navigate(destination, { replace: true });
  }
  const signInMobile = ({ access_token, user: account }) => signIn(access_token, account, false);
  async function completeRoleSignIn({ access_token: accessToken, user: account }) {
    const destination = account.role === 'driver' ? await driverSignInPath(accessToken) : homePath(account.role);
    signIn(accessToken, account, false, destination);
  }
  const protectedPage = /^\/(app|driver|admin)(\/|$)/.test(pathname) && pathname !== '/admin/login';

  if (pathname === '/share') return <SharedTrip />;
  if (token && user.isPending) return <div className="session-loading" role="status"><Logo /> {t("Loading your session…")}</div>;
  if (token && user.isError && ![401, 403].includes(user.error.status)) return <main className="session-loading"><Logo /><ErrorText error={user.error} /><button className="btn primary" onClick={() => user.refetch()}>{t("Retry")}</button><button className="btn secondary" onClick={signOut}>{t("Sign out")}</button></main>;
  if (user.data) {
    const base = homePath(user.data.role);
    if (!protectedPage || (pathname !== base && !pathname.startsWith(base + '/'))) return <Navigate to={authLanding ?? base} replace />;
    return <Routes><Route path={`${base}/*`} element={<Portal key={user.data.id} profile={user.data} dark={dark} setDark={setDark} language={language} setLanguage={setLanguage} signOut={signOut} signInMobile={signInMobile} refreshProfile={user.refetch} />} /></Routes>;
  }
  if (protectedPage) return <Navigate to={pathname.startsWith('/admin') ? '/admin/login' : '/'} replace />;
  if (pathname === '/') return <RoleSelectionPage language={language} setLanguage={setLanguage} />;
  const authPath = mobileAuthBasePath(pathname);
  return <SignInRoute key={authPath} pathname={authPath} {...{ role, language, navigate, signIn, signInMobile, completeRoleSignIn }} />;
}

function SignInRoute({ pathname, role, language, navigate, signIn, signInMobile, completeRoleSignIn }) {
  const t = useLocale();
  const location = useLocation();
  const auth = useAuthOptions();
  const selectedRole = roleForLoginPath(pathname);
  const back = () => navigate('/', { replace: Boolean(selectedRole) });
  const admin = pathname === '/admin/login';
  const mode = { '/login': 'login', '/register': 'register', '/otp': 'otp', '/forgot': 'forgot', '/admin/login': 'login' }[pathname];
  if (!selectedRole && !mode && pathname !== '/mobile-login') return <Navigate to="/" replace />;
  const mobileAvailable = auth.data?.mobile_sms_available === true;
  const availabilityStatus = auth.isFetching && !mobileAvailable ? <p role="status">{t('Loading sign-in options')}</p>
    : !mobileAvailable ? <>
      {auth.isError ? <ErrorText error={auth.error} /> : <p className="error" role="alert">
        {t(auth.data?.mobile_sms_error ?? 'SMS sign-in is currently unavailable. Contact GoCity support.')}
      </p>}
      <button type="button" className="text-btn" onClick={() => auth.refetch()}>{t('Retry')}</button>
    </> : undefined;
  if (selectedRole) {
    return <MobileAuth basePath={pathname} role={selectedRole} lockRole language={language} available={mobileAvailable}
      demo={auth.data?.mobile_demo} availabilityStatus={availabilityStatus}
      onBack={back} onSession={completeRoleSignIn} />;
  }
  if (auth.isPending) return <div className="session-loading" role="status"><Logo />{t('Loading sign-in options')}</div>;
  if (auth.isError) return <AuthLayout onBack={back}>
    <ErrorText error={auth.error} /><button className="btn primary" onClick={() => auth.refetch()}>{t('Retry')}</button>
  </AuthLayout>;

  const authMode = auth.data.mobile_auth;
  if (authMode === 'sms' && pathname !== '/login') return <Navigate to="/login" replace />;
  if (pathname === '/mobile-login' && authMode !== 'pilot') return <Navigate to="/login" replace />;
  if (authMode === 'sms' || pathname === '/mobile-login') {
    return <MobileAuth basePath={pathname} role={role} language={language} available={mobileAvailable}
      demo={auth.data.mobile_demo} availabilityStatus={availabilityStatus}
      onBack={authMode === 'pilot' ? () => navigate('/login') : back} onSession={completeRoleSignIn} />;
  }
  if (location.pathname !== pathname) return <Navigate to={pathname} replace />;
  return <LegacyAuth role={role} admin={admin} mode={mode} options={auth} changeMode={value => navigate('/' + value)}
    openMobile={authMode === 'pilot' ? () => navigate('/mobile-login') : undefined} onBack={back} onComplete={signIn} />;
}
