"""P1-A (C1, C2) — tutup buku berurutan, penutupan sesudahnya ikut ditandai, dan kalimat periode tertutup jujur.

Temuan X2B C1: November boleh ditutup selagi Oktober masih terbuka dan berjurnal; Neraca 30 November kemudian berubah karena
jurnal bertanggal Oktober, tanpa tanda apa pun di penutupan November.
"""
import asyncio

import pytest
from pembantu import AKTOR_UJI, jurnal, pt_uji

from schemas_finance import JournalEntryCreate
from services import closing_service as cs
from services import config_resolver as resolver
from services import gl_service as gl

pytestmark = pytest.mark.anyio
KUNCI = "periode.tutup_berurutan"


@pytest.fixture(autouse=True)
def hari_ini(aplikasi, monkeypatch):
    monkeypatch.setattr(cs, "_today_wib", lambda: "2027-02-10")


async def _pt(kode, *tanggal):
    eid = await pt_uji(kode)
    for i, t in enumerate(tanggal):
        await jurnal(eid, t, [("1-1100", 100, 0), ("4-1000", 0, 100)], "uji", f"{kode}-{i}")
    return eid


async def _tutup(eid, kunci, jenis="month"):
    return await cs.close_period(jenis, kunci, AKTOR_UJI, eid)


async def test_bulan_sebelumnya_masih_terbuka_ditolak(db):
    eid = await _pt("C1A", "2026-09-05", "2026-10-05", "2026-11-05")
    with pytest.raises(ValueError) as e:
        await _tutup(eid, "2026-11")
    assert str(e.value).startswith("September 2026 belum ditutup") and "November 2026" in str(e.value)
    assert not await db.period_closings.count_documents({"entity_id": eid})
    pv = await cs.preview("month", "2026-11", eid)
    assert pv["can_close"] is False and pv["earlier_open"]["period_label"] == "September 2026"
    for b in ("2026-09", "2026-10", "2026-11"):
        assert (await _tutup(eid, b))["status"] == "closed"


async def test_bulan_tanpa_jurnal_dilewati(db):
    eid = await _pt("C1B", "2026-08-05", "2026-11-05")
    await _tutup(eid, "2026-08")
    assert (await cs.preview("month", "2026-11", eid))["can_close"] is True
    assert (await _tutup(eid, "2026-11"))["status"] == "closed"


async def test_pt_baru_bulan_pertama_langsung_bisa_ditutup():
    eid = await _pt("C1C", "2026-11-01")
    assert (await _tutup(eid, "2026-11"))["status"] == "closed"


async def test_tahun_yang_sudah_ditutup_ikut_dihitung():
    eid = await _pt("C1D", "2025-03-05", "2025-12-31", "2026-01-05")
    with pytest.raises(ValueError) as e:
        await _tutup(eid, "2026-01")
    assert "Maret 2025" in str(e.value) and "Tahun 2025" in str(e.value)   # jalan pintas: tutup setahun sekaligus
    await _tutup(eid, "2025", "year")
    assert (await _tutup(eid, "2026-01"))["status"] == "closed"


async def test_tutup_tahun_juga_berurutan():
    eid = await _pt("C1E", "2025-12-31", "2026-06-05")
    with pytest.raises(ValueError, match="Desember 2025 belum ditutup"):
        await _tutup(eid, "2026", "year")


async def test_yang_dibuka_kembali_dihitung_terbuka(db):
    eid = await _pt("C1F", "2026-10-05", "2026-11-05")
    okt = await _tutup(eid, "2026-10")
    await cs.reopen_period(okt["id"], AKTOR_UJI)
    with pytest.raises(ValueError, match="Oktober 2026 belum ditutup"):
        await _tutup(eid, "2026-11")


async def test_jurnal_batal_tidak_menahan(db):
    eid = await _pt("C1G", "2026-10-05", "2026-11-05")
    await db.journal_entries.update_one({"entity_id": eid, "source_id": "C1G-0"}, {"$set": {"status": "void"}})
    assert (await _tutup(eid, "2026-11"))["status"] == "closed"


async def test_pengaturan_mati_boleh_melompat_tetapi_ditandai(db):
    eid = await _pt("C1H", "2026-10-05", "2026-11-05", "2026-12-05")
    await resolver.set_value(KUNCI, False, scope_type="entity", scope_id=eid, actor="uji", reason="uji")
    assert (await cs.preview("month", "2026-11", eid))["can_close"] is True
    nov = await _tutup(eid, "2026-11")
    des = await _tutup(eid, "2026-12")
    await jurnal(eid, "2026-10-20", [("6-2000", 7, 0), ("1-1100", 0, 7)], "uji", "C1H-telat")
    for c in (nov, des):
        kini = await db.period_closings.find_one({"id": c["id"]})
        assert kini["stale"] is True and "2026-10-20" in kini["stale_reason"] and "sebelum" in kini["stale_reason"]


