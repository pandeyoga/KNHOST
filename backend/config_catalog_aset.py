"""G3-E2 (AT-1) — katalog pengaturan **ASET TETAP & PENYUSUTAN** (permintaan pemilik N7, keputusan O6-1/O6-3/O6-4).

  * `aset.kategori` — kategori yang bisa dipilih saat menambah aset, beserta metode, masa manfaat, nilai sisa, dan tarif
    yang diisikan otomatis ke form (bisa ditimpa per aset). Tiap kategori menunjuk satu **kelompok akun**; akun aset,
    akumulasi, dan beban kelompok itu diatur di Pemetaan Akun (`services/gl_mapping_registry.ASSET_GROUPS`). Bawaan =
    empat kategori yang dulu tertanam di `fixed_asset_service.CATEGORY_ACCOUNT`, garis lurus, 60 bulan (isian form
    sebelum G3-E2), nilai sisa 0 %.

Pembaca: `services/fixed_asset_service.py`. Pengubah = izin `accounting.manage` (pola `gl.tanggal_jurnal_periodik`).
"""
from config_registry import E
from services.depreciation_methods import METHOD_LABEL, METHODS
from services.gl_mapping_registry import ASSET_GROUPS


_KELOMPOK = tuple({"value": g, "label": lbl} for g, lbl, _ in ASSET_GROUPS)
_METODE = tuple({"value": m, "label": METHOD_LABEL[m]} for m in METHODS)


def _baris(nama: str, kelompok: str) -> dict:
    return {"aktif": True, "nama": nama, "kelompok": kelompok, "metode": "straight_line", "masa_bulan": 60,
            "residu_pct": 0, "tarif_pct": 0, "satuan": ""}


E("aset.kategori", group="pajak-pembukuan", section="aset-tetap", type="table", row_shape="list",
  value_format="kategori_aset", scopes=("global", "entity"),
  default=[_baris("Peralatan & Mesin", "peralatan_mesin"), _baris("Kendaraan", "kendaraan"),
           _baris("Inventaris & Perabot Kantor", "inventaris"), _baris("Bangunan", "bangunan")],
  columns=({"name": "aktif", "label": "Aktif", "type": "bool", "default": True, "width": "60px"},
           {"name": "nama", "label": "Nama kategori", "type": "text", "default": "Kategori baru"},
           {"name": "kelompok", "label": "Kelompok akun", "type": "enum", "default": "peralatan_mesin",
            "options": list(_KELOMPOK), "width": "170px"},
           {"name": "metode", "label": "Metode penyusutan", "type": "enum", "default": "straight_line",
            "options": list(_METODE), "width": "170px"},
           {"name": "masa_bulan", "label": "Masa manfaat (bulan)", "type": "int", "default": 60, "width": "110px"},
           {"name": "residu_pct", "label": "Nilai sisa (%)", "type": "decimal", "default": 0, "width": "90px"},
           {"name": "tarif_pct", "label": "Tarif saldo menurun (% per tahun)", "type": "decimal", "default": 25,
            "width": "110px"},
           {"name": "satuan", "label": "Satuan unit produksi", "type": "text", "default": "", "width": "110px"}),
  label="Kategori aset tetap & isian penyusutannya",
  help="Kategori yang bisa dipilih saat menambah aset, dengan metode, masa manfaat, nilai sisa, dan tarif yang "
       "otomatis terisi di form (masih bisa diganti per aset). Akun aset, akumulasi, dan beban tiap kelompok akun "
       "diatur di Pemetaan Akun.",
  impact="Aset baru memakai isian kategori saat dibuat dan menyimpannya; aset lama tidak berubah. Kategori nonaktif "
         "tidak bisa dipilih untuk aset baru.",
  example="Tambah 'Komputer' · kelompok Inventaris · saldo menurun ganda · 48 bulan → laptop baru otomatis begitu",
  consumers=("services/fixed_asset_service.py:categories",),
  permission=("accounting", "manage"), bertanggal=False, risk="high", requires_reason=True)

