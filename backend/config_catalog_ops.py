"""FASE G-0 — Katalog registry konfigurasi: kebijakan OPERASIONAL per modul.

Entri di sini tersimpan pada dokumen `system_settings` dengan scope tersendiri
(`uom` · `lot` · `makloon` · `receiving` · `hr`) — bukan di dokumen `global`.
`config_registry.legacy_target()` memetakannya otomatis dari prefix kunci.

CATATAN KEJUJURAN SCOPE (diperbarui FASE E-4 · E4.5): dulu `scopes` di sini sengaja
hanya `("global",)` karena mesin pembacanya belum mendukung override per badan usaha —
menuliskan scope yang tidak dihormati mesin sama dengan membuat "tombol palsu".
Sejak E4.5 mesinnya SUDAH mendukung: `get_settings(entity_id)` /
`hr_service.get_hr_settings(entity_id)` menimpa nilai global dengan
`config_resolver.entity_overlay(<scope>, entity_id)`. Karena itu `scopes` sekarang
`("global", "entity")` — dan itu jujur, bukan aspiratif.

Keputusan pemilik #6 yang mendasarinya: "semua master/konfigurasi yang masih bersama
harus jadi per entitas". Contoh nyata yang memaksanya: PT Kain Suka Cita PKP dengan
karyawan tetap (BPJS penuh) vs CV Kanda Suka non-PKP dengan tenaga borongan.
"""
from config_registry import E, KALIMAT_BERTANGGAL
from core_utils import rupiah

# Global + override per badan usaha (mesin pembacanya sudah menghormati keduanya).
G = ("global", "entity")

# ═══════════════════════════════════════════════════════════════════════════
# KONVERSI SATUAN (scope `uom`)
# ═══════════════════════════════════════════════════════════════════════════
# Wewenang mengubah = IZIN di matriks peran (KF-T1, K-47), bukan nama peran. Asal-usulnya (FASE G-0):
#   PUT /uom-conversions/settings   → uom.update
#   PUT /lots/settings              → dulu require_role(["manager"]) → kini inventory.configure (admin, manager)
#   PUT /supplier-contracts/policy  → dulu require_role(["admin","manager"]) → kini makloon.configure (admin, manager)
#   mode surat jalan supplier       → goods_receipt.configure (admin, manager)
_UOM_PERM = ("uom", "update")
_LOT_PERM = ("inventory", "configure")
_GRN_PERM = ("goods_receipt", "configure")
_MAKLOON_PERM = ("makloon", "configure")

# KP-T4 — alasan baku kunci persetujuan yang pindah ke Aturan Persetujuan.
_KPT4_TIDAK_DIPAKAI = ("Dipindah ke Aturan Persetujuan (Pengaturan › Persetujuan › Aturan Persetujuan). Nilai terakhirnya hanya membentuk aturan bawaan selama aturan belum disimpan.")

E("uom.warn_pct", group="penerimaan", section="konversi-satuan", type="pct", default=2.0, min=0, max=100, step=0.5,
  unit="%", scopes=G, simulate="uom_variance",
  label="Selisih konversi — batas peringatan",
  help="Bila hasil konversi satuan berbeda dari angka yang diharapkan melebihi persen ini, sistem memberi "
       "peringatan (masih boleh lanjut). Isi 0 = setiap selisih sekecil apa pun diberi peringatan.",
  impact="Menentukan kapan petugas mendapat peringatan selisih konversi satuan.",
  example="Harapan 47,25 kg · hasil 48,5 kg (+2,6%) · batas 2% → muncul peringatan",
  consumers=("services/uom_rules_service.py",),
  related=("uom.block_pct",), risk="medium",
  permission=_UOM_PERM)

E("uom.block_pct", group="penerimaan", section="konversi-satuan", type="pct", default=5.0, min=0, max=100, step=0.5,
  unit="%", scopes=G, simulate="uom_variance",
  label="Selisih konversi — batas tolak",
  help="Selisih konversi di atas persen ini ditolak, kecuali petugas berizin melewatinya dengan alasan. Isi 0 = "
       "setiap selisih sekecil apa pun ditolak.",
  impact="Melindungi angka stok dari salah ketik besar saat memakai satuan pemasok.",
  example="Selisih 7% · batas 5% → ditolak",
  consumers=("services/uom_rules_service.py",),
  related=("uom.allow_override",), risk="high",
  permission=_UOM_PERM)

E("uom.allow_override", group="penerimaan", section="konversi-satuan", type="bool", default=True, scopes=G,
  label="Boleh lewati batas tolak dengan alasan",
  help="Bila aktif, petugas berizin boleh melewati batas tolak selisih konversi dengan menulis alasan yang tercatat.",
  impact="Bila mati, tidak ada jalan keluar saat kiriman memang berbeda — dokumen harus dikoreksi.",
  example="Aktif → selisih 7% bisa lanjut dengan alasan 'kiriman lebih, disetujui Manajer'",
  consumers=("services/uom_rules_service.py", "services/inbound_complete_service.py"), risk="high",
  permission=_UOM_PERM)

E("uom.precision", group="penerimaan", section="konversi-satuan", type="int", default=2, min=0, max=6, step=1,
  unit="desimal", scopes=G,
  label="Jumlah desimal hasil konversi",
  help="Banyak angka di belakang koma untuk hasil konversi satuan. Isi 0 = hasil dibulatkan ke angka bulat.",
  impact="Mengubah pembulatan jumlah yang tersimpan — berpengaruh pada kecocokan stok.",
  example="2 desimal → 47,2534 kg disimpan 47,25 kg",
  consumers=("services/uom_rules_service.py",), risk="medium",
  permission=_UOM_PERM)

E("uom.require_trail", group="penerimaan", section="konversi-satuan", type="bool", default=True, scopes=G,
  label="Wajib simpan jejak konversi",
  help="Menyimpan asal angka: satuan & jumlah dokumen, faktor yang dipakai, dan sumber faktor.",
  impact="Bila mati, angka stok tidak bisa dipertanggungjawabkan ke surat jalan pemasok.",
  example="Aktif → tercatat '25 cone × 1,89 = 47,25 kg (sumber: barang pemasok)'",
  consumers=("services/uom_rules_service.py",), risk="high",
  permission=_UOM_PERM)

# ═══════════════════════════════════════════════════════════════════════════
# LOT & KETERTELUSURAN (scope `lot`)
# ═══════════════════════════════════════════════════════════════════════════
E("lot.enforcement_mode", group="penerimaan", section="nomor-lot", type="enum", default="warn",
  options=({"value": "off", "label": "Tidak diwajibkan"},
           {"value": "warn", "label": "Beri peringatan bila kosong"},
           {"value": "block", "label": "Tolak bila kosong"}),
  scopes=G, simulate="lot_enforce",
  label="Nomor lot wajib diisi saat terima barang?",
  help="Seberapa keras sistem menuntut nomor lot diisi saat barang masuk: tidak diwajibkan, diberi peringatan, atau "
       "ditolak bila kosong.",
  impact="Mode 'Tolak bila kosong' menolak penerimaan tanpa nomor lot — ketertelusuran terjamin tapi gudang bisa "
         "terhambat bila pemasok tidak mencantumkan lot.",
  example="Tolak bila kosong → penerimaan tanpa nomor lot pemasok ditolak",
  consumers=("services/lot_service.py", "services/inbound_complete_service.py"), risk="high",
  permission=_LOT_PERM)

E("lot.require_supplier_lot", group="penerimaan", section="nomor-lot", type="bool", default=True, scopes=G,
  simulate="lot_enforce",
  label="Wajib nomor lot dari pemasok",
  help="Meminta nomor lot yang tertulis di surat jalan pemasok. Seberapa keras dimintanya mengikuti pengaturan di "
       "atas.",
  impact="Menentukan field mana yang diperiksa oleh ketegasan pengisian lot di atas.",
  example="Aktif + Tolak bila kosong → isian Lot Pemasok wajib diisi",
  consumers=("services/lot_service.py",), risk="medium",
  permission=_LOT_PERM)

E("lot.require_dye_lot", group="penerimaan", section="nomor-lot", type="bool", default=True, scopes=G,
  simulate="lot_enforce",
  label="Wajib nomor celup (dye lot)",
  help="Nomor celup menentukan kesamaan warna — kunci untuk menghindari klaim beda warna.",
  impact="Menentukan apakah dye lot diperiksa saat penerimaan dan alokasi warna.",
  example="Aktif → roll tanpa dye lot diberi peringatan/ditolak sesuai mode",
  consumers=("services/lot_service.py",),
  related=("allocation.dye_lot_strict",), risk="medium",
  permission=_LOT_PERM)

E("lot.alias_mode", group="penerimaan", section="nomor-lot", type="enum", default="manual",
  options=({"value": "manual", "label": "Diisi petugas per lot"},
           {"value": "off", "label": "Mati (sama dengan Diisi petugas per lot)"}),
  scopes=G,
  label="Nama lot versi kita (alias)",
  help="Selain nomor lot pabrik, petugas boleh memberi nama lot versi kita (mis. lot pemasok 234 disebut “KN A”). "
       "Nomor lot asli tidak berubah.",
  impact="Mode manual mengizinkan petugas mengisi alias per lot dengan jejak riwayat; nomor lot internal tetap tidak berubah.",
  example="Diisi petugas per lot → lot KSC/LOT-2610-0001 (pemasok 234) boleh diberi nama 'KN A'",
  consumers=("services/lot_service.py",), risk="medium", permission=_LOT_PERM)

E("lot.alias_unique_scope", group="penerimaan", section="nomor-lot", type="enum", default="entity_supplier",
  options=({"value": "entity_supplier", "label": "Unik per PT + pemasok"},
           {"value": "entity", "label": "Unik per PT (lintas pemasok)"}),
  scopes=G,
  label="Nama lot versi kita tak boleh kembar di",
  help="Menentukan apakah nama lot versi kita harus unik per pemasok dalam satu PT, atau unik untuk seluruh PT.",
  impact="Mencegah dua lot berbeda punya alias sama sehingga penelusuran tidak ambigu.",
  example="Per PT + pemasok → nama 'KN A' boleh dipakai lagi untuk pemasok lain",
  consumers=("services/lot_service.py",), risk="low", permission=_LOT_PERM)

E("lot.auto_create_on_receiving", group="penerimaan", section="nomor-lot", type="bool", default=True, scopes=G,
  label="Buat lot otomatis saat penerimaan",
  help="Sistem membuat kartu lot baru otomatis ketika barang diterima, tanpa input manual.",
  impact="Bila mati, petugas harus membuat lot manual lebih dulu — lebih lambat tetapi lebih terkontrol.",
  example="Aktif → penerimaan 20 roll langsung membentuk LOT-2607-0001",
  consumers=("services/lot_service.py",), risk="medium",
  permission=_LOT_PERM)

E("lot.status_on_receipt", group="penerimaan", section="nomor-lot", type="enum", default="karantina",
  options=({"value": "karantina", "label": "Karantina (tunggu QC)"},
           {"value": "tersedia", "label": "Langsung tersedia"}),
  scopes=G,
  label="Status lot saat baru diterima",
  help="Menentukan apakah barang yang baru diterima langsung bisa dijual atau menunggu lulus QC.",
  impact="'Langsung tersedia' mempercepat penjualan tetapi melewati kendali mutu.",
  example="Karantina → stok belum bisa dijual sampai QC selesai",
  consumers=("services/lot_service.py", "services/inbound_complete_service.py"),
  related=("purchasing.qc_on_receipt",), risk="high",
  permission=_LOT_PERM)

# KF-T2 (KP-13, L5) — `lot_service.next_lot_number` tidak membaca kunci ini (nomor selalu `{KODE}/LOT-YYMM-####`);
# pembacanya hanya simulator. Ditandai tidak dipakai sampai format bisa diatur (unit KP-T5).
# KP-T5 — format nomor lot kini diatur di tabel Penomoran Dokumen (jenis `lot`, `doc_number_kinds.py`); kunci ini tetap
# tidak dipakai.
E("lot.number_format", group="penerimaan", section="nomor-lot", type="text", default="LOT-YYMM-####", scopes=G,
  label="Format nomor lot",
  help="Pola nomor lot otomatis. YY = tahun 2 digit, MM = bulan, #### = urutan.",
  impact="Mengubah bentuk nomor lot baru. Nomor lama tidak berubah.",
  example="'KN-LOT-YYMM-#####' → KN-LOT-2607-00001",
  consumers=("services/lot_service.py",), risk="low",
  permission=_LOT_PERM, status="not_used",
  not_used_reason="Nomor lot saat ini selalu berbentuk KODE-PT/LOT-TTBB-urutan. Format yang bisa diatur menyusul "
                  "bersama penomoran dokumen. Diatur di Pengaturan › Dokumen & Notifikasi › Penomoran Dokumen.")

# ═══════════════════════════════════════════════════════════════════════════
# PENERIMAAN BARANG (scope `receiving`)
# ═══════════════════════════════════════════════════════════════════════════
E("receiving.supplier_uom_input_mode", group="penerimaan", section="menerima", type="enum", default="prefer",
  options=({"value": "off", "label": "Nonaktif — hanya satuan KN"},
           {"value": "optional", "label": "Opsional — petugas boleh memilih"},
           {"value": "prefer", "label": "Diutamakan — satuan pemasok terpilih otomatis"}),
  scopes=G,
  label="Ketik jumlah pakai satuan pemasok",
  help="Petugas boleh mengetik jumlah seperti tertulis di surat jalan pemasok (mis. 25 cone) dan sistem mengubahnya "
       "ke satuan kita (kg).",
  impact="Mengurangi salah hitung manual. Mode 'Nonaktif' memaksa petugas mengonversi sendiri.",
  example="Diutamakan → satuan 'cone' langsung terpilih, ketik 25 → tersimpan 47,25 kg",
  consumers=("services/receiving_uom_service.py:uom_options",), risk="medium")

