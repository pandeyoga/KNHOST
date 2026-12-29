"""FE-01 lanjutan (keputusan owner 2026-10-21) — batalkan SATU baris SO yang lahir dari item Pesanan Khusus.

Dipanggil oleh batal item OD sesudah SO dikonversi. Aturan (default implementer):
  * keputusan owner 2026-10-21: SO yang sudah "terbit" (`amendment_service.is_issued`: Faktur Pajak aktif,
    pembayaran masuk, sudah dikirim, pendapatan dijurnal) TETAP boleh — baris keluar dan lahir NOTA KREDIT otomatis
    berstatus menunggu Finance (`services/od_cancel_credit_note`), yang boleh dikoreksi/diterbitkan/dibatalkan Finance;
  * barang baris itu belum dikirim; sudah terkirim sebagian → Tutup sisa (G1-H). G7-T2 — yang sudah DIAMBIL dari rak boleh
    dibatalkan, sama seperti membatalkan seluruh pesanan: rollnya masuk antrean Penempatan Rak. Dulu ditolak, dan
    satu-satunya jalan adalah mengirim barang yang tidak jadi dibeli;
  * produk baris itu tidak muncul di baris SO lain (reservasi per produk tidak bisa dipisah otomatis).
Efek: tugas ambilnya dibatalkan, roll yang dipesan dan panjang yang dicadangkan di roll yang belum dipotong dilepas
(`roll_service.release_order_rolls`), baris dikeluarkan dari SO, total dihitung ulang dengan mesin harga yang sama
(`compute_order_pricing`), jejak di `line_cancellations`. Semua syarat dicek SEBELUM ada perubahan.
"""
from typing import Any, Dict, List

from db import db
from core_utils import new_id, now_iso
from services import config_service
from services.tax_config_service import potret_dokumen
from services.amendment_service import is_issued
from services import atomic_claim as _saga
from services import so_approvals
from services import alokasi_pesanan as ap   # G1-D — kekurangan berubah: roll tahanan lot ikut dirapikan
from services.roll_service import RELEASABLE_HELD_STATUSES, dilepas_dari, release_order_rolls
from services.so_status import stage_fields
from services.special_order_status import angka

PROGRES_GUDANG = ("confirmed", "partially_picked", "picked", "partially_shipped")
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
    pid, milik = line.get("product_id"), _alokasi_baris(order, line)
    if milik is None:
        raise SoLineError(f"Barang ini ada di dua baris pesanan {number}, dan pembagian rollnya belum tercatat per baris (pesanan lama). "
                          f"Kirim dulu yang jadi, lalu hentikan sisanya lewat Tutup sisa di pesanan penjualan {number}.")
    # G1-H — sudah terkirim sebagian → Tutup sisa di pesanan penjualan (dulu disuruh retur, sementara Tutup sisa menunjuk ke sini).
    satu = {} if milik is SEMUA else {"allocation_id": {"$in": [a["id"] for a in milik]}}   # PP-27 — barang kembar: tugas barisnya saja
    tugas = await db.wms_tasks.find({"order_id": order["id"], "product_id": pid, "flow_type": "outbound", "status": {"$ne": "cancelled"}, **satu},
                                    {"_id": 0, "shipped_qty": 1, "saga_lock.action": 1}).to_list(200)
    dikirim = round(sum(float(t.get("shipped_qty") or 0) for t in tugas), 2)
    dipesan = round(float(line.get("base_quantity", line.get("quantity", 0)) or 0), 2)
    if dikirim > 0.01:
        satuan = line.get("base_unit") or line.get("unit") or ""
        if dikirim + 0.01 >= dipesan:
            raise SoLineError("Barang ini sudah terkirim semua, jadi tidak bisa dibatalkan. Barang yang dikembalikan pelanggan dicatat lewat retur.")
        raise SoLineError(f"Barang ini sudah terkirim {angka(dikirim)} dari {angka(dipesan)} {satuan}. Hentikan sisanya lewat tombol Tutup sisa "
                          f"di pesanan penjualan {number}, bukan batal item.")
    roll = {} if milik is SEMUA else {"id": {"$in": [e.get("roll_id") for a in milik for e in a.get("rolls") or []]}}
    if any(t.get("saga_lock") for t in tugas) or await db.inventory_rolls.find_one(
            {**roll, "reserved_ref.id": order["id"], "product_id": pid, "status": {"$nin": [*RELEASABLE_HELD_STATUSES, "available"]}}, {"_id": 1}):
        raise SoLineError("Barang ini sedang dikirim dari gudang. Tunggu sampai pengirimannya selesai, lalu muat ulang.")
    return line


