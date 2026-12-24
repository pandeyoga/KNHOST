"""FE-01 lanjutan (keputusan owner 2026-10-21) — batalkan SATU baris SO yang lahir dari item Pesanan Khusus.

Dipanggil oleh batal item OD sesudah SO dikonversi. Aturan (default implementer):
  * keputusan owner 2026-10-21: SO yang sudah "terbit" (`amendment_service.is_issued`: Faktur Pajak aktif,
    pembayaran masuk, sudah dikirim, pendapatan dijurnal) TETAP boleh — baris keluar dan lahir NOTA KREDIT otomatis
    berstatus menunggu Finance (`services/od_cancel_credit_note`), yang boleh dikoreksi/diterbitkan/dibatalkan Finance;
  * roll baris itu belum dipick/dikemas/dikirim (hanya yang baru dipesan, `reserved`/`committed`, yang boleh dilepas) dan
    tugas ambil gudang untuk baris itu belum mencatat qty terambil; sudah terkirim sebagian → Tutup sisa (G1-H);
  * produk baris itu tidak muncul di baris SO lain (reservasi per produk tidak bisa dipisah otomatis).
Efek: roll yang dipesan dilepas (pergerakan `release_reservation` + saldo dibangun ulang), tugas ambil yang
belum jalan dibatalkan, baris dikeluarkan dari SO, total dihitung ulang dengan mesin harga yang sama
(`compute_order_pricing`), jejak di `line_cancellations`. Semua syarat dicek SEBELUM ada perubahan.
"""
from typing import Any, Dict

from db import db
from core_utils import new_id, now_iso
from services import config_service
from services.tax_config_service import potret_dokumen
from services.amendment_service import is_issued
from services import alokasi_pesanan as ap   # G1-D — kekurangan berubah: roll tahanan lot ikut dirapikan
from services.roll_service import rebuild_balance
from services.so_status import stage_fields
from services.special_order_status import angka

MOVING_DONE = ("dispatched", "completed", "cancelled")
PROGRES_GUDANG = ("partially_picked", "picked", "partially_shipped")
#: Roll yang baru dipesan, belum disentuh gudang. `committed` = stok yang tiba sesudah pesanan disetujui/mulai dikirim.
DIPESAN = ("reserved", "committed")


class SoLineError(ValueError):
    pass


def line_of(order: Dict[str, Any], od_item_id: str) -> Dict[str, Any]:
    return next((i for i in order.get("items") or [] if i.get("special_order_item_id") == od_item_id), None)


async def check(order: Dict[str, Any], od_item_id: str) -> Dict[str, Any]:
    """Semua syarat — tanpa mengubah apa pun. Mengembalikan baris SO yang akan dibatalkan."""
    number = order.get("number") or order.get("id")
    from services import so_cancel_service   # BTP-3 (A2-4) — tahan selama permintaan batal/tutup sisa menunggu
    await so_cancel_service.assert_not_pending(order.get("id"))
    line = line_of(order, od_item_id)
    if not line:
        raise SoLineError(f"Baris SO {number} untuk item ini tidak ditemukan.")
    pid = line.get("product_id")
    if sum(1 for i in order.get("items") or [] if i.get("product_id") == pid) > 1:
        raise SoLineError("Produk yang sama ada di lebih dari satu baris SO — reservasinya tidak bisa dipisah "
                          "otomatis. Minta Admin Sales menyesuaikan SO.")
    # G1-H — sudah terkirim sebagian → Tutup sisa di pesanan penjualan (dulu disuruh retur, sementara Tutup sisa menunjuk ke sini).
    tugas = await db.wms_tasks.find({"order_id": order["id"], "product_id": pid, "flow_type": "outbound", "status": {"$ne": "cancelled"}},
                                    {"_id": 0, "status": 1, "shipped_qty": 1, "picked_qty": 1}).to_list(200)
    dikirim = round(sum(float(t.get("shipped_qty") or 0) for t in tugas), 2)
    dipesan = round(float(line.get("base_quantity", line.get("quantity", 0)) or 0), 2)
    if dikirim > 0.01:
        satuan = line.get("base_unit") or line.get("unit") or ""
        if dikirim + 0.01 >= dipesan:
            raise SoLineError("Barang ini sudah terkirim semua, jadi tidak bisa dibatalkan. Barang yang dikembalikan pelanggan dicatat lewat retur.")
        raise SoLineError(f"Barang ini sudah terkirim {angka(dikirim)} dari {angka(dipesan)} {satuan}. Hentikan sisanya lewat tombol Tutup sisa "
                          f"di pesanan penjualan {number}, bukan batal item.")
    diambil = await db.inventory_rolls.count_documents(
        {"reserved_ref.id": order["id"], "product_id": pid, "status": {"$nin": [*DIPESAN, "available"]}})
    if diambil or any(t.get("status") not in MOVING_DONE and float(t.get("picked_qty") or 0) > 0 for t in tugas):
        raise SoLineError("Barang ini sudah diambil gudang untuk dikirim, jadi tidak bisa dibatalkan per item. Biarkan gudang mengirim yang "
                          f"sudah diambil, lalu hentikan sisanya lewat tombol Tutup sisa di pesanan penjualan {number}.")
    return line


