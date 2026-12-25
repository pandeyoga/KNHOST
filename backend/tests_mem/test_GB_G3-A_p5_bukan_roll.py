"""G3-A putaran 5 — kode opname yang ditutup sebagai "bukan roll" tidak pernah hilang diam-diam: jumlah, kode, penutup, alasan, dan
panjang yang sempat diukur terbaca di sesi, rekap, jawaban persetujuan, dan kertasnya. Persetujuannya tidak ditahan."""
from __future__ import annotations

from importlib import import_module

import pytest

p4 = import_module("test_GB_G3-A_p4_opname")
op, barang, _ok, _u = p4.op, p4.barang, p4._ok, p4._u
_sesi, _asing, _isi, _putus, _cetak = p4._sesi, p4._asing, p4._isi, p4._putus, p4._cetak
KSC, PTS = p4.KSC, p4.PTS
pytestmark = pytest.mark.anyio
ALASAN = "Label kardus pemasok yang ikut terpindai"


async def _lanjut(klien, h, sid: str) -> dict:
    """`tindak_lanjut` sesi; rekapnya (rekonsiliasi) harus sama."""
    a = (await _ok(await klien.get(_u(sid), headers=h)))["tindak_lanjut"]
    assert a == (await _ok(await klien.get(_u(sid, "roll-reconcile"), headers=h)))["tindak_lanjut"]
    return a


async def test_semua_cocok_tetapi_ada_kode_ditutup(klien, op, barang):
    h = op["petugas"]
    sid = await _sesi(klien, op, barang, {e: 50 for e in PTS})
    ukur, kosong = await _asing(klien, h, sid, "LBL-UKUR", 47.5), await _asing(klien, h, sid, "8991234567890")
    await _ok(await _isi(klien, h, sid, kosong, bukan_roll=True, alasan="Kode kardus"))
    rec = await _ok(await _isi(klien, h, sid, ukur, bukan_roll=True, alasan=ALASAN))
    oleh = next(x for x in rec["lines"] if x["id"] == ukur)["temuan"]["by"]
    harus = [("LBL-UKUR", 47.5, ALASAN, oleh), ("8991234567890", None, "Kode kardus", oleh)]   # yang sempat diukur didahulukan
    ambil = lambda t: [(x["kode"], x["diukur"], x["alasan"], x["oleh"]) for x in t["ditutup"]]  # noqa: E731
    t = await _lanjut(klien, h, sid)
    assert oleh and t["bukan_roll"] == 2 and ambil(t) == harus, t
    j = await _putus(klien, op, sid)
    assert j["status"] == "approved" and not j.get("followup_session"), "tidak menahan persetujuan"
    for x in (j["tindak_lanjut"], await _lanjut(klien, op["kepala"], sid)):
        assert ambil(x) == harus and "2 kode ditutup sebagai bukan roll" in x["kalimat"] and "1 di antaranya sempat diukur" in x["kalimat"], x
    assert "ditutup sebagai bukan roll" in j["message"], "pesan sesudah disetujui menyebutnya"
    html = await _cetak(klien, h, sid)
    tabel = html.split("Ditutup sebagai bukan roll", 1)[1]
    for kata in ("LBL-UKUR", "47,5", ALASAN, "8991234567890", "Kode kardus", oleh):
        assert kata in tabel, kata


async def test_yang_sempat_diukur_minta_alasan_satu_kalimat(klien, op, barang):
    h = op["petugas"]
    sid = await _sesi(klien, op, barang, {e: 50 for e in PTS})
    scan = await _asing(klien, h, sid, "LBL-UKUR", 47.5)
    for alasan in ("biar cepat", "sudahdicekdigudangtadi"):
        r = await _isi(klien, h, sid, scan, bukan_roll=True, alasan=alasan)
        assert r.status_code == 400 and "satu kalimat" in r.text and "47,5" in r.text, r.text[:300]
    assert (await _lanjut(klien, h, sid))["kode"] == 1, "tetap menjadi kode yang belum diisi"
    await _ok(await _isi(klien, h, sid, scan, bukan_roll=True, alasan=ALASAN))


@pytest.mark.parametrize("cara", ["diisi_dulu", "diketik_saat_menutup"])
async def test_panjang_dari_isian_ikut_tercatat(klien, op, barang, cara):
    """Panjang yang tidak lewat pindaian (diisi di formulirnya) juga berarti ada barang yang diukur."""
    h = op["petugas"]
    sid = await _sesi(klien, op, barang, {e: 50 for e in PTS})
    scan = await _asing(klien, h, sid, "LBL-ISI")
    ketik = {}
    if cara == "diisi_dulu":
        await _ok(await _isi(klien, h, sid, scan, product_id=barang["prod"], owner_entity_id=KSC, qty=12))
    else:
        ketik = {"qty": 12}
    assert (await _isi(klien, h, sid, scan, bukan_roll=True, alasan="biar cepat", **ketik)).status_code == 400
    await _ok(await _isi(klien, h, sid, scan, bukan_roll=True, alasan=ALASAN, **ketik))
    assert [x["diukur"] for x in (await _lanjut(klien, h, sid))["ditutup"]] == [12]


async def test_ditutup_lalu_ternyata_roll(klien, op, barang):
    """Penyetuju masih bisa menjadikannya roll; sesudah itu tidak tercatat sebagai kode yang ditutup."""
    sid = await _sesi(klien, op, barang, {e: 50 for e in PTS})
    scan = await _asing(klien, op["petugas"], sid, "LBL-BALIK", 47.5)
    await _ok(await _isi(klien, op["petugas"], sid, scan, bukan_roll=True, alasan=ALASAN))
    await _ok(await klien.post(_u(sid, "submit"), headers=op["petugas"], json={}))
    await _ok(await _isi(klien, op["kepala"], sid, scan, product_id=barang["prod"], owner_entity_id=KSC))
    j = await _ok(await klien.post(_u(sid, "approve"), headers=op["kepala"], json=p4.SETUJU))
    assert (j["tindak_lanjut"]["bukan_roll"], j["tindak_lanjut"]["ditutup"]) == (0, [])
    assert {x["entity_id"]: x["temuan"] for x in j["per_pt"]}[KSC] == 1
