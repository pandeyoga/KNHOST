"""Backorder service (Sub-fase 1.6) — auto-fulfill lifecycle.

Saat barang masuk via Goods Receipt (inbound complete) membuat `inventory_rolls`
baru berstatus `available`, service ini mencoba **memenuhi otomatis** Sales Order
yang berstatus `waiting_stock` untuk (produk × entitas penjual) tersebut.

Prinsip:
- FIFO: order paling lama (created_at) dipenuhi lebih dulu (adil + anti-hoarding), sesudah pesanan yang memang
  dijanjikan kedatangan yang baru diterima (G5-B, `pasokan_bebas.sudah_tiba`).
- Owner-scoped: hanya order milik `owner_entity_id` yang sama (jaga invarian D3).
- Reservasi nyata lewat `alokasi_pesanan.cadangkan(sebagian=True)` (G1-D: konteks pesanan wajib — toko, aturan lot,
  lot kiriman sebelumnya, kota; atomic find_one_and_update → aman dari race). Sisa yang belum terpenuhi tetap
  tercatat sebagai backorder hingga GR berikutnya.
- Saat seluruh backorder sebuah order terpenuhi → status kembali ke `reserved`
  (lanjut alur approval normal).
- 2026-10 — Admin Sales juga bisa memenuhi SEBAGIAN dari stok sendiri (`fulfill_from_stock`).
- G1-D (keputusan pemilik 7) — toko "wajib satu lot": sisa yang hanya ada di lot lain TIDAK dicadangkan; baris
  kekurangan ditandai `lot_hold`, sales diberi tahu, dan antrean berikutnya tetap dilayani. Sesudah toko setuju
  (`setujui_lot`) sisanya langsung dicoba diisi.
"""
import logging
from typing import Any, Dict, List, Optional
from db import db
from core_utils import now_iso
from services import alokasi_pesanan as ap
logger = logging.getLogger(__name__)


EPS = 0.01
# FIX-3b (FLW-OUT-2) — SO yang sudah mulai diambil/dikirim sebagian dengan sisa backorder TETAP bisa diisi (KN_16 §2
# "kirim sebagian → sisa jadi backorder"). Dulu daftar ini berhenti di `confirmed` → SO macet `partially_shipped`.
ACTIVE = ["waiting_stock", "reserved", "waiting_approval", "approved", "confirmed",
          "partially_picked", "picked", "partially_shipped"]
ISI_TERTUNDA = "backorder_fill_retry"   # G1-D — barang yang pengisiannya tertunda karena pesanannya sedang terkunci
COMMITTED_FLOW = ("approved", "confirmed", "partially_picked", "picked", "partially_shipped")


async def _fill_order(order: Dict[str, Any], product_id: str, owner_entity_id: str,
                      cap: Optional[float] = None, actor_name: str = "system",
                      reason: str = "Pending terisi saat barang masuk",
                      roll_ids: Optional[List[str]] = None, saring_lot: bool = False,
                      jatah: Optional[float] = None) -> Dict[str, Any]:
    """G3 D4-BACKORDER-01 — demand SO DIKLAIM (kunci saga) lalu dibaca ULANG sebelum reservasi, sehingga
    dua pemenuhan bersamaan tidak sama-sama mereservasi kekurangan yang sama (80+80 > 100). G6-B — menunggu kunci bersama
    pesanannya juga: koreksi pesanan melepas klaimnya sebelum tugas gudangnya selesai disesuaikan."""
    from fastapi import HTTPException as _HE
    from services import atomic_claim as _saga
    from services.kunci_pesanan import kunci_pesanan
    try:
        async with kunci_pesanan(order["id"], "isi kekurangan stok", tunggu=2.0):
            return await _isi_terkunci(order, product_id, owner_entity_id, cap, actor_name, reason, roll_ids, saring_lot, jatah)
    except _HE as exc:
        if not _saga.sedang_dikunci(exc):
            raise
        return await _sedang_sibuk(order["id"], product_id, cap)


