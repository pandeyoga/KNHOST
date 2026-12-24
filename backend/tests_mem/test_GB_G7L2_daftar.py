"""G7-L2 — daftar pembelian berhalaman: pencarian, halaman, dan hitungan per status dikerjakan server.

Aturan yang dijaga: angka di kartu/dropdown status = jumlah baris yang tampil sesudah status itu dipilih; tanpa `?page=`
bentuk jawaban lama tidak berubah."""
from datetime import timedelta

import pytest

from core_utils import now_iso
from services.book_date import tanggal_buku

PT = "ent_ksc"


def _hari(n):
    return (__import__("datetime").date.fromisoformat(tanggal_buku()) + timedelta(days=n)).isoformat()


async def _pr(db, n, status, **lain):
    await db.purchase_requisitions.insert_one({
        "id": f"pr_uji_{n}", "number": f"PR-UJI-{n:03d}", "entity_id": PT, "status": status, "warehouse_name": "Gudang Uji",
        "items": [{"product_name": f"Kain Uji {n}", "sku": f"UJI-{n}"}], "created_at": f"2026-12-0{n}T00:00:00+00:00", **lain})


async def test_permintaan_pembelian_berhalaman(klien, db, kepala_admin):
    for n, s in ((1, "approved"), (2, "approved"), (3, "pending_approval"), (4, "draft")):
        await _pr(db, n, s, created_by="Rina Peminta" if n == 2 else "Budi")
    r = await klien.get("/api/purchase-requisitions", params={"page": 1, "page_size": 1, "status": "approved", "q": "PR-UJI"},
                        headers=kepala_admin)
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["total"] == 2 and d["has_more"] and [x["number"] for x in d["items"]] == ["PR-UJI-002"]
    # status yang sedang dipilih TIDAK mengosongkan hitungan status lain
    assert d["by_status"] == {"approved": 2, "pending_approval": 1, "draft": 1}
    d = (await klien.get("/api/purchase-requisitions", params={"page": 1, "q": "rina peminta"}, headers=kepala_admin)).json()
    assert [x["number"] for x in d["items"]] == ["PR-UJI-002"]
    lama = (await klien.get("/api/purchase-requisitions", headers=kepala_admin)).json()
    assert set(lama) == {"items", "total", "by_status"}


async def test_rfq_siap_diputuskan_di_atas(klien, db, kepala_admin):
    def rfq(n, status, tawar, due, dibuat):
        return {"id": f"rfq_uji_{n}", "rfq_number": f"RFQ-UJI-{n}", "title": f"Tender {n}", "entity_id": PT, "status": status,
                "items": [], "due_date": due, "created_at": dibuat,
                "suppliers": [{"supplier_id": f"s{i}", "supplier_name": f"Pemasok {i}", "quote_status": "quoted" if ok else "pending"}
                              for i, ok in enumerate(tawar)]}
    await db.rfqs.insert_many([
        rfq(1, "open", [True, True], _hari(5), "2026-12-01"),       # semua sudah menawar → siap
        rfq(2, "open", [True, False], _hari(5), "2026-12-05"),      # menunggu satu pemasok
        rfq(3, "open", [True, False], _hari(-1), "2026-12-02"),     # batas lewat, sudah ada penawaran → siap
        rfq(4, "open", [False, False], _hari(-1), "2026-12-06"),    # batas lewat, belum ada penawaran
        rfq(5, "awarded", [True], _hari(-9), "2026-12-07"),
    ])
    d = (await klien.get("/api/rfqs", params={"page": 1, "page_size": 20, "q": "RFQ-UJI"}, headers=kepala_admin)).json()
    assert [x["rfq_number"][-1] for x in d["items"]] == ["3", "1", "4", "2", "5"]
    assert [x["siap_diputuskan"] for x in d["items"]] == [True, True, False, False, False]
    assert d["items"][0]["quoted_count"] == 1 and d["items"][0]["supplier_count"] == 2
    assert d["by_status"]["siap"] == 2 and d["by_status"]["open"] == 4 and d["by_status"]["awarded"] == 1
    siap = (await klien.get("/api/rfqs", params={"page": 1, "status": "siap", "q": "RFQ-UJI"}, headers=kepala_admin)).json()
    assert siap["total"] == d["by_status"]["siap"]
    assert isinstance((await klien.get("/api/rfqs", headers=kepala_admin)).json(), list)


