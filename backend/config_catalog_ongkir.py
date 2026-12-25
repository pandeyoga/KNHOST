"""G4-A — pengaturan pengiriman: ONGKOS KIRIM yang ditanggung pelanggan (sub-judul "Ongkos kirim ke pelanggan", kelompok
Penjualan) dan yang dilihat sopir (sub-judul "Kerja gudang", di samping pagar lokasi petugas gudang).

  * `sales.ongkir_tagih_aktif` — sakelar per PT, bawaan TIDAK: ongkir tetap tercatat sebagai biaya, tidak ada tagihan baru.
  * `sales.ongkir_ppn_aktif` — ongkir yang ditagih dikenai PPN, bawaan TIDAK. Tarifnya bukan di sini: dibaca dari aturan
    pajak PT yang sudah ada (`config_service.compute_tax`), jadi PT non-PKP tetap nol.
  * `logistik.sopir_hanya_tugasnya` — bawaan TIDAK: sopir melihat seluas PT-nya (keputusan pemilik 2 Sep 2026). Berlaku untuk
    semua PT sekaligus, karena satu truk boleh membawa barang beberapa PT.
Pembaca: `services/ongkir_nota.py`, `services/tugas_sopir.py`.
"""
from config_registry import E

_GE = ("global", "entity")

E("sales.ongkir_tagih_aktif", group="penjualan", section="ongkir", type="bool", default=False, scopes=_GE,
  permission=("settings", "manage"), bertanggal=False,
  label="Tagih ongkir ke pelanggan",
  help=("Bila ya, ongkir yang ditandai ditanggung pelanggan bisa ditagihkan: masuk ke faktur pesanannya, atau menjadi nota "
        "tersendiri bila fakturnya sudah terbit."),
  impact=("Bila tidak, ongkir tetap dicatat sebagai biaya, tetapi tombol Tagihkan ditolak. Tagihan ongkir yang sudah terbit "
          "tidak berubah."),
  example="Ya untuk PT A · ongkir Rp 350.000 ditanggung Toko Sinar → tagihan Toko Sinar bertambah Rp 350.000",
  consumers=("services/ongkir_nota.py:aturan",), risk="high", requires_reason=True)

E("sales.ongkir_ppn_aktif", group="penjualan", section="ongkir", type="bool", default=False, scopes=_GE,
  permission=("settings", "manage"), bertanggal=False,
  label="Ongkir yang ditagih kena PPN",
  help=("Bila ya, PPN ditambahkan di atas ongkir yang ditagih, dengan tarif PPN penjualan PT itu. Tanyakan dulu ke konsultan "
        "pajak Anda."),
  impact="Hanya berlaku untuk tagihan ongkir baru. PT yang bukan PKP tetap tanpa PPN.",
  example="Tidak · ongkir Rp 350.000 → ditagih Rp 350.000",
  consumers=("services/ongkir_nota.py:aturan",), risk="high", requires_reason=True)

E("logistik.sopir_hanya_tugasnya", group="stok", section="kerja-gudang", type="bool", default=False, scopes=("global",),
  permission=("settings", "manage"), bertanggal=False,
  label="Sopir hanya melihat tugasnya",
  help=("Bila ya, sopir hanya melihat pengiriman dan perjalanan yang ditugaskan kepadanya. Bila tidak, ia melihat semua "
        "pengiriman PT-nya. Di kedua pilihan, ia hanya bisa mengubah kiriman yang ditugaskan kepadanya dan tidak melihat harga."),
  impact=("Berlaku untuk akun yang bisa memperbarui pengiriman, tidak mengatur pengiriman, tidak melihat pesanan, dan cakupan "
          "datanya \"milik sendiri\" di Peran & Hak Akses."),
  example="Tidak · Asep melihat kiriman yang dibawa Beni, tetapi tidak bisa mengisi tanda terimanya",
  consumers=("services/tugas_sopir.py:hanya_tugasnya",), risk="medium")