async def cancel_line(order: Dict[str, Any], od_item_id: str, reason: str, actor: Dict[str, Any]) -> Dict[str, Any]:
    from services.kunci_pesanan import kunci_pesanan
    async with kunci_pesanan(order["id"], "batalkan barang"):   # G6-B — pesanannya dibaca sesudah kunci dipegang
        order = await db.sales_orders.find_one({"id": order["id"]}, {"_id": 0}) or order
        return await _batalkan_baris(order, od_item_id, reason, actor)


async def _batalkan_baris(order: Dict[str, Any], od_item_id: str, reason: str, actor: Dict[str, Any]) -> Dict[str, Any]:
    line = await check(order, od_item_id)
    pid = line.get("product_id")
    who = actor.get("name", "")
    issued, issued_why = await is_issued(order)   # dibaca SEBELUM baris keluar (dasar nota kredit)
    from services import atomic_claim as _saga
    await _saga.claim_terbaca("sales_orders", order, "so_line_cancel",
                              precondition={"status": order["status"]}, actor=who)
    stamp = now_iso()
    rolls = await db.inventory_rolls.find(
        {"reserved_ref.id": order["id"], "product_id": pid, "status": {"$in": list(DIPESAN)}}, {"_id": 0}).to_list(1000)
    released, segments = 0.0, set()
    from services import roll_state as _rs   # FIX-10 (SSOT-1) — satu penulis status roll
    for r in rolls:
        await _rs.transition(r["id"], "available", from_=r["status"], actor=who, action="so_line_cancel",
                             reason=f"baris pesanan dibatalkan: {reason}",
                             ref={"type": "sales_order", "id": order["id"], "no": order.get("number", "")},
                             extra_filter={"reserved_ref.id": order["id"]}, extra_set={"reserved_ref": None},
                             rebuild=False)   # saldo segmen dibangun ulang di bawah
        qty = round(float(r.get("length_remaining", 0) or 0), 2)
        released = round(released + qty, 2)
        segments.add((r.get("warehouse_id"), r.get("owner_entity_id")))
        await db.inventory_movements.insert_one({
            "id": new_id("mov"), "product_id": pid, "warehouse_id": r.get("warehouse_id"),
            "owner_entity_id": r.get("owner_entity_id"), "movement_type": "release_reservation",
            "quantity": qty, "unit": r.get("unit", ""), "lot": r.get("lot", ""), "roll_id": r["id"], "qty_rolls": 1,
            "source_document": order["id"], "timestamp": stamp,
            "note": f"Baris SO dibatalkan (item Pesanan Khusus batal) oleh {who}: {reason}"})
    for wid, oid in segments:
        await rebuild_balance(pid, wid, oid)
    tasks = await db.wms_tasks.update_many(
        {"order_id": order["id"], "product_id": pid, "flow_type": "outbound", "status": {"$nin": list(MOVING_DONE)}},
        {"$set": {"status": "cancelled", "cancel_reason": "Baris SO dibatalkan (item Pesanan Khusus batal)",
                  "cancelled_by": who, "updated_at": stamp}})
    rest = [i for i in order.get("items") or [] if i.get("special_order_item_id") != od_item_id]
    priced = await config_service.compute_order_pricing(
        rest, entity_id=order.get("entity_id") or "",
        order_discount_percent=float(order.get("order_discount_percent", 0) or 0),
        tax_override=(order.get("tax_override") or None),
        snapshot=potret_dokumen(order))   # TX-T1 — aturan pajak saat pesanan dibuat
    patch: Dict[str, Any] = {k: v for k, v in priced.items() if k != "settings"}
    patch["allocations"] = [a for a in order.get("allocations") or [] if a.get("product_id") != pid]
    patch["backorders"] = [b for b in order.get("backorders") or [] if b.get("product_id") != pid]
    patch["has_backorder"] = any(float(b.get("backorder_qty", 0) or 0) > 0.01 for b in patch["backorders"])
    patch["is_split_warehouse"] = len({a.get("warehouse_id") for a in patch["allocations"]}) > 1
    patch["updated_at"] = stamp
    # Keputusan owner 2026-10-21 — entri harga khusus produk baris ini (menunggu/ditolak) ikut dibatalkan.
    from services import so_approvals
    pa = [dict(p) for p in order.get("pending_approvals") or []]
    dropped_sp = so_approvals.cancel_for_removed_products(
        pa, [pid], f"Item Pesanan Khusus dibatalkan: {reason}", who)
    if dropped_sp:
        patch["pending_approvals"] = pa
        patch.update(so_approvals.approval_fields({**order, **patch}, require_validation=False))
    patch.update(stage_fields({**order, **patch}))
    entry = {"id": new_id("slc"), "special_order_item_id": od_item_id, "product_id": pid,
             "sku": line.get("sku", ""), "product_name": line.get("product_name", ""),
             "quantity": line.get("quantity"), "unit": line.get("unit", ""), "line_total": line.get("line_total"),
             "released_qty": released, "released_rolls": len(rolls), "cancelled_tasks": tasks.modified_count,
             "grand_total_before": order.get("grand_total"), "grand_total_after": patch.get("grand_total"),
             "by": who, "at": stamp, "reason": reason}
    await ap.simpan_pesanan({"id": order["id"]}, {**_saga.finish_set(patch), "$push": {"line_cancellations": entry}})
    if dropped_sp:
        await so_approvals.cancel_price_docs(db, dropped_sp, f"Item Pesanan Khusus dibatalkan: {reason}", who)
    if issued:   # keputusan owner 2026-10-21 — SO terbit → nota kredit menunggu Finance
        from services import od_cancel_credit_note as occn
        cn = await occn.create(order, patch, line, reason, who, issued_why, od_item_id)
        entry["credit_note"] = {"id": cn["id"], "number": cn["number"], "status": cn["status"],
                                "gross_amount": cn["gross_amount"], "excess_payment": cn["excess_payment"]}
        await db.sales_orders.update_one({"id": order["id"], "line_cancellations.id": entry["id"]},
                                         {"$set": {"line_cancellations.$.credit_note_id": cn["id"],
                                                   "line_cancellations.$.credit_note_number": cn["number"]}})
    if order.get("status") in PROGRES_GUDANG:   # G1-H — jumlah & sisa kiriman tidak lagi menghitung barang yang batal
        from services.fulfillment_status import recompute_so_status
        await recompute_so_status(order["id"])
    # G2-A T2 (10-CC-02) — nilai pesanan turun: jadwal tagihan + kode bayar ikut nilai baru (tidak melempar)
    from services import billing_schedule_service as _bss
    await _bss.kait_aman("batal item pesanan khusus", _bss.on_order_changed, order["id"], actor)
    return entry
