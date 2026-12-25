"""G1-H (tinjauan 7, F4) — batas persetujuan berlaku untuk order makloon tanpa PR dan untuk nilai yang diisi sesudah order lahir.

Dulu order Rp88,5 jt dari Wizard langsung jalan (batas Rp50 jt), dan order yang lahir dengan mitra kosong atau ongkos kecil bisa
dinaikkan berapa pun lewat isian mitra, ongkos di pop-up Terima, atau jumlah bahan yang dikirim.

Dunia uji: bahan Rp20.000/yard, 1 yard bahan = 1 yard jadi. Batas persetujuan PR Rp50 jt; toleransi sesudah disetujui 10%."""
from datetime import datetime, timedelta, timezone

import pytest

from pembantu_g1h import KSC, buat_dunia, uid, warna
from services.costing_service import invalidate_wac_cache
from test_G2F_stok_wip_mitra import filter_larik, roll_bahan
from test_GB_G1H_persetujuan import JT, _aturan, _tiruan, orang  # noqa: F401

pytestmark = pytest.mark.anyio


@pytest.fixture
async def d(db):
    return await buat_dunia(db, harga_bahan=20000)


@pytest.fixture(autouse=True)
async def _batas(orang):  # noqa: F811
    await _aturan("purchase_requisition", (50 * JT, [orang["satu"]]))
    with filter_larik():
        yield


async def _isi(db, d, w, qty, *, mitra=True, harga=20_000.0, **lain):
    """Isian Wizard satu langkah celup; satu roll bahan utuh disiapkan supaya cadangannya bisa diperiksa."""
    d["roll"] = await roll_bahan(db, d, d["m"], qty, unit="yard", unit_cost=harga)
    return {"mode": "process_only", "material_product_id": d["m"], "material_qty": qty, "material_unit": "yard",
            "from_warehouse_id": d["wh"], "target_warehouse_id": d["wh"], "purpose": {"kind": "stok"}, "manual_material_reason": "uji",
            "steps": [{"stage_code": "celup", "process_type": "celup", "output_product_id": w["v"],
                       **({"makloon_id": w["mitra"], "contract_id": w["k"]} if mitra else {})}], **lain}


async def _wizard(klien, h, isi):
    r = await klien.post("/api/makloon-orders", headers=h, json=isi)
    assert r.status_code == 200, r.text
    return r.json()


async def _lihat(db, mko):
    return await db.makloon_orders.find_one({"id": mko if isinstance(mko, str) else mko["id"]}, {"_id": 0})


async def _kirim(klien, h, d, mko, **lain):
    return await klien.post(f"/api/makloon-orders/{mko['id']}/issue", headers=h, json={"step_seq": 1, "from_warehouse_id": d["wh"], **lain})


async def _terima(klien, h, d, mko, qty, **lain):
    return await klien.post(f"/api/makloon-orders/{mko['id']}/receive", headers=h, json={
        "step_seq": 1, "actual_output_qty": qty, "output_warehouse_id": d["wh"], "rolls": [{"length": qty, "lot": uid("lot")}], **lain})


async def _putus(klien, h, mko, aksi="approve", **isi):
    return await klien.post(f"/api/makloon-orders/{mko['id']}/{aksi}", headers=h, json={"notes": "uji", **isi})


async def _mitra(klien, h, mko, w):
    return await klien.post(f"/api/makloon-orders/{mko['id']}/steps/1/partner", headers=h, json={"makloon_id": w["mitra"], "contract_id": w["k"]})


async def _dicadangkan(db, d):
    return await db.material_reservations.count_documents({"product_id": d["m"], "ref_type": "makloon_order", "status": "active"}) > 0


