# GoCity Cruiser

GoCity Cruiser supports ride and parcel booking, driver onboarding and dispatch, and an operations portal. The frontend uses React 19, Vite 6, TanStack Query and MapLibre. FastAPI serves the application API and WebSocket updates. SQLAlchemy and Alembic manage SQLite for local development and PostgreSQL for hosting.

## Local development

Use Node.js 22 or later and Python 3.12. Run these commands from the repository root in PowerShell.

```powershell
npm.cmd ci
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend/requirements.txt
.\.venv\Scripts\python.exe -m alembic -c backend/alembic.ini upgrade head
.\.venv\Scripts\python.exe -m backend.seed
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --reload --host 127.0.0.1 --port 8000
```

In a second terminal, run `npm.cmd run dev`. Open [GoCity Cruiser](http://127.0.0.1:5173/) and [FastAPI documentation](http://127.0.0.1:8000/docs). Vite proxies local API and WebSocket requests. The default SQLite file is `gocity.db`.

The seed command prompts for a local-only sample password when it creates an account. Existing accounts and fare values are kept. Enter the password locally when signing in.

| Role | Demo mobile | Entry point |
| --- | --- | --- |
| Rider | `9999999999` | Choose User on the landing page |
| Driver | `8888888888` | Choose Driver on the landing page |
| Admin | `7777777777` | Select Admin sign-in |

For a booking, use the map picker or the sample Ahmedabad coordinates `23.0225, 72.5714` and `23.0290, 72.5871`. Typed addresses require a configured geocoder. A driver needs manual approval, an eligible vehicle and a nearby, freshly reported location. Use separate browser profiles for the three roles.

## Deployment topology

| Component | Target | Configuration |
| --- | --- | --- |
| Source | Private GitHub `GoCity`, branch `main` | Preserve any existing history. Check the staged file list before pushing. |
| Frontend | Vercel project `gocity`, Vite preset | Root `.`, install `npm ci`, build command from `vercel.json`, output `dist/client`. Vercel defaults to the GoCity Render API. Set `VITE_API_URL` to override it, especially for previews with their own API. |
| API | Render Python web service | Root `.`, build `pip install -r backend/requirements.txt`, start `sh scripts/start-backend.sh`, health path `/api/health`. |
| Database | Dedicated Neon PostgreSQL or approved equivalent | Use an SSL-required database URL and give the deployment account permission to apply Alembic migrations. |

Render starts one Uvicorn process and runs migrations before opening the API port. It inserts missing default fare categories without overwriting existing rates. A separate service keeps the current in-process WebSocket broadcaster in one process. Future multi-instance hosting requires a shared event transport. Vercel can host FastAPI, and its function WebSockets have runtime duration and instance constraints. [Render FastAPI guide](https://render.com/docs/deploy-fastapi) · [Vercel FastAPI support](https://vercel.com/docs/frameworks/backend/fastapi) · [Vercel WebSocket support](https://vercel.com/changelog/websocket-support-is-now-generally-available)

### Configure a hosted review

1. Connect authorized GitHub and Vercel accounts. Create or update private `GoCity` on `main` and import it into the eligible Vercel workspace. Git connection enables deployment on pushes. Select the Vercel workspace already approved for this review, and check plan eligibility before using Hobby for a company or team project. [Vercel GitHub integration](https://vercel.com/docs/git/vercel-for-github) · [Vercel fair use](https://vercel.com/docs/limits/fair-use-guidelines)
2. Create a dedicated review database in an approved PostgreSQL account. In Render, set `APP_ENV=production`, `DATABASE_URL`, a strong random `JWT_SECRET`, a Fernet `DOCUMENT_ENCRYPTION_KEY`, and exact comma-separated HTTPS frontend origins in `CORS_ORIGINS`. A stable Vercel branch URL avoids a new origin per preview. Set the API URL in the Vercel Preview environment and redeploy after changing it.
3. For review accounts, set `GOCITY_ENABLE_REVIEW_ACCOUNTS=1` and supply distinct strong passwords in the three `GOCITY_REVIEW_*_PASSWORD` variables through Render secrets. This is only for a dedicated review database with synthetic data. Disable the bootstrap flag and remove the three provisioning secrets after the first successful start. Share those passwords privately with authorized testers. The role numbers are the ones listed above.
4. Use synthetic documents for the driver’s onboarding and admin review. Select cash or direct UPI as a booking method during testing. Use password sign-in while Twilio Verify is being configured. Keep review access scoped to authorized testers.
5. Verify HTTPS, API health, role-based access and a complete ride in a browser. Capture screenshots only after verifying the actual deployment. Check the PostgreSQL CI result before reporting concurrency as verified.

See [environment configuration](.env.example) and the [deployment report](DEPLOYMENT_REPORT.md) for credential names and outstanding verification.

### Verify login on Vercel

1. Open `/api/health` on the FastAPI service URL. A healthy service returns `{"status":"ok","database":"connected"}`. If the service fails to start, check the Render logs for database and migration errors.
2. Set `CORS_ORIGINS` on the API service to the exact Vercel site origin, such as `https://gocity-pi.vercel.app`. If you use multiple domains, list their origins separated by commas.
3. In Vercel → Settings → Environment Variables, set `VITE_API_URL` to the FastAPI service's HTTPS origin for Production (and Preview if used), then redeploy. If a dashboard build command override is set, clear it to use `vercel.json`. [Vercel environment variables](https://vercel.com/docs/environment-variables/managing-environment-variables)
4. Try password sign-in with an account from the hosted database, or use **Create account** to register a rider.
5. Set `BREVO_API_KEY`, `BREVO_SENDER_EMAIL`, and `BREVO_SENDER_NAME` in Render. The sender must be verified in Brevo. After the database migration and API deploy, verify email registration, OTP sign-in, and password reset with a mailbox you control. Existing accounts can sign in with their password and add a verified recovery email in **Account settings**. [Brevo transactional email](https://developers.brevo.com/reference/send-transac-email)
6. If you also use SMS OTP, set `OTP_PROVIDER=twilio`, `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, and the three distinct `TWILIO_VERIFY_LOGIN_SID`, `TWILIO_VERIFY_RESET_SID`, and `TWILIO_VERIFY_PHONE_SID` service IDs in Render. The frontend offers SMS when Twilio is configured. [Twilio Verify](https://www.twilio.com/docs/verify/api)

## Verification

```powershell
npm.cmd run build
npm.cmd run test:sites
$env:DATABASE_URL = "sqlite:///./.tools/gocity-test.db"
python -m pytest -q backend
```

The browser suite uses its own SQLite database and Chrome profile. Run `npm.cmd run test:browser` with local ports 5173 and 8000 free. A temporary Chrome executable path can be configured with `GOCITY_QA_CHROME`. GitHub Actions also runs the backend suite on a Linux PostgreSQL service, including the concurrent acceptance test. To run it against a dedicated approved PostgreSQL test database, set `GOCITY_TEST_POSTGRES_URL` in the process environment and run `python -m pytest -q backend/test_dispatch.py`. The test creates and drops a dedicated schema and requires permission to create it.

Government verification, production SMS and push, Google Maps, payment collection and subscriptions require adapters and approved provider credentials. Current mapping uses OpenStreetMap tiles and OSRM. The existing trip and fare records represent application activity. [Development notes](DEVELOPMENT.md)
