"""FASE G-1 — Katalog konfigurasi **AMANDEMEN DOKUMEN**.

Pemilik menegaskan: *“jangan hardcode aturan”*. Karena itu seluruh ambang yang
menentukan kapan sebuah koreksi boleh langsung jalan dan kapan wajib disetujui
didaftarkan di registry — bisa diubah admin dari Pusat Pengaturan tanpa deploy,
lengkap dengan penjelasan awam, contoh angka, dan riwayat perubahan.

Semua kunci di sini dikonsumsi oleh `services/amendment_service.py`.
"""
from config_registry import E

G = ("global", "entity")

# KP-T4 — alasan baku kunci persetujuan yang pindah ke Aturan Persetujuan.
_KPT4_TIDAK_DIPAKAI = ("Dipindah ke Aturan Persetujuan (Pengaturan › Persetujuan › Aturan Persetujuan). Nilai terakhirnya hanya membentuk aturan bawaan selama aturan belum disimpan.")

E("amendment.approval_threshold_amount", group="retur-koreksi", section="koreksi", type="money",
  default=5000000, min=0, max=100000000000, step=1000000, unit="Rp", scopes=G,
  label="Koreksi wajib disetujui mulai (rupiah)",
  help="Bila sebuah koreksi mengubah nilai dokumen sebesar angka ini atau lebih, koreksi tidak langsung jalan; "
       "harus disetujui dulu. Isi 0 = batas rupiah tidak dipakai.",
  impact="Menentukan koreksi mana yang boleh langsung diterapkan pengaju dan mana yang masuk antrean persetujuan.",
  example="Ambang Rp 5.000.000 · koreksi menurunkan tagihan Rp 7.500.000 → WAJIB disetujui",
  consumers=("services/amendment_service.py:policy_snapshot",), risk="high",
  related=("amendment.approval_threshold_pct", "amendment.approver_role"))

E("amendment.approval_threshold_pct", group="retur-koreksi", section="koreksi", type="pct",
  default=5.0, min=0, max=100, step=0.5, unit="%", scopes=G,
  label="Koreksi wajib disetujui mulai (persen)",
  help="Selain batas rupiah, koreksi juga wajib disetujui bila mengubah nilai dokumen lebih dari persen ini. Cukup "
       "salah satu yang terlampaui. Isi 0 = batas persen tidak dipakai.",
  impact="Menjaring koreksi kecil-nilai pada dokumen kecil yang secara persentase besar.",
  example="Ambang 5% · dokumen Rp 20.000.000 turun Rp 2.000.000 (10%) → WAJIB disetujui",
  consumers=("services/amendment_service.py:policy_snapshot",), risk="high",
  related=("amendment.approval_threshold_amount",))

E("amendment.perubahan_nilai_wajib_setuju", group="retur-koreksi", section="koreksi", type="bool", default=True, scopes=G,
  bertanggal=False, permission=("settings", "manage"),
  label="Perubahan nilai pesanan wajib disetujui",
  help="Barang, warna, jumlah, harga, atau diskon pesanan yang diubah sebelum barangnya disiapkan selalu menunggu "
       "persetujuan. Alamat, tanggal, dan cara kirim tetap langsung berlaku.",
  impact="Bila dimatikan, perubahan kecil langsung berlaku dan hanya yang mencapai batas rupiah atau persen di atas yang "
         "menunggu persetujuan.",
  example="Menyala: toko menambah 1 meter, permintaannya tetap menunggu Manajer",
  consumers=("services/amendment_service.py:policy_snapshot",), risk="high",
  related=("amendment.approval_threshold_amount", "amendment.approval_threshold_pct"))

E("amendment.approver_role", group="retur-koreksi", section="koreksi", type="enum", default="manager",
  options=({"value": "manager", "label": "Manajer"},
           {"value": "admin", "label": "Admin / Direksi"}),
  scopes=G,
  label="Siapa yang menyetujui koreksi",
  help="Peran yang menyetujui koreksi biasa. Koreksi bernilai sangat besar tetap naik ke admin.",
  impact="Menentukan antrean persetujuan koreksi masuk ke peran yang mana.",
  example="Manajer → koreksi Rp 7.500.000 menunggu persetujuan Manajer",
  consumers=("services/approval_policy_service.py:default_rows_for",), risk="high",
  # KP-T4 — isi kunci ini pindah ke tabel kebijakan persetujuan (`approval_policies`).
  status="not_used", not_used_reason=_KPT4_TIDAK_DIPAKAI)

