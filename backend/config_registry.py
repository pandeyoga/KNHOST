"""FASE G-0 — CONFIG REGISTRY: **sumber kebenaran tunggal** untuk semua aturan configurable.

Masalah yang diselesaikan (audit 2026-07-26, `scripts/audit_config_wiring.py`):
- 105 kunci konfigurasi tersebar di `config_service.DEFAULT_GLOBAL_SETTINGS` + 5 dokumen
  scope lain di `system_settings`, **tanpa** deskripsi, tanpa batas nilai, tanpa referensi
  kode konsumen, dan tanpa satu tempat untuk melihatnya.
- Akibatnya: **6 "tombol palsu"** (ada UI, tak ada kode yang membaca) dan **31 aturan
  tersembunyi** (dipakai mesin, tak ada UI).

Registry ini membuat setiap setting **eksplisit & bisa diaudit**:
  key · label awam · penjelasan · dampak bila diubah · contoh angka · tipe & batas ·
  level scope · **referensi kode konsumen (WAJIB)** · izin pengubah · sifat baca · risiko · status.

KF-T1 — wewenang MENGUBAH sebuah kunci = `permission` (izin di matriks peran, terlihat dan bisa dicabut di layar
Peran & Hak Akses); tidak ada lagi jalur nama peran (`roles`/`owner_role`). Wewenang MEMBACA: pemegang
`settings.view`, atau yang boleh mengubah kunci itu (`routers/config.py` `_may_read`). `sensitif_baca=False` menandai
kunci yang boleh dikirim ke semua pengguna lewat `GET /api/settings/effective` (dibaca layar POS/PO/tagihan).

UI "Pusat Pengaturan" **di-generate dari registry ini**, sehingga UI dan mesin tidak
bisa lagi berbeda. Gate `scripts/audit_config_wiring.py` menolak kunci `active` yang
tidak punya consumer nyata (INV-CFG-01).

Catatan penyimpanan (kompatibilitas): kunci tanpa prefix scope disimpan di dokumen
`system_settings{scope:"global"}` (override per entitas di `system_settings{scope:<entity_id>}`),
sedangkan kunci ber-prefix `uom.` `lot.` `makloon.` `receiving.` `hr.` disimpan di dokumen
`system_settings{scope:"<prefix>"}`. Resolver (`services/config_resolver.py`) memakai peta ini
sehingga mesin lama TETAP berfungsi tanpa migrasi paksa.
"""
from typing import Any, Dict, List, Optional, Sequence, Tuple

# ── Tipe nilai yang didukung UI generik ──────────────────────────────────────
TYPES = {
    "bool",      # switch
    "int",       # angka bulat
    "pct",       # persen (0..100)
    "money",     # rupiah
    "decimal",   # angka desimal bebas
    "enum",      # pilihan tunggal dari options
    "text",      # teks pendek
    "list",      # daftar sederhana (urutan bermakna)
    "table",     # tabel/objek kompleks (editor khusus)
    "duration",  # jumlah hari
}

# Lapisan scope, dari paling umum ke paling spesifik (yang kanan menang).
# G3-B (4e, M13 c) — `location` = lokasi kerja (`warehouse_sites`) DI DALAM satu PT: global → PT → lokasi. Kunci berlapis
# lokasi wajib berlapis PT (nilainya milik pasangan PT|lokasi, karena satu lokasi bisa dipakai beberapa PT).
SCOPE_LEVELS: List[str] = ["global", "entity", "location", "customer", "supplier", "product", "document"]
RISKS = {"low", "medium", "high"}
STATUSES = {"active", "not_used"}

# Bentuk data untuk setting bertipe `table`. Menentukan editor mana yang dipakai UI:
#   list → array of objects  ⇒ editor baris (tambah/hapus baris, kolom bertipe)
#   map  → objek datar       ⇒ editor pasangan kunci-nilai
#   json → struktur bersarang ⇒ editor JSON (kasus jarang & memang kompleks)
# Tanpa ini UI hanya bisa menampilkan JSON mentah — itulah alasan editor pajak lama
# terasa lebih ramah daripada Pusat Pengaturan sebelum FASE G-0 dituntaskan.
ROW_SHAPES = {"list", "map", "json",
              # KF-T4 (KF-13) — objek `{nilai kolom pertama: [baris]}` (mis. `approval.extra_levels`) disunting sebagai
              # baris datar; kolom pertama = kunci kelompok.
              "grouped_list"}

# Prefix kunci yang tersimpan di dokumen `system_settings` scope tersendiri.
# KP-T8 (KP-31) — `integrations`: hidup/mati & model pengenal gambar (`integrations.anthropic.*`) tersimpan di dokumen
# `system_settings{scope: "integrations"}` yang sama dengan sebelum unit itu (tanpa migrasi).
LEGACY_SCOPED_PREFIXES: Tuple[str, ...] = ("uom", "lot", "makloon", "receiving", "hr", "integrations")


# ── Grup: dikelompokkan berdasarkan PERTANYAAN BISNIS, bukan nama modul ──────
# `question` sengaja ditulis sebagai pertanyaan yang biasa diucapkan pemilik usaha,
# supaya user tahu grup mana yang harus dibuka tanpa perlu paham arsitektur sistem.
#
# KF-T4 (KF-UX-11/12) — 23 kelompok tanpa sub-judul (terbesar 40 kunci) diganti 13 kelompok bersub-judul
# (`docs/blueprint/unit/KF-T4.md` tabel (c)). Tiap kunci menyebut `section` (sub-judul) pada kelompoknya;
# `advanced: True` = bagian "Lanjutan (teknis)" yang tertutup secara bawaan. Sub-judul biasa paling banyak 14 kunci
# (penjaga `scripts/guardrails/verify_config_text.py` T7). Id kelompok lama tetap diterima lewat `GROUP_ALIASES`.
def _S(sid: str, label: str, advanced: bool = False) -> Dict[str, Any]:
    return {"id": sid, "label": label, "advanced": advanced}


GROUPS: List[Dict[str, Any]] = [
    {"id": "penjualan", "label": "Penjualan & harga", "order": 1,
     "question": "Siapa boleh menurunkan harga, kapan pesanan boleh jalan, dan bagaimana komisi sales dihitung?",
     "sections": [_S("harga", "Harga & diskon"), _S("alur-pesanan", "Alur pesanan"), _S("komisi", "Komisi sales"), _S("komisi-pengali", "Komisi sales: pengali"),
                  _S("saran-pos", "Saran produk di kasir (POS)"), _S("pelanggan", "Data pelanggan")]},
    {"id": "pembayaran-pelanggan", "label": "Pembayaran pelanggan", "order": 2,
     "question": "Kapan pelanggan harus bayar, dan apa akibatnya kalau telat atau bayarnya tidak pas?",
     "sections": [_S("syarat-bayar", "Syarat bayar, DP & cicilan"), _S("denda", "Denda telat bayar"),
                  _S("selisih-bayar", "Selisih bayar")]},
    {"id": "retur-koreksi", "label": "Retur & koreksi dokumen", "order": 3,
     "question": "Bukti apa yang wajib untuk retur, dan koreksi angka mana yang harus disetujui?",
     "sections": [_S("retur", "Retur penjualan"), _S("koreksi", "Koreksi dokumen")]},
    {"id": "pembelian", "label": "Pembelian, makloon & tagihan pemasok", "order": 4,
     "question": "Apa yang wajib saat memesan ke pemasok atau makloon, dan kapan tagihannya boleh dibayar?",
     "sections": [_S("memesan", "Memesan ke pemasok"), _S("makloon", "Makloon"),
                  _S("tagihan", "Tagihan pemasok & kontrabon")]},
    {"id": "penerimaan", "label": "Penerimaan barang & lot", "order": 5,
     "question": "Boleh terima lebih dari PO? Nomor lot wajib? Satuan pemasok dihitung bagaimana?",
     "sections": [_S("menerima", "Menghitung & menerima"), _S("nomor-lot", "Nomor lot"),
                  _S("konversi-satuan", "Konversi satuan")]},
    {"id": "kualitas", "label": "Mutu kain (QC)", "order": 6,
     "question": "Berapa poin cacat jadi grade apa, dan kapan roll ditahan?",
     "sections": [_S("inspeksi", "Inspeksi & grade"), _S("tidak-sesuai", "Bila tidak sesuai sample"),
                  _S("jumlah-cek", "Berapa roll yang dicek")]},
    {"id": "stok", "label": "Stok, alokasi & potong", "order": 7,
     "question": "Roll mana dipakai lebih dulu, bagaimana sisa potong diperlakukan, dan kapan barang disebut laris "
                 "atau lambat?",
     "sections": [_S("memilih-stok", "Memilih stok untuk pesanan"), _S("potong", "Potong & sisa potong"),
                  _S("laris-lambat", "Laris/lambat & pesan ulang"), _S("kerja-gudang", "Kerja gudang")]},
    {"id": "persetujuan", "label": "Persetujuan", "order": 8,
     "question": "Kapan sebuah dokumen perlu disetujui, dan berapa orang yang terlibat?",
     # KF-T6 — kunci `kontrol.*` diubah di tab Persetujuan › Kontrol dua orang; di sini dibagi per bidang (≤ 14).
     "sections": [_S("umum", "Persetujuan umum"), _S("rnd", "Persetujuan R&D"), _S("pemberitahuan", "Pemberitahuan"), _S("tenggat-pengingat", "Kapan pengingat dikirim"),
                  _S("rujukan-dokumen", "Rujukan antar dokumen"),
                  _S("dua-orang-pembelian", "Dua orang: pembelian"),
                  _S("dua-orang-hutang", "Dua orang: tagihan pemasok"),
                  _S("dua-orang-penjualan", "Dua orang: penjualan & retur"),
                  _S("dua-orang-piutang", "Dua orang: piutang"),
                  _S("dua-orang-gudang", "Dua orang: gudang, produksi & R&D"),
                  _S("dua-orang-sdm", "Dua orang: SDM"), _S("dua-orang-buku", "Dua orang: pembukuan"),
                  _S("dua-orang-admin", "Dua orang: memutuskan dokumen sendiri")]},
    {"id": "pajak-pembukuan", "label": "Pajak, pembukuan & antar-PT", "order": 9,
     "question": "Berapa PPN, kapan buku ditutup, dan bagaimana jual-beli antar-PT dihitung?",
     "sections": [_S("pajak", "Pajak"), _S("tutup-buku", "Mata uang & tutup buku"),
                  _S("antar-pt", "Jual-beli antar-PT")]},
    {"id": "bank-kasus", "label": "Bank & uang yang nyangkut", "order": 10,
     "question": "Kapan mutasi bank dicocokkan otomatis, dan berapa lama uang tak jelas boleh menganggur?",
     "sections": [_S("bank", "Mencocokkan mutasi bank"), _S("kasus", "Kasus keuangan")]},
    {"id": "sdm", "label": "Gaji & SDM", "order": 11,
     "question": "Berapa iuran BPJS, PPh 21, dan upah lembur?",
     # PY-T3 — sub-judul "Prorata, potongan & pembulatan" (aturan hitung gaji per PT; "lembur" mendekati 14 kunci).
     "sections": [_S("bpjs", "BPJS"), _S("pph21", "PPh 21"), _S("lembur", "Lembur, komisi & kepegawaian"),
                  _S("prorata-potongan", "Prorata, potongan & pembulatan")]},
    {"id": "rnd", "label": "R&D & desain", "order": 12,
     "question": "Kapan barang hasil R&D boleh dijual, siapa memutus sample, dan bagaimana desainer dinilai?",
     "sections": [_S("boleh-dijual", "Kapan produk boleh dijual"), _S("sample", "Sample & pemasok pemenang"),
                  _S("kode-desain", "Kode & nilai desain"), _S("nilai-desainer", "Nilai desainer")]},
    {"id": "sistem", "label": "Sistem, AI & tampilan", "order": 13,
     "question": "Fitur AI mana yang aktif dan berapa anggarannya, serta apa yang tampil di menu?",
     # KF-T4 — tanpa `sensitif_baca` tingkat kelompok: kunci menu (`ui.*`) dan saran kasir (`pos.*`) yang dulu terbuka
     # lewat kelompok Tampilan kini menyebut `sensitif_baca=False` sendiri (keterbacaan tiap kunci tidak berubah).
     "sections": [_S("tanya-kn", "Tanya KN: arti angka & hak lihat"),
                  # AG-T1 — sub-judul sendiri: "tanya-kn" sudah 14 kunci (batas sub-judul biasa, KF-T4).
                  _S("tanya-kn-tindakan", "Tanya KN: kartu tindakan"),
                  # AG-T2 — penyamaran nama pihak (Asisten Keuangan); "tanya-kn" penuh (14 kunci).
                  _S("tanya-kn-privasi", "Tanya KN: penyamaran nama"),
                  _S("tanya-kn-teknis", "Tanya KN: model & anggaran", advanced=True),
                  _S("baca-sj", "Baca surat jalan otomatis", advanced=True),
                  _S("rfid-proses", "RFID & proses macet", advanced=True),
                  _S("menu", "Menu & halaman awal")]},
]


