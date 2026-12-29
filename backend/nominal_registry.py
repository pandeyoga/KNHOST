"""G3-C (permintaan pemilik 29 Nov; keputusan M36–M42) — REGISTRI SATU SUMBER visibilitas nominal (data murni).

KENAPA BERKAS INI ADA
=====================
Pemilik: "ada admin sales yang tidak boleh melihat berapa nominal harga dari SO … yang tidak bisa dilihat hanya
nominalnya saja, list atau kolom di fiturnya tidak perlu dihapus, misal hanya dibintangi … masuk dalam custom hak akses
dan role". Sebelum berkas ini ada EMPAT mekanisme penyembunyian yang terpisah dan semuanya MEMBUANG angka
(`core_utils.strip_cost_fields`, middleware `field_visibility`, middleware biaya Pesanan Khusus, kartu pelanggan K-18) —
tidak satu pun untuk harga jual (audit `docs/audit/permintaan-pemilik-2026-11-29/07_visibilitas_nominal.md` §1).

Di sini SATU tempat yang menjawab "angka mana milik kelompok nominal mana": katalog kelompok, sumber pemberian awal,
kunci uang per jenis data, jalur API → jenis, antrean meja → kelompok, jenis cetak → kelompok, dataset ekspor →
kelompok, metrik Tanya KN → kelompok. Pelaksananya `services/nominal.py` (redaktor) dan `services/redaksi_respons.py`
(satu middleware respons). Mekanisme lama membaca kuncinya dari sini (12-NM-07: disatukan, bukan ditambah keempat).

Aturan kelompok:
* Satu kelompok = satu izin positif `nominal.<kelompok>` ("boleh melihat"), mengikuti preseden
  `field_visibility.grade|lot|origin`. Wewenang hanya dari izin, tidak pernah dari nama peran (`02_STANDAR.md` §3).
* Hanya kelompok berstatus `aktif` yang punya izin — izin yang tidak diperiksa server tidak boleh ada (`02_STANDAR.md`
  §3.2, §4 L5; penjaga INV-PERM-01). Kelompok `rencana` sudah memetakan isiannya (paket berikut "terdaftar sejak lahir");
  izinnya lahir bersama penegakannya (program induk G9-A, langkah 16).
* Pemberian awal = siapa yang HARI INI sudah melihat angka itu (`SUMBER`): hari pertama tidak ada yang berubah (M40).
* Angka dalam satu rantai disamarkan bersama (M36 d): total ÷ qty membuka harga, jadi total, DPP, PPN, sisa, bayar,
  nilai persetujuan, dan teks "Rp …" di dokumen penjualan ikut kelompok harga jual.

Berkas ini TIDAK mengimpor `db`, `permissions_config`, atau layanan apa pun selain tabel antrean meja (data murni).
"""
from __future__ import annotations

from typing import Any, Dict, List, Mapping, Optional, Tuple

from services.desk_queue_access import QUEUE_PERMISSIONS as _ANTREAN_IZIN

Pasangan = Tuple[str, str]
Alternatif = Tuple[Pasangan, ...]

#: Sumber daya izin.
SUMBER_DAYA = "nominal"
#: Penanda pengganti angka (bukan `null`: `formatCurrency(null)` di layar menulis "Rp 0", angka palsu — audit 07 §1.6).
MASK = "••••"
#: Teks pengganti Rupiah di kalimat (alasan persetujuan, subjudul meja, catatan).
MASK_RP = "Rp ••••"
#: Header respons yang menyebut kelompok yang disamarkan (untuk layar dan uji).
HEADER = "X-KN-Nominal-Hidden"
#: Kunci penanda di objek akar respons/dokumen yang disamarkan.
FLAG = "_nominal_hidden"

# ─── Katalog kelompok ──────────────────────────────────────────────────────────────────────────────────────────────
#: Urutan = urutan tampil di editor peran. `status`: `aktif` (izin ada & ditegakkan) · `rencana` (isian terpetakan,
#: izin lahir bersama penegakannya). Label ≤ 45 huruf, bahasa sehari-hari.
KELOMPOK: Dict[str, Dict[str, str]] = {
    "harga_jual": {"label": "Lihat harga jual & nilai penjualan", "status": "aktif",
                   "isi": "Pesanan penjualan, sample, harga khusus, meja, pelacak, beranda/KPI penjualan, cetak, WA, "
                          "ekspor dan Tanya KN; total, DPP, PPN, sisa tagihan, pembayaran dan nilai persetujuan per "
                          "pesanan ikut (satu rantai). Katalog, daftar harga, harga pelanggan, keranjang dan POS belum "
                          "(menunggu keputusan pemilik M38)."},
    "harga_pokok": {"label": "Lihat HPP, biaya, nilai stok & margin", "status": "aktif",
                    "isi": "Syarat tambahan untuk izin biaya yang sudah ada (HPP & margin produk, biaya Pesanan "
                           "Khusus, margin & nilai stok di Tanya KN, margin insentif; keputusan M41 b), nilai stok, "
                           "nilai barang di mitra makloon."},
    "harga_beli": {"label": "Lihat harga & nilai pembelian", "status": "rencana",
                   "isi": "PO, harga & kontrak pemasok, GR/IR, biaya masuk."},
    "piutang": {"label": "Lihat piutang & uang masuk pelanggan", "status": "rencana",
                "isi": "Kwitansi, umur piutang, rekening koran, plafon, denda."},
    "hutang": {"label": "Lihat hutang & pembayaran pemasok", "status": "rencana",
               "isi": "Tagihan pemasok, kontrabon, pembayaran."},
    "komisi_gaji": {"label": "Lihat komisi, insentif & gaji", "status": "rencana",
                    "isi": "Insentif, tarif komisi, penggajian."},
    "laporan_keuangan": {"label": "Lihat angka laporan keuangan & KPI", "status": "rencana",
                         "isi": "Laporan keuangan, buku besar, setor pajak, KPI keuangan."},
    "kas_bank": {"label": "Lihat saldo kas & bank", "status": "rencana",
                 "isi": "Saldo kasir & kas kecil, opname, Pindah Dana, uang muka karyawan (keputusan M41 a)."},
}
AKTIF: Tuple[str, ...] = tuple(k for k, v in KELOMPOK.items() if v["status"] == "aktif")
#: Tanda "menunggu keputusan pemilik": isian terdaftar tetapi TIDAK disamarkan sampai pemilik memutus.
MENUNGGU_M38 = "menunggu M38 (harga katalog/daftar harga/keranjang/POS belum diputus)"

# ─── Sumber pemberian awal (siapa yang hari ini melihat angka itu) ──────────────────────────────────────────────────
#: Antrean meja → kelompok nominal nilainya. Kunci = (meja, id antrean); meja = kunci `desk_queue_access.QUEUE_PERMISSIONS`
#: atau `md` / `warehouse_admin` (meja berpintu tunggal). Nilai = tuple kelompok (disamarkan bila SALAH SATU tersembunyi;
#: rantai M36 d) · `None` = antrean tanpa nominal (jumlah/qty). Baris campuran memakai `ANTREAN_PER_REF` di bawah.
ANTREAN: Dict[Tuple[str, str], Optional[Tuple[str, ...]]] = {
    # Meja Admin Sales — nilai = total pesanan / retur / Pesanan Khusus (harga jual)
    ("sales_admin", "perlu_verifikasi"): ("harga_jual",),
    ("sales_admin", "siap_dikonfirmasi"): ("harga_jual",),
    ("sales_admin", "menunggu_manajer"): ("harga_jual",),
    ("sales_admin", "harga_ditolak"): ("harga_jual",),
    ("sales_admin", "perlu_dipenuhi"): None,                     # qty kurang
    ("sales_admin", "siap_cetak_dokumen"): ("harga_jual",),
    ("sales_admin", "jatuh_tempo"): ("harga_jual", "piutang"),   # sisa tagihan per pesanan (M36 d)
    ("sales_admin", "pelanggan_tanpa_sales"): None,              # qty
    ("sales_admin", "toko_tanpa_belanja"): None,                 # qty (PLB-T6)
    ("sales_admin", "permintaan_pegang"): None,                  # qty (PLB-T8)
    ("sales_admin", "verifikasi_toko"): None,                    # qty (PLB-T9)
    ("sales_admin", "retur"): ("harga_jual",),
    ("sales_admin", "retur_tukar"): ("harga_jual",),
    ("sales_admin", "permintaan_internal"): ("harga_jual",),     # nilai pesanan asal permintaan
    ("sales_admin", "od_acc_pelanggan"): ("harga_jual",),
    ("sales_admin", "od_kunci_harga"): ("harga_jual",),
    ("sales_admin", "od_siap_kirim"): ("harga_jual",),
    # Meja Keuangan — rantai pesanan (sisa, bayar, kode bayar, DP) = harga jual + piutang (M36 d)
    ("finance", "uang_masuk"): ("harga_jual", "piutang"),
    ("finance", "bayar_sebelum_kirim"): ("harga_jual", "piutang"),
    ("finance", "ditahan_kredit"): ("harga_jual", "piutang"),   # C5
    ("finance", "lapor_bayar"): ("harga_jual", "piutang"),
    ("finance", "mutasi_berkode"): ("harga_jual", "piutang", "kas_bank"),
    ("finance", "selisih_bayar"): ("harga_jual", "piutang"),
    ("finance", "siap_faktur_pajak"): ("harga_jual",),
    ("finance", "nota_batal_item"): ("harga_jual",),
    ("finance", "hutang_jatuh_tempo"): ("hutang",),
    ("finance", "tagihan_biaya"): ("hutang",),                   # G4-C T9 — total tagihan biaya menunggu ACC
    ("finance", "denda_draft"): ("piutang",),
    ("finance", "jatuh_tempo"): ("harga_jual", "piutang"),
    ("finance", "sample_acc_bayar"): ("harga_jual",),
    ("finance", "retur_putus_nilai"): ("harga_jual",),
    ("finance", "opname_kas_jatuh_tempo"): ("kas_bank",),
    ("finance", "lpj_uang_muka_lewat_tenggat"): ("kas_bank",),
    ("finance", "uang_muka_belum_kirim"): ("harga_jual", "piutang"),
    # Meja Saya
    ("me", "giliran_saya"): None,
    ("me", "tugas_saya"): None,                                    # G4-E (N5-1) — tugas: jumlah, tanpa nominal
    ("me", "so_acc"): ("harga_jual",), ("me", "po_acc"): ("harga_beli",),
    ("me", "retur_acc"): ("harga_jual", "harga_beli"),           # campuran — per baris lewat ANTREAN_PER_REF
    ("me", "retur_harga"): ("harga_beli",), ("finance", "retur_harga"): ("harga_beli",),   # PP-07 — belum bernilai
    ("me", "harga_khusus"): ("harga_jual",),
    ("me", "so_menunggu"): ("harga_jual",), ("me", "so_konfirmasi"): ("harga_jual",),
    ("me", "so_ditolak"): ("harga_jual",), ("me", "sampel_saya"): None,
    ("me", "tugas_wms"): None, ("me", "po_terima"): ("harga_beli",), ("me", "sampel_potong"): None,
    ("me", "retur_terima_qc"): None, ("me", "desain_saya"): None, ("me", "desain_bebas"): None,
    ("me", "kiriman"): None, ("me", "eskalasi_keputusan"): None,
    # G3-A (06-D1) — Meja Saya dirakit dari izin: antrean kasir & makloon ikut masuk lewat sumbernya.
    ("me", "opname_kas_jatuh_tempo"): ("kas_bank",),
    ("me", "makloon_jalan"): ("harga_pokok",), ("me", "makloon_tenggat"): ("harga_pokok",), ("me", "makloon_tanpa_po"): None,
    # Meja MD (`/api/md/desk`, pintu `design_request.view`)
    ("md", "desain"): None, ("md", "sample"): None, ("md", "od_pemenuhan"): None, ("md", "acuan"): None,
    ("md", "pr"): ("harga_beli",), ("md", "po_bahan"): ("harga_beli",),
    # G3-A (N10-04) — `makloon_jalan` kini bernilai bahan di mitra (nilai WIP = harga pokok), `makloon_tenggat` baru.
    ("md", "makloon_jalan"): ("harga_pokok",), ("md", "makloon_tenggat"): ("harga_pokok",), ("md", "makloon_tanpa_po"): None,
    ("md", "makloon_faktur"): ("harga_beli", "hutang"),
    # Meja Admin Gudang (`/api/warehouse-admin/desk`, pintu `wms.view`)
    ("warehouse_admin", "sj_belum_diangkut"): None, ("warehouse_admin", "outbound"): None,
    ("warehouse_admin", "inbound"): ("harga_beli",), ("warehouse_admin", "qc_pesanan"): None,
    ("warehouse_admin", "spk"): None, ("warehouse_admin", "persetujuan_gudang"): None,
    ("warehouse_admin", "logistik"): None, ("warehouse_admin", "retur_terima_qc"): None,
    # Meja Sample (`/api/sample-orders/desk`, pintu `sample_order.view`)
    # Putaran susulan — antrean JUMLAH Meja Sample: baris membawa `grand_total`/`paid_total`/harga baris → harga jual
    # (nilai antrean = jumlah pesanan, tetap angka; `samarkan_antrean` menyamarkan barisnya saja).
    ("sample", "bayar_sampel"): ("harga_jual",), ("sample", "siap_gudang"): ("harga_jual",),
    ("sample", "di_gudang"): ("harga_jual",), ("sample", "kirim_ambil"): ("harga_jual",),
    ("sample", "selesai"): ("harga_jual",),
}
# RQC-T10 — antrean retur alur qc2 (`services/return_qc2_desk.py`): perkiraan nilai klaim (harga neto SO asal), ongkir yang
# ditagih ke pelanggan (nota debit), draf klaim pemasok (harga PO / nilai buku + ongkir KN); antrean Gudang = jumlah.
ANTREAN.update({
    ("finance", "retur_qc2_proses_uang"): ("harga_jual",),
    ("finance", "retur_ongkir_tagih"): ("harga_jual", "piutang"),
    ("finance", "retur_klaim_periksa"): ("harga_beli", "harga_pokok"),
    ("warehouse_admin", "retur_qc2_menunggu_kiriman"): None, ("warehouse_admin", "retur_qc2_kembalikan"): None,
    ("sales_admin", "retur_belum_kembali"): None, ("me", "retur_belum_kembali"): None,   # G6-C — jumlah barang
    # G8-B — Kotak Kerja: tugas yang diberikan, dan ringkasan meja peran (nama antrean dan jumlahnya)
    ("me", "tugas_minta"): None, **{("me", f"meja:{v}"): None for v in (
        "finance-desk", "sales-admin-desk", "md-desk", "warehouse-admin-desk", "sample-admin-desk")},
})
#: Antrean campuran: kelompok per `ref_type` baris (retur jual = harga jual, retur beli = harga beli; 12-NM-01).
ANTREAN_PER_REF: Dict[Tuple[str, str], Dict[str, Tuple[str, ...]]] = {
    ("me", "retur_acc"): {"sales_return": ("harga_jual",), "purchase_return": ("harga_beli",)},
}
#: Tinjauan akhir G3 (I-1) — antrean JUMLAH/qty yang TEKS barisnya (judul/subjudul) memuat Rupiah: kelompok per
#: `ref_type` baris. Angka antrean tetap tidak disentuh (nilai = item); `ref_type` yang tidak ada di peta disamarkan
#: (gagal-tertutup). "Giliran saya" = notifikasi giliran (`turn_notification_service`: pihak · total dokumen · tahap);
#: `ANTREAN` giliran tetap `None` karena pintunya SELALU (tidak boleh ikut `SUMBER` pemberian awal harga jual).
ANTREAN_TEKS_PER_REF: Dict[Tuple[str, str], Dict[str, Tuple[str, ...]]] = {
    ("me", "giliran_saya"): {"sales_order": ("harga_jual",), "sales_return": ("harga_jual",),
                             "purchase_order": ("harga_beli",), "purchase_return": ("harga_beli",)},
}
#: Ringkasan meja (`totals`) yang berisi uang → kelompok (kunci lain di `totals` = jumlah, tidak disentuh).
RINGKASAN_MEJA: Dict[str, Dict[str, Tuple[str, ...]]] = {
    "finance": {"advance_liability": ("harga_jual", "piutang")},   # Σ uang muka pesanan belum dikirim (DP)
}
#: Pintu meja berpintu tunggal (bukan tabel `desk_queue_access`) — dipakai `SUMBER`.
PINTU_MEJA: Dict[str, List[Alternatif]] = {
    "md": [(("design_request", "view"),)], "warehouse_admin": [(("wms", "view"),)],
    "sample": [(("sample_order", "view"),)],
}


