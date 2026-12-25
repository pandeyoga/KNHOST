"""G7-T — pegangan kunci: proses yang hidup tidak pernah diambil alih, dan proses yang kehilangan kuncinya berhenti menulis
(`services/pegangan`). Alur nyatanya: `test_GB_G7T_titik_mati.py` cara `beku`."""
from __future__ import annotations

import asyncio
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from fastapi import HTTPException

from core_utils import now_iso
from services import atomic_claim as ac
from services import niat, pegangan

pytestmark = pytest.mark.anyio


def _lalu(menit):
    return (datetime.now(timezone.utc) - timedelta(minutes=menit)).isoformat()


async def _tugas(db, **k):
    i = f"wms_{uuid.uuid4().hex[:8]}"
    await db.wms_tasks.insert_one({"id": i, "entity_id": "ent_ksc", "status": "ready", "created_at": now_iso(), **k})
    return i


def _bekukan(lk, menit=11):
    for p in lk.isi:
        p.mono, p.jam, p.lahir = p.mono - menit * 60, p.jam - menit * 60, p.lahir - pegangan.DETAK_PALING_LAMA


async def _kunci(db, i):
    return ((await db.wms_tasks.find_one({"id": i})) or {}).get("saga_lock")


async def _diambil_alih(db, i):
    """Pelanjut di proses lain: kunci dituakan, lalu diambil alih."""
    with pegangan.lingkup():
        await db.wms_tasks.update_one({"id": i}, {"$set": {"saga_lock.started_at": _lalu(11)}})
        return await ac.ambil_alih("wms_tasks", i, "uji")


async def test_detak_menahan_kunci_proses_yang_masih_hidup(db, monkeypatch):
    monkeypatch.setattr(pegangan, "DETAK", 0.02)
    i = await _tugas(db)
    with pegangan.lingkup():
        lk = await ac.claim("wms_tasks", i, "uji", niat={})
        await db.wms_tasks.update_one({"id": i}, {"$set": {"saga_lock.started_at": _lalu(11)}})
        await asyncio.sleep(0.15)
        k = await _kunci(db, i)
        assert not ac.terhenti(k) and k["sejak"] == lk["saga_lock"]["started_at"]
        assert await ac.ambil_alih("wms_tasks", i, "uji") is None
    await db.wms_tasks.update_one({"id": i}, {"$set": {"saga_lock.started_at": _lalu(11)}})   # permintaannya selesai/mati
    await asyncio.sleep(0.1)
    assert ac.terhenti(await _kunci(db, i))


async def test_detak_niat(db, monkeypatch):
    monkeypatch.setattr(pegangan, "DETAK", 0.02)
    with pegangan.lingkup():
        n = await niat.mulai("ar_receipt", "arc_uji", entity_id="ent_ksc", isi={}, actor={"id": "u"})
        await db.niat_transaksi.update_one({"id": n["id"]}, {"$set": {"updated_at": _lalu(11)}})
        await asyncio.sleep(0.15)
        assert (await db.niat_transaksi.find_one({"id": n["id"]}))["updated_at"] > _lalu(1)
        await niat.tutup(n)
    await db.niat_transaksi.delete_one({"id": n["id"]})


async def test_biasa_tanpa_kueri_tambahan(db, monkeypatch):
    hitung = []
    for nama in ("update_one", "insert_one"):
        asli = pegangan._tanpa_pagar[nama]
        monkeypatch.setitem(pegangan._tanpa_pagar, nama, lambda *a, _a=asli, **k: hitung.append(1) or _a(*a, **k))
    i = await _tugas(db)
    with pegangan.lingkup() as lk:
        d = await ac.claim("wms_tasks", i, "uji", niat={})
        await db.wms_tasks.update_one({"id": i}, {"$set": {"x": 1}})
        await ac.catat("wms_tasks", d, langkah=1)
        assert hitung == []
        _bekukan(lk, 2)   # lewat `BATAS` tetapi belum diambil siapa pun: sekali bertanya, lalu jalan terus
        await db.wms_tasks.update_one({"id": i}, {"$set": {"x": 2}})
        await db.wms_tasks.update_one({"id": i}, {"$set": {"x": 3}})
        assert len(hitung) == 1
        await ac.release("wms_tasks", i)
    assert await _kunci(db, i) is None


