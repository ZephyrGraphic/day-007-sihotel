# 01 — SRS SIHOTEL (Reservasi & Housekeeping)

## Masalah bisnis
Hotel kecil-menengah yang mencatat reservasi di buku/WhatsApp rawan double-booking, kamar kotor terjual lagi, tamu check-out dengan tagihan belum lunas, dan manajemen tidak tahu okupansi serta sisa tagihan hari ini.

## Aktor
- **Admin**: semua akses, termasuk tipe kamar, kamar, dan audit log.
- **Front office**: tamu, reservasi, pembayaran, check-in/out, pembatalan.
- **Housekeeping**: status kamar dan tugas kebersihan.
- **Viewer**: hanya membaca dashboard dan daftar.

## Kebutuhan fungsional
1. Login sesi HttpOnly + RBAC empat peran.
2. Tipe kamar (tarif, kapasitas) dan kamar (nomor unik, lantai, status TERSEDIA/TERISI/KOTOR/DIBERSIHKAN/MAINTENANCE).
3. Data tamu dengan validasi email.
4. Reservasi berkode unik: total = malam × tarif snapshot; anti double-booking pada rentang [check-in, check-out); kapasitas tamu ditegakkan; kamar MAINTENANCE tidak bisa dipesan; pembatalan membebaskan kamar.
5. Cek ketersediaan kamar per rentang tanggal dan jumlah tamu.
6. Pembayaran bertahap TUNAI/TRANSFER/QRIS/KARTU, tidak boleh melebihi sisa tagihan.
7. Check-in hanya pada jadwal dan kamar TERSEDIA; check-out hanya bila lunas, lalu kamar KOTOR dan tugas housekeeping dibuat otomatis.
8. Housekeeping PENDING → IN_PROGRESS → DONE menggerakkan status kamar KOTOR → DIBERSIHKAN → TERSEDIA.
9. Dashboard KPI, ekspor CSV reservasi & kamar, audit log khusus admin.

## Kebutuhan non-fungsional
Satu perintah jalan (`python3 app.py`), Python 3.12 stdlib + SQLite, parameterized query, list berpaginasi, password PBKDF2-HMAC-SHA256 200.000 iterasi.