def _alternatif_antrean(meja: str, qid: str) -> List[Alternatif]:
    return list((_ANTREAN_IZIN.get(meja) or {}).get(qid) or PINTU_MEJA.get(meja) or [])


#: Kelompok → alternatif pasangan izin (semua pasangan satu alternatif wajib) yang HARI INI membuka angka kelompok itu.
#: Dipakai preset bawaan (`permissions_config` blok G3-C) dan migrasi sekali jalan (`custom_role_service.
#: migrate_nominal_permission`). Uji `test_G3C_T1` memeriksa setiap jalur & antrean terdaftar tercakup di sini.
SUMBER: Dict[str, List[Alternatif]] = {
    "harga_jual": [
        (("order", "view"),),            # /sales-orders*, /dashboard orders[], /desks/so-tracker, /sales/kpi …
        (("sample_order", "view"),),     # /sample-orders*
        (("price_approval", "view"),),   # /price-approvals*
        (("customer", "view"),),         # /customers/{id}/360 riwayat pesanan & harga khusus
        (("sales_force", "view"),),      # /sales/leaderboard
        (("manager_home", "view"),),     # /home/manager · /home/admin (KPI penjualan)
        (("finance_amendment", "propose"),),   # G6-B — /amendments (nilai permintaan perubahan pesanan)
    ],
    # Izin biaya lama yang mendapat syarat tambahan "harga pokok" (M41 b) + layar yang sudah memakai `costing.view`.
    "harga_pokok": [(("costing", "view"),), (("od_pricing", "view_cost"),), (("ai", "view_margin"),),
                    (("ai", "view_stock_value"),), (("incentive", "view_margin"),)],
}
for (_meja, _qid), _kel in ANTREAN.items():
    if _kel and "harga_jual" in _kel:
        for _alt in _alternatif_antrean(_meja, _qid):
            if _alt and _alt not in SUMBER["harga_jual"]:
                SUMBER["harga_jual"].append(_alt)
del _meja, _qid, _kel


def _pegang(perms: Mapping[str, Any], res: str, act: str) -> bool:
    acts = (perms or {}).get(res) or []
    return act in acts or "*" in acts


#: M41 b — izin biaya lama tetap terpisah, DITAMBAH syarat kelompok nominal: pasangan → kelompok yang wajib dipegang.
#: Ditegakkan di SATU tempat (`dependencies.has_permission`/`require_any_permission`, `core_utils.COST_SAFE_ROLES`,
#: izin efektif `/auth/me`). Pemberian awal `harga_pokok` = semua pemegang pasangan ini → tidak ada yang berubah.
PRASYARAT: Dict[Pasangan, str] = {
    ("costing", "view"): "harga_pokok", ("costing", "set"): "harga_pokok",   # GUDANG-1 — mengisi berarti melihat
    ("od_pricing", "view_cost"): "harga_pokok",
    ("ai", "view_margin"): "harga_pokok", ("ai", "view_stock_value"): "harga_pokok",
    ("incentive", "view_margin"): "harga_pokok",
    # Putaran terakhir (pola M39) — mencatat kwitansi beralokasi butuh melihat sisa tagihan per pesanan (M36 d): kwitansi
    # langsung & pengesahan lapor bayar (yang membuat kwitansi). Pemegang bawaan semuanya memegang harga jual.
    ("ar_receipt", "create"): "harga_jual", ("payment_report", "decide"): "harga_jual",
    # M39 (a) pengguna tersamar tidak mengajukan harga khusus / mengubah harga baris; (b) tidak menyetujui dokumen
    # bernilai — izin tulis/setujui harga jual berlaku bersama izin lihat harga jual.
    # Tinjauan akhir G3 (I-4): `order.override` BUKAN prasyarat — override juga mengubah alamat, tanggal, termin, catatan,
    # qty, dan baris (pekerjaan inti Admin Sales); syarat lihat harga jual ditegakkan HANYA saat harga/diskon baris
    # berubah (G6-B: `permintaan_perubahan_service` → `nominal.wajib_lihat`).
    ("order", "approve"): "harga_jual", ("order", "approve_price_edit"): "harga_jual",
    ("price_approval", "create"): "harga_jual", ("price_approval", "update"): "harga_jual",
    ("price_approval", "approve"): "harga_jual", ("price_approval", "reject"): "harga_jual",
    ("od_pricing", "set_price"): "harga_jual", ("od_pricing", "lock"): "harga_jual",
    ("sample_order", "approve_payment"): "harga_jual",
}
# Pemegang pasangan bersyarat hari ini = penerima awal kelompoknya (tidak ada yang berubah pada hari pertama).
for (_res, _act), _kel in PRASYARAT.items():
    if _kel in SUMBER and ((_res, _act),) not in SUMBER[_kel]:
        SUMBER[_kel].append(((_res, _act),))
del _res, _act, _kel


def prasyarat_terpenuhi(perms: Mapping[str, Any], res: str, act: str) -> bool:
    """Syarat kelompok nominal pasangan (res, act) dipenuhi `perms`? Pasangan tanpa syarat → selalu ya."""
    kel = PRASYARAT.get((res, act))
    return not kel or _pegang(perms, SUMBER_DAYA, kel)


def izin_efektif(perms: Mapping[str, Any]) -> Dict[str, Any]:
    """Matriks peran dikurangi pasangan yang syarat nominalnya tidak dipenuhi (untuk layar: menu & tombol sama dengan
    jawaban server)."""
    out = {k: list(v) if isinstance(v, list) else v for k, v in (perms or {}).items()}
    for (res, act), _kel in PRASYARAT.items():
        if act in (out.get(res) or []) and not prasyarat_terpenuhi(perms, res, act):
            out[res] = [a for a in out[res] if a != act]
    return out


def sumber_terpenuhi(perms: Mapping[str, Any], kelompok: str) -> bool:
    """Peran berizin `perms` HARI INI melihat angka kelompok ini (salah satu alternatif sumber dipenuhi)?"""
    return any(all(_pegang(perms, r, a) for r, a in alt) for alt in SUMBER.get(kelompok) or [])


def kelompok_awal(perms: Mapping[str, Any]) -> Tuple[str, ...]:
    """Aksi `nominal.*` pemberian awal untuk peran berizin `perms` (= kelompok yang sumbernya dipenuhi)."""
    return tuple(k for k in AKTIF if sumber_terpenuhi(perms, k))


# ─── Kunci uang per jenis data ──────────────────────────────────────────────────────────────────────────────────────
#: Pola NAMA kunci uang (dipakai jenis ber-`pola`): angka di bawah kunci yang namanya cocok disamarkan, juga angka di
#: dalam objek/daftar di bawahnya ("konteks uang"), kecuali kuncinya cocok `POLA_BUKAN_UANG`. Gagal-tertutup: isian
#: uang baru di dokumen penjualan ikut tersamar tanpa didaftarkan satu per satu; kunci bukan uang yang kebetulan cocok
#: dikecualikan di `POLA_BUKAN_UANG` (uji dinamis T6 menangkap kebocoran, uji T2/T3 menangkap salah samar).
POLA_UANG = (r"(price|amount|subtotal|dpp|ppn|grand|paid|outstanding|balance|sisa|nilai|value|revenue|omzet|harga|"
             r"tagihan|refund|deposit|cost|biaya|komisi|commission|plafon|credit|nominal|bayar|piutang|hutang|setor|"
             r"total|margin|bruto|neto|gross|exposure|overdue|discount_amount|billing|savings)")
#: Tinjauan akhir G3 (I-3) — pengecualian satuan (`unit$`, `^unit`) tidak berlaku untuk kunci berakar uang
#: (`…price_per_unit`, `savings_per_unit`, `unit_price_net`): dulu `savings_per_unit` lolos dan bersama diskon % membuka
#: harga normal & harga diminta (M36 d).
_UANG_SATUAN = r"(?:price|harga|cost|biaya|savings|nilai|value|amount|margin|tagihan)"
POLA_BUKAN_UANG = (r"(percent|_pct$|^pct|rate$|_rate|factor|_days$|^days|count|qty|quantity|rolls|rank|_id$|_ids$|"
                   r"_at$|^at$|number|_no$|label|name|status|"
                   r"^(?!.*" + _UANG_SATUAN + r").*unit$|^unit(?!_?" + _UANG_SATUAN + r")|"
                   r"basis|source|mode|kind|type|code|version|"
                   r"page|limit|index|seq|level|score|orders|items|lines|customers|products|rows|shown|_by$|note|"
                   r"reason_label|warning|hours|_hold$|flag|^is_|^has_|_ok$|allowed|required|^can_|tenor|term)")