async def test_biaya_masuk_mitra_resep_kontrak_berhalaman(klien, db, kepala_admin):
    await db.landed_cost_vouchers.insert_many([
        {"id": f"lcv_u{n}", "voucher_number": f"LCV-U{n}", "provider_name": "CV Angkut Uji", "po_numbers": ["PO-U1"], "entity_id": PT,
         "status": s, "total_cost": 1000, "cost_lines": [], "allocations": [], "allocation_preview": [], "created_at": now_iso()}
        for n, s in ((1, "draft"), (2, "applied"), (3, "applied"))])
    d = (await klien.get("/api/landed-costs", params={"page": 1, "status": "applied", "q": "angkut uji"}, headers=kepala_admin)).json()
    assert d["total"] == 2 and d["by_status"] == {"draft": 1, "applied": 2}
    assert "financials" in d["items"][0]
    await db.makloons.insert_many([
        {"id": f"mak_u{n}", "code": f"MAK-U{n}", "name": f"Mitra Uji {n}", "city": "Garut", "entity_id": "all", "status": s,
         "process_types": ["tenun"], "created_at": now_iso()} for n, s in ((1, "active"), (2, "inactive"))])
    d = (await klien.get("/api/makloons", params={"page": 1, "status": "active", "q": "mitra uji"}, headers=kepala_admin)).json()
    assert [x["code"] for x in d["items"]] == ["MAK-U1"] and d["by_status"] == {"active": 1, "inactive": 1}
    await db.process_recipes.insert_many([
        {"id": f"prcp_u{n}", "name": f"Resep Uji {n}", "process_type": p, "entity_id": PT, "status": "active", "created_at": now_iso()}
        for n, p in ((1, "tenun"), (2, "celup"))])
    d = (await klien.get("/api/process-recipes", params={"page": 1, "process_type": "celup", "q": "resep uji"}, headers=kepala_admin)).json()
    assert [x["name"] for x in d["items"]] == ["Resep Uji 2"] and d["total"] == 1
    await db.purchase_orders.insert_many([
        {"id": f"po_ktr_{n}", "po_number": f"KTR-U{n}", "po_type": "blanket", "supplier_name": "Pemasok Kontrak Uji", "entity_id": PT,
         "status": "active", "contract_items": [], "contract_value_cap": 1000, "valid_from": _hari(-30), "valid_until": u,
         "created_at": now_iso()} for n, u in ((1, _hari(30)), (2, _hari(-1)))])
    d = (await klien.get("/api/purchase-orders/blanket", params={"page": 1, "status": "expired", "q": "kontrak uji"}, headers=kepala_admin)).json()
    assert [x["po_number"] for x in d["items"]] == ["KTR-U2"] and d["by_status"] == {"active": 1, "expired": 1}


