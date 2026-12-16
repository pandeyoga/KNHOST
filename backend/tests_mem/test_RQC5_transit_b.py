"""RQC-T5 (lanjutan `test_RQC5_transit.py`) — balapan nota kredit vs pindai terima, kontrak posting (`02_STANDAR` §1)
untuk pendaratan dan penghapusan nilai dalam perjalanan, pembalikan penyelesaian yang rollnya sudah ditandai hilang.

Spesifikasi `docs/superpowers/specs/2026-12-16-retur-qc-dua-tahap-design.md` §5.5(3), §5.5(5), §7, §13 (kontrak posting:
periode tertutup → tanpa tulisan; jurnal dipaksa gagal → `failed`; ulang → satu jurnal), keputusan pelaksanaan 4 (dicek dua
arah: sesudah baris transit disisip dan sesudah pindai terima). Tiap uji membangun dunia segar `pembantu_rqc.dunia_rqc`.

Hitung tangan (spec §7; harga neto 50.000/yd, PPN 11 %, potret HPP Surat Jalan 30.000/yd):
  U2  (a) R2 perkiraan 50 yd: 50 × 30.000 = 1.500.000 di 1-1320 lewat nota kredit, lalu mendarat (Cr 1-1320 1.500.000);
      (b) B1 10 yd: 300.000 sama. Σ 1-1320 PT = 0; satu roll bernilai per klaim.
  U10 R2 50 yd tiba saat periode tertutup: nilai tetap 0, transit 1.500.000 `open` + penanda gagal; periode dibuka → ulang
      → Dr 1-1300 1.500.000 / Cr 1-1320 1.500.000 sekali.
  U11 B1 10 yd hilang: Dr 5-9500 300.000 / Cr 1-1320 300.000 sekali (jurnal pertama dipaksa gagal, diulang dari panel).
  U12 pembalikan retur U11: nota kredit (Dr 1-1320 300.000) dan penghapusan (Cr 1-1320 300.000) sama-sama dibalik → Σ 0;
      Finance mengulang → transit baru 300.000 → ditandai hilang lagi → Dr 5-9500 300.000 / Cr 1-1320 300.000.
"""
import asyncio
from typing import Any, Dict

import pytest

from pembantu import buka_periode, jurnal_dari, saldo_akun, tutup_periode
from pembantu_rqc import (KSC, akun_jurnal, ambil, balik, buat_qc2, dunia_rqc, larik_bertapis, nyalakan_qc2,
                          proses_uang, setujui, tandai_hilang, transit_terbuka, vdi)

BAG: Dict[str, Any] = {}
TRANSIT = "1-1320"
JAM = "2026-12-17T03:00:00+00:00"   # waktu tersuntik (`sekarang=`)
PANEL = "/api/finance/posting-failures"


@pytest.fixture(scope="module", autouse=True)
def _larik():
    with larik_bertapis():   # tulisan akhir `_apply` memakai `array_filters` (tidak didukung mongomock)
        yield


@pytest.fixture(scope="module", autouse=True)
async def _qc2(aplikasi):
    await nyalakan_qc2(KSC)


async def retur(db, rid: str) -> Dict[str, Any]:
    return await db.sales_returns.find_one({"id": rid}, {"_id": 0})


async def disetujui(klien, sesi, kepala_admin, d, kode: str, **kw) -> str:
    """Retur qc2 satu roll, disetujui, rollnya dibawa ekspedisi (belum di gudang KN). → id retur."""
    h = await sesi(d["sales"])
    [ret] = await buat_qc2(klien, h, d, [{"kode": kode, **kw}])
    await setujui(klien, kepala_admin, ret["id"])
    await ambil(klien, h, ret["id"], d["rolls"][kode]["roll_no"], holder_type="ekspedisi", holder_name="JNE")
    return ret["id"]


async def roll_retur(db, rid: str):
    return await db.inventory_rolls.find({"return_intake.return_id": rid}, {"_id": 0}).to_list(10)


async def baris_panel(klien, h, kind: str, tid: str):
    items = (await klien.get(PANEL, headers=h, params={"kind": kind, "page_size": 200})).json()["items"]
    return next((x for x in items if x["id"] == tid), None)