async def _sedang_sibuk(order_id: str, product_id: str, cap: Optional[float]) -> Dict[str, Any]:
    if cap is None:   # pengisian otomatis: masih terkunci sesudah ditunggu → dicoba lagi terjadwal (`isi_yang_tertunda`)
        await db.sales_orders.update_one({"id": order_id}, {"$addToSet": {ISI_TERTUNDA: product_id}})
    return {"got": 0.0, "exhausted": False, "completed": False, "busy": True}


async def _isi_terkunci(order, product_id, owner_entity_id, cap, actor_name, reason, roll_ids, saring_lot,
                        jatah) -> Dict[str, Any]:
    from fastapi import HTTPException as _HE
    from services import atomic_claim as _saga
    try:
        # G1-D — pesanan yang sedang disimpan orang ditunggu sebentar; dulu langsung dilewati, sehingga barang yang baru
        # tiba jatuh ke antrean berikutnya atau menganggur.
        fresh = await _saga.claim_tunggu("sales_orders", order["id"], "backorder_fill",
                                         precondition={"status": {"$in": ACTIVE}}, actor=actor_name)
    except _HE:
        # FIX-3b (FLW-OUT-2) — bedakan "status tidak bisa diisi" dari "sedang dikunci proses lain" (dulu dua-duanya
        # "sedang diproses pemenuhan lain").
        cur = await db.sales_orders.find_one({"id": order["id"]}, {"_id": 0, "status": 1})
        st = (cur or {}).get("status")
        if st not in ACTIVE:
            return {"got": 0.0, "exhausted": False, "completed": False, "busy": False, "not_active": st or "?"}
        return await _sedang_sibuk(order["id"], product_id, cap)
    try:
        return await _fill_order_locked(fresh, product_id, owner_entity_id, cap, actor_name, reason, roll_ids, saring_lot, jatah)
    finally:
        await _saga.release("sales_orders", order["id"], fresh[_saga.LOCK]["token"])


