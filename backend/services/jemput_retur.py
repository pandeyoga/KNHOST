"""G4-A — barang retur yang DIJEMPUT armada: ikut satu perjalanan sebagai titik jemput.

Rencana jemput datang dari retur yang sudah disetujui (`return_plan.cara = "dijemput"`, atau cara lama "Dijemput armada KN").
Logistik memasukkannya ke perjalanan (`perjalanan_kirim.jemput[]`), sopir mencatat "dibawa" berfoto atau "tidak terambil"
beralasan. Catatan ini TIDAK mengubah stok dan tidak menerima barang: penerimaan retur tetap lewat pindai gudang.

G4-B — "dibawa" pada retur pemeriksaan dua tahap sekaligus menjadi catatan pemegang barangnya (`return_journey_service.scan`,
dokumen = nomor perjalanan), jadi gudang, sales, dan linimasa returnya membaca kejadian yang sama. Retur alur lama tidak
mengenal pemegang; posisinya dibaca dari `sales_returns.jemput` (`posisi_retur`). Catatan sopirnya sendiri: `jemput_niat`.
"""
from __future__ import annotations

from typing import Any, Dict, List

from core_utils import now_iso
from db import db
from services import rencana_kirim as rk
from services import return_qc2_flow as qflow
from services import return_state as st

COLL = "sales_returns"
STATUS = {"rencana": "Belum dijemput", "dibawa": "Sudah dibawa", "gagal": "Tidak terambil"}
#: retur yang barangnya masih di pelanggan dan dijanjikan dijemput. Dua tahap: uangnya boleh selesai lebih dulu, barangnya
#: tetap harus dijemput selama masih ada roll di pelanggan.
SIAP: Dict[str, Any] = {"goods_arrived_at": {"$in": [None, ""]}, "jemput.status": {"$ne": "dibawa"}, "$and": [
    {"$or": [{"return_plan.cara": "dijemput"}, {"return_shipment.method": "pickup_fleet", "return_shipment.shipped": {"$ne": True}}]},
    {"$or": [{"status": st.APPROVED}, {"flow": qflow.QC2, "status": {"$in": sorted(st.SETTLED_STATES)}, "goods_counts.at_customer": {"$gt": 0}}]}]}
_BACA = {"_id": 0, "id": 1, "number": 1, "entity_id": 1, "order_id": 1, "order_number": 1, "customer_id": 1, "customer_name": 1, "return_plan": 1,
         "return_shipment": 1, "items": 1, "status": 1, "jemput": 1, "goods_arrived_at": 1, "sales_id": 1}


def _isi(r: Dict[str, Any]) -> Dict[str, Any]:
    plan, a = r.get("return_plan") or {}, (r.get("return_plan") or {}).get("address") or {}
    return {"return_id": r["id"], "return_number": r.get("number", ""), "order_id": r.get("order_id", ""), "order_number": r.get("order_number", ""),
            "customer_name": r.get("customer_name", ""), "entity_id": r.get("entity_id", ""),
            "tanggal": str(plan.get("date") or (r.get("return_shipment") or {}).get("scheduled_at") or "")[:10],
            "alamat": ", ".join(str(x) for x in (a.get("address"), a.get("city")) if x), "kota": a.get("city") or "",
            "penerima": a.get("recipient_name") or "", "telepon": a.get("phone") or "",
            "barang": [{"product_name": i.get("product_name", ""), "qty": i.get("quantity_returned"), "unit": i.get("unit") or "",
                        "rolls": len(i.get("roll_ids") or [])} for i in r.get("items") or []]}


async def _dipegang(kecuali: str = "") -> Dict[str, str]:
    """{retur: nomor perjalanan} yang sudah dijadwalkan perjalanan lain dan belum selesai dijemput."""
    out: Dict[str, str] = {}
    async for p in db.perjalanan_kirim.find({"jemput.status": "rencana", "status": {"$in": ["disusun", "berangkat"]}, "id": {"$ne": kecuali}},
                                            {"_id": 0, "number": 1, "jemput": 1}):
        out.update({j["return_id"]: p["number"] for j in p["jemput"] if j["status"] == "rencana"})
    return out


