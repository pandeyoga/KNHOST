"""G4-C (VB-1) — Keuangan › Hutang › Pemasok Non-produk (`/api/expense-vendors`) + ubah jenis satu pemasok.

Izin `vendor_biaya.view|create|update|delete` (bawaan Admin, Manajer; Finance lewat K-FIN-01). Ubah jenis butuh
`supplier.update` DAN `vendor_biaya.update` (rancangan §5.1). Logika: `services/expense_vendor_service.py`.
"""
from typing import Any, Dict, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

from db import db
from dependencies import has_permission, require_permission
from pagination import build_search, envelope, fetch_page, get_page_params, is_paged, merge_query
from services import expense_vendor_service as evs
from services import simpan_usang
from services import vendor_kind as vk

router = APIRouter(prefix="/api")

_TOLAK_UBAH_JENIS = ("Anda belum punya akses untuk mengubah jenis pemasok. Minta Admin menambahkan akses "
                     "'Pemasok Non-produk & Tagihan Biaya' (ubah) di samping akses 'Pemasok & Makloon'.")


class ExpenseVendorIn(BaseModel):
    name: str = ""
    npwp: str = ""
    status_pkp: str = ""                    # PP-12 — pkp | non_pkp | kosong (belum diisi)
    pic_name: str = ""
    phone: str = ""
    email: str = ""
    address: str = ""
    city: str = ""
    goods_type: str = ""                    # ditampilkan sebagai "Jenis jasa"
    payment_term_code: str = ""
    default_expense_account_code: str = ""  # akun beban bawaan baris tagihan biaya
    bank: Optional[Dict[str, Any]] = None
    notes: str = ""


class VendorKindIn(BaseModel):
    vendor_kind: str
    reason: str = ""


@router.get("/expense-vendors")
async def list_expense_vendors(request: Request, status: str = None) -> Any:
    """Daftar pemasok non-produk (dipakai semua PT). Opt-in paginasi (?page/?page_size/?q)."""
    actor = await require_permission(request, "vendor_biaya", "view")
    query: Dict[str, Any] = dict(vk.Q_NON_PRODUK)
    if status:
        query["status"] = status
    if is_paged(request):
        page, page_size, q, _sort = get_page_params(request)
        if q:
            query = merge_query(query, build_search(q, ["name", "code", "npwp", "goods_type", "pic_name", "city"]))
        items, total = await fetch_page(db.suppliers, query, page, page_size, sort_field="name", sort_dir=1)
        # G7-L4 — kolom "Sisa hutang" (dalam cakupan PT sesi), hanya bagi pemegang `expense_bill.view` seperti `per_pt` rincian.
        if items and await has_permission(actor, "expense_bill", "view"):
            from entity_scope import entity_ctx, resolve_list_scope
            sq = resolve_list_scope("vendor_bills", {"supplier_id": {"$in": [v["id"] for v in items]}}, await entity_ctx(request), None)
            sisa = await evs.sisa_per_pemasok(vk.saring_tagihan(sq, (vk.BIAYA,)))
            items = [{**v, "outstanding": sisa.get(v["id"], 0)} for v in items]
        return envelope(items, total, page, page_size)
    return await db.suppliers.find(query, {"_id": 0}).sort("name", 1).to_list(1000)


@router.get("/expense-vendors/meta")
async def expense_vendor_meta(request: Request) -> Dict[str, Any]:
    """Pilihan form pemasok non-produk: akun beban (templat grup) untuk "akun beban bawaan"."""
    await require_permission(request, "vendor_biaya", "view")
    return {"akun_beban": await evs.pilihan_akun_beban()}


@router.post("/expense-vendors")
async def create_expense_vendor(payload: ExpenseVendorIn, request: Request) -> Dict[str, Any]:
    """Tambah pemasok non-produk. PT selalu "semua PT" (`entity_id="all"`), tidak dari isi permintaan."""
    actor = await require_permission(request, "vendor_biaya", "create")
    return await evs.buat(payload.model_dump(exclude_none=True), actor)