# O6-3 — bulan pertama penyusutan aset baru, per PT; bawaan = perilaku sebelum G3-E2 (penuh di bulan perolehan). Dipotret
# ke aset saat dibuat (`depreciation_start_period`), jadi mengubahnya tidak memindahkan jadwal aset lama.
E("aset.bulan_pertama", group="pajak-pembukuan", section="aset-tetap", type="enum", default="bulan_perolehan",
  options=({"value": "bulan_perolehan", "label": "Penuh di bulan perolehan"},
           {"value": "bulan_berikutnya", "label": "Mulai bulan sesudah perolehan"},
           {"value": "batas_tanggal", "label": "Bulan berikutnya bila dibeli sesudah batas tanggal"}),
  scopes=("global", "entity"),
  label="Bulan pertama penyusutan aset baru",
  help="Menentukan bulan pertama aset baru disusutkan: bulan perolehan berapa pun tanggalnya, selalu bulan sesudahnya, "
       "atau bulan sesudahnya bila tanggal beli lewat dari batas tanggal.",
  impact="Berlaku untuk aset yang dibuat sesudah diubah; aset lama tetap memakai bulan mulainya.",
  example="Batas tanggal 15 · beli 20 September → penyusutan pertama Oktober",
  consumers=("services/fixed_asset_service.py:first_month_rule",),
  permission=("accounting", "manage"), bertanggal=False, risk="high", requires_reason=True,
  related=("aset.batas_tanggal_bulan_pertama",))

E("aset.batas_tanggal_bulan_pertama", group="pajak-pembukuan", section="aset-tetap", type="int", default=15,
  min=1, max=28, step=1, unit="tanggal", scopes=("global", "entity"),
  label="Batas tanggal beli untuk bulan pertama",
  help="Hanya dipakai bila bulan pertama memakai batas tanggal: aset yang dibeli pada atau sebelum tanggal ini mulai "
       "disusutkan bulan itu, sesudahnya mulai bulan berikutnya.",
  impact="Menggeser bulan mulai aset baru yang dibeli di sekitar tanggal itu.",
  example="15 · beli 15 September → mulai September; beli 16 September → mulai Oktober",
  consumers=("services/fixed_asset_service.py:first_month_rule",),
  permission=("accounting", "manage"), bertanggal=False, risk="high", requires_reason=True,
  related=("aset.bulan_pertama",))

# O6-4 — penyusutan otomatis bulan lalu, per PT; bawaan MATI (perilaku sebelum G3-E2: hanya tombol Jalankan Penyusutan).
# Menyalakannya untuk PT nyata = titik henti H5 (keputusan pemilik), bukan bagian unit.
E("aset.penyusutan_otomatis", group="pajak-pembukuan", section="aset-tetap", type="bool", default=False,
  scopes=("global", "entity"),
  label="Penyusutan aset otomatis tiap bulan",
  help="Bila menyala, penyusutan bulan lalu semua aset aktif PT ini dicatat sendiri oleh sistem mulai tanggal jalan, "
       "sama seperti tombol Jalankan Penyusutan. Bila mati, penyusutan hanya dijalankan dari menu Aset Tetap.",
  impact="Jurnal beban & akumulasi penyusutan bulan lalu terbit sendiri, bertanggal akhir bulan itu. Yang gagal masuk "
         "daftar jurnal gagal di menu Keuangan; periode yang sudah ditutup tidak disusutkan.",
  example="Menyala · tanggal jalan 1 → 1 November: penyusutan Oktober terbit bertanggal 31 Oktober",
  consumers=("services/fixed_asset_service.py:job_depreciation_auto",),
  permission=("accounting", "manage"), bertanggal=False, risk="high", requires_reason=True,
  related=("aset.tanggal_penyusutan_otomatis",))