async def test_bangun_sesudah_diteruskan_semua_tulisan_dan_kompensasi_ditolak(db):
    i = await _tugas(db, x=0)
    with pegangan.lingkup() as lk:
        d = await ac.claim("wms_tasks", i, "uji", niat={})
        _bekukan(lk)
        baru = await _diambil_alih(db, i)
        assert baru
        for tulis in (lambda: db.wms_tasks.update_one({"id": i}, {"$set": {"x": 9}}), lambda: db.inventory_rolls.insert_one({"id": "r_hantu"}),
                      lambda: ac.catat("wms_tasks", d, langkah=9), lambda: ac.catat_operasi("wms_tasks", d, {"sj": 1}),
                      lambda: db.wms_tasks.update_one({"id": i}, ac.finish_set({"x": 9})),
                      lambda: db.wms_tasks.delete_one({"id": i})):
            with pytest.raises(HTTPException) as g:
                await tulis()
            assert g.value.status_code == 409 and g.value.detail["code"] == pegangan.KODE
        await ac.mark_failed("wms_tasks", i, "x")   # keduanya diam: galat aslinya yang sampai ke pengguna
        await ac.release("wms_tasks", i)
        with pytest.raises(HTTPException):   # dan tetap tidak boleh menulis apa pun sesudahnya
            await db.wms_tasks.update_one({"id": i}, {"$set": {"x": 9}})
    t = await db.wms_tasks.find_one({"id": i})
    assert t["x"] == 0 and t["saga_lock"]["token"] == baru["saga_lock"]["token"] and "failed_at" not in t["saga_lock"]
    assert not await db.inventory_rolls.find_one({"id": "r_hantu"})


async def test_kunci_yang_sudah_dilepas_pelanjut_tidak_dilahirkan_lagi(db):
    """Kunci hantu: `$set saga_lock.operation` pada dokumen yang kuncinya sudah dilepas dulu melahirkan kunci tanpa pemilik."""
    i = await _tugas(db)
    with pegangan.lingkup():
        d = await ac.claim("wms_tasks", i, "uji", niat={})
        await pegangan._tanpa_pagar["update_one"](db.wms_tasks, {"id": i}, {"$unset": {"saga_lock": ""}})
        for tulis in (lambda: ac.catat_operasi("wms_tasks", d, {"sj": 1}), lambda: ac.catat("wms_tasks", d, langkah=1)):
            with pytest.raises(HTTPException):
                await tulis()
        await ac.mark_failed("wms_tasks", i, "x")
        await ac.release("wms_tasks", i)
    assert await _kunci(db, i) is None


def test_batas_pagar_mendahului_setiap_pengambilalihan():
    """Klaim uang retur boleh diteruskan begitu kunci pesanannya berpindah, jauh sebelum `BASI_MENIT`. Pagar harus sudah
    bertanya pada saat itu, dan detak yang normal tidak boleh membuatnya bertanya."""
    from services import kunci_pesanan as kp
    from services.niat import PAKSA_MENIT
    assert pegangan.DETAK < pegangan.BATAS < min(kp.UMUR - kp.PERPANJANG, PAKSA_MENIT * 60)


