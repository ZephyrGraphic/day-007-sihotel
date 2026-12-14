# 02 — Analisis Sistem

## Proses saat ini vs usulan
Saat ini: reservasi dicatat manual, ketersediaan dicek dari ingatan, status kebersihan disampaikan lisan, tagihan dihitung ulang saat check-out. Usulan: satu sumber kebenaran — reservasi, pembayaran, dan status kamar saling mengunci lewat aturan server.

## Use case inti
Buat reservasi → (bayar bertahap) → check-in → check-out (wajib lunas) → tugas HK otomatis → kamar bersih → TERSEDIA. Jalur batal: BOOKED → CANCELLED membebaskan rentang tanggal.

## Surface-area scan
- **Sumber data**: input front office/housekeeping; seed demo bertanggal relatif agar dashboard selalu hidup.
- **Komponen bersama**: status kamar digerakkan tiga modul (reservasi, HK, admin) — dijaga aturan: kamar TERISI tidak bisa diubah statusnya manual.
- **Kesegaran data**: dashboard dihitung langsung dari tabel, tanpa cache.
- **Privasi**: nomor KTP/paspor tamu tersimpan apa adanya (catatan audit: enkripsi at-rest belum ada).
- **Edge state**: rentang bersebelahan (check-in = check-out tamu sebelumnya) diizinkan; reservasi batal tidak memblokir; bayar melebihi sisa ditolak; check-in kamar kotor ditolak; daftar kosong menampilkan pesan manusiawi.
