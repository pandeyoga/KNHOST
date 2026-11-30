"""G4-C (VB-2, rancangan vendor biaya §5.10) — pengaturan TAGIHAN BIAYA (pemasok non-produk, Hutang Biaya).

Kunci di sub-judul "Tagihan biaya (pemasok non-produk)" kelompok "Pembelian, makloon & tagihan pemasok":
  * `tagihan_biaya.aktif` — sakelar per PT: tagihan biaya baru (dan potret Hutang Biaya pada tagihan kampanye vendor
    non-produk) hanya di PT yang menyalakannya. Bawaan TIDAK = perilaku hari ini (anti-tujuan §2: PT yang belum menyala
    tidak berubah). Menyalakannya untuk PT nyata = titik henti H5 (angka dicocokkan pemilik dulu).
  * `tagihan_biaya.wajib_lampiran` — tagihan biaya wajib berlampiran bukti saat diajukan (pola `finance.lpj_wajib_lampiran`);
    bawaan tidak (perilaku hari ini: tidak ada lampiran wajib).
Kontrol dua orang (`kontrol.tagihan_biaya.*`) ada di `config_catalog_kontrol.py` (satu tempat untuk semua aksi).
Pembaca: `services/expense_bill_service.py`, `services/marketing_cost_service.py`.
"""
from config_registry import E

_GE = ("global", "entity")

E("tagihan_biaya.aktif", group="pembelian", section="tagihan-biaya", type="bool", default=False, scopes=_GE,
  permission=("settings", "manage"), bertanggal=False,
  label="Tagihan biaya dipakai di PT ini",
  help=("Bila ya, Keuangan bisa mencatat tagihan dari pemasok non-produk (ATK, sewa, listrik, jasa) tanpa PO, dan "
        "hutangnya dibukukan ke Hutang Biaya, terpisah dari hutang pemasok produk."),
  impact=("Bila tidak, tagihan biaya baru ditolak dan tagihan kampanye ke pemasok non-produk tetap dibukukan ke Hutang "
          "Usaha. Tagihan biaya yang sudah ada tetap bisa dibayar."),
  example="Ya untuk PT A sejak 1 Jan · tagihan listrik Rp 2.300.000 → Hutang Biaya PT A",
  consumers=("services/expense_bill_service.py:periksa_aktif", "services/marketing_cost_service.py:create_campaign_bill"),
  risk="high", requires_reason=True)

E("tagihan_biaya.wajib_lampiran", group="pembelian", section="tagihan-biaya", type="bool", default=False, scopes=_GE,
  permission=("settings", "manage"), bertanggal=False,
  label="Tagihan biaya wajib berlampiran bukti",
  help="Bila ya, tagihan biaya baru bisa diajukan sesudah minimal satu berkas bukti (faktur, nota, foto) dilampirkan.",
  impact="Bila tidak, tagihan biaya boleh diajukan tanpa lampiran.",
  example="Ya · tagihan sewa tanpa lampiran → ditolak saat diajukan",
  consumers=("services/expense_bill_service.py:periksa_lampiran",), risk="low")
