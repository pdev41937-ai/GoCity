# GoCity hosted demo

Use a separate Vercel project, Render web service and PostgreSQL instance. Initialize the database empty and share the demo access key only with invited testers. The frontend has a public invitation screen. FastAPI authorizes all demo data and OTP requests with a time-limited invitation grant, then authorizes account data with a separate demo session.

## Render

For Blueprint setup, select the `hosted-demo` branch and enter `render.hosted-demo.yaml` as the Blueprint Path. Review the resource list for a new `gocity-demo-api` service and a new `gocity-hosted-demo-db` database. Enter the exact demo Vercel origin when prompted. The Blueprint links the private database and generates the invite and signing secrets independently. Retrieve `HOSTED_DEMO_ACCESS_KEY` from the demo service's Environment tab to invite testers. It selects Render's free plans, subject to the workspace's free-instance limits.

### Manual setup

Create an isolated PostgreSQL instance in the same Render region as the demo API. Set the database name to `gocity_hosted_demo` and its user to `gocity_hosted_demo_app`. Use the instance's internal connection URL for the new web service. Disable external database access if it is unnecessary. The start command checks for non-demo accounts before applying migrations.

Create a separate Python web service from the GoCity repository. Point it at the `hosted-demo` branch if you use the separate branch for this rollout. Use `pip install -r backend/requirements.txt` as the build command, `sh scripts/start-backend.sh` as the start command, and `/api/health` as the health check. Select a service name such as `gocity-demo-api`.

| Environment key | Value |
| --- | --- |
| `APP_ENV` | `hosted-demo` |
| `GOCITY_AUTH_MODE` | `sms` |
| `OTP_PROVIDER` | `hosted-demo` |
| `HOSTED_DEMO_DATABASE_URL` | Internal connection URL for `gocity_hosted_demo`, using `gocity_hosted_demo_app` |
| `HOSTED_DEMO_JWT_SECRET` | Independent random secret, at least 32 characters |
| `HOSTED_DEMO_ACCESS_KEY` | A different random invite key, at least 32 characters |
| `HOSTED_DEMO_FRONTEND_ORIGIN` | The exact demo origin, for example `https://gocity-demo.vercel.app` |

Generate the two secrets independently and enter them in Render. Keep `DATABASE_URL`, `JWT_SECRET`, `DEMO_OTP` and production provider credentials unset on this service. The server defines `123456` for the demo. Rotating `HOSTED_DEMO_ACCESS_KEY` invalidates prior invite grants. Account sessions are signed independently of the invite and production secrets.

## Vercel

Import the repository as a separate Vite project such as `gocity-demo`. Match its production branch to the demo Render service's branch. Use the repository's `vercel.json` and set these values in the demo project's Production environment. Use the actual URLs assigned to your services.

| Environment key | Value |
| --- | --- |
| `VITE_HOSTED_DEMO` | `true` |
| `VITE_API_URL` | The demo Render HTTPS origin, for example `https://gocity-demo-api.onrender.com` |

Deploy after setting the variables. Check that the demo Render URL plus `/api/health` returns `{"status":"ok","database":"connected","hosted_demo":true}` and that an unauthenticated request to `/api/auth/options` returns HTTP `403`. Open the Vercel demo URL, enter the invite key, select **Continue as User**, enter a synthetic phone number, and choose **Send OTP**. Enter `123456` and click **Verify & Continue** to open the User Dashboard. User and Rider dashboards are available. Booking creation, driver availability changes, live dispatch, document uploads, and payment actions are blocked at the API.
