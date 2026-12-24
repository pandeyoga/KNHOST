"""G4-A — logistik: papan Rencana kirim, perjalanan (satu truk, beberapa kiriman, boleh beberapa PT), surat jalan per armada,
pembatalan surat jalan, daftar ekspedisi, dan satu daftar kendaraan.

Lihat = izin `logistics.view`; menetapkan, menyusun, membatalkan = `logistics.manage`; menerbitkan surat jalan juga butuh
`wms.update` (izin yang sama dengan tombol Kirim di layar gudang).
"""
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import Response

from db import db
from dependencies import audit, require_permission
from entity_scope import cakupan_daftar, entity_ctx, pastikan_akses
from pagination import envelope, get_page_params
from schemas_kirim import AlasanIn, BerangkatIn, EkspedisiIn, PerjalananIn, TerbitSJIn, TetapkanIn
from services import (batal_sj, ekspedisi_service, jemput_retur, kendaraan_service, muat_truk, owner_scope, papan_kirim, perjalanan_service,
                      rencana_ubah, terbit_sj)
from services.lingkup_gudang import boleh_di_gudang, wajib_di_gudang

router = APIRouter(prefix="/api/logistics", tags=["logistics"])


# ── pagar ───────────────────────────────────────────────────────────────────────────────────────────────────────────
async def _pesanan(order_id: str, request: Request) -> Dict[str, Any]:
    order = await db.sales_orders.find_one({"id": order_id}, {"_id": 0})
    if not order:
        raise HTTPException(status_code=404, detail="Pesanan tidak ditemukan.")
    await owner_scope.pagari(order, "sales_orders", await entity_ctx(request))
    return order


async def _pesanan_saya(request: Request) -> Optional[List[str]]:
    """Akun bercakupan "milik saya" (sales) hanya melihat kiriman pesanannya; None = tidak dibatasi."""
    from services.data_scope import own_scoped
    actor = (await entity_ctx(request)).user
    return await owner_scope.pesanan_saya(actor) if own_scoped(actor) else None


async def _perjalanan(perjalanan_id: str, request: Request, *, ubah: bool = False, gudang_barang: bool = False) -> Dict[str, Any]:
    """Perjalanan milik beberapa PT: boleh dibuka bila salah satu PT-nya terjangkau; mengubahnya butuh semua PT-nya.
    `gudang_barang` = petugas gudang lain yang barangnya ikut truk ini juga boleh (melihat dan menerbitkan surat jalannya)."""
    p = await perjalanan_service.ambil(perjalanan_id)
    ctx = await entity_ctx(request)
    pts, boleh = set(p.get("entity_ids") or []), set(ctx.allowed_entity_ids)
    if pts and not (pts <= boleh if ubah else pts & boleh):
        raise HTTPException(status_code=404 if not pts & boleh else 403, detail=(
            "Perjalanan tidak ditemukan." if not pts & boleh else "Perjalanan ini membawa barang PT di luar tugas Anda, jadi tidak bisa Anda ubah."))
    if p.get("warehouse_id") and not (gudang_barang and any([await boleh_di_gudang(ctx, w) for w in await muat_truk.gudang_muatan(p["muatan"])])):
        await wajib_di_gudang(ctx, p["warehouse_id"], "mengurus perjalanan dari gudang ini")
    return p


async def _rinci(p: Dict[str, Any], request: Request, *, semua: bool = False) -> Dict[str, Any]:
    """Rincian perjalanan menurut PT dan cakupan pembacanya; `semua` = sopir yang bertugas di truk ini."""
    if semua:
        return await perjalanan_service.rinci(p["id"])
    return await perjalanan_service.rinci(p["id"], pts=(await entity_ctx(request)).allowed_entity_ids, pesanan=await _pesanan_saya(request))


async def _muatan_boleh(payload: PerjalananIn, request: Request) -> None:
    for oid in dict.fromkeys(m.order_id for m in payload.muatan):
        await _pesanan(oid, request)
    for rid in dict.fromkeys(payload.jemput or []):
        await owner_scope.ambil_dokumen(request, "sales_returns", rid, tidak_ada="Retur tidak ditemukan.")