async def test_order_makloon_mitra_dan_tenggat(klien, db, kepala_admin):
    def mko(n, status, langkah):
        return {"id": f"mko_u{n}", "mko_number": f"MKO-U{n}", "entity_id": PT, "mode": "process_only", "status": status,
                "material_name": "Bahan Uji", "material_qty": 10, "material_unit": "kg", "final_output_name": "Hasil Uji",
                "final_output_unit": "yard", "steps": langkah, "created_at": f"2026-12-0{n}"}
    await db.makloon_orders.insert_many([
        mko(1, "in_process", [
            {"seq": 1, "status": "received", "makloon_name": "Mitra A", "due_date": _hari(-9), "issue_ref": "x:1"},
            {"seq": 2, "status": "planned", "makloon_name": "Mitra B", "due_date": _hari(-2), "issue_ref": "x:2"}]),
        mko(2, "completed", [{"seq": 1, "status": "received", "makloon_name": "Mitra A", "due_date": _hari(-9), "issue_ref": "y:1"}])])
    d = (await klien.get("/api/makloon-orders", params={"page": 1, "q": "mitra a"}, headers=kepala_admin)).json()
    a = {x["mko_number"]: x for x in d["items"]}
    assert d["total"] == 2 and d["by_status"] == {"in_process": 1, "completed": 1}
    # langkah yang sedang/akan dikerjakan menentukan mitra & tenggat; order selesai tidak pernah telat
    assert a["MKO-U1"]["mitra_kini"] == "Mitra B" and a["MKO-U1"]["tenggat"] == _hari(-2) and a["MKO-U1"]["telat"] is True
    assert a["MKO-U2"]["mitra_kini"] == "Mitra A" and a["MKO-U2"]["telat"] is False
    grup = (await klien.get("/api/makloon-orders", params={"page": 1, "status": "in_process,partially_received", "q": "bahan uji"},
                            headers=kepala_admin)).json()
    assert grup["total"] == 1
    assert isinstance((await klien.get("/api/makloon-orders", headers=kepala_admin)).json(), list)


async def test_pesanan_pembelian_membawa_tahap(klien, db, kepala_admin):
    """Papan PO per lini digabung ke Pesanan Pembelian: tahap pengerjaan, sales, dan warna ikut di daftar PO."""
    from services import po_board_service as papan
    urutan, kode = ["tenun_uji", "celup_uji", "inspect"], "lini_uji"
    await db.product_lines.insert_one({"code": kode, "name": "Lini Uji", "stage_sequence": urutan, "active": True})
    await db.process_stages.insert_many([{"code": c, "name": c.title()} for c in urutan[:2]])

    def po(n, status, tahap, eta, **lain):
        return {"id": f"po_u{n}", "po_number": f"PO-U{n}", "entity_id": PT, "status": status, "supplier_name": "Pemasok Uji",
                "line_codes": [kode], "expected_delivery_date": eta, "stage_progress": tahap, "created_at": f"2026-12-0{n}",
                "items": [{"product_id": "p", "product_name": f"Kain Papan {n}", "quantity": 5, "unit": "kg", "received_qty": 0}], **lain}
    selesai = [{"stage_code": s, "status": "done", "by": "x"} for s in urutan if s not in papan.DERIVED_STAGES]
    await db.purchase_orders.insert_many([
        po(1, "pending", [], _hari(-3), sales_name="Sari Sales"),
        po(2, "pending", [{"stage_code": urutan[0], "status": "in_progress", "by": "x"}], _hari(5)),
        po(3, "receiving", selesai, _hari(-3))])
    d = (await klien.get("/api/purchase-orders", params={"page": 1, "q": "kain papan"}, headers=kepala_admin)).json()
    baris = {x["po_number"]: x for x in d["items"]}
    assert set(baris) == {"PO-U1", "PO-U2", "PO-U3"}
    assert baris["PO-U2"]["papan"]["current_stage"]["status"] == "in_progress"
    assert baris["PO-U1"]["papan"]["sales_name"] == "Sari Sales"
    d = (await klien.get("/api/purchase-orders", params={"page": 1, "q": "kain papan", "tahap": "berjalan"}, headers=kepala_admin)).json()
    assert [x["po_number"] for x in d["items"]] == ["PO-U3", "PO-U2"]   # U1 belum mulai; U3 tinggal inspeksi
    # telat = lewat janji pemasok dan belum lengkap diterima, termasuk yang sedang diterima di gudang (aturan semula)
    d = (await klien.get("/api/purchase-orders", params={"page": 1, "q": "kain papan", "late": "1"}, headers=kepala_admin)).json()
    assert [x["po_number"] for x in d["items"]] == ["PO-U3", "PO-U1"]
    n = (await klien.get("/api/purchase-orders/status-counts", params={"q": "kain papan"}, headers=kepala_admin)).json()
    assert n["telat"] == 2 and n["total"] == 3   # kartu "Telat datang" = isi daftarnya
    r = (await klien.get("/api/purchase-orders/po_u2", headers=kepala_admin)).json()
    assert [s["code"] for s in r["papan"]["stages"]] == urutan