E("aset.tanggal_penyusutan_otomatis", group="pajak-pembukuan", section="aset-tetap", type="int", default=1,
  min=1, max=28, step=1, unit="tanggal", scopes=("global", "entity"),
  label="Tanggal penyusutan otomatis berjalan",
  help="Mulai tanggal ini tiap bulan, penyusutan otomatis bulan lalu dijalankan (diperiksa tiap hari sampai akhir "
       "bulan, jadi yang terlewat tetap dijalankan).",
  impact="Makin besar, makin lama jurnal penyusutan bulan lalu menunggu, misalnya supaya aset baru sempat dicatat.",
  example="5 → penyusutan Oktober berjalan sendiri mulai 5 November",
  consumers=("services/fixed_asset_service.py:job_depreciation_auto",),
  permission=("accounting", "manage"), bertanggal=False, risk="medium",
  related=("aset.penyusutan_otomatis",))

# G6-C (AT-2; keputusan O6-5 = N7-Q5 "aset yang dibeli secara hutang wajib lewat tagihan pemasok", M22) — sumber dana
# "Dibeli secara hutang" di form aset DITUTUP sesudah aset lahir dari baris tagihan biaya. Bawaan mati = keputusan
# pemilik; PT yang masih butuh jalur lama (mis. aset lama yang hutangnya di luar sistem) bisa menyalakannya.
E("aset.sumber_hutang_tanpa_tagihan", group="pajak-pembukuan", section="aset-tetap", type="bool", default=False,
  scopes=("global", "entity"),
  label="Aset boleh dicatat hutang tanpa tagihan",
  help="Bila menyala, form aset menawarkan sumber dana \"Dibeli secara hutang\" (lawan akun dari Pemetaan Akun). Bila "
       "mati, aset yang dibeli secara hutang dicatat lewat tagihan biaya dengan baris aset tetap.",
  impact="Mati: hutang aset selalu punya tagihan pemasok, bisa dibayar lewat Bayar pemasok, dan tampil di kartu "
         "pemasok. Menyala: hutang dicatat ke akun pemetaan tanpa tagihan.",
  example="Mati → beli mobil kredit dicatat sebagai tagihan biaya baris aset Kendaraan; asetnya tercatat saat tagihan disahkan",
  consumers=("services/fixed_asset_service.py:hutang_tanpa_tagihan",),
  permission=("accounting", "manage"), bertanggal=False, risk="high", requires_reason=True)

# G6-C (AT-2, 14-AT-16) — penyusutan sampai bulan pelepasan dijalankan sendiri sebelum aset dilepas (keputusan AT-2,
# "semua usul disetujui"). Mati = perilaku sebelum G6-C (bulan lepas tidak disusutkan; pengguna menjalankan dulu).
E("aset.susutkan_bulan_pelepasan", group="pajak-pembukuan", section="aset-tetap", type="bool", default=True,
  scopes=("global", "entity"),
  label="Susutkan sampai bulan lepas sebelum dilepas",
  help="Bila menyala, saat aset dilepas sistem lebih dulu mencatat penyusutan bulan pelepasan, lalu menghitung "
       "laba/rugi dari nilai buku sesudahnya. Penyusutan bulan-bulan sebelumnya yang belum dijalankan harus dijalankan "
       "dulu lewat Jalankan penyusutan. Bila mati, bulan pelepasan tidak disusutkan.",
  impact="Menyala: nilai buku saat lepas sudah dikurangi penyusutan bulan lepas; jurnal penyusutannya bertanggal akhir "
         "bulan. Penyusutan tertinggal sebelum bulan lepas atau periode yang tertutup menahan pelepasan.",
  example="Aset tersusut sampai September, dilepas 15 Oktober → penyusutan Oktober dicatat dulu, baru pelepasannya",
  consumers=("services/fixed_asset_service.py:_rencana_susut_lepas",),
  permission=("accounting", "manage"), bertanggal=False, risk="high", requires_reason=True)
