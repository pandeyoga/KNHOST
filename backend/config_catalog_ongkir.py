"""G4-A — pengaturan ONGKOS KIRIM yang ditanggung pelanggan (sub-judul "Ongkos kirim ke pelanggan", kelompok Penjualan).

  * `sales.ongkir_tagih_aktif` — sakelar per PT, bawaan TIDAK: ongkir tetap tercatat sebagai biaya, tidak ada tagihan baru.
  * `sales.ongkir_ppn_aktif` — ongkir yang ditagih dikenai PPN, bawaan TIDAK. Tarifnya bukan di sini: dibaca dari aturan
    pajak PT yang sudah ada (`config_service.compute_tax`), jadi PT non-PKP tetap nol.
Pembaca: `services/ongkir_nota.py`.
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
