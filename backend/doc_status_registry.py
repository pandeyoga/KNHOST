"""Satu kamus jenis dokumen dan statusnya (G2-B).

KENAPA. Nama status dulu ditulis di banyak tempat (layar, cetakan, tiap modul), sehingga status yang sama tampil berbeda
antar layar. Kamus ini satu-satunya sumber: server membacanya langsung, layar membaca salinannya
`frontend/src/utils/kamusStatus.json` (dibangkitkan `scripts/buat_kamus_status.py`, kesesuaiannya dijaga INV-STATUS-01).

ISI per jenis (kunci = `doc_type` yang sama dengan `services/doc_refs_service.DOC_TYPES`):
* `koleksi` + `saring` — tempat dokumennya; `field` = nama kolom statusnya (prospek memakai `stage`);
* `status` — kode → (label, selesai). `selesai` = tidak ada lagi yang harus dikerjakan pada dokumen itu;
* `nomor`, `pic`, `tenggat`, `gudang` — kolom yang SUDAH ADA di dokumen (yang pertama berisi dipakai), tanpa menyalin nilai;
* `pemilik` — "orang" atau "gudang". Tugas gudang dimiliki gudangnya, bukan orang (siapa pun di gudang itu boleh mengerjakan);
* `ranah` — nama kelompok label di layar (`statusVocab.js`);
* `lahir` — status saat dibuat, untuk surat yang selalu lahir langsung jadi (kwitansi, surat jalan); kosong = tidak tentu.

Kode yang tidak ada di kamus tetap boleh tersimpan dan terbaca (dokumen lama): `label()` merapikan kodenya.
Modul ini murni data: tidak mengimpor basis data atau layanan lain.
"""
from __future__ import annotations

from typing import Any, Dict, Iterable, List, Optional, Tuple

ORANG, GUDANG = "orang", "gudang"


def _S(berjalan: Dict[str, str], selesai: Dict[str, str]) -> Dict[str, Tuple[str, bool]]:
    return {**{k: (v, False) for k, v in berjalan.items()}, **{k: (v, True) for k, v in selesai.items()}}


def _J(label: str, koleksi: str, ranah: str, status: Dict[str, Tuple[str, bool]], *, nomor: Iterable[str] = ("number",),
       field: str = "status", pic: Iterable[str] = (), tenggat: Iterable[str] = (), gudang: Iterable[str] = (),
       pemilik: str = ORANG, saring: Optional[Dict[str, Any]] = None, lahir: str = "") -> Dict[str, Any]:
    return {"label": label, "koleksi": koleksi, "ranah": ranah, "status": status, "nomor": tuple(nomor), "field": field,
            "pic": ("pic_id", *pic), "tenggat": tuple(tenggat), "gudang": tuple(gudang), "pemilik": pemilik,
            "saring": dict(saring or {}), "lahir": lahir}


_BATAL = {"rejected": "Ditolak", "cancelled": "Dibatalkan"}

