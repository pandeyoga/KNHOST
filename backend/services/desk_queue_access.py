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
FINANCE: Dict[str, List[Alternatif]] = {
    # POST /ar-receipts — `ar_receipt.create`; form Terima pembayaran memuat GET /ar-receipts/open-orders (`ar_receipt.view`)
    "uang_masuk": semua(("ar_receipt", "create"), ("ar_receipt", "view")),
    "bayar_sebelum_kirim": semua(("ar_receipt", "create"), ("ar_receipt", "view")),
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
    # POST /penalties/{id}/issue — `penalty.issue`
    "denda_draft": salah_satu(("penalty", "issue")),
    # Aging piutang (`accounting.view`) / Rencana & Denda (`penalty.issue`)
    "jatuh_tempo": salah_satu(("accounting", "view"), ("penalty", "issue")),
    # POST /sample-orders/{id}/approve-payment — `sample_order.approve_payment`
    "sample_acc_bayar": salah_satu(("sample_order", "approve_payment")),
    # POST /sales-returns/{id}/compensation — `sales_return.decide_compensation`
    "retur_putus_nilai": salah_satu(("sales_return", "decide_compensation")),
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
    # GET /sales-returns/{id} — `sales_return.view`
    "retur": semua(_KONFIRMASI, ("sales_return", "view")),
    "retur_tukar": semua(_KONFIRMASI, ("sales_return", "view")),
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
    "so_acc": salah_satu(("order", "view")), "po_acc": salah_satu(("purchase_order", "view")),
    "retur_acc": salah_satu(("sales_return", "view"), ("purchase_return", "view")),
    "harga_khusus": salah_satu(("price_approval", "view")),
    "so_menunggu": salah_satu(("order", "view")), "so_konfirmasi": salah_satu(("order", "view")),
    "so_ditolak": salah_satu(("order", "view")), "sampel_saya": salah_satu(("order", "view")),
    "tugas_wms": salah_satu(("wms", "view")),
    "po_terima": salah_satu(("purchase_order", "view"), ("goods_receipt", "view")),
    "sampel_potong": salah_satu(("wms", "view")),
    "retur_terima_qc": salah_satu(("sales_return", "view"), ("inspection", "view")),
    "desain_saya": salah_satu(("design_request", "view")), "desain_bebas": salah_satu(("design_request", "view")),
    "kiriman": salah_satu(("logistics", "view")),
    # M30 — tugas gudang yang dieskalasi = kartu "Perlu keputusan" bagi pemegang izin putus gudang.
    "eskalasi_keputusan": salah_satu(("wms", "approve")),
}

QUEUE_PERMISSIONS: Dict[str, Dict[str, List[Alternatif]]] = {"finance": FINANCE, "sales_admin": SALES_ADMIN, "me": ME}

#: id menu meja → meja di tabel (dipakai `access_modules` dan `role_registry`).
DESK_VIEWS: Dict[str, str] = {"finance-desk": "finance", "finance-desk-pantau": "finance",
                              "sales-admin-desk": "sales_admin"}


def _pegang(perms: Optional[Dict[str, Any]], res: str, act: str) -> bool:
    acts = (perms or {}).get(res) or []
    return act in acts or "*" in acts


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
