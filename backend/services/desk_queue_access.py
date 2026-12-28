"""G2-C2 (12-IZ-01/02, M43 b) — SATU tabel antrean meja → izin, dipakai server, menu, halaman awal, dan layar.

KENAPA BERKAS INI ADA
=====================
Dulu Meja Keuangan dan Meja Admin Sales mengirim SELURUH antreannya ke setiap pemegang pintu meja (`payment_variance.decide`
/ `order.confirm`); yang tak berhak hanya disembunyikan di layar (isi antrean tetap terbaca lewat API). Meja Saya punya
tabel sendiri (`role_desk_service.QUEUE_PERMISSIONS`, gagal-terbuka). Sekarang satu tabel untuk tiga meja:

* **saringan** — `saring(meja, queues, perms)` membuang antrean yang syaratnya tidak dipenuhi, di akhir pembangun meja.
  Gagal-TERTUTUP: antrean tanpa baris tabel tidak dikirim (uji G2-C2 T1 memeriksa setiap id antrean nyata ada di tabel).
  Tiap antrean yang lolos membawa `izin` (syaratnya, bentuk JSON) — layar membaca syarat dari sini, tidak menulis ulang.
* **pintu meja** — `pintu(meja)` = pasangan PERTAMA tiap alternatif (izin pekerjaan antrean itu). Router meja, menu
  (`access_modules.VIEW_ACTION_REQUIREMENTS`) dan halaman awal (`role_registry.HOME_CHOICES`) membaca himpunan yang sama,
  sehingga peran kustom Kasir/Pajak/Penagih yang memegang salah satu izin antrean mendapat meja berisi antreannya sendiri
  (keputusan pemilik M43 b). Pemegang pasangan pertama tanpa pasangan lanjutan mendapat meja kosong, bukan 403.

Bentuk baris: `antrean → [alternatif, …]`, alternatif = tuple pasangan `(sumber_daya, aksi)` yang SEMUANYA wajib.
`[]` = selalu tampil (hanya "Giliran saya": notifikasi yang ditujukan ke orangnya). Bukan nama peran — Admin mengatur
siapa melihat apa lewat izin peran (`02_STANDAR.md` §3).

Pilihan izin per antrean = izin endpoint pekerjaan baris itu (alamatnya di komentar). Antrean Meja Admin Sales semuanya
mensyaratkan `order.confirm` (pekerjaan meja itu) DITAMBAH izin lihat domain barisnya (retur, permintaan internal,
pelanggan, OD, cetak), supaya pemegang izin domain saja (mis. Sales: `sales_return.update`) tidak membuka antrean
seluruh PT yang tak bercakupan pemilik.

G3-A (06-D1) — + Meja MD & Meja Gudang (pola Meja Admin Sales: pasangan pertama = pintu router yang sudah ada), dan
`KERJA_ME`: izin KERJA antrean Meja Saya, dasar meja yang DIRAKIT untuk peran tanpa kategori kerja (`boleh_rakit` = satu
predikat untuk router `/desks/me`, menu `my-desk`, dan halaman awal). Kategori kerja hanya memilih tata letak bawaan
(`role_desk_service.TATA_LETAK`).
"""
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

Pasangan = Tuple[str, str]
Alternatif = Tuple[Pasangan, ...]


def salah_satu(*pasangan: Pasangan) -> List[Alternatif]:
    """Antrean tampil bila SALAH SATU pasangan dipegang."""
    return [(p,) for p in pasangan]


def semua(*pasangan: Pasangan) -> List[Alternatif]:
    """Antrean tampil bila SEMUA pasangan dipegang (pasangan pertama = izin pekerjaan = bagian pintu meja)."""
    return [tuple(pasangan)]


SELALU: List[Alternatif] = []

