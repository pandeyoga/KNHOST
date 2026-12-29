"""FB-02 router — Modul Logistik (pengiriman: ekspedisi / armada sendiri, foto muat & POD, posisi).

RBAC modul `logistics`: view (lihat), manage (buat/ubah/hapus — gudang, admin, manajer),
update (foto, posisi, tahapan — termasuk peran `driver`).
"""
from typing import Any, Dict, List, Optional
from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import Response

from dependencies import require_permission, audit
from db import db
from pagination import envelope, get_page_params, is_paged
from entity_scope import entity_ctx, pastikan_akses, resolve_scope_ids
from services.lingkup_gudang import gudang_dilihat, lingkup_gudang
from schemas_logistics import (DeliveryCreateIn, DeliveryUpdateIn, MyRouteIn, PickupHandoverIn, PositionIn,
                               TransitionIn, VehicleIn, VehicleStatusIn, VehicleUpdateIn)
from services import logistics_service as lg
from services import fleet_service as fleet
from services import trip_service as trips
from services import simpan_usang, tugas_sopir
from pydantic import BaseModel, Field
from services.data_scope import own_scoped, owns_now   # PR-T4 — cakupan data peran

router = APIRouter(prefix="/api/logistics", tags=["logistics"])


async def _guard(delivery_id: str, ctx) -> Dict[str, Any]:
    doc = await lg.get_delivery(delivery_id)
    if not doc:
        raise HTTPException(status_code=404, detail="Pengiriman tidak ditemukan.")
    from entity_scope import pastikan_akses   # G3-A — pengiriman PT lain dari gudangnya
    await pastikan_akses(doc, lg.COLL, ctx)
    from services import location_scope   # FIX-1 (B3a SCP-2) — pagar lokasi lewat gudang surat jalan
    await location_scope.assert_delivery(ctx.user, doc)
    return doc


async def _cakupan(coll: str, ctx, entity_id: Optional[str]) -> Dict[str, Any]:
    from entity_scope import cakupan_daftar   # G3-A — orang gudang: semua PT di gudangnya
    if coll == "shipments" and await tugas_sopir.hanya_tugasnya(ctx.user):
        return {"id": "__none__"}
    dasar = await cakupan_daftar(coll, {}, ctx, entity_id)
    # G4-A — ringkasan, dasbor, dan riwayat menghitung kiriman yang sama dengan daftarnya
    return await tugas_sopir.saring_milik(dasar, ctx.user, entity_id) if coll == lg.COLL else dasar


def _pt_sopir(ctx, entity_id: Optional[str]) -> Any:
    """PT penyaring daftar sopir; "" = semua PT (orang gudang memilih sopir untuk surat jalan PT mana pun). T-41 — peran per PT di
    menu gudang: sopir PT penugasannya."""
    return entity_id or ("" if ctx.gudang_semua_pt else list(ctx.allowed_entity_ids) if ctx.lintas_pt_gudang else ctx.active_entity_id)


def _boleh_diurus(doc: Dict[str, Any], actor: Dict[str, Any]) -> bool:
    return not own_scoped(actor) or owns_now(actor, doc.get("driver_user_id"))


async def _balas(doc: Dict[str, Any], actor: Dict[str, Any]) -> Dict[str, Any]:
    """Satu pengiriman seperti yang boleh dibaca akun ini. Pintu baca dan semua pintu tulis menjawab lewat sini, jadi yang
    disembunyikan saat dibuka tidak ikut di jawaban sesudah disimpan (`verify_scope_guard`)."""
    from services import ongkir_service
    isi, = await tugas_sopir.tanpa_biaya([doc], actor)
    return {**lg.redact_for(isi, await lg.boleh_lihat_kode_ambil(actor)), "boleh_diurus": _boleh_diurus(doc, actor),
            "bisa_catat_ongkir": ongkir_service.bisa_dicatat(doc)}


def _guard_driver_write(doc: Dict[str, Any], actor: Dict[str, Any]) -> None:
    """P1-1 — sopir hanya boleh MENULIS (foto/posisi/tahapan/serah terima) pada pengiriman yang ditugaskan padanya.
    Melihat daftar & detail tetap seluas entitas (keputusan pemilik 2026-09-02), kecuali pengaturan
    `logistik.sopir_hanya_tugasnya` dinyalakan (`services/tugas_sopir.py`).
    PR-T4 — "sopir" = cakupan data peran bukan "semua" (bawaan Sopir: milik sendiri); pengemudi di luar `owner_ids`."""
    if not _boleh_diurus(doc, actor):
        raise HTTPException(status_code=403, detail="Pengiriman ini bukan tugas Anda — hanya sopir yang ditugaskan yang boleh mengubahnya.")


