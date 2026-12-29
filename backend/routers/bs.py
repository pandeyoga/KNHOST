"""BSK-T3 (spec `docs/superpowers/specs/2026-12-16-bs-kiloan-design.md` §6.1, §12, §13) — Barang BS: Stok BS, jenis BS
kiloan, terima karung. Router tipis; aturannya di `services/bs_karung.py` dan `services/bs_stok.py`.

Izin: `bs.view` (Stok BS, jenis, karung per SPK) · `bs.create` (terima karung) · `bs.configure` (jenis baru). Izin diperiksa
di pernyataan pertama tiap handler. PT (N1): terima karung dari SPK → PT milik SPK (SPK di luar PT pengguna = 404);
stok lama → `resolve_requested_entity`.
BSK-T4 (§7.2) — `bs.create` Turunkan ke BS, `bs.approve` Turunkan nilai (`services/bs_regrade.py`; PT = PT roll, roll di
luar PT pengguna = 404). Nilai buku di jawaban hanya untuk pemegang `costing.view`.
BSK-T6 (§8) — `order.create` (jual BS): harga jual BS dari Daftar Harga PT untuk layar Jual BS (`services/bs_penjualan`);
Pesanan BS sendiri dibuat lewat `POST /api/sales-orders` ber-`quality_class: "bs"`.
BSK-T10 (§9) — Penghapusan BS (`services/bs_penghapusan.py`): `bs.create` ajukan (PT = PT aktif / `entity_id`),
`bs.view` daftar & rincian (PT pengguna; di luar PT = 404), `bs.approve` putuskan. Nilai buku hanya untuk `costing.view`.
GRG-BSK-FIX (review akhir, M9) — Turunkan ke BS, Turunkan nilai, Ajukan hapus: barang (dan gudang karung) di luar lokasi
kerja pengguna = 403 sebelum tulisan apa pun (`_pagar_lokasi`, pola `location_scope.assert_warehouse`)."""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from db import db
from dependencies import audit, has_permission, require_permission
from entity_scope import assert_entity_access, entity_ctx, pastikan_akses, resolve_list_scope, resolve_requested_entity
from services import bs_karung, bs_penghapusan, bs_penjualan, bs_regrade, bs_stok
from services import warehouse_scope_service as whscope
from services.lingkup_gudang import gudang_dilihat, pt_dari_roll, pt_isian   # G3-A

router = APIRouter(prefix="/api/bs", tags=["bs"])


class JenisIn(BaseModel):
    nama: str = Field(..., max_length=120)
    fabric_type: str = ""


class KarungIn(BaseModel):
    berat_kg: float = 0
    product_id: str = ""


class TerimaKarungIn(BaseModel):
    sumber: str = "makloon"
    mko_id: str = ""
    step_seq: Optional[int] = None
    entity_id: str = ""
    warehouse_id: str = ""
    bin_id: str = ""
    karung: List[KarungIn] = Field(default_factory=list)
    catatan: str = Field("", max_length=500)
    kunci: str = Field(..., min_length=1, max_length=120)


class TurunkanIn(BaseModel):
    roll_ids: List[str] = Field(default_factory=list, max_length=500)
    hasil: str = "roll"
    alasan: str = Field("", max_length=1000)
    karung: List[KarungIn] = Field(default_factory=list)
    warehouse_id: str = ""
    kunci: str = Field(..., min_length=1, max_length=120)


class TurunkanNilaiIn(BaseModel):
    roll_ids: List[str] = Field(default_factory=list, max_length=500)
    alasan: str = Field("", max_length=1000)
    kunci: str = Field(..., min_length=1, max_length=120)


async def _pagar_lokasi(actor: Dict[str, Any], roll_ids: List[str], aksi: str, gudang: tuple = ()) -> None:
    """GRG-BSK-FIX (M9) — gudang tiap barang `roll_ids` (dan `gudang` tujuan) wajib di lokasi kerja pengguna (pagar
    keras `location_scope`, sama dengan daftar Stok BS & endpoint GRG); di luar → 403 tanpa tulisan apa pun. Pengguna
    tanpa batas lokasi (None) tidak dibaca apa pun. Barang di luar PT pengguna tidak dibaca (layanan menjawab 404)."""
    from entity_scope import allowed_entities_for
    from services import location_scope
    if await location_scope.warehouse_ids_for(actor) is None:
        return
    ids = [str(x) for x in (roll_ids or []) if x][:500]
    pt = list(await allowed_entities_for(actor))
    wids = {r.get("warehouse_id") or "" async for r in db.inventory_rolls.find(
        {"id": {"$in": ids}, "owner_entity_id": {"$in": pt}}, {"_id": 0, "warehouse_id": 1})} if ids else set()
    for wid in sorted((wids | {str(g or "") for g in gudang}) - {""}):
        await location_scope.assert_warehouse(actor, wid, aksi)


