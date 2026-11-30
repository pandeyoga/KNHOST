"""FASE G-8 — Katalog konfigurasi **REKONSILIASI BANK**.

Pemilik menegaskan: *"jangan hardcode aturan"*. Skor pencocokan mutasi bank adalah
contoh paling gampang jadi angka sihir di dalam kode ("kok ini dianggap cocok?").
Karena itu SELURUH bobot & ambang didaftarkan di registry: bisa diubah admin dari
Pusat Pengaturan, punya penjelasan awam, contoh angka, dan riwayat perubahan.

Semua kunci di sini dikonsumsi oleh `services/bank_recon_service.py`.
"""
from config_registry import E

G = ("global", "entity")

E("bank.match_weight_amount", group="bank-kasus", section="bank", type="int", default=40, min=0, max=100, step=5,
  unit="poin", scopes=G,
  label="Poin bila nominal sama",
  help="Berapa poin diberikan saat nominal mutasi bank sama dengan nominal transaksi di buku. Nominal adalah "
       "petunjuk terkuat, jadi bobotnya paling besar. Isi 0 = kesamaan nominal tidak dihitung.",
  impact="Menaikkan angka ini membuat pasangan yang nominalnya sama lebih mudah dianggap cocok.",
  example="Bobot 40 · transfer Rp 12.500.000 = kwitansi Rp 12.500.000 → +40 poin",
  consumers=("services/bank_recon_service.py:load_cfg",), risk="medium",
  related=("bank.auto_match_min_score",))

E("bank.match_weight_date", group="bank-kasus", section="bank", type="int", default=20, min=0, max=100, step=5,
  unit="poin", scopes=G,
  label="Poin bila tanggal berdekatan",
  help="Poin penuh bila tanggalnya sama, lalu berkurang setiap hari selisih sampai batas 'Selisih hari yang masih "
       "wajar'. Isi 0 = kedekatan tanggal tidak dihitung.",
  impact="Membedakan dua kwitansi bernominal sama: yang tanggalnya paling dekat menang.",
  example="Bobot 20 · jendela 3 hari · selisih 1 hari → +13 poin",
  consumers=("services/bank_recon_service.py:load_cfg",), risk="medium",
  related=("bank.date_window_days",))

E("bank.match_weight_ref", group="bank-kasus", section="bank", type="int", default=25, min=0, max=100, step=5,
  unit="poin", scopes=G,
  label="Poin bila nomor referensi cocok",
  help="Poin bila berita transfer menyebut nomor dokumen kita (mis. SO-0007 / nomor kwitansi). Setengah poin bila "
       "hanya sebagian angkanya sama. Isi 0 = nomor dokumen di berita transfer tidak dihitung.",
  impact="Membuat pelanggan yang menulis nomor pesanan di berita transfer langsung tercocok otomatis.",
  example="Bobot 25 · berita transfer 'BYR SO-0007' & kwitansi untuk SO-0007 → +25 poin",
  consumers=("services/bank_recon_service.py:load_cfg",), risk="medium")

E("bank.match_weight_name", group="bank-kasus", section="bank", type="int", default=15, min=0, max=100, step=5,
  unit="poin", scopes=G,
  label="Poin bila nama pengirim mirip",
  help="Poin bila nama pada berita transfer mirip nama pelanggan/keterangan transaksi buku. Kemiripan dihitung, "
       "jadi 'PT MAJU JAYA' tetap dikenali walau ditulis 'PT MAJU JAYA TBK'. Isi 0 = kemiripan nama tidak dihitung.",
  impact="Menolong saat pelanggan tidak menulis nomor dokumen apa pun.",
  example="Bobot 15 · 'TRSF E-BANKING CR PT MAJU JAYA' vs pelanggan 'PT Maju Jaya' → +15 poin",
  consumers=("services/bank_recon_service.py:load_cfg",), risk="medium")

E("bank.auto_match_min_score", group="bank-kasus", section="bank", type="int", default=80, min=0, max=200, step=5,
  unit="poin", scopes=G,
  label="Skor minimal untuk dicocokkan otomatis",
  help="Pasangan dengan skor mencapai angka ini ditautkan otomatis tanpa bertanya. Naikkan bila Anda ingin lebih "
       "hati-hati. Isi 0 = setiap pasangan yang nominalnya cukup langsung ditautkan.",
  impact="Terlalu rendah = salah cocok; terlalu tinggi = semuanya harus dikerjakan manual.",
  example="Ambang 80 · pasangan berskor 85 → langsung tertaut; berskor 70 → jadi usulan",
  consumers=("services/bank_recon_service.py:load_cfg",), risk="high",
  related=("bank.suggest_min_score",))