E("receiving.require_supplier_item_for_supplier_uom", group="penerimaan", section="menerima", type="bool",
  default=True, scopes=G,
  label="Satuan pemasok wajib terdaftar",
  help="Satuan pemasok hanya boleh dipakai bila angka konversinya sudah diisi di data Barang Pemasok, bukan "
       "perkiraan umum.",
  impact="Bila mati, sistem boleh memakai faktor konversi umum — lebih longgar tetapi "
       "berisiko salah untuk barang tertentu.",
  example="Aktif → satuan 'cone' tanpa data barang pemasok ditolak dengan petunjuk perbaikan",
  consumers=("services/receiving_uom_service.py:uom_options",), risk="medium")

E("receiving.supplier_dn_mode", group="penerimaan", section="menerima", type="enum", default="warn",
  options=({"value": "off", "label": "Tidak diperiksa"},
           {"value": "warn", "label": "Ingatkan bila kosong (tetap boleh simpan)"},
           {"value": "block", "label": "Wajib diisi"}),
  scopes=G,
  label="Nomor surat jalan pemasok wajib diisi?",
  help="Menentukan apakah penerimaan barang tanpa nomor surat jalan pemasok dibiarkan, diberi peringatan, atau "
       "ditolak.",
  impact="'Ingatkan bila kosong' → penerimaan tanpa surat jalan tetap tersimpan dengan peringatan & tanda 'surat "
         "jalan belum diisi'; 'Wajib diisi' → ditolak.",
  example="Wajib diisi → Selesaikan Penerimaan tanpa nomor surat jalan ditolak",
  consumers=("services/inbound_complete_service.py",), risk="medium", permission=_GRN_PERM)

E("receiving.block_over_remaining", group="penerimaan", section="menerima", type="bool", default=True,
  scopes=G, simulate="receiving_over",
  label="Tolak penerimaan melebihi sisa PO",
  help="Bila aktif, penerimaan yang melewati sisa PO + toleransi DITOLAK. Bila mati, "
       "penerimaan tetap diterima namun ditandai 'lebih dari PO' untuk ditinjau.",
  impact="Aktif = disiplin PO terjaga (butuh Eskalasi bila kiriman memang lebih). "
         "Mati = gudang tidak terhambat, tetapi selisih harus ditindaklanjuti.",
  example="Mati · PO sisa 20 kg · datang 25 kg → diterima + ditandai lebih 5 kg",
  consumers=("services/receiving_uom_service.py:preflight_scan",),
  related=("purchasing.receive_tolerance_percent",), risk="high")

E("receiving.line_qty_tolerance_pct", group="penerimaan", section="menerima", type="pct", default=2.0,
  min=0, max=50, step=0.5, unit="%", scopes=G,
  label="Toleransi total roll vs jumlah diterima",
  help="Saat menyelesaikan penerimaan, jumlah panjang/berat semua roll boleh berbeda dari jumlah yang diterima "
       "sebesar persen ini (minimal 0,5 satuan). Isi 0 = hanya selisih 0,5 satuan yang dimaafkan.",
  impact="Makin kecil, petugas harus makin teliti mengukur roll; makin besar, selisih kecil lolos tanpa ditanya.",
  example="Diterima 1.000 m · toleransi 2% → total roll 980–1.020 m masih diterima",
  consumers=("services/inbound_complete_service.py:complete_task",
             "services/receiving_uom_service.py:uom_options"),
  related=("receiving.label_variance_tolerance_percent",), risk="medium")

E("receiving.mode", group="penerimaan", section="menerima", type="enum", default="legacy",
  options=({"value": "legacy", "label": "Cara lama (per tugas Barang Masuk)"},
           {"value": "grn", "label": "Per kedatangan (surat jalan)"}),
  scopes=G,
  label="Cara mencatat barang datang",
  help="Per kedatangan: tiap surat jalan dicatat, dihitung fisik, lalu dicocokkan sebelum stok masuk. Cara lama: "
       "barang diterima langsung per tugas Barang Masuk.",
  impact="Mode 'Per kedatangan' menolak scan/terima/selesai lewat layar lama untuk tugas baru; tugas yang sudah "
         "setengah jalan tetap boleh diselesaikan di layar lama.",
  example="Per kedatangan → petugas mencatat tiap surat jalan, menghitung fisik, lalu mencocokkannya",
  consumers=("services/goods_receipt_service.py:guard_legacy_receiving",), risk="high",
  edit_at={"view": "settings-receiving-ocr", "preset": {"tab": "mode"}, "label": "Penerimaan Barang › Mode Penerimaan"})

E("receiving.blind_count", group="penerimaan", section="menerima", type="bool", default=True, scopes=G,
  label="Hitung tanpa melihat angka surat jalan",
  help="Petugas hitung tidak diperlihatkan jumlah, roll, dan berat yang tertulis di surat jalan, supaya hitungan "
       "fisik tidak sekadar menyalin angka pemasok.",
  impact="Aktif = hitungan fisik independen dari klaim pemasok. Mati = penghitung bisa menyalin angka SJ.",
  example="Aktif → layar Hitung hanya menampilkan barang & target, tanpa '21 pcs · 2.186 yd'",
  consumers=("services/goods_receipt_service.py:is_blind_for",), risk="medium")

# ── GRN Fase 4 — OCR surat jalan (§4.9) ──────────────────────────────────────
_OCR_C = ("services/goods_receipt_ocr_service.py:ocr_config",)
E("receiving.min_photo_short_side_px", group="sistem", section="baca-sj", type="int", default=1000, scopes=("global",),
  label="Ukuran minimum foto surat jalan", help="Foto yang sisi pendeknya kurang dari sekian piksel diberi "
                                                "peringatan, karena foto kecil (mis. kiriman WhatsApp) sering salah "
                                                "terbaca. Isi 0 = ukuran foto tidak diperiksa.",
  impact="Terlalu kecil → OCR sering salah baca angka.", example="1000 → foto 800×1200 diberi peringatan, diminta "
                                                                 "foto ulang", consumers=_OCR_C, risk="low",
  unit="piksel")
E("receiving.client_po_patterns", group="sistem", section="baca-sj", type="list",
  default=[r"(?P<core>\d{3,5})/(CST|SCB)/\d{4}", r"[A-Z]+/PO-(?P<core>\d+)"], scopes=G,
  label="Pola nomor PO kita di surat jalan",
  help="Dipakai sistem untuk mengenali nomor PO kita di surat jalan pemasok. Pengaturan teknis; diisi tim teknis.",
  impact="Pola salah → baris SJ tidak menemukan PO-nya (harus dipilih manual).", example="(?P<core>\\d{3,5})/CST/\\d{4}",
  consumers=_OCR_C, risk="medium", value_format="regex")
E("receiving.ocr_enabled", group="sistem", section="baca-sj", type="bool", default=False, scopes=G,
  label="Baca surat jalan otomatis dengan AI", help="Foto surat jalan dikirim ke layanan AI (OpenAI) untuk dibaca "
                                                    "otomatis. Bila mati, isi surat jalan diketik manual.",
  impact="Data surat jalan dikirim ke pihak luar; aktifkan hanya bila perusahaan sudah menyetujuinya.", example="Aktif "
                                                                                                                "untuk "
                                                                                                                "PT "
                                                                                                                "yang "
                                                                                                                "sudah "
                                                                                                                "setuju", consumers=_OCR_C, risk="high")
E("receiving.ocr_model_primary", group="sistem", section="baca-sj", type="text", default="gpt-6-sol", scopes=("global",),
  label="Model AI pembaca surat jalan", help="Nama model AI yang membaca foto surat jalan. Bila model tidak "
                                             "tersedia, pembacaan gagal dan surat jalan diisi manual. Pengaturan "
                                             "teknis.",
  impact="Model tak tersedia → pembacaan gagal (OCR_API) dan GRN kembali ke isi manual.", example="gpt-6-sol",
  consumers=_OCR_C, risk="medium")
E("receiving.ocr_model_second", group="sistem", section="baca-sj", type="text", default="gpt-5.6-sol", scopes=("global",),
  label="Model AI pemeriksa kedua", help="Model AI kedua yang dipanggil untuk membandingkan hasil saat bacaan "
                                         "pertama meragukan. Perbedaannya disorot di layar tinjau.",
  impact="Beda hasil disorot di layar tinjau; tidak ada pemungutan suara otomatis.", example="gpt-5.6-sol",
  consumers=_OCR_C, risk="low")
E("receiving.ocr_auto_orient", group="sistem", section="baca-sj", type="bool", default=True, scopes=("global",),
  label="Putar foto surat jalan otomatis", help="Sebelum dibaca, model kecil menebak apakah foto miring 90°/180° lalu memutarnya tegak.",
  impact="Mati → foto miring dibaca apa adanya (nomor PO & nama sering salah baca).", example="Aktif",
  consumers=_OCR_C, risk="low")
E("receiving.ocr_photo_check", group="sistem", section="baca-sj", type="bool", default=True, scopes=("global",),
  label="Cek mutu foto surat jalan setelah dipotret", help="Sesaat setelah foto diambil, AI menilai apakah terpotong, buram, silau, atau sulit dibaca — staf diminta foto ulang sebelum dikirim.",
  impact="Mati → hanya cek cepat di HP (resolusi, buram, gelap, silau); foto terpotong tidak terdeteksi.", example="Aktif",
  consumers=_OCR_C, risk="low")
E("receiving.ocr_orient_model", group="sistem", section="baca-sj", type="text", default="gpt-6-sol", scopes=("global",),
  label="Model AI pemutar foto", help="Model AI kecil yang menebak apakah foto miring lalu memutarnya tegak sebelum "
                                      "dibaca. Pengaturan teknis.",
  impact="Model tak tersedia → foto dikirim tanpa diputar.", example="gpt-6-sol", consumers=_OCR_C, risk="low")
E("receiving.ocr_second_reader_mode", group="sistem", section="baca-sj", type="enum", default="on_doubt", scopes=("global",),
  options=({"value": "off", "label": "Mati"}, {"value": "on_doubt", "label": "Saat ragu"}, {"value": "always", "label": "Selalu"}),
  label="Kapan dibaca ulang model kedua", help="Tidak pernah, hanya saat bacaan pertama meragukan, atau selalu. "
                                               "“Selalu” membuat biaya sekitar dua kali lipat.",
  impact="Selalu = biaya ±2×.", example="Hanya bila meragukan → surat jalan yang bacaannya ragu dibaca ulang, "
                                        "sisanya cukup sekali", consumers=_OCR_C, risk="low")
E("receiving.ocr_reasoning_effort", group="sistem", section="baca-sj", type="enum", default="low", scopes=("global",),
  options=({"value": "none", "label": "Tanpa"}, {"value": "low", "label": "Rendah"}, {"value": "medium", "label": "Sedang"}),
  label="Ketelitian AI membaca surat jalan", help="Makin tinggi makin teliti, tetapi lebih lambat dan lebih mahal.", impact="Lebih tinggi = lebih lambat & mahal.",
  example="Rendah → cukup untuk surat jalan cetak yang jelas", consumers=_OCR_C, risk="low")
E("receiving.ocr_max_output_tokens", group="sistem", section="baca-sj", type="int", default=6000, scopes=("global",),
  label="Batas panjang hasil baca AI", help="Batas panjang jawaban AI per surat jalan. Bila terlalu kecil, surat "
                                            "jalan yang panjang terpotong dan harus diisi manual. Pengaturan "
                                            "teknis. Isi lebih dari 0; 0 membuat pembacaan gagal dan surat jalan "
                                            "diisi manual.", impact="Biaya maksimum per panggilan.",
  example="6000", consumers=_OCR_C, risk="low",
  unit="token")
E("receiving.ocr_image_max_side", group="sistem", section="baca-sj", type="int", default=2048, scopes=("global",),
  label="Ukuran foto yang dikirim ke AI", help="Foto diperkecil sampai sisi panjangnya sekian piksel sebelum "
                                               "dikirim. Lebih besar lebih jelas, tetapi lebih mahal. Isi lebih "
                                               "dari 0; 0 membuat pembacaan gagal dan surat jalan diisi manual.", impact="Lebih besar = lebih mahal.",
  example="2048", consumers=_OCR_C, risk="low",
  unit="piksel")
E("receiving.ocr_max_pages", group="sistem", section="baca-sj", type="int", default=5, min=1, max=50, scopes=("global",),
  label="Halaman maksimum per surat jalan", help="Surat jalan dengan halaman lebih dari angka ini tidak dibaca AI "
                                                 "dan harus diisi manual, untuk membatasi biaya.", impact="Batas biaya.",
  example="5", consumers=_OCR_C, risk="low",
  unit="halaman")
E("receiving.ocr_extract_packing_list", group="sistem", section="baca-sj", type="bool", default=True, scopes=G,
  label="Baca juga rincian roll (packing list)", help="Bila aktif, AI juga membaca daftar roll di packing list, "
                                                      "bukan hanya ringkasan surat jalan. Biayanya sedikit lebih "
                                                      "besar.",
  impact="Token keluaran lebih banyak.", example="Aktif → daftar 12 roll di packing list ikut terisi", consumers=_OCR_C, risk="low")
E("receiving.ocr_monthly_budget_usd", group="sistem", section="baca-sj", type="decimal", default=75, scopes=("global",),
  label="Anggaran baca surat jalan per bulan (USD)", help="Bila biaya bulan berjalan mencapai angka ini, AI "
                                                          "berhenti dipakai dan surat jalan diisi manual sampai "
                                                          "bulan berikutnya. Isi 0 = tanpa batas anggaran.",
  impact="Rem biaya.", example="75", consumers=_OCR_C, risk="medium",
  unit="USD")
E("receiving.ocr_budget_warn_pct", group="sistem", section="baca-sj", type="pct", default=80, scopes=("global",),
  label="Peringatan anggaran AI terpakai (%)", help="Admin diberi tahu sekali sebulan saat pemakaian mencapai "
                                                    "persen ini dari anggaran. Isi 0 = tidak ada pemberitahuan.", impact="Hanya "
                                                                                                                         "mengatur "
                                                                                                                         "kapan "
                                                                                                                         "peringatan "
                                                                                                                         "dikirim; "
                                                                                                                         "tidak "
                                                                                                                         "menghentikan "
                                                                                                                         "AI.",
  example="80", consumers=_OCR_C, risk="low",
  unit="%")