# ═══ U2 — balapan nota kredit vs pindai terima: tepat satu penilaian, satu jurnal pendaratan ═════════════════════════
async def test_RQC5_U2_balapan_terima_sebelum_baris_transit(klien, sesi, kepala_admin, db, monkeypatch):
    from services import return_journey_service as journey
    from services import return_qc2_stock as rq2
    d = await dunia_rqc(db)
    r2, b1 = d["rolls"]["R2"], d["rolls"]["B1"]
    ret_a = await disetujui(klien, sesi, kepala_admin, d, "R2", cut=True, est=50)
    ret_b = await disetujui(klien, sesi, kepala_admin, d, "B1")
    asli = rq2._insert_transit

    async def balapan(rid: str, roll: Dict[str, Any], sela_sesudah_sisip: bool):
        """Langkah stok Finance (`value_at_credit`) dan pindai terima berjalan bersamaan (`asyncio.gather`); titik sela
        dipaksa: (a) pindai SESUDAH roll diputus "transit" tetapi SEBELUM barisnya tersisip; (b) pindai sesudah baris
        tersisip, SEBELUM langkah stok memeriksa ulang karantina."""
        sampai, dipindai = asyncio.Event(), asyncio.Event()

        async def sisip(*a, **kw):
            if sela_sesudah_sisip:
                hasil = await asli(*a, **kw)
                sampai.set()
                await dipindai.wait()
                return hasil
            sampai.set()
            await dipindai.wait()
            return await asli(*a, **kw)
        monkeypatch.setattr(rq2, "_insert_transit", sisip)

        async def terima():
            await asyncio.wait_for(sampai.wait(), 60)   # langkah stok gagal sebelum titik sela → uji gagal, tidak macet
            try:
                return await journey.scan(rid, "received", [roll["roll_no"]], d["rcm"], "uji", sekarang=JAM)
            finally:
                dipindai.set()
        try:
            return await asyncio.gather(proses_uang(klien, kepala_admin, rid, {roll["id"]: "store_credit"}), terima())
        finally:
            monkeypatch.setattr(rq2, "_insert_transit", asli)

    for rid, roll, sela, qty in ((ret_a, r2, False, 50), (ret_b, b1, True, 10)):
        r, out = await balapan(rid, roll, sela)
        assert r.status_code == 200, r.text
        [tv] = await db.return_transit_values.find({"return_id": rid}, {"_id": 0}).to_list(5)
        # (a) pindai tidak menemukan baris transit; langkah stok mendaratkannya. (b) kait pindai yang mendaratkan.
        assert [x["id"] for x in out["transit_landed"]] == ([tv["id"]] if sela else []), out
        [roll_kn] = await roll_retur(db, rid)
        assert (roll_kn["return_intake"]["state"], roll_kn["unit_cost"], roll_kn["length_remaining"]) == (
            "valued", 30_000, qty), roll_kn
        assert (tv["status"], tv["value_state"], tv["gl_status"], tv["landed_roll_id"]) == (
            "landed", "done", "posted", roll_kn["id"]), tv
        [je] = await jurnal_dari("return_transit_landing", tv["id"])
        assert akun_jurnal(je) == {"1-1300": (qty * 30_000, 0), TRANSIT: (0, qty * 30_000)}, je
        sid = (await retur(db, rid))["settlements"][0]["id"]
        [cn] = await jurnal_dari("sales_return", f"{rid}:{sid}")
        assert akun_jurnal(cn)[TRANSIT] == (qty * 30_000, 0) and "1-1300" not in akun_jurnal(cn), cn
    assert round(await saldo_akun(TRANSIT, KSC), 2) == 0 == await transit_terbuka()