# ── KF-T7 — kelompok & sub-judul untuk nilai bisnis yang dulu ditulis mati (`config_catalog_nilai.py`) ──────────────
def _sisip_sub_kft7(gid: str, sub: Dict[str, Any], sesudah: str = "") -> None:
    secs = next(g for g in GROUPS if g["id"] == gid)["sections"]
    i = next((n + 1 for n, s in enumerate(secs) if s["id"] == sesudah), len(secs))
    secs.insert(i, sub)


_sisip_sub_kft7("pembayaran-pelanggan", _S("kredit", "Peringatan & blokir kredit"))
_sisip_sub_kft7("penjualan", _S("pesanan-khusus", "Pesanan khusus & katalog sample"), sesudah="alur-pesanan")
_sisip_sub_kft7("persetujuan", _S("tanda-tangan", "Tanda tangan elektronik"), sesudah="rujukan-dokumen")
# PM-T3 — kwitansi ber-rekening & ber-referensi (nomor referensi wajib) dan daftar kwitansi yang menunggu dicocokkan
# dengan mutasi bank. Sub-judul "Mencocokkan mutasi bank" sudah 14 kunci (batas sub-judul biasa, KF-T4).
_sisip_sub_kft7("pembayaran-pelanggan", _S("kwitansi", "Kwitansi pelanggan"), sesudah="syarat-bayar")
_sisip_sub_kft7("bank-kasus", _S("kwitansi-bank", "Kwitansi menunggu cocok bank"), sesudah="bank")
# G3-E1 (RB-1) — "Catat dari mutasi": daftar akun per PT, bukti wajib, batas biaya tanpa tagihan (F8).
_sisip_sub_kft7("bank-kasus", _S("catat-mutasi", "Catat dari mutasi bank"), sesudah="kwitansi-bank")
# Kas & Bank 3 — jarak opname kas per jenis kas (`kas.opname_*_hari`) dan kontrol dua orang selisih opname kas
# (`kontrol.selisih_kas.*`; sub-judul "Dua orang: pembukuan" sudah 14 kunci).
_sisip_sub_kft7("bank-kasus", _S("opname-kas", "Opname kas (hitung uang fisik)"), sesudah="kwitansi-bank")
# G2-D — sub-judul ini juga memuat batas total kas keluar manual per hari (`kontrol.kas_keluar_manual.batas_harian`).
_sisip_sub_kft7("persetujuan", _S("dua-orang-kas", "Dua orang: kas (opname & batas harian)"), sesudah="dua-orang-buku")
# G3-E1 (RB-1) — kontrol dua orang "Catat beban dari mutasi bank" (`kontrol.catat_mutasi.*`).
_sisip_sub_kft7("persetujuan", _S("dua-orang-mutasi", "Dua orang: catat dari mutasi"), sesudah="dua-orang-kas")
# G5-C (KK-1) — kontrol dua orang pengeluaran kas kecil (batas per lokasi) dan klaim reimbursement karyawan.
_sisip_sub_kft7("persetujuan", _S("dua-orang-kas-kecil", "Dua orang: kas kecil & reimbursement"),
                sesudah="dua-orang-mutasi")
# G5-B (E7) — kontrol dua orang Uang Muka Pemasok tanpa PO ("Dua orang: tagihan pemasok" sudah 14 kunci).
_sisip_sub_kft7("persetujuan", _S("dua-orang-uang-muka", "Dua orang: uang muka pemasok"), sesudah="dua-orang-mutasi")
# PP-14 — uang keluar tanpa tagihan, setor pajak, uang antar-PT, dan cara batasnya dihitung.
_sisip_sub_kft7("persetujuan", _S("dua-orang-uang-keluar", "Dua orang: uang keluar"), sesudah="dua-orang-uang-muka")
# Kas & Bank 4 (C7) — batas uang muka karyawan (PD) terbuka per pemegang dan tenggat LPJ (`kas.pd_terbuka_maks`,
# `kas.lpj_tenggat_hari`; sub-judul "Mata uang & tutup buku" tempat `finance.lpj_wajib_lampiran` sudah 14 kunci).
_sisip_sub_kft7("bank-kasus", _S("uang-muka-karyawan", "Uang muka karyawan (PD) & LPJ"), sesudah="opname-kas")
# G5-C (KK-1) — pengeluaran kas kecil & reimbursement karyawan (bukti wajib, cara bayar reimbursement).
_sisip_sub_kft7("bank-kasus", _S("kas-kecil", "Pengeluaran kas kecil & reimbursement"), sesudah="uang-muka-karyawan")
# G1-B (TAX-S) — dokumen Setor pajak: daftar jenis setoran (`tax.setor_pajak_jenis`) dan pagar kas manual
# (`tax.setor_pajak_kata_kas_manual`). Sub-judul "Pajak" sudah 13 kunci; dua kunci baru di sub-judul sendiri.
_sisip_sub_kft7("pajak-pembukuan", _S("setor-pajak", "Setor pajak"), sesudah="pajak")
# G2-D (4a) — nilai yang dulu ditulis mati (`config_catalog_nilai.py` blok G2-D): umur hutang & jatuh tempo pemasok
# ("Tagihan pemasok & kontrabon" sudah 14 kunci), penagihan & Meja Kredit, dan jendela/warna umur meja kerja.
_sisip_sub_kft7("pembelian", _S("umur-hutang", "Umur hutang & jatuh tempo"), sesudah="tagihan")
# PP-12 — ambang isi tagihan pemasok (selisih jumlah, harga, rupiah, dan jarak tanggalnya) dibaca semua cara mencatat tagihan; sub-judul
# "Tagihan pemasok & kontrabon" sudah 14 kunci. Disisipkan tepat sebelum sub-judul itu.
_sisip_sub_kft7("pembelian", _S("isi-tagihan", "Isi & selisih tagihan pemasok"), sesudah="makloon")
# G5-D (MK-5) — rumus hasil makloon: urutan sumber susut & hasil, konversi berat ↔ panjang, jendela hasil nyata
# (sub-judul "Makloon" sudah 13 kunci).
_sisip_sub_kft7("pembelian", _S("makloon-hasil", "Makloon: susut & hasil"), sesudah="makloon")
# GRG — toleransi kirim bahan ke mitra makloon (`makloon.toleransi_kirim_pct`; sub-judul "Makloon" sudah 14 kunci).
# Ditaruh di sini, bukan di akhir berkas: `SECTION_IDS` di bawah dibentuk sekali saat impor dari `GROUPS`.
_sisip_sub_kft7("pembelian", _S("makloon-kirim", "Makloon: kirim bahan"), sesudah="makloon-hasil")
# G4-C (VB-2) — tagihan biaya vendor non-produk (`config_catalog_vendor_biaya.py`): sakelar per PT & lampiran wajib.
_sisip_sub_kft7("pembelian", _S("tagihan-biaya", "Tagihan biaya (pemasok non-produk)"), sesudah="umur-hutang")
# G5-B (E7) — uang muka pemasok: potong otomatis saat bayar tagihan (`config_catalog_uang_muka.py`).
_sisip_sub_kft7("pembelian", _S("uang-muka-pemasok", "Uang muka pemasok"), sesudah="tagihan-biaya")
_sisip_sub_kft7("pembayaran-pelanggan", _S("penagihan", "Penagihan & Meja Kredit"), sesudah="kredit")
_sisip_sub_kft7("persetujuan", _S("meja-kerja", "Meja kerja: jendela & warna umur"), sesudah="tenggat-pengingat")
# G3-E2 (AT-1) — kategori aset tetap, bulan pertama penyusutan, dan penyusutan otomatis per PT (`config_catalog_aset.py`).
_sisip_sub_kft7("pajak-pembukuan", _S("aset-tetap", "Aset tetap & penyusutan"), sesudah="setor-pajak")
# G6-D (kartu pihak Bagian 4, E8) — ID pihak di baris jurnal & cek harian buku pembantu (`config_catalog_pihak.py`).
# P1-A (C1) — tutup buku berurutan (`config_catalog_period.py`); sub-judul "Mata uang & tutup buku" sudah 14 kunci.
_sisip_sub_kft7("pajak-pembukuan", _S("urutan-tutup-buku", "Urutan tutup buku"), sesudah="tutup-buku")
_sisip_sub_kft7("pajak-pembukuan", _S("buku-pembantu", "Buku pembantu & pihak jurnal"), sesudah="tutup-buku")
# G4-A — ongkir yang ditanggung pelanggan (`config_catalog_ongkir.py`).
_sisip_sub_kft7("penjualan", _S("ongkir", "Ongkos kirim ke pelanggan"), sesudah="alur-pesanan")
# C4 — berapa hari sebelum admin logistik diingatkan soal kiriman ekspedisi (`config_catalog_ongkir.py`).
_sisip_sub_kft7("stok", _S("ekspedisi", "Kiriman lewat ekspedisi"), sesudah="kerja-gudang")
GROUPS.append({"id": "keamanan", "label": "Keamanan akun & sesi", "order": 14,
               "question": "Berapa kali salah sandi sebelum akun dikunci, dan berapa lama sesi masuk berlaku?",
               "sections": [_S("masuk", "Salah sandi & lama sesi")]})
