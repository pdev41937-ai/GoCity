-- GoCity Cruiser PostgreSQL schema generated from backend/models.py.
-- Use Alembic to apply changes to a database.

CREATE TABLE users (
	id SERIAL NOT NULL, 
	name VARCHAR(100) NOT NULL, 
	phone VARCHAR(16) NOT NULL, 
	password_hash VARCHAR(255), 
	role VARCHAR(20) NOT NULL, 
	language VARCHAR(5), 
	is_verified BOOLEAN, 
	photo_url VARCHAR(500), 
	created_at TIMESTAMP WITHOUT TIME ZONE, 
	PRIMARY KEY (id)
);

CREATE INDEX ix_users_role_phone ON users (role, phone);

CREATE UNIQUE INDEX ix_users_phone ON users (phone);

CREATE TABLE otp_challenges (
	id SERIAL NOT NULL, 
	phone VARCHAR(16) NOT NULL, 
	purpose VARCHAR(30) NOT NULL, 
	otp_hash VARCHAR(255) NOT NULL, 
	expires_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	attempts INTEGER, 
	used BOOLEAN, 
	created_at TIMESTAMP WITHOUT TIME ZONE, 
	PRIMARY KEY (id)
);

CREATE INDEX ix_otp_challenges_phone ON otp_challenges (phone);

CREATE TABLE otp_throttles (
	key VARCHAR(64) NOT NULL, 
	attempts INTEGER NOT NULL, 
	resets_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	PRIMARY KEY (key)
);

CREATE TABLE fares (
	id SERIAL NOT NULL, 
	category VARCHAR(50) NOT NULL, 
	base_fare FLOAT NOT NULL, 
	per_km FLOAT NOT NULL, 
	included_km FLOAT DEFAULT '0' NOT NULL, 
	pricing_version VARCHAR(36) DEFAULT 'legacy' NOT NULL, 
	active BOOLEAN, 
	PRIMARY KEY (id), 
	UNIQUE (category)
);

CREATE TABLE commission_policy (
	id SERIAL NOT NULL, 
	basic_bps INTEGER NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT ck_basic_commission_range CHECK (basic_bps BETWEEN 0 AND 10000)
);

CREATE TABLE payment_events (
	id VARCHAR(120) NOT NULL, 
	event VARCHAR(40) NOT NULL, 
	created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	PRIMARY KEY (id)
);

CREATE TABLE bookings (
	id SERIAL NOT NULL, 
	reference VARCHAR(20) NOT NULL, 
	user_id INTEGER NOT NULL, 
	service VARCHAR(20) NOT NULL, 
	option_name VARCHAR(50) NOT NULL, 
	pickup VARCHAR(255) NOT NULL, 
	dropoff VARCHAR(255) NOT NULL, 
	status VARCHAR(30), 
	payment_method VARCHAR(20), 
	price FLOAT NOT NULL, 
	fare_breakdown JSON, 
	commission_snapshot JSON, 
	completed_at TIMESTAMP WITHOUT TIME ZONE, 
	recipient_name VARCHAR(100), 
	recipient_phone VARCHAR(16), 
	notes TEXT, 
	driver_id INTEGER, 
	ride_start_otp VARCHAR(6), 
	delivery_otp VARCHAR(6), 
	route JSON, 
	package JSON, 
	scheduled_at TIMESTAMP WITHOUT TIME ZONE, 
	code_attempts INTEGER DEFAULT '0' NOT NULL, 
	rating INTEGER, 
	feedback TEXT, 
	created_at TIMESTAMP WITHOUT TIME ZONE, 
	PRIMARY KEY (id), 
	FOREIGN KEY(user_id) REFERENCES users (id), 
	FOREIGN KEY(driver_id) REFERENCES users (id)
);

CREATE INDEX ix_bookings_status_service ON bookings (status, service);

CREATE UNIQUE INDEX ix_bookings_reference ON bookings (reference);

CREATE INDEX ix_bookings_user_status ON bookings (user_id, status);

CREATE UNIQUE INDEX uq_active_driver_booking ON bookings (driver_id) WHERE status IN ('accepted','arriving','arrived','in_progress','package_picked_up','out_for_delivery');

CREATE TABLE driver_profiles (
	id SERIAL NOT NULL, 
	user_id INTEGER NOT NULL, 
	city VARCHAR(100) NOT NULL, 
	role VARCHAR(30) NOT NULL, 
	licence_number VARCHAR(50), 
	document_status VARCHAR(20), 
	is_online BOOLEAN, 
	vehicle_category VARCHAR(50), 
	vehicle_number VARCHAR(30), 
	rc_number VARCHAR(50), 
	insurance_number VARCHAR(50), 
	pan_number VARCHAR(20), 
	aadhaar_last4 VARCHAR(4), 
	latitude FLOAT, 
	longitude FLOAT, 
	location_updated_at TIMESTAMP WITHOUT TIME ZONE, 
	rating FLOAT, 
	PRIMARY KEY (id), 
	UNIQUE (user_id), 
	FOREIGN KEY(user_id) REFERENCES users (id)
);

