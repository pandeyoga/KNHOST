"""G1-H (tinjauan 5) — persetujuan selalu menilai isi dokumen yang akhirnya dipakai, dan PR hanya punya satu pintu persetujuan.

Dulu harga pemenang ditulis ke PO sesudah PO itu dinilai, tombol Realisasi menyetujui PR tanpa izin dan jejak yang diwajibkan
halaman PR, dan jenjang kedua Aturan Persetujuan PR tidak pernah dijalankan."""
import pytest

from pembantu_g1h import KSC, pesanan, tanpa_rujukan_roll, uid
from pembantu_rqc import larik_bertapis
from test_GB_G1H_ganti_ke_beli import _kontrak_beli, d  # noqa: F401
from test_GB_G1H_jalur_biaya import _pemasok

pytestmark = pytest.mark.anyio
JT = 1_000_000


@pytest.fixture(autouse=True)
def _tiruan(monkeypatch):
    tanpa_rujukan_roll(monkeypatch)
    with larik_bertapis():
        yield


async def _aturan(jenis, *jenjang):
    """Aturan Persetujuan PT: tiap jenjang = (mulai nilai, peran atau None untuk semua pemegang akses)."""
    from services import approval_policy_service as aps
    await aps.replace_rows(jenis, KSC, [{"level": n, "label": f"Jenjang {n}", "tiers": [
        {"min_amount": 0, "max_amount": mulai, "roles": [], "any_holder": False},
        {"min_amount": mulai, "max_amount": None, "roles": peran or [], "any_holder": peran is None}]}
        for n, (mulai, peran) in enumerate(jenjang, start=1)], expected_version=None, reason="uji", actor={"name": "Uji"})


@pytest.fixture(scope="module")
async def orang(akun, sesi, db, peran_tanpa_acuan):
    """Dua penyetuju PR jenjang 1, satu jenjang 2, dan satu yang boleh merealisasi tetapi tidak boleh menyetujui PR."""
    izin = {"approval": ["view"], "purchase_requisition": ["view", "create", "update", "approve", "reject"], "order": ["view"],
            "od_fulfillment": ["view", "choose_route", "override_default", "realize"], "purchase_order": ["view", "approve", "reject"]}
    satu, dua = await peran_tanpa_acuan(izin, label="Penyetuju Satu"), await peran_tanpa_acuan(izin, label="Penyetuju Dua")
    luar = await peran_tanpa_acuan({**izin, "purchase_requisition": ["view", "create"]}, label="Pengadaan")
    out = {"satu": satu, "dua": dua, "luar": luar}
    for nama, peran in (("a", satu), ("a2", satu), ("b", dua), ("x", luar)):
        out[nama] = await akun(peran)
        out[f"h_{nama}"] = await sesi(out[nama])
    return out


async def _pesanan(db, d, *, qty=1500, harga=48000):
    """Pesanan khusus yang dimenangkan pemasok dengan harga `harga`; kontraknya sudah berakhir dan pemasok yang sama kini punya
    kontrak lain Rp10.000."""
    w = await _pemasok(db, d, harga=harga)
    od = await pesanan(db, d, w, qty=qty, harga=60000)
    await db.md_samples.update_one({"id": od["sample_ids"][0]}, {"$set": {"decision.partner_kind": "supplier"}})
    await db.supplier_contracts.update_one({"id": w["k"]}, {"$set": {"status": "ended"}})
    await _kontrak_beli(db, d, w["v"], 10000)
    return od, w


async def _realisasi(klien, h, od, d):
    return await klien.post(f"/api/special-orders/{od['id']}/fulfillment/{od['items'][0]['id']}/realize", headers=h, json={"warehouse_id": d["wh"]})


async def _pr(klien, h, d, *baris, kirim=True):
    r = await klien.post("/api/purchase-requisitions", headers=h, json={
        "entity_id": KSC, "source": "manual", "warehouse_id": d["wh"], "reason": "stok", "route_reason": "beli jadi", "submit_now": kirim,
        "items": [{"product_id": v, "quantity": q, "unit": "yard", "est_price": 50000, "fulfillment_mode": "purchase"} for v, q in baris]})
    assert r.status_code == 200, r.text
    return r.json()