# RQC — retur QC dua tahap: pemeriksaan awal di HP sales, kiriman ke Rancamalang, ongkir (sub-judul `retur` sudah 12
# kunci; batas 14).
_sisip_sub_kft7("retur-koreksi", _S("retur-qc", "Retur: pemeriksaan & kiriman"), sesudah="retur")
# ── akhir blok KF-T7 ──
# G1-D — urutan kota pengambilan stok (`allocation.city_fallback_order`); "Memilih stok untuk pesanan" sudah 14 kunci.
_sisip_sub_kft7("stok", _S("kota-pengambilan", "Kota pengambilan stok"), sesudah="memilih-stok")
# BSK (Barang BS, spec §11) — nilai barang BS: makloon dinilai nol & persen nilai sesudah turun mutu (`config_catalog_bs.py`).
_sisip_sub_kft7("stok", _S("bs", "Barang BS (sortir)"))
# VP-1 (U01) — satu artikel boleh dari beberapa pemasok (`config_catalog_katalog.py`), sakelar sementara.
_sisip_sub_kft7("stok", _S("artikel-pemasok", "Artikel dan pemasoknya"))
# G8-A — tautan & PDF katalog untuk pelanggan: masa berlaku, batas artikel, batas buka (`config_catalog_ekatalog.py`).
_sisip_sub_kft7("penjualan", _S("ekatalog", "E-katalog untuk pelanggan"))
# G6-D — target & jarak kunjungan sales, usulan toko, prospek diam (`config_catalog_kunjungan.py`).
_sisip_sub_kft7("penjualan", _S("kunjungan", "Kunjungan sales & prospek"))
# G7-L6 — sub-judul yang bukan soal persetujuan (pemberitahuan, tenggat pengingat, meja kerja, rujukan dokumen, tanda
# tangan) punya kelompok sendiri, tampil di Pengaturan › Dokumen & Notifikasi. Katalog boleh tetap menulis
# `group="persetujuan"` (atau id lama `notifikasi`/`dokumen`) dengan sub-judul ini: `E()` memasukkannya ke kelompok baru.
PINDAH_SUB = ("pemberitahuan", "tenggat-pengingat", "meja-kerja", "rujukan-dokumen", "tanda-tangan")
_pers = next(g for g in GROUPS if g["id"] == "persetujuan")
GROUPS.append({"id": "pengingat-dokumen", "label": "Pengingat & dokumen", "order": 15,
               "question": "Siapa diingatkan dan kapan, serta bagaimana dokumen saling merujuk dan ditandatangani?",
               "sections": [s for s in _pers["sections"] if s["id"] in PINDAH_SUB]})
_pers["sections"] = [s for s in _pers["sections"] if s["id"] not in PINDAH_SUB]
del _pers
# G7-L6 — "Tanya KN: arti angka & hak lihat" sudah 14 kunci dan mencampur tiga urusan: pengenal gambar desain dan
# peringatan otomatis diberi sub-judul sendiri.
_sisip_sub_kft7("sistem", _S("tanya-kn-peringatan", "Tanya KN: peringatan otomatis"), sesudah="tanya-kn")
_sisip_sub_kft7("sistem", _S("gambar-desain", "Pengenal gambar desain"), sesudah="tanya-kn-privasi")
_sisip_sub_kft7("sistem", _S("penyimpanan-foto", "Penyimpanan foto"), sesudah="gambar-desain")   # G9-A
GROUP_IDS = {g["id"] for g in GROUPS}
SECTION_IDS: Dict[str, Dict[str, Dict[str, Any]]] = {g["id"]: {x["id"]: x for x in g["sections"]} for g in GROUPS}

#: KF-T4 — id kelompok lama → (id kelompok baru, sub-judul tujuan atau ""). Dipakai `by_group`, `E(group=<id lama>)`,
#: `GET /api/config/effective?group=<id lama>`, dan layar (`configDeepLink.js` menyalin peta ini; diuji sama). Untuk
#: kelompok lama yang terbagi ke beberapa kelompok baru, tujuan pertama = kelompok yang memuat kunci terbanyak.
#: Id lama yang juga id baru (`persetujuan`, `pembelian`, `penerimaan`, `kualitas`, `sdm`, `rnd`) tidak dialiaskan.
GROUP_ALIASES: Dict[str, Tuple[str, str]] = {
    "uang-masuk": ("pembayaran-pelanggan", ""),
    "harga-diskon": ("penjualan", ""),
    "pajak": ("pajak-pembukuan", "pajak"),
    "keuangan-dasar": ("pajak-pembukuan", "tutup-buku"),
    "stok-satuan": ("stok", ""),
    "lot": ("penerimaan", "nomor-lot"),
    "makloon": ("pembelian", "makloon"),
    "tampilan": ("sistem", "menu"),
    "amandemen": ("retur-koreksi", "koreksi"),
    "dokumen": ("pengingat-dokumen", "rujukan-dokumen"),
    "bank": ("bank-kasus", "bank"),
    "kasus": ("bank-kasus", "kasus"),
    "kontrabon": ("pembelian", "tagihan"),
    "antar-entitas": ("pajak-pembukuan", "antar-pt"),
    "notifikasi": ("pengingat-dokumen", "pemberitahuan"),
    "asisten-analitik": ("sistem", "tanya-kn"),
    "retur": ("retur-koreksi", "retur"),
}


def resolve_group_id(group_id: str) -> Tuple[str, str]:
    """(id kelompok baru, sub-judul tujuan) untuk id baru atau id lama; ("", "") bila tidak dikenal."""
    g = (group_id or "").strip()
    if g in GROUP_IDS:
        return g, ""
    return GROUP_ALIASES.get(g, ("", ""))


#: KF-T4 — tema lintas kelompok (saringan "Persetujuan" · "Pengingat & batas waktu" · "Toleransi selisih"), dari pola
#: kunci (`docs/blueprint/unit/KF-T4.md` § Server).
THEMES: Tuple[Tuple[str, str, str], ...] = (
    ("persetujuan", "Persetujuan",
     r"approv|dual_control|require_so_validation|require_verification_before_confirm|decision_roles|treatment_roles"
     r"|direksi"),
    ("pengingat", "Pengingat & batas waktu",
     r"remind|sla_|_sla|stuck|escalat|holding_max_age|holding_case_after|unbilled_gr_age|wait_(warn|late)"
     r"|keep_max_age|drift_alert"),
    ("toleransi", "Toleransi selisih", r"toleran"),
)


def themes_for(key: str) -> List[str]:
    import re as _re
    return [tid for tid, _lab, pola in THEMES if _re.search(pola, key or "")]


#: KF-T4 — isi daftar (`type="list"`): butir dari `options` · id peran yang dikenal · bilangan bulat > 0 menaik · teks.
LIST_ITEMS = ("options", "roles", "int_asc", "text")
#: KF-T4 — kunci teks yang nilainya rujukan ke master: Syarat Bayar · satuan · departemen SDM.
REFS = ("payment_term", "uom", "department")