# ═══ 1. Order dari Wizard ═══════════════════════════════════════════════════════════════════════════════════════════
async def test_order_wizard_di_atas_batas_menunggu(klien, kepala_admin, db, d, orang):  # noqa: F811
    mko = await _wizard(klien, kepala_admin, await _isi(db, d, await warna(db, d, tarif=9500), 3000))
    assert (mko["approval_status"], mko["approval_request"]["amount"], mko["approval_amount"]) == ("pending", 88.5 * JT, 0)
    assert not await _dicadangkan(db, d)
    r = await _kirim(klien, kepala_admin, d, mko)
    assert r.status_code == 409 and mko["mko_number"] in r.json()["detail"] and "Penyetuju Satu" in r.json()["detail"], r.text
    assert "Rp" not in r.json()["detail"]
    rinci = (await klien.get(f"/api/makloon-orders/{mko['id']}", headers=kepala_admin)).json()
    assert rinci["approval"]["amount"] == 88.5 * JT and "Penyetuju Satu" in rinci["approval"]["waiting_for"]
    # Satu antrean dengan PR: muncul di papan dan di "perlu tindakan" penyetujunya.
    papan = (await klien.get("/api/approvals/my-queue", headers=orang["h_a"])).json()
    baris, = [x for x in papan["items"] if x["id"] == mko["id"]]
    assert (baris["stage"], baris["doc_type"], baris["amount"]) == ("purchase_request", "makloon_order", 88.5 * JT)
    r = await _putus(klien, orang["h_x"], mko)
    assert r.status_code == 403, r.text
    r = await _putus(klien, orang["h_a"], mko)
    assert r.status_code == 200, r.text
    kini = await _lihat(db, mko)
    assert (kini["approval_status"], kini["approval_amount"], kini["approval_request"]["decided_by"]) == ("approved", 88.5 * JT, orang["a"]["name"])
    assert "saga_lock" not in kini and await _dicadangkan(db, d)
    jejak = await db.approval_matrix_log.find({"doc_id": mko["id"]}, {"_id": 0}).to_list(None)
    assert [(x["outcome"], x["amount"]) for x in jejak] == [("disetujui", 88.5 * JT)]
    assert (await _putus(klien, orang["h_a2"], mko)).status_code == 409
    r = await _kirim(klien, kepala_admin, d, mko)
    assert r.status_code == 200, r.text


async def test_order_wizard_di_bawah_batas_langsung_jalan(klien, kepala_admin, db, d):
    mko = await _wizard(klien, kepala_admin, await _isi(db, d, await warna(db, d, tarif=9500), 1000))
    assert not mko.get("approval_status") and mko["approval_amount"] == 29.5 * JT and await _dicadangkan(db, d)
    assert (await _kirim(klien, kepala_admin, d, mko)).status_code == 200
    r = await _terima(klien, kepala_admin, d, mko, 1000)
    assert r.status_code == 200, r.text


async def test_order_wizard_ditolak_dibatalkan(klien, kepala_admin, db, d, orang):  # noqa: F811
    mko = await _wizard(klien, kepala_admin, await _isi(db, d, await warna(db, d, tarif=9500), 3000))
    assert (await _putus(klien, orang["h_a"], mko, "reject", notes="")).status_code == 400   # alasan wajib
    r = await _putus(klien, orang["h_a"], mko, "reject", notes="terlalu banyak")
    assert r.status_code == 200, r.text
    kini = await _lihat(db, mko)
    assert (kini["status"], kini["approval_status"]) == ("cancelled", "rejected") and "terlalu banyak" in kini["cancel_reason"]
    assert (await _putus(klien, orang["h_a"], mko)).status_code == 409


async def test_penolakan_yang_terputus_tetap_tercatat_ditolak(klien, kepala_admin, db, d, orang, monkeypatch):  # noqa: F811
    """G7-T — server mati sebelum batalnya tertulis: ordernya masih menunggu dan bisa ditolak lagi. Mati sesudahnya: putusan dan
    alasannya sudah tersimpan bersama statusnya, dan sisanya diteruskan."""
    from services import makloon_order_service as mos, makloon_persetujuan as mpj, material_reservation_service as mres, niat, pegangan
    mko = await _wizard(klien, kepala_admin, await _isi(db, d, await warna(db, d, tarif=9500), 3000))

    class Mati(BaseException):
        pass

    async def mati(*_a, **_k):
        raise Mati()

    async def mati_di(modul, nama):
        with monkeypatch.context() as m, pytest.raises(Mati), pegangan.lingkup():
            m.setattr(modul, nama, mati)
            await mpj.tolak(mko["id"], orang["a"], "terlalu banyak")
        lalu = (datetime.now(timezone.utc) - timedelta(minutes=11)).isoformat()
        await db.makloon_orders.update_one({"id": mko["id"]}, {"$set": {"saga_lock.started_at": lalu}})
        setengah = await _lihat(db, mko)
        await niat.sapu()
        return setengah, await _lihat(db, mko)
    setengah, kini = await mati_di(mos.pintu_status, "tulis")
    assert setengah["saga_lock"]["action"] == "mko_cancel"
    assert (kini["status"] != "cancelled", kini["approval_status"], "saga_lock" in kini) == (True, "pending", False)
    setengah, kini = await mati_di(mres, "release")
    assert setengah["saga_lock"]["action"] == "mko_batal"
    for x in (setengah, kini):
        assert (x["status"], x["approval_status"], x["approval_request"]["decided_by"]) == ("cancelled", "rejected", orang["a"]["name"])
        assert "terlalu banyak" in x["cancel_reason"]
    assert "saga_lock" not in kini


