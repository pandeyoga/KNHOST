"""PP-07 — barang yang sama lewat semua pintu PO menghasilkan harga, satuan, pajak, gudang, termin, dan nilai yang sama.

Dulu tiap pintu merakit PO-nya sendiri: harga jual menjadi harga beli (PG-203, 805, 209), 400 yard menjadi 400 roll (PG-200, 205), penawaran tidak
menyimpan jumlah stoknya (PG-204), termin dan gudangnya berbeda-beda (PG-232, 234)."""
import pytest

from pembantu_pp07 import ADMIN, barang, dunia, form, ke_po, kontrak, permintaan, po_lama, ringkas, uid

from pembantu_rqc import larik_bertapis

pytestmark = pytest.mark.anyio
YARD_PER_METER = 1.0936132983


@pytest.fixture(scope="module")
async def d(db):
    return await dunia(db)


@pytest.fixture(autouse=True)
async def _tanpa_batas_nilai(monkeypatch):
    """Nilai PO tidak menentukan apa pun di sini; persetujuannya diuji tersendiri."""
    from services import po_persetujuan as pp
    asli = pp.build_approval_chain

    async def longgar(jenis, nilai, pt, **kw):
        return await asli(jenis, 1 if not kw.get("force_level1_role") else nilai, pt, **kw)
    monkeypatch.setattr(pp, "build_approval_chain", longgar)
    with larik_bertapis():
        yield


async def _lewat_form(klien, h, db, d, pid, qty, unit):
    r = await form(klien, h, d, pid, qty=qty, unit=unit)
    assert r.status_code == 200, r.text
    return r.json()


async def _lewat_permintaan(klien, h, db, d, pid, qty, unit):
    pr = await permintaan(klien, h, d, pid, qty=qty, unit=unit)
    r = await ke_po(klien, h, d, pr)
    assert r.status_code == 200, r.text
    return r.json()["po"]


async def _lewat_gabungan(klien, h, db, d, pid, qty, unit):
    a, b = [await permintaan(klien, h, d, pid, qty=qty / 2, unit=unit) for _ in range(2)]
    r = await ke_po(klien, h, d, a, b)
    assert r.status_code == 200, r.text
    return r.json()["po"]


async def _lewat_penawaran(klien, h, db, d, pid, qty, unit):
    """Pemasoknya menawar harga yang sama dengan kesepakatannya."""
    pr = await permintaan(klien, h, d, pid, qty=qty, unit=unit)
    harga = (await klien.get("/api/purchase-orders/resolve-sourcing", headers=h, params={"supplier_id": d["sup"], "product_id": pid, "qty": qty, "unit": unit})).json()["price"]
    r = await klien.post("/api/rfqs", headers=h, json={"source": "pr", "pr_id": pr["id"], "supplier_ids": [d["sup"]]})
    assert r.status_code == 200, r.text
    rfq = r.json()
    assert (await klien.post(f"/api/rfqs/{rfq['id']}/send", headers=h)).status_code == 200
    r = await klien.post(f"/api/rfqs/{rfq['id']}/quote", headers=h, json={"supplier_id": d["sup"], "lines": [{"line_id": rfq["items"][0]["line_id"], "price": harga}]})
    assert r.status_code == 200, r.text
    r = await klien.post(f"/api/rfqs/{rfq['id']}/award", headers=h, json={"mode": "full", "full_supplier_id": d["sup"]})
    assert r.status_code == 200, r.text
    return r.json()["pos"][0]


async def _lewat_tarikan(klien, h, db, d, pid, qty, unit):
    """Kontrak berjumlah yang harganya tidak diketik: terisi harga pemasoknya."""
    r = await klien.post("/api/purchase-orders/blanket", headers=h, json={"supplier_id": d["sup"], "warehouse_id": d["simpan"], "items": [{"product_id": pid, "contract_qty": qty, "unit": unit}]})
    assert r.status_code == 200, r.text
    r = await klien.post(f"/api/purchase-orders/{r.json()['id']}/call-off", headers=h, json={"items": [{"product_id": pid, "quantity": qty}], "expected_delivery_date": "2027-03-01"})
    assert r.status_code == 200, r.text
    return r.json()