async def _fill_order_locked(order: Dict[str, Any], product_id: str, owner_entity_id: str,
                             cap: Optional[float] = None, actor_name: str = "system",
                             reason: str = "Pending terisi saat barang masuk",
                             roll_ids: Optional[List[str]] = None, saring_lot: bool = False,
                             jatah: Optional[float] = None) -> Dict[str, Any]:
    """Isi backorder (produk) satu pesanan dari stok entitas. `cap` = batas qty (None = sebanyak mungkin).
    `roll_ids` (Trial 22 Okt E5) = roll pilihan Admin Sales, dipakai berurutan (roll terakhir dipotong bila perlu).
    `saring_lot` (G1-D) = roll itu datang khusus pesanan ini tanpa dipilih orang (antar-PT): yang lotnya belum disetujui
    toko tidak dicadangkan, tetapi ditandai untuk pesanan ini.
    `jatah` (G5-B) = batas pengisian otomatis: jumlah yang dijanjikan kedatangan yang barangnya sudah ada, atau stok yang
    tersisa sesudah bagian pesanan yang sedang dikunci disisihkan."""
    batas = cap if cap is not None else jatah
    ctx = await ap.dari_pesanan(order)
    picked = list(roll_ids or [])
    order_got = 0.0
    exhausted = False
    terhalang: Optional[Dict[str, Any]] = None
    penanda_berubah = False
    new_allocs: List[Dict[str, Any]] = []   # KN-B07 — dikumpulkan untuk $push
    for bo in order.get("backorders", []):
        if bo.get("product_id") != product_id or bo.get("status") == "fulfilled":
            continue
        need = float(bo.get("backorder_qty", 0) or 0)
        if batas is not None:
            need = min(need, round(batas - order_got, 2))
        if need <= EPS:
            continue
        if picked:
            if saring_lot:
                picked, tahan = await ap.saring_roll(ctx, product_id, picked, need)
                await _tahan_untuk_pesanan(order, tahan)
            allocs, _info = await _reserve_picked(ctx, product_id, owner_entity_id, picked, need), {}
            picked = []   # roll pilihan dipakai sekali (baris backorder berikutnya → FIFO bila masih kurang)
        else:
            # `cap` = jumlah yang diputuskan orang → penanda "tunggu satu lot" tidak menahannya; aturan lot tetap.
            allocs, _info = await ap.cadangkan(ctx, product_id, need, sebagian=True,
                                               tunggu=bool(bo.get("lot_wait")) and cap is None)
        got = round(sum(float(a.get("quantity", 0) or 0) for a in allocs), 2)
        # G1-D — sisa yang hanya ada di lot lain (dihitung sesudah pencadangan ini). Toko yang memilih menunggu satu lot
        # tidak ditanya lagi, tetapi juga tidak menghentikan antrean pesanan berikutnya.
        sisa = round(float(bo.get("backorder_qty", 0) or 0) - got, 2)
        # `menunggu` = kekurangan pesanan INI, bukan stok habis: antrean berikutnya tetap dilayani (menunggu satu lot, atau
        # ambil sendiri dan sisanya ada di kota lain).
        menunggu = bool(bo.get("lot_wait")) or bool(_info.get("stock_elsewhere"))
        tahanan = (ap.tahanan_lot(await ap.pratinjau(ctx, product_id, sisa))
                   if ctx.wajib_satu and sisa > EPS and not bo.get("lot_wait") else None)
        if _beda_tahanan(bo.get("lot_hold"), tahanan):
            penanda_berubah = True
            bo["lot_hold"] = tahanan
            if not tahanan:
                bo.pop("lot_hold")
            else:
                terhalang = tahanan
        if got <= EPS:
            exhausted = not (tahanan or menunggu)   # terhalang aturan lot ≠ stok habis: antrean berikutnya dilayani
            break
        bo["reserved_qty"] = round(float(bo.get("reserved_qty", 0) or 0) + got, 2)
        bo["backorder_qty"] = round(float(bo.get("backorder_qty", 0) or 0) - got, 2)
        if bo["backorder_qty"] <= EPS:
            bo["backorder_qty"] = 0.0
            bo["status"] = "fulfilled"
            bo.pop("lot_hold", None)
            bo.pop("lot_wait", None)
        bo["updated_at"] = now_iso()
        order["allocations"] = list(order.get("allocations", [])) + allocs
        new_allocs.extend(allocs)
        for it in order.get("items", []):
            if it.get("product_id") == product_id:
                it["reserved_qty"] = round(float(it.get("reserved_qty", 0) or 0) + got, 2)
                it["backorder_qty"] = round(max(0.0, float(it.get("backorder_qty", 0) or 0) - got), 2)
        order_got += got
        if got + EPS < need:
            exhausted = not (tahanan or menunggu)
            break

    out = {"got": round(order_got, 2), "exhausted": exhausted, "completed": False, "lot_hold": terhalang}
    if terhalang:
        await _kabari_tahanan_lot(order, product_id, terhalang)
    if order_got <= EPS:
        if penanda_berubah or saring_lot:
            await ap.simpan_pesanan({"id": order["id"]}, {"$set": {"backorders": order["backorders"], "updated_at": now_iso()}})
        return out
    still_bo = any(float(b.get("backorder_qty", 0) or 0) > EPS for b in order.get("backorders", []))
    prev_status = order.get("status")
    # Decouple status dari backorder (Sub-fase 1.6.1)
    new_status = "reserved" if prev_status == "waiting_stock" else prev_status
    _bo_set = {"items": order["items"], "backorders": order["backorders"],
               "has_backorder": still_bo, "status": new_status, "updated_at": now_iso()}
    from services.so_status import stage_fields
    _bo_set.update(stage_fields({**order, **_bo_set}))
    await ap.simpan_pesanan({"id": order["id"]}, {"$set": _bo_set, "$push": {"allocations": {"$each": new_allocs}}},
                            aktor=actor_name, catatan=reason)
    if prev_status == "waiting_stock" and new_status == "reserved":
        # Trial 22 Okt (E8) — SO backorder murni yang sudah diperiksa Admin Sales dilepas otomatis saat stok tiba.
        from services import so_release_service as _rel
        await _rel.auto_release(order["id"], {"name": actor_name}, why="stok masuk")
    # Auto-commit (4a): order sudah approved/confirmed (atau sudah mulai diambil/dikirim) → roll baru langsung di-commit.
    if new_status in COMMITTED_FLOW:
        from services.roll_service import set_order_rolls_status
        await set_order_rolls_status(order["id"], "committed")
        # Trial 22 Okt — SO yang SUDAH punya tugas ambil: alokasi baru (mis. barang PO tiba di gudang lain) dulu
        # berkomitmen tanpa tugas ambil, lalu SO dianggap "Dikirim" penuh setelah tugas lama terkirim.
        if new_allocs and await db.wms_tasks.count_documents({"order_id": order["id"], "flow_type": "outbound"}):
            from services.fulfillment_status import create_outbound_tasks_for_order, recompute_so_status
            await create_outbound_tasks_for_order(order["id"], actor_name,
                                                  only_alloc_ids={a["id"] for a in new_allocs if a.get("id")})
            await recompute_so_status(order["id"])
    from dependencies import audit
    await audit(actor_name, "backorder_auto_fulfilled", "sales_order", order["id"], {
        "product_id": product_id, "qty_fulfilled": round(order_got, 2),
        "status": new_status, "fully_fulfilled": not still_bo,
        "auto_committed": new_status in COMMITTED_FLOW,
    }, reason)
    try:
        from services import alert_ops_service as _ops
        await _ops.notify_backorder_ready(
            {**order, "status": new_status}, product_id, kind="fulfilled", qty=round(order_got, 2))
    except Exception as exc:  # noqa: BLE001 — notifikasi tidak boleh menggagalkan fulfillment
        logger.warning("[backorder] efek samping gagal diabaikan: %s", exc)  # KN-C10
    out["completed"] = not still_bo
    return out