JENIS: Dict[str, Dict[str, Any]] = {
    "sales_order": _J("Pesanan", "sales_orders", "sales_order", _S(
        {"draft": "Draf", "reserved": "Dipesan", "waiting_approval": "Menunggu persetujuan", "approved": "Disetujui",
         "waiting_stock": "Pending (menunggu barang)", "confirmed": "Terkonfirmasi", "partially_picked": "Sebagian diambil",
         "picked": "Sudah diambil", "partially_shipped": "Sebagian dikirim", "shipped": "Dikirim"},
        {"done": "Selesai", "delivered": "Selesai", "expired": "Kedaluwarsa", **_BATAL}),
        pic=("sales_id",), tenggat=("delivery_date", "pickup_date"), gudang=("fulfillment_site_id",)),
    "special_order": _J("Pesanan khusus", "special_orders", "special_order", _S(
        {"draft": "Draf", "pending_approval": "Menunggu persetujuan", "confirmed": "Terkonfirmasi",
         "in_production": "Dalam produksi", "ready": "Siap", "shipped": "Dikirim"},
        {"done": "Selesai", **_BATAL}), pic=("sales_id", "created_by_id"), tenggat=("expected_delivery",)),
    "design_request": _J("Permintaan desain", "design_requests", "design_request", _S(
        {"draft": "Draf", "submitted": "Menunggu penugasan", "assigned": "Ditugaskan", "in_progress": "Dikerjakan",
         "delivered": "Menunggu keputusan", "revision": "Minta revisi"},
        {"approved": "Disetujui (ACC)", "cancelled": "Dibatalkan"}), pic=("assigned_to",), tenggat=("due_date",)),
    # Labdip dan sample satu koleksi; jenisnya di `sample_types` dokumennya.
    "md_sample": _J("Labdip / sample", "md_samples", "md_sample", _S(
        {"draft": "Draf", "sent": "Terkirim ke supplier", "in_progress": "Dikerjakan", "assessed": "Ada yang ACC",
         "pending_pic": "Gagal, menunggu PIC"},
        {"decided": "Pemenang dipilih",   # uji ulang yang diputus PIC: `label()` dengan dokumennya
         "cancelled": "Dibatalkan"}), pic=("created_by_id",), tenggat=("target_date",)),
    "purchase_requisition": _J("Permintaan beli", "purchase_requisitions", "purchase_requisition", _S(
        {"draft": "Draf", "pending_approval": "Menunggu persetujuan", "approved": "Disetujui"},
        {"converted": "Jadi PO", **_BATAL}), pic=("created_by_id",), tenggat=("needed_by_date",), gudang=("warehouse_id",)),
    "purchase_order": _J("Pesanan pembelian (PO)", "purchase_orders", "purchase_order", _S(
        {"draft": "Draf", "waiting_approval": "Menunggu persetujuan", "pending": "Menunggu barang",
         "receiving": "Sedang diterima", "partial": "Diterima sebagian", "active": "Aktif (kontrak)"},
        {"completed": "Selesai", "closed_short": "Ditutup kurang", "closed": "Ditutup", **_BATAL}),
        nomor=("po_number", "number"), pic=("created_by_id",), tenggat=("expected_delivery_date",), gudang=("warehouse_id",)),
    "goods_receipt": _J("Kedatangan barang", "goods_receipts", "grn", _S(
        {"draft": "Draf", "reading": "Membaca SJ", "review": "Tinjau SJ", "counting": "Hitung fisik",
         "reconcile": "Rekonsiliasi", "closing": "Memposting"},
        {"closed": "Ditutup", **_BATAL}), gudang=("warehouse_id",), pemilik=GUDANG),
    "makloon_order": _J("SPK makloon", "makloon_orders", "makloon_order", _S(
        {"draft": "Draf", "in_process": "Diproses", "partially_received": "Diterima sebagian"},
        {"completed": "Selesai", "cancelled": "Dibatalkan"}), nomor=("mko_number", "number"), pic=("created_by_id",),
        tenggat=("due_date", "expected_date"), gudang=("target_warehouse_id",)),
    "grn": _J("Tugas terima barang", "wms_tasks", "task_in", _S(
        {"waiting_goods": "Menunggu barang", "receiving": "Sedang diterima", "qc_check": "Cek QC",
         "put_away": "Penempatan rak", "escalated": "Dieskalasi", "qc_pending": "Menunggu QC"},
        {"completed": "Selesai", "qc_rejected": "Ditolak QC", "cancelled": "Dibatalkan", "closed": "Ditutup"}),
        nomor=("po_number", "id"), tenggat=("due_date",), gudang=("warehouse_id",), pemilik=GUDANG,
        saring={"flow_type": "inbound"}),
    "picking_task": _J("Tugas ambil barang", "wms_tasks", "task_out", _S(
        {"scheduled": "Terjadwal", "created": "Siap diambil", "picking": "Pengambilan", "packing": "Pengemasan",
         "staging": "Siap muat", "partially_shipped": "Terkirim sebagian", "escalated": "Dieskalasi"},
        {"dispatched": "Terkirim", "completed": "Selesai", "cancelled": "Dibatalkan"}),
        nomor=("order_number", "id"), tenggat=("due_date",), gudang=("warehouse_id",), pemilik=GUDANG,
        saring={"flow_type": "outbound"}),
    "shipment": _J("Surat jalan", "shipments", "shipment", _S(
        {}, {"dispatched": "Dikirim", "void": "Dianulir", "cancelled": "Dibatalkan"}),
        nomor=("shipment_no",), gudang=("warehouse_id",), pemilik=GUDANG, lahir="dispatched"),
    "logistics_delivery": _J("Kiriman", "logistics_deliveries", "delivery", _S(
        {"prepared": "Disiapkan", "loaded": "Dimuat", "in_transit": "Dalam perjalanan", "delivered": "Terkirim",
         "failed": "Gagal kirim"},
        {"completed": "Selesai", "cancelled": "Dibatalkan"}), pic=("driver_user_id",), tenggat=("eta", "pickup_date")),
    "perjalanan_kirim": _J("Perjalanan", "perjalanan_kirim", "perjalanan", _S(   # G4-A
        {"disusun": "Disusun", "berangkat": "Dalam perjalanan"}, {"selesai": "Selesai", "batal": "Dibatalkan"}),
        pic=("driver_user_id",), tenggat=("tanggal",)),
    "biaya_kirim": _J("Ongkos kirim", "biaya_kirim", "ongkir", _S(   # G4-A
        {}, {"dicatat": "Dicatat", "batal": "Dibatalkan"}), nomor=("sumber.number", "id")),
    "tax_invoice": _J("Faktur pajak", "tax_invoices", "tax_invoice", _S(
        {"draf": "Draf"},
        {"normal": "Normal", "pengganti": "Pengganti", "diganti": "Diganti", "batal": "Batal"})),
    "input_tax_invoice": _J("Faktur pajak masukan", "tax_invoices_in", "input_tax", _S(
        {}, {"recorded": "Tercatat", "cancelled": "Batal"}), lahir="recorded"),
    "ar_receipt": _J("Kwitansi", "ar_receipts", "ar_receipt", _S(
        {}, {"posted": "Terposting", "void": "Dianulir"}), pic=("created_by_id",), lahir="posted"),
    "sales_return": _J("Retur jual", "sales_returns", "sales_return", _S(
        {"draft": "Draf", "pending_approval": "Menunggu persetujuan", "approved": "Disetujui", "inspecting": "Inspeksi",
         "inspected": "Siap diselesaikan"},
        {"refund_settled": "Selesai · refund", "credit_settled": "Selesai · saldo pelanggan", "nego_settled": "Selesai · nego",
         "settled": "Selesai · per roll (campuran)", **_BATAL}), pic=("created_by_id",)),
    "purchase_return": _J("Retur beli", "purchase_returns", "purchase_return", _S(
        {"draft": "Draf", "pending_approval": "Menunggu persetujuan",
         "approved": "Disetujui"},   # barangnya masih harus dikirim ke pemasok; kapan beresnya: `_MASIH_JALAN`
        _BATAL), pic=("created_by_id",), gudang=("warehouse_id",)),
    "doc_amendment": _J("Koreksi dokumen", "doc_amendments", "doc_amendment", _S(
        {"pending_approval": "Menunggu persetujuan", "approved": "Disetujui"},
        {"applied": "Diterapkan", "auto_applied": "Diterapkan otomatis", "rejected": "Ditolak", "withdrawn": "Ditarik pengusul"}),
        pic=("proposed_by_id",)),
    "credit_note": _J("Nota kredit", "credit_notes", "credit_note", _S(
        {"pending_finance": "Menunggu Finance", "issued": "Terbit"}, {"posted": "Selesai", "void": "Batal"})),
    "cycle_count": _J("Opname", "cycle_count_sessions", "cycle_count", _S(
        {"open": "Terbuka", "submitted": "Diajukan",
         "draft": "Draf", "running": "Berjalan", "pending_approval": "Menunggu persetujuan"},   # sesi pendaftaran awal
        {"approved": "Disetujui", "approved_with_exceptions": "Disetujui, ada pengecualian", "rejected": "Ditolak",
         "completed": "Selesai"}),
        nomor=("number", "name"), gudang=("warehouse_id",), pemilik=GUDANG),
    "inspection": _J("Inspeksi & QC", "inspections", "inspection", _S(
        {"draft": "Draf (belum ditugaskan)", "assigned": "Ditugaskan", "in_progress": "Sedang diperiksa"},
        {"done": "Selesai (sudah diputuskan)", "closed": "Ditutup"}), pic=("assigned_to",), tenggat=("due_date",),
        gudang=("warehouse_id",)),
    "visit_plan": _J("Rencana kunjungan", "visit_plans", "visit_plan", _S(
        {"rencana": "Direncanakan"}, {"selesai": "Selesai", "batal": "Batal"}), nomor=("customer_name", "id"),
        pic=("sales_id",), tenggat=("date",)),
    "visit": _J("Kunjungan", "hr_visits", "visit", _S(
        {"ongoing": "Sedang berlangsung"}, {"done": "Selesai"}), nomor=("customer_name", "id"), pic=("user_id", "sales_id"),
        tenggat=("date",)),
    "lead": _J("Prospek", "crm_leads", "lead", _S(
        {"new": "Baru", "qualified": "Kualifikasi", "proposal": "Penawaran"},
        {"won": "Menang", "lost": "Kalah"}), nomor=("name", "id"), field="stage", pic=("owner_id",)),
}

