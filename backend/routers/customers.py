"""Customers router: CRUD + addresses + CRM-lite (KN_17).

PLG-T4 — buat/ubah pelanggan lewat SATU PINTU `services/customer_write_service` (handler di sini tipis): izin, PT, dan
pemetaan kunci terlarang PATCH ke galat berkalimat; aturan bisnis di pintu."""
from typing import Any, Dict
from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from pydantic import ValidationError
from db import db
from dependencies import require_permission, has_permission, audit
from core_utils import safe_doc, DEFAULT_ENTITY_ID
from schemas import CustomerCreate, CustomerPatch, GenericPatch
from services.customer_service import enrich_banyak, enrich_customer, scope_query
from entity_scope import assert_write_entity, entity_ctx, resolve_list_scope
from pagination import (is_paged, get_page_params, build_search, merge_query, fetch_page, envelope, paginate_list,
                        window_headers, window_meta)
from request_context import active_entity_or

router = APIRouter(prefix="/api")

#: Kolom yang dicari kotak cari pelanggan (daftar CRM dan pemilih pelanggan).
KOLOM_CARI = ["name", "code", "pic_name", "city", "phone", "email"]

#: PLG-T4 — kunci PATCH yang punya jalur sendiri / sudah tidak dipakai → galat berkalimat (bukan 422 skema).
_KUNCI_PINDAH_SALES = ("entity_id", "assigned_sales_id", "assigned_sales_name", "sales_pic")
_KUNCI_ALAMAT = ("addresses",)   # G2-A — kota & wilayah = domisili, diubah di sini; alamat kirim lewat daftar alamat
_KUNCI_USANG = ("type", "customer_group_id", "allocation_policy", "credit_limit")


def _patch_bertipe(data: Dict[str, Any]) -> CustomerPatch:
    """Isian `data` PATCH → `CustomerPatch`. Kunci PT/sales → 400 `LEWAT_PINDAH_SALES`; daftar alamat → 400
    `LEWAT_ALAMAT`; isian usang → 400 `FIELD_USANG`; isian tak dikenal/nilai tak sah → 422."""
    from services.customer_write_service import PESAN_PINDAH
    for k in data:
        if k in _KUNCI_PINDAH_SALES:
            raise HTTPException(status_code=400, detail={"code": "LEWAT_PINDAH_SALES", "message": PESAN_PINDAH})
        if k in _KUNCI_ALAMAT:
            raise HTTPException(status_code=400, detail={"code": "LEWAT_ALAMAT",
                                                         "message": "Ubah alamat lewat daftar alamat pelanggan."})
        if k in _KUNCI_USANG:
            raise HTTPException(status_code=400, detail={"code": "FIELD_USANG", "message": f"Isian {k} tidak dipakai lagi."})
    try:
        return CustomerPatch.model_validate(data)
    except ValidationError as exc:
        raise RequestValidationError([{**e, "loc": ("body", "data", *e["loc"])}
                                      for e in exc.errors(include_url=False, include_context=False)]) from None


