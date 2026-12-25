"""G8-B — obrolan dokumen dibuka oleh yang boleh membuka dokumennya lewat pintunya sendiri; jenis tak tercatat tertutup."""
from __future__ import annotations

import pytest
from starlette.routing import Match

import doc_status_registry as kamus
from permissions_config import DEFAULT_PERMISSIONS
from services import dokumen_kerja as dk
from services.doc_refs_service import DOC_TYPES

pytestmark = pytest.mark.anyio
KSC = "ent_ksc"
SEMUA = sorted(set(kamus.JENIS) | set(DOC_TYPES))
#: Dokumen antar-PT selalu berdua: sisi yang dibuka dan pasangannya di PT lawan.
PASANGAN = {"interco_transaction": ("seller", "buyer"), "interco_return": ("returner", "receiver"), "interco_loan": ("lender", "borrower")}


@pytest.fixture(scope="module")
async def o(db, akun, sesi):
    """Satu dokumen tiap jenis, milik orang lain, dan satu akun tiap peran bawaan."""
    for j in SEMUA:
        isi = {"id": f"x_{j}", "number": f"NO-{j}", "entity_id": KSC, "created_by_id": "orang_lain", "requested_by_id": "orang_lain",
               "status": "draft", "lines": [], "items": [], "pair_id": f"p_{j}", "return_pair_id": f"p_{j}"}
        if j in PASANGAN:
            isi["role"] = PASANGAN[j][0]
            await db[dk.koleksi(j)].insert_one({**isi, "id": f"l_{j}", "number": f"L-{j}", "role": PASANGAN[j][1], "entity_id": "ent_lawan"})
        if j in kamus.JENIS:
            isi |= kamus.JENIS[j]["saring"]
        await db[dk.koleksi(j)].insert_one(isi)
    return {r: await sesi(await akun(r)) for r in DEFAULT_PERMISSIONS if r != "admin"}


async def test_semua_jenis_dokumen_tercatat_dan_pintunya_ada(aplikasi):
    assert set(SEMUA) - set(dk.PINTU) == set(), "jenis dokumen baru: catat izin dan pintunya di dokumen_kerja.PINTU"
    assert set(dk.PINTU) - set(SEMUA) == {dk.PELANGGAN}
    for j, (izin, alamat, *_) in dk.PINTU.items():
        for i in izin.split("|"):
            res, act = i.split(".")
            assert act in DEFAULT_PERMISSIONS["admin"].get(res, ()), f"{j}: izin {i} tidak ada"
        ruang = {"type": "http", "method": "GET", "path": alamat.replace("{id}", "x")}
        assert not alamat or any(r.matches(ruang)[0] == Match.FULL for r in aplikasi.routes), f"{j}: pintu {alamat} tidak ada"


async def _kode(klien, h, alamat) -> int:
    try:
        return (await klien.get(alamat, headers=h)).status_code
    except Exception:  # noqa: BLE001 — pintunya sudah lolos izin, isinya memang tidak lengkap untuk digambar
        return 200


async def test_obrolan_tidak_lebih_terbuka_dari_pintunya(klien, o):
    lebih, terbuka = [], {}
    for peran, h in o.items():
        for j in SEMUA:
            if await _kode(klien, h, f"/api/kerja/obrolan/{j}/x_{j}") != 200:
                continue
            terbuka.setdefault(j, set()).add(peran)
            alamat = dk.PINTU[j][1]
            if alamat and await _kode(klien, h, alamat.replace("{id}", f"x_{j}")) in (401, 403, 404):
                lebih.append(f"{peran}: {j}")
    assert lebih == [], "obrolannya terbuka padahal pintu dokumennya menolak"
    tertutup = [j for j in SEMUA if j not in terbuka]
    assert tertutup == [], "tidak satu peran pun bisa membuka obrolannya"
    assert "sales" not in terbuka["payroll_run"] | terbuka["journal_entry"] | terbuka["purchase_order"]


async def test_jenis_yang_tidak_tercatat_tertutup(klien, o, db, monkeypatch):
    monkeypatch.setitem(DOC_TYPES, "surat_baru", {"collection": "surat_baru", "label": "Surat baru"})
    await db.surat_baru.insert_one({"id": "x_surat_baru", "entity_id": KSC})
    assert await _kode(klien, o["manager"], "/api/kerja/obrolan/surat_baru/x_surat_baru") == 404
    orang = await db.users.find_one({"role": "manager"}, {"_id": 0})
    assert not await dk.boleh_lihat(orang, "surat_baru", {"id": "x", "entity_id": KSC})