E("bank.suggest_min_score", group="bank-kasus", section="bank", type="int", default=60, min=0, max=200, step=5,
  unit="poin", scopes=G,
  label="Skor minimal untuk ditawarkan sebagai usulan",
  help="Di bawah ambang otomatis tetapi mencapai angka ini → muncul sebagai usulan berperingkat yang bisa Anda "
       "terima 1 klik. Di bawahnya: murni manual. Isi 0 = semua pasangan di bawah batas otomatis muncul sebagai "
       "usulan.",
  impact="Menentukan seberapa banyak usulan yang muncul di layar.",
  example="Ambang usulan 60 · pasangan berskor 62 → tampil sebagai usulan",
  consumers=("services/bank_recon_service.py:load_cfg",), risk="medium")

E("bank.date_window_days", group="bank-kasus", section="bank", type="duration", default=3, min=0, max=60, step=1,
  unit="hari", scopes=G,
  label="Selisih hari yang masih wajar",
  help="Transfer bisa tercatat di bank sehari-dua setelah dibukukan. Di luar jendela ini pasangan tidak "
       "dipertimbangkan. Isi 0 = hanya tanggal yang sama.",
  impact="Terlalu sempit = transfer akhir pekan tidak ketemu; terlalu lebar = salah pasangan.",
  example="Jendela 3 hari · buku 12 Juli, bank 14 Juli → masih dipertimbangkan",
  consumers=("services/bank_recon_service.py:load_cfg",), risk="medium")

E("bank.amount_tolerance", group="bank-kasus", section="bank", type="money", default=0, min=0, max=1000000, step=1000,
  unit="Rp", scopes=G,
  label="Toleransi selisih nominal",
  help="Selisih rupiah yang masih dianggap 'sama' — biasanya untuk biaya transfer antarbank. Selisih di atas ini "
       "menurunkan skor, bukan langsung ditolak. Isi 0 = nominal harus sama persis untuk poin penuh.",
  impact="Menaikkan angka ini membuat transfer yang dipotong biaya bank tetap tercocok otomatis.",
  example="Toleransi Rp 6.500 · tagihan Rp 5.000.000, masuk Rp 4.993.500 → tetap dianggap sama",
  consumers=("services/bank_recon_service.py:load_cfg",), risk="medium")

E("bank.rule_learn_after", group="bank-kasus", section="bank", type="int", default=3, min=2, max=20, step=1,
  unit="kali", scopes=G,
  label="Belajar aturan setelah berapa kali pola sama",
  help="Bila Anda mencocokkan manual pola berita transfer yang sama sebanyak ini, sistem "
       "menawarkan aturan otomatis. Aturan baru berlaku setelah Anda setujui.",
  impact="Mengurangi pekerjaan berulang tanpa pernah mencocokkan diam-diam.",
  example="Nilai 3 · Anda mencocokkan 'TRSF CR PT MAJU' ketiga kalinya → sistem menawarkan aturan",
  consumers=("services/bank_recon_service.py:load_cfg",), risk="low")

E("bank.rule_bonus_score", group="bank-kasus", section="bank", type="int", default=15, min=0, max=100, step=5,
  unit="poin", scopes=G,
  label="Tambahan poin dari aturan yang disetujui",
  help="Poin tambahan bila pola berita transfer cocok dengan aturan yang sudah Anda setujui. Isi 0 = tanpa poin "
       "tambahan.",
  impact="Membuat transfer berulang dari pihak yang sama tercocok otomatis walau tanpa nomor dokumen.",
  example="Bonus 15 · pasangan berskor 70 + aturan aktif → 85 → tercocok otomatis",
  consumers=("services/bank_recon_service.py:load_cfg",), risk="medium",
  related=("bank.rule_learn_after",))

# KF-T2 (KP-30, standar §1 P9) — tiga akun rekonsiliasi bank kini dibaca dari Pemetaan Akun (`kas_bank.titipan_dana`,
# `kas_bank.beban_bank`, `kas_bank.pendapatan_bunga`) per PT; nilai lama dipindah `scripts/migrate_kft2_akun_bank.py`.
_DI_PEMETAAN = "Akun ini diatur di Pengaturan › Keuangan & Pajak › Pemetaan Akun."