E("amendment.admin_approval_above", group="retur-koreksi", section="koreksi", type="money",
  default=50000000, min=0, max=100000000000, step=5000000, unit="Rp", scopes=G,
  label="Koreksi besar wajib disetujui admin mulai",
  help="Di atas angka ini persetujuan Manajer tidak cukup; harus admin/direksi.",
  impact="Menaikkan tingkat persetujuan untuk koreksi bernilai besar.",
  example="Ambang Rp 50.000.000 · koreksi Rp 80.000.000 → hanya admin yang bisa menyetujui",
  consumers=("services/approval_policy_service.py:default_rows_for",), risk="high",
  related=("amendment.approver_role",),
  # KP-T4 — isi kunci ini pindah ke tabel kebijakan persetujuan (`approval_policies`).
  status="not_used", not_used_reason=_KPT4_TIDAK_DIPAKAI)

E("amendment.dual_control", group="retur-koreksi", section="koreksi", type="bool", default=True, scopes=G,
  label="Koreksi: pengaju tak boleh setujui sendiri",
  help="Orang yang mengajukan koreksi tidak boleh menyetujuinya sendiri, walau perannya berwenang.",
  impact="Mencegah satu orang mengubah angka uang sendirian tanpa mata kedua.",
  example="Aktif · Manajer mengajukan koreksi → harus Manajer/admin LAIN yang menyetujui",
  consumers=("services/amendment_service.py:decide",), risk="high",
  # KF-T6 — nilai yang berlaku dipindahkan sekali jalan ke `kontrol.amandemen.min_orang`.
  status="not_used", not_used_reason="Dipindahkan ke Pengaturan › Persetujuan › Kontrol dua orang.")

E("amendment.require_note_above", group="retur-koreksi", section="koreksi", type="money",
  default=10000000, min=0, max=100000000000, step=1000000, unit="Rp", scopes=G,
  label="Koreksi wajib berpenjelasan mulai",
  help="Koreksi senilai angka ini atau lebih harus disertai penjelasan tertulis; memilih label alasan saja tidak "
       "cukup. Isi 0 = penjelasan tertulis tidak diwajibkan.",
  impact="Menolak pengajuan koreksi besar yang tidak menyertakan penjelasan.",
  example="Ambang Rp 10.000.000 · koreksi Rp 12.000.000 tanpa catatan → DITOLAK",
  consumers=("services/amendment_service.py:policy_snapshot",), risk="medium")

E("amendment.issued_doc_policy", group="retur-koreksi", section="koreksi", type="enum", default="note_only",
  options=({"value": "note_only",
            "label": "Hanya lewat Nota Kredit/Debit (dokumen terbit tidak pernah diubah)"},
           {"value": "allow_re_derive",
            "label": "Boleh menghitung ulang dokumen terbit (TIDAK disarankan)"}),
  scopes=G,
  label="Cara mengoreksi dokumen yang sudah terbit",
  help="Dokumen yang sudah terbit sebaiknya tidak diubah angkanya; koreksinya diterbitkan sebagai Nota Kredit "
       "(nilai turun) atau Nota Debit (nilai naik) yang tertaut ke dokumen asal.",
  impact="Menentukan apakah koreksi menghasilkan nota baru atau menimpa dokumen asal.",
  example="Hanya lewat nota · pesanan sudah dibayar lalu harga dikoreksi turun Rp 500.000 → terbit Nota Kredit",
  consumers=("services/amendment_service.py:policy_snapshot",), risk="high")


# ── PK-24 (FY-14) — kas kecil: bukti pengeluaran wajib saat LPJ diajukan ─────────────────────────────────────────────
# ASUMSI unit (`00` §4.1): pengaturan berbawaan MATI = perilaku hari ini (LPJ bisa diajukan tanpa lampiran).
E("finance.lpj_wajib_lampiran", group="keuangan-dasar", section="tutup-buku", type="bool", default=False, scopes=G,
  label="LPJ kas kecil wajib berlampiran bukti",
  help="Bila menyala, pertanggungjawaban kas kecil tidak bisa diajukan tanpa minimal satu lampiran bukti pengeluaran.",
  impact="Karyawan harus mengunggah foto nota sebelum mengajukan LPJ.",
  example="Menyala untuk PT A → LPJ PT A tanpa lampiran ditolak saat diajukan; PT B tidak terpengaruh",
  consumers=("services/cash_advance_service.py:submit_settlement",),
  risk="medium", permission=("accounting", "manage"))


