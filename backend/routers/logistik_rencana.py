"""G4-A — logistik: papan Rencana kirim, perjalanan (satu truk, beberapa kiriman, boleh beberapa PT), surat jalan per armada,
pembatalan surat jalan, daftar ekspedisi, dan satu daftar kendaraan.

Lihat = izin `logistics.view`; menetapkan, membuat pengiriman, membatalkan = `logistics.manage`. ALUR-KIRIM — memberangkatkan dan menyerahkan =
`logistics.update` ditambah `wms.update` atau `logistics.manage`: saat itulah stok keluar, jadi bukan tombol sopir.
"""
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import Response

from db import db
from dependencies import audit, require_permission
from entity_scope import cakupan_daftar, entity_ctx, pastikan_akses
from pagination import envelope, get_page_params
from schemas_kirim import AlasanIn, BerangkatIn, EkspedisiIn, PerjalananIn, SerahkanIn, TetapkanIn
from services import (batal_sj, ekspedisi_service, jemput_niat, jemput_retur, kendaraan_service, owner_scope, papan_kirim, perjalanan_service,
                      rencana_ubah)
from services.lingkup_gudang import wajib_di_gudang

router = APIRouter(prefix="/api/logistics", tags=["logistics"])


# ── pagar ───────────────────────────────────────────────────────────────────────────────────────────────────────────
async def _pesanan(order_id: str, request: Request) -> Dict[str, Any]:
    order = await db.sales_orders.find_one({"id": order_id}, {"_id": 0})
    if not order:
        raise HTTPException(status_code=404, detail="Pesanan tidak ditemukan.")
    await owner_scope.pagari(order, "sales_orders", await entity_ctx(request))
    return order


async def _perjalanan(perjalanan_id: str, request: Request) -> Dict[str, Any]:
    """Perjalanan yang akan diubah: semua PT-nya harus terjangkau, dan gudangnya gudang tugas penekannya."""
    p = await perjalanan_service.ambil(perjalanan_id)
    await perjalanan_service.pagari(p, await entity_ctx(request), ubah=True)
    return p


async def _rinci(perjalanan_id: str, actor: Dict[str, Any], **kw: Any) -> Dict[str, Any]:
    from services.logistics_service import boleh_lihat_kode_ambil
    return await perjalanan_service.rinci(perjalanan_id, lihat_kode=await boleh_lihat_kode_ambil(actor), **kw)


async def _muatan_boleh(payload: PerjalananIn, request: Request) -> None:
    for oid in dict.fromkeys(m.order_id for m in payload.muatan if not (m.surat_lama and not m.order_id)):
        await _pesanan(oid, request)
    for no in {m.surat_lama for m in payload.muatan if m.surat_lama}:      # kirim balik retur tidak punya pesanan: suratnya sendiri yang dipagari
        sj = await db.shipments.find_one({"shipment_no": no}, {"_id": 0}) or {}
        await pastikan_akses(sj, "shipments", await entity_ctx(request))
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
async def daftar_perjalanan(request: Request, status: str = "", dari: str = "", sampai: str = "", saya: bool = False) -> Dict[str, Any]:
    """`saya` = hanya yang sopirnya pembaca sendiri (layar HP sopir)."""
    await require_permission(request, "logistics", "view")
    page, page_size, q, _ = get_page_params(request, default_size=25)
    ctx = await entity_ctx(request)
    return await perjalanan_service.daftar(ctx, status=status, dari=dari, sampai=sampai, q=q, page=page, page_size=page_size,
                                           pesanan=await perjalanan_service.pesanan_terlihat(ctx.user), saya=saya)


@router.post("/perjalanan")
async def buat_perjalanan(payload: PerjalananIn, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "logistics", "manage")
    await _muatan_boleh(payload, request)
    if payload.warehouse_id:
        await wajib_di_gudang(await entity_ctx(request), payload.warehouse_id, "mengirim barang dari gudang ini")
    p = await perjalanan_service.simpan(payload.model_dump(), actor)
    await audit(actor["name"], "trip_created", "perjalanan_kirim", p["id"], {"number": p["number"], "kiriman": len(p["muatan"]), "jemput": len(p["jemput"]),
                                                                             "armada": perjalanan_service.sebut(p)}, reason=payload.alasan)
    return await _rinci(p["id"], actor)