E("receiving.ocr_price_table", group="sistem", section="baca-sj", type="text",
  default='{"gpt-6-sol": {"in": 2.0, "cached_in": 0.2, "out": 10.0}, "gpt-6-luna": {"in": 0.5, "cached_in": 0.05, "out": 2.0}, "gpt-5.6-sol": {"in": 5.0, "cached_in": 0.5, "out": 30.0}, "price_version": "2026-09-28"}',
  scopes=("global",), label="Tabel harga layanan AI (teknis)",
  help="Daftar harga per model untuk menghitung biaya. Diisi tim teknis saat harga penyedia berubah.", impact="Laporan biaya & rem anggaran.",
  example="Satu baris per model: harga masukan, masukan tersimpan, dan keluaran per sejuta token", consumers=_OCR_C, risk="low",
  value_format="json_map")

E("receiving.label_variance_tolerance_percent", group="penerimaan", section="menerima", type="pct", default=2.0,
  min=0, max=50, step=0.5, unit="%", scopes=G,
  label="Toleransi selisih label pemasok vs aktual",
  help="Saat roll hasil scan label ditimbang/diukur ulang, selisih di atas angka ini ditandai 'selisih label vs "
       "aktual' dan masuk antrean QC. Isi 0 = setiap selisih ditandai.",
  impact="Makin kecil, makin banyak roll masuk QC; makin besar, selisih stok baru ketahuan saat potong.",
  example="Label 100 yd · aktual 97 yd · toleransi 2% → selisih 3% → ditandai QC",
  consumers=("services/receiving_roll_service.py:toleransi_label",),
  related=("purchasing.receive_tolerance_percent",), risk="medium")

E("receiving.auto_rfid_on_scan", group="penerimaan", section="menerima", type="bool", default=True, scopes=G,
  label="Buat tag RFID otomatis saat scan label",
  help="Begitu roll tercatat dari scan label pemasok, sistem langsung membuat nomor tag RFID-nya; petugas tinggal "
       "menempel tag. Bila mati, tag dibuat satu per satu.",
  impact="Aktif = identitas roll KN siap ditelusuri RFID sejak menit pertama. Mati = tagging manual.",
  example="Aktif → scan label → RL-00061 + EPC 3034… tercetak di label KN",
  consumers=("services/receiving_roll_service.py:build_receiving_roll",), risk="low")

# ═══════════════════════════════════════════════════════════════════════════
# PRODUKSI & MAKLOON (scope `makloon`)
# ═══════════════════════════════════════════════════════════════════════════
E("makloon.variance_tolerance_pct", group="pembelian", section="makloon", type="pct", default=3.0,
  min=0, max=100, step=0.5, unit="%", scopes=G, simulate="makloon_variance",
  label="Toleransi selisih hasil makloon",
  help="Selisih hasil kembali dari mitra makloon dibanding estimasi yang masih dianggap wajar. Isi 0 = setiap "
       "selisih dianggap tidak wajar.",
  impact="Selisih di atas toleransi otomatis membuka Klaim Selisih ke mitra.",
  example="Estimasi 1.000 yard · kembali 960 (−4%) · toleransi 3% → klaim terbuka",
  consumers=("services/makloon_order_service.py", "services/contract_service.py"),
  related=("makloon.auto_claim",), risk="high",
  permission=_MAKLOON_PERM)

# MP-T4b (K-63, K-64, K-78…K-80) — kapan jasa makloon menjadi hutang; sakelar per PT. K-82 (pemilik 16 Nov): semua PT
# memakai "saat faktur" → bawaan registri `saat_faktur`; "saat terima" tetap bisa dipilih per PT (dengan alasan).
E("makloon.jasa_jadi_hutang", group="pembelian", section="makloon", type="enum", default="saat_faktur",
  options=({"value": "saat_terima", "label": "Saat hasil diterima (cara lama)"},
           {"value": "saat_faktur", "label": "Saat faktur mitra dicocokkan"}),
  scopes=G, requires_reason=True,
  label="Jasa makloon menjadi hutang",
  help="Saat faktur mitra dicocokkan: nilai jasa yang hasilnya sudah diterima ditampung di GR/IR sampai faktur mitra "
       "dicocokkan, lalu baru menjadi hutang; klaim mengurangi biaya roll yang masih di stok. Cara lama: hutang langsung "
       "lahir saat hasil diterima dan klaim selalu menjadi pendapatan klaim.",
  impact="Mengubah saldo hutang ke mitra makloon dan nilai persediaan hasil yang diklaim. Tagihan jasa yang sudah lahir "
         "tidak berubah; yang baru mengikuti pilihan ini.",
  example="Saat faktur → hasil celup diterima Rp 950.000: GR/IR bertambah, hutang baru bertambah saat faktur mitra masuk",
  consumers=("services/makloon_ap_service.py:ap_mode",), risk="high",
  permission=_MAKLOON_PERM)

# G6-B (MK-2; keputusan pemilik O9-2 "(b), dengan toleransi otomatis per PT (mis. 0,5 %); di atasnya perlu persetujuan").
# Bawaan 0 = perilaku hari ini (hanya pembulatan Rp 1 yang dicocokkan otomatis). Bertanggal: faktur dinilai pada tanggal
# fakturnya, jadi menaikkan toleransi tidak mengubah faktur yang tanggalnya sebelum perubahan.
E("makloon.toleransi_selisih_faktur_pct", group="pembelian", section="makloon", type="pct", default=0.0, min=0, max=20,
  step=0.1, unit="%", scopes=G, requires_reason=True,
  label="Toleransi selisih faktur jasa makloon",
  help="Faktur mitra makloon yang nilai jasanya berbeda dari nilai jasa yang diterima sampai persen ini dicocokkan "
       "langsung; selisihnya menambah atau mengurangi nilai kain hasil. Di atas persen ini faktur harus diajukan dengan "
       "alasan dan disetujui pemegang izin menyetujui tagihan pemasok. Isi 0 = setiap selisih di atas Rp 1 harus disetujui.",
  impact="Faktur jasa makloon dengan selisih kecil tidak lagi menunggu persetujuan; nilai kain hasil dan hutang ke mitra "
         "ikut selisihnya. " + KALIMAT_BERTANGGAL,
  example="0,5 → nilai jasa diterima Rp 20.000.000, faktur Rp 20.100.000 (0,5 %) dicocokkan langsung; Rp 20.200.000 diajukan",
  consumers=("services/isi_tagihan.py:ambang",), risk="high",
  permission=("settings", "manage"), bertanggal=True)

# PP-12 — batas rupiah jasa berdiri sendiri: melonggarkan tagihan barang atau kontrabon tidak ikut melonggarkan faktur jasa.
E("makloon.selisih_faktur_diabaikan_rp", group="pembelian", section="isi-tagihan", type="money", default=0, min=0, step=1000, unit="Rp",
  scopes=G, permission=("settings", "manage"), bertanggal=False,
  label="Selisih kecil faktur jasa yang diabaikan",
  help="Faktur mitra makloon atau perbaikan yang nilai jasanya berbeda sampai angka ini dicocokkan langsung tanpa persetujuan. Berdiri sendiri: "
       "tidak mengikuti pengaturan tagihan barang dan kontrabon. Isi 0 = setiap selisih di atas Rp 1 harus disetujui.",
  impact="Menaikkan angka ini membuat selisih kecil pada faktur jasa langsung menjadi hutang tanpa dilihat orang lain.",
  example="Rp 5.000 · nilai jasa Rp 20.000.000, faktur Rp 20.004.000 → dicocokkan langsung; Rp 20.006.000 → diajukan",
  consumers=("services/isi_tagihan.py:ambang",), risk="medium", related=("makloon.toleransi_selisih_faktur_pct",))

# MP-T5b (K-74, permintaan klien 16 Nov) — pengeluaran bahan dari gudang greige/PFD/PFP wajib menyebut peruntukannya.
E("makloon.peruntukan_wajib_tahap", group="pembelian", section="makloon", type="list", items="options",
  options=({"value": "yarn", "label": "Benang"}, {"value": "grey", "label": "Greige"},
           {"value": "pfd", "label": "PFD"}, {"value": "pfp", "label": "PFP"}, {"value": "finished", "label": "Bahan jadi"}),
  default=["grey", "pfd", "pfp"], scopes=G,
  label="SPK wajib peruntukan untuk bahan bertahap",
  help="Order makloon yang bahannya bertahap ini wajib menyebut peruntukannya: untuk pelanggan, untuk toko, atau stok. "
       "Order dari permintaan pembelian (PR) mengikuti PR-nya.",
  impact="Order makloon tanpa peruntukan untuk bahan di tahap ini ditolak; peruntukan tercetak di surat jalan kirim bahan.",
  example="Greige, PFD, PFP → kirim greige ke pencelup harus menyebut 'untuk toko AB' atau 'stok'",
  consumers=("services/makloon_order_service.py:_resolve_purpose",), risk="medium",
  permission=_MAKLOON_PERM)

# G2-F (O10-1, pemilik 29 Nov) — tenggat langkah makloon dari lead time kontrak/mitra; peringatan H-n ke pemegang izin
# catat progres makloon (penerima bisa diatur di tabel penerima pengingat). Bawaan 2 = usul pelaksana yang disetujui.
E("makloon.peringatan_sebelum_tenggat_hari", group="pembelian", section="makloon", type="duration", default=2,
  min=0, max=60, step=1, unit="hari", scopes=G,
  label="Ingatkan sebelum tenggat makloon (hari)",
  help="Berapa hari sebelum tenggat langkah makloon (dari lead time kontrak atau mitra) petugas makloon diingatkan. "
       "0 = tidak ada peringatan sebelum tenggat; pengingat hanya dikirim saat tenggat sudah lewat.",
  impact="Menentukan kapan langkah tampil 'Mendekati tenggat' di Stok di Mitra dan kapan pengingatnya dikirim. Angka "
         "besar = diingatkan lebih awal.",
  example="2 → celup dikirim 1 Des dengan lead time 10 hari (tenggat 11 Des) diingatkan mulai 9 Des",
  consumers=("services/makloon_wip_service.py:posisi_di_mitra",
             "services/makloon_wip_service.py:job_tenggat_reminder"), risk="low",
  permission=_MAKLOON_PERM, bertanggal=False)   # G2-fix — dibaca saat daftar/pengingat dihitung

E("makloon.auto_claim", group="pembelian", section="makloon", type="bool", default=True, scopes=G,
  label="Buka klaim otomatis saat selisih besar",
  help="Sistem langsung membuat dokumen klaim ketika selisih melewati toleransi.",
  impact="Bila mati, selisih hanya dicatat — tim harus membuat klaim manual (berisiko terlupa).",
  example="Aktif → selisih −4% otomatis membentuk klaim status 'menunggu persetujuan'",
  consumers=("services/makloon_order_service.py", "services/contract_service.py"), risk="medium",
  permission=_MAKLOON_PERM)

E("makloon.claim_approval_roles", group="pembelian", section="makloon", type="list",
  default=["manager", "admin"], scopes=G,
  label="Peran yang boleh menyetujui klaim makloon",
  help="Peran yang berwenang menyetujui tindakan klaim ke mitra makloon (potong tagihan, ganti rugi, atau diterima).",
  impact="Menentukan siapa yang bisa menutup klaim dan membebankan biaya ke mitra.",
  example="['Manajer','admin'] → supervisor gudang tidak bisa menyetujui klaim",
  consumers=("services/approval_policy_service.py:default_rows_for",), risk="high",
  permission=_MAKLOON_PERM,
  # KP-T4 — isi kunci ini pindah ke tabel kebijakan persetujuan (`approval_policies`).
  status="not_used", not_used_reason=_KPT4_TIDAK_DIPAKAI,
  items="roles")

E("makloon.contract_mode", group="pembelian", section="makloon", type="enum", default="warn",
  options=({"value": "off", "label": "Tidak diwajibkan"},
           {"value": "warn", "label": "Peringatan bila tanpa kontrak"},
           {"value": "block", "label": "Tolak bila tanpa kontrak"}),
  scopes=G,
  label="Order makloon wajib punya kontrak?",
  help="Seberapa keras order makloon harus merujuk kontrak tarif yang berlaku: tidak diwajibkan, diberi peringatan, "
       "atau ditolak bila tanpa kontrak.",
  impact="Mode 'Tolak bila tanpa kontrak' mencegah order tanpa kontrak — tarif selalu terkendali, tetapi mitra baru "
         "harus dibuatkan kontrak lebih dulu.",
  example="Tolak bila tanpa kontrak → order makloon tanpa kontrak aktif ditolak",
  consumers=("services/makloon_order_service.py", "services/contract_service.py"), risk="high",
  permission=_MAKLOON_PERM)

# G2-E (MK-3, N11-01…03; keputusan pemilik O11-1…O11-4) — rantai artikel teratur. Bawaan = perilaku hari ini (tidak
# diperiksa / tidak ditolak); dinyalakan per PT sesudah MD melengkapi tahap & kain dasar (daftar "Data rantai artikel").
E("makloon.rantai_artikel", group="pembelian", section="makloon", type="enum", default="off",
  options=({"value": "off", "label": "Tidak diperiksa (cara lama)"},
           {"value": "warn", "label": "Periksa dan beri peringatan"},
           {"value": "block", "label": "Menyimpang wajib alasan dan izin"}),
  scopes=G, requires_reason=True,
  label="SPK & rute wajib ikut rantai artikel",
  help="Bahan setiap langkah harus sekeluarga dengan barang hasilnya lewat kain dasar atau kain dasar pengganti di "
       "Master Produk, dan urutan tahap SPK harus sama dengan rute terdaftar artikel itu. Berlaku untuk SPK dan rute "
       "baru; SPK yang sudah ada tidak diubah.",
  impact="Mode 'Menyimpang wajib alasan dan izin': SPK yang memakai bahan di luar keluarga artikel atau tahap di luar "
         "rute baru bisa disimpan bila alasan ditulis dan pembuatnya punya izin menyimpang dari rute; rute yang tidak "
         "sesuai kain dasar ditolak. Mode peringatan hanya mencatat.",
  example="Jadi Lurik Merah berkain dasar PFD Lurik ← Greige Lurik: SPK dari Greige Polos ditolak tanpa alasan dan izin",
  consumers=("services/article_chain_service.py:mode",), risk="high",
  permission=_MAKLOON_PERM, bertanggal=False)   # G2-fix — dibaca saat SPK/rute dibuat

