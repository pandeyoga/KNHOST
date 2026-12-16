"""RQC-T5 (perbaikan review) — pembalikan penyelesaian qc2: izin `sales_return.post`, tahan balapan pendaratan, periode
diperiksa sebelum tulisan pertama, pembalik jurnal transit yang gagal tidak menahan kunci saga.

Spesifikasi `docs/superpowers/specs/2026-12-16-retur-qc-dua-tahap-design.md` §5.5(3) (pembalikan = koreksi Finance), §7,
§9/P5 (uang qc2 = `sales_return.post`), §11 M6 (retur lama tetap `approve`), §13 (kontrak posting `02_STANDAR` §1).
Tiap uji membangun dunia segar `pembantu_rqc.dunia_rqc` (ent_ksc; SO lunas PPN 11 %, harga neto 50.000/yd, potret HPP
Surat Jalan 30.000/yd).

Hitung tangan:
  U14 (a) R2 perkiraan 50 yd → nota kredit Dr 1-1320 1.500.000; mendarat di sela pembalikan: Dr 1-1300 1.500.000 /
      Cr 1-1320 1.500.000; pembalikan: nota dibalik (Cr 1-1320 1.500.000) + pendaratan dibalik (Dr 1-1320 1.500.000 /
      Cr 1-1300 1.500.000) → Δ1-1320 = Δ1-1300 = 0, roll bernilai 0.
      (b) B1 10 yd → nota Dr 1-1320 300.000; pembalikan selesai saat roll sedang dinilai → nilai roll dibatalkan, tanpa
      jurnal pendaratan; nota dibalik → Δ1-1320 = Δ1-1300 = 0.
  U15 B1 10 yd mendarat (Dr 1-1300 300.000 / Cr 1-1320 300.000); pembalik pendaratan gagal → baris panel; saat itu saldo
      1-1320 = +300.000 (nota) − 300.000 (pembalik nota) − 300.000 (pendaratan) = −300.000 = sisa baris (−300.000);
      ulang → Dr 1-1320 300.000 / Cr 1-1300 300.000 → 0.
"""
import asyncio
from typing import Any, Dict

import pytest

from pembantu import buka_periode, jurnal_dari, saldo_akun, tutup_periode
from pembantu_rqc import (KSC, akun_jurnal, balik, baris_panel, disetujui_dibawa, dunia_rqc, larik_bertapis,
                          nyalakan_qc2, proses_uang, retur_lama_diperiksa, roll_retur, transit_terbuka, vdi)

TRANSIT, PERSEDIAAN = "1-1320", "1-1300"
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


async def diproses(klien, sesi, h, d, kode: str, **kw) -> str:
    rid = await disetujui_dibawa(klien, sesi, h, d, kode, **kw)
    r = await proses_uang(klien, h, rid, {d["rolls"][kode]["id"]: "store_credit"})
    assert r.status_code == 200, r.text
    return rid


# ═══ U13 — pembalikan qc2 = koreksi Finance (`post`); retur lama tetap `approve` + teks 403 lama ═════════════════════
async def test_RQC5_U13_izin_pembalikan(klien, akun, sesi, peran_tanpa_acuan, kepala_admin, db):
    from dependencies import DENIED_HEADER, denied_message
    d = await dunia_rqc(db)
    rid = await diproses(klien, sesi, kepala_admin, d, "B1")
    h_apv = await sesi(await akun(await peran_tanpa_acuan({"sales_return": ["view", "approve"]}, label="RQC5 apv")))
    h_post = await sesi(await akun(await peran_tanpa_acuan({"sales_return": ["view", "post"]}, label="RQC5 post")))
    r = await balik(klien, h_apv, rid)   # `approve` saja → ditolak, kalimat & header alur qc2
    assert r.status_code == 403 and r.headers.get(DENIED_HEADER) == "sales_return.post", r.text
    assert "memproses uang retur ke pelanggan" in r.json()["detail"], r.text
    doc = await retur(db, rid)
    assert doc["status"] == "credit_settled" and doc["settlements"] and "saga_lock" not in doc, doc["status"]
    r = await balik(klien, h_post, rid)
    assert r.status_code == 200 and r.json()["status"] == "approved", r.text
    # retur lama: tetap `approve`, kalimat & header 403 lama persis (juga untuk retur yang tidak ada)
    rx = d["rolls"]["RX"]
    sr = await retur_lama_diperiksa(db, d)
    r = await proses_uang(klien, h_apv, sr, {rx["id"]: "store_credit"})
    assert r.status_code == 200 and r.json()["status"] == "credit_settled", r.text
    for jalur in (sr, "sret_tidak_ada"):
        r = await balik(klien, h_post, jalur)
        assert r.status_code == 403 and r.headers.get(DENIED_HEADER) == "sales_return.approve", (jalur, r.text)
        assert r.json()["detail"] == denied_message([("sales_return", "approve")]), (jalur, r.text)
    r = await balik(klien, h_apv, sr)
    assert r.status_code == 200 and r.json()["status"] == "cancelled", r.text   # perilaku lama: batal