async def auto_fulfill_backorders(product_id: str, owner_entity_id: str) -> Dict[str, Any]:
    """Penuhi otomatis backorder untuk (produk × entitas) setelah stok baru masuk."""
    orders = await db.sales_orders.find(
        {"has_backorder": True, "status": {"$in": ACTIVE},
         "entity_id": owner_entity_id, "backorders.product_id": product_id},
        {"_id": 0},
    ).sort("created_at", 1).to_list(500)
    result: Dict[str, Any] = {
        "product_id": product_id, "owner_entity_id": owner_entity_id,
        "orders_touched": 0, "orders_completed": 0, "qty_fulfilled": 0.0,
    }
    # G5-B — yang dijanjikan kedatangan yang barangnya sudah ada dilayani dulu; sisanya antrean biasa, tertua dulu. Pesanan yang
    # dijanjikan tetapi sedang dikunci orang tidak kehilangan bagiannya: jumlah itu disisihkan dari antrean biasa, lalu
    # diisi oleh `isi_yang_tertunda`.
    from services.pasokan_bebas import sudah_tiba
    dijanjikan = await sudah_tiba(product_id, owner_entity_id) if orders else {}
    tersentuh: set = set()
    selesai: set = set()
    sibuk: Dict[str, float] = {}

    async def isi(order: Dict[str, Any], jatah: Optional[float]) -> Dict[str, Any]:
        r = await _fill_order(order, product_id, owner_entity_id, jatah=jatah)
        if r["got"] > EPS:
            tersentuh.add(order["id"])
            result["qty_fulfilled"] += r["got"]
            selesai.update({order["id"]} if r["completed"] else ())
        return r

    for order in (o for o in orders if o["id"] in dijanjikan):
        if (await isi(order, dijanjikan[order["id"]])).get("busy"):
            sibuk[order["id"]] = dijanjikan[order["id"]]
    for order in (o for o in orders if o["id"] not in sibuk):
        if order["id"] in selesai:
            continue
        jatah = round(await _stok_bebas(product_id, owner_entity_id) - sum(sibuk.values()), 2) if sibuk else None
        if (jatah is not None and jatah <= EPS) or (await isi(order, jatah))["exhausted"]:
            break
    result["orders_touched"], result["orders_completed"] = len(tersentuh), len(selesai)
    result["qty_fulfilled"] = round(result["qty_fulfilled"], 2)
    if result["orders_touched"]:
        result["cross_dock_rolls"] = await mark_cross_dock(product_id, owner_entity_id)
    return result


