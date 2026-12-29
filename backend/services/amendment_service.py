"""FASE G-1 — **FONDASI AMANDEMEN**: tidak ada lagi perubahan angka secara diam-diam.

MASALAH YANG DISELESAIKAN
-------------------------
Sebelum ini ada dua ekstrem yang sama-sama buruk:

1. Dokumen finansial **tidak bisa dikoreksi sama sekali** lewat aplikasi
   (`PATCH /api/sales-orders/{id}`, ditutup PP-02, hanya mengizinkan `sales_name`, `shipment_policy`,
   `notes`). Akibatnya koreksi nyata dikerjakan di luar sistem — lewat WhatsApp, atau
   lebih buruk, langsung di database.
2. Kalau field uang dibuka begitu saja, angka bisa berubah **tanpa jejak**: tidak ada
   alasan, tidak ada penyetuju, tidak ada dampak yang tercatat.

Fase ini membuka jalan tengah yang aman:

    KOREKSI = DOKUMEN AMANDEMEN BERNOMOR
      label alasan  +  dampak (Rp & %)  +  persetujuan berbasis dampak
      +  jejak dua arah (refs)  +  audit  +  ledger append-only

DUA CARA MENERAPKAN (dipilih otomatis, dapat dikonfigurasi)
-----------------------------------------------------------
* `re_derive`   — dokumen **belum terbit** (belum difakturkan/dibayar): nilai dihitung
                  ulang memakai mesin harga yang sama dengan pembuatan order, snapshot
                  sebelum-sesudah disimpan.
* `credit_note` / `debit_note` — dokumen **sudah terbit**: angkanya TIDAK PERNAH diubah.
                  Selisihnya diterbitkan sebagai nota yang tertaut ke dokumen asal
                  (aturan repo #7 — ledger append-only, koreksi lewat nota/reversal).

Seluruh ambang ada di registry FASE G-0 (`config_catalog_finance.py`) sehingga admin
bisa mengubahnya dari Pusat Pengaturan tanpa deploy — permintaan eksplisit pemilik
*"jangan hardcode aturan"*.
"""
from typing import Any, Dict, List, Optional, Tuple

from core_utils import new_id, next_doc_number, now_iso, qty_num_id, rupiah, safe_doc, timeline_entry
from db import db
from services import atomic_claim as saga
from services import baris_pesanan
from services import config_service
from services import pegangan
from services import pintu_status
from services.config_resolver import resolve
from services.kunci_pesanan import kunci_pesanan
from services.pesanan_tuntas import ambil_yang_mati, kunci_pesanan as kunci_tuntas
from services.tax_config_service import potret_dokumen

AMD_COLL = "doc_amendments"
REASON_COLL = "amendment_reasons"
#: G6-B — dokumen dari satu pintu "Permintaan perubahan" (`permintaan_perubahan_service`): barang, warna, jumlah, alamat,
#: tanggal, cara kirim, harga. Diterapkan oleh mesin ubah pesanan, bukan `_apply_re_derive`.
JENIS_PERUBAHAN = "perubahan_pesanan"
#: G6-B — kunci pada permintaan yang sudah diputus tetapi belum tuntas diterapkan; niatnya dilanjutkan `lanjutkan_penerapan`.
AKSI_TERAP = "amendment_apply"

# Field baris dokumen yang boleh dikoreksi lewat amandemen.
EDITABLE_FIELDS = {"quantity", "price", "discount_percent"}
FIELD_LABEL = {
    "quantity": "Jumlah", "price": "Harga satuan", "discount_percent": "Diskon baris (%)",
    "order_discount_percent": "Diskon pesanan (%)",
}

# Label alasan bawaan. Sengaja MINIM & bisa ditambah/dinonaktifkan admin lewat API —
# daftar ini hanya bibit awal, bukan aturan permanen.
DEFAULT_REASONS: List[Dict[str, Any]] = [
    {"code": "data_entry_error", "label": "Salah entri data",
     "help": "Angka yang masuk memang keliru diketik. Koreksi mengembalikan ke nilai benar.",
     "affects_master": False},
    {"code": "price_correction", "label": "Koreksi harga",
     "help": "Harga yang dipakai bukan harga yang disepakati.",
     "affects_master": False},
    {"code": "customer_negotiation", "label": "Negosiasi pelanggan",
     "help": "Pelanggan meminta penyesuaian dan disetujui secara komersial.",
     "affects_master": False},
    {"code": "qty_adjustment", "label": "Perubahan jumlah pesanan",
     "help": "Pelanggan menambah/mengurangi jumlah setelah pesanan dibuat.",
     "affects_master": False},
    {"code": "discount_grant", "label": "Pemberian diskon tambahan",
     "help": "Diskon di luar skema standar, mis. kompensasi keterlambatan.",
     "affects_master": False},
    {"code": "permintaan_toko", "label": "Permintaan toko",   # G6-B
     "help": "Toko mengubah barang, warna, alamat, tanggal, atau cara kirim sebelum barangnya disiapkan.",
     "affects_master": False},
    {"code": "master_price_update", "label": "Harga master berubah",
     "help": "Harga acuan produk diperbarui dan dokumen terbuka ikut disesuaikan.",
     "affects_master": True},
    # FASE G-2 — label alasan untuk keputusan DENDA keterlambatan (bisa ditambah admin).
    {"code": "penalty_waiver", "label": "Pembebasan denda (kebijaksanaan manajemen)",
     "help": "Denda dibebaskan sebagai kebijaksanaan komersial agar hubungan dagang terjaga.",
     "affects_master": False, "applies_to": ["penalty"]},
    {"code": "penalty_negotiation", "label": "Negosiasi denda dengan pelanggan",
     "help": "Nominal denda disepakati lebih rendah setelah pembicaraan dengan pelanggan.",
     "affects_master": False, "applies_to": ["penalty"]},
    {"code": "late_due_to_us", "label": "Keterlambatan karena pihak kami",
     "help": "Pembayaran terlambat karena dokumen/tagihan dari kami terlambat sampai.",
     "affects_master": False, "applies_to": ["penalty"]},
    # FASE G-3 — label alasan untuk keputusan SELISIH PEMBAYARAN (lebih/kurang bayar).
    {"code": "rounding_diff", "label": "Pembulatan / biaya transfer",
     "help": "Selisih receh karena pembulatan nominal atau biaya transfer bank yang "
             "dipotong pihak bank. Masih di dalam toleransi yang diizinkan admin.",
     "affects_master": False, "applies_to": ["payment_variance"]},
    {"code": "bank_charge", "label": "Dipotong biaya bank",
     "help": "Pelanggan mentransfer penuh tetapi bank memotong biaya kirim sehingga uang "
             "yang sampai lebih kecil.",
     "affects_master": False, "applies_to": ["payment_variance", "finance_case"]},
    {"code": "partial_payment_agreed", "label": "Bayar sebagian (disepakati)",
     "help": "Pelanggan hanya mampu membayar sebagian dan sisanya disepakati tetap ditagih "
             "atau dijadwalkan ulang.",
     "affects_master": False, "applies_to": ["payment_variance"]},
    {"code": "term_extension", "label": "Perpanjangan tempo disepakati",
     "help": "Sisa tagihan dijadwalkan ulang ke tanggal baru atas kesepakatan bersama.",
     "affects_master": False, "applies_to": ["payment_variance"]},
    {"code": "uncollectible_small", "label": "Sisa kecil tak layak ditagih",
     "help": "Sisa piutang terlalu kecil dibanding biaya menagihnya, diputus dihapus.",
     "affects_master": False, "applies_to": ["payment_variance"]},
    {"code": "customer_overtransfer", "label": "Pelanggan transfer berlebih",
     "help": "Uang yang masuk lebih besar dari tagihan — perlu diputus jadi deposit, "
             "dialokasikan ke pesanan lain, atau dikembalikan.",
     "affects_master": False, "applies_to": ["payment_variance"]},
    {"code": "customer_refund_request", "label": "Pelanggan minta dana dikembalikan",
     "help": "Kelebihan bayar diminta kembali oleh pelanggan (kas keluar).",
     "affects_master": False, "applies_to": ["payment_variance", "finance_case"]},
    {"code": "supplier_discount", "label": "Potongan dari supplier",
     "help": "Supplier menyetujui sisa tagihan tidak perlu dibayar (potongan/pembulatan).",
     "affects_master": False, "applies_to": ["payment_variance"]},
    {"code": "supplier_advance", "label": "Uang muka / titipan ke supplier",
     "help": "Kelebihan bayar ke supplier disepakati menjadi uang muka yang dipotongkan "
             "pada tagihan atau kontrabon berikutnya.",
     "affects_master": False, "applies_to": ["payment_variance", "finance_case", "contra_bon"]},
    # FASE G-7 — label alasan untuk KONTRABON (keputusan selisih 3-way & potongan).
    {"code": "cb_return_credit", "label": "Potongan retur beli (nota debit)",
     "help": "Barang sudah dikembalikan dan supplier setuju nilainya dipotong dari tagihan "
             "siklus ini. Jurnalnya sudah lahir saat retur disetujui.",
     "affects_master": False, "applies_to": ["contra_bon"]},
    {"code": "cb_supplier_late", "label": "Denda keterlambatan supplier",
     "help": "Supplier terlambat mengirim melewati kesepakatan dan dendanya dipotong dari "
             "tagihan.",
     "affects_master": False, "applies_to": ["contra_bon"]},
    {"code": "cb_qty_shortfall", "label": "Barang kurang dari yang ditagih",
     "help": "Faktur menagih lebih banyak daripada barang yang benar-benar diterima gudang, "
             "dan supplier setuju selisihnya dipotong.",
     "affects_master": False, "applies_to": ["contra_bon"]},
    {"code": "cb_price_agreed", "label": "Selisih harga sudah disepakati",
     "help": "Harga di faktur berbeda dari harga PO tetapi memang sudah disepakati bersama "
             "(mis. penyesuaian bahan baku), jadi tetap dibayar penuh.",
     "affects_master": False, "applies_to": ["contra_bon"]},
    {"code": "cb_invoice_wrong", "label": "Faktur supplier keliru — minta koreksi",
     "help": "Fakturnya sendiri salah (jumlah/harga/nomor PO), jadi kontrabon ditahan sampai "
             "supplier menerbitkan faktur pengganti.",
     "affects_master": False, "applies_to": ["contra_bon"]},
    {"code": "cb_other_agreed", "label": "Potongan lain yang disepakati",
     "help": "Potongan di luar jenis baku yang disetujui kedua pihak; catat kesepakatannya "
             "di keterangan supaya bisa dibaca auditor.",
     "affects_master": False, "applies_to": ["contra_bon"]},
    # FASE G-9 — label alasan untuk penyelesaian KASUS KEUANGAN (Pusat Kasus Keuangan).
    {"code": "case_wrong_account", "label": "Salah rekening tujuan",
     "help": "Pelanggan mentransfer ke rekening perusahaan yang bukan tujuan, sehingga "
             "dananya perlu dipindah-bukukan ke rekening yang benar.",
     "affects_master": False, "applies_to": ["finance_case"]},
    {"code": "case_employee_account", "label": "Masuk rekening pribadi karyawan",
     "help": "Uang perusahaan sempat dipegang karyawan karena pelanggan mentransfer ke "
             "rekening pribadinya; wajib diakui sebagai piutang karyawan lalu disetorkan.",
     "affects_master": False, "applies_to": ["finance_case"]},
    {"code": "case_identified_owner", "label": "Pemilik dana ketemu",
     "help": "Dana yang tadinya tak dikenal akhirnya terbukti milik pelanggan tertentu "
             "sehingga bisa dialokasikan ke pesanannya.",
     "affects_master": False, "applies_to": ["finance_case"]},
    {"code": "case_third_party_payer", "label": "Dibayar pihak ketiga atas nama pelanggan",
     "help": "Transfer datang dari nama orang/PT lain, dan pelanggan memberi bukti bahwa "
             "pembayaran itu memang atas namanya.",
     "affects_master": False, "applies_to": ["finance_case"]},
    {"code": "case_duplicate_payment", "label": "Terbukti bayar dua kali",
     "help": "Pembayaran yang sama masuk dua kali; kelebihannya dikembalikan atau dipakai "
             "untuk pesanan lain.",
     "affects_master": False, "applies_to": ["finance_case"]},
    {"code": "case_wrong_invoice", "label": "Menempel di pesanan yang salah",
     "help": "Pembayaran tercatat melunasi pesanan yang bukan tujuan pelanggan sehingga "
             "alokasinya dipindahkan.",
     "affects_master": False, "applies_to": ["finance_case"]},
    {"code": "case_cheque_bounced", "label": "Cek / giro ditolak bank",
     "help": "Bank menolak pencairan cek/giro sehingga pembayaran yang sudah dicatat harus "
             "dibatalkan dan piutang hidup kembali.",
     "affects_master": False, "applies_to": ["finance_case"]},
    {"code": "case_wrong_entity", "label": "Masuk ke PT yang salah",
     "help": "Uang diterima PT lain dalam grup, padahal tagihannya milik PT ini; "
             "diselesaikan lewat settlement antar entitas.",
     "affects_master": False, "applies_to": ["finance_case"]},
    {"code": "case_unidentified_returned", "label": "Dana tak dikenal dikembalikan",
     "help": "Sampai batas waktu pemilik dana tidak ditemukan, sehingga uangnya "
             "dikembalikan ke pengirim.",
     "affects_master": False, "applies_to": ["finance_case"]},
    # CR-T3 — alasan IZIN KREDIT (ASUMSI unit: tiga benih; Admin bisa mengubahnya di master alasan).
    {"code": "cr_riwayat_baik", "label": "Riwayat bayar baik",
     "help": "Pelanggan selama ini membayar tepat waktu, jadi kelebihan plafon atau telat kali ini bisa ditoleransi.",
     "affects_master": False, "applies_to": ["credit_override"]},
    {"code": "cr_jaminan", "label": "Ada jaminan atau giro mundur",
     "help": "Pelanggan menyerahkan jaminan atau giro bertanggal mundur senilai izin yang diminta.",
     "affects_master": False, "applies_to": ["credit_override"]},
    {"code": "cr_lain", "label": "Lainnya (jelaskan di catatan)",
     "help": "Alasan di luar daftar; jelaskan di catatan supaya pemutus dan auditor bisa membacanya.",
     "affects_master": False, "applies_to": ["credit_override"]},
]


