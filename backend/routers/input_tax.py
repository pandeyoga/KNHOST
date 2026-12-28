"""Faktur Pajak Masukan (tax_invoices_in) router — Fase 5.5 / P0-3.

Koleksi kanonik: `tax_invoices_in` (prefix `fpm_`, nomor internal `FPM-NNNNN`).
Sumber: Vendor Bill ber-PPN (posted/paid). NSFP supplier disimpan + dedupe.
Rekap PPN Masukan vs Keluaran per periode → posisi kurang/lebih bayar.
Lifecycle: recorded → cancelled.
"""
from typing import Any, Dict, List, Union
from fastapi import APIRouter, HTTPException, Request
from pymongo.errors import DuplicateKeyError
from db import db
from services import pintu_status
from dependencies import require_permission, audit
from core_utils import new_id, now_iso, safe_doc, DEFAULT_ENTITY_ID, timeline_entry, rupiah
from pagination import is_paged, paged_with_counts
from entity_scope import entity_ctx, resolve_list_scope, assert_entity_access, guard_doc, resolve_scope_ids
from schemas import InputTaxInvoiceCreate, InputTaxInvoiceCancel
from services.input_tax_service import (
    next_input_number, format_nsfp_display, period_of,
    potret_dari_tagihan, tagihan_dari_biaya_masuk, eligible_vendor_bills, vat_summary, kunci_aktif_masukan,
    ELIGIBLE_BILL_STATUSES, ACTIVE_INPUT_STATUSES,
)

router = APIRouter(prefix="/api")


def _hydrate(d: Dict[str, Any]) -> Dict[str, Any]:
    d["nsfp_display"] = format_nsfp_display(d.get("nsfp", ""))
    return d


# ── STATIC routes (sebelum /{id}) ─────────────────────────────────────────────

@router.get("/input-tax-invoices/eligible-bills")
async def list_eligible_bills(request: Request, entity_id: str = None) -> List[Dict[str, Any]]:
    """Vendor Bill ber-PPN (posted/paid) yang belum punya Faktur Masukan aktif."""
    await require_permission(request, "input_tax", "view")
    ids = resolve_scope_ids(await entity_ctx(request), entity_id)   # PK-09 E29
    return await eligible_vendor_bills("", entity_ids=ids)


@router.get("/tax/vat-summary")
async def get_vat_summary(request: Request, period: str = None, entity_id: str = None) -> Dict[str, Any]:
    """Rekap PPN Masukan vs Keluaran per periode (YYYY-MM) → kurang/lebih bayar."""
    await require_permission(request, "input_tax", "view")
    ids = resolve_scope_ids(await entity_ctx(request), entity_id)   # PK-09 E30
    return await vat_summary(period or "", ids[0] if len(ids) == 1 else "", entity_ids=ids)


# ── List & detail ─────────────────────────────────────────────────────────────

@router.get("/input-tax-invoices")
async def list_input_tax(
    request: Request, entity_id: str = None, status: str = None,
    period: str = None, supplier_id: str = None,
) -> Union[List[Dict[str, Any]], Dict[str, Any]]:
    """Daftar Faktur Pajak Masukan (filter entitas/status/periode/supplier).

    G7-L5 — `?page=&page_size=&q=` → halaman dari server + `counts` per status; tanpa `page` tetap array."""
    await require_permission(request, "input_tax", "view")
    ctx = await entity_ctx(request)
    query: Dict[str, Any] = {}
    if period:
        query["period"] = period
    if supplier_id:
        query["supplier_id"] = supplier_id
    query = resolve_list_scope("tax_invoices_in", query, ctx, entity_id)
    if is_paged(request):
        hal = await paged_with_counts(request, db.tax_invoices_in, query,
                                      ("number", "nsfp", "supplier_name", "bill_number", "po_number"), status)
        return {**hal, "items": [_hydrate(d) for d in hal["items"]]}
    if status:
        query["status"] = status
    docs = await db.tax_invoices_in.find(query, {"_id": 0}).sort("created_at", -1).to_list(None)
    return [_hydrate(d) for d in docs]


@router.get("/input-tax-invoices/{fpm_id}")
async def get_input_tax(fpm_id: str, request: Request) -> Dict[str, Any]:
    """Detail satu Faktur Pajak Masukan."""
    await require_permission(request, "input_tax", "view")
    ctx = await entity_ctx(request)
    d = safe_doc(await db.tax_invoices_in.find_one({"id": fpm_id}, {"_id": 0}))
    if not d:
        raise HTTPException(status_code=404, detail="Faktur Pajak Masukan tidak ditemukan")
    assert_entity_access(d, "tax_invoices_in", ctx)
    return _hydrate(d)


# ── Create (dari Vendor Bill) ─────────────────────────────────────────────────

