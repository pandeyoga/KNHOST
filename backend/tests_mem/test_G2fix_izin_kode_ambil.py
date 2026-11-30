"""G2-fix (tinjauan akhir G2, izin Important 4; ketetapan lead) — izin baru G2-C1 `logistics.view_pickup_code` untuk peran
TERSIMPAN yang hari ini melihat kode ambil.

Sebelum G2-C1: kode ambil terlihat oleh pemegang `logistics.view` kecuali peran Gudang/Sopir dan peran kustom beracuan
keduanya (`PICKUP_CODE_HIDDEN_ROLES` lewat `role_in`). G2-C1 meneruskan izin baru hanya lewat bawaan (peran bawaan & kustom
yang mengikuti modul peran dasarnya) → peran kustom Tanpa Acuan kehilangan kode ambil diam-diam. Migrasi sekali jalan
`custom_role_service.migrate_pickup_code_permission` (pola KB-0, sesudah registri peran kustom dimuat) memotret perilaku
itu menjadi izin; skrip `scripts/blueprint/lapor_izin_kode_ambil.py` (mode lapor, H3) menyebut perannya.

Fixture: peran kustom dibuat lewat API (`POST /api/access/roles`); penanda migrasi dicabut dari `migrations_applied` untuk
meniru basis data sebelum migrasi (instalasi uji sudah menjalankannya saat menyala, sebelum peran-peran ini ada).
"""
from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

pytestmark = pytest.mark.anyio
ROOT = Path(__file__).resolve().parents[2]


def _skrip():
    spec = importlib.util.spec_from_file_location("lapor_izin_kode_ambil_uji",
                                                  ROOT / "scripts" / "blueprint" / "lapor_izin_kode_ambil.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


async def _peran_beracuan(klien, kepala_admin, base: str, label: str) -> str:
    r = await klien.post("/api/access/roles", headers=kepala_admin,
                         json={"label": label, "base_role": base, "description": "peran uji G2-fix"})
    assert r.status_code == 200, r.text
    j = r.json()
    return (j.get("role") or j)["id"]


async def test_G2fix_Z_I4_peran_tersimpan_yang_melihat_kode_ambil_menerima_izin(klien, db, kepala_admin, akun,
                                                                                peran_tanpa_acuan):
    from services import custom_role_service as crs
    from services.logistics_service import boleh_lihat_kode_ambil
    lihat = await peran_tanpa_acuan({"logistics": ["view"]}, label="Kurir Admin Tanpa Acuan")
    lihat_ubah = await peran_tanpa_acuan({"logistics": ["view", "update"]}, label="Ekspedisi Tanpa Acuan")
    tanpa_logistik = await peran_tanpa_acuan({"order": ["view"]}, label="Tanpa Logistik")
    gudang = await _peran_beracuan(klien, kepala_admin, "warehouse", "Gudang Cabang Uji")
    sopir = await _peran_beracuan(klien, kepala_admin, "driver", "Sopir Cabang Uji")
    u = await akun(lihat)
    assert await boleh_lihat_kode_ambil(u) is False          # sesudah G2-C1, sebelum migrasi: hilang diam-diam
    await db.permission_settings.update_one({"id": "default"},
                                            {"$pull": {"migrations_applied": crs.KODE_AMBIL_MIGRATION_ID}})
    laporan = await _skrip().lapor()
    assert laporan["sudah_berjalan"] is False and {lihat, lihat_ubah} <= set(laporan["akan_diberi"]), laporan
    assert not {gudang, sopir, tanpa_logistik} & set(laporan["akan_diberi"]), laporan
    assert (await db.permission_settings.find_one({"id": "default"}, {"_id": 0}))["matrix"][lihat].get(
        "logistics") == ["view"]                              # lapor tidak menulis
    hasil = await crs.migrate_pickup_code_permission()
    assert {lihat, lihat_ubah} <= set(hasil["diberi"]) and not {gudang, sopir, tanpa_logistik} & set(hasil["diberi"])
    assert await boleh_lihat_kode_ambil(u) is True
    assert await boleh_lihat_kode_ambil(await akun(gudang)) is False   # pemverifikasi tetap tidak melihat
    assert await boleh_lihat_kode_ambil(await akun(sopir)) is False
    kustom = await db.custom_roles.find_one({"id": lihat}, {"_id": 0})
    assert kustom["levels"].get("logistics") not in (None, "none"), kustom["levels"]
    # idempoten: penanda tercatat → panggilan ulang tidak memberi apa pun
    assert (await crs.migrate_pickup_code_permission())["diberi"] == []
    laporan = await _skrip().lapor()
    assert laporan["sudah_berjalan"] is True and {lihat, lihat_ubah} <= set(laporan["sudah_diberi"]), laporan
    # izin yang diberi bisa dicabut Admin dan tidak kembali (migrasi tidak berjalan lagi)
    r = await klien.patch(f"/api/access/roles/{lihat}", headers=kepala_admin,
                          json={"permissions": {"logistics": ["view"]}})
    assert r.status_code == 200, r.text
    await crs.migrate_pickup_code_permission()
    assert await boleh_lihat_kode_ambil(u) is False