#: C5 — isian uang di gerbang bayar (`dispatch_payment_gate.evaluate`), izin kirim tanpa lunas, tahan bayar, dan izin kredit. Satu daftar untuk dua
#: pembaca: masuk ke `KUNCI_PENJUALAN` dan `KUNCI_UANG_GUDANG`. Isian baru di sana: `tests_mem/test_C5_samaran.py` merah sampai didaftarkan.
KUNCI_GERBANG_BAYAR = frozenset({
    "grand_total", "required", "shortfall", "paid", "paid_recorded", "paid_titipan_pending", "paid_giro_pending", "paid_giro_batal", "giro_at_release",
    "paid_at_release", "required_at_release", "shortfall_at_release", "extra_at_release",
    "overdue_amount", "blocking_amount", "order_amount",
})
#: Kunci uang EKSPLISIT dokumen penjualan (SO, sample, harga khusus, Pesanan Khusus) — menang atas `POLA_BUKAN_UANG`.
#: `margin_pct` + HPP ikut (rantai: HPP ÷ (1 − margin) membuka harga); diskon %, tarif PPN, DP % TIDAK (M36 c).
KUNCI_PENJUALAN = frozenset({
    "price", "subtotal", "discount_amount", "line_total", "normal_price", "list_price", "global_price", "floor_price",
    "requested_price", "target_price", "unit_price", "sample_price_per_unit", "special_price", "final_price",
    "total_amount", "items_discount_total", "order_discount_amount", "discount_total", "net_subtotal", "dpp",
    "ppn_amount", "grand_total", "approval_amount", "amount", "paid_total", "paid_amount", "outstanding",
    "billing_total", "gross", "net", "applied", "remaining", "cost_price", "unit_cost", "base_unit_cost", "margin",
    "margin_pct", "margin_actual_pct", "harga_pokok", "hpp", "total_sales", "net_sales", "gross_sales", "revenue",
    "avg_order_value", "value", "total_value", "omzet", "komisi", "commission",
    # Tinjauan akhir G3 (I-2) — nilai nota kredit retur jual (namanya memuat "note" yang dikecualikan pola).
    "credit_note_amount",
    # Tinjauan akhir G3 (I-3) — turunan harga dalam satu rantai (M36 d): selisih harga khusus per satuan, harga per
    # satuan negosiasi Pesanan Khusus (sekarang & sebelumnya), kelebihan uang pembatalan SO yang pindah ke titipan.
    "savings_per_unit", "price_per_unit", "previous_price_per_unit", "excess",
    # Putaran susulan (M36 d) — piutang buku besar PER PESANAN di alur pesanan (`/sales-orders/{id}/journey`).
    "ar_ledger",
}) | KUNCI_GERBANG_BAYAR
#: Wadah yang semua angkanya uang, apa pun nama isiannya: potret kredit pesanan.
WADAH_UANG = frozenset({"exposure", "limit"})
#: G5-A — kartu angka beranda & laporan: penjualan hari ini/bulan ini dan uang masuk bulan ini (nama kuncinya tidak memuat
#: kata uang, jadi tidak tertangkap `POLA_UANG`).
KUNCI_KPI_PENJUALAN = KUNCI_PENJUALAN | frozenset({"today", "mtd", "collected_mtd"})
#: Putaran susulan (M36 d, keputusan pemilik) — sisa tagihan & nominal kwitansi PER PESANAN ikut tersamar bila harga jual
#: tersamar ("angka dalam satu rantai disamarkan bersama"): rekening koran, naskah pengingat, jadwal tagihan, daftar &
#: pengingat tagih, nota kredit, baris per pesanan Meja Kredit. Angka per PELANGGAN (`credit.*`, eksposur, saldo, total
#: Meja Kredit) TIDAK — tetap kelompok `piutang` (pertanyaan pemilik terbuka).
KUNCI_PIUTANG_PESANAN = frozenset({"debit", "credit", "balance", "opening_balance", "closing_balance", "outstanding",
                                   "total_outstanding", "amount", "paid_amount", "exposure", "promise_amount",
                                   "overdue_amount",   # U-17 — bagian lewat jatuh tempo per pesanan
                                   "gross_amount", "net_amount", "dpp_amount", "ppn_amount", "sisa", "tagihan",
                                   "base_amount", "sum",
                                   # putaran terakhir — blok `variance` kwitansi & takaran selisih (`payment_variance_
                                   # service`): dana, yang diharapkan, kapasitas, batas, selisih; `due_now` tagih sekarang
                                   "funds", "expected", "capacity", "boundary", "delta", "open_capacity", "due_now"})
#: Putaran terakhir — HITUNGAN bukan uang yang namanya cocok pola uang (`total`, `paid`), didaftarkan PER JALUR (bukan
#: heuristik saudara: `total` bulat bersaudara `items` dulu membuka `pricing.total` UANG bilangan bulat). Jalur (regex
#: atas path) → jalur isian bertitik di respons; nilainya dipulihkan dari respons asli bila bilangan bulat.
HITUNGAN_JALUR: List[Tuple[str, Tuple[str, ...]]] = [
    (r"^/api/price-approvals/stats/summary$", ("total", "pending")),
    (r"^/api/sample-orders/stats/summary$", ("total", "paid", "free")),          # `paid_value` = uang
    (r"^/api/sales/my-rank$", ("total", "rank")),                                # "#n dari {total}"; `total_sales` = uang
    (r"^/api/credit-notes$", ("total",)),                                        # `total = len(docs)`
    (r"^/api/sales-returns$", ("total",)),                                       # daftar tanpa halaman
    (r"^/api/sales-orders/[^/]+/journey$", ("progress.total", "progress.done", "progress.skipped")),
    (r"^/api/sales-orders/[^/]+/pod-progress$", ("total",)),                     # "POD n dari {total} Surat Jalan"
    (r"^/api/amendments/stats/summary$", ("total",)),                            # jumlah permintaan perubahan; `impact_total` = uang
    (r"^/api/home/(admin|manager)$", ("approvals.total",)),                      # jumlah persetujuan menunggu
]
#: Kelompok rantai pesanan × piutang (sama dengan `CETAK["credit_note"]`, `CETAK["payment_plan"]`).
PIUTANG_PESANAN = ("harga_jual", "piutang")
#: Meja Kredit (`/credit-desk`) GAGAL-TERTUTUP (putaran susulan 2): SEMUA baris antrean disamarkan (nilai pesanan
#: ditahan/ditolak, izin kredit, janji bayar, dasar denda, `lines[]` jatuh tempo, antrean baru), KECUALI isian per
#: PELANGGAN yang terdaftar di sini — tetap kelompok `piutang` (pertanyaan pemilik): total sisa per pelanggan (jatuh
#: tempo), plafon (kaji ulang), dan baris pengajuan ubah profil kredit (plafon/termin pelanggan).
MEJA_KREDIT_ISIAN_PELANGGAN = frozenset({"total_outstanding", "credit_limit"})
MEJA_KREDIT_BARIS_PELANGGAN = frozenset({"ubah_profil"})
#: Penjualan Saya (G4-E, N2-b) — kunci uang layar "Penjualan Saya": total pesanan (harga jual) + outstanding/eksposur/total tagihan
#: (piutang; M36 d: sisa tagihan satu rantai dengan harga jual). `jumlah` bukan uang (jumlah SO/pelanggan).
KUNCI_PENJUALAN_SAYA = KUNCI_PENJUALAN | frozenset({"exposure", "total"})
#: Gelombang besar G5-A (`services/dasbor_penjualan.py`) — kunci uang di kartu, tren, rincian, dan daftar dokumen.
KUNCI_DASBOR_PENJUALAN = frozenset({"nilai", "banding", "selisih", "pct", "porsi_pct", "pesanan", "terkirim", "rata_rata",
                                    "jumlah_nilai", "sample_terkirim"})
#: G6-B — permintaan perubahan pesanan: selisih, nota otomatis (namanya memuat "note", dikecualikan pola), sisa bayar.
#: Harga lama → baru di `changes[]` berkunci `from`/`to` disamarkan `permintaan_perubahan_service._saring_harga`.
KUNCI_PERUBAHAN_PESANAN = KUNCI_PENJUALAN | frozenset({"delta", "note_amount", "note_net", "note_ppn", "due_before",
                                                       "due_after", "overpaid_after", "gross_amount", "net_amount",
                                                       "admin_approval_above", "require_note_above"})   # ambang rupiah
#: Nilai barang di mitra makloon (G2-F, `makloon_wip_service.posisi_di_mitra`) — harga pokok (nilai bahan + jasa).
KUNCI_WIP = frozenset({"nilai_di_mitra", "nilai_bahan_dikirim", "jasa_diterima", "nilai_bahan", "nilai_jasa",
                       "nilai_total", "harga_bahan", "unit_cost"})
#: G5-D (O12-4) — Perkiraan Hasil Jadi (`makloon_perkiraan_service`): HPP per satuan jadi + nilai bahan + jasa langkah
#: tersisa. Harga pokok (HPP), ditambah harga beli karena baris PO dinilai dari harga PO (kelompok `rencana`).
KUNCI_PERKIRAAN = frozenset({"hpp_per_unit", "hpp_total", "nilai_bahan", "biaya_jasa", "harga_bahan", "hpp_rata"})
#: Setor pajak (G1-B, `tax_remittance*`) — kewajiban per masa dari buku besar → laporan keuangan (kelompok `rencana`).
KUNCI_SETOR_PAJAK = frozenset({"nominal", "kewajiban", "disetor", "disetor_akun", "sisa", "selisih", "amount",
                               "saldo"})
#: G4-B T4 (B5) — layar penetapan kas lama tanpa rekening (`/api/bank-accounts/kas-lama*`): nilai bersih kas lama per
#: jenis kas → saldo kas & bank (kelompok `rencana`; terdaftar sejak lahir).
KUNCI_KAS_LAMA = frozenset({"bersih"})
#: G5-B — isian uang dokumen uang muka pemasok & pemakaiannya (selain pola umum `amount`/`sisa`/`nilai`).
#: G6-D T7 — isian uang cek harian buku pembantu (`/api/finance/subledger-check`).
KUNCI_CEK_PEMBANTU = frozenset({"saldo_akun", "saldo_pembantu", "selisih", "tak_terjelaskan", "nilai", "buku_besar",
                                "pembantu", "toleransi"})
KUNCI_UANG_MUKA = frozenset({"amount", "sisa", "dipakai", "dipotong", "dikembalikan", "hangus", "tersedia", "usulan",
                             "nominal", "total", "ruang"})