E("makloon.tolak_produk_tanpa_tahap", group="pembelian", section="makloon", type="bool", default=False, scopes=G,
  label="Tolak SPK berbahan atau berhasil tanpa tahap",
  help="Bila menyala, SPK yang bahan atau hasil langkahnya belum punya tahap (benang, greige, PFD, PFP, jadi) di "
       "Master Produk ditolak. Bila mati, produk lama tanpa tahap tetap lolos seperti sekarang.",
  impact="Tahap barang wajib diisi MD sebelum SPK dibuat; urutan tahap SPK selalu bisa diperiksa.",
  example="Menyala → SPK celup dari kain tanpa tahap ditolak sampai tahapnya diisi di Master Produk",
  consumers=("services/article_chain_service.py:tolak_tanpa_tahap",), risk="medium",
  permission=_MAKLOON_PERM, bertanggal=False)   # G2-fix — dibaca saat SPK dibuat

E("makloon.default_shrinkage_pct", group="pembelian", section="makloon", type="pct", default=0.0,
  min=0, max=100, step=0.5, unit="%", scopes=G, simulate="makloon_variance",
  label="Susut standar proses makloon",
  help="Perkiraan penyusutan bawaan proses (mis. penyusutan kain saat dicelup) bila kontrak belum mencantumkan "
       "angkanya. Isi 0 = tidak ada penyusutan yang diperkirakan.",
  impact="Mempengaruhi estimasi hasil dan perhitungan selisih/klaim.",
  example="Susut 3% · kirim 1.000 yard → estimasi kembali 970 yard",
  consumers=("services/makloon_order_service.py", "services/contract_service.py"), risk="medium",
  permission=_MAKLOON_PERM)

# G5-D (MK-5; tambahan pemilik 3 "rumus bisa di set, beda per artikel dan supplier"; O12-1 tabel per tahap sebagai dasar,
# kontrak mitra menimpa) — urutan sumber susut, hasil per satuan bahan, dan barang sisa langkah makloon. Isian di langkah
# SPK selalu pertama, susut standar PT selalu terakhir. Bawaan = perilaku sebelum paket ini (kontrak > resep), karena
# tabel Aturan Hasil kosong saat dipasang. Bertanggal: SPK memotret urutan yang berlaku pada tanggal SPK.
# G5-fix (M-6) — `lengkap=True`: daftar ini hanya mengatur URUTAN ketujuh tingkat; daftar tanpa tingkat kontrak (atau
# kosong) dulu diterima dan kontrak mitra diabaikan diam-diam (O12-1 "kontrak mitra menimpa" padam tanpa pesan).
E("makloon.urutan_sumber_hasil", group="pembelian", section="makloon-hasil", type="list", items="options",
  ordered=True, lengkap=True,
  options=({"value": "kontrak_artikel", "label": "Kontrak mitra yang menyebut barang hasil"},
           {"value": "mitra_artikel", "label": "Aturan hasil mitra dan artikel"},
           {"value": "kontrak", "label": "Kontrak mitra"},
           {"value": "mitra_tahap", "label": "Aturan hasil mitra (semua artikel)"},
           {"value": "artikel_tahap", "label": "Aturan hasil artikel (semua mitra)"},
           {"value": "tahap", "label": "Aturan hasil tahap"},
           {"value": "resep", "label": "Resep proses"}),
  default=["kontrak_artikel", "mitra_artikel", "kontrak", "mitra_tahap", "artikel_tahap", "tahap", "resep"],
  scopes=G, requires_reason=True,
  label="Urutan sumber susut dan hasil makloon",
  help="Dari mana angka susut, hasil per satuan bahan, dan barang sisa langkah makloon diambil: sumber teratas yang "
       "mengisi angka itu yang dipakai. Semua sumber selalu dipakai; yang diatur hanya urutannya. Angka yang diketik "
       "di langkah SPK selalu menang; bila tidak ada sumber yang mengisi susut, dipakai susut standar proses makloon. "
       "Barang sisa dari resep proses tetap didahulukan.",
  impact="Mengubah estimasi hasil dan dasar klaim selisih SPK baru, rencana bahan dari rute, dan perkiraan hasil jadi. "
         "SPK yang sudah dibuat tidak berubah. " + KALIMAT_BERTANGGAL,
  example="Aturan hasil artikel di atas kontrak → celup Lurik Merah memakai susut 5 % dari Aturan Hasil walau kontrak "
          "pencelup menulis 4 %",
  consumers=("services/makloon_order_service.py:urutan_sumber_hasil",), risk="medium",
  permission=_MAKLOON_PERM, bertanggal=True)

# G5-D (O12-3, MENUNGGU MD: "GSM dan lebar greige di master sudah benar? Atau ada angka yard per kg per artikel?") — isian
# opsional "Yard per kg" di Master Produk › artikel. Bawaan = perilaku sebelum paket ini: gramasi × lebar dulu, yard per
# kg hanya bila gramasi/lebar kosong. Bila MD memutuskan angka yard per kg yang dipakai, cukup ubah pilihan ini.
E("makloon.konversi_berat_utama", group="pembelian", section="makloon-hasil", type="enum", default="gsm_lebar",
  options=({"value": "gsm_lebar", "label": "Gramasi × lebar dulu, yard per kg bila kosong"},
           {"value": "yard_per_kg", "label": "Yard per kg artikel dulu, gramasi × lebar bila kosong"}),
  scopes=G, requires_reason=True,
  label="Hitung kg ke yard makloon memakai",
  help="Estimasi makloon dari benang (kg) ke kain (yard) dan sebaliknya membutuhkan berat per yard. Pilih apakah "
       "gramasi × lebar di Master Produk atau angka yard per kg artikel yang didahulukan; yang lain dipakai bila "
       "isian pertama kosong.",
  impact="Mengubah estimasi hasil, rencana bahan dari rute, dan perkiraan hasil jadi untuk SPK baru. SPK yang sudah "
         "dibuat tidak dihitung ulang kecuali langkah berikutnya diperkirakan ulang setelah hasil diterima.",
  example="Greige Lurik yard per kg 6 → 100 kg benang susut 3 % ≈ 582 yard",
  consumers=("services/makloon_order_service.py:konversi_berat",), risk="medium",
  permission=_MAKLOON_PERM, bertanggal=False)

# G5-D (O12-1 "hasil nyata (rata-rata 6 bulan) tampil sebagai pembanding") — jendela hasil nyata di layar Aturan Hasil
# dan Perkiraan Hasil Jadi. Pembanding saja: tidak mengubah estimasi SPK.
E("makloon.realisasi_jendela_bulan", group="pembelian", section="makloon-hasil", type="int", default=6, min=1, max=36,
  step=1, unit="bulan", scopes=G,
  label="Hasil nyata makloon dihitung dari (bulan)",
  help="Berapa bulan terakhir penerimaan hasil makloon yang dirata-rata menjadi susut nyata per tahap, artikel, dan "
       "mitra, sebagai pembanding angka Aturan Hasil. Hanya pembanding: estimasi SPK tidak berubah.",
  impact="Angka makin besar = rata-rata lebih stabil tetapi lambat mengikuti perubahan mitra; makin kecil = lebih "
         "cepat berubah.",
  example="6 → susut nyata celup Lurik Merah di Pencelup A dari penerimaan 6 bulan terakhir",
  consumers=("services/makloon_hasil_service.py:jendela_bulan",), risk="low",
  permission=_MAKLOON_PERM, bertanggal=False)

# G6-B (MK-2; keputusan pemilik O9-5 "susut di atas toleransi yang tidak diklaim → beban kerugian, bisa diubah per PT").
# Bawaan `ke_hpp` = perilaku hari ini: pilihan "ke beban" baru berlaku sesudah Finance memetakan akun beban susut
# (`makloon.beban_susut_abnormal`, tanpa bawaan — H4). Bertanggal: dibaca pada tanggal hasil langkah diterima.
E("makloon.susut_di_atas_toleransi", group="pembelian", section="makloon-hasil", type="enum", default="ke_hpp",
  options=({"value": "ke_hpp", "label": "Masuk nilai kain hasil"},
           {"value": "ke_beban", "label": "Dibebankan sebagai kerugian"}),
  scopes=G, requires_reason=True,
  label="Susut makloon di atas toleransi tanpa klaim",
  help="Bila hasil makloon kurang melewati toleransi dan selisihnya diterima dengan catatan (tidak diklaim ke mitra): "
       "nilai bagian yang hilang di atas toleransi tetap masuk nilai kain hasil, atau dibebankan sebagai kerugian dan "
       "nilai kain yang masih ada turun. Bagian yang sudah terjual tetap di harga pokok penjualan. Pilihan dibebankan "
       "membutuhkan akun beban susut makloon di Pemetaan Akun.",
  impact="Dibebankan: keputusan terima dengan catatan menurunkan nilai roll hasil yang masih ada dan menambah beban "
         "kerugian; tanpa akun beban susut keputusan itu ditolak. " + KALIMAT_BERTANGGAL,
  example="Toleransi 3 %, hasil kurang 20 %: 17 % di atas toleransi senilai Rp 1.700.000 → dibebankan, roll di gudang "
          "turun nilainya",
  consumers=("services/makloon_ap_service.py:susut_ke_beban",), risk="high",
  permission=("settings", "manage"), bertanggal=True)

# G6-B (MK-2; keputusan pemilik O9-4 "kiriman sebagian langsung jadi stok yang bisa dijual dan ditagih per kiriman").
# Bawaan `ditahan` = perilaku hari ini; menyalakan per kiriman untuk PT nyata = sakelar tulis per PT (titik henti H5).
# Tidak bertanggal: mode DIPOTRET di tiap kiriman saat diterima.
E("makloon.posting_kiriman_sebagian", group="pembelian", section="makloon-hasil", type="enum", default="ditahan",
  options=({"value": "ditahan", "label": "Ditahan sampai kiriman terakhir"},
           {"value": "per_kiriman", "label": "Langsung jadi stok dan tagihan per kiriman"}),
  scopes=G, requires_reason=True,
  label="Kiriman hasil makloon sebagian",
  help="Saat hasil makloon datang sebagian lewat Penerimaan Barang: ditahan (belum jadi stok, nilai, maupun tagihan "
       "sampai kiriman terakhir), atau langsung jadi stok bernilai dan tagihan jasa per kiriman. Per kiriman membagi "
       "nilai bahan di mitra menurut jumlah hasil yang datang dibanding perkiraan hasil langkah; kiriman terakhir "
       "menyelesaikan sisanya.",
  impact="Per kiriman: kain hasil yang sudah datang bisa dijual dan tagihan mitranya dicocokkan per kiriman; stok di "
         "mitra dan barang akan datang turun sesuai kiriman. Kiriman yang sudah diterima tidak berubah bila pilihan ini "
         "diubah.",
  example="Perkiraan 5.000 yard, datang 2.000 yard → 40 % nilai benang di mitra pindah ke 2.000 yard kain, tagihan jasa "
          "2.000 yard lahir",
  consumers=("services/makloon_kiriman_service.py:mode_kiriman",), risk="high",
  permission=("settings", "manage"), bertanggal=False)

E("makloon.require_output_product", group="pembelian", section="makloon", type="bool", default=True, scopes=G,
  label="Wajib tentukan produk hasil",
  help="Order makloon harus menyebutkan produk hasil, bukan hanya produk bahan.",
  impact="Bila mati, hasil makloon bisa masuk tanpa identitas produk — HPP & stok jadi kabur.",
  example="Aktif → langkah celup wajib memilih produk hasil 'Lurik Merah Grade A'",
  consumers=("services/makloon_order_service.py", "services/contract_service.py"), risk="medium",
  permission=_MAKLOON_PERM)

E("makloon.require_yield_reason", group="pembelian", section="makloon", type="bool", default=True, scopes=G,
  label="Wajib alasan bila estimasi hasil diubah",
  help="Bila petugas menimpa angka estimasi hasil, alasannya wajib ditulis dan masuk audit.",
  impact="Menjaga agar estimasi tidak diubah diam-diam untuk menutupi selisih.",
  example="Aktif → mengubah estimasi 970 → 940 wajib mengisi alasan",
  consumers=("routers/makloon_orders.py", "services/contract_service.py"), risk="medium",
  permission=_MAKLOON_PERM)

# ═══════════════════════════════════════════════════════════════════════════
# SDM & PENGGAJIAN (scope `hr`)
# ═══════════════════════════════════════════════════════════════════════════
# FASE G-0 — editor lama `PayrollSetupView` DIHAPUS dan digabung ke Pusat
# Pengaturan. Agar penggabungan itu tidak diam-diam MENCABUT wewenang manager
# (yang sejak dulu boleh menulis PUT /api/hr/payroll/settings lewat izin
# `hr.manage_payroll`), setting yang dulu tercakup `SETTINGS_KEYS` di
# routers/hr_payroll.py memakai izin domainnya sendiri, bukan `settings.manage`.
_HR_PAYROLL = ("hr", "manage_payroll")

_BPJS = (
    ("kes_rate_employee", 1.0, "BPJS Kesehatan — potongan karyawan",
     "Persen gaji yang dipotong dari karyawan untuk BPJS Kesehatan."),
    ("kes_rate_employer", 4.0, "BPJS Kesehatan — beban perusahaan",
     "Persen gaji yang dibayar perusahaan untuk BPJS Kesehatan."),
    ("jht_rate_employee", 2.0, "JHT — potongan karyawan",
     "Persen gaji yang dipotong dari karyawan untuk Jaminan Hari Tua."),
    ("jht_rate_employer", 3.7, "JHT — beban perusahaan",
     "Persen gaji yang dibayar perusahaan untuk Jaminan Hari Tua."),
    ("jp_rate_employee", 1.0, "Jaminan Pensiun — potongan karyawan",
     "Persen gaji yang dipotong dari karyawan untuk Jaminan Pensiun."),
    ("jp_rate_employer", 2.0, "Jaminan Pensiun — beban perusahaan",
     "Persen gaji yang dibayar perusahaan untuk Jaminan Pensiun."),
    ("jkm_rate_employer", 0.3, "JKM — beban perusahaan",
     "Persen gaji yang dibayar perusahaan untuk Jaminan Kematian."),
)
# G3-B (4d) — tarif & plafon BPJS bertanggal: slip dibaca pada AKHIR PERIODE GAJI (`aturan_bpjs`), jadi tarif baru
# yang dijadwalkan tidak mengubah slip periode sebelumnya, juga bila dihitung ulang. Nilai dokumen HR lama = nilai awal.
_BPJS_BERTANGGAL = dict(scopes=G, bertanggal=True, awal_dari_lama=True)
_BPJS_PEMAKAI = ("services/hr_payroll_service.py:aturan_bpjs", "services/hr_payroll_service.py:bpjs_breakdown",
                 "services/hr_service.py")
