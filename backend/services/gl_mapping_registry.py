"""GL-01 — registri kebutuhan akun (SSOT di kode). Satu baris = satu kebutuhan fitur.

`remap=True`: kebutuhan yang dulu berupa konstanta tetap di gl_service. Baris jurnal otomatis
yang memakai kode bawaan konstanta itu dialihkan ke akun pemetaan (lihat gl_mapping_service).
`remap=False`: kebutuhan khusus fitur, dipanggil eksplisit lewat `account_key`.
"""
from typing import Any, Dict, List

MODULES = [
    ("kas_bank", "Kas & Bank"), ("penjualan", "Penjualan"), ("persediaan", "Persediaan"),
    ("pembelian", "Pembelian"), ("hutang", "Hutang & uang muka pemasok"), ("retur", "Retur"), ("makloon", "Makloon"),
    ("antar_pt", "Antar-PT"), ("sdm", "SDM & Payroll"), ("aset", "Aset Tetap"), ("ekuitas", "Ekuitas & modal"),
    ("pajak", "Pajak"),   # G1-B (TAX-S) — hutang pajak yang turun lewat dokumen Setor pajak
    ("lain", "Lain-lain"),
]
# UAT 24 Okt (audit UI tahap 2) — G1-08: bagan akun (gl_service.ACCOUNT_TYPES) memakai `income` untuk akun 4-xxxx;
# dulu registri menulis `revenue` sehingga kandidat akun pendapatan selalu kosong. `revenue` tetap dikenali sebagai alias.
TYPE_BY_DIGIT = {"1": "asset", "2": "liability", "3": "equity", "4": "income", "5": "expense", "6": "expense"}
TYPE_LABEL = {"asset": "Aset", "liability": "Kewajiban", "equity": "Ekuitas", "income": "Pendapatan",
              "revenue": "Pendapatan", "expense": "Beban"}
TYPE_ALIAS = {"revenue": "income"}


def norm_type(t: Any) -> str:
    """Jenis akun baku (alias lama `revenue` → `income`)."""
    return TYPE_ALIAS.get(t, t) if isinstance(t, str) else ""


# PK-36 (IC-06) — buku pembantu pemilik akun kontrol. Akun kebutuhan ber-`control` hanya berubah lewat dokumennya:
# jurnal manual, reklasifikasi suspense, dan pembalikan manual jurnal otomatis ditolak (`gl_service.assert_no_control_
# accounts`). `label` & `dokumen` = teks pesan penolakan (dokumen pengganti); satu tempat, bukan di tiap pemanggil.
CONTROL_LEDGERS: Dict[str, Dict[str, str]] = {
    "piutang": {"label": "piutang usaha", "dokumen": "Kwitansi, Nota Kredit, atau Kasus Keuangan"},
    "hutang": {"label": "hutang usaha", "dokumen": "Tagihan Pemasok, Retur Beli, atau Kontrabon"},
    "persediaan": {"label": "persediaan",
                   "dokumen": "Penyesuaian Stok, Stock Opname, atau Biaya Masuk (Landed Cost)"},
    "antar_pt": {"label": "antar-PT", "dokumen": "dokumen Antar-PT (transaksi, pelunasan, atau retur)"},
    # Kas & Bank 4 (C8, §7.9.6) — uang muka ke pemasok: lahir dari kelebihan bayar / kasus "lebih bayar pemasok", turun
    # lewat potongan kontrabon atau pengembalian dana kasus; reklas pindah saldo per PT adalah posting sistem.
    "uang_muka_pemasok": {"label": "uang muka pemasok", "dokumen": "Kasus Keuangan atau Kontrabon"},
    # G4-C (VB-2, F1) — hutang ke vendor non-produk: lahir dari tagihan biaya, turun lewat bayar / kontrabon / batal.
    "hutang_biaya": {"label": "hutang biaya", "dokumen": "Tagihan Biaya atau Kontrabon"},
    # G5-B (VB-4, keputusan pemilik F5 + M20) — uang muka & jaminan ke vendor non-produk: lahir dari Uang Muka Pemasok
    # (UMP) dan lebih bayar tagihan biaya, turun lewat potongan tagihan/kontrabon, pengembalian, dan jaminan hangus.
    "uang_muka_vendor_biaya": {"label": "uang muka & jaminan vendor biaya",
                               "dokumen": "Uang Muka Pemasok (UMP) atau Tagihan Biaya"},
    # G6-A (MK-1; laporan 15 N9-03) — nilai barang di mitra makloon (roll `subcon` + jasa murni tertunda) hanya berubah
    # lewat Order Makloon; direkonsiliasi `makloon_rekon_service` + butir tutup buku `wip_makloon_cocok`.
    "wip_makloon": {"label": "WIP makloon (barang di mitra)",
                    "dokumen": "Order Makloon (kirim bahan, terima hasil, klaim, susut)"},
    # G6-A (MK-1) — barang/jasa diterima belum ditagih: lahir dari penerimaan PO / hasil jasa makloon, turun lewat
    # tagihan pemasok, cocokkan faktur makloon, retur, atau kliring GR/IR.
    "gr_ir": {"label": "barang/jasa diterima belum ditagih (GR/IR)",
              "dokumen": "Penerimaan Barang, Tagihan Pemasok, Cocokkan Faktur Makloon, atau Kliring GR/IR"},
    # G6-D T5 (kartu pihak Bagian 4, E8; rancangan §6, §13 butir 16) — buku pembantu per pelanggan yang dicek harian:
    # titipan/uang muka pelanggan, saldo kredit pelanggan, piutang denda. Koreksi lewat dokumennya.
    "titipan_pelanggan": {"label": "titipan pelanggan",
                          "dokumen": "Kwitansi, Keputusan Selisih Bayar, atau Kasus Keuangan"},
    "saldo_kredit": {"label": "saldo kredit pelanggan",
                     "dokumen": "Retur Penjualan, Nota Kredit, atau Penyesuaian Saldo Kredit"},
    "piutang_denda": {"label": "piutang denda", "dokumen": "Nota Denda"},
}
# RQC (retur QC dua tahap, spec §6.3, P10) — barang retur qc2 yang sudah dinota-kredit tetapi belum tiba di gudang KN.
# Buku pembantu = `return_transit_values` (modul retur pemiliknya): naik lewat nota kredit, turun saat roll tiba / ditandai
# hilang. Jurnal manual ke akun ini ditolak.
CONTROL_LEDGERS["persediaan_retur_perjalanan"] = {"label": "persediaan retur dalam perjalanan",
                                                  "dokumen": "Retur Penjualan"}