async def test_pembuat_tidak_menyetujui_ordernya_sendiri(klien, db, d, orang):  # noqa: F811
    from services import makloon_order_service as mos
    from services import makloon_persetujuan as mpj
    isi = await _isi(db, d, await warna(db, d, tarif=9500), 3000)
    mko = await mos.create_makloon_order(isi, entity_id=KSC, actor_name=orang["a"]["name"], penilai=mpj.penilai_wizard(orang["a"]))
    r = await _putus(klien, orang["h_a"], mko)
    assert r.status_code == 403, r.text
    assert (await _putus(klien, orang["h_a2"], mko)).status_code == 200


async def test_dua_jenjang(klien, kepala_admin, db, d, orang):  # noqa: F811
    await _aturan("purchase_requisition", (50 * JT, [orang["satu"]]), (80 * JT, [orang["dua"]]))
    mko = await _wizard(klien, kepala_admin, await _isi(db, d, await warna(db, d, tarif=9500), 3000))
    assert (await _putus(klien, orang["h_b"], mko)).status_code == 403
    r = await _putus(klien, orang["h_a"], mko)
    assert r.status_code == 200 and r.json()["approval_status"] == "pending", r.text
    r = await _kirim(klien, kepala_admin, d, mko)
    assert r.status_code == 409 and "Penyetuju Dua" in r.json()["detail"], r.text
    r = await _putus(klien, orang["h_b"], mko)
    assert r.status_code == 200 and r.json()["approval_status"] == "approved", r.text


async def test_beli_dan_proses_membuat_po_bahan_sesudah_disetujui(klien, kepala_admin, db, d, orang, caplog):  # noqa: F811
    sup = uid("sup")
    await db.suppliers.insert_one({"id": sup, "name": "Pemasok Bahan", "entity_id": KSC, "status": "active", "kind": "goods"})
    await db.products.update_one({"id": d["m"]}, {"$set": {"grade": "A"}})
    isi = await _isi(db, d, await warna(db, d, tarif=9500), 3000, mode="buy_process", supplier_id=sup, supplier_name="Pemasok Bahan", material_price=21000)
    mko = await _wizard(klien, kepala_admin, isi)
    assert mko["approval_request"]["amount"] == 91.5 * JT and not mko["po_id"]
    assert await db.purchase_orders.count_documents({"supplier_id": sup}) == 0
    r = await _putus(klien, orang["h_a"], mko)
    assert r.status_code == 200, r.text
    kini, po = await _lihat(db, mko), await db.purchase_orders.find_one({"supplier_id": sup}, {"_id": 0})
    assert po, caplog.text
    assert (kini["po_id"], kini["po_number"], po["items"][0]["quantity"], po["items"][0]["price"]) == (po["id"], po["po_number"], 3000, 21000)
    assert (po["items"][0]["expected_grade"], po["items"][0]["expected_grade_source"]) == ("A", "derived_product")


async def test_persetujuan_yang_terputus_diteruskan_tanpa_po_ganda(klien, kepala_admin, db, d, orang, monkeypatch):  # noqa: F811
    from services import makloon_order_service as mos
    from services import makloon_persetujuan as mpj
    sup = uid("sup")
    await db.suppliers.insert_one({"id": sup, "name": "Pemasok Bahan", "entity_id": KSC, "status": "active", "kind": "goods"})
    await db.products.update_one({"id": d["m"]}, {"$set": {"grade": "A"}})
    isi = await _isi(db, d, await warna(db, d, tarif=9500), 3000, mode="buy_process", supplier_id=sup, supplier_name="Pemasok Bahan", material_price=21000)
    mko, asli = await _wizard(klien, kepala_admin, isi), mos.po_bahan_tertunda

    class Mati(BaseException):
        pass

    async def mati(*a, **k):
        await asli(*a, **k)
        raise Mati()
    monkeypatch.setattr(mos, "po_bahan_tertunda", mati)
    with pytest.raises(BaseException):
        await mpj.setujui(mko["id"], orang["a"], "")
    monkeypatch.setattr(mos, "po_bahan_tertunda", asli)
    setengah = await _lihat(db, mko)
    assert setengah["saga_lock"]["action"] == "mko_setujui" and setengah["approval_status"] == "pending"
    lalu = (datetime.now(timezone.utc) - timedelta(minutes=11)).isoformat()   # kunci yang masih hidup tidak diambil alih
    await db.makloon_orders.update_one({"id": mko["id"]}, {"$set": {"saga_lock.started_at": lalu}})
    kini = await mpj.lanjutkan_setujui(await _lihat(db, mko), orang["a"])
    assert kini["approval_status"] == "approved" and kini["po_id"] and "saga_lock" not in kini
    assert await db.purchase_orders.count_documents({"supplier_id": sup}) == 1


