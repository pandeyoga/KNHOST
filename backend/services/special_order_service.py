"""Special Order Service - Sub-fase 1.12

Handles business logic for Special Orders (custom products not in catalog).
Simple approval: amount > threshold requires manager approval.
"""
import logging
from datetime import datetime, timezone
from fastapi import HTTPException
from typing import Any, Dict, List, Optional
from db import db
from services import pintu_status
from core_utils import new_id, now_iso, safe_doc, parse_decimal, teks_angka
import domain_registry as _dr        # Fase A · R7 — SSOT domain (stamp defaults)
from services.uom_service import lebar_meter
from services import status_history as sh
logger = logging.getLogger(__name__)


# Gambar default produk custom (sama dengan default ProductPayload)
_DEFAULT_PRODUCT_IMAGE = (
    "https://images.unsplash.com/photo-1774679817333-decf0d988dd5"
    "?crop=entropy&cs=srgb&fm=jpg&ixlib=rb-4.1.0&q=85"
)

# KP-T4 — ambang `APPROVAL_THRESHOLD` (Rp10 jt, ditulis mati) DIHAPUS: kapan dan siapa yang menyetujui pesanan khusus
# dibaca dari Aturan Persetujuan (jenis `special_order`, `services/approval_policy_service.py`).

# Status constants (aligned with SO)
STATUS_DRAFT = "draft"
STATUS_PENDING_APPROVAL = "pending_approval"
STATUS_APPROVED = "approved"
STATUS_CONFIRMED = "confirmed"
STATUS_IN_PRODUCTION = "in_production"
STATUS_READY = "ready"
STATUS_SHIPPED = "shipped"
STATUS_DONE = "done"
STATUS_CANCELLED = "cancelled"


async def generate_special_order_number(on_date: Any = None, entity_id: str = "") -> str:
    """Nomor Special Order unik: `SORD-YYMMDD-XXXX`.

    `on_date` (opsional) — TANGGAL yang dipakai di nomor, boleh `datetime` atau teks
    ISO. B6 DIBAYAR (2026-08-25): data demo membuat dokumen "berumur 9 hari" tetapi
    menomorinya dengan tanggal HARI INI (`SORD-260824-0002`), sehingga data demo tidak
    konsisten dengan dirinya sendiri dan siapa pun yang memeriksa penomoran vs tanggal
    akan mengira ada bug penomoran. Bawaannya tetap hari ini (jalur produksi tak
    berubah); penyemai memberikan tanggal dokumennya.
    """
    if on_date is None:
        stamp = datetime.now(timezone.utc)
    elif isinstance(on_date, datetime):
        stamp = on_date
    else:
        try:
            stamp = datetime.fromisoformat(str(on_date).replace("Z", "+00:00"))
        except ValueError:
            stamp = datetime.now(timezone.utc)
    # Cek UI UAT v3 (S13) — tanggal nomor mengikuti hari kerja WIB (dulu UTC: OD 22 Okt 03.31 WIB → SORD-261021).
    if stamp.tzinfo is not None:
        from zoneinfo import ZoneInfo
        stamp = stamp.astimezone(ZoneInfo("Asia/Jakarta"))
    # KP-T5 (KP-35) — urutan hari itu dari deret ATOMIK `next_doc_number` (jenis `sord`: sisipan YYMMDD WIB, mulai
    # lagi tiap hari), bukan "baca nomor terakhir hari itu + 1" (dua pesanan bersamaan dulu bernomor sama). Deret
    # hari itu disemai dari nomor tertinggi `SORD-YYMMDD-` yang ada. `entity_id` = PT pesanan (dipakai bila grup
    # menjadikan deret ini per PT di Pengaturan › Dokumen & Notifikasi › Penomoran Dokumen).
    from core_utils import next_doc_number
    return await next_doc_number("special_orders", "number", "SORD-", width=4, entity_id=entity_id or None,
                                 scheme="shared", kind="sord", at=stamp)


#: Kunci waktu satu entri `status_history[]` — SATU nama, ditetapkan di
#: `services/status_history.py` dan dijaga pagar statik INV-HIST-01.


