"""G6-C putaran 3 — uang retur yang terputus: rencananya sudah basi, orang lain masih bekerja, atau menunggu orang."""
from datetime import datetime, timedelta, timezone

import pytest

from pembantu_g6c import KSC, NILAI, SISA, buku, cocok, retur_dua, uang
from pembantu_g6c_mati import _larik, dunia, h_sales, mesin  # noqa: F401  — fixture
from pembantu_g6c_mati import Mati, disapu, jalankan, nyala_lagi
from pembantu_rqc import uid

pytestmark = pytest.mark.anyio      # uji berparameter: tanpa ini parameternya hilang


# ═══ Rencana basi, orang lain masih bekerja, menunggu orang ══════════════════════════════════════════════════════════
async def test_G6C3_mati_lalu_retur_lain_memakai_tagihannya(klien, h_sales, kepala_admin, db, dunia, mesin):
    """B mati di setiap tulisan, A lalu memakai sisa tagihan yang sama, baru B diteruskan: uangnya tetap cocok."""
    async def siapkan():
        return {**await retur_dua(klien, h_sales, kepala_admin, db, dunia), "rekening": dunia["rekening"]}
    assert (await uang(klien, kepala_admin, await siapkan(), 1)).status_code == 200      # urutan nomor lahir di sini, bukan saat dihitung
    so = await siapkan()
    assert (await jalankan(mesin, lambda: uang(klien, kepala_admin, so, 1)))[0] == 200
    for k in range(2, mesin["n"] + 1, 2):
        so = await siapkan()
        awal = await buku(db, so, so["retur"])
        assert (await jalankan(mesin, lambda: uang(klien, kepala_admin, so, 1), k))[0] == 0
        await nyala_lagi(db)
        assert (await uang(klien, kepala_admin, so, 0)).status_code == 200, k
        await disapu(so)
        if not (await db.sales_returns.find_one({"id": so["retur"][1]})).get("settlements"):
            assert (await uang(klien, kepala_admin, so, 1)).status_code == 200, k
        await cocok(db, so, awal, n=2, nota=2 * NILAI, potong=SISA, tunai=2 * NILAI - SISA, sisa=0)


async def test_G6C3_penyapu_menunggu_orang_memilih_rekening(klien, h_sales, kepala_admin, db, dunia, monkeypatch):
    from services import niat
    from services import return_roll_settlement_service as rrs
    lain = uid("rek")
    await db.bank_accounts.insert_one({"id": lain, "name": "Bank Kedua Uji", "entity_id": KSC, "account_type": "bank",
                                       "cash_type": "kas_besar", "is_active": True, "opening_balance": 0})
    so = {**await retur_dua(klien, h_sales, kepala_admin, db, dunia), "rekening": dunia["rekening"]}
    awal = await buku(db, so, so["retur"])

    async def mati(*a, **k):
        raise Mati()
    with monkeypatch.context() as m:
        m.setattr(rrs, "issue_settlement_note", mati)
        with pytest.raises(BaseException):
            await uang(klien, kepala_admin, so, 1, refund_account_id="")
    assert (await uang(klien, kepala_admin, so, 0)).status_code == 200
    await nyala_lagi(db)
    s = await niat.sapu()
    [galat] = [x["galat"] for x in s["sisa"] if x["id"] == so["retur"][1]]
    assert "Pilih rekening" in galat and "Lengkapi" in galat, galat
    assert not [x for x in (await niat.sapu())["sisa"] if x["id"] == so["retur"][1]]          # menunggu orang, tidak dicoba terus
    d = await db.sales_returns.find_one({"id": so["retur"][1]})
    assert "Pilih rekening" in d["saga_lock"]["error"]
    await cocok(db, so, awal, n=1, potong=NILAI, tunai=0)
    r = await klien.post(f"/api/sales-returns/{d['id']}/roll-settlement/{d['settlements'][0]['id']}/complete", headers=kepala_admin,
                         json={"refund_account_id": lain})
    assert r.status_code == 200 and "saga_lock" not in r.json(), r.text
    await cocok(db, so, awal, n=2, potong=SISA, tunai=2 * NILAI - SISA, sisa=0)
    await db.bank_accounts.delete_one({"id": lain})


async def test_G6C3_yang_masih_dikerjakan_tidak_diambil_alih(klien, h_sales, kepala_admin, db, dunia, monkeypatch):
    """Klaim yang pemiliknya masih memegang giliran pesanan tidak disentuh Lengkapi maupun tombol Lanjutkan."""
    from services import kunci_pesanan as kp
    from services import return_roll_settlement_service as rrs
    so = {**await retur_dua(klien, h_sales, kepala_admin, db, dunia), "rekening": dunia["rekening"]}

    async def mati(*a, **k):
        raise Mati()
    with monkeypatch.context() as m:
        m.setattr(rrs, "issue_settlement_note", mati)
        with pytest.raises(BaseException):
            await uang(klien, kepala_admin, so, 0)
    rid = so["retur"][0]
    lanjut = f"/api/saga-locks/sales_returns/{rid}/resume"
    d = await db.sales_returns.find_one({"id": rid})
    monkeypatch.setattr(kp, "TUNGGU", 0.2)
    await db[kp.KOLEKSI].insert_one({"_id": so["id"], "token": "orang-lain", "aksi": "proses uang retur", "sampai": "2999-01-01"})
    lama = (datetime.now(timezone.utc) - timedelta(minutes=11)).isoformat()
    try:
        r = await klien.post(f"/api/sales-returns/{rid}/roll-settlement/{d['settlements'][0]['id']}/complete", headers=kepala_admin)
        assert r.status_code == 409 and "SAGA_IN_PROGRESS" in r.text, r.text
        assert (await klien.post(lanjut, headers=kepala_admin)).status_code == 409                  # klaimnya masih baru
        await db.sales_returns.update_one({"id": rid}, {"$set": {"saga_lock.started_at": lama}})     # tua, gilirannya dipegang
        r = await klien.post(lanjut, headers=kepala_admin)
        assert r.status_code == 409 and "SAGA_IN_PROGRESS" in r.text, r.text
        kini = (await db.sales_returns.find_one({"id": rid}))["saga_lock"]
        assert "sedang dikerjakan orang lain" in kini.pop("error")       # PINDAH-1 — sebab menunggunya terbaca; klaimnya sendiri tidak disentuh
        assert kini == {**d["saga_lock"], "started_at": lama}
    finally:
        await db[kp.KOLEKSI].delete_one({"_id": so["id"]})
    r = await klien.post(lanjut, headers=kepala_admin)
    assert r.status_code == 200, r.text
    d = await db.sales_returns.find_one({"id": rid})
    assert "saga_lock" not in d and d["settlements"][0]["status"] == "done"