E("bank.holding_account_code", group="bank-kasus", section="bank", type="text", default="2-1950", scopes=G,
  label="Akun titipan dana belum teridentifikasi",
  help="Kode akun buku besar tempat dana masuk yang belum ketahuan pemiliknya ditampung. "
       "Dana tidak pernah menggantung tanpa jurnal.",
  impact="Mengubah kode ini memindahkan tempat penampungan dana tak dikenal di laporan keuangan.",
  example="2-1950 Titipan Dana Belum Teridentifikasi (kewajiban lancar)",
  consumers=("services/bank_recon_service.py:to_holding",
             "services/bank_recon_service.py:holding_summary"), risk="high",
  status="not_used", not_used_reason=_DI_PEMETAAN)

E("bank.charge_account_code", group="bank-kasus", section="bank", type="text", default="6-8000", scopes=G,
  label="Akun beban biaya administrasi bank",
  help="Kode akun buku besar untuk baris rekening koran yang memang BUKAN transaksi buku, "
       "mis. biaya administrasi, biaya transfer, atau materai yang dipotong bank. Baris seperti "
       "ini dibukukan langsung dari layar rekonsiliasi supaya selisih rekening vs buku bisa nol.",
  impact="Mengubah kode ini memindahkan tempat biaya bank muncul di laporan laba rugi.",
  example="6-8000 Beban Administrasi Bank · 'BIAYA ADM' Rp 15.000 → Dr 6-8000 / Cr Bank",
  consumers=("services/bank_recon_service.py:book_charge",), risk="high",
  status="not_used", not_used_reason=_DI_PEMETAAN)

E("bank.interest_account_code", group="bank-kasus", section="bank", type="text", default="4-9000", scopes=G,
  label="Akun pendapatan bunga / jasa giro",
  help="Kode akun buku besar untuk bunga bank atau jasa giro yang masuk sendiri ke rekening "
       "tanpa ada transaksi buku pasangannya.",
  impact="Menentukan di mana bunga bank diakui pada laporan laba rugi.",
  example="4-9000 Pendapatan Lain-lain · 'JASA GIRO' Rp 12.400 → Dr Bank / Cr 4-9000",
  consumers=("services/bank_recon_service.py:book_charge",), risk="medium",
  status="not_used", not_used_reason=_DI_PEMETAAN)

E("bank.holding_max_age_days", group="bank-kasus", section="bank", type="duration", default=7, min=1, max=180, step=1,
  unit="hari", scopes=G,
  label="Dana titipan ditandai tua setelah (hari)",
  help="Dana masuk tak dikenal yang belum teridentifikasi lebih lama dari sekian hari diberi tanda perlu "
       "ditindaklanjuti di layar Rekonsiliasi Bank. Bedanya dengan “Dana titipan jadi kasus setelah”: pengaturan "
       "ini hanya memberi tanda, sedangkan yang itu membuka kasus keuangan berpenanggung jawab.",
  impact="Menentukan kapan dana titipan dianggap terlalu lama menggantung.",
  example="Batas 7 hari · titipan 20 Juli belum teralokasi pada 28 Juli → ditandai perlu tindakan",
  consumers=("services/bank_recon_service.py:holding_summary",), risk="medium")

# F1 (27 Nov) — kwitansi otomatis dari mutasi bank. Penilai & pelaksana: `services/bank_auto_receipt_service.py`.
E("bank.kwitansi_otomatis_mutasi", group="bank-kasus", section="kwitansi-bank", type="bool", default=True, scopes=G,
  label="Kwitansi otomatis dari mutasi bank",
  help="Mutasi masuk berkode bayar yang cocok sempurna (pesanan, PT, rekening, nominal) langsung menjadi kwitansi "
       "terverifikasi bank saat mutasi diimpor. Mati = mutasi berkode tetap tampil sebagai kartu di Meja Keuangan "
       "untuk dicatat manual.",
  impact="Menyala: Finance tidak perlu lagi mencatat kwitansi untuk mutasi yang cocok sempurna. Mati: semua mutasi "
         "berkode menunggu dicatat manual; kwitansi yang sudah terbit tidak berubah.",
  example="Menyala · pelanggan transfer Rp 1.000.000 dengan kode bayar pesanan CBD Rp 1.000.000 → kwitansi terbit "
          "otomatis saat mutasi diimpor",
  consumers=("services/bank_auto_receipt_service.py:menyala",), risk="medium")