#: G6-D (kartu pihak Bagian 4, E8) — jenis pihak yang bisa dicap pada baris jurnal akun pihak (`party_type`). Mitra makloon
#: = `pemasok` (id dari `makloons`, sama dengan `vendor_bills.supplier_id` tagihan jasanya).
PARTY_TYPES = ("pelanggan", "pemasok", "karyawan")


def _e(key, default, label, used_when, dr_cr, used_by, remap=True, types=None, required=True, control="",
       tolak_kontrol=False, ikut="", party=(), party_wajib=False):
    assert not control or control in CONTROL_LEDGERS, f"buku pembantu tidak dikenal: {control}"
    assert set(party) <= set(PARTY_TYPES), f"jenis pihak tidak dikenal: {party}"
    assert party or not party_wajib, "akun pihak wajib harus menyebut jenis pihaknya"
    return {"key": key, "module": key.split(".")[0], "default": default, "label": label,
            # G6-D — akun pihak: baris jurnalnya membawa ID pihak (`gl_mapping_service.party_accounts`). `party_wajib`:
            # baris tanpa pihak dihitung cek harian dan ditolak bila `gl.pihak_wajib_akun_kontrol` = tolak; opsional =
            # dicap bila pemeta menemukan pihaknya saja.
            "party": tuple(party), "party_wajib": bool(party_wajib),
            # G3-E2 (AT-1) — `ikut`: tanpa pemetaan PT/grup, kebutuhan ini memakai akun kebutuhan lain (mis. akumulasi
            # kelompok Kendaraan → akumulasi penyusutan umum), bukan bawaan registrinya (`gl_mapping_service.resolve`).
            "ikut": ikut,
            "used_when": used_when, "example": dr_cr, "used_by": list(used_by), "remap": remap,
            "allowed_types": list(types or [TYPE_BY_DIGIT[default[0]]]), "required": required,
            "control": control,   # PK-36 — id buku pembantu pemilik akun ini; "" = bukan akun kontrol
            # G1-B (putaran 1, I-2; `02` §1 P10) — kebutuhan milik modul yang BUKAN pemilik buku pembantu mana pun:
            # pemetaan ke akun kontrol ditolak saat disimpan (`gl_mapping_service.set_mapping`).
            "tolak_kontrol": bool(tolak_kontrol)}


