-- Local development fare categories. Use backend/seed.py to create hashed demo account credentials.
INSERT INTO fares (category, base_fare, per_km, included_km, pricing_version, active)
VALUES
  ('Bike Taxi', 20, 8, 2, 'distance-v1', TRUE),
  ('Auto Rickshaw', 25, 20, 1.2, 'distance-v1', TRUE),
  ('Mini Car', 60, 20, 3, 'distance-v1', TRUE),
  ('Sedan', 72, 24, 3, 'distance-v1', TRUE),
  ('SUV', 90, 30, 3, 'distance-v1', TRUE),
  ('Premium Car', 110, 28, 0, 'distance-v1', TRUE),
  ('Bike Courier', 30, 10, 2, 'distance-v1', TRUE),
  ('Small Parcel', 30, 10, 2, 'distance-v1', TRUE),
  ('Auto Cargo', 80, 18, 0, 'distance-v1', TRUE),
  ('Mini Tempo', 100, 22, 0, 'distance-v1', TRUE),
  ('Pickup Truck', 150, 26, 0, 'distance-v1', TRUE),
  ('Large Tempo', 180, 30, 0, 'distance-v1', TRUE),
  ('Truck', 260, 38, 0, 'distance-v1', TRUE)
ON CONFLICT (category) DO NOTHING;