#: G7-L6 — angka 0 yang artinya BUKAN nol (dari teks bantuan kuncinya): layar menulis kalimat ini, bukan "0" atau "Rp 0".
#: Kunci yang nolnya memang nol (mis. masa tenggang 0 hari) tidak ditulis di sini.
ARTI_NOL: Dict[str, str] = {
    **{k: "Tanpa batas" for k in (
        "ar.default_credit_limit", "payment.penalty_cap_pct", "payment.variance_writeoff_max_amount",
        "pembayaran.titipan_batas_nominal", "kas.pd_terbuka_maks", "kas.batas_biaya_tanpa_tagihan",
        "case.refund_max_amount", "sales.keep_max_age_days", "commission.default_margin_cap_pct",
        "periode.max_days_after_close", "hr.bpjs.kes_ceiling", "hr.bpjs.jp_ceiling", "inventory.min_cut_qty",
        "receiving.ocr_monthly_budget_usd", "ai.tindakan_maks_per_hari")},
    **{k: "Tanpa pengingat" for k in (
        "returns.supplier_reminder_days", "interco_payment.reminder_days", "pelanggan.hari_pengingat_sebelum",
        "tagihan_biaya.pengingat_akhir_templat_hari", "makloon.peringatan_sebelum_tenggat_hari")},
    **{k: "Tanpa tenggat" for k in ("pembayaran.titipan_tenggat_setor_hari", "tugas.tenggat_bawaan_hari")},
    **{k: "Tidak dipakai" for k in ("amendment.approval_threshold_amount", "amendment.approval_threshold_pct")},
    "amendment.require_note_above": "Tidak diwajibkan",
    "payment.plan_required_above_amount": "Tidak diwajibkan",
    "payment.default_dp_percent": "Tanpa uang muka",
    "ar.denda_rate_pct_per_month": "Tanpa denda",
    "ar.izin_kredit_masa_berlaku_hari": "Tidak kedaluwarsa",
    "case.require_approval_above": "Tidak perlu disetujui",
    "case.high_amount_threshold": "Tidak dipakai",
    "interco_payment.cutoff_day": "Belum diatur",
    "interco_payment.payment_day": "Akhir bulan",
    "hr.potongan_telat_per_menit": "Tidak dipotong",
    "hr.overtime.ambang_menit": "Semua dihitung",
    "receiving.min_photo_short_side_px": "Tidak diperiksa",
    "receiving.ocr_budget_warn_pct": "Tanpa pemberitahuan",
    "ai.monthly_budget_usd": "Dimatikan",
    "ai.template_cache_minutes": "Selalu dihitung ulang",
}

#: G7-L6 — hampir semua kunci gaji berisiko tinggi (alasan wajib), jadi tanda di setiap baris tidak berarti apa-apa.
#: Tanda di daftar hanya untuk yang mengubah pajak atau potongan SEMUA karyawan sekaligus.
RISIKO_NYATA_SDM = frozenset({
    "hr.ter_enabled", "hr.pph21.ter_table", "hr.pph21.ptkp_to_ter", "hr.ptkp_table", "hr.pph21.pasal17_table",
    "hr.jkk_classes", "hr.feature_toggles.bpjs_kesehatan", "hr.feature_toggles.bpjs_ketenagakerjaan",
    "hr.feature_toggles.pph21", "hr.payroll_commission_mode", "hr.overtime.sumber"})

_REGISTRY: Dict[str, Dict[str, Any]] = {}
_ORDER: List[str] = []

#: G3-B (perbaikan putaran 1, I3) — kalimat baku dampak kunci LAMA yang dijadikan bertanggal (`awal_dari_lama`): nilai
#: yang disimpan berlaku untuk dokumen bertanggal sejak tanggal berlakunya saja. Kalimat yang sama tampil di dialog simpan.
KALIMAT_BERTANGGAL = "Dokumen bertanggal sebelum tanggal berlaku tetap memakai nilai lama."

#: G2-D (4c) — bidang yang WAJIB ditulis setiap kunci baru: izin pengubah · lingkup · bertanggal atau tidak.
KONVENSI: Tuple[str, ...] = ("permission", "scopes", "bertanggal")
#: kunci → bidang `KONVENSI` yang ditulis pemanggil `E()` (bukan bawaan diam-diam).
_EKSPLISIT: Dict[str, frozenset] = {}


def legacy_target(key: str) -> Tuple[str, str]:
    """Peta kunci registry → (scope dokumen `system_settings`, dot-path di dalam dokumen).

    >>> legacy_target("ar.grace_days")
    ('global', 'ar.grace_days')
    >>> legacy_target("receiving.block_over_remaining")
    ('receiving', 'block_over_remaining')
    """
    head, _, rest = key.partition(".")
    if head in LEGACY_SCOPED_PREFIXES and rest:
        return head, rest
    return "global", key


def E(
    key: str,
    *,
    group: str,
    label: str,
    help: str,
    impact: str,
    example: str = "",
    type: str = "text",
    default: Any = None,
    min: Optional[float] = None,
    max: Optional[float] = None,
    step: Optional[float] = None,
    options: Optional[Sequence[Dict[str, str]]] = None,
    unit: str = "",
    scopes: Optional[Sequence[str]] = None,
    consumers: Sequence[str] = (),
    risk: str = "low",
    requires_reason: bool = False,
    status: str = "active",
    not_used_reason: str = "",
    simulate: str = "",
    related: Sequence[str] = (),
    row_shape: str = "",
    columns: Optional[Sequence[Dict[str, Any]]] = None,
    permission: Optional[Tuple[str, str]] = None,
    value_format: str = "",
    sensitif_baca: Optional[bool] = None,
    bertanggal: Optional[bool] = None,
    section: str = "",
    items: str = "",
    ordered: bool = False,
    lengkap: bool = False,
    ref: str = "",
    edit_at: Optional[Dict[str, Any]] = None,
    awal_dari_lama: bool = False,
) -> Dict[str, Any]:
    """Daftarkan satu setting. Validasi ketat supaya registry tidak pernah setengah jadi.

    KF-T4 — `section` (wajib: sub-judul yang terdaftar pada kelompoknya; id kelompok lama diterjemahkan lewat
    `GROUP_ALIASES` dan memberi sub-judul tujuannya bila ada) · `items`/`ordered` (isi daftar) · `ref` (teks rujukan
    master) · `edit_at` (`{view, preset}`: kartu tanpa editor, diubah di layar lain).

    G2-D (4c, 08-IZ-08) — `permission`, `scopes`, `bertanggal` yang DITULIS pemanggil dicatat (`eksplisit(key)`); tanpa
    itu tetap berbawaan `settings.manage` · `(global, entity)` · tidak bertanggal. Kunci baru wajib menulis ketiganya
    (penjaga `scripts/guardrails/verify_config_convention.py`, INV-CFG-KONV).

    G3-B (4d) — `awal_dari_lama=True` untuk kunci LAMA yang dijadikan `bertanggal`: nilai yang sudah tersimpan di
    penyimpanan lama (`system_settings`) dibaca sebagai nilai awal lapisannya (berlaku sejak awal sampai baris
    bertanggal berikutnya), bukan dibuang. Hanya bermakna untuk kunci bertanggal.

    G5-fix (M-6) — `lengkap=True` (hanya `items="options"` + `ordered`): daftar yang HANYA mengatur urutan — setiap pilihan
    wajib tercantum; daftar tanpa salah satu pilihan (atau kosong) ditolak, bukan diam-diam membuang pilihan itu."""
    ditulis = frozenset(n for n, v in (("permission", permission), ("scopes", scopes), ("bertanggal", bertanggal))
                        if v is not None)
    scopes = ("global", "entity") if scopes is None else scopes
    bertanggal = bool(bertanggal)
    if awal_dari_lama and not bertanggal:
        raise ValueError(f"config_registry[{key}]: awal_dari_lama hanya untuk kunci bertanggal")
    if key in _REGISTRY:
        raise ValueError(f"config_registry: kunci ganda '{key}'")
    if type not in TYPES:
        raise ValueError(f"config_registry[{key}]: type '{type}' tidak dikenal")
    group, alias_section = resolve_group_id(group)
    if group not in GROUP_IDS:
        raise ValueError(f"config_registry[{key}]: group tidak ada di GROUPS maupun GROUP_ALIASES")
    section = section or alias_section
    if group == "persetujuan" and section in PINDAH_SUB:   # G7-L6
        group = "pengingat-dokumen"
    if not section:
        raise ValueError(f"config_registry[{key}]: section (sub-judul) wajib diisi — KF-T4")
    if section not in SECTION_IDS[group]:
        raise ValueError(f"config_registry[{key}]: section '{section}' tidak terdaftar pada kelompok '{group}'")
    if items and (type != "list" or items not in LIST_ITEMS):
        raise ValueError(f"config_registry[{key}]: items '{items}' hanya untuk type list ({', '.join(LIST_ITEMS)})")
    if items == "options" and not options:
        raise ValueError(f"config_registry[{key}]: items 'options' wajib punya options")
    if lengkap and not (items == "options" and ordered):
        raise ValueError(f"config_registry[{key}]: lengkap hanya untuk daftar pilihan berurutan (items 'options' + ordered)")
    if ref and (type != "text" or ref not in REFS):
        raise ValueError(f"config_registry[{key}]: ref '{ref}' hanya untuk type text ({', '.join(REFS)})")
    if edit_at is not None and not (isinstance(edit_at, dict) and edit_at.get("view")):
        raise ValueError(f"config_registry[{key}]: edit_at wajib berbentuk {{view, preset}}")
    if risk not in RISKS:
        raise ValueError(f"config_registry[{key}]: risk '{risk}' tidak dikenal")
    if status not in STATUSES:
        raise ValueError(f"config_registry[{key}]: status '{status}' tidak dikenal")
    bad_scopes = [s for s in scopes if s not in SCOPE_LEVELS]
    if bad_scopes:
        raise ValueError(f"config_registry[{key}]: scope tak dikenal {bad_scopes}")
    if "location" in scopes and "entity" not in scopes:
        raise ValueError(f"config_registry[{key}]: lapisan lokasi wajib bersama lapisan PT (nilai lokasi milik PT)")
    if type == "enum" and not options:
        raise ValueError(f"config_registry[{key}]: type enum wajib punya options")
    if row_shape and row_shape not in ROW_SHAPES:
        raise ValueError(f"config_registry[{key}]: row_shape '{row_shape}' tidak dikenal")
    if row_shape in ("list", "grouped_list") and not columns:
        raise ValueError(
            f"config_registry[{key}]: row_shape 'list' wajib mendefinisikan columns "
            f"supaya UI bisa menampilkan editor baris (bukan JSON mentah)")
    if status == "active" and not consumers:
        raise ValueError(
            f"config_registry[{key}]: kunci 'active' WAJIB mencantumkan consumers "
            f"(kode yang membacanya) — INV-CFG-01")
    if status == "not_used" and not not_used_reason:
        raise ValueError(f"config_registry[{key}]: status not_used wajib not_used_reason")
    if not label or not help or not impact:
        raise ValueError(f"config_registry[{key}]: label/help/impact wajib diisi")
    if value_format and value_format not in VALUE_FORMATS:
        raise ValueError(f"config_registry[{key}]: value_format '{value_format}' tidak dikenal")

    legacy_scope, legacy_path = legacy_target(key)
    entry: Dict[str, Any] = {
        "key": key,
        "group": group,
        "section": section,
        "label": label,
        "help": help,
        "impact": impact,
        "example": example,
        "type": type,
        "default": default,
        "min": min,
        "max": max,
        "step": step,
        "options": list(options or []),
        "unit": unit,
        "scopes": list(scopes),
        "consumers": list(consumers),
        "risk": risk,
        "requires_reason": bool(requires_reason) or risk == "high",
        "status": status,
        "not_used_reason": not_used_reason,
        "simulate": simulate,
        "related": list(related),
        "row_shape": row_shape or ("json" if type == "table" else ""),
        # FIX-3a (B3b FRM-19) — isi nilai divalidasi: `regex` (tiap butir daftar dikompilasi) · `json_map` (teks = objek JSON).
        "value_format": value_format,
        "columns": [dict(c) for c in (columns or [])],
        # Izin yang dibutuhkan untuk MENGUBAH setting ini. Default `settings.manage`
        # (admin). Beberapa setting sengaja memakai izin domainnya sendiri supaya
        # penggabungan editor lama ke Pusat Pengaturan TIDAK mencabut wewenang yang
        # sudah dimiliki peran lain (mis. manager tetap boleh mengubah aturan gaji
        # lewat `hr.manage_payroll`, persis seperti sebelum editor lama dihapus).
        "permission": list(permission or ("settings", "manage")),
        # KF-T1 — True = hanya pemegang `settings.view` / pengubah kunci ini yang membacanya. Nilai eksplisit menang;
        # bila None mengikuti kelompoknya; bawaan sensitif.
        "sensitif_baca": bool(sensitif_baca) if sensitif_baca is not None else bool(
            next((g.get("sensitif_baca", True) for g in GROUPS if g["id"] == group), True)),
        "legacy_scope": legacy_scope,
        "legacy_path": legacy_path,
        "editable": status == "active",
        # PK-46 — kunci BERTANGGAL BERLAKU: nilainya hanya dari bawaan registry + baris `config_values` menurut
        # `effective_from`, dibaca dengan tanggal (`resolve(key, ctx, at=…)`). Resolver tidak memproyeksikannya ke
        # `system_settings` dan tidak membaca lapisan lama, supaya pembacaan untuk tanggal lampau tidak jatuh ke nilai baru.
        "bertanggal": bool(bertanggal),
        # G3-B (4d) — kunci lama yang dijadikan bertanggal: nilai penyimpanan lama = nilai awal lapisannya.
        "awal_dari_lama": bool(awal_dari_lama),
        # KF-T4 — isi daftar, rujukan master, dan layar pengubah lain (kartu tanpa editor).
        "items": items,
        "ordered": bool(ordered),
        # G5-fix (M-6) — daftar berurutan yang wajib memuat SEMUA pilihan (hanya urutannya yang diubah).
        "lengkap": bool(lengkap),
        "ref": ref,
        "edit_at": dict(edit_at) if edit_at else None,
        # G7-L6 — hanya untuk tampilan: kalimat pengganti angka 0 ("Tanpa batas") dan tanda risiko di daftar.
        "zero_label": ARTI_NOL.get(key, ""),
        "tanda_risiko": risk == "high" and (group != "sdm" or key in RISIKO_NYATA_SDM),
    }
    _REGISTRY[key] = entry
    _ORDER.append(key)
    _EKSPLISIT[key] = ditulis
    return entry