#: S-10/PR-T2 — kunci biaya/HPP global yang DIBUANG `core_utils.strip_cost_fields` tanpa izin lihat HPP (kelompok harga
#: pokok; perilaku lama dipertahankan, dibaca dari sini).
KUNCI_HPP_GLOBAL = frozenset({
    "unit_cost", "base_unit_cost", "harga_pokok", "hpp", "hpp_source", "landed_cost_total",
    "landed_cost_refs", "cogs_amount", "cogs", "wac", "margin", "margin_pct",
    "cogs_base", "cogs_landed",   # Tanya KN F0.4 — pecahan HPP di /finance/profitability
    "cogs_returned",              # PK-41 — HPP barang retur yang dikurangkan di /finance/profitability
    # G6-C — nilai barang retur: pembagian HPP penyelesaian, turun grade, koreksi panjang, hapus-buku roll, klaim pemasok
    "cogs_stock", "cogs_transit", "impairment_amount", "grade_impairment_amount", "grade_impairment_total", "adjust_amount",
    "book_unit_before", "book_unit_after", "book_unit_cost", "writeoff_amount", "writeoff_total",
    "wac_base", "wac_landed",
    "hpp_perkiraan",              # G1-H — perkiraan untuk penilaian, bukan harga pokok, tetapi sama rahasianya
})
#: G6-C — nama umum yang berarti harga modal hanya di dalam objek ini: {kunci induk: kunci anak}.
KUNCI_HPP_DI_DALAM: Dict[str, frozenset] = {
    "pieces": frozenset({"value"}),                          # potongan roll cacat = jumlah × harga modal
    "_writeoff_reversal_summary": frozenset({"amount"}),
    "rnd_supplier": frozenset({"price"}),                    # G6-A — harga pemenang sample yang tersalin di data barang
}
#: G6-C — jalur tempat nama di atas berarti lain (bukan harga modal): {regex awal jalur: kunci yang tidak disentuh}.
HPP_ARTI_LAIN: Dict[str, frozenset] = {
    r"^/api/payment-variances(/|$)": frozenset({"writeoff_amount"}),   # sisa piutang pelanggan yang dihapus
}
#: G1-E (O3-4) — nama lain harga modal di respons barang & harga. Bersama `KUNCI_HPP_GLOBAL` DIBUANG dari SEMUA respons
#: `/api` untuk pembaca tanpa kelompok "harga pokok" (`nominal.buang_hpp`, dipasang di `redaksi_respons`): layar baru
#: tertutup sejak lahir, tidak bergantung pada rute yang ingat memanggil `strip_cost_fields`.
KUNCI_HPP_RESPONS = KUNCI_HPP_GLOBAL | frozenset({
    "hpp_ref", "cost_price", "extended_cost", "avg_unit_cost", "landed_per_unit",
    "old_unit_cost", "new_unit_cost", "delta_value",                               # riwayat nilai roll
    "previous_unit_cost", "writeoff_unit_cost", "writeoff_base_unit_cost",         # catatan nilai lama roll
})
#: Kunci HPP yang isinya bukan angka tetapi tetap membuka modal (sumber & rujukan biaya) — dibuang apa pun tipenya.
KUNCI_HPP_BUKAN_ANGKA = frozenset({"hpp_source", "landed_cost_refs"})
#: Jalur yang SENGAJA belum disaring (regex awal jalur → alasan). Jalur di luar daftar ini selalu disaring. Menambah
#: baris di sini = keputusan pemilik.
HPP_BELUM_DISARING: Dict[str, str] = {
    r"^/api/interco(/|-|$)": "nilai transaksi antar-PT menunggu M41 c",
    r"^/api/makloon": "biaya jasa & hasil makloon dibaca pelaksana SPK; belum diputuskan",
    r"^/api/production(/|$)": "biaya perintah kerja diisi pelaksana produksi; belum diputuskan",
}
#: G3-A (keputusan pemilik: petugas gudang melihat barang, jumlah, pelanggan, dan tujuan dari semua PT, BUKAN harga jual,
#: harga modal, atau nilainya) — kunci uang yang disamarkan di respons pintu gudang dan rincian pesanan untuk peran yang
#: bekerja per gudang (`nominal.samarkan_gudang`). Daftar tertulis, bukan pola nama: di gudang `total`, `balance`, dan
#: `sisa` adalah jumlah barang. Kunci berisi objek = semua angka di dalamnya ikut tersamar.
KUNCI_UANG_GUDANG = frozenset({
    "price", "unit_price", "base_price", "list_price", "selling_price", "special_price", "original_price", "final_price",
    "harga", "harga_jual", "harga_beli", "harga_satuan", "harga_bahan", "price_per_unit", "contract_price",
    "contract_value_cap", "value_remaining", "value_called", "subtotal", "line_total", "total_amount", "grand_total",
    "order_total", "total_harga", "total_nilai", "dpp", "dpp_amount", "ppn", "ppn_amount", "tax_amount", "discount_amount",
    "discount_total", "amount", "paid_amount",
    "outstanding", "book_value", "book_value_rolls", "claim_value_total", "claim_value", "material_value", "service_value",
    "output_value", "service_amount", "service_cost", "planned_service_cost", "tariff", "tariff_rate", "tariff_total",
    "tariff_plan", "tariff_original", "tariff_base_equivalent", "tariff_actual", "aux_total", "costing",
    "amount_suggested", "absorbed_service_value", "cost_estimate", "actual_cost", "cost_allocated", "unit_cost_before",
    "unit_cost_after", "value_before", "value_after", "delta_unit_cost", "delta_value", "gl_posting", "total_cost",
    "rate", "unit_value", "interco_unit_price", "unit_cost_snapshot", "transfer_price", "grade_impairment_amount",
    "shortfall_value", "output_unit_cost", "hpp_per_unit", "inventory_amount", "approved_amount", "net_amount",
    "credit_amount", "refund_amount", "compensation_amount", "impairment_amount", "nilai_buku", "nilai_barang", "stock_value",
    "nilai_belum_ditagih", "harga_ketik",   # PP-12 — retur ke pemasok
    "debit", "credit",   # rencana jurnal di rincian retur
    "ordered_value", "received_value", "returned_value", "cancelled_value", "payable_value", "estimated_value",   # rincian pesanan beli
    "gross_total", "net_total", "net_ppn", "billed_total", "unbilled_total", "total_outstanding", "grir_balance",
    "advance_balance", "total_spend", "po_total_value",   # kartu pemasok
    "credit_limit", "revenue",
    "global_price", "customer_price", "min_price", "floor_price", "effective_price",
    "items_discount_total", "blanket_value", "budget_check",   # isi pesanan beli
    "unbilled_received", "paid_total", "over_billed", "over_paid", "book_value_diff", "purchase_ytd", "value_sen",
    "pembulatan", "unlinked", "approved_net", "net_sekarang",   # PP-13, PP-22 — receh kontrabon, saldo barang belum ditagih tanpa PO, nilai yang disetujui
}) | KUNCI_GERBANG_BAYAR
#: PP-07 — kebalikan daftar di atas: angka yang BOLEH dibaca petugas gudang di pesanan pembelian, retur ke pemasok, penerimaan, tagihan, dan kontrabon.
#: Daftar isian uang selalu kalah cepat dari isian baru, jadi yang diperiksa kebalikannya (`nominal.angka_bukan_uang`): angka yang terbaca dan tidak ada
#: di sini = pemeriksa MERAH (`tests_mem/test_GB_PP07_gudang_angka_dikenal.py`). Isian baru: samarkan di atas, atau daftarkan di sini bila memang bukan
#: uang. Nama umum ditulis bersama induknya (`weekdays.value`); diawali titik = tepat di akar jawaban (`.total`).
ANGKA_BUKAN_UANG: Dict[str, frozenset] = {
    "jumlah barang": frozenset({
        "quantity", "quantity_base", "quantity_input", "qty", "qty_base", "base_qty", "doc_qty", "actual_qty", "actual_task_qty", "sum_task_qty", "expected_qty",
        "ordered_qty", "received_qty", "received_measure", "returned_qty", "rejected_qty", "cancelled_qty", "quarantine_qty", "remaining_qty", "called_qty",
        "contract_qty", "blanket_qty", "billed_qty", "unbilled_qty", "short_qty", "declared_qty", "counted_qty", "diff_qty", "accepted_qty", "tolerance",
        "declared_qty_total", "min_qty", "picked_qty", "shipped_qty", "quantity_before", "qc_accept_qty", "qc_reject_qty", "accept_qty", "reject_qty", "moved_qty", "replaced_qty", "out_qty", "by_qty", "final_qty", "qty_diff",
        "qty_remaining", "already_billed_qty", "returned_unbilled_qty", "billable_received", "billable_ordered", "actual_output_qty", "actual_byproduct_qty",
        "sisa_qty", "qty_belum_ditagih", "lines.measured", "lines.diff", ".expected", ".counted", ".extra", "sample_min",
        "vs_remaining", "options.remaining", "counted.qty", "declared.qty"}),
    "ukuran dan berat": frozenset({"length_initial", "length_remaining", "length_m", "length_yd", "length", "length_base", "weight_kg", "actual_kg", "expected_kg", "kg", "gsm_standard", "width_standard", "colors", "repeats"}),
    "jumlah roll": frozenset({
        "rolls", "qty_rolls", "qty_rolls_scanned", "received_rolls", "total_rolls", "inspected_rolls", "required_rolls", "declared_rolls", "counted_rolls", "diff_rolls", "flagged_rolls", "expected_rolls", "doc_rolls", "goods_back_regraded",
        "rejected_rolls_back_damaged"}),
    "hari": frozenset({
        "age_days", "net_days", "sla_days", "verify_sla_days", "window_days", "lead_time_days", "lead_time_days_default", "avg_lead_time_days", "age_threshold_days",
        "reminder_days_before", "unbilled_gr_age_days", "term_days", "days", "days_outstanding", "lewat_hari"}),
    "persen, susut, dan tarif": frozenset({
        "diff_pct", "issue_rate_pct", "block_pct", "warn_pct", "receive_variance_percent", "on_time_rate", "coverage_pct", "manual_pct", "variance_pct", "threshold_pct", "warn_threshold_pct", "max_deviation_pct", "line_qty_tolerance_pct", "tolerance_pct",
        "receive_tolerance_percent", "qty_tolerance_percent", "price_tolerance_percent", "restocking_fee_pct", "discount_percent", "order_discount_percent", "dp_percent",
        "ppn_rate", "price_variance_pct", "variance_percent", "sample_pct", "dpp_pembilang", "dpp_penyebut", "tarif", "efektif", "effective_rate", "jumlah_pct", "harga_pct", "fill_rate", "quality_rate", "reject_rate", "rating", "match.score"}),
    "faktor satuan": frozenset({"factor", "faktor", "supplier_conv_factor", "unit_factor"}),
    "banyaknya dokumen atau baris": frozenset({
        ".total", ".pages", "count", "all", "tagihan", "item_count", "bill_count", "return_count", "po_count", "call_off_count", "installment_count", "price_list_count",
        "open_po_count", "total_pos", "delivered_pos", "billable_count", "disputed_count", "due_soon_count", "overdue_count", "scheduled_count", "unscheduled_count",
        "waiting_count", "unbilled_gr_po_count", "unbilled_gr_overdue", "grn_count", "claims", "lines", "items_more", "lines_more", "node_count", "edge_count",
        "truncated", "open_blockers", "open_grns", "closed_grns", "waiting_tasks", "started_legacy", "confirmed", "manual_override", "variance_flagged",
        "inspection.checked", "inspection.total", "pl_check.corrected", "pl_check.uncertain", "telat", "exceptions_count", "pending_count", "confirmed_count", "ocr_lines_corrected", "ocr_lines_total", "ocr_reads",
        "grn_with_issue", "not_arrived", "over_remaining", "rolls_mismatch", "short_lines", "changes", "items", "bills",
        "bills_count", "same_product_lines", "reversal_jes"}),
    "urutan, halaman, dan versi": frozenset({
        "page", "page_size", "version", "hitung_ke", "level", "depth", "order", "line", "line_no", "grn_line_no", "pr_line_no", "source_pr_line_nos", "approval_level_current",
        "approval_levels_total", "levels", "sort", "seq", "bytes", "attachments.size", "weekdays.value", "step_seq"}),
    "aturan isian": frozenset({"aksi_tahan.minimal"}),   # PP-06 — berapa huruf alasan menahan atau melepas roll
}
#: Isian berupa peta (nama kuncinya id, satuan, atau status dokumen): isinya jumlah barang atau banyaknya dokumen.
PETA_BUKAN_UANG = frozenset({"roll_qtys", "billed_qty_map", "quarantine_by_unit", "source_pr_lines", "by_status", "by_payment", "counts", "locale_votes", "board.summary"})
#: Isian riwayat perubahan (`{field, from, to}`) yang nilai lama dan barunya bukan uang.
PERUBAHAN_BUKAN_UANG = frozenset({"item_qty"})
#: Riwayat perubahan dokumen (`{field, label, from, to}`): `field` yang nilai lama dan barunya uang walau namanya tidak menyebut harga.
PERUBAHAN_UANG = frozenset({"total", "grand_total"})
#: Akhir jalur yang isinya hitungan dokumen per status untuk lencana tab (`paid`, `credit_settled` = berapa dokumen), bukan
#: uang: tidak pernah disamarkan.
HITUNGAN_DOKUMEN = "/status-counts"
#: Jalur di luar pintu gudang yang dibaca orang gudang dan memuat harga: pesanan, data barang, kasir, pemasok, serta (G2-D)
#: permintaan pembelian, RFQ, antar-PT, produksi, makloon, dan R&D. PT-nya tetap menurut penugasan. Harga yang diisi
#: pembacanya sendiri di permintaan pembelian & RFQ tetap terbaca (`nominal.kembalikan_isian_sendiri`).
UANG_GUDANG_BACAAN = ("/api/sales-orders", "/api/purchase-orders", "/api/products", "/api/product-templates", "/api/sample-prices",
                      "/api/pos/", "/api/supplier", "/api/return-dispositions", "/api/purchase-requisitions", "/api/rfqs",
                      "/api/interco", "/api/production", "/api/makloon", "/api/rnd", "/api/process-recipes", "/api/po-variance-tasks", "/api/fulfillment",
                      "/api/contra-bons", "/api/vendor-bills")
#: Uang di tagihan, kontrabon, dan hutang per PO; namanya terlalu umum untuk berlaku di jalur lain.
_UANG_COCOK = frozenset({"selisih_rp", "selisih_sebelumnya", "dasar_rp", "abaikan_rp", "paling_besar_rp", "ppn_di_barang", "ppn_hitungan", "neto", "sisa_neto", "sisa_ppn"})   # PP-12 — pencocokan faktur dan nilai retur
_UANG_TAGIHAN = frozenset({
    "bills_total", "deductions_total", "deductions_applied", "credits_total", "net_payable", "claim_deduction", "claim_deduction_info", "payment_tolerance",
    "exceptions_value", "total_value", "unbilled_value", "billed_value", "cleared_value", "other_value", "waiting_value", "scheduled_value", "due_soon_value", "disputed_value",
    "approval_threshold", "approval_threshold_rupiah", "value_tolerance_rupiah", "bills_outstanding", "landed_cost_outstanding", "debit_notes_open", "expected_gl",
    "gl_balance", "unexplained", "total_balance", "filtered_balance", "ledger_balance", "unlinked_balance", "unposted_variance", "balance", "sen"}) | _UANG_COCOK
