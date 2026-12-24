"""G2-C (keputusan D9) — ganti kata sandi sendiri: sandi lama wajib, panjang dari pengaturan, sesi lain keluar, tercatat."""
import json

import pytest

from core_utils import hash_password, verify_password

pytestmark = pytest.mark.anyio
LAMA, BARU = "lama-" + "x" * 6, "baru-" + "y" * 6


async def _akun(db, akun, sesi):
    u = await akun("sales")
    await db.users.update_one({"id": u["id"]}, {"$set": {"password_hash": hash_password(LAMA)}})
    return u, await sesi(u), await sesi(u)


async def test_D9_ganti_sandi_sendiri(klien, db, akun, sesi):
    u, sini, lain = await _akun(db, akun, sesi)
    r = await klien.post("/api/auth/password", headers=sini, json={"current_password": LAMA, "new_password": BARU})
    assert r.status_code == 200, r.text
    assert r.json()["sessions_revoked"] >= 1
    assert (await klien.get("/api/auth/me", headers=sini)).status_code == 200, "perangkat ini tetap masuk"
    assert (await klien.get("/api/auth/me", headers=lain)).status_code == 401, "perangkat lain keluar"
    tersimpan = (await db.users.find_one({"id": u["id"]}))["password_hash"]
    assert verify_password(BARU, tersimpan) and not verify_password(LAMA, tersimpan)
    jejak = [a async for a in db.audit_logs.find({"action": "user_password_changed", "entity_id": u["id"]}, {"_id": 0})]
    assert len(jejak) == 1
    assert BARU not in json.dumps(jejak, default=str) and tersimpan not in json.dumps(jejak, default=str)


async def test_D9_ditolak_tanpa_mengubah_apa_pun(klien, db, akun, sesi):
    u, sini, lain = await _akun(db, akun, sesi)

    async def coba(lama, baru):
        r = await klien.post("/api/auth/password", headers=sini, json={"current_password": lama, "new_password": baru})
        return r.status_code, r.json().get("detail")
    kode, pesan = await coba("bukan ini", BARU)
    assert kode == 400 and "lama" in pesan
    kode, pesan = await coba(LAMA, "pendek")
    assert kode == 400 and "minimal 8 karakter" in pesan
    kode, pesan = await coba(LAMA, LAMA)
    assert kode == 400 and "berbeda" in pesan
    kode, pesan = await coba(LAMA, f" {BARU}")
    assert kode == 400 and "spasi" in pesan
    kode, pesan = await coba(LAMA, "p" * 80)
    assert kode == 400 and "paling panjang" in pesan
    assert (await klien.get("/api/auth/me", headers=lain)).status_code == 200
    assert verify_password(LAMA, (await db.users.find_one({"id": u["id"]}))["password_hash"])
    assert await db.audit_logs.count_documents({"action": "user_password_changed", "entity_id": u["id"]}) == 0
    assert (await klien.post("/api/auth/password", json={"current_password": LAMA, "new_password": BARU})).status_code == 401


async def test_D9_salah_berturut_turut_dikunci(klien, db, akun, sesi):
    _u, sini, _lain = await _akun(db, akun, sesi)
    for _ in range(5):
        assert (await klien.post("/api/auth/password", headers=sini, json={"current_password": "salah", "new_password": BARU})).status_code == 400
    r = await klien.post("/api/auth/password", headers=sini, json={"current_password": LAMA, "new_password": BARU})
    assert r.status_code == 429 and "menit" in r.text, r.text


async def test_D9_panjang_dari_pengaturan_dipakai_di_semua_pintu(klien, db, akun, sesi, kepala_admin):
    u, sini, _lain = await _akun(db, akun, sesi)
    assert (await klien.get("/api/auth/password", headers=sini)).json() == {"min_length": 8}
    r = await klien.put("/api/config/values", headers=kepala_admin, json={"items": [{"key": "keamanan.panjang_sandi_min", "value": 12,
                        "scope_type": "global", "scope_id": "", "reason": "uji panjang sandi"}]})
    assert r.status_code == 200, r.text
    assert (await klien.get("/api/auth/password", headers=sini)).json() == {"min_length": 12}
    sebelas = "s" * 11
    masuk = [await klien.post("/api/auth/password", headers=sini, json={"current_password": LAMA, "new_password": sebelas}),
             await klien.post(f"/api/users/{u['id']}/reset-password", headers=kepala_admin, json={"new_password": sebelas}),
             await klien.patch(f"/api/users/{u['id']}", headers=kepala_admin, json={"data": {"password": sebelas}}),
             await klien.post("/api/users", headers=kepala_admin, json={"name": "Uji", "email": "uji.g2c@kn.id", "role": "sales", "password": sebelas,
                                                                        "home_entity_id": "ent_ksc"})]
    assert [r.status_code for r in masuk] == [400] * 4 and all("minimal 12 karakter" in r.text for r in masuk), [r.text for r in masuk]
