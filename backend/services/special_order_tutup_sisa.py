"""G1-H — sisa pesanan khusus yang tidak jadi dikirim.

* Barang yang sudah terkirim SEBAGIAN → "Tutup sisa" pesanan penjualannya (`so_close_remaining_service`, jenjang persetujuan
  BTP-4), asal tidak ada order makloon, perintah produksi, atau PO yang masih mengerjakan barang itu: barang yang masih akan
  datang tidak punya pesanan lagi.
* Barang yang BELUM terkirim sama sekali → Batal item (`so_line_cancel_service`).
* Kekurangannya dicatat di pesanan khusus (`closed_short`) dan statusnya mengikuti pesanan penjualan.

Eskalasi gudang "tutup sisa" memakai aturan dan pencatatan yang sama."""
from __future__ import annotations

from typing import Any, Dict, Iterable, List

from core_utils import now_iso
from db import db
from services.rencana_kirim import kunci_baris
from services.special_order_status import angka

EPS = 0.01
#: Dokumen pengadaan yang tidak akan mendatangkan barang lagi (dipakai juga `mark_ready_if_all_received`).
PO_SELESAI = ("completed", "closed", "closed_short", "cancelled", "rejected")
MKO_SELESAI = ("completed", "done", "received", "closed", "cancelled")

PESAN_BELUM_TERKIRIM = ("Barang {produk} belum terkirim sama sekali. Batalkan dulu lewat Batal item di Pesanan Khusus {nomor}, "
                        "lalu tutup sisa.")
PESAN_DOKUMEN = "Barang {produk} masih dikerjakan di {dokumen}. Selesaikan atau batalkan dokumen itu dulu, lalu tutup sisa."


def baris_pesanan_khusus(it: Dict[str, Any]) -> bool:
    return bool(it.get("special_order_item_id") or it.get("special_order_price"))


async def pesanan_khusus_dari(order: Dict[str, Any]) -> Dict[str, Any]:
    syarat: List[Dict[str, Any]] = [{"linked_sales_order_id": order["id"]}, {"so_id": order["id"]}]
    if order.get("source_special_order_id"):
        syarat.append({"id": order["source_special_order_id"]})
    return await db.special_orders.find_one({"$or": syarat}, {"_id": 0}) or {}


async def _pr(od_id: str) -> List[Dict[str, Any]]:
    return await db.purchase_requisitions.find({"source": "special_order", "source_ref_id": od_id},
                                               {"_id": 0, "id": 1, "number": 1, "status": 1}).to_list(200) if od_id else []


async def pr_terbuka(order: Dict[str, Any]) -> List[str]:
    """Nomor PR pesanan khusus yang belum menjadi PO/order makloon: tidak menahan, tetapi disebut di hasil tutup sisa."""
    from services.purchase_requisition_service import OPEN_PR_STATUSES
    od = await pesanan_khusus_dari(order)
    return [p.get("number") or p["id"] for p in await _pr(od.get("id", "")) if p.get("status") in OPEN_PR_STATUSES]


async def dokumen_terbuka(order: Dict[str, Any], product_ids: Iterable[str]) -> Dict[str, List[str]]:
    """{produk: ["order makloon MKO-1", "PO PO-2", …]} yang masih mengerjakan barang pesanan khusus ini."""
    pids = [p for p in dict.fromkeys(product_ids) if p]
    out: Dict[str, List[str]] = {p: [] for p in pids}
    if not pids:
        return out
    from services.config_service import get_effective_settings
    from services.production_service import WO_OPEN
    od = await pesanan_khusus_dari(order)
    pr_ids = [p["id"] for p in await _pr(od.get("id", ""))]
    milik = {"$or": [{"special_order_id": od.get("id") or "-"}, {"pr_id": {"$in": pr_ids}}, {"pr_ids": {"$in": pr_ids}}]}
    async for po in db.purchase_orders.find({**milik, "status": {"$nin": list(PO_SELESAI)}},
                                            {"_id": 0, "id": 1, "po_number": 1, "entity_id": 1, "items": 1}):
        atur = (await get_effective_settings(po.get("entity_id"))).get("purchasing") or {}
        batas = 1 - float(atur.get("receive_tolerance_percent", 2.0) or 0) / 100   # sama dengan `recompute_po_status`
        for it in po.get("items") or []:   # PO gabungan: hanya baris barang ini yang dinilai
            pid = it.get("product_id")
            if pid in out and float(it.get("received_qty") or 0) + 1e-6 < float(it.get("quantity") or 0) * batas:
                out[pid].append(f"PO {po.get('po_number') or po['id']}")
    async for mko in db.makloon_orders.find({**milik, "status": {"$nin": list(MKO_SELESAI)}, "final_output_product_id": {"$in": pids}},
                                            {"_id": 0, "id": 1, "mko_number": 1, "final_output_product_id": 1}):
        out[mko["final_output_product_id"]].append(f"order makloon {mko.get('mko_number') or mko['id']}")
    # Perintah produksi tidak mencatat pesanan asalnya → dicocokkan menurut barang & badan usahanya.
    async for wo in db.mfg_work_orders.find({"output_product_id": {"$in": pids}, "entity_id": order.get("entity_id"),
                                             "status": {"$in": list(WO_OPEN)}}, {"_id": 0, "id": 1, "wo_number": 1, "output_product_id": 1}):
        out[wo["output_product_id"]].append(f"perintah produksi {wo.get('wo_number') or wo['id']}")
    return {p: list(dict.fromkeys(v)) for p, v in out.items()}


