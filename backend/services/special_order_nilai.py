"""G1-H — nilai BERLAKU satu pesanan khusus: per barang dan totalnya. Satu aturan untuk layar rincian, daftar, pratinjau,
cetakan (dan terbilangnya), unduhan, meja kerja, dan rantai dokumen.

* Sudah menjadi pesanan penjualan → angkanya dari pesanan penjualan itu (jumlah, nilai baris, PPN, total), jadi selalu sama
  dengan tagihannya. Dulu `total_amount` pesanan khusus (sebelum PPN, sebelum sisanya ditutup) yang ditampilkan.
* Belum → harga yang dikunci; belum dikunci → harga targetnya.
* Barang batal tetap disebut, nilainya nol. Barang yang jumlahnya turun menyebut jumlah semulanya.

`hitung` tidak membaca basis data. `TAHAP` = total yang sama di basis data (unduhan, jumlah per keadaan), dijaga
`test_GB_G1H_nilai_berlaku`."""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from core_utils import rupiah
from db import db
from services.special_order_status import angka

#: Pesanan penjualan yang tidak berlaku lagi: pesanan khusus yang masih hidup kembali memakai nilainya sendiri.
SO_MATI = ("cancelled", "expired")
EPS = 0.01
_ISI_SO = {"_id": 0, **{k: 1 for k in (
    "id", "number", "status", "items", "total_amount", "order_discount_amount", "net_subtotal", "dpp", "dpp_nilai_lain", "effective_rate",
    "ppn_rate", "ppn_mode", "ppn_amount", "grand_total", "tax_snapshot", "line_cancellations", "closed_short", "timeline")}}

_SO = {"$arrayElemAt": ["$_so", 0]}
#: `nilai_tampil` = `hitung(...)["grand_total"]`, dihitung basis data.
TAHAP = [
    {"$lookup": {"from": "sales_orders", "localField": "linked_sales_order_id", "foreignField": "id", "as": "_so"}},
    {"$addFields": {"_so_status": {"$arrayElemAt": ["$_so.status", 0]}, "_so_total": {"$arrayElemAt": ["$_so.grand_total", 0]}}},
    {"$addFields": {"nilai_tampil": {"$cond": [
        {"$and": [{"$gt": [{"$ifNull": ["$linked_sales_order_id", ""]}, ""]}, {"$ne": [{"$ifNull": ["$_so_total", None]}, None]},
                  {"$or": [{"$eq": [{"$in": ["$_so_status", list(SO_MATI)]}, False]}, {"$eq": ["$status", "cancelled"]}]}]},
        "$_so_total", {"$ifNull": ["$total_amount", 0]}]}}},
    {"$project": {"_so": 0, "_so_status": 0, "_so_total": 0}},
]


def _f(x: Any) -> float:
    return float(x or 0)