ENTRIES: List[Dict[str, Any]] = [
    _e("kas_bank.kas_besar", "1-1100", "Kas besar / bank utama", "uang masuk/keluar kas besar bila rekening tidak dipilih",
       ("Kas besar", "Piutang"), ["Kas & Bank", "Kwitansi AR", "Pembayaran supplier"]),
    _e("kas_bank.kas_kecil", "1-1110", "Kas kecil", "transaksi kas kecil",
       ("Beban", "Kas kecil"), ["Kas kecil", "PD/LPJ"]),
    # Kas & Bank 3 (C1) — jenis kas ketiga `kas_kasir`: uang tunai yang diterima kasir dari pelanggan, akun sendiri
    # (dipisah dari kas kecil). Dipetakan per PT seperti kas kecil (`gl_service.akun_kas` mode lama).
    _e("kas_bank.kas_kasir", "1-1105", "Kas kasir", "transaksi rekening kas kasir (tunai dari pelanggan)",
       ("Kas kasir", "Piutang"), ["Kas & Bank", "Kwitansi AR"]),
    _e("kas_bank.kas_transit", "1-1150", "Dana dalam perjalanan", "pindah-buku antar rekening sendiri",
       ("Dana transit", "Bank asal"), ["Pindah buku bank"]),
    _e("kas_bank.beban_bank", "6-8000", "Beban administrasi bank", "biaya admin/transfer dipotong bank",
       ("Beban bank", "Bank"), ["Rekonsiliasi bank"]),
    _e("kas_bank.titipan_dana", "2-1950", "Titipan dana belum teridentifikasi", "dana masuk yang belum dikenali",
       ("Bank", "Titipan dana"), ["Rekonsiliasi bank"]),
    # KF-T2 (KP-30) — dulu kunci Pusat Pengaturan `bank.interest_account_code` (bawaan 4-9000). `remap=False`: kode
    # bawaannya sama dengan `penjualan.pendapatan_lain`, jadi dipanggil eksplisit (`account_for`) oleh rekonsiliasi bank.
    _e("kas_bank.pendapatan_bunga", "4-9000", "Pendapatan bunga / jasa giro",
       "bunga atau jasa giro yang masuk sendiri ke rekening", ("Bank", "Pendapatan bunga"), ["Rekonsiliasi bank"],
       remap=False),
    # G6-D — akun pihak OPSIONAL: 1-1400 memuat PD karyawan, uang muka pemasok PT yang belum pindah saldo (Kas & Bank 4),
    # dan biaya dibayar dimuka (tanpa pihak) — dicap bila pemeta menemukan pihaknya, tidak dihitung "tanpa pihak".
    _e("kas_bank.uang_muka_karyawan", "1-1400", "Uang muka & biaya dibayar dimuka", "pengajuan dana (PD) kas kecil",
       ("Uang muka", "Kas"), ["PD/LPJ"], party=("pemasok", "karyawan")),
    _e("kas_bank.hutang_reimburse", "2-1650", "Hutang reimburse karyawan", "LPJ melebihi uang muka",
       ("Beban", "Hutang reimburse"), ["PD/LPJ"], party=("karyawan",)),
    _e("kas_bank.piutang_karyawan", "1-1280", "Piutang titipan karyawan", "uang perusahaan dipegang karyawan",
       ("Piutang karyawan", "Kas"), ["Kas & Bank"]),
    # Kas & Bank 3 (C3) — opname kas: selisih yang disetujui orang kedua. Satu akun dua arah (lebih: Dr kas / Cr
    # selisih; kurang: Dr selisih / Cr kas), boleh dipetakan ke akun beban atau pendapatan lain-lain. Kekurangan karena
    # orang = piutang karyawan sendiri (terpisah dari 1-1280 titipan).
    _e("kas_bank.selisih_kas", "6-9200", "Selisih kas", "selisih opname kas disetujui (lebih atau kurang)",
       ("Kas", "Selisih kas"), ["Opname kas"], types=["expense", "income"]),
    _e("kas_bank.piutang_kurang_kas", "1-1290", "Piutang karyawan kekurangan kas",
       "kekurangan opname kas dibebankan ke karyawan", ("Piutang karyawan", "Kas"), ["Opname kas"],
       party=("karyawan",)),
    _e("penjualan.piutang", "1-1200", "Piutang usaha", "penjualan kredit & penagihan",
       ("Piutang", "Pendapatan"), ["Penjualan", "Kwitansi AR", "Aging"], control="piutang",
       party=("pelanggan",), party_wajib=True),
    _e("penjualan.pendapatan", "4-1000", "Pendapatan penjualan", "barang dikirim ke pelanggan",
       ("Piutang", "Pendapatan"), ["Penjualan", "Surat Jalan"]),
    _e("penjualan.ppn_keluaran", "2-1200", "PPN keluaran", "penjualan ber-PPN",
       ("Piutang", "PPN keluaran"), ["Penjualan", "Faktur pajak"]),
    _e("penjualan.uang_muka_pelanggan", "2-1400", "Uang muka pelanggan", "DP / kelebihan bayar pelanggan",
       ("Kas", "Uang muka pelanggan"), ["Kwitansi AR"], control="titipan_pelanggan",
       party=("pelanggan",), party_wajib=True),
    _e("penjualan.piutang_denda", "1-1270", "Piutang denda pelanggan", "denda keterlambatan dibebankan",
       ("Piutang denda", "Pendapatan denda"), ["Denda"], control="piutang_denda", party=("pelanggan",),
       party_wajib=True),
    _e("penjualan.pendapatan_denda", "4-9300", "Pendapatan denda", "denda keterlambatan dibebankan",
       ("Piutang denda", "Pendapatan denda"), ["Denda"]),
    _e("penjualan.selisih_bayar", "6-9100", "Beban selisih pembayaran", "kurang bayar kecil dihapus",
       ("Beban selisih", "Piutang"), ["Kwitansi AR"]),
    _e("penjualan.beban_insentif", "6-5000", "Beban insentif sales", "akrual insentif penjualan",
       ("Beban insentif", "Hutang insentif"), ["Insentif"]),
    _e("penjualan.hutang_insentif", "2-1500", "Hutang insentif sales", "akrual insentif penjualan",
       ("Beban insentif", "Hutang insentif"), ["Insentif"]),
    _e("penjualan.pendapatan_lain", "4-9000", "Pendapatan lain-lain", "pendapatan di luar penjualan",
       ("Kas", "Pendapatan lain"), ["Kas & Bank"]),
    _e("penjualan.beban_pemasaran", "6-4700", "Beban pemasaran", "realisasi biaya kampanye",
       ("Beban pemasaran", "Kas"), ["Marketing"]),
    _e("persediaan.persediaan", "1-1300", "Persediaan barang", "barang masuk/keluar gudang",
       ("Persediaan", "Barang diterima belum ditagih"), ["Penerimaan", "HPP", "Opname"], control="persediaan"),
    _e("persediaan.transit_antar_pt", "1-1310", "Persediaan dalam perjalanan antar-PT", "transfer antar-PT dikirim",
       ("Persediaan transit", "Persediaan"), ["Transfer antar-PT"]),
    # G6-B R2 (putusan lead (a)(ii)) — juga porsi nilai penutup langkah makloon per kiriman untuk roll yang sudah terjual.
    _e("persediaan.hpp", "5-1000", "Harga pokok penjualan", "barang terjual dikirim",
       ("HPP", "Persediaan"), ["Surat Jalan", "Tutup langkah makloon per kiriman"]),
    _e("persediaan.penghapusan", "5-9500", "Beban penghapusan persediaan", "stok rusak/BS dibuang",
       ("Beban penghapusan", "Persediaan"), ["Disposisi retur", "Opname"]),
    _e("persediaan.saldo_awal", "3-2900", "Ekuitas saldo awal persediaan", "impor stok awal",
       ("Persediaan", "Ekuitas saldo awal"), ["Stok awal"]),
    _e("persediaan.overhead_diserap", "5-1100", "Overhead produksi diserap", "kapitalisasi overhead ke persediaan",
       ("Persediaan", "Overhead diserap"), ["Produksi"]),
    _e("persediaan.beban_rnd", "6-7000", "Beban sample & pengembangan", "bahan sample keluar gudang",
       ("Beban R&D", "Persediaan"), ["R&D Sample"]),
    _e("pembelian.hutang", "2-1100", "Hutang usaha", "tagihan supplier",
       ("Barang diterima belum ditagih", "Hutang"), ["Tagihan supplier", "Pembayaran supplier"], control="hutang",
       party=("pemasok",), party_wajib=True),
    # Kas & Bank 4 (C8) — uang muka ke pemasok, akun sendiri (dulu satu akun 1-1400 bersama uang muka karyawan). Dibaca
    # hanya lewat pembantu `gl_service.akun_uang_muka_pemasok`, dan baru dipakai sesudah PT memindah saldo uang muka
    # pemasoknya (penanda `supplier_advance_mode`); sebelum itu jalur pemasok PT tetap 1-1400. Akun kontrol (PK-36).
    _e("hutang.uang_muka_pemasok", "1-1410", "Uang muka pemasok",
       "kelebihan bayar / uang muka ke pemasok, sesudah PT memindah saldo uang muka pemasoknya",
       ("Uang muka pemasok", "Kas"), ["Pembayaran supplier", "Selisih bayar", "Kasus keuangan", "Kontrabon"],
       control="uang_muka_pemasok", party=("pemasok",), party_wajib=True),
    # G4-C (VB-2, keputusan pemilik F1 "akun terpisah") — Hutang Biaya: hutang ke vendor non-produk (tagihan biaya tanpa
    # PO), terpisah dari Hutang Usaha. Dibaca hanya lewat `gl_service.akun_hutang_dokumen` (potret `ap_ledger` dokumen).
    # `remap=True`: baris 2-1120 dialihkan ke pemetaan PT. Akun kontrol (PK-36): jurnal manual ke akun ini ditolak.
    _e("hutang.biaya", "2-1120", "Hutang biaya (vendor non-produk)", "tagihan biaya vendor non-produk",
       ("Beban", "Hutang biaya"), ["Tagihan biaya", "Pembayaran vendor biaya", "Kontrabon"], control="hutang_biaya",
       party=("pemasok",), party_wajib=True),
    # G5-B (VB-4; rancangan vendor biaya §5.2, keputusan pemilik F5 "akun terpisah dari uang muka pemasok produk" + M20
    # "satu akun untuk uang muka dan jaminan") — uang muka & jaminan ke vendor non-produk. Dibaca hanya lewat pembantu
    # `gl_service.akun_uang_muka_vendor(PT, "biaya")`. `remap=True`: baris 1-1420 dialihkan ke pemetaan PT. Akun kontrol.
    _e("hutang.uang_muka_vendor_biaya", "1-1420", "Uang muka & jaminan vendor biaya",
       "uang muka / jaminan ke vendor non-produk, lebih bayar tagihan biaya",
       ("Uang muka & jaminan vendor biaya", "Kas"), ["Uang muka pemasok", "Tagihan biaya", "Kontrabon"],
       control="uang_muka_vendor_biaya", party=("pemasok",), party_wajib=True),
    _e("pembelian.gr_ir", "2-1150", "Barang diterima belum ditagih (GR/IR)", "barang PO diterima gudang",
       ("Persediaan", "Barang diterima belum ditagih"), ["Penerimaan PO", "Tagihan supplier"],
       control="gr_ir"),   # G6-A (MK-1) — akun kontrol

    _e("pembelian.ppn_masukan", "1-1500", "PPN masukan", "tagihan supplier ber-PPN",
       ("PPN masukan", "Hutang"), ["Tagihan supplier", "Pajak masukan"]),
    # PK-28 (IV-03) — bawaan KOSONG: akunnya keputusan pemilik (titik henti H4). Selama kosong, selisih harga faktur
    # tetap di GR/IR (perilaku lama) dan kliring GR/IR ditolak; dipanggil eksplisit (`account_key`), bukan dialihkan.
    _e("pembelian.selisih_harga", "", "Selisih harga pembelian",
       "harga faktur pemasok berbeda dari harga PO, atau sisa GR/IR dikliring",
       ("Barang diterima belum ditagih", "Selisih harga pembelian"), ["Tagihan supplier", "Kliring GR/IR"],
       remap=False, types=["expense", "income"], required=True),
    _e("pembelian.landed_cost", "5-9000", "Biaya masuk pembelian (angkut/bea)", "biaya angkut/bea pembelian",
       ("Biaya masuk", "Hutang"), ["Landed cost"]),
    _e("pembelian.beban_operasional", "6-4000", "Beban operasional", "pengeluaran operasional umum",
       ("Beban operasional", "Kas"), ["Kas & Bank"]),
    _e("retur.store_credit", "2-1450", "Saldo kredit pelanggan", "retur diselesaikan sebagai saldo kredit pelanggan",
       ("Retur penjualan", "Saldo kredit"), ["Retur penjualan"], control="saldo_kredit", party=("pelanggan",),
       party_wajib=True),
    _e("retur.ongkir_perusahaan", "6-4500", "Beban ongkir retur (ditanggung perusahaan)",
       "ongkir retur/QC/kirim pengganti ditanggung perusahaan", ("Beban ongkir", "Kas/Bank/Hutang ekspedisi"),
       ["Biaya logistik retur"], remap=False),
    # G1-fix (U-M2) — `tolak_kontrol`: akun kontrol ditolak saat pemetaan DISIMPAN (dulu baru saat dipakai, G1-A M22).
    _e("retur.ongkir_pembayaran", "1-1110", "Lawan ongkir bawaan (bila Finance tidak memilih)",
       "dipakai bila akun pembayaran ongkir tidak dipilih", ("Beban ongkir", "Kas kecil"),
       ["Biaya logistik retur"], remap=False, types=["asset", "liability"], tolak_kontrol=True),
    _e("retur.ongkir_piutang_customer", "1-1200", "Piutang ongkir ke pelanggan",
       "ongkir armada KN ditagih terpisah ke pelanggan", ("Piutang", "Pendapatan ongkir"),
       ["Biaya logistik retur"], remap=False),
    _e("retur.ongkir_pendapatan", "4-9000", "Pendapatan penggantian ongkir",
       "ongkir armada KN ditagih ke pelanggan", ("Piutang", "Pendapatan ongkir"),
       ["Biaya logistik retur"], remap=False),
    _e("retur.ongkir_ppn_masukan", "1-1500", "PPN masukan atas ongkir",
       "bila pengaturan PPN ongkir aktif dan ekspedisi PKP", ("PPN masukan", "Kas/Bank"),
       ["Biaya logistik retur"], remap=False),
    _e("retur.cutloss_dibuang", "5-9500", "Beban potongan cacat (cutloss) dibuang",
       "potongan cacat cutloss diputuskan dibuang", ("Beban penghapusan", "Persediaan"),
       ["Cutloss retur"], remap=False),
    _e("retur.cutloss_bs", "1-1300", "Persediaan potongan BS (cutloss)",
       "potongan cacat cutloss masuk stok BS", ("Persediaan BS", "Persediaan"),
       ["Cutloss retur"], remap=False),
    # PK-27 (IV-06) — bawaan KOSONG: akunnya keputusan pemilik (titik henti H4). Selama kosong, jurnal retur beli tetap
    # mengkredit persediaan sebesar nilai nota (perilaku lama) dan selisihnya hanya tercatat di dokumen retur.
    _e("retur.selisih_retur_beli", "", "Selisih nilai retur beli",
       "nilai nota debit pemasok berbeda dari nilai buku roll yang diretur",
       ("Selisih nilai retur beli", "Persediaan"),
       ["Retur beli"], remap=False, types=["expense", "income"], required=True),
    _e("makloon.wip_subcon", "1-1350", "Persediaan dalam proses makloon", "bahan dikirim ke mitra makloon",
       ("WIP makloon", "Persediaan"), ["Makloon"], control="wip_makloon"),   # G6-A (MK-1) — akun kontrol
    _e("makloon.piutang_klaim", "1-1260", "Piutang klaim mitra makloon", "klaim susut/ganti rugi mitra",
       ("Piutang klaim", "Pendapatan klaim"), ["Makloon"]),
    _e("makloon.pendapatan_klaim", "4-9200", "Pendapatan klaim makloon", "klaim susut/ganti rugi mitra",
       ("Piutang klaim", "Pendapatan klaim"), ["Makloon"]),
    _e("makloon.jasa_tak_terserap", "5-1200", "Jasa makloon tak terserap", "jasa murni yang tak menempel ke kain",
       ("Jasa tak terserap", "Hutang"), ["Makloon"]),
    # G6-B (MK-2; keputusan O9-2 b) — selisih faktur mitra vs nilai jasa yang diterima: bagian kain yang masih ada menambah
    # / mengurangi nilai roll (1-1300 / 1-1350); bagian hasil yang SUDAH keluar (terjual, dipakai langkah berikut) ke akun
    # ini. Bawaan KOSONG (titik henti H4: akunnya tidak disebut keputusan pemilik). Selama kosong, selisih yang punya
    # bagian keluar ditolak dengan pesan "belum dipetakan" (`makloon_ap_service.akun_wajib`). `required=False`: PT tanpa
    # makloon tidak dianggap belum siap.
    _e("makloon.selisih_harga_jasa", "", "Selisih harga jasa makloon",
       "faktur mitra makloon berbeda dari nilai jasa yang diterima, untuk bagian hasil yang sudah keluar",
       ("Selisih harga jasa", "Hutang"), ["Makloon", "Cocokkan faktur jasa"], remap=False,
       types=["expense", "income"], required=False),
    # G6-B (MK-2; keputusan O9-5 "beban kerugian, bisa diubah per PT") — susut di atas toleransi yang diterima tanpa klaim
    # (pengaturan `makloon.susut_di_atas_toleransi` = ke beban). Bawaan KOSONG (H4); selama kosong keputusan "terima
    # dengan catatan" pada PT ber-pengaturan ke beban ditolak dengan pesan jelas.
    _e("makloon.beban_susut_abnormal", "", "Beban susut makloon di atas toleransi",
       "susut hasil makloon di atas toleransi yang diterima tanpa klaim dibebankan",
       ("Beban susut di atas toleransi", "Persediaan"), ["Makloon", "Klaim selisih"], remap=False,
       types=["expense"], required=False),
    _e("antar_pt.piutang_ic", "1-1250", "Piutang antar-PT", "penjualan/transfer antar-PT",
       ("Piutang antar-PT", "Pendapatan"), ["Transaksi antar-PT"], control="antar_pt"),
    _e("antar_pt.utang_ic", "2-1250", "Utang antar-PT", "pembelian/transfer antar-PT",
       ("Persediaan", "Utang antar-PT"), ["Transaksi antar-PT"], control="antar_pt"),
    _e("sdm.beban_gaji", "6-1000", "Beban gaji & upah", "payroll diposting",
       ("Beban gaji", "Hutang gaji"), ["Payroll"]),
    _e("sdm.beban_bpjs", "6-1100", "Beban BPJS perusahaan", "payroll diposting",
       ("Beban BPJS", "Hutang BPJS"), ["Payroll"]),
    # PY-T4 (PY-11) — bayar gaji = kas keluar berlawan akun ini (Dr hutang gaji / Cr kas rekening berperuntukan Gaji).
    _e("sdm.hutang_gaji", "2-1600", "Hutang gaji", "payroll diposting & dibayar",
       ("Beban gaji", "Hutang gaji"), ["Payroll", "Setoran & Pajak"]),
    _e("sdm.hutang_bpjs", "2-1700", "Hutang BPJS", "payroll diposting; setoran BPJS",
       ("Beban BPJS", "Hutang BPJS"), ["Payroll", "Setoran & Pajak"]),
    # PK-22 (FY-07) — PPh 21 yang dipotong dari gaji; turun lewat setoran kewajiban (Dr hutang / Cr kas).
    _e("sdm.hutang_pph21", "2-1800", "Hutang PPh 21", "payroll diposting; setoran PPh 21",
       ("Beban gaji", "Hutang PPh 21"), ["Payroll", "Setoran & Pajak"]),
    _e("aset.akumulasi_penyusutan", "1-2900", "Akumulasi penyusutan", "penyusutan bulanan aset tetap",
       ("Beban penyusutan", "Akumulasi penyusutan"), ["Aset tetap"]),
    _e("aset.beban_penyusutan", "6-6000", "Beban penyusutan", "penyusutan bulanan aset tetap",
       ("Beban penyusutan", "Akumulasi penyusutan"), ["Aset tetap"]),
    _e("aset.laba_pelepasan", "4-9100", "Laba pelepasan aset", "aset dijual di atas nilai buku",
       ("Kas", "Laba pelepasan"), ["Aset tetap"]),
    _e("aset.rugi_pelepasan", "6-9500", "Rugi pelepasan aset", "aset dijual di bawah nilai buku",
       ("Rugi pelepasan", "Aset"), ["Aset tetap"]),
    # PK-23 (FY-03) — lawan perolehan aset menurut sumber dananya. `remap=False` (kode bawaannya sama dengan
    # `pembelian.hutang` / `persediaan.saldo_awal`, jadi dipanggil eksplisit) dan `required=False`: pilihan sumber dana
    # di form aset baru HIDUP sesudah pemetaan ini DISIMPAN orang (PT atau global) — bawaan registri hanya usulan
    # (titik henti H4: akunnya keputusan pemilik).
    # G1-A (09-CC-02, M22, perbaikan putaran 1) — usulan bawaan dulu 2-1100 Hutang Usaha, akun kontrol yang kini pasti
    # ditolak (`fixed_asset_service.FUNDING_CONTROL`). Bawaan kosong: akunnya keputusan pemilik (H4), tidak ditebak.
    # G1-fix (U-M2) — `tolak_kontrol`: akun kontrol ditolak saat pemetaan DISIMPAN (penanda generik G1-B), bukan baru saat
    # aset dibuat; pemetaan lama yang sudah menunjuk akun kontrol tetap ditolak saat dipakai (`FUNDING_CONTROL`).
    _e("aset.sumber_hutang", "", "Lawan perolehan aset yang dibeli secara hutang",
       "aset tetap dibeli secara hutang (pilihan di form aset aktif sesudah pemetaan ini disimpan; bukan akun kontrol)",
       ("Aset tetap", "Hutang"), ["Aset tetap"], remap=False, types=["liability"], required=False, tolak_kontrol=True),
    # G6-C (AT-2) — akun yang TIDAK disebut keputusan pemilik (titik henti H4): bawaan kosong; fiturnya menolak dengan
    # pesan "belum ditetapkan di Pemetaan Akun" sampai Finance memetakan. `tolak_kontrol` (P10): modul aset bukan pemilik
    # buku pembantu piutang/hutang usaha.
    #  * aset dalam penyelesaian — baris tagihan biaya "aset dalam penyelesaian" (Dr) dan penyelesaiannya (Cr);
    #  * piutang pelepasan aset — pelepasan aset yang dijual secara piutang (Dr) dan pelunasannya (Cr).
    _e("aset.dalam_penyelesaian", "", "Aset dalam penyelesaian",
       "tagihan biaya untuk aset yang belum selesai dibangun/dipasang; diselesaikan menjadi aset tetap",
       ("Aset dalam penyelesaian", "Hutang biaya"), ["Aset tetap", "Tagihan biaya"], remap=False, types=["asset"],
       required=False, tolak_kontrol=True),
    _e("aset.piutang_pelepasan", "", "Piutang pelepasan aset",
       "aset tetap dijual secara piutang (belum dibayar pembeli); turun saat pelunasan diterima",
       ("Piutang pelepasan aset", "Aset tetap"), ["Aset tetap"], remap=False, types=["asset"], required=False,
       tolak_kontrol=True),
    _e("aset.sumber_saldo_awal", "3-2900", "Lawan aset lama yang dicatat sebagai saldo awal",
       "aset lama dicatat sebagai saldo awal (pilihan di form aset aktif sesudah pemetaan ini disimpan)",
       ("Aset tetap", "Ekuitas saldo awal"), ["Aset tetap"], remap=False, required=False),
    # G1-B (TAX-S, 14-RB-04) — setor pajak: Dr hutang pajak jenisnya / Cr kas-bank (`services/tax_remittance_service.py`).
    # Bawaan KOSONG (titik henti H4: akunnya keputusan Finance/pemilik, tidak ditebak). Selama kosong, posting setoran
    # jenis itu DITOLAK dengan pesan "belum diatur". `remap=False`: dipanggil eksplisit lewat `account_for`.
    # `required=False` (pola `aset.sumber_hutang`): PT yang tidak menyetor jenis itu tidak dianggap belum siap. Jenis
    # setoran (pengaturan `tax.setor_pajak_jenis`) menunjuk salah satu kunci ini; jenis tambahan memakai
    # `pajak.hutang_lain`.
    _e("pajak.hutang_ppn", "", "Hutang PPN (setor PPN)", "setor PPN masa pajak lewat dokumen Setor pajak",
       ("Hutang PPN", "Kas/Bank"), ["Setor pajak"], remap=False, types=["liability"], required=False,
       tolak_kontrol=True),
    _e("pajak.hutang_pph23", "", "Hutang PPh 23 (setor PPh 23)", "setor PPh 23 yang dipotong dari pemasok/mitra",
       ("Hutang PPh 23", "Kas/Bank"), ["Setor pajak"], remap=False, types=["liability"], required=False,
       tolak_kontrol=True),
    _e("pajak.hutang_pph4_2", "", "Hutang PPh 4(2) (setor PPh final)", "setor PPh 4 ayat 2 (final) masa pajak",
       ("Hutang PPh 4(2)", "Kas/Bank"), ["Setor pajak"], remap=False, types=["liability"], required=False,
       tolak_kontrol=True),
    _e("pajak.hutang_lain", "", "Hutang pajak lainnya (setor jenis tambahan)",
       "setor pajak jenis tambahan yang didaftarkan di pengaturan jenis setor pajak",
       ("Hutang pajak lainnya", "Kas/Bank"), ["Setor pajak"], remap=False, types=["liability"], required=False,
       tolak_kontrol=True),
    # G1-A (FIX-14, 14-KK-03) — kas manual KELUAR kategori Prive (uang perusahaan diambil pemilik). Bawaan KOSONG: akun
    # prive tidak disebut keputusan pemilik (titik henti H4); selama kosong kas Prive ditolak
    # (`cash_ledger.periksa_kategori_arah`). Dipanggil eksplisit, bukan dialihkan.
    _e("ekuitas.prive", "", "Prive (diambil pemilik)",
       "kas manual keluar berkategori Prive: uang perusahaan diambil pemilik",
       ("Prive", "Kas"), ["Kas & Bank"], remap=False, types=["equity"], required=False),
    _e("lain.suspense", "1-9999", "Akun penampung (suspense)", "posting yang belum jelas akunnya",
       ("Suspense", "Kas"), ["Posting gagal", "Reklas suspense"]),
]