async def test_kontrak_terbuka_pada_kontrak_nyata(klien, db, kepala_admin):
    """Harga antar-PT disimpan sebagai kontrak juga; daftar membawa hitungan per jenis supaya layar bisa terbuka pada yang nyata."""
    def kontrak(n, jenis, **lain):
        return {"id": f"sct_u{n}", "contract_number": f"SCT-U{n}", "entity_id": PT, "contract_type": jenis, "partner_name": "Mitra Kontrak Uji",
                "status": "active", "valid_to": "", "created_at": f"2026-12-0{n}", **lain}
    await db.supplier_contracts.insert_many([
        kontrak(1, "makloon", valid_to=_hari(10), process_type="celup_uji"), kontrak(2, "purchase", valid_to=_hari(90)),
        kontrak(3, "internal", valid_to=_hari(5)), kontrak(4, "internal"), kontrak(5, "purchase", status="terminated", valid_to=_hari(3))])
    p = {"page": 1, "q": "mitra kontrak uji"}
    d = (await klien.get("/api/supplier-contracts", params={**p, "contract_type": "makloon,purchase"}, headers=kepala_admin)).json()
    assert [x["contract_number"] for x in d["items"]] == ["SCT-U5", "SCT-U2", "SCT-U1"] and d["total"] == 3
    assert d["by_status"] == {"makloon": 1, "purchase": 2, "internal": 2}      # hitungan per jenis
    assert d["segera_berakhir"] == 1                                             # aktif, jenis yang tampil, 30 hari lagi
    s = (await klien.get("/api/supplier-contracts", params={**p, "contract_type": "makloon,purchase", "segera": "1"}, headers=kepala_admin)).json()
    assert [x["contract_number"] for x in s["items"]] == ["SCT-U1"]
    c = (await klien.get("/api/supplier-contracts", params={"page": 1, "q": "celup_uji"}, headers=kepala_admin)).json()
    assert c["total"] == 1


async def test_barang_pemasok_konversi_janggal(klien, db, kepala_admin):
    """Konversi satuan yang tidak masuk akal ditandai dan bisa disaring; angkanya sendiri tidak diubah."""
    def brg(n, dari, isi, ke, **lain):
        return {"id": f"sit_u{n}", "supplier_sku": f"BPU-{n}", "entity_id": PT, "supplier_name": "Pemasok Janggal Uji", "product_name": f"Kain {n}",
                "supplier_uom": dari, "conv_factor": isi, "base_unit": ke, "status": "active", "created_at": f"2026-12-0{n}", **lain}
    await db.supplier_items.insert_many([
        brg(1, "yard", 1, "kg"), brg(2, "yard", 1, "yard"), brg(3, "yard", 0.9144, "meter"), brg(4, "yard", 1, "meter"),
        brg(5, "yard", 3, "yard"), brg(6, "roll", 1, "kg"), brg(7, "yard", 0.35, "kg", review_status="needs_review")])
    p = {"page": 1, "page_size": 50, "q": "pemasok janggal uji"}
    d = (await klien.get("/api/supplier-items", params=p, headers=kepala_admin)).json()
    tanda = {x["supplier_sku"]: bool(x["konversi_catatan"]) for x in d["items"]}
    assert tanda == {"BPU-1": True, "BPU-2": False, "BPU-3": False, "BPU-4": True, "BPU-5": True, "BPU-6": True, "BPU-7": False}
    assert d["total"] == 7 and d["by_status"] == {"active": 7, "perlu": 5}
    perlu = (await klien.get("/api/supplier-items", params={**p, "status": "perlu", "page_size": 2}, headers=kepala_admin)).json()
    assert perlu["total"] == 5 and perlu["has_more"]