def waiting_since(so: Dict[str, Any]) -> str:
    """KAPAN dokumen ini mulai menunggu keputusan — dibaca dari dokumennya sendiri.

    B1 (2026-08-25): kebenaran itu sudah lama ADA di `status_history[]`
    (`{"status": "pending_approval", "timestamp": …}`); yang salah adalah papan yang
    membaca field `submitted_at`/`approval_requested_at` yang tak pernah diisi. Entri
    TERAKHIR yang berstatus menunggu dipakai (dokumen bisa masuk-keluar antrean),
    dan bila riwayatnya tidak menyebutnya sama sekali → `created_at`.

    2026-06: kunci waktunya tinggal SATU (`services/status_history.TIME_KEY`). Dulu
    fungsi ini membaca empat nama kunci sekaligus karena `inventory_lots` menulis
    `at` alih-alih `timestamp` — membaca banyak nama hanya menyembunyikan bahwa
    bentuknya belum diselesaikan. Sekarang bentuknya satu, jalur tulisnya satu, dan
    pagar `INV-HIST-01` melarang bentuk ke-dua lahir kembali.
    """
    hist = [h for h in (so.get("status_history") or [])
            if isinstance(h, dict) and h.get("status") == STATUS_PENDING_APPROVAL
            and sh.time_of(h)]
    if hist:
        return sh.time_of(hist[-1])
    return str(so.get("created_at") or "")


async def ensure_approval_requested_at(dbx: Any = None, *,
                                       dry_run: bool = False) -> Dict[str, int]:
    """Beri `approval_requested_at` kepada PO custom LAMA yang menunggu (idempotent).

    Dokumen baru mendapatkannya di jalur pengajuan (`routers/special_orders.py`).
    Yang lahir SEBELUM B1 dibayar tidak punya field itu; tanpa backfill, papan &
    pengingat tetap jatuh ke `created_at` untuk dokumen-dokumen tersebut — perbaikan
    yang hanya berlaku untuk dokumen masa depan bukan perbaikan.
    """
    target = dbx if dbx is not None else db
    rows = await target.special_orders.find(
        {"status": STATUS_PENDING_APPROVAL,
         "approval_requested_at": {"$in": [None, ""]}},
        {"_id": 0, "id": 1, "status_history": 1, "created_at": 1},
    ).to_list(2000)
    rows += await target.special_orders.find(
        {"status": STATUS_PENDING_APPROVAL,
         "approval_requested_at": {"$exists": False}},
        {"_id": 0, "id": 1, "status_history": 1, "created_at": 1},
    ).to_list(2000)
    seen, written = set(), 0
    for so in rows:
        if not so.get("id") or so["id"] in seen:
            continue
        seen.add(so["id"])
        if dry_run:
            continue
        await target.special_orders.update_one(
            {"id": so["id"]},
            {"$set": {"approval_requested_at": waiting_since(so)}})
        written += 1
    total = await target.special_orders.count_documents(
        {"status": STATUS_PENDING_APPROVAL})
    return {"total_pending": int(total), "missing_before": len(seen),
            "written": written}


async def can_approve_special_order(special_order: Dict[str, Any], user_role: str = "") -> bool:
    """Apakah PO custom ini sedang menunggu keputusan. KP-T4 — SIAPA yang boleh memutus tidak lagi dicek di sini
    (dulu nama peran persis manager/admin): `approval_matrix_service.guard` membaca Aturan Persetujuan."""
    return special_order.get("status") == STATUS_PENDING_APPROVAL