async def test_jurnal_sebelum_periode_tertutup_menandai_semua_sesudahnya(db):
    """Oktober tanpa jurnal dilewati saat November & Desember ditutup; jurnal susulan Oktober menandai keduanya, bukan Agustus."""
    eid = await _pt("C1I", "2026-08-05", "2026-11-05", "2026-12-05")
    tutup = {b: await _tutup(eid, b) for b in ("2026-08", "2026-11", "2026-12")}
    je = await gl.create_manual_entry(JournalEntryCreate(date="2026-10-20", description="uji", lines=[
        {"account_code": "6-2000", "debit": 7, "credit": 0}, {"account_code": "1-1100", "debit": 0, "credit": 7}]), AKTOR_UJI, eid)

    async def basi():
        return {b: (await db.period_closings.find_one({"id": c["id"]}))["stale"] for b, c in tutup.items()}
    assert await basi() == {"2026-08": False, "2026-11": True, "2026-12": True}
    for b in ("2026-11", "2026-12"):
        await cs.reclose_period(tutup[b]["id"], AKTOR_UJI)
    assert not any((await basi()).values())
    await gl.void_entry(je["id"], AKTOR_UJI, reason="uji")   # jurnal yang dibatalkan juga mengubah neraca sesudahnya
    assert await basi() == {"2026-08": False, "2026-11": True, "2026-12": True}


async def test_jurnal_sesudah_periode_tertutup_tidak_menandai(db):
    eid = await _pt("C1J", "2026-10-05")
    c = await _tutup(eid, "2026-10")
    await jurnal(eid, "2026-11-20", [("6-2000", 7, 0), ("1-1100", 0, 7)], "uji", "C1J-nov")
    assert (await db.period_closings.find_one({"id": c["id"]}))["stale"] is False


async def test_jurnal_menyusup_ke_bulan_lalu_saat_menutup(db, monkeypatch):
    """Orang kedua mencatat jurnal Oktober (tadinya kosong) persis saat November sedang ditutup: ditolak atau ditandai,
    tidak pernah diam."""
    eid = await _pt("C1K", "2026-11-05")
    asli = cs.check_suspense_gate

    async def sisip(*a, **k):
        await jurnal(eid, "2026-10-20", [("6-2000", 7, 0), ("1-1100", 0, 7)], "uji", "C1K-susup")
        return await asli(*a, **k)
    monkeypatch.setattr(cs, "check_suspense_gate", sisip)
    try:
        rec = await _tutup(eid, "2026-11")
    except ValueError as e:
        assert "Oktober 2026 belum ditutup" in str(e)
        assert not await db.period_closings.count_documents({"entity_id": eid})
    else:
        assert rec["stale"] is True


async def test_dua_orang_menutup_dan_mencatat_bersamaan(db):
    for i in range(4):
        eid = await _pt(f"C1L{i}", "2026-11-05")
        hasil = await asyncio.gather(
            _tutup(eid, "2026-11"),
            jurnal(eid, "2026-10-20", [("6-2000", 7, 0), ("1-1100", 0, 7)], "uji", f"C1L{i}-susup"), return_exceptions=True)
        assert not isinstance(hasil[1], Exception), hasil
        rec = await db.period_closings.find_one({"entity_id": eid})
        assert (rec is None and isinstance(hasil[0], ValueError)) or rec["stale"] is True, (hasil, rec)


async def test_daftar_periksa_menyebut_bulannya(klien, kepala_admin):
    eid = await _pt("C1M", "2026-10-05", "2026-11-05")

    async def butir():
        r = await klien.get("/api/finance/closing/checklist", headers=kepala_admin,
                            params={"period_type": "month", "period_key": "2026-11", "entity_id": eid})
        assert r.status_code == 200, r.text
        return next(it for it in r.json()["items"] if it["key"] == "bulan_sebelumnya")
    it = await butir()
    assert it["status"] == "blocking" and "Oktober 2026" in it["detail"]
    await resolver.set_value(KUNCI, False, scope_type="entity", scope_id=eid, actor="uji", reason="uji")
    assert (await butir())["status"] == "warning"


# ── C2 — kalimat periode tertutup mengikuti jumlah penyetuju ────────────────────────────────────────────────────────
async def test_pesan_periode_tertutup_mengikuti_jumlah_penyetuju():
    eid = await _pt("C2A", "2026-10-05")
    await _tutup(eid, "2026-10")
    for orang, kata in ((None, "disetujui yang berwenang"), ("2", "disetujui orang lain")):
        if orang:
            await resolver.set_value("kontrol.buka_periode.min_orang", orang, scope_type="entity", scope_id=eid,
                                     actor="uji", reason="uji")
        with pytest.raises(gl.ClosedPeriodError) as e:
            await jurnal(eid, "2026-10-20", [("6-2000", 7, 0), ("1-1100", 0, 7)], "uji", "C2A-x")
        assert kata in str(e.value) and "Oktober 2026" in str(e.value) and "dua orang" not in str(e.value)