# ── Kas & Bank 4 (C7) — batas uang muka karyawan terbuka per pemegang dan tenggat LPJ ────────────────────────────────
# Spesifikasi `docs/superpowers/specs/2026-11-28-kas-bank-4-uang-muka-design.md` §5.1–§5.2 (keputusan pemilik C7: satu
# PD terbuka per orang, LPJ dalam 7 hari). Didaftarkan Tugas 1; dibaca Tugas 2: batas saat ajukan & cairkan PD
# (`cash_advance_service.batas_pd_terbuka`), tenggat dipotret saat cair dan dibaca daftar PD, Kas Kecil, Meja Keuangan,
# serta penjadwal pengingat (`cash_advance_service.hari_tenggat_lpj`).
# G2-D (c7-6; audit 09-NL-05; keputusan pemilik M9 b "per orang, gabungan semua PT, dengan satu angka untuk grup") —
# lingkup grup saja: PD terbuka dihitung lintas PT, jadi angkanya pun satu (dulu nilai PT dokumen, sehingga orang yang
# sama bisa ditolak di PT A tetapi lolos di PT B atas PD yang sama-sama terbuka).
E("kas.pd_terbuka_maks", group="bank-kasus", section="uang-muka-karyawan", type="int", default=1, min=0, max=20,
  step=1, unit="pengajuan", scopes=("global",),
  label="Uang muka terbuka per orang (paling banyak)",
  help=("Berapa pengajuan dana (PD) yang boleh dipegang satu orang sekaligus selama LPJ-nya belum selesai, dihitung "
        "gabungan semua PT (satu angka untuk grup). 0 = tanpa batas: PD baru tetap bisa diajukan walau PD sebelumnya "
        "belum di-LPJ-kan."),
  impact="PD baru tertahan selama pemegangnya masih memegang PD terbuka sebanyak angka ini.",
  example="1 · Andi masih memegang PD yang belum di-LPJ-kan → PD baru untuk Andi tidak bisa diajukan",
  consumers=("services/cash_advance_service.py:batas_pd_terbuka",),
  risk="medium", permission=("accounting", "manage"),
  related=("kas.lpj_tenggat_hari", "finance.lpj_wajib_lampiran"))
# ── G5-C (KK-1, keputusan pemilik O7-1/O7-2) — pengeluaran kas kecil berkategori ────────────────────────────────────
# Bukti belanja wajib = pengaturan (audit 14 §3.7). Belum ada keputusan pemilik → bawaan paling longgar (`00` §4.1):
# tidak wajib. "Bila perlu persetujuan" = wajib bila pengeluaran melewati batas orang kedua (pola O5-5 catat mutasi).
E("kas.pengeluaran_lampiran", group="bank-kasus", section="kas-kecil", type="enum", default="tidak",
  options=({"value": "tidak", "label": "Tidak wajib"},
           {"value": "di_atas_batas", "label": "Wajib bila perlu persetujuan"},
           {"value": "selalu", "label": "Selalu wajib"}),
  scopes=G, bertanggal=False, permission=("settings", "manage"),
  label="Bukti wajib untuk pengeluaran kas kecil",
  help=("Kapan foto nota atau bukti belanja wajib dilampirkan sebelum pengeluaran kas kecil dicatat atau diajukan. "
        "Wajib bila perlu persetujuan = hanya untuk pengeluaran di atas batas orang kedua."),
  impact="Pengeluaran tanpa bukti yang diwajibkan ditolak saat dicatat atau diajukan.",
  example="Selalu wajib · belanja ATK Rp 85.000 tanpa foto nota → tidak bisa dicatat",
  consumers=("services/petty_expense_service.py:aturan_lampiran",), risk="medium")