#: G2-D — kunci uang yang hanya berarti uang di jalur itu (di tempat lain namanya dipakai untuk jumlah barang).
UANG_GUDANG_JALUR: Dict[str, frozenset] = {
    "/api/purchase-orders": frozenset({"aging", "0-30", "31-60", "61-90", ">90"}) | _UANG_COCOK,   # hutang per umur; isian tagihan dari PO
    "/api/contra-bons": _UANG_TAGIHAN, "/api/suppliers": _UANG_TAGIHAN, "/api/vendor-bills": _UANG_TAGIHAN,
    "/api/goods-receipts": frozenset({"spent_usd", "budget_usd", "remaining_usd"}),   # biaya baca foto surat jalan
    "/api/interco": frozenset({"cost", "cost_total", "returned_cost", "margin_pct", "assets", "liabilities", "equity", "opex", "cogs", "urp",
                               "ic_balance", "principal", "total_debit", "total_credit", "returned_tax", "refund_due",
                               "outstanding_total", "total_applied", "outstanding_lent", "outstanding_borrowed", "min_charge"}),
    "/api/production": frozenset({"value", "produced_value", "material_cost", "overhead_per_unit", "overhead_cost"}),
    "/api/process-recipes": frozenset({"default_tariff", "aux_cost", "aux_cost_default", "min_charge"}),
    "/api/supplier-contracts": frozenset({"min_charge"}),
    "/api/makloon": frozenset({"default_tariff", "aux_cost", "aux_cost_default", "bill_total", "service_bill_total",
                               "service_ap_outstanding", "total_service_cost", "min_charge",
                               # G1-H — nilai order dan pengajuan persetujuannya
                               "approval_amount", "from_amount", "amount", "material_est_price", "material_price"}),
    "/api/rnd": frozenset({"cost_total", "sample_cost", "material_cost", "margin_pct"}),
    "/api/rfqs": frozenset({"price_map"}),
    "/api/purchase-requisitions": frozenset({"est_value"}),
}
#: P1-E — jenis kabar → kelompok nominal angka di isinya (dibaca `nominal.kabar_untuk` bila pengirimnya tidak menyebut):
#: isi kabar permintaan internal yang terkirim sebelum taksirannya memakai harga jual.
KABAR: Dict[str, Tuple[str, ...]] = {"internal_request_submitted": ("harga_pokok",)}
#: G3-A — layar tujuan kabar tentang uang penerimanya sendiri (uang muka, kas kecil): tidak disamarkan bagi orang gudang.
KABAR_UANG_SENDIRI = ("petty-cash", "cash-management", "cash-counts", "cash-advance")
#: Jalur gudang yang angka uangnya diisi petugasnya sendiri (ongkos kirim & ongkos jemput) — bukan harga barang.
UANG_GUDANG_BEBAS = (r"^/api/logistics(/|$)", r"^/api/sales-returns-manifests(/|$)", r"^/api/sales-returns/[^/]+/logistics$",
                     # G8-B — kalimat yang ditulis orang untuk rekannya di tugas ("ongkos bongkar Rp 50.000")
                     r"^/api/todo/tasks(/|$)", r"^/api/kerja/obrolan/tugas/")
#: UAT 24 Okt (P2.5) — biaya kontrak/margin/pemasok Pesanan Khusus yang dibuang tanpa `od_pricing.view_cost` (kelompok
#: harga pokok; dibaca `od_pricing_service`).
KUNCI_BIAYA_OD = frozenset({"cost_price", "margin_pct", "default_margin_pct", "supplier_id", "supplier_name",
                            "contract_number", "contract_id", "harga_pokok", "rnd_supplier", "supplier_colors",
                            "partner_name", "unit_cost", "comparator_unit_price", "margin_actual_pct", "loss",
                            "loss_lines", "revalidation_ref", "eta_warning",
                            # G1-H (X1-04) — rincian biaya jalur makloon (bahan + jasa) dan keterangannya
                            "cost_kind", "material_cost_unit", "service_cost_unit", "cost_incomplete", "cost_note",
                            "cost_estimated", "cost_missing_product_id",
                            "cost_at_lock", "winner_name", "actual_profit"})
KUNCI_BIAYA_BARIS_SO_OD = frozenset({"cost_price", "margin_pct", "unit_cost"})
#: MN-T3 (K-18) — nominal kredit/piutang kartu pelanggan yang DIKOSONGKAN tanpa izin bagian ringkasan (kelompok piutang;
#: dibaca `party_card`). Bagian kartu yang tertutup sama sekali tetap K-18; angka di bagian terbuka ikut redaktor.
#: G4-A — kunci uang daftar Surat Jalan kartu (harga pesanan per barang, nilai tagihan SJ).
KUNCI_KARTU_SJ = frozenset({"price", "billed_amount"})
#: Gelombang besar G5-C (S15) — rincian pelanggan (`services/rincian_pelanggan.py`): belanja, barang, faktur, harga, retur.
KUNCI_RINCIAN_PELANGGAN = frozenset({"nilai", "nilai_sebelumnya", "nilai_semua", "rata_rata", "harga_terakhir", "belum_lunas",
                                     "lewat", "berikutnya_jumlah"})
#: G4-A — kunci uang daftar kartu kelompok piutang (denda, kasus, rekening koran) — `debit` tidak cocok pola uang.
KUNCI_KARTU_PIUTANG = frozenset({"amount", "debit", "credit", "balance", "opening_balance", "closing_balance",
                                 "penalty_amount", "base_amount", "accrued", "paid_amount", "outstanding"})
KUNCI_KARTU_PELANGGAN = ("credit_limit", "deposit_balance", "ar_outstanding", "outstanding", "overdue_amount",
                         "available_credit", "store_credit_balance", "credit")

#: G5-A (Kartu Bagian 2) — rekening koran gabungan pelanggan (piutang + titipan & saldo kredit + posisi bersih: rantai
#: pesanan × piutang, sama dengan rekening koran pelanggan, M36 d), posisi bersih kepala kartu pelanggan (angka PER
#: PELANGGAN → `piutang`), rekening koran & posisi bersih pemasok (`hutang`).
KUNCI_RK_GABUNGAN = frozenset({"piutang", "titipan", "bersih", "saldo_piutang", "saldo_titipan", "debit", "credit",
                               "balance", "opening_balance", "closing_balance"})
KUNCI_POSISI_PELANGGAN = frozenset({"piutang", "uang_muka_pesanan", "titipan", "titipan_siap", "titipan_menunggu",
                                    "saldo_kredit", "titipan_total", "bersih", "overdue"})
KUNCI_PEMASOK_BERSIH = frozenset({"hutang", "uang_muka", "saldo_hutang", "saldo_uang_muka", "bersih", "nota_debit",
                                  "potongan", "overdue", "due_soon",
                                  # G5 perbaikan akhir (C-1) — jaminan vendor biaya: angka kepala & bagian rekening koran
                                  # (objek `{opening_balance, rows[debit, credit, balance], closing_balance}` ikut tersamar)
                                  "jaminan", "debit", "credit", "balance", "opening_balance", "closing_balance"})

#: Tinjauan akhir G3 (M-3) — uang baru G3-E (E1 "Catat dari mutasi", E2 aset tetap & penyusutan) terdaftar sejak lahir pada
#: kelompoknya (`kas_bank` / `laporan_keuangan`, keduanya masih `rencana`: tidak ada yang disamarkan sampai izinnya lahir
#: di G9-A — paket itu tidak perlu menebak jalurnya).
KUNCI_CATAT_MUTASI = frozenset({"amount", "nominal", "debit", "credit", "saldo", "balance", "selisih", "sisa",
                                # G6-C (RB-2) — "Buat tagihan biaya dari mutasi ini": batas orang kedua & total tagihan
                                "batas_nominal", "grand_total", "total"})
#: G5-C (KK-1/BK-1) — dokumen kas kecil (pengeluaran berkategori, klaim reimbursement) dan bukti kas BKK/BKM: kelompok
#: `kas_bank` (keputusan M41 a: kas & bank kelompok sendiri; status `rencana`, terdaftar sejak lahir).
KUNCI_KAS_KECIL = frozenset({"amount", "ppn_termasuk", "total", "total_amount", "nominal", "debit", "credit",
                             "batas_tanpa_tagihan", "batas_orang_kedua", "batas_nominal", "sisa"})
KUNCI_ASET_TETAP = frozenset({"acquisition_cost", "salvage_value", "book_value", "net_book_value",
                              "accumulated_depreciation", "monthly_depreciation", "next_depreciation", "first_amount",
                              "transferred_book_value", "gross_cost", "cost", "amount", "total_amount", "value",
                              # G6-C (AT-2) — pelepasan berdokumen, ADP, kontribusi tagihan
                              "proceeds", "ppn_amount", "gain_loss", "total_received", "receivable", "received",
                              "receivable_outstanding", "in_progress_cost", "disposal_gain_loss", "accumulated"})
#: G6-A T6 (MK-1) — rekonsiliasi WIP makloon & GR/IR (`makloon_rekon_service`): saldo akun & buku pembantu (laporan
#: keuangan) dan nilai barang di mitra / nilai WIP per SPK (harga pokok).
KUNCI_REKON_WIP = frozenset({"saldo_akun", "roll_di_mitra", "terikat_langkah", "roll_yatim", "jasa_murni_tertunda",
                             "buku_pembantu", "selisih", "nilai_di_mitra", "nilai_wip", "po", "makloon",
                             "tak_terhubung", "tagihan_jasa_menunggu_faktur", "selisih_makloon",
                             "potongan_kontrabon"})
#: G6-B (MK-2) — jawaban cocokkan/ajukan/putuskan faktur jasa makloon: total hutang, selisih terhadap nilai diterima,
#: potongan uang muka mitra (`potongan_uang_muka.nominal`).
KUNCI_FAKTUR_JASA_MAKLOON = frozenset({"grand_total", "selisih", "nominal", "net_amount", "ppn_amount", "amount"})
#: G6-A (VB-3) — templat berulang: nominal baris, PPN, total templat, nominal draf terakhir/riwayat draf.
KUNCI_TEMPLAT = frozenset({"amount", "ppn_amount", "total", "grand_total", "total_debit", "debit", "credit"})
#: G6-A — daftar periksa tutup buku: angka rupiah di `rincian` butir (rekonsiliasi WIP & GR/IR, hutang per jenis, dana
#: dalam perjalanan, uang muka, tunai belum disetor) + kalimat "Rp …". `value` butir TIDAK didaftar (kebanyakan hitungan
#: dokumen; butir rupiah lama — suspense, neraca saldo, stok — dirinci ulang saat kelompok ini aktif, G9-A).
KUNCI_TUTUP_BUKU = KUNCI_REKON_WIP | frozenset({"total", "saldo", "daftar", "expected_gl", "gl_balance", "unexplained",
                                               "bills_outstanding", "landed_cost_outstanding", "debit_notes_open"})
#: G6-A putaran perbaikan 1 (T6 I-1) — butir `wip_makloon_cocok` memuat angka rekonsiliasi yang SAMA dengan
#: `/finance/closing/wip-makloon` (`rekon_wip`, harga pokok aktif) → disamarkan per butir dengan kelompok yang sama:
#: rincian, `value`, dan kalimat "Rp …" butir itu (`JENIS[...]["butir"]`).
KUNCI_BUTIR_REKON_WIP = KUNCI_REKON_WIP | frozenset({"value"})