# ── Akses ────────────────────────────────────────────────────────────────────
def all_entries() -> List[Dict[str, Any]]:
    return [_REGISTRY[k] for k in _ORDER]


def get(key: str) -> Optional[Dict[str, Any]]:
    return _REGISTRY.get(key)


def require(key: str) -> Dict[str, Any]:
    entry = _REGISTRY.get(key)
    if not entry:
        raise KeyError(f"Setting '{key}' tidak ada di registry")
    return entry


def eksplisit(key: str) -> frozenset:
    """G2-D (4c) — bidang `KONVENSI` yang ditulis eksplisit saat kunci didaftarkan. Kunci tak dikenal → `KeyError`."""
    if key not in _REGISTRY:
        raise KeyError(f"Setting '{key}' tidak ada di registry")
    return _EKSPLISIT.get(key, frozenset())


def default_of(key: str) -> Any:
    """KF-T2 (KF-06, standar §2.2) — SATU-SATUNYA nilai cadangan kode untuk kunci registry: bawaannya sendiri.

    Dipakai bila dokumen pengaturan tidak memuat kunci itu, supaya mesin dan layar Pusat Pengaturan selalu menunjuk
    angka yang sama. Wadah (dict/list) dikembalikan sebagai salinan supaya pemanggil tidak mengubah registry."""
    import copy
    return copy.deepcopy(require(key)["default"])


def bawaan_bersarang(jalur: Sequence[str], awalan: str = "") -> Dict[str, Any]:
    """G2-D (4b, 05-A5-1/A5-2) — dokumen bawaan bersarang dari daftar JALUR kunci registry (tanpa nilai): tiap
    `awalan + jalur` dibaca `default_of` lalu ditaruh di `jalur` bertitik. Dipakai `config_service.bawaan_global` dan
    `hr_service.bawaan_hr` supaya bawaan grup & HR hanya ditulis di registry. Kunci tak dikenal → `KeyError`."""
    out: Dict[str, Any] = {}
    for j in jalur:
        node = out
        parts = j.split(".")
        for p in parts[:-1]:
            node = node.setdefault(p, {})
        node[parts[-1]] = default_of(awalan + j)
    return out


def keys() -> List[str]:
    return list(_ORDER)


def groups() -> List[Dict[str, Any]]:
    """Grup + jumlah setting di dalamnya (untuk navigasi Pusat Pengaturan). KF-T4 — tiap sub-judul ikut berjumlah."""
    out = []
    for g in sorted(GROUPS, key=lambda x: x["order"]):
        items = [e for e in all_entries() if e["group"] == g["id"]]
        sections = [{**sec, "count": sum(1 for e in items if e["section"] == sec["id"])} for sec in g["sections"]]
        out.append({**g, "sections": sections, "count": len(items),
                    "active_count": len([e for e in items if e["status"] == "active"])})
    return out


def by_group(group_id: str) -> List[Dict[str, Any]]:
    """Kunci satu kelompok; KF-T4 — id kelompok lama diterjemahkan lewat `GROUP_ALIASES` (seluruh kelompok baru)."""
    gid = resolve_group_id(group_id)[0]
    return [e for e in all_entries() if e["group"] == gid] if gid else []


#: KF-T4 (KF-UX-24) — padanan kata dua arah: mencari salah satu kata = mencari semuanya (hasilnya sama persis).
SEARCH_SYNONYMS: Tuple[Tuple[str, ...], ...] = (
    ("pemasok", "supplier", "vendor"),
    ("cicilan", "angsuran"),
    ("dp", "uang muka"),
    ("terlambat", "telat"),
    ("roll", "gulungan"),
    ("utang", "hutang"),
    ("pt", "entitas", "badan usaha"),
    ("pesanan", "so", "order"),
    ("syarat bayar", "termin", "term"),
)


def _pola_cari(kata: str) -> "Any":
    """Kata pendek (≤ 4 huruf: `pt`, `so`, `dp`, `term`, `roll`) dicocokkan utuh; kata lebih panjang boleh berimbuhan di
    belakang (`pemasoknya`, `supplier_id`)."""
    import re as _re
    akhir = r"(?![a-z0-9])" if len(kata) <= 4 else ""
    return _re.compile(r"(?<![a-z0-9])" + _re.escape(kata) + akhir)


def _varian_cari(term: str) -> List[str]:
    """Bentuk lain `term` menurut `SEARCH_SYNONYMS` ([] bila `term` tidak memuat kata berpadanan)."""
    import re as _re
    varian = [term]
    kena = False
    for grup in SEARCH_SYNONYMS:
        baru: List[str] = []
        for v in varian:
            for kata in grup:
                if _pola_cari(kata).search(v):
                    kena = True
                    for ganti in grup:
                        baru.append(_re.sub(r"(?<![a-z0-9])" + _re.escape(kata) + r"(?![a-z0-9])", ganti, v))
                    break
            else:
                baru.append(v)
        varian = list(dict.fromkeys(baru))[:64]
    return varian if kena else []