# ═══ U10 — pendaratan saat periode tertutup: pindai tercatat, nilai & jurnal ditunda ke panel ══════════════════════
async def test_RQC5_U10_pendaratan_periode_tertutup(klien, sesi, kepala_admin, db):
    from services import return_journey_service as journey
    from services.book_date import tanggal_buku
    d = await dunia_rqc(db)
    r2 = d["rolls"]["R2"]
    rid = await disetujui(klien, sesi, kepala_admin, d, "R2", cut=True, est=50)
    r = await proses_uang(klien, kepala_admin, rid, {r2["id"]: "store_credit"})
    assert r.status_code == 200, r.text
    [tv] = await db.return_transit_values.find({"return_id": rid}, {"_id": 0}).to_list(5)
    tutup = await tutup_periode(KSC, tanggal_buku()[:7])
    try:
        out = await journey.scan(rid, "received", [r2["roll_no"]], d["rcm"], "uji", sekarang=JAM)
        assert out["transit_landed"] == [], out   # pindai fisik tetap tercatat
        [anak] = await roll_retur(db, rid)
        assert (anak["return_intake"]["state"], anak["unit_cost"]) == ("received", 0), anak   # PERIKSA dulu: tanpa nilai
        tv = await db.return_transit_values.find_one({"id": tv["id"]}, {"_id": 0})
        assert (tv["status"], tv["value_state"], tv["gl_status"]) == ("open", "pending", "failed"), tv
        assert "sudah ditutup" in tv["gl_error"], tv
        assert await jurnal_dari("return_transit_landing", tv["id"]) == []
        assert await baris_panel(klien, kepala_admin, "return_transit_value", tv["id"])
        r = await klien.post(f"{PANEL}/return_transit_value/{tv['id']}/retry", headers=kepala_admin)
        assert r.status_code == 409, r.text   # periode masih tertutup → ulang ditolak tanpa tulisan
        [anak] = await roll_retur(db, rid)
        assert (anak["return_intake"]["state"], anak["unit_cost"]) == ("received", 0), anak
        assert (await db.return_transit_values.find_one({"id": tv["id"]}, {"_id": 0}))["status"] == "open"
    finally:
        await buka_periode(tutup["id"])
    assert await vdi().inv_rqc_02(db) == []   # baris `open` berpenanda gagal tetap dihitung di akun transit
    r = await klien.post(f"{PANEL}/return_transit_value/{tv['id']}/retry", headers=kepala_admin)
    assert r.status_code == 200, r.text
    [anak] = await roll_retur(db, rid)
    assert (anak["return_intake"]["state"], anak["unit_cost"]) == ("valued", 30_000), anak
    tv = await db.return_transit_values.find_one({"id": tv["id"]}, {"_id": 0})
    assert (tv["status"], tv["value_state"], tv["gl_status"], tv["landed_roll_id"]) == (
        "landed", "done", "posted", anak["id"]), tv
    [je] = await jurnal_dari("return_transit_landing", tv["id"])
    assert akun_jurnal(je) == {"1-1300": (1_500_000, 0), TRANSIT: (0, 1_500_000)}, je
    assert await baris_panel(klien, kepala_admin, "return_transit_value", tv["id"]) is None
    assert round(await saldo_akun(TRANSIT, KSC), 2) == await transit_terbuka()