#: Jenis data → aturan penyamaran. `kelompok` = tuple (disamarkan bila SALAH SATU tersembunyi); `kunci` eksplisit;
#: `pola` = pakai `POLA_UANG`; `di` = hanya subpohon kunci akar ini (agregator: dasbor, kartu); `teks` = samarkan
#: "Rp …" di semua teks subpohon itu; `butir` = {`key` unsur `items` → jenis lain}: unsur itu disamarkan menurut jenis
#: lain tersebut (kelompoknya sendiri), terlepas dari kelompok jenis induk (daftar periksa tutup buku).
JENIS: Dict[str, Dict[str, Any]] = {
    "dokumen_penjualan": {"kelompok": ("harga_jual",), "kunci": KUNCI_PENJUALAN, "pola": True, "teks": True},
    "perubahan_pesanan": {"kelompok": ("harga_jual",), "kunci": KUNCI_PERUBAHAN_PESANAN, "pola": True, "teks": True},  # G6-B
    "dasbor": {"kelompok": ("harga_jual",), "kunci": KUNCI_PENJUALAN, "pola": True, "teks": True, "di": ("orders",)},
    "pelacak": {"kelompok": ("harga_jual",), "kunci": KUNCI_PENJUALAN, "pola": True, "teks": True, "di": ("rows",)},
    "kartu_pelanggan": {"kelompok": ("harga_jual",), "kunci": KUNCI_PENJUALAN, "pola": True, "teks": True,
                        "di": ("order_history", "document_history", "special_price_history", "sample_history",
                               "stats", "orders", "recent_orders")},
    "kpi_penjualan": {"kelompok": ("harga_jual",), "kunci": KUNCI_KPI_PENJUALAN, "pola": True, "teks": True},
    "penjualan_saya": {"kelompok": ("harga_jual", "piutang"), "kunci": KUNCI_PENJUALAN_SAYA, "pola": True, "teks": True},
    # Gelombang besar G5-A — Dasbor Penjualan: uang, persen perubahan, dan porsi (hitungan berkunci `angka`/`jumlah_…`).
    "dasbor_penjualan": {"kelompok": ("harga_jual",), "kunci": KUNCI_DASBOR_PENJUALAN, "pola": True, "teks": True},
    "ekatalog": {"kelompok": ("harga_jual",), "kunci": frozenset({"harga"}), "pola": True, "teks": True},   # G8-A
    # P1-E — Permintaan Internal: taksiran = harga jual × jumlah; nilai kontrak antar-PT ikut (`price_preview`).
    "permintaan_internal": {"kelompok": ("harga_jual",), "kunci": frozenset({"est_value", "open_value", "price_preview"}),
                            "pola": False, "teks": True},
    "nilai_wip": {"kelompok": ("harga_pokok",), "kunci": KUNCI_WIP, "pola": False, "teks": False},
    "perkiraan_hasil": {"kelompok": ("harga_pokok", "harga_beli"), "kunci": KUNCI_PERKIRAAN, "pola": False,
                        "teks": True},   # G5-D (O12-4)
    "setor_pajak": {"kelompok": ("laporan_keuangan",), "kunci": KUNCI_SETOR_PAJAK, "pola": True, "teks": True},
    "catat_mutasi": {"kelompok": ("kas_bank",), "kunci": KUNCI_CATAT_MUTASI, "pola": True, "teks": True},
    # Putaran susulan (M36 d) — `kecuali` = isian yang tidak pernah disamarkan (per pelanggan, piutang); `baris_bebas_kind`
    # = objek ber-`kind` ini dibiarkan utuh. Selain itu seluruh respons dijalani (gagal-tertutup).
    "piutang_pesanan": {"kelompok": PIUTANG_PESANAN, "kunci": KUNCI_PENJUALAN | KUNCI_PIUTANG_PESANAN, "pola": True,
                        "teks": True},
    # Rencana dan tagihan satu pesanan di rinciannya. Nota denda (`penalties`) tetap kelompok `piutang`, sama dengan kartu pelanggan.
    "jadwal_pesanan": {"kelompok": PIUTANG_PESANAN, "kunci": KUNCI_PENJUALAN | KUNCI_PIUTANG_PESANAN, "pola": True, "teks": True,
                       "di": frozenset({"plan", "tagihan", "next_due", "overdue"})},
    "meja_kredit": {"kelompok": PIUTANG_PESANAN, "kunci": KUNCI_PENJUALAN | KUNCI_PIUTANG_PESANAN, "pola": True,
                    "teks": True, "kecuali": MEJA_KREDIT_ISIAN_PELANGGAN,
                    "baris_bebas_kind": MEJA_KREDIT_BARIS_PELANGGAN},
    # Putaran susulan 2 — dokumen di balik satu sel capaian (`amount` per dokumen penjualan/kwitansi + `sum`).
    "capaian_sumber": {"kelompok": ("harga_jual",), "kunci": frozenset({"amount", "sum"}), "pola": True,
                       "teks": True},
    "kalimat_piutang_pesanan": {"kelompok": PIUTANG_PESANAN, "kunci": frozenset(), "pola": False, "teks": True},
    # Tunai yang belum dibayar per toko: satu pesanan tunai saja sudah sama dengan nilai pesanannya, jadi ikut rantai pesanan.
    "tunai_toko": {"kelompok": PIUTANG_PESANAN, "kunci": frozenset({"tunai_belum_dibayar"}), "pola": False, "teks": False},
    "capaian_piutang": {"kelompok": PIUTANG_PESANAN, "kunci": frozenset({"sisa_piutang", "lewat_tempo"}),
                        "pola": False, "teks": False},
    "aset_tetap": {"kelompok": ("laporan_keuangan",), "kunci": KUNCI_ASET_TETAP, "pola": True, "teks": True},
    # G4-A (Kartu Bagian 1; 12-NM-07) — daftar kartu pihak. Kolom tidak pernah hilang: angka → "••••" per kelompok.
    # Pesanan, Surat Jalan, jadwal tagihan = rantai pesanan (harga, total, bayar, sisa, nilai tagihan SJ; M36 d).
    # Kunci akar amplop berhalaman (mis. `totals` jadwal tagihan) ikut disamarkan oleh `nominal._akar_amplop`.
    "kartu_pesanan": {"kelompok": ("harga_jual", "piutang"), "kunci": KUNCI_PENJUALAN | KUNCI_KARTU_SJ, "pola": True,
                      "teks": True},
    # Gelombang besar G5-C (S15) — ringkasan belanja, barang yang sering dibeli, faktur, harga khusus, dan retur satu toko.
    "rincian_pelanggan": {"kelompok": ("harga_jual", "piutang"), "kunci": KUNCI_PENJUALAN | KUNCI_RINCIAN_PELANGGAN,
                          "pola": True, "teks": True},
    # Denda, kasus, rekening koran pelanggan — kelompok `piutang` (rencana; izin lahir G9-A).
    "kartu_piutang": {"kelompok": ("piutang",), "kunci": KUNCI_KARTU_PIUTANG, "pola": True, "teks": True},
    # Kartu pemasok: kepala `/360`, tagihan, kontrabon, pembayaran — `hutang` (+ `harga_beli` untuk PO di `/360`).
    "kartu_hutang": {"kelompok": ("hutang", "harga_beli"), "kunci": frozenset(), "pola": True, "teks": True},
    # PO, retur beli, biaya masuk — `harga_beli` (rencana).
    "kartu_pembelian": {"kelompok": ("harga_beli",), "kunci": frozenset(), "pola": True, "teks": True},
    # Penerimaan barang (GRN) di kartu pemasok — qty, roll, satuan; tanpa nominal (terdaftar supaya isian uang baru
    # di daftar ini wajib diklasifikasi ulang).
    "kartu_penerimaan": {"kelompok": (), "kunci": frozenset(), "pola": False, "teks": False},
    "kas_lama": {"kelompok": ("kas_bank",), "kunci": KUNCI_KAS_LAMA, "pola": False, "teks": True},   # G4-B T4 (B5)
    # G5-A — Kartu Bagian 2 (rekening koran gabungan, posisi bersih, rekening koran pemasok).
    "rk_gabungan": {"kelompok": PIUTANG_PESANAN, "kunci": KUNCI_PIUTANG_PESANAN | KUNCI_RK_GABUNGAN, "pola": True,
                    "teks": True},
    "posisi_pelanggan": {"kelompok": ("piutang",), "kunci": KUNCI_POSISI_PELANGGAN, "pola": True, "teks": True},
    "pemasok_bersih": {"kelompok": ("hutang",), "kunci": KUNCI_PEMASOK_BERSIH, "pola": True, "teks": True},
    "kas_kecil_dokumen": {"kelompok": ("kas_bank",), "kunci": KUNCI_KAS_KECIL, "pola": True, "teks": True},   # G5-C
    "bukti_kas": {"kelompok": ("kas_bank",), "kunci": KUNCI_KAS_KECIL, "pola": True, "teks": True},   # G5-C (BK-1)
    # G5-B (E7 + VB-4) — uang muka pemasok (dokumen UMP, sisa, pemakaian, uang muka tersedia saat bayar tagihan).
    "uang_muka_pemasok": {"kelompok": ("hutang",), "kunci": KUNCI_UANG_MUKA, "pola": True, "teks": True},
    # G6-A (MK-1, BR-05) — rekonsiliasi WIP makloon & GR/IR (seksi Tutup Buku) dan daftar periksa tutup buku.
    "rekon_wip": {"kelompok": ("laporan_keuangan", "harga_pokok"), "kunci": KUNCI_REKON_WIP, "pola": False,
                  "teks": True},
    "tutup_buku": {"kelompok": ("laporan_keuangan",), "kunci": KUNCI_TUTUP_BUKU, "pola": False, "teks": True,
                   "butir": {"wip_makloon_cocok": "butir_rekon_wip", "stok_cocok": "butir_nilai_stok",
                             # tinjauan akhir G6 (pihak I-3) — angka cek harian buku pembantu per buku
                             "buku_pembantu_cocok": "cek_buku_pembantu"}},
    "butir_rekon_wip": {"kelompok": ("laporan_keuangan", "harga_pokok"), "kunci": KUNCI_BUTIR_REKON_WIP, "pola": False,
                        "teks": True},
    # Putaran perbaikan 1 R1.8 (putusan lead) — butir `stok_cocok`: nilai stok vs akun persediaan = harga pokok.
    "butir_nilai_stok": {"kelompok": ("laporan_keuangan", "harga_pokok"), "kunci": frozenset({"value"}), "pola": False,
                         "teks": True},
    # G6-A (VB-3) — templat berulang: tagihan biaya (hutang) dan jurnal berulang (laporan keuangan).
    "templat_tagihan": {"kelompok": ("hutang",), "kunci": KUNCI_TEMPLAT, "pola": True, "teks": True},
    "templat_jurnal": {"kelompok": ("laporan_keuangan",), "kunci": KUNCI_TEMPLAT, "pola": True, "teks": True},
    # G6-D T7 (E8) — cek harian buku pembantu: saldo akun, buku pembantu, selisih per buku & per pihak (`laporan_keuangan`,
    # `rencana`: terdaftar sejak lahir, disamarkan sesudah izinnya lahir di G9-A).
    "cek_buku_pembantu": {"kelompok": ("laporan_keuangan",), "kunci": KUNCI_CEK_PEMBANTU, "pola": True, "teks": True},
    # G6-B (MK-2) — cocokkan / ajukan / putuskan faktur jasa makloon: total hutang, selisih, potongan uang muka (hutang).
    "faktur_jasa_makloon": {"kelompok": ("hutang",), "kunci": KUNCI_FAKTUR_JASA_MAKLOON, "pola": True, "teks": True},
}
#: Jalur API (regex atas path) → jenis. Urutan = prioritas (pertama cocok). `meja:<meja>` = antrean meja
#: (`ANTREAN`); jenis lain = `JENIS`. Jalur yang tidak terdaftar tidak disentuh.
JALUR: List[Tuple[str, str]] = [
    (r"^/api/sales-orders/[^/]+/(changes|change-preview|change-context)$", "perubahan_pesanan"),   # G6-B
    (r"^/api/amendments(/|$)", "perubahan_pesanan"),
    (r"^/api/sales-orders(/|$)", "dokumen_penjualan"),
    (r"^/api/sample-orders/desk$", "meja:sample"),
    (r"^/api/sample-orders(/|$)", "dokumen_penjualan"),
    (r"^/api/price-approvals(/|$)", "dokumen_penjualan"),
    (r"^/api/special-orders(/|$)", "dokumen_penjualan"),
    (r"^/api/dashboard$", "dasbor"),
    (r"^/api/desks/so-tracker$", "pelacak"),
    (r"^/api/sales-admin/desk$", "meja:sales_admin"),
    (r"^/api/finance/desk$", "meja:finance"),
    (r"^/api/desks/me$", "meja:me"),
    (r"^/api/kerja/kotak$", "meja:me"),   # G8-B — antrean yang sama, disusun ulang
    (r"^/api/md/desk$", "meja:md"),
    (r"^/api/warehouse-admin/desk$", "meja:warehouse_admin"),
    (r"^/api/customers/[^/]+/360$", "kartu_pelanggan"),
    (r"^/api/customers$", "tunai_toko"),
    # G5-A (Kartu Bagian 2) — rekening koran gabungan (rantai pesanan), posisi bersih kepala kartu (per pelanggan),
    # rekening koran & posisi bersih pemasok.
    (r"^/api/customers/[^/]+/statement/combined$", "rk_gabungan"),
    (r"^/api/customers/[^/]+/net-position$", "posisi_pelanggan"),
    (r"^/api/suppliers/[^/]+/(statement|net-position)$", "pemasok_bersih"),
    # G5-A T1/T2 — titipan pelanggan per PT (`by_entity`) dan laporan titipan (tanpa pesanan) → kelompok piutang.
    (r"^/api/ar-receipts/deposit$", "kartu_piutang"),
    (r"^/api/customers/[^/]+/payment-reports$", "kartu_piutang"),
    # Putaran susulan (M36 d) — angka PER PESANAN di rantai piutang (per pelanggan tetap `piutang`, lihat atas).
    (r"^/api/customers/[^/]+/(statement|reminder-text|billing-schedule)$", "piutang_pesanan"),
    (r"^/api/payment-plans/by-doc/", "jadwal_pesanan"),                          # panel jadwal di rincian pesanan
    # Daftar, rincian, dan jawaban ubah/batal rencana. `preview` tidak: yang menyusun jadwal bekerja dengan angkanya; `accrue` = nota denda.
    (r"^/api/payment-plans(?!/(preview|meta|[^/]+/accrue)$)(/|$)", "piutang_pesanan"),
    (r"^/api/collection-(worklist|reminders)$", "piutang_pesanan"),              # baris = satu pesanan
    (r"^/api/credit-desk$", "meja_kredit"),                                      # `lines[]` + baris per pesanan
    (r"^/api/customers/[^/]+/credit-status$", "kalimat_piutang_pesanan"),        # "… senilai Rp …"
    (r"^/api/incentive/achievement$", "capaian_piutang"),                        # `sisa_piutang`, `lewat_tempo`
    (r"^/api/incentive/achievement/sources$", "capaian_sumber"),                 # susulan 2 — dokumen per sel
    # susulan 2 — kwitansi (daftar, rincian, pesanan terbuka untuk alokasi = sisa per pesanan); saldo titipan per
    # PELANGGAN (`/deposit`) tidak (pertanyaan pemilik)
    (r"^/api/ar-receipts(?!/deposit$)(/|$)", "piutang_pesanan"),
    (r"^/api/payment-variances/assess$", "piutang_pesanan"),                     # putaran terakhir — takaran selisih
    # Tinjauan akhir G3 (I-2) — layar harga jual yang dulu terlewat. Retur jual: daftar, rincian, dan panel uangnya
    # (nota kredit, kompensasi, rugi turun grade, penyelesaian per roll); jalur pembuatan retur (qty terkirim
    # `remaining`, pemilih SO, hitungan status, kamus) sengaja TIDAK terdaftar supaya pekerjaan non-harga tetap jalan.
    # Putaran susulan — SELURUH awalan (rincian, sub-rute, respons aksi POST yang mengembalikan dokumen utuh). Dikecualikan
    # HANYA rute pembuatan yang memantulkan qty/masukan (`returnable` qty terkirim `remaining`, pemilih SO, dua simulasi)
    # dan ongkir `/{id}/logistics` (biaya logistik, bukan harga jual; layar menyimpan ulang isian → penanda jadi 0).
    (r"^/api/sales-returns(?!/(returnable|eligible-orders|cutloss/simulate|discount/simulate|[^/]+/logistics)$)(/|$)",
     "dokumen_penjualan"),
    (r"^/api/credit-notes(/|$)", "piutang_pesanan"),                             # M36 d — nota kredit per pesanan
    (r"^/api/reports/(summary|top-customers|order-velocity|reservation-funnel)$", "kpi_penjualan"),   # M36 b
    (r"^/api/sales-admin/orders/[^/]+/fulfillment$", "dokumen_penjualan"),          # `order_preview` (US16)
    (r"^/api/sales/keep-pending$", "dokumen_penjualan"),   # M-5 (sapuan) — antrean Keep & Pending: total per SO
    (r"^/api/documents/relations/sales_order/", "dokumen_penjualan"),               # linimasa proses SO (EPIC6)
    # M-5 (sapuan semua GET) — riwayat komisi per periode memuat omzet pesanan sales (komisi = % × omzet, rantai M36 d).
    (r"^/api/sales/(kpi|order-dashboard|my-rank|leaderboard|commission-history)$", "kpi_penjualan"),
    # G4-A (Kartu Bagian 1) — daftar kartu pelanggan & pemasok.
    #   (jadwal tagihan & rekening koran: entri M36 d di atas menang — rantai harga jual × piutang.)
    (r"^/api/customers/[^/]+/card/(orders|shipments)$", "kartu_pesanan"),
    (r"^/api/customers/[^/]+/card/(penalties|cases)$", "kartu_piutang"),
    (r"^/api/customers/[^/]+/card/(summary|products|invoices|prices|returns)$", "rincian_pelanggan"),   # G5-C (S15)
    (r"^/api/suppliers/[^/]+/360$", "kartu_hutang"),
    (r"^/api/suppliers/[^/]+/card/(tagihan|kontrabon|pembayaran)$", "kartu_hutang"),
    (r"^/api/suppliers/[^/]+/card/(po|retur|biaya_masuk)$", "kartu_pembelian"),
    (r"^/api/suppliers/[^/]+/card/penerimaan$", "kartu_penerimaan"),
    (r"^/api/home/(sales|manager|admin)$", "kpi_penjualan"),
    (r"^/api/penjualan-saya(/|$)", "penjualan_saya"),   # G4-E (N2-b)
    (r"^/api/penjualan(/|$)", "dasbor_penjualan"),   # Gelombang besar G5-A — Dasbor Penjualan
    (r"^/api/ekatalog(/|$)", "ekatalog"),               # G8-A — e-katalog, sisi sales
    (r"^/api/internal-requests(/|$)", "permintaan_internal"),   # P1-E
    (r"^/api/makloon-wip(/|$)", "nilai_wip"),
    (r"^/api/makloon-perkiraan(/|$)", "perkiraan_hasil"),   # G5-D (O12-4) — HPP perkiraan hasil jadi
    (r"^/api/tax/remittances(/|$)", "setor_pajak"),
    # M-3 — G3-E1 catat dari mutasi (pilihan jenis + pencatatan/persetujuan) dan G3-E2 aset tetap (daftar, ringkasan,
    # rincian, jadwal penyusutan, jalankan penyusutan); kelompok `rencana`.
    (r"^/api/bank-reconciliation/lines/[^/]+/catat(-pilihan|/[a-z-]+)?$", "catat_mutasi"),
    (r"^/api/fixed-assets(/|$)", "aset_tetap"),
    (r"^/api/bank-accounts/kas-lama(/|$)", "kas_lama"),   # G4-B T4 (B5) — penetapan kas lama tanpa rekening
    (r"^/api/kas-kecil/(pengeluaran|reimbursement)(/|$)", "kas_kecil_dokumen"),   # G5-C (KK-1) — kas kecil
    (r"^/api/bukti-kas(/|$)", "bukti_kas"),   # G5-C (BK-1) — Bukti Kas Keluar/Masuk
    (r"^/api/supplier-prepayments(?!/meta$)(/|$)", "uang_muka_pemasok"),   # G5-B (E7 + VB-4) — uang muka pemasok
    (r"^/api/finance/closing/wip-makloon$", "rekon_wip"),     # G6-A T6 (MK-1)
    (r"^/api/finance/closing/checklist$", "tutup_buku"),      # G6-A — butir rupiah daftar periksa
    (r"^/api/recurring-bills(/|$)", "templat_tagihan"),       # G6-A (VB-3) — templat tagihan berulang
    (r"^/api/recurring-journals(/|$)", "templat_jurnal"),     # G6-A (VB-3) — templat jurnal berulang
    (r"^/api/finance/subledger-check(/|$)", "cek_buku_pembantu"),   # G6-D T7 (E8) — cek harian buku pembantu
    # G6-B (MK-2) — faktur jasa makloon: cocokkan, ajukan selisih, setujui/tolak selisih.
    (r"^/api/makloon-orders/[^/]+/steps/\d+/service-invoice(/(approve|reject))?$", "faktur_jasa_makloon"),
    (r"^/api/repair-orders/[^/]+/service-invoice(/(approve|reject))?$", "faktur_jasa_makloon"),   # P1-A
    # Pusat Dokumen: daftar per jenis cetak — kelompok = `CETAK[jenis]` (G1 parkir: total tagihan di daftar).
    (r"^/api/pdf/documents/(?P<doc>[a-z_]+)$", "cetak_daftar"),
    # Pusat Persetujuan (agregator 07 §3.2-1): antrean SO menunggu ACC, papan per jenis, ringkasan lintas jenis.
    (r"^/api/approvals/queue$", "dokumen_penjualan"),
    (r"^/api/approvals/queue-board/(?P<doc>[a-z_]+)$", "papan_setuju"),
    (r"^/api/approvals/backlog$", "papan_setuju"),
]
#: Antrean Pusat Persetujuan (`approval_backlog_service.QUEUES`, kunci) → kelompok nilai barisnya · `None` = tanpa
#: nominal. Kunci baru wajib diklasifikasi (uji T6).
PAPAN_SETUJU: Dict[str, Optional[Tuple[str, ...]]] = {
    "customer_dormancy": None,   # PLB-T6 — kasus toko tanpa belanja, tanpa nominal
    "customer_claim": None,      # PLB-T8 — permintaan pegang toko lepas, tanpa nominal
    "customer_verification": None,   # PLB-T9 — verifikasi toko, tanpa nominal
    "bs_hapus": ("harga_pokok",),    # BSK-T10 — penghapusan BS: nominal = nilai buku barang (costing.view)
    "sales_order": ("harga_jual",), "so_cancel": ("harga_jual",), "price": ("harga_jual",),
    "sales_return": ("harga_jual",), "special_order": ("harga_jual",), "so_verify": ("harga_jual",),
    "payment_variance": ("harga_jual", "piutang"), "credit_override": ("harga_jual", "piutang"),
    "od_cancel_credit_note": ("harga_jual",), "sales_return_exception": ("harga_jual",),
    "purchase_order": ("harga_beli",), "purchase_requisition": ("harga_beli",), "purchase_return": ("harga_beli",),
    "makloon_order": ("harga_beli",),   # G1-H — nilai order makloon yang menunggu persetujuan
    "landed_cost": ("harga_beli",), "makloon_claim": ("harga_beli",), "makloon_loss": ("harga_pokok",),
    "po_variance": ("harga_beli",), "vendor_bill": ("hutang", "harga_beli"), "contra_bon_verify": ("hutang",),
    "expense_bill": ("hutang",),   # G4-C T9 — tagihan biaya menunggu ACC
    "supplier_prepayment": ("hutang",),   # G5-B — uang muka pemasok menunggu ACC
    "contra_bon_approve": ("hutang",), "contra_bon_dispute": ("hutang",), "amendment": ("harga_jual", "hutang"),
    "interco": ("harga_pokok",), "interco_return": ("harga_pokok",), "transfer": ("harga_pokok",),
    "cash_advance": ("kas_bank",), "cash_advance_settlement": ("kas_bank",), "fund_transfer": ("kas_bank",),
    "pindah_saldo_kas": ("kas_bank",), "pindah_uang_muka_pemasok": ("hutang",), "cash_out_request": ("kas_bank",),
    "cash_count": ("kas_bank",), "journal_proposal": ("laporan_keuangan",), "period_unlock": None,
    "petty_expense": ("kas_bank",),   # G5-C — pengeluaran kas kecil menunggu persetujuan
    "reimbursement": ("kas_bank",),   # G5-C — klaim reimbursement karyawan menunggu persetujuan
    "hr_payroll": ("komisi_gaji",), "incentive_sheet": ("komisi_gaji",), "hr_leave": None, "hr_overtime": None,
    "cycle_count": None, "rnd_spec": None, "rnd_sample": None, "internal_request": None, "design_request": None,
    "wms_escalation": None,   # P1-E — jumlah barang, tanpa nominal
    "inspection_hold": None, "ai_card_second": None, "design_gallery": None, "design_claim": None,
}
#: Antrean persetujuan yang ditunda: harga antar-PT (M41 c) dan nilai harga pokok di papan (penegakan harga pokok di
#: luar syarat izin biaya lama = G9-A langkah 16; hari ini gudang melihat nilai transfer/susut).
PAPAN_SETUJU_TUNDA = frozenset({"interco", "interco_return", "transfer", "makloon_loss"})