for _f, _d, _lab, _help in _BPJS:
    E(f"hr.bpjs.{_f}", group="sdm", section="bpjs", type="pct", default=_d, min=0, max=100, step=0.1,
      unit="%", simulate="payroll_bpjs",
      # KF-T4 — arti 0 (tarif × upah = 0) dan istilah glosarium ("penggajian", tanpa "diposting").
      label=_lab, help=_help + (" Isi 0 = tidak ada potongan ini." if _f.endswith("_employee")
                                else " Isi 0 = tidak ada iuran ini."),
      impact="Mengubah potongan/iuran slip gaji periode yang berakhir sejak tanggal berlaku. "
             "Slip gaji yang sudah disahkan tidak berubah. " + KALIMAT_BERTANGGAL,
      example=f"Gaji Rp 5.000.000 · tarif {_d}% → {rupiah(int(5_000_000 * _d / 100))}",
      consumers=_BPJS_PEMAKAI, risk="high", permission=_HR_PAYROLL, **_BPJS_BERTANGGAL)

E("hr.bpjs.kes_ceiling", group="sdm", section="bpjs", type="money", default=12000000, min=0,
  max=1000000000, step=100000, unit="Rp", simulate="payroll_bpjs", **_BPJS_BERTANGGAL,
  label="Batas atas upah BPJS Kesehatan",
  help="Upah di atas angka ini tidak menambah iuran BPJS Kesehatan. Isi 0 = tanpa batas atas.",
  impact="Membatasi iuran BPJS Kesehatan untuk karyawan bergaji tinggi. " + KALIMAT_BERTANGGAL,
  example="Batas Rp 12.000.000 · gaji Rp 20.000.000 → iuran dihitung dari Rp 12.000.000",
  consumers=_BPJS_PEMAKAI, risk="high",
  permission=_HR_PAYROLL)

E("hr.bpjs.jp_ceiling", group="sdm", section="bpjs", type="money", default=10042300, min=0,
  max=1000000000, step=100000, unit="Rp", simulate="payroll_bpjs", **_BPJS_BERTANGGAL,
  label="Batas atas upah Jaminan Pensiun",
  help="Upah di atas angka ini tidak menambah iuran Jaminan Pensiun (batas resmi BPJS). Isi 0 = tanpa batas atas.",
  impact="Membatasi iuran Jaminan Pensiun untuk karyawan bergaji tinggi. " + KALIMAT_BERTANGGAL,
  example="Batas Rp 10.042.300 · gaji Rp 15.000.000 → iuran dari Rp 10.042.300",
  consumers=_BPJS_PEMAKAI, risk="high",
  permission=_HR_PAYROLL)

E("hr.jkk_classes", group="sdm", section="bpjs", type="table",
  default=[{"class": "I", "rate": 0.24}, {"class": "II", "rate": 0.54},
           {"class": "III", "rate": 0.89}, {"class": "IV", "rate": 1.27},
           {"class": "V", "rate": 1.74}],
  **_BPJS_BERTANGGAL,
  row_shape="list",
  columns=({"name": "class", "label": "Kelas risiko", "type": "text", "default": "VI",
            "width": "140px"},
           {"name": "rate", "label": "Tarif JKK", "type": "pct", "default": 0.0,
            "unit": "%", "width": "140px"}),
  label="Kelas risiko JKK & tarifnya",
  help="Tarif Jaminan Kecelakaan Kerja per kelas risiko pekerjaan. Setiap karyawan "
       "dipetakan ke salah satu kelas.",
  impact="Mengubah beban JKK perusahaan pada slip gaji periode yang berakhir sejak tanggal berlaku. "
         + KALIMAT_BERTANGGAL,
  example="Kelas III 0,89% · gaji Rp 5.000.000 → JKK Rp 44.500",
  consumers=("services/hr_payroll_service.py:aturan_bpjs", "routers/hr.py", "routers/hr_payroll.py"), risk="high",
  permission=_HR_PAYROLL)

E("hr.ter_enabled", group="sdm", section="pph21", type="bool", default=True, scopes=G,
  simulate="payroll_pph21",
  label="Pakai metode TER untuk PPh 21",
  help="TER (Tarif Efektif Rata-rata) adalah metode resmi sejak 2024: pajak bulanan dihitung "
       "dari tarif efektif berdasarkan kategori PTKP, bukan dari perhitungan tahunan.",
  impact="Menentukan cara PPh 21 bulanan dihitung pada slip gaji.",
  example="Aktif · kategori A · bruto Rp 8.000.000 → PPh 21 memakai tarif TER kategori A",
  consumers=("services/hr_payroll_service.py",),
  related=("hr.ptkp_table",), risk="high", permission=_HR_PAYROLL)

# ── PK-46 — tabel PPh 21 dari pengaturan BERTANGGAL BERLAKU (PY-03, KP-36) ─────────────────────────────────────────────
# Bawaan = isi konstanta kode lama APA ADANYA, dipindah tanpa diketik ulang ke `data/pph21_bawaan.py` (satu-satunya
# pemakainya blok ini). Isi itu BELUM diverifikasi terhadap lampiran peraturan; tabel terverifikasi pemilik dimuat
# lewat `scripts/muat_pph21_terverifikasi.py` (K-42, titik henti H4). Bentuk nilai: tarif dalam PERSEN, batas atas
# rupiah, baris terakhir tanpa batas (`None`) — konversi dari bentuk kode lama (pecahan, `INF`) ada di `_jenjang`.
from data.pph21_bawaan import (  # noqa: E402
    BIAYA_JABATAN_MONTHLY_CAP, BIAYA_JABATAN_RATE, PASAL17, PTKP_AMOUNT, PTKP_TO_TER, TER_TABLES,
)


def _jenjang(tabel):
    """[(batas_atas, tarif pecahan)] kode lama → [{batas_atas, tarif_pct}] pengaturan (INF → tanpa batas)."""
    return [{"batas_atas": None if batas == float("inf") else batas, "tarif_pct": round(tarif * 100, 10)}
            for batas, tarif in tabel]


_KATEGORI_TER = ({"value": "A", "label": "A"}, {"value": "B", "label": "B"}, {"value": "C", "label": "C"})
_PPH21 = dict(
    group="sdm", section="pph21", scopes=("global",), bertanggal=True, risk="high", requires_reason=True, permission=_HR_PAYROLL,
    consumers=("services/hr_payroll_service.py:aturan_pph21",),
    impact="Mengubah PPh 21 yang dipotong mulai tanggal berlaku; slip periode sebelum tanggal itu tidak berubah.",
)
# `example` tanpa angka sampai berkas terverifikasi pemilik dimuat (unit PK-46 bagian Pengaturan).
_CONTOH_BERTANGGAL = ("Isi tabel tahun depan, pilih 'Berlaku sejak' awal tahun itu — slip bulan-bulan sebelumnya "
                      "tetap dihitung dengan tabel lama")

E("hr.pph21.ter_table", type="table", **_PPH21,
  default=[{"kategori": k, **baris} for k in ("A", "B", "C") for baris in _jenjang(TER_TABLES[k])],
  row_shape="list", value_format="tarif_berjenjang",
  columns=({"name": "kategori", "label": "Kategori", "type": "enum", "default": "A",
            "options": _KATEGORI_TER, "width": "110px"},
           {"name": "batas_atas", "label": "Batas atas bruto sebulan (kosong = tanpa batas)", "type": "money",
            "default": ""},
           {"name": "tarif_pct", "label": "Tarif", "type": "pct", "default": 0.0, "unit": "%", "width": "120px"}),
  label="Tarif efektif PPh 21 bulanan",
  help="Tarif menurut penghasilan bruto sebulan untuk tiap kategori. Baris terakhir tiap kategori tanpa batas atas. "
       "Bawaan sistem belum diverifikasi terhadap lampiran peraturan.",
  example=_CONTOH_BERTANGGAL)

E("hr.pph21.ptkp_to_ter", type="table", **_PPH21,
  default=dict(PTKP_TO_TER),
  row_shape="map",
  columns=({"name": "__key", "label": "Status PTKP", "type": "text", "width": "160px"},
           {"name": "__value", "label": "Kategori tarif", "type": "enum", "options": _KATEGORI_TER}),
  label="Kategori tarif per status PTKP",
  help="Status PTKP karyawan menentukan kategori A, B, atau C.",
  example="Status karyawan dicari di tabel ini; kategorinya menentukan tabel tarif efektif yang dipakai slip")

E("hr.ptkp_table", type="table", **_PPH21,
  default=dict(PTKP_AMOUNT),
  row_shape="map",
  columns=({"name": "__key", "label": "Status PTKP", "type": "text", "width": "160px"},
           {"name": "__value", "label": "PTKP setahun", "type": "money"}),
  label="PTKP setahun per status",
  help="Dipakai saat menghitung ulang pajak pada masa pajak terakhir (Desember atau bulan karyawan keluar).",
  example=_CONTOH_BERTANGGAL,
  related=("hr.ter_enabled",))

E("hr.pph21.pasal17_table", type="table", **_PPH21,
  default=_jenjang(PASAL17),
  row_shape="list", value_format="tarif_berjenjang",
  columns=({"name": "batas_atas", "label": "Batas atas penghasilan kena pajak setahun (kosong = tanpa batas)",
            "type": "money", "default": ""},
           {"name": "tarif_pct", "label": "Tarif", "type": "pct", "default": 0.0, "unit": "%", "width": "120px"}),
  label="Tarif pajak penghasilan setahun (berlapis)",
  help="Dipakai pada masa pajak terakhir.",
  example=_CONTOH_BERTANGGAL)

E("hr.pph21.biaya_jabatan_pct", type="pct", **_PPH21,
  default=round(BIAYA_JABATAN_RATE * 100, 10), min=0, max=100, step=0.01, unit="%",
  label="Biaya jabatan (% dari bruto)",
  help="Pengurang penghasilan pada hitung ulang setahun. 0 = tanpa biaya jabatan.",
  example="Persen ini dikalikan bruto setahun, lalu dibatasi batas bulanan × jumlah bulan bekerja")

E("hr.pph21.biaya_jabatan_maks_bulanan", type="money", **_PPH21,
  default=BIAYA_JABATAN_MONTHLY_CAP, min=0, max=100000000, step=1000, unit="Rp",
  label="Batas biaya jabatan per bulan (Rp)",
  help="0 = biaya jabatan selalu nol.",
  example="Batas ini dikalikan jumlah bulan bekerja dalam setahun pajak")
# ── akhir blok PK-46 ──────────────────────────────────────────────────────────────────────────────────────────────────

# PY-T3 — dua kunci lama ini kini dibaca lewat `hr_pay_rules.rules` (satu pembaca aturan hitung gaji).
# G3-B (4d) — semua kunci LEMBUR bertanggal: dibaca pada akhir periode gaji (slip) / tanggal absensi (menit lembur),
# jadi perubahan aturan lembur tidak mengubah periode sebelumnya. Nilai dokumen HR lama = nilai awal.
_LEMBUR_BERTANGGAL = dict(bertanggal=True, awal_dari_lama=True)
E("hr.overtime.multiplier", group="sdm", section="lembur", type="decimal", default=1.5, min=1, max=5,
  step=0.1, unit="× upah/jam", scopes=G, simulate="payroll_overtime", **_LEMBUR_BERTANGGAL,
  label="Pengali upah lembur",
  help="Kelipatan upah per jam untuk jam lembur. Dipakai hanya bila cara hitung pengali = flat.",
  impact="Mengubah nominal lembur pada slip gaji periode yang berakhir sejak tanggal berlaku. " + KALIMAT_BERTANGGAL,
  example="Upah/jam Rp 28.900 · pengali 1,5 · 4 jam → lembur Rp 173.400",
  consumers=("services/hr_pay_rules.py:rules",),
  related=("hr.overtime.hours_divisor", "hr.overtime.mode"), risk="medium", permission=_HR_PAYROLL)

E("hr.overtime.hours_divisor", group="sdm", section="lembur", type="int", default=173, min=1, max=400,
  step=1, unit="jam/bulan", scopes=G, simulate="payroll_overtime", **_LEMBUR_BERTANGGAL,
  label="Pembagi jam untuk upah per jam",
  help="Angka pembagi gaji bulanan menjadi upah per jam. Standar Kemnaker = 173.",
  impact="Mengubah dasar upah per jam sehingga seluruh nominal lembur berubah. " + KALIMAT_BERTANGGAL,
  example="Gaji Rp 5.000.000 ÷ 173 → upah/jam Rp 28.902",
  consumers=("services/hr_pay_rules.py:rules",), risk="medium", permission=_HR_PAYROLL)

# ── PY-T3 (PY-04, PY-07, PY-08; K-38, K-39) — aturan hitung gaji per PT. Satu-satunya pembaca:
# `services/hr_pay_rules.py:rules`. Bawaan = perilaku sebelum unit ini, kecuali `hr.overtime.sumber` (K-39). ──────────
_PYT3 = dict(group="sdm", scopes=G, risk="high", requires_reason=True, permission=_HR_PAYROLL,
             consumers=("services/hr_pay_rules.py:rules",))