class AmendmentError(ValueError):
    """Kesalahan yang pesannya SIAP TAMPIL ke user (Bahasa Indonesia)."""
    status_code = 400


class PermintaanDitutup(AmendmentError):
    """Permintaannya sudah ditutup karena keadaan pesanan berubah (batal, dikirim): kalah cepat, bukan salah isi."""
    status_code = 409


# ── Label alasan (configurable) ─────────────────────────────────────────────
async def ensure_reasons() -> None:
    """Pasang label alasan bawaan bila belum ada (idempotent, aman dipanggil ulang).

    **Perluasan taksonomi ikut sampai ke basis data yang sudah jalan.** Dulu fungsi ini
    hanya memakai `$setOnInsert`, sehingga saat sebuah label lama dipakai domain BARU
    (mis. FASE G-9 memakai `bank_charge` & `customer_refund_request` untuk kasus keuangan)
    dokumen yang sudah ada tidak pernah diperbarui — akibatnya penyelesaian kasus ditolak
    dengan pesan *"label alasan bukan untuk kasus keuangan"* padahal kodenya sudah benar.
    Kini `applies_to` di-`$addToSet` supaya domain baru menempel, sementara `label`/`help`
    TIDAK ditimpa (admin boleh menyunting kalimatnya sendiri).
    """
    for row in DEFAULT_REASONS:
        applies = row.get("applies_to") or ["sales_order"]
        await db[REASON_COLL].update_one(
            {"code": row["code"]},
            {"$setOnInsert": {
                "id": new_id("amr"), "code": row["code"], "label": row["label"],
                "help": row["help"],
                "affects_master": row["affects_master"], "status": "active",
                "created_at": now_iso(), "updated_at": now_iso(),
            },
             "$addToSet": {"applies_to": {"$each": list(applies)}}},
            upsert=True,
        )


async def list_reasons(doc_type: str = "", include_inactive: bool = False) -> List[Dict[str, Any]]:
    await ensure_reasons()
    flt: Dict[str, Any] = {} if include_inactive else {"status": "active"}
    if doc_type:
        flt["applies_to"] = doc_type
    rows = await db[REASON_COLL].find(flt, {"_id": 0}).sort("label", 1).to_list(500)
    return [safe_doc(r) for r in rows]


async def upsert_reason(payload: Dict[str, Any], actor: str = "") -> Dict[str, Any]:
    code = (payload.get("code") or "").strip()
    if not code:
        raise AmendmentError("Kode label alasan wajib diisi.")
    if not (payload.get("label") or "").strip():
        raise AmendmentError("Nama label alasan wajib diisi.")
    now = now_iso()
    doc = {
        "code": code, "label": payload["label"].strip(), "help": payload.get("help", ""),
        "applies_to": payload.get("applies_to") or ["sales_order"],
        "affects_master": bool(payload.get("affects_master")),
        "status": payload.get("status") or "active",
        "updated_at": now, "updated_by": actor,
    }
    await db[REASON_COLL].update_one(
        {"code": code},
        {"$set": doc, "$setOnInsert": {"id": new_id("amr"), "created_at": now}},
        upsert=True,
    )
    return safe_doc(await db[REASON_COLL].find_one({"code": code}, {"_id": 0}))


# ── Kebijakan (dibaca dari registry FASE G-0) ───────────────────────────────
async def _cfg(key: str, entity_id: str = "") -> Any:
    res = await resolve(key, {"entity_id": entity_id or ""})
    return res["value"]


async def _dual_control_aktif(entity_id: str = "") -> bool:
    from services import dual_control as _dc   # KF-T6
    return await _dc.butuh_orang_kedua("amandemen", entity_id or "")


async def policy_snapshot(entity_id: str = "") -> Dict[str, Any]:
    """Rekam ambang yang BERLAKU SAAT ITU, supaya keputusan bisa diaudit ulang nanti."""
    # KP-T4 — siapa yang memutus dan batas "naik ke penyetuju berikutnya" dari Aturan Persetujuan (jenis `amendment`):
    # `approver_role` = peran kompatibel rentang pertama (tampilan/notifikasi), `admin_approval_above` = batas bawah
    # rentang kedua jenjang 1 (0 = satu rentang). Kunci `amendment.approver_role|admin_approval_above` tidak dipakai lagi.
    from services import approval_policy_service as _aps
    tiers = sorted([r for r in (await _aps.rows_for("amendment", entity_id or None))["rows"]
                    if int(r.get("level") or 1) == 1 and (r.get("roles") or r.get("any_holder"))],
                   key=lambda r: float(r.get("min_amount") or 0))
    return {
        "approval_threshold_amount": float(await _cfg("amendment.approval_threshold_amount", entity_id)),
        "approval_threshold_pct": float(await _cfg("amendment.approval_threshold_pct", entity_id)),
        "approver_role": (tiers[0].get("legacy_role") or (tiers[0].get("roles") or ["manager"])[0]) if tiers
        else "manager",
        "admin_approval_above": float(tiers[1].get("min_amount") or 0) if len(tiers) > 1 else 0.0,
        # KF-T6 — alias: sakelar lama `not_used`; nilainya kini `kontrol.amandemen.min_orang` (dual_control).
        "dual_control": await _dual_control_aktif(entity_id),
        "require_note_above": float(await _cfg("amendment.require_note_above", entity_id)),
        "issued_doc_policy": str(await _cfg("amendment.issued_doc_policy", entity_id)),
        "perubahan_nilai_wajib_setuju": bool(await _cfg("amendment.perubahan_nilai_wajib_setuju", entity_id)),   # G6-B
        "captured_at": now_iso(),
    }


# ── Dokumen sumber ───────────────────────────────────────────────────────────
async def _load_order(doc_id: str) -> Dict[str, Any]:
    order = safe_doc(await db.sales_orders.find_one({"id": doc_id}, {"_id": 0}))
    if not order:
        raise AmendmentError("Pesanan tidak ditemukan.")
    return order


async def is_issued(order: Dict[str, Any]) -> Tuple[bool, str]:
    """Apakah dokumen sudah 'terbit' sehingga angkanya tidak boleh diubah lagi?

    Terbit = sudah ada Faktur Pajak aktif, ATAU sudah dibayar (sebagian/penuh),
    ATAU sudah masuk tahap penyelesaian. Alasannya dikembalikan agar bisa
    ditampilkan ke user (bukan penolakan tanpa penjelasan).
    """
    # PK-45 (TX-02) — faktur batal berstatus "batal" (tax_invoice_service.cancel_tax_invoice).
    # TX-T2 — hanya faktur TERBIT (`normal`/`pengganti`) yang mengunci; draf, faktur `diganti`, dan dokumen pajak retur
    # tidak.
    inv = await db.tax_invoices.find_one(
        {"order_id": order["id"], "status": {"$in": ["normal", "pengganti"]}, "doc_kind": {"$ne": "retur"},
         "trigger": {"$ne": "ongkir"}},   # G4-A — faktur ongkir bukan faktur barang pesanan
        {"_id": 0, "number": 1})
    if inv:
        return True, f"sudah terbit Faktur Pajak {inv.get('number', '')}".strip()
    if float(order.get("paid_total", 0) or 0) > 0 or order.get("payment_status") in {"paid", "partial"}:
        return True, "sudah ada pembayaran masuk"
    if order.get("status") in {"delivered", "completed", "closed", "shipped", "partially_shipped", "done"}:
        return True, f"pesanan sudah berstatus '{order.get('status')}'"
    # L02 LN-022-T03 — pendapatan sudah dijurnal (per pesanan / per surat jalan) = sudah terbit.
    je = await db.journal_entries.find_one(
        {"status": {"$ne": "void"}, "$or": [{"source_type": "sales_order", "source_id": order["id"]},
                                             {"source_type": "shipment_revenue", "reversed": {"$ne": True}, "ref.order_id": order["id"]}]},
        {"_id": 0, "id": 1})
    if je:
        return True, "pendapatan pesanan sudah dijurnal"
    return False, ""