# ── papan rencana kirim ─────────────────────────────────────────────────────────────────────────────────────────────
@router.get("/rencana")
async def papan_rencana(request: Request, entity_id: Optional[str] = Query(None), kapan: str = "", dari: str = "", sampai: str = "",
                        kota: str = "", kurir: str = "", kelompok: str = "", menunggu: bool = False, bebas: bool = False) -> Dict[str, Any]:
    await require_permission(request, "logistics", "view")
    page, page_size, q, _ = get_page_params(request, default_size=25)
    ctx = await entity_ctx(request)
    cakupan = await owner_scope.saring(ctx.user, "sales_orders", await cakupan_daftar("sales_orders", {}, ctx, entity_id))
    return await papan_kirim.papan(cakupan, papan_kirim.SaringPapan(
        kapan=kapan, dari=dari, sampai=sampai, kota=kota, kurir=kurir, kelompok=kelompok, cari=q, menunggu=menunggu, bebas=bebas),
        page, page_size)


@router.get("/rencana/{order_id}/{rencana_id}")
async def satu_rencana(order_id: str, rencana_id: str, request: Request) -> Dict[str, Any]:
    await require_permission(request, "logistics", "view")
    order = await _pesanan(order_id, request)
    r = await papan_kirim.satu(order, rencana_id)
    if not r:
        raise HTTPException(status_code=404, detail="Kiriman ini sudah tidak ada. Sales mungkin baru mengubahnya.")
    pelanggan = await db.customers.find_one({"id": order.get("customer_id")}, {"_id": 0, "addresses": 1}) or {}
    from services.customer_identity import alamat_aktif
    return {**r, "alamat_pilihan": [{k: a.get(k) for k in ("id", "label", "address", "city", "recipient_name", "phone", "is_primary")}
                                    for a in alamat_aktif(pelanggan)]}


@router.post("/rencana/{order_id}/{rencana_id}/tetapkan")
async def tetapkan_rencana(order_id: str, rencana_id: str, payload: TetapkanIn, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "logistics", "manage")
    await _pesanan(order_id, request)
    hasil = await rencana_ubah.tetapkan(order_id, rencana_id, payload.model_dump(), actor)
    r = await papan_kirim.satu(hasil, rencana_id)
    await audit(actor["name"], "delivery_plan_final", "sales_order", order_id,
                {"number": hasil.get("number"), "kiriman": rencana_id, "isi": (r or {}).get("kalimat"),
                 "semula": ((r or {}).get("final") or {}).get("semula")}, reason=payload.alasan, scope_entity_id=hasil.get("entity_id") or "")
    return r or {}


# ── perjalanan ──────────────────────────────────────────────────────────────────────────────────────────────────────
@router.get("/perjalanan")
async def daftar_perjalanan(request: Request, status: str = "", dari: str = "", sampai: str = "") -> Dict[str, Any]:
    await require_permission(request, "logistics", "view")
    page, page_size, q, _ = get_page_params(request, default_size=25)
    return await perjalanan_service.daftar(await entity_ctx(request), status=status, dari=dari, sampai=sampai, q=q, page=page,
                                           page_size=page_size, pesanan=await _pesanan_saya(request))


@router.post("/perjalanan")
async def buat_perjalanan(payload: PerjalananIn, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "logistics", "manage")
    await _muatan_boleh(payload, request)
    if payload.warehouse_id:
        await wajib_di_gudang(await entity_ctx(request), payload.warehouse_id, "mengirim barang dari gudang ini")
    p = await perjalanan_service.simpan(payload.model_dump(), actor)
    await audit(actor["name"], "trip_created", "perjalanan_kirim", p["id"], {"number": p["number"], "kiriman": len(p["muatan"]), "jemput": len(p["jemput"]),
                                                                             "armada": perjalanan_service.sebut(p)}, reason=payload.alasan)
    return await perjalanan_service.rinci(p["id"])


@router.get("/perjalanan/{perjalanan_id}")
async def satu_perjalanan(perjalanan_id: str, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "logistics", "view")
    p = await _perjalanan_petugas(perjalanan_id, request, actor, baca=True)
    sopir = p.get("driver_user_id") == actor.get("id")
    saya = None if sopir else await _pesanan_saya(request)
    if saya is not None and not any(m["order_id"] in saya for m in p["muatan"]):
        raise HTTPException(status_code=403, detail="Perjalanan ini tidak membawa pesanan Anda.")
    return await _rinci(p, request, semua=sopir)


