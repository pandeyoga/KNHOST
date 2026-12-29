"""G4-A — daftar ekspedisi: nama, layanan, kontak, dan pemasok terkait (tempat tagihan ongkirnya dicatat).

Satu daftar untuk semua PT (koleksi `ekspedisi`, tidak dibatasi PT) karena satu truk boleh membawa barang beberapa PT.
Yang sudah dipakai kiriman tidak dihapus, hanya dinonaktifkan: riwayat tetap menyebut namanya.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from fastapi import HTTPException
from pymongo import ReturnDocument

from core_utils import new_id, now_iso
from db import db

COLL = "ekspedisi"
MAKS_LAYANAN = 20


def _teks(v: Any, maks: int = 120) -> str:
    return " ".join(str(v or "").split())[:maks]


def _layanan(isi: Any) -> List[Dict[str, Any]]:
    out: Dict[str, Dict[str, Any]] = {}
    for x in (isi or [])[:MAKS_LAYANAN]:
        x = x if isinstance(x, dict) else {"nama": x}
        nama = _teks(x.get("nama"), 60)
        if nama:
            out.setdefault(nama.lower(), {"nama": nama, "perkiraan_hari": _teks(x.get("perkiraan_hari"), 30)})
    return list(out.values())


async def daftar(q: str = "", *, hanya_aktif: bool = False) -> List[Dict[str, Any]]:
    import re
    saring: Dict[str, Any] = {"aktif": True} if hanya_aktif else {}
    if _teks(q):
        pola = {"$regex": re.escape(_teks(q)), "$options": "i"}
        saring["$or"] = [{"nama": pola}, {"kontak_nama": pola}, {"telepon": pola}, {"layanan.nama": pola}]
    rows = await db[COLL].find(saring, {"_id": 0}).sort([("nama", 1), ("id", 1)]).to_list(1000)
    ids = [r["supplier_id"] for r in rows if r.get("supplier_id")]
    nama = {s["id"]: s.get("name", "") async for s in db.suppliers.find({"id": {"$in": ids}}, {"_id": 0, "id": 1, "name": 1})}
    for r in rows:
        r["supplier_name"] = nama.get(r.get("supplier_id") or "", "")
    return rows


async def ambil(ekspedisi_id: str) -> Dict[str, Any]:
    e = await db[COLL].find_one({"id": ekspedisi_id or "__none__"}, {"_id": 0})
    if not e:
        raise HTTPException(status_code=404, detail="Ekspedisi tidak ditemukan.")
    return e


async def pilihan_satu(ekspedisi_id: str) -> Optional[Dict[str, Any]]:
    """Ekspedisi yang masih boleh dipilih, atau None."""
    return await db[COLL].find_one({"id": ekspedisi_id or "__none__", "aktif": True}, {"_id": 0})


def lama_hari(perkiraan: Any) -> Optional[int]:
    """Hari terlama dari perkiraan layanan yang ditulis bebas: "2 sampai 3 hari" → 3; tanpa angka → None."""
    import re
    angka = [int(x) for x in re.findall(r"\d+", str(perkiraan or ""))]
    return max(angka) if angka else None


async def lama_layanan() -> Dict[tuple, Optional[int]]:
    """{(ekspedisi, nama layanan): hari terlamanya}, termasuk ekspedisi yang sudah dinonaktifkan."""
    return {(e["id"], x.get("nama")): lama_hari(x.get("perkiraan_hari")) async for e in db[COLL].find({}, {"_id": 0, "id": 1, "layanan": 1}) for x in e.get("layanan") or []}


async def _isi(data: Dict[str, Any], kecuali: str = "") -> Dict[str, Any]:
    nama = _teks(data.get("nama"))
    if len(nama) < 2:
        raise HTTPException(status_code=400, detail="Isi nama ekspedisi (minimal 2 huruf).")
    kunci = nama.lower()
    kembar = await db[COLL].find_one({"nama_kunci": kunci, "id": {"$ne": kecuali}}, {"_id": 0, "id": 1, "aktif": 1})
    if kembar:
        raise HTTPException(status_code=409, detail=f"{nama} sudah ada di daftar"
                            + ("." if kembar.get("aktif") else ", tetapi dinonaktifkan. Aktifkan lagi yang itu."))
    sid = _teks(data.get("supplier_id"), 80)
    if sid and not await db.suppliers.find_one({"id": sid}, {"_id": 1}):
        raise HTTPException(status_code=400, detail="Pemasok terkait tidak ditemukan. Pilih dari daftar.")
    return {"nama": nama, "nama_kunci": kunci, "layanan": _layanan(data.get("layanan")), "supplier_id": sid,
            "kontak_nama": _teks(data.get("kontak_nama")), "telepon": _teks(data.get("telepon"), 40),
            "catatan": _teks(data.get("catatan"), 300)}


async def simpan(data: Dict[str, Any], actor: Dict[str, Any], ekspedisi_id: str = "") -> Dict[str, Any]:
    kini = now_iso()
    if not ekspedisi_id:
        doc = {"id": new_id("eks"), **await _isi(data), "aktif": True, "created_by": actor.get("name", ""),
               "created_at": kini, "updated_at": kini}
        await db[COLL].insert_one(dict(doc))
        return doc
    lama = await ambil(ekspedisi_id)
    isi = await _isi({**lama, **{k: v for k, v in data.items() if v is not None}}, ekspedisi_id)
    if data.get("aktif") is not None:
        isi["aktif"] = bool(data["aktif"])
    return await db[COLL].find_one_and_update({"id": ekspedisi_id}, {"$set": {
        **isi, "updated_by": actor.get("name", ""), "updated_at": kini}}, projection={"_id": 0},
        return_document=ReturnDocument.AFTER)
