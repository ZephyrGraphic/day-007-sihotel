# 05 — UI/UX

Mengikuti arah skill enterprise-ui/ui-ux-audit di vault: satu halaman operasional, hierarki KPI dulu baru tabel kerja.

- **Persona**: resepsionis yang butuh jawaban cepat (kamar apa yang kosong, siapa datang hari ini, siapa belum lunas) dan supervisor HK yang butuh antrean tugas.
- **Hierarki**: header identitas + pengguna → kartu KPI → papan kamar → reservasi (aksi kontekstual per status) → housekeeping.
- **Palet konsisten**: teal gelap (#134e4a) sebagai aksen hotel, latar abu terang, badge status, tombol aksi hanya muncul bila relevan (check-in hanya BOOKED, bayar sisa hanya bila belum lunas).
- **Keadaan kosong & error**: pesan manusiawi Bahasa Indonesia dari server ditampilkan apa adanya (mis. kamar sudah dipesan + kode reservasi penabraknya); daftar kosong diberi keterangan.
- **Aksesibilitas**: label aria pada select/tanggal, fokus terlihat, `role=alert` untuk error, tabel menyusut di layar kecil.