@router.put("/perjalanan/{perjalanan_id}")
async def ubah_perjalanan(perjalanan_id: str, payload: PerjalananIn, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "logistics", "manage")
    await _perjalanan(perjalanan_id, request, ubah=True)
    await _muatan_boleh(payload, request)
    p = await perjalanan_service.simpan(payload.model_dump(), actor, perjalanan_id)
    await audit(actor["name"], "trip_updated", "perjalanan_kirim", p["id"], {"number": p["number"], "kiriman": len(p["muatan"]), "jemput": len(p["jemput"]),
                                                                             "armada": perjalanan_service.sebut(p)}, reason=payload.alasan)
    return await perjalanan_service.rinci(p["id"])


@router.post("/perjalanan/{perjalanan_id}/batal")
async def batalkan_perjalanan(perjalanan_id: str, payload: AlasanIn, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "logistics", "manage")
    await _perjalanan(perjalanan_id, request, ubah=True)
    p = await perjalanan_service.batal(perjalanan_id, payload.alasan, actor)
    await audit(actor["name"], "trip_cancelled", "perjalanan_kirim", p["id"], {"number": p["number"]}, reason=payload.alasan)
    return await perjalanan_service.rinci(p["id"])


@router.post("/perjalanan/{perjalanan_id}/surat-jalan")
async def terbitkan_perjalanan(perjalanan_id: str, request: Request) -> Dict[str, Any]:
    """Terbitkan surat jalan semua kiriman yang barangnya sudah siap untuk armada ini (satu nomor per kiriman). Petugas satu
    gudang hanya menerbitkan barang gudangnya; barang gudang lain disebut di `belum` dan diterbitkan petugas gudang itu."""
    actor = await require_permission(request, "logistics", "manage")
    await require_permission(request, "wms", "update")
    p = await _perjalanan(perjalanan_id, request, ubah=True, gudang_barang=True)
    ctx = await entity_ctx(request)
    from services import loading_check_service as lc
    from services.handheld_tasks import wh_names
    terbit, belum = [], []
    for m in p["muatan"]:
        for wid in await perjalanan_service.gudang_siap(m):
            if not await boleh_di_gudang(ctx, wid):
                gudang = (await wh_names([wid])).get(wid) or "gudang lain"
                belum.append({"order_id": m["order_id"], "order_number": m["order_number"], "customer_name": m["customer_name"],
                              "sebab": f"Barangnya di {gudang}. Petugas gudang itu yang menerbitkan surat jalannya."})
                continue
            try:
                await lc.dispatch_guard(m["order_id"], wid)
                r = await terbit_sj.terbitkan(m["order_id"], wid, actor, rencana_id=m["rencana_id"], perjalanan_id=perjalanan_id)
            except HTTPException as exc:      # satu toko tertahan tidak menahan toko lain; sebabnya ditampilkan
                if not await perjalanan_service.gudang_siap(m):     # orang lain baru saja menerbitkannya: tidak ada yang tertinggal
                    continue
                d = exc.detail
                belum.append({"order_id": m["order_id"], "order_number": m["order_number"], "customer_name": m["customer_name"],
                              "sebab": d.get("message") if isinstance(d, dict) else str(d)})
                continue
            terbit += r["surat_jalan"]
            await audit(actor["name"], "outbound_dispatched_batch", "sales_order", m["order_id"],
                        {"shipment_no": [x["shipment_no"] for x in r["surat_jalan"]], "perjalanan": p["number"], "qty": r["qty"]})
    return {"terbit": [{k: v for k, v in x.items() if k != "shipments"} for x in terbit], "belum": belum,
            "perjalanan": await perjalanan_service.rinci(perjalanan_id)}


@router.post("/perjalanan/{perjalanan_id}/foto")
async def foto_perjalanan(perjalanan_id: str, request: Request, file: UploadFile = File(...)) -> Dict[str, Any]:
    actor = await require_permission(request, "logistics", "update")
    await _perjalanan_petugas(perjalanan_id, request, actor)
    return await perjalanan_service.foto_muat(perjalanan_id, file.filename or "foto.jpg", file.content_type or "", await file.read(), actor)