#: G3-E2 (AT-1, keputusan O6-1) — kelompok akun aset tetap. Kategori aset (pengaturan `aset.kategori`, per PT) menunjuk
#: satu kelompok; akun aset/akumulasi/beban kelompok itu diatur di Pemetaan Akun. Bawaan akun aset = kode kategori yang
#: dulu tertanam di `fixed_asset_service.CATEGORY_ACCOUNT`; akumulasi & beban tanpa pemetaan = ikut akun umum
#: (`aset.akumulasi_penyusutan` / `aset.beban_penyusutan`), persis perilaku sebelum G3-E2. `remap=False`: dipanggil
#: eksplisit saat aset dibuat (akun dipotret ke aset), tidak mengalihkan baris jurnal lain.
ASSET_GROUPS = (("peralatan_mesin", "Peralatan & mesin", "1-2100"), ("kendaraan", "Kendaraan", "1-2200"),
                ("inventaris", "Inventaris & perabot kantor", "1-2300"), ("bangunan", "Bangunan", "1-2400"))
ASSET_GROUP_LABEL = {g: lbl for g, lbl, _ in ASSET_GROUPS}
for _g, _lbl, _kode in ASSET_GROUPS:
    ENTRIES += [
        _e(f"aset.akun.{_g}", _kode, f"Akun aset tetap — {_lbl}", f"aset kategori kelompok {_lbl} dibeli/dicatat",
           ("Aset tetap", "Sumber dana"), ["Aset tetap"], remap=False, types=["asset"], required=False),
        _e(f"aset.akumulasi.{_g}", "1-2900", f"Akumulasi penyusutan — {_lbl}",
           f"penyusutan aset kelompok {_lbl} (tanpa pemetaan: ikut akumulasi penyusutan umum)",
           ("Beban penyusutan", "Akumulasi penyusutan"), ["Aset tetap"], remap=False, types=["asset"], required=False,
           ikut="aset.akumulasi_penyusutan"),
        _e(f"aset.beban.{_g}", "6-6000", f"Beban penyusutan — {_lbl}",
           f"penyusutan aset kelompok {_lbl} (tanpa pemetaan: ikut beban penyusutan umum)",
           ("Beban penyusutan", "Akumulasi penyusutan"), ["Aset tetap"], remap=False, types=["expense"],
           required=False, ikut="aset.beban_penyusutan"),
    ]