# ─── Cetak, ekspor, Tanya KN ────────────────────────────────────────────────────────────────────────────────────────
#: Jenis cetak (`pdf_resolvers.DOC_REGISTRY`) → kelompok nominalnya · `None` = dokumen tanpa nominal (disebut supaya
#: jenis baru wajib diklasifikasi; uji T6). Penyamaran cetak sesudah resolver (angka sudah berupa teks "Rp …").
CETAK: Dict[str, Optional[Tuple[str, ...]]] = {
    "sales_order": ("harga_jual",), "quotation": ("harga_jual",), "invoice": ("harga_jual",),
    "tax_invoice": ("harga_jual",), "special_order": ("harga_jual",), "sales_return": ("harga_jual",),
    "ar_receipt": PIUTANG_PESANAN,   # putaran susulan (M36 d) — nominal kwitansi per pesanan = rantai harga jual
    "purchase_order": ("harga_beli",), "vendor_bill": ("hutang",),
    "contra_bon": ("hutang",), "purchase_return": ("harga_beli",), "interco_return": ("harga_pokok",),
    "makloon_spk": ("harga_beli",), "makloon_sj": None, "transfer": None, "cycle_count": None,
    "picking_list": None, "delivery_note": None, "shipment": None, "surat_jalan_siap": None, "delivery_manifest": None, "trip_recap": None, "put_away": None,
    "md_sample_work_order": None, "po_receipt": None, "goods_receipt": None,
    "purchase_requisition": ("harga_beli",), "rfq": None, "landed_cost": ("harga_beli",), "inspection_spk": None,
    # G3-D (N3-a) — jenis cetak baru di registri.
    "credit_note": ("harga_jual", "piutang"), "penalty": ("piutang",), "journal_entry": ("laporan_keuangan",),
    "fund_transfer": ("kas_bank",), "payment_plan": ("harga_jual", "piutang"),
    "cash_voucher_out": ("kas_bank",), "cash_voucher_in": ("kas_bank",),   # G5-C (BK-1) — BKK/BKM
    "manual_issue": None,   # ADAPTASI P1b — surat jalan Barang Keluar Manual (tanpa harga, seperti `shipment`)
}
#: G2-D — jenis yang cetakannya tanpa nominal tetapi daftarnya di Pusat Dokumen memuat nilai dokumen sumbernya (pesanan
#: jual atau beli): kelompok nominal kolom nilai itu.
CETAK_DAFTAR: Dict[str, Tuple[str, ...]] = {
    "picking_list": ("harga_jual",), "delivery_note": ("harga_jual",),
    "put_away": ("harga_beli",), "po_receipt": ("harga_beli",),
}
#: Jenis cetak terdaftar yang BELUM disamarkan (keputusan pemilik terbuka).
CETAK_TUNDA: Dict[str, str] = {"interco_return": "menunggu M41 c (harga antar-PT belum diputus)"}
#: Tinjauan akhir G3 (I-2) — Jejak Dokumen (`doc_refs_service`: trace, refs, pencarian, cetak jejak): kelompok nominal
#: simpul = jenis cetak padanannya (`CETAK`, lewat `doc_refs_service.pdf_type_of`); jenis yang belum bisa dicetak
#: diklasifikasi di sini (`None` = tanpa nominal). Jenis baru tanpa klasifikasi = gagal-tertutup (uji I-2 U5 menjaga).
JEJAK: Dict[str, Optional[Tuple[str, ...]]] = {
    "supplier_contract": ("harga_beli",), "grn": ("harga_beli",), "picking_task": None,
    "doc_amendment": ("harga_jual", "hutang"), "payment_variance": ("harga_jual", "piutang"),
    "interco_transaction": ("harga_pokok",), "interco_settlement": ("harga_pokok",),
    "input_tax_invoice": ("harga_beli",), "md_spec": None, "md_sample": None, "finance_case": ("piutang",),
    "cash_transaction": ("kas_bank",), "cash_out_request": ("kas_bank",), "cash_count": ("kas_bank",),
    "internal_request": None, "interco_loan": ("laporan_keuangan",), "design_request": None,
    "repair_order": ("harga_beli",), "payroll_run": ("komisi_gaji",), "cash_advance": ("kas_bank",),
    "cash_settlement": ("kas_bank",), "fixed_asset": ("laporan_keuangan",),
}
# BSK — dokumen Barang BS bernilai buku (`costing.view`): penurunan nilai (BSK-T1, susulan T10), penghapusan (T10).
JEJAK.update({"bs_penurunan_nilai": ("harga_pokok",), "bs_penghapusan": ("harga_pokok",)})
JEJAK.update({"pengisian_harga_pokok": ("harga_pokok",)})   # GUDANG-1 — isian harga pokok roll (`costing.view`)
# ADAPTASI (tinjauan akhir I2) — BMM membawa HPP per baris; koreksi roll bernilai selisih qty × HPP (jurnal opname bila
# mode adaptasi mati). BKL = jenis cetak surat jalan (`CETAK["manual_issue"]`, tanpa harga).
JEJAK.update({"manual_receipt": ("harga_pokok",), "roll_correction": ("harga_pokok",)})
#: Jenis Jejak terdaftar yang BELUM disamarkan (harga antar-PT, keputusan pemilik M41 c terbuka).
JEJAK_TUNDA: Dict[str, str] = {"interco_transaction": "menunggu M41 c (harga antar-PT belum diputus)",
                               "interco_settlement": "menunggu M41 c (harga antar-PT belum diputus)"}