# ═══ U14 — pembalikan tahan balapan pendaratan (pindai terima bersamaan) ═════════════════════════════════════════════
async def test_RQC5_U14_pembalikan_tahan_balapan_pendaratan(klien, sesi, kepala_admin, db, monkeypatch):
    from services import return_journey_service as journey
    from services import return_qc2_stock as rq2
    from services import return_qc2_transit as rq2t
    d = await dunia_rqc(db)
    r2, b1 = d["rolls"]["R2"], d["rolls"]["B1"]
    awal = (round(await saldo_akun(TRANSIT, KSC), 2), round(await saldo_akun(PERSEDIAAN, KSC), 2))
    ret_a = await diproses(klien, sesi, kepala_admin, d, "R2", cut=True, est=50)
    ret_b = await diproses(klien, sesi, kepala_admin, d, "B1")

    # (a) baris mendarat SESUDAH pembalikan membaca baris transit, SEBELUM CAS-nya → CAS ulang pada status baru
    dibaca, mendarat = asyncio.Event(), asyncio.Event()
    asli_baca = rq2t._baris_penyelesaian

    async def baca_lalu_tunggu(*a, **kw):
        rows = await asli_baca(*a, **kw)
        dibaca.set()
        await mendarat.wait()
        return rows

    async def terima():
        await asyncio.wait_for(dibaca.wait(), 60)
        try:
            return await journey.scan(ret_a, "received", [r2["roll_no"]], d["rcm"], "uji", sekarang=JAM)
        finally:
            mendarat.set()
    monkeypatch.setattr(rq2t, "_baris_penyelesaian", baca_lalu_tunggu)
    r, out = await asyncio.gather(balik(klien, kepala_admin, ret_a), terima())
    monkeypatch.setattr(rq2t, "_baris_penyelesaian", asli_baca)
    assert r.status_code == 200 and r.json()["status"] == "approved", r.text
    [tv] = await db.return_transit_values.find({"return_id": ret_a}, {"_id": 0}).to_list(5)
    assert [x["id"] for x in out["transit_landed"]] == [tv["id"]], out   # memang mendarat di sela
    assert (tv["status"], tv["reversed_from"], tv["reversal_gl_status"]) == ("reversed", "landed", "posted"), tv
    [je] = await jurnal_dari("return_transit_landing", tv["id"])
    [jr] = await jurnal_dari("return_transit_landing_reversal", tv["id"])
    assert akun_jurnal(je) == {PERSEDIAAN: (1_500_000, 0), TRANSIT: (0, 1_500_000)}, je
    assert akun_jurnal(jr) == {PERSEDIAAN: (0, 1_500_000), TRANSIT: (1_500_000, 0)}, jr
    [anak] = await roll_retur(ret_a)
    assert (anak["return_intake"]["state"], anak["unit_cost"]) == ("received", 0), anak

    # (b) pembalikan selesai SAAT roll sedang dinilai pendaratan → nilai roll dibatalkan, jurnal pendaratan tidak terbit
    menilai, lanjut = asyncio.Event(), asyncio.Event()
    asli_nilai = rq2._value_intake

    async def nilai_tertahan(*a, **kw):
        menilai.set()
        await lanjut.wait()
        return await asli_nilai(*a, **kw)

    async def balik_saat_dinilai():
        await asyncio.wait_for(menilai.wait(), 60)
        try:
            return await balik(klien, kepala_admin, ret_b)
        finally:
            lanjut.set()
    monkeypatch.setattr(rq2, "_value_intake", nilai_tertahan)
    out, r = await asyncio.gather(journey.scan(ret_b, "received", [b1["roll_no"]], d["rcm"], "uji", sekarang=JAM),
                                  balik_saat_dinilai())
    monkeypatch.setattr(rq2, "_value_intake", asli_nilai)
    assert r.status_code == 200 and r.json()["status"] == "approved", r.text
    assert out["transit_landed"] == [], out
    [tv] = await db.return_transit_values.find({"return_id": ret_b}, {"_id": 0}).to_list(5)
    assert (tv["status"], tv["reversed_from"], tv["value_state"], tv["reversal_gl_status"]) == (
        "reversed", "landed", "cancelled", "not_required"), tv
    assert await jurnal_dari("return_transit_landing", tv["id"]) == []
    [roll_b] = await roll_retur(ret_b)
    assert (roll_b["return_intake"]["state"], roll_b["unit_cost"]) == ("received", 0), roll_b
    for rid in (ret_a, ret_b):
        doc = await retur(db, rid)
        assert "saga_lock" not in doc and not doc["settlements"], doc
    akhir = (round(await saldo_akun(TRANSIT, KSC), 2), round(await saldo_akun(PERSEDIAAN, KSC), 2))
    assert akhir == awal, (awal, akhir)   # Δ1-1320 = Δ1-1300 = 0
    assert await vdi().inv_rqc_02(db) == [] and await vdi().inv_rqc_01(db) == []


