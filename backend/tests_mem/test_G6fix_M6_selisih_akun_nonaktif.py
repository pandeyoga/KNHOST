"""Tinjauan akhir G6 kursi makloon M-6 (G6-B T2-M1) — akun selisih harga jasa makloon terpetakan tetapi NONAKTIF: cocokkan
faktur mitra yang berselisih dulu 500 (galat `preflight_entry` tanpa tangkapan), kini 409 berpesan jelas, tanpa tulisan.
Kerangka: G6-B T2 (tagihan jasa menunggu faktur 2.000.000; roll A di stok, roll B sudah keluar → bagian keluar ke akun
selisih)."""
import pytest

from pembantu import aktifkan_akun, nonaktifkan_akun
from test_G6B_T2_selisih_otomatis import AKUN, KSC, biaya, cocokkan, jurnal, spk, terpetakan, toleransi

pytestmark = pytest.mark.anyio


async def test_M6_akun_selisih_nonaktif_409_tanpa_tulisan(klien, kepala_admin, db):
    mko, bill, ra, rb = await spk(db)
    async with toleransi(1.0), terpetakan():
        await nonaktifkan_akun(KSC, AKUN)
        try:
            r = await cocokkan(klien, kepala_admin, mko, 2_010_000)
        finally:
            await aktifkan_akun(KSC, AKUN)
    assert r.status_code == 409, r.text
    pesan = r.json()["detail"]
    assert "selisih faktur" in pesan and AKUN in pesan and "nonaktif" in pesan and "Tidak ada yang berubah" in pesan
    vb = await db.vendor_bills.find_one({"id": bill}, {"_id": 0})
    assert vb["status"] == "awaiting_invoice" and "invoice_variance" not in vb
    assert await jurnal(db, "subcon_service_invoice", bill) is None
    assert await jurnal(db, "subcon_invoice_variance", bill) is None
    assert await biaya(db, ra) == 30_000.0


async def test_M6_akun_beban_susut_nonaktif_409_tanpa_tulisan(db):
    """Pintu kembar di berkas yang sama (G6-B T4): "terima dengan catatan" ke beban dengan akun beban susut nonaktif."""
    from fastapi import HTTPException

    from services import makloon_claim_service as mclaim
    from test_G6B_T4_susut_abnormal import AKUN as AKUN_T4, biaya as biaya_t4, jurnal as jurnal_t4, perlakuan
    from test_G6B_T4_susut_abnormal import spk as spk_t4, terpetakan as terpetakan_t4
    mko, ra, _ = await spk_t4(db)
    async with perlakuan("ke_beban"), terpetakan_t4():
        await nonaktifkan_akun(KSC, AKUN_T4)
        try:
            with pytest.raises(HTTPException) as e:
                await mclaim.approve_claim(mko, 1, actor="Manajer Uji")
        finally:
            await aktifkan_akun(KSC, AKUN_T4)
    assert e.value.status_code == 409 and "susut" in e.value.detail and "nonaktif" in e.value.detail, e.value.detail
    o = await db.makloon_orders.find_one({"id": mko}, {"_id": 0})
    assert o["steps"][0]["claim"]["status"] == "pending_approval"
    assert await jurnal_t4(db, mko) is None and await biaya_t4(db, ra) == 12_125.0