@router.get("/meta")
async def logistics_meta(request: Request) -> Dict[str, Any]:
    await require_permission(request, "logistics", "view")
    return lg.meta()


@router.get("/summary")
async def logistics_summary(request: Request, entity_id: Optional[str] = Query(None)) -> Dict[str, Any]:
    await require_permission(request, "logistics", "view")
    ctx = await entity_ctx(request)
    return await lg.summary(await _cakupan(lg.COLL, ctx, entity_id))


@router.get("/dashboard")
async def logistics_dashboard(request: Request, entity_id: Optional[str] = Query(None)) -> Dict[str, Any]:
    """Dasbor Pengiriman: KPI, visual status/moda, antrean aksi cepat, armada, riwayat singkat."""
    actor = await require_permission(request, "logistics", "view")
    ctx = await entity_ctx(request)
    data = await lg.dashboard(await _cakupan(lg.COLL, ctx, entity_id), await _cakupan("shipments", ctx, entity_id),
                              _pt_sopir(ctx, entity_id), armada=await _cakupan(fleet.COLL, ctx, entity_id))
    boleh = await lg.boleh_lihat_kode_ambil(actor)   # G2-C1 Fase 0 (W2) — izin, bukan nama peran
    data["active"] = [{**lg.redact_for(r, boleh), "boleh_diurus": _boleh_diurus(r, actor)}
                      for r in await tugas_sopir.tanpa_biaya(data["active"], actor)]
    data["recent"] = await tugas_sopir.tanpa_biaya(data["recent"], actor)
    return data


@router.get("/history")
async def logistics_history(request: Request, entity_id: Optional[str] = Query(None),
                            date_from: str = Query(""), date_to: str = Query(""), mode: str = Query(""),
                            status: str = Query(""), q: str = Query(""),
                            page: int = Query(1, ge=1), size: int = Query(25, ge=1, le=200)) -> Dict[str, Any]:
    actor = await require_permission(request, "logistics", "view")
    ctx = await entity_ctx(request)
    data = await lg.history(await _cakupan(lg.COLL, ctx, entity_id), date_from, date_to, mode, status, q, page, size)
    if await tugas_sopir.pengantar(actor):
        data["stats"].pop("shipping_cost_total", None)
    return {**data, "rows": await tugas_sopir.tanpa_biaya(data["rows"], actor)}


# ─── Armada internal ──────────────────────────────────────────────────────────
@router.get("/fleet/availability")
async def fleet_availability(request: Request, entity_id: Optional[str] = Query(None)) -> Dict[str, Any]:
    await require_permission(request, "logistics", "view")
    ctx = await entity_ctx(request)
    return await fleet.availability(await _cakupan(fleet.COLL, ctx, entity_id), _pt_sopir(ctx, entity_id), await _cakupan("vehicles", ctx, entity_id))


@router.get("/fleet/vehicles")
async def list_vehicles(request: Request, entity_id: Optional[str] = Query(None), limit: int = Query(500),
                        skip: int = Query(0)) -> Any:
    """FIX-7 (B3b LST-01) — `skip`/`limit` (bawaan & maks 500 = batas lama) + header `X-Total-Count`/`X-Truncated`."""
    await require_permission(request, "logistics", "view")
    ctx = await entity_ctx(request)
    from pagination import clamp_limit, window_meta, window_headers
    lim, sk = clamp_limit(limit, 500, 500), clamp_limit(skip, 0, 10 ** 7, minimum=0)
    scope = await _cakupan(fleet.COLL, ctx, entity_id)
    rows = await fleet.list_vehicles(scope, skip=sk, limit=lim)
    total = await db[fleet.COLL].count_documents(scope)
    from fastapi.encoders import jsonable_encoder
    from starlette.responses import JSONResponse
    return JSONResponse(jsonable_encoder(rows), headers=window_headers(window_meta(total, len(rows), sk, lim)))


