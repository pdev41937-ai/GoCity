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

<details>
<summary>Imagegen prompts for the local assets</summary>

Built-in ImageGen created `public/assets/gocity-city.webp` and the contact sheet cropped into `public/assets/vehicles/`.

**City photo.** Landscape 3:2 photorealistic editorial photograph for a premium Indian urban mobility website, contemporary Ahmedabad India boulevard and heritage-modern architecture in warm early evening light, purposeful framing from street level with a clean white compact sedan occupying foreground right, blue delivery scooter with a professional helmeted rider near left mid-ground, riverfront boulevard in background with greenery and muted blue skyline. Natural traffic, realistic Indian urban architecture, soft warm sky, restrained navy and slate-blue palette balanced with green trees. No readable text, no logos, no decorative phone frame, no UI. Architectural travel campaign quality.

**Vehicle sheet.** Create one wide 3:2 automotive catalog contact sheet, 4 columns × 3 rows, of exactly 12 isolated complete vehicles on a perfectly uniform near-white (#f5f8fc) studio background, no grid lines or written text or logos. Each vehicle contained well inside its equal-size tile with clear empty gutters, front three-quarter angle and consistent natural shadows. Row 1 left to right: blue commuter motorbike, yellow and black Indian auto rickshaw, white compact hatchback, silver sedan. Row 2: white SUV, navy premium sedan, blue courier motorbike with cargo box, blue Indian cargo three-wheeler. Row 3: white small box van, white pickup truck, silver medium delivery truck, blue heavy box truck. Realistic commercial vehicle photography. Tile centers precisely at x=12.5%,37.5%,62.5%,87.5% and y=16.67%,50%,83.33%. No extra vehicles. Output intended to be cropped into 12 separate tiles.

</details>