async def _putus(klien, h, pr_id, aksi="approve"):
    return await klien.post(f"/api/purchase-requisitions/{pr_id}/{aksi}", headers=h, json={})


async def _po(db, od):
    return await db.purchase_orders.find_one({"special_order_id": od["id"]}, {"_id": 0})


async def _jejak(db, pr_id):
    """(putusan di jejak persetujuan, catatan audit) satu PR."""
    log = await db.approval_matrix_log.find({"doc_id": pr_id}, {"_id": 0}).to_list(None)
    aud = await db.audit_logs.find({"entity_id": pr_id, "action": {"$in": ["pr_approved", "pr_approved_level"]}}, {"_id": 0}).to_list(None)
    return [(x["level"], x["outcome"], x["actor_id"]) for x in log], sorted(x["action"] for x in aud)


# ═══ 1. PO dinilai dari isi akhirnya ═════════════════════════════════════════════════════════════════════════════════
async def test_po_dari_tombol_dinilai_dengan_harga_pemenang(klien, kepala_admin, db, d):  # noqa: F811
    await _aturan("purchase_requisition", (900 * JT, None))
    await _aturan("purchase_order", (25 * JT, ["manager"]))
    od, w = await _pesanan(db, d)
    r = await _realisasi(klien, kepala_admin, od, d)
    assert r.status_code == 200, r.text
    po = await _po(db, od)
    it = po["items"][0]
    assert (it["price"], it["subtotal"], it["contract_id"], it["price_source"]) == (48000, 72 * JT, w["k"], "special_order_contract")
    assert (po["status"], po["approval_status"], po["approval_required"], po["approval_reason"]) == ("waiting_approval", "pending", True, "amount_threshold")
    assert (po["total_amount"], po["approval_amount"], po["contract_ids"]) == (72 * JT, 72 * JT, [w["k"]])
    assert await db.wms_tasks.count_documents({"po_id": po["id"]}) == 0
    assert sum(e["event"] == "submitted_for_approval" for e in po["timeline"]) == 1


async def test_po_gabungan_dinilai_dengan_harga_pemenang(klien, kepala_admin, db, d):  # noqa: F811
    """Dua barang @Rp36 jt memakai pemenang yang sama: satu PO Rp72 jt."""
    from services import special_order_fulfillment as ful
    await _aturan("purchase_requisition", (900 * JT, None))
    await _aturan("purchase_order", (50 * JT, ["manager"]))
    od, w = await _pesanan(db, d, qty=750)
    w2, i2 = await _pemasok(db, d, harga=48000), uid("soi")
    await _kontrak_beli(db, d, w2["v"], 10000)
    await db.supplier_contracts.update_one({"id": w2["k"]}, {"$set": {"status": "ended"}})
    contoh = await db.md_samples.find_one({"id": od["sample_ids"][0]}, {"_id": 0})
    await db.md_samples.insert_one({**contoh, "id": uid("smp"), "special_order_item_id": i2,
                                    "decision": {**contoh["decision"], "contract_id": w2["k"], "product_id": w2["v"]}})
    await db.special_orders.update_one({"id": od["id"]}, {"$push": {"items": {**od["items"][0], "id": i2, "line_no": 2}}})
    await ful.realize_all(await db.special_orders.find_one({"id": od["id"]}, {"_id": 0}),
                          {"id": "user_admin_01", "name": "Admin", "role": "admin", "email": "a@uji.id"}, d["wh"])
    po = await _po(db, od)
    assert [i["price"] for i in po["items"]] == [48000, 48000] and po["total_amount"] == 72 * JT
    assert po["status"] == "waiting_approval" and await db.wms_tasks.count_documents({"po_id": po["id"]}) == 0