@router.post("/input-tax-invoices")
async def create_input_tax(payload: InputTaxInvoiceCreate, request: Request) -> Dict[str, Any]:
    """Catat Faktur Pajak Masukan dari Vendor Bill ber-PPN. NSFP wajib + dedupe."""
    actor = await require_permission(request, "input_tax", "create")
    koleksi = "vendor_bills"
    bill = safe_doc(await db.vendor_bills.find_one({"id": payload.vendor_bill_id}, {"_id": 0}))
    if not bill:   # PP-12 (PG-531) — biaya masuk ber-PPN
        lc = safe_doc(await db.landed_cost_vouchers.find_one({"id": payload.vendor_bill_id}, {"_id": 0}))
        koleksi, bill = ("landed_cost_vouchers", tagihan_dari_biaya_masuk(lc)) if lc else (koleksi, bill)
    await guard_doc(request, koleksi, bill, not_found="Tagihan tidak ditemukan")   # PK-09 E31
    if bill.get("status") not in (ELIGIBLE_BILL_STATUSES if koleksi == "vendor_bills" else ("applied", "paid")):
        raise HTTPException(
            status_code=400,
            detail=f"Vendor Bill harus posted/paid (status sekarang: {bill.get('status')}).")
    if float(bill.get("ppn_amount", 0) or 0) <= 0:
        raise HTTPException(status_code=400, detail="Vendor Bill tanpa PPN — tidak ada Faktur Masukan.")
    if bill.get("input_faktur_status") in ACTIVE_INPUT_STATUSES:
        raise HTTPException(
            status_code=409,
            detail=f"Bill ini sudah punya Faktur Masukan aktif ({bill.get('input_faktur_number','')}).")

    from services import isi_tagihan as isi
    nsfp_raw = (payload.nsfp or "").strip()
    nsfp_digits = await isi.periksa_nsfp(nsfp_raw)   # jalan cepat; penjaminnya indeks `uq_fpm_nsfp` (PK-40)

    snap = await potret_dari_tagihan(bill)
    entity_id = snap.get("entity_id") or DEFAULT_ENTITY_ID
    faktur_date = payload.faktur_date or isi.tanggal_di_faktur(bill) or now_iso()   # PG-512 — tanggal faktur mitra, bukan hari barang diterima
    from services.tax_center_service import assert_masa_terbuka   # PK-40 — masa terkunci → 409 sebelum tulis
    await assert_masa_terbuka(entity_id, faktur_date, aksi="pencatatan faktur masukan")
    number = await next_input_number(entity_id)   # KP-T5 — PT dokumen (N1)
    actor_name = payload.created_by or actor.get("name", "Admin")

    doc = {
        "id": new_id("fpm"),
        "number": number,
        "nsfp": nsfp_raw,
        "nsfp_digits": nsfp_digits,
        "kode_transaksi": (payload.kode_transaksi or "01").strip(),
        "status": "recorded",
        "faktur_date": faktur_date,
        "period": period_of(faktur_date),
        **snap,
        "sumber": "landed_cost" if koleksi == "landed_cost_vouchers" else "vendor_bill",
        "notes": payload.notes or "",
        "timeline": [timeline_entry(
            "recorded", "Faktur Pajak Masukan dicatat", actor_name,
            f"NSFP {nsfp_raw} · {snap.get('supplier_name','')} · PPN {rupiah(snap.get('ppn_amount',0))}")],
        "created_by": actor_name,
        "created_by_id": actor.get("id", ""),
        "created_at": now_iso(),
        "updated_at": now_iso(),
    }
    doc.update(kunci_aktif_masukan(doc))   # PK-40 — `active_key` vb:… + `nsfp_key` (indeks `uq_fpm_active`/`uq_fpm_nsfp`)
    # INV-ATOMIC-01 — klaim vendor_bills (belum punya faktur aktif) SESUDAH semua validasi,
    # sebelum faktur ditulis: dua pencatatan bersamaan atas bill yang sama → satu 409.
    from services import atomic_claim as _saga
    await _saga.claim(koleksi, bill["id"], "input_tax_record",
                      precondition={"input_faktur_status": {"$nin": list(ACTIVE_INPUT_STATUSES)}},
                      actor=actor.get("name", ""), niat={"faktur": dict(doc)})
    await _simpan_faktur(bill["id"], doc)
    await audit(actor["name"], "input_tax_recorded", "input_tax", doc["id"],
                {"number": number, "nsfp": nsfp_raw, "bill": bill.get("bill_number"),
                 "ppn": snap.get("ppn_amount")})
    return _hydrate(safe_doc(doc))


