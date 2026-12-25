"""G1-H (tinjauan 7, F2) — toleransi harga diukur dari nilai baris makloonnya sendiri, bukan dari total permintaan.

Dulu 10 % dari PR gabungan Rp700 jt (Rp70 jt) menutup order makloon Rp68 jt yang di PR-nya tertulis Rp400 ribu.
Dunia uji: bahan Rp20.000/yard, jasa Rp9.500/yard; batas persetujuan PR Rp50 jt."""
import pytest

from pembantu_g1h import KSC, buat_dunia, warna
from test_GB_G1H_nilai_order_makloon import _batas, _jumlah_order, _lahirkan, _pr_db  # noqa: F401
from test_GB_G1H_persetujuan import JT, _putus, _tiruan, orang  # noqa: F401

pytestmark = pytest.mark.anyio


@pytest.fixture
async def d(db):
    return await buat_dunia(db, harga_bahan=20000)


async def _gabungan(klien, h, db, d, orang, *makloon, beli=700 * JT):  # noqa: F811
    """PR berisi satu baris beli senilai `beli` dan baris makloon (jumlah, taksiran), sudah disetujui."""
    w = [await warna(db, d, tarif=9500) for _ in makloon]
    lain = await warna(db, d, tarif=9500)
    r = await klien.post("/api/purchase-requisitions", headers=h, json={
        "entity_id": KSC, "source": "manual", "warehouse_id": d["wh"], "reason": "stok", "submit_now": True, "route_reason": "dibeli jadi",
        "items": [{"product_id": lain["v"], "quantity": 1000, "unit": "yard", "est_price": beli / 1000, "fulfillment_mode": "purchase"},
                  *({"product_id": x["v"], "quantity": q, "unit": "yard", "est_price": taksir, "fulfillment_mode": "makloon"} for x, (q, taksir) in zip(w, makloon))]})
    assert r.status_code == 200 and r.json()["status"] == "pending_approval", r.text
    assert (await _putus(klien, orang["h_a"], r.json()["id"])).json()["status"] == "approved"
    return r.json()


async def _ditahan(klien, h, db, pr, baris):
    r = await _lahirkan(klien, h, pr["id"], baris)
    assert r.status_code == 400 and "persetujuan" in r.json()["detail"], r.text
    assert await _jumlah_order(db, pr["id"]) == 0 and (await _pr_db(db, pr["id"]))["status"] == "pending_approval"


async def test_taksiran_asal_di_pr_gabungan(klien, kepala_admin, db, d, orang):  # noqa: F811
    pr = await _gabungan(klien, kepala_admin, db, d, orang, (2300, 100))   # tertulis Rp230 ribu, sebenarnya Rp67,85 jt
    await _ditahan(klien, kepala_admin, db, pr, 2)
    kini = await _pr_db(db, pr["id"])
    assert kini["items"][1]["est_price"] == 29500 and kini["total_est_amount"] == pytest.approx(767.85 * JT, abs=100)
    assert (await _putus(klien, orang["h_a"], pr["id"])).status_code == 200
    r = await _lahirkan(klien, kepala_admin, pr["id"], 2)
    assert r.status_code == 200, r.text


@pytest.mark.parametrize("harga, lahir", [(21500, True), (24500, False)])
async def test_bahan_bergeser_diukur_dari_barisnya(klien, kepala_admin, db, d, orang, harga, lahir):  # noqa: F811
    """+5 % dari barisnya jalan terus; +15 % ditahan walau hanya 1,7 % dari total PR."""
    from services import costing_service as cost
    pr = await _gabungan(klien, kepala_admin, db, d, orang, (3000, 29500))
    await db.products.update_one({"id": d["m"]}, {"$set": {"harga_pokok": harga}})
    getattr(cost, "invalidate_wac_cache", lambda *_a: None)()
    if lahir:
        r = await _lahirkan(klien, kepala_admin, pr["id"], 2)
        assert r.status_code == 200, r.text
    else:
        await _ditahan(klien, kepala_admin, db, pr, 2)


async def test_total_yang_masih_cukup_tidak_menutup_baris_yang_melonjak(klien, kepala_admin, db, d, orang):  # noqa: F811
    """Taksiran baris lain terlalu tinggi, jadi totalnya tidak naik; barisnya sendiri tetap tidak pernah dinilai penyetuju."""
    pr = await _gabungan(klien, kepala_admin, db, d, orang, (1000, 129500), (2300, 100))
    assert (await _lahirkan(klien, kepala_admin, pr["id"], 2)).status_code == 200
    r = await _lahirkan(klien, kepala_admin, pr["id"], 3)
    assert r.status_code == 400 and await _jumlah_order(db, pr["id"]) == 1, r.text
