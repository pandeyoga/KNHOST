"""G1-H (tinjauan 6) — order makloon tidak lahir dari persetujuan yang tidak mencakup nilainya (bahan + jasa).

Dulu PR yang dibuat sebelum rutenya ada dinilai dari jasanya saja (Rp28,5 jt, langsung disetujui), lalu satu orang yang sama
melahirkan order bernilai Rp86,8 jt. PR manual bertaksiran Rp100/yard juga lolos.

Dunia uji: bahan Rp20.000/yard dan jasa Rp9.500/yard, 1 yard bahan = 1 yard jadi. 3.000 yard = Rp88,5 jt; batas persetujuan PR Rp50 jt."""
import pytest

from pembantu_g1h import KSC, buat_dunia, pesanan, realisasi, spk_pesanan, uid, warna
from test_GB_G1H_persetujuan import JT, _aturan, _putus, _tiruan, orang  # noqa: F401

pytestmark = pytest.mark.anyio


@pytest.fixture
async def d(db):
    return await buat_dunia(db, harga_bahan=20000)


@pytest.fixture(autouse=True)
async def _batas(orang):  # noqa: F811
    await _aturan("purchase_requisition", (50 * JT, [orang["satu"]]))


async def _pr_db(db, pr_id):
    return await db.purchase_requisitions.find_one({"id": pr_id}, {"_id": 0})


async def _manual(klien, h, d, *baris, taksir=100):
    """PR manual jalur makloon bertaksiran asal; nilainya jauh di bawah batas sehingga langsung disetujui."""
    r = await klien.post("/api/purchase-requisitions", headers=h, json={
        "entity_id": KSC, "source": "manual", "warehouse_id": d["wh"], "reason": "stok", "submit_now": True,
        "items": [{"product_id": v, "quantity": q, "unit": "yard", "est_price": taksir, "fulfillment_mode": "makloon"} for v, q in baris]})
    assert r.status_code == 200, r.text
    return r.json()


async def _lahirkan(klien, h, pr_id, baris=1, isi=None):
    return await klien.post(f"/api/purchase-requisitions/{pr_id}/realize-makloon", headers=h, json={"line_no": baris, "payload": isi or {}})


async def _jumlah_order(db, pr_id):
    return await db.makloon_orders.count_documents({"pr_id": pr_id})


async def _pr_jasa_saja(db, d, *, qty=3000):
    """Pesanan khusus yang PR-nya sudah lahir dan disetujui dengan nilai jasa saja (sebelum rutenya ada)."""
    from services import special_order_fulfillment as ful
    od = await pesanan(db, d, await warna(db, d, tarif=9500), qty=qty, harga=40000)
    pr = await ful.ensure_pr(od, (await ful.needs(od))[0], "makloon", {"name": "Uji"}, d["wh"], est_price=9500)
    assert pr["status"] == "approved" and pr["total_est_amount"] == 9500 * qty
    return od, pr


# ═══ 1. Pesanan khusus ═══════════════════════════════════════════════════════════════════════════════════════════════
async def test_pr_bernilai_jasa_saja_kembali_menunggu_persetujuan(klien, db, d, orang):  # noqa: F811
    od, pr = await _pr_jasa_saja(db, d)
    r = await realisasi(klien, orang["h_x"], od, d)
    assert r.status_code == 403, r.text
    assert pr["number"] in r.json()["detail"] and "Penyetuju Satu" in r.json()["detail"]
    assert "Rp" not in r.json()["detail"]   # pelakunya tidak boleh melihat biaya pesanan
    assert await spk_pesanan(db, od) == []
    kini = await _pr_db(db, pr["id"])
    assert (kini["status"], kini["approval_status"], kini["approval_required"], kini["approved_by"]) == ("pending_approval", "pending", True, None)
    assert kini["total_est_amount"] == pytest.approx(88.5 * JT, abs=100) and kini["items"][0]["est_price"] == 29500
    assert kini["total_est_amount"] == kini["items"][0]["subtotal"] and "saga_lock" not in kini
    assert any("Rp 28.500.000" in e.get("label", "") and "Rp 88.500.000" in e["label"] for e in kini["timeline"])
    # Orang yang berhak menyetujuinya; sesudah itu realisasi jalan tanpa diminta lagi.
    assert (await _putus(klien, orang["h_a"], pr["id"])).status_code == 200
    r = await realisasi(klien, orang["h_x"], od, d)
    assert r.status_code == 200, r.text
    mko, = await spk_pesanan(db, od)
    assert mko["material_qty"] == 3000 and mko["approval_amount"] == pytest.approx(88.5 * JT, abs=1)
    kini = await _pr_db(db, pr["id"])
    assert kini["status"] == "converted" and kini["items"][0]["realizations"][0]["est_value"] == pytest.approx(88.5 * JT, abs=1)


