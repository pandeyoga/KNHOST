"""G3-C — REDAKTOR NOMINAL satu pintu (permintaan pemilik 29 Nov; keputusan M36–M42).

Registri (angka mana milik kelompok mana) ada di `nominal_registry.py`. Berkas ini pelaksananya: kelompok yang
tersembunyi untuk seorang pengguna (dari IZIN perannya, bukan nama peran), penyamaran objek respons/dokumen, antrean
meja, konteks cetak, dan pemeriksa penanda yang dikirim balik. Dipakai middleware respons (`services/redaksi_respons.py`)
dan agregator yang tidak lewat JSON (PDF, WA, ekspor, Tanya KN).
"""
from __future__ import annotations

import time
from typing import Any, Dict, FrozenSet, Mapping, Optional

import nominal_registry as reg

_cache: Dict[str, Any] = {}
_TTL = 15.0


def tersembunyi(perms: Optional[Mapping[str, Any]]) -> FrozenSet[str]:
    """Kelompok AKTIF yang tidak dipegang peran berizin `perms` (aksi `nominal.<kelompok>`; `"*"` = semua).
    `perms=None` = pemanggil sistem (tanpa pengguna) → tidak ada yang disamarkan."""
    if perms is None:
        return frozenset()
    held = set((perms or {}).get(reg.SUMBER_DAYA) or [])
    if "*" in held:
        return frozenset()
    return frozenset(k for k in reg.AKTIF if k not in held)


async def tersembunyi_untuk(user: Optional[Dict[str, Any]]) -> FrozenSet[str]:
    """Kelompok tersembunyi untuk pengguna (matriks yang sama dengan `has_permission`)."""
    if not user:
        return frozenset()
    from dependencies import permission_matrix
    return tersembunyi((await permission_matrix()).get(user.get("role") or "") or {})


async def tersembunyi_token(token: str) -> FrozenSet[str]:
    """Seperti `tersembunyi_untuk`, dari token sesi; cache 15 dtk yang ikut dibatalkan `field_visibility.invalidate`
    (dipanggil setiap matriks izin disimpan)."""
    if not token:
        return frozenset()
    from services import field_visibility as fv
    hit = _cache.get(token)
    now = time.time()
    if hit and hit[0] > now and hit[2] == fv._version["n"]:   # noqa: SLF001 — versi matriks bersama
        return hit[1]
    from db import db
    session = await db.sessions.find_one({"token": token}, {"_id": 0, "user_id": 1})
    user = await db.users.find_one({"id": (session or {}).get("user_id")}, {"_id": 0, "role": 1}) if session else None
    hidden = await tersembunyi_untuk(user) if user else frozenset()
    _cache[token] = (now + _TTL, hidden, fv._version["n"])   # noqa: SLF001
    return hidden
