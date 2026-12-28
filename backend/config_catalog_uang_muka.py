"""G5-B (E7 + VB-4) — pengaturan UANG MUKA PEMASOK (`docs/superpowers/plans/2026-11-29-g5-b-uang-muka.md`).

Kunci di sub-judul "Uang muka pemasok" kelompok "Pembelian, makloon & tagihan pemasok":
  * `finance.potong_uang_muka_pemasok` — potong otomatis uang muka pemasok (uang muka langsung UMP, lebih bayar, kasus)
    saat membayar tagihan berikutnya pihak itu di PT yang sama, dan saat faktur jasa mitra makloon dicocokkan (O9-3).
    Bawaan YA = keputusan pemilik E7 ("dipotong otomatis saat bayar tagihan berikutnya"). Kas yang diminta pembayar tidak
    berubah: potongan hanya mengisi sisa tagihan sesudah kas.
Kontrol dua orang (`kontrol.uang_muka_pemasok_langsung.*`) ada di `config_catalog_kontrol.py` (satu tempat semua aksi).
"""
from config_registry import E

_GE = ("global", "entity")

E("finance.potong_uang_muka_pemasok", group="pembelian", section="uang-muka-pemasok", type="bool", default=True,
  scopes=_GE, permission=("settings", "manage"), bertanggal=False,
  label="Potong uang muka pemasok saat bayar tagihan",
  help=("Bila ya, saat tagihan pemasok dibayar (atau faktur jasa mitra makloon dicocokkan), sisa tagihan yang tidak "
        "dibayar kas otomatis dipotong dari uang muka pemasok itu di PT yang sama, mulai dari yang tertua. Jaminan tidak "
        "pernah dipotong otomatis."),
  impact=("Bila tidak, uang muka hanya dipakai bila pembayar memilih potongannya sendiri; sisa tagihan tetap terbuka "
          "dan uang mukanya tetap tercatat."),
  example="Ya · uang muka Rp 2.000.000, tagihan Rp 1.500.000 dibayar tanpa kas → tagihan lunas, sisa uang muka Rp 500.000",
  consumers=("services/ap_payment_service.py:usulan_potongan", "services/makloon_ap_service.py:match_invoice"),
  risk="high", requires_reason=True)

E("finance.potong_nota_debit_pemasok", group="pembelian", section="uang-muka-pemasok", type="bool", default=True,
  scopes=_GE, permission=("settings", "manage"), bertanggal=False,
  label="Potong nota debit retur saat bayar pemasok",
  help=("Bila ya, saat tagihan atau kontrabon pemasok dibayar, sisa yang tidak dibayar kas otomatis dipotong dari barang yang "
        "sudah diretur ke pemasok itu (nota debit), sebelum uang mukanya. Yang tertua dipakai lebih dulu."),
  impact=("Bila tidak, nota debit hanya dipakai bila pembayar memilih potongannya sendiri. Form Bayar tetap menyebut nota debit "
          "yang belum dipotong."),
  example="Ya · nota debit Rp 400.000, tagihan Rp 2.000.000 → kas yang diusulkan Rp 1.600.000",
  consumers=("services/ap_payment_service.py:_usulan_nota",),
  risk="high", requires_reason=True)