async def test_yang_berhak_menyetujui_langsung_dari_realisasi(klien, db, d, orang):  # noqa: F811
    od, pr = await _pr_jasa_saja(db, d)
    r = await realisasi(klien, orang["h_a"], od, d)
    assert r.status_code == 200, r.text
    jejak = await db.approval_matrix_log.find({"doc_id": pr["id"], "outcome": "disetujui"}, {"_id": 0}).to_list(None)
    assert [(x["actor_id"], x["amount"]) for x in jejak] == [(orang["a"]["id"], pytest.approx(88.5 * JT, abs=100))]
    assert len(await spk_pesanan(db, od)) == 1


async def test_nilai_dalam_batas_jalan_terus(klien, db, d, orang):  # noqa: F811
    """1.000 yard = Rp29,5 jt: di bawah batas, tidak ada yang perlu menyetujui walau taksirannya keliru."""
    od, pr = await _pr_jasa_saja(db, d, qty=1000)
    r = await realisasi(klien, orang["h_x"], od, d)
    assert r.status_code == 200, r.text
    assert (await _pr_db(db, pr["id"]))["status"] == "converted" and len(await spk_pesanan(db, od)) == 1


async def test_realisasi_otomatis_tidak_melahirkan_order(db, d, orang):  # noqa: F811
    from services import special_order_fulfillment as ful
    od, pr = await _pr_jasa_saja(db, d)
    with pytest.raises(ful.FulfillmentError) as galat:
        await ful.realize_all(od, {"id": orang["x"]["id"], "name": "x", "role": orang["luar"], "email": "x@uji.id"}, d["wh"])
    assert pr["number"] in str(galat.value) and await spk_pesanan(db, od) == []
    assert (await _pr_db(db, pr["id"]))["status"] == "pending_approval"


# ═══ 2. PR manual dan halaman Permintaan Pembelian ═══════════════════════════════════════════════════════════════════
async def test_pr_manual_bertaksiran_asal(klien, kepala_admin, db, d, orang):  # noqa: F811
    """Berlaku untuk semua orang, Admin pun: pembuatnya tidak bisa melahirkan ordernya sebelum orang lain menyetujui."""
    w = await warna(db, d, tarif=9500)
    pr = await _manual(klien, kepala_admin, d, (w["v"], 3000))
    assert pr["status"] == "approved" and pr["total_est_amount"] == 300000
    r = await _lahirkan(klien, kepala_admin, pr["id"])
    assert r.status_code == 400, r.text
    pesan = r.json()["detail"]
    assert pr["number"] in pesan and "Rp 88.500.000" in pesan and "Penyetuju Satu" in pesan
    assert await _jumlah_order(db, pr["id"]) == 0
    kini = await _pr_db(db, pr["id"])
    assert kini["status"] == "pending_approval" and "saga_lock" not in kini
    assert await db.material_reservations.count_documents({"ref_id": pr["id"], "status": "active"}) == 0
    assert (await _putus(klien, orang["h_a"], pr["id"])).status_code == 200
    r = await _lahirkan(klien, kepala_admin, pr["id"])
    assert r.status_code == 200 and await _jumlah_order(db, pr["id"]) == 1, r.text