E("hr.overtime.sumber", section="lembur", type="enum", default="pengajuan",   # K-39 — wajib pengajuan
  options=({"value": "pengajuan", "label": "Pengajuan lembur yang disetujui saja"},
           {"value": "absensi", "label": "Pengajuan, lalu menit lebih di absensi"}),
  label="Lembur dibayar berdasarkan",
  help="Pengajuan lembur yang disetujui saja, atau juga menit lebih di absensi pada tanggal tanpa pengajuan.",
  impact="Pada pilihan pengajuan, lembur tanpa pengajuan tidak dibayar. " + KALIMAT_BERTANGGAL,
  example="Pulang 2 jam lebih lama tanpa pengajuan → tidak dibayar", **_PYT3, **_LEMBUR_BERTANGGAL)

E("hr.overtime.ambang_menit", section="lembur", type="int", default=0, min=0, max=240, step=5, unit="menit",
  label="Lembur absensi minimal (menit)",
  help="Menit lebih di absensi di bawah angka ini tidak dihitung. 0 = semua dihitung. Hanya untuk lembur yang dibayar "
       "dari absensi.",
  impact="Menit lebih yang lebih pendek dari angka ini tidak dibayar. " + KALIMAT_BERTANGGAL,
  example="Minimal 30 → lebih 20 menit diabaikan", **_PYT3, **_LEMBUR_BERTANGGAL)

E("hr.overtime.mode", section="lembur", type="enum", default="bertingkat",
  options=({"value": "bertingkat", "label": "Bertingkat menurut aturan lembur"},
           {"value": "flat", "label": "Flat: satu pengali untuk semua jam"}),
  simulate="payroll_overtime",
  label="Cara menghitung pengali lembur",
  help="Bertingkat: 1,5× jam pertama lalu 2× (hari libur 2×/3×/4×). Flat: satu pengali dari \"Pengali upah lembur\".",
  impact="Mengubah nominal lembur. " + KALIMAT_BERTANGGAL,
  example="2 jam, upah sejam Rp 30.000 → Rp 105.000 atau Rp 90.000", **_PYT3, **_LEMBUR_BERTANGGAL)

E("hr.overtime.work_days_per_week", section="lembur", type="enum", default="5",
  options=({"value": "5", "label": "5 hari (Senin–Jumat)"}, {"value": "6", "label": "6 hari (Senin–Sabtu)"}),
  label="Hari kerja seminggu",
  help="Menentukan Sabtu hari kerja atau hari istirahat, untuk lembur dan hitungan hari kerja.",
  impact="Mengubah jenis hari lembur Sabtu dan banyaknya hari kerja untuk prorata dan potongan. "
         + KALIMAT_BERTANGGAL,
  example="6 → Sabtu dihitung hari kerja", **_PYT3, **_LEMBUR_BERTANGGAL)

E("hr.overtime.hitung_absensi", section="lembur", type="enum", default="jam_kerja_lebih",
  options=({"value": "jam_kerja_lebih", "label": "Jam kerja melebihi durasi shift"},
           {"value": "lewat_jam_pulang", "label": "Hanya waktu sesudah jam pulang shift"}),
  label="Menit lembur di absensi dihitung dari",
  help="Jam kerja melebihi durasi shift, atau hanya waktu setelah jam pulang.",
  impact="Datang lebih awal tidak lagi terhitung pada pilihan kedua. Berlaku untuk absensi yang dicatat sesudahnya.",
  # G3-B — TIDAK bertanggal: menit lembur dihitung saat absensi DICATAT (PY-T3), bukan pada tanggal absensinya.
  example="Masuk 07.00, pulang 17.30, shift 08–17 → 90 atau 30 menit", **_PYT3, bertanggal=False)

E("hr.prorata_masuk_keluar", section="prorata-potongan", type="enum", default="mati",
  options=({"value": "mati", "label": "Tidak diprorata: gaji sebulan penuh"},
           {"value": "hari_kalender", "label": "Prorata menurut hari kalender"},
           {"value": "hari_kerja", "label": "Prorata menurut hari kerja"}),
  label="Gaji karyawan masuk/keluar tengah bulan",
  help="Cara menghitung gaji bulan pertama dan terakhir. Yang dibagi hanya komponen bertanda Diprorata.",
  impact="Selain tidak diprorata, gaji bulan itu dibayar sebanding hari bekerja.",
  example="Masuk 16 Nov, gaji Rp 6.000.000, hari kalender → Rp 3.000.000", **_PYT3)

E("hr.potongan_alpha", section="prorata-potongan", type="bool", default=False,
  label="Potong gaji untuk hari tidak hadir",
  help="Hari kerja tanpa absensi dan tanpa cuti dipotong sebesar upah sehari. Nyalakan hanya bila absensi dipakai "
       "semua karyawan.",
  impact="Mengurangi gaji bersih.",
  example="2 hari dari 21 hari kerja, gaji Rp 6.300.000 → potong Rp 600.000", **_PYT3)

E("hr.potongan_cuti_tanpa_gaji", section="prorata-potongan", type="bool", default=False,
  label="Potong gaji untuk cuti tanpa gaji",
  help="Hari cuti berjenis Cuti Tanpa Gaji yang disetujui dipotong sebesar upah sehari.",
  impact="Mengurangi gaji bersih.",
  example="1 hari → Rp 300.000", **_PYT3)

E("hr.potongan_telat_per_menit", section="prorata-potongan", type="money", default=0, min=0, max=100000, step=100,
  unit="Rp/menit",
  label="Potongan terlambat per menit (Rp)",
  help="Menit terlambat di absensi dikalikan angka ini. 0 = tidak dipotong.",
  impact="Mengurangi gaji bersih.",
  example="45 menit × Rp 1.000 → Rp 45.000", **_PYT3)

E("hr.pembulatan_rupiah", section="prorata-potongan", type="bool", default=False,
  label="Bulatkan angka slip ke rupiah penuh",
  help="Tanpa ini slip memakai dua angka di belakang koma.",
  impact="Semua angka slip dibulatkan ke rupiah terdekat, setengah ke atas.",
  example="Rp 3.142.857,14 → Rp 3.142.857", **_PYT3)

_TOGGLES = (
    # KF-T4 — teks Lampiran A (label, penjelasan); contoh & dampak per sakelar di `_TOGGLE_TEKS`.
    ("bpjs_kesehatan", True, "Hitung BPJS Kesehatan di slip gaji",
     "Menampilkan dan menghitung potongan serta iuran BPJS Kesehatan di slip gaji."),
    ("bpjs_ketenagakerjaan", True, "Hitung BPJS Ketenagakerjaan di slip gaji",
     "Menampilkan dan menghitung JHT, Jaminan Pensiun, JKK, dan JKM di slip gaji."),
    ("pph21", True, "Potong PPh 21 di slip gaji",
     "Menghitung dan memotong PPh 21 pada slip gaji karyawan."),
    ("npwp_required", False, "Wajibkan NPWP karyawan",
     "Bila aktif, NPWP wajib diisi saat mendaftarkan karyawan baru."),
)
_TOGGLE_DAMPAK = "Mengubah komponen yang muncul & dihitung pada penggajian periode berikutnya."
_TOGGLE_TEKS = {   # sakelar → (contoh, dampak)
    "bpjs_kesehatan": ("Mati → BPJS Kesehatan tidak muncul dan tidak dipotong di slip gaji", _TOGGLE_DAMPAK),
    "bpjs_ketenagakerjaan": ("Mati → JHT, JP, JKK, JKM tidak muncul di slip gaji", _TOGGLE_DAMPAK),
    "pph21": ("Mati → PPh 21 tidak dipotong di slip gaji", _TOGGLE_DAMPAK),
    "npwp_required": ("Aktif → karyawan baru tanpa NPWP tidak bisa disimpan",
                      "Data karyawan baru tidak bisa disimpan tanpa NPWP. Tidak mengubah hitungan gaji."),
}
# Consumer NYATA per toggle (diverifikasi services/config_health.py).
_TOGGLE_CONSUMERS = {
    "bpjs_kesehatan": ("services/hr_payroll_service.py:bpjs_breakdown",),
    "bpjs_ketenagakerjaan": ("services/hr_payroll_service.py:bpjs_breakdown",),
    "pph21": ("services/hr_payroll_service.py:compute_payslip",),
    "npwp_required": ("routers/hr.py:create_employee",),
}
for _f, _d, _lab, _help in _TOGGLES:
    E(f"hr.feature_toggles.{_f}", group="sdm", section=("pph21" if _f in ("pph21", "npwp_required") else "bpjs"),
      type="bool", default=_d, scopes=G,
      label=_lab, help=_help, impact=_TOGGLE_TEKS[_f][1], example=_TOGGLE_TEKS[_f][0],
      consumers=_TOGGLE_CONSUMERS[_f], risk="high", permission=_HR_PAYROLL)

E("hr.employment_types", group="sdm", section="lembur", type="list",
  default=["tetap", "kontrak", "harian", "borongan"], scopes=G,
  label="Jenis hubungan kerja",
  help="Daftar status kepegawaian yang bisa dipilih saat mendaftarkan karyawan.",
  impact="Menentukan pilihan pada form karyawan dan aturan penggajian yang menempel padanya.",
  example="Menambah 'magang' → muncul sebagai pilihan status karyawan baru",
  consumers=("routers/hr.py", "services/hr_service.py"), risk="medium",
  items="text")

# KM-T4 (PY-06, K-22) — sakelar per PT: komisi mesin, tidak ada komisi di gaji, atau Lembar Insentif yang disahkan.
# Bawaan `accrue_then_settle` = perilaku hari ini (H5: nilai PT nyata diubah pemilik). Satu pembaca:
# `hr_payroll_service.commission_mode` (slip, jurnal gaji, akrual manual, pengesahan lembar).
E("hr.payroll_commission_mode", group="sdm", section="lembur", type="enum", default="accrue_then_settle",
  options=({"value": "accrue_then_settle", "label": "Komisi otomatis: dicadangkan, dilunasi lewat gaji"},
           {"value": "pay_on_invoice", "label": "Dibayar saat faktur terbit"},
           {"value": "off", "label": "Tidak ada komisi di gaji"},
           {"value": "sheet", "label": "Dari Lembar Insentif yang disahkan"},
           {"value": "auto_and_sheet", "label": "Komisi otomatis + Lembar Insentif (keduanya dibayar)"}),
  scopes=G,
  label="Cara insentif sales masuk penggajian",
  help="Menentukan apakah komisi dihitung otomatis, tidak dibayar lewat gaji, mengikuti Lembar Insentif yang "
       "disahkan, atau keduanya dibayar sekaligus.",
  impact="Pada pilihan Lembar Insentif, komisi otomatis berhenti masuk slip PT ini dan lembar yang disahkan menjadi "
         "beban serta baris slip. Pada pilihan keduanya, komisi otomatis tetap masuk slip dan lembar yang disahkan "
         "ditambahkan sebagai baris insentif.",
  example="Lembar Rp 8.500.000 disahkan → beban Rp 8.500.000; gaji bulan bayarnya memuat tiga baris insentif",
  consumers=("services/hr_payroll_service.py:commission_mode",),
  risk="high", requires_reason=True, permission=_HR_PAYROLL)

# PY-T2 (PY-09, K-38) — gaji/PT yang berubah di tengah bulan. Bawaan `mati` = perilaku sebelum unit ini (nilai akhir
# bulan, sebulan penuh). PY-T3 — pilihan `hari_kerja` (kalender kerja PT) dan sub-judul prorata.
E("hr.prorata_perubahan_gaji", group="sdm", section="prorata-potongan", type="enum", default="mati",
  options=({"value": "mati", "label": "Tidak diprorata: pakai nilai akhir bulan"},
           {"value": "hari_kalender", "label": "Prorata menurut hari kalender"},
           {"value": "hari_kerja", "label": "Prorata menurut hari kerja"}),
  scopes=G,
  label="Gaji berubah di tengah bulan",
  help="Menentukan cara menghitung gaji bulan saat gaji atau PT karyawan berubah di tengah bulan.",
  impact="Prorata membagi gaji bulan itu menurut jumlah hari tiap nilai berlaku; karyawan yang pindah PT dibayar "
         "kedua PT sesuai harinya.",
  example="Naik dari Rp 6.000.000 ke Rp 7.500.000 per 16 November → Rp 3.000.000 + Rp 3.750.000",
  consumers=("services/hr_compensation_service.py:segments", "services/hr_compensation_service.py:prorata_mode",
             "services/hr_pay_rules.py:rules"),
  risk="high", requires_reason=True, permission=_HR_PAYROLL)

# PY-T5 — kapan slip terlihat karyawan di Profil Saya (rancangan `09` §3.6 dijadikan pengaturan, `00` §4.1). Bawaan
# `dibayar`; `disahkan` = perilaku sebelum unit ini. Draf/diajukan/dibatalkan/dianulir selalu tertutup bagi pemiliknya.
E("hr.slip_swalayan_sejak", group="sdm", section="lembur", type="enum", default="dibayar",
  options=({"value": "dibayar", "label": "Setelah gaji dibayar"},
           {"value": "disahkan", "label": "Sejak penggajian disahkan"}),
  scopes=G,
  label="Slip terlihat karyawan sejak",
  help="Menentukan kapan karyawan bisa melihat slip gajinya sendiri di Profil Saya.",
  impact="Pada pilihan 'disahkan', karyawan melihat slip sebelum uangnya ditransfer.",
  example="Gaji November disahkan 28 Nov, dibayar 1 Des → 'dibayar': slip muncul 1 Des",
  consumers=("services/hr_payslip_self.py:visible_since",),
  risk="medium", permission=_HR_PAYROLL)

# ═══════════════════════════════════════════════════════════════════════════
# P01 (IMP-12 / IMP-20) — kelayakan jual per tahap & cakupan lokasi kerja gudang
# ═══════════════════════════════════════════════════════════════════════════
E("catalog.sales_hidden_stages", group="stok", section="memilih-stok", type="list", default=["grey", "yarn"],
  scopes=("global",),
  options=({"value": "yarn", "label": "Benang"}, {"value": "grey", "label": "Grey / Greige"},
           {"value": "pfd", "label": "PFD"}, {"value": "pfp", "label": "PFP"},
           {"value": "finished", "label": "Barang jadi"}, {"value": "remnant", "label": "Sisa potong"},
           {"value": "byproduct", "label": "Produk samping"}),
  label="Jenis bahan yang disembunyikan dari Sales",
  help="Jenis bahan (benang, kain mentah, dll.) yang tidak muncul saat Sales memilih produk. Kain mentah (greige) "
       "selalu disembunyikan dari Sales.",
  impact="Sales tidak melihat dan tidak bisa memesan barang dengan tahap di daftar ini — juga lewat API langsung.",
  example="Benang dan Grey / Greige (bawaan) → Sales melihat PFD/PFP, barang jadi, sisa potong, produk samping; "
          "greige tidak pernah",
  consumers=("services/product_exclusivity.py:refresh_hidden_stages",),
  risk="medium",
  items="options")

