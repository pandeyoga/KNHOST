"""G4-A — barang yang gagal kirim dibawa truk lain dengan surat jalan yang SAMA.

Barangnya sudah keluar buku dan surat jalannya tetap berlaku, jadi mengganti truk tidak menyentuh stok maupun jurnal. Yang
berubah hanya pengirimannya: catatan truk pertama tetap "gagal kirim" selamanya (`digantikan` menyebut penerusnya), dan truk
kedua mendapat pengiriman baru yang membawa surat jalan itu.

Logistik memilihnya dengan memasukkan kiriman yang gagal ke perjalanan baru (`muatan[].kirim_ulang`). Selama perjalanan itu
masih disusun tidak ada yang berubah; perpindahannya terjadi saat truknya BERANGKAT. Bila barangnya sudah kembali ke gudang,
jalan lainnya adalah membatalkan surat jalannya lalu menerbitkan yang baru.

TAHAN MATI. Id pengiriman baru dihitung dari pengiriman lama + perjalanannya, dan perjalanannya sudah tercatat berangkat lebih
dulu, jadi menekan Berangkat lagi meneruskan perpindahan yang terhenti dan tidak membuat pengiriman kedua.
"""
from __future__ import annotations

import hashlib
from typing import Any, Dict, Iterable, List, Set, Tuple

from core_utils import next_doc_number, now_iso
from db import db
from services import pintu_status
from services import rencana_kirim as rk

COLL = "logistics_deliveries"
#: isian kendaraan/ekspedisi yang diambil dari perjalanannya
ARMADA = ("mode", "vehicle_id", "vehicle_plate", "driver_user_id", "driver_name", "courier_name", "service_level", "tracking_no",
          "ekspedisi_id")
_TIDAK_IKUT = ("_id", "digantikan", "loaded_at", "departed_at", "delivered_at", "completed_at", "route_order", "fail_reason", "pod",
              "sj_gagal", "truk_gagal", "angkut_gagal")


def bisa(d: Dict[str, Any]) -> bool:
    """Pengiriman yang gagal (atau gagal lalu dijadwalkan ulang) dan belum diteruskan truk lain."""
    if d.get("mode") == "self_pickup" or d.get("digantikan"):
        return False
    return d.get("status") == "failed" or (d.get("status") in ("prepared", "loaded") and bool(d.get("departed_at")))


def surat_jalan_ulang(sj: Iterable[Dict[str, Any]], kirim: Dict[str, Dict[str, Any]]) -> Set[str]:
    """Id surat jalan dari `sj` (semua milik satu kiriman) yang bisa dibawa truk lain apa adanya."""
    sj = list(sj)
    punya = {s["id"] for s in sj}
    return {s["id"] for s in sj if (d := kirim.get(s.get("logistics_id") or "")) and bisa(d) and set(d.get("shipment_ids") or []) <= punya}


async def cari(order: Dict[str, Any], rencana_id: str) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """→ (pengiriman gagal yang bisa dibawa truk lain, pengiriman gagal yang tercampur pesanan atau kiriman lain)."""
    from services.rencana_keadaan import _sj_kiriman
    sj = await _sj_kiriman(order, rencana_id)
    ids = list({s["logistics_id"] for s in sj if s.get("logistics_id")})
    punya = {s["id"] for s in sj}
    gagal = [d async for d in db[COLL].find({"id": {"$in": ids}}, {"_id": 0}).sort("created_at", 1) if bisa(d)]
    utuh = [d for d in gagal if set(d.get("shipment_ids") or []) <= punya]
    return utuh, [d for d in gagal if d not in utuh]


def _alasan(d: Dict[str, Any]) -> str:
    """Alasan gagalnya; bila sudah dijadwalkan ulang, alasannya diambil dari riwayatnya."""
    return d.get("fail_reason") or next((e.get("note") or "" for e in reversed(d.get("timeline") or []) if e.get("to_status") == "failed"), "")


def _id_baru(lama: str, perjalanan_id: str) -> str:
    return "lgs_" + hashlib.sha256(f"{lama}:{perjalanan_id}".encode()).hexdigest()[:20]


async def siap_diambil(m: Dict[str, Any], perjalanan_id: str) -> List[Dict[str, Any]]:
    """Pengiriman gagal milik muatan ini yang masih harus dipindah ke perjalanan ini (termasuk yang terhenti di tengah)."""
    if not m.get("kirim_ulang"):
        return []
    out = []
    async for d in db[COLL].find({"id": {"$in": m["kirim_ulang"]}}, {"_id": 0}):
        if bisa(d) or (d.get("digantikan") or {}).get("perjalanan_id") == perjalanan_id and await db.shipments.find_one(
                {"logistics_id": d["id"], "status": {"$nin": ["cancelled", "void"]}}, {"_id": 1}):
            out.append(d)
    return out


async def ambil_alih(d: Dict[str, Any], p: Dict[str, Any], actor: Dict[str, Any]) -> str:
    """Pindahkan surat jalan pengiriman gagal `d` ke perjalanan `p` yang berangkat. → id pengiriman barunya."""
    from services.logistics_service import _event
    ganti = d.get("digantikan") or {}
    baru = _id_baru(d["id"], p["id"])
    if ganti.get("perjalanan_id") != p["id"]:
        ganti = {"id": baru, "number": await next_doc_number(COLL, "number", "LG-", entity_id=d.get("entity_id") or ""),
                 "perjalanan_id": p["id"], "perjalanan": p["number"], "pada": now_iso()}
        res = await pintu_status.tulis(COLL, {"id": d["id"], "status": d["status"], "digantikan": None}, {
            "$set": {"status": "failed", "fail_reason": _alasan(d), "digantikan": ganti, "updated_at": now_iso()},
            "$push": {"timeline": _event("resent", actor.get("name", ""), f"Dikirim ulang dengan {p['number']} ({ganti['number']})")}})
        if not res.modified_count:
            raise rk.galat("STATE_CHANGED", f"{d['number']} baru saja diubah orang lain. Muat ulang lalu coba lagi.", 409)
    isi = {k: v for k, v in d.items() if k not in _TIDAK_IKUT}
    isi.update({
        **{k: p.get(k) or "" for k in ARMADA}, "id": baru, "number": ganti["number"], "perjalanan_id": p["id"], "eta": p.get("tanggal") or "",
        "status": "prepared", "photos": [], "positions": [], "pod": None, "fail_reason": "", "shipping_cost": 0, "notes": "",
        "mengulang": {"id": d["id"], "number": d["number"]}, "created_by": actor.get("name", ""), "created_at": now_iso(), "updated_at": now_iso(),
        "timeline": [_event("created", actor.get("name", ""), f"Mengulang {d['number']} yang gagal kirim")]})
    await db[COLL].update_one({"id": baru}, {"$setOnInsert": isi}, upsert=True)
    await db.shipments.update_many({"id": {"$in": d.get("shipment_ids") or []}, "logistics_id": d["id"]}, {"$set": {
        "logistics_id": baru, "logistics_number": ganti["number"], "logistics_status": "prepared", "logistics_mode": p["mode"],
        "perjalanan_id": p["id"], "updated_at": now_iso()}})
    return baru
