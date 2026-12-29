"""Backorder service (Sub-fase 1.6) — auto-fulfill lifecycle.

Saat barang masuk via Goods Receipt (inbound complete) membuat `inventory_rolls`
baru berstatus `available`, service ini mencoba **memenuhi otomatis** Sales Order
yang berstatus `waiting_stock` untuk (produk × entitas penjual) tersebut.

Prinsip:
- FIFO: order paling lama (created_at) dipenuhi lebih dulu (adil + anti-hoarding), sesudah pesanan yang memang
  dijanjikan kedatangan itu. Siapa mendapat roll mana diputuskan `hak_roll` (G5-B) dari roll dan antrean yang ada; pengisian
  hanya memindahkannya. Jadi pesanan baru, pengisian yang bersamaan, atau pemilik yang sedang terkunci tidak mengubahnya.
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
from contextvars import ContextVar
from typing import Any, Dict, Iterable, List, Optional
from db import db
from core_utils import new_id, now_iso
from services import alokasi_pesanan as ap
from services import baris_pesanan
from services.atomic_claim import LOCK, milik
from services.roll_state import BEBAS   # G3-C, PP-06 — roll yang ditahan atau disisihkan siapa pun tidak diambil
logger = logging.getLogger(__name__)


EPS = 0.01
# FIX-3b (FLW-OUT-2) — SO yang sudah mulai diambil/dikirim sebagian dengan sisa backorder TETAP bisa diisi (KN_16 §2
# "kirim sebagian → sisa jadi backorder"). Dulu daftar ini berhenti di `confirmed` → SO macet `partially_shipped`.
ACTIVE = ["waiting_stock", "reserved", "waiting_approval", "approved", "confirmed",
          "partially_picked", "picked", "partially_shipped"]
AKSI_ISI = "backorder_fill"
ISI_TERTUNDA = "backorder_fill_retry"   # G1-D — barang yang pengisiannya tertunda karena pesanannya sedang terkunci
COMMITTED_FLOW = ("approved", "confirmed", "partially_picked", "picked", "partially_shipped")
#: Sedang di dalam pengisian: simpanan yang terjadi di dalamnya tidak membagikan lagi (yang di luar yang melanjutkan).
_mengisi: ContextVar[bool] = ContextVar("mengisi_pending", default=False)
#: G3-C — id pesanan yang kabar pengisiannya digabung pemanggil (`roll_ditolak_pesanan`: satu kabar untuk roll yang diganti).
tanpa_kabar: ContextVar[str] = ContextVar("pending_tanpa_kabar", default="")


async def _fill_order(order: Dict[str, Any], product_id: str, owner_entity_id: str,
                      cap: Optional[float] = None, actor_name: str = "system",
                      reason: str = "Pending terisi saat barang masuk",
                      roll_ids: Optional[List[str]] = None, saring_lot: bool = False,
                      hanya_janji: bool = False, tunggu: float = 2.0) -> Dict[str, Any]:
    """G3 D4-BACKORDER-01 — demand SO DIKLAIM (kunci saga) lalu dibaca ULANG sebelum reservasi, sehingga
    dua pemenuhan bersamaan tidak sama-sama mereservasi kekurangan yang sama (80+80 > 100). G6-B — menunggu kunci bersama
    pesanannya juga: koreksi pesanan melepas klaimnya sebelum tugas gudangnya selesai disesuaikan.
    G5-B — `tunggu=0` = dicoba sekali saja (pemanggil sedang memegang kunci pesanan lain, jadi tidak boleh menunggu)."""
    from fastapi import HTTPException as _HE
    from services import atomic_claim as _saga
    from services.kunci_pesanan import kunci_pesanan
    terluar, tanda = not _mengisi.get(), _mengisi.set(True)
    try:
        async with kunci_pesanan(order["id"], "isi kekurangan stok", tunggu=tunggu):
            r = await _isi_terkunci(order, product_id, owner_entity_id, cap, actor_name, reason, roll_ids, saring_lot,
                                    hanya_janji, tunggu)
    except _HE as exc:
        if not _saga.sedang_dikunci(exc):
            raise
        r = await _sedang_sibuk(order["id"], product_id, cap)
    finally:
        _mengisi.reset(tanda)
    if terluar and not r.get("busy"):
        await _lanjutkan(owner_entity_id, product_id, [order["id"]], r["got"])
    return r


async def _lanjutkan(owner_entity_id: str, product_id: str, order_ids: Iterable[str], terisi: float) -> None:
    """Sesudah pengisian selesai dan kuncinya lepas: yang tiba selagi pesanannya diisi, lalu barang yang kini untuk pesanan lain
    karena pesanan ini sudah terpenuhi dari roll lain."""
    from services import pembagian
    if terisi > EPS and not pembagian.sedang_membagikan():
        await pembagian.tawarkan([(owner_entity_id, product_id)])
    await isi_yang_dilepas(order_ids)


async def _sedang_sibuk(order_id: str, product_id: str, cap: Optional[float]) -> Dict[str, Any]:
    if cap is None:   # pengisian otomatis: masih terkunci sesudah ditunggu → dicoba lagi terjadwal (`isi_yang_tertunda`)
        await db.sales_orders.update_one({"id": order_id}, {"$addToSet": {ISI_TERTUNDA: product_id}})
    return {"got": 0.0, "exhausted": False, "completed": False, "busy": True}


async def _isi_terkunci(order, product_id, owner_entity_id, cap, actor_name, reason, roll_ids, saring_lot,
                        hanya_janji, tunggu) -> Dict[str, Any]:
    from fastapi import HTTPException as _HE
    from services import atomic_claim as _saga
    try:
        # G1-D — pesanan yang sedang disimpan orang ditunggu sebentar; dulu langsung dilewati, sehingga barang yang baru
        # tiba jatuh ke antrean berikutnya atau menganggur.
        fresh = await (_saga.claim_tunggu if tunggu else _saga.claim)(
            "sales_orders", order["id"], AKSI_ISI, precondition={"status": {"$in": ACTIVE}}, actor=actor_name,
            niat={"product_id": product_id, "pt": owner_entity_id, "cap": cap, "reason": reason, "roll_ids": list(roll_ids or []),
                  "saring_lot": saring_lot, "hanya_janji": hanya_janji, "pelaku": {"name": actor_name}})
    except _HE:
        # FIX-3b (FLW-OUT-2) — bedakan "status tidak bisa diisi" dari "sedang dikunci proses lain" (dulu dua-duanya
        # "sedang diproses pemenuhan lain").
        cur = await db.sales_orders.find_one({"id": order["id"]}, {"_id": 0, "status": 1})
        st = (cur or {}).get("status")
        if st not in ACTIVE:
            return {"got": 0.0, "exhausted": False, "completed": False, "busy": False, "not_active": st or "?"}
        return await _sedang_sibuk(order["id"], product_id, cap)
    kunci = fresh[_saga.LOCK]
    try:
        r = await _fill_order_locked(fresh, product_id, owner_entity_id, cap, actor_name, reason, roll_ids, saring_lot, hanya_janji)
    except Exception:
        await _lepas_tanpa_catatan(order["id"], product_id, kunci["started_at"], untuknya=saring_lot)
        await _saga.release("sales_orders", order["id"], kunci["token"])
        raise
    # Server berhenti di tengahnya (`CancelledError` ikut): kuncinya tertinggal beserta niatnya, lalu `lanjutkan_isi`.
    await _saga.release("sales_orders", order["id"], kunci["token"])
    return r


async def _lepas_tanpa_catatan(order_id: str, product_id: str, sejak: str, untuknya: bool = False) -> float:
    """Roll dipegang dulu, pesanannya disimpan sesudahnya. Berhenti di antaranya = roll yang dipegang tidak tercatat di pesanan,
    dan mengisi lagi membuat pesanan 100 memegang 200. Yang dipegang pengisian ini (sejak kuncinya) tetapi tidak ada di
    `allocations` dilepas lagi bersama mutasinya. `untuknya` = roll itu memang datang atau dialihkan orang untuk pesanan ini:
    begitu lepas tetap disisihkan untuknya, supaya antrean tidak mendahului pengisian ulangnya. Aman diulang; pemanggil
    memegang kunci pesanannya. → panjang yang dilepas."""
    from services.roll_service import TAHAN_ALIH, _rollback_reserved, lanjutkan_belah
    from services.status_history import TIME_KEY
    await lanjutkan_belah(order_id)
    o = await db.sales_orders.find_one({"id": order_id}, {"_id": 0, "allocations": 1, "number": 1, LOCK: 1}) or {}
    if ((o.get(LOCK) or {}).get("langkah") or {}).get("simpan"):
        return 0.0
    tercatat = {x for a in o.get("allocations") or [] for r in a.get("rolls") or [] for x in (r.get("reservation_id"), r.get("roll_id"))}
    lepas, panjang = [], 0.0
    async for r in db.inventory_rolls.find(
            {"product_id": product_id, "$or": [{"reserved_ref.id": order_id, "status": "reserved"}, {"length_reservations.ref.id": order_id}]},
            {"_id": 0, "id": 1, "status": 1, "reserved_ref": 1, "length_remaining": 1, "length_reservations": 1, "status_history": 1,
             "created_at": 1}):
        kapan = max(str(r.get("created_at") or ""), str(((r.get("status_history") or [{}])[-1]).get(TIME_KEY) or ""))
        if r["status"] == "reserved" and (r.get("reserved_ref") or {}).get("id") == order_id and r["id"] not in tercatat and kapan >= sejak:
            lepas.append({"kind": "whole", "roll_id": r["id"]})
            panjang += float(r.get("length_remaining") or 0)
        for b in r.get("length_reservations") or []:
            if (b.get("ref") or {}).get("id") == order_id and b["id"] not in tercatat and str(b.get("created_at") or "") >= sejak:
                lepas.append({"kind": "length", "roll_id": r["id"], "reservation_id": b["id"]})
                panjang += float(b.get("qty") or 0)
    # Alokasinya disimpan sekali tulis, jadi semua mutasi sejak kuncinya ikut dibalik (id tetap), sebelum rollnya bebas.
    async for m in db.inventory_movements.find({"source_document": order_id, "movement_type": "reservation", "product_id": product_id,
                                                "timestamp": {"$gte": sejak}}, {"_id": 0}):
        await db.inventory_movements.update_one({"id": f"{m['id']}_lepas"}, {"$setOnInsert": {
            **m, "id": f"{m['id']}_lepas", "movement_type": "release_reservation", "timestamp": now_iso(),
            "note": "pengisian terputus sebelum pesanannya tersimpan"}}, upsert=True)
    if lepas:
        await _rollback_reserved(lepas, {"type": "sales_order", "id": order_id}, sisihkan={
            "type": "order", "id": order_id, "name": o.get("number") or "", "note": "Pengisiannya terputus, diisikan lagi", "by": "Sistem",
            "at": now_iso(), "source": TAHAN_ALIH} if untuknya else None)
        logger.warning("[backorder] %g %s dilepas dari pesanan %s: pengisiannya terputus", panjang, product_id, order_id)
    return round(panjang, 2)


async def lanjutkan_isi(doc: Dict[str, Any], _aktor: Dict[str, Any]) -> Dict[str, Any]:
    """G5-B — pengisian yang servernya mati di tengah (`niat.PELANJUT_KUNCI`). Pesanannya belum tersimpan: roll yang terlanjur
    dipegang dilepas, lalu diisi lagi dari awal. Sudah tersimpan: ekornya saja (tugas ambil, status roll, kabar) yang diulang."""
    from fastapi import HTTPException as _HE
    from services import atomic_claim as _saga, niat
    from services.kunci_pesanan import kunci_pesanan
    tanda = _mengisi.set(True)
    try:
        async with kunci_pesanan(doc["id"], "isi kekurangan stok"):
            order = await niat.ambil_kunci("sales_orders", doc, AKSI_ISI)
            kunci = order[_saga.LOCK]
            n, simpan = kunci["niat"], (kunci.get("langkah") or {}).get("simpan")
            try:
                if simpan:
                    await ap.rapikan(order)
                    await _ekor_isi(order, n["product_id"], simpan, kunci.get("by") or "system", n["reason"], ulang=True)
                else:
                    await _lepas_tanpa_catatan(order["id"], n["product_id"], kunci["sejak"], untuknya=n["saring_lot"])
            except Exception as exc:
                await _saga.mark_failed("sales_orders", order["id"], niat._pesan(exc))
                raise
            await _saga.release("sales_orders", order["id"], kunci["token"])
    finally:
        _mengisi.reset(tanda)
    pid, pt, dapat = n["product_id"], n["pt"], (simpan or {}).get("got", 0.0)
    if n["cap"] is None:   # otomatis: antreannya ikut terhenti, jadi pesanan sesudahnya dilanjutkan juga
        await auto_fulfill_backorders(pid, pt)
    elif not simpan:       # jumlah yang diputuskan orang
        try:
            dapat = (await _fill_order(order, pid, pt, n["cap"], kunci.get("by") or "system", n["reason"],
                                       n["roll_ids"] or None, n["saring_lot"], n["hanya_janji"]))["got"]
        except _HE as exc:   # roll pilihannya sudah diambil orang lain selagi terhenti: tetap Pending, dipilih lagi
            logger.warning("[backorder] pengisian %s tidak bisa diulang: %s", order.get("number"), exc.detail)
        if n["saring_lot"]:
            await lepas_sisa_alih(order["id"], pid, pt)
    else:
        await _lanjutkan(pt, pid, [order["id"]], dapat)
    return {"filled_qty": dapat}


async def lepas_sisa_alih(order_id: str, product_id: str, owner_entity_id: str) -> None:
    """Roll yang disisihkan untuk pesanan ini (dialihkan orang, `TAHAN_ALIH`) tetapi tidak terpakai olehnya: untuk antrean."""
    from services import pembagian
    from services.roll_service import TAHAN_ALIH, lepas_tahanan_lot
    if sisa := await db.inventory_rolls.distinct("id", {"product_id": product_id, "earmarked_for.id": order_id,
                                                        "earmarked_for.source": TAHAN_ALIH}):
        await lepas_tahanan_lot(order_id, sisa)
        await pembagian.tawarkan([(owner_entity_id, product_id)])


async def _fill_order_locked(order: Dict[str, Any], product_id: str, owner_entity_id: str,
                             cap: Optional[float] = None, actor_name: str = "system",
                             reason: str = "Pending terisi saat barang masuk",
                             roll_ids: Optional[List[str]] = None, saring_lot: bool = False,
                             hanya_janji: bool = False) -> Dict[str, Any]:
    """Isi backorder (produk) satu pesanan dari stok entitas. `cap` = batas qty (None = sebanyak mungkin).
    `roll_ids` (Trial 22 Okt E5) = roll pilihan Admin Sales, dipakai berurutan (roll terakhir dipotong bila perlu).
    `saring_lot` (G1-D) = roll itu datang khusus pesanan ini tanpa dipilih orang (antar-PT): yang lotnya belum disetujui
    toko tidak dicadangkan, tetapi ditandai untuk pesanan ini.
    `hanya_janji` (G5-B) = hanya roll dari kedatangan yang sudah dijanjikan ke pesanan ini, sebesar janjinya."""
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
        if cap is not None:
            need = min(need, round(cap - order_got, 2))
        if need <= EPS:
            continue
        if picked:
            if saring_lot:
                picked, tahan = await ap.saring_roll(ctx, product_id, picked, need)
                await _tahan_untuk_pesanan(order, tahan)
            allocs, _info = await _reserve_picked(ctx, product_id, owner_entity_id, picked, need, otomatis=saring_lot), {}
            # roll pilihan dipakai sekali; P1-G — barang di beberapa baris: sisanya untuk baris berikutnya, sebelum FIFO
            picked = await _masih_bebas(picked) if bo.get("line_id") else []
        else:
            # `cap` = jumlah yang diputuskan orang → penanda "tunggu satu lot" tidak menahannya; aturan lot tetap.
            allocs, _info = await ap.cadangkan(ctx, product_id, need, sebagian=True,
                                               tunggu=ap.tunggu_dari(bo) if cap is None else False, hanya_janji=hanya_janji)
        got = round(sum(float(a.get("quantity", 0) or 0) for a in allocs), 2)
        # G1-D — sisa yang hanya ada di lot lain (dihitung sesudah pencadangan ini). Toko yang memilih menunggu satu lot
        # tidak ditanya lagi, tetapi juga tidak menghentikan antrean pesanan berikutnya.
        sisa = round(float(bo.get("backorder_qty", 0) or 0) - got, 2)
        # `menunggu` = kekurangan pesanan INI, bukan stok habis: antrean berikutnya tetap dilayani (menunggu satu lot, ambil
        # sendiri dan sisanya ada di kota lain, atau wajib grade tertentu).
        menunggu = bool(bo.get("lot_wait") or _info.get("stock_elsewhere") or ctx.grade_wajib.get(product_id))
        tahanan = (ap.tahanan_lot(await ap.pratinjau(ctx, product_id, sisa))
                   if ctx.wajib_satu and sisa > EPS and not bo.get("lot_wait") else None)
        rendah = await ap.tahanan_mutu(ctx, product_id, sisa)   # LN-012 — kainnya ada, mutunya di bawah batas toko: bukan stok habis
        menunggu = menunggu or bool(rendah)
        if any((bo.get("mutu_tahan") or {}).get(k) != (rendah.get("mutu_tahan") or {}).get(k) for k in ("qty", "belum_diisi")):
            penanda_berubah = True
            bo.pop("mutu_tahan", None)
            bo.update(rendah)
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
            for f in ("lot_hold", "mutu_tahan", "lot_wait", "versi_wait", "kedatangan", "stok_sejak"):
                bo.pop(f, None)
        bo["updated_at"] = now_iso()
        if bo.get("line_id"):   # P1-G — barang ini ada di beberapa baris pesanan
            allocs = [{**a, "line_id": bo["line_id"]} for a in allocs]
        order["allocations"] = list(order.get("allocations", [])) + allocs
        new_allocs.extend(allocs)
        baris_pesanan.terisi(order, product_id, got, bo.get("line_id"))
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
    simpan = {"id": new_id("isi"), "got": round(order_got, 2), "alokasi": [a["id"] for a in new_allocs if a.get("id")],
              "dari": prev_status}
    if order.get(LOCK):   # satu tulisan dengan pesanannya: pelanjut tahu persis sudah sampai mana
        _bo_set[f"{LOCK}.langkah.simpan"] = simpan
    await ap.simpan_pesanan({"id": order["id"], **milik(order)}, {"$set": _bo_set, "$push": {"allocations": {"$each": new_allocs}}},
                            aktor=actor_name, catatan=reason, hanya_dari=prev_status)
    await _ekor_isi({**order, "status": new_status, "has_backorder": still_bo}, product_id, simpan, actor_name, reason)
    out["completed"] = not still_bo
    return out


async def _ekor_isi(order: Dict[str, Any], product_id: str, simpan: Dict[str, Any], actor_name: str, reason: str,
                    ulang: bool = False) -> None:
    """Sesudah pesanannya tersimpan: lepas ke gudang, komitmen roll, tugas ambil, jejak, dan kabar ke sales. `ulang` = dijalankan
    pelanjut; yang sudah sempat jalan tidak diulang. `simpan["id"]` menandai pengisian ini, jadi jejak dan kabarnya sekali saja
    walau servernya mati berkali-kali."""
    prev_status, new_status, new_allocs = simpan["dari"], order["status"], simpan["alokasi"]
    # Auto-commit (4a): order sudah approved/confirmed (atau sudah mulai diambil/dikirim) → roll baru langsung di-commit.
    if new_status in COMMITTED_FLOW:
        from services.roll_service import set_order_rolls_status
        await set_order_rolls_status(order["id"], "committed")
        # Trial 22 Okt — SO yang SUDAH punya tugas ambil: alokasi baru (mis. barang PO tiba di gudang lain) dulu
        # berkomitmen tanpa tugas ambil, lalu SO dianggap "Dikirim" penuh setelah tugas lama terkirim.
        tugas = {"order_id": order["id"], "flow_type": "outbound"}
        if ulang:
            bertugas = await db.wms_tasks.distinct("allocation_id", tugas)
            new_allocs = [a for a in new_allocs if a not in bertugas]
        if new_allocs and await db.wms_tasks.count_documents(tugas):
            from services.fulfillment_status import create_outbound_tasks_for_order, recompute_so_status
            await create_outbound_tasks_for_order(order["id"], actor_name, only_alloc_ids=set(new_allocs))
            await recompute_so_status(order["id"])
    from dependencies import audit
    pengisian = simpan.get("id") or ""
    if not (ulang and pengisian and await db.audit_logs.find_one(
            {"entity_type": "sales_order", "entity_id": order["id"], "after.pengisian": pengisian}, {"_id": 1})):
        await audit(actor_name, "backorder_auto_fulfilled", "sales_order", order["id"], {
            "product_id": product_id, "qty_fulfilled": simpan["got"],
            "status": new_status, "fully_fulfilled": not order.get("has_backorder"),
            "auto_committed": new_status in COMMITTED_FLOW, "pengisian": pengisian,
        }, reason, scope_entity_id=order.get("entity_id") or None)
    if tanpa_kabar.get() != order["id"]:
        try:
            from services import alert_ops_service as _ops
            await _ops.notify_backorder_ready(order, product_id, kind="fulfilled", qty=simpan["got"], pengisian=pengisian)
        except Exception as exc:  # noqa: BLE001 — notifikasi tidak boleh menggagalkan fulfillment
            logger.warning("[backorder] efek samping gagal diabaikan: %s", exc)  # KN-C10
    if prev_status == "waiting_stock" and new_status in ("reserved", "approved"):   # disetujui = mati sesudah diajukan
        # Trial 22 Okt (E8) — SO backorder murni yang sudah diperiksa Admin Sales dilepas otomatis saat stok tiba. Terakhir
        # (P2-B): kunci pengisian ini diganti kunci lepas ke gudang, jadi sesudahnya tidak ada lagi yang bisa diteruskan dari sini.
        from services import so_release_service as _rel
        await _rel.auto_release(order["id"], {"name": actor_name}, why="stok masuk")


#: Paling banyak sekian kali hitung ulang untuk satu barang: yang terisi bisa menggeser bagian pesanan berikutnya.
PUTARAN = 6


async def auto_fulfill_backorders(product_id: str, owner_entity_id: str, *, tunggu: float = 2.0,
                                  reason: str = "Pending terisi saat barang masuk") -> Dict[str, Any]:
    """Isikan roll bebas barang itu ke pesanan pemiliknya menurut `hak_roll`: pemilik janji kedatangan, lalu Pending tertua. Yang
    sedang dikunci orang tidak menahan yang lain dan tidak kehilangan bagiannya: dilewati dulu, dicoba sekali lagi di akhir,
    lalu diisi begitu kuncinya lepas (`isi_yang_dilepas`). Toko yang perlu ditanya soal lot ditandai di sini juga."""
    from services import hak_roll
    result: Dict[str, Any] = {
        "product_id": product_id, "owner_entity_id": owner_entity_id,
        "orders_touched": 0, "orders_completed": 0, "qty_fulfilled": 0.0,
    }
    tersentuh: set = set()
    selesai: set = set()
    dicoba: set = set()      # sudah dilayani; dicoba lagi hanya bila bagiannya bertambah
    sibuk: set = set()

    async def isi(oid: str, sabar: float) -> float:
        r = await _fill_order({"id": oid}, product_id, owner_entity_id, reason=reason, hanya_janji=True, tunggu=sabar)
        (sibuk.add if r.get("busy") else sibuk.discard)(oid)
        if r["got"] > EPS:
            tersentuh.add(oid)
            result["qty_fulfilled"] += r["got"]
            selesai.update({oid} if r["completed"] else ())
        return r["got"]

    tanda = _mengisi.set(True)
    try:
        async with ap.segarkan_sekali():
            for _ in range(PUTARAN):
                hak = await hak_roll.hitung([product_id], owner_entity_id)
                giliran = {so: sum(hak.milik(so, product_id).values()) for so, _, _ in [*hak.pemilik(), *hak.tanya]}
                giliran = {so: n for so, n in giliran.items() if so not in sibuk and (so, n) not in dicoba}
                if not giliran:
                    break
                for oid, n in giliran.items():
                    dicoba.add((oid, n))
                    await isi(oid, 0)
            for oid in sorted(sibuk) if tunggu else ():
                await isi(oid, tunggu)
    finally:
        _mengisi.reset(tanda)
    if not _mengisi.get():
        await _lanjutkan(owner_entity_id, product_id, {so for so, _ in dicoba} - sibuk, result["qty_fulfilled"])
    result["orders_touched"], result["orders_completed"] = len(tersentuh), len(selesai)
    result["qty_fulfilled"] = round(result["qty_fulfilled"], 2)
    if result["orders_touched"]:
        result["cross_dock_rolls"] = await mark_cross_dock(product_id, owner_entity_id)
    try:   # VP-3 — sisanya bisa ditawarkan ke pesanan yang menunggu versi lain dari warna yang sama
        from services.versi_warna import kabari_versi_lain
        await kabari_versi_lain(product_id, owner_entity_id)
    except Exception as exc:  # noqa: BLE001 — pemberitahuan tidak boleh menggagalkan pemenuhan
        logger.warning("[backorder] kabar versi lain gagal diabaikan: %s", exc)
    return result


async def tandai_tertunda(order_id: str, product_id: str) -> None:
    """Pesanannya sedang dibuka orang: diisi begitu kuncinya lepas, atau sekarang bila ternyata sudah lepas."""
    from services.kunci_pesanan import KOLEKSI
    await db.sales_orders.update_one({"id": order_id}, {"$addToSet": {ISI_TERTUNDA: product_id}})
    if not (await db[KOLEKSI].find_one({"_id": order_id, "sampai": {"$gte": now_iso()}})
            or await db.sales_orders.find_one({"id": order_id, LOCK: {"$exists": True}}, {"_id": 1})):
        await isi_yang_dilepas([order_id])


async def isi_yang_dilepas(order_ids: Iterable[str]) -> None:
    """G5-B — kunci pesanan-pesanan ini baru saja lepas: barang yang tiba selagi terkunci dibagikan sekarang, tidak menunggu job."""
    from services import pembagian
    if _mengisi.get():
        return
    antre: List[tuple] = []
    for oid in order_ids:
        o = await db.sales_orders.find_one_and_update({"id": oid, ISI_TERTUNDA: {"$exists": True}}, {"$unset": {ISI_TERTUNDA: ""}},
                                                      {"_id": 0, "entity_id": 1, ISI_TERTUNDA: 1})
        antre += [((o or {}).get("entity_id") or "", pid) for pid in (o or {}).get(ISI_TERTUNDA) or []]
    if antre:
        await pembagian.tawarkan(antre)


async def isi_yang_tertunda() -> int:
    """G1-D — pesanan yang tadinya terkunci saat barangnya tiba: isi lagi. Dipanggil job "Barang Pending Siap".
    Tandanya dicabut lebih dulu; bila masih terkunci, `auto_fulfill_backorders` memasangnya lagi. → pasangan barang × PT."""
    from services import pembagian
    antre = set()
    while o := await db.sales_orders.find_one_and_update(
            {ISI_TERTUNDA: {"$exists": True}}, {"$unset": {ISI_TERTUNDA: ""}}, {"_id": 0, "entity_id": 1, ISI_TERTUNDA: 1}):
        antre |= {(o.get("entity_id") or "", pid) for pid in o[ISI_TERTUNDA]}
    if antre:
        await pembagian.bagikan(sorted(antre))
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
            {"id": {"$in": roll_ids}, "status": "available", **BEBAS},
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
        await ap.simpan_pesanan({"id": order_id, f"{_saga.LOCK}.token": token}, upd, bagikan=not pilih_sendiri)
    finally:
        await _saga.release("sales_orders", order_id, token)
    if baru:
        await audit(actor.get("name", ""), "so_lot_approved", "sales_order", order_id,
                    {"product_id": product_id, "lots": baru, "approved_by": penyetuju["approved_by"]}, penyetuju.get("note", ""))
    r = (await _fill_order({"id": order_id}, product_id, order.get("entity_id") or "", actor_name=actor.get("name", ""),
                           reason=f"Lot berbeda disetujui toko ({penyetuju['approved_by']})") if kurang > EPS and not pilih_sendiri else {"got": 0.0})
    return {"approved_lots": minta, "filled_qty": r["got"], "busy": bool(r.get("busy"))}


async def _masih_bebas(roll_ids: List[str]) -> List[str]:
    """Roll pilihan yang belum habis dibagikan, urutan pilihannya tetap."""
    from services.roll_service import free_length
    ada = {r["id"] async for r in db.inventory_rolls.find({"id": {"$in": roll_ids}, "status": "available"}, {"_id": 0}) if free_length(r) > EPS}
    return [x for x in roll_ids if x in ada]


async def _reserve_picked(ctx: "ap.KonteksPesanan", product_id: str, owner_entity_id: str, roll_ids: List[str],
                          need: float, otomatis: bool = False) -> List[Dict[str, Any]]:
    """Trial 22 Okt (E5) — cadangkan ROLL PILIHAN untuk SO (urutan pilihan; roll terakhir dipotong sebesar sisa
    kebutuhan). Roll yang bukan milik PT penjual / bukan produknya / tidak tersedia ditolak dengan pesan jelas.
    G5-B — hanya bagian yang belum dijanjikan ke pesanan lain; roll yang seluruhnya sudah dijanjikan ditolak, atau dilewati bila
    tidak ada orang yang memilihnya (`otomatis`)."""
    from fastapi import HTTPException as _HE
    from services import hak_roll
    from services.roll_service import allocations_from_reserved_rolls, free_length, record_reservation_movements
    hak = await hak_roll.hitung([product_id], owner_entity_id)
    order_id = ctx.order_id
    rows = {r["id"]: r for r in await db.inventory_rolls.find({"id": {"$in": roll_ids}}, {"_id": 0}).to_list(len(roll_ids))}
    lines, left = [], round(need, 2)
    for rid in roll_ids:
        r = rows.get(rid)
        if not r or r.get("product_id") != product_id or r.get("owner_entity_id") != owner_entity_id:
            raise _HE(status_code=400, detail=f"Roll {(r or {}).get('roll_no') or rid} bukan stok produk ini milik PT penjual.")
        if left <= EPS:
            break
        ada, sisih = free_length(r), hak.lain(rid, order_id)
        boleh = round(ada - sisih, 2)
        if sisih > EPS and boleh <= EPS:
            if otomatis:
                continue
            raise hak_roll.galat(hak.nomor(rid, order_id), r.get("roll_no") or rid, 0.0)
        take = round(min(boleh if boleh > EPS else float(r.get("length_remaining") or 0), left), 2)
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
