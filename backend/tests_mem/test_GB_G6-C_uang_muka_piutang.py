"""G6-C putaran 4 — retur pada pesanan yang baru dikirim sebagian: satu aturan uang muka ↔ piutang.

Uang pelanggan melunasi piutang barang yang sudah dikirim; sisanya tetap uang mukanya. Dulu retur ikut memotong tagihan barang
yang belum dikirim, dan piutang yang terbuka lagi (retur dibalik, pakai saldo dibatalkan) tidak ditutup uang muka yang ada:
sesudah Tutup sisa, piutang buku menetap salah dan titipan pelanggan kurang.

Angka: 1 roll = 40 yd × 50.000 + PPN 11 % = 2.220.000. Dipesan 4 roll (8.880.000), dikirim 2 (4.440.000).
"""
import pytest

from pembantu_g6c import NILAI as ROLL, Alur, akun
from pembantu_rqc import KSC, balik, dunia_rqc, larik_bertapis, nyalakan_qc2


@pytest.fixture(scope="module", autouse=True)
def _larik():
    with larik_bertapis():
        yield


@pytest.fixture(scope="module")
async def dunia(db):
    d = await dunia_rqc(db)
    await nyalakan_qc2(KSC)
    return d


@pytest.fixture(scope="module")
async def h_sales(sesi, dunia):
    return await sesi(dunia["sales"])


@pytest.fixture
def alur(klien, kepala_admin, h_sales, db, dunia):
    return Alur(klien, kepala_admin, h_sales, db, dunia)


async def test_G6C4_retur_tidak_memotong_tagihan_barang_yang_belum_dikirim(alur):
    a = await alur.buka(0.95)                                       # 8.436.000: barang terkirim lunas, sisanya uang muka
    await a.retur("refund")
    kas = await a.db.cash_transactions.find({"ref_type": "sales_return", "direction": "out", "status": {"$ne": "void"}},
                                            {"_id": 0}).sort("created_at", -1).to_list(1)
    assert kas and kas[0]["amount"] == ROLL, kas                    # seluruhnya kembali tunai, bukan memotong tagihan
    await a.cocok(dipegang=1, uang_muka=8_436_000 - 2 * ROLL)
    await a.tutup_sisa()
    await a.cocok(dipegang=1, titipan=8_436_000 - 2 * ROLL)


async def test_G6C4_retur_dibalik_piutangnya_ditutup_uang_muka(alur):
    a = await alur.buka(0.25)                                       # 2.220.000: satu dari dua roll terkirim
    rid = await a.retur("refund")                                   # memotong tagihan roll itu, tidak ada tunai
    await a.cocok(dipegang=1)
    await a.bayar(2 * ROLL)                                         # tidak ada piutang: seluruhnya uang muka
    await a.cocok(dipegang=1, uang_muka=2 * ROLL)
    r = await balik(a.klien, a.h, rid)
    assert r.status_code == 200, r.text
    await a.cocok(dipegang=2, uang_muka=ROLL)
    await a.tutup_sisa()
    await a.cocok(dipegang=2, titipan=ROLL)


async def test_G6C4_batal_pakai_saldo_piutangnya_ditutup_uang_muka(alur):
    from services import store_credit_service as sc
    a = await alur.buka(0)
    cus = a.dunia["sari"]["id"]
    ada = await sc.balance(cus, KSC)
    await sc.adjust(customer_id=cus, entity_id=KSC, amount_signed=2 * ROLL, note="uji", actor={"name": "uji"})
    red = await sc.redeem(customer_id=cus, entity_id=KSC, amount=2 * ROLL, actor={"name": "uji", "role": "admin"},
                          allocations=[{"order_id": a.so["id"], "amount": 2 * ROLL}])
    await a.bayar(ROLL)                                             # barang terkirim sudah lunas oleh saldo: uang muka
    r = await a.klien.post(f"/api/store-credit/entries/{red['ledger_entry_id']}/reverse", headers=a.h,
                           json={"reason": "salah pesanan"})
    assert r.status_code == 200, r.text
    b = {k: round(v - a.awal[k], 2) + 0.0 for k, v in (await akun(a.db)).items()}
    assert (b["1-1200"], b["2-1400"], b["2-1450"]) == (ROLL, 0.0, -2 * ROLL), b
    assert await sc.balance(cus, KSC) == ada + 2 * ROLL


async def test_G6C4_aturan_pembagian_dua_arah_dan_aman_diulang(alur):
    """Diulang tanpa perubahan = tanpa jurnal baru; piutang turun → yang terlanjur pindah kembali menjadi uang muka."""
    from services import gl_service as gl
    a = await alur.buka(0.75)                                       # 6.660.000
    oid = a.so["id"]
    n = await a.db.journal_entries.count_documents({})
    for _ in range(2):
        await gl.seimbangkan_uang_muka(oid)
    assert await a.db.journal_entries.count_documents({}) == n
    rid = await a.retur("store_credit")                             # tidak memotong apa pun: barang terkirim sudah lunas
    await a.cocok(dipegang=1, uang_muka=ROLL, saldo=ROLL)
    assert (await balik(a.klien, a.h, rid)).status_code == 200
    await a.cocok(dipegang=2, uang_muka=ROLL)


async def test_G6C4_nota_retur_gaya_lama_memakai_batas_yang_sama(alur):
    from services.return_service import _source_bill_split
    a = await alur.buka(0.25)
    ret = {"id": "ret_uji", "entity_id": KSC, "order_id": a.so["id"]}
    assert await _source_bill_split(ret, await a.pesanan(), "cash", 2 * ROLL) == (True, ROLL)      # bukan 2 roll
    await a.bayar(ROLL)
    assert await _source_bill_split(ret, await a.pesanan(), "ar", 2 * ROLL) == (True, 0.0)