E("wms.location_scope_enforced", group="stok", section="kerja-gudang", type="bool", default=False, scopes=("global",),
  label="Petugas gudang wajib punya gudang tugas",
  help="Petugas yang sudah punya gudang tugas selalu hanya melihat dan mengerjakan gudang itu. Pengaturan ini untuk yang belum punya: "
       "bila aktif, ia tidak melihat pekerjaan gudang mana pun sampai ditugaskan; bila mati, ia masih melihat semuanya.",
  impact="Mengaktifkan sebelum semua akun gudang punya gudang tugas membuat yang belum punya kehilangan antrean kerjanya. Tugaskan dulu, lalu aktifkan.",
  example="Petugas baru yang belum ditugaskan ke Soreang atau Rancamalang belum melihat antrean apa pun",
  consumers=("services/location_scope.py:enforced",),
  risk="high")


E("stock.atp_horizon_days", group="stok", section="memilih-stok", type="int", default=14, min=1, max=365, step=1,
  unit="hari", scopes=("global",),
  label="Janji stok: hitung barang datang dalam",
  help="Barang yang masih dalam perjalanan (PO terbuka, kiriman antar-PT) ikut dihitung sebagai stok yang boleh "
       "dijanjikan ke pelanggan bila perkiraan tibanya dalam sekian hari.",
  impact="Memperpanjang horizon menaikkan ATP (lebih banyak barang yang belum datang boleh dijanjikan); memperpendek "
         "membuat janji lebih hati-hati. Stok Tersedia tidak berubah.",
  example="14 (bawaan) → PO dengan ETA 20 hari lagi belum dihitung ke ATP",
  consumers=("services/atp_policy.py:horizon_days", "services/stock_figures.py:atp_pair",
             "services/stock_bucket_service.py:atp_detail"),
  risk="medium")


E("registration.finance_approval", group="stok", section="kerja-gudang", type="bool", default=True, scopes=("global", "entity"),
  label="Pendaftaran stok awal: setuju dua langkah",
  help="Bila aktif, pendaftaran stok awal disetujui dua langkah oleh orang berbeda: gudang menyetujui hitungan, "
       "lalu Finance menyetujui nilai dan pencatatan pembukuannya.",
  impact="Mematikan berarti satu persetujuan gudang langsung menghapus roll lama & memposting jurnal (perilaku lama). "
         "Saat aktif, hitungan yang sudah disetujui gudang terkunci; perubahan baris harus lewat 'Kembalikan'.",
  example="Aktif → Admin Gudang menyetujui hitungan REG-00003 → Finance meninjau nilai Rp −12 jt → menyetujui → jurnal terposting",
  consumers=("services/initial_registration_service.py:finance_step_required",
             "routers/initial_registration.py:approve_reg_session"),
  risk="high")


E("putaway.auto_draft", group="stok", section="kerja-gudang", type="bool", default=True, scopes=("global", "entity"),
  label="Siapkan perintah simpan barang otomatis",
  help="Begitu barang lulus QC (atau diterima tanpa QC), sistem menyiapkan konsep perintah penempatan ke gedung "
       "tujuan; admin gudang tinggal memeriksa dan menerbitkan.",
  impact="Mematikan berarti Putaway Order dibuat manual dari saran seperti sebelumnya. Draf tidak mengunci stok — "
         "barang transit tetap bisa dialokasikan/dijual sampai drafnya diterbitkan.",
  example="Aktif → QC lulus 12 roll di Gudang Transit → muncul draf PA ke Gudang Woven (8) dan Gudang Knitting (4)",
  consumers=("services/putaway_draft_service.py:auto_draft_enabled", "services/inbound_qc_common.py:auto_draft_after_release"),
  risk="low")


E("cutting.wait_warn_minutes", group="stok", section="potong", type="int", default=120, min=1, max=10080, step=10,
  unit="menit", scopes=("global", "entity"),
  label="Meja potong: tanda kuning setelah",
  help="Hasil potong yang belum diterima Admin Cutting lebih lama dari sekian menit diberi tanda kuning.",
  impact="Hanya mengubah warna penanda dan urutan perhatian di Meja Cutting; tidak mengubah stok atau tugas.",
  example="120 → potongan yang sudah 2 jam belum diterima tampil kuning",
  consumers=("services/cutting_service.py:wait_thresholds",), related=("cutting.wait_late_minutes",), risk="low")

E("cutting.wait_late_minutes", group="stok", section="potong", type="int", default=240, min=1, max=10080, step=10,
  unit="menit", scopes=("global", "entity"),
  label="Meja potong: tanda merah setelah",
  help="Lewat sekian menit, hasil potong yang belum diterima dianggap terlambat (merah) dan dihitung di spanduk "
       "peringatan.",
  impact="Mengubah jumlah 'terlambat' di spanduk Meja Cutting; tidak mengubah stok atau tugas.",
  example="240 → potongan yang sudah 4 jam belum diterima tampil merah",
  consumers=("services/cutting_service.py:wait_thresholds",), related=("cutting.wait_warn_minutes",), risk="low")


# FIX-3b (B2b CUT-4 / K-B2b-05, CUT-2 / K-B2b-06 / K-B3b-07) — sisa potong & susut potong, satu aturan untuk potong SO
# dan potong sample. KF-T5 — ketiganya bisa dibedakan per barang dari kartu barang (Master Produk › ubah barang).
E("cutting.remnant_threshold", group="stok", section="potong", type="decimal", default=2.0, min=0, max=1000, step=0.5,
  unit="satuan dasar", scopes=("global", "entity", "product"),
  label="Roll disebut sisa bila kurang dari",
  help="Sesudah dipotong, roll yang sisanya lebih pendek dari angka ini ditandai sebagai sisa potong. Isi 0 bila "
       "tidak ingin menandai. Bisa dibedakan per barang dari kartu barang.",
  impact="Roll sisa tampil berlabel sisa di stok & pemilih roll; grade mengikuti setelan grade sisa potong.",
  example="2 → roll 30 yard dipotong 28,5 → sisa 1,5 yard = sisa (remnant)",
  consumers=("services/roll_service.py:apply_remnant_rule",), related=("cutting.remnant_grade",), risk="low")

E("cutting.remnant_grade", group="stok", section="potong", type="enum", default="keep",
  options=({"value": "keep", "label": "Grade tetap sampai diinspeksi"},
           {"value": "BS", "label": "Jadi BS"},
           {"value": "C", "label": "Jadi C"}),
  scopes=("global", "entity", "product"),
  label="Grade roll sisa potong",
  help="Grade yang diberikan pada roll sisa. Bawaan: grade tidak diubah sampai roll diinspeksi. Bisa dibedakan per "
       "barang dari kartu barang.",
  impact="Mengubah grade roll sisa saat potong dikonfirmasi; grade asalnya tetap tercatat.",
  example="BS → sisa 1,5 yard grade A menjadi BS",
  consumers=("services/roll_service.py:apply_remnant_rule",), related=("cutting.remnant_threshold",), risk="medium")

E("cutting.waste_limit_pct", group="stok", section="potong", type="pct", default=3.0, min=0, max=100, step=0.5,
  scopes=("global", "entity", "product"),
  label="Susut potong tanpa alasan maksimal",
  help="Susut saat memotong yang melebihi persen ini dari panjang potong wajib diberi alasan. Isi 0 = setiap susut "
       "wajib diberi alasan. Bisa dibedakan per barang dari kartu barang.",
  impact="Susut di atas batas tanpa alasan ditolak; jurnal susut tetap dibuat untuk semua susut > 0.",
  example="3% → potong 20 yard dengan susut 0,8 yard (4%) wajib beralasan",
  consumers=("services/roll_service.py:confirm_cut",), risk="low",
  unit="%")


E("returns.evidence_required_submit", group="retur-koreksi", section="retur", type="bool", default=False, scopes=("global", "entity"),
  label="Retur: bukti foto wajib saat diajukan",
  help="Bila aktif, retur tidak bisa diajukan untuk persetujuan tanpa minimal satu foto atau dokumen bukti. Bila "
       "mati, bukti boleh menyusul.",
  impact="Menahan langkah 'diajukan untuk persetujuan' sampai ada minimal satu foto/dokumen di panel Lampiran bukti.",
  example="Aktif → Sales wajib mengunggah foto kain cacat sebelum retur diajukan untuk persetujuan",
  consumers=("services/return_evidence_service.py:policy",), risk="low")

E("returns.evidence_required_approve", group="retur-koreksi", section="retur", type="bool", default=False, scopes=("global", "entity"),
  label="Retur: bukti foto wajib saat disetujui",
  help="Bila aktif, retur tidak bisa disetujui tanpa minimal satu foto atau dokumen bukti.",
  impact="Menahan langkah 'disetujui' sampai ada minimal satu foto/dokumen di panel Lampiran bukti.",
  example="Aktif → Sales wajib mengunggah foto kain cacat sebelum retur disetujui",
  consumers=("services/return_evidence_service.py:policy",), risk="low")

E("returns.evidence_required_inspect", group="retur-koreksi", section="retur", type="bool", default=False, scopes=("global", "entity"),
  label="Retur: bukti foto wajib saat inspeksi",
  help="Bila aktif, inspeksi retur tidak bisa ditutup tanpa minimal satu foto atau dokumen bukti.",
  impact="SPK Inspeksi retur tidak bisa ditutup sampai ada minimal satu foto di hasil periksa atau di panel Lampiran bukti.",
  example="Aktif → petugas gudang wajib mengunggah foto kain sebelum menutup inspeksi",
  consumers=("services/return_evidence_service.py:policy",), risk="low")

E("returns.evidence_required_settle", group="retur-koreksi", section="retur", type="bool", default=False, scopes=("global", "entity"),
  label="Retur: bukti foto wajib saat diselesaikan",
  help="Bila aktif, retur tidak bisa diselesaikan (uang dikembalikan, dijadikan saldo, atau potongan harga) tanpa "
       "bukti.",
  impact="Menahan langkah 'diselesaikan (pengembalian dana/saldo pelanggan/nego)' sampai ada minimal satu foto/dokumen "
         "di panel Lampiran bukti.",
  example="Aktif → Sales wajib mengunggah foto kain cacat sebelum retur diselesaikan (pengembalian dana/store "
          "credit/nego)",
  consumers=("services/return_evidence_service.py:policy",), risk="low")

E("returns.block_resend_to_origin_customer", group="retur-koreksi", section="retur", type="bool", default=True, scopes=("global", "entity"),
  label="Roll retur tak dikirim lagi ke pengembali",
  help="Roll yang pernah diretur seorang pelanggan, termasuk potongannya, tidak dialokasikan lagi ke pelanggan yang "
       "sama; tetap bisa dijual ke pelanggan lain.",
  impact="Alokasi otomatis melewati roll tersebut untuk pelanggan asal; pilihan roll manual untuk pelanggan itu "
         "ditolak.",
  example="Roll RL-10124 diretur Toko A → tidak bisa dipesan lagi untuk Toko A, tetap bisa untuk Toko B",
  consumers=("services/return_identity_service.py:block_policy_on", "services/roll_service.py:_untuk_pesanan",
             "services/sales_order_helpers.py:reserve_roll_mode_item"),
  permission=("sales_return", "policy"), risk="medium")


E("returns.logistics_vat_enabled", group="retur-koreksi", section="retur", type="bool", default=False, scopes=("global", "entity"),
  label="Catat PPN masukan atas ongkir retur",
  help="Bila aktif, form ongkos kirim retur menampilkan isian PPN dan PPN-nya dicatat terpisah sebagai PPN masukan. "
       "Bila mati, ongkos kirim dicatat utuh sebagai biaya.",
  impact="Jurnal ongkir ditanggung perusahaan: Dr Beban ongkir + Dr PPN masukan / Cr kas-bank-hutang.",
  example="Aktif → ongkir Rp 110.000 dicatat Rp 100.000 beban + Rp 10.000 PPN masukan",
  consumers=("services/return_logistics_service.py:vat_enabled",), permission=("sales_return", "policy"), risk="low")

E("returns.cutloss_treatment_roles", group="retur-koreksi", section="retur", type="list", default=["md", "md_quality"], scopes=("global", "entity"),
  label="Siapa memutus potongan cacat: BS/dibuang",
  help="Peran yang boleh memutuskan potongan kain cacat hasil retur masuk barang sisa (BS) atau dibuang. Admin dan "
       "manajer selalu boleh.",
  impact="Peran lain tetap bisa mencatat jumlah cacat, tetapi pilihan BS/Dibuang dan tombol 'Proses potongan' "
         "ditolak.",
  example="MD dan MD Quality → keduanya yang memutus BS atau dibuang",
  consumers=("services/return_cutloss_split_service.py:assert_can_choose",), permission=("sales_return", "policy"), risk="low",
  # PR-T2 (K-47) — kini izin `sales_return.treat_cutloss`; nilai kunci ini dibaca sekali oleh migrasi pemasangan unit itu.
  status="not_used", not_used_reason="Diatur di Peran & Hak Akses › Pesanan Penjualan (Pilih potongan cacat: masuk BS atau dibuang)",
  items="roles")


# ═══════════════════════════════════════════════════════════════════════════
# KF-T2 — BATAS RETUR UMUM (dulu panel "Asumsi retur" yang menulis `PUT /api/settings` langsung ke dokumen global,
# tanpa riwayat). Kunci tersimpan di jalur yang sama (`system_settings{scope:"global"}.returns.*`), jadi nilai lama
# terbaca sebagai lapisan "pengaturan lama" tanpa migrasi. Dibaca semua pengguna (`sensitif_baca=False`): layar Kebijakan
# Retur menampilkan batas umum bagi yang tidak membuka Pusat Pengaturan. Diubah pemegang `sales_return.policy`.
# ═══════════════════════════════════════════════════════════════════════════
_RETUR_PERM = ("sales_return", "policy")