def _apply_changes(items: List[Dict[str, Any]], changes: List[Dict[str, Any]],
                   faktor: Optional[Dict[str, float]] = None) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Terapkan perubahan ke SALINAN item; kembalikan (item_baru, diff_terbaca). `faktor` = `uom_service.faktor_pesanan`
    (faktor satuan asli per barang; tanpa itu dipakai perbandingan yang tersimpan di baris)."""
    new_items = [dict(it) for it in items]
    by_pid = {it.get("product_id"): it for it in new_items}
    diff: List[Dict[str, Any]] = []
    for ch in changes:
        pid = ch.get("product_id")
        field = ch.get("field")
        if field not in EDITABLE_FIELDS:
            raise AmendmentError(
                f"Field '{field}' tidak bisa dikoreksi lewat amandemen "
                f"(yang boleh: {', '.join(sorted(EDITABLE_FIELDS))}).")
        item = by_pid.get(pid)
        if not item:
            raise AmendmentError(f"Baris produk '{pid}' tidak ada di pesanan ini.")
        if baris_pesanan.kembar({"items": items}, pid):   # P1-G — dulu diam-diam hanya baris terakhir yang berubah
            raise AmendmentError(f"{item.get('product_name') or item.get('sku') or pid} ada di dua baris pesanan ini, jadi tidak bisa "
                                 "diubah di sini. Buat pesanan baru.")
        old = float(item.get(field, 0) or 0)
        new = float(ch.get("to", 0) or 0)
        if new < 0:
            raise AmendmentError(f"{FIELD_LABEL.get(field, field)} tidak boleh negatif.")
        if field == "quantity" and new <= 0:
            raise AmendmentError("Jumlah harus lebih dari nol. Untuk membatalkan baris, "
                                 "gunakan pembatalan pesanan atau retur.")
        if field == "price" and round(new, 2) <= 0 and not item.get("is_sample"):
            raise AmendmentError("Harga satuan tidak boleh 0 kecuali baris sample (KN-E03).")
        if abs(old - new) < 0.0001:
            continue
        if field == "quantity":
            # KN-E04(d) — base_quantity & backorder ikut qty baru; tak boleh di bawah reservasi.
            oq = float(item.get("quantity") or 0)
            ob = float(item.get("base_quantity") or oq)
            nb = round(new * ((faktor or {}).get(pid) or ((ob / oq) if oq > 0 else 1.0)), 4)
            reserved = float(item.get("reserved_qty") or 0) + float(item.get("intercompany_pending_qty") or 0)
            if nb + 0.0001 < reserved:
                raise AmendmentError(
                    f"Jumlah baru {qty_num_id(new)} di bawah qty yang sudah direservasi/dikirim untuk "
                    f"'{item.get('product_name') or pid}'. Lepas rollnya dulu di rincian pesanan.")
            item["base_quantity"] = nb
            if "backorder_qty" in item:
                bo = round(nb - reserved, 2)
                item["backorder_qty"] = bo if bo >= 0.01 else 0.0
        item[field] = new
        diff.append({
            "product_id": pid,
            "product_name": item.get("product_name") or item.get("sku") or pid,
            "field": field, "label": FIELD_LABEL.get(field, field),
            "from": old, "to": new,
        })
    return new_items, diff


async def _reason_or_fail(reason_code: str, doc_type: str) -> Dict[str, Any]:
    await ensure_reasons()
    reason = safe_doc(await db[REASON_COLL].find_one(
        {"code": reason_code, "status": "active"}, {"_id": 0}))
    if not reason:
        raise AmendmentError(
            "Label alasan wajib dipilih dan harus yang masih aktif. "
            "Admin bisa menambah label baru di Pusat Amandemen.")
    if reason.get("applies_to") and doc_type not in reason["applies_to"]:
        raise AmendmentError(f"Label alasan '{reason['label']}' tidak berlaku untuk {doc_type}.")
    return reason


def evaluate_policy(delta: float, base_amount: float, policy: Dict[str, Any],
                    issued: bool, cumulative_abs: Optional[float] = None) -> Dict[str, Any]:
    """Tentukan: perlu approval? oleh siapa? diterapkan dengan cara apa?

    Membaca ambang dari `policy` (snapshot registry) — TIDAK ada angka hardcode di sini,
    sehingga aturannya benar-benar bisa diubah admin tanpa deploy.
    """
    # KN-E03 — ambang dinilai terhadap AKUMULASI koreksi dan total AWAL pesanan,
    # supaya koreksi kecil berulang tidak bisa memotong nilai tanpa persetujuan.
    abs_delta = abs(round(delta, 2))
    if cumulative_abs is not None:
        abs_delta = max(abs_delta, round(cumulative_abs, 2))
    pct = (abs_delta / base_amount * 100.0) if base_amount else 0.0

    over_amount = abs_delta >= policy["approval_threshold_amount"] > 0
    over_pct = pct >= policy["approval_threshold_pct"] > 0
    requires_approval = bool(over_amount or over_pct)

    required_role = policy["approver_role"]
    if abs_delta >= policy["admin_approval_above"] > 0:
        required_role = "admin"
        requires_approval = True

    if issued and policy["issued_doc_policy"] == "note_only":
        method = "credit_note" if delta < 0 else "debit_note"
    else:
        method = "re_derive"

    reasons: List[str] = []
    if method == "re_derive" and policy.get("perubahan_nilai_wajib_setuju"):   # G6-B, keputusan pemilik 6
        requires_approval = True
        reasons.append("Perubahan yang mengubah nilai pesanan menunggu persetujuan.")
    if over_amount:
        reasons.append(
            f"Dampak {rupiah(abs_delta)} mencapai ambang Rp "
            f"{policy['approval_threshold_amount']:,.0f}".replace(",", "."))
    if over_pct:
        reasons.append(
            f"Dampak {qty_num_id(pct)}% mencapai ambang {qty_num_id(policy['approval_threshold_pct'])}%")
    if required_role == "admin" and abs_delta >= policy["admin_approval_above"] > 0:
        reasons.append(
            f"Dampak {rupiah(abs_delta)} di atas batas admin Rp "
            f"{policy['admin_approval_above']:,.0f}".replace(",", "."))
    if not reasons:
        reasons.append("Dampak di bawah semua ambang — boleh langsung diterapkan.")

    return {
        "requires_approval": requires_approval,
        "required_role": required_role if requires_approval else "",
        "approval_amount": abs_delta,   # KP-T4 — nilai yang dinilai Aturan Persetujuan saat diputus (termasuk akumulasi)
        "method": method,
        "delta_pct": round(pct, 4),
        "explain": reasons,
    }


_COUNTED_STATUSES = ("pending_approval", "approved", "applied", "auto_applied")


async def _prior_amendment_load(doc_id: str, current_total: float, kecuali: str = "") -> Tuple[float, float]:
    """(total awal pesanan, Σ|delta| amandemen sebelumnya) — KN-E03. `kecuali` = dokumen yang sedang dinilai ulang. G6-B —
    permintaan perubahan dihitung sebesar bobotnya (barang ditukar seharga: selisihnya nol, nilai yang berpindah tidak)."""
    rows = await db[AMD_COLL].find(
        {"doc_id": doc_id, "id": {"$ne": kecuali}, "status": {"$in": list(_COUNTED_STATUSES)}},
        {"_id": 0, "impact": 1, "before": 1, "bobot": 1, "created_at": 1}).sort("created_at", 1).to_list(None)
    if not rows:
        return current_total, 0.0
    base = float((rows[0].get("before") or {}).get("grand_total") or current_total)
    return base, sum(max(abs(float((r.get("impact") or {}).get("delta") or 0)), float(r.get("bobot") or 0)) for r in rows)


async def _price_guard_flags(new_items: List[Dict[str, Any]], old_items: List[Dict[str, Any]],
                             entity_id: str) -> List[str]:
    """KN-E03 — harga/diskon hasil koreksi wajib lolos price guard (lantai harga, HPP)."""
    from services import price_guard_service as pg
    old_by = {it.get("product_id"): it for it in old_items}
    out: List[str] = []
    for it in new_items:
        o = old_by.get(it.get("product_id")) or {}
        if it.get("is_sample"):
            continue
        if (float(it.get("price") or 0) == float(o.get("price") or 0)
                and float(it.get("discount_percent") or 0) == float(o.get("discount_percent") or 0)):
            continue
        qty = float(it.get("quantity") or 0)
        bq = float(it.get("base_quantity") or qty)
        factor = (bq / qty) if qty > 0 and bq > 0 else 1.0
        net = float(it.get("price") or 0) * (1 - float(it.get("discount_percent") or 0) / 100.0)
        res = await pg.evaluate_product_id(net / factor, entity_id, it.get("product_id") or "")
        if res.get("below_floor"):
            out.append(f"{it.get('product_name') or it.get('sku')}: {res.get('summary')}")
    return out


_NOTE_METHODS = ("credit_note", "debit_note")


async def _note_baseline(order: Dict[str, Any], exclude_id: str = ""
                         ) -> Tuple[List[Dict[str, Any]], float, bool, set]:
    """LN-022-T03 — nilai efektif dokumen terbit = item asal + perubahan nota yang SUDAH terbit.
    Kembalikan (item_efektif, diskon_pesanan, ada_nota, kunci produk/field yang masih pending)."""
    rows = await db[AMD_COLL].find(
        {"doc_id": order["id"], "method": {"$in": list(_NOTE_METHODS)}, "id": {"$ne": exclude_id},
         "status": {"$in": ["pending_approval", "approved", "applied", "auto_applied"]}},
        {"_id": 0, "id": 1, "changes": 1, "status": 1, "created_at": 1}).sort("created_at", 1).to_list(None)
    # disetujui dan notanya sudah terbit, tetapi prosesnya mati sebelum tercatat berlaku: harganya sudah berlaku
    terbit = {n["amendment_id"] async for n in db.credit_notes.find(
        {"amendment_id": {"$in": [r["id"] for r in rows if r["status"] == "approved"]}, "status": {"$ne": "void"}},
        {"_id": 0, "amendment_id": 1})} if any(r["status"] == "approved" for r in rows) else set()
    items = [dict(it) for it in order.get("items") or []]
    by_pid = {it.get("product_id"): it for it in items}
    disc = float(order.get("order_discount_percent", 0) or 0)
    applied, pending = False, set()
    for r in rows:
        for c in r.get("changes") or []:
            key = (c.get("product_id") or "", c.get("field"))
            if r["status"] in ("pending_approval", "approved") and r["id"] not in terbit:
                pending.add(key)
                continue
            applied = True
            if c.get("field") == "order_discount_percent":
                disc = float(c.get("to") or 0)
            elif c.get("product_id") in by_pid:
                by_pid[c["product_id"]][c["field"]] = float(c.get("to") or 0)
    return items, disc, applied, pending


async def effective_order(order: Dict[str, Any]) -> Dict[str, Any]:
    """PK-32 (FX-12) — pesanan pada NILAI EFEKTIF: baris asal + perubahan nota amandemen yang SUDAH terbit (kredit
    dan debit), dihitung ulang dengan mesin harga yang sama seperti pratinjau amandemen (`compute_order_pricing`, potret
    pajak pesanan). Dipakai harga per baris dan rasio PPN nota retur. Pesanan tanpa nota terbit → salinan apa adanya
    (tanpa hitung ulang). `grand_total`/`items` pesanan di database tidak pernah diubah."""
    items, disc, applied, _ = await _note_baseline(order)
    if not applied:
        return dict(order)
    priced = await config_service.compute_order_pricing(
        items, entity_id=order.get("entity_id") or "", order_discount_percent=disc,
        tax_override=(order.get("tax_override") or None), snapshot=potret_dokumen(order))
    out = dict(order)
    out.update({k: v for k, v in priced.items() if k not in ("settings", "tax_snapshot")})
    out["order_discount_percent"] = disc
    out["is_effective"] = True
    return out


async def _tolak_bila_terkunci(order: Dict[str, Any]) -> None:
    """G2-A T3 (10-DP-05, keputusan pemilik M4 "tidak bisa") — harga/jumlah tidak diubah selama instruksi bayar berlaku
    atau laporan bayar menunggu (`payment_code_service.alasan_kunci_ubah`). Pratinjau, usul (termasuk usul harga dari
    override), dan putus setujui memakai pemeriksa ini; usulan tetap bisa DITOLAK."""
    from services import payment_code_service as _pcs
    alasan = await _pcs.alasan_kunci_ubah(order)
    if alasan:
        raise AmendmentError(alasan)


async def alasan_rencana_cicilan(order_id: str) -> str:
    """G6-B — pesanan yang cicilannya disusun orang: nilai tagihannya tidak diubah diam-diam. Kalimat + jalan keluarnya
    (sama dengan Tutup sisa), atau "". Cicilannya tidak disesuaikan sendiri: jumlah dan tanggalnya sudah disepakati dengan toko
    dan kode bayarnya mungkin sudah dikirim. Nota kredit boleh: nilainya mengurangi sisa cicilan sebagai baris bayar."""
    from services import payment_plan_service as _plans
    rencana = await _plans.get_manual("sales_order", order_id)
    if not rencana:
        return ""
    return (f"Pesanan ini punya rencana cicilan aktif ({rencana.get('number') or rencana.get('id') or '-'}). Sesuaikan atau "
            "batalkan rencana cicilan dulu (Finance), lalu ubah nilai pesanannya.")


def _tolak_jumlah_diretur(diff: List[Dict[str, Any]], items: List[Dict[str, Any]], diretur: List[Dict[str, Any]]) -> None:
    """G6-B putaran 4 — jumlah baru tidak boleh di bawah yang uang returnya sudah dihitung."""
    from services.koreksi_sesudah_retur import per_barang
    sudah = per_barang(diretur)
    for d in diff:
        kini = sum(float(it.get("base_quantity") or it.get("quantity") or 0) for it in items if it.get("product_id") == d["product_id"])
        if d["field"] == "quantity" and kini + 0.005 < sudah.get(d["product_id"], 0):
            raise AmendmentError(f"Jumlah baru {d['product_name']} lebih kecil dari yang sudah diretur ({qty_num_id(sudah[d['product_id']])}). "
                                 "Isi jumlah yang tidak kurang dari itu.")


def _tolak_harga_akhir_nol(lama: List[Dict[str, Any]], diskon_lama: float,
                           baru: List[Dict[str, Any]], diskon_baru: float) -> None:
    """G1-I — diskon tidak boleh membuat harga akhir Rp0, dinyalakan atau tidak sakelar diskonnya."""
    from services.harga_pesanan import alasan_harga_akhir_nol
    alasan = alasan_harga_akhir_nol(lama, diskon_lama, baru, diskon_baru)
    if alasan:
        raise AmendmentError(alasan)


def _periksa_usulan_tersimpan(order: Dict[str, Any], amd: Dict[str, Any]) -> None:
    """G1-I — usulan yang diajukan sebelum aturan harga akhir berlaku tetap diperiksa saat disetujui."""
    ubah = {(c.get("product_id"), c.get("field")): c.get("to") for c in amd.get("changes") or []}
    # G6-B — baris yang dihapus atau diganti barang lain tidak dinilai; barang penggantinya diperiksa saat diterapkan
    baru = [{**it, **{f: ubah[(it.get("product_id"), f)] for f in ("quantity", "price", "discount_percent")
                      if (it.get("product_id"), f) in ubah}} for it in order.get("items") or []
            if not any((it.get("product_id"), f) in ubah for f in ("remove", "replace"))]
    diskon = float(order.get("order_discount_percent") or 0)
    _tolak_harga_akhir_nol(order.get("items") or [], diskon, baru,
                           float(ubah.get(("", "order_discount_percent"), diskon) or 0))


# ── Pratinjau (tanpa menyimpan apa pun) ─────────────────────────────────────
async def preview(doc_type: str, doc_id: str, changes: List[Dict[str, Any]],
                  reason_code: str = "",
                  order_discount_percent: Optional[float] = None, kecuali: str = "") -> Dict[str, Any]:
    """`kecuali` (G6-B) = usulan yang sedang dinilai ulang saat disetujui: ia sendiri tidak dihitung sebagai usulan lain."""
    if doc_type != "sales_order":
        raise AmendmentError(f"Jenis dokumen '{doc_type}' belum didukung amandemen.")
    order = await _load_order(doc_id)
    await _tolak_bila_terkunci(order)   # G2-A T3 (M4) — sebelum apa pun dihitung
    entity_id = order.get("entity_id") or ""
    policy = await policy_snapshot(entity_id)
    issued, issued_reason = await is_issued(order)

    # LN-022-T03 — dokumen terbit dikoreksi lewat nota: pembanding = nilai SETELAH nota terdahulu,
    # supaya koreksi yang sama tidak dikreditkan/didebitkan dua kali.
    base_items = order.get("items") or []
    base_disc = float(order.get("order_discount_percent", 0) or 0)
    noted, pending_keys = False, set()
    from services import credit_note_service as cns, koreksi_sesudah_retur as ksr
    diretur = await cns.barang_diretur(doc_id) if issued else []
    # G6-B putaran 4 — uang returnya sudah dihitung dari pesanan ini: angkanya tidak dihitung ulang, selisihnya selalu lewat nota
    lewat_nota = issued and (policy["issued_doc_policy"] == "note_only" or bool(diretur))
    if lewat_nota:
        base_items, base_disc, noted, pending_keys = await _note_baseline(order, kecuali)

    from services.uom_service import faktor_pesanan
    new_items, diff = _apply_changes(base_items, changes, await faktor_pesanan(order.get("items") or []))
    disc = base_disc if order_discount_percent is None else float(order_discount_percent)
    if order_discount_percent is not None and abs(disc - base_disc) > 0.0001:
        diff.append({"product_id": "", "product_name": "Pesanan",
                     "field": "order_discount_percent",
                     "label": FIELD_LABEL["order_discount_percent"],
                     "from": base_disc, "to": disc})

    _tolak_harga_akhir_nol(base_items, base_disc, new_items, disc)

    if not diff:
        raise AmendmentError("Tidak ada perubahan yang diusulkan." + (
            " Nilai ini sudah dikoreksi oleh nota sebelumnya." if noted else ""))
    if pending_keys:   # harga, diskon baris & diskon pesanan saling memengaruhi → satu nota pending per dokumen
        raise AmendmentError(
            "Pesanan ini masih punya amandemen nota yang menunggu persetujuan. "
            "Putuskan usulan itu dulu supaya koreksi tidak tercatat dua kali.")

    tersentuh = list(dict.fromkeys(it.get("product_id") for it in base_items)) if any(d["field"] == "order_discount_percent" for d in diff) \
        else list(dict.fromkeys(d["product_id"] for d in diff))
    _tolak_jumlah_diretur(diff, new_items, diretur)
    priced = await config_service.compute_order_pricing(
        new_items, entity_id=entity_id, order_discount_percent=disc,
        tax_override=(order.get("tax_override") or None),   # KN-E04(a)
        snapshot=potret_dokumen(order))                      # TX-T1 — aturan pajak saat pesanan dibuat

    before_doc = {"grand_total": float(order.get("grand_total", 0) or 0),
                  "total_amount": float(order.get("total_amount", 0) or 0),
                  "ppn_amount": float(order.get("ppn_amount", 0) or 0)}
    if noted:
        base_priced = await config_service.compute_order_pricing(
            base_items, entity_id=entity_id, order_discount_percent=base_disc,
            tax_override=(order.get("tax_override") or None), snapshot=potret_dokumen(order))
        before_doc = {k: float(base_priced.get(k, 0) or 0) for k in before_doc}
    after_doc = {k: float(priced.get(k, 0) or 0) for k in before_doc}
    basis: Dict[str, Any] = {}
    isi_lama, isi_baru = await baris_pesanan.urut_keluar(order, base_items), await baris_pesanan.urut_keluar(order, new_items)
    if diretur:   # barang yang uang returnya sudah dihitung tetap memakai harga saat diretur
        basis = await ksr.hitung(order, (isi_lama, base_disc), (isi_baru, disc), diretur, tersentuh)
        before_doc, after_doc = basis.pop("before"), basis.pop("after")
    elif lewat_nota:
        basis = {"bagian": await ksr.bagian_nota(order, (isi_lama, base_disc), (isi_baru, disc))}
    before, after = before_doc["grand_total"], after_doc["grand_total"]
    delta = round(after - before, 2)

    # Kejujuran mesin: perubahan yang TIDAK berdampak harus dikatakan, bukan diterima
    # diam-diam lalu "berhasil" tanpa efek apa pun (itu bentuk lain tombol palsu).
    if abs(delta) < 0.01:
        settings = await config_service.get_effective_settings(entity_id)
        sales_cfg = (settings or {}).get("sales", {}) or {}
        touched = {c["field"] for c in diff}
        if "discount_percent" in touched and not sales_cfg.get("allow_item_discount", True):
            raise AmendmentError(
                "Diskon per baris sedang DINONAKTIFKAN, jadi perubahan ini tidak akan "
                "mengubah nilai dokumen sama sekali. Aktifkan dulu 'Boleh memberi diskon "
                "per baris' di Pusat Pengaturan → Harga, Diskon & Komisi, atau koreksi "
                "harga satuannya langsung.")
        if "order_discount_percent" in touched and not sales_cfg.get("allow_order_discount", True):
            raise AmendmentError(
                "Diskon tingkat pesanan sedang DINONAKTIFKAN, jadi perubahan ini tidak "
                "berdampak. Aktifkan dulu di Pusat Pengaturan → Harga, Diskon & Komisi.")
        raise AmendmentError(
            "Perubahan ini tidak mengubah nilai dokumen sama sekali — tidak ada yang "
            "perlu diamandemen.")

    base_original, prior_abs = await _prior_amendment_load(doc_id, before, kecuali)
    verdict = evaluate_policy(delta, base_original, {**policy, "issued_doc_policy": "note_only"} if lewat_nota else policy, issued,
                              cumulative_abs=prior_abs + abs(delta))
    price_flags = await _price_guard_flags(new_items, base_items, entity_id)
    if price_flags:
        verdict["requires_approval"] = True
        verdict["required_role"] = verdict["required_role"] or policy["approver_role"]
        verdict["explain"] = [e for e in verdict["explain"] if not e.startswith("Dampak di bawah")] + price_flags
    if verdict["method"] != "credit_note":
        cicilan = await alasan_rencana_cicilan(doc_id)
        if cicilan:
            raise AmendmentError(cicilan)
    label = {
        "re_derive": "Dokumen dihitung ulang (belum terbit)",
        "credit_note": "Terbit Nota Kredit (nilai turun) — dokumen asal tidak diubah",
        "debit_note": "Terbit Nota Debit (nilai naik) — dokumen asal tidak diubah",
    }[verdict["method"]]
    if verdict["method"] in _NOTE_METHODS and len(basis.get("bagian") or []) > 1:   # G6-B putaran 5
        label = "Terbit Nota Debit dan Nota Kredit — dokumen asal tidak diubah"
        verdict["explain"] = [*verdict["explain"], _kalimat_dua_nota(basis["bagian"])]

    return {
        "doc_type": doc_type, "doc_id": doc_id,
        "doc_number": order.get("number", ""), "entity_id": entity_id,
        "reason_code": reason_code,
        "issued": issued, "issued_reason": issued_reason,
        "changes": diff,
        "before": before_doc, "after": after_doc,
        "returned_notes": await ksr.kalimat(order, tersentuh, diretur) if issued else [], "nota_basis": basis,
        "impact": {"amount_before": before, "amount_after": after,
                   "delta": delta, "delta_pct": verdict["delta_pct"]},
        "policy": policy,
        "requires_approval": verdict["requires_approval"],
        "required_role": verdict["required_role"],
        "approval_amount": verdict.get("approval_amount", abs(delta)),
        "method": verdict["method"], "method_label": label,
        "explain": verdict["explain"],
        "_priced": priced, "_new_items": new_items, "_order_discount_percent": disc,
    }


def _kalimat_dua_nota(bagian: List[Dict[str, Any]]) -> str:
    arah = lambda x: f"{'naik' if x['gross'] > 0 else 'turun'} {rupiah(abs(x['gross']))}"  # noqa: E731
    kirim, belum = sorted(bagian, key=lambda x: -x["porsi"])
    return f"Barang yang sudah dikirim {arah(kirim)} dan yang belum dikirim {arah(belum)}, jadi notanya dua."


# ── Usul ─────────────────────────────────────────────────────────────────────
async def propose(doc_type: str, doc_id: str, reason_code: str,
                  changes: List[Dict[str, Any]], actor: Dict[str, Any],
                  note: str = "", attachments: Optional[List[Dict[str, Any]]] = None,
                  order_discount_percent: Optional[float] = None, wajib_setuju: bool = False) -> Dict[str, Any]:
    """`wajib_setuju` (G6-B) — dari satu pintu "Permintaan perubahan": nota pun menunggu persetujuan bila pengaturannya
    menyala, bukan hanya di atas ambang. Pintu untuk orang hanya `permintaan_perubahan_service.ajukan`."""
    async with kunci_tuntas(doc_id if doc_type == "sales_order" else "", "ubah pesanan"):
        return await _usulkan(doc_type, doc_id, reason_code, changes, actor, note, attachments, order_discount_percent,
                              wajib_setuju)


async def _usulkan(doc_type, doc_id, reason_code, changes, actor, note, attachments, order_discount_percent,
                   wajib_setuju) -> Dict[str, Any]:
    reason = await _reason_or_fail(reason_code, doc_type)
    pv = await preview(doc_type, doc_id, changes, reason_code, order_discount_percent)
    policy = pv["policy"]
    if wajib_setuju and policy["perubahan_nilai_wajib_setuju"] and not pv["requires_approval"]:
        pv.update({"requires_approval": True, "required_role": policy["approver_role"],
                   "explain": ["Perubahan yang mengubah nilai pesanan menunggu persetujuan."]})
    abs_delta = abs(pv["impact"]["delta"])

    if policy["require_note_above"] > 0 and abs_delta >= policy["require_note_above"] \
            and not (note or "").strip():
        raise AmendmentError(
            f"Koreksi sebesar {rupiah(abs_delta)} wajib disertai penjelasan tertulis "
            f"(ambang {rupiah(policy['require_note_above'])}).")

    amd = await _amd_doc(pv, reason_code, reason["label"], bool(reason.get("affects_master")),
                         actor, note, attachments)
    if not pv["requires_approval"] and amd["method"] == "credit_note":
        # PK-37 (K-03) — langsung diterapkan = nota kredit berjurnal hari ini: PERIKSA periode sebelum usulan disimpan.
        # (HTTP 409 — AmendmentError dipetakan router ke 400.)
        from services.book_date import periksa_periode_dokumen_409
        await periksa_periode_dokumen_409(amd.get("entity_id") or "", None, jenis="nota kredit")
        from services import credit_note_service as cns   # PK-32 (FX-12) — batas total nota kredit (409)
        await cns.assert_cap(await _load_order(doc_id), abs(float(amd["impact"]["delta"] or 0)))
    await db[AMD_COLL].insert_one(dict(amd))
    pegang_penerapan(amd)
    if amd["method"] in _NOTE_METHODS:
        await _yield_to_earlier_note(amd)
    # Tautkan amandemen ↔ dokumen yang diamandemen SEJAK DIUSULKAN (bukan setelah
    # disetujui): usulan yang masih menunggu pun harus terlihat saat menelusuri
    # dokumennya, dan relasi tidak boleh pernah berada dalam keadaan satu arah.
    from services import doc_refs_service as _refs
    await _refs.safe_link(("doc_amendment", amd["id"]), (doc_type, doc_id),
                          "amends", note=reason["label"])

    if not pv["requires_approval"]:
        # Dampak di bawah semua ambang → langsung diterapkan, TETAP dengan dokumen
        # amandemen bernomor + alasan + jejak. "Cepat" bukan berarti "senyap".
        amd = await jalankan(amd, actor, auto=True)
    else:
        await _notify_approvers(amd)
    return safe_doc(await db[AMD_COLL].find_one({"id": amd["id"]}, {"_id": 0}))


async def _amd_doc(pv: Dict[str, Any], reason_code: str, reason_label: str, affects_master: bool,
                   actor: Dict[str, Any], note: str = "",
                   attachments: Optional[List[Dict[str, Any]]] = None) -> Dict[str, Any]:
    entity_id = pv["entity_id"]
    now = now_iso()
    return {
        "id": new_id("amd"),
        "number": await next_doc_number(AMD_COLL, "number", "AMD-", entity_id=entity_id or None),
        "entity_id": entity_id, "doc_type": pv["doc_type"], "doc_id": pv["doc_id"],
        "doc_number": pv["doc_number"], "reason_code": reason_code, "reason_label": reason_label,
        "affects_master": affects_master,
        "note": (note or "").strip(), "attachments": attachments or [],
        "changes": pv["changes"], "before": pv["before"], "after": pv["after"],
        "impact": pv["impact"], "method": pv["method"], "method_label": pv["method_label"],
        "returned_notes": pv["returned_notes"], "nota_basis": pv["nota_basis"],   # G6-B putaran 4
        "issued": pv["issued"], "issued_reason": pv["issued_reason"],
        "policy_snapshot": pv["policy"], "explain": pv["explain"],
        "requires_approval": pv["requires_approval"],
        "required_role": pv["required_role"],
        "approval_amount": pv.get("approval_amount", abs(float(pv["impact"]["delta"] or 0))),
        "status": "pending_approval" if pv["requires_approval"] else "approved",
        "proposed_by": actor.get("name", ""), "proposed_by_id": actor.get("id", ""),
        "proposed_at": now,
        "decided_by": "", "decided_by_id": "", "decided_at": "", "decision_note": "",
        "applied_at": "", "result_refs": [],
        "refs": [],   # FASE G-4 — ditulis DUA ARAH lewat services/doc_refs_service
        "payload": {"items": pv["_new_items"],
                    "order_discount_percent": pv["_order_discount_percent"]},
        "created_at": now, "updated_at": now,
        # langsung berlaku: status dan niat penerapannya lahir bersamaan
        **({} if pv["requires_approval"] else {saga.LOCK: _niat_terap(actor, auto=True)}),
    }


def _niat_terap(actor: Dict[str, Any], *, auto: bool) -> Dict[str, Any]:
    return saga.kunci_baru(AKSI_TERAP, actor.get("name", ""), niat={
        "auto": auto, "pelaku": {k: actor.get(k) for k in ("id", "name", "role")}})


def pegang_penerapan(amd: Dict[str, Any]) -> None:
    """Kunci penerapan lahir bersama statusnya, bukan lewat `claim`: daftarkan di sini, sesudah tulisannya berhasil."""
    if saga.LOCK in amd:
        pegangan.pegang_kunci(AMD_COLL, amd)


PRICE_EDIT_PERMISSION = "order.approve_price_edit"


async def record_event(order: Dict[str, Any], reason_code: str, reason_label: str,
                       changes: List[Dict[str, Any]], actor: Dict[str, Any], note: str = "",
                       before_total: Optional[float] = None,
                       after_total: Optional[float] = None, penanda: str = "") -> Dict[str, Any]:
    """Perubahan yang SUDAH berlaku (override Admin / keputusan pemenuhan) → amandemen
    bernomor ber-status `auto_applied` supaya SO punya satu jejak koreksi. `penanda` = keputusan yang dicatat: diulang sesudah
    server mati menuntaskan amandemen yang sama, bukan menambah yang kedua."""
    entity_id = order.get("entity_id") or ""
    before = float(order.get("grand_total") or 0) if before_total is None else float(before_total or 0)
    after = before if after_total is None else float(after_total or 0)
    delta = round(after - before, 2)
    now = now_iso()
    ref = {"rel": "applied_to", "doc_type": "sales_order", "doc_id": order["id"],
           "doc_number": order.get("number", ""), "note": reason_label}
    amd: Dict[str, Any] = {
        "id": new_id("amd"), "number": "",
        "entity_id": entity_id, "doc_type": "sales_order", "doc_id": order["id"],
        "doc_number": order.get("number", ""), "reason_code": reason_code, "reason_label": reason_label,
        "affects_master": False, "note": (note or "").strip()[:400], "attachments": [],
        "changes": changes, "before": {"grand_total": before}, "after": {"grand_total": after},
        "impact": {"amount_before": before, "amount_after": after, "delta": delta,
                   "delta_pct": round(delta / before * 100, 4) if before else 0.0},
        "method": "re_derive", "method_label": "Dokumen dihitung ulang (belum terbit)",
        "issued": False, "issued_reason": "", "policy_snapshot": {}, "explain": [],
        "requires_approval": False, "required_role": "", "status": "auto_applied", "event": True,
        "proposed_by": actor.get("name", ""), "proposed_by_id": actor.get("id", ""), "proposed_at": now,
        "decided_by": actor.get("name", ""), "decided_by_id": actor.get("id", ""), "decided_at": now,
        "decision_note": "", "applied_at": now, "result_refs": [ref], "refs": [ref], "payload": {},
        "created_at": now, "updated_at": now, **({"penanda": penanda} if penanda else {}),
    }
    ada = await db[AMD_COLL].find_one({"doc_id": order["id"], "penanda": penanda}, {"_id": 0}) if penanda else None
    if ada:
        amd = ada
    else:
        amd["number"] = await next_doc_number(AMD_COLL, "number", "AMD-", entity_id=entity_id or None)
        await db[AMD_COLL].insert_one(dict(amd))
    await db.sales_orders.update_one({"id": order["id"], "timeline.label": {"$ne": f"Amandemen {amd['number']} — {reason_label}"}}, {
        "$set": {"last_amendment_id": amd["id"], "last_amendment_number": amd["number"]},
        "$inc": {"amendment_count": 1},
        "$push": {"timeline": timeline_entry(
            "amended", f"Amandemen {amd['number']} — {reason_label}", actor.get("name", ""),
            (note or "").strip()[:200])}})
    from services import doc_refs_service as _refs
    await _refs.safe_link(("doc_amendment", amd["id"]), ("sales_order", order["id"]), "amends",
                          note=reason_label)
    return safe_doc(amd)


# ── Putusan ──────────────────────────────────────────────────────────────────
async def _wewenang(amd: Dict[str, Any], actor: Dict[str, Any], action: str) -> None:
    """Siapa yang boleh memutus permintaan ini, menurut Aturan Persetujuan (jenis `amendment`) pada nilainya.

    KP-T4 — dokumen lama tanpa `approval_amount`: nilai |dampak|, dinaikkan ke batas rentang kedua bila dulu dituntut naik
    (`required_role` admin di atas batas). G6-B — koreksi harga saja (`approval_permission`) diputus pemegang akses harga
    sampai batas jenjang berikutnya; sejak batas itu jenjangnya sama dengan koreksi jumlah, apa pun sebabnya."""
    eid = amd.get("entity_id", "")
    amt = amd.get("approval_amount")
    if amt is None:
        amt = abs(float(((amd.get("impact") or {}).get("delta")) or 0))
        above = float((amd.get("policy_snapshot") or await policy_snapshot(eid)).get("admin_approval_above") or 0)
        if amd.get("required_role") == "admin" and above > 0:
            amt = max(amt, above)
    if amd.get("approval_permission"):
        batas = float((await policy_snapshot(eid))["admin_approval_above"] or 0)
        if action == "reject" or not 0 < batas <= float(amt):
            return
    from services import approval_policy_service as _aps
    res = await _aps.can_decide("amendment", eid or None, float(amt), actor,
                                action="reject" if action == "reject" else "approve", check_permission=False)
    if not res["allowed"]:
        raise AmendmentError(res["message"])


async def _wewenang_sesudah_dinilai_ulang(amd: Dict[str, Any], lama: Dict[str, Any], actor: Dict[str, Any]) -> None:
    """G6-B — keadaan pesanan membuat permintaan ini diputus dengan akses atau jenjang lain: pemutusnya diperiksa lagi. Tidak
    berwenang → permintaannya tetap menunggu dengan angka terbarunya, dan penyetuju yang tepat dikabari."""
    from dependencies import has_permission
    beda = any((amd.get(k) or "") != (lama.get(k) or "") for k in ("approval_permission", "extra_permission"))
    izin = [p for p in ((amd.get("approval_permission") or "finance_amendment.approve"), amd.get("extra_permission")) if p]
    boleh = not beda or all([await has_permission(actor, *p.split(".", 1)) for p in izin])
    try:
        if not boleh:
            raise AmendmentError("Anda belum punya akses untuk memutus permintaan ini.")
        await _wewenang(amd, actor, "approve")
    except AmendmentError as exc:
        await _notify_approvers(amd)
        raise AmendmentError(f"Keadaan pesanan {amd.get('doc_number', '')} sudah berubah sejak permintaan ini diajukan, jadi "
                             f"penyetujunya ikut berubah. {exc}") from exc


async def nilai_ulang_harga(amd: Dict[str, Any], order: Dict[str, Any]) -> Dict[str, Any]:
    """G6-B — koreksi harga/diskon pada pesanan yang barangnya sudah disiapkan, dinilai pada keadaan SEKARANG: dihitung ulang
    selama belum terbit, nota sesudah dikirim, difakturkan, atau dibayar. → field dokumen yang diperbarui."""
    policy = await policy_snapshot(order.get("entity_id") or "")
    from services import credit_note_service as cns
    if (await is_issued(order))[0] and (policy["issued_doc_policy"] == "note_only" or await cns.barang_diretur(order["id"])):
        await _assert_note_still_valid(amd)
    else:
        _assert_isi_masih_sama(amd, order)
    diskon = next((float(c.get("to") or 0) for c in amd["changes"] if c.get("field") == "order_discount_percent"), None)
    pv = await preview("sales_order", order["id"], [c for c in amd["changes"] if c.get("field") in EDITABLE_FIELDS],
                       amd.get("reason_code", ""), diskon, kecuali=amd["id"])
    from services import approval_policy_service as _aps
    return {"jenis": "", **{k: pv[k] for k in ("changes", "before", "after", "impact", "method", "method_label", "issued",
                                               "issued_reason", "explain", "approval_amount", "returned_notes", "nota_basis")},
            "required_role": pv["required_role"] or policy["approver_role"], "policy_snapshot": pv["policy"],
            "approval_permission": "", "extra_permission": "", "invoice_impact": None,
            "approvers": await _aps.who_can_decide("amendment", order.get("entity_id") or None, pv["approval_amount"]),
            "payload": {"items": pv["_new_items"], "order_discount_percent": pv["_order_discount_percent"]}}


def _tolak_bila_angka_berubah(amd: Dict[str, Any], dilihat: Optional[float]) -> None:
    """G6-B putaran 4 — dampaknya tidak lagi sama dengan yang dilihat penyetuju (mis. sebagian barangnya diretur selagi menunggu):
    409 dengan angka baru, yang sudah tersimpan di permintaannya. Menyetujui lagi sesudah melihatnya berlaku."""
    baru = float((amd.get("impact") or {}).get("delta") or 0)
    if dilihat is None or abs(baru - float(dilihat)) < 0.01:
        return
    from services.permintaan_perubahan_service import tolak
    sebut = lambda x: f"{'turun' if x < 0 else 'naik'} {rupiah(abs(x))}"  # noqa: E731
    raise tolak(" ".join([f"Angka permintaan {amd.get('number')} sudah berubah sejak Anda lihat: semula nilai pesanan {sebut(float(dilihat))}, "
                          f"sekarang {sebut(baru)}.", *(amd.get("returned_notes") or []), "Periksa angka barunya, lalu setujui lagi."]),
                "angka_berubah", 409)


async def decide(amd_id: str, action: str, actor: Dict[str, Any],
                 note: str = "", dilihat: Optional[float] = None) -> Dict[str, Any]:
    """`dilihat` = dampak yang tampil di layar penyetuju (`impact.delta`); berbeda dari yang sekarang → 409.
    Putus satu permintaan. G6-B — seluruh putusan berjalan di dalam kunci bersama pesanannya: pengiriman, faktur, dan uang
    masuk menunggu, dan caranya diterapkan dinilai dari keadaan pesanan saat itu (`permintaan_perubahan_service.nilai_ulang`)."""
    dok = await db[AMD_COLL].find_one({"id": amd_id}, {"_id": 0, "doc_type": 1, "doc_id": 1}) or {}
    async with kunci_tuntas(dok.get("doc_id", "") if dok.get("doc_type") == "sales_order" else "", "putusan perubahan", kecuali=amd_id):
        return await _putuskan(amd_id, action, actor, note, dilihat)


async def _putuskan(amd_id: str, action: str, actor: Dict[str, Any], note: str, dilihat: Optional[float] = None) -> Dict[str, Any]:
    amd = safe_doc(await db[AMD_COLL].find_one({"id": amd_id}, {"_id": 0}))
    if not amd:
        raise AmendmentError("Amandemen tidak ditemukan.")
    if amd.get("closed_by_system"):
        raise PermintaanDitutup(f"Permintaan {amd['number']} sudah ditutup. "
                                + str(amd.get("decision_note") or "").replace("Ditutup sendiri: ", "", 1))
    if amd["status"] == "approved" and action == "approve" and saga.LOCK in amd:   # sudah disetujui, penerapannya belum tuntas
        await _wewenang(amd, actor, action)
        return await lanjutkan_penerapan(amd, actor)   # kunci pesanannya di tangan: penerapan sebelumnya pasti sudah mati
    if amd["status"] != "pending_approval":
        raise AmendmentError(
            f"Amandemen {amd['number']} sudah berstatus '{amd['status']}' — "
            "tidak bisa diputus dua kali.")

    await _wewenang(amd, actor, action)
    # KF-T6 — pengusul ≠ pemutus dari `kontrol.amandemen.*` (403; berlaku juga untuk menolak, seperti sebelumnya).
    from services import dual_control as _dc
    kontrol = await _dc.tolak_bila_pelaku_sama("amandemen", amd, actor, amd.get("entity_id", ""),
                                     nominal=abs(float(((amd.get("impact") or {}).get("delta")) or 0)),
                                     pengaju=[amd.get("proposed_by_id")],
                                     tindakan="reject" if action == "reject" else "approve")   # G1-A (09-CC-04)

    now = now_iso()
    if action == "reject":
        res = await pintu_status.tulis(AMD_COLL, {"id": amd_id, "status": "pending_approval"}, {"$set": {
            "status": "rejected", "decided_by": actor.get("name", ""),
            "decided_by_id": actor.get("id", ""), "decided_at": now,
            "decision_note": note, "updated_at": now, "kontrol_dua_orang": kontrol}}, aktor=actor)
        if not res.modified_count:
            raise AmendmentError(f"Amandemen {amd['number']} sudah diputus pihak lain.")
        await _close_approval_notice(amd_id, "ditolak", actor)
        ditolak = safe_doc(await db[AMD_COLL].find_one({"id": amd_id}, {"_id": 0}))
        if ditolak.get("jenis") == JENIS_PERUBAHAN:
            from services import permintaan_perubahan_service as pps
            await pps.kabari_ditolak(ditolak, actor)
        return ditolak

    if action != "approve":
        raise AmendmentError("Aksi harus 'approve' atau 'reject'.")
    if amd.get("doc_type") == "sales_order":   # G2-A T3 (M4) — instruksi bayar bisa lahir sesudah usulan diajukan
        pesanan = await _load_order(amd["doc_id"])
        await _tolak_bila_terkunci(pesanan)
        _periksa_usulan_tersimpan(pesanan, amd)
        await _periksa_periode(amd)   # sebelum dinilai ulang: periode tertutup = tidak ada yang ditulis
        from services import permintaan_perubahan_service as pps
        lama, amd = amd, await pps.nilai_ulang(amd, actor)
        await _wewenang_sesudah_dinilai_ulang(amd, lama, actor)
        _tolak_bila_angka_berubah(amd, float((lama.get("impact") or {}).get("delta") or 0) if dilihat is None else dilihat)
    await _periksa_periode(amd)   # caranya bisa baru menjadi nota kredit
    if amd.get("method") in _NOTE_METHODS:
        await _assert_note_still_valid(amd)
    elif amd.get("jenis") != JENIS_PERUBAHAN and amd.get("doc_type") == "sales_order":
        _assert_isi_masih_sama(amd, await _load_order(amd["doc_id"]))
    if amd.get("method") == "credit_note":   # PK-32 (FX-12) — batas total nota kredit, sebelum putusan ditulis (409)
        from services import credit_note_service as cns
        await cns.assert_cap(await _load_order(amd["doc_id"]), abs(float(amd["impact"]["delta"] or 0)))

    kunci = _niat_terap(actor, auto=False)
    res = await pintu_status.tulis(AMD_COLL, {"id": amd_id, "status": "pending_approval"}, {"$set": {
        "status": "approved", "decided_by": actor.get("name", ""),
        "decided_by_id": actor.get("id", ""), "decided_at": now,
        "decision_note": note, "updated_at": now, "kontrol_dua_orang": kontrol,
        saga.LOCK: kunci}}, aktor=actor)
    if not res.modified_count:   # KN-E04(c) — klik ganda / dua penyetuju
        raise AmendmentError(f"Amandemen {amd['number']} sudah diputus pihak lain.")
    pegang_penerapan({"id": amd_id, saga.LOCK: kunci})
    return await jalankan(safe_doc(await db[AMD_COLL].find_one({"id": amd_id}, {"_id": 0})), actor, auto=False)


async def _periksa_periode(amd: Dict[str, Any]) -> None:
    """PK-37 (K-03) — nota kredit berjurnal hari ini: PERIKSA periode sebelum keputusan ditulis (HTTP 409)."""
    if amd.get("method") == "credit_note":
        from services.book_date import periksa_periode_dokumen_409
        await periksa_periode_dokumen_409(amd.get("entity_id") or "", None, jenis="nota kredit")


async def jalankan(amd: Dict[str, Any], actor: Dict[str, Any], *, auto: bool) -> Dict[str, Any]:
    """Terapkan permintaan yang sudah diputus; kunci `AKSI_TERAP`-nya sudah terpasang. Langkahnya aman diulang dari awal,
    jadi proses yang mati di tengah diteruskan `lanjutkan_penerapan` lewat fungsi yang sama."""
    try:
        amd = await _apply(amd, actor, auto=auto)
    except Exception as exc:
        await _tidak_jadi(amd, actor, auto, exc)
        raise
    if not auto:
        await _close_approval_notice(amd["id"], "disetujui", actor)
    return safe_doc(await db[AMD_COLL].find_one({"id": amd["id"]}, {"_id": 0}))


async def _tidak_jadi(amd: Dict[str, Any], actor: Dict[str, Any], auto: bool, exc: Exception) -> None:
    """Belum ada yang berlaku → permintaannya kembali seperti sebelum diputus (kalah balapan batas nota, pesanan sedang
    diproses, barang keburu disiapkan). Notanya sudah terbit atau pesanannya sudah tersimpan → kuncinya ditinggal dengan
    tanda gagal, dan sisanya diteruskan lewat Kunci Saga."""
    detail = getattr(exc, "detail", None) or exc
    pesan = str(detail.get("message") if isinstance(detail, dict) else detail)
    if await nota_permintaan(amd["id"]) or await sudah_berlaku(amd):
        await saga.mark_failed(AMD_COLL, amd["id"], pesan)
        return
    if auto and amd.get("jenis") == JENIS_PERUBAHAN:   # tidak meninggalkan permintaan yatim
        from services import permintaan_perubahan_service as pps
        await pps._hapus(amd["id"])
        return
    sebab = "pesanan sedang diproses orang lain. Ajukan lagi." if saga.sedang_dikunci(exc) else pesan
    await _kembalikan(amd, {"status": "rejected", "decision_note": f"Tidak diterapkan: {sebab}"} if auto else {
        "status": "pending_approval", **BELUM_DIPUTUS}, actor)


BELUM_DIPUTUS = {"decided_by": "", "decided_by_id": "", "decided_at": "", "decision_note": ""}


async def _kembalikan(amd: Dict[str, Any], isi: Dict[str, Any], actor: Dict[str, Any]) -> None:
    await pintu_status.tulis(AMD_COLL, {"id": amd["id"], "status": "approved"}, {
        "$set": {**isi, "updated_at": now_iso()}, "$unset": {saga.LOCK: ""}}, aktor=actor)


async def lanjutkan_penerapan(doc: Dict[str, Any], _aktor: Dict[str, Any]) -> Dict[str, Any]:
    """G7-T — teruskan permintaan yang prosesnya mati sesudah diputus. Belum ada yang berlaku → yang separuh jalan
    dikembalikan, lalu diputus lagi oleh orang yang sama: keadaan pesanan bisa sudah berubah selama terhenti. Sudah berlaku
    (pesanan tersimpan, atau nota susulannya terbit) → tinggal turunannya."""
    pesanan = doc["doc_id"] if doc.get("doc_type") == "sales_order" else ""
    async with kunci_pesanan(pesanan, "putusan perubahan"):
        amd = safe_doc(await ambil_yang_mati(AMD_COLL, doc, AKSI_TERAP, pesanan))
        n = amd[saga.LOCK]["niat"]
        pelaku = await db.users.find_one({"id": n["pelaku"].get("id") or "__none__"}, {"_id": 0, "password_hash": 0}) or {}
        pelaku.update({k: v for k, v in n["pelaku"].items() if v})
        perubahan = amd.get("jenis") == JENIS_PERUBAHAN
        if not await sudah_berlaku(amd) and (perubahan or not await nota_permintaan(amd["id"])):
            from services import permintaan_perubahan_service as pps, so_override_service as mesin
            await (pps.urungkan(amd, pelaku) if perubahan else mesin.urungkan(amd["doc_id"], amd["id"]))
            if not n["auto"]:
                await _kembalikan(amd, {"status": "pending_approval", **BELUM_DIPUTUS}, pelaku)
                return await _putuskan(amd["id"], "approve", pelaku, amd.get("decision_note") or "")
        return await jalankan(amd, pelaku, auto=n["auto"])


async def lanjutkan_lewat_pesanan(doc: Dict[str, Any], aktor: Dict[str, Any]) -> Dict[str, Any]:
    """Kunci pesanan peninggalan penerapan yang mati → yang diteruskan permintaannya. Permintaannya sendiri sudah tidak
    diproses (kuncinya dilepas orang) → pesanannya dikembalikan seperti sebelum permintaan itu."""
    amd = await db[AMD_COLL].find_one({"id": doc[saga.LOCK]["niat"].get("amendment_id")}, {"_id": 0}) or {}
    if saga.LOCK in amd:
        return await lanjutkan_penerapan(amd, aktor)
    from services import so_override_service as mesin
    async with kunci_pesanan(doc["id"], "putusan perubahan"):
        await mesin.urungkan(doc["id"], doc[saga.LOCK]["niat"].get("amendment_id"))
    return amd


async def nota_permintaan(amd_id: str, jenis: str = "") -> Optional[Dict[str, Any]]:
    """Nota hidup yang sudah terbit dari permintaan ini (penerapannya tidak menerbitkannya sekali lagi); bukan nota susulannya
    (`koreksi_sesudah_retur`). `jenis` = nota debit atau kredit saja: satu permintaan bisa menerbitkan keduanya."""
    return await db.credit_notes.find_one({"amendment_id": amd_id, "status": {"$ne": "void"}, "susulan_untuk": {"$exists": False},
                                           **({"kind": jenis} if jenis else {})}, {"_id": 0})


async def sudah_berlaku(amd: Dict[str, Any]) -> bool:
    """Perubahannya sudah tersimpan di pesanan? (ditulis bersama perubahannya, satu tulisan)"""
    return bool(await db.sales_orders.find_one({"id": amd["doc_id"], "applied_change_ids": amd["id"]}, {"_id": 1}))


async def keadaan_awal(amd: Dict[str, Any], order: Dict[str, Any], **lain: Any) -> Dict[str, Any]:
    """Catat sekali keadaan pesanan sebelum diterapkan: sesudah tersimpan, turunannya (kredit, tahan bayar) masih
    memerlukannya, juga bila diteruskan proses lain."""
    from services.customer_service import _order_grand_total
    langkah = (amd.get(saga.LOCK) or {}).get("langkah") or {}
    if "nilai_awal" in langkah:
        return langkah
    langkah = {"nilai_awal": _order_grand_total(order), "termin_awal": order.get("payment_term_code") or "", **lain}
    if saga.LOCK in amd:
        await saga.catat(AMD_COLL, amd, **langkah)
    return langkah


async def _yield_to_earlier_note(amd: Dict[str, Any]) -> None:
    """Usulan nota bersamaan pada dokumen yang sama: hanya yang paling awal (created_at, id) bertahan."""
    rivals = await db[AMD_COLL].find(
        {"doc_id": amd["doc_id"], "method": {"$in": list(_NOTE_METHODS)}, "id": {"$ne": amd["id"]},
         "status": {"$in": ["pending_approval", "approved"]}},
        {"_id": 0, "id": 1, "created_at": 1}).to_list(100)
    if any((r.get("created_at", ""), r["id"]) < (amd["created_at"], amd["id"]) for r in rivals):
        from services import doc_refs_service as _refs
        await _refs.safe_unlink_all("doc_amendment", amd["id"])
        await db[AMD_COLL].delete_one({"id": amd["id"]})
        raise AmendmentError(
            "Ada amandemen nota lain untuk pesanan ini yang sedang diproses bersamaan. "
            "Muat ulang lalu ajukan lagi dari nilai terbaru.")


async def _assert_note_still_valid(amd: Dict[str, Any]) -> None:
    """LN-022-T03 — nilai 'dari' usulan nota harus masih sama dengan nilai efektif saat ini."""
    order = await _load_order(amd["doc_id"])
    items, disc, _, _ = await _note_baseline(order, exclude_id=amd["id"])
    by_pid = {it.get("product_id"): it for it in items}
    for c in amd.get("changes") or []:
        cur = disc if c.get("field") == "order_discount_percent" else \
            float((by_pid.get(c.get("product_id")) or {}).get(c.get("field"), 0) or 0)
        if abs(cur - float(c.get("from") or 0)) > 0.0001:
            raise AmendmentError(
                f"Nilai {c.get('label') or c.get('field')} '{c.get('product_name')}' sudah berubah oleh nota "
                "lain sejak usulan ini dibuat. Tolak usulan ini lalu ajukan ulang dari nilai terbaru.")


def _assert_isi_masih_sama(amd: Dict[str, Any], order: Dict[str, Any]) -> None:
    """G6-B — koreksi yang disetujui belakangan: angka yang mau diganti harus masih angka saat diajukan. Perubahan orang lain
    pada angka yang SAMA tidak ditimpa; angka lain yang berubah di antaranya (mis. barang kurang saat diambil) tidak
    menghalangi (KN-E04(b), yang ditulis hanya selisihnya)."""
    by_pid = {it.get("product_id"): it for it in order.get("items") or []}
    for c in amd.get("changes") or []:
        f = c.get("field")
        if f != "order_discount_percent" and f not in EDITABLE_FIELDS:
            continue
        kini = float((order if f == "order_discount_percent" else by_pid.get(c.get("product_id")) or {}).get(f) or 0)
        if abs(kini - float(c.get("from") or 0)) > 0.0001:
            raise AmendmentError(f"{c.get('label') or 'Angka'} {c.get('product_name') or ''}".strip() + " sudah berubah sejak "
                                 "permintaan ini diajukan. Tolak permintaan ini, lalu ajukan lagi dari isi yang terbaru.")


# ── Penerapan ────────────────────────────────────────────────────────────────
async def _apply(amd: Dict[str, Any], actor: Dict[str, Any], auto: bool) -> Dict[str, Any]:
    if amd.get("jenis") == JENIS_PERUBAHAN:   # G6-B — kait kredit, jadwal, dan tahan bayar dijalankan mesin ubah pesanan
        from services import permintaan_perubahan_service as pps
        try:
            return await _tandai_berlaku(amd, await pps.terapkan(amd, actor), auto)
        except Exception as exc:  # noqa: BLE001
            if not await sudah_berlaku(amd):
                raise
            import logging
            logging.getLogger(__name__).error("[G6-B] langkah lanjutan %s gagal sesudah pesanan tersimpan: %s",
                                              amd.get("number"), exc)
            hasil = await _tandai_berlaku(amd, [pps.ref_pesanan(amd)], auto, tuntas=False)
            await saga.mark_failed(AMD_COLL, amd["id"], str(getattr(exc, "detail", None) or exc))
            return hasil
    awal = await keadaan_awal(amd, await _load_order(amd["doc_id"]))   # CR-T3 — nilai tagihan sebelum diterapkan
    if amd["method"] == "re_derive":
        refs = await _apply_re_derive(amd, actor)
    else:
        refs = await _apply_note(amd, actor)
    try:   # G6-B — status bayar (lunas/sebagian) selalu dihitung lagi terhadap nilai barunya
        from services import ar_allocation_service as _aas
        await _aas._segarkan(amd["doc_id"])
    except Exception as exc:  # noqa: BLE001 — koreksinya sudah berlaku; turunannya dibetulkan panggilan berikutnya
        import logging
        logging.getLogger(__name__).warning("[G6-B] status bayar sesudah %s gagal disegarkan: %s", amd.get("number"), exc)
    try:   # CR-T3 — sesudah tersimpan: nilai tagihan naik (hitung ulang / nota debit) → gerbang kredit `pesanan_diubah`
        from services import credit_gate as _cg
        await _cg.after_order_changed(amd["doc_id"], awal["nilai_awal"], awal["termin_awal"], actor)
    except Exception as exc:  # noqa: BLE001 — amandemen tetap berlaku; penilaian kredit dicatat
        import logging
        logging.getLogger(__name__).warning("[CR-T3] gerbang kredit sesudah amandemen %s gagal: %s", amd.get("number"), exc)
    # G2-A T2 (10-CC-02, DP-05) — sesudah tersimpan: jadwal tagihan + kode bayar ikut nilai baru (`on_order_changed` →
    # `sync_order` → pembetul kode), lalu tahan bayar disegarkan (wajib baru / terpenuhi → buka). Tidak melempar.
    from services import billing_schedule_service as _bss
    await _bss.kait_aman("amandemen", _bss.on_order_changed, amd["doc_id"], actor)
    from services import pay_hold_service as _phs
    await _phs.segarkan_sesudah_ubah(amd["doc_id"], actor, why=f"amandemen {amd.get('number', '')}".strip())

    return await _tandai_berlaku(amd, refs, auto)


PESAN_BELUM_LENGKAP = ("Pesanan sudah berubah, tetapi langkah lanjutannya belum lengkap. Minta Admin menekan Lanjutkan di "
                       "Pengaturan › Kunci Saga.")


async def _tandai_berlaku(amd: Dict[str, Any], refs: List[Dict[str, Any]], auto: bool, *, tuntas: bool = True) -> Dict[str, Any]:
    """`tuntas=False`: pesanannya sudah berubah tetapi turunannya gagal; kuncinya tinggal supaya bisa diteruskan."""
    now = now_iso()
    # `refs` TIDAK ditulis di sini: tautan dua arah (amends, issued) sudah didorong `doc_refs_service` selama penerapan.
    # Dulu `"refs": salinan.refs + refs` dengan `$set` menimpa tautan balik itu (amandemen auto lahir dengan refs kosong
    # → kehilangan `amends`; nota → amandemen satu arah) dan menambah baris tak baku (`issued`→`debit_note`,
    # `applied_to`) — INV-REF-02 / INV-AMD-01. Hasil penerapan tetap di `result_refs`.
    r = await pintu_status.tulis(AMD_COLL, {"id": amd["id"], "status": {"$nin": ["rejected", "cancelled", "withdrawn"]}}, {"$set": {
        "status": "auto_applied" if auto else "applied",
        "applied_at": amd.get("applied_at") or now, "result_refs": refs, "updated_at": now,
        **({} if tuntas and not amd.get("warning") else {"warning": "" if tuntas else PESAN_BELUM_LENGKAP}),
    }, **({"$unset": {saga.LOCK: ""}} if tuntas else {})})
    if not r.matched_count:
        await saga.tolak_kalah(AMD_COLL, amd["id"])
    return safe_doc(await db[AMD_COLL].find_one({"id": amd["id"]}, {"_id": 0}))


def _sync_backorders(backorders: List[Dict[str, Any]], items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Sisa backorder per baris = backorder_qty baris; kelebihan baris lama ditutup. Tanpa `line_id` (satu baris, atau data lama) =
    baris pertama barang itu yang masih kurang."""
    from services.rencana_kirim import kunci_baris
    left = {lid: float(it.get("backorder_qty") or 0) for lid, it in kunci_baris(items) if "backorder_qty" in it}
    barang = {lid: it.get("product_id") for lid, it in kunci_baris(items)}
    out: List[Dict[str, Any]] = []
    for bo in backorders:
        pid = bo.get("product_id")
        lid = bo.get("line_id") or next((x for x in left if barang[x] == pid and left[x] > 0), pid)
        if lid not in left or bo.get("status") == "fulfilled":
            out.append(bo)
            continue
        qty = round(max(left[lid], 0.0), 2)
        left[lid] = 0.0
        out.append({**bo, "backorder_qty": qty, "updated_at": now_iso(),
                    **({"status": "fulfilled"} if qty < 0.01 else {})})
    return out


