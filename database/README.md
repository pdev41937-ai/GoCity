# GoCity database

SQLAlchemy models and Alembic are the source of truth. The PostgreSQL snapshot in `schema.sql` is a readable reference. Use `python -m alembic -c backend/alembic.ini upgrade head` to initialize or update a database. SQLite is the default for local development. Set `DATABASE_URL` to your PostgreSQL or Neon connection string for a hosted database.

| Table | What it stores |
| --- | --- |
| `users` | Accounts, role, mobile, password hash and display preferences. |
| `auth_sessions` | Expiring, revocable sign-ins owned by an account. |
| `otp_challenges` | Hashed verification codes, expiry and used/attempt counters. Phone is stored separately because verification can start before an account exists. |
| `driver_profiles` | One driver application per account, vehicle category, review state and latest location. |
| `bookings` | The requesting account, optional assigned driver, service, route, optional scheduled time, stage, fare and feedback. |
| `fares` | An administrator-configurable base rate and distance rate per vehicle category. |
| `payments` | Optional payment records linked to a unique booking. The direct cash and UPI UI records the booking method. |
| `private_files` | Encrypted documents and booking pictures. Each row belongs to an account and may link to one booking. |
| `support_tickets` | Support messages, owner and resolution status. |
| `audit_logs` | Administrative and document events, linked to the account that acted. |

A rider owns their bookings. A driver account can be assigned multiple historical bookings and at most one active booking. PostgreSQL locks the driver and booking during acceptance. The partial unique index on active assignments protects across concurrent updates. The route and package JSON fields retain quote and delivery details with the booking. Fares are calculated with decimal arithmetic and rounded to paise before storage.

`seed.sql` loads development fare examples. Use `python backend/seed.py` to create local sample accounts with Argon2 password hashes.