async def _lewat_tanya_kn(klien, h, db, d, pid, qty, unit):
    r = await klien.post("/api/ai/tools/propose_action", headers=h, json={"action_type": "draft_po", "reason": "uji", "supplier_id": d["sup"],
                                                                        "items": [{"product_id": pid, "quantity": qty, **({"unit": unit} if unit else {})}]})
    assert r.status_code == 200, r.text
    r = await klien.post(f"/api/ai/actions/{r.json()['proposal_id']}/confirm", headers=h, json={"edits": {"pos": [
        {"ship_to_site_id": d["situs"], "expected_delivery_date": "2027-03-01", "items": [{"product_id": pid}]}]}})
    assert r.status_code == 200 and r.json()["status"] == "confirmed", r.text
    return await db.purchase_orders.find_one({"po_number": r.json()["result"][0]}, {"_id": 0})


async def _lewat_revisi(klien, h, db, d, pid, qty, unit):
    """Barang ditambahkan ke PO yang sudah ada, lalu barang awalnya dikeluarkan."""
    lain = await barang(db)
    r = await form(klien, h, d, lain, qty=1, price=1)
    assert r.status_code == 200, r.text
    r = await klien.post(f"/api/purchase-orders/{r.json()['id']}/amend", headers=h, json={"reason": "ganti barang", "items": [{"product_id": pid, "quantity": qty, "unit": unit}]})
    assert r.status_code == 200, r.text
    return r.json()


async def _lewat_makloon(klien, h, db, d, pid, qty, unit):
    """PO bahan order makloon: diperiksa dulu tanpa menulis, lalu dibuat, dengan penyusun yang sama."""
    from services import makloon_po_bahan as mpb
    satuan = unit or "yard"
    sebelum = await db.purchase_orders.count_documents({})
    isian = await mpb.periksa({"supplier_id": d["sup"], "material_product_id": pid, "material_unit": unit, "expected_delivery_date": "2027-03-01"}, qty=qty,
                              entity_id=d["pt"], gudang=d["simpan"], satuan=satuan, pembuat="Uji")
    assert await db.purchase_orders.count_documents({}) == sebelum
    po = await mpb.buat({"id": uid("mko"), "material_qty": qty, "material_unit": satuan, "entity_id": d["pt"], "from_warehouse_id": d["simpan"]}, isian, "Uji")
    assert po.get("id"), po
    return await db.purchase_orders.find_one({"id": po["id"]}, {"_id": 0})


async def _lewat_pesanan(klien, h, db, d, pid, qty, unit):
    """Minta restock dari pesanan penjualan → permintaan → PO."""
    from services import restock_service
    so = uid("so")
    await db.sales_orders.insert_one({"id": so, "number": f"KSC/SO-{so[-8:]}", "entity_id": d["pt"], "customer_name": "Toko", "status": "confirmed", "allocations": [{"warehouse_id": d["simpan"]}],
                                      "items": [{"product_id": pid, "quantity": qty, "unit": unit}]})
    hasil = await restock_service.request_repeat_restock(so, [{"product_id": pid, "quantity": qty, "unit": unit}], ADMIN, needed_by_date="2027-03-01")
    await db.purchase_requisitions.update_one({"id": hasil["pr"]["id"]}, {"$set": {"status": "approved"}})
    r = await ke_po(klien, h, d, hasil["pr"])
    assert r.status_code == 200, r.text
    return r.json()["po"]


PINTU = {"form": _lewat_form, "permintaan": _lewat_permintaan, "gabungan": _lewat_gabungan, "penawaran": _lewat_penawaran, "tarikan": _lewat_tarikan, "tanya_kn": _lewat_tanya_kn,
         "revisi": _lewat_revisi, "makloon": _lewat_makloon, "pesanan": _lewat_pesanan}


async def _keadaan(db, d, nama: str):
    """(barang, satuan yang dipesan, harga per satuan itu yang benar)."""
    if nama == "kontrak_per_kg_barang_yard":   # 0,225 kg per meter; 1 yard = 0,9144 m → 0,20574 kg
        pid = await barang(db)
        await kontrak(db, d, pid, harga=100_000, per="kg")
        return pid, "yard", 20574.0
    if nama == "po_terakhir_per_meter":
        pid = await barang(db)
        await po_lama(db, d, pid, harga=60_000, unit="meter")
        return pid, "yard", 54864.0
    if nama == "daftar_harga_per_meter":
        pid = await barang(db)
        await db.supplier_price_lists.insert_one({"id": uid("spl"), "supplier_id": d["sup"], "product_id": pid, "price": 60_000, "unit": "meter", "min_qty": 0, "currency": "IDR",
                                                  "status": "active", "created_at": "2026-12-01T00:00:00+00:00"})
        return pid, "", 54864.0
    raise AssertionError(nama)


