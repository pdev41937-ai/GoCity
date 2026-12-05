import React, { useEffect, useState } from 'react';
import { useLocale } from './locale';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Banknote, CarFront, Check, ClipboardCheck, Clock3, FileText, MapPin, Navigation, Package, Radio, ShieldCheck, Star, UsersRound } from 'lucide-react';
import { Link } from 'react-router-dom';
import { api, downloadFile, encodeFile, HOSTED_DEMO } from './api';
import { internationalPhone } from './auth/mobile';
import { deliveryVehicles, locate, money, rideVehicles, titleCase } from './brand';
import { BookingRoute, Empty, ErrorText, googleDirections, MapPreview, statusName, VehicleImage } from './Booking';
import { checkout } from './checkout';

const vehicleNames = [...rideVehicles, ...deliveryVehicles].map(v => v[0]);
const stages = ['Personal', 'Documents', 'Vehicle', 'Verification'];
const noDrivers = [];
const identityDocuments = [['pan', 'PAN card'], ['identity', 'Masked identity document'], ['licence', 'Driving licence']];
const vehicleDocuments = [['registration', 'Registration certificate'], ['insurance', 'Insurance'], ['puc', 'PUC certificate'], ['permit', 'Commercial permit (if applicable)'], ['vehicle-front', 'Vehicle front photo'], ['vehicle-rear', 'Vehicle rear photo']];

const dateTime = value => value ? new Date(value).toLocaleString('en-IN') : '—';
const subscriptionColumns = [['driver_id', 'Driver ID'], ['category', 'Vehicle'], ['starts_at', 'Starts', dateTime],
  ['expires_at', 'Expires', dateTime], ['status', 'Status', titleCase]];

function DriverSubscriptions({ driverId }) {
  const t = useLocale();
  const [requestId, setRequestId] = useState(() => crypto.randomUUID().replaceAll('-', ''));
  const query = useQuery({ queryKey: ['subscriptions', driverId], queryFn: () => api('/api/drivers/subscriptions'), refetchInterval: 5000 });
  const config = useQuery({ queryKey: ['payment-config'], queryFn: () => api('/api/payments/config') });
  const orders = useQuery({ queryKey: ['my-payments', driverId], queryFn: () => api('/api/payments'), refetchInterval: 5000 });
  const purchase = useMutation({
    mutationFn: async id => {
      const order = await api('/api/drivers/subscriptions/orders/' + id, { method: 'POST' });
      return { order, result: await checkout(order, 'GoCity Pro') };
    },
    onSettled: () => { query.refetch(); orders.refetch(); },
  });
  const plan = query.data;
  const lastOrder = purchase.data && orders.data?.find(order => order.id === purchase.data.order.id);
  const paid = lastOrder?.status === 'paid';
  const waiting = purchase.data?.result === 'verifying' && !paid;
  function pay() {
    const id = paid ? crypto.randomUUID().replaceAll('-', '') : requestId;
    if (paid) setRequestId(id);
    purchase.mutate(id);
  }
  return <section className="card settings-card wider stack">
    <h1>{t("Driver subscriptions")}</h1>
    <ErrorText error={query.error || config.error || orders.error || purchase.error} />
    {query.isPending && <div className="skeleton" aria-label={t("Loading subscriptions")} role="status" />}
    {plan && <>
      <p>{t("Current plan")} <strong>GoCity {titleCase(plan.plan)}</strong></p>
      <div className="metric-grid mini">
        <article className="card settings-card"><h2>GoCity Basic</h2><p>{t("Free · Unlimited rides")}</p><p>{t('{percent}% commission on eligible fares', { percent: plan.basic_bps / 100 })}</p></article>
        <article className="card settings-card stack"><h2>GoCity Pro</h2>
          {plan.pro_monthly_price ? <p>{t('{price} / month · {vehicle}', { price: money(plan.pro_monthly_price), vehicle: t(plan.category) })}</p> : <p>{t("Pro is unavailable for your vehicle.")}</p>}
          <p>{t("Zero commission on eligible fares, unlimited rides, advanced earnings reports and priority support.")}</p>
          {paid && <p className="notice" role="status">{t("Subscription payment verified")}</p>}
          {waiting && <p className="notice" role="status">{t("Waiting for payment verification")}</p>}
          {plan.pro_monthly_price && config.data?.enabled && <button className="btn primary" disabled={purchase.isPending || waiting} onClick={pay}>{plan.plan === 'pro' ? t("Renew Pro") : t("Buy Pro")}</button>}
          {config.data && !config.data.enabled && <p>{t("Online payments are currently unavailable.")}</p>}
        </article>
      </div>
      <DataTable rows={plan.history} columns={subscriptionColumns.slice(1)} title={t("Subscription history")} />
    </>}
  </section>;
}