@router.post("/fleet/vehicles")
async def create_vehicle(payload: VehicleIn, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "logistics", "manage")
    ctx = await entity_ctx(request)
    try:
        from services.lingkup_gudang import pt_isian   # G3-A — kendaraan milik satu PT
        ent = pt_isian(ctx, payload.entity_id, "Pilih dulu kendaraan ini milik PT mana.") if ctx.lintas_pt_gudang \
            else ctx.active_entity_id
        doc = await fleet.create_vehicle(payload.model_dump(), actor["name"], ent)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    await audit(actor["name"], "fleet_vehicle_create", fleet.COLL, doc["id"], {"plate": doc["plate"]})
    return doc


@router.patch("/fleet/vehicles/{vehicle_id}")
async def update_vehicle(vehicle_id: str, payload: VehicleUpdateIn, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "logistics", "manage")
    ctx = await entity_ctx(request)
    cur = await db.fleet_vehicles.find_one({"id": vehicle_id}, {"_id": 0})
    if not cur:
        raise HTTPException(status_code=404, detail="Kendaraan tidak ditemukan.")
    await pastikan_akses(cur, fleet.COLL, ctx)
    try:
        doc = await fleet.update_vehicle(vehicle_id, payload.model_dump(exclude_unset=True), actor["name"])
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    await audit(actor["name"], "fleet_vehicle_update", fleet.COLL, vehicle_id, payload.model_dump(exclude_unset=True))
    return doc


@router.post("/fleet/vehicles/{vehicle_id}/status")
async def set_vehicle_status(vehicle_id: str, payload: VehicleStatusIn, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "logistics", "manage")
    ctx = await entity_ctx(request)
    cur = await db.fleet_vehicles.find_one({"id": vehicle_id}, {"_id": 0})
    if not cur:
        raise HTTPException(status_code=404, detail="Kendaraan tidak ditemukan.")
    await pastikan_akses(cur, fleet.COLL, ctx)
    try:
        doc = await fleet.set_vehicle_status(vehicle_id, payload.status, payload.note, actor["name"])
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    await audit(actor["name"], "fleet_vehicle_status", fleet.COLL, vehicle_id, {"status": payload.status}, reason=payload.note)
    return doc


class KirimanIn(BaseModel):
    order_id: str
    rencana_id: str = ""
    perjalanan_id: str = ""      # cek siap untuk satu truk: roll di daftar truk itu saja


class TripOrdersIn(BaseModel):
    """`kiriman` = hanya kiriman yang dipilih di papan Rencana kirim; kosong = semua kiriman pesanannya."""
    order_ids: List[str] = Field(default_factory=list, max_length=200)
    kiriman: List[KirimanIn] = Field(default_factory=list, max_length=200)


def _scope_ids(ctx) -> List[str]:
    return ctx.allowed_entity_ids if ctx.view_all else [ctx.active_entity_id]


async def _pilihan(payload: TripOrdersIn, request: Request) -> tuple:
    """(pesanan, PT, gudang, kiriman) untuk daftar ambil dan cek siap. Papan Rencana kirim boleh memuat kiriman semua PT akun
    ini, jadi pilihannya diperiksa terhadap PT penugasannya; pilihan per pesanan tetap terhadap PT aktif."""
    ctx = await entity_ctx(request)
    kiriman = [k.model_dump() for k in payload.kiriman]
    return ([k["order_id"] for k in kiriman] or payload.order_ids, ctx.allowed_entity_ids if kiriman else _scope_ids(ctx),
            await lingkup_gudang(ctx), kiriman or None)


@router.get("/trip/candidates")
async def trip_candidates(request: Request) -> List[Dict[str, Any]]:
    await require_permission(request, "logistics", "manage")
    ctx = await entity_ctx(request)
    return await trips.trip_candidates(resolve_scope_ids(ctx), gudang_dilihat(ctx))


@router.post("/trip/picking-list")
async def picking_list(payload: TripOrdersIn, request: Request) -> Dict[str, Any]:
    await require_permission(request, "logistics", "manage")
    return await trips.picking_list(*await _pilihan(payload, request))