@router.get("/perjalanan/{perjalanan_id}")
async def satu_perjalanan(perjalanan_id: str, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "logistics", "view")
    ctx = await entity_ctx(request)
    p = await perjalanan_service.ambil(perjalanan_id)
    saya = await perjalanan_service.pagari(p, ctx)
    if p.get("driver_user_id") and p["driver_user_id"] == ctx.user.get("id"):      # sopirnya melihat semua isi truknya
        return await _rinci(perjalanan_id, actor)
    return await _rinci(perjalanan_id, actor, pts=ctx.allowed_entity_ids, pesanan=saya)


@router.put("/perjalanan/{perjalanan_id}")
async def ubah_perjalanan(perjalanan_id: str, payload: PerjalananIn, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "logistics", "manage")
    await _perjalanan(perjalanan_id, request)
    await _muatan_boleh(payload, request)
    if payload.warehouse_id:
        await wajib_di_gudang(await entity_ctx(request), payload.warehouse_id, "mengirim barang dari gudang ini")
    p = await perjalanan_service.simpan(payload.model_dump(), actor, perjalanan_id)
    await audit(actor["name"], "trip_updated", "perjalanan_kirim", p["id"], {"number": p["number"], "kiriman": len(p["muatan"]), "jemput": len(p["jemput"]),
                                                                             "armada": perjalanan_service.sebut(p)}, reason=payload.alasan)
    return await _rinci(p["id"], actor)


@router.post("/perjalanan/{perjalanan_id}/batal")
async def batalkan_perjalanan(perjalanan_id: str, payload: AlasanIn, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "logistics", "manage")
    await _perjalanan(perjalanan_id, request)
    p = await perjalanan_service.batal(perjalanan_id, payload.alasan, actor)
    await audit(actor["name"], "trip_cancelled", "perjalanan_kirim", p["id"], {"number": p["number"]}, reason=payload.alasan)
    return await _rinci(p["id"], actor)


@router.post("/perjalanan/{perjalanan_id}/foto")
async def foto_perjalanan(perjalanan_id: str, request: Request, file: UploadFile = File(...)) -> Dict[str, Any]:
    actor = await require_permission(request, "logistics", "update")
    await _perjalanan_petugas(perjalanan_id, request, actor)
    return await perjalanan_service.foto_muat(perjalanan_id, file.filename or "foto.jpg", file.content_type or "", await file.read(), actor)


@router.get("/perjalanan/{perjalanan_id}/foto/{foto_id}")
async def lihat_foto(perjalanan_id: str, foto_id: str, request: Request):
    await require_permission(request, "logistics", "view")
    p = await perjalanan_service.ambil(perjalanan_id)
    await perjalanan_service.pagari(p, await entity_ctx(request))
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
    await jemput_niat.catat_hasil(p, return_id, hasil, catatan, foto, actor)
    await audit(actor["name"], f"return_pickup_{hasil}", "sales_return", return_id, {"perjalanan": p["number"]}, reason=catatan)
    return await perjalanan_service.rinci(perjalanan_id)


@router.post("/perjalanan/{perjalanan_id}/jemput/{return_id}/kembalikan")
async def kembalikan_jemput(perjalanan_id: str, return_id: str, request: Request, catatan: str = Form(""),
                            file: Optional[UploadFile] = File(None)) -> Dict[str, Any]:
    """Retur yang ditolak selagi barangnya di truk: sopir menyerahkannya lagi ke pelanggan (berfoto), juga sesudah perjalanannya selesai."""
    actor = await require_permission(request, "logistics", "update")
    p = await _perjalanan_petugas(perjalanan_id, request, actor)
    foto = await perjalanan_service.simpan_foto(p, file.filename or "foto.jpg", file.content_type or "", await file.read(), actor,
                                                kind="jemput", note="Foto retur dikembalikan") if file is not None else None
    hasil = await jemput_niat.kembalikan(return_id, actor, catatan=catatan, foto=foto, p=p)
    await audit(actor["name"], "return_goods_sent_back", "sales_return", return_id, {"perjalanan": p["number"], "surat_jalan": hasil["shipment_no"]}, reason=catatan)
    return await perjalanan_service.rinci(perjalanan_id)


async def _yang_memberangkatkan(perjalanan_id: str, request: Request) -> Dict[str, Any]:
    """Petugas tempat muat atau admin logistik. Sopir tidak: saat ditekan stok keluar dan tagihannya lahir, jadi yang menekan harus orang yang
    melihat barangnya naik. Truk yang hanya menjemput retur tidak membawa barang keluar, jadi sopirnya sendiri yang berangkat."""
    from dependencies import has_permission
    from services.data_scope import own_scoped
    actor = await require_permission(request, "logistics", "update")
    if not (await perjalanan_service.ambil(perjalanan_id)).get("muatan"):
        await _perjalanan_petugas(perjalanan_id, request, actor)
        return actor
    if own_scoped(actor) or not (await has_permission(actor, "logistics", "manage") or await has_permission(actor, "wms", "update")):
        raise HTTPException(status_code=403, detail="Truknya diberangkatkan petugas gudang atau admin logistik. Beri tahu mereka bila barangnya sudah naik semua.")
    p = await _perjalanan(perjalanan_id, request)
    if p.get("warehouse_id"):
        await wajib_di_gudang(await entity_ctx(request), p["warehouse_id"], "memberangkatkan barang dari gudang ini")
    return actor


