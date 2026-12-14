# 04 — Analisis Data & KPI Dashboard

| KPI | Definisi |
|---|---|
| Okupansi % | kamar TERISI ÷ kamar yang bisa dijual (semua kecuali MAINTENANCE) × 100 |
| Kamar tersedia/kotor/maintenance | hitungan per status kamar |
| Kedatangan hari ini | reservasi BOOKED dengan check-in = hari ini |
| Keberangkatan hari ini | reservasi CHECKED_IN dengan check-out = hari ini |
| Pendapatan terbayar | Σ seluruh pembayaran tercatat |
| Sisa tagihan aktif | Σ (total − terbayar) untuk reservasi BOOKED/CHECKED_IN |
| ADR (Average Daily Rate) | Σ total reservasi CHECKED_IN/CHECKED_OUT ÷ Σ malam terjual |
| Tugas HK terbuka | tugas berstatus selain DONE |

Insight dari data seed (14 Des 2026): okupansi 27,3% (3/11 kamar jual), ADR Rp594.444, pendapatan terbayar Rp3.700.000, sisa tagihan aktif Rp5.650.000 — sisa besar terutama Suite yang baru terbayar sebagian, sinyal front office menagih sebelum check-out. Sumber reservasi tercatat (WALK_IN/TELEPON/OTA/WEBSITE) untuk membaca kanal penjualan dominan.