#: G5-C — keadaan BARANG sebuah pesanan (Keep / Pending) dan keadaan pemeriksaannya. Satu sumber nama untuk semua layar,
#: pemberitahuan, dan unduhan; hitungannya di `services/keep_pending.py`.
KEADAAN_BARANG: Dict[str, str] = {
    "keep": "Keep", "pending": "Pending", "belum_verifikasi": "Belum diverifikasi Admin Sales",
}

#: Koleksi → jenis-jenisnya. Tugas gudang satu koleksi berisi dua jenis, dibedakan `saring`.
KOLEKSI: Dict[str, List[str]] = {}
for _k, _m in JENIS.items():
    KOLEKSI.setdefault(_m["koleksi"], []).append(_k)

#: Koleksi yang status-nya boleh ditulis lewat `pintu_status` tanpa punya linimasa sendiri → alasannya.
TANPA_KEJADIAN: Dict[str, str] = {
    "rfid_verify_sessions": "Sesi pindai RFID, bukan surat: hasilnya di `rfid_cycle_counts`, perjalanannya di `status_history` "
                            "sesinya. Tabel transisinya bersama sesi opname (`cycle_count_state`).",
    # G2-C (SKM-15) — keputusannya lewat pintu supaya hanya berhasil sekali; riwayatnya tetap di dokumennya sendiri.
    **{k: "Dokumen tanpa linimasa di Jejak Dokumen: riwayatnya di `timeline`/`history` dokumennya dan di audit." for k in (
        "price_approvals", "landed_cost_vouchers", "rfqs", "design_gallery", "md_specs", "hr_overtime", "vendor_bills",
        "supplier_contracts", "mkt_posts", "payment_plans", "bank_match_rules", "interco_loans",
        "customer_prices")},
}

