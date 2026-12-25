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
from services import pintu_status
from core_utils import new_id, now_iso
from services import config_service
from services.tax_config_service import potret_dokumen
from services.amendment_service import is_issued
from services import atomic_claim as _saga
from services import so_approvals
from services import alokasi_pesanan as ap   # G1-D — kekurangan berubah: roll tahanan lot ikut dirapikan
from services.roll_service import rebuild_balance
from services.so_status import stage_fields
from services.special_order_status import angka

MOVING_DONE = ("dispatched", "completed", "cancelled")
PROGRES_GUDANG = ("confirmed", "partially_picked", "picked", "partially_shipped")
#: Roll yang baru dipesan, belum disentuh gudang. `committed` = stok yang tiba sesudah pesanan disetujui/mulai dikirim.
DIPESAN = ("reserved", "committed")
AKSI = "so_line_cancel"


class SoLineError(ValueError):
    pass


def line_of(order: Dict[str, Any], od_item_id: str) -> Dict[str, Any]:
    return next((i for i in order.get("items") or [] if i.get("special_order_item_id") == od_item_id), None)


def sudah_batal(order: Dict[str, Any], od_item_id: str) -> Dict[str, Any]:
    """Catatan batal baris ini bila barisnya sudah dikeluarkan (prosesnya terhenti sebelum item pesanan khususnya ditandai
    batal, lalu diteruskan): menekan Batal lagi tinggal menuntaskan sisi pesanan khususnya."""
    return {} if line_of(order, od_item_id) else next(
        (dict(e) for e in order.get("line_cancellations") or [] if e.get("special_order_item_id") == od_item_id), {})


async def check(order: Dict[str, Any], od_item_id: str) -> Dict[str, Any]:
    """Semua syarat — tanpa mengubah apa pun. Mengembalikan baris SO yang akan dibatalkan."""
    number = order.get("number") or order.get("id")
    from services import so_cancel_service   # BTP-3 (A2-4) — tahan selama permintaan batal/tutup sisa menunggu
    await so_cancel_service.assert_not_pending(order.get("id"))
    if sudah_batal(order, od_item_id):
        return {}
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
    from services.pesanan_tuntas import kunci_pesanan
    async with kunci_pesanan(order["id"], "batalkan barang"):   # G6-B — pesanannya dibaca sesudah kunci dipegang
        order = await db.sales_orders.find_one({"id": order["id"]}, {"_id": 0}) or order
        return await _batalkan_baris(order, od_item_id, reason, actor)


async def _batalkan_baris(order: Dict[str, Any], od_item_id: str, reason: str, actor: Dict[str, Any]) -> Dict[str, Any]:
    line = await check(order, od_item_id)
    if not line:
        entry = sudah_batal(order, od_item_id)
        cn = await db.credit_notes.find_one({"id": entry.get("credit_note_id") or "__none__"}, {"_id": 0})
        return {**entry, **({"credit_note": _ringkas(cn)} if cn else {})}
    issued, issued_why = await is_issued(order)   # dibaca SEBELUM baris keluar (dasar nota kredit)
    rolls = await db.inventory_rolls.find(
        {"reserved_ref.id": order["id"], "product_id": line.get("product_id"), "status": {"$in": list(DIPESAN)}},
        {"_id": 0}).to_list(1000)
    # G7-T — semua yang tidak bisa dibaca lagi sesudah barisnya keluar ditulis sebagai niat bersama klaimnya.
    kunci = await _saga.claim_terbaca(
        "sales_orders", order, AKSI, precondition={"status": order["status"]}, actor=actor.get("name", ""), niat={
            "entry_id": new_id("slc"), "item": od_item_id, "reason": reason, "waktu": now_iso(),
            "pelaku": {k: actor.get(k) for k in ("id", "name", "role")}, "terbit": (issued_why or "sudah terbit") if issued else "",
            "baris": {k: line.get(k) for k in ("product_id", "sku", "product_name", "quantity", "unit", "price", "line_total",
                                               "subtotal")},
            "dari": {k: order.get(k) for k in ("status", "grand_total", "ppn_amount")},
            "roll": [[r["id"], round(float(r.get("length_remaining", 0) or 0), 2), r.get("warehouse_id"), r.get("owner_entity_id")]
                     for r in rolls]})
    try:
        return await _jalankan(kunci, actor)
    except Exception as exc:
        await _saga.mark_failed("sales_orders", order["id"], str(getattr(exc, "detail", exc)))
        raise


async def lanjutkan_batal_baris(doc: Dict[str, Any], _aktor: Dict[str, Any]) -> Dict[str, Any]:
    """G7-T — teruskan pembatalan baris yang prosesnya mati (sisi pesanan penjualan)."""
    from services import niat
    from services.pesanan_tuntas import kunci_pesanan
    async with kunci_pesanan(doc["id"], "batalkan barang"):
        kunci = await niat.ambil_kunci("sales_orders", doc, AKSI)
        return await _jalankan(kunci, kunci[_saga.LOCK]["niat"]["pelaku"])