async def _apply_re_derive(amd: Dict[str, Any], actor: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Dokumen belum terbit → hitung ulang memakai mesin harga yang sama. G1-D — di bawah kunci pesanan: dulu baris dibaca
    lalu ditulis tanpa kunci, sehingga perubahan yang sedang berjalan dan koreksi ini saling menimpa."""
    milik = {"amendment_id": amd["id"]}
    order = safe_doc(await saga.ambil_alih("sales_orders", amd["doc_id"], "so_amendment", paksa=True, **milik)
                     or await saga.claim_tunggu("sales_orders", amd["doc_id"], "so_amendment", actor=actor.get("name", ""),
                                                niat=milik))
    try:
        return await _hitung_ulang(amd, order, actor)
    finally:
        await saga.release("sales_orders", order["id"], order[saga.LOCK]["token"])


async def _hitung_ulang(amd: Dict[str, Any], order: Dict[str, Any], actor: Dict[str, Any]) -> List[Dict[str, Any]]:
    payload = amd.get("payload") or {}
    # KN-E04(b) — terapkan DIFF ke baris TERKINI (bukan salinan saat diajukan), supaya
    # short-pick / koreksi lain yang terjadi di antaranya tidak tertimpa.
    line_changes = [{"product_id": c["product_id"], "field": c["field"], "to": c["to"]}
                    for c in amd.get("changes") or [] if c.get("field") in EDITABLE_FIELDS]
    from services.uom_service import faktor_pesanan
    cur_items, _ = _apply_changes(order.get("items") or [], line_changes, await faktor_pesanan(order.get("items") or []))
    priced = await config_service.compute_order_pricing(
        cur_items,
        entity_id=order.get("entity_id") or "",
        order_discount_percent=float(payload.get("order_discount_percent", 0) or 0),
        tax_override=(order.get("tax_override") or None), snapshot=potret_dokumen(order))   # TX-T1

    patch: Dict[str, Any] = {k: v for k, v in priced.items() if k != "settings"}
    patch["order_discount_percent"] = float(payload.get("order_discount_percent", 0) or 0)
    patch["updated_at"] = now_iso()
    patch["last_amendment_id"] = amd["id"]
    patch["last_amendment_number"] = amd["number"]
    if order.get("backorders"):
        # KN-E04 sisa — dokumen backorder di pesanan ikut qty baris baru.
        patch["backorders"] = _sync_backorders(order["backorders"], cur_items)
        patch["has_backorder"] = any(float(b.get("backorder_qty") or 0) > 0.0001 for b in patch["backorders"])

    from services import alokasi_pesanan as ap   # G1-D — kekurangan berubah: roll tahanan lot ikut dirapikan
    if amd["id"] in (order.get("applied_change_ids") or []):   # diteruskan sesudah terhenti: angkanya sudah tersimpan
        await ap.rapikan(order)
    else:
        await ap.simpan_pesanan({"id": order["id"]}, {
            "$set": patch,
            "$inc": {"amendment_count": 1}, "$addToSet": {"applied_change_ids": amd["id"]},
            "$push": {
                "timeline": timeline_entry(
                    "amended", f"Amandemen {amd['number']} diterapkan — {amd['reason_label']}",
                    actor.get("name", ""),
                    f"{rupiah(amd['impact']['amount_before'])} → Rp "
                    f"{amd['impact']['amount_after']:,.0f}".replace(",", ".")),
                # Jejak dua arah ditulis lewat LAYANAN PUSAT (services/doc_refs_service)
                # agar dedupe, kosakata relasi, dan sakelar admin berlaku sama untuk semua
                # dokumen — lihat pemanggilan `safe_link` di bawah.
            },
        })
    from services import doc_refs_service as _refs
    await _refs.safe_link(("doc_amendment", amd["id"]), ("sales_order", order["id"]),
                          "amends", note=amd["reason_label"])
    return [{"rel": "applied_to", "doc_type": "sales_order", "doc_id": order["id"],
             "doc_number": order.get("number", ""), "note": "dihitung ulang"}]


def _bagian_nota(amd: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Nota yang diterbitkan permintaan ini (`koreksi_sesudah_retur.bagian_nota`). Permintaan lama tanpa rinciannya: satu nota
    sebesar dampaknya."""
    basis = amd.get("nota_basis") or {}
    if basis.get("bagian"):
        return basis["bagian"]
    delta = float(amd["impact"]["delta"])
    ppn = round(float(amd["after"].get("ppn_amount") or 0) - float(amd["before"].get("ppn_amount") or 0), 2)
    return [{"gross": round(delta, 2), "ppn": ppn, **({"porsi": basis["porsi_terkirim"]} if "porsi_terkirim" in basis else {})}]


async def _apply_note(amd: Dict[str, Any], actor: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Dokumen sudah terbit → TERBITKAN NOTA. Dokumen asal TIDAK disentuh angkanya.

    PK-32 — nota lahir lewat mesin nota (`credit_note_service.issue` lalu `settle`): batas total nota kredit, bagian
    pendapatan yang benar-benar diakui (sisanya tertangguh ke surat jalan berikutnya), kelebihan bayar tetap uang muka,
    nota debit langsung menjadi tagihan tambahan (K-14), jurnal lewat pintu tahan-gagal. Penomoran tidak berubah.
    G6-B putaran 5 — dua nota bila barang yang sudah terkirim dan yang belum berlawanan arah; yang satu tuntas dulu baru yang
    lain terbit, dan yang sudah terbit sebelum prosesnya mati tidak terbit lagi."""
    from services import credit_note_service as cns
    from services import koreksi_sesudah_retur as ksr
    order = await _load_order(amd["doc_id"])
    bagian, nota = _bagian_nota(amd), []
    pertama = next((b for b in bagian if b.get("porsi") == 1.0), bagian[0])   # barang diretur = barang yang sudah terkirim
    for b in bagian:
        jenis = "credit_note" if b["gross"] < 0 else "debit_note"
        dok = await nota_permintaan(amd["id"], jenis) or await _terbit_nota(
            amd, order, b, jenis, actor, (amd.get("nota_basis") or {}).get("retur_dikecualikan") or [] if b is pertama else [])
        await ksr.tandai_nota_retur(dok)
        nota.append(await cns.settle(dok["id"], actor))
    now = now_iso()

    # Dokumen asal HANYA menerima jejak — nominalnya sengaja tidak diubah sama sekali (tagihan tambahan nota debit
    # berdiri di `extra_billing_lines`, bukan di `grand_total`/`items`).
    sebutan = lambda n: f"{'Nota Kredit' if n['kind'] == 'credit_note' else 'Nota Debit'} {n['number']}"  # noqa: E731
    await db.sales_orders.update_one({"id": order["id"], "applied_change_ids": {"$ne": amd["id"]}}, {
        "$inc": {"amendment_count": 1}, "$addToSet": {"applied_change_ids": amd["id"]},
        "$set": {"last_amendment_id": amd["id"], "last_amendment_number": amd["number"],
                 "updated_at": now},
        "$push": {
            "timeline": timeline_entry(
                "amended_by_note", f"{' dan '.join(sebutan(n) for n in nota)} diterbitkan — {amd['reason_label']}",
                actor.get("name", ""),
                f"{' dan '.join(rupiah(n['gross_amount']) for n in nota)} (dokumen asal tidak diubah)"),
        },
    })
    # FASE G-4 — nota koreksi WAJIB menyebut dokumen yang dikoreksi DAN amandemen
    # yang menerbitkannya; keduanya dua arah supaya bisa ditelusuri dari sisi mana pun.
    # Nota Kredit & Nota Debit berbagi koleksi `credit_notes` → doc_type kanonik di
    # peta relasi juga satu (`credit_note`); memakai "debit_note" akan membuat tautan
    # ditolak diam-diam dan surat lahir tanpa jejak.
    from services import doc_refs_service as _refs
    _rt = "credit_note"
    for n in nota:
        await _refs.safe_link((_rt, n["id"]), ("sales_order", order["id"]), "corrects", note=amd["reason_label"])
        await _refs.safe_link((_rt, n["id"]), ("doc_amendment", amd["id"]), "issued_by", note=amd["reason_label"])
    await _refs.safe_link(("doc_amendment", amd["id"]), ("sales_order", order["id"]),
                          "amends", note=amd["reason_label"])
    await ksr.susulkan(order["id"], actor)   # returnya dibatalkan selagi penerapan ini terhenti
    return [{"rel": "issued", "doc_type": n["kind"], "doc_id": n["id"], "doc_number": n["number"],
             "note": rupiah(n["gross_amount"])} for n in nota]


async def _terbit_nota(amd: Dict[str, Any], order: Dict[str, Any], bagian: Dict[str, Any], jenis: str, actor: Dict[str, Any],
                       dikecualikan: List[Dict[str, Any]]) -> Dict[str, Any]:
    from services import credit_note_service as cns
    gross, ppn = round(abs(bagian["gross"]), 2), round(abs(bagian["ppn"]), 2)
    if jenis == "credit_note":   # PERIKSA sebelum nomor diambil (409 tanpa nota baru)
        await cns.assert_cap(order, gross)
    barang = {r["product_id"] for r in bagian.get("rincian") or []}
    return await cns.issue(
        kind=jenis, source="amendment", order=order, net=round(gross - ppn, 2), ppn=ppn, actor=actor,
        number=await next_doc_number("credit_notes", "number", "CN-" if jenis == "credit_note" else "DN-",
                                     entity_id=order.get("entity_id") or None),
        lines=[{"product_id": c.get("product_id"), "product_name": c.get("product_name"),
                "field": c.get("field"), "label": c.get("label"), "from": c.get("from"), "to": c.get("to")}
               for c in amd.get("changes") or [] if not c.get("product_id") or not barang or c["product_id"] in barang],
        refs={"amendment_id": amd["id"], "amendment_number": amd["number"], "reason_code": amd["reason_code"],
              "reason_label": amd["reason_label"], "note": amd.get("note", "")},
        extra={"created_by": actor.get("name", ""), "direction": "decrease" if jenis == "credit_note" else "increase",
               **({"porsi_diakui": bagian["porsi"], "retur_dikecualikan": dikecualikan} if "porsi" in bagian else {}),
               **({"rincian": bagian["rincian"]} if bagian.get("rincian") else {})})


async def _close_approval_notice(amd_id: str, outcome: str, actor: Dict[str, Any]) -> None:
    """Padamkan notifikasi 'menunggu persetujuan' setelah amandemen diputus.

    Tanpa ini lonceng penyetuju tetap menampilkan permintaan yang sudah selesai.
    Best-effort: kegagalan notifikasi tidak boleh membatalkan keputusan.
    """
    try:
        from services import notification_service as ns
        await ns.resolve_action("amendment", amd_id, outcome=outcome,
                                actor=actor.get("name", ""))
    except Exception:  # noqa: BLE001
        return


# ── Notifikasi ke penyetuju ─────────────────────────────────────────────────
async def _notify_approvers(amd: Dict[str, Any]) -> None:
    try:
        from services import notification_service as ns
    except Exception:  # noqa: BLE001 — notifikasi best-effort, jangan gagalkan usulan
        return
    role = amd.get("required_role") or "manager"
    delta = abs(float(amd["impact"]["delta"]))
    try:
        await ns.create_notification(
            notif_type="amendment_approval",
            title=f"Amandemen {amd['number']} menunggu persetujuan",
            body=(f"{amd['doc_number']} — {amd['reason_label']} · dampak "
                  f"{rupiah(delta)}"),
            severity="warning",
            recipient_role=role,
            entity_id=amd.get("entity_id") or None,
            # `link` dipakai Notification Center untuk melompat ke Pusat Amandemen.
            link="amendments",
            ref=amd["id"],
            action_type="amendment", action_id=amd["id"], action_role=role,
        )
    except Exception:  # noqa: BLE001
        return


# ── Query ────────────────────────────────────────────────────────────────────
async def list_amendments(flt: Dict[str, Any], limit: Optional[int] = 200) -> List[Dict[str, Any]]:
    rows = await db[AMD_COLL].find(flt, {"_id": 0}).sort("proposed_at", -1).to_list(limit)
    return [safe_doc(r) for r in rows]


async def get_amendment(amd_id: str) -> Optional[Dict[str, Any]]:
    return safe_doc(await db[AMD_COLL].find_one({"id": amd_id}, {"_id": 0}))


async def stats(flt: Dict[str, Any]) -> Dict[str, Any]:
    rows = await db[AMD_COLL].find(flt, {"_id": 0, "status": 1, "impact": 1}).to_list(5000)
    out = {"total": len(rows), "pending_approval": 0, "approved": 0, "applied": 0,
           "auto_applied": 0, "rejected": 0, "withdrawn": 0, "impact_total": 0.0}
    for r in rows:
        out[r.get("status", "")] = out.get(r.get("status", ""), 0) + 1
        if r.get("status") in {"applied", "auto_applied"}:
            out["impact_total"] += abs(float((r.get("impact") or {}).get("delta", 0) or 0))
    out["impact_total"] = round(out["impact_total"], 2)
    return out


async def notes_for_amendment(amd_id: str) -> List[Dict[str, Any]]:
    """PK-32 — nota hasil satu amandemen (status kosakata baru, `gl_status`, `effects`, bagian tertangguh)."""
    from services.credit_note_service import normalize
    rows = await db.credit_notes.find({"amendment_id": amd_id}, {"_id": 0}).to_list(50)
    return [safe_doc(normalize(r)) for r in rows]


async def notes_for_order(order_id: str) -> List[Dict[str, Any]]:
    rows = await db.credit_notes.find(   # + nota kredit batal item OD (keputusan owner 2026-10-21)
        {"order_id": order_id, "source": {"$in": ["amendment", "od_item_cancel", "perubahan_pesanan"]}}, {"_id": 0}).to_list(500)
    from services.credit_note_service import normalize   # PK-32 — status kosakata baru (`offset` = posted)
    return [safe_doc(normalize(r)) for r in rows]
