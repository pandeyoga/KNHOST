"""VP-1 (U01) — sakelar artikel dengan beberapa pemasok (`docs/gelombang-besar/SPEK_VARIAN_PEMASOK.md` §5).

Sementara: dinyalakan per PT sesudah penjualan, pembelian, dan barang masuk mengenal versi warna (VP-3 sampai VP-5) dan
artikel PT itu sudah dipindahkan ke kode pendek (VP-2); dihapus sesudah semua PT memakainya. Pembacanya satu:
`services/varian_pemasok_service.py:dibuka`.
"""
from config_registry import E

E("katalog.pemasok_kedua", group="stok", section="artikel-pemasok", type="bool", default=False,
  scopes=("global", "entity"), permission=("settings", "manage"), bertanggal=False,
  label="Satu artikel boleh dari beberapa pemasok",
  help=("Bila ya, kain yang sama dari pemasok lain menjadi varian baru di artikel yang sama, dan kode artikel baru tidak lagi "
        "memuat asal dan pemasok. Bila tidak, satu artikel hanya untuk satu pemasok, seperti selama ini."),
  impact=("Nyalakan hanya sesudah artikel PT ini dipindahkan ke kode pendek. Mematikannya lagi tidak menghapus varian yang "
          "sudah ada; yang berhenti hanya pembuatan varian dari pemasok kedua."),
  example="Ya → CERUTY dari Gistex dan CERUTY dari Suritex menjadi satu artikel dengan dua varian per warna",
  consumers=("services/varian_pemasok_service.py:dibuka",), risk="high", requires_reason=True,
  # Dibuka (`status` dihapus) hanya sesudah VP-3, VP-4, dan VP-5 terpasang. Sesudah itu `periksa_nyala` tetap menahan PT yang
  # artikelnya belum dipindahkan.
  status="not_used", not_used_reason=("Belum bisa dinyalakan: layar jual, pembelian, dan barang masuk belum membedakan dua pemasok "
                                      "untuk satu warna, jadi stoknya akan tercampur. Dibuka sesudah ketiganya selesai."))
