"""Kanal tim (G8-B): ruang obrolan tetap per PT untuk satu lokasi, satu bagian, atau orang tertentu.

Anggota = akun yang ditugaskan di PT kanal, memegang `task.view`, dan masuk salah satu cakupannya: seluruh PT, lokasi kerja
(`users.location_site_ids`), peran, atau dipilih namanya. Pembuatnya selalu anggota. Pesannya ada di `obrolan_service`.
"""
from __future__ import annotations

from typing import Any, Dict, List

from fastapi import HTTPException

from core_utils import new_id, now_iso
from db import db

SEMUA, LOKASI, PERAN, ORANG = "semua", "lokasi", "peran", "orang"
CAKUPAN = {SEMUA: "Semua orang di PT ini", LOKASI: "Lokasi kerja", PERAN: "Peran", ORANG: "Orang tertentu"}


def _gagal(kode: int, pesan: str) -> HTTPException:
    return HTTPException(status_code=kode, detail=pesan)


async def anggota(u: Dict[str, Any], k: Dict[str, Any]) -> bool:
    from services.todo_service import alasan_bukan_penerima
    if await alasan_bukan_penerima(u, k["entity_id"]):
        return False
    if u["id"] == k.get("dibuat_oleh_id") or u["id"] in (k.get("anggota_ids") or []) or k["cakupan"] == SEMUA:
        return True
    if k["cakupan"] == LOKASI:
        return bool(set(k.get("lokasi_ids") or []) & set(u.get("location_site_ids") or []))
    return k["cakupan"] == PERAN and u.get("role") in (k.get("peran_ids") or [])


async def _isi(body: Dict[str, Any], entity_id: str) -> Dict[str, Any]:
    from role_registry import is_role
    from services.todo_service import alasan_bukan_penerima
    nama, ket = str(body.get("nama") or "").strip(), str(body.get("keterangan") or "").strip()
    cakupan = str(body.get("cakupan") or "")
    if not nama or len(nama) > 60 or len(ket) > 300:
        raise _gagal(422, "Isi nama kanal (paling panjang 60 huruf; keterangan 300 huruf).")
    if cakupan not in CAKUPAN:
        raise _gagal(422, "Pilih siapa anggota kanalnya.")
    out = {"nama": nama, "keterangan": ket, "cakupan": cakupan, "lokasi_ids": [], "peran_ids": [], "anggota_ids": []}
    if cakupan == LOKASI:
        out["lokasi_ids"] = await db.warehouse_sites.distinct("id", {"id": {"$in": [str(x) for x in body.get("lokasi_ids") or []]}})
    elif cakupan == PERAN:
        out["peran_ids"] = [str(x) for x in dict.fromkeys(body.get("peran_ids") or []) if is_role(str(x))]
    elif cakupan == ORANG:
        for uid in dict.fromkeys(str(x) for x in body.get("anggota_ids") or []):
            if not await alasan_bukan_penerima(await db.users.find_one({"id": uid}, {"_id": 0}), entity_id):
                out["anggota_ids"].append(uid)
    if cakupan != SEMUA and not (out["lokasi_ids"] or out["peran_ids"] or out["anggota_ids"]):
        raise _gagal(422, f"Pilih paling sedikit satu {CAKUPAN[cakupan].lower()}.")
    if await db.kerja_kanal.find_one({"entity_id": entity_id, "nama": nama, "arsip": False, "id": {"$ne": body.get("id") or ""}}, {"_id": 1}):
        raise _gagal(409, f"Kanal “{nama}” sudah ada.")
    return out


async def buat(actor: Dict[str, Any], body: Dict[str, Any], entity_id: str) -> Dict[str, Any]:
    at = now_iso()
    k = {"id": new_id("kkn"), "entity_id": entity_id, **await _isi(body, entity_id), "arsip": False, "dibuat_oleh_id": actor["id"],
         "dibuat_oleh": actor.get("name", ""), "pesan_terakhir_at": "", "created_at": at, "updated_at": at}
    await db.kerja_kanal.insert_one(dict(k))
    return k


async def ubah(k: Dict[str, Any], body: Dict[str, Any]) -> Dict[str, Any]:
    set_ = {**await _isi({**k, **body, "id": k["id"]}, k["entity_id"]), "updated_at": now_iso()}
    if body.get("arsip") is not None:
        set_["arsip"] = bool(body["arsip"])
    await db.kerja_kanal.update_one({"id": k["id"]}, {"$set": set_})
    return {**k, **set_}


async def daftar_saya(actor: Dict[str, Any], scope: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Kanal yang saya ikuti, yang ada pesan barunya di atas. `belum_dibaca` = ada pesan orang lain sesudah terakhir dibuka."""
    baca = {b["ruang_id"]: b["at"] async for b in db.kerja_baca.find({"user_id": actor["id"]}, {"_id": 0, "ruang_id": 1, "at": 1})}
    out = []
    async for k in db.kerja_kanal.find({**scope, "arsip": False}, {"_id": 0}).sort([("pesan_terakhir_at", -1), ("nama", 1)]).limit(200):
        if await anggota(actor, k):
            out.append({**k, "cakupan_label": CAKUPAN[k["cakupan"]],
                        "belum_dibaca": str(k.get("pesan_terakhir_at") or "") > baca.get(k["id"], "")})
    return out


async def tandai_dibaca(uid: str, kanal_id: str) -> None:
    await db.kerja_baca.update_one({"_id": f"{uid}:{kanal_id}"}, {"$set": {"user_id": uid, "ruang_id": kanal_id, "at": now_iso()}}, upsert=True)