async def approve_special_order(special_order_id: str, approved_by: str, *, ikut: Optional[Dict[str, Any]] = None,
                                jenjang: Any = None) -> Dict[str, Any]:
    """Approve special order and transition to confirmed status.
    
    Args:
        special_order_id: Special order ID
        approved_by: User email who approved
        ikut: field lain yang tersimpan di tulisan yang sama (jenjang persetujuan)
        jenjang: tingkat berjalan yang tadi dibaca; sudah diputus orang lain -> 409 (G2-C)
    
    Returns:
        Updated special order document
    """
    result = await pintu_status.ambil(
        "special_orders", {"id": special_order_id},
        {
            "$set": {
                "status": STATUS_CONFIRMED,
                "approved_by": approved_by,
                "approved_at": now_iso(),
                "updated_at": now_iso(),
                **(ikut or {})
            },
            # 23 Okt — dulu persetujuan tidak masuk riwayat status (riwayat berhenti di "Menunggu Persetujuan").
            "$push": {"status_history": {"status": STATUS_CONFIRMED, "timestamp": now_iso(),
                                         "user": approved_by, "note": "Disetujui"}},
        }, hanya_dari={"status": STATUS_PENDING_APPROVAL, **({"approval_level_current": jenjang} if jenjang is not None else {})}
    )
    
    result.pop("_id", None)
    # F3 (2.a) — auto-create Product SKU saat approve (best-effort, idempotent).
    # OD TERSTRUKTUR (Fase 1+, punya request_types) DILEWATI: SKU-nya lahir dari R&D (ACC spesifikasi).
    try:
        if not (result.get("request_types") or []):
            await create_sku_from_special_order(special_order_id, created_by=approved_by)
    except Exception as exc:  # noqa: BLE001 — SKU best-effort; manual fallback tersedia via endpoint
        logger.warning("[approve_special_order] efek samping gagal diabaikan: %s", exc)  # KN-C10
    # Re-fetch agar field linkage (linked_product_id/sku) ikut terkirim ke FE.
    refreshed = await db.special_orders.find_one({"id": special_order_id}, {"_id": 0})
    return refreshed or result


async def reject_special_order(special_order_id: str, rejected_by: str, reason: str) -> Dict[str, Any]:
    """Reject special order.
    
    Args:
        special_order_id: Special order ID
        rejected_by: User email who rejected
        reason: Rejection reason
    
    Returns:
        Updated special order document
    """
    result = await pintu_status.ambil(
        "special_orders", {"id": special_order_id},
        {
            "$set": {
                "status": STATUS_CANCELLED,
                "rejected_by": rejected_by,
                "rejected_at": now_iso(),
                "reject_reason": reason,
                "updated_at": now_iso()
            },
            "$push": {"status_history": {"status": STATUS_CANCELLED, "timestamp": now_iso(),
                                         "user": rejected_by, "note": f"Ditolak: {reason}"}},
        }, hanya_dari=STATUS_PENDING_APPROVAL
    )
    
    result.pop("_id", None)
    return result


async def _generate_custom_sku(base: str) -> str:
    """Hasilkan SKU unik untuk produk custom MTO. `base` mis. nomor SORD.
    Tambah suffix angka bila bentrok dengan produk yang sudah ada."""
    candidate = base
    suffix = 0
    while await db.products.find_one({"sku": candidate}, {"_id": 0, "id": 1}):
        suffix += 1
        candidate = f"{base}-{suffix}"
    return candidate