CREATE TABLE audit_logs (
	id SERIAL NOT NULL, 
	actor_id INTEGER, 
	action VARCHAR(100) NOT NULL, 
	details TEXT, 
	created_at TIMESTAMP WITHOUT TIME ZONE, 
	PRIMARY KEY (id), 
	FOREIGN KEY(actor_id) REFERENCES users (id)
);

CREATE TABLE auth_sessions (
	id VARCHAR(48) NOT NULL, 
	user_id INTEGER NOT NULL, 
	expires_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	revoked_at TIMESTAMP WITHOUT TIME ZONE, 
	PRIMARY KEY (id), 
	FOREIGN KEY(user_id) REFERENCES users (id)
);

CREATE INDEX ix_auth_sessions_user_id ON auth_sessions (user_id);

CREATE TABLE support_tickets (
	priority BOOLEAN DEFAULT false NOT NULL, 
	id SERIAL NOT NULL, 
	user_id INTEGER NOT NULL, 
	subject VARCHAR(120) NOT NULL, 
	message TEXT NOT NULL, 
	status VARCHAR(20) NOT NULL, 
	created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(user_id) REFERENCES users (id)
);

CREATE INDEX ix_support_tickets_user_id ON support_tickets (user_id);

CREATE TABLE driver_declines (
	driver_id INTEGER NOT NULL, 
	booking_id INTEGER NOT NULL, 
	created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	PRIMARY KEY (driver_id, booking_id), 
	FOREIGN KEY(driver_id) REFERENCES users (id), 
	FOREIGN KEY(booking_id) REFERENCES bookings (id)
);

CREATE TABLE payment_orders (
	id VARCHAR(32) NOT NULL, 
	owner_id INTEGER NOT NULL, 
	booking_reference VARCHAR(20), 
	category VARCHAR(50), 
	pending_scope VARCHAR(100), 
	provider_order_id VARCHAR(80), 
	provider_payment_id VARCHAR(80), 
	amount_paise BIGINT NOT NULL, 
	mode VARCHAR(8) NOT NULL, 
	status VARCHAR(20) NOT NULL, 
	created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	paid_at TIMESTAMP WITHOUT TIME ZONE, 
	PRIMARY KEY (id), 
	CONSTRAINT ck_order_positive_amount CHECK (amount_paise > 0), 
	CONSTRAINT ck_order_subject CHECK ((booking_reference IS NULL) <> (category IS NULL)), 
	CONSTRAINT ck_order_mode CHECK (mode IN ('test', 'live')), 
	FOREIGN KEY(owner_id) REFERENCES users (id), 
	UNIQUE (booking_reference), 
	FOREIGN KEY(booking_reference) REFERENCES bookings (reference), 
	UNIQUE (pending_scope), 
	UNIQUE (provider_order_id), 
	UNIQUE (provider_payment_id)
);

CREATE INDEX ix_payment_orders_owner_id ON payment_orders (owner_id);

CREATE TABLE payments (
	id SERIAL NOT NULL, 
	booking_reference VARCHAR(20), 
	amount FLOAT NOT NULL, 
	method VARCHAR(20) NOT NULL, 
	status VARCHAR(20) NOT NULL, 
	created_at TIMESTAMP WITHOUT TIME ZONE, 
	PRIMARY KEY (id), 
	FOREIGN KEY(booking_reference) REFERENCES bookings (reference)
);

CREATE UNIQUE INDEX ix_payments_booking_reference ON payments (booking_reference);

CREATE TABLE private_files (
	id SERIAL NOT NULL, 
	owner_id INTEGER NOT NULL, 
	booking_reference VARCHAR(20), 
	kind VARCHAR(40) NOT NULL, 
	media_type VARCHAR(40) NOT NULL, 
	content BYTEA NOT NULL, 
	created_at TIMESTAMP WITHOUT TIME ZONE, 
	PRIMARY KEY (id), 
	UNIQUE (owner_id, kind), 
	FOREIGN KEY(owner_id) REFERENCES users (id), 
	FOREIGN KEY(booking_reference) REFERENCES bookings (reference)
);

CREATE TABLE driver_subscriptions (
	id SERIAL NOT NULL, 
	driver_id INTEGER NOT NULL, 
	category VARCHAR(50) NOT NULL, 
	payment_order_id VARCHAR(32) NOT NULL, 
	starts_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	expires_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT ck_subscription_term CHECK (expires_at > starts_at), 
	FOREIGN KEY(driver_id) REFERENCES users (id), 
	UNIQUE (payment_order_id), 
	FOREIGN KEY(payment_order_id) REFERENCES payment_orders (id)
);

CREATE INDEX ix_driver_subscriptions_driver_id ON driver_subscriptions (driver_id);

CREATE TABLE refunds (
	id VARCHAR(32) NOT NULL, 
	order_id VARCHAR(32) NOT NULL, 
	provider_refund_id VARCHAR(80), 
	status VARCHAR(20) NOT NULL, 
	created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (order_id), 
	FOREIGN KEY(order_id) REFERENCES payment_orders (id), 
	UNIQUE (provider_refund_id)
);
