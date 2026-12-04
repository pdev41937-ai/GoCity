# GoCity Cruiser development

## Completed

- Rebuilt the existing React entry point into responsive rider, driver and administrator portals.
- Reused the exact workspace logo with a display crop and added locally stored WebP transport imagery.
- Connected password login, registration, local OTP sign-in, phone change, password reset and revocable sessions to FastAPI.
- Added live MapLibre maps, OSRM GeoJSON routes, server-signed quotes, parcel limits and configurable fare rates.
- Persisted route and schedule data, driver GPS freshness, assignment, pickup/delivery confirmation and rating.
- Added driver offer expiry and radius expansion, PostgreSQL locking, conditional assignment and a database constraint for one active booking per driver.
- Added WebSocket booking updates with a polling fallback, expiring trip links and booking-derived in-app notifications.
- Added manual driver review, encrypted private uploads, verification audit log, support tickets, emergency contact dialing, PWA shell and Alembic migrations.

## Pending

- Provision and validate Neon/PostgreSQL preview data and run the concurrency test against PostgreSQL.
- Implement approved Firebase OTP/FCM, Google Maps, DigiLocker, remote object storage and Razorpay adapters.
- Finish profile and account lifecycle features such as email, photo editing and account deletion. Extend Hindi and Gujarati beyond the welcome and portal navigation.
- Complete production billing, driver subscriptions, document expiry and retention automation, and remaining administrator reports.
- Configure hosting, run a Vercel preview, and verify the deployed frontend and API together.

## Decisions

- Keep the existing FastAPI service and SQLAlchemy models. Use SQLite locally, PostgreSQL for hosted operation and a dedicated persistent API host for realtime.
- Use existing repo assets for branding. Imagegen created an Ahmedabad-inspired transport photograph and a neutral studio contact sheet for vehicle tiles.
- Preserve the existing no-quote development API calls for older local clients. Production requires a signed road quote.
- Exact driver coordinates are visible to administrators or the assigned customer. Rider vehicle selection uses category availability.
- Language selection localizes the welcome screen and rider/driver navigation. Saved addresses and emergency contacts are browser-local. Coordinates and map pin selection work without a geocoder. OTP codes and the starter document encryption fallback are development-only.
 
## Verification

- Browser captures and the detailed report are in `qa/`. Chrome tested the welcome and rider layouts at 360, 390, 768, 1024, 1440 and 1920 px.
- Windows Application Control blocked the temporary PostgreSQL executor. The SQLite concurrency test passed. Run the same test with `GOCITY_TEST_POSTGRES_URL` on a permitted instance before deploying.
- The MapLibre code loads on demand. Vite reports its size separately from the welcome and sign-in bundle.

## Mobile authentication rollout

Set `GOCITY_AUTH_MODE` on the FastAPI host. The frontend reads the mode from `/api/auth/options`.

| Mode | Sign-in |
| --- | --- |
| `legacy` (default) | The current production sign-in and registration. |
| `pilot` | The current sign-in plus passwordless SMS at `/mobile-login`. Signed-in users can verify or update their mobile number under **Account settings → Account security**. |
| `sms` | Passwordless sign-in and registration at `/login`. The API leaves legacy email, password, OTP, and pilot enrollment routes unmounted. |

The public role cards open `/login/user` and `/login/rider`, which use the mobile OTP flow in pilot or SMS mode. Keep `/login` available for existing sign-in during the pilot. Publish the role page alongside an API configured for mobile SMS.

