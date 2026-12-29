"""Tanggal uang yang dibaca layar = hari WIB: kejadian sebelum pukul 07.00 tidak mundur sehari, dan yang tidak ada tanggalnya tetap kosong."""
import pytest

pytestmark = pytest.mark.anyio
PAGI = "2026-12-28T22:30:00+00:00"      # 29 Des 2026 pukul 05.30 WIB


@pytest.mark.parametrize("batas,hasil", [(PAGI, "2026-12-29"), ("", ""), (None, "")])
async def test_batas_bayar_sebelum_gudang(monkeypatch, batas, hasil):
    from services import pay_hold_service as phs, payment_variance_service as pvs

    async def sisa(_so):
        return 100000.0
    monkeypatch.setattr(phs, "sisa_wajib_sebelum_gudang", sisa)
    x = await pvs._order_due_now({"id": "so1"}, 500000.0, "2026-12-29", {"pesanan": {"so1": {"id": "so1", "pay_hold": {"due_at": batas}}}, "rencana": {}})
    assert x["next_due_date"] == hasil and x["due_now"] == 100000.0


@pytest.mark.parametrize("bill,dari", [({"created_at": PAGI}, "2026-12-29"), ({"bill_date": "2026-12-20", "created_at": PAGI}, "2026-12-20"), ({}, "")])
async def test_jatuh_tempo_tagihan_tanpa_tanggal_faktur_dihitung_dari_hari_dibuatnya(monkeypatch, db, bill, dari):
    from services import isi_tagihan

    class Cukup(Exception):
        pass

    async def catat(tgl, *_a, **_k):
        raise Cukup(tgl)
    monkeypatch.setattr(isi_tagihan, "jatuh_tempo", catat)
    with pytest.raises(Cukup) as x:
        await isi_tagihan.ubah_jatuh_tempo({"id": "bill_jujur", "bill_number": "T-1", "status": "draft", **bill}, "2027-01-30", "pemasok setuju mundur", {"name": "Uji"})
    assert x.value.args == (dari,)
