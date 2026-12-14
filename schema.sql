-- SIHOTEL schema (SQLite, 3NF). Pola query dulu: lihat docs/03-ARSITEKTUR-DATABASE.md
CREATE TABLE IF NOT EXISTS users(
  id INTEGER PRIMARY KEY, username TEXT NOT NULL UNIQUE, password_hash TEXT NOT NULL,
  full_name TEXT NOT NULL, role TEXT NOT NULL CHECK(role IN ('admin','front_office','housekeeping','viewer')),
  is_active INTEGER NOT NULL DEFAULT 1);
CREATE TABLE IF NOT EXISTS room_types(
  id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE, name TEXT NOT NULL,
  base_rate INTEGER NOT NULL CHECK(base_rate>0), capacity INTEGER NOT NULL CHECK(capacity>0),
  amenities TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS rooms(
  id INTEGER PRIMARY KEY, number TEXT NOT NULL UNIQUE,
  room_type_id INTEGER NOT NULL REFERENCES room_types(id), floor INTEGER NOT NULL DEFAULT 1,
  status TEXT NOT NULL DEFAULT 'TERSEDIA'
    CHECK(status IN ('TERSEDIA','TERISI','KOTOR','DIBERSIHKAN','MAINTENANCE')));
CREATE TABLE IF NOT EXISTS guests(
  id INTEGER PRIMARY KEY, name TEXT NOT NULL, phone TEXT NOT NULL DEFAULT '',
  email TEXT NOT NULL DEFAULT '', id_card TEXT NOT NULL DEFAULT '', address TEXT NOT NULL DEFAULT '',
  created_at TEXT NOT NULL DEFAULT (datetime('now')));
CREATE TABLE IF NOT EXISTS reservations(
  id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE,
  guest_id INTEGER NOT NULL REFERENCES guests(id), room_id INTEGER NOT NULL REFERENCES rooms(id),
  check_in TEXT NOT NULL, check_out TEXT NOT NULL CHECK(check_out>check_in),
  guests_count INTEGER NOT NULL DEFAULT 1 CHECK(guests_count>0),
  nightly_rate INTEGER NOT NULL CHECK(nightly_rate>0), total_amount INTEGER NOT NULL CHECK(total_amount>0),
  status TEXT NOT NULL DEFAULT 'BOOKED'
    CHECK(status IN ('BOOKED','CHECKED_IN','CHECKED_OUT','CANCELLED','NO_SHOW')),
  source TEXT NOT NULL DEFAULT 'WALK_IN' CHECK(source IN ('WALK_IN','TELEPON','OTA','WEBSITE')),
  notes TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL DEFAULT (datetime('now')));
CREATE TABLE IF NOT EXISTS payments(
  id INTEGER PRIMARY KEY, reservation_id INTEGER NOT NULL REFERENCES reservations(id),
  amount INTEGER NOT NULL CHECK(amount>0),
  method TEXT NOT NULL CHECK(method IN ('TUNAI','TRANSFER','QRIS','KARTU')),
  paid_at TEXT NOT NULL DEFAULT (datetime('now')));
CREATE TABLE IF NOT EXISTS housekeeping_tasks(
  id INTEGER PRIMARY KEY, room_id INTEGER NOT NULL REFERENCES rooms(id),
  task_type TEXT NOT NULL DEFAULT 'BERSIHKAN' CHECK(task_type IN ('BERSIHKAN','GANTI_LINEN','INSPEKSI','PERBAIKAN_RINGAN')),
  status TEXT NOT NULL DEFAULT 'PENDING' CHECK(status IN ('PENDING','IN_PROGRESS','DONE')),
  assigned_to TEXT NOT NULL DEFAULT '', notes TEXT NOT NULL DEFAULT '',
  created_at TEXT NOT NULL DEFAULT (datetime('now')), completed_at TEXT);
CREATE TABLE IF NOT EXISTS audit_log(
  id INTEGER PRIMARY KEY, user_id INTEGER REFERENCES users(id), action TEXT NOT NULL,
  entity TEXT NOT NULL, entity_id INTEGER, detail TEXT NOT NULL DEFAULT '',
  created_at TEXT NOT NULL DEFAULT (datetime('now')));
-- Index hanya untuk kolom WHERE/JOIN/ORDER BY nyata
CREATE INDEX IF NOT EXISTS idx_rooms_status ON rooms(status);
CREATE INDEX IF NOT EXISTS idx_res_room_dates ON reservations(room_id, check_in, check_out);
CREATE INDEX IF NOT EXISTS idx_res_status_dates ON reservations(status, check_in, check_out);
CREATE INDEX IF NOT EXISTS idx_res_guest ON reservations(guest_id);
CREATE INDEX IF NOT EXISTS idx_pay_res ON payments(reservation_id);
CREATE INDEX IF NOT EXISTS idx_hk_status ON housekeeping_tasks(status, created_at);
CREATE INDEX IF NOT EXISTS idx_audit_created ON audit_log(created_at);
