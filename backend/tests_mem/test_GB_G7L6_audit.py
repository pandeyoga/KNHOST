"""G7-L6 — Catatan audit: saringan pelaku, jenis data, aksi, dan tanggal dikerjakan server (dulu dikirim layar tetapi diabaikan),
berhalaman, dan pilihan saringannya berasal dari catatan yang benar-benar ada.
"""
from __future__ import annotations

import pytest

pytestmark = pytest.mark.anyio
KSC, KANDA = "ent_ksc", "ent_kanda"


def _baris(i, **x):
    return {"id": f"aud_g7l6_{i}", "actor": "Sari Uji", "role": "manager", "action": "g7l6_diubah", "entity_type": "customer", "entity_id": f"cust_{i}",
            "scope_entity_id": KSC, "before": None, "after": {"name": f"Toko {i}"}, "reason": "", "timestamp": "2026-11-10T03:00:00+00:00", **x}


@pytest.fixture
async def catatan(db):
    await db.audit_logs.insert_many([
        _baris(1), _baris(2, action="g7l6_dibuat"), _baris(3, actor="Tono Uji"),
        # 11 November 2026 pukul 00.30 WIB = 10 November 17.30 UTC
        _baris(4, timestamp="2026-11-10T17:30:00+00:00", entity_type="g7l6_jenis"), _baris(5, scope_entity_id=KANDA),
    ])


async def _ambil(klien, h, **p):
    r = await klien.get("/api/audit-logs", headers=h, params={"page": 1, "page_size": 50, **p})
    assert r.status_code == 200, r.text
    return {x["id"].rsplit("_", 1)[1] for x in r.json()["items"] if x["id"].startswith("aud_g7l6_")}, r.json()


async def test_saringan_catatan_audit(klien, sesi, catatan):
    h = await sesi("admin@kainnusantara.id", entitas=KSC)
    assert (await _ambil(klien, h, actor="Sari Uji"))[0] == {"1", "2", "4"}
    assert (await _ambil(klien, h, actor="Sari Uji", action="g7l6_dibuat,g7l6_lain"))[0] == {"2"}
    assert (await _ambil(klien, h, module="g7l6_jenis"))[0] == {"4"}
    assert (await _ambil(klien, h, q="Toko 3"))[0] == {"3"}
    # Tanggal memakai hari WIB; "sampai" ikut hari itu.
    assert (await _ambil(klien, h, date_from="2026-11-10", date_to="2026-11-10"))[0] == {"1", "2", "3"}
    assert (await _ambil(klien, h, date_from="2026-11-11", date_to="2026-11-11"))[0] == {"4"}
    r = await klien.get("/api/audit-logs", headers=h, params={"page": 1, "date_from": "kemarin"})
    assert r.status_code == 400


async def test_pilihan_saringan_dari_catatan_pt_ini(klien, sesi, catatan):
    h = await sesi("admin@kainnusantara.id", entitas=KANDA)
    _, isi = await _ambil(klien, h, pilihan=1)
    assert "Sari Uji" in isi["pilihan"]["actor"] and "Tono Uji" not in isi["pilihan"]["actor"]
    assert "g7l6_diubah" in isi["pilihan"]["action"] and "g7l6_jenis" not in isi["pilihan"]["entity_type"]
    _, isi = await _ambil(klien, h)
    assert "pilihan" not in isi


async def test_tanpa_halaman_ikut_saringan(klien, sesi, catatan):
    """Pemanggil lama (tanpa `page`) tetap menerima daftar telanjang, sekarang menurut saringan yang dikirimnya."""
    h = await sesi("admin@kainnusantara.id", entitas=KSC)
    r = await klien.get("/api/audit-logs", headers=h, params={"actor": "tono"})
    assert r.status_code == 200 and isinstance(r.json(), list) and {x["actor"] for x in r.json()} == {"Tono Uji"}
