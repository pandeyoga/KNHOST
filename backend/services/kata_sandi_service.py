"""G2-C (keputusan D9) — aturan kata sandi satu tempat, dan ganti sandi oleh pemilik akunnya sendiri.

Panjang paling sedikit adalah pengaturan `keamanan.panjang_sandi_min`; dipakai juga saat akun dibuat, disunting, dan sandinya
disetel ulang Admin, jadi ketiganya selalu sama. Kata sandi tidak pernah masuk catatan perubahan, hanya kejadiannya.
"""
from __future__ import annotations

from typing import Any, Dict, Iterable, Optional

from fastapi import HTTPException

from core_utils import hash_password, now_iso, verify_password
from db import db
from services.nilai_pengaturan import nilai

#: Batas penyandi (bcrypt membaca 72 bita pertama saja); sandi yang lebih panjang ditolak, bukan dipotong diam-diam.
PALING_PANJANG = 72


async def panjang_minimal() -> int:
    return int(await nilai("keamanan.panjang_sandi_min"))


async def periksa_baru(sandi: str) -> str:
    """Sandi baru yang sah, atau ditolak dengan kalimat (tidak pernah memantulkan isi sandinya)."""
    sandi = sandi or ""
    minimal = await panjang_minimal()
    if len(sandi) < minimal:
        raise HTTPException(status_code=400, detail=f"Kata sandi minimal {minimal} karakter.")
    if len(sandi.encode("utf-8")) > PALING_PANJANG:
        raise HTTPException(status_code=422, detail=f"Kata sandi terlalu panjang: paling panjang {PALING_PANJANG} huruf atau angka. Emoji dan huruf "
                                                    "beraksen dihitung lebih dari satu.")
    if sandi != sandi.strip():
        raise HTTPException(status_code=400, detail="Kata sandi tidak boleh diawali atau diakhiri spasi.")
    return sandi


async def ganti_sendiri(user_id: str, lama: str, baru: str, sesi_ini: Iterable[str]) -> Optional[Dict[str, Any]]:
    """Ganti sandi akun sendiri: sandi lama harus benar, sesi di perangkat lain dikeluarkan, sesi ini tetap masuk.
    `None` = sandi lama salah (pemanggil menghitung percobaannya)."""
    akun = await db.users.find_one({"id": user_id, "status": "active"}, {"_id": 0, "password_hash": 1}) or {}
    tersimpan = akun.get("password_hash") or ""
    if not verify_password(lama or "", tersimpan):
        return None
    baru = await periksa_baru(baru)
    if baru == lama:
        raise HTTPException(status_code=400, detail="Kata sandi baru harus berbeda dari yang lama.")
    # Syarat sandi tersimpan: bila sandinya baru saja diganti dari tempat lain, perubahan ini tidak menimpanya.
    lama_dokumen = await db.users.find_one_and_update(
        {"id": user_id, "status": "active", "password_hash": tersimpan},
        {"$set": {"password_hash": hash_password(baru), "password_changed_at": now_iso(), "updated_at": now_iso()}},
        projection={"_id": 0, "id": 1})
    if not lama_dokumen:
        raise HTTPException(status_code=409, detail="Kata sandi akun ini baru saja diganti dari tempat lain. Masuk lagi, lalu coba sekali lagi.")
    keluar = await db.sessions.delete_many({"user_id": user_id, "token": {"$nin": [t for t in sesi_ini if t]}})
    return {"sessions_revoked": keluar.deleted_count}