async def _jalankan(order: Dict[str, Any], actor: Dict[str, Any]) -> Dict[str, Any]:
    """Langkah batal baris di bawah klaimnya; tiap langkah aman diulang."""
    kunci = order[_saga.LOCK]
    n, who, oid = kunci["niat"], actor.get("name", ""), order["id"]
    pid, reason = n["baris"]["product_id"], n["reason"]
    if not any(e.get("id") == n["entry_id"] for e in order.get("line_cancellations") or []):
        await _keluarkan(order, n, who)
        order = await db.sales_orders.find_one({"id": oid}, {"_id": 0})
    entry = next(dict(e) for e in order["line_cancellations"] if e.get("id") == n["entry_id"])
    # entri harga khusus produk ini sudah ikut dibatalkan bersama barisnya; dokumennya menyusul
    gugur = [p for p in order.get("pending_approvals") or [] if p.get("status") == "cancelled" and p.get("product_id") == pid]
    await so_approvals.cancel_price_docs(db, gugur, f"Item Pesanan Khusus dibatalkan: {reason}", who)
    if n["terbit"]:   # keputusan owner 2026-10-21 — SO terbit → nota kredit menunggu Finance
        from services import od_cancel_credit_note as occn
        cn = await db.credit_notes.find_one({"order_id": oid, "source": occn.SOURCE, "special_order_item_id": n["item"]}, {"_id": 0})
        cn = cn or await occn.create({**order, **n["dari"]}, order, n["baris"], reason, who, n["terbit"], n["item"])
        await db.sales_orders.update_one({"id": oid, "line_cancellations.id": entry["id"]},
                                         {"$set": {"line_cancellations.$.credit_note_id": cn["id"],
                                                   "line_cancellations.$.credit_note_number": cn["number"]}})
        entry["credit_note"] = _ringkas(cn)
    if n["dari"]["status"] in PROGRES_GUDANG:   # G1-H — jumlah & sisa kiriman tidak lagi menghitung barang yang batal
        from services.fulfillment_status import recompute_so_status
        await recompute_so_status(oid)
    # G2-A T2 (10-CC-02) — nilai pesanan turun: jadwal tagihan + kode bayar ikut nilai baru (tidak melempar)
    from services import billing_schedule_service as _bss
    await _bss.kait_aman("batal item pesanan khusus", _bss.on_order_changed, oid, actor)
    from services import faktur_koreksi
    await faktur_koreksi.segarkan_aman(oid)
    await _saga.release("sales_orders", oid, kunci["token"])
    return entry


def _ringkas(cn: Dict[str, Any]) -> Dict[str, Any]:
    return {k: cn[k] for k in ("id", "number", "status", "gross_amount", "excess_payment")}


async def _keluarkan(order: Dict[str, Any], n: Dict[str, Any], who: str) -> None:
    """Roll dilepas, tugas ambil ditutup, lalu barisnya keluar dari pesanan (satu tulisan, bersama catatannya)."""
    pid, reason, stamp, oid = n["baris"]["product_id"], n["reason"], n["waktu"], order["id"]
    from services import roll_state as _rs   # FIX-10 (SSOT-1) — satu penulis status roll
    for r in await db.inventory_rolls.find(
            {"reserved_ref.id": oid, "product_id": pid, "status": {"$in": list(DIPESAN)}}, {"_id": 0}).to_list(1000):
        await _rs.transition(r["id"], "available", from_=r["status"], actor=who, action=AKSI,
                             reason=f"baris pesanan dibatalkan: {reason}",
                             ref={"type": "sales_order", "id": oid, "no": order.get("number", "")},
                             extra_filter={"reserved_ref.id": oid}, extra_set={"reserved_ref": None},
                             rebuild=False)   # saldo segmen dibangun ulang di bawah
        await db.inventory_movements.insert_one({
            "id": new_id("mov"), "product_id": pid, "warehouse_id": r.get("warehouse_id"),
            "owner_entity_id": r.get("owner_entity_id"), "movement_type": "release_reservation",
            "quantity": round(float(r.get("length_remaining", 0) or 0), 2), "unit": r.get("unit", ""), "lot": r.get("lot", ""),
            "roll_id": r["id"], "qty_rolls": 1, "source_document": oid, "timestamp": stamp,
            "note": f"Baris SO dibatalkan (item Pesanan Khusus batal) oleh {who}: {reason}"})
    for wid, eid in {(w, e) for _, _, w, e in n["roll"]}:
        await rebuild_balance(pid, wid, eid)
    sebab = "Baris SO dibatalkan (item Pesanan Khusus batal)"
    await pintu_status.tulis_banyak("wms_tasks",
        {"order_id": oid, "product_id": pid, "flow_type": "outbound", "status": {"$nin": list(MOVING_DONE)}},
        {"$set": {"status": "cancelled", "cancel_reason": sebab, "cancelled_by": who, "updated_at": stamp}}, aktor=who, catatan=sebab)
    ditutup = await db.wms_tasks.count_documents({"order_id": oid, "product_id": pid, "status": "cancelled",
                                                  "cancel_reason": sebab, "updated_at": stamp})
    rest = [i for i in order.get("items") or [] if i.get("special_order_item_id") != n["item"]]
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
    pa = [dict(p) for p in order.get("pending_approvals") or []]
    if so_approvals.cancel_for_removed_products(pa, [pid], f"Item Pesanan Khusus dibatalkan: {reason}", who):
        patch["pending_approvals"] = pa
        patch.update(so_approvals.approval_fields({**order, **patch}, require_validation=False))
    patch.update(stage_fields({**order, **patch}))
    baris = n["baris"]
    entry = {"id": n["entry_id"], "special_order_item_id": n["item"], "product_id": pid,
             "sku": baris["sku"] or "", "product_name": baris["product_name"] or "",
             "quantity": baris["quantity"], "unit": baris["unit"] or "", "line_total": baris["line_total"],
             "released_qty": round(sum(q for _, q, _, _ in n["roll"]), 2), "released_rolls": len(n["roll"]),
             "cancelled_tasks": ditutup, "grand_total_before": n["dari"]["grand_total"],
             "grand_total_after": patch.get("grand_total"), "by": who, "at": stamp, "reason": reason}
    await ap.simpan_pesanan({"id": oid}, {"$set": patch, "$push": {"line_cancellations": entry}})