async def test_po_dari_pr_dan_rfq_menjalankan_dua_jenjang(klien, kepala_admin, db, d, orang):  # noqa: F811
    await _aturan("purchase_requisition", (900 * JT, None))
    await _aturan("purchase_order", (25 * JT, [orang["satu"]]), (50 * JT, [orang["dua"]]))
    w = await _pemasok(db, d, harga=48000)
    pr = await _pr(klien, kepala_admin, d, (w["v"], 1500))
    r = await klien.post("/api/purchase-requisitions/realize-many", headers=kepala_admin, json={"pr_refs": [{"pr_id": pr['id']}], "supplier_id": d["sup"], "warehouse_id": d["wh"]})
    assert r.status_code == 200, r.text
    dari_pr = r.json()["po"]
    from services import rfq_service
    dari_rfq = await rfq_service._create_po_from_lines(   # noqa: SLF001
        d["sup"], [{"product_id": w["v"], "sku": "X", "product_name": "Kain", "quantity": 1500, "unit": "yard", "price": 48000}], KSC,
        {"warehouse": await db.warehouses.find_one({"id": d["wh"]}, {"_id": 0}), "site_id": "", "site_name": ""}, {"id": "u", "name": "Uji"}, {"id": "rfq_x", "rfq_number": "RFQ-X"}, isi={"route_reason": "uji"})
    for po in (dari_pr, dari_rfq):
        assert (po["status"], [x["level"] for x in po["approval_chain"]], po["approval_level_current"], po["approval_levels_total"]) == ("waiting_approval", [1, 2], 1, 2)
        r = await klien.post(f"/api/purchase-orders/{po['id']}/approve", headers=orang["h_a"])
        assert r.status_code == 200 and r.json()["status"] == "waiting_approval", r.text
        r = await klien.post(f"/api/purchase-orders/{po['id']}/approve", headers=orang["h_b"])
        assert r.status_code == 200 and r.json()["status"] == "pending", r.text


# ═══ 2. Jenjang kedua PR ═════════════════════════════════════════════════════════════════════════════════════════════
async def _dua_jenjang(orang):
    await _aturan("purchase_requisition", (25 * JT, [orang["satu"], "admin"]), (60 * JT, [orang["dua"], "admin"]))


async def test_pr_dua_jenjang(klien, kepala_admin, db, d, orang):  # noqa: F811
    await _dua_jenjang(orang)
    w = await _pemasok(db, d)
    pr = await _pr(klien, kepala_admin, d, (w["v"], 1500))
    assert (pr["status"], [x["level"] for x in pr["approval_chain"]], pr["approval_level_current"]) == ("pending_approval", [1, 2], 1)
    assert (await _putus(klien, orang["h_b"], pr["id"])).status_code == 403   # belum gilirannya
    r = await _putus(klien, orang["h_a"], pr["id"])
    assert r.status_code == 200, r.text
    assert (r.json()["status"], r.json()["approval_status"], r.json()["approval_level_current"]) == ("pending_approval", "pending", 2)
    assert (await _putus(klien, orang["h_a2"], pr["id"])).status_code == 403
    q = (await klien.get("/api/approvals/my-queue", headers=orang["h_b"], params={"stage": "purchase_request"})).json()
    baris = next((x for x in q["items"] if x["id"] == pr["id"]), None)
    assert baris and (baris["level"], baris["can_decide"]) == (2, True)
    r = await _putus(klien, orang["h_b"], pr["id"])
    assert r.status_code == 200 and (r.json()["status"], r.json()["approved_by"]) == ("approved", orang["b"]["name"]), r.text
    log, aud = await _jejak(db, pr["id"])
    assert [x for x in log if x[1] == "disetujui"] == [(1, "disetujui", orang["a"]["id"]), (2, "disetujui", orang["b"]["id"])]
    assert aud == ["pr_approved", "pr_approved_level"]