#: `_alokasi_baris` untuk barang yang hanya ada di satu baris: seluruh barang itu milik barisnya
SEMUA: List[Dict[str, Any]] = []


def _alokasi_baris(order: Dict[str, Any], line: Dict[str, Any]) -> Any:
    """PP-27 (PG-007) — `SEMUA`, atau alokasi milik baris ini bila barangnya ada di beberapa baris (None = belum tercatat per baris)."""
    from services import baris_pesanan
    if not baris_pesanan.kembar(order, line.get("product_id")):
        return SEMUA
    return baris_pesanan.dibatalkan(order, _id_baris(order, line))


def _id_baris(order: Dict[str, Any], line: Dict[str, Any]) -> str:
    from services.rencana_kirim import kunci_baris
    return next(lid for lid, it in kunci_baris(order.get("items") or []) if it is line)


async def _dipegang(order_id: str, pid: str) -> List[List[Any]]:
    """[[roll, panjang, gudang, PT]] yang dipegang pesanan ini untuk barang itu: roll utuh, dan panjang yang dicadangkan di
    roll yang belum dipotong."""
    out = [[r["id"], round(float(r.get("length_remaining", 0) or 0), 2), r.get("warehouse_id"), r.get("owner_entity_id")]
           async for r in db.inventory_rolls.find({"reserved_ref.id": order_id, "product_id": pid,
                                                   "status": {"$in": RELEASABLE_HELD_STATUSES}}, {"_id": 0})]
    async for r in db.inventory_rolls.find({"length_reservations.ref.id": order_id, "product_id": pid}, {"_id": 0}):
        n = sum(float(x["qty"]) for x in r["length_reservations"] if x["ref"]["id"] == order_id)
        out.append([r["id"], round(n, 2), r.get("warehouse_id"), r.get("owner_entity_id")])
    return out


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
    from services.shipment_service import picked_roll_ids
    rolls, milik = await _dipegang(order["id"], line["product_id"]), _alokasi_baris(order, line)
    if milik is not SEMUA:   # PP-27 — barang yang sama di dua baris: hanya roll barisnya
        rolls = [[e.get("roll_id"), round(float(e.get("length") or 0), 2), a.get("warehouse_id"), order.get("entity_id")] for a in milik for e in a.get("rolls") or []]
    diambil = {rid for t in await db.wms_tasks.find({"order_id": order["id"], "product_id": line["product_id"], "flow_type": "outbound"},
                                                    {"_id": 0, "scan_log": 1}).to_list(200) for rid in picked_roll_ids(t)}
    # G7-T — semua yang tidak bisa dibaca lagi sesudah barisnya keluar ditulis sebagai niat bersama klaimnya.
    kunci = await _saga.claim_terbaca(
        "sales_orders", order, AKSI, precondition={"status": order["status"]}, actor=actor.get("name", ""), niat={
            "entry_id": new_id("slc"), "item": od_item_id, "reason": reason, "waktu": now_iso(),
            "pelaku": {k: actor.get(k) for k in ("id", "name", "role")}, "terbit": (issued_why or "sudah terbit") if issued else "",
            "baris": {k: line.get(k) for k in ("product_id", "sku", "product_name", "quantity", "unit", "price", "line_total",
                                               "subtotal")},
            "dari": {k: order.get(k) for k in ("status", "grand_total", "ppn_amount")},
            **({} if milik is SEMUA else {"baris_id": _id_baris(order, line), "alokasi": [a["id"] for a in milik],
                                          "hanya": [e.get("reservation_id") if e.get("pending_cut") else e.get("roll_id") for a in milik for e in a.get("rolls") or []]}),
            "roll": rolls, "diambil": sorted(diambil & {r[0] for r in rolls})})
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
    # P1-F (R1-10) — uang muka yang melebihi nilai barunya jadi titipan pelanggan, sekali per barang yang dibatalkan
    from services.ar_receipt_service import kelebihan_harga_turun_ke_titipan
    await kelebihan_harga_turun_ke_titipan(oid, actor, {"id": n["entry_id"], "reason_label": f"barang pesanan khusus dibatalkan: {reason}"})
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
    """Tugas ambil ditutup, roll dilepas, lalu barisnya keluar dari pesanan (satu tulisan, bersama catatannya)."""
    from services import outbound_task_state as ots
    pid, reason, stamp, oid = n["baris"]["product_id"], n["reason"], n["waktu"], order["id"]
    sebab = "Baris SO dibatalkan (item Pesanan Khusus batal)"
    lid, alokasi = n.get("baris_id") or "", n.get("alokasi")   # PP-27 — terisi hanya untuk barang yang ada di beberapa baris
    await ots.cancel_for_order(oid, who, sebab, pid, alokasi)
    ditutup = await db.wms_tasks.count_documents({"order_id": oid, "product_id": pid, "status": "cancelled", "cancel_reason": sebab,
                                                  **({"allocation_id": {"$in": alokasi}} if lid else {})})
    await release_order_rolls(oid, return_to_rack_ids=n.get("diambil") or [], why=f"{sebab} oleh {who}: {reason}", product_id=pid,
                              kunci=stamp, hanya=n["hanya"] if lid else None)
    await dilepas_dari(oid, stamp)   # diteruskan: rollnya mungkin sudah lepas sebelum saldonya sempat dihitung
    rest = [i for i in order.get("items") or [] if i.get("special_order_item_id") != n["item"]]
    priced = await config_service.compute_order_pricing(
        rest, entity_id=order.get("entity_id") or "",
        order_discount_percent=float(order.get("order_discount_percent", 0) or 0),
        tax_override=(order.get("tax_override") or None),
        snapshot=potret_dokumen(order))   # TX-T1 — aturan pajak saat pesanan dibuat
    patch: Dict[str, Any] = {k: v for k, v in priced.items() if k != "settings"}
    if lid:
        from services import baris_pesanan
        patch.update(baris_pesanan.tanpa_baris(order, [lid]))
    else:
        patch["allocations"] = [a for a in order.get("allocations") or [] if a.get("product_id") != pid]
        patch["backorders"] = [b for b in order.get("backorders") or [] if b.get("product_id") != pid]
    patch["has_backorder"] = any(float(b.get("backorder_qty", 0) or 0) > 0.01 for b in patch["backorders"])
    patch["is_split_warehouse"] = len({a.get("warehouse_id") for a in patch["allocations"]}) > 1
    patch["updated_at"] = stamp
    # Keputusan owner 2026-10-21 — entri harga khusus produk baris ini (menunggu/ditolak) ikut dibatalkan.
    pa = [dict(p) for p in order.get("pending_approvals") or []]
    if so_approvals.cancel_for_removed_products(pa, [] if lid else [pid], f"Item Pesanan Khusus dibatalkan: {reason}", who):
        patch["pending_approvals"] = pa
        patch.update(so_approvals.approval_fields({**order, **patch}, require_validation=False))
    patch.update(stage_fields({**order, **patch}))
    baris = n["baris"]
    entry = {"id": n["entry_id"], "special_order_item_id": n["item"], "product_id": pid,
             "sku": baris["sku"] or "", "product_name": baris["product_name"] or "",
             "quantity": baris["quantity"], "unit": baris["unit"] or "", "line_total": baris["line_total"],
             "released_qty": round(sum(q for _, q, _, _ in n["roll"]), 2), "released_rolls": len(n["roll"]), "returned_to_rack": len(n.get("diambil") or []),
             "cancelled_tasks": ditutup, "grand_total_before": n["dari"]["grand_total"],
             "grand_total_after": patch.get("grand_total"), "by": who, "at": stamp, "reason": reason}
    await ap.simpan_pesanan({"id": oid}, {"$set": patch, "$push": {"line_cancellations": entry}})