#: Meja Keuangan (`GET /api/finance/desk`, `work_desk_service.finance_desk`). Antrean yang aksinya membuka dialog DI TEMPAT
#: juga mensyaratkan izin BACA yang dimuat dialog itu (temuan uji sifat G2-C2 `mejaG2C2SapuanSifat`: pemegang izin kerja
#: tanpa izin bacanya mendapat dialog yang langsung 403). Peran bawaan pemegang izin kerja semuanya memegang izin bacanya.
#: PP-07 — mengisi harga beli retur: izin pintunya dan izin lihat barisnya. Yang harga belinya tertutup tidak dikirimi (`retur_tanpa_harga.antrean`).
_ISI_HARGA_RETUR: Tuple[Pasangan, ...] = (("purchase_return", "update"), ("purchase_return", "view"))

FINANCE: Dict[str, List[Alternatif]] = {
    # POST /ar-receipts — `ar_receipt.create`; form Terima pembayaran memuat GET /ar-receipts/open-orders (`ar_receipt.view`)
    "uang_masuk": semua(("ar_receipt", "create"), ("ar_receipt", "view")),
    "bayar_sebelum_kirim": semua(("ar_receipt", "create"), ("ar_receipt", "view")),
    # C5 — POST /credit-overrides/{id}/decision — `credit_override.approve`; barisnya membuka pesanannya (`order.view`)
    "ditahan_kredit": semua(("credit_override", "approve"), ("order", "view")),
    # POST /payment-reports/{id}/terima|tolak — `payment_report.decide`
    "lapor_bayar": salah_satu(("payment_report", "decide")),
    # POST /bank-reconciliation/lines/{id}/receipt — kas + kwitansi (F1 §5.4)
    "mutasi_berkode": semua(("ar_receipt", "create"), ("cash", "create"), ("ar_receipt", "view")),
    # POST /ar-receipts/{id}/variance-decision — `payment_variance.decide`; dialognya memuat
    # GET /payment-variances/meta & /payment-variances/receipt/{id} (`payment_variance.view`)
    "selisih_bayar": semua(("payment_variance", "decide"), ("payment_variance", "view")),
    # POST /sales-orders/{id}/tax-invoice — `tax_invoice.create`
    "siap_faktur_pajak": salah_satu(("tax_invoice", "create")),
    # tinjauan nota kredit batal item OD — `finance_amendment.review_credit_note`
    "nota_batal_item": salah_satu(("finance_amendment", "review_credit_note")),
    # kartu pemasok / tagihan pemasok — `vendor_bill.view`
    "hutang_jatuh_tempo": salah_satu(("vendor_bill", "view")),
    # G4-C T9 — POST /expense-bills/{id}/approve — `expense_bill.approve`; pratinjau/rincian tagihan biaya memuat
    # GET /vendor-bills/{id} (`expense_bill.view` untuk tagihan biaya)
    "tagihan_biaya": semua(("expense_bill", "approve"), ("expense_bill", "view")),
    # POST /penalties/{id}/issue — `penalty.issue`
    "denda_draft": salah_satu(("penalty", "issue")),
    # Aging piutang (`accounting.view`) / Rencana & Denda (`penalty.issue`)
    "jatuh_tempo": salah_satu(("accounting", "view"), ("penalty", "issue")),
    # POST /sample-orders/{id}/approve-payment — `sample_order.approve_payment`
    "sample_acc_bayar": salah_satu(("sample_order", "approve_payment")),
    # POST /sales-returns/{id}/compensation — `sales_return.decide_compensation`
    "retur_putus_nilai": salah_satu(("sales_return", "decide_compensation")),
    # PP-07 — POST /purchase-returns/{id}/price — `purchase_return.update` + boleh melihat harga beli. Pintu mejanya tetap izin hutang pemasok
    # yang sudah ada, jadi izin retur beli saja tidak membuka Meja Keuangan.
    "retur_harga": semua(("vendor_bill", "view"), *_ISI_HARGA_RETUR),
    # POST /cash-counts — `cash.create` (penghitung); form Hitung memuat GET /bank-accounts (`cash.view`)
    "opname_kas_jatuh_tempo": semua(("cash", "create"), ("cash", "view")),
    # GET /cash-advances/{id} — `cash_advance.view`
    "lpj_uang_muka_lewat_tenggat": salah_satu(("cash_advance", "view")),
    # Kewajiban 2-1400 per pesanan (buku besar) — `accounting.view`; tidak digambar layar, dipakai `totals`.
    "uang_muka_belum_kirim": salah_satu(("accounting", "view")),
}