# Kas & Bank 3 (C3, spesifikasi §5.3) — jarak opname kas (hitung uang fisik) per jenis kas rekening tunai. Satu pembaca:
# `services/bank_service.py:hari_opname` (peta jenis kas → kunci `KUNCI_OPNAME_HARI`); dipakai pengingat "Opname kas
# jatuh tempo" di Meja Keuangan. Rekening tanpa transaksi kas tidak diingatkan.
_OPNAME_TERKAIT = ("kas.opname_kasir_hari", "kas.opname_kas_kecil_hari", "kas.opname_kas_besar_hari")
# G3-B (4e, M13 c) — kas kasir & kas kecil berlokasi (`bank_accounts.location_id`): jaraknya bisa dibedakan per lokasi di
# dalam PT (global → PT → lokasi). Kas besar tidak berlokasi.
_PER_LOKASI = " Bisa dibedakan per lokasi rekening di dalam satu PT."
for _kunci, _awal, _jenis, _contoh, _lingkup in (
        ("kas.opname_kasir_hari", 1, "kas kasir",
         "1 hari · kas kasir Toko terakhir dihitung kemarin pagi → hari ini muncul di Meja Keuangan",
         ("global", "entity", "location")),
        ("kas.opname_kas_kecil_hari", 7, "kas kecil",
         "7 hari · kas kecil Soreang terakhir dihitung Senin lalu → Senin ini muncul di Meja Keuangan",
         ("global", "entity", "location")),
        ("kas.opname_kas_besar_hari", 7, "kas besar tunai",
         "7 hari · brankas kas besar terakhir dihitung 8 hari lalu → muncul di Meja Keuangan", G)):
    E(_kunci, group="bank-kasus", section="opname-kas", type="duration", default=_awal, min=1, max=90, step=1,
      unit="hari", scopes=_lingkup,
      label=f"Jarak opname {_jenis} (hari)",
      help=(f"Rekening {_jenis} yang terakhir dihitung uang fisiknya lebih lama dari sekian hari muncul sebagai "
            f"“Opname kas jatuh tempo” di Meja Keuangan. Rekening yang belum punya transaksi kas tidak diingatkan."
            + (_PER_LOKASI if "location" in _lingkup else "")),
      permission=("settings", "manage"), bertanggal=False,
      impact=f"Makin kecil angkanya, makin sering uang fisik {_jenis} dihitung dan dicocokkan dengan buku kas.",
      example=_contoh, consumers=("services/bank_service.py:hari_opname",), risk="medium",
      related=tuple(k for k in _OPNAME_TERKAIT if k != _kunci))

# G3-E1 (RB-1, keputusan pemilik O5, 29 Nov) — "Catat dari mutasi" di Rekonsiliasi Bank: jenis berakun pilihan memakai
# daftar akun per PT (bawaan KOSONG — akun tidak ditebak, H4), lampiran wajib di atas batas orang kedua (O5-5), dan batas
# F8 jenis Biaya (O5-2: di atas batas wajib lewat tagihan biaya — ditolak berpesan yang menunjuk Tagihan Biaya lalu Bayar
# pemasok dari mutasi, perbaikan G4 I-3; bawaan 0 = tanpa batas = perilaku hari ini).
# Pembaca: `services/bank_line_booking_service.py`.
_CDM = "services/bank_line_booking_service.py"
E("bank.catat_mutasi_akun_keluar", group="bank-kasus", section="catat-mutasi", type="list", items="text", default=[],
  scopes=G,
  label="Akun beban untuk biaya dari mutasi",
  help=("Kode akun beban yang boleh dipilih saat mencatat biaya langsung dari mutasi bank keluar, mis. 6-3000 untuk "
        "listrik. Daftar kosong = jenis Biaya belum bisa dipakai di PT ini."),
  impact=("Akun di daftar ini muncul di pilihan Biaya pada tombol Catat dari mutasi. Akun kontrol, akun nonaktif, dan "
          "akun yang bukan beban tidak pernah ditawarkan."),
  example="6-2000, 6-3000 · mutasi PLN Rp 850.000 dicatat ke Beban Utilitas 6-3000",
  consumers=(f"{_CDM}:akun_pilihan",), risk="high", requires_reason=True, permission=("accounting", "manage"),
  bertanggal=False,
  related=("bank.catat_mutasi_akun_masuk", "kas.batas_biaya_tanpa_tagihan"))

