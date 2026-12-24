"""G1-H (X1-02) — tarif dan mitra order makloon mengikuti kontrak milik barang itu sendiri.

Satu artikel hanya punya satu rute; rutenya lahir dari warna pertama dan menyimpan kontrak warna pertama. Dulu warna lain
artikel itu ikut memakai kontrak (dan mitra) warna pertama."""
import pytest

from pembantu_g1h import KSC, buat_dunia, pesanan, realisasi, spk_pesanan, tanpa_rujukan_roll, uid, warna

pytestmark = pytest.mark.anyio


@pytest.fixture(autouse=True)
def _tanpa_roll(monkeypatch):
    tanpa_rujukan_roll(monkeypatch)


@pytest.fixture(scope="module")
async def dunia(db):
    """Hijau (warna pertama, pembuat rute) Rp9.000/yard di A · ungu Rp12.000/yard di A · borongan Rp2.000.000/lot di A ·
    biru Rp11.000/yard di B."""
    d = await buat_dunia(db)
    d["hijau"] = await warna(db, d)
    d["ungu"] = await warna(db, d, tarif=12000)
    d["lot"] = await warna(db, d, tarif=2000000, dasar="lot")
    d["biru"] = await warna(db, d, tarif=11000, mitra=d["b"])
    return d


@pytest.mark.parametrize("nama,jasa", [("hijau", 900000), ("ungu", 1200000), ("lot", 2000000), ("biru", 1100000)])
async def test_tiap_warna_memakai_kontrak_dan_mitra_pemenangnya(klien, kepala_admin, db, dunia, nama, jasa):
    w = dunia[nama]
    od = await pesanan(db, dunia, w)
    r = await realisasi(klien, kepala_admin, od, dunia)
    assert r.status_code == 200, r.text
    mko, = await spk_pesanan(db, od)
    st, = mko["steps"]
    assert (st["contract_id"], st["makloon_id"]) == (w["k"], w["mitra"])
    assert st["tariff"] == jasa == mko["planned_service_cost"]


async def test_pemenang_pesanan_mengalahkan_kontrak_lama_barang_itu(klien, kepala_admin, db, dunia):
    """Barang yang sama pernah punya kontrak di mitra rute (A); sample baru dimenangkan B → order ke B."""
    w = await warna(db, dunia, tarif=10000)
    baru = uid("ctr")
    lama = await db.supplier_contracts.find_one({"id": w["k"]}, {"_id": 0})
    await db.supplier_contracts.insert_one({**lama, "id": baru, "contract_number": "KSC/SCT-BARU", "partner_id": dunia["b"],
                                            "tariff_rate": 8000})
    od = await pesanan(db, dunia, {**w, "k": baru, "mitra": dunia["b"], "tarif": 8000})
    assert (await realisasi(klien, kepala_admin, od, dunia)).status_code == 200
    mko, = await spk_pesanan(db, od)
    assert (mko["steps"][0]["contract_id"], mko["steps"][0]["makloon_id"]) == (baru, dunia["b"])
    assert mko["steps"][0]["tariff"] == 800000


async def test_rencana_dari_rute_tanpa_kontrak_sendiri(db, dunia):
    """Warna tanpa kontrak sendiri: mitra rute dipakai, kontrak milik warna lain tidak."""
    from services import product_route_service as prs
    w = await warna(db, dunia)
    await db.supplier_contracts.update_one({"id": w["k"]}, {"$set": {"status": "expired"}})
    st, = (await prs.plan_makloon(w["v"], 100, KSC))["payload"]["steps"]
    assert (st["makloon_id"], st["contract_id"]) == (dunia["a"], "")


async def test_kontrak_umum_di_rute_tetap_dipakai(db):
    """Kontrak rute yang berlaku untuk semua barang mitra itu tetap dipakai, kecuali barangnya punya kontrak sendiri."""
    from services import product_route_service as prs
    d = await buat_dunia(db)
    w = await warna(db, d)
    x = await warna(db, d, tarif=7000, mitra=d["b"])
    await db.supplier_contracts.update_one({"id": w["k"]}, {"$set": {"product_id": ""}})
    st, = (await prs.plan_makloon(x["v"], 100, KSC))["payload"]["steps"]
    assert (st["makloon_id"], st["contract_id"]) == (d["a"], w["k"])
    await db.supplier_contracts.update_one({"id": x["k"]}, {"$set": {"partner_id": d["a"]}})
    st, = (await prs.plan_makloon(x["v"], 100, KSC))["payload"]["steps"]
    assert (st["makloon_id"], st["contract_id"]) == (d["a"], x["k"])


async def test_kontrak_barang_atau_mitra_lain_tidak_menghitung_tarif(klien, kepala_admin, db, dunia):
    """Isian order yang menunjuk kontrak barang lain, atau mitranya diganti tetapi kontraknya tertinggal → dicari ulang."""
    async def buat(kontrak, mitra, w):
        r = await klien.post("/api/makloon-orders", headers=kepala_admin, json={
            "mode": "process_only", "material_product_id": dunia["m"], "material_qty": 100, "material_unit": "yard",
            "from_warehouse_id": dunia["wh"], "purpose": {"kind": "stok"}, "manual_material_reason": "uji kontrak",
            "steps": [{"stage_code": "celup", "process_type": "celup", "makloon_id": mitra, "contract_id": kontrak,
                       "output_product_id": w["v"]}]})
        assert r.status_code == 200, r.text
        return r.json()
    mko = await buat(dunia["hijau"]["k"], dunia["a"], dunia["ungu"])
    assert (mko["steps"][0]["contract_id"], mko["steps"][0]["tariff"]) == (dunia["ungu"]["k"], 1200000)
    assert any("kontrak" in x.lower() and "tidak dipakai" in x for x in mko["warnings"]), mko["warnings"]
    mko = await buat(dunia["biru"]["k"], dunia["a"], dunia["biru"])
    assert mko["steps"][0]["contract_id"] == "" and mko["steps"][0]["makloon_id"] == dunia["a"]
