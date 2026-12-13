"""PLB-T1 — umur piutang per sales tidak menampilkan status kredit yang menyesatkan. Lingkungan B.

Sisa Tahap 1: dengan `aging_report(sales_id=…)`, `credit_status` / `available_credit` dihitung dari SEBAGIAN pesanan
(yang dimuat untuk sales itu), jadi untuk toko yang tidak pernah dipegang sales itu bisa tampil "aktif" dengan sisa
plafon terlalu besar. Posisi toko yang benar ada di kartu pelanggan; baris per-sales tidak menampilkannya.

Hitung tangan (rupiah; "hari ini" dibekukan 12 Des 2026 10.00 WIB; termin 30 hari):
  Toko T plafon 1.000.000, dipegang S2. Pesanan O1 (potret S1 100 %) 300.000 dan O2 (potret S2 100 %) 900.000, keduanya
  terkirim penuh 1 Okt (JT 31 Okt, lewat) dan belum dibayar → piutang toko T = 300.000 + 900.000 = 1.200.000 > plafon.
  U1 `aging_report(sales_id=S1)`: baris T outstanding = porsi S1 = 300.000; credit_status "", available_credit None,
     credit_note "Lihat kartu pelanggan".
  U2 `aging_report()` tanpa sales: baris T = 1.200.000, credit_status "blocked" (1.200.000 >= plafon 1.000.000), sisa plafon 0,
     tanpa credit_note.
"""
from __future__ import annotations

import datetime

import pytest

from pembantu_plg import pelanggan
from test_PLG9_piutang_pelanggan_baru import _kirim, _so

KSC = "ent_ksc"
UTC = datetime.timezone.utc
WIB = datetime.timezone(datetime.timedelta(hours=7))
JAM = datetime.datetime(2026, 12, 12, 3, 0, tzinfo=UTC)   # 12 Des 2026 10.00 WIB


@pytest.fixture(scope="module", autouse=True)
def _jam():
    from services import book_date, home_service
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(book_date, "_sekarang", lambda: JAM)
        mp.setattr(home_service, "now_wib", lambda: JAM.astimezone(WIB))
        yield


@pytest.fixture(scope="module")
async def uji(db, akun):
    from services import customer_balance_service as cbs
    u1, u2 = await akun("sales", entitas=(KSC,)), await akun("sales", entitas=(KSC,))
    s1, s2 = u1["id"], u2["id"]
    t = await pelanggan(db, nama="Toko T PLB1", sales_id=s2, created_at="2026-08-01", credit_limit=1_000_000)
    for sid, nilai in ((s1, 300_000), (s2, 900_000)):
        so = await _so(db, t, nilai, "2026-09-28", status="shipped", attribution=[(sid, 1.0)])
        await _kirim(db, so, nilai, "2026-10-01")
    await cbs.refresh(t["id"], KSC)
    return {"s1": s1, "s2": s2, "t": t}


async def _baris(uji, sales_id=None):
    from services.ar_aging_service import aging_report
    rep = await aging_report(KSC, sales_id)
    return {c["customer_id"]: c for c in rep["customers"]}[uji["t"]["id"]]


async def test_PLB1_U1_tanpa_status_kredit_per_sales(uji):
    r = await _baris(uji, uji["s1"])
    assert r["outstanding"] == 300_000, r   # porsi S1
    assert r["credit_status"] == "", r
    assert r["available_credit"] is None, r
    assert r["credit_note"] == "Lihat kartu pelanggan", r


async def test_PLB1_U2_tanpa_saringan_tetap(uji):
    r = await _baris(uji)
    assert r["outstanding"] == 1_200_000, r
    assert r["credit_status"] == "blocked", r   # 1.200.000 >= plafon 1.000.000
    assert r["available_credit"] == 0, r
    assert "credit_note" not in r, r