_KONFIRMASI: Pasangan = ("order", "confirm")

#: Meja Admin Sales (`GET /api/sales-admin/desk`, `work_desk_service.sales_admin_desk`).
SALES_ADMIN: Dict[str, List[Alternatif]] = {
    # POST /sales-orders/{id}/review-release · /release — `order.confirm`; pemenuhan — `order.confirm`
    "perlu_verifikasi": semua(_KONFIRMASI),
    "siap_dikonfirmasi": semua(_KONFIRMASI),
    "menunggu_manajer": semua(_KONFIRMASI),
    "harga_ditolak": semua(_KONFIRMASI),
    "perlu_dipenuhi": semua(_KONFIRMASI),
    # GET /pdf/render/... — `document.print`
    "siap_cetak_dokumen": semua(_KONFIRMASI, ("document", "print")),
    # GET /collection-reminders — `order.view`
    "jatuh_tempo": semua(_KONFIRMASI, ("order", "view")),
    # data pelanggan — `customer.view`
    "pelanggan_tanpa_sales": semua(_KONFIRMASI, ("customer", "view")),
    # POST /customer-dormancy-cases/{id}/decide — `sales_force.assign` (PLB-T6); pintu meja tetap `order.confirm`
    "toko_tanpa_belanja": semua(_KONFIRMASI, ("sales_force", "assign"), ("customer", "view")),
    # POST /customer-claims/{id}/decide — `sales_force.assign` (PLB-T8); pintu meja tetap `order.confirm`
    "permintaan_pegang": semua(_KONFIRMASI, ("sales_force", "assign"), ("customer", "view")),
    # POST /customers/{id}/verification/decide — `customer.verify` (PLB-T9); pintu meja tetap `order.confirm`
    "verifikasi_toko": semua(_KONFIRMASI, ("customer", "verify")),
    # GET /sales-returns/{id} — `sales_return.view`
    "retur": semua(_KONFIRMASI, ("sales_return", "view")),
    "retur_tukar": semua(_KONFIRMASI, ("sales_return", "view")),
    "retur_belum_kembali": semua(_KONFIRMASI, ("sales_return", "view")),   # G6-C
    # GET /internal-requests/{id} — `internal_request.view`
    "permintaan_internal": semua(_KONFIRMASI, ("internal_request", "view")),
    # POST /special-orders/{id}/customer-decision — `order.update`; /lock-price — `od_pricing.lock`
    "od_acc_pelanggan": semua(_KONFIRMASI, ("order", "update")),
    "od_kunci_harga": semua(_KONFIRMASI, ("od_pricing", "lock")),
    "od_siap_kirim": semua(_KONFIRMASI, ("order", "update")),
}