def search(term: str) -> List[Dict[str, Any]]:
    """Pencarian awam: cocokkan label, key, help, impact, contoh, nama grup, dan sub-judul (KF-T4); kata berpadanan
    (`SEARCH_SYNONYMS`) dicari dua arah."""
    t = (term or "").strip().lower()
    if not t:
        return all_entries()
    glabel = {g["id"]: g["label"].lower() for g in GROUPS}
    slabel = {(g["id"], x["id"]): x["label"].lower() for g in GROUPS for x in g["sections"]}
    varian = _varian_cari(t)
    pola = [_pola_cari(v) for v in varian]
    hits = []
    for e in all_entries():
        hay = " ".join([e["key"], e["label"], e["help"], e["impact"], e.get("example") or "",
                        glabel.get(e["group"], ""), slabel.get((e["group"], e["section"]), "")]).lower()
        if (any(p.search(hay) for p in pola) if pola else t in hay):
            hits.append(e)
    return hits


# ── Validasi & koersi nilai (dipakai PUT /api/config/values) ─────────────────
VALUE_FORMATS = ("regex", "json_map", "tarif_berjenjang",
                 # KF-T4 — `date`: kosong atau `YYYY-MM-DD` · `multiline`: teks bebas berbaris (kotak multi-baris).
                 "date", "multiline",
                 # PM-T2 — `kode_huruf`: 2–4 huruf besar A–Z (awalan kode bayar, mis. `KN`).
                 "kode_huruf",
                 # G1-B (TAX-S) — `jenis_setor_pajak`: baris {aktif, kode, nama, akun} tabel jenis setor pajak.
                 "jenis_setor_pajak",
                 # G3-E2 (AT-1) — `kategori_aset`: baris tabel kategori aset tetap (metode, umur, residu, tarif).
                 "kategori_aset",
                 # G3-C — `kode_cacat`: baris {code, label} kode cacat kain yang bisa dibaca balik di Lembar Inspect.
                 "kode_cacat")


def _check_format(entry: Dict[str, Any], value: Any) -> Any:
    """FIX-3a (B3b FRM-19) — nilai yang lolos tipe tetapi isinya rusak (regex tak valid, JSON patah) DITOLAK saat disimpan;
    dulu tersimpan lalu `GET /goods-receipts/usage` / OCR galat 500 untuk semua GRN."""
    fmt = entry.get("value_format") or ""
    if fmt == "regex":
        import re as _re
        items = [str(x) for x in value]
        for i, pat in enumerate(items, 1):
            if not pat.strip():
                raise ValueError(f"'{entry['label']}' butir {i} kosong — hapus butir kosong.")
            try:
                _re.compile(pat)
            except _re.error as exc:
                raise ValueError(f"'{entry['label']}' butir {i} bukan pola yang sah ({exc}). Pola: {pat}") from exc
        return items
    if fmt == "json_map":
        import json as _json
        try:
            obj = _json.loads(value) if isinstance(value, str) else value
        except ValueError as exc:
            raise ValueError(f"'{entry['label']}' harus teks JSON yang sah ({exc}).") from exc
        if not isinstance(obj, dict):
            raise ValueError(f"'{entry['label']}' harus objek JSON {{...}}.")
        return value if isinstance(value, str) else _json.dumps(obj)
    if fmt == "tarif_berjenjang":
        return _tarif_berjenjang(entry, value)
    if fmt == "kode_huruf":
        import re as _re
        teks = str(value or "").strip()
        if not _re.fullmatch(r"[A-Z]{2,4}", teks):
            raise ValueError(f"'{entry['label']}' harus 2–4 huruf besar A–Z (mis. KN).")
        return teks
    if fmt == "jenis_setor_pajak":
        return _jenis_setor_pajak(entry, value)
    if fmt == "kategori_aset":
        return _kategori_aset(entry, value)
    if fmt == "kode_cacat":   # G3-C — bentuk kode yang bisa dibaca balik di Lembar Inspect
        from services.kode_cacat import periksa_daftar
        return periksa_daftar(f"'{entry['label']}'", value)
    if fmt == "date":
        import datetime as _dt
        teks = str(value or "").strip()
        if teks:
            try:
                _dt.date.fromisoformat(teks)
            except ValueError as exc:
                raise ValueError(f"'{entry['label']}' harus tanggal (tahun-bulan-tanggal) atau dikosongkan.") from exc
        return teks
    return value


# ── G1-B (TAX-S) — `value_format="jenis_setor_pajak"`: daftar jenis dokumen Setor pajak ────────────────────────────────
def _jenis_setor_pajak(entry: Dict[str, Any], value: Any) -> List[Dict[str, Any]]:
    """Tiap baris = satu jenis setoran: `kode` huruf kecil/angka/garis bawah (2–30, unik), `nama` wajib (≤ 40 huruf,
    unik), `akun` = salah satu pilihan kolom `akun` (kunci Pemetaan Akun `pajak.*`), `aktif` ya/tidak. Daftar kosong
    ditolak (tanpa jenis, dokumen Setor pajak tidak bisa dibuat)."""
    import re as _re
    label = f"'{entry['label']}'"
    if not isinstance(value, list) or not value:
        raise ValueError(f"{label} harus berisi paling sedikit satu jenis setoran.")
    kol = next((c for c in entry.get("columns") or [] if c.get("name") == "akun"), {})
    akun_sah = {str(o["value"]): o.get("label") or o["value"] for o in kol.get("options") or []}
    out: List[Dict[str, Any]] = []
    kode_ada: set = set()
    nama_ada: set = set()
    for i, r in enumerate(value, 1):
        if not isinstance(r, dict):
            raise ValueError(f"{label} baris {i}: isinya tidak sah.")
        kode = str(r.get("kode") or "").strip().lower()
        if not _re.fullmatch(r"[a-z0-9_]{2,30}", kode):
            raise ValueError(f"{label} baris {i}: kode harus 2–30 huruf kecil, angka, atau garis bawah (mis. pph25).")
        nama = str(r.get("nama") or "").strip()
        if not nama or len(nama) > 40:
            raise ValueError(f"{label} baris {i}: nama wajib diisi (paling banyak 40 huruf).")
        akun = str(r.get("akun") or "").strip()
        if akun not in akun_sah:
            raise ValueError(f"{label} baris {i}: akun '{akun}' tidak dikenal. Pilihan: {', '.join(akun_sah.values())}.")
        if kode in kode_ada:
            raise ValueError(f"{label}: kode '{kode}' tertulis dua kali.")
        if nama.lower() in nama_ada:
            raise ValueError(f"{label}: nama '{nama}' tertulis dua kali.")
        kode_ada.add(kode)
        nama_ada.add(nama.lower())
        aktif = r.get("aktif", True)
        if not isinstance(aktif, bool):
            raise ValueError(f"{label} baris {i}: kolom aktif harus Ya atau Tidak.")
        out.append({"aktif": aktif, "kode": kode, "nama": nama, "akun": akun})
    return out


# ── G3-E2 (AT-1) — `value_format="kategori_aset"`: kategori aset tetap per PT ─────────────────────────────────────────
def _angka_baris(label: str, i: int, nama: str, nilai: Any, lo: float, hi: float, bulat: bool = False) -> float:
    if isinstance(nilai, bool):
        raise ValueError(f"{label} baris {i}: {nama} harus angka.")
    try:
        num = float(nilai if nilai not in (None, "") else 0)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{label} baris {i}: {nama} harus angka.") from exc
    if bulat and not float(num).is_integer():
        raise ValueError(f"{label} baris {i}: {nama} harus bilangan bulat.")
    if not lo <= num <= hi:
        raise ValueError(f"{label} baris {i}: {nama} harus {lo:g}–{hi:g}.")
    return int(num) if bulat else num


def _kategori_aset(entry: Dict[str, Any], value: Any) -> List[Dict[str, Any]]:
    """Tiap baris = satu kategori: `nama` wajib unik (≤ 40 huruf), `kelompok` = pilihan kolom (kelompok akun Pemetaan
    Akun), `metode` = pilihan kolom, `masa_bulan` 1–1200, `residu_pct` 0–99,99, `tarif_pct` 0–100 (wajib 1–100 bila
    saldo menurun), `satuan` ≤ 20 huruf, `aktif` ya/tidak. Minimal satu kategori aktif."""
    label = "'Kategori aset tetap'"
    if not isinstance(value, list) or not value:
        raise ValueError(f"{label} harus berisi paling sedikit satu kategori.")
    kol = {c.get("name"): c for c in entry.get("columns") or []}
    pilihan = {n: {str(o["value"]) for o in (kol.get(n) or {}).get("options") or []} for n in ("kelompok", "metode")}
    out: List[Dict[str, Any]] = []
    nama_ada: set = set()
    for i, r in enumerate(value, 1):
        if not isinstance(r, dict):
            raise ValueError(f"{label} baris {i}: isinya tidak sah.")
        nama = str(r.get("nama") or "").strip()
        if not nama or len(nama) > 40:
            raise ValueError(f"{label} baris {i}: nama wajib diisi (paling banyak 40 huruf).")
        if nama.lower() in nama_ada:
            raise ValueError(f"{label}: nama '{nama}' tertulis dua kali.")
        nama_ada.add(nama.lower())
        for n in ("kelompok", "metode"):
            if str(r.get(n) or "") not in pilihan[n]:
                raise ValueError(f"{label} baris {i}: {kol[n]['label'].lower()} '{r.get(n)}' tidak dikenal.")
        masa = _angka_baris(label, i, "masa manfaat (bulan)", r.get("masa_bulan"), 1, 1200, bulat=True)
        residu = _angka_baris(label, i, "nilai sisa (%)", r.get("residu_pct"), 0, 99.99)
        tarif = _angka_baris(label, i, "tarif saldo menurun (%)", r.get("tarif_pct"), 0, 100)
        if r.get("metode") == "declining_balance" and tarif < 1:
            raise ValueError(f"{label} baris {i}: metode saldo menurun wajib bertarif 1–100% per tahun.")
        satuan = str(r.get("satuan") or "").strip()
        if len(satuan) > 20:
            raise ValueError(f"{label} baris {i}: satuan paling banyak 20 huruf.")
        aktif = r.get("aktif", True)
        if not isinstance(aktif, bool):
            raise ValueError(f"{label} baris {i}: kolom aktif harus Ya atau Tidak.")
        out.append({"aktif": aktif, "nama": nama, "kelompok": str(r["kelompok"]), "metode": str(r["metode"]),
                    "masa_bulan": masa, "residu_pct": residu, "tarif_pct": tarif, "satuan": satuan})
    if not any(r["aktif"] for r in out):
        raise ValueError(f"{label}: paling sedikit satu kategori harus aktif.")
    return out