#: Nama kejadian baku. Kejadian lain boleh dicatat; layar menampilkan teksnya apa adanya.
KEJADIAN: Dict[str, str] = {
    "dibuat": "Dibuat", "status": "Status berubah", "ditugaskan": "Ditugaskan", "tenggat": "Tenggat diubah",
    "disetujui_tingkat": "Disetujui satu tingkat",   # persetujuan bertingkat: statusnya masih menunggu tingkat berikutnya
    "dihapus": "Dihapus",
    # kejadian kiriman di riwayat pesanannya (`doc_events.catat_di_pesanan`): tidak memindahkan status pesanan
    "rencana_kirim": "Rencana kirim diubah", "kirim_ditetapkan": "Pengiriman ditetapkan",
    "masuk_perjalanan": "Masuk perjalanan", "perjalanan_diubah": "Perjalanan diubah",
    "keluar_perjalanan": "Dikeluarkan dari perjalanan", "perjalanan_batal": "Perjalanan dibatalkan",
    "berangkat": "Barang berangkat", "gagal_kirim": "Gagal kirim", "diterima_sebagian": "Diterima sebagian",
    "sj_terbit": "Surat jalan terbit", "sj_batal": "Surat jalan dibatalkan",
    "ongkir_dicatat": "Ongkos kirim dicatat", "ongkir_batal": "Catatan ongkos kirim dibatalkan",
    "ongkir_ditagih": "Ongkos kirim ditagihkan", "ongkir_tagih_batal": "Tagihan ongkos kirim dibatalkan",
    # langkah di luar status yang disimpan di `status_history` dokumennya (`doc_events._riwayat_dokumen`)
    "verified_by_sales_admin": "Diverifikasi admin sales", "batas_diperpanjang": "Batas diperpanjang",
    "fulfillment_decision": "Cara pemenuhan ditetapkan", "override_qty": "Jumlah disesuaikan", "catatan": "Catatan",
}