@router.get("/customers")
async def list_customers(request: Request, response: Response, entity_id: str = None,
                         segment: str = None, credit_status: str = None,
                         assigned_sales_id: str = None, with_credit: bool = True, for_order: bool = False,
                         status: str = None, ids: str = None) -> Any:
    actor = await require_permission(request, "customer", "view")
    ctx = await entity_ctx(request)
    base: Dict[str, Any] = {}
    if segment:
        base["segment"] = segment
    if assigned_sales_id:
        base["assigned_sales_id"] = assigned_sales_id
    # PLG-T11 — status: pemilih pesanan hanya toko yang boleh dipakai (bukan nonaktif/digabung); daftar bawaan
    # menyembunyikan `merged`; `?status=` menampilkan status itu saja (`blocked` lama dianggap aktif).
    if for_order:
        base["status"] = {"$nin": ["inactive", "merged"]}
    elif status == "active":
        base["status"] = {"$nin": ["inactive", "merged"]}
    elif status:
        base["status"] = status
    else:
        base["status"] = {"$ne": "merged"}
    if ids:   # G5-D — toko tertentu saja (pelanggan sesi POS, tautan), dalam cakupan yang sama
        base["id"] = {"$in": [i for i in ids.split(",") if i.strip()][:200]}
    base = resolve_list_scope("customers", base, ctx, entity_id)  # entity isolation
    query = scope_query(actor, base)  # row-level: sales -> own customers (+ walk-in PT)
    if for_order:
        # Pemilih pelanggan untuk membuat pesanan (POS / OD / harga khusus / sampel): field ringkas, tanpa kredit.
        # UAT 24 Okt (P14) — dulu sales mendapat SEMUA pelanggan PT di sini (commit b9135ff, menambal data
        # pelanggan tanpa sales) sehingga aturan pemilik E8.10 "sales hanya pelanggannya" bocor. Kini ikut
        # cakupan baris yang sama dengan daftar CRM; pelanggan tanpa sales masuk antrean Admin Sales.
        kolom = {"_id": 0, "id": 1, "name": 1, "code": 1, "city": 1, "phone": 1, "entity_id": 1,
                 "assigned_sales_id": 1, "sales_team": 1, "segment": 1, "addresses": 1, "status": 1, "shared_walk_in": 1,
                 # TX-T1 — checkout: "Selalu minta faktur pajak" mencentang permintaan
                 "tax_profile.always_tax_invoice": 1}
        if is_paged(request):   # G5-D — pemilih pelanggan mencari di server, per halaman
            page, page_size, q, _sort = get_page_params(request)
            if q:
                query = merge_query(query, build_search(q, KOLOM_CARI))
            items = await (db.customers.find(query, kolom).sort([("name", 1), ("id", 1)])
                           .skip((page - 1) * page_size).limit(page_size).to_list(page_size))
            return envelope(items, await db.customers.count_documents(query), page, page_size)
        rows = await db.customers.find(query, kolom).sort("name", 1).limit(3000).to_list(3000)
        total = len(rows) if len(rows) < 3000 else await db.customers.count_documents(query)
        response.headers.update(window_headers(window_meta(total, len(rows), 0, 3000)))
        return rows

    if is_paged(request):
        page, page_size, q, _sort = get_page_params(request)
        if q:
            query = merge_query(query, build_search(q, KOLOM_CARI))
        # credit_status memfilter SETELAH enrichment → tak bisa paginasi murni di DB;
        # ambil superset (bounded) lalu paginasi in-memory agar total akurat.
        if with_credit and credit_status:
            rows = [c async for c in db.customers.find(query, {"_id": 0}).sort("created_at", -1)]   # G5-D — semua (dulu 2.000)
            enriched = [c for c in await enrich_banyak(rows) if c.get("credit", {}).get("status") == credit_status]
            return paginate_list(enriched, page, page_size)
        items, total = await fetch_page(db.customers, query, page, page_size, sort_field="created_at", sort_dir=-1)
        if with_credit:
            items = await enrich_banyak(items)
        else:
            items = [safe_doc(c) for c in items]
        return envelope(items, total, page, page_size)

    # G5-D — tanpa halaman hanya 500 pertama, dan pemanggil diberi tahu (kepala X-Total-Count / X-Truncated).
    rows = await db.customers.find(query, {"_id": 0}).sort("created_at", -1).limit(500).to_list(500)
    total = len(rows) if len(rows) < 500 else await db.customers.count_documents(query)
    response.headers.update(window_headers(window_meta(total, len(rows), 0, 500)))
    if with_credit:
        return [c for c in await enrich_banyak(rows) if not credit_status or c.get("credit", {}).get("status") == credit_status]
    return [safe_doc(c) for c in rows]


@router.post("/customers")
async def create_customer(payload: CustomerCreate, request: Request) -> Dict[str, Any]:
    """PLG-T4 — pemanggil pintu `customer_write_service.create_customer(sumber="form")`."""
    from services import customer_write_service as cws
    actor = await require_permission(request, "customer", "create")
    ctx = await entity_ctx(request)
    if payload.entity_id and not ctx.can_access(payload.entity_id):   # KN-E51 — PT yang tidak berhak
        raise HTTPException(status_code=403, detail="Tidak berwenang membuat pelanggan di badan usaha ini.")
    # FASE E-1 (E1.10) — pelanggan milik PT PEMBUATNYA (bukan jatuh ke PT bawaan); mode "Semua Entitas" wajib memilih.
    ent = payload.entity_id or active_entity_or(DEFAULT_ENTITY_ID)
    if ent == "all":
        ent = assert_write_entity(ctx, "membuat pelanggan")
    customer = await cws.create_customer(payload.model_dump(exclude={"alasan_kembar", "entity_id", "credit_limit"}),
                                         actor, entity_id=ent, sumber="form", alasan_kembar=payload.alasan_kembar)
    peringatan = customer.pop("tax_data_warnings", [])
    out = await enrich_customer(customer, with_credit=True)
    if float(payload.credit_limit or 0) > 0:
        out["credit_profile_request"] = await _usulan_plafon(customer, float(payload.credit_limit), actor)
    out["tax_data_warnings"] = peringatan   # TX-T1 — bentuk NPWP/NIK yang menyimpang (tidak menolak simpan)
    return out


