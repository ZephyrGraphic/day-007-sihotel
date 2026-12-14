# 06 — Audit SIHOTEL

Tanggal audit: 14 Desember 2026 (hari ke-7).

## Hasil uji (apa adanya)
- **19 unittest LULUS** (0,64 dtk): total & malam, rentang tanggal tidak valid, anti-overlap (termasuk rentang bersebelahan diizinkan dan pembatalan membebaskan kamar), kapasitas, kamar maintenance, duplikat nomor/kode, validasi email, aturan pembayaran (bertahap, melebihi sisa, metode tidak valid, sudah lunas), check-in (jadwal, kamar kotor, dua kali), check-out wajib lunas + tugas HK otomatis, alur HK memulihkan status kamar, kamar terisi terkunci, ketersediaan, KPI dashboard, hash password.
- **Uji asap HTTP lulus** terhadap server yang benar-benar jalan di port 8007: health 200, tanpa login 401, login salah 401, login admin 200, dashboard/rooms/guests/reservations/housekeeping/availability/audit 200, CSV reservasi & kamar 200, viewer menulis 403, housekeeping membuat reservasi 403, overlap via HTTP 400 dengan kode penabrak, check-out belum lunas 400 dengan nominal sisa.
- **Screenshot Playwright Chromium 1440×900 terverifikasi visual**: login, dashboard (okupansi 27,3%, papan 12 kamar), dan tabel reservasi terisi 8 baris data seed.

## Keamanan
Password PBKDF2-HMAC-SHA256 200.000 iterasi + salt acak, perbandingan `hmac.compare_digest`, sesi token acak cookie HttpOnly SameSite=Lax, RBAC ditegakkan server per endpoint, parameterized query di semua akses data, output frontend di-escape, audit log untuk aksi tulis.

## Sisa risiko (jujur)
1. Akun demo berpassword lemah dan tercantum di halaman login — wajib diganti/dihapus sebelum produksi.
2. HTTP lokal tanpa TLS; jangan expose ke internet tanpa reverse proxy TLS.
3. Belum ada proteksi CSRF token dan rate-limit login.
4. Sesi in-memory: restart server me-logout semua pengguna; tidak cocok multi-instance.
5. Data identitas tamu (KTP/paspor) belum terenkripsi at-rest.
6. Tarif flat per malam; belum ada pajak, biaya layanan, deposit, refund pembatalan, atau tarif musiman.
7. Belum ada integrasi OTA/channel manager; sumber reservasi hanya label.

## Vonis
**LULUS DENGAN CATATAN** — fitur inti reservasi & housekeeping berfungsi penuh dan teruji; catatan di atas wajib dibereskan sebelum dipakai produksi sungguhan.