async def test_spesifikasi_berhalaman(klien, db, kepala_admin):
    await db.md_specs.insert_many([{"id": f"spc_u{n}", "number": f"SPEC-UJI-{n}", "title": "Katun spesifikasi uji", "entity_id": PT, "status": s,
                                    "product_sku": "SKU-UJI-9" if n == 2 else "", "created_at": f"2026-12-0{n}"}
                                   for n, s in ((1, "draft"), (2, "review"), (3, "draft"))])
    d = (await klien.get("/api/rnd/specs", params={"page": 1, "page_size": 1, "status": "draft", "q": "spesifikasi uji"}, headers=kepala_admin)).json()
    assert [x["number"] for x in d["items"]] == ["SPEC-UJI-3"] and d["total"] == 2 and d["by_status"] == {"draft": 2, "review": 1}
    assert (await klien.get("/api/rnd/specs", params={"page": 1, "q": "sku-uji-9"}, headers=kepala_admin)).json()["total"] == 1
    assert "stats" in (await klien.get("/api/rnd/specs", headers=kepala_admin)).json()


async def test_permintaan_desain_lewat_tenggat(klien, db, kepala_admin):
    await db.design_requests.insert_many([{"id": f"dsr_u{n}", "number": f"DSR-UJI-{n}", "brief": "Motif uji saring", "entity_id": PT, "status": s, "due_date": due,
                                           "created_at": f"2026-12-0{n}"}
                                          for n, (s, due) in enumerate((("assigned", "2020-01-01"), ("approved", "2020-01-01"), ("in_progress", "2999-01-01"), ("draft", "")), 1)])
    async def nomor(**p):
        d = (await klien.get("/api/design-requests", params={"page": 1, "q": "uji saring", **p}, headers=kepala_admin)).json()
        return [x["number"] for x in d["items"]], d["summary"]
    semua, ringkas = await nomor()
    assert len(semua) == 4 and ringkas["overdue"] == 1 and ringkas["open"] == 3
    assert (await nomor(overdue=1))[0] == ["DSR-UJI-1"]
    assert (await nomor(status="assigned,in_progress"))[0] == ["DSR-UJI-3", "DSR-UJI-1"]


async def test_spk_inspeksi_kartu_menghitung_isi_daftar(klien, db, kepala_admin):
    await db.inspections.insert_many([{"id": f"ins_u{n}", "number": f"INS-UJI-{n}", "supplier_name": "Pemasok uji hitung", "entity_id": PT, "kind": k, "status": s, "lines": [],
                                       "created_at": f"2026-12-0{n}"}
                                      for n, (k, s) in enumerate((("po_receipt", "draft"), ("po_receipt", "done"), ("random_check", "in_progress"), ("po_receipt", "assigned")), 1)])
    async def ambil(**p):
        return (await klien.get("/api/inspections", params={"page": 1, "q": "uji hitung", **p}, headers=kepala_admin)).json()
    d = await ambil(status="draft,assigned,in_progress")
    assert [x["number"] for x in d["items"]] == ["INS-UJI-4", "INS-UJI-3", "INS-UJI-1"] and d["total"] == 3 and d["stats"]["total"] == 4
    d = await ambil(kind="po_receipt")
    assert d["total"] == 3 and d["stats"]["total"] == 3 and d["stats"]["draft"] == 1 and d["stats"]["in_progress"] == 0