async def _stok_bebas(product_id: str, owner_entity_id: str) -> float:
    from services.roll_service import free_length
    return round(sum([max(free_length(r), 0.0) async for r in db.inventory_rolls.find(
        {"product_id": product_id, "owner_entity_id": owner_entity_id, "status": "available", "earmarked_for": {"$in": [None, ""]}},
        {"_id": 0, "length_remaining": 1, "length_reserved": 1})]), 2)


async def isi_yang_tertunda() -> int:
    """G1-D — pesanan yang tadinya terkunci saat barangnya tiba: isi lagi. Dipanggil job "Barang Pending Siap".
    Tandanya dicabut lebih dulu; bila masih terkunci, `auto_fulfill_backorders` memasangnya lagi. → pasangan barang × PT."""
    antre = set()
    while o := await db.sales_orders.find_one_and_update(
            {ISI_TERTUNDA: {"$exists": True}}, {"$unset": {ISI_TERTUNDA: ""}}, {"_id": 0, "entity_id": 1, ISI_TERTUNDA: 1}):
        antre |= {(pid, o.get("entity_id") or "") for pid in o[ISI_TERTUNDA]}
    for pid, ent in sorted(antre):
        await auto_fulfill_backorders(pid, ent)
    return len(antre)


async def mark_cross_dock(product_id: str, owner_entity_id: str) -> int:
    """UAT 24 Okt (P9.4b) — roll yang baru tiba (masih di tahap penerimaan/label) lalu langsung dicadangkan ke SO
    yang menunggu ditandai CROSS-DOCK: tidak masuk rak/putaway, langsung ke tugas ambil. Dulu routing tetap
    "store" & tahap tetap transit sehingga layar gudang menganggapnya barang untuk disimpan."""
    from core_utils import now_iso
    res = await db.inventory_rolls.update_many(
        {"product_id": product_id, "owner_entity_id": owner_entity_id, "status": "reserved",
         "journey.stage": {"$in": ["received_transit", "tag_printed", "tag_verified", "label_verified"]},
         "journey.routing": {"$ne": "cross_dock"}},
        {"$set": {"journey.routing": "cross_dock", "journey.stage": "cross_dock_ready",
                  "journey.updated_at": now_iso(), "updated_at": now_iso()}})
    return res.modified_count


def _beda_tahanan(lama: Optional[Dict[str, Any]], baru: Optional[Dict[str, Any]]) -> bool:
    return bool(lama) != bool(baru) or bool(baru and ((lama or {}).get("qty"), (lama or {}).get("lots"))
                                            != (baru["qty"], baru["lots"]))


async def _tahan_untuk_pesanan(order: Dict[str, Any], roll_ids: List[str]) -> None:
    """G1-D — roll yang datang khusus pesanan ini tetapi lotnya belum disetujui toko: ditandai milik pesanan ini
    (`earmarked_for`, penanda yang sudah dipakai mesin alokasi) supaya antrean lain tidak mengambilnya."""
    from services.roll_service import TAHAN_LOT
    if roll_ids:
        await db.inventory_rolls.update_many(
            {"id": {"$in": roll_ids}, "status": "available", "earmarked_for": {"$in": [None, ""]}},
            {"$set": {"earmarked_for": {"type": "order", "id": order["id"], "name": order.get("number", ""),
                                        "note": "Menunggu persetujuan toko atas lot berbeda", "by": "Sistem",
                                        "at": now_iso(), "source": TAHAN_LOT}, "updated_at": now_iso()}})


