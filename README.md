# SIHOTEL — Reservasi & Housekeeping Hotel

Hari ke-7 Program 365 Aplikasi Enterprise. Aplikasi operasional hotel: tipe kamar dan papan status kamar (TERSEDIA/TERISI/KOTOR/DIBERSIHKAN/MAINTENANCE), data tamu, reservasi berkode unik dengan anti double-booking dan cek ketersediaan per rentang tanggal, pembayaran bertahap, check-in/check-out terikat aturan (kamar siap, tagihan lunas), housekeeping otomatis setelah check-out, dashboard KPI okupansi & ADR, ekspor CSV, RBAC empat peran, dan audit log.

## Screenshot

**Halaman login**

![Halaman login](docs/screenshots/login.png)

**Dashboard KPI dan papan kamar**

![Dashboard KPI dan papan kamar](docs/screenshots/dashboard.png)

**Reservasi dan aksi check-in/check-out**

![Reservasi dan aksi check-in/check-out](docs/screenshots/reservasi.png)

## Menjalankan
```bash
python3 app.py
# buka http://127.0.0.1:8007
```
Port dapat diganti lewat variabel `PORT`, lokasi database lewat `SIHOTEL_DB`. Database SQLite dibuat dan di-seed otomatis pada jalan pertama (tanggal seed relatif terhadap hari ini, jadi dashboard selalu terisi). Alternatif Docker: `docker build -t sihotel . && docker run -p 8007:8007 sihotel`.

## Akun demo (ganti sebelum produksi)
| Username | Password | Peran |
|---|---|---|
| admin | admin123 | admin |
| frontoffice | fo123 | front_office |
| housekeeping | hk123 | housekeeping |
| viewer | viewer123 | viewer |

## Fitur inti
- Kamar & tipe: nomor kamar dan kode tipe unik, tarif per malam, kapasitas tamu, status kamar terkunci saat terisi.
- Reservasi: kode `RSV-XXXXXX`, total = malam × tarif snapshot, anti-overlap rentang [check-in, check-out) (bersebelahan boleh), kamar MAINTENANCE dan tamu melebihi kapasitas ditolak, pembatalan membebaskan kamar, cek ketersediaan.
- Pembayaran: bertahap TUNAI/TRANSFER/QRIS/KARTU, melebihi sisa tagihan ditolak.
- Check-in hanya sesuai jadwal dan kamar TERSEDIA; check-out wajib lunas, lalu kamar KOTOR + tugas housekeeping otomatis.
- Housekeeping: PENDING → IN_PROGRESS → DONE menggerakkan kamar KOTOR → DIBERSIHKAN → TERSEDIA.
- Dashboard KPI (okupansi, kedatangan/keberangkatan, pendapatan, sisa tagihan, ADR), ekspor CSV reservasi & kamar, audit log khusus admin, list berpaginasi.

## Pengujian
```bash
python3 -m unittest discover -s tests -v
```
19 unittest aturan bisnis lulus; uji asap HTTP dan audit jujur ada di `docs/06-AUDIT.md`.

## Dokumen
`docs/01-SRS.md` · `docs/02-ANALISIS-SISTEM.md` · `docs/03-ARSITEKTUR-DATABASE.md` · `docs/04-ANALISIS-DATA.md` · `docs/05-UIUX.md` · `docs/06-AUDIT.md` · skema di `schema.sql`.