@router.get("/perjalanan/{perjalanan_id}/foto/{foto_id}")
async def lihat_foto(perjalanan_id: str, foto_id: str, request: Request):
    actor = await require_permission(request, "logistics", "view")
    p = await _perjalanan_petugas(perjalanan_id, request, actor, baca=True)
    from services import storage_service as storage
    f = next((x for x in p.get("photos") or [] if x["id"] == foto_id), None)
    if not f:
        raise HTTPException(status_code=404, detail="Foto tidak ditemukan.")
    try:
        data, _ = await storage.get_object(f["path"])
    except (FileNotFoundError, ValueError) as exc:
        raise HTTPException(status_code=404, detail="Foto tidak ditemukan di penyimpanan.") from exc
    return Response(content=data, media_type=f["content_type"],
                    headers={"Cache-Control": "private, max-age=300"})


@router.get("/retur-jemput")
async def daftar_jemput(request: Request, perjalanan_id: str = "", entity_id: Optional[str] = Query(None)) -> List[Dict[str, Any]]:
    """Barang retur yang dijanjikan dijemput dan belum masuk perjalanan lain (tanpa harga)."""
    await require_permission(request, "logistics", "manage")
    ctx = await entity_ctx(request)
    return await jemput_retur.siap(await owner_scope.saring(ctx.user, "sales_returns", await cakupan_daftar(
        "sales_returns", {}, ctx, entity_id)), perjalanan_id)


@router.post("/perjalanan/{perjalanan_id}/jemput/{return_id}")
async def hasil_jemput(perjalanan_id: str, return_id: str, request: Request, hasil: str = Form(""), catatan: str = Form(""),
                       file: Optional[UploadFile] = File(None)) -> Dict[str, Any]:
    """Sopir mencatat barang retur sudah dibawa (berfoto) atau tidak terambil (beralasan)."""
    actor = await require_permission(request, "logistics", "update")
    p = await _perjalanan_petugas(perjalanan_id, request, actor)
    foto = await perjalanan_service.simpan_foto(p, file.filename or "foto.jpg", file.content_type or "", await file.read(), actor,
                                                kind="jemput", note="Foto jemput retur") if file is not None and hasil == "dibawa" else None
    await jemput_retur.catat_hasil(p, return_id, hasil, catatan, foto, actor)
    await audit(actor["name"], f"return_pickup_{hasil}", "sales_return", return_id, {"perjalanan": p["number"]}, reason=catatan)
    return await perjalanan_service.rinci(perjalanan_id)


@router.post("/perjalanan/{perjalanan_id}/berangkat")
async def berangkatkan(perjalanan_id: str, request: Request, payload: Optional[BerangkatIn] = None) -> Dict[str, Any]:
    """Truknya kurang muat → 409 `KURANG_MUAT` beserta barang dan roll yang tertinggal, sampai `setuju_kurang` dikirim."""
    actor = await require_permission(request, "logistics", "update")
    await _perjalanan_petugas(perjalanan_id, request, actor)
    p = await perjalanan_service.berangkat(perjalanan_id, actor, setuju_kurang=bool(payload and payload.setuju_kurang))
    await audit(actor["name"], "trip_departed", "perjalanan_kirim", p["id"], {"number": p["number"], "armada": perjalanan_service.sebut(p)})
    return await perjalanan_service.rinci(perjalanan_id)


async def _perjalanan_petugas(perjalanan_id: str, request: Request, actor: Dict[str, Any], *, baca: bool = False) -> Dict[str, Any]:
    """Sopir yang ditugaskan boleh mengurus perjalanannya sendiri, PT apa pun muatannya; selain itu aturan PT & gudang biasa."""
    from services.data_scope import own_scoped
    p = await perjalanan_service.ambil(perjalanan_id)
    if p.get("driver_user_id") and p["driver_user_id"] == actor.get("id"):
        return p
    if own_scoped(actor) and not baca:
        raise HTTPException(status_code=403, detail="Perjalanan ini bukan tugas Anda.")
    return await _perjalanan(perjalanan_id, request, ubah=not baca, gudang_barang=baca)


# ── surat jalan ─────────────────────────────────────────────────────────────────────────────────────────────────────
@router.post("/surat-jalan/{order_id}/rancang")
async def rancang_surat_jalan(order_id: str, payload: TerbitSJIn, request: Request) -> Dict[str, Any]:
    """Pratinjau: roll mana naik armada mana (tidak menulis apa pun)."""
    await require_permission(request, "logistics", "view")
    await _pesanan(order_id, request)
    await wajib_di_gudang(await entity_ctx(request), payload.warehouse_id, "melihat barang di gudang ini")
    return await terbit_sj.rancang(order_id, payload.warehouse_id, rencana_id=payload.rencana_id, muat=payload.muat or None)


