"""Layar masuk — besar kecil huruf email tidak menentukan, dan hitungan salah lima kali tetap berlaku.

HP menulis huruf pertama besar sendiri ("Budi@…"), dan sebagian akun lama tersimpan berhuruf besar. Dulu keduanya dijawab "tidak sesuai".
Dua akun aktif yang hanya beda huruf besar tidak ditebak: ditolak dengan pesan yang menyebut jalan keluarnya, dan hanya kepada orang
yang sandinya cocok dengan salah satunya, supaya halaman masuk tidak memberi tahu orang lain email mana yang terdaftar.
"""
import secrets

import pytest

from core_utils import hash_password, new_id

pytestmark = pytest.mark.anyio


async def _akun(db, email, sandi, status="active"):
    u = {"id": new_id("user"), "name": f"Uji {email[:6]}", "email": email, "role": "sales", "status": status, "password_hash": hash_password(sandi),
         "home_entity_id": "ent_ksc", "allowed_entity_ids": ["ent_ksc"]}
    await db.users.insert_one(dict(u))
    return u


async def _masuk(klien, email, sandi):
    klien.cookies.clear()
    r = await klien.post("/api/auth/login", json={"email": email, "password": sandi})
    klien.cookies.clear()
    return r


def _baru():
    return f"huruf.{secrets.token_hex(4)}@uji.id", "Sandi-" + secrets.token_hex(5)


async def test_huruf_besar_di_ketikan_dan_di_akun_lama(klien, db):
    email, sandi = _baru()
    u = await _akun(db, email, sandi)
    for ketikan in (email, email.upper(), email.capitalize(), f"  {email.capitalize()} "):
        r = await _masuk(klien, ketikan, sandi)
        assert r.status_code == 200 and r.json()["user"]["id"] == u["id"], (ketikan, r.text[:200])
    email, sandi = _baru()
    lama = await _akun(db, email.capitalize(), sandi)       # tersimpan berhuruf besar sejak dulu
    for ketikan in (email, email.capitalize(), email.upper()):
        r = await _masuk(klien, ketikan, sandi)
        assert r.status_code == 200 and r.json()["user"]["id"] == lama["id"], (ketikan, r.text[:200])


async def test_tanda_khusus_di_email_bukan_pola(klien, db):
    """Titik dan tanda tambah di email dibaca apa adanya: `a.b@…` tidak cocok dengan `axb@…`."""
    email, sandi = _baru()
    await _akun(db, email.replace(".", "x", 1), sandi)
    assert (await _masuk(klien, email, sandi)).status_code == 401
    assert (await _masuk(klien, ".*@uji.id", sandi)).status_code == 401
    plus = email.replace("@", "+gudang@")
    await _akun(db, plus, sandi)
    assert (await _masuk(klien, plus.capitalize(), sandi)).status_code == 200


async def test_dua_akun_beda_huruf_ditolak_dengan_jalan_keluar(klien, db):
    email, sandi = _baru()
    a, b = await _akun(db, email, sandi), await _akun(db, email.capitalize(), "Lain-" + sandi)
    for ketikan in (email, email.capitalize(), email.upper()):
        for s in (sandi, "Lain-" + sandi):
            r = await _masuk(klien, ketikan, s)
            assert r.status_code == 409, r.text
            assert "dua akun" in r.json()["detail"].lower() and "Admin" in r.json()["detail"], r.text
    assert (await _masuk(klien, email, "salah sama sekali")).status_code == 401, "orang lain tidak diberi tahu akunnya ada"
    assert await db.sessions.count_documents({"user_id": {"$in": [a["id"], b["id"]]}}) == 0
    await db.users.update_one({"id": b["id"]}, {"$set": {"status": "inactive"}})     # satu dinonaktifkan → yang tersisa bisa masuk lagi
    r = await _masuk(klien, email.upper(), sandi)
    assert r.status_code == 200 and r.json()["user"]["id"] == a["id"]


async def test_salah_lima_kali_dikunci_apa_pun_hurufnya(klien, db):
    email, sandi = _baru()
    await _akun(db, email.capitalize(), sandi)
    for ketikan in (email, email.upper(), email.capitalize(), email, email.upper()):
        r = await _masuk(klien, ketikan, "salah")
        assert r.status_code == 401 and "sandi" in r.json()["detail"], r.text
    r = await _masuk(klien, email, sandi)
    assert r.status_code == 429 and "Terlalu banyak" in r.json()["detail"], r.text


async def test_salah_lima_kali_dikunci_juga_untuk_email_kembar(klien, db):
    email, sandi = _baru()
    await _akun(db, email, sandi); await _akun(db, email.capitalize(), sandi)
    for _ in range(5):
        assert (await _masuk(klien, email, "salah")).status_code == 401
    assert (await _masuk(klien, email, sandi)).status_code == 429


async def test_huruf_yang_dianggap_sama_oleh_basis_data_memakai_hitungan_yang_sama(klien, db):
    """Basis data menganggap K (tanda Kelvin) = k dan ſ (s panjang) = s. Hitungannya harus sama, kalau tidak setiap ejaan mendapat jatah
    salah sendiri."""
    from services.user_admin_service import baku_email
    email = f"kasir.{secrets.token_hex(4)}@uji.id"
    sandi = "Sandi-" + secrets.token_hex(5)
    await _akun(db, email, sandi)
    ejaan = [email, email.replace("k", "\u212a"), email.replace("s", "\u017f", 1), email.upper().replace("K", "\u212a"), email.upper()]
    assert len({baku_email(e) for e in ejaan}) == 1
    for e in ejaan:
        assert (await _masuk(klien, e, "salah")).status_code == 401
    for e in ejaan:
        assert (await _masuk(klien, e, sandi)).status_code == 429, "jatah salahnya milik akunnya, bukan milik ejaannya"


async def test_yang_ditemukan_selalu_yang_dihitung(db):
    """Apa pun yang cocok di pencarian berhitungan sama dengan ketikannya."""
    from services.user_admin_service import akun_untuk_masuk, baku_email
    awal = f"\u00e5\u00df\u03bc{secrets.token_hex(4)}@uji.id"
    await _akun(db, awal, "x")
    for ketikan in (awal, awal.upper(), awal.replace("\u00e5", "\u212b"), awal.replace("\u03bc", "\u00b5")):
        for u in await akun_untuk_masuk(ketikan):
            assert baku_email(u["email"]) == baku_email(ketikan)


@pytest.mark.parametrize("email", ["a\x00b@uji.id", "a" * 250 + "@uji.id", "a\nb@uji.id"])
async def test_email_yang_tidak_mungkin_ada_ditolak(klien, db, email):
    r = await _masuk(klien, email, "apa saja")
    assert r.status_code == 400 and "email" in r.json()["detail"].lower(), (r.status_code, r.text[:200])
    assert await db.login_attempts.count_documents({"identifier": {"$regex": "uji.id$"}, "count": {"$gt": 100}}) == 0


async def test_sandi_aneh_dijawab_tidak_sesuai(klien, db):
    email, sandi = _baru()
    await _akun(db, email, sandi)
    for s in ("a\x00b", "x" * 5000):
        assert (await _masuk(klien, email, s)).status_code == 401