async def test_satu_orang_tidak_menandatangani_dua_jenjang(klien, kepala_admin, db, d, orang):  # noqa: F811
    await _aturan("purchase_requisition", (25 * JT, [orang["satu"]]), (60 * JT, [orang["satu"]]))
    w = await _pemasok(db, d)
    pr = await _pr(klien, kepala_admin, d, (w["v"], 1500))
    assert (await _putus(klien, orang["h_a"], pr["id"])).status_code == 200
    assert (await _putus(klien, orang["h_a"], pr["id"])).status_code == 403
    r = await _putus(klien, orang["h_a2"], pr["id"])
    assert r.status_code == 200 and r.json()["status"] == "approved", r.text


async def test_admin_menyetujui_semua_jenjang_sekaligus(klien, kepala_admin, db, d, orang):  # noqa: F811
    await _dua_jenjang(orang)
    w = await _pemasok(db, d)
    pr = await _pr(klien, orang["h_x"], d, (w["v"], 1500))
    r = await _putus(klien, kepala_admin, pr["id"])
    assert r.status_code == 200 and r.json()["status"] == "approved" and {x["status"] for x in r.json()["approval_chain"]} == {"approved"}, r.text


async def test_pr_lama_tanpa_rantai_ikut_aturan(klien, kepala_admin, db, d, orang):  # noqa: F811
    await _dua_jenjang(orang)
    w = await _pemasok(db, d)
    pr = await _pr(klien, kepala_admin, d, (w["v"], 1500))
    await db.purchase_requisitions.update_one({"id": pr["id"]}, {"$unset": {"approval_chain": "", "approval_level_current": ""}})
    assert (await _putus(klien, orang["h_a"], pr["id"])).json()["status"] == "pending_approval"
    assert (await _putus(klien, orang["h_b"], pr["id"])).json()["status"] == "approved"


async def test_jumlah_pr_dinaikkan_dinilai_ulang(klien, kepala_admin, db, d, orang):  # noqa: F811
    """Draf Rp5 jt yang dinaikkan menjadi Rp75 jt, dan PR menunggu yang jenjang pertamanya sudah disetujui."""
    await _dua_jenjang(orang)
    w = await _pemasok(db, d)

    async def ubah(pr, qty):
        r = await klien.patch(f"/api/purchase-requisitions/{pr['id']}/lines/1", headers=kepala_admin, json={"quantity": qty, "reason": "tambah stok"})
        assert r.status_code == 200, r.text
        return r.json()
    draf = await _pr(klien, kepala_admin, d, (w["v"], 100), kirim=False)
    assert (draf["status"], draf["approval_required"]) == ("draft", False)
    await ubah(draf, 1500)
    r = await klien.post(f"/api/purchase-requisitions/{draf['id']}/submit", headers=kepala_admin)
    assert r.status_code == 200 and (r.json()["status"], r.json()["approval_level_current"]) == ("pending_approval", 1), r.text
    nunggu = await _pr(klien, kepala_admin, d, (w["v"], 1000))   # Rp50 jt: satu jenjang
    assert len(nunggu["approval_chain"]) == 1
    await ubah(nunggu, 1500)
    assert (await _putus(klien, orang["h_a"], nunggu["id"])).json()["status"] == "pending_approval"
    await ubah(nunggu, 1600)   # yang sudah ditandatangani jenjang 1 bukan lagi isi yang ini
    kini = await db.purchase_requisitions.find_one({"id": nunggu["id"]})
    assert (kini["approval_level_current"], [x["status"] for x in kini["approval_chain"]]) == (1, ["pending", "pending"])


# ═══ 3. Tombol Realisasi memakai pintu yang sama ═════════════════════════════════════════════════════════════════════
async def _semua_boleh():
    await _aturan("purchase_requisition", (25 * JT, None))
    await _aturan("purchase_order", (900 * JT, None))