E("bank.catat_mutasi_akun_masuk", group="bank-kasus", section="catat-mutasi", type="list", items="text", default=[],
  scopes=G,
  label="Akun pendapatan untuk mutasi masuk",
  help=("Kode akun pendapatan yang boleh dipilih saat mencatat pendapatan lain langsung dari mutasi bank masuk, mis. "
        "klaim asuransi. Daftar kosong = jenis Pendapatan lain belum bisa dipakai di PT ini."),
  impact=("Akun di daftar ini muncul di pilihan Pendapatan lain pada tombol Catat dari mutasi. Akun kontrol, akun "
          "nonaktif, dan akun yang bukan pendapatan tidak pernah ditawarkan."),
  example="4-9000 · klaim asuransi masuk Rp 2.000.000 dicatat ke Pendapatan Lain-lain 4-9000",
  consumers=(f"{_CDM}:akun_pilihan",), risk="high", requires_reason=True, permission=("accounting", "manage"),
  bertanggal=False,
  related=("bank.catat_mutasi_akun_keluar",))

E("bank.catat_mutasi_lampiran", group="bank-kasus", section="catat-mutasi", type="enum", default="di_atas_batas",
  options=({"value": "tidak", "label": "Tidak pernah wajib"},
           {"value": "di_atas_batas", "label": "Wajib bila perlu persetujuan orang kedua"},
           {"value": "selalu", "label": "Selalu wajib"}),
  scopes=G,
  label="Bukti wajib saat mencatat dari mutasi",
  help=("Kapan bukti transfer atau nota wajib dilampirkan saat biaya, biaya bank, atau prive dicatat dari mutasi bank. "
        "Bawaan: wajib bila nominalnya perlu persetujuan orang kedua, opsional di bawahnya."),
  impact="Tanpa lampiran yang diwajibkan, pencatatan atau pengajuannya ditolak dengan pesan.",
  example="Wajib bila perlu persetujuan · biaya sewa Rp 3.000.000 dari mutasi → nota sewa harus dilampirkan",
  consumers=(f"{_CDM}:wajib_lampiran",), risk="medium", permission=("accounting", "manage"), bertanggal=False)

E("kas.batas_biaya_tanpa_tagihan", group="bank-kasus", section="catat-mutasi", type="money", default=0, min=0,
  max=100000000000, step=100000, unit="Rp", scopes=G,
  label="Biaya di atas ini wajib lewat tagihan biaya",
  help=("Biaya yang dicatat dari mutasi bank atau dibayar dari kas kecil dengan nominal di atas nilai ini ditolak: "
        "biaya sebesar itu dicatat sebagai tagihan biaya dengan pemasok tercatat (Keuangan › Hutang › Tagihan › Buat "
        "tagihan biaya), lalu dibayar dari mutasinya lewat Bayar pemasok. Berlaku juga untuk kas keluar manual berakun "
        "beban di PT yang memakai tagihan biaya. 0 = tanpa batas: semua biaya boleh dicatat langsung."),
  impact=("Menurunkan nilai ini membuat biaya besar tidak bisa dicatat langsung dari rekonsiliasi, kas kecil, maupun kas "
          "manual: biaya itu wajib punya tagihan biaya dengan pemasok tercatat (bukti dan persetujuan tagihan biaya "
          "berlaku). Di PT yang belum memakai tagihan biaya, nyalakan dulu Tagihan biaya (pemasok non-produk)."),
  example="Rp 5.000.000 · mutasi sewa gudang Rp 12.000.000 → ditolak, dicatat sebagai tagihan biaya",
  # G5-C (KK-1) — satu fungsi batas untuk biaya dari mutasi dan pengeluaran kas kecil (audit 14 §3.6, 09-DP-08);
  # G5-B (F8) — kas keluar manual berakun beban di PT bertagihan biaya.
  consumers=(f"{_CDM}:batas_f8", "services/petty_expense_service.py:batas_tanpa_tagihan",
             "services/cash_ledger.py:batas_biaya_berlaku"), risk="high",
  requires_reason=True, permission=("accounting", "manage"),
  bertanggal=False,
  related=("bank.catat_mutasi_akun_keluar",))