@router.post("/trip/picking-list/cetak")
async def cetak_picking_list(payload: TripOrdersIn, request: Request):
    """G4-A — lembar daftar ambil gabungan (tanpa harga) untuk dibawa ke rak."""
    await require_permission(request, "logistics", "manage")
    await require_permission(request, "document", "print")
    from services import pdf_service
    daftar = await trips.picking_list(*await _pilihan(payload, request))
    isi, tipe = await pdf_service.cetak_lepas(trips.dokumen_ambil(daftar), [o["entity_id"] for o in daftar["orders"]])
    return Response(content=isi, media_type=tipe, headers={"Content-Disposition": 'inline; filename="daftar-ambil.pdf"'})


@router.post("/trip/check")
async def trip_check(payload: TripOrdersIn, request: Request) -> Dict[str, Any]:
    await require_permission(request, "logistics", "manage")
    return await trips.trip_check(*await _pilihan(payload, request))


@router.get("/deliveries/{delivery_id}/manifest")
async def delivery_manifest(delivery_id: str, request: Request) -> Dict[str, Any]:
    await require_permission(request, "logistics", "view")
    return await trips.manifest(await _guard(delivery_id, await entity_ctx(request)))


@router.get("/shipments/unassigned")
async def unassigned_shipments(request: Request, entity_id: Optional[str] = Query(None), sertakan: str = Query("")) -> Any:
    """`?page=&page_size=&q=` → satu halaman; `sertakan` = id surat jalan yang selalu ikut di halaman pertama. Tanpa `page` = semuanya."""
    await require_permission(request, "logistics", "manage")
    ctx = await entity_ctx(request)
    cakupan = await _cakupan("shipments", ctx, entity_id)
    if not is_paged(request):
        return await lg.unassigned_shipments(cakupan)
    page, page_size, cari, _sort = get_page_params(request)
    items, total = await lg.halaman_belum_diangkut(cakupan, cari=cari, page=page, page_size=page_size, sertakan=sertakan)
    return envelope(items, total, page, page_size)


@router.get("/drivers")
async def list_drivers(request: Request, entity_id: Optional[str] = Query(None)) -> List[Dict[str, Any]]:
    """Daftar akun sopir (peran `driver`) untuk ditugaskan ke pengiriman."""
    await require_permission(request, "logistics", "manage")
    ctx = await entity_ctx(request)
    return await fleet.daftar_sopir(await _cakupan(lg.COLL, ctx, entity_id), _pt_sopir(ctx, entity_id))


@router.post("/my-route")
async def set_my_route(payload: MyRouteIn, request: Request) -> Dict[str, Any]:
    """Sopir menyusun urutan tujuan pengiriman miliknya (route_order)."""
    actor = await require_permission(request, "logistics", "update")
    n = await lg.set_my_route(payload.ids, actor.get("id", ""))
    if n == 0:
        raise HTTPException(status_code=400, detail="Tidak ada pengiriman milik Anda dalam daftar.")
    await audit(actor["name"], "logistics_route", lg.COLL, "-", {"ids": payload.ids})
    return {"updated": n}


@router.get("/deliveries")
async def list_deliveries(request: Request, entity_id: Optional[str] = Query(None),
                          status: str = Query(""), q: str = Query(""), mode: str = Query(""),
                          order_id: str = Query(""), mine: bool = Query(False),
                          active_only: bool = Query(False), limit: int = Query(lg.LIST_DEFAULT),
                          skip: int = Query(0)) -> Any:
    """FIX-7 (B3b LST-01/08) — `skip`/`limit` (bawaan & maks 1.000 = batas lama) + jumlah sungguhan di header
    `X-Total-Count`/`X-Truncated`; cari `q` di server (dulu disaring sesudah dipotong 1.000). Array tetap (kompatibel)."""
    actor = await require_permission(request, "logistics", "view")
    ctx = await entity_ctx(request)
    # FIX-1 (K-B1-02, B3a SCP-2) — pengiriman per GEDUNG (gudang surat jalan) dalam lokasi kerja, lintas PT yang
    # ditugaskan (sopir melihat tugasnya di semua PT; PT = label + saringan `entity_id`). Dulu PT aktif tanpa lokasi.
    from entity_scope import resolve_work_scope
    from services import location_scope
    scope = await resolve_work_scope(lg.COLL, {}, ctx, entity_id)
    loc = await location_scope.delivery_clause((await location_scope.view_for(ctx)).get("ids"))
    if loc:
        scope = {"$and": [scope, loc]}
    from services import pemilik_dokumen   # G1-C — satu aturan pemilik dengan unduhannya
    scope = await pemilik_dokumen.saring(lg.COLL, scope, actor)
    scope = await tugas_sopir.saring_milik(scope, actor, entity_id)   # G4-A — kiriman yang ditugaskan kepadanya, PT mana pun
    from pagination import clamp_limit, window_meta, window_headers
    lim = clamp_limit(limit, lg.LIST_DEFAULT, lg.LIST_MAX)
    sk = clamp_limit(skip, 0, 10 ** 7, minimum=0)
    driver = actor.get("id") if mine else ""
    rows = await lg.list_deliveries(scope, status, q, order_id, driver_user_id=driver, mode=mode,
                                    active_only=active_only, skip=sk, limit=lim)
    total = await lg.count_deliveries(scope, status, q, order_id, driver_user_id=driver, mode=mode,
                                      active_only=active_only)
    from services.work_labels import label_rows
    from fastapi.encoders import jsonable_encoder
    from starlette.responses import JSONResponse
    boleh = await lg.boleh_lihat_kode_ambil(actor)
    out = [lg.redact_for(r, boleh) for r in await label_rows(await tugas_sopir.tanpa_biaya(rows, actor), kinds=False)]
    return JSONResponse(jsonable_encoder(out), headers=window_headers(window_meta(total, len(out), sk, lim)))


