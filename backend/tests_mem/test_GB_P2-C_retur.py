"""P2-C — uang dan pajak retur jual (tinjauan bebas R3a).

1  saldo pelanggan dari beberapa penyelesaian satu retur diperiksa jumlahnya, bukan satu per satu
2  roll dari barang yang ada di dua baris pesanan dikreditkan dengan harga barisnya sendiri
3  harga khusus dipasang di baris yang memintanya
4  draf dokumen pajak ikut batal bersama notanya, dan draf dokumen yang sudah batal tidak bisa diterbitkan
5  ongkir pelanggan dihitung ulang dari biaya kiriman terkini sesudah potongannya dibalik
6  roll yang ditandai hilang lalu ketemu bisa diterima lagi

Dua orang bersamaan dan server mati di tengah di MongoDB asli: `scripts/uji_mati/retur.py` (balik, hilang)."""
from __future__ import annotations

import pytest

from pembantu_g6c import NILAI, akun, pesanan
from pembantu_g6c_mati import _larik, dunia, h_sales, mesin  # noqa: F401  — fixture
from pembantu_rqc import KSC, balik, buat_qc2, proses_uang, setujui

pytestmark = pytest.mark.anyio


async def _retur(klien, h_sales, h, dunia, so, kode=None):  # noqa: F811
    [r] = await buat_qc2(klien, h_sales, dunia, [{"kode": k} for k in kode or so["kode"]])
    await setujui(klien, h, r["id"])
    return r["id"]


async def _uang(klien, h, dunia, ret, putusan):  # noqa: F811
    r = await proses_uang(klien, h, ret, putusan, refund_account_id=dunia["rekening"])
    assert r.status_code == 200, r.text
    return r.json()


async def _saldo(dunia):  # noqa: F811
    from services import store_credit_service as sc
    return await sc.balance(dunia["sari"]["id"], KSC)


# ═══ 1. Saldo pelanggan ══════════════════════════════════════════════════════════════════════════════════════════════
@pytest.mark.parametrize("dipakai", [0.0, 1.0, NILAI])
async def test_1_saldo_bertahap_dibalik_hanya_bila_semuanya_masih_ada(klien, kepala_admin, h_sales, db, dunia, dipakai):  # noqa: F811
    await db.store_credit_ledger.delete_many({"customer_id": dunia["sari"]["id"]})   # sisa kasus sebelumnya
    so = await pesanan(db, dunia, bayar=1.0)
    ret = await _retur(klien, h_sales, kepala_admin, dunia, so)
    for roll in so["roll"]:   # dua kali proses uang, dua baris saldo
        await _uang(klien, kepala_admin, dunia, ret, {roll: "store_credit"})
    assert await _saldo(dunia) == 2 * NILAI
    if dipakai:
        lain = await pesanan(db, dunia, bayar=0.0)
        r = await klien.post("/api/store-credit/redeem", headers=kepala_admin, json={
            "customer_id": dunia["sari"]["id"], "entity_id": KSC, "amount": dipakai,
            "allocations": [{"order_id": lain["id"], "amount": dipakai}]})
        assert r.status_code == 200, r.text
    belum = await akun(db)
    r = await balik(klien, kepala_admin, ret)
    if not dipakai:
        assert r.status_code == 200 and await _saldo(dunia) == 0, r.text
        return
    assert r.status_code in (400, 409) and "sudah dipakai" in r.text, (r.status_code, r.text[:300])
    assert await _saldo(dunia) == 2 * NILAI - dipakai and await akun(db) == belum
    d = await db.sales_returns.find_one({"id": ret})
    assert len(d["settlements"]) == 2 and "saga_lock" not in d