async def test_pantau_po_hanya_dari_permintaan_saya(klien, db, kepala_admin):
    saya = await db.users.find_one({"email": "admin@kainnusantara.id"}, {"_id": 0})
    dasar = {"entity_id": PT, "status": "pending", "items": [], "created_at": "2026-12-01T00:00:00+00:00"}
    await _pr(db, 5, "converted", created_by_id=saya["id"], po_ids=["po_uji_b"])
    await _pr(db, 6, "converted", created_by=saya["name"])                    # permintaan lama tanpa id pembuat
    await _pr(db, 7, "converted", created_by_id="orang_lain", created_by=saya["name"], po_ids=["po_uji_d"])
    await db.purchase_orders.insert_many([
        {**dasar, "id": "po_uji_a", "po_number": "PO-MILIK-A", "pr_id": "pr_uji_5"}, {**dasar, "id": "po_uji_b", "po_number": "PO-MILIK-B"},
        {**dasar, "id": "po_uji_c", "po_number": "PO-MILIK-C", "pr_ids": ["pr_uji_6"]}, {**dasar, "id": "po_uji_d", "po_number": "PO-MILIK-D", "pr_id": "pr_uji_7"},
        {**dasar, "id": "po_uji_e", "po_number": "PO-MILIK-E"}])
    d = (await klien.get("/api/purchase-orders", params={"page": 1, "q": "PO-MILIK", "permintaan": "saya"}, headers=kepala_admin)).json()
    assert sorted(x["po_number"] for x in d["items"]) == ["PO-MILIK-A", "PO-MILIK-B", "PO-MILIK-C"] and d["total"] == 3
    semua = (await klien.get("/api/purchase-orders", params={"page": 1, "q": "PO-MILIK"}, headers=kepala_admin)).json()
    assert semua["total"] == 5


async def test_pemilih_toko_satu_toko_terpilih(klien, db, kepala_admin):
    await db.customers.insert_many([
        {"id": f"toko_uji_{i}", "name": f"Toko Uji Pilih {i}", "entity_id": PT, "status": "active", "assigned_sales_id": "", "addresses": []}
        for i in (1, 2)])
    d = (await klien.get("/api/customer-picker", params={"id": "toko_uji_2", "entity_id": PT}, headers=kepala_admin)).json()
    assert [x["id"] for x in d["items"]] == ["toko_uji_2"] and d["items"][0]["bisa_pilih"]
    assert (await klien.get("/api/customer-picker", params={"id": "tidak_ada", "entity_id": PT}, headers=kepala_admin)).json()["total"] == 0


async def test_tarik_kontrak_membawa_alasan_membeli_jadi(db):
    """Barang yang biasa dibuat di makloon tetap boleh ditarik dari kontrak pembelian asal alasannya ditulis. Dulu alasan itu
    tidak bisa dikirim dari penarikan, jadi penarikannya selalu ditolak."""
    from schemas import CallOffCreate
    from services.blanket_po_service import prepare_call_off
    await db.purchase_orders.insert_one({
        "id": "po_kontrak_uji", "po_number": "PO-KTR-UJI", "po_type": "blanket", "entity_id": PT, "status": "active", "contract_status": "active",
        "supplier_id": "sup_uji", "supplier_name": "Pemasok Uji", "warehouse_id": "wh_uji", "contract_value_cap": 0,
        "contract_items": [{"product_id": "prod_uji", "sku": "UJI-1", "unit": "yard", "contract_qty": 100, "contract_price": 1000}]})
    isi = CallOffCreate(items=[{"product_id": "prod_uji", "quantity": 5}], route_reason="Mitra makloon sedang penuh")
    hasil = await prepare_call_off("po_kontrak_uji", isi, {"name": "Admin"})
    assert hasil["po_payload"].route_reason == "Mitra makloon sedang penuh"
    kosong = CallOffCreate(items=[{"product_id": "prod_uji", "quantity": 5}])
    assert (await prepare_call_off("po_kontrak_uji", kosong, {"name": "Admin"}))["po_payload"].route_reason == ""


async def test_resep_grup_tampil_di_tiap_pt(klien, db, kepala_admin):
    """Resep bertanda "all" berlaku di semua PT. Dulu bisa dibuka lewat tautan tetapi hilang dari daftarnya."""
    await db.process_recipes.insert_many([
        {"id": "prcp_grup", "name": "Celup semua PT", "process_type": "tenun", "entity_id": "all", "status": "active", "created_at": now_iso()},
        {"id": "prcp_lain", "name": "Celup semua PT lain", "process_type": "tenun", "entity_id": "ent_tidak_ada", "status": "active", "created_at": now_iso()}])
    d = (await klien.get("/api/process-recipes", params={"page": 1, "entity_id": PT, "q": "celup semua"}, headers=kepala_admin)).json()
    assert [x["name"] for x in d["items"]] == ["Celup semua PT"] and d["total"] == 1
    lama = (await klien.get("/api/process-recipes", params={"entity_id": PT}, headers=kepala_admin)).json()
    assert "prcp_grup" in [x["id"] for x in lama] and "prcp_lain" not in [x["id"] for x in lama]