async def siap(cakupan: Dict[str, Any], perjalanan_id: str = "") -> List[Dict[str, Any]]:
    """Retur yang bisa dimasukkan ke perjalanan ini, tanggal jemput paling dekat dulu."""
    lain = await _dipegang(perjalanan_id)
    rows = await db[COLL].find({"$and": [cakupan, SIAP]}, _BACA).sort("return_plan.date", 1).to_list(300)
    return sorted((_isi(r) for r in rows if r["id"] not in lain), key=lambda x: x["tanggal"] or "9999")


async def susun(ids: List[str], perjalanan_id: str, semula: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Titik jemput perjalanan ini; yang sudah tercatat hasilnya tidak bisa dikeluarkan. Dipanggil di bawah kunci pesanannya. Titik yang
    memang sudah ada di perjalanan ini tidak dinilai ulang (PG-396): sebagian barangnya boleh sudah tiba di gudang lewat jalan lain, dan
    mengganti sopir atau tanggal tetap bisa. Sudah tiba semua → titiknya keluar sendiri."""
    lama = {j["return_id"]: j for j in semula}
    ids = list(dict.fromkeys(str(i) for i in ids if i))
    out = [j for j in semula if j["status"] != "rencana"]
    lain = await _dipegang(perjalanan_id)
    for rid in ids:
        if any(j["return_id"] == rid for j in out):
            continue
        r = await db[COLL].find_one({"$and": [{"id": rid}, SIAP]}, _BACA)
        if not r and rid in lama:
            if await _masih_di_pelanggan(rid):
                out.append(lama[rid])
            continue
        if not r:
            nomor = (await db[COLL].find_one({"id": rid}, {"_id": 0, "number": 1}) or {}).get("number") or "itu"
            raise rk.galat("JEMPUT_BERUBAH", f"Barang retur {nomor} sudah tidak perlu dijemput: sudah tiba di gudang, atau returnya batal. Keluarkan dari pilihan.", 409)
        if rid in lain:
            raise rk.galat("SUDAH_DIJADWALKAN", f"Barang retur {r.get('number', '')} sudah dijemput perjalanan {lain[rid]}.", 409)
        out.append({**_isi(r), **({k: v for k, v in lama[rid].items() if k in ("status", "tiba_pada")} if rid in lama else {}),
                    "status": "rencana", "dijadwalkan_pada": (lama.get(rid) or {}).get("dijadwalkan_pada") or now_iso()})
    return out


async def _masih_di_pelanggan(return_id: str) -> bool:
    """Masih ada roll retur ini yang belum sampai di gudang. Retur yang ditolak atau batal tidak dijemput lagi."""
    r = await db[COLL].find_one({"id": return_id}, {"_id": 0, "status": 1, "goods_counts": 1, "items": 1, "goods_arrived_at": 1, "flow": 1}) or {}
    if not r or r.get("status") in ("rejected", "cancelled"):
        return False
    hitung = (r.get("goods_counts") or {}).get("at_customer")
    return hitung > 0 if hitung is not None else not r.get("goods_arrived_at")


async def lengkapi(perjalanan: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Titik jemput tiap perjalanan + `posisi` barangnya sekarang (tanpa urusan uang) dan `di_truk` = jumlah roll yang masih dibawa truk
    ITU: `gudang` harus diserahkan ke gudang, `toko` harus dikembalikan ke pelanggan."""
    from services import posisi_retur as pr
    ids = list({j["return_id"] for p in perjalanan for j in p.get("jemput") or []})
    docs = await db[COLL].find({"id": {"$in": ids}}, {"_id": 0}).to_list(len(ids)) if ids else []
    per = {d["id"]: d for d in await pr.sisipkan(pr.JUAL, docs, tanpa_uang=True)}

    def isi(p: Dict[str, Any], j: Dict[str, Any]) -> Dict[str, Any]:
        r = per.get(j["return_id"])
        t = pr.di_truk(r, p) if r else {"gudang": 0, "toko": 0}
        return {**j, "posisi": r["posisi"] if r else None, "di_truk": {k: t[k] for k in ("gudang", "toko")}}
    return [{**p, "jemput": [isi(p, j) for j in p.get("jemput") or []]} for p in perjalanan]


async def pesanan_dari(ids: List[str]) -> List[str]:
    return [x for x in await db[COLL].distinct("order_id", {"id": {"$in": [str(i) for i in ids if i] or ["__none__"]}}) if x]
