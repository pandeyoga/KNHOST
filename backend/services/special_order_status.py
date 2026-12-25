"""G1-H — keadaan pesanan khusus yang DITAMPILKAN. Satu aturan untuk saringan & angka daftar, unduhan, dan cetakan (layar:
`SpecialOrderShared.jsx::odPhaseOf`, dijaga `test_GB_G1H_label_sebagian`).

Pesanan yang baru sebagian barangnya terkirim tetap berstatus "Dalam produksi"/"Siap" di datanya (alurnya belum maju), tetapi
semua orang membacanya sebagai "Dikirim sebagian".

`belum_cukup` menjawab apakah pesanannya sudah boleh "Siap": semua barangnya, bukan hanya yang sudah punya dokumen."""
from __future__ import annotations

from typing import Any, Dict, List

from db import db

SEBAGIAN = "partially_shipped"
BERJALAN = ("in_production", "ready")
_TERKIRIM = "shipping_progress.shipped_qty"   # ditulis `special_order_phase2`, dicabut saat terkirim penuh

#: Rumus basis data yang sama dengan `status_tampil` (angka per keadaan, kolom unduhan).
EKSPRESI = {"$cond": [{"$and": [{"$in": ["$status", list(BERJALAN)]}, {"$gt": [{"$ifNull": [f"${_TERKIRIM}", 0]}, 0]}]}, SEBAGIAN, "$status"]}


def status_tampil(od: Dict[str, Any]) -> str:
    sebagian = od.get("status") in BERJALAN and float((od.get("shipping_progress") or {}).get("shipped_qty") or 0) > 0
    return SEBAGIAN if sebagian else od.get("status") or ""


def label(od: Dict[str, Any]) -> str:
    from services.pdf_engine import status_label
    return status_label(status_tampil(od))


def saring(status: str) -> Dict[str, Any]:
    """Syarat daftar untuk satu keadaan tampil: "Siap" tidak lagi memuat yang sudah sebagian terkirim."""
    if status == SEBAGIAN:
        return {"status": {"$in": list(BERJALAN)}, _TERKIRIM: {"$gt": 0}}
    return {"status": status, **({_TERKIRIM: {"$not": {"$gt": 0}}} if status in BERJALAN else {})}


def keterangan_kiriman(od: Dict[str, Any]) -> str:
    """"96 dari 109,36 yard, sisa 13,36 yard" selama baru sebagian terkirim; "ditutup, kurang 13,36 yard" sesudah sisanya
    ditutup; selain itu kosong."""
    def jumlah(n: Any, p: Dict[str, Any]) -> str:
        return f"{angka(n)} {p.get('unit') or ''}".strip()
    p, tutup = od.get("shipping_progress") or {}, od.get("closed_short") or {}
    sebagian = f"{angka(p['shipped_qty'])} dari {jumlah(p['total_qty'], p)}, sisa {jumlah(p['remaining_qty'], p)}" \
        if status_tampil(od) == SEBAGIAN else ""
    return "; ".join(x for x in (sebagian, f"ditutup, kurang {jumlah(tutup['qty'], tutup)}" if tutup else "") if x)


def angka(n: Any) -> str:
    return f"{float(n or 0):,.2f}".rstrip("0").rstrip(".").translate(str.maketrans(",.", ".,"))