async def _kabari_tahanan_lot(order: Dict[str, Any], product_id: str, tahanan: Dict[str, Any]) -> None:
    try:
        from services import alert_ops_service as _ops
        await _ops.notify_backorder_ready(order, product_id, kind="lot", qty=float(tahanan["qty"]))
    except Exception as exc:  # noqa: BLE001 — pemberitahuan tidak boleh menggagalkan pemenuhan
        logger.warning("[backorder] pemberitahuan lot gagal diabaikan: %s", exc)


async def setujui_lot(order_id: str, product_id: str, penyetuju: Dict[str, str], actor: Dict[str, Any],
                      lots: Optional[List[str]] = None) -> Dict[str, Any]:
    """G1-D (keputusan pemilik 7) — catat persetujuan TOKO atas lot yang berbeda, lalu coba isi kekurangannya.
    `lots` kosong = semua lot yang sekarang menunggu persetujuan untuk barang itu. `lots` diisi = orang sedang memilih
    rollnya sendiri (Ganti Roll): persetujuan hanya dicatat, tidak ada yang diisi otomatis. Dua pencatatan bersamaan aman:
    pesanan diklaim, dan lot yang sudah disetujui tidak dicatat dua kali."""
    from fastapi import HTTPException as _HE
    from services import atomic_claim as _saga
    from dependencies import audit
    order = await db.sales_orders.find_one({"id": order_id}, {"_id": 0}) or {}
    item = next((i for i in order.get("items") or [] if i.get("product_id") == product_id), None)
    if not item:
        raise _HE(status_code=404, detail="Barang itu tidak ada di pesanan ini.")
    if order.get("status") not in ACTIVE:
        raise _HE(status_code=409, detail="Pesanan ini sudah selesai atau dibatalkan — persetujuan lot tidak diperlukan lagi.")
    order = await _saga.claim("sales_orders", order_id, "so_lot_approval", precondition={"status": {"$in": ACTIVE}},
                              actor=actor.get("name", ""))
    token = order[_saga.LOCK]["token"]
    try:
        ctx = await ap.dari_pesanan(order)
        kurang = round(sum(float(b.get("backorder_qty") or 0) for b in order.get("backorders") or []
                           if b.get("product_id") == product_id and b.get("status") != "fulfilled"), 2)
        minta = [x for x in dict.fromkeys(str(x).strip() for x in lots or []) if x]
        pilih_sendiri = bool(minta)
        if minta:   # nomor lot dari luar harus lot nyata barang ini (milik PT pesanan)
            nyata = await ap.lot_barang(ctx, product_id)
            asing = [x for x in minta if x not in nyata]
            if asing:
                raise _HE(status_code=400, detail=f"Nomor lot {', '.join(asing)} tidak ada pada barang ini.")
        if not minta:
            minta = await ap.lot_menunggu(ctx, product_id, kurang) if kurang > EPS else []
            if not minta:   # stoknya sudah diambil pesanan lain sejak ditandai: pakai lot yang tadi ditawarkan
                minta = [x["lot"] for b in order.get("backorders") or [] if b.get("product_id") == product_id
                         for x in (b.get("lot_hold") or {}).get("lots") or [] if x.get("lot")]
        baru = [x for x in dict.fromkeys(minta) if x not in ctx.disetujui(product_id)]
        if not minta:
            raise _HE(status_code=409, detail="Belum ada lot lain yang tersedia untuk barang ini, jadi belum ada yang perlu disetujui.")
        for b in order.get("backorders") or []:
            if b.get("product_id") == product_id:
                b.pop("lot_wait", None)      # pilihan toko berubah: tidak lagi menunggu satu lot
        upd: Dict[str, Any] = {"$set": {"backorders": order.get("backorders") or [], "updated_at": now_iso()}}
        catat = ap.catatan_persetujuan(product_id, baru, penyetuju, actor, "pesanan")
        if baru:
            upd["$push"] = {"lot_approvals": catat}
        await ap.simpan_pesanan({"id": order_id, f"{_saga.LOCK}.token": token}, upd)
    finally:
        await _saga.release("sales_orders", order_id, token)
    if baru:
        await audit(actor.get("name", ""), "so_lot_approved", "sales_order", order_id,
                    {"product_id": product_id, "lots": baru, "approved_by": penyetuju["approved_by"]}, penyetuju.get("note", ""))
    r = (await _fill_order({"id": order_id}, product_id, order.get("entity_id") or "", actor_name=actor.get("name", ""),
                           reason=f"Lot berbeda disetujui toko ({penyetuju['approved_by']})") if kurang > EPS and not pilih_sendiri else {"got": 0.0})
    return {"approved_lots": minta, "filled_qty": r["got"], "busy": bool(r.get("busy"))}