# ═══ 2. Mitra dan ongkos yang diisi sesudah order lahir ═════════════════════════════════════════════════════════════
async def test_mitra_yang_diisi_belakangan_dinilai_ulang(klien, kepala_admin, db, d, orang):  # noqa: F811
    w = await warna(db, d, tarif=9500)
    mko = await _wizard(klien, kepala_admin, await _isi(db, d, w, 2000, mitra=False))
    assert not mko.get("approval_status") and mko["approval_amount"] == 40 * JT
    r = await _mitra(klien, kepala_admin, mko, w)
    assert r.status_code == 200, r.text
    kini = await _lihat(db, mko)
    assert (kini["approval_status"], kini["approval_request"]["kind"], kini["approval_request"]["amount"]) == ("pending", "mitra", 59 * JT)
    assert kini["steps"][0]["makloon_id"] == w["mitra"] and kini["status"] == mko["status"]
    assert (await _kirim(klien, kepala_admin, d, mko)).status_code == 409
    r = await _putus(klien, orang["h_a"], mko, "reject", notes="cari yang lebih murah")
    assert r.status_code == 200 and "Mitra dan ongkos" in r.json()["pesan"], r.text
    kini = await _lihat(db, mko)
    assert (kini["approval_status"], kini["steps"][0]["makloon_id"], kini["steps"][0]["tariff"], kini["planned_service_cost"]) == ("", "", 0, 0)
    assert kini["status"] == mko["status"] and "cari yang lebih murah" in kini["timeline"][-1]["note"]
    # Mitra yang lebih murah tidak melewati batas: langsung jalan.
    murah = {**w, "k": uid("ctr"), "mitra": d["b"]}
    lama = await db.supplier_contracts.find_one({"id": w["k"]}, {"_id": 0})
    await db.supplier_contracts.insert_one({**lama, "id": murah["k"], "contract_number": "KSC/SCT-MURAH", "partner_id": d["b"], "tariff_rate": 4000})
    assert (await _mitra(klien, kepala_admin, mko, murah)).status_code == 200
    assert not (await _lihat(db, mko))["approval_status"]
    assert (await _kirim(klien, kepala_admin, d, mko)).status_code == 200


async def test_mitra_disetujui_lalu_order_jalan(klien, kepala_admin, db, d, orang):  # noqa: F811
    w = await warna(db, d, tarif=9500)
    mko = await _wizard(klien, kepala_admin, await _isi(db, d, w, 2000, mitra=False))
    await _mitra(klien, kepala_admin, mko, w)
    r = await _putus(klien, orang["h_a"], mko)
    assert r.status_code == 200, r.text
    kini = await _lihat(db, mko)
    assert (kini["approval_status"], kini["approval_amount"], kini["steps"][0]["tariff"]) == ("approved", 59 * JT, 19 * JT)
    assert (await _kirim(klien, kepala_admin, d, mko)).status_code == 200


async def test_order_baru_yang_mitranya_diganti_ke_bawah_batas_langsung_berlaku(klien, kepala_admin, db, d):
    w = await warna(db, d, tarif=9500)
    mko = await _wizard(klien, kepala_admin, await _isi(db, d, w, 2000))
    assert mko["approval_status"] == "pending"
    lama = await db.supplier_contracts.find_one({"id": w["k"]}, {"_id": 0})
    murah = {**w, "k": uid("ctr"), "mitra": d["b"]}
    await db.supplier_contracts.insert_one({**lama, "id": murah["k"], "contract_number": "KSC/SCT-MURAH", "partner_id": d["b"], "tariff_rate": 4000})
    r = await _mitra(klien, kepala_admin, mko, murah)
    assert r.status_code == 200 and r.json()["approval_status"] == "", r.text
    assert await _dicadangkan(db, d) and (await _kirim(klien, kepala_admin, d, mko)).status_code == 200