#: Meja Saya (`GET /api/desks/me`, `role_desk_service`) — PR-T4: izin LIHAT dokumen antrean (salah satu cukup).
ME: Dict[str, List[Alternatif]] = {
    "giliran_saya": SELALU,
    # G4-E (N5-1) — tugas manual & berulang yang ditugaskan kepada saya (atau menunggu saya periksa). Tidak ada baris di
    # `KERJA_ME`: tugas tidak membuat Meja Saya bagi peran yang tidak punya meja (halaman Tugas Saya yang melayaninya).
    "tugas_saya": salah_satu(("task", "view")),
    "so_acc": salah_satu(("order", "view")), "po_acc": salah_satu(("purchase_order", "view")),
    "retur_acc": salah_satu(("sales_return", "view"), ("purchase_return", "view")),
    "retur_harga": semua(*_ISI_HARGA_RETUR),   # PP-07 — hanya yang bisa mengisinya
    "harga_khusus": salah_satu(("price_approval", "view")),
    "so_menunggu": salah_satu(("order", "view")), "so_konfirmasi": salah_satu(("order", "view")),
    "so_ditolak": salah_satu(("order", "view")), "sampel_saya": salah_satu(("order", "view")),
    "retur_belum_kembali": salah_satu(("sales_return", "view")),   # G6-C — baris disaring pemilik pesanan / pembuat retur
    "tugas_wms": salah_satu(("wms", "view")),
    "po_terima": salah_satu(("purchase_order", "view"), ("goods_receipt", "view")),
    "sampel_potong": salah_satu(("wms", "view")),
    "retur_terima_qc": salah_satu(("sales_return", "view"), ("inspection", "view")),
    "desain_saya": salah_satu(("design_request", "view")), "desain_bebas": salah_satu(("design_request", "view")),
    "kiriman": salah_satu(("logistics", "view")),
    # M30 — tugas gudang yang dieskalasi = kartu "Perlu keputusan" bagi pemegang izin putus gudang.
    "eskalasi_keputusan": salah_satu(("wms", "approve")),
    # G3-A (M43 a) — antrean kasir: syarat sama dengan baris Meja Keuangan (penghitung + daftar rekening).
    "opname_kas_jatuh_tempo": semua(("cash", "create"), ("cash", "view")),
    # G3-A (N10-04) — antrean makloon (pembangun bersama Meja MD): rincian SPK = `makloon_order.view`.
    "makloon_jalan": salah_satu(("makloon_order", "view")),
    "makloon_tanpa_po": salah_satu(("makloon_order", "view")),   # T-26
    "makloon_tenggat": salah_satu(("makloon_order", "view")),
}

#: G3-A (06-D1) — izin KERJA tiap antrean Meja Saya = dasar meja yang DIRAKIT untuk peran tanpa tata letak bawaan (tanpa
#: kategori kerja; mis. peran kustom tanpa acuan nama). Bentuk sama dengan tabel di atas: alternatif → pasangan yang SEMUANYA
#: wajib; pasangan pertama = izin pekerjaan antrean (endpoint aksi barisnya), pasangan berikut = izin lihat yang dimuat
#: barisnya — jadi pemegang izin kerja selalu lolos saringan lihat `ME` (dijaga uji G3-A T1-U7). Peran BERKATEGORI memakai
#: tata letak bawaan kategorinya; isi tata letak itu tetap disaring `ME` (perilaku sebelum G3-A). "Giliran saya" tidak di
#: sini: selalu tampil dan tidak membuat seseorang "punya meja".
KERJA_ME: Dict[str, List[Alternatif]] = {
    # POST /outbound|inbound/tasks/{id}/resolve-escalation — `wms.approve`
    "eskalasi_keputusan": semua(("wms", "approve")),
    # POST /sales-orders/{id}/approvals/{aid}/decide · /purchase-orders/{id}/approve · retur · harga khusus — `*.approve`
    "so_acc": semua(("order", "approve"), ("order", "view")),
    "po_acc": semua(("purchase_order", "approve"), ("purchase_order", "view")),
    "retur_acc": [(("sales_return", "approve"), ("sales_return", "view")),
                  (("purchase_return", "approve"), ("purchase_return", "view"))],
    "retur_harga": semua(*_ISI_HARGA_RETUR),
    "harga_khusus": semua(("price_approval", "approve"), ("price_approval", "view")),
    # pesanan buatan sendiri — POST /sales-orders (`order.create`)
    **{q: semua(("order", "create"), ("order", "view"))
       for q in ("so_menunggu", "so_konfirmasi", "so_ditolak", "sampel_saya")},
    # G6-C — menagih barang retur yang diajukan sendiri — POST /sales-returns-form (`sales_return.create`)
    "retur_belum_kembali": semua(("sales_return", "create"), ("sales_return", "view")),
    # pindai roll tugas gudang / potong sample — `wms.scan`; terima PO — POST /goods-receipts (`goods_receipt.create`)
    "tugas_wms": semua(("wms", "scan"), ("wms", "view")),
    "po_terima": [(("goods_receipt", "create"), ("purchase_order", "view")),
                  (("goods_receipt", "create"), ("goods_receipt", "view"))],
    "sampel_potong": semua(("wms", "scan"), ("wms", "view")),
    # scan terima retur (`wms.scan`) atau periksa QC (`inspection.inspect`)
    "retur_terima_qc": [(("wms", "scan"), ("sales_return", "view")), (("wms", "scan"), ("inspection", "view")),
                        (("inspection", "inspect"), ("inspection", "view"))],
    # serahkan karya desain — `design_request.deliver`
    "desain_saya": semua(("design_request", "deliver"), ("design_request", "view")),
    "desain_bebas": semua(("design_request", "deliver"), ("design_request", "view")),
    # tandai terkirim — POST /logistics/deliveries/{id}/transition (`logistics.update`)
    "kiriman": semua(("logistics", "update"), ("logistics", "view")),
    # G3-A (M43 a) — hitung fisik kas — POST /cash-counts (`cash.create`); form memuat GET /bank-accounts (`cash.view`)
    "opname_kas_jatuh_tempo": semua(("cash", "create"), ("cash", "view")),
    # G3-A (N10-04) — kelola SPK makloon (catat progres/janji kirim, teruskan) — `makloon_order.update`; penerima bawaan
    # pengingat tenggat G2-F (`reminder_policy` "makloon_tenggat") memakai izin yang sama.
    "makloon_jalan": semua(("makloon_order", "update"), ("makloon_order", "view")),
    "makloon_tanpa_po": semua(("makloon_order", "create"), ("makloon_order", "view")),   # T-26 — tombolnya memakai izin membuat order
    "makloon_tenggat": semua(("makloon_order", "update"), ("makloon_order", "view")),
}