#: Field nilai buku di dokumen penurunan nilai — hanya untuk pemegang `costing.view`.
_NILAI = ("unit_cost_sebelum", "base_unit_cost_sebelum", "nilai_sebelum", "nilai_sesudah", "selisih",
          "unit_cost_sesudah", "base_unit_cost_sesudah")


def _penurunan(d: Dict[str, Any], lihat_nilai: bool) -> Dict[str, Any]:
    out = {k: d.get(k) for k in ("id", "roll_id", "roll_no", "sumber", "pct", "qty", "unit", "status", "gl_status",
                                 "gl_error", "tanggal", "entity_id")}
    if lihat_nilai:
        out.update({k: d.get(k) for k in _NILAI})
    return out


@router.get("/stok")
async def stok_bs(request: Request, bentuk: str = "", keadaan: str = "", product_id: str = "",
                  warehouse_id: str = "", q: str = "", page: int = 1, page_size: int = 50,
                  entity_id: Optional[str] = None) -> Dict[str, Any]:
    actor = await require_permission(request, "bs", "view")
    ctx = await entity_ctx(request)
    v = resolve_list_scope("inventory_rolls", {}, ctx, entity_id).get("owner_entity_id")
    scope_ids = list(v["$in"]) if isinstance(v, dict) else [v]
    return await bs_stok.daftar(
        scope_ids, bentuk=bentuk, keadaan=keadaan, product_id=product_id, warehouse_id=warehouse_id, q=q,
        page=page, page_size=page_size, lihat_nilai=await has_permission(actor, "costing", "view"),
        warehouse_ids=gudang_dilihat(ctx))   # T-41 — gudang yang dilihat di bilah atas


@router.get("/jenis")
async def jenis_bs(request: Request) -> List[Dict[str, Any]]:
    await require_permission(request, "bs", "view")
    return await bs_karung.daftar_jenis()


@router.get("/harga")
async def harga_bs(request: Request, customer_id: str = "", product_ids: str = "", jumlah: str = "", satuan: str = "",
                   entity_id: Optional[str] = None) -> Dict[str, Any]:
    """Harga jual BS (per kg kiloan / per yard roll BS) untuk pelanggan ini. `product_ids`, `jumlah`, dan `satuan` = daftar dipisah koma,
    urutannya sama. Izin `order.create` (jual BS)."""
    actor = await require_permission(request, "order", "create")
    ctx = await entity_ctx(request)
    ent = resolve_requested_entity(ctx, entity_id)
    cust = await db.customers.find_one({"id": customer_id}, {"_id": 0, "id": 1, "entity_id": 1}) if customer_id else None
    if not cust:
        raise HTTPException(status_code=404, detail={"code": "PELANGGAN_TIDAK_DITEMUKAN",
                                                     "message": "Pelanggan tidak ditemukan."})
    assert_entity_access(cust, "customers", ctx)
    from services import owner_scope
    await owner_scope.pagari_pelanggan(actor, cust["id"])
    from services.baris_harga import urai
    ids = [p.strip() for p in (product_ids or "").split(",") if p.strip()][:200]
    return await bs_penjualan.harga_bs(ent, cust["id"], ids, urai(product_ids, jumlah, satuan))


@router.post("/jenis", status_code=201)
async def buat_jenis(payload: JenisIn, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "bs", "configure")
    jenis = await bs_karung.buat_jenis(payload.nama, payload.fabric_type, actor)
    await audit(actor.get("name", ""), "bs_jenis_dibuat", "product", jenis["id"], {"nama": jenis["name"]})
    return jenis


@router.get("/karung")
async def karung_spk(request: Request, mko_id: str = "") -> List[Dict[str, Any]]:
    await require_permission(request, "bs", "view")
    ctx = await entity_ctx(request)
    if not mko_id:
        raise HTTPException(status_code=400, detail={"code": "SPK_WAJIB", "message": "Pilih SPK-nya."})
    return await bs_karung.karung_per_spk(mko_id, list(ctx.allowed_entity_ids), ctx.warehouse_ids)


