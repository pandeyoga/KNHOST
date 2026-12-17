# Format skenario Flow Krusial Sales (`src/skenario/S<n>.json`)

Satu berkas per alur. Dibaca pembangun deck (`src/ppt/siapkan_data.py` → `buat_ppt_krusial.js`). Bahasa Indonesia, kalimat
pendek, istilah layar ditulis persis seperti di layar. Tombol ditulis `[[Nama tombol]]`, isian `*Nama isian*`, menu
`Penjualan › Pesanan` (pemisah `›`).

```json
{
  "kode": "S2",
  "judul": "Buat pesanan di POS & gerbang kredit",
  "pengantar": "Satu kalimat: apa alur ini dan kenapa penting bagi Sales.",
  "peran": "Sales · Manajer",                       // peran yang terlibat, urut kemunculan
  "konsep": ["3–5 butir aturan yang harus dipahami (≤ 240 huruf per butir)"],
  "alur": [                                        // diagram berlajur: satu simpul per langkah bisnis, 6–12 simpul
    {"peran": "Sales", "label": "Pilih toko di POS"},
    {"peran": "Sistem", "label": "Cek plafon", "cabang": "Lewat plafon → minta izin kredit"}
  ],
  "dokumen_per_tahap": [                           // 4–8 baris: dokumen yang lahir & apakah buku (jurnal) berubah
    {"tahap": "SO dibuat", "dokumen": "Pesanan penjualan (SO)", "buku": "Tidak ada jurnal — roll dicadangkan"}
  ],
  "titik_kontrol": ["3–6 butir: apa yang ditahan/ditolak sistem dan oleh siapa diputus (≤ 140 huruf)"],
  "kesalahan_umum": ["2–4 butir kesalahan yang sering terjadi di lapangan"],
  "catatan_pelatih": "Persiapan data, urutan peragaan, hal yang harus dikembalikan.",
  "langkah": [                                     // HANYA langkah yang benar-benar dijalankan skrip uji dan LULUS
    {
      "no": 1,
      "peran": "Sales",                            // Sales · Admin Sales · Manajer · Finance · Gudang · Sistem
      "menu": "Penjualan › POS",                   // di mana (menu › tab / nama jendela)
      "aksi": "Ketik nama toko di [[Cari toko]], lalu klik barisnya.",
      "isi": "Cari toko: Latihan A · Toko …",      // opsional; kosongkan bila tidak ada isian
      "hasil": "Yang harus terlihat — kutip teks layar yang sebenarnya dari hasil uji (pesan, status, angka).",
      "gambar": "uji/hasil/S2/03-pilih-toko.png"   // tangkapan layar langkah ini (relatif ke folder 2026-12-17_sales)
    }
  ]
}
```

Aturan:
- **Setiap langkah = satu langkah uji** di `uji/S<n>_*.js` (`run.step(no, peran, aksi, hasil, fn)`) yang lulus; teks `hasil` diambil
  dari layar yang sebenarnya (bukan dari kode). Gambar diambil SESUDAH aksi, saat hasilnya terlihat.
- Tangkapan layar: viewport 1366×900, skala 1, satu layar penuh (bukan elemen), kecuali dialog kecil yang lebih jelas bila
  dipotret dengan latarnya.
- 5–8 langkah bergambar per alur ("layar kunci"); langkah persiapan lewat API tidak dimasukkan ke `langkah`.
- Wewenang = izin: bila tombol hanya tampil bagi pemegang izin tertentu, sebut izinnya di `konsep` atau `titik_kontrol`
  (label "Modul › aksi").