_PINTU_MD: Pasangan = ("design_request", "view")

#: G3-A (06-D1, pola 12-IZ-02) — Meja MD (`GET /api/md/desk`, `work_desk_service.md_desk`). Pasangan pertama = pintu router
#: yang sudah ada; pasangan berikut = izin lihat dokumen baris (endpoint pratinjau/rincian barisnya). Dulu semua antrean
#: terkirim ke setiap pemegang `design_request.view` (Desainer menerima PR, PO bahan, nilai jasa makloon).
MD: Dict[str, List[Alternatif]] = {
    "desain": semua(_PINTU_MD),                                           # GET /design-requests/{id}
    "sample": semua(_PINTU_MD, ("rnd", "view")),                          # GET /rnd/samples/{id}
    "od_pemenuhan": semua(_PINTU_MD, ("order", "view")),                  # GET /special-orders/{id}
    "pr": semua(_PINTU_MD, ("purchase_requisition", "view")),             # GET /purchase-requisitions/{id}
    # N10-04 — antrean makloon (audit 15 §3.4 butir 6): `makloon_order.view` (GET /makloon-orders/{id}).
    "makloon_jalan": semua(_PINTU_MD, ("makloon_order", "view")),
    "makloon_tanpa_po": semua(_PINTU_MD, ("makloon_order", "view")),
    "makloon_tenggat": semua(_PINTU_MD, ("makloon_order", "view")),
    "makloon_faktur": semua(_PINTU_MD, ("makloon_order", "view")),
    "po_bahan": semua(_PINTU_MD, ("purchase_order", "view")),             # GET /purchase-orders/{id}
    "acuan": semua(_PINTU_MD, ("inspection", "view")),                    # GET /inspections/{id}
}

_PINTU_GUDANG: Pasangan = ("wms", "view")

#: G3-A — Meja Gudang (`GET /api/warehouse-admin/desk`, `work_desk_service.warehouse_admin_desk`), pola sama dengan MD.
WAREHOUSE_ADMIN: Dict[str, List[Alternatif]] = {
    "sj_belum_diangkut": semua(_PINTU_GUDANG, ("logistics", "view")),     # Surat Jalan → Logistik
    "outbound": semua(_PINTU_GUDANG),                                     # tugas WMS
    "retur_terima_qc": [(_PINTU_GUDANG, ("sales_return", "view")), (_PINTU_GUDANG, ("inspection", "view"))],
    "inbound": [(_PINTU_GUDANG, ("purchase_order", "view")), (_PINTU_GUDANG, ("goods_receipt", "view"))],
    "qc_pesanan": semua(_PINTU_GUDANG, ("inspection", "view")),           # → QC & Inspeksi (Buat SPK)
    "spk": semua(_PINTU_GUDANG, ("inspection", "view")),
    # POST /cycle-count/sessions/{id}/approve (`inventory.approve_count`) · /transfers/{id}/approve (`transfer.approve`)
    "persetujuan_gudang": [(_PINTU_GUDANG, ("inventory", "approve_count")), (_PINTU_GUDANG, ("transfer", "approve"))],
    "logistik": semua(_PINTU_GUDANG, ("logistics", "view")),              # GET /logistics/deliveries/{id}
}