async def test_isian_wizard_yang_diubah_ikut_dinilai(klien, kepala_admin, db, d, orang):  # noqa: F811
    """Yang dinilai isian yang dikirim: jumlah bahannya dilipatgandakan di Wizard sesudah PR-nya disetujui."""
    w = await warna(db, d, tarif=9500)
    pr = await _manual(klien, kepala_admin, d, (w["v"], 1000), taksir=29500)
    isi = (await klien.get(f"/api/purchase-requisitions/{pr['id']}/makloon-prefill", headers=kepala_admin, params={"line_no": 1})).json()["payload"]
    isi = {**isi, "material_qty": 3000, "steps": [{**isi["steps"][0], "input_qty": 3000}]}
    r = await _lahirkan(klien, kepala_admin, pr["id"], isi=isi)
    assert r.status_code == 400 and "persetujuan" in r.json()["detail"], r.text
    assert await _jumlah_order(db, pr["id"]) == 0
    kini = await _pr_db(db, pr["id"])
    assert kini["status"] == "pending_approval" and kini["total_est_amount"] == pytest.approx(88.5 * JT, abs=100)
    assert (await _putus(klien, orang["h_a"], pr["id"])).status_code == 200
    r = await _lahirkan(klien, kepala_admin, pr["id"], isi=isi)   # isian yang sama tidak meminta persetujuan dua kali
    assert r.status_code == 200, r.text


async def test_dipecah_menjadi_beberapa_order(klien, kepala_admin, db, d, orang):  # noqa: F811
    """Dua order @Rp44,25 jt dari satu baris: yang kedua dinilai bersama yang pertama."""
    w = await warna(db, d, tarif=9500)
    pr = await _manual(klien, kepala_admin, d, (w["v"], 3000))
    isi = (await klien.get(f"/api/purchase-requisitions/{pr['id']}/makloon-prefill", headers=kepala_admin, params={"line_no": 1})).json()["payload"]
    separuh = {**isi, "material_qty": 1500, "steps": [{**isi["steps"][0], "input_qty": 1500}]}
    r = await _lahirkan(klien, kepala_admin, pr["id"], isi=separuh)
    assert r.status_code == 200 and r.json()["covered_qty"] == 1500, r.text
    r = await _lahirkan(klien, kepala_admin, pr["id"], isi=separuh)
    assert r.status_code == 400 and "Rp 88.500.000" in r.json()["detail"], r.text
    assert await _jumlah_order(db, pr["id"]) == 1 and (await _pr_db(db, pr["id"]))["status"] == "pending_approval"
    assert (await _putus(klien, orang["h_a"], pr["id"])).status_code == 200
    r = await _lahirkan(klien, kepala_admin, pr["id"], isi=separuh)
    assert r.status_code == 200 and (await _pr_db(db, pr["id"]))["status"] == "converted", r.text


async def test_pr_pecahan_dinilai_sekeluarga(klien, kepala_admin, db, d, orang):  # noqa: F811
    """Dua barang @Rp44,25 jt; satu dipisah ke PR sendiri. Yang lahir terakhir membawa nilai keduanya."""
    from services import pr_pisah_service
    w1, w2 = await warna(db, d, tarif=9500), await warna(db, d, tarif=9500)
    pr = await _manual(klien, kepala_admin, d, (w1["v"], 1500), (w2["v"], 1500))
    lain = await pr_pisah_service.pisahkan(await _pr_db(db, pr["id"]), [2], {}, actor_name="Uji", alasan="dipisah")
    assert lain["status"] == "approved"
    r = await _lahirkan(klien, kepala_admin, pr["id"])
    assert r.status_code == 200, r.text
    r = await _lahirkan(klien, kepala_admin, lain["id"])
    assert r.status_code == 400 and lain["number"] in r.json()["detail"], r.text
    kini = await _pr_db(db, lain["id"])
    assert kini["status"] == "pending_approval" and kini["approval_amount"] == pytest.approx(88.5 * JT, abs=200)
    assert kini["total_est_amount"] == pytest.approx(44.25 * JT, abs=100)
    assert (await _putus(klien, orang["h_a"], lain["id"])).status_code == 200
    assert (await _lahirkan(klien, kepala_admin, lain["id"])).status_code == 200


