import React, { lazy, Suspense, useState } from 'react';
import { useLocale } from './locale';
import { useMutation, useQuery } from '@tanstack/react-query';
import { Banknote, CarFront, Check, ChevronLeft, CircleDot, Clock3, Compass, Crosshair, House, MapPin, Package, Route, ShieldCheck, Wallet } from 'lucide-react';
import { Link, useNavigate } from 'react-router-dom';
import { api, encodeFile, HOSTED_DEMO } from './api';
import { internationalPhone } from './auth/mobile';
import { deliveryVehicles, locate, money, rideVehicles, titleCase, vehicleImage } from './brand';
import { checkout } from './checkout';

const InteractiveMap = lazy(() => import('./MapPreview'));
export function MapPreview(props) {
  const t = useLocale();
  if (props.route?.provider === 'Google Maps') {
    return <section className="card settings-card"><h2>Google Maps</h2>
      <a className="btn secondary" href={googleDirections(props.route.dropoff, props.route.pickup)} target="_blank" rel="noreferrer">{t("View route in Google Maps")}</a>
    </section>;
  }
  return <Suspense fallback={<div className="map-wrap skeleton" role="status" aria-label={t("Loading map")} />}><InteractiveMap {...props} /></Suspense>;
}

export function googleDirections(destination, origin) {
  const params = new URLSearchParams({ api: '1', destination, travelmode: 'driving', dir_action: 'navigate' });
  if (origin) params.set('origin', origin);
  return 'https://www.google.com/maps/dir/?' + params;
}

const noDrivers = [];
const activeStates = ['scheduled', 'requested', 'matching', 'accepted', 'arriving', 'arrived', 'in_progress', 'package_picked_up', 'out_for_delivery'];
export const statusName = status => ({ requested: 'Searching for a driver', matching: 'Searching for a driver', accepted: 'Driver assigned', arriving: 'Driver is arriving', arrived: 'Driver has arrived', in_progress: 'In progress', completed: 'Completed' }[status] || titleCase(status));
export const isActive = booking => activeStates.includes(booking.status);

export function ErrorText({ error }) {
  const t = useLocale();
  return error && <p className="error" role="alert">{t(error.message || error)}</p>;
}
export function Empty({ title, children }) {
  const t = useLocale();
  return <div className="empty"><strong>{t(title)}</strong>{children && <p>{t(children)}</p>}</div>;
}
export function VehicleImage({ name }) {
  const t = useLocale();
  const src = vehicleImage(name);
  return src && <img className="vehicle-image" src={src} alt={t(name)} loading="lazy" />;
}
export function BookingRoute({ booking }) {
  return <div className="booking-route"><span><CircleDot size={17} /> {booking.pickup}</span><span><MapPin size={17} /> {booking.dropoff}</span></div>;
}

export function FareBreakdown({ fare }) {
  const t = useLocale();
  if (!fare) return null;
  return <dl className="fare-breakdown">
    <div><dt>{t('Base fare · first {distance} km', { distance: fare.included_km })}</dt><dd>{money(fare.base_fare)}</dd></div>
    <div><dt>{t('{distance} additional km × {rate}/km', { distance: fare.additional_km, rate: money(fare.per_km) })}</dt><dd>{money(fare.distance_fare)}</dd></div>
    <div><dt>{t("Total fare")}</dt><dd>{money(fare.total)}</dd></div>
  </dl>;
}