E("returns.customer_window_days", group="retur-koreksi", section="retur", type="duration", default=21, min=1, max=365, step=1, unit="hari",
  scopes=G, sensitif_baca=False, permission=_RETUR_PERM, risk="medium",
  label="Batas retur pelanggan sejak diterima",   # KF-T2 — ≤ 45 huruf (standar §2.1); satuan "hari" tampil di kartu
  help="Pelanggan boleh mengajukan retur sampai sekian hari sesudah barang diterima toko. Belum ditandai diterima: sesudah "
       "berangkat. Angka ini juga tercetak di surat jalan, dan surat yang sudah terbit tetap memakai angkanya sendiri. Kebijakan retur per kategori "
       "atau pelanggan boleh menimpa angka ini.",
  impact="Retur yang diajukan lewat batas ini ditandai terlambat; kebijakan retur baru memakai angka ini sebagai "
         "jendela awal.",
  example="21 hari → diterima toko 1 Maret, retur masih boleh diajukan sampai 22 Maret",
  consumers=("services/return_policy_service.py:return_assumptions",))

E("returns.supplier_window_days", group="retur-koreksi", section="retur", type="duration", default=21, min=1, max=365, step=1, unit="hari",
  scopes=G, sensitif_baca=False, permission=_RETUR_PERM, risk="medium",
  label="Batas retur ke pemasok sejak barang diterima",
  help="Klaim ke pemasok harus dikirim sebelum sekian hari sejak roll diterima gudang.",
  impact="Menentukan tenggat klaim retur ke pemasok yang tampil di retur dan disposisi barang.",
  example="21 hari → roll diterima 1 Maret, klaim ke pemasok paling lambat 22 Maret",
  consumers=("services/return_policy_service.py:return_assumptions",))

E("returns.supplier_reminder_days", group="retur-koreksi", section="retur", type="duration", default=3, min=0, max=60, step=1, unit="hari",
  scopes=G, sensitif_baca=False, permission=_RETUR_PERM, risk="medium",
  label="Ingatkan sebelum batas retur pemasok habis",
  help="Pengingat dikirim sekian hari sebelum batas. 0 = tanpa pengingat.",
  impact="Mengubah kapan PT pemasok menerima pengingat klaim retur yang hampir lewat batas.",
  example="3 hari → batas 22 Maret, pengingat dikirim mulai 19 Maret",
  consumers=("services/return_policy_service.py:return_assumptions",))

E("returns.bill_first", group="retur-koreksi", section="retur", type="bool", default=True,
  scopes=G, sensitif_baca=False, permission=_RETUR_PERM, risk="medium",
  label="Potong tagihan pesanan asal lebih dulu",
  help="Nilai retur dipakai mengurangi tagihan pesanan asal; sisanya baru dikembalikan atau menjadi saldo.",
  impact="Bila dimatikan, nilai retur langsung dikembalikan atau menjadi saldo walau tagihan pesanan asal masih terbuka.",
  example="Ya → retur Rp 500.000 atas pesanan bersisa tagihan Rp 300.000: Rp 300.000 memotong tagihan, "
          "Rp 200.000 dikembalikan",
  consumers=("services/return_policy_service.py:return_assumptions",))

E("returns.grade_price_factors", group="retur-koreksi", section="retur", type="table", row_shape="map",
  default={"A": 100, "A1": 95, "A2": 90, "B": 70, "B1": 60, "C": 40, "BS": 10},
  scopes=G, sensitif_baca=False, permission=_RETUR_PERM, risk="medium",
  label="Harga per grade (% dari harga produk)",
  help="Dasar menghitung kerugian saat barang retur turun grade: selisih persen grade lama dan baru dikali harga daftar.",
  impact="Mengubah nilai kerugian turun grade yang dijurnal saat barang retur dilepas dari karantina dengan grade baru.",
  example="A 100 %, B 70 % → roll harga daftar Rp 50.000 turun dari A ke B: rugi Rp 15.000 per satuan "
          "(paling banyak nilai buku roll)",
  consumers=("services/return_grade_impairment.py:grade_factors",))

# GRG (keputusan pemilik 16 Des 2026; spec `docs/superpowers/specs/2026-12-16-greige-keluar-per-yard-design.md` §6.1) —
# batas selisih kirim bahan ke mitra makloon terhadap jumlah SPK. Menyimpang dari standar §2.1 (bawaan = perilaku hari
# ini, yaitu tanpa batas) karena pemilik memutus 3 %. Tidak bertanggal: dibaca saat aksi (saran, daftar kirim, kirim).
E("makloon.toleransi_kirim_pct", group="pembelian", section="makloon-kirim", type="pct", default=3, min=0, max=50,
  step=0.5, unit="%", scopes=G, permission=_MAKLOON_PERM, bertanggal=False, risk="high", requires_reason=True,
  label="Batas selisih kirim bahan tanpa persetujuan",
  help="Selisih jumlah bahan yang dikirim ke mitra makloon dibanding jumlah di SPK. Di dalam batas kiriman langsung "
       "tercatat; di luar batas kiriman ditahan sampai disetujui pemegang izin. 0 = setiap selisih, sekecil apa pun, "
       "perlu persetujuan.",
  impact="Kiriman bahan dari gudang di luar batas ini ditolak sampai pemegang izin \"Setujui kirim bahan di luar "
         "toleransi\" menyetujuinya dengan alasan. Kain yang diteruskan dari mitra ke mitra berikutnya tidak dinilai.",
  example="3 % · SPK 5.000 yard → 4.850–5.150 yard langsung tercatat; 4.800 yard perlu persetujuan",
  consumers=("services/makloon_kirim_toleransi.py:toleransi_pct",))
# GRG-BSK-FIX (review akhir GRG × BSK, I1) — roll BS hasil langkah makloon ikut ke langkah berikutnya atau tidak.
# Menyimpang dari standar §2.1 (bawaan = perilaku hari ini, yaitu ikut): keputusan pengendali 17 Des 2026 mengikuti
# keputusan pemilik 11–14 (16 Des) — BS dari makloon bernilai 0 dan dijual lewat Pesanan BS. Pemilik bisa membaliknya per
# PT. Tidak bertanggal: dibaca saat aksi (saran roll daftar kirim, target langkah berikutnya saat hasil diterima).
E("makloon.bs_lanjut_langkah", group="pembelian", section="makloon-kirim", type="bool", default=False,
  scopes=G, permission=_MAKLOON_PERM, bertanggal=False, risk="medium",
  label="Roll BS ikut ke langkah makloon berikutnya",   # penjaga teks T1: label ≤ 45 huruf; kalimat lengkap di help
  help="Roll BS (barang sortir) ikut dikirim ke langkah makloon berikutnya. "
       "Mati = roll grade BS hasil langkah makloon tidak diteruskan ke mitra berikutnya: roll BS tidak disarankan di "
       "daftar kirim roll utuh dan panjangnya tidak dihitung ke jumlah bahan langkah berikutnya — roll BS dijual lewat "
       "Pesanan BS. Roll BS tetap bisa ditambahkan manual ke daftar kirim.",
  impact="Mengubah saran roll daftar kirim dan jumlah bahan (target toleransi kirim) langkah makloon berikutnya yang "
         "dihitung saat hasil langkah sebelumnya diterima. Langkah yang sudah dikirim tidak berubah.",
  example="Mati · hasil tenun 950 yard (900 A + 50 BS) → bahan langkah celup 900 yard; hidup → 950 yard",
  consumers=("services/makloon_roll_saran.py:bs_lanjut_langkah",))

# ═══════════════════════════════════════════════════════════════════════════
# RQC — retur QC dua tahap (spec `docs/superpowers/specs/2026-12-16-retur-qc-dua-tahap-design.md` §8; keputusan
# pemilik 16 Des 2026 RQ-1…RQ-6). Sub-judul sendiri "Retur: pemeriksaan & kiriman" (sub-judul `retur` sudah 12 kunci).
# `returns.alur_dua_tahap` dipotret ke dokumen saat retur dibuat (`sales_returns.flow`). G6-C: bawaan NYALA (keputusan 8
# gelombang besar, "alur ringkas menjadi satu-satunya"); kuncinya tetap ada sebagai katup per PT, bukan pilihan sehari-hari.
# Retur yang sudah ada tidak berpindah alur. Foto minimal bawaan 1 = keputusan pemilik RQ-1.
# ═══════════════════════════════════════════════════════════════════════════
E("returns.alur_dua_tahap", group="retur-koreksi", section="retur-qc", type="bool", default=True,
  scopes=("global", "entity"), permission=("sales_return", "policy"), bertanggal=False, risk="high",
  requires_reason=True,
  label="Retur baru memakai pemeriksaan dua tahap",
  help="Nyala (bawaan): retur diajukan sales satu kali isi, diputus pemegang izin, uangnya diproses Finance sebelum QC "
       "Rancamalang. Mati: uang baru diproses sesudah QC. Form pengajuannya sama.",
  impact="Berlaku untuk retur yang dibuat sesudah diubah; retur yang sudah ada tetap selesai di alurnya sendiri.",
  example="Dimatikan untuk satu PT → retur baru PT itu menunggu QC selesai dulu sebelum uangnya diproses; retur lama "
          "tidak berpindah",
  consumers=("services/return_qc2_flow.py:flow_for_new",))

E("returns.pemeriksaan_foto_min_per_roll", group="retur-koreksi", section="retur-qc", type="int", default=1,
  min=0, max=10, step=1, unit="foto", scopes=("global", "entity"), permission=("sales_return", "policy"),
  bertanggal=False, risk="medium",
  label="Foto minimal saat mengajukan retur",
  help="Jumlah foto yang wajib dilampirkan sales sebelum retur diajukan. Foto diminta satu kali untuk seluruh barang di "
       "retur itu. 0 = foto tidak wajib (tidak disarankan; keputusan pemilik 16 Des: foto wajib).",
  impact="Retur yang fotonya kurang dari angka ini tidak bisa diajukan untuk persetujuan.",
  example="1 → retur tiga roll cukup satu foto; 2 → minimal dua foto",
  consumers=("services/return_qc2_precheck.py:foto_minimal",))

# G6-C — di alur dua tahap uang pelanggan bisa keluar sebelum barangnya kembali; bawaan 7 hari = keputusan 24 Des 2026.
E("returns.barang_kembali_terlambat_hari", group="retur-koreksi", section="retur-qc", type="int", default=7,
  min=1, max=90, step=1, unit="hari", scopes=("global", "entity"), permission=("sales_return", "policy"),
  bertanggal=False, risk="low",
  label="Barang retur terlambat kembali sesudah",
  help="Dihitung sejak tanggal rencana barang kembali, atau sejak retur disetujui bila itu lebih akhir.",
  impact="Barang yang belum tiba di gudang sesudah hari ini ditandai terlambat di meja kerja Admin Sales dan sales pemilik "
         "pelanggannya. Tidak mengubah uang retur.",
  example="7 → rencana dijemput tanggal 1, mulai tanggal 9 barisnya bertanda terlambat",
  consumers=("services/return_qc2_desk.py:not_back_rows",))

# G4-B — perkiraan tiba barang retur di kolom Posisi dan linimasanya; tidak menahan langkah apa pun dan tidak mengubah uang.
E("returns.perkiraan_hari_ekspedisi", group="retur-koreksi", section="retur-qc", type="int", default=3,
  min=0, max=60, step=1, unit="hari", scopes=("global", "entity"), permission=("sales_return", "policy"),
  bertanggal=False, risk="low",
  label="Lama kirim barang retur dengan ekspedisi",
  help="Dipakai bila lama kirim ekspedisinya belum diisi di daftar Ekspedisi. Berlaku untuk retur dari pelanggan dan retur ke pemasok. Isi 0 bila barang biasanya tiba di hari yang sama.",
  impact="Dasar tanggal \"kira-kira tiba\" di daftar dan rincian retur. Lewat dari tanggal itu, posisinya ditandai terlambat.",
  example="3 → dikirim tanggal 10, kira-kira tiba tanggal 13",
  consumers=("services/posisi_retur.py:bahan",))
E("returns.perkiraan_hari_antar_gudang", group="retur-koreksi", section="retur-qc", type="int", default=1,
  min=0, max=30, step=1, unit="hari", scopes=("global", "entity"), permission=("sales_return", "policy"),
  bertanggal=False, risk="low",
  label="Lama kirim barang retur dengan armada sendiri",
  help="Untuk barang retur yang dibawa sopir atau sales sendiri, termasuk pindah antar gudang. Isi 0 bila barang biasanya tiba di hari yang sama.",
  impact="Dasar tanggal \"kira-kira tiba\" di daftar dan rincian retur. Lewat dari tanggal itu, posisinya ditandai terlambat.",
  example="1 → berangkat tanggal 10, kira-kira tiba tanggal 11",
  consumers=("services/posisi_retur.py:bahan",))

# RQC-T6 — ongkir kiriman retur tanggungan pelanggan (alasan pelanggan, RQ-3c) dipotong dari pengembalian (RQ-3d); bawaan
# nyala = keputusan pemilik 16 Des (P16).
E("returns.ongkir_pelanggan_potong_retur", group="retur-koreksi", section="retur-qc", type="bool", default=True,
  scopes=("global", "entity"), permission=("sales_return", "policy"), bertanggal=False, risk="medium",
  label="Ongkir pelanggan dipotong dari nilai retur",
  help="Mati = ongkir tanggungan pelanggan langsung masuk antrean ditagih terpisah.",
  impact="Nyala: bagian ongkir kiriman retur yang ditanggung pelanggan dipotong saat Finance memproses uangnya "
         "(pengembalian tunai dulu, lalu saldo, lalu potong piutang); yang tidak tertutup masuk antrean perlu ditagih.",
  example="Nyala → retur Rp 1.110.000 dengan ongkir pelanggan Rp 200.000: saldo pelanggan Rp 910.000",
  consumers=("services/return_qc2_ongkir.py:potong_aktif",))