def pesan_dokumen(produk: str, dokumen: List[str]) -> str:
    return PESAN_DOKUMEN.format(produk=produk, dokumen=", ".join(dokumen))


async def penghalang(order: Dict[str, Any], kurang: List[Dict[str, Any]], terkirim: Dict[str, float]) -> List[str]:
    """Penolak tutup sisa untuk baris pesanan khusus yang belum terkirim penuh (`kurang` = baris pesanan penjualannya)."""
    if not kurang:
        return []
    od, out = await pesanan_khusus_dari(order), []
    dok = await dokumen_terbuka(order, [it.get("product_id") for it in kurang])
    for it in kurang:
        pid = it.get("product_id") or ""
        produk = str(it.get("product_name") or it.get("sku") or pid or "-")
        if it.get("special_order_item_id") and terkirim.get(pid, 0.0) <= EPS:
            out.append(PESAN_BELUM_TERKIRIM.format(produk=produk, nomor=od.get("number") or it.get("special_order_number") or ""))
        elif dok.get(pid):
            out.append(pesan_dokumen(produk, dok[pid]))
    return out


async def catat_ditutup(order: Dict[str, Any], kurang: Dict[str, float], actor_name: str, alasan: str, rujukan: str = "") -> None:
    """Tulis "ditutup, kurang x" di pesanan khusus asal, lalu samakan statusnya dengan pesanan penjualan (Dikirim, atau
    Selesai bila semua kirimannya sudah diterima pelanggan). `kurang` = {id baris: jumlah satuan dasar yang tidak
    dikirim}; id baris = barangnya bila hanya ada di satu baris (`rencana_kirim.kunci_baris`).
    `rujukan` (G6-B) = id putusan yang mencatat: putusan yang diteruskan sesudah servernya mati tidak mencatat dua kali."""
    from services import special_order_phase2 as p2
    od = await pesanan_khusus_dari(order)
    if not od:
        return
    baris = [{"item_id": it.get("special_order_item_id") or "", "product_id": it["product_id"], "product_name": it.get("product_name") or "",
              "qty": round(kurang[lid], 2), "unit": it.get("base_unit") or it.get("unit") or "",
              **({"rujukan": rujukan} if rujukan else {})}
             for lid, it in kunci_baris(order.get("items") or []) if baris_pesanan_khusus(it) and kurang.get(lid, 0.0) > EPS]
    if baris and not (rujukan and any(x.get("rujukan") == rujukan for x in (od.get("closed_short") or {}).get("lines") or [])):
        semua = [*((od.get("closed_short") or {}).get("lines") or []), *baris]
        satuan = {b["unit"] for b in semua}
        ditutup = {"lines": semua, "qty": round(sum(b["qty"] for b in semua), 2), "unit": satuan.pop() if len(satuan) == 1 else "",
                   "at": now_iso(), "by": actor_name, "reason": alasan}
        rinci = "; ".join(f"{angka(b['qty'])} {b['unit']}".strip() + (f" {b['product_name']}" if len(baris) > 1 else "") for b in baris)
        await db.special_orders.update_one({"id": od["id"]}, {
            "$set": {"closed_short": ditutup, "updated_at": now_iso()},
            "$push": {"status_history": {"status": od.get("status"), "timestamp": now_iso(), "user": actor_name,
                                         "note": f"Sisa ditutup, kurang {rinci}." + (f" Alasan: {alasan}" if alasan else "")}}})
    await p2.on_delivered(order["id"])
