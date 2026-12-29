"""PP-03 — sebelum truknya dimuat: pindaian yang salah bisa dibatalkan, roll rusak digantikan, dan kiriman tanpa isi ditolak."""
from __future__ import annotations

import pytest

from tests_mem import pembantu_kirim as pk
from tests_mem.pembantu_kirim import ambil_semua, barang, hari, pesan, sj, so_kini, tugas

pytestmark = pytest.mark.anyio


@pytest.fixture(scope="module")
async def d(db, akun, sesi, kepala_admin):
    return await pk.buat_dunia(db, akun, sesi, kepala_admin)


async def _pindai(klien, d, t, rid):
    return await klien.post(f"/api/outbound/tasks/{t['id']}/scan-pick", headers=d["h_gdg"], params={"roll_id": rid})


async def _batal(klien, d, t, rid, alasan="Salah ambil dari rak"):
    return await klien.post(f"/api/outbound/tasks/{t['id']}/scan-pick/batal", headers=d["h_gdg"], json={"roll_id": rid, "alasan": alasan})


async def test_satu_roll_tidak_dihitung_diambil_di_dua_tugas(klien, db, d):
    """PG-373 — pesanan dua kiriman barang yang sama: roll yang sudah diambil untuk kiriman 1 dipindai lagi di tugas kiriman 2."""
    a = await barang(db, d, "Ambil Ganda", rol=(50, 50))
    t = d["toko"][pk.KSC]
    so = await pesan(klien, db, d, [(a, 100)], rencana=[
        {"baris": [{"line_id": a, "qty": 50}], "cara": "kirim", "address_id": t["a"], "tanggal": hari(1)},
        {"baris": [{"line_id": a, "qty": 50}], "cara": "kirim", "address_id": t["b"], "tanggal": hari(2)}])
    t1, t2 = await tugas(db, so["id"])
    r1 = next(x for x in so["allocations"] if x["id"] == t1["allocation_id"])["rolls"][0]["roll_id"]
    assert (await _pindai(klien, d, t1, r1)).status_code == 200
    r = await _pindai(klien, d, t2, r1)
    assert r.status_code in (400, 409), r.text
    kini = {x["id"]: x["picked_qty"] for x in await tugas(db, so["id"])}
    assert (kini[t1["id"]], kini[t2["id"]]) == (50, 0)


async def test_batalkan_pindaian_mengembalikan_jumlah_dan_mengeluarkannya_dari_truk(klien, db, d):
    a = await barang(db, d, "Batal Pindai", rol=(50, 50))
    so = await pesan(klien, db, d, [(a, 100)])
    t, = await tugas(db, so["id"])
    r1, r2 = [e["roll_id"] for e in so["allocations"][0]["rolls"]]
    for r in (r1, r2):
        assert (await _pindai(klien, d, t, r)).status_code == 200
    r, = await pk.kiriman(klien, d, so["id"])
    p = await pk.susun_truk(klien, d, so["id"], r)
    await pk.pilih_roll(klien, d, so["id"], p["id"], tambah=[r1, r2])
    assert (await _batal(klien, d, t, r1, alasan="")).status_code == 400, "alasannya wajib"
    r = await _batal(klien, d, t, r1)
    assert r.status_code == 200 and r.json()["task"]["picked_qty"] == 50, r.text
    lihat = await pk.layar_muat(klien, d, so["id"], pj=p["id"])
    assert [x["id"] for x in lihat["rolls"]] == [r2], "roll yang batal diambil tidak tertinggal di daftar truk"
    roll = await db.inventory_rolls.find_one({"id": r1})
    assert roll["reserved_ref"]["id"] == so["id"], "rollnya tetap milik pesanan ini"
    assert (await _batal(klien, d, t, r1)).status_code == 409, "klik kedua"
    assert (await _pindai(klien, d, t, r1)).status_code == 200, "bisa diambil lagi"
    await pk.pilih_roll(klien, d, so["id"], p["id"], tambah=[r1])
    x = await pk.kirim_muatan(klien, d, so["id"], pj=p["id"])
    assert x.status_code == 200, x.text
    r = await _batal(klien, d, t, r1)
    assert r.status_code == 409, "sudah masuk surat jalan"


async def test_roll_rusak_saat_disiapkan_ditahan_dan_diganti(klien, db, d):
    """PG-983 — dulu roll rusak yang belum ditahan mutu tidak bisa diganti dari gudang."""
    a = await barang(db, d, "Rusak Gudang", rol=(50, 50, 50))
    so = await pesan(klien, db, d, [(a, 100)])
    await ambil_semua(klien, db, d, so["id"])
    r1 = so["allocations"][0]["rolls"][0]["roll_id"]
    url = f"/api/outbound/so/{so['id']}/roll/{r1}/ganti"
    assert (await klien.post(url, headers=d["h_gdg"], json={"rusak": "x"})).status_code == 400
    r = await klien.post(url, headers=d["h_gdg"], json={"rusak": "Sobek di tengah gulungan"})
    assert r.status_code == 200, r.text
    kini, roll = await so_kini(db, so["id"]), await db.inventory_rolls.find_one({"id": r1})
    ids = {e["roll_id"] for al in kini["allocations"] for e in al["rolls"]}
    assert r1 not in ids and len(ids) == 2, "gantinya roll ketiga"
    assert (roll.get("reserved_ref") or {}).get("id") != so["id"] and roll["status"] != "available", roll["status"]


async def test_surat_jalan_tanpa_jumlah_ditolak(klien, db, d):
    """PG-1018 — dulu jumlah 0 berarti "semua yang sudah diambil"."""
    from fastapi import HTTPException

    from services.shipment_service import dispatch_task
    a = await barang(db, d, "Jumlah Nol", rol=(50,))
    so = await pesan(klien, db, d, [(a, 50)])
    await ambil_semua(klien, db, d, so["id"])
    t, = await tugas(db, so["id"])
    for q in (0, -5):
        with pytest.raises(HTTPException) as e:
            await dispatch_task(t, q, "uji")
        assert e.value.status_code == 400
    assert not await sj(db, so["id"])


async def test_titik_jemput_yang_sudah_ada_tidak_menahan_perubahan_perjalanan(db):
    """PG-396 — sebagian barang retur sudah tiba lewat jalan lain; mengganti sopir atau tanggal truknya tetap bisa."""
    from services import jemput_retur as jr
    for i, isi in enumerate(({"status": "approved", "goods_counts": {"at_customer": 1}}, {"status": "approved", "goods_counts": {"at_customer": 0}}, {"status": "cancelled"})):
        await db.sales_returns.insert_one({"id": f"ret_pp03_{i}", "number": f"RET-{i}", **isi})
    semula = [{"return_id": f"ret_pp03_{i}", "status": "rencana"} for i in range(3)]
    out = await jr.susun([x["return_id"] for x in semula], "pjl_pp03", semula)
    assert [x["return_id"] for x in out] == ["ret_pp03_0"], "yang sudah tiba semua dan yang batal keluar sendiri"
    with pytest.raises(Exception) as e:
        await jr.susun(["ret_pp03_1"], "pjl_lain", [])
    assert e.value.detail["code"] == "JEMPUT_BERUBAH" and "RET-1" in e.value.detail["message"]