Configure `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, and `TWILIO_VERIFY_LOGIN_SID` on the API host. Use a Verify service configured for six-digit codes and SMS delivery to India. Keep the existing PostgreSQL `DATABASE_URL` and private `JWT_SECRET` in place. Alembic adds `mobile_auth_challenges` without rewriting account or business records.

For additional countries, enable the intended destinations in the Verify service and test SMS delivery there before rollout. The API reports provider coverage blocks as a destination error. Set `OTP_PROVIDER=twilio` for hosted SMS and start in `pilot` while existing users enroll their mobile numbers.

Revision `20261204_international_phone` widens the challenge phone field and enforces a unique account identity across legacy Indian national numbers and E.164. New mobile registrations and number changes store E.164. The migration keeps existing account rows and stops if two existing rows already represent the same number. Review those accounts before retrying the migration.

Keep production on `legacy` while validating delivery in a staging pilot. Verify a real SMS for a new account, an existing Rider, an existing Driver with KYC, and an administrator. Then use production `pilot` while existing users enroll their numbers. A saved number without phone verification grants no access to its legacy account. This read-only query counts accounts that still need enrollment or have an unexpected phone format.

```sql
SELECT role, count(*)
FROM users
WHERE is_verified IS DISTINCT FROM TRUE OR phone !~ '^(\+[1-9][0-9]{6,14}|[6-9][0-9]{9})$'
GROUP BY role;
```

Switch to `sms` only after live checks have passed, the query returns no rows, and administrators have confirmed their verified numbers receive SMS. Switching back to `pilot` restores legacy sign-in while retaining the SMS path for accounts created without passwords. Retain the Brevo settings and legacy dependencies through the pilot and rollback window.

Run `npm run typecheck`, `npm run build`, and `python -m pytest -q backend`. For PostgreSQL integration, set both `DATABASE_URL` and `GOCITY_TEST_POSTGRES_URL` to an isolated test PostgreSQL database, run `python -m alembic -c backend/alembic.ini upgrade head`, and rerun the backend suite.

### Local mobile OTP demo

Start local PostgreSQL and create a dedicated database named `gocity_demo`. In `.env.demo.local`, set `GOCITY_DEMO_DATABASE_URL` to its connection URL, such as `postgresql+psycopg://local_user:local_password@127.0.0.1:5432/gocity_demo`. The launcher also accepts the setting as a process environment variable. Use the project's `.venv` with `backend/requirements.txt` installed.

```powershell
npm.cmd run dev:demo
```

Open `http://127.0.0.1:5173`, choose a role, and enter a test number. The launcher applies migrations, starts both local servers, and verifies that the API advertises Demo Mode. It sets `APP_ENV=development`, `GOCITY_AUTH_MODE=sms`, `OTP_PROVIDER=mock`, and `DEMO_OTP=123456`. The frontend uses the local Vite API proxy even if a deployed `VITE_API_URL` is present in another local environment file.

After the correct OTP, the demo creates a User profile if needed and opens the dashboard. Demo Rider registration still opens the Rider setup. Challenges expire after five minutes and resends require a 60-second wait. The demo can sign in only accounts created in demo mode and leaves their mobile ownership unverified. The mock provider requires loopback requests, a local frontend origin, and the local `gocity_demo` database. The hosted API uses Twilio Verify for passwordless SMS.

<details>
<summary>Imagegen prompts for the local assets</summary>

Built-in ImageGen created `public/assets/gocity-city.webp` and the contact sheet cropped into `public/assets/vehicles/`.

**City photo.** Landscape 3:2 photorealistic editorial photograph for a premium Indian urban mobility website, contemporary Ahmedabad India boulevard and heritage-modern architecture in warm early evening light, purposeful framing from street level with a clean white compact sedan occupying foreground right, blue delivery scooter with a professional helmeted rider near left mid-ground, riverfront boulevard in background with greenery and muted blue skyline. Natural traffic, realistic Indian urban architecture, soft warm sky, restrained navy and slate-blue palette balanced with green trees. No readable text, no logos, no decorative phone frame, no UI. Architectural travel campaign quality.

**Vehicle sheet.** Create one wide 3:2 automotive catalog contact sheet, 4 columns × 3 rows, of exactly 12 isolated complete vehicles on a perfectly uniform near-white (#f5f8fc) studio background, no grid lines or written text or logos. Each vehicle contained well inside its equal-size tile with clear empty gutters, front three-quarter angle and consistent natural shadows. Row 1 left to right: blue commuter motorbike, yellow and black Indian auto rickshaw, white compact hatchback, silver sedan. Row 2: white SUV, navy premium sedan, blue courier motorbike with cargo box, blue Indian cargo three-wheeler. Row 3: white small box van, white pickup truck, silver medium delivery truck, blue heavy box truck. Realistic commercial vehicle photography. Tile centers precisely at x=12.5%,37.5%,62.5%,87.5% and y=16.67%,50%,83.33%. No extra vehicles. Output intended to be cropped into 12 separate tiles.

</details>