@pytest.mark.parametrize("cara", ["lepas", "tulisan akhir", "gagal"])
async def test_lepas_dan_gagal_hanya_kunci_sendiri(db, cara):
    """Tulisan proses lama tepat di bawah `BATAS`: tetap tidak menyentuh kunci pemilik baru."""
    i = await _tugas(db)
    with pegangan.lingkup():
        await ac.claim("wms_tasks", i, "uji", niat={})
        baru = await _diambil_alih(db, i)
        if cara == "gagal":
            await ac.mark_failed("wms_tasks", i, "x")
        elif cara == "lepas":
            await ac.release("wms_tasks", i)
        else:
            with pytest.raises(HTTPException):
                await db.wms_tasks.update_one({"id": i}, ac.finish_set({"status": "selesai"}))
    t = await db.wms_tasks.find_one({"id": i})
    assert t["status"] == "ready" and t["saga_lock"]["token"] == baru["saga_lock"]["token"] and "failed_at" not in t["saga_lock"]


async def test_bangun_sesudah_dinyatakan_gagal_ikut_berhenti(db):
    """Penyapu menemukan uangnya sudah dicatat lagi: kuncinya ditandai gagal tanpa berpindah tangan."""
    i = await _tugas(db)
    with pegangan.lingkup() as lk:
        await ac.claim("wms_tasks", i, "uji", niat={})
        await pegangan._tanpa_pagar["update_one"](db.wms_tasks, {"id": i}, {"$set": {"saga_lock.failed_at": now_iso()}})
        _bekukan(lk)
        with pytest.raises(HTTPException):
            await db.wms_tasks.update_one({"id": i}, {"$set": {"x": 9}})
    assert "x" not in await db.wms_tasks.find_one({"id": i})


async def test_beku_tepat_sebelum_melepas_kunci(db):
    """Bangun di pelepasan kuncinya sendiri: tidak melempar, tetapi pekerjaan sesudahnya sudah milik pelanjut."""
    i = await _tugas(db)
    with pegangan.lingkup() as lk:
        await ac.claim("wms_tasks", i, "uji", niat={})
        _bekukan(lk)
        baru = await _diambil_alih(db, i)
        await ac.release("wms_tasks", i)
        with pytest.raises(HTTPException):
            await db.shipments.insert_one({"id": "sj_hantu"})
    assert (await _kunci(db, i))["token"] == baru["saga_lock"]["token"]


async def test_kunci_yang_dilepas_admin_di_tengah_tidak_menutupi_galat_aslinya(db):
    i = await _tugas(db)
    with pegangan.lingkup():
        await ac.claim("wms_tasks", i, "uji", niat={})
        with pytest.raises(ValueError):
            try:
                await pegangan._tanpa_pagar["update_one"](db.wms_tasks, {"id": i}, {"$unset": {"saga_lock": ""}})
                raise ValueError("aslinya")
            finally:
                await ac.release("wms_tasks", i)


async def test_permintaan_yang_ditolak_tidak_melepas_kunci_permintaan_lain(db):
    """Dua permintaan di proses yang sama: yang kedua ditolak, lalu penanganan galatnya melepas atau menandai gagal."""
    i = await _tugas(db)
    with pegangan.lingkup():
        punya = await ac.claim("wms_tasks", i, "uji", niat={})
        with pegangan.lingkup():
            with pytest.raises(HTTPException):
                await ac.claim("wms_tasks", i, "uji", niat={})
            await ac.release("wms_tasks", i)
            await ac.mark_failed("wms_tasks", i, "x")
        k = await _kunci(db, i)
        assert k["token"] == punya["saga_lock"]["token"] and "failed_at" not in k


async def test_kirim_ulang_tidak_mengambil_proses_yang_masih_berdetak(db):
    n = await niat.mulai("ar_receipt", "arc_uji2", entity_id="ent_ksc", isi={}, actor={"id": "u"})
    try:
        await db.niat_transaksi.update_one({"id": n["id"]}, {"$set": {"updated_at": _lalu(1)}})
        with pytest.raises(HTTPException) as g:
            await niat.lanjutkan(n["id"], paksa=True)
        assert g.value.status_code == 409 and "masih berjalan" in g.value.detail
    finally:
        await db.niat_transaksi.delete_one({"id": n["id"]})