async def _simpan_faktur(bill_id: str, doc: Dict[str, Any]) -> None:
    """Sesudah tagihannya diklaim: faktur tersimpan → tanda di tagihannya, sekaligus melepas kuncinya. Aman diulang."""
    from services import atomic_claim as _saga
    from services.tax_invoice_service import galat_kunci_kembar
    koleksi = "landed_cost_vouchers" if doc.get("sumber") == "landed_cost" else "vendor_bills"
    try:
        if not await db.tax_invoices_in.find_one({"id": doc["id"]}, {"_id": 1}):
            await db.tax_invoices_in.insert_one(dict(doc))
    except Exception as exc:  # noqa: BLE001
        await _saga.release(koleksi, bill_id)   # faktur belum lahir → aman dilepas
        if isinstance(exc, DuplicateKeyError):   # PK-40 — NSFP sama dicatat bersamaan: yang kalah 409
            err = await galat_kunci_kembar(
                "tax_invoices_in", exc, doc, kecuali_id=doc["id"], nsfp=doc["nsfp"],
                pesan_aktif=lambda n: f"Bill ini sudah punya Faktur Masukan aktif ({n}).")
            if err:
                raise err from exc
        raise
    # Tandai bill agar tak dobel + tampil di UI (tulisan akhir sekaligus mencabut kunci).
    await db[koleksi].update_one(
        {"id": bill_id},
        _saga.finish_set({"input_faktur_id": doc["id"], "input_faktur_number": doc["number"],
                          "input_faktur_status": "recorded", "input_faktur_nsfp": doc["nsfp"],
                          "updated_at": now_iso()}))


async def lanjutkan_catat(doc: Dict[str, Any], actor: Dict[str, Any]) -> Any:
    """G7-T3 — pelanjut `input_tax_record`: faktur yang isiannya tersimpan di kunci tagihannya."""
    from services import niat
    koleksi = "landed_cost_vouchers" if doc.get("voucher_number") else "vendor_bills"
    return await niat.teruskan(koleksi, doc, "input_tax_record", lambda b, n: _simpan_faktur(b["id"], n["faktur"]))


# ── Cancel ────────────────────────────────────────────────────────────────────

@router.post("/input-tax-invoices/{fpm_id}/cancel")
async def cancel_input_tax(fpm_id: str, payload: InputTaxInvoiceCancel, request: Request) -> Dict[str, Any]:
    """Batalkan Faktur Pajak Masukan → status cancelled, NSFP bisa dipakai ulang,
    flag pada Vendor Bill dilepas (bill kembali eligible)."""
    actor = await require_permission(request, "input_tax", "cancel")
    d = await db.tax_invoices_in.find_one({"id": fpm_id}, {"_id": 0})
    await guard_doc(request, "tax_invoices_in", d, not_found="Faktur Pajak Masukan tidak ditemukan")   # PK-09 E32
    if d.get("status") == "cancelled":
        raise HTTPException(status_code=409, detail="Faktur Pajak Masukan sudah dibatalkan.")
    if not (payload.reason or "").strip():
        raise HTTPException(status_code=400, detail="Alasan pembatalan wajib diisi.")
    from services.tax_center_service import assert_masa_terbuka   # PK-40 — masa terkunci → 409 sebelum tulis
    await assert_masa_terbuka(d.get("entity_id"), d.get("faktur_date"), aksi="pembatalan faktur")
    return _hydrate(await _batalkan_faktur(d, payload.reason.strip(), actor))


async def _batalkan_faktur(d: Dict[str, Any], alasan: str, actor: Dict[str, Any]) -> Dict[str, Any]:
    """Klaim faktur (status != cancelled) SESUDAH validasi → tagihan bebas → faktur batal, kunci lepas. Aman diulang."""
    from services import atomic_claim as _saga
    from services import niat
    fpm_id = d["id"]
    klaim = await _saga.claim("tax_invoices_in", fpm_id, "input_tax_cancel", precondition={"status": {"$ne": "cancelled"}},
                              actor=actor.get("name", ""), niat={"alasan": alasan, "pelaku": niat.pelaku(actor)})
    if d.get("vendor_bill_id"):
        await db["landed_cost_vouchers" if d.get("sumber") == "landed_cost" else "vendor_bills"].update_one(
            {"id": d["vendor_bill_id"], "input_faktur_id": {"$in": [fpm_id, None, ""]}},
            {"$set": {"input_faktur_status": "cancelled", "updated_at": now_iso()},
             "$unset": {"input_faktur_id": "", "input_faktur_number": "", "input_faktur_nsfp": ""}})
    selesai = _saga.finish_set({"status": "cancelled", "cancel_reason": alasan,
                                "cancelled_by": actor.get("name", ""), "cancelled_at": now_iso(), "updated_at": now_iso()})
    selesai["$unset"].update({"active_key": "", "nsfp_key": ""})   # PK-40 — NSFP & tagihan bebas dipakai lagi
    updated = await pintu_status.ambil(
        "tax_invoices_in", {"id": fpm_id, **_saga.milik(klaim)},
        {**selesai,
         "$push": {"timeline": timeline_entry("cancelled", "Faktur Masukan dibatalkan", actor.get("name", ""), alasan)}},
        projection={"_id": 0}, hanya_dari=klaim.get("status"))
    await audit(actor.get("name", ""), "input_tax_cancelled", "input_tax", fpm_id,
                {"number": d.get("number"), "reason": alasan})
    return safe_doc(updated)


async def lanjutkan_batal(doc: Dict[str, Any], actor: Dict[str, Any]) -> Any:
    """G7-T3 — pelanjut `input_tax_cancel`."""
    from services import niat
    return await niat.teruskan("tax_invoices_in", doc, "input_tax_cancel",
                               lambda d, n: _batalkan_faktur(d, n["alasan"], n["pelaku"]))