def jenis_dari(koleksi: str, doc: Optional[Dict[str, Any]] = None) -> str:
    """Jenis dokumen dari koleksi (dan isinya bila satu koleksi memuat beberapa jenis); "" = tidak dicatat."""
    calon = KOLEKSI.get(koleksi) or []
    for k in calon:
        syarat = JENIS[k]["saring"]
        if all((doc or {}).get(f) == v for f, v in syarat.items()):
            return k
    return ""


def _rapikan(kode: str) -> str:
    t = str(kode or "").replace("_", " ").strip()
    return t[:1].upper() + t[1:]


def label_kejadian(kode: str) -> str:
    """Nama kejadian untuk layar; yang belum terdaftar dirapikan, tidak pernah mentah."""
    return KEJADIAN.get(kode) or _rapikan(kode)


def label_khusus(jenis: str, status: Any, doc: Optional[Dict[str, Any]]) -> str:
    """Label yang hanya benar untuk dokumen tertentu; "" = pakai label umumnya. Uji ulang kain memakai status yang sama
    dengan sample biasa, tetapi tidak memilih pemenang."""
    if jenis == "md_sample" and status == "decided" and (doc or {}).get("purpose") == "revalidation":
        putusan = doc.get("decision") or {}
        if putusan.get("result") == "pass":
            return "Lulus uji ulang"
        if putusan.get("result"):
            return "Gagal, override PIC" if putusan.get("override") else "Gagal, diputus PIC"
    if jenis == "picking_task" and status == "cancelled" and (doc or {}).get("dibawa_ke"):
        return "Dibawa ke Transit"      # barangnya pindah ke tugas di Transit, bukan pesanan yang dibatalkan
    return ""


def label(jenis: str, status: Any, doc: Optional[Dict[str, Any]] = None) -> str:
    """Label status; kode di luar kamus (dokumen lama) dirapikan, tidak pernah mentah. `doc` = isi dokumennya bila ada."""
    if status in (None, ""):
        return ""
    khusus = label_khusus(jenis, status, doc)
    if khusus:
        return khusus
    m = JENIS.get(jenis) or {}
    return (m.get("status") or {}).get(str(status), (_rapikan(status), False))[0]