# ── PK-46 — `value_format="tarif_berjenjang"`: tabel tarif berlapis (PPh 21 TER, pasal 17) ─────────────────────────────
def _angka_tarif(label: str, tempat: str, nama: str, nilai: Any) -> float:
    import math
    from core_utils import parse_decimal
    if isinstance(nilai, bool):
        raise ValueError(f"{label} {tempat}: {nama} harus angka.")
    try:
        num = parse_decimal(nilai, 6, default=float("nan"))
    except ValueError as exc:
        raise ValueError(f"{label} {tempat}: {nama} harus angka ({exc}).") from exc
    if not math.isfinite(num):
        raise ValueError(f"{label} {tempat}: {nama} wajib diisi dengan angka.")
    return num


def _ribuan(num: float) -> str:
    return f"{num:,.0f}".replace(",", ".")


def _periksa_jenjang(label: str, baris: List[Tuple[int, Dict[str, Any]]], awalan: str) -> List[Dict[str, Any]]:
    """Satu tabel berlapis: tidak kosong; `batas_atas` naik tegas; TEPAT baris terakhir tanpa batas; tarif 0–100."""
    if not baris:
        raise ValueError(f"{label} {awalan}tidak boleh kosong.")
    out: List[Dict[str, Any]] = []
    sebelumnya: Optional[float] = None
    for pos, (nomor, r) in enumerate(baris, 1):
        tempat = f"{awalan}baris {pos}" + (f" (baris {nomor} di tabel)" if awalan else "")
        terakhir = pos == len(baris)
        mentah = r.get("batas_atas")
        if mentah is None or (isinstance(mentah, str) and not mentah.strip()):
            if not terakhir:
                raise ValueError(f"{label} {tempat}: hanya baris terakhir yang boleh tanpa batas atas.")
            batas = None
        else:
            if terakhir:
                raise ValueError(f"{label} {tempat}: baris terakhir harus tanpa batas atas (kosongkan), supaya "
                                 f"penghasilan di atas batas tertinggi tetap punya tarif.")
            num = _angka_tarif(label, tempat, "batas atas", mentah)
            if num < 0:
                raise ValueError(f"{label} {tempat}: batas atas tidak boleh negatif.")
            if sebelumnya is not None and num <= sebelumnya:
                raise ValueError(f"{label} {tempat}: batas atas {_ribuan(num)} harus lebih besar dari batas baris "
                                 f"sebelumnya ({_ribuan(sebelumnya)}).")
            sebelumnya = num
            batas = int(num) if float(num).is_integer() else num
        tarif = _angka_tarif(label, tempat, "tarif", r.get("tarif_pct"))
        if tarif < 0 or tarif > 100:
            raise ValueError(f"{label} {tempat}: tarif {tarif:g}% di luar 0–100%.")
        out.append({"batas_atas": batas, "tarif_pct": float(tarif)})
    return out


def _tarif_berjenjang(entry: Dict[str, Any], value: Any) -> List[Dict[str, Any]]:
    """Tabel tanpa kolom `kategori` diperiksa utuh; tabel BERKATEGORI (kolom `kategori` berpilihan, mis.
    `hr.pph21.ter_table`) diperiksa per kategori dan SETIAP pilihan kategori wajib ada."""
    label = f"'{entry['label']}'"
    if not isinstance(value, list) or not value:
        raise ValueError(f"{label} harus berupa daftar baris tarif dan tidak boleh kosong.")
    for i, r in enumerate(value, 1):
        if not isinstance(r, dict):
            raise ValueError(f"{label} baris {i}: harus berisi batas atas dan tarif.")
    kol = next((c for c in entry.get("columns") or [] if c.get("name") == "kategori"), None)
    if not kol:
        return _periksa_jenjang(label, list(enumerate(value, 1)), "")
    pilihan = [str(o["value"]) for o in kol.get("options") or []]
    per_kat: Dict[str, List[Tuple[int, Dict[str, Any]]]] = {k: [] for k in pilihan}
    for i, r in enumerate(value, 1):
        k = str(r.get("kategori") or "").strip()
        if k not in per_kat:
            raise ValueError(f"{label} baris {i}: kategori '{k}' tidak dikenal (pilihan: {', '.join(pilihan)}).")
        per_kat[k].append((i, r))
    kosong = [k for k, rows in per_kat.items() if not rows]
    if kosong:
        raise ValueError(f"{label}: kategori {', '.join(kosong)} wajib ada — setiap kategori "
                         f"({', '.join(pilihan)}) harus punya tabel sendiri.")
    out: List[Dict[str, Any]] = []
    for k in pilihan:
        out += [{"kategori": k, **b} for b in _periksa_jenjang(label, per_kat[k], f"kategori {k} ")]
    return out


def coerce(entry: Dict[str, Any], value: Any) -> Any:
    """FIX-3a — tipe dulu (`_coerce_type`), lalu isi (`value_format`); KF-T4 — lalu isi daftar (`items`) dan tabel
    berkelompok (`grouped_list`)."""
    clean = _check_format(entry, _coerce_type(entry, value))
    if entry.get("type") == "list":
        clean = _check_items(entry, clean)
    if entry.get("row_shape") == "grouped_list":
        clean = _check_grouped(entry, clean)
    return clean


# ── KF-T4 (KF-13) — pesan galat simpan memakai LABEL, bukan kunci teknis ─────────────────────────────────────────────
def _nama(entry: Dict[str, Any]) -> str:
    return f"'{entry.get('label') or entry['key']}'"


def _angka_satuan(entry: Dict[str, Any], num: Any) -> str:
    """Angka gaya Indonesia + satuan kunci: "Rp 1.000", "5%", "30 hari"."""
    try:
        n = float(num)
        teks = (f"{n:,.0f}" if n.is_integer() else f"{n:,.2f}".rstrip("0").rstrip("."))
        teks = teks.replace(",", "~").replace(".", ",").replace("~", ".")
    except (TypeError, ValueError):
        teks = str(num)
    unit = (entry.get("unit") or "").strip()
    if unit == "Rp" or entry.get("type") == "money":
        return f"Rp {teks}"
    if unit in ("%", "") and entry.get("type") == "pct":
        return f"{teks}%"
    return f"{teks} {unit}".strip()


def _role_known(rid: str) -> bool:
    try:
        from role_registry import is_role
        return bool(is_role(rid))
    except Exception:   # noqa: BLE001 — registry peran belum termuat: anggap dikenal (server memuatnya saat start)
        return True


def _role_choices() -> str:
    try:
        from role_registry import role_ids, role_label
        return ", ".join(role_label(r) for r in role_ids())
    except Exception:   # noqa: BLE001
        return ""


def _check_items(entry: Dict[str, Any], value: List[Any]) -> List[Any]:
    """Isi daftar: butir sah menurut `items`; tanpa butir kembar; `allocation.priority_order` dimulai `owner`."""
    nama, items = _nama(entry), entry.get("items") or ""
    out: List[Any] = []
    if items == "options":
        allowed = {str(o["value"]): o for o in entry.get("options") or []}
        pilihan = ", ".join(str(o.get("label") or o["value"]) for o in entry.get("options") or [])
        for x in value:
            if str(x) not in allowed:
                raise ValueError(f"{nama}: butir '{x}' tidak dikenal. Pilihan: {pilihan}.")
            out.append(allowed[str(x)]["value"])
    elif items == "roles":
        for x in value:
            rid = str(x or "").strip()
            if not rid or not _role_known(rid):
                raise ValueError(f"{nama}: butir '{x}' tidak dikenal. Pilihan: {_role_choices()}.")
            out.append(rid)
    elif items == "int_asc":
        for x in value:
            try:
                num = float(x)
            except (TypeError, ValueError):
                num = float("nan")
            if isinstance(x, bool) or not num == num or not float(num).is_integer() or num <= 0:
                raise ValueError(f"{nama}: butir '{x}' harus bilangan bulat lebih dari 0.")
            if out and int(num) <= out[-1]:
                raise ValueError(f"{nama}: butir harus makin besar dari kiri ke kanan ('{x}' tidak lebih besar dari "
                                 f"'{out[-1]}').")
            out.append(int(num))
    elif items == "text":
        for x in value:
            teks = str(x if x is not None else "").strip()
            if not teks:
                raise ValueError(f"{nama}: butir kosong — hapus butir kosong.")
            out.append(teks)
    else:
        out = list(value)
    seen: set = set()
    for x in out:
        k = str(x).strip().lower() if isinstance(x, str) else repr(x)
        if k in seen:
            raise ValueError(f"{nama}: butir '{x}' tertulis dua kali.")
        seen.add(k)
    if entry.get("lengkap"):   # G5-fix (M-6) — daftar yang hanya mengatur urutan: tidak ada pilihan yang dibuang
        ada = {str(x) for x in out}
        hilang = [str(o.get("label") or o["value"]) for o in entry.get("options") or [] if str(o["value"]) not in ada]
        if hilang:
            raise ValueError(f"{nama}: daftar ini hanya mengatur urutan, jadi semua pilihan wajib tercantum. Yang belum "
                             f"ada: {', '.join(hilang)}.")
    if entry["key"] == "allocation.priority_order" and out and out[0] != "owner":
        pemilik = next((o.get("label") for o in entry.get("options") or [] if o.get("value") == "owner"), "owner")
        raise ValueError(f"{nama}: '{pemilik}' harus di urutan pertama.")
    return out