@router.get("/expense-vendors/{vendor_id}")
async def get_expense_vendor(vendor_id: str, request: Request) -> Dict[str, Any]:
    """Rincian pemasok non-produk. G4-C T10 — `per_pt`: sisa tagihan biaya per PT dalam cakupan sesi, hanya bagi
    pemegang `expense_bill.view` (nominal hutang biaya; tanpa izin itu kuncinya tidak dikirim)."""
    actor = await require_permission(request, "vendor_biaya", "view")
    out = await evs.ambil(vendor_id)
    if await has_permission(actor, "expense_bill", "view"):
        from entity_scope import entity_ctx, resolve_list_scope
        q = resolve_list_scope("vendor_bills", {"supplier_id": vendor_id}, await entity_ctx(request), None)
        out["per_pt"] = await evs.hutang_biaya_per_pt(vk.saring_tagihan(q, (vk.BIAYA,)))
    return out


@router.patch("/expense-vendors/{vendor_id}")
async def update_expense_vendor(vendor_id: str, payload: Dict[str, Any], request: Request,
                                dilihat: Optional[Dict[str, Any]] = Depends(simpan_usang.penanda)) -> Dict[str, Any]:
    actor = await require_permission(request, "vendor_biaya", "update")
    data = dict((payload.get("data") if isinstance(payload.get("data"), dict) else payload) or {})
    # G4-C R1 (T2a) — `status`: "active" = aktifkan kembali (`update`); "inactive" = menonaktifkan, izin SENSITIF
    # `vendor_biaya.delete` (sama dengan DELETE) — dulu PATCH melewatinya.
    if "status" in data:
        st = str(data.get("status") or "").strip()
        if st not in ("active", "inactive"):
            raise HTTPException(status_code=400, detail="Status pemasok harus aktif atau nonaktif.")
        if st == "inactive" and not await has_permission(actor, "vendor_biaya", "delete"):
            raise HTTPException(status_code=403, detail=("Anda belum punya akses untuk menonaktifkan pemasok non-produk. "
                                                         "Minta Admin menambahkan akses 'Pemasok Non-produk & Tagihan "
                                                         "Biaya' (hapus/nonaktifkan)."))
        data["status"] = st
    return await evs.ubah(vendor_id, data, actor, dilihat)


@router.delete("/expense-vendors/{vendor_id}")
async def deactivate_expense_vendor(vendor_id: str, request: Request) -> Dict[str, Any]:
    """Nonaktifkan pemasok non-produk (tagihan baru ke pemasok ini ditolak; tagihan yang ada tetap bisa dibayar)."""
    actor = await require_permission(request, "vendor_biaya", "delete")
    return await evs.ubah(vendor_id, {"status": "inactive"}, actor)


async def _pemasok(supplier_id: str) -> Dict[str, Any]:
    sup = await db.suppliers.find_one({"id": supplier_id}, {"_id": 0})
    if not sup:
        raise HTTPException(status_code=404, detail="Pemasok tidak ditemukan.")
    return sup


@router.get("/suppliers/{supplier_id}/vendor-kind/preview")
async def preview_vendor_kind(supplier_id: str, request: Request, to: str = "") -> Dict[str, Any]:
    """Pratinjau ubah jenis satu pemasok: penahan dan jumlah tagihan terbuka (tetap di akun hutangnya semula)."""
    actor = await require_permission(request, "supplier", "update")
    if not await has_permission(actor, "vendor_biaya", "update"):
        raise HTTPException(status_code=403, detail=_TOLAK_UBAH_JENIS)
    sup = await _pemasok(supplier_id)
    return await evs.pratinjau_ubah_jenis(sup, to or (vk.PRODUK if vk.non_produk(sup) else vk.NON_PRODUK))


@router.post("/suppliers/{supplier_id}/vendor-kind")
async def change_vendor_kind(supplier_id: str, payload: VendorKindIn, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "supplier", "update")
    if not await has_permission(actor, "vendor_biaya", "update"):
        raise HTTPException(status_code=403, detail=_TOLAK_UBAH_JENIS)
    sup = await _pemasok(supplier_id)
    if payload.vendor_kind not in vk.JENIS:
        raise HTTPException(status_code=400, detail="Jenis pemasok harus Produk atau Non-produk.")
    return await evs.ubah_jenis(sup, payload.vendor_kind, payload.reason, actor)