async def test_ongkos_yang_diketik_saat_terima(klien, kepala_admin, db, d, orang):  # noqa: F811
    """Rp48 jt saat lahir; ongkos Rp8 jt diketik Rp15 jt → Rp55 jt. Kain tidak bergerak sebelum disetujui."""
    mko = await _wizard(klien, kepala_admin, await _isi(db, d, await warna(db, d, tarif=4000), 2000))
    assert (await _kirim(klien, kepala_admin, d, mko)).status_code == 200
    r = await _terima(klien, kepala_admin, d, mko, 2000, tariff=15 * JT)
    assert r.status_code == 409 and "Penyetuju Satu" in r.json()["detail"], r.text
    kini = await _lihat(db, mko)
    assert (kini["approval_status"], kini["approval_request"]["kind"], kini["approval_request"]["amount"]) == ("pending", "ongkos", 55 * JT)
    assert kini["steps"][0]["status"] == "issued" and "saga_lock" not in kini
    assert await db.vendor_bills.count_documents({"makloon_order_id": mko["id"]}) == 0
    # Ditolak: ongkos ketikan tidak dipakai dan order tetap bisa diterima dengan ongkos semula.
    assert (await _putus(klien, orang["h_a"], mko, "reject", notes="tidak sesuai kontrak")).status_code == 200
    r = await _terima(klien, kepala_admin, d, mko, 2000, tariff=15 * JT)
    assert r.status_code == 409, r.text
    # Salah ketik: diulang dengan nilai yang benar, pengajuannya ditarik sendiri.
    r = await _terima(klien, kepala_admin, d, mko, 2000)
    assert r.status_code == 200, r.text
    kini = await _lihat(db, mko)
    assert (kini["approval_status"], kini["approval_request"]["decision"], kini["steps"][0]["status"]) == ("", "ditarik", "received")


@pytest.mark.parametrize("ongkos, kode", [(15 * JT, 200), (60 * JT, 409)])
async def test_order_lama_berjalan_yang_bahannya_tanpa_harga(klien, kepala_admin, db, d, orang, ongkos, kode):  # noqa: F811
    """Order yang lahir sebelum aturan ini dan bahannya sudah di mitra tidak berhenti karena harga bahannya kosong; ongkosnya
    tetap dinilai."""
    mko = await _wizard(klien, kepala_admin, await _isi(db, d, await warna(db, d, tarif=4000), 2000))
    assert (await _kirim(klien, kepala_admin, d, mko)).status_code == 200
    await db.products.update_one({"id": d["m"]}, {"$set": {"harga_pokok": 0}})
    await db.inventory_rolls.update_many({"product_id": d["m"]}, {"$set": {"unit_cost": 0}})
    invalidate_wac_cache()
    await db.makloon_orders.update_one({"id": mko["id"]}, {"$unset": {"material_est_price": "", "approval_amount": ""}})
    r = await _terima(klien, kepala_admin, d, mko, 2000, tariff=ongkos)
    assert r.status_code == kode, r.text
    assert ((await _lihat(db, mko)).get("approval_status") == "pending") is (kode == 409)


async def test_ongkos_yang_diketik_disetujui_lalu_diulang(klien, kepala_admin, db, d, orang):  # noqa: F811
    mko = await _wizard(klien, kepala_admin, await _isi(db, d, await warna(db, d, tarif=4000), 2000))
    assert (await _kirim(klien, kepala_admin, d, mko)).status_code == 200
    assert (await _terima(klien, kepala_admin, d, mko, 2000, tariff=15 * JT)).status_code == 409
    assert (await _putus(klien, orang["h_a"], mko)).status_code == 200
    r = await _terima(klien, kepala_admin, d, mko, 2000, tariff=30 * JT)   # lebih dari yang disetujui + 10%
    assert r.status_code == 409, r.text
    r = await _terima(klien, kepala_admin, d, mko, 2000, tariff=15 * JT)
    assert r.status_code == 200, r.text
    assert (await _lihat(db, mko))["steps"][0]["service_value"] == 15 * JT