@router.post("/karung", status_code=201)
async def terima_karung(payload: TerimaKarungIn, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "bs", "create")
    ctx = await entity_ctx(request)
    if payload.sumber not in ("makloon", "stok_awal"):   # `regrade` hanya dari `bs_regrade` (bukan lewat layar ini)
        raise HTTPException(status_code=400, detail={"code": "SUMBER_TIDAK_DIKENAL",
                                                     "message": "Asal karung tidak dikenal."})
    if payload.sumber == "makloon":
        spk = await db.makloon_orders.find_one({"id": payload.mko_id}, {"_id": 0}) if payload.mko_id else None
        if not spk or spk.get("entity_id") not in ctx.allowed_entity_ids:
            raise HTTPException(status_code=404, detail={"code": "SPK_TIDAK_DITEMUKAN",
                                                         "message": "SPK tidak ditemukan."})
        if spk.get("status") == "cancelled":
            raise bs_karung.galat(409, "SPK_BATAL", nomor=spk.get("mko_number") or spk["id"])
        entity_id = spk["entity_id"]
    else:
        entity_id = pt_isian(ctx, payload.entity_id or "") if ctx.lintas_pt_gudang \
            else resolve_requested_entity(ctx, payload.entity_id)   # G3-A — karung baru: PT-nya disebut di formulir
    await _pagar_lokasi(actor, [], "menerima karung BS di gudang ini", (payload.warehouse_id,))   # G3-A
    await whscope.assert_usable(payload.warehouse_id, entity_id, action="menerima karung BS")
    rows = await bs_karung.terima_karung(
        entity_id=entity_id, sumber=payload.sumber, karung=[k.model_dump() for k in payload.karung],
        warehouse_id=payload.warehouse_id, bin_id=payload.bin_id,
        mko_id=payload.mko_id if payload.sumber == "makloon" else "", step_seq=payload.step_seq,
        catatan=payload.catatan, actor=actor, kunci=payload.kunci)
    await audit(actor.get("name", ""), "bs_karung_diterima", "inventory_roll", rows[0]["id"] if rows else "",
                {"jumlah": len(rows), "sumber": payload.sumber, "mko_id": payload.mko_id,
                 "total_kg": round(sum(float(r.get("weight_kg") or 0) for r in rows), 2)},
                scope_entity_id=entity_id)
    return {"karung": [{"id": r["id"], "nomor": r["roll_no"], "product_id": r["product_id"],
                        "berat_kg": r["weight_kg"], "status": r["status"]} for r in rows],
            "jumlah": len(rows), "total_kg": round(sum(float(r.get("weight_kg") or 0) for r in rows), 2)}


@router.post("/turunkan")
async def turunkan_ke_bs(payload: TurunkanIn, request: Request) -> Dict[str, Any]:
    """Turunkan ke BS: hasil `roll` (tetap roll, grade BS) atau `karung` (roll habis menjadi karung kiloan)."""
    actor = await require_permission(request, "bs", "create")
    await _pagar_lokasi(actor, payload.roll_ids, "menurunkan barang di gudang ini ke BS",
                        (payload.warehouse_id,) if payload.hasil == "karung" else ())   # GRG-BSK-FIX (M9)
    if payload.hasil == "karung" and payload.warehouse_id.strip():
        # GRG-BSK-FIX — gudang karung pilihan wajib boleh dipakai PT barangnya (penjaga statik E4.1
        # `audit_warehouse_scope` membaca badan endpoint; layanan memeriksa hal yang sama sebelum menulis).
        pertama = await db.inventory_rolls.find_one({"id": (payload.roll_ids or [""])[0]},
                                                    {"_id": 0, "owner_entity_id": 1}) or {}
        if pertama.get("owner_entity_id") in (await entity_ctx(request)).allowed_entity_ids:   # di luar PT → 404 layanan
            await whscope.assert_usable(payload.warehouse_id.strip(), pertama["owner_entity_id"],
                                        action="menyimpan karung BS")
    hasil = await bs_regrade.turunkan_ke_bs(
        roll_ids=payload.roll_ids, hasil=payload.hasil, alasan=payload.alasan, actor=actor, kunci=payload.kunci,
        karung=[k.model_dump() for k in payload.karung], warehouse_id=payload.warehouse_id)
    rolls = hasil["rolls"]
    await audit(actor.get("name", ""), "bs_turun_mutu", "inventory_roll", rolls[0]["id"] if rolls else "",
                {"hasil": payload.hasil, "roll": [r.get("roll_no") for r in rolls],
                 "karung": [k.get("roll_no") for k in hasil["karung"]], "kunci": payload.kunci},
                reason=payload.alasan, scope_entity_id=(rolls[0].get("owner_entity_id") if rolls else "") or "")
    lihat = await has_permission(actor, "costing", "view")
    return {"rolls": [{"id": r["id"], "nomor": r.get("roll_no"), "grade": r.get("grade"), "status": r.get("status"),
                       "length_remaining": r.get("length_remaining"), "unit": r.get("unit")} for r in rolls],
            "karung": [{"id": k["id"], "nomor": k.get("roll_no"), "product_id": k.get("product_id"),
                        "berat_kg": k.get("weight_kg"), "status": k.get("status")} for k in hasil["karung"]],
            "penurunan": [_penurunan(d, lihat) for d in hasil["penurunan"]]}