#: Tinjauan akhir G3 (C-1) — mesin cetak LAMA (`routers/documents.py` → `inventory_service.render_order_html`: generate,
#: cetak dokumen tersimpan, pratinjau templat, pratinjau pesanan) selalu merender PESANAN PENJUALAN berharga apa pun
#: `document_type`-nya. Jenis lama → jenis cetak registri padanannya (kelompoknya dibaca dari `CETAK`); jenis lama lain
#: (`receipt`, `surat_barang_keluar`, nama bebas) = pesanan penjualan (gagal-tertutup ke kelompok harga jual).
CETAK_LAMA: Dict[str, str] = {"invoice": "invoice", "quotation": "quotation", "sales_order": "sales_order",
                              "faktur": "tax_invoice", "tax_invoice": "tax_invoice"}
CETAK_LAMA_BAWAAN = "sales_order"
#: Dataset Pusat Export (`export_registry*.DATASETS`, kolom bertipe `money`) → kelompok. Kolom `cost=True` tetap dijaga
#: `COST_SAFE_ROLES` (harga pokok). `{"kelompok": …, "tunda": alasan}` = terdaftar tetapi belum disamarkan.
MENUNGGU_M41C = "menunggu M41 c (harga antar-PT: harga pokok atau kelompok sendiri belum diputus)"


def _e(*kelompok: str, tunda: str = "") -> Dict[str, Any]:
    return {"kelompok": tuple(kelompok), **({"tunda": tunda} if tunda else {})}


EKSPOR: Dict[str, Dict[str, Any]] = {
    # harga jual (rantai pesanan: retur, nota kredit, faktur pajak, selisih bayar ikut — M36 d)
    "sales_orders": _e("harga_jual"), "sales_order_items": _e("harga_jual"), "sales_returns": _e("harga_jual"),
    "crm_leads": _e("harga_jual"),   # G6-D: nilai perkiraan prospek
    "special_orders": _e("harga_jual"), "sales_finance": _e("harga_jual", "piutang"), "sales_report": _e("harga_jual"),
    "tax_invoice_returns": _e("harga_jual"), "tax_invoices_in": _e("harga_beli"),   # G5-D — unduhan retur & faktur masukan
    "tax_invoices": _e("harga_jual"), "credit_notes": _e("harga_jual"), "design_sales": _e("harga_jual"),
    "payment_variance_decisions": _e("harga_jual", "piutang"),
    "return_grade_impairments": _e("harga_jual"),   # rugi turun grade dinilai harga daftar (rantai harga jual)
    "products": _e("harga_jual", tunda=MENUNGGU_M38), "product_templates": _e("harga_jual", tunda=MENUNGGU_M38),
    "entity_prices": _e("harga_jual", tunda=MENUNGGU_M38),
    # harga pokok (kolom `cost=True` tetap ditolak tanpa izin HPP)
    "inventory_rolls": _e("harga_pokok"), "roll_cost_history": _e("harga_pokok"),
    "interco_transactions": _e("harga_pokok", tunda=MENUNGGU_M41C),
    "interco_settlements": _e("harga_pokok", tunda=MENUNGGU_M41C),
    "interco_accounts": _e("harga_pokok", tunda=MENUNGGU_M41C), "interco_returns": _e("harga_pokok", tunda=MENUNGGU_M41C),
    # kelompok rencana (G9-A)
    "purchase_orders": _e("harga_beli"), "purchase_requisitions": _e("harga_beli"), "purchase_returns": _e("harga_beli"),
    "landed_cost_vouchers": _e("harga_beli"), "supplier_contracts": _e("harga_beli"), "supplier_items": _e("harga_beli"),
    "makloons": _e("harga_beli"), "makloon_orders": _e("harga_beli"), "repair_orders": _e("harga_beli"),
    "vendor_bills": _e("hutang"), "contra_bons": _e("hutang"),
    "ar_receipts": _e("harga_jual", "piutang"),   # M36 d — nominal kwitansi per pesanan (sama dengan CETAK)
    "cash_allocations": _e("piutang"), "credit_overrides": _e("piutang"),
    "expense_bills": _e("hutang"),   # G4-C T8 — dataset Tagihan Biaya (baris `vendor_bills` berjenis Hutang Biaya)
    "recurring_bills": _e("hutang"),   # G6-A (VB-3) — templat tagihan berulang (nominal tiap bulan)
    "recurring_journals": _e("laporan_keuangan"),   # G6-A (VB-3) — templat jurnal berulang
    "store_credit_ledger": _e("piutang"),
    "cash_transactions": _e("kas_bank"), "fund_transfers": _e("kas_bank"), "cash_out_requests": _e("kas_bank"),
    "cash_counts": _e("kas_bank"), "bank_accounts": _e("kas_bank"),
    "journal_entries": _e("laporan_keuangan"), "journal_proposals": _e("laporan_keuangan"),
    "hr_employees": _e("komisi_gaji"), "hr_payslips": _e("komisi_gaji"), "sales_targets": _e("komisi_gaji"),
}
#: Daftar Tanya KN (`ai_tools.list_records`, jenis `record_type`) → kelompok kolom bersatuan Rupiah. `pending_approvals`
#: campuran: baris "Pesanan penjualan" = harga jual, "Purchase order" = harga beli.
AI_DAFTAR: Dict[str, Tuple[str, ...]] = {
    "sales_orders": ("harga_jual",), "open_orders": ("harga_jual",),
    "ar_open_items": ("harga_jual", "piutang"), "overdue_invoices": ("harga_jual", "piutang"),   # sisa per pesanan
    "customer_payments": ("harga_jual", "piutang"),   # nominal kwitansi per pesanan (M36 d)
    "returns": ("harga_jual",), "pending_approvals": ("harga_jual", "harga_beli"),
    "purchase_orders": ("harga_beli",), "overdue_purchase_orders": ("harga_beli",), "incoming_goods": ("harga_beli",),
    "vendor_bills_due": ("hutang",),
}
AI_DAFTAR_PER_BARIS: Dict[str, Dict[str, Tuple[str, ...]]] = {
    "pending_approvals": {"Pesanan penjualan": ("harga_jual",), "Purchase order": ("harga_beli",)},
}
#: Dokumen Tanya KN (`ai_tools.get_document`) → jenis penyamaran.
AI_DOKUMEN: Dict[str, str] = {"sales_order": "dokumen_penjualan", "sales_return": "dokumen_penjualan"}
#: Metrik Tanya KN bersatuan Rupiah (`analytics_catalog.METRICS`, `unit == "idr"`) → kelompok. Kelompok aktif dipasang
#: sebagai syarat metrik (`analytics_catalog`, M42 a: dijawab "nominal disembunyikan"); kelompok rencana terdaftar.
METRIK: Dict[str, Tuple[str, ...]] = {
    "net_sales": ("harga_jual",), "gross_sales": ("harga_jual",), "discount_total": ("harga_jual",),
    "ppn_amount": ("harga_jual",), "avg_order_value": ("harga_jual",), "returns_value": ("harga_jual",),
    "gross_margin": ("harga_jual",),                       # + syarat lama `ai.view_margin` (∧ harga pokok, M41 b)
    "sales_target": ("komisi_gaji",), "collections_amount": ("piutang",), "ar_outstanding": ("piutang",),
    "ar_overdue": ("piutang",), "ap_outstanding": ("hutang",), "ap_due": ("hutang",),
    "purchase_value": ("harga_beli",), "recognized_revenue": ("laporan_keuangan",),
    "stock_value": ("harga_pokok",),                       # syarat lama `ai.view_stock_value` (∧ harga pokok, M41 b)
}
