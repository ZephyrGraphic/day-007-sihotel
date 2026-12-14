# 03 — Arsitektur Database

Mengikuti skill `database-architecture`: pola query dulu, 3NF, index hanya pada kolom WHERE/JOIN/ORDER BY nyata, parameterized query, tanpa `SELECT *`, list berpaginasi (LIMIT/OFFSET, maks 200).

## Pola query utama
1. Anti-overlap: `reservations WHERE room_id=? AND status IN ('BOOKED','CHECKED_IN') AND check_in<? AND check_out>?` → index `(room_id, check_in, check_out)`.
2. Ketersediaan: `NOT EXISTS` subquery yang sama + `capacity>=?` dan `status<>'MAINTENANCE'`.
3. Dashboard: agregat per status kamar/reservasi dan tanggal hari ini → index `(status, check_in, check_out)`, `rooms(status)`.
4. Sisa tagihan: LEFT JOIN agregat `payments GROUP BY reservation_id` → index `payments(reservation_id)`.
5. Antrean HK: urut status lalu terbaru → index `(status, created_at)`.

## Skema (3NF)
`users`, `room_types`, `rooms` (FK tipe), `guests`, `reservations` (FK tamu+kamar, tarif snapshot agar perubahan tarif tidak mengubah tagihan lama), `payments` (FK reservasi), `housekeeping_tasks` (FK kamar), `audit_log`. UNIQUE: username, kode tipe, nomor kamar, kode reservasi. CHECK: status, metode bayar, nominal positif, `check_out>check_in`. Foreign key aktif (`PRAGMA foreign_keys=ON`).

SQLite dipilih sesuai stack baku pipeline (embedded, satu file); jalur naik kelas ke PostgreSQL tidak mengubah model relasionalnya.