# ═══ U15 — periode tertutup → 409 tanpa tulisan & tanpa kunci; pembalik jurnal transit gagal → panel, kunci dilepas ════
async def test_RQC5_U15_pembalikan_periode_dan_jurnal_gagal(klien, sesi, kepala_admin, db, paksa_jurnal_gagal):
    from services import return_journey_service as journey
    from services.book_date import tanggal_buku
    d = await dunia_rqc(db)
    b1 = d["rolls"]["B1"]
    rid = await diproses(klien, sesi, kepala_admin, d, "B1")
    await journey.scan(rid, "received", [b1["roll_no"]], d["rcm"], "uji", sekarang=JAM)   # mendarat
    [tv] = await db.return_transit_values.find({"return_id": rid}, {"_id": 0}).to_list(5)
    assert (tv["status"], tv["gl_status"]) == ("landed", "posted"), tv
    sid = (await retur(db, rid))["settlements"][0]["id"]
    tutup = await tutup_periode(KSC, tanggal_buku()[:7])
    try:
        r = await balik(klien, kepala_admin, rid)
        assert r.status_code == 409 and "sudah ditutup" in str(r.json()["detail"]), r.text
    finally:
        await buka_periode(tutup["id"])
    doc = await retur(db, rid)
    assert doc["status"] == "credit_settled" and doc["settlements"][0]["status"] == "done", doc["status"]
    assert "saga_lock" not in doc, doc["saga_lock"]
    assert (await db.credit_notes.find_one({"return_id": rid}, {"_id": 0}))["status"] != "void"
    assert await jurnal_dari("sales_return_reversal", f"{rid}:{sid}") == []
    assert (await db.return_transit_values.find_one({"id": tv["id"]}, {"_id": 0}))["status"] == "landed"
    async with paksa_jurnal_gagal("sisip", entity_id=KSC, source_type="return_transit_landing_reversal") as gagal:
        r = await balik(klien, kepala_admin, rid)
        assert r.status_code == 200 and r.json()["status"] == "approved", r.text   # tetap selesai
    assert len(gagal) == 1
    doc = await retur(db, rid)
    assert "saga_lock" not in doc and not doc["settlements"], doc
    tv = await db.return_transit_values.find_one({"id": tv["id"]}, {"_id": 0})
    assert (tv["status"], tv["reversal_gl_status"]) == ("reversed", "failed"), tv
    assert await vdi().inv_rqc_02(db) == []   # kredit pendaratan yang belum dibalik dihitung (−300.000)
    baris = await baris_panel(klien, kepala_admin, "return_transit_reversal", tv["id"])
    assert baris and (baris["amount"], baris["link"]["focus_id"]) == (300_000, rid), baris
    r = await klien.post(f"{PANEL}/return_transit_reversal/{tv['id']}/retry", headers=kepala_admin)
    assert r.status_code == 200, r.text
    [jr] = await jurnal_dari("return_transit_landing_reversal", tv["id"])
    assert akun_jurnal(jr) == {PERSEDIAAN: (0, 300_000), TRANSIT: (300_000, 0)}, jr
    tv = await db.return_transit_values.find_one({"id": tv["id"]}, {"_id": 0})
    assert (tv["reversal_gl_status"], tv["reversal_journal_entry_id"]) == ("posted", jr["id"]), tv
    assert await baris_panel(klien, kepala_admin, "return_transit_reversal", tv["id"]) is None
    assert round(await saldo_akun(TRANSIT, KSC), 2) == await transit_terbuka()
    assert await vdi().inv_rqc_02(db) == []