async def _usulan_plafon(customer: Dict[str, Any], plafon: float, actor: Dict[str, Any]) -> Dict[str, Any]:
    """CR-T1 — plafon yang diisi saat pelanggan dibuat menjadi pengajuan `diajukan` (PT = PT pelanggan) atas nama
    pembuat, alasan "Plafon diusulkan saat pelanggan dibuat". Pengajuan yang tidak sah (mis. melebihi batas atas) tidak
    menggagalkan pembuatan pelanggan: jawabannya memuat `error` supaya layar bisa menyebutnya."""
    from services import credit_profile_service as cps
    if not await has_permission(actor, "credit_profile", "update"):
        return {"error": ("Plafon usulan tidak diajukan: Anda belum punya akses untuk mengajukan perubahan kredit. "
                          "Minta Admin menambahkan akses 'Uang Masuk, Piutang & Faktur Pajak'.")}
    try:
        return await cps.submit(customer, customer.get("entity_id") or "",
                                {"limit_mode": cps.MODE_KHUSUS, "credit_limit": round(plafon, 2)},
                                cps.ALASAN_DARI_BUAT, "", actor)
    except HTTPException as exc:
        return {"error": exc.detail}


@router.patch("/customers/{customer_id}")
async def update_customer(customer_id: str, payload: GenericPatch, request: Request) -> Dict[str, Any]:
    """PLG-T4 — pemanggil pintu `customer_write_service.update_customer` dengan isian bertipe (`CustomerPatch`).

    PT & sales pindah lewat `POST /customers/{id}/reassign` (pintu kepemilikan, titipan lama ikut aturan PT lama);
    alamat lewat `…/addresses`; plafon & blokir kredit lewat pengajuan perubahan kredit (CR-T1)."""
    from services import customer_write_service as cws
    actor = await require_permission(request, "customer", "update")
    customer = await cws.update_customer(customer_id, _patch_bertipe(payload.data), actor)
    peringatan = customer.pop("tax_data_warnings", [])
    out = await enrich_customer(customer, with_credit=True)
    out["tax_data_warnings"] = peringatan   # TX-T1 — bentuk NPWP/NIK yang menyimpang (tidak menolak simpan)
    return out


PESAN_JALUR_LAMA = "Plafon dan blokir kredit diubah lewat pengajuan perubahan kredit."


@router.put("/customers/{customer_id}/credit")
async def update_customer_credit(customer_id: str, request: Request) -> Dict[str, Any]:
    """CR-T1 (D8) — jalur sementara PK-45 dimatikan: plafon dan blokir kredit diubah lewat pengajuan perubahan kredit
    (`POST /api/customers/{id}/credit-profile-requests`). Pemanggil lama mendapat 410 berkalimat."""
    await require_permission(request, "customer", "view")
    raise HTTPException(status_code=410, detail=PESAN_JALUR_LAMA)


async def _merge_pair(customer_id: str, source_id: str, request: Request):
    from entity_scope import guard_doc
    from services.customer_service import UBAH, can_access_customer
    actor = await require_permission(request, "customer", "delete")
    docs = []
    for cid in (source_id, customer_id):
        doc = safe_doc(await db.customers.find_one({"id": cid}, {"_id": 0}))
        await guard_doc(request, "customers", doc, not_found=f"Customer {cid} tidak ditemukan")
        if not await can_access_customer(actor, doc, untuk=UBAH):   # PLG-T12 — tulis di PT pengelola kedua toko
            raise HTTPException(status_code=403, detail="Customer ini bukan milik Anda")
        docs.append(doc)
    return actor, docs[0], docs[1]


@router.get("/customers/{customer_id}/merge-preview")
async def merge_customer_preview(customer_id: str, source_id: str, request: Request) -> Dict[str, Any]:
    """P18 MASTER-05 — jumlah dokumen yang akan dipindah dari pelanggan duplikat (sumber)."""
    from services import customer_merge_service as cms
    _, src, tgt = await _merge_pair(customer_id, source_id, request)
    try:
        return await cms.preview(src, tgt)
    except cms.MergeError as e:
        raise HTTPException(status_code=e.status, detail=str(e))


@router.post("/customers/{customer_id}/merge")
async def merge_customer(customer_id: str, payload: GenericPatch, request: Request) -> Dict[str, Any]:
    """P18 MASTER-05 / COMM-01 — gabung pelanggan duplikat `data.source_id` ke pelanggan ini."""
    from services import customer_merge_service as cms
    source_id = str(payload.data.get("source_id") or "")
    reason = str(payload.data.get("reason") or "").strip()
    if len(reason) < 5:
        raise HTTPException(status_code=400, detail="Alasan penggabungan wajib (min. 5 karakter).")
    actor, src, tgt = await _merge_pair(customer_id, source_id, request)
    try:
        res = await cms.merge(src, tgt, actor=actor["name"], reason=reason)
    except cms.MergeError as e:
        raise HTTPException(status_code=e.status, detail=str(e))
    await audit(actor["name"], "customer_merged", "customer", customer_id,
                {"source_id": source_id, "moved": res["moved"], "titipan": res["titipan"]},
                before={"source": src.get("name")}, reason=reason)
    return res