def _so_berlaku(od: Dict[str, Any], so: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    hidup = so and so.get("grand_total") is not None and (so.get("status") not in SO_MATI or od.get("status") == "cancelled")
    return so if hidup else None


def _pasangan(od: Dict[str, Any], items: List[Dict[str, Any]], so: Dict[str, Any]) -> Dict[int, Dict[str, Any]]:
    """{urutan barang: baris pesanan penjualannya}. Kunci harga satu barang tidak menyimpan id barang di baris itu."""
    pr = od.get("pricing") or {}
    produk = {ln.get("item_id"): ln.get("product_id") for ln in pr.get("items") or []}
    sisa, out = list(so.get("items") or []), {}
    hidup = [i for i, it in enumerate(items) if it.get("status") != "cancelled"]
    for cocok in (lambda it, b: b.get("special_order_item_id") and b.get("special_order_item_id") == it.get("id"),
                  lambda it, b: not b.get("special_order_item_id") and b.get("product_id") and b.get("product_id") == produk.get(it.get("id")),
                  lambda it, b: not b.get("special_order_item_id") and len(hidup) == 1):
        for i in hidup:
            b = next((b for b in sisa if cocok(items[i], b)), None) if i not in out else None
            if b is not None:
                out[i] = b
                sisa.remove(b)
    return out


def _nilai_awal(od: Dict[str, Any], so: Optional[Dict[str, Any]]) -> Optional[float]:
    """Total sebelum barangnya pertama kali batal/ditutup, dari catatan kejadiannya (tidak ditaksir)."""
    catatan = [*(so.get("line_cancellations") or []), so.get("closed_short") or {},
               *[t for t in so.get("timeline") or [] if t.get("event") == "qty_adjusted"]] if so else \
        [it.get("nilai_batal") or {} for it in od.get("items") or []]
    catatan = sorted((c for c in catatan if c.get("grand_total_before") is not None), key=lambda c: str(c.get("at") or ""))
    return round(_f(catatan[0].get("document_total_before") or catatan[0]["grand_total_before"]), 2) if catatan else None


def hitung(od: Dict[str, Any], so: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """`so` = pesanan penjualan yang ditautkan (`linked_sales_order_id`) atau None."""
    so, ci, pr = _so_berlaku(od, so), od.get("custom_item") or {}, od.get("pricing") or {}
    items = od.get("items") or [{"id": "", "line_no": 1, "description": ci.get("description") or ci.get("name") or "", "quantity": ci.get("quantity"),
                                 "unit": ci.get("unit"), "subtotal": od.get("total_amount")}]
    aktif = [it for it in items if it.get("status") != "cancelled"]
    kunci = {ln.get("item_id"): ln for ln in pr.get("items") or []} if pr.get("locked") else {}
    pasangan = _pasangan(od, items, so) if so else {}
    # Cara lama: satu harga untuk beberapa barang, jadi satu baris tanpa penunjuk barang di pesanan penjualannya.
    gabungan = bool(so) and not pasangan and len(aktif) > 1 and not any(b.get("special_order_item_id") for b in so.get("items") or [])
    ditutup = {ln.get("item_id") for ln in (od.get("closed_short") or {}).get("lines") or []}
    dibatalkan = {c.get("special_order_item_id"): c for c in (so or {}).get("line_cancellations") or []}
    baris = []
    for i, it in enumerate(items):
        satuan, semula = it.get("unit") or "", _f(it.get("quantity"))
        r = {"item_id": it.get("id") or "", "line_no": it.get("line_no") or i + 1, "description": it.get("description") or "", "unit": satuan,
             "quantity": semula, "quantity_awal": semula, "status": "aktif", "line_total_before": None, "keterangan": ""}
        jumlah = f"{angka(semula)} {satuan}".strip()
        if it.get("status") == "cancelled":
            nilai = (dibatalkan.get(it.get("id")) or it.get("nilai_batal") or {}).get("line_total")
            nilai = round(_f(nilai), 2) if nilai else None
            r.update({"status": "batal", "quantity": 0.0, "line_total": 0.0, "line_total_before": nilai,
                      "keterangan": f"Batal, semula {jumlah}" + (f" senilai {rupiah(nilai)}" if nilai else "")})
        elif gabungan:
            r.update({"line_total": 0.0, "keterangan": "Nilainya digabung di baris pesanan penjualan"})
        elif so:
            b = pasangan.get(i) or {}
            r.update({"quantity": _f(b.get("quantity")), "unit": b.get("unit") or satuan, "line_total": round(_f(b.get("line_total", b.get("subtotal"))), 2)})
            if abs(r["quantity"] - semula) > EPS and r["unit"] == satuan:   # juga naik: pesanan penjualannya diubah (G6-B)
                tutup = r["quantity"] < semula and (r["item_id"] in ditutup or (len(aktif) == 1 and bool(ditutup)))
                r.update({"status": "ditutup" if tutup else "berubah",
                          "keterangan": f"Sisa ditutup, semula {jumlah}" if tutup else f"Semula {jumlah}"})
        else:
            nilai = kunci[it["id"]].get("total") if it.get("id") in kunci else od.get("total_amount") if len(aktif) == 1 else it.get("subtotal")
            r["line_total"] = round(_f(nilai), 2)
        baris.append(r)
    terpakai = [id(b) for b in pasangan.values()]
    for b in (so or {}).get("items") or []:   # baris yang ditambahkan lewat koreksi pesanan penjualannya
        if id(b) not in terpakai:
            baris.append({"item_id": "", "line_no": len(baris) + 1, "description": b.get("product_name") or b.get("sku") or "", "unit": b.get("unit") or "",
                          "quantity": _f(b.get("quantity")), "quantity_awal": _f(b.get("quantity")), "status": "aktif", "line_total_before": None,
                          "keterangan": "Baris gabungan di pesanan penjualan" if gabungan else "Ditambahkan di pesanan penjualan", "line_total": round(_f(b.get("line_total", b.get("subtotal"))), 2)})
    for r in baris:   # harga per satuan yang benar-benar dipakai (sesudah potongan baris)
        r["unit_price"] = round(r["line_total"] / r["quantity"], 2) if r["quantity"] and r["line_total"] else None
    total = round(_f(so["grand_total"] if so else od.get("total_amount")), 2)
    ppn = round(_f((so or {}).get("ppn_amount")), 2)
    jumlah_baris = round(sum(b["line_total"] for b in baris), 2)
    kena_pajak_di_dalam = (so or {}).get("ppn_mode") == "included"
    awal = _nilai_awal(od, so)
    awal = awal if awal is not None and abs(awal - total) > EPS else None
    return {"dari_so": bool(so), "baris": baris, "subtotal": jumlah_baris, "ppn_amount": ppn, "ppn_mode": (so or {}).get("ppn_mode") or "", "grand_total": total, "grand_total_before": awal,
            # Diskon pesanan, atau selisih harga yang dikunci dengan cara lama (satu harga untuk beberapa barang).
            "adjustment_amount": round(total - jumlah_baris - (0 if kena_pajak_di_dalam else ppn), 2),
            "keterangan": ". ".join(x for x in (f"Termasuk PPN {rupiah(ppn)}" if ppn > 0 else "", f"Semula {rupiah(awal)}" if awal else "") if x)}


async def so_dari(od: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    so_id = od.get("linked_sales_order_id")
    return await db.sales_orders.find_one({"id": so_id}, _ISI_SO) if so_id else None


async def pasang(ods: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """`nilai` ditempelkan ke tiap pesanan khusus yang akan ditampilkan (satu pembacaan untuk semuanya)."""
    ids = [o["linked_sales_order_id"] for o in ods if o.get("linked_sales_order_id")]
    so = {s["id"]: s async for s in db.sales_orders.find({"id": {"$in": ids}}, _ISI_SO)} if ids else {}
    for o in ods:
        o["nilai"] = hitung(o, so.get(o.get("linked_sales_order_id")))
    return ods


async def sebagai_dokumen(rows: List[Dict[str, Any]], _db: Any = None) -> List[Dict[str, Any]]:
    """Untuk daftar dokumen lintas jenis (Pusat Dokumen, Jejak Dokumen) yang membaca `grand_total` + `ppn_amount` di kepalanya."""
    return [{**r, "grand_total": r["nilai"]["grand_total"], "ppn_amount": r["nilai"]["ppn_amount"]} for r in await pasang(rows)]


async def total(od: Dict[str, Any]) -> float:
    return hitung(od, await so_dari(od))["grand_total"]
