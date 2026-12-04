import { spawn } from 'node:child_process';
import { appendFileSync, mkdirSync, writeFileSync } from 'node:fs';
import { resolve } from 'node:path';

const frontendPort = process.env.GOCITY_QA_FRONTEND_PORT || '5173';
const apiPort = process.env.GOCITY_QA_API_PORT || '8000';
const chromePort = process.env.GOCITY_QA_CHROME_PORT || '9238';
const base = 'http://127.0.0.1:' + frontendPort;
const backend = 'http://127.0.0.1:' + apiPort;
const runId = Date.now();
const log = '.tools/redesign-qa-' + runId + '.log';
const reportDirectory = process.env.GOCITY_QA_REPORT_DIRECTORY || 'qa';
mkdirSync('.tools', { recursive: true });
mkdirSync(reportDirectory, { recursive: true });
const results = [];
const errors = [];
const processes = [];
function child(command, args, options = {}) {
  const instance = spawn(command, args, { windowsHide: true, ...options });
  instance.on('error', error => console.error(error.message));
  instance.stdout.on('data', data => appendFileSync(log, data));
  instance.stderr.on('data', data => appendFileSync(log, data));
  processes.push(instance);
  return instance;
}
const sleep = ms => new Promise(r => setTimeout(r, ms));
async function until(check, label, timeout = 25000) {
  const ends = Date.now() + timeout;
  while (Date.now() < ends) {
    try { const found = await check(); if (found) return found; } catch {}
    await sleep(180);
  }
  throw new Error('Timed out waiting for ' + label);
}
const python = process.env.GOCITY_QA_PYTHON || 'python';
const qaEnv = { ...process.env, DATABASE_URL: 'sqlite:///.tools/gocity-qa-' + runId + '.db', CORS_ORIGINS: base, GOCITY_LOCAL_API_ORIGIN: backend, GOCITY_DEMO_PASSWORD: 'GoCity123' };
await new Promise((res, rej) => child(python, ['backend/seed.py'], { env: qaEnv }).on('exit', code => code === 0 ? res() : rej(Error('Seed failed'))));
try {
  child(python, ['-m', 'uvicorn', 'backend.main:app', '--host', '127.0.0.1', '--port', apiPort], { env: qaEnv });
  child(process.execPath, ['node_modules/vite/bin/vite.js', ...(process.env.GOCITY_QA_PREVIEW ? ['preview'] : []), '--configLoader', 'native', '--strictPort', '--port', frontendPort], { env: qaEnv });
  child(process.env.GOCITY_QA_CHROME || 'C:/Program Files/Google/Chrome/Application/chrome.exe',
    ['--headless', '--use-gl=angle', '--use-angle=swiftshader', '--enable-unsafe-swiftshader',
      '--remote-debugging-port=' + chromePort, '--user-data-dir=' + resolve('.tools/chrome-gocity-qa-' + runId),
      '--no-first-run', 'about:blank']);
  await until(async () => (await fetch(backend + '/api/health')).ok, 'FastAPI');
  await until(async () => (await fetch(base)).ok, 'Vite homepage');
  const target = await until(async () => (await (await fetch('http://127.0.0.1:' + chromePort + '/json')).json()).find(t => t.type === 'page'), 'Chrome');
  const socket = new WebSocket(target.webSocketDebuggerUrl);
  await new Promise((resolve, reject) => { socket.onopen = resolve; socket.onerror = reject; });
  let id = 0;
  const pending = new Map();
  socket.onmessage = event => {
    const payload = JSON.parse(event.data);
    if (payload.id) {
      const promise = pending.get(payload.id);
      if (!promise) return;
      pending.delete(payload.id);
      clearTimeout(promise.timer);
      payload.error ? promise.reject(payload.error) : promise.resolve(payload.result);
    }
    if (payload.method === 'Runtime.exceptionThrown') errors.push(payload.params.exceptionDetails.exception?.description || payload.params.exceptionDetails.text);
  };
  function cdp(method, params = {}) {
    return new Promise((resolve, reject) => {
      const request = ++id;
      const timer = setTimeout(() => { pending.delete(request); reject(new Error('Chrome command timed out: ' + method)); }, 12000);
      pending.set(request, { resolve, reject, timer });
      socket.send(JSON.stringify({ id: request, method, params }));
    });
  }
  async function evaluate(expression) {
    const result = await cdp('Runtime.evaluate', { expression, returnByValue: true, awaitPromise: true });
    if (result.exceptionDetails) throw Error(result.exceptionDetails.exception?.description || expression);
    return result.result.value;
  }
  const waitFor = (expression, timeout) => until(() => evaluate(expression), expression, timeout);
  const loaded = text => waitFor('document.querySelector("h1,h2") && document.body.innerText.includes(' + JSON.stringify(text) + ')');
  async function width(value) { await cdp('Emulation.setDeviceMetricsOverride', { width: value, height: value > 900 ? 900 : 844, deviceScaleFactor: 1, mobile: false }); }
  async function navigate(path) { await cdp('Page.navigate', { url: base + path }); }
  async function screenshot(name) {
    await evaluate('document.fonts.ready.then(()=>true)');
    if (await evaluate('Boolean(document.querySelector(".map-canvas"))')) {
      await waitFor('!document.querySelector(".map-feedback")', 20000);
    }
    await sleep(850);
    const image = await cdp('Page.captureScreenshot', { format: 'png', captureBeyondViewport: false });
    writeFileSync(resolve(reportDirectory, name + '.png'), Buffer.from(image.data, 'base64'));
  }
  async function click(text, selector = 'button') {
    await evaluate('(()=>{const e=[...document.querySelectorAll(' + JSON.stringify(selector) + ')].find(e=>e.textContent.trim()=== ' + JSON.stringify(text) + '); if(!e) throw Error("Missing control"); e.click();})()');
  }
  async function fill(selector, value) {
    await evaluate('(()=>{const e=document.querySelector(' + JSON.stringify(selector) + '); if(!e) throw Error("Missing field"); const proto={INPUT:HTMLInputElement,SELECT:HTMLSelectElement,TEXTAREA:HTMLTextAreaElement}[e.tagName].prototype; Object.getOwnPropertyDescriptor(proto,"value").set.call(e,' + JSON.stringify(value) + ');e.dispatchEvent(new Event(e.tagName==="SELECT"?"change":"input",{bubbles:true}));})()');
  }
  async function overflow(widthValue) {
    const dims = await evaluate('[document.documentElement.scrollWidth, innerWidth]');
    if (dims[0] > dims[1]) throw Error('Horizontal overflow at ' + widthValue + ': ' + dims.join('/'));
  }
  async function check(label, run) {
    try { await run(); results.push({ label, status: 'passed' }); console.log('PASS', label); }
    catch (error) { results.push({ label, status: 'failed', error: error.message }); console.error('FAIL', label, error.message); }
  }
  async function signIn(phone, pass, target, admin = false) {
    await evaluate('localStorage.removeItem("gocity-token"); sessionStorage.clear(); true');
    await navigate(admin ? '/admin/login' : '/login');
    await loaded(admin ? 'Administrator sign-in' : 'Welcome back');
    await fill('input[type=tel]', phone);
    await fill('input[type=password]', pass);
    await click('Sign in');
    await waitFor('location.pathname === ' + JSON.stringify(target));
  }
  async function server(path, token, method = 'GET', body) {
    const response = await fetch(backend + path, { method, headers: { ...(token ? { Authorization: 'Bearer ' + token } : {}), ...(body ? { 'Content-Type': 'application/json' } : {}) }, body: body ? JSON.stringify(body) : undefined });
    const result = await response.json();
    if (!response.ok) throw Error(JSON.stringify(result));
    return result;
  }
  const login = phone => server('/api/auth/login', '', 'POST', { phone, password: 'GoCity123' }).then(row => row.access_token);
  await cdp('Page.enable');
  await cdp('Runtime.enable');
  await cdp('Browser.grantPermissions', { origin: base, permissions: ['geolocation'] });
  await cdp('Emulation.setGeolocationOverride', { latitude: 23.0225, longitude: 72.5714, accuracy: 5 });
  await width(1440);
  await navigate('/');
  await loaded('How do you want to use GoCity Cruiser?');
  await check('Role selection layout, logo and illustrations at six widths', async () => {
    for (const viewport of [360, 390, 768, 1024, 1440, 1920]) {
      await width(viewport);
      await overflow(viewport);
      await waitFor('[...document.images].every(image => image.complete && image.naturalWidth > 0)');
      if ([390,1440].includes(viewport)) await screenshot('role-selection-' + viewport);
    }
  });
  await check('City vehicles honor reduced motion', async () => {
    const vehicles = '[...document.querySelectorAll(".role-scene-vehicle")]';
    try {
      await cdp('Emulation.setEmulatedMedia', { features: [{ name: 'prefers-reduced-motion', value: 'no-preference' }] });
      await waitFor(`${vehicles}.length === 2 && ${vehicles}.every(i => getComputedStyle(i).animationName !== "none")`);
      await cdp('Emulation.setEmulatedMedia', { features: [{ name: 'prefers-reduced-motion', value: 'reduce' }] });
      await waitFor(`${vehicles}.every(i => getComputedStyle(i).animationName === "none")`);
    } finally {
      await cdp('Emulation.setEmulatedMedia', { features: [] });
    }
  });
  await check('Role cards open mobile OTP and return to role selection', async () => {
    for (const role of ['user', 'rider']) {
      await evaluate(`document.querySelector('a[href="/login/${role}"]').click()`);
      await waitFor(`location.pathname === '/login/${role}'`);
      await loaded(role === 'user' ? 'Login as User' : 'Login as Rider');
      if (await evaluate('Boolean(document.querySelector("input[type=password],input[type=email]"))')) {
        throw new Error('Role selection opened a legacy sign-in form');
      }
      await click('Back');
      await loaded('How do you want to use GoCity Cruiser?');
    }
  });
  await check('Password sign-in and rider navigation', async () => {
    await width(1440);
    await navigate('/login');
    await loaded('Welcome back');
    await screenshot('redesign-login-1440');
    await fill('input[type=tel]', '9999999999');
    await fill('input[type=password]', 'GoCity123');
    await click('Sign in');
    await loaded('Where are you going?');
    for (const viewport of [360, 390, 768, 1024, 1440, 1920]) {
      await width(viewport);
      await overflow(viewport);
      await waitFor('document.querySelector(".maplibregl-canvas")');
      if ([390,1440].includes(viewport)) await screenshot('redesign-rider-' + viewport);
    }
  });
  const rider = await login('9999999999');
  const driver = await login('8888888888');
  const admin = await login('7777777777');
  await check('Driver onboarding and admin review', async () => {
    await width(390);
    await signIn('8888888888', 'GoCity123', '/driver');
    await navigate('/driver/onboarding');
    await loaded('Driver registration');
    await screenshot('redesign-onboarding-390');
    await click('Continue');
    await loaded('Driving licence number');
    await evaluate(`(() => {
      const field = document.querySelector('input[aria-label="Upload Driving licence"]');
      const data = new DataTransfer();
      data.items.add(new File(['%PDF-1.7\\nSynthetic GoCity QA file\\n%%EOF'], 'sample-licence.pdf', { type: 'application/pdf' }));
      field.files = data.files;
      field.dispatchEvent(new Event('change', { bubbles: true }));
    })()`);
    await loaded('Replace file');
    await screenshot('redesign-driver-documents-390');
    await fill('input[maxlength="50"]', 'TEST-DL');
    await click('Continue');
    await loaded('Registration number');
    await fill('.settings-card form select', 'Sedan');
    await fill('input[maxlength="30"]', 'GJ05TEST');
    await fill('.settings-card form > label:nth-child(3) input', 'TEST-RC');
    await fill('.settings-card form > label:nth-child(4) input', 'TEST-INS');
    await click('Continue');
    await loaded('I consent');
    await evaluate('document.querySelector(".settings-card input[type=checkbox]").click()');
    await click('Submit for verification');
    await loaded('Submitted for review');
    await width(1440);
    await signIn('7777777777', 'GoCity123', '/admin', true);
    await loaded('Operations overview');
    await screenshot('redesign-admin-1440');
    await navigate('/admin/verification');
    await loaded('Pending reviews');
    await loaded('Documents (1)');
    await click('Approve');
    await waitFor('document.body.innerText.includes("No records yet")');
    if ((await server('/api/drivers/me', driver)).document_status !== 'approved') throw Error('Approval was not persisted');
  });
  await check('Live route, ride booking, driver acceptance, pickup and completion', async () => {
    await width(390);
    await signIn('9999999999', 'GoCity123', '/app');
    await loaded('Where are you going?');
    await fill('input[placeholder="Enter pickup address"]', '23.0225, 72.5714');
    await fill('input[placeholder="Enter destination"]', '23.0290, 72.5871');
    await click('Find a ride');
    const routeState = await waitFor('document.body.innerText.includes("Choose your ride") ? "ready" : document.querySelector(".error")?.textContent', 30_000);
    if (routeState !== 'ready') throw Error(routeState);
    await waitFor('document.querySelector("canvas[data-route-rendered=true]")', 20000);
    await waitFor('Boolean(document.querySelector(".vehicle-option"))');
    await screenshot('redesign-vehicles-390');
    await evaluate('[...document.querySelectorAll(".vehicle-option")].find(e=>e.textContent.includes("Sedan")).click()');
    await loaded('Total fare');
    await evaluate('[...document.querySelectorAll("button")].find(e=>e.textContent.includes("Confirm Sedan")).click()');
    await loaded('Searching for nearby drivers');
    await waitFor('document.querySelector("canvas[data-route-rendered=true]")', 20000);
    const reference = await evaluate('location.pathname.split("/").pop()');
    await screenshot('redesign-tracking-390');
    await width(1440);
    await signIn('8888888888', 'GoCity123', '/driver');
    await loaded('Driver dashboard');
    await click('Go online');
    await waitFor('document.body.innerText.includes("Accept booking")');
    await screenshot('redesign-driver-1440');
    await click('Accept booking');
    await loaded('Active booking');
    await click('Head to pickup');
    await loaded('Confirm arrival');
    await click('Confirm arrival');
    await loaded('Verify and start');
    const row = (await server('/api/bookings', rider)).find(b => b.id === reference);
    await width(390);
    await signIn('9999999999', 'GoCity123', '/app');
    await navigate('/app/tracking/' + reference);
    await loaded('Ride start code');
    await waitFor('document.querySelector("canvas[data-route-rendered=true]")', 20000);
    await screenshot('redesign-assigned-390');
    await width(1440);
    await signIn('8888888888', 'GoCity123', '/driver');
    await loaded('Verify and start');
    await fill('input[pattern="[0-9]{4}"]', row.ride_start_otp);
    await click('Verify and start');
    await loaded('Complete ride');
    await click('Complete ride');
    await waitFor('document.body.innerText.includes("Booking requests")');
    if (!(await server('/api/bookings', rider)).some(b => b.id === reference && b.status === 'completed')) throw Error('Ride was not persisted as completed');
  });
  await check('Delivery wizard, road quote, backend confirmation and cancellation', async () => {
    await width(390);
    await signIn('9999999999', 'GoCity123', '/app');
    await navigate('/app/delivery');
    await loaded('Send a package');
    await fill('input[placeholder="Enter pickup address"]', '23.0225, 72.5714');
    await fill('input[placeholder="Enter destination"]', '23.0290, 72.5871');
    await click('Continue');
    await loaded('Sender and receiver');
    await fill('input[maxlength="100"]', 'Demo Sender');
    await fill('input[type="tel"]', '9999999999');
    await fill('label:nth-child(3) input[maxlength="100"]', 'Demo Recipient');
    await fill('label:nth-child(4) input[type="tel"]', '9999999998');
    await click('Continue');
    await loaded('Package details');
    await fill('input[max="12000"]', '2');
    for (const index of [1, 2, 3]) await fill('.dimension-fields label:nth-child(' + index + ') input', '12');
    await click('See delivery vehicles');
    await loaded('Choose a delivery vehicle');
    await waitFor('Boolean(document.querySelector(".vehicle-option"))');
    await screenshot('redesign-delivery-390');
    await evaluate('[...document.querySelectorAll(".vehicle-option")].find(e=>e.textContent.includes("Bike Courier")).click()');
    await evaluate('[...document.querySelectorAll("button")].find(e=>e.textContent.includes("Confirm Bike Courier")).click()');
    await loaded('Searching for nearby drivers');
    const reference = await evaluate('location.pathname.split("/").pop()');
    await click('Cancel booking');
    await loaded('Cancelled');
    if (!(await server('/api/bookings', rider)).some(b => b.id === reference && b.status === 'cancelled' && b.service === 'delivery')) throw Error('Delivery cancellation was not persisted');
  });
  await check('Driver decline survives refresh and sign-out', async () => {
    await width(1440);
    await signIn('8888888888', 'GoCity123', '/driver');
    const pickup = '23.0225, 72.5714';
    const dropoff = '23.0290, 72.5871';
    const route = await server('/api/maps/estimate?' + new URLSearchParams({ pickup, dropoff }));
    const booking = await server('/api/bookings', rider, 'POST', {
      service: 'ride', option_name: 'Sedan', pickup, dropoff, route_token: route.route_token,
    });
    await loaded('Accept booking');
    await click('Decline');
    await loaded('No nearby requests');
    await navigate('/driver');
    await loaded('No nearby requests');
    await click('Sign out');
    await loaded('How do you want to use GoCity Cruiser?');
    await signIn('8888888888', 'GoCity123', '/driver');
    await loaded('No nearby requests');
    const offers = (await server('/api/drivers/me', driver)).offers;
    if (offers.some(offer => offer.id === booking.id)) throw Error('Declined offer reappeared');
    await server('/api/bookings/' + booking.id + '/cancel', rider, 'PATCH');
  });
  await check('OTP login with paste, development label and resend countdown', async () => {
    await width(390);
    await evaluate('localStorage.removeItem("gocity-token"); sessionStorage.clear(); true');
    await navigate('/otp');
    await loaded('Sign in with OTP');
    await fill('input[type=tel]', '9999999999');
    await click('Send code');
    await loaded('Development OTP');
    await screenshot('redesign-otp-390');
    const code = await evaluate('document.querySelector(".notice strong").textContent');
    await evaluate('(()=>{const data=new DataTransfer();data.setData("text/plain",' + JSON.stringify(code) + ');document.querySelector(".otp-row input").dispatchEvent(new ClipboardEvent("paste",{clipboardData:data,bubbles:true,cancelable:true}));})()');
    await click('Verify & continue');
    await loaded('Where are you going?');
  });
  await check('Support ticket and admin resolution', async () => {
    await width(390);
    await navigate('/app/support');
    await loaded('Help and support');
    await fill('input[name="subject"]', 'QA support');
    await fill('textarea[name="message"]', 'Please review this sample support request.');
    await click('Submit ticket');
    await loaded('Support ticket submitted.');
    await width(1440);
    await signIn('7777777777', 'GoCity123', '/admin', true);
    await navigate('/admin/support');
    await loaded('QA support');
    await click('Resolve');
    await loaded('Resolved');
  });
  await check('Driver plan and admin reports on desktop and mobile', async () => {
    await signIn('8888888888', 'GoCity123', '/driver');
    await navigate('/driver/subscriptions');
    await loaded('GoCity Basic');
    for (const viewport of [390, 1440]) { await width(viewport); await overflow(viewport); }
    await signIn('7777777777', 'GoCity123', '/admin', true);
    for (const [path, heading] of [
      ['fares', 'Included distance'],
      ['subscriptions', 'Basic commission'],
      ['bookings', 'All bookings'],
      ['revenue', 'Payment orders'],
    ]) {
      await navigate('/admin/' + path);
      await loaded(heading);
      for (const viewport of [390, 1440]) { await width(viewport); await overflow(viewport); }
    }
  });
  await check('Hindi and Gujarati labels and English fallback on mobile', async () => {
    await width(390);
    await evaluate('localStorage.removeItem("gocity-token"); sessionStorage.clear(); true');
    await navigate('/');
    await loaded('How do you want to use GoCity Cruiser?');
    await fill('select[aria-label="Language"]', 'hi');
    await waitFor('document.documentElement.lang === "hi"');
    await loaded('आप GoCity Cruiser का उपयोग कैसे करना चाहते हैं?');
    await overflow(390);
    await fill('.language select', 'gu');
    await waitFor('document.documentElement.lang === "gu"');
    await loaded('તમે GoCity Cruiser નો ઉપયોગ કેવી રીતે કરવા માંગો છો?');
    await overflow(390);
    await fill('.language select', 'en');
    await loaded('How do you want to use GoCity Cruiser?');
  });
  if (errors.length) console.error(errors);
  writeFileSync(resolve(reportDirectory, 'redesign-browser-results.json'), JSON.stringify({ results, errors }, null, 2) + '\n');
  socket.close();
  if (results.some(row => row.status === 'failed') || errors.length) process.exitCode = 1;
} finally {
  for (const process of processes.reverse()) if (!process.killed) process.kill();
}