# G5-C R2 (N5) — "kas kecil tidak boleh minus" = nilai aturan bisnis → pengaturan per PT (`02` §3). Ruling lead: bawaan
# `tolak` (pintu pengeluaran kas kecil baru di G5-C — belum ada perilaku hari ini — dan uang fisik tidak bisa minus);
# pemilik cukup mengganti satu pengaturan ini. Pembatasan usulan isi ulang dana tetap ikut kunci yang sama.
# G5-fix I-2 — Bayar reimbursement dari rekening kas kecil (pintu baru G5-C juga) memakai aturan yang sama
# (`petty_expense_service.jaga_saldo_kas_kecil`); pintu kas lain (kas manual, PD/LPJ, opname) belum — pertanyaan pemilik.
E("kas.kas_kecil_saldo_minus", group="bank-kasus", section="kas-kecil", type="enum", default="tolak",
  options=({"value": "tolak", "label": "Tolak pengeluaran"},
           {"value": "peringatkan", "label": "Boleh, dengan peringatan"}),
  scopes=G, bertanggal=False, permission=("settings", "manage"),
  label="Pengeluaran melebihi saldo kas kecil",
  help=("Pengeluaran kas kecil dan bayar reimbursement dari rekening kas kecil yang lebih besar dari saldo buku "
        "rekening kas kecil ditolak, atau tetap dicatat dengan peringatan bila saldo buku belum dipelihara. Bila "
        "ditolak, usulan isi ulang dana tetap juga tidak melebihi dana tetapnya."),
  impact=("Tolak: saldo buku kas kecil tidak pernah minus lewat pengeluaran kas kecil atau bayar reimbursement dari kas "
          "kecil. Boleh: keduanya tetap dicatat dan bertanda peringatan; usulan isi ulang menutup seluruh kekurangan."),
  example="Tolak · saldo Kas Kecil Soreang Rp 50.000, belanja Rp 80.000 → ditolak, isi ulang dulu",
  consumers=("services/petty_expense_service.py:aturan_saldo_minus",
             "services/petty_float_service.py:_posisi"), risk="high")

# ── G5-C (KK-1, keputusan pemilik O7-5) — klaim reimbursement karyawan tanpa uang muka ─────────────────────────────────
# O7-5: "Keduanya, dipilih per klaim" → bawaan `keduanya`; PT bisa membatasi ke satu cara. Bukti wajib: belum ada
# keputusan → bawaan paling longgar (tidak wajib, `00` §4.1).
E("kas.reimbursement_cara_bayar", group="bank-kasus", section="kas-kecil", type="enum", default="keduanya",
  options=({"value": "keduanya", "label": "Dipilih per klaim"},
           {"value": "finance", "label": "Selalu dibayar Finance"},
           {"value": "slip_gaji", "label": "Selalu lewat slip gaji"}),
  scopes=G, bertanggal=False, permission=("settings", "manage"),
  label="Cara bayar reimbursement karyawan",
  help=("Klaim reimbursement karyawan dibayar Finance dari kas atau bank, ditambahkan ke slip gaji, atau dipilih "
        "pengaju per klaim."),
  impact="Pilihan cara bayar di form klaim mengikuti pengaturan ini; klaim lama tidak berubah.",
  example="Dipilih per klaim · bensin Rp 150.000 lewat slip gaji, parkir tamu Rp 50.000 dibayar Finance hari ini",
  consumers=("services/reimbursement_service.py:cara_bayar_boleh",), risk="medium")
E("kas.reimbursement_lampiran", group="bank-kasus", section="kas-kecil", type="enum", default="tidak",
  options=({"value": "tidak", "label": "Tidak wajib"}, {"value": "selalu", "label": "Selalu wajib"}),
  scopes=G, bertanggal=False, permission=("settings", "manage"),
  label="Bukti wajib untuk klaim reimbursement",
  help="Bila selalu wajib, klaim reimbursement karyawan tidak bisa diajukan tanpa foto nota atau bukti pengeluaran.",
  impact="Klaim tanpa bukti yang diwajibkan ditolak saat diajukan.",
  example="Selalu wajib · klaim bensin Rp 150.000 tanpa foto struk → tidak bisa diajukan",
  consumers=("services/reimbursement_service.py:aturan_lampiran",), risk="medium")

E("kas.lpj_tenggat_hari", group="bank-kasus", section="uang-muka-karyawan", type="duration", default=7, min=1,
  max=90, step=1, unit="hari", scopes=G,
  label="Tenggat LPJ uang muka (hari sesudah cair)",
  help=("LPJ pengajuan dana (PD) diajukan paling lambat sekian hari sesudah uangnya dicairkan. Tenggat dicatat saat PD "
        "cair, jadi mengubah angka ini tidak menggeser tenggat PD yang sudah cair."),
  impact="PD yang lewat tenggat muncul di Meja Keuangan dan pemohonnya diingatkan.",
  example="7 hari · PD cair 1 Desember → LPJ jatuh tempo 8 Desember; belum diajukan 9 Desember → lewat 1 hari",
  consumers=("services/cash_advance_service.py:hari_tenggat_lpj",),
  risk="medium", permission=("accounting", "manage"),
  related=("kas.pd_terbuka_maks", "finance.lpj_wajib_lampiran"))