async def belum_cukup(od: Dict[str, Any]) -> List[str]:
    """Barang yang tidak batal dan tidak ditutup tetapi belum tersedia cukup; kosong = pesanan boleh "Siap".

    Tersedia = yang terbesar dari: sudah diterima lewat PO/order makloon pesanan ini, sudah dicadangkan untuk pesanan
    penjualannya, atau sudah dikirim. Yang diterima tetapi masih menunggu QC, ditolak QC, atau (G7-T3, juga tanpa QC kedatangan)
    rollnya sedang ditahan belum tersedia. Barang yang belum punya dokumen = nol. Toleransinya sama dengan penerimaan PO. Semua
    jumlah dalam satuan dasar barang; dua barang ber-SKU sama dinilai bersama."""
    from services import special_order_fulfillment as ful
    from services.config_service import get_effective_settings
    from services.roll_hold_service import HOLD_STATUS
    from services.roll_state import ditahan
    from services.special_order_fulfillment import milik_pesanan
    from services.special_order_tutup_sisa import MKO_SELESAI, PO_SELESAI
    so = await db.sales_orders.find_one({"id": od.get("linked_sales_order_id") or "-", "status": {"$nin": ["cancelled", "expired"]}},
                                        {"_id": 0, "id": 1, "items": 1, "allocations": 1}) or {}
    baris_so = {b.get("special_order_item_id") or "": b for b in so.get("items") or [] if b.get("special_order_item_id") or b.get("special_order_price")}
    tutup = (od.get("closed_short") or {}).get("lines") or []
    ditutup = {ln.get("item_id") for ln in tutup if ln.get("item_id")} | {ln.get("product_id") for ln in tutup if not ln.get("item_id")}
    butuh: Dict[str, float] = {}
    dihitung: List[int] = []   # cara lama: satu baris pesanan penjualan untuk beberapa barang
    nama: Dict[str, str] = {}
    kurang: List[str] = []
    for n in await ful.needs(od):
        b = baris_so.get(n["item_id"]) or baris_so.get("") or {}
        pid = b.get("product_id") or n["product_id"]
        sebutan = n["description"] or n["product_name"] or n["product_sku"] or f"barang {n['line_no']}"
        if n["item_id"] in ditutup or pid in ditutup or (baris_so and not b) or id(b) in dihitung:   # barisnya sudah dikeluarkan dari pesanan penjualannya
            continue
        if not pid:   # tanpa kode barang jumlahnya tidak bisa dihitung: cukup dokumennya sudah selesai
            milik = {"special_order_id": od["id"], "$or": [{"special_order_item_key": {"$in": [n["key"], None, ""]}}, {"special_order_item_keys": n["key"]}]}
            if not (await db.purchase_orders.find_one({**milik, "status": {"$in": [s for s in PO_SELESAI if s not in ful.PO_DEAD]}}, {"_id": 1})
                    or await db.makloon_orders.find_one({**milik, "status": {"$in": [s for s in MKO_SELESAI if s not in ful.MKO_DEAD]}}, {"_id": 1})):
                kurang.append(sebutan)
            continue
        if b:
            dihitung.append(id(b))
        jumlah = b.get("base_quantity") or b.get("quantity") if b else n["quantity_base"] or n["quantity"]
        butuh[pid] = butuh.get(pid, 0.0) + float(jumlah or 0)
        nama.setdefault(pid, sebutan)
    terima: Dict[str, float] = {}
    dokumen: List[str] = []
    async for po in db.purchase_orders.find({**milik_pesanan(od["id"]), "status": {"$nin": list(ful.PO_DEAD)}}, {"_id": 0, "id": 1, "items": 1}):
        dokumen.append(po["id"])
        for it in po.get("items") or []:
            dasar = float(it.get("quantity_base") or 0) / float(it.get("quantity") or 1) if it.get("quantity_base") and it.get("quantity") else 1.0
            terima[it.get("product_id")] = terima.get(it.get("product_id"), 0.0) + float(it.get("received_qty") or 0) * dasar
    async for mko in db.makloon_orders.find({"special_order_id": od["id"], "status": {"$nin": list(ful.MKO_DEAD)}},
                                            {"_id": 0, "id": 1, "steps": 1, "final_output_product_id": 1}):
        dokumen.append(mko["id"])
        akhir = max(mko.get("steps") or [], key=lambda s: s.get("seq") or 0, default={})
        pid = mko.get("final_output_product_id")
        terima[pid] = terima.get(pid, 0.0) + float(akhir.get("actual_output_qty") or 0)
    qc = {t["id"]: t async for t in db.wms_tasks.find({"flow_type": "inbound", "$or": [{"po_id": {"$in": dokumen}}, {"mko_id": {"$in": dokumen}}]},
                                                      {"_id": 0, "id": 1, "product_id": 1, "qc_reject_qty": 1})} if dokumen else {}
    for t in qc.values():
        terima[t.get("product_id")] = terima.get(t.get("product_id"), 0.0) - float(t.get("qc_reject_qty") or 0)
    asal = [{"qc_task_id": {"$in": list(qc)}}, {"acquired.ref_id": {"$in": dokumen}, "acquired.via": {"$ne": "subcon_receipt_byproduct"}}]
    async for r in db.inventory_rolls.find({"$or": asal, "status": {"$nin": ["consumed", "shipped"]}},
                                           {"_id": 0, "product_id": 1, "length_remaining": 1, "status": 1, "inspection.hold": 1, "tahanan_aktif": 1, "qc_hold_pending": 1}):
        if r.get("status") not in ("quarantine", HOLD_STATUS) and not ditahan(r):
            continue
        terima[r.get("product_id")] = terima.get(r.get("product_id"), 0.0) - float(r.get("length_remaining") or 0)
    pesan: Dict[str, float] = {}
    for a in so.get("allocations") or []:
        pesan[a.get("product_id")] = pesan.get(a.get("product_id"), 0.0) + float(a.get("quantity") or 0)
    kirim: Dict[str, float] = {}
    async for t in db.wms_tasks.find({"order_id": so.get("id") or "-", "flow_type": "outbound", "status": {"$ne": "cancelled"}},
                                     {"_id": 0, "product_id": 1, "shipped_qty": 1}):
        kirim[t.get("product_id")] = kirim.get(t.get("product_id"), 0.0) + float(t.get("shipped_qty") or 0)
    atur = (await get_effective_settings(od.get("entity_id"))).get("purchasing") or {}
    batas = 1 - float(atur.get("receive_tolerance_percent", 2.0) or 0) / 100
    return kurang + [nama[p] for p, q in butuh.items() if max(terima.get(p, 0.0), pesan.get(p, 0.0), kirim.get(p, 0.0)) + 0.01 < q * batas]
