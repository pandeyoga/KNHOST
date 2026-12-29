"""Akun gudang yang belum punya gudang tugas. Baca saja, untuk dijalankan sebelum pemasangan alur kirim baru.

Sejak W5 (29 Des 2026) akun gudang yang punya gudang tugas selalu hanya melihat gudang itu. Yang belum punya masih melihat semua gudang, atau
tidak melihat apa pun bila pengaturan "Petugas gudang wajib punya gudang tugas" dinyalakan. Keluarannya hanya nama dan peran, tanpa email atau
data pribadi lain.

    python scripts/lapor_akun_gudang_tanpa_tugas.py
"""
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))


async def kumpulkan() -> dict:
    from db import db
    from role_registry import category_of
    from services import location_scope
    tanpa, punya = [], 0
    async for u in db.users.find({"status": {"$nin": ["inactive", "disabled", "archived"]}}, {"_id": 0, "name": 1, "role": 1, "location_site_ids": 1, "location_warehouse_ids": 1}):
        if category_of(u.get("role")) != location_scope.SCOPED_CATEGORY:
            continue
        if u.get("location_site_ids") or u.get("location_warehouse_ids"):
            punya += 1
        else:
            tanpa.append({"nama": u.get("name") or "(tanpa nama)", "peran": u.get("role") or ""})
    return {"tanpa": sorted(tanpa, key=lambda x: x["nama"].lower()), "punya": punya, "wajib": await location_scope.enforced()}


def kalimat(h: dict) -> str:
    akibat = "tidak melihat pekerjaan gudang mana pun" if h["wajib"] else "masih melihat pekerjaan semua gudang"
    baris = [f"Akun gudang yang sudah punya gudang tugas: {h['punya']}.", f"Yang belum: {len(h['tanpa'])}" + (f", dan sekarang {akibat}:" if h["tanpa"] else ".")]
    return "\n".join([*baris, *(f"  {x['nama']} ({x['peran']})" for x in h["tanpa"])])


if __name__ == "__main__":
    print(kalimat(asyncio.run(kumpulkan())))