@router.post("/perjalanan/{perjalanan_id}/berangkat")
async def berangkatkan(perjalanan_id: str, request: Request, payload: Optional[BerangkatIn] = None) -> Dict[str, Any]:
    """Truk berangkat atau barang diserahkan ke kurir: semua surat jalannya berlaku saat ini. Kurang dari yang dipilih → 409 `KURANG_MUAT` sampai
    `setuju_kurang` dikirim."""
    actor = await _yang_memberangkatkan(perjalanan_id, request)
    isi = payload or BerangkatIn()
    p = await perjalanan_service.berangkat(perjalanan_id, actor, tahap=isi.tahap, setuju_kurang=isi.setuju_kurang, roll_ids=isi.roll_ids)
    await audit(actor["name"], "trip_documents_issued" if isi.tahap == "surat_jalan" else "trip_departed", "perjalanan_kirim", p["id"], {
        "number": p["number"], "armada": perjalanan_service.sebut(p), "surat_jalan": [m["surat"]["nomor"] for m in p["muatan"] if m.get("surat")]})
    return await _rinci(perjalanan_id, actor)


@router.post("/perjalanan/{perjalanan_id}/serahkan")
async def serahkan_barang(perjalanan_id: str, payload: SerahkanIn, request: Request) -> Dict[str, Any]:
    """Barang yang diambil pelanggan diserahkan dengan kodenya; surat jalannya berlaku saat ini."""
    actor = await _yang_memberangkatkan(perjalanan_id, request)
    try:
        p = await perjalanan_service.serahkan(perjalanan_id, actor, kode=payload.kode, nama=payload.nama_pengambil, no_identitas=payload.no_identitas, catatan=payload.catatan, tahap=payload.tahap, roll_ids=payload.roll_ids)
    except HTTPException as exc:
        if isinstance(exc.detail, dict) and exc.detail.get("code") == "KODE_SALAH":
            await audit(actor["name"], "trip_pickup_rejected", "perjalanan_kirim", perjalanan_id, {"picker_name": payload.nama_pengambil}, reason=exc.detail["message"])
        raise
    await audit(actor["name"], "trip_documents_issued" if payload.tahap == "surat_jalan" else "trip_handed_over", "perjalanan_kirim", p["id"], {
        "number": p["number"], "picker_name": payload.nama_pengambil, "surat_jalan": [m["surat"]["nomor"] for m in p["muatan"] if m.get("surat")]})
    return await _rinci(perjalanan_id, actor)


@router.post("/perjalanan/{perjalanan_id}/muatan/{muatan_id}/keluarkan")
async def keluarkan_kiriman(perjalanan_id: str, muatan_id: str, payload: AlasanIn, request: Request) -> Dict[str, Any]:
    """Satu kiriman tidak jadi ikut truk ini (ditahan, atau rollnya bermasalah), supaya yang lain tetap bisa berangkat."""
    actor = await _yang_memberangkatkan(perjalanan_id, request)
    p = await perjalanan_service.keluarkan_muatan(perjalanan_id, muatan_id, payload.alasan, actor)
    await audit(actor["name"], "trip_item_removed", "perjalanan_kirim", p["id"], {"number": p["number"], "muatan_id": muatan_id}, reason=payload.alasan)
    return await _rinci(perjalanan_id, actor)


async def _perjalanan_petugas(perjalanan_id: str, request: Request, actor: Dict[str, Any]) -> Dict[str, Any]:
    """Sopir yang ditugaskan boleh mengurus perjalanannya sendiri, PT apa pun muatannya; selain itu aturan PT & gudang biasa."""
    from services.data_scope import own_scoped
    p = await perjalanan_service.ambil(perjalanan_id)
    if p.get("driver_user_id") and p["driver_user_id"] == actor.get("id"):
        return p
    if own_scoped(actor):
        raise HTTPException(status_code=403, detail="Perjalanan ini bukan tugas Anda.")
    return await _perjalanan(perjalanan_id, request)


# ── surat jalan ─────────────────────────────────────────────────────────────────────────────────────────────────────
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