# BSK (Barang BS, spec §10) — beban penurunan mutu: roll bernilai yang turun mutu menjadi BS (`services/bs_nilai.py`).
# Dipanggil eksplisit lewat `account_key`; bukan akun kontrol.
ENTRIES += [
    _e("persediaan.penurunan_mutu", "5-9600", "Beban penurunan mutu persediaan", "barang bernilai turun mutu menjadi BS",
       ("Beban penurunan mutu", "Persediaan"), ["Barang BS"], remap=False),
]
# BSK (Barang BS, spec §8/§10; keputusan pemilik 2 "akun Penjualan BS terpisah") — pendapatan Pesanan BS
# (`services/bs_penjualan.baris_pendapatan`). Dipanggil eksplisit lewat `account_key`; bukan akun kontrol.
ENTRIES += [
    _e("penjualan.pendapatan_bs", "4-1100", "Penjualan BS", "Pesanan BS dikirim / dibayar tunai",
       ("Piutang", "Penjualan BS"), ["Barang BS", "Surat Jalan"], remap=False, types=["income"]),
]
# RQC (retur QC dua tahap, spec §6.3/§7, P3) — HPP balik roll retur qc2 yang belum tiba di gudang KN saat nota kredit
# terbit; dikreditkan saat roll tiba (pendaratan) atau ditandai hilang. Dipanggil eksplisit (`return_qc2_stock.TRANSIT_KEY`).
ENTRIES += [
    _e("retur.persediaan_perjalanan", "1-1320", "Persediaan retur dalam perjalanan",
       "nota kredit retur pemeriksaan dua tahap untuk roll yang belum tiba di gudang KN",
       ("Persediaan retur dalam perjalanan", "HPP"), ["Retur penjualan"], remap=False, types=["asset"],
       control="persediaan_retur_perjalanan"),
]