@router.post("/turunkan-nilai")
async def turunkan_nilai(payload: TurunkanNilaiIn, request: Request) -> Dict[str, Any]:
    """Turunkan nilai roll BS yang masih bernilai (saringan "Masih bernilai")."""
    actor = await require_permission(request, "bs", "approve")
    await _pagar_lokasi(actor, payload.roll_ids, "menurunkan nilai barang BS di gudang ini")   # GRG-BSK-FIX (M9)
    docs = await bs_regrade.turunkan_nilai_manual(payload.roll_ids, alasan=payload.alasan, actor=actor,
                                                  kunci=payload.kunci)
    await audit(actor.get("name", ""), "bs_turun_nilai", "inventory_roll", docs[0]["roll_id"] if docs else "",
                {"roll": [d.get("roll_no") for d in docs], "kunci": payload.kunci,
                 "total": round(sum(float(d.get("selisih") or 0) for d in docs), 2)},
                reason=payload.alasan, scope_entity_id=(docs[0].get("entity_id") if docs else "") or "")
    lihat = await has_permission(actor, "costing", "view")
    return {"penurunan": [_penurunan(d, lihat) for d in docs], "jumlah": len(docs)}


# ── BSK-T10 — Penghapusan BS ─────────────────────────────────────────────────────────────────────────────────────────
class AjukanHapusIn(BaseModel):
    roll_ids: List[str] = Field(default_factory=list, max_length=500)
    alasan: str = Field("", max_length=1000)
    entity_id: str = ""
    kunci: str = Field(..., min_length=1, max_length=120)


class PutuskanHapusIn(BaseModel):
    setuju: bool
    alasan: str = Field("", max_length=1000)
    sisihan_dilihat: List[str] = Field(default_factory=list, max_length=500)   # PP-06 — barang sisihan yang sudah disebut ke penyetujunya


_BARANG_HAPUS = ("roll_id", "roll_no", "bentuk", "product_id", "qty", "unit", "status_sebelum", "hasil")


