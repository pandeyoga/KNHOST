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
  label="Tagihan pemasok wajib berlampiran bukti",
  help="Bila ya, tagihan dari PO, tagihan biaya, dan tagihan kampanye baru bisa disahkan sesudah minimal satu berkas bukti (faktur, "
       "nota, foto) dilampirkan.",
  impact="Bila tidak, tagihan boleh disahkan tanpa lampiran.",
  example="Ya · tagihan sewa tanpa lampiran → ditolak saat diajukan",
  consumers=("services/isi_tagihan.py:wajib_lampiran",), risk="low")

# G6-A (VB-3; 09-NL-07 — "H-30 sebelum berakhir" dari rancangan §5.7 dijadikan pengaturan) — pengingat akhir templat
# berulang (tagihan & jurnal) ke pembuatnya, sekali per templat. Bawaan 30 = angka rancangan yang disetujui (F: ya semua).
E("tagihan_biaya.pengingat_akhir_templat_hari", group="pembelian", section="tagihan-biaya", type="int", default=30,
  min=0, max=365, unit="hari", scopes=_GE, permission=("settings", "manage"), bertanggal=False,
  label="Ingatkan templat berulang berakhir (hari)",
  help=("Berapa hari sebelum tanggal berakhir templat tagihan atau jurnal berulang pembuatnya diberi tahu, satu kali. "
        "Isi 0 bila tidak perlu diingatkan (templat tetap berhenti sendiri pada tanggal berakhirnya)."),
  impact="Angka lebih besar = pengingat lebih awal untuk memperpanjang atau mengganti kontrak sewa, listrik, dan jasa.",
  example="30 · kontrak sewa berakhir 31 Desember → pembuat templat diingatkan 1 Desember",
  consumers=("services/recurring_template_service.py:ingatkan_akhir",), risk="low")

# PP-15 (PG-820, 1308, 1358) — catatan tanpa nomor faktur, atau lewat pintu lain, hanya bisa dikenali dari pihak, nilai, dan tanggalnya.
E("tagihan_biaya.kembar_hari", group="pembelian", section="tagihan-biaya", type="int", default=7,
  min=0, max=60, unit="hari", scopes=_GE, permission=("settings", "manage"), bertanggal=False,
  label="Tanya bila biaya yang sama sudah dicatat (hari)",
  help=("Tagihan, biaya masuk, atau biaya kampanye ke pihak yang sama dengan nilai yang sama dan tanggal berselisih paling banyak sekian hari "
        "ditanyakan dulu sebelum disimpan. 0 = hanya yang tanggalnya persis sama."),
  impact="Angka lebih besar = lebih banyak yang ditanyakan. Menjawab \"Tetap catat\" selalu boleh.",
  example="7 · parkir Rp 50.000 tanggal 3 dan 5 dari vendor yang sama → ditanya, lalu boleh tetap dicatat",
  consumers=("services/mungkin_kembar.py:cari_tagihan",), risk="low")
