"""G4-A — barang retur yang DIJEMPUT armada: ikut satu perjalanan sebagai titik jemput.

Rencana jemput datang dari retur yang sudah disetujui (`return_plan.cara = "dijemput"`, atau cara lama "Dijemput armada KN").
Logistik memasukkannya ke perjalanan (`perjalanan_kirim.jemput[]`), sopir mencatat "dibawa" berfoto atau "tidak terambil"
beralasan. Catatan ini TIDAK mengubah stok dan tidak menerima barang: penerimaan retur tetap lewat pindai gudang.

G4-B — "dibawa" pada retur pemeriksaan dua tahap sekaligus menjadi catatan pemegang barangnya (`return_journey_service.scan`,
dokumen = nomor perjalanan), jadi gudang, sales, dan linimasa returnya membaca kejadian yang sama. Retur alur lama tidak
mengenal pemegang; posisinya dibaca dari `sales_returns.jemput` (`posisi_retur`).
"""
from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional

from fastapi import HTTPException

from core_utils import now_iso
from db import db
from services import rencana_kirim as rk
from services import return_qc2_flow as qflow
from services import return_state as st

logger = logging.getLogger(__name__)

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
    """Titik jemput perjalanan ini; yang sudah tercatat hasilnya tidak bisa dikeluarkan. Dipanggil di bawah kunci pesanannya."""
    lama = {j["return_id"]: j for j in semula}
    ids = list(dict.fromkeys(str(i) for i in ids if i))
    out = [j for j in semula if j["status"] != "rencana"]
    lain = await _dipegang(perjalanan_id)
    for rid in ids:
        if any(j["return_id"] == rid for j in out):
            continue
        r = await db[COLL].find_one({"$and": [{"id": rid}, SIAP]}, _BACA)
        if not r:
            raise rk.galat("JEMPUT_BERUBAH", "Ada barang retur yang sudah tidak perlu dijemput. Muat ulang daftarnya.", 409)
        if rid in lain:
            raise rk.galat("SUDAH_DIJADWALKAN", f"Barang retur {r.get('number', '')} sudah dijemput perjalanan {lain[rid]}.", 409)
        out.append({**_isi(r), **({k: v for k, v in lama[rid].items() if k in ("status", "tiba_pada")} if rid in lama else {}),
                    "status": "rencana", "dijadwalkan_pada": (lama.get(rid) or {}).get("dijadwalkan_pada") or now_iso()})
    return out