def _check_grouped(entry: Dict[str, Any], value: Any) -> Dict[str, Any]:
    """`grouped_list` — `{nilai kolom pertama: [baris]}`: kunci kelompok ada di pilihan kolom pertama; kolom ber-`ref:
    "role"` = id peran yang dikenal; kolom angka ≥ 0."""
    nama = _nama(entry)
    cols = entry.get("columns") or []
    if not isinstance(value, dict):
        raise ValueError(f"{nama} harus dikelompokkan per {cols[0].get('label', 'jenis') if cols else 'jenis'}.")
    first, rest = cols[0], cols[1:]
    allowed = {str(o["value"]): o.get("label") or o["value"] for o in first.get("options") or []}
    out: Dict[str, Any] = {}
    for grp, rows in value.items():
        if allowed and str(grp) not in allowed:
            raise ValueError(f"{nama}: butir '{grp}' tidak dikenal. Pilihan: {', '.join(allowed.values())}.")
        if not isinstance(rows, list):
            raise ValueError(f"{nama} {allowed.get(str(grp), grp)}: harus berupa daftar baris.")
        clean_rows = []
        for n, row in enumerate(rows, 1):
            if not isinstance(row, dict):
                raise ValueError(f"{nama} baris {n}: isinya tidak sah.")
            r = dict(row)
            for c in rest:
                v = r.get(c["name"])
                if c.get("ref") == "role":
                    rid = str(v or "").strip()
                    if not rid or not _role_known(rid):
                        raise ValueError(f"{nama} baris {n}: {c.get('label', 'peran')} '{v}' tidak dikenal. "
                                         f"Pilihan: {_role_choices()}.")
                elif c.get("type") in ("money", "int", "decimal", "pct"):
                    try:
                        num = float(v if v not in (None, "") else 0)
                    except (TypeError, ValueError):
                        num = float("nan")
                    if isinstance(v, bool) or not num == num or num < 0:
                        raise ValueError(f"{nama} baris {n}: {c.get('label', c['name'])} harus angka 0 atau lebih.")
                    r[c["name"]] = int(num) if float(num).is_integer() else num
            clean_rows.append(r)
        out[str(grp)] = clean_rows
    return out


def _coerce_type(entry: Dict[str, Any], value: Any) -> Any:
    """Ubah nilai masukan menjadi tipe yang benar; lempar `ValueError` bila tak sah.

    Pesan error ditulis dalam Bahasa Indonesia agar bisa langsung ditampilkan ke user. KF-T4 — pesan menyebut label
    pengaturan, bukan kunci teknisnya.
    """
    typ = entry["type"]
    nama = _nama(entry)
    if typ == "bool":
        if isinstance(value, bool):
            return value
        if isinstance(value, str) and value.lower() in {"true", "false", "1", "0", "ya", "tidak"}:
            return value.lower() in {"true", "1", "ya"}
        if value in (0, 1):
            return bool(value)
        raise ValueError(f"{nama} harus Ya atau Tidak.")

    if typ in {"int", "duration"}:
        try:
            num = int(round(float(value)))
        except (TypeError, ValueError) as exc:
            raise ValueError(f"{nama} harus angka bulat.") from exc
        return _bounded(entry, num)

    if typ in {"pct", "money", "decimal"}:
        from core_utils import parse_decimal
        try:
            num = parse_decimal(value, 4)
        except ValueError as exc:
            raise ValueError(f"{nama} harus angka ({exc}).") from exc
        if typ == "pct" and (num < 0 or num > 100) and entry.get("max") is None:
            raise ValueError(f"{nama} harus antara 0% dan 100%.")
        return _bounded(entry, num)

    if typ == "enum":
        allowed = [o["value"] for o in entry["options"]]
        if value not in allowed:
            pilihan = ", ".join(str(o.get("label") or o["value"]) for o in entry["options"])
            raise ValueError(f"{nama}: pilihan '{value}' tidak dikenal. Pilihan: {pilihan}.")
        return value

    if typ == "text":
        if not isinstance(value, str):
            raise ValueError(f"{nama} harus teks.")
        return value.strip()

    if typ == "list":
        if not isinstance(value, list):
            raise ValueError(f"{nama} harus berupa daftar.")
        return value

    if typ == "table":
        if not isinstance(value, (dict, list)):
            raise ValueError(f"{nama} harus berupa tabel.")
        return value

    return value


def _bounded(entry: Dict[str, Any], num: float) -> float:
    lo, hi = entry.get("min"), entry.get("max")
    if lo is not None and num < lo:
        raise ValueError(f"{_nama(entry)} paling kecil {_angka_satuan(entry, lo)}.")
    if hi is not None and num > hi:
        raise ValueError(f"{_nama(entry)} paling besar {_angka_satuan(entry, hi)}.")
    return num


def covers(leaf_key: str) -> Optional[Dict[str, Any]]:
    """Entri registry yang "mencakup" sebuah kunci daun.

    Kunci tabel didaftarkan pada level container (mis. `hr.ptkp_table`), sedangkan
    audit memindai daun (`hr.ptkp_table.TK0`). Fungsi ini menjembatani keduanya.
    """
    if leaf_key in _REGISTRY:
        return _REGISTRY[leaf_key]
    parts = leaf_key.split(".")
    for i in range(len(parts) - 1, 0, -1):
        cand = ".".join(parts[:i])
        if cand in _REGISTRY:
            return _REGISTRY[cand]
    return None


# ── Muat katalog (harus di paling bawah: E() sudah terdefinisi) ──────────────
import config_catalog_core  # noqa: E402,F401  (registrasi via side-effect)
import config_catalog_ops   # noqa: E402,F401
import config_catalog_finance  # noqa: E402,F401  (FASE G-1 — amandemen)
import config_catalog_documents  # noqa: E402,F401  (FASE G-4 — relasi dokumen)
import config_catalog_payment  # noqa: E402,F401  (FASE G-2 — rencana pembayaran & denda)
import config_catalog_bank  # noqa: E402,F401  (FASE G-8 — rekonsiliasi bank: skor & titipan)
import config_catalog_case  # noqa: E402,F401  (FASE G-9 — pusat kasus keuangan: SLA & ambang)
import config_catalog_contrabon  # noqa: E402,F401  (FASE G-7 — kontrabon: toleransi 3-way & pengingat)
import config_catalog_interco  # noqa: E402,F401  (FASE G-6 — antar-PT: mode harga, PPN, settlement)
import config_catalog_period  # noqa: E402,F401  (FASE G-5 — unlock periode: jendela & batas mundur)
import config_catalog_ai  # noqa: E402,F401  (Tanya KN F0 — asisten analitik)
import config_catalog_rfid  # noqa: E402,F401  (PREP-H — masa simpan bukti gate RFID)
import config_catalog_retention  # noqa: E402,F401  (FIX-7 — masa simpan log teknis)

import config_catalog_rnd  # noqa: E402,F401  (FASE F — R&D & Desain: lifecycle, sample, kontrak)
import config_catalog_approval_matrix  # noqa: E402,F401  (PS-20/D-14 — penegakan matriks persetujuan divisi)
import config_catalog_kontrol  # noqa: E402,F401  (KF-T6 — kontrol "harus dua orang" per PT)
import config_catalog_nilai  # noqa: E402,F401  (KF-T7 — nilai bisnis yang dulu ditulis mati di kode)
import config_catalog_budget  # noqa: E402,F401  (PK-39 — mode pemeriksaan anggaran)
import config_catalog_insentif  # noqa: E402,F401  (KM-T1 — definisi angka insentif per PT)
import config_catalog_kredit  # noqa: E402,F401  (CR-T3 — gerbang kredit: titik periksa, eksposur, izin kredit)
import config_catalog_tax  # noqa: E402,F401  (G1-B TAX-S — jenis setor pajak & pagar kas manual)
import config_catalog_aset  # noqa: E402,F401  (G3-E2 AT-1 — kategori aset, bulan pertama, penyusutan otomatis)
import config_catalog_tugas  # noqa: E402,F401  (G4-E N5-1 — tugas manual & berulang)
import config_catalog_vendor_biaya  # noqa: E402,F401  (G4-C VB-2 — tagihan biaya vendor non-produk)
import config_catalog_ongkir  # noqa: E402,F401  (G4-A — ongkos kirim ke pelanggan, yang dilihat sopir)
import config_catalog_uang_muka  # noqa: E402,F401  (G5-B — uang muka pemasok: potong otomatis)
import config_catalog_pihak  # noqa: E402,F401  (G6-D — ID pihak di baris jurnal & cek harian buku pembantu)
import config_catalog_pelanggan  # noqa: E402,F401  (PLG-T4 — pelanggan kembar: HP & NPWP)
import config_catalog_kunjungan  # noqa: E402,F401  (G6-D — kunjungan sales: target, jarak, usulan toko; prospek diam)
import config_catalog_ekatalog  # noqa: E402,F401  (G8-A — e-katalog: masa berlaku, batas artikel, batas buka)
import config_catalog_bs  # noqa: E402,F401  (BSK — nilai barang BS: makloon dinilai nol, nilai sesudah turun mutu)
import config_catalog_katalog  # noqa: E402,F401  (VP-1 — satu artikel beberapa pemasok)