async def create_sku_from_special_order(special_order_id: str,
                                        created_by: str = "system") -> Dict[str, Any]:
    """F3 (2.a) — Materialisasi Product SKU dari Special Order MTO (idempotent).

    Dipanggil otomatis saat approve (status → confirmed) dan dapat dipicu manual.
    Bila special order sudah punya `linked_product_id`, kembalikan produk existing.
    """
    so = await db.special_orders.find_one({"id": special_order_id}, {"_id": 0})
    if not so:
        raise ValueError("Special order tidak ditemukan")

    # Idempotent — sudah pernah dibuat SKU-nya.
    if so.get("linked_product_id"):
        existing = await db.products.find_one({"id": so["linked_product_id"]}, {"_id": 0})
        if existing:
            return safe_doc(existing)

    # Hanya boleh setelah disetujui (confirmed) atau tahap setelahnya.
    if so.get("status") not in (STATUS_CONFIRMED, STATUS_IN_PRODUCTION,
                                STATUS_READY, STATUS_SHIPPED, STATUS_DONE):
        raise ValueError(
            "SKU hanya dapat dibuat untuk special order yang sudah disetujui (confirmed).")

    ci = so.get("custom_item", {}) or {}
    specs = ci.get("specifications", {}) or {}

    def _spec(*keys, default=""):
        """Ambil nilai spesifikasi case-insensitive (mis. 'color'/'Warna')."""
        for k in keys:
            for variant in (k, k.lower(), k.capitalize(), k.upper()):
                val = specs.get(variant)
                if val not in (None, ""):
                    return teks_angka(val) if isinstance(val, float) else str(val)
        return default

    number = so.get("number", "") or ""
    sku_base = f"MTO-{number.replace('SORD-', '')}" if number else f"MTO-{new_id('x')[-8:]}"
    sku = await _generate_custom_sku(sku_base)

    # Fase A · PS-02/PS-03 — SKU custom WAJIB tetap membawa field domain tekstil.
    # Nilai diambil dari spesifikasi special order bila ada; TIDAK dikarang bila
    # tidak ada (produk ditandai needs_review + domain_gaps agar dilengkapi user).
    def _spec_num(*keys) -> float:
        try:
            return parse_decimal(_spec(*keys, default="") or 0)
        except ValueError:
            return 0.0

    product = {
        "id": new_id("prod"),
        "sku": sku,
        "name": ci.get("description") or f"Custom {number}".strip(),
        "category": _spec("category", "kategori", default="Custom"),
        "variant": _spec("variant", "varian", default="Custom"),
        "color": _spec("color", "warna", default="Natural"),
        "motif": _spec("motif", default="Polos"),
        "grade": _spec("grade", default="A"),
        "supplier": _spec("supplier", default="Internal"),
        "base_unit": ci.get("unit") or "meter",
        "price": float(ci.get("target_price", 0) or 0),
        "harga_pokok": 0.0,
        "gramasi": _spec_num("gramasi", "gsm"),
        "lebar": lebar_meter(_spec("lebar", "width")) or 0.0,
        "stage": _spec("stage", "tahap", default=""),
        "fabric_type": _spec("fabric_type", "jenis_kain", "jeniskain", default=""),
        "yarn_count": _spec("yarn_count", "nomor_benang", default=""),
        "kg_per_meter": 0.0,
        "reorder_point": 0.0,
        "reorder_qty": 0.0,
        "image": _DEFAULT_PRODUCT_IMAGE,
        "status": "active",
        "uom_conversions": [],
        "template_id": "",
        "variant_attrs": specs if isinstance(specs, dict) else {},
        "batch_lot_rolls": [],
        # F3 — metadata MTO (jejak asal special order)
        "is_custom": True,
        "source_special_order_id": so["id"],
        "source_special_order_number": number,
        "entity_id": so.get("entity_id", ""),
        "created_at": now_iso(),
        "updated_at": now_iso(),
    }
    _dr.stamp_domain_defaults(product, source="special_order")
    # INV-ATOMIC-01 — klaim special order (belum punya SKU) SESUDAH validasi, sebelum produk lahir.
    from services import atomic_claim as _saga
    lk = await _saga.claim("special_orders", special_order_id, "special_order_create_sku",
                           precondition={"linked_product_id": {"$in": [None, ""]}}, actor=created_by, niat={"pelaku": {"name": created_by}})
    try:
        from services.product_variant_service import save_product
        product = await save_product(product, actor=created_by, entity_id=so.get('entity_id', ''), strict=False)
    except Exception:
        await _saga.release("special_orders", special_order_id, lk[_saga.LOCK]["token"])   # produk belum lahir → aman
        raise
    await _tautkan_sku(lk, lk[_saga.LOCK]["niat"], {**product, "sku": sku})
    return safe_doc(product)


async def _tautkan_sku(lk: Dict[str, Any], n: Dict[str, Any], p: Optional[Dict[str, Any]] = None) -> None:
    """Barang yang lahir dari pesanan ini dicatat di pesanannya, sekaligus melepas kuncinya. Belum lahir → tidak ada yang ditulis."""
    from services import atomic_claim as _saga
    p = p or await db.products.find_one({"source_special_order_id": lk["id"], "is_custom": True}, {"_id": 0, "id": 1, "sku": 1, "name": 1})
    if p:
        await db.special_orders.update_one({"id": lk["id"], **_saga.milik(lk)}, _saga.finish_set({
            "linked_product_id": p["id"], "linked_product_sku": p["sku"], "linked_product_name": p["name"],
            "sku_created_at": now_iso(), "sku_created_by": n["pelaku"].get("name", ""), "updated_at": now_iso()}))


async def lanjutkan_sku(doc: Dict[str, Any], actor: Dict[str, Any]) -> Any:
    """G7-T3 — pelanjut `special_order_create_sku`: barangnya sudah lahir → ditautkan; belum → kuncinya lepas."""
    from services import niat
    return await niat.teruskan("special_orders", doc, "special_order_create_sku", _tautkan_sku)