async def test_induk_dipilih_saat_mengubah_spesifikasi(klien, db, kepala_admin):
    """Spesifikasi lama tanpa induk tidak bisa disetujui. Induk dan warna barunya kini bisa dipilih lewat Ubah."""
    await db.product_templates.insert_one({"id": "tpl_uji_ubah", "name": "Katun Uji Ubah", "status": "active", "entity_id": PT, "stage": "finished", "fabric_type": "woven",
                                           "base_unit": "meter", "axes": [{"key": "color", "label": "Warna", "options": [{"code": "MRH", "label": "Merah", "value": "MRH"}]}]})
    await db.md_specs.insert_one({"id": "spc_ubah", "number": "SPEC-UBAH-1", "title": "Katun lama", "entity_id": PT, "status": "review", "base_unit": "meter", "template_id": "",
                                  "target": {"stage": "finished", "fabric_type": "woven", "gramasi": 120, "lebar": 150}, "timeline": [], "created_at": now_iso()})
    baru = {"color": {"code": "BIRU", "label": "Biru", "value": "BIRU"}}
    r = await klien.patch("/api/rnd/specs/spc_ubah", headers=kepala_admin,
                          json={"template_id": "tpl_uji_ubah", "variant_attrs": {"color": "Biru"}, "variant_options": {"color": "BIRU"}, "new_axis_values": baru})
    assert r.status_code == 200, r.text
    simpan = await db.md_specs.find_one({"id": "spc_ubah"}, {"_id": 0})
    assert simpan["template_id"] == "tpl_uji_ubah" and simpan["variant_options"] == {"color": "BIRU"}
    assert simpan["new_axis_values"]["color"]["label"] == "Biru" and simpan["title"] == "Katun lama"


async def test_warna_labdip_diisi_belakangan_ikut_ke_spesifikasi(klien, db, kepala_admin):
    """Labdip dari pesanan khusus bisa lahir tanpa acuan warna dan tertahan saat dikirim. Warnanya kini diisi di rincian sample:
    cukup pemilih warna, tanpa kode Pantone, dan spesifikasi yang masih kosong ikut terisi."""
    from services import rnd_flow_service as alur
    await db.md_specs.insert_many([{"id": f"spc_warna_{n}", "number": f"SPEC-WARNA-{n}", "title": "Katun", "entity_id": PT, "status": "draft", "color_target": w}
                                   for n, w in ((1, {}), (2, {"name": "Hijau", "hex": "#00AA00"}))])
    await db.md_samples.insert_many([{"id": f"smp_warna_{n}", "number": f"SMP-WARNA-{n}", "entity_id": PT, "status": "draft", "sample_types": ["labdip"],
                                      "color_target": {}, "spec_id": f"spc_warna_{n}", "rounds": [], "participants": [], "created_at": "2026-12-01"} for n in (1, 2)])
    with pytest.raises(Exception, match="acuan warna"):
        alur.assert_acuan_warna(await db.md_samples.find_one({"id": "smp_warna_1"}))
    for n in (1, 2):
        r = await klien.patch(f"/api/rnd/samples/smp_warna_{n}", json={"color_target": {"name": "Biru Laut", "hex": "#1144AA"}}, headers=kepala_admin)
        assert r.status_code == 200, r.text
    alur.assert_acuan_warna(await db.md_samples.find_one({"id": "smp_warna_1"}))
    assert (await db.md_specs.find_one({"id": "spc_warna_1"}))["color_target"]["hex"] == "#1144AA"
    assert (await db.md_specs.find_one({"id": "spc_warna_2"}))["color_target"]["name"] == "Hijau"   # yang sudah terisi tidak ditimpa