@router.post("/surat-jalan/{order_id}/terbit")
async def terbitkan_surat_jalan(order_id: str, payload: TerbitSJIn, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "wms", "update")
    await _pesanan(order_id, request)
    await wajib_di_gudang(await entity_ctx(request), payload.warehouse_id, "mengirim barang dari gudang ini")
    from services import loading_check_service as lc
    await lc.dispatch_guard(order_id, payload.warehouse_id)
    r = await terbit_sj.terbitkan(order_id, payload.warehouse_id, actor, rencana_id=payload.rencana_id, muat=payload.muat or None)
    await audit(actor["name"], "outbound_dispatched_batch", "sales_order", order_id,
                {"shipment_no": [x["shipment_no"] for x in r["surat_jalan"]], "lines": r["lines"], "qty": r["qty"]})
    return r


@router.post("/surat-jalan/{shipment_id}/batal")
async def batalkan_surat_jalan(shipment_id: str, payload: AlasanIn, request: Request) -> Dict[str, Any]:
    """Batalkan surat jalan yang belum berangkat: barang kembali ke gudang untuk pesanan yang sama."""
    actor = await require_permission(request, "logistics", "manage")
    sj = await db.shipments.find_one({"id": shipment_id}, {"_id": 0, "id": 1, "entity_id": 1, "warehouse_id": 1, "order_id": 1})
    if not sj:
        raise HTTPException(status_code=404, detail="Surat jalan tidak ditemukan.")
    ctx = await entity_ctx(request)
    await pastikan_akses(sj, "shipments", ctx)
    await wajib_di_gudang(ctx, sj.get("warehouse_id"), "membatalkan surat jalan gudang ini")
    r = await batal_sj.batalkan(shipment_id, payload.alasan, actor)
    await audit(actor["name"], "shipment_cancelled", "shipment", shipment_id, {"shipment_no": r["shipment_no"], "qty": r["qty"]},
                reason=payload.alasan, scope_entity_id=sj.get("entity_id") or "")
    return r


# ── ekspedisi & kendaraan ───────────────────────────────────────────────────────────────────────────────────────────
@router.get("/ekspedisi")
async def daftar_ekspedisi(request: Request, aktif: bool = False) -> Dict[str, Any]:
    await require_permission(request, "logistics", "view")
    page, page_size, q, _ = get_page_params(request, default_size=25)
    rows = await ekspedisi_service.daftar(q, hanya_aktif=aktif)
    return envelope(rows[(page - 1) * page_size:page * page_size], len(rows), page, page_size)


@router.post("/ekspedisi")
async def tambah_ekspedisi(payload: EkspedisiIn, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "logistics", "manage")
    e = await ekspedisi_service.simpan(payload.model_dump(), actor)
    await audit(actor["name"], "courier_created", "ekspedisi", e["id"], {"nama": e["nama"]})
    return e


@router.patch("/ekspedisi/{ekspedisi_id}")
async def ubah_ekspedisi(ekspedisi_id: str, payload: EkspedisiIn, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "logistics", "manage")
    # tanpa-pagar: daftar ekspedisi dipakai bersama semua PT, tidak ada dokumen milik satu PT yang dimuat
    e = await ekspedisi_service.simpan(payload.model_dump(), actor, ekspedisi_id)
    await audit(actor["name"], "courier_updated", "ekspedisi", e["id"], payload.model_dump(exclude_none=True))
    return e


@router.get("/kendaraan")
async def daftar_kendaraan(request: Request, entity_id: Optional[str] = Query(None), aktif: bool = False) -> List[Dict[str, Any]]:
    """Satu daftar kendaraan dari armada kirim dan aset kendaraan (nomor polisi yang sama = satu baris)."""
    await require_permission(request, "logistics", "view")
    ctx = await entity_ctx(request)
    return await kendaraan_service.daftar(await cakupan_daftar("fleet_vehicles", {}, ctx, entity_id),
                                          await cakupan_daftar("vehicles", {}, ctx, entity_id), hanya_aktif=aktif)