const deliverySteps = ['Route', 'Contacts', 'Package', 'Vehicle & fare'];
export function BookingPage({ kind, home, dark, addresses }) {
  const t = useLocale();
  const delivery = kind === 'delivery';
  const navigate = useNavigate();
  const [step, setStep] = useState(0);
  const [pickup, setPickup] = useState('');
  const [dropoff, setDropoff] = useState('');
  const [location, setLocation] = useState(null);
  const [geoError, setGeoError] = useState('');
  const [picking, setPicking] = useState('');
  const [pins, setPins] = useState({});
  const [route, setRoute] = useState(null);
  const [selected, setSelected] = useState('');
  const [payment, setPayment] = useState('cash');
  const [photo, setPhoto] = useState(null);
  const [fileError, setFileError] = useState('');
  const [details, setDetails] = useState({ sender_name: '', sender_phone: '', recipient_name: '', recipient_phone: '', package_type: 'Documents', weight_kg: '', length_cm: '', width_cm: '', height_cm: '', notes: '' });
  const paymentConfig = useQuery({ queryKey: ['payment-config'], queryFn: () => api('/api/payments/config') });
  const { data: fareRules, isPending: faresLoading, error: fareError, refetch: retryFares } = useQuery({
    queryKey: ['fare-quote', kind, route?.route_token], enabled: !!route,
    queryFn: () => api('/api/fares/quote', { method: 'POST', body: { service: kind, route_token: route.route_token } }),
  });
  const { data: available } = useQuery({ queryKey: ['category-availability'], queryFn: () => api('/api/drivers/availability'), refetchInterval: 12000, enabled: !!route });
  const vehicles = delivery ? deliveryVehicles : rideVehicles;
  const options = (fareRules || []).flatMap(rule => {
    const vehicle = vehicles.find(([name]) => name === rule.category);
    return vehicle ? [{ name: vehicle[0], detail: vehicle[1], price: rule.total, fare: rule }] : [];
  }).sort((a, b) => vehicles.findIndex(([name]) => name === a.name) - vehicles.findIndex(([name]) => name === b.name));
  const selectedVehicle = options.find(item => item.name === selected);

  const estimate = useMutation({
    mutationFn: () => api(`/api/maps/estimate?${new URLSearchParams({ pickup: pickup.trim(), dropoff: dropoff.trim() })}`),
    onSuccess: data => { setRoute(data); setSelected(''); setStep(1); },
  });
  const confirm = useMutation({
    mutationFn: async () => api('/api/bookings', { method: 'POST', body: {
      service: kind, option_name: selected, pickup: pickup.trim(), dropoff: dropoff.trim(), payment_method: payment,
      pricing_version: selectedVehicle.fare.pricing_version, route_token: route.route_token,
      ...(delivery ? { ...details, weight_kg: Number(details.weight_kg), length_cm: Number(details.length_cm), width_cm: Number(details.width_cm), height_cm: Number(details.height_cm), package_photo: photo ? await encodeFile(photo) : undefined } : {}),
    } }),
    onSuccess: booking => {
      try { sessionStorage.setItem(`gocity-route-${booking.id}`, JSON.stringify(route)); } catch { /* Booking is already persisted. */ }
      navigate(`/app/tracking/${booking.id}`);
    },
    onError: error => {
      if (error.status === 409) retryFares();
    },
  });

  async function setCurrentLocation() {
    setGeoError('');
    try {
      const coords = await locate();
      setLocation(coords);
      if (step === 0) changeAddress('pickup', coords);
    } catch (error) { setGeoError(error.message); }
  }

  function changeAddress(key, value) {
    const point = Array.isArray(value) ? value : undefined;
    const text = point ? `${point[1].toFixed(6)}, ${point[0].toFixed(6)}` : value;
    (key === 'pickup' ? setPickup : setDropoff)(text);
    setPins(previous => ({ ...previous, [key]: point }));
    setRoute(null);
    setPicking('');
    estimate.reset();
  }

  function field(label, key, props = {}) {
    return <label>{t(label)}<input {...props} value={details[key]} onChange={e => setDetails({ ...details, [key]: e.target.value })} /></label>;
  }

  return <div className="booking-layout">
    <section className="booking-panel card">
      {step > 0 && <button className="back-link" onClick={() => setStep(step - 1)}><ChevronLeft size={17} /> {delivery ? t("Previous step") : t("Edit route")}</button>}
      <h1>{home && step === 0 ? t("Where are you going?") : step === 0 ? delivery ? t("Send a package") : t("Book a ride") : !delivery || step === 3 ? delivery ? t("Choose a delivery vehicle") : t("Choose your ride") : step === 1 ? t("Sender and receiver") : t("Package details")}</h1>
      {delivery && <ol className="steps">{deliverySteps.map((name, index) => <li key={name} aria-current={index === step ? 'step' : undefined} className={index <= step ? 'current' : ''}><span>{index < step ? <Check size={12} /> : index + 1}</span>{t(name)}</li>)}</ol>}
      {step === 0 && <>
        {!delivery && <p className="muted">{t("Set your pickup and destination to see your options.")}</p>}
        <div className="service-switch">
          <Link to="/app/ride" className={!delivery ? 'selected' : ''}><VehicleImage name="Sedan" /><span><CarFront size={17} /> {t("Ride booking")}</span></Link>
          <Link to="/app/delivery" className={delivery ? 'selected' : ''}><VehicleImage name="Mini Tempo" /><span><Package size={17} /> {t("Delivery")}</span></Link>
        </div>
        <form className="stack" onSubmit={e => { e.preventDefault(); estimate.mutate(); }}>
          <label>{t("Pickup location")}<span className="input-group"><CircleDot size={18} /><input minLength={3} maxLength={255} required value={pickup} onChange={e => changeAddress('pickup', e.target.value)} placeholder={t("Enter pickup address")} /><button className="icon-btn" type="button" onClick={setCurrentLocation} aria-label={t("Use current location")} title={t("Use current location")}><Crosshair size={19} /></button></span></label>
          <label>{delivery ? t("Delivery address") : t("Destination")}<span className="input-group"><MapPin size={18} /><input minLength={3} maxLength={255} required value={dropoff} onChange={e => changeAddress('dropoff', e.target.value)} placeholder={t("Enter destination")} /></span></label>
          <div className="chips"><button type="button" className={picking === 'pickup' ? 'selected' : ''} onClick={() => setPicking(picking === 'pickup' ? '' : 'pickup')}><MapPin size={14} /> {t("Pick pickup on map")}</button><button type="button" className={picking === 'dropoff' ? 'selected' : ''} onClick={() => setPicking(picking === 'dropoff' ? '' : 'dropoff')}><MapPin size={14} /> {t("Pick destination")}</button>
            {addresses.map(item => <button type="button" key={item.id} onClick={() => changeAddress('dropoff', item.address)}><House size={14} />{item.label}</button>)}</div>
          {picking && <p className="notice" role="status">{t(picking === 'pickup' ? 'Tap the map to set your pickup.' : 'Tap the map to set your destination.')}</p>}
          <ErrorText error={estimate.error || geoError} />
          <button className="btn primary wide" disabled={estimate.isPending}>{estimate.isPending ? t("Calculating route…") : delivery ? t("Continue") : t("Find a ride")}</button>
        </form>
      </>}
      {delivery && step === 1 && <form className="stack" onSubmit={e => { e.preventDefault(); setStep(2); }}>
        {field('Sender name', 'sender_name', { required: true, maxLength: 100 })}{field('Sender mobile number', 'sender_phone', { required: true, type: 'tel', pattern: '[0-9]{10}', maxLength: 10 })}
        {field('Receiver name', 'recipient_name', { required: true, maxLength: 100 })}{field('Receiver mobile number', 'recipient_phone', { required: true, type: 'tel', pattern: '[0-9]{10}', maxLength: 10 })}
        <button className="btn primary">{t("Continue")}</button>
      </form>}
      {delivery && step === 2 && <form className="stack" onSubmit={e => { e.preventDefault(); setStep(3); }}>
        <label>{t("Package type")}<select value={details.package_type} onChange={e => setDetails({ ...details, package_type: e.target.value })}><option value={"Documents"}>{t("Documents")}</option><option value={"Small parcel"}>{t("Small parcel")}</option><option value={"Commercial goods"}>{t("Commercial goods")}</option><option value={"Other"}>{t("Other")}</option></select></label>
        {field('Weight (kg)', 'weight_kg', { required: true, type: 'number', min: 0.1, max: 12000, step: 0.1 })}
        <div className="dimension-fields">{[['Length', 'length_cm'], ['Width', 'width_cm'], ['Height', 'height_cm']].map(([label, key]) => <React.Fragment key={key}>{field(`${t(label)} (cm)`, key, { required: true, type: 'number', min: 1, max: 1200 })}</React.Fragment>)}</div>
        <label><span>{t("Package photo")} <small className="muted">{t("(optional)")}</small></span><input type="file" accept="image/jpeg,image/png" onChange={e => {
          const file = e.target.files?.[0] || null;
          if (file && (!['image/jpeg', 'image/png'].includes(file.type) || file.size > 5 * 1024 * 1024)) {
            setFileError('Choose a JPEG or PNG under 5 MB.'); e.target.value = ''; setPhoto(null); return;
          }
          setFileError(''); setPhoto(file);
        }} />{photo && <small className="muted">{photo.name}</small>}</label>
        <ErrorText error={fileError} />
        <label>{t("Delivery instructions")}<textarea maxLength={1000} value={details.notes} onChange={e => setDetails({ ...details, notes: e.target.value })} /></label>
        <button className="btn primary">{t("See delivery vehicles")}</button>
      </form>}
      {step > 0 && (!delivery || step === 3) && <>
        <div className="route-meta"><span><Route size={16} /> {t('{distance} km', { distance: route.distance_km })}</span><span><Clock3 size={16} /> {t('{duration} min trip', { duration: route.duration_minutes })}</span></div>
        {faresLoading && <div className="skeleton" role="status" aria-label={t("Loading vehicle fares")} />}
        <ErrorText error={fareError} />
        {fareError && <button className="btn secondary" onClick={() => retryFares()}>{t("Retry fares")}</button>}
        {!faresLoading && !fareError && options.length === 0 && <Empty title={t("No fares are configured")} />}
        <fieldset className="vehicle-list"><legend className="sr-only">{t("Vehicle")}</legend>
          {options.map(item => <label key={item.name} className={selected === item.name ? 'vehicle-option selected' : 'vehicle-option'}>
            <input type="radio" name="vehicle" checked={selected === item.name} onChange={() => { setSelected(item.name); confirm.reset(); }} />
            <VehicleImage name={item.name} /><span><strong>{t(item.name)}</strong><small>{t(item.detail)}</small>{available && <small>{available.includes(item.name) ? t("Online drivers") : t("Availability at booking")}</small>}</span><b>{money(item.price)}</b><span className="role-check">{selected === item.name && <Check size={12} />}</span>
          </label>)}
        </fieldset>
        {options.length > 0 && <div className="stack payment-controls"><FareBreakdown fare={selectedVehicle?.fare} /><label><Wallet size={16} /> {t("Payment method")}<select value={payment} onChange={e => setPayment(e.target.value)}><option value="cash">{t("Cash")}</option><option value="upi">{t("UPI on delivery")}</option>{paymentConfig.data?.enabled && <option value="online">{t("Pay online")}</option>}</select></label>
          <ErrorText error={confirm.error} />
          <button className="btn primary wide" disabled={HOSTED_DEMO || !selectedVehicle || confirm.isPending} onClick={() => confirm.mutate()}>{HOSTED_DEMO ? t('Booking is disabled in the demo') : confirm.isPending ? t("Booking…") : selectedVehicle ? t('Confirm {vehicle} · {fare}', { vehicle: t(selected), fare: money(selectedVehicle.price) }) : t("Select a vehicle")}</button></div>}
      </>}
    </section>
    <MapPreview route={route} location={location} dark={dark} onLocate={setCurrentLocation} pins={pins} onPick={picking ? coordinates => changeAddress(picking, coordinates) : null} />
  </div>;
}