async def test_realisasi_butuh_izin_menyetujui_pr(klien, kepala_admin, db, d, orang):  # noqa: F811
    await _semua_boleh()
    od, _w = await _pesanan(db, d)
    r = await _realisasi(klien, orang["h_x"], od, d)
    assert r.status_code == 403 and "akses menyetujui permintaan pembelian" in r.json()["detail"], r.text
    pr = await db.purchase_requisitions.find_one({"source_ref_id": od["id"]}, {"_id": 0})
    assert pr["status"] == "pending_approval" and not pr.get("approved_by") and not await _po(db, od)
    pintu = await _putus(klien, orang["h_x"], pr["id"])
    assert pintu.status_code == 403 and pr["number"] in r.json()["detail"]   # pintu yang sama; di sini nomor PR-nya ikut disebut
    r = await _realisasi(klien, orang["h_a"], od, d)   # PR-nya dibuat orang lain dan ia berhak
    assert r.status_code == 200, r.text
    log, aud = await _jejak(db, pr["id"])
    assert [x for x in log if x[1] == "disetujui"] == [(1, "disetujui", orang["a"]["id"])] and aud == ["pr_approved"]


async def test_realisasi_pr_dua_jenjang(klien, kepala_admin, db, d, orang):  # noqa: F811
    await _dua_jenjang(orang)
    await _aturan("purchase_order", (900 * JT, None))
    od, _w = await _pesanan(db, d)
    assert (await _realisasi(klien, orang["h_x"], od, d)).status_code == 403
    pr = await db.purchase_requisitions.find_one({"source_ref_id": od["id"]}, {"_id": 0})
    r = await _realisasi(klien, orang["h_a"], od, d)
    assert r.status_code == 400 and pr["number"] in r.json()["detail"] and "Penyetuju Dua" in r.json()["detail"], r.text
    kini = await db.purchase_requisitions.find_one({"id": pr["id"]})
    assert (kini["status"], kini["approval_level_current"]) == ("pending_approval", 1)   # tidak ditandatangani diam-diam
    assert (await _putus(klien, orang["h_a"], pr["id"])).status_code == 200
    r = await _realisasi(klien, orang["h_b"], od, d)
    assert r.status_code == 200, r.text
    assert (await db.purchase_requisitions.find_one({"id": pr["id"]}))["status"] == "converted"


async def _campur(klien, h, db, d):
    """PR berisi barang pesanan khusus Rp30 jt dan barang lain Rp50 jt (seluruhnya Rp80 jt)."""
    od, w = await _pesanan(db, d, qty=600)
    await db.products.update_one({"id": w["v"]}, {"$set": {"special_order_id": od["id"]}})
    lain = await _pemasok(db, d)
    return od, await _pr(klien, h, d, (w["v"], 600), (lain["v"], 1000))


async def test_realisasi_ditolak_tidak_memecah_pr(klien, kepala_admin, db, d, orang):  # noqa: F811
    await _semua_boleh()
    od, pr = await _campur(klien, kepala_admin, db, d)
    n = await db.purchase_requisitions.count_documents({})
    assert (await _realisasi(klien, orang["h_x"], od, d)).status_code == 403
    kini = await db.purchase_requisitions.find_one({"id": pr["id"]})
    assert await db.purchase_requisitions.count_documents({}) == n and len(kini["items"]) == 2 and not kini.get("split_to")


async def test_pr_pecahan_tetap_dinilai_seperti_pr_asalnya(klien, kepala_admin, db, d, orang):  # noqa: F811
    await _dua_jenjang(orang)
    await _aturan("purchase_order", (900 * JT, None))
    od, pr = await _campur(klien, kepala_admin, db, d)
    assert len(pr["approval_chain"]) == 2
    assert (await _realisasi(klien, orang["h_a"], od, d)).status_code == 400   # Rp30 jt-nya saja cukup satu jenjang
    r = await _realisasi(klien, kepala_admin, od, d)
    assert r.status_code == 200, r.text
    sisa = await db.purchase_requisitions.find_one({"id": pr["id"]}, {"_id": 0})
    assert (sisa["status"], sisa["total_est_amount"]) == ("pending_approval", 50 * JT)
    assert (await _putus(klien, orang["h_a"], pr["id"])).json()["status"] == "pending_approval"   # tetap dua jenjang