@router.post("/deliveries")
async def create_delivery(payload: DeliveryCreateIn, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "logistics", "manage")
    ctx = await entity_ctx(request)
    pt = ctx.active_entity_id
    if ctx.lintas_pt_gudang:   # G3-A — PT dari surat jalannya, gudangnya wajib tempat kerja petugas
        from services.lingkup_gudang import pt_tunggal, wajib_di_gudang
        sjs = await db.shipments.find({"id": {"$in": payload.shipment_ids}},
                                      {"_id": 0, "entity_id": 1, "warehouse_id": 1}).to_list(None)
        for w in {s.get("warehouse_id") for s in sjs}:
            await wajib_di_gudang(ctx, w, "mengirim barang dari gudang ini")
        pt = pt_tunggal(sjs, "entity_id")
        if sjs and not pt:
            raise HTTPException(status_code=400, detail=(
                "Surat jalan yang dipilih milik lebih dari satu PT. Buat satu pengiriman per PT; mobilnya boleh sama."))
        pt = pt or ctx.active_entity_id
    try:
        doc = await lg.create_delivery(payload.model_dump(), actor, pt, armada_bersama=ctx.gudang_semua_pt)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    await audit(actor["name"], "logistics_create", lg.COLL, doc["id"],
                {"number": doc["number"], "shipments": doc["shipment_nos"], "mode": doc["mode"]})
    return await _balas(doc, actor)


@router.get("/deliveries/{delivery_id}")
async def get_delivery(delivery_id: str, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "logistics", "view")
    ctx = await entity_ctx(request)
    return await _balas(await _guard(delivery_id, ctx), actor)


@router.post("/deliveries/{delivery_id}/pickup-handover")
async def pickup_handover(delivery_id: str, payload: PickupHandoverIn, request: Request) -> Dict[str, Any]:
    """Serah terima barang ke pelanggan yang ambil sendiri — WAJIB kode pickup cocok + nama/ID pengambil."""
    actor = await require_permission(request, "logistics", "update")
    ctx = await entity_ctx(request)
    before = await _guard(delivery_id, ctx)
    _guard_driver_write(before, actor)
    try:
        doc = await lg.pickup_handover(delivery_id, payload.model_dump(), actor["name"])
    except ValueError as e:
        await audit(actor["name"], "logistics_pickup_rejected", lg.COLL, delivery_id,
                    {"picker_name": payload.picker_name}, reason=str(e))
        raise HTTPException(status_code=400, detail=str(e))
    await audit(actor["name"], "logistics_pickup_handover", lg.COLL, delivery_id,
                {"from": before.get("status"), "picker_name": payload.picker_name, "picker_id_no": payload.picker_id_no})
    return await _balas(doc, actor)