async def tautkan_pesanan(lk: Dict[str, Any], n: Dict[str, Any], so: Optional[Dict[str, Any]] = None) -> None:
    """Pesanan penjualan yang lahir dari pesanan khusus ini dicatat di pesanan khususnya, sekaligus melepas kuncinya. Belum lahir →
    tidak ada yang ditulis."""
    from dependencies import audit
    from services import atomic_claim as _saga
    so = so or await db.sales_orders.find_one({"source_special_order_id": lk["id"], "status": {"$ne": "cancelled"}}, {"_id": 0, "id": 1, "number": 1})
    if not so:
        return
    if not await db.audit_logs.find_one({"action": "special_order_converted_to_so", "entity_id": lk["id"], "after.so_id": so["id"]}, {"_id": 1}):
        await audit(n["pelaku"].get("name", ""), "special_order_converted_to_so", "special_order", lk["id"], {"so_id": so["id"], "so_number": so["number"]})
    await db.special_orders.update_one({"id": lk["id"], **_saga.milik(lk)}, _saga.finish_set({
        "linked_sales_order_id": so["id"], "linked_sales_order_number": so["number"], "converted_at": now_iso(),
        "converted_by": n["pelaku"].get("email") or n["pelaku"].get("name", ""), "updated_at": now_iso()}))


async def lanjutkan_jadi_pesanan(doc: Dict[str, Any], actor: Dict[str, Any]) -> Any:
    """G7-T3 — pelanjut `special_order_convert_to_so`."""
    from services import niat
    return await niat.teruskan("special_orders", doc, "special_order_convert_to_so", tautkan_pesanan)


async def transition_special_order_status(
    special_order_id: str,
    new_status: str,
    updated_by: str
) -> Dict[str, Any]:
    """Transition special order to new status.
    
    Valid transitions:
    - confirmed → in_production (purchasing started)
    - in_production → ready (item produced/received)
    - ready → shipped (dispatched to customer)
    - shipped → done (delivered)
    
    Args:
        special_order_id: Special order ID
        new_status: Target status
        updated_by: User email
    
    Returns:
        Updated special order document
    """
    VALID_TRANSITIONS = {
        STATUS_CONFIRMED: [STATUS_IN_PRODUCTION],
        STATUS_IN_PRODUCTION: [STATUS_READY],
        STATUS_READY: [STATUS_SHIPPED],
        STATUS_SHIPPED: [STATUS_DONE],
    }
    
    special_order = await db.special_orders.find_one({"id": special_order_id})
    if not special_order:
        raise ValueError("Special order not found")
    
    current_status = special_order["status"]
    
    if new_status not in VALID_TRANSITIONS.get(current_status, []):
        raise ValueError(
            f"Invalid status transition: {current_status} → {new_status}"
        )
    # Cek UI UAT v3 (S13) — OD terstruktur (jenis uji / multi-item): status "Terkonfirmasi" sudah ada sejak disetujui,
    # jadi [Mulai Produksi] dulu bisa ditekan sebelum ACC pelanggan & kunci harga. Produksi mulai otomatis saat realisasi.
    structured = bool(special_order.get("request_types")) or len(special_order.get("items") or []) > 1
    if (new_status == STATUS_IN_PRODUCTION and structured
            and not (special_order.get("pricing") or {}).get("locked")):
        raise ValueError("Kunci harga final dulu (ACC pelanggan + margin). Status Produksi berjalan otomatis "
                         "saat pengadaan item direalisasi.")
    
    # KN-B10 — CAS berprasyarat status saat ini: dua transisi bersamaan → tepat satu lolos.
    result = await pintu_status.ambil(
        "special_orders", {"id": special_order_id, "status": current_status},
        {
            "$set": {
                "status": new_status,
                "updated_at": now_iso(),
                "updated_by": updated_by
            },
            "$push": {
                "status_history": {
                    "status": new_status,
                    "timestamp": now_iso(),
                    "user": updated_by
                }
            }
        },
        aktor=updated_by,
    )
    if not result:
        raise HTTPException(status_code=409,
                            detail=f"Status special order berubah dari '{current_status}' oleh proses lain. Muat ulang.")
    result.pop("_id", None)
    from services.special_order_perkiraan import segarkan
    await segarkan(special_order_id)   # G6-A — tahap yang selesai ikut menggeser perkiraan
    return result