#: Status akhir yang pekerjaannya masih berjalan di kolom lain: (jenis, status) → (kolom, isi yang berarti belum beres).
_MASIH_JALAN: Dict[Tuple[str, str], Tuple[str, Tuple[str, ...]]] = {
    ("purchase_return", "approved"): ("supplier_status", ("requested_supplier", "shipped_supplier", "rejected_supplier")),
}


def selesai(jenis: str, status: Any, doc: Optional[Dict[str, Any]] = None) -> bool:
    """True bila pada status ini tidak ada lagi yang harus dikerjakan pada dokumennya. `doc` = isi dokumennya bila ada:
    sebagian dokumen tetap di status akhirnya sementara pekerjaannya berjalan di kolom lain."""
    lanjutan = _MASIH_JALAN.get((jenis, str(status or "")))
    if lanjutan and doc is not None:
        return str(doc.get(lanjutan[0]) or "") not in lanjutan[1]
    return ((JENIS.get(jenis) or {}).get("status") or {}).get(str(status or ""), ("", False))[1]


def _isi(doc: Dict[str, Any], kolom: Iterable[str]) -> str:
    for k in kolom:
        v = doc.get(k)
        if v not in (None, "") and not isinstance(v, (dict, list)):
            return str(v)
    return ""


def kolom(jenis: str) -> List[str]:
    """Kolom dokumen yang dibaca pencatat kejadian (untuk proyeksi kecil)."""
    m = JENIS.get(jenis) or {}
    return sorted({"id", "entity_id", "customer_id", "updated_at", "version", m.get("field", "status"),
                   *m.get("nomor", ()), *m.get("pic", ()), *m.get("tenggat", ()), *m.get("gudang", ()),
                   *m.get("saring", {})})


def kolom_koleksi(koleksi: str) -> List[str]:
    return sorted({k for j in KOLEKSI.get(koleksi, []) for k in kolom(j)})


def pemegang(jenis: str, doc: Dict[str, Any]) -> Dict[str, str]:
    """Siapa yang memegang dokumen dan tenggatnya: {pemilik, pic_id, warehouse_id, due_at}. Tugas gudang → gudangnya;
    `pic_id` di sana hanya terisi bila tugas itu sengaja diserahkan ke satu orang."""
    m = JENIS.get(jenis) or {}
    return {"pemilik": m.get("pemilik", ORANG), "pic_id": _isi(doc, m.get("pic", ("pic_id",))),
            "warehouse_id": _isi(doc, m.get("gudang", ())), "due_at": _isi(doc, m.get("tenggat", ()))}


def nomor(jenis: str, doc: Dict[str, Any]) -> str:
    return _isi(doc, (JENIS.get(jenis) or {}).get("nomor", ("number",))) or str(doc.get("id") or "")


def snapshot() -> Dict[str, Any]:
    """Bentuk yang dikirim ke layar (`GET /api/enums` → `doc_status`)."""
    return {k: {"label": m["label"], "ranah": m["ranah"], "pemilik": m["pemilik"],
                "status": [{"value": s, "label": t, "selesai": b} for s, (t, b) in m["status"].items()]}
            for k, m in JENIS.items()}


def kamus_layar() -> Dict[str, Any]:
    """Isi `frontend/src/utils/kamusStatus.json`: label per ranah + jenis dokumen → ranahnya."""
    return {"_catatan": "Dibangkitkan dari backend/doc_status_registry.py. Jangan disunting; jalankan "
                        "`python scripts/buat_kamus_status.py`.",
            "jenis": {k: {"label": m["label"], "ranah": m["ranah"]} for k, m in JENIS.items()},
            "ranah": {**{m["ranah"]: {s: t for s, (t, _b) in m["status"].items()} for m in JENIS.values()},
                      "keadaan_barang": dict(KEADAAN_BARANG)}}