def _hapus(d: Dict[str, Any], lihat_nilai: bool, pt: Dict[str, str],
           produk: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    """Dokumen penghapusan untuk layar (`pt` = nama PT per id). `produk` (rincian) = nama produk per id → baris `items`
    ikut dikirim."""
    out = {k: d.get(k) for k in ("id", "number", "entity_id", "status", "alasan", "diajukan_oleh", "diajukan_pada",
                                 "diputus_oleh", "diputus_pada", "alasan_putusan", "tanggal", "gl_status", "gl_error")}
    out.update({"pt": pt.get(d.get("entity_id"), ""), "jumlah_barang": len(d.get("items") or []),
                "dua_orang": bool((d.get("kontrol_potret") or {}).get("dua_orang")),
                "total_nilai": d.get("total_nilai") if lihat_nilai else None,
                "nilai_dihapus": d.get("nilai_dihapus") if lihat_nilai else None})
    if produk is not None:
        out["items"] = [{**{k: it.get(k) for k in _BARANG_HAPUS}, "produk": produk.get(it.get("product_id"), ""),
                         **({"nilai": it.get("nilai")} if lihat_nilai else {})} for it in d.get("items") or []]
    return out


async def _hapus_rinci(d: Dict[str, Any], actor: Dict[str, Any]) -> Dict[str, Any]:
    pids = list({it.get("product_id") for it in d.get("items") or [] if it.get("product_id")})
    produk = {p["id"]: p.get("name", "") for p in await db.products.find(
        {"id": {"$in": pids}}, {"_id": 0, "id": 1, "name": 1}).to_list(len(pids) + 1)}
    out = _hapus(d, await has_permission(actor, "costing", "view"), await whscope.entity_name_map(), produk)
    sisih = await bs_penghapusan.disisihkan(d) if d.get("status") == "menunggu" else {}      # PP-06 — penyetuju melihat untuk siapa barangnya disisihkan
    for it in out["items"]:
        it["disisihkan_untuk"] = sisih.get(it["roll_id"], "")
    return out


@router.post("/penghapusan")
async def ajukan_hapus(payload: AjukanHapusIn, request: Request) -> Dict[str, Any]:
    """Ajukan hapus barang BS (status `available`/`damaged`, tidak dipesan); barang ditahan sampai diputus."""
    actor = await require_permission(request, "bs", "create")
    ctx = await entity_ctx(request)
    if ctx.lintas_pt_gudang:   # G3-A/T-41 — PT dari pemilik barangnya, bukan pilihan di layar
        per_pt = await pt_dari_roll(ctx, payload.roll_ids, aksi="mengajukan hapus barang BS di gudang ini")
        if len(per_pt) > 1:
            raise HTTPException(status_code=400, detail=(
                "Barang yang dipilih milik lebih dari satu PT. Ajukan satu per PT, karena nilainya dihapus dari buku PT pemiliknya."))
        eid = next(iter(per_pt), "") or resolve_requested_entity(ctx, payload.entity_id)
    else:
        eid = resolve_requested_entity(ctx, payload.entity_id)
    await _pagar_lokasi(actor, payload.roll_ids, "mengajukan hapus barang BS di gudang ini")   # GRG-BSK-FIX (M9)
    doc = await bs_penghapusan.ajukan(entity_id=eid, roll_ids=payload.roll_ids, alasan=payload.alasan, actor=actor,
                                      kunci=payload.kunci)
    await audit(actor.get("name", ""), "bs_hapus_diajukan", "bs_penghapusan", doc["id"],
                {"number": doc.get("number"), "barang": [it.get("roll_no") for it in doc.get("items") or []],
                 "kunci": payload.kunci}, reason=doc.get("alasan") or "", scope_entity_id=eid)
    return await _hapus_rinci(doc, actor)


@router.get("/penghapusan")
async def daftar_hapus(request: Request, status: str = "", page: int = 1, page_size: int = 50,
                       entity_id: Optional[str] = None) -> Dict[str, Any]:
    actor = await require_permission(request, "bs", "view")
    ctx = await entity_ctx(request)
    from entity_scope import cakupan_daftar   # G3-A
    flt = await cakupan_daftar("bs_penghapusan", {}, ctx, entity_id)
    hasil = await bs_penghapusan.daftar(flt, status=status, page=page, page_size=page_size)
    lihat, pt = await has_permission(actor, "costing", "view"), await whscope.entity_name_map()
    return {**hasil, "items": [_hapus(d, lihat, pt) for d in hasil["items"]]}


@router.get("/penghapusan/{doc_id}")
async def rinci_hapus(doc_id: str, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "bs", "view")
    ctx = await entity_ctx(request)
    doc = await bs_penghapusan.ambil(doc_id)
    if not doc:
        raise bs_penghapusan.galat(404, "PENGHAPUSAN_TIDAK_DITEMUKAN")
    await pastikan_akses(doc, "bs_penghapusan", ctx)
    return await _hapus_rinci(doc, actor)


@router.post("/penghapusan/{doc_id}/putuskan")
async def putuskan_hapus(doc_id: str, payload: PutuskanHapusIn, request: Request) -> Dict[str, Any]:
    """Setujui (barang habis, beban penghapusan bila bernilai) atau tolak (alasan wajib, barang kembali)."""
    actor = await require_permission(request, "bs", "approve")
    doc = await bs_penghapusan.putuskan(doc_id, setuju=payload.setuju, alasan=payload.alasan, actor=actor,
                                         sisihan_dilihat=payload.sisihan_dilihat)
    await audit(actor.get("name", ""), "bs_hapus_disetujui" if payload.setuju else "bs_hapus_ditolak", "bs_penghapusan",
                doc_id, {"number": doc.get("number"), "status": doc.get("status"), "gl_status": doc.get("gl_status")},
                reason=payload.alasan, scope_entity_id=doc.get("entity_id") or "")
    return await _hapus_rinci(doc, actor)