async def test_ongkos_kontrak_yang_lebih_besar_dari_ketikan_wizard(klien, kepala_admin, db, d, orang):  # noqa: F811
    """Ongkos diketik Rp100/yard di Wizard, kontraknya Rp9.500: hasilnya nanti ditagih menurut kontrak, jadi dinilai menurut kontrak."""
    w = await warna(db, d, tarif=9500)
    isi = await _isi(db, d, w, 2000)
    isi["steps"][0].update(tariff_basis="yard", tariff_rate=100)
    mko = await _wizard(klien, kepala_admin, isi)
    assert mko["steps"][0]["tariff"] == 200_000 and not mko.get("approval_status")
    r = await _kirim(klien, kepala_admin, d, mko)
    assert r.status_code == 409 and "ongkos menurut kontrak" in r.json()["detail"], r.text
    kini = await _lihat(db, mko)
    assert (kini["approval_request"]["amount"], kini["steps"][0]["status"]) == (59 * JT, "pending")
    assert (await _putus(klien, orang["h_a"], mko)).status_code == 200
    assert (await _kirim(klien, kepala_admin, d, mko)).status_code == 200
    r = await _terima(klien, kepala_admin, d, mko, 2000)
    assert r.status_code == 200 and (await _lihat(db, mko))["steps"][0]["service_value"] == 19 * JT, r.text


async def test_tarif_kontrak_yang_naik_sesudah_bahan_dikirim(klien, kepala_admin, db, d, orang):  # noqa: F811
    w = await warna(db, d, tarif=4000)
    mko = await _wizard(klien, kepala_admin, await _isi(db, d, w, 2000))
    assert (await _kirim(klien, kepala_admin, d, mko)).status_code == 200
    await db.supplier_contracts.update_one({"id": w["k"]}, {"$set": {"tariff_rate": 9500}})
    r = await _terima(klien, kepala_admin, d, mko, 2000)
    assert r.status_code == 409 and "menunggu persetujuan" in r.json()["detail"], r.text
    assert (await _lihat(db, mko))["approval_request"]["amount"] == 59 * JT
    # Ditolak: barangnya sudah di mitra, jadi hasilnya diterima dengan ongkos yang disepakati.
    r = await _putus(klien, orang["h_a"], mko, "reject", notes="tetap harga lama")
    assert r.status_code == 200 and "ongkos yang disepakati" in r.json()["pesan"], r.text
    assert (await _terima(klien, kepala_admin, d, mko, 2000)).status_code == 409
    r = await _terima(klien, kepala_admin, d, mko, 2000, tariff=8 * JT)
    assert r.status_code == 200 and (await _lihat(db, mko))["steps"][0]["service_value"] == 8 * JT, r.text


async def test_hasil_yang_lebih_banyak_dari_rencana_dinilai_dengan_tarifnya(klien, kepala_admin, db, d, orang):  # noqa: F811
    """Ongkos Rp4.000/yard diketik di Wizard tanpa kontrak: hasil 2.600 yard ditagih Rp10,4 jt, bukan Rp8 jt."""
    isi = await _isi(db, d, await warna(db, d, tarif=4000), 2000)
    isi["steps"][0].update(makloon_id=d["b"], contract_id="", tariff_basis="yard", tariff_rate=4000)
    mko = await _wizard(klien, kepala_admin, isi)
    assert (await _kirim(klien, kepala_admin, d, mko)).status_code == 200
    r = await _terima(klien, kepala_admin, d, mko, 2600)
    assert r.status_code == 409 and "tarif dan hasilnya" in r.json()["detail"], r.text
    assert (await _lihat(db, mko))["approval_request"]["amount"] == 50.4 * JT
    assert (await _putus(klien, orang["h_a"], mko)).status_code == 200
    assert (await _terima(klien, kepala_admin, d, mko, 2600)).status_code == 200