@pytest.mark.parametrize("nama", ["kontrak_per_kg_barang_yard", "po_terakhir_per_meter", "daftar_harga_per_meter"])
async def test_semua_pintu_menghasilkan_po_yang_sama(klien, kepala_admin, db, d, nama):
    hasil = {}
    for pintu, jalan in PINTU.items():
        pid, satuan, harga = await _keadaan(db, d, nama)   # barang baru tiap pintu: keadaan awalnya persis sama
        po = await jalan(klien, kepala_admin, db, d, pid, 400, satuan)
        r = ringkas(po, pid)
        assert (r["price"], r["unit"], r["quantity_base"]) == (harga, "yard", 400), (pintu, r)
        assert (r["warehouse_id"], r["ship_to_site_id"], r["payment_term_code"]) == (d["transit"], d["situs"], "NET30"), (pintu, r)
        hasil[pintu] = r
    acuan = hasil["form"]
    for pintu, r in hasil.items():
        assert r == acuan, (pintu, {k: (r[k], acuan[k]) for k in r if r[k] != acuan[k]})
    assert acuan["payment_due_date"] == "2027-03-31" and acuan["total_amount"] == round(acuan["price"] * 400, 2)


async def test_harga_belum_diketahui_kosong_bukan_harga_jual(klien, kepala_admin, db, d):
    """Barang dengan harga jual dan harga pokok, tanpa harga beli: tidak satu pintu pun menebaknya."""
    pid = await barang(db, jual=95_000, pokok=40_000)
    h = kepala_admin
    src = (await klien.get("/api/purchase-orders/resolve-sourcing", headers=h, params={"supplier_id": d["sup"], "product_id": pid, "qty": 10})).json()
    assert (src["price"], src["source"]) == (0, "") and "belum ada" in src["note"]
    r = await form(klien, h, d, pid)
    assert r.status_code == 400 and "belum ada" in r.json()["detail"], r.text
    r = await klien.post("/api/purchase-orders/blanket", headers=h, json={"supplier_id": d["sup"], "warehouse_id": d["simpan"], "items": [{"product_id": pid, "contract_qty": 10}]})
    assert r.status_code == 400 and "belum ada" in r.json()["detail"], r.text
    pr = await permintaan(klien, h, d, pid)
    assert (pr["items"][0]["est_price"], pr["items"][0]["est_price_source"]) == (40_000, "harga_pokok")   # hanya taksiran nilainya
    r = await ke_po(klien, h, d, pr)
    assert r.status_code == 400 and "belum ada" in r.json()["detail"], r.text
    assert (await db.purchase_requisitions.find_one({"id": pr["id"]}))["status"] == "approved"
    # harga yang diketik di form dipakai, dan tercatat diketik
    r = await ke_po(klien, h, d, pr, items=[{"product_id": pid, "price": 51_000}])
    assert r.status_code == 200, r.text
    it = r.json()["po"]["items"][0]
    assert (it["price"], it["price_source"], it["quantity"]) == (51_000, "manual", 400)


async def test_permintaan_lama_berisi_harga_jual_tidak_menjadi_harga_beli(klien, kepala_admin, db, d):
    """PR yang lahir sebelum perbaikan: harga jual tertulis sebagai ketikan orang."""
    pid = await barang(db, jual=95_000)
    pr = await permintaan(klien, kepala_admin, d, pid)
    await db.purchase_requisitions.update_one({"id": pr["id"]}, {"$set": {"items.0.est_price": 95_000, "items.0.est_price_source": "input"}})
    r = await ke_po(klien, kepala_admin, d, pr)
    assert r.status_code == 400, r.text
    await db.purchase_requisitions.update_one({"id": pr["id"]}, {"$set": {"items.0.est_price": 52_500}})   # angka yang benar-benar diketik orang
    r = await ke_po(klien, kepala_admin, d, pr)
    assert r.status_code == 200 and (r.json()["po"]["items"][0]["price"], r.json()["po"]["items"][0]["price_source"]) == (52_500, "pr_estimate"), r.text