async def _reserve_picked(ctx: "ap.KonteksPesanan", product_id: str, owner_entity_id: str, roll_ids: List[str],
                          need: float) -> List[Dict[str, Any]]:
    """Trial 22 Okt (E5) — cadangkan ROLL PILIHAN untuk SO (urutan pilihan; roll terakhir dipotong sebesar sisa
    kebutuhan). Roll yang bukan milik PT penjual / bukan produknya / tidak tersedia ditolak dengan pesan jelas."""
    from fastapi import HTTPException as _HE
    from services.roll_service import allocations_from_reserved_rolls, record_reservation_movements
    order_id = ctx.order_id
    rows = {r["id"]: r for r in await db.inventory_rolls.find({"id": {"$in": roll_ids}}, {"_id": 0}).to_list(len(roll_ids))}
    lines, left = [], round(need, 2)
    for rid in roll_ids:
        r = rows.get(rid)
        if not r or r.get("product_id") != product_id or r.get("owner_entity_id") != owner_entity_id:
            raise _HE(status_code=400, detail=f"Roll {(r or {}).get('roll_no') or rid} bukan stok produk ini milik PT penjual.")
        if left <= EPS:
            break
        take = round(min(float(r.get("length_remaining") or 0), left), 2)
        lines.append({"roll_id": rid, "take_qty": take})
        left = round(left - take, 2)
    if not lines:
        return []
    from services import bs_penjualan as _bsp   # BSK — BS hanya ke Pesanan BS (R8); karung dijual utuh (R9)
    await _bsp.periksa_roll_pilihan(order_id, product_id, lines, rows)
    reserved = await ap.cadangkan_roll(ctx, product_id, lines)   # G1-D — lot berbeda butuh persetujuan toko
    whs = {w["id"]: w async for w in db.warehouses.find({}, {"_id": 0})}
    await record_reservation_movements(product_id, reserved, order_id, whs)
    return allocations_from_reserved_rolls(product_id, reserved, whs, status="allocated")


async def fulfill_from_stock(order_id: str, product_id: str, qty: float,
                             actor_name: str, roll_ids: Optional[List[str]] = None) -> float:
    """Keputusan Admin Sales: penuhi `qty` kekurangan dari stok entitas penjual. Return qty tercadang.
    Trial 22 Okt (E5) — `roll_ids` = roll yang DIPILIH Admin Sales (seperti pilih roll di pesanan); kosong = FIFO."""
    order = await db.sales_orders.find_one({"id": order_id}, {"_id": 0})
    if not order:
        return 0.0
    r = await _fill_order(order, product_id, order.get("entity_id") or "", cap=qty,
                          actor_name=actor_name, reason="Admin Sales: penuhi kekurangan dari stok",
                          roll_ids=roll_ids)
    if r.get("not_active"):
        from fastapi import HTTPException as _HE
        raise _HE(status_code=409, detail=(
            f"Pesanan berstatus '{r['not_active']}' — kekurangannya tidak bisa diisi dari stok lagi."))
    if r.get("busy"):
        from fastapi import HTTPException as _HE
        raise _HE(status_code=409, detail="Pesanan sedang diproses pemenuhan lain — coba lagi sebentar.")
    return r["got"]
