# GoCity deployment report

## Delivery state

| Deliverable | Status |
| --- | --- |
| Private GitHub `GoCity` on `main` | Pending authenticated repository access and remote verification |
| Vercel project `gocity` and shareable URL | Pending authenticated project access and Git import |
| Render API URL and API documentation URL | Pending an approved hosted service and an authenticated account |
| Hosted PostgreSQL persistence and concurrency | Pending a dedicated PostgreSQL database. A PostgreSQL CI job is configured. |
| Deployed screenshots, HTTPS, console, responsive and functional checks | Pending actual deployed endpoints |

This report records local preparation and verification. Production readiness is separate from the personal review deployment.

## Local preparation

- Preserved the existing UI, logo, route and fare logic, and booking, rider, driver and administrator flows.
- Vercel uses the existing Vite build and `dist/client` SPA output. The package lock includes Linux dependencies for Vercel builds.
- Render startup applies Alembic migrations, initializes missing fare rules and starts the API. The readiness probe runs a database query and reports HTTP 503 on a database failure.
- Default hosted startup seeds no accounts. A dedicated review instance can provision three separate passwords from its secret manager. Local demo passwords are entered interactively when accounts are created.
- Package exclusions cover secret files, transient databases, dependencies, build artifacts, and local review screenshots. Default fixture data and all required application source are retained.

## Authentication and publication order

1. Authenticate GitHub and Vercel without copying credentials into chat or source files. The official CLI fallback is `gh auth login --hostname github.com --git-protocol https --web`, followed by `gh auth setup-git`, and `npx vercel login`. Complete provider sign-in in your browser. [GitHub CLI sign-in](https://cli.github.com/manual/gh_auth_login) · [Vercel CLI deployment](https://vercel.com/docs/projects/deploy-from-cli)
2. Check the authenticated owner for an existing `GoCity` repository. For an existing repository, update on top of its remote history. For a new repository, create it private with `main`, publish the reviewed source and verify the remote commit and privacy state. [GitHub repository creation](https://cli.github.com/manual/gh_repo_create)
3. Provide an approved Render account or equivalent backend and a dedicated PostgreSQL connection through the service secret manager. Import the Git repo into Vercel and configure the hosts as described in [README.md](README.md). Use an existing eligible Vercel workspace for team or commercial review. Any new paid service requires approval. [Vercel Git integration](https://vercel.com/docs/git/vercel-for-github) · [Vercel fair use](https://vercel.com/docs/limits/fair-use-guidelines)
4. Verify the actual deployment in a browser at desktop and mobile sizes. Check the landing page, credentials and roles, live API calls, maps, fare and both booking flows, manual document review, driver acceptance, earnings, settings and admin screens. Confirm database persistence and PostgreSQL concurrency before setting those fields to Working in the live report.

## Feature availability

The classifications describe the existing application. Hosted checks remain pending until publication.

| Feature | Classification | Current behavior |
| --- | --- | --- |
| Landing, role selection and responsive views | Working locally | Rider, driver and admin views are implemented. |
| Password login and profile/settings | Working locally | Password changes require the current password and revoke existing sessions. |
| OTP sign-in and reset | Demo Mode | Local codes are displayed by the development flow. Hosted SMS provider integration is pending. |
| Pickup/drop, vehicle, pricing, rides, delivery, history | Working locally | MapLibre, OpenStreetMap and OSRM are implemented. Typed addresses require a geocoder. |
| Google Maps | Pending | Browser map and routes provider integrations require implementation. |
| Driver registration, manual documents, availability, acceptance and earnings | Working locally | Use synthetic documents for an isolated review. Decline hides the offer in the current browser view and resets on reload. |
| Official identity verification | Pending | DigiLocker requester integration is absent. |
| Admin workflow | Working locally | Lists, manual verification, fares, ride/delivery records, support and audit views. |
| Cash/direct UPI method and history | Demo Mode | The selected method is recorded. Gateway collection, refunds and settlement are pending. |
| Driver subscriptions | Pending | Plan, billing and entitlement flows await implementation. |

## Credential checklist

| Needed for | Values or access |
| --- | --- |
| GitHub and Vercel | Authenticated accounts, target owner or workspace, and authorization for Vercel to access private `GoCity`. |
| Review API and database | Authenticated Render or approved equivalent, hosted HTTPS API origin, dedicated PostgreSQL `DATABASE_URL`, random `JWT_SECRET`, Fernet `DOCUMENT_ENCRYPTION_KEY`, exact frontend origins and optional distinct review-account passwords. |
| Google Maps | Billing-enabled project where approved, API/referrer-restricted browser key and separate server credential if needed. Secrets belong on the backend. |
| OTP and DigiLocker | Approved SMS or Firebase settings and credentials, plus DigiLocker requester credentials, authorized redirects and sandbox access. |
| Payments and subscriptions | Approved merchant sandbox configuration, backend key secret, signing/webhook secret and approved plans. Test payment or production integration also requires code. |

The review credentials for the three sample mobile numbers are configured privately as described in [README.md](README.md). PostgreSQL testing does not require a change to Windows Application Control. The CI runner or an approved test instance is the supported verification path.