BY_KEY: Dict[str, Dict[str, Any]] = {e["key"]: e for e in ENTRIES}

#: Kas & Bank 4 (C8, putaran 1) — pasangan kebutuhan yang TIDAK boleh memakai akun yang sama (bawaan, pemetaan, atau
#: riwayatnya): uang muka karyawan dan uang muka pemasok. Menyatu → pemisahan akun runtuh: jurnal satu jalur dialihkan
#: (`remap_lines`) ke akun jalur lain, dan akun uang muka karyawan ikut menjadi akun kontrol lewat riwayat pemetaan.
#: Ditegakkan `gl_mapping_service.set_mapping`.
AKUN_TERPISAH: List[tuple] = [("kas_bank.uang_muka_karyawan", "hutang.uang_muka_pemasok"),
                               # G4-C (VB-2, F1) — hutang usaha vs hutang biaya: menyatu = neraca kembali satu angka.
                               ("pembelian.hutang", "hutang.biaya"),
                               # G5-B (VB-4, F5; rancangan §5.2) — uang muka vendor biaya terpisah dari uang muka pemasok
                               # produk dan dari uang muka karyawan (konflik 2: 1-1420 tidak boleh menyatu dengan 1-1410).
                               ("hutang.uang_muka_pemasok", "hutang.uang_muka_vendor_biaya"),
                               ("kas_bank.uang_muka_karyawan", "hutang.uang_muka_vendor_biaya")]
# GRG-BSK-FIX (review akhir, M8) — keputusan pemilik BSK 2 "akun Penjualan BS terpisah": menyatu = pendapatan BS kembali
# bercampur dengan pendapatan penjualan reguler (4-1100 vs 4-1000 bawaan).
AKUN_TERPISAH += [("penjualan.pendapatan", "penjualan.pendapatan_bs")]
# RQC — persediaan retur dalam perjalanan terpisah dari persediaan: menyatu = nilai transit ikut rekonsiliasi persediaan
# (buku besar > nilai roll) dan Σ transit `open` tidak lagi bisa dicocokkan dengan saldo akunnya.
AKUN_TERPISAH.append(("persediaan.persediaan", "retur.persediaan_perjalanan"))
REMAP_BY_DEFAULT: Dict[str, str] = {e["default"]: e["key"] for e in ENTRIES if e["remap"]}
assert len(REMAP_BY_DEFAULT) == sum(1 for e in ENTRIES if e["remap"]), "default remap harus unik"


def require(key: str) -> Dict[str, Any]:
    if key not in BY_KEY:
        raise KeyError(f"Kebutuhan akun tidak dikenal: {key}")
    return BY_KEY[key]
