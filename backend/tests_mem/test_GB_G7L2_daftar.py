"""G7-L2 — daftar pembelian berhalaman: pencarian, halaman, dan hitungan per status dikerjakan server.

Aturan yang dijaga: angka di kartu/dropdown status = jumlah baris yang tampil sesudah status itu dipilih; tanpa `?page=`
bentuk jawaban lama tidak berubah."""
from datetime import timedelta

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