async def test_bahan_yang_dikirim_melebihi_rencana(klien, kepala_admin, db, d, orang):  # noqa: F811
    w = await warna(db, d, tarif=4000)
    mko = await _wizard(klien, kepala_admin, await _isi(db, d, w, 2000))
    lebih = await roll_bahan(db, d, d["m"], 800, unit="yard", unit_cost=20_000.0)
    isi = {"roll_ids": [d["roll"], lebih], "deviation_reason": "lot terakhir"}
    r = await _kirim(klien, kepala_admin, d, mko, **isi)
    assert r.status_code == 409 and "bahan" in r.json()["detail"].lower() and "menunggu persetujuan" in r.json()["detail"], r.text
    kini = await _lihat(db, mko)
    assert (kini["approval_request"]["kind"], kini["steps"][0]["status"]) == ("jumlah_bahan", "pending")
    assert (await _putus(klien, orang["h_a"], mko)).status_code == 200
    r = await _kirim(klien, kepala_admin, d, mko, **isi)
    assert r.status_code == 200, r.text
    assert (await _lihat(db, mko))["steps"][0]["input_qty"] == 2800


# ═══ 3. Order dari PR dan pintu lain ════════════════════════════════════════════════════════════════════════════════
async def test_order_dari_pr_yang_ongkosnya_naik_menunggu_di_ordernya(klien, kepala_admin, db, d, orang):  # noqa: F811
    from test_GB_G1H_nilai_order_makloon import _lahirkan, _manual
    w = await warna(db, d, tarif=4000)
    d["roll"] = await roll_bahan(db, d, d["m"], 2000, unit="yard", unit_cost=20_000.0)
    pr = await _manual(klien, kepala_admin, d, (w["v"], 2000), taksir=24000)
    r = await _lahirkan(klien, kepala_admin, pr["id"])
    assert r.status_code == 200, r.text
    mko = await db.makloon_orders.find_one({"pr_id": pr["id"]}, {"_id": 0})
    assert not mko.get("approval_status")
    lama = await db.supplier_contracts.find_one({"id": w["k"]}, {"_id": 0})
    mahal = {**w, "k": uid("ctr"), "mitra": d["b"]}
    await db.supplier_contracts.insert_one({**lama, "id": mahal["k"], "contract_number": "KSC/SCT-MAHAL", "partner_id": d["b"], "tariff_rate": 9500})
    assert (await _mitra(klien, kepala_admin, mko, mahal)).status_code == 200
    kini = await _lihat(db, mko)
    assert (kini["approval_status"], kini["approval_request"]["amount"], kini["approval_request"]["from_amount"]) == ("pending", 59 * JT, 48 * JT)
    assert (await _kirim(klien, kepala_admin, d, mko)).status_code == 409
    assert (await _putus(klien, orang["h_a"], mko)).status_code == 200
    assert (await _kirim(klien, kepala_admin, d, mko)).status_code == 200


async def test_pintu_lain_ikut_ditahan(db, d, klien, kepala_admin):
    from fastapi import HTTPException

    from services import makloon_daftar_kirim as daftar
    mko = await _wizard(klien, kepala_admin, await _isi(db, d, await warna(db, d, tarif=9500), 3000))
    r = await klien.post(f"/api/makloon-orders/{mko['id']}/steps/1/issue-plan", headers=kepala_admin, json={"warehouse_id": d["wh"], "roll_ids": [d["roll"]]})
    assert r.status_code == 409 and "menunggu persetujuan" in r.text, r.text
    assert daftar and HTTPException


async def test_order_menunggu_bisa_dibatalkan_pembuatnya(klien, kepala_admin, db, d):
    mko = await _wizard(klien, kepala_admin, await _isi(db, d, await warna(db, d, tarif=9500), 3000))
    r = await klien.post(f"/api/makloon-orders/{mko['id']}/cancel", headers=kepala_admin, json={"reason": "salah barang"})
    assert r.status_code == 200, r.text
    kini = await _lihat(db, mko)
    assert (kini["status"], kini["approval_status"]) == ("cancelled", "")


async def test_bahan_tanpa_harga_menunjuk_barangnya(klien, kepala_admin, db, d):
    w = await warna(db, d, tarif=9500)
    isi = await _isi(db, d, w, 1000, harga=0)
    await db.products.update_one({"id": d["m"]}, {"$unset": {"harga_pokok": ""}})
    r = await klien.post("/api/makloon-orders", headers=kepala_admin, json=isi)
    assert r.status_code == 400, r.text
    galat = r.json()["detail"]
    assert galat["code"] == "HPP_KOSONG" and galat["bahan"][0]["product_id"] == d["m"] and galat["bahan"][0]["name"] in galat["message"]
    await db.products.update_one({"id": d["m"]}, {"$set": {"hpp_perkiraan": 18000}})
    assert (await _wizard(klien, kepala_admin, isi))["approval_amount"] == 27.5 * JT
