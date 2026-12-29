"""ALUR-KIRIM — dari gudang ini barang pesanan berangkat lewat mana: dibawa dulu ke gedung Transit, atau langsung dari gudangnya.

Diatur di profil gudang (`jalur_kirim`, `gudang_transit_id`). Kosong = bawaannya: ada gedung Transit lain di lokasi yang sama → lewat
Transit; selain itu langsung (Soreang dan Jakarta: satu gudang untuk semua jenis barang). Lokasi lain mendapat Transit nanti cukup dengan
menandai gedungnya, tanpa mengubah kode. Satu-satunya tempat yang memutuskan ini; layar dan pintu lain bertanya ke sini.

`lewat_gerbang` — gedung yang mengirim langsung dan gerbang keluarnya sudah terpasang: surat jalannya harus berlaku sebelum barangnya
lewat gerbang, jadi terbit di dalam gudang dan truknya berangkat sesudahnya. Logika gerbangnya sendiri tidak disentuh.
"""
from __future__ import annotations

from typing import Any, Dict, Iterable, Optional

from fastapi import HTTPException

from db import db

TRANSIT, LANGSUNG = "transit", "langsung"
PILIHAN = ("", TRANSIT, LANGSUNG)
KOLOM = ("jalur_kirim", "gudang_transit_id")
_BACA = {"_id": 0, "id": 1, "name": 1, "site_id": 1, "roles": 1, "active": 1, "jalur_kirim": 1, "gudang_transit_id": 1, "gate_config": 1, "stock_mode": 1}


def _transit(w: Optional[Dict[str, Any]]) -> bool:
    from services.warehouse_profile_service import fungsi
    return bool(w) and TRANSIT in fungsi(w.get("roles")) and w.get("active", True) is not False


def hitung(w: Dict[str, Any], semua: Iterable[Dict[str, Any]], lokasi: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    """Jalur satu gudang dari daftar semua gudang. Tanpa basis data, supaya mudah diuji."""
    from services.warehouse_profile_service import gate_policy_of
    per = {x["id"]: x for x in semua}
    pilih, tujuan = str(w.get("jalur_kirim") or ""), per.get(w.get("gudang_transit_id") or "")
    di = (lokasi or {}).get(w.get("site_id") or "", "")
    sini = sorted((x for x in per.values() if _transit(x) and w.get("site_id") and x.get("site_id") == w["site_id"] and x["id"] != w["id"]), key=lambda x: x["name"])
    if _transit(w) or pilih == LANGSUNG:
        tujuan, sebab = None, "Gedung ini sendiri tempat memuat" if _transit(w) else "Diatur langsung dari gudang ini"
    elif pilih == TRANSIT and _transit(tujuan) and tujuan["id"] != w["id"]:
        sebab = "Diatur lewat gedung Transit"
    else:
        tujuan = sini[0] if sini else None
        sebab = f"Ada {tujuan['name']}" + (f" di {di}" if di else "") if tujuan else f"Tidak ada gedung Transit di {di or 'lokasinya'}"
    p = gate_policy_of(w)
    gerbang = p["effective_mode"] == "gate"
    if tujuan:
        return {"cara": TRANSIT, "transit_id": tujuan["id"], "transit_nama": tujuan["name"], "lewat_gerbang": False, "bergerbang": bool(gerbang and p["device_ids_out"]), "sebab": sebab, "peringatan": ""}
    # gudangnya dinyatakan bergerbang tetapi alat pintu keluarnya belum diisi: disebut, supaya tidak dikira gerbangnya ikut menjaga
    ingat = f"Gerbang {w.get('name') or 'gudang ini'} belum punya alat di pintu keluar, jadi surat jalan terbit saat Berangkat." if gerbang and not p["device_ids_out"] and not _transit(w) else ""
    return {"cara": LANGSUNG, "transit_id": "", "transit_nama": "", "lewat_gerbang": bool(gerbang and p["device_ids_out"]), "bergerbang": bool(gerbang and p["device_ids_out"]), "sebab": sebab, "peringatan": ingat}


def untuk_truk(j: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """Jalur tempat muat sebuah pengiriman. Truk dari versi sebelumnya yang dimuat di gudang penyimpanan tetap boleh jalan dari sana, dan
    gerbangnya meminta suratnya berlaku dulu."""
    j = j or {}
    return {**j, "lewat_gerbang": True} if j.get("cara") == TRANSIT and j["bergerbang"] else j


async def semua(ids: Optional[Iterable[str]] = None) -> Dict[str, Dict[str, Any]]:
    """{gudang: jalurnya}. Dibaca segar: mengubah pengaturannya berlaku di tekanan berikutnya."""
    rows = await db.warehouses.find({}, _BACA).to_list(None)
    lokasi = {s["id"]: s.get("name", "") async for s in db.warehouse_sites.find({}, {"_id": 0, "id": 1, "name": 1})}
    mau = None if ids is None else set(ids)
    return {w["id"]: {**hitung(w, rows, lokasi), "gudang": w["name"]} for w in rows if mau is None or w["id"] in mau}


async def satu(warehouse_id: str) -> Dict[str, Any]:
    j = (await semua([warehouse_id])).get(warehouse_id)
    if not j:
        raise HTTPException(status_code=404, detail="Gudang tidak ditemukan.")
    return j


async def periksa_isian(warehouse_id: str, data: Dict[str, Any]) -> Dict[str, Any]:
    """Isian profil gudang yang sah. Transit yang disebut harus gedung Transit yang aktif dan bukan gedung ini sendiri."""
    out = {k: str(data.get(k) or "").strip() for k in KOLOM if k in data}
    if out.get("jalur_kirim", "") not in PILIHAN:
        raise HTTPException(status_code=400, detail="Kirim lewat harus salah satu: ikut bawaan, lewat Transit, atau langsung dari gudang ini.")
    tujuan = out.get("gudang_transit_id")
    if tujuan:
        w = await db.warehouses.find_one({"id": tujuan}, _BACA)
        if not _transit(w) or tujuan == warehouse_id:
            raise HTTPException(status_code=400, detail="Pilih gedung Transit yang masih aktif.")
    if out.get("jalur_kirim") == TRANSIT and not tujuan and "gudang_transit_id" in data:
        if (await semua([warehouse_id])).get(warehouse_id, {}).get("cara") != TRANSIT:
            raise HTTPException(status_code=400, detail="Tidak ada gedung Transit di lokasi ini. Pilih gedung Transit tujuannya.")
    return out