# RQC-T10 — antrean retur alur qc2 (`services/return_qc2_desk.py`, spec §5.4, §9). Pasangan pertama = izin kerja, pasangan
# berikut = izin BACA layar yang dibuka baris itu (aturan berkas ini di atas: kerja tanpa baca = layar 403).
# Meja Keuangan: proses uang pelanggan — POST /sales-returns/{id}/roll-settlement (`sales_return.post` untuk qc2); ongkir perlu
# ditagih — POST /sales-returns/{id}/qc2/ongkir/{e}/billed (`post`); draf klaim — POST /sales-returns-claims/{id}/check
# (`post`). Ketiganya membuka detail retur / klaim (GET …, `sales_return.view`). `post` ikut menjadi pintu Meja Keuangan
# (M43 b).
FINANCE.update({q: semua(("sales_return", "post"), ("sales_return", "view"))
                for q in ("retur_qc2_proses_uang", "retur_ongkir_tagih", "retur_klaim_periksa")})
# Meja Gudang: kiriman ke Rancamalang & kembalikan ke pelanggan = `wms.scan` ATAU `sales_return.update` (spec §5.4); pasangan
# pertama tetap pintu meja (`wms.view`, pola G3-A) sehingga `pintu("warehouse_admin")` tidak berubah. Baris membuka detail
# retur: `wms.scan` sudah izin baca operator (`return_operator_view.READ_PERMS`); jalur `sales_return.update` butuh `view`.
_QC2_GUDANG: List[Alternatif] = [(_PINTU_GUDANG, ("wms", "scan")),
                                 (_PINTU_GUDANG, ("sales_return", "update"), ("sales_return", "view"))]
WAREHOUSE_ADMIN.update({"retur_qc2_menunggu_kiriman": _QC2_GUDANG, "retur_qc2_kembalikan": _QC2_GUDANG})

QUEUE_PERMISSIONS: Dict[str, Dict[str, List[Alternatif]]] = {"finance": FINANCE, "sales_admin": SALES_ADMIN, "me": ME,
                                                             "md": MD, "warehouse_admin": WAREHOUSE_ADMIN}

#: id menu meja → meja di tabel (dipakai `access_modules` dan `role_registry`).
DESK_VIEWS: Dict[str, str] = {"finance-desk": "finance", "finance-desk-pantau": "finance",
                              "sales-admin-desk": "sales_admin"}


def _pegang(perms: Optional[Dict[str, Any]], res: str, act: str) -> bool:
    acts = (perms or {}).get(res) or []
    return act in acts or "*" in acts


#: Modul yang izinnya disebut di layar Meja Peran bila orangnya tidak berhak ("Bisa dikerjakan: Manajer").
MODUL_PEMEGANG: Dict[str, Sequence[str]] = {
    "sales_admin": ("order", "internal_request", "sales_force", "customer", "sales_return", "document", "od_pricing"),
    "md": ("design_request", "rnd", "purchase_requisition", "purchase_order", "makloon_order", "od_fulfillment", "inspection"),
    "warehouse_admin": ("wms", "logistics", "inspection", "transfer", "inventory", "sales_return", "goods_receipt"),
    "sample_admin": ("sample_order",),
}