async def test_kontrak_yang_tidak_bisa_dihitung_menyebut_sebabnya(klien, kepala_admin, db, d):
    """Kontrak per kg, barang per yard tanpa gramasi: bukan Rp100.000 per yard, dan bukan harga lain yang lebih lama."""
    pid = await barang(db, gramasi=False)
    await kontrak(db, d, pid, harga=100_000, per="kg")
    await po_lama(db, d, pid, harga=60_000, unit="yard")
    src = (await klien.get("/api/purchase-orders/resolve-sourcing", headers=kepala_admin, params={"supplier_id": d["sup"], "product_id": pid, "qty": 10})).json()
    assert (src["price"], src["source"], src["source_price"], src["source_unit"]) == (0, "contract", 100_000, "kg") and "gramasi" in src["note"]
    r = await form(klien, kepala_admin, d, pid)
    assert r.status_code == 400 and "per kg" in r.json()["detail"], r.text
    r = await form(klien, kepala_admin, d, pid, price=21_000)   # diketik orang: boleh, tercatat
    assert r.status_code == 200 and r.json()["items"][0]["contract_number"], r.text


async def test_jumlah_nol_ditolak_semua_pintu(klien, kepala_admin, db, d):
    pid = await barang(db)
    await kontrak(db, d, pid, harga=50_000, per="yard")
    r = await form(klien, kepala_admin, d, pid, qty=0)
    assert r.status_code == 400 and "lebih dari 0" in r.json()["detail"], r.text
    po = (await form(klien, kepala_admin, d, pid, qty=10)).json()
    r = await klien.post(f"/api/purchase-orders/{po['id']}/amend", headers=kepala_admin, json={"reason": "nol", "items": [{"product_id": pid, "quantity": 0, "unit": "yard", "price": 50_000}]})
    assert r.status_code == 400, r.text


async def test_harga_terakhir_hanya_dari_po_yang_sah(klien, kepala_admin, db, d):
    pid = await barang(db)
    await po_lama(db, d, pid, harga=50_000, unit="yard", hari=60, diskon=5)
    await po_lama(db, d, pid, harga=70_000, unit="yard", hari=20, status="cancelled")
    await po_lama(db, d, pid, harga=71_000, unit="yard", hari=10, status="rejected")
    await po_lama(db, d, pid, harga=72_000, unit="yard", hari=5, status="waiting_approval")
    await po_lama(db, d, pid, harga=73_000, unit="yard", hari=1, sup=d["sup2"])   # pemasok lain bukan harga pemasok ini
    src = (await klien.get("/api/purchase-orders/resolve-sourcing", headers=kepala_admin, params={"supplier_id": d["sup"], "product_id": pid, "qty": 10})).json()
    assert (src["price"], src["source"], src["discount_percent"]) == (50_000, "last_po", 5)
    kartu = (await klien.get(f"/api/suppliers/{d['sup']}/360", headers=kepala_admin)).json()
    baris = next(h for h in kartu["price_history"] if h["product_id"] == pid)
    assert (baris["last_price"], baris["last_price_unit"], baris["points"]) == (50_000, "yard", 1)
    # PO dari form tanpa harga membawa diskonnya juga
    r = await form(klien, kepala_admin, d, pid, qty=10)
    assert (r.json()["items"][0]["price"], r.json()["items"][0]["discount_percent"]) == (50_000, 5), r.text


async def test_daftar_harga_yang_lebih_baru_menang_atas_po_lama(klien, kepala_admin, db, d):
    pid = await barang(db)
    await po_lama(db, d, pid, harga=50_000, unit="yard", hari=60)
    r = await klien.post(f"/api/suppliers/{d['sup']}/price-list", headers=kepala_admin, json={"product_id": pid, "price": 58_000, "unit": "yard"})
    assert r.status_code == 200, r.text
    src = (await klien.get("/api/purchase-orders/resolve-sourcing", headers=kepala_admin, params={"supplier_id": d["sup"], "product_id": pid, "qty": 10})).json()
    assert (src["price"], src["source"]) == (58_000, "price_list")
    # mata uang asing tidak bisa dicatat, dan yang terlanjur ada tidak dibaca sebagai rupiah
    r = await klien.post(f"/api/suppliers/{d['sup']}/price-list", headers=kepala_admin, json={"product_id": pid, "price": 4.5, "unit": "yard", "currency": "USD"})
    assert r.status_code == 400 and "rupiah" in r.json()["detail"], r.text
    lain = await barang(db)
    await db.supplier_price_lists.insert_one({"id": uid("spl"), "supplier_id": d["sup"], "product_id": lain, "price": 4.5, "unit": "yard", "min_qty": 0, "currency": "USD", "status": "active"})
    r = await form(klien, kepala_admin, d, lain)
    assert r.status_code == 400, r.text