async def test_jumlah_dinaikkan_sesudah_disetujui(klien, kepala_admin, db, d):
    """Taksiran asal membuat kenaikan jumlah tampak kecil (Rp300.000); ordernya tetap dinilai sebenarnya."""
    w = await warna(db, d, tarif=9500)
    pr = await _manual(klien, kepala_admin, d, (w["v"], 1000))
    r = await klien.patch(f"/api/purchase-requisitions/{pr['id']}/lines/1", headers=kepala_admin, json={"quantity": 3000, "reason": "pesanan bertambah"})
    assert r.status_code == 200 and (await _pr_db(db, pr["id"]))["status"] == "approved", r.text
    r = await _lahirkan(klien, kepala_admin, pr["id"])
    assert r.status_code == 400 and await _jumlah_order(db, pr["id"]) == 0, r.text


# ═══ 3. Yang sudah disetujui ════════════════════════════════════════════════════════════════════════════════════════
@pytest.mark.parametrize("harga, lahir", [(20000, True), (21500, True), (24500, False)])
async def test_biaya_bahan_bergeser_sesudah_disetujui(klien, kepala_admin, db, d, orang, harga, lahir):  # noqa: F811
    """Naik sampai batas penyimpangan harga PT (bawaan 10 %) di jenjang yang sama: jalan terus. Lebih dari itu: disetujui ulang."""
    from services import costing_service as cost
    w = await warna(db, d, tarif=9500)
    pr = await _manual(klien, kepala_admin, d, (w["v"], 3000), taksir=29500)
    assert pr["status"] == "pending_approval" and (await _putus(klien, orang["h_a"], pr["id"])).status_code == 200
    await db.products.update_one({"id": d["m"]}, {"$set": {"harga_pokok": harga}})
    getattr(cost, "invalidate_wac_cache", lambda *_a: None)()
    r = await _lahirkan(klien, kepala_admin, pr["id"])
    assert (r.status_code == 200) is lahir, r.text
    assert (await _pr_db(db, pr["id"]))["status"] == ("converted" if lahir else "pending_approval")


async def test_jenjang_yang_belum_diberikan(klien, kepala_admin, db, d, orang):  # noqa: F811
    """Disetujui jenjang 1 pada Rp84 jt; nilai sebenarnya Rp88,5 jt masuk jenjang 2 → kedua jenjang dijalankan dari awal."""
    await _aturan("purchase_requisition", (50 * JT, [orang["satu"]]), (85 * JT, [orang["dua"]]))
    w = await warna(db, d, tarif=9500)
    pr = await _manual(klien, kepala_admin, d, (w["v"], 3000), taksir=28000)
    assert (await _putus(klien, orang["h_a"], pr["id"])).json()["status"] == "approved"
    r = await _lahirkan(klien, kepala_admin, pr["id"])
    assert r.status_code == 400 and await _jumlah_order(db, pr["id"]) == 0, r.text
    kini = await _pr_db(db, pr["id"])
    assert [(x["level"], x["status"]) for x in kini["approval_chain"]] == [(1, "pending"), (2, "pending")] and kini["approval_level_current"] == 1
    assert (await _putus(klien, orang["h_a"], pr["id"])).json()["status"] == "pending_approval"
    assert (await _lahirkan(klien, kepala_admin, pr["id"])).status_code == 400
    assert (await _putus(klien, orang["h_b"], pr["id"])).json()["status"] == "approved"
    assert (await _lahirkan(klien, kepala_admin, pr["id"])).status_code == 200