async def pemegang(meja: str) -> Dict[str, List[str]]:
    """`{"order.verify": ["Admin Sales", "Manajer", …]}`: nama peran yang memegang tiap izin menurut matriks yang berlaku. Admin tidak
    disebut karena memegang semuanya. Hanya keterangan di layar; yang menolak tetap pintunya masing-masing."""
    from dependencies import permission_matrix
    from role_registry import role_ids, role_label
    matriks = await permission_matrix()
    out: Dict[str, List[str]] = {}
    for peran in role_ids():
        if peran == "admin":  # tata-letak: memegang semuanya, jadi tidak menolong bila disebut; tidak ada wewenang yang diputuskan di sini
            continue
        for modul in MODUL_PEMEGANG.get(meja, ()):
            for aksi in (matriks.get(peran) or {}).get(modul) or []:
                out.setdefault(f"{modul}.{aksi}", []).append(role_label(peran))
    return out


def boleh_antrean(meja: str, qid: str, perms: Optional[Dict[str, Any]]) -> bool:
    """Antrean `qid` meja `meja` boleh dikirim ke pemegang `perms`? Tanpa baris tabel = TIDAK (gagal-tertutup)."""
    tabel = QUEUE_PERMISSIONS.get(meja) or {}
    if qid not in tabel:
        return False
    alt = tabel[qid]
    if not alt:
        return True
    return any(all(_pegang(perms, r, a) for r, a in pas) for pas in alt)


def izin_json(meja: str, qid: str) -> List[List[List[str]]]:
    """Syarat antrean dalam bentuk JSON: `[[["res","act"], …], …]` (alternatif → pasangan yang semuanya wajib)."""
    return [[list(p) for p in alt] for alt in (QUEUE_PERMISSIONS.get(meja) or {}).get(qid) or []]


def saring(meja: str, queues: Iterable[Dict[str, Any]], perms: Optional[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Antrean yang syaratnya dipenuhi `perms`, masing-masing ditambah `izin` (syaratnya). Urutan dipertahankan."""
    out = []
    for q in queues:
        qid = str((q or {}).get("id") or "")
        if boleh_antrean(meja, qid, perms):
            out.append({**q, "izin": izin_json(meja, qid)})
    return out


def pintu(meja: str) -> List[Pasangan]:
    """Pintu meja = pasangan PERTAMA tiap alternatif tiap antrean (urut muncul, tanpa ganda)."""
    out: List[Pasangan] = []
    for alt in (QUEUE_PERMISSIONS.get(meja) or {}).values():
        for pas in alt:
            if pas and pas[0] not in out:
                out.append(pas[0])
    return out


def memegang_pintu(meja: str, perms: Optional[Dict[str, Any]]) -> bool:
    return any(_pegang(perms, r, a) for r, a in pintu(meja))


def id_antrean(meja: str) -> Sequence[str]:
    return tuple((QUEUE_PERMISSIONS.get(meja) or {}).keys())


def _alt_dipegang(alternatif: Iterable[Alternatif], perms: Optional[Dict[str, Any]]) -> bool:
    return any(all(_pegang(perms, r, a) for r, a in pas) for pas in alternatif)


def pegang_kerja(qid: str, perms: Optional[Dict[str, Any]]) -> bool:
    """G3-A — pemegang `perms` memegang izin KERJA antrean Meja Saya `qid`? Antrean tanpa baris = tidak."""
    return _alt_dipegang(KERJA_ME.get(qid) or [], perms)


def boleh_rakit(perms: Optional[Dict[str, Any]]) -> bool:
    """G3-A — peran TANPA tata letak bawaan punya Meja Saya bila memegang izin kerja satu antrean saja. SATU predikat untuk
    router `/desks/me`, menu `my-desk` (`role_registry.apply_traits`), dan halaman awal (`HOME_CHOICES`)."""
    return any(pegang_kerja(q, perms) for q in KERJA_ME)


def syarat_rakit_json() -> List[List[List[str]]]:
    """Semua alternatif izin kerja Meja Saya (bentuk JSON, tanpa ganda, urut tabel) — `requires_alt` halaman awal: layar
    editor peran menghitung ulang predikat `boleh_rakit` selagi izin diubah."""
    out: List[List[List[str]]] = []
    for alternatif in KERJA_ME.values():
        for pas in alternatif:
            j = [list(p) for p in pas]
            if j not in out:
                out.append(j)
    return out