# ═══ U11 — tandai hilang: kontrak posting (periode tertutup, jurnal dipaksa gagal, ulang) ═══════════════════════════
async def test_RQC5_U11_tandai_hilang_kontrak_posting(klien, sesi, kepala_admin, db, paksa_jurnal_gagal):
    from services.book_date import tanggal_buku
    d = await dunia_rqc(db)
    b1 = d["rolls"]["B1"]
    rid = await disetujui(klien, sesi, kepala_admin, d, "B1")
    r = await proses_uang(klien, kepala_admin, rid, {b1["id"]: "store_credit"})
    assert r.status_code == 200, r.text
    [tv] = await db.return_transit_values.find({"return_id": rid}, {"_id": 0}).to_list(5)
    tutup = await tutup_periode(KSC, tanggal_buku()[:7])
    try:
        r = await tandai_hilang(klien, kepala_admin, rid, b1["id"])
        assert r.status_code == 409 and "sudah ditutup" in str(r.json()["detail"]), r.text
    finally:
        await buka_periode(tutup["id"])
    doc = await retur(db, rid)
    assert doc["roll_locations"][b1["id"]]["stage"] == "with_holder" and "saga_lock" not in doc, doc
    assert (await db.return_transit_values.find_one({"id": tv["id"]}, {"_id": 0}))["status"] == "open"
    async with paksa_jurnal_gagal("sisip", entity_id=KSC, source_type="return_transit_loss") as gagal:
        r = await tandai_hilang(klien, kepala_admin, rid, b1["id"], reason="paket hilang di gudang ekspedisi")
        assert r.status_code == 200, r.text
    assert len(gagal) == 1
    tv = await db.return_transit_values.find_one({"id": tv["id"]}, {"_id": 0})
    assert (tv["status"], tv["loss_gl_status"]) == ("lost", "failed"), tv
    assert (await retur(db, rid))["goods_stage"] == "lost"
    baris = await baris_panel(klien, kepala_admin, "return_transit_loss", tv["id"])
    assert baris and (baris["amount"], baris["link"]["focus_id"]) == (300_000, rid), baris
    r = await klien.post(f"{PANEL}/return_transit_loss/{tv['id']}/retry", headers=kepala_admin)
    assert r.status_code == 200, r.text
    r = await klien.post(f"{PANEL}/return_transit_loss/{tv['id']}/retry", headers=kepala_admin)
    assert r.status_code == 404, r.text   # sudah terjurnal: bukan baris panel lagi
    [je] = await jurnal_dari("return_transit_loss", tv["id"])
    assert akun_jurnal(je) == {"5-9500": (300_000, 0), TRANSIT: (0, 300_000)}, je
    tv = await db.return_transit_values.find_one({"id": tv["id"]}, {"_id": 0})
    assert (tv["loss_gl_status"], tv["loss_journal_entry_id"]) == ("posted", je["id"]), tv
    assert round(await saldo_akun(TRANSIT, KSC), 2) == await transit_terbuka()
    BAG.update(ret=rid, tv=tv["id"], b1=b1)


# ═══ U12 — pembalikan penyelesaian yang rollnya sudah ditandai hilang ═══════════════════════════════════════════════
async def test_RQC5_U12_pembalikan_roll_hilang(klien, kepala_admin, db):
    rid, b1 = BAG["ret"], BAG["b1"]
    saldo_5_9500 = await saldo_akun("5-9500", KSC)
    r = await balik(klien, kepala_admin, rid)
    assert r.status_code == 200, r.text
    doc = await retur(db, rid)
    assert doc["status"] == "approved" and doc["roll_locations"][b1["id"]]["stage"] == "lost", doc   # lokasi = fakta fisik
    tv = await db.return_transit_values.find_one({"id": BAG["tv"]}, {"_id": 0})
    assert (tv["status"], tv["reversed_from"], tv["reversal_gl_status"]) == ("reversed", "lost", "posted"), tv
    [jr] = await jurnal_dari("return_transit_loss_reversal", tv["id"])
    assert akun_jurnal(jr) == {"5-9500": (0, 300_000), TRANSIT: (300_000, 0)}, jr
    assert round(await saldo_akun("5-9500", KSC) - saldo_5_9500, 2) == -300_000
    assert round(await saldo_akun(TRANSIT, KSC), 2) == await transit_terbuka()
    # Finance mengulang: roll belum pernah tiba → nilai dalam perjalanan baru → ditandai hilang lagi (tanpa pindai HLG kedua)
    r = await proses_uang(klien, kepala_admin, rid, {b1["id"]: "store_credit"})
    assert r.status_code == 200, r.text
    baru = await db.return_transit_values.find_one({"return_id": rid, "status": "open"}, {"_id": 0})
    assert baru and baru["amount"] == 300_000, baru
    r = await tandai_hilang(klien, kepala_admin, rid, b1["id"])
    assert r.status_code == 200, r.text
    [je] = await jurnal_dari("return_transit_loss", baru["id"])
    assert akun_jurnal(je) == {"5-9500": (300_000, 0), TRANSIT: (0, 300_000)}, je
    doc = await retur(db, rid)
    assert [e["stage"] for e in doc["journey_events"]].count("lost") == 1 and doc["goods_stage"] == "lost", doc
    assert round(await saldo_akun(TRANSIT, KSC), 2) == await transit_terbuka()
    assert await vdi().inv_rqc_02(db) == [] and await vdi().inv_rqc_01(db) == []