function BookingPayment({ booking }) {
  const t = useLocale();
  const payments = useQuery({ queryKey: ['my-payments'], queryFn: () => api('/api/payments'), refetchInterval: 4000 });
  const current = payments.data?.find(order => order.booking_reference === booking.id);
  const payment = useMutation({
    mutationFn: async () => checkout(await api(`/api/bookings/${booking.id}/payment`, { method: 'POST' }), booking.id),
    onSettled: () => payments.refetch(),
  });
  const recorded = ['paid', 'refunded'].includes(current?.status);
  return <div className="stack">
    {recorded && <p className="notice" role="status">{current.status === 'paid' ? t("Payment verified") : t("Payment refunded")}</p>}
    {!recorded && payment.data === 'verifying' && <p className="notice" role="status">{t("Waiting for payment verification")}</p>}
    {!recorded && booking.status !== 'cancelled' && <button className="btn primary" disabled={payment.isPending || payment.data === 'verifying'} onClick={() => payment.mutate()}>{t("Pay online")}</button>}
    <ErrorText error={payment.error || payments.error} />
  </div>;
}

export function Tracking({ booking, dark, refresh, emergency }) {
  const t = useLocale();
  const [error, setError] = useState('');
  const [share, setShare] = useState('');
  const [feedback, setFeedback] = useState('');
  const [rating, setRating] = useState('5');
  const [rated, setRated] = useState(false);
  const [busy, setBusy] = useState(false);
  const [route] = useState(() => { try { return JSON.parse(sessionStorage.getItem(`gocity-route-${booking.id}`)); } catch { return null; } });
  const searching = ['requested', 'matching'].includes(booking.status);
  const driver = booking.driver;
  const trackingRoute = booking.route || route;
  async function action(path, method, body) {
    setBusy(true); setError('');
    try { await api(`/api/bookings/${booking.id}/${path}`, { method, body }); await refresh(); return true; }
    catch (err) { setError(err.message); return false; }
    finally { setBusy(false); }
  }

  return <div className="booking-layout">
    <section className="card booking-panel">
      <Link className="back-link" to="/app/trips"><ChevronLeft size={17} /> {t("My trips")}</Link>
      <div className="tracking-icon">{searching ? <Compass /> : <ShieldCheck />}</div>
      <h1>{t(searching ? 'Searching for nearby drivers' : statusName(booking.status))}</h1>
      <p className="muted">{t("Booking")} {booking.id}</p>
      <BookingRoute booking={booking} />
      <div className="tracking-vehicle"><VehicleImage name={booking.option} /><div><strong>{t(booking.option)}</strong><small><Banknote size={15} /> {money(booking.price)} · {t(titleCase(booking.payment))}</small></div></div>
      <FareBreakdown fare={booking.fare_breakdown} />
      {booking.payment === 'online' && <BookingPayment booking={booking} />}
      {driver && <div className="driver-card">{driver.photo_url && <img className="avatar" src={driver.photo_url} alt="" />}<strong>{driver.name}</strong><span>{driver.rating != null ? `★ ${driver.rating} · ` : ''}{driver.vehicle_number}</span>{driver.phone && <a href={`tel:${internationalPhone(driver.phone)}`}>{t("Call driver")}</a>}</div>}
      {booking.status === 'scheduled' && <p className="notice">{new Date(booking.scheduled_at).toLocaleString('en-IN', { dateStyle: 'medium', timeStyle: 'short' })}</p>}
      {booking.ride_start_otp && <div className="trip-code"><span>{booking.service === 'delivery' ? 'Package pickup code' : t("Ride start code")}</span><strong>{booking.ride_start_otp}</strong><p>{t("Share this code with your assigned driver when they arrive.")}</p></div>}
      {booking.delivery_otp && <div className="trip-code"><span>{t("Delivery confirmation code")}</span><strong>{booking.delivery_otp}</strong><p>{t("Share this code with the recipient.")}</p></div>}
      <ErrorText error={error} />
      {isActive(booking) && <button className="btn secondary wide" disabled={busy} onClick={async () => {
        setError(''); setBusy(true);
        try { const result = await api(`/api/bookings/${booking.id}/share`, { method: 'POST' }); setShare(`${location.origin}/share#${result.token}`); }
        catch (err) { setError(err.message); }
        finally { setBusy(false); }
      }}>{t("Share trip status")}</button>}
      {share && <label className="share-link">{t("Link expires in 4 hours")}<input readOnly value={share} onFocus={e => e.target.select()} /><button className="text-btn" onClick={async () => { try { await navigator.clipboard.writeText(share); setShare(''); } catch { setError('Select and copy the link manually.'); } }}>{t("Copy link")}</button></label>}
      {isActive(booking) && <details className="tracking-safety"><summary>{t("Trip safety")}</summary>{emergency ? <a href={`tel:+91${emergency}`}>{t("Call emergency contact")}</a> : <Link to="/app/settings">{t("Set up an emergency contact")}</Link>}</details>}
      {['scheduled', 'requested', 'matching', 'accepted', 'arriving', 'arrived'].includes(booking.status) && <button className="btn secondary wide" disabled={busy} onClick={() => action('cancel', 'PATCH')}>{t("Cancel booking")}</button>}
      {['completed', 'delivered'].includes(booking.status) && <>
        <button className="btn secondary" onClick={() => {
          const file = new Blob([`${t('GoCity Cruiser booking receipt')}\n${booking.id}\n${booking.pickup} → ${booking.dropoff}\n${t(booking.option)}\n${money(booking.price)} · ${t(titleCase(booking.payment))}\n`], { type: 'text/plain;charset=utf-8' });
          const url = URL.createObjectURL(file); const link = document.createElement('a'); link.href = url; link.download = `${booking.id}-receipt.txt`; link.click(); setTimeout(() => URL.revokeObjectURL(url), 1000);
        }}>{t("Download receipt")}</button>
        {!rated && !booking.rating && <form className="stack payment-controls" onSubmit={async e => { e.preventDefault(); if (await action('rate', 'POST', { rating: Number(rating), feedback })) setRated(true); }}><label>{t("Rate your trip")}<select value={rating} onChange={e => setRating(e.target.value)}>{[5, 4, 3, 2, 1].map(n => <option key={n} value={n}>{n} / 5</option>)}</select></label><label>{t("Feedback")}<textarea maxLength={1000} value={feedback} onChange={e => setFeedback(e.target.value)} /></label><button className="btn primary" disabled={busy}>{t("Submit rating")}</button></form>}
      </>}
    </section>
    <MapPreview route={trackingRoute} drivers={driver ? [driver] : noDrivers} searching={searching} dark={dark} />
  </div>;
}