async def test_harga_terakhir_di_barang_pemasok_mengikuti_po_dalam_satuan_pemasok(klien, kepala_admin, db, d):
    """PG-198, 218: tiga putaran permintaan → PO tidak menurunkan harga terakhir, dan PO dari pintu mana pun memperbaruinya."""
    pid = await barang(db)
    r = await klien.post("/api/supplier-items", headers=kepala_admin, json={"supplier_id": d["sup"], "product_id": pid, "supplier_sku": uid("K"), "supplier_uom": "meter", "conv_factor": YARD_PER_METER,
                                                                           "last_price": 60_000})
    assert r.status_code == 200, r.text
    sid = r.json()["id"]

    async def item():
        return await db.supplier_items.find_one({"id": sid}, {"_id": 0})
    for _ in range(3):
        pr = await permintaan(klien, kepala_admin, d, pid)
        r = await ke_po(klien, kepala_admin, d, pr)
        assert r.status_code == 200 and r.json()["po"]["items"][0]["price"] == 54_864, r.text
        assert abs((await item())["last_price"] - 60_000) < 1
    assert (await item())["usage_count"] == 3
    po = (await form(klien, kepala_admin, d, pid, price=59_000)).json()
    assert abs((await item())["last_price"] - 59_000 * YARD_PER_METER) < 1 and (await item())["last_price_po"] == po["po_number"]
    assert (await klien.delete(f"/api/supplier-items/{sid}", headers=kepala_admin)).status_code == 409
    assert (await klien.post(f"/api/purchase-orders/{po['id']}/cancel", headers=kepala_admin)).status_code == 200
    assert abs((await item())["last_price"] - 60_000) < 1   # yang batal bukan harga terakhir lagi


async def test_termin_moq_dan_lama_kirim_dari_kontrak_terbawa(klien, kepala_admin, db, d):
    from datetime import timedelta
    from services.book_date import hari_ini
    pid = await barang(db)
    await kontrak(db, d, pid, harga=50_000, per="yard", termin="NET60", moq=5000)
    await db.supplier_contracts.update_one({"product_id": pid}, {"$set": {"lead_time_days": 21}})
    r = await form(klien, kepala_admin, d, pid, expected_delivery_date="")
    po = r.json()
    assert r.status_code == 200 and po["payment_term_code"] == "NET60", r.text
    assert po["expected_delivery_date"] == (hari_ini() + timedelta(days=21)).isoformat()
    assert any("paling sedikit 5000 yard" in w for w in po["warnings"]), po["warnings"]
    pr = await permintaan(klien, kepala_admin, d, pid)
    assert (await ke_po(klien, kepala_admin, d, pr)).json()["po"]["payment_term_code"] == "NET60"


async def test_ppn_termasuk_bisa_dipilih_di_semua_pintu(klien, kepala_admin, db, d):
    pid = await barang(db)
    await kontrak(db, d, pid, harga=100_000, per="yard")   # kontraknya belum termasuk PPN: di PO "sudah termasuk" ditulis 111.000
    a = (await form(klien, kepala_admin, d, pid, qty=10, price_includes_ppn=True)).json()
    pr = await permintaan(klien, kepala_admin, d, pid, qty=10)
    b = (await ke_po(klien, kepala_admin, d, pr, price_includes_ppn=True, items=[{"product_id": pid, "price": 111_000}])).json()["po"]   # diketik
    assert a["grand_total"] == b["grand_total"] == 1_110_000 and a["ppn_amount"] == b["ppn_amount"] > 0
    r = await klien.post(f"/api/purchase-orders/{a['id']}/amend", headers=kepala_admin, json={"reason": "ternyata belum termasuk", "price_includes_ppn": False})
    assert r.status_code == 200 and r.json()["grand_total"] > 1_110_000, r.text
    # harga terakhir yang sudah termasuk PPN tidak ditambah PPN lagi di PO berikutnya
    lain = await barang(db)
    await po_lama(db, d, lain, harga=111_000, unit="yard", price_includes_ppn=True)
    c = (await form(klien, kepala_admin, d, lain, qty=10)).json()
    assert c["grand_total"] == 1_110_000 and c["price_includes_ppn"] is True


async def test_panel_ikut_satuannya_atau_ditolak(klien, kepala_admin, db, d):
    """PG-835: permintaan harga menolak satuan yang tidak bisa diterima gudang, sama dengan PO."""
    pid = await barang(db)
    r = await klien.post("/api/rfqs", headers=kepala_admin, json={"ship_to_site_id": d["situs"], "supplier_ids": [d["sup"]], "items": [{"product_id": pid, "quantity": 10, "unit": "panel"}]})
    assert r.status_code == 400, r.text
    assert (await form(klien, kepala_admin, d, pid, qty=10, unit="panel", price=1000)).status_code == 400