export function Onboarding({ profile, state, refresh }) {
  const t = useLocale();
  const [step, setStep] = useState(0);
  const [details, setDetails] = useState({ city: state?.city || 'Ahmedabad', name: profile.name, role: state?.role || 'ride', vehicle_category: state?.vehicle_category || '', licence_number: '', vehicle_number: '', rc_number: '', insurance_number: '' });
  const [consent, setConsent] = useState(false);
  const [fileError, setFileError] = useState('');
  const upload = useMutation({
    mutationFn: async ({ kind, file }) => api('/api/drivers/documents/' + kind, { method: 'PUT', body: await encodeFile(file, !kind.startsWith('vehicle-')) }),
    onSuccess: refresh,
  });
  const submit = useMutation({ mutationFn: async () => {
    if (details.name !== profile.name) await api('/api/auth/me', { method: 'PATCH', body: { name: details.name } });
    return api('/api/drivers/onboarding', { method: 'POST', body: details });
  }, onSuccess: refresh });
  const status = submit.data?.document_status || state?.document_status;
  function field(label, key, attributes = {}) {
    return <label>{t(label)}<input {...attributes} value={details[key]} onChange={e => setDetails({ ...details, [key]: e.target.value })} /></label>;
  }
  function files(items) {
    return <div className="document-list">{items.map(([kind, label]) => {
      const file = state?.documents?.find(item => item.kind === kind);
      return <div className="document-row" key={kind}><span className="document-label"><FileText size={18} /><strong>{t(label)}</strong></span>
        <span className={`tag ${file ? status : ''}`}>{t(file ? titleCase(status === 'not_uploaded' ? 'uploaded' : status) : 'Not uploaded')}</span>
        <label className="document-input">{t(upload.isPending && upload.variables?.kind === kind ? 'Uploading…' : file ? 'Replace file' : 'Upload file')}
          <input type="file" aria-label={t('Upload {document}', { document: t(label) })} disabled={upload.isPending} accept={kind.startsWith('vehicle-') ? 'image/jpeg,image/png' : 'image/jpeg,image/png,application/pdf'} onChange={event => {
            const picked = event.target.files?.[0]; event.target.value = ''; if (picked) { setFileError(''); upload.mutate({ kind, file: picked }); }
          }} /></label>
        {file && <button type="button" className="text-btn" onClick={() => downloadFile(file.id, kind).catch(error => setFileError(error.message))}>{t("Download")}</button>}
      </div>;
    })}</div>;
  }
  return <section className="card settings-card">
    <div className="section-heading"><h1>{t("Driver registration")}</h1>{status && <span className={`tag ${status}`}>{t(titleCase(status))}</span>}</div>
    <p className="muted">{t("Submit your details for manual verification.")}</p>
    <ol className="steps">{stages.map((name, index) => <li key={name} className={index <= step ? 'current' : ''} aria-current={index === step ? 'step' : undefined}><span>{step > index ? <Check size={13} /> : index + 1}</span>{t(name)}</li>)}</ol>
    {submit.isSuccess ? <p className="notice" role="status">{t("Submitted for review. You can follow the result on your dashboard.")}</p> : <form className="stack" onSubmit={e => { e.preventDefault(); step < 3 ? setStep(step + 1) : submit.mutate(); }}>
      {step === 0 && <>{field('Full name', 'name', { required: true, minLength: 2, maxLength: 100 })}<label>{t("Mobile number")}<input value={profile.phone} readOnly /></label>{field('City', 'city', { required: true, minLength: 2, maxLength: 100 })}<label>{t("Service mode")}<select value={details.role} onChange={e => setDetails({ ...details, role: e.target.value })}><option value="ride">{t("Ride")}</option><option value="delivery">{t("Delivery")}</option></select></label></>}
      {step === 1 && <>{files(identityDocuments)}{field('Driving licence number', 'licence_number', { required: true, maxLength: 50 })}</>}
      {step === 2 && <><label>{t("Vehicle category")}<select required value={t(details.vehicle_category)} onChange={e => setDetails({ ...details, vehicle_category: e.target.value })}><option value="">{t("Choose a category")}</option>{(details.role === 'delivery' ? deliveryVehicles : rideVehicles).map(([name]) => <option key={name} value={name}>{t(name)}</option>)}</select></label>{field('Registration number', 'vehicle_number', { required: true, maxLength: 30 })}{field('Registration certificate reference', 'rc_number', { required: true, maxLength: 50 })}{field('Insurance reference', 'insurance_number', { required: true, maxLength: 50 })}{files(vehicleDocuments)}</>}
      {step === 3 && <><dl className="detail-list"><div><dt>{t("Applicant")}</dt><dd>{details.name}</dd></div><div><dt>{t("Service")}</dt><dd>{t(titleCase(details.role))}</dd></div><div><dt>{t("Vehicle")}</dt><dd>{t(details.vehicle_category)} · {details.vehicle_number}</dd></div></dl><label className="checkbox"><input type="checkbox" required checked={consent} onChange={e => setConsent(e.target.checked)} /> {t("I consent to a GoCity administrator reviewing these details.")}</label></>}
      <ErrorText error={submit.error || upload.error || fileError} /><div className="actions">{step > 0 && <button className="btn secondary" type="button" onClick={() => setStep(step - 1)}>{t("Previous")}</button>}<button className="btn primary" disabled={submit.isPending || upload.isPending}>{submit.isPending ? t('Submitting…') : step === 3 ? t("Submit for verification") : t("Continue")}</button></div>
    </form>}
  </section>;
}