@router.patch("/deliveries/{delivery_id}")
async def update_delivery(delivery_id: str, payload: DeliveryUpdateIn, request: Request,
                          dilihat: Optional[Dict[str, Any]] = Depends(simpan_usang.penanda)) -> Dict[str, Any]:
    actor = await require_permission(request, "logistics", "manage")
    ctx = await entity_ctx(request)
    before = await _guard(delivery_id, ctx)
    try:
        doc = await lg.update_delivery(delivery_id, payload.model_dump(exclude_unset=True), actor["name"], armada_bersama=ctx.gudang_semua_pt, dilihat=dilihat)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    await audit(actor["name"], "logistics_update", lg.COLL, delivery_id,   # hanya yang benar-benar berubah: "diubah siapa" dibaca dari sini
                {k: doc.get(k) for k in payload.model_dump(exclude_unset=True) if not simpan_usang.sama(before.get(k), doc.get(k))})
    return await _balas(doc, actor)


@router.post("/deliveries/{delivery_id}/photos")
async def upload_photo(delivery_id: str, request: Request, kind: str = Form("other"),
                       note: str = Form(""), file: UploadFile = File(...)) -> Dict[str, Any]:
    actor = await require_permission(request, "logistics", "update")
    ctx = await entity_ctx(request)
    _guard_driver_write(await _guard(delivery_id, ctx), actor)
    data = await file.read()
    try:
        photo = await lg.add_photo(delivery_id, kind, file.filename or "foto.jpg",
                                   file.content_type or "", data, note, actor["name"])
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    await audit(actor["name"], "logistics_photo", lg.COLL, delivery_id, {"kind": kind, "photo_id": photo["id"]})
    return photo


@router.get("/deliveries/{delivery_id}/photos/{photo_id}")
async def get_photo(delivery_id: str, photo_id: str, request: Request):
    await require_permission(request, "logistics", "view")
    ctx = await entity_ctx(request)
    await _guard(delivery_id, ctx)
    try:
        data, ct = await lg.get_photo_bytes(delivery_id, photo_id)
    except (ValueError, FileNotFoundError) as e:
        raise HTTPException(status_code=404, detail=str(e) or "Foto tidak ditemukan.")
    return Response(content=data, media_type=ct, headers={"Cache-Control": "private, max-age=300"})


@router.delete("/deliveries/{delivery_id}/photos/{photo_id}")
async def delete_photo(delivery_id: str, photo_id: str, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "logistics", "update")
    ctx = await entity_ctx(request)
    _guard_driver_write(await _guard(delivery_id, ctx), actor)
    try:
        res = await lg.delete_photo(delivery_id, photo_id, actor["name"])
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    await audit(actor["name"], "logistics_photo_delete", lg.COLL, delivery_id, {"photo_id": photo_id})
    return res


@router.post("/deliveries/{delivery_id}/positions")
async def add_position(delivery_id: str, payload: PositionIn, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "logistics", "update")
    ctx = await entity_ctx(request)
    _guard_driver_write(await _guard(delivery_id, ctx), actor)
    try:
        doc = await lg.add_position(delivery_id, payload.model_dump(), actor["name"])
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    await audit(actor["name"], "logistics_position", lg.COLL, delivery_id, {"location": payload.location})
    return await _balas(doc, actor)


@router.delete("/deliveries/{delivery_id}/positions/{pos_id}")
async def delete_position(delivery_id: str, pos_id: str, request: Request) -> Dict[str, Any]:
    """L-2 — hapus/koreksi posisi salah (manage)."""
    actor = await require_permission(request, "logistics", "manage")
    ctx = await entity_ctx(request)
    await _guard(delivery_id, ctx)
    try:
        res = await lg.delete_position(delivery_id, pos_id, actor["name"])
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    await audit(actor["name"], "logistics_position_delete", lg.COLL, delivery_id, {"pos_id": pos_id})
    return res


@router.post("/deliveries/{delivery_id}/transition")
async def transition(delivery_id: str, payload: TransitionIn, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "logistics", "update")
    ctx = await entity_ctx(request)
    before = await _guard(delivery_id, ctx)
    _guard_driver_write(before, actor)
    if payload.to == "prepared" and before.get("status") == "loaded":
        await require_permission(request, "logistics", "manage")   # P1-3: bongkar hanya gudang/manajer/admin
    try:
        doc = await lg.transition(delivery_id, payload.model_dump(), actor["name"])
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    await audit(actor["name"], "logistics_status", lg.COLL, delivery_id,
                {"from": before.get("status"), "to": payload.to}, reason=payload.reason or payload.note or "")
    return await _balas(doc, actor)