async def test_pt_kontrak_menentukan_gudangnya(klien, kepala_admin, sesi, db):
    """PG-810: kontrak Kanda memakai gudang Kanda; gudang PT lain ditolak sejak kontraknya dibuat."""
    kanda = await dunia(db, pt="ent_kanda")
    await db.warehouses.update_many({"site_id": kanda["situs"]}, {"$set": {"sharing_mode": "dedicated", "entity_ids": ["ent_kanda"]}})
    h = await sesi("admin@kainnusantara.id", entitas="ent_kanda")
    pid = await barang(db)
    isi = {"supplier_id": kanda["sup"], "warehouse_id": kanda["simpan"], "items": [{"product_id": pid, "contract_qty": 100, "contract_price": 50_000, "unit": "yard"}]}
    r = await klien.post("/api/purchase-orders/blanket", headers=h, json=isi)
    assert r.status_code == 200, r.text
    r = await klien.post(f"/api/purchase-orders/{r.json()['id']}/call-off", headers=h, json={"items": [{"product_id": pid, "quantity": 40}]})
    assert r.status_code == 200 and (r.json()["entity_id"], r.json()["warehouse_id"]) == ("ent_kanda", kanda["transit"]), r.text
    ksc = await dunia(db)
    r = await klien.post("/api/purchase-orders/blanket", headers=kepala_admin, json={**isi, "supplier_id": ksc["sup"]})
    assert r.status_code == 400 and "khusus badan usaha lain" in r.json()["detail"], r.text



async def test_dibaca_sekaligus_sama_dengan_satu_per_satu(klien, kepala_admin, db, d):
    """Saran Beli membaca bahan harga semua barangnya sekaligus: hasilnya persis hasil pencarian satu per satu."""
    from services import harga_beli, restock_source_service as rss
    a, b, c, e, f, g = [await barang(db, **({"sumber": "both"} if i == 5 else {})) for i in range(6)]
    await kontrak(db, d, a, harga=100_000, per="kg", termin="NET60", moq=50)
    await po_lama(db, d, b, harga=60_000, unit="meter", diskon=3)
    await po_lama(db, d, b, harga=90_000, unit="meter", status="cancelled", hari=1)
    await db.supplier_price_lists.insert_many([
        {"id": uid("spl"), "supplier_id": d["sup"], "product_id": c, "price": 70_000, "unit": "yard", "min_qty": 0, "currency": "IDR", "status": "active", "created_at": "2026-12-01T00:00:00+00:00"},
        {"id": uid("spl"), "supplier_id": d["sup"], "product_id": e, "price": 5, "unit": "yard", "min_qty": 0, "currency": "USD", "status": "active", "created_at": "2026-12-01T00:00:00+00:00"}])
    r = await klien.post("/api/purchase-orders/blanket", headers=kepala_admin, json={"supplier_id": d["sup"], "warehouse_id": d["simpan"], "items": [{"product_id": f, "contract_qty": 100, "contract_price": 40_000}]})
    assert r.status_code == 200, r.text
    r = await klien.post("/api/supplier-items", headers=kepala_admin, json={"supplier_id": d["sup"], "product_id": g, "supplier_sku": uid("K"), "supplier_uom": "meter", "conv_factor": YARD_PER_METER, "last_price": 60_000})
    assert r.status_code == 200, r.text
    semua = (a, b, c, e, f, g)
    bahan = await harga_beli.muat({p: d["sup"] for p in semua}, d["pt"])
    sumber = []
    for p in semua:
        satu = await harga_beli.cari(supplier_id=d["sup"], product_id=p, qty=400, entity_id=d["pt"])
        assert await harga_beli.cari(supplier_id=d["sup"], product_id=p, qty=400, entity_id=d["pt"], bahan=bahan) == satu
        sumber.append(satu["source"])
    assert sumber == ["contract", "last_po", "price_list", "", "blanket", "supplier_item"]
    # jalur yang butuh alasan juga dinilai sekaligus
    butuh = await rss.butuh_alasan([p async for p in db.products.find({"id": {"$in": list(semua)}}, {"_id": 0})], d["pt"])
    assert set(butuh) == {g} and "tulis alasan" in butuh[g]