async def test_beli_bahan_lalu_proses_dinilai_dengan_harga_tertinggi(klien, kepala_admin, db, d):
    """Mode Beli + Proses: harga bahan yang diketik Rp1 tidak menurunkan nilai ordernya."""
    w = await warna(db, d, tarif=9500)
    pr = await _manual(klien, kepala_admin, d, (w["v"], 3000))
    isi = (await klien.get(f"/api/purchase-requisitions/{pr['id']}/makloon-prefill", headers=kepala_admin, params={"line_no": 1})).json()["payload"]
    sup = uid("sup")   # pemasoknya wajib sah sejak PO bahannya diperiksa sebelum ordernya lahir
    await db.suppliers.insert_one({"id": sup, "name": "Pemasok Bahan", "entity_id": KSC, "status": "active", "kind": "goods"})
    r = await _lahirkan(klien, kepala_admin, pr["id"], isi={**isi, "mode": "buy_process", "material_price": 1, "supplier_id": sup})
    assert r.status_code == 400 and "Rp 88.500.000" in r.json()["detail"], r.text
    assert await db.purchase_orders.count_documents({"items.product_id": d["m"]}) == 0


# ═══ 4. Data yang kurang ════════════════════════════════════════════════════════════════════════════════════════════
def _alamat(od, aksi=""):
    return f"/api/special-orders/{od['id']}/{aksi}"


async def _barang(klien, h, od):
    r = await klien.get(_alamat(od, "fulfillment"), headers=h)
    assert r.status_code == 200, r.text
    return r.json()["items"][0]


async def test_buat_pr_ditahan_selama_rutenya_belum_ada(klien, kepala_admin, db, d):
    od = await pesanan(db, d, await warna(db, d, tarif=9500), qty=3000, harga=40000)
    rute = await db.product_routes.find({"template_id": d["tpl"]}).to_list(None)
    await db.product_routes.delete_many({"template_id": d["tpl"]})
    n = await _barang(klien, kepala_admin, od)
    assert (n["status"], n["tawarkan_rute"], n["can_create_pr"]) == ("needs_data", True, False)
    r = await klien.post(_alamat(od, "create-pr"), headers=kepala_admin, json={"item_key": n["key"], "submit_now": True})
    assert r.status_code == 400 and "rute makloon" in r.json()["detail"], r.text
    assert await db.purchase_requisitions.count_documents({"source_ref_id": od["id"]}) == 0
    segar = await db.special_orders.find_one({"id": od["id"]}, {"_id": 0})
    assert segar["status"] == "confirmed" and "saga_lock" not in segar
    await db.product_routes.insert_many(rute)
    n = await _barang(klien, kepala_admin, od)
    assert n["can_create_pr"] and not n["data_kurang"]
    r = await klien.post(_alamat(od, "create-pr"), headers=kepala_admin, json={"item_key": n["key"], "submit_now": True})
    assert r.status_code == 200, r.text
    pr = await db.purchase_requisitions.find_one({"source_ref_id": od["id"]}, {"_id": 0})
    assert pr["status"] == "pending_approval" and pr["total_est_amount"] == pytest.approx(88.5 * JT, abs=100)