async def lengkapi(jemput: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Titik jemput + `posisi` barangnya sekarang, tanpa urusan uang: sopir tahu barang yang ia bawa sudah diterima gudang."""
    from services import posisi_retur as pr
    ids = [j["return_id"] for j in jemput]
    docs = await db[COLL].find({"id": {"$in": ids}}, {"_id": 0}).to_list(len(ids)) if ids else []
    per = {d["id"]: d["posisi"] for d in await pr.sisipkan(pr.JUAL, docs, tanpa_uang=True)}
    return [{**j, "posisi": per.get(j["return_id"])} for j in jemput]


async def pesanan_dari(ids: List[str]) -> List[str]:
    return [x for x in await db[COLL].distinct("order_id", {"id": {"$in": [str(i) for i in ids if i] or ["__none__"]}}) if x]


async def catat_hasil(p: Dict[str, Any], return_id: str, hasil: str, catatan: str, foto: Optional[Dict[str, Any]], actor: Dict[str, Any]) -> None:
    """Sopir mencatat barang retur dibawa (foto wajib) atau tidak terambil (alasan wajib). Sekali saja per titik jemput."""
    from input_rules import require_reason
    from services import perjalanan_service as pj
    if hasil not in ("dibawa", "gagal"):
        raise rk.galat("HASIL_SALAH", "Pilih sudah dibawa atau tidak terambil.")
    if p["status"] != "berangkat":
        raise rk.galat("BELUM_BERANGKAT", "Perjalanan ini belum berangkat atau sudah selesai.", 409)
    if hasil == "gagal":
        catatan = require_reason(catatan, label="Alasan barang retur tidak terambil")
    elif not foto:
        raise rk.galat("FOTO_KOSONG", "Ambil foto barang yang dibawa dulu.")
    kini = now_iso()
    isi = {"status": hasil, "pada": kini, "oleh": actor.get("name", ""), "catatan": " ".join((catatan or "").split())[:300],
           "foto_id": (foto or {}).get("id", "")}
    res = await db.perjalanan_kirim.update_one(
        {"id": p["id"], "status": "berangkat", "jemput": {"$elemMatch": {"return_id": return_id, "status": "rencana"}}},
        {"$set": {**{f"jemput.$.{k}": v for k, v in isi.items()}, "updated_at": kini}, "$inc": {"versi": 1},
         "$push": {"timeline": pj._acara(f"jemput_{hasil}", actor, isi["catatan"]), **({"photos": foto} if foto else {})}})
    if not res.modified_count:
        raise rk.galat("STATE_CHANGED", "Barang retur ini sudah dicatat. Muat ulang layarnya.", 409)
    ret = await db[COLL].find_one_and_update({"id": return_id}, {"$set": {
        "jemput": {**isi, "perjalanan_id": p["id"], "perjalanan": p["number"]}, "updated_at": kini}}, projection={"_id": 0}, return_document=True)
    if ret and hasil == "dibawa":
        await _catat_pemegang(ret, p, isi, actor)
    elif ret:
        await _kabari_gagal(ret, p, isi, actor)
    await pj.selesai_di_jalan(p["id"])


async def _catat_pemegang(ret: Dict[str, Any], p: Dict[str, Any], isi: Dict[str, Any], actor: Dict[str, Any]) -> None:
    """Barangnya kini dibawa sopir. Gagal memindah pemegangnya tidak membatalkan catatan sopir: posisinya tetap terbaca dari
    `jemput`, dan gudang tetap bisa memindai saat tiba."""
    from services import kabar_retur
    from services import return_journey_service as journey
    pemegang = {"type": "armada", "name": p.get("driver_name") or isi["oleh"], "user_id": p.get("driver_user_id") or ""}
    sisa = qflow.expected_rolls(ret) if qflow.is_qc2(ret) else []
    lokasi = {r: ((ret.get("roll_locations") or {}).get(r) or {}).get("stage") for r in sisa}
    tercatat = False
    for tahap, dari in (("picked_up", None), ("handover", "with_holder")):
        ids = [r for r in sisa if lokasi[r] == dari]
        if not ids:
            continue
        try:
            await journey.scan(ret["id"], tahap, ids, "", isi["oleh"], note=isi["catatan"], holder=pemegang, doc_ref=p["number"],
                               sekarang=isi["pada"])
            tercatat = True
        except (ValueError, LookupError, journey.JourneyConflict, HTTPException) as exc:
            logger.warning("[jemput] pemegang barang retur %s tidak tercatat: %s", ret.get("number"), exc)
    if not tercatat:   # retur alur lama: tidak ada pindai pemegang, kabarnya tetap
        await kabar_retur.pindai(ret, {"stage": "picked_up", "holder": pemegang, "doc_ref": p["number"], "by": isi["oleh"],
                                       "roll_ids": [r for i in ret.get("items") or [] for r in i.get("roll_ids") or []]})


async def _kabari_gagal(ret: Dict[str, Any], p: Dict[str, Any], isi: Dict[str, Any], actor: Dict[str, Any]) -> None:
    from services import kabar_retur
    from services.so_override_service import notify_sales
    pesanan = await db.sales_orders.find_one({"id": ret.get("order_id") or "__none__"}, {"_id": 0})
    if pesanan:
        await notify_sales(pesanan, actor, f"Barang retur {ret.get('number', '')} tidak terambil", f"{ret.get('customer_name', '')}: {isi['catatan']}.")
    await kabar_retur.perlu_dijemput(ret, actor, ulang=p["number"])