export function DriverDashboard({ profile, dark, page }) {
  const t = useLocale();
  const query = useQuery({ queryKey: ['driver-state', profile.id], queryFn: () => api('/api/drivers/me'), refetchInterval: 5000 });
  const [location, setLocation] = useState(null);
  const [gpsError, setGpsError] = useState('');
  const [code, setCode] = useState('');
  const [proof, setProof] = useState(null);
  const [now, setNow] = useState(Date.now);
  const state = query.data;

  const mutation = useMutation({
    mutationFn: async ({ path, method, body, file }) => api(path, { method, body: file ? { ...body, proof_photo: await encodeFile(file) } : body }),
    onSuccess: () => { setCode(''); setProof(null); query.refetch(); },
    onError: () => query.refetch(),
  });
  useEffect(() => {
    if (!state?.offers?.length) return;
    const timer = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, [state?.offers?.length]);

  async function goOnline() {
    setGpsError('');
    try {
      const coordinates = state.is_online ? [state.longitude, state.latitude] : await locate();
      setLocation(coordinates);
      mutation.mutate({ path: '/api/drivers/location', method: 'PATCH', body: { latitude: coordinates[1], longitude: coordinates[0], is_online: !state.is_online } });
    } catch (error) { setGpsError(error.message); }
  }

  useEffect(() => {
    if (!state?.is_online || !navigator.geolocation) return;
    const id = navigator.geolocation.watchPosition(({ coords }) => {
      setLocation([coords.longitude, coords.latitude]);
      api('/api/drivers/location', { method: 'PATCH', body: { latitude: coords.latitude, longitude: coords.longitude } }).then(() => setGpsError('')).catch(error => setGpsError(error.message));
    }, error => setGpsError(error.code === 1 ? 'Allow location access in your browser to receive requests.' : 'GPS location is unavailable.'), { enableHighAccuracy: true, maximumAge: 15000, timeout: 15000 });
    const refreshLocation = setInterval(() => {
      locate().then(coords => api('/api/drivers/location', { method: 'PATCH', body: { latitude: coords[1], longitude: coords[0] } })).catch(error => setGpsError(error.message));
    }, 30000);
    return () => { navigator.geolocation.clearWatch(id); clearInterval(refreshLocation); };
  }, [state?.is_online]);

  if (query.isPending) return <div className="skeleton" role="status" aria-label={t("Loading driver dashboard")} />;
  if (query.isError) return <><ErrorText error={query.error} /><button className="btn secondary" onClick={() => query.refetch()}>{t("Retry")}</button></>;
  if (page === 'onboarding') return <Onboarding profile={profile} state={state} refresh={query.refetch} />;
  if (page === 'subscriptions') return <DriverSubscriptions driverId={profile.id} />;

  const active = state.active_booking;
  const completed = state.history?.filter(item => item.status === 'completed' || item.status === 'delivered') || [];
  const day = new Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Kolkata', dateStyle: 'short' });
  const today = completed.filter(item => item.completed_at && day.format(new Date(item.completed_at)) === day.format(new Date()));
  const earnings = rows => rows.reduce((sum, item) => sum + (item.commission?.driver_payout ?? 0), 0);
  const displayedOffers = (state.offers || []).filter(offer => Date.parse(offer.expires_at) > now);
  const endpoints = {
    accepted: ['arriving', 'Head to pickup'], arriving: ['arrived', 'Confirm arrival'],
    in_progress: ['complete', 'Complete ride'], package_picked_up: ['out-for-delivery', 'Start delivery'],
  };
  function act(reference, action, body, file) {
    mutation.mutate({ path: `/api/bookings/${reference}/${action}`, method: 'POST', body, file });
  }

  if (page === 'earnings' || page === 'trips') return <section className="card settings-card wider">
    <h1>{page === 'earnings' ? t("Earnings") : t("Trip history")}</h1>
    {page === 'earnings' && <>
      <div className="metric-grid mini"><Metric icon={Banknote} name="Today’s eligible payout" value={money(earnings(today))} />
        {state.plan === 'pro' && [7, 30].map(days => <Metric key={days} icon={Banknote} name={`Last ${days} days`} value={money(earnings(completed.filter(b => Date.now() - Date.parse(b.completed_at || '') < days * 864e5)))} />)}
      </div>
      <p className="muted">{t("Payout estimates use the commission recorded at acceptance. Earlier trips without a recorded commission have no payout estimate.")}</p>
    </>}
    <DataTable rows={page === 'earnings' ? completed.map(row => ({ ...row, ...row.commission, fee: row.commission?.commission })) : state.history || []}
      columns={page === 'earnings' ? [...bookingColumns, ...earningsColumns] : bookingColumns} title={t("Trips")} />
  </section>;

  return <>
    <div className="section-heading dashboard-heading"><div><h1>{t("Driver dashboard")}</h1><p>{t("Manage availability and active bookings.")}</p></div><button aria-pressed={!!state.is_online} className={state.is_online ? 'btn online' : 'btn secondary'} disabled={HOSTED_DEMO || mutation.isPending || (!state.is_online && state.document_status !== 'approved')} onClick={goOnline}><Radio size={17} /> {HOSTED_DEMO ? t('Dispatch is disabled in the demo') : state.is_online ? t("Online") : t("Go online")}</button></div>
    <div className="metric-grid mini"><Metric icon={Banknote} name="Today’s earnings" value={money(earnings(today))} /><Metric icon={Check} name="Completed trips" value={completed.length} /><Metric icon={Star} name="Rating" value={state.rating ?? '—'} /><Metric icon={Navigation} name={t("Service")} value={titleCase(state.role) || '—'} /></div>
    <ErrorText error={gpsError || mutation.error} />
    <div className="driver-layout">
      <MapPreview location={location || (state.latitude != null ? [state.longitude, state.latitude] : null)} route={active?.route} dark={dark} onLocate={async () => { try { setLocation(await locate()); setGpsError(''); } catch (error) { setGpsError(error.message); } }} />
      <section className="card driver-work">
        {state.document_status !== 'approved' && <><div className="tracking-icon"><ShieldCheck /></div><h2>{t("Driver verification")}</h2><p className="muted">{state.document_status === 'pending' ? 'Your application is awaiting manual review.' : 'Complete your registration to receive booking requests.'}</p><Link className="btn primary" to="/driver/onboarding">{state.document_status === 'pending' ? 'View application' : 'Complete registration'}</Link></>}
        {state.document_status === 'approved' && (active ? <>
          <div className="section-heading"><h2>{t("Active booking")}</h2><span className="tag approved">{t(statusName(active.status))}</span></div>
          <BookingRoute booking={active} /><p><strong>{money(active.price)}</strong> · {t(titleCase(active.payment))}</p>
          {active.customer && <p>{active.customer.name} · <a href={`tel:${internationalPhone(active.customer.phone)}`}>{t("Call customer")}</a></p>}
          {active.package && <p>{active.package.package_type} · {active.package.weight_kg} kg{active.notes && <> · {active.notes}</>}</p>}
          {active.package_photo && <button className="text-btn" onClick={() => downloadFile(active.package_photo, 'package-photo').catch(error => setGpsError(error.message))}>{t("Download package photo")}</button>}
          {active.route?.pickup_coordinates && (active.route.provider === 'Google Maps'
            ? <a className="btn secondary wide" href={googleDirections(['accepted', 'arriving', 'arrived'].includes(active.status) ? active.pickup : active.dropoff)} target="_blank" rel="noreferrer"><Navigation size={16} /> {t("Navigate in Google Maps")}</a>
            : <a className="btn secondary wide" href={`https://www.openstreetmap.org/?mlat=${active.route.pickup_coordinates[1]}&mlon=${active.route.pickup_coordinates[0]}#map=17/${active.route.pickup_coordinates[1]}/${active.route.pickup_coordinates[0]}`} target="_blank" rel="noreferrer"><Navigation size={16} /> {t("Open pickup map")}</a>)}
          {endpoints[active.status] && <button className="btn primary wide" disabled={mutation.isPending} onClick={() => act(active.id, endpoints[active.status][0])}>{t(endpoints[active.status][1])}</button>}
          {['arrived', 'out_for_delivery'].includes(active.status) && <form className="stack" onSubmit={e => { e.preventDefault(); act(active.id, active.status === 'arrived' ? 'verify-start' : 'complete', { otp: code }, proof); }}><label>{active.status === 'arrived' ? t("Pickup code") : t("Delivery confirmation code")}<input required inputMode="numeric" pattern="[0-9]{4}" maxLength={4} value={code} onChange={e => setCode(e.target.value)} /></label>
            {active.status === 'out_for_delivery' && <label>{t("Proof of delivery photo")}<input type="file" accept="image/jpeg,image/png" required onChange={e => setProof(e.target.files?.[0] || null)} /></label>}
            <button className="btn primary" disabled={mutation.isPending}>{active.status === 'arrived' ? t("Verify and start") : t("Confirm delivery")}</button></form>}
        </> : <>
          <h2>{t("Booking requests")}</h2>
          {!displayedOffers.length && <Empty title={state.is_online ? t("No nearby requests") : t("You are offline")}>{state.is_online ? 'Eligible requests appear here automatically.' : 'Go online to receive nearby requests.'}</Empty>}
          {displayedOffers.map(offer => <article className="offer" key={offer.id}><div className="section-heading"><strong>{t('{service} request', { service: t(titleCase(offer.service)) })}</strong><b>{money(offer.price)}</b></div><BookingRoute booking={offer} /><small>{offer.pickup_km != null && t('{distance} km to pickup', { distance: offer.pickup_km })}{offer.route?.distance_km && ` · ${t('{distance} km', { distance: offer.route.distance_km })}`} · {t('{seconds}s left', { seconds: Math.max(0, Math.ceil((Date.parse(offer.expires_at) - now) / 1000)) })}</small><div className="actions"><button className="btn secondary" disabled={mutation.isPending} onClick={() => act(offer.id, 'decline')}>{t("Decline")}</button><button className="btn primary" disabled={mutation.isPending} onClick={() => act(offer.id, 'accept')}>{t("Accept booking")}</button></div></article>)}
        </>)}
      </section>
    </div>
  </>;
}

function Metric({ icon: Icon, name, value }) {
  const t = useLocale();
  return <article className="metric card"><span className="metric-icon"><Icon size={19} /></span><span>{t(name)}</span><strong>{value}</strong></article>;
}

const bookingColumns = [['id', 'Booking'], ['service', 'Service', titleCase], ['option', 'Vehicle'], ['status', 'Status', statusName], ['price', 'Fare', money]];
const earningsColumns = [['fee', 'Commission', money], ['driver_payout', 'Driver payout', money]];
const userColumns = [['name', 'Name'], ['phone', 'Mobile'], ['role', 'Role', titleCase], ['verified', 'Verified', value => value ? 'Yes' : 'Pending']];
const driverColumns = [['user_id', 'Driver ID'], ['city', 'City'], ['vehicle_category', 'Vehicle'], ['document_status', 'Status', titleCase], ['is_online', 'Online', value => value ? 'Yes' : 'Offline']];
const fareColumns = [['category', 'Category'], ['base_fare', 'Base fare', money], ['included_km', 'Included km'], ['per_km', 'Rate per additional km', money]];
const ticketColumns = [['id', 'Ticket'], ['user_id', 'Account'], ['subject', 'Subject'], ['priority', 'Priority', value => value ? 'Pro' : 'Standard'], ['status', 'Status', titleCase]];
const auditColumns = [['actor_id', 'Account'], ['action', 'Action'], ['details', 'Details'], ['created', 'Time', value => new Date(value).toLocaleString('en-IN')]];
const paymentColumns = [['booking_reference', 'Booking'], ['category', 'Subscription vehicle'], ['mode', 'Environment', titleCase],
  ['status', 'Status', titleCase], ['amount_paise', 'Amount', value => money(value / 100)], ['paid_at', 'Paid at', dateTime]];
const refundColumns = [['booking_reference', 'Booking'], ['status', 'Status', titleCase], ['amount_paise', 'Amount', value => money(value / 100)], ['created_at', 'Requested at', dateTime]];

function RevenueReport({ report, submitRefund, busy }) {
  const t = useLocale();
  const [selected, setSelected] = useState(null);
  if (!report) return <div className="skeleton" role="status" aria-label={t("Loading revenue report")} />;
  return <div className="stack">
    <div className="metric-grid admin-metrics">
      <Metric icon={Banknote} name="Commission on completed bookings" value={money(report.earned_commission)} />
      {report.totals.filter(row => ['paid', 'refunded'].includes(row.status)).map(row =>
        <Metric key={`${row.mode}-${row.status}-${row.subscription}`} icon={Banknote}
          name={`${titleCase(row.mode)} ${row.subscription ? 'subscriptions' : 'bookings'} · ${row.status}`} value={money(row.amount_paise / 100)} />)}
    </div>
    {selected && <section className="card table-card stack">
      <p>{t('Refund {amount} for booking {reference}?', { amount: money(selected.amount_paise / 100), reference: selected.booking_reference })}</p>
      <div className="inline-actions"><button className="btn primary" disabled={busy} onClick={() => submitRefund(selected.id, () => setSelected(null))}>{t("Confirm refund")}</button>
        <button className="btn secondary" disabled={busy} onClick={() => setSelected(null)}>{t("Back")}</button></div>
    </section>}
    <section className="card table-card"><DataTable title={t("Payment orders")} columns={paymentColumns} rows={report.payments}
      actions={row => row.booking_reference && row.status === 'paid' && !report.refunds.some(refund => refund.order_id === row.id && refund.status !== 'requested') &&
        <button className="btn secondary" onClick={() => setSelected(row)}>{t("Refund payment")}</button>} /></section>
    <section className="card table-card"><DataTable title={t("Refund history")} columns={refundColumns} rows={report.refunds} /></section>
  </div>;
}

function DataTable({ title, columns, rows, actions, limit = 7 }) {
  const t = useLocale();
  const [search, setSearch] = useState('');
  const [sort, setSort] = useState(null);
  const [page, setPage] = useState(0);
  const filtered = rows.filter(row => columns.some(([key]) => String(row[key] ?? '').toLowerCase().includes(search.toLowerCase())));
  if (sort) filtered.sort((a, b) => String(a[sort.key] ?? '').localeCompare(String(b[sort.key] ?? ''), undefined, { numeric: true }) * sort.direction);
  const last = Math.max(0, Math.ceil(filtered.length / limit) - 1);
  const shownPage = Math.min(page, last);
  return <section className="data-section">
    <div className="section-heading"><h2>{t(title)}</h2><input aria-label={t('Search {title}', { title: t(title).toLowerCase() })} className="table-search" placeholder={t("Search")} value={search} onChange={e => { setSearch(e.target.value); setPage(0); }} /></div>
    {filtered.length ? <><div className="table-scroll"><table><thead><tr>{columns.map(([key, label]) => <th key={key} scope="col" aria-sort={sort?.key === key ? sort.direction === 1 ? 'ascending' : 'descending' : undefined}><button onClick={() => setSort({ key, direction: sort?.key === key ? -sort.direction : 1 })}>{t(label)}</button></th>)}{actions && <th scope="col">{t("Actions")}</th>}</tr></thead>
      <tbody>{filtered.slice(shownPage * limit, shownPage * limit + limit).map(row => <tr key={row.id ?? row.user_id ?? row.category}>{columns.map(([key, , display]) => <td key={key}>{row[key] == null ? '—' : display ? t(display(row[key])) : ['category', 'option', 'vehicle_category'].includes(key) ? t(row[key]) : row[key]}</td>)}{actions && <td>{actions(row)}</td>}</tr>)}</tbody></table></div>
      {last > 0 && <div className="pager"><button className="btn secondary" disabled={!shownPage} onClick={() => setPage(shownPage - 1)}>{t("Previous")}</button><span>{shownPage + 1} / {last + 1}</span><button className="btn secondary" disabled={shownPage === last} onClick={() => setPage(shownPage + 1)}>{t("Next")}</button></div>}</> : <Empty title={search ? 'No matching records' : t("No records yet")} />}
  </section>;
}

export function AdminDashboard({ page, dark }) {
  const t = useLocale();
  const client = useQueryClient();
  const fetchList = endpoint => ({
    queryKey: ['admin', endpoint], queryFn: () => api(endpoint), refetchInterval: endpoint.endsWith('available') ? 13000 : false,
  });
  const userQuery = useQuery(fetchList('/api/admin/users'));
  const driverQuery = useQuery(fetchList('/api/admin/drivers'));
  const bookingQuery = useQuery(fetchList('/api/admin/bookings'));
  const mapQuery = useQuery({ ...fetchList('/api/drivers/available'), enabled: page === 'home' });
  const fareQuery = useQuery({ ...fetchList('/api/fares'), enabled: page === 'fares' });
  const ticketQuery = useQuery({ ...fetchList('/api/admin/support'), enabled: page === 'support' });
  const auditQuery = useQuery({ ...fetchList('/api/admin/audit'), enabled: page === 'audit' });
  const subscriptionQuery = useQuery({ ...fetchList('/api/admin/subscriptions'), enabled: page === 'subscriptions' });
  const revenueQuery = useQuery({ ...fetchList('/api/admin/payments'), enabled: page === 'revenue' });
  const [fareCategory, setFareCategory] = useState(vehicleNames[0]);
  const [reviewError, setReviewError] = useState('');
  const mutation = useMutation({ mutationFn: ({ path, method, body }) => api(path, { method, body }), onSuccess: () => client.invalidateQueries({ queryKey: ['admin'] }) });

  const users = userQuery.data || [];
  const drivers = driverQuery.data || [];
  const bookings = bookingQuery.data || [];
  const verification = drivers.filter(row => row.document_status === 'pending');
  const active = bookings.filter(row => !['completed', 'delivered', 'cancelled', 'expired', 'no_driver_available'].includes(row.status));
  const errors = userQuery.error || driverQuery.error || bookingQuery.error || fareQuery.error || ticketQuery.error || auditQuery.error ||
    subscriptionQuery.error || revenueQuery.error;
  const review = row => <div className="stack">
    {!!row.documents?.length && <details><summary>{t('Documents ({count})', { count: row.documents.length })}</summary><div className="document-links">{row.documents.map(file => <button type="button" className="text-btn" key={file.id} onClick={() => { setReviewError(''); downloadFile(file.id, file.kind).catch(error => setReviewError(error.message)); }}>{titleCase(file.kind.replaceAll('-', ' '))}</button>)}</div></details>}
    <div className="inline-actions">{['approved', 'rejected'].filter(status => status !== row.document_status).map(status => <button disabled={mutation.isPending} className={status === 'approved' ? 'btn primary' : 'btn secondary'} key={status} onClick={() => mutation.mutate({ path: `/api/admin/drivers/${row.user_id}/verification?status=${status}`, method: 'POST' })}>{t(status === 'approved' ? 'Approve' : 'Reject')}</button>)}</div>
  </div>;
  const dayFormat = new Intl.DateTimeFormat('en-IN', { weekday: 'short', timeZone: 'Asia/Kolkata' });
  const week = Array.from({ length: 7 }, (_, i) => Date.now() - (6 - i) * 864e5).map(day => {
    const date = new Date(day).toLocaleDateString('en-CA', { timeZone: 'Asia/Kolkata' });
    return { name: dayFormat.format(day), total: bookings.filter(row => new Date(row.created).toLocaleDateString('en-CA', { timeZone: 'Asia/Kolkata' }) === date).length };
  });
  const units = Math.max(1, ...week.map(row => row.total));

  if (userQuery.isPending || driverQuery.isPending || bookingQuery.isPending) return <div className="skeleton" role="status" aria-label={t("Loading operations data")} />;
  if (errors) return <><ErrorText error={errors} /><button className="btn secondary" onClick={() => client.invalidateQueries({ queryKey: ['admin'] })}>{t("Retry")}</button></>;
  const names = { home: 'Operations overview', users: 'Users', drivers: 'Drivers', verification: 'Document verification', rides: 'Live rides', deliveries: 'Deliveries', vehicles: 'Vehicle categories', fares: 'Fare management', audit: 'Audit log', support: 'Support tickets', subscriptions: 'Subscriptions and commission', revenue: 'Revenue and refunds', bookings: 'Booking history' };
  return <>
    <div className="dashboard-heading"><h1>{t(names[page])}</h1><p>{t(page === 'home' ? 'Monitor bookings, driver availability and verification.' : 'GoCity operations')}</p></div>
    <ErrorText error={mutation.error || reviewError} />
    {page === 'home' && <>
      <div className="metric-grid admin-metrics"><Metric icon={UsersRound} name="Total users" value={users.filter(row => row.role === 'user').length} /><Metric icon={Radio} name={t("Online drivers")} value={drivers.filter(row => row.is_online).length} /><Metric icon={CarFront} name="Active rides" value={active.filter(row => row.service === 'ride').length} /><Metric icon={Package} name="Active deliveries" value={active.filter(row => row.service === 'delivery').length} /><Metric icon={ClipboardCheck} name="Pending verification" value={verification.length} /><Metric icon={Banknote} name="Completed booking value" value={money(bookings.filter(row => ['completed', 'delivered'].includes(row.status)).reduce((sum, row) => sum + row.price, 0))} /></div>
      <div className="admin-visuals">
        <section className="card chart"><h2>{t("Bookings this week")}</h2><p className="muted">{t("Last seven days")}</p><div className="bar-chart">{week.map(({ name, total }) => <div key={name}><strong>{total}</strong><span style={{ height: `${Math.max(2, total / units * 106)}px` }} /><small>{name}</small></div>)}</div></section>
        <div className="admin-map"><MapPreview drivers={mapQuery.data || noDrivers} dark={dark} label={t("Live driver map")} /><ErrorText error={mapQuery.error} /></div>
      </div>
      <section className="card table-card"><DataTable title={t("Recent bookings")} columns={bookingColumns} rows={bookings} limit={5} /></section>
      <section className="card table-card"><DataTable title={t("Pending reviews")} columns={driverColumns} rows={verification} actions={review} /></section>
    </>}
    {page === 'users' && <section className="card table-card"><DataTable title={t("Accounts")} columns={userColumns} rows={users} /></section>}
    {['drivers', 'verification'].includes(page) && <section className="card table-card"><DataTable title={page === 'drivers' ? 'Driver accounts' : t("Pending reviews")} columns={driverColumns} rows={page === 'drivers' ? drivers : verification} actions={review} /></section>}
    {['rides', 'deliveries'].includes(page) && <section className="card table-card"><DataTable title={names[page]} columns={bookingColumns} rows={(page === 'rides' ? active : bookings).filter(row => row.service === (page === 'rides' ? 'ride' : 'delivery'))} /></section>}
    {page === 'bookings' && <section className="card table-card"><DataTable title={t("All bookings")} columns={bookingColumns}
      rows={bookings} actions={row => ['scheduled', 'requested', 'matching', 'accepted', 'arriving', 'arrived'].includes(row.status) &&
        <details><summary>{t("Cancel booking")}</summary><button className="btn secondary" disabled={mutation.isPending}
          onClick={() => mutation.mutate({ path: '/api/bookings/' + row.id + '/cancel', method: 'PATCH' })}>{t("Confirm cancellation")}</button></details>} /></section>}
    {page === 'subscriptions' && subscriptionQuery.data && <div className="stack">
      <form className="card table-card stack" key={subscriptionQuery.data.basic_bps} onSubmit={event => {
        event.preventDefault();
        const percent = Number(new FormData(event.currentTarget).get('commission'));
        mutation.mutate({ path: '/api/admin/commission/' + Math.round(percent * 100), method: 'PUT' });
      }}>
        <label>{t("Basic commission (%)")}<input name="commission" type="number" min="0" max="100" step="0.01" required defaultValue={subscriptionQuery.data.basic_bps / 100} /></label>
        <button className="btn primary" disabled={mutation.isPending}>{t("Save commission")}</button>
      </form>
      <section className="card table-card"><DataTable title={t("Subscription history")} columns={subscriptionColumns}
        rows={subscriptionQuery.data.subscriptions} actions={row => ['active', 'scheduled'].includes(row.status) &&
          <details><summary>{t('Revoke Pro access')}</summary>
            <form className="stack" onSubmit={event => {
              event.preventDefault();
              const reason = new FormData(event.currentTarget).get('reason');
              mutation.mutate({ path: '/api/admin/subscriptions/' + row.id + '/revoke', method: 'POST', body: { reason } });
            }}>
              <label>{t('Reason')}<input name="reason" required minLength={5} maxLength={250} /></label>
              <button className="btn secondary" disabled={mutation.isPending}>{t('Confirm revocation')}</button>
            </form>
          </details>} /></section>
    </div>}
    {page === 'revenue' && <RevenueReport report={revenueQuery.data} busy={mutation.isPending}
      submitRefund={(id, onSuccess) => mutation.mutate({ path: '/api/admin/refunds/' + id, method: 'POST' }, { onSuccess })} />}
    {page === 'vehicles' && <div className="vehicle-gallery">{vehicleNames.map(name => <article key={name} className="card"><VehicleImage name={name} /><strong>{t(name)}</strong></article>)}</div>}
    {page === 'support' && <section className="card table-card">{ticketQuery.isPending ? <div className="skeleton" role="status" aria-label={t("Loading tickets")} /> : <DataTable title={t("Support tickets")} columns={ticketColumns} rows={ticketQuery.data || []} actions={row => <div className="stack"><details><summary>{t("Read message")}</summary><p className="ticket-message">{row.message}</p></details>{row.status === 'open' && <button className="btn secondary" onClick={() => mutation.mutate({ path: '/api/admin/support/' + row.id, method: 'PATCH' })} disabled={mutation.isPending}>{t("Resolve")}</button>}</div>} />}</section>}
    {page === 'audit' && <section className="card table-card">{auditQuery.isPending ? <div className="skeleton" role="status" aria-label={t("Loading audit log")} /> : <DataTable title={t("Recent activity")} columns={auditColumns} rows={auditQuery.data || []} />}</section>}
    {page === 'fares' && <div className="admin-visuals">
      <form className="card table-card stack" key={fareCategory + (fareQuery.dataUpdatedAt || '')} onSubmit={e => { e.preventDefault(); const values = new FormData(e.currentTarget); mutation.mutate({ path: '/api/admin/fares', method: 'PUT', body: { category: fareCategory, base_fare: Number(values.get('base')), per_km: Number(values.get('rate')), included_km: Number(values.get('included')) } }); }}>
        <h2>{t("Edit pricing")}</h2><label>{t("Vehicle category")}<select value={fareCategory} onChange={e => setFareCategory(e.target.value)}>{vehicleNames.map(name => <option key={name} value={name}>{t(name)}</option>)}</select></label>
        <label>{t("Base fare (₹)")}<input name="base" type="number" min="0.01" step="0.01" required defaultValue={fareQuery.data?.find(row => row.category === fareCategory)?.base_fare} /></label>
        <label>{t("Included distance (km)")}<input name="included" type="number" min="0" step="any" required defaultValue={fareQuery.data?.find(row => row.category === fareCategory)?.included_km ?? 0} /></label>
        <label>{t("Rate per additional km (₹)")}<input name="rate" type="number" min="0" step="0.01" required defaultValue={fareQuery.data?.find(row => row.category === fareCategory)?.per_km} /></label>
        <button className="btn primary" disabled={mutation.isPending}>{t("Save fare")}</button>{mutation.isSuccess && <p className="notice" role="status">{t("Fare saved.")}</p>}
      </form><section className="card table-card"><DataTable title={t("Current fares")} columns={fareColumns} rows={fareQuery.data || []} /></section>
    </div>}
  </>;
}