async def test_harga_pokok_bahan_kosong_adalah_data_kurang(klien, kepala_admin, db):
    d = await buat_dunia(db, harga_bahan=0)
    w = await warna(db, d, tarif=9500)
    od = await pesanan(db, d, w, qty=3000, harga=40000)
    n = await _barang(klien, kepala_admin, od)
    assert n["status"] == "needs_data" and "Harga pokok bahan" in n["data_kurang"] and not n["tawarkan_rute"] and not n["can_create_pr"]
    for aksi, isi in (("create-pr", {"item_key": n["key"]}), (f"fulfillment/{n['key']}/realize", {"warehouse_id": d["wh"]})):
        r = await klien.post(_alamat(od, aksi), headers=kepala_admin, json=isi)
        assert r.status_code == 400 and "Harga pokok bahan" in r.json()["detail"], r.text
    assert await db.purchase_requisitions.count_documents({"source_ref_id": od["id"]}) == 0
    pr = await _manual(klien, kepala_admin, d, (w["v"], 3000))   # PR manual: ditolak, bukan dinilai nol
    r = await _lahirkan(klien, kepala_admin, pr["id"])
    assert r.status_code == 400 and "Harga pokok bahan" in r.json()["detail"], r.text
    kini = await _pr_db(db, pr["id"])
    assert await _jumlah_order(db, pr["id"]) == 0 and kini["status"] == "approved" and "saga_lock" not in kini


# ═══ 5. Kalimat dan tombol ══════════════════════════════════════════════════════════════════════════════════════════
async def test_pr_menyebut_siapa_yang_ditunggu(klien, db, d, orang):  # noqa: F811
    w = await warna(db, d, tarif=9500)
    pr = await _manual(klien, orang["h_a"], d, (w["v"], 3000), taksir=29500)

    async def putusan(siapa):
        r = await klien.get(f"/api/purchase-requisitions/{pr['id']}", headers=orang[siapa])
        assert r.status_code == 200, r.text
        return r.json().get("decision")
    for siapa, boleh in (("h_a2", True), ("h_b", False), ("h_x", False)):
        assert (await putusan(siapa))["can_approve"] is boleh, siapa
    assert "Penyetuju Satu" in (await putusan("h_x"))["waiting_for"] and (await putusan("h_x"))["can_reject"] is False
    assert (await _putus(klien, orang["h_a2"], pr["id"])).status_code == 200
    assert await putusan("h_a2") is None   # sudah diputus: tidak ada yang ditunggu


async def test_pesan_403_menyebut_nomor_dan_penyetujunya(klien, db, d, orang):  # noqa: F811
    from dependencies import DENIED_HEADER
    od, pr = await _pr_jasa_saja(db, d)
    r = await realisasi(klien, orang["h_x"], od, d)          # tidak punya izin menyetujui
    assert r.status_code == 403 and r.headers.get(DENIED_HEADER) == "purchase_requisition.approve", r.text
    assert pr["number"] in r.json()["detail"] and "Penyetuju Satu" in r.json()["detail"]
    r = await realisasi(klien, orang["h_b"], od, d)          # punya izin, tetapi bukan perannya
    assert r.status_code == 403 and pr["number"] in r.json()["detail"] and "Penyetuju Satu" in r.json()["detail"], r.text
    assert "(disamarkan)" in r.json()["detail"] and "Rp" not in r.json()["detail"]


async def test_galat_tombol_hilang_sesudah_dimuat_ulang(klien, db, d, orang):  # noqa: F811
    """Galat Realisasi milik orang yang menekan tombolnya; galat pengadaan otomatis tetap tampil sampai PR-nya berubah."""
    from services import special_order_fulfillment as ful
    od, pr = await _pr_jasa_saja(db, d)
    assert (await realisasi(klien, orang["h_x"], od, d)).status_code == 403
    n = await _barang(klien, orang["h_x"], od)
    assert (n["error"], n["status"]) == ("", "ready")
    assert (await db.special_orders.find_one({"id": od["id"]}, {"_id": 0}))["fulfillment"][n["key"]]["error"]   # jejaknya tetap
    with pytest.raises(ful.FulfillmentError):
        await ful.realize_all(od, {"id": orang["x"]["id"], "name": "x", "role": orang["luar"], "email": "x@uji.id"}, d["wh"])
    n = await _barang(klien, orang["h_x"], od)
    assert n["status"] == "error" and pr["number"] in n["error"] and "Rp" not in n["error"]
    assert (await _putus(klien, orang["h_a"], pr["id"])).status_code == 200
    assert (await _barang(klien, orang["h_x"], od))["error"] == ""
