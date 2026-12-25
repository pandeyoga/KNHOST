"""G2-D bagian A — uang antar-PT, nama pemasok, dan harga modal mengikuti izin dan lingkup kerja pembacanya."""
from __future__ import annotations

import pytest

from core_utils import now_iso
from pembantu_plg import pelanggan
from services import nama_pemasok

pytestmark = pytest.mark.anyio
KSC, KND = "ent_ksc", "ent_kanda"
PEMASOK = "PT Tenun Rahasia Abadi"
MODAL = 31_417.0


@pytest.fixture(scope="module")
async def u(db, akun, sesi):
    """Satu rantai pesanan → permintaan → PO, satu pinjaman, satu transaksi antar-PT, satu perintah kerja, satu sample."""
    nama_pemasok.lupakan()   # datanya ditulis langsung ke basis data, bukan lewat pintu pemasok
    ayu = await akun("sales")
    orang = {r: await akun(r) for r in ("warehouse", "warehouse_admin", "sales_admin", "finance", "manager", "md")}
    out = {r: await sesi(o) for r, o in orang.items()}
    out["sales"], out["admin"] = await sesi(ayu), await sesi("admin@kainnusantara.id")
    toko = await pelanggan(db, nama="Toko G2D", sales_id=ayu["id"])
    t = {"created_at": now_iso(), "updated_at": now_iso()}
    await db.suppliers.insert_one({"id": "sup_g2d", "code": "SUP-90001", "name": PEMASOK, "status": "active", "entity_id": KSC, **t})
    await db.makloons.insert_one({"id": "mk_g2d", "name": "Celup Mitra G2D", "status": "active", "entity_id": KSC, "default_tariff": 2_500, **t})
    await db.products.insert_one({"id": "prod_g2d", "sku": "G2D-1", "name": "Kain G2D", "base_unit": "meter", "status": "active", "lifecycle": "produksi",
                                  "harga_pokok": MODAL, "price": 60_000, "supplier": PEMASOK, "reorder_point": 100, "reorder_qty": 500,
                                  "template_id": "ptpl_g2d", **t})
    await db.sales_orders.insert_one({"id": "so_g2d", "number": "KSC/SO-G2D", "entity_id": KSC, "customer_id": toko["id"], "customer_name": "Toko G2D",
                                      "sales_id": ayu["id"], "status": "confirmed", "items": [], "refs": [
                                          {"rel": "child", "doc_type": "purchase_order", "doc_id": "po_g2d", "note": f"dibeli dari {PEMASOK}"}], **t})
    await db.purchase_orders.insert_one({"id": "po_g2d", "po_number": "KSC/PO-G2D", "entity_id": KSC, "supplier_id": "sup_g2d", "supplier_name": PEMASOK,
                                         "status": "approved", "total_amount": 1_000, "items": [{"product_id": "prod_g2d", "quantity": 1}], "refs": [
                                             {"rel": "parent", "doc_type": "sales_order", "doc_id": "so_g2d", "note": f"dibeli dari {PEMASOK}"}], **t})
    await db.supplier_contracts.insert_one({"id": "ctr_g2d", "contract_number": "KTR-G2D", "entity_id": KSC, "partner_kind": "supplier",
                                            "partner_id": "sup_g2d", "partner_name": PEMASOK, "contract_type": "purchase", "status": "active",
                                            "product_id": "prod_g2d", "refs": [], **t})
    await db.product_templates.insert_one({"id": "ptpl_g2d", "name": "Artikel G2D", "sku_prefix": "G2D", "status": "active", **t})
    await db.product_routes.insert_one({"id": "rt_g2d", "template_id": "ptpl_g2d", "product_id": "", "entity_id": KSC, "status": "active", "is_primary": True,
                                        "name": f"Beli dari {PEMASOK}", "steps": [{"seq": 1, "kind": "purchase", "supplier_name": PEMASOK,
                                                                                   "note": f"pesan ke {PEMASOK}"}], **t})
    for sisi, pt in (("lender", KSC), ("borrower", KND)):
        await db.interco_loans.insert_one({"id": f"icl_{sisi}", "number": f"ICL-{sisi}", "pair_id": "iclp_g2d", "role": sisi, "entity_id": pt,
                                           "kind": "pinjaman", "lender_entity_id": KSC, "borrower_entity_id": KND, "status": "disbursed",
                                           "principal": 50_000_000, "outstanding": 40_000_000, "refs": [], **t})
    for sisi, pt in (("seller", KSC), ("buyer", KND)):
        await db.interco_transactions.insert_one({
            "id": f"ict_{sisi}", "number": f"ICT-{sisi}", "pair_id": "ictp_g2d", "role": sisi, "entity_id": pt, "seller_entity_id": KSC,
            "buyer_entity_id": KND, "status": "invoiced", "items": [{"product_id": "prod_g2d", "product_name": "Kain G2D", "qty": 12.0, "unit": "meter",
                                                                     "unit_price": 47_000, "line_subtotal": 564_000, "cost": MODAL, "cost_total": MODAL * 12}],
            "subtotal": 564_000, "grand_total": 626_040, "tax_amount": 62_040, "margin": 187_000, "refs": [],
            "timeline": [{"note": "nilai Rp 626.040"}], **t})
    await db.mfg_work_orders.insert_one({
        "id": "wo_g2d", "wo_number": "WO-G2D", "entity_id": KSC, "status": "completed", "product_id": "prod_g2d", "output_product_id": "prod_g2d",
        "planned_qty": 10, "overhead_per_unit": 500, "overhead_cost": 5_000, "material_cost": 314_170, "total_cost": 319_170, "unit_cost": 31_917,
        "consumed": [{"product_id": "prod_g2d", "qty": 10.0, "value": 314_170, "unit_cost": MODAL}], **t})
    for i, sumber in enumerate(("input", "harga_pokok"), 1):
        harga = 25_000 if sumber == "input" else MODAL
        await db.purchase_requisitions.insert_one({
            "id": f"pr_g2d{i}", "number": f"KSC/PR-G2D{i}", "entity_id": KSC, "status": "draft", "total_est_amount": harga * 4, "timeline": [],
            "created_by_id": orang["warehouse"]["id"],
            "items": [{"line_no": 1, "product_id": "prod_g2d", "product_name": "Kain G2D", "quantity": 4, "unit": "meter", "est_price": harga,
                       "est_price_source": sumber, "subtotal": harga * 4}], **t})
    await db.rfqs.insert_one({"id": "rfq_g2d", "rfq_number": "RFQ-G2D", "entity_id": KSC, "status": "open", "timeline": [],
                              "items": [{"line_id": "L1", "product_id": "prod_g2d", "product_name": "Kain G2D", "quantity": 4, "unit": "meter"}],
                              "suppliers": [{"supplier_id": f"sup_{x}", "supplier_name": f"Pemasok {x}", "quote_status": "quoted", "lead_time_days": 9,
                                             "lines": [{"line_id": "L1", "price": h, "available": True}], "total": h * 4, "quoted_by_id": o}
                                            for x, h, o in (("lain", 47_000, "usr_lain"), ("dua", 48_000, orang["warehouse"]["id"]))], **t})
    await db.md_specs.insert_one({"id": "spec_g2d", "number": "SPC-G2D", "entity_id": KSC, "title": "Spesifikasi G2D", "status": "draft",
                                  "target_price": 71_000, "target": {"gramasi": 120}, **t})
    return out


# ─── 1. Uang antar-PT ────────────────────────────────────────────────────────────────────────────────────────────────
UANG_ANTAR_PT = ["/api/interco/loans", "/api/interco/loans/meta", "/api/interco/loans/icl_lender", "/api/interco/charges", "/api/interco/margin-by-product"]


@pytest.mark.parametrize("alamat", UANG_ANTAR_PT)
async def test_uang_antar_pt_hanya_pemegang_izinnya(klien, u, alamat):
    for peran in ("warehouse", "warehouse_admin", "sales_admin", "sales"):
        assert (await klien.get(alamat, headers=u[peran])).status_code == 403, peran
    for peran in ("finance", "manager", "admin"):
        r = await klien.get(alamat, headers=u[peran])
        assert r.status_code == 200, (peran, r.text[:200])


async def test_pinjaman_tidak_dibuat_oleh_yang_tidak_boleh_membukanya(klien, u):
    isi = {"lender_entity_id": KSC, "borrower_entity_id": KND, "principal": 1_000, "tenor_months": 1}
    r = await klien.post("/api/interco/loans", headers=u["sales_admin"], json=isi)
    assert r.status_code == 403, r.text[:200]


async def test_barang_antar_pt_tetap_dibuka_gudang(klien, u):
    """Pekerjaan hariannya (kirim & terima) tidak ikut tertutup: barang, jumlah, dan PT tetap terbaca."""
    for alamat in ("/api/interco/transactions", "/api/interco/transactions/ict_seller", "/api/interco/summary", "/api/interco/returns", "/api/interco/meta"):
        assert (await klien.get(alamat, headers=u["warehouse"])).status_code == 200, alamat
    baris = next(x for x in (await klien.get("/api/interco/transactions", headers=u["warehouse"])).json() if x["id"] == "ict_seller")
    assert baris["items"][0]["qty"] == 12.0 and baris["items"][0]["product_name"] == "Kain G2D" and baris["number"] == "ICT-seller"


async def test_obrolan_pinjaman_ikut_pintunya():
    from services import dokumen_kerja as dk
    assert dk.izin("interco_loan") == [("interco_finance", "view")]


# ─── 2. Nama pemasok ─────────────────────────────────────────────────────────────────────────────────────────────────
NAMA = ["/api/documents/trace-search?q=", "/api/documents/trace-search?q=KSC/PO-G2D", "/api/documents/trace-search?q=KTR-G2D",
        "/api/documents/trace/sales_order/so_g2d", "/api/documents/refs/sales_order/so_g2d", "/api/documents/trace/sales_order/so_g2d/print?format=html",
        "/api/documents/refs/purchase_order/po_g2d", "/api/documents/trace/supplier_contract/ctr_g2d", "/api/products/prod_g2d/route",
        "/api/product-templates/ptpl_g2d/routes", "/api/rnd/revalidation/partners", "/api/rnd/revalidation/partners?product_id=prod_g2d"]


@pytest.mark.parametrize("alamat", NAMA)
async def test_nama_pemasok_tidak_sampai_ke_sales(klien, u, alamat):
    r = await klien.get(alamat, headers=u["sales"])
    assert r.status_code == 200, r.text[:200]
    assert "Tenun Rahasia" not in r.text, r.text[:600]
    r = await klien.get(alamat, headers=u["md"])
    assert r.status_code == 200 and "Tenun Rahasia" in r.text, "pemegang izinnya tetap membaca nama"


async def test_nama_pemasok_bukan_kata_cari_bagi_sales(klien, u):
    r = await klien.get("/api/documents/trace-search?q=Tenun Rahasia", headers=u["sales"])
    assert r.status_code == 200 and r.json() == [], "hasil pencarian tidak boleh membenarkan sebuah nama"
    r = await klien.get("/api/documents/trace-search?q=Tenun Rahasia", headers=u["md"])
    assert {x["doc_type"] for x in r.json()} >= {"purchase_order"}
    r = await klien.get("/api/documents/trace-search?q=Toko G2D", headers=u["sales"])
    assert [x["number"] for x in r.json()] == ["KSC/SO-G2D"], "pencarian pelanggannya sendiri tidak berubah"


async def test_jejak_sales_tetap_menyebut_dokumen_dan_mitranya(klien, u):
    j = (await klien.get("/api/documents/trace/sales_order/so_g2d", headers=u["sales"])).json()
    po = next(n for n in j["nodes"] if n["doc_type"] == "purchase_order")
    assert po["number"] == "KSC/PO-G2D" and po["title"] == "Pemasok"
    assert next(n for n in j["nodes"] if n["doc_type"] == "sales_order")["title"] == "Toko G2D"
    p = (await klien.get("/api/rnd/revalidation/partners?product_id=prod_g2d", headers=u["sales"])).json()["items"]
    assert [(x["id"], x["name"], x["code"]) for x in p] == [("sup_g2d", "Pemasok 1", "")] and "KTR-G2D" in p[0]["basis_label"]
    p = (await klien.get("/api/rnd/revalidation/partners", headers=u["sales"])).json()["items"]
    assert "Celup Mitra G2D" in {x["name"] for x in p}, "mitra makloon memang terbaca sales"


# ─── 3. Margin antar-PT dan harga modal bagi peran gudang ───────────────────────────────────────────────────────────
def _angka(o, jalur="") -> list:
    """[(jalur, angka atau kalimat ber-Rupiah)] — daftar, bukan kamus: baris kedua di jalur yang sama tidak menimpa yang pertama."""
    if isinstance(o, dict):
        return [x for k, v in o.items() for x in _angka(v, f"{jalur}.{k}")]
    if isinstance(o, list):
        return [x for v in o for x in _angka(v, jalur + "[]")]
    if isinstance(o, (int, float)) and not isinstance(o, bool) or isinstance(o, str) and "Rp " in o and "•" not in o:
        return [(jalur, o)]
    return []


RAHASIA = {31_417.0, 47_000, 188_000, 564_000, 626_040, 62_040, 187_000, 314_170, 319_170, 31_917, 71_000, 2_500, MODAL * 4, MODAL * 12}


@pytest.mark.parametrize("alamat", ["/api/interco/transactions", "/api/interco/transactions/ict_seller", "/api/production/work-orders",
                                    "/api/production/work-orders/wo_g2d", "/api/production/summary", "/api/makloons", "/api/makloons/mk_g2d", "/api/rnd/specs",
                                    "/api/rnd/specs/spec_g2d", "/api/purchase-requisitions", "/api/purchase-requisitions/pr_g2d2",
                                    "/api/purchase-requisitions/reorder-suggestions", "/api/rfqs", "/api/rfqs/rfq_g2d", "/api/rfqs/rfq_g2d/compare"])
async def test_harga_modal_dan_margin_tertutup_bagi_gudang(klien, u, alamat):
    for peran in ("warehouse", "warehouse_admin"):
        r = await klien.get(alamat, headers=u[peran])
        assert r.status_code == 200, r.text[:200]
        bocor = [(k, v) for k, v in _angka(r.json()) if v in RAHASIA or isinstance(v, str)]
        assert not bocor, (peran, bocor)
    r = await klien.get(alamat, headers=u["manager"])
    assert r.status_code == 200 and any(v in RAHASIA for _, v in _angka(r.json())), "manajer tetap melihat angkanya"


async def test_yang_diisi_gudang_sendiri_tetap_tampil(klien, u):
    wo = (await klien.get("/api/production/work-orders/wo_g2d", headers=u["warehouse"])).json()
    assert wo["consumed"][0]["qty"] == 10.0 and wo["planned_qty"] == 10, "jumlah barang tetap tampil"
    assert wo["overhead_cost"] == wo["overhead_per_unit"] == "••••", "biaya olah SPK ikut tertutup (putaran 2)"
    pr = (await klien.get("/api/purchase-requisitions/pr_g2d1", headers=u["warehouse"])).json()
    assert pr["items"][0]["est_price"] == 25_000 and pr["items"][0]["subtotal"] == 100_000 and pr["total_est_amount"] == 100_000
    pr = (await klien.get("/api/purchase-requisitions/pr_g2d1", headers=u["warehouse_admin"])).json()
    assert pr["items"][0]["est_price"] == "••••" == pr["total_est_amount"] and pr["items"][0]["quantity"] == 4, "isian orang lain bukan miliknya"


async def test_penawaran_rfq_terbaca_oleh_pencatatnya(klien, u, db):
    d = (await klien.get("/api/rfqs/rfq_g2d", headers=u["warehouse"])).json()
    assert [s["total"] for s in d["suppliers"]] == ["••••", 192_000] and d["suppliers"][1]["lines"][0]["price"] == 48_000
    assert d["suppliers"][0]["lead_time_days"] == 9 and d["items"][0]["quantity"] == 4
    c = (await klien.get("/api/rfqs/rfq_g2d/compare", headers=u["warehouse"])).json()
    assert c["price_map"] == {"sup_lain": {"L1": "••••"}, "sup_dua": {"L1": 48_000}} and c["recommended_full_supplier_id"] == "sup_lain"
    daftar = (await klien.get("/api/rfqs", headers=u["warehouse"])).json()
    assert not isinstance(daftar, dict) or daftar["total"] == 1, "banyaknya RFQ bukan uang"
    isi = {"lines": [{"line_id": "L1", "price": 45_500, "available": True}]}
    r = await klien.post("/api/rfqs/rfq_g2d/quote", headers=u["warehouse"], json={"supplier_id": "sup_dua", **isi})
    assert r.status_code == 200 and r.json()["suppliers"][1]["lines"][0]["price"] == 45_500, r.text[:300]
    r = await klien.post("/api/rfqs/rfq_g2d/quote", headers=u["warehouse"], json={"supplier_id": "sup_lain", **isi})
    assert r.status_code == 403, "penawaran yang harganya tertutup baginya tidak bisa ia ganti"


async def test_perkiraan_harga_kosong_tetap_bisa_diajukan_gudang(klien, u, db):
    """Harga yang tersamar tidak dikirim balik: layar mengirim 0 dan server mengisinya sendiri."""
    r = await klien.post("/api/purchase-requisitions", headers=u["warehouse"], json={
        "entity_id": KSC, "items": [{"product_id": "prod_g2d", "quantity": 3, "unit": "meter", "est_price": 0}]})
    assert r.status_code == 200, r.text[:300]
    assert r.json()["items"][0]["est_price"] == "••••" and r.json()["items"][0]["quantity"] == 3
    d = await db.purchase_requisitions.find_one({"id": r.json()["id"]})
    assert d["items"][0]["est_price"] == MODAL and d["items"][0]["est_price_source"] == "harga_pokok"


# ─── 3b. Asisten, cetakan, dan jawaban antrean mengikuti pintu yang sama ─────────────────────────────────────────────
async def test_asisten_mengikuti_izin_nama_pemasok(klien, u, db):
    cari = {"kind": "supplier", "query": "Tenun"}
    r = await klien.post("/api/ai/tools/find_entities", headers=u["sales"], json=cari)
    assert r.status_code in (400, 403) and "Tenun Rahasia" not in r.text, r.text[:300]
    r = await klien.post("/api/ai/tools/find_entities", headers=u["md"], json=cari)
    assert r.status_code == 200 and "Tenun Rahasia" in r.text, r.text[:300]


async def test_hasil_asisten_yang_disimpan_sama_dengan_jawabannya(u, db):
    """Kolom pemasok dan harga dibuang/ditutup pada jawaban DAN pada hasil yang dibuka lagi atau diunduh."""
    from services import analytics_engine as ae
    hasil = {"columns": [{"key": "product", "label": "Produk"}, {"key": "supplier", "label": "Supplier"}, {"key": "nilai_beli", "label": "Nilai", "unit": "idr"}],
             "rows": [], "totals": {"nilai_beli": 900}, "title": f"Perkiraan dari {PEMASOK}"}
    baris = [{"product": "Kain G2D", "supplier": PEMASOK, "nilai_beli": 900}]
    simpan = {}
    for peran in ("sales", "warehouse_admin", "manager"):
        hasil["result_id"] = f"res_g2d_{peran}"
        await ae.save_result(dict(hasil), [dict(b) for b in baris], "forecast", {}, {"id": f"usr_{peran}", "role": peran}, None)
        simpan[peran] = await db.ai_results.find_one({"result_id": hasil["result_id"]})
    s = simpan["sales"]
    assert s["rows"] == [{"product": "Kain G2D", "nilai_beli": 900}] and [c["key"] for c in s["columns"]] == ["product", "nilai_beli"]
    assert "Tenun Rahasia" not in str(s)
    g = simpan["warehouse_admin"]
    assert g["rows"][0]["nilai_beli"] == g["totals"]["nilai_beli"] == "••••" and g["rows"][0]["supplier"] == PEMASOK
    assert simpan["manager"]["rows"] == baris


async def test_dokumen_lewat_asisten_sama_tertutupnya_dengan_layarnya(klien, u):
    cari = {"doc_type": "purchase_order", "number": "KSC/PO-G2D"}
    r = await klien.post("/api/ai/tools/get_document", headers=u["warehouse_admin"], json=cari)
    if r.status_code == 200:
        assert "1000" not in r.text, r.text[:400]
    from services.nominal import saring_alat
    dok = {"document": {"grand_total": 2_470_000, "items": [{"price": 19_500, "quantity": 126, "subtotal": 2_457_000}], "steps": [
        {"claim": {"amount": 250_000, "history": [{"note": "Rp 425.672."}]}, "tariff_rate": 1_200, "actual_qty": 225.29}]}}
    g = (await saring_alat({"role": "warehouse_admin"}))(dok)["document"]
    assert g["grand_total"] == g["items"][0]["price"] == g["steps"][0]["claim"]["amount"] == g["steps"][0]["tariff_rate"] == "••••"
    assert "425" not in str(g) and g["items"][0]["quantity"] == 126 and g["steps"][0]["actual_qty"] == 225.29
    assert (await saring_alat({"role": "manager"}))(dok) == dok


async def test_tujuan_kirim_surat_mengikuti_izin_dokumennya(klien, u, db):
    alamat = "/api/deliveries/whatsapp/recipient/purchase_order/po_g2d"
    r = await klien.get(alamat, headers=u["sales"])
    assert r.status_code == 403 and "Tenun Rahasia" not in r.text, r.text[:200]
    assert (await klien.get(alamat, headers=u["manager"])).status_code == 200
    # SPK inspeksi: milik retur jual mengikuti returnya; inspeksi barang pemasok tetap butuh izin modul Inspeksi
    await db.inspections.insert_many([{"id": f"ins_{jenis}", "number": f"INS-{jenis}", "entity_id": KSC, "kind": jenis, "ref_doc_type": jenis,
                                       "ref_doc_id": "rj_g2d" if jenis == "sales_return" else "po_g2d", "partner_name": PEMASOK, "created_at": now_iso()}
                                      for jenis in ("sales_return", "purchase_order")])
    await db.sales_returns.insert_one({"id": "rj_g2d", "number": "KSC/RET-G2D", "entity_id": KSC, "order_id": "so_g2d", "created_at": now_iso()})
    for jenis, kode in (("sales_return", 200), ("purchase_order", 403)):
        r = await klien.get(f"/api/deliveries/whatsapp/recipient/inspection_spk/ins_{jenis}", headers=u["sales"])
        assert r.status_code == kode and "Tenun Rahasia" not in r.text, (jenis, r.status_code, r.text[:200])


async def test_catatan_mutasi_stok_tanpa_nama_pemasok(klien, u, db):
    await db.inventory_movements.insert_one({"id": "mov_g2d", "movement_type": "purchase_return", "product_id": "prod_g2d", "warehouse_id": "wh_ksc",
                                             "owner_entity_id": KSC, "entity_id": KSC, "quantity": -5, "timestamp": now_iso(), "lot": "LOTG2D",
                                             "source_document": "KSC/PRET-G2D", "notes": f"Retur beli KSC/PRET-G2D → {PEMASOK}"})
    for kata, ada in (("Tenun Rahasia", 0), ("KSC/PRET-G2D", 1)):
        r = await klien.get("/api/inventory/movements", params={"page": 1, "page_size": 20, "q": kata}, headers=u["sales"])
        assert r.status_code in (200, 403) and "Tenun Rahasia" not in r.text, r.text[:300]
        if r.status_code == 200:
            assert len(r.json()["items"]) == ada, kata
    r = await klien.get("/api/inventory/movements", params={"page": 1, "page_size": 20, "q": "Tenun Rahasia"}, headers=u["admin"])
    assert len(r.json()["items"]) == 1


async def test_cetakan_kontrabon_dan_pelunasan_antar_pt_tertutup_seperti_layarnya(klien, u, db):
    await db.contra_bons.insert_one({"id": "cb_g2d", "number": "KSC/CB-G2D", "entity_id": KSC, "supplier_id": "sup_g2d", "supplier_name": PEMASOK, "status": "draft",
                                     "bills": [{"bill_id": "vb_x", "bill_number": "VB-X", "applied_amount": 8_765_432, "grand_total": 8_765_432}],
                                     "deductions": [], "totals": {"bills_total": 8_765_432, "deductions_total": 0, "net_payable": 8_765_432},
                                     "timeline": [], "created_at": now_iso()})
    alamat = "/api/pdf/render/contra_bon/cb_g2d?format=html"
    r = await klien.get(alamat, headers=u["warehouse"])
    assert r.status_code == 200 and "8.765.432" not in r.text and "••••" in r.text, r.text[:300]
    r = await klien.get(alamat, headers=u["finance"])
    assert r.status_code == 200 and "8.765.432" in r.text, r.text[:300]
    # nilainya juga tertutup di daftar Pusat Dokumen, termasuk daftar yang cetakannya tanpa harga
    await db.interco_returns.insert_one({"id": "icr_g2d", "number": "ICR-G2D", "entity_id": KSC, "seller_entity_id": KSC, "buyer_entity_id": KND,
                                         "status": "completed", "total_amount": 8_765_432, "created_at": now_iso()})
    await db.sales_orders.update_one({"id": "so_g2d"}, {"$set": {"grand_total": 8_765_432, "ppn_amount": 1_000}})
    await db.purchase_orders.update_one({"id": "po_g2d"}, {"$set": {"grand_total": 8_765_432}})
    for jenis in ("contra_bon", "interco_return", "picking_list", "delivery_note", "put_away", "po_receipt"):
        r = await klien.get(f"/api/pdf/documents/{jenis}", headers=u["warehouse"])
        assert r.status_code == 200 and r.json()["count"] and "8765432" not in r.text, (jenis, r.text[:300])
        assert "8765432" in (await klien.get(f"/api/pdf/documents/{jenis}", headers=u["admin"])).text, jenis
    from services.nominal import samarkan_gudang, saring_gudang
    assert saring_gudang("/api/fulfillment/wizard/so_g2d"), "tarif antar-PT di layar pemenuhan pesanan"
    assert samarkan_gudang({"settlements": [{"total_applied": 2_738_370}]}, "/api/interco/transactions/x/journal")["settlements"][0]["total_applied"] == "••••"


async def test_nilai_tertutup_bagi_gudang_di_kontrabon_selisih_resep_dan_cetak_jejak(klien, u, db):
    t = {"created_at": now_iso(), "updated_at": now_iso()}
    await db.vendor_bills.insert_one({"id": "vb_g2d", "bill_number": "KSC/VB-G2D", "entity_id": KSC, "supplier_id": "sup_g2d", "supplier_name": PEMASOK,
                                      "status": "posted", "grand_total": 7_654_321, "total_amount": 7_654_321, "amount_paid": 0, "due_date": "2026-01-01", **t})
    await db.po_variance_tasks.insert_one({"id": "pvt_g2d", "entity_id": KSC, "po_id": "po_g2d", "po_number": "KSC/PO-G2D", "status": "open",
                                           "unit_price": MODAL, "over_qty": 4.5, **t})
    await db.process_recipes.insert_one({"id": "prcp_g2d", "entity_id": KSC, "code": "RS-G2D", "name": "Celup G2D", "status": "active",
                                         "default_tariff": 2_750, "steps": [], **t})
    await db.interco_settlements.insert_one({"id": "ics_g2d", "number": "ICS-G2D", "entity_id": KSC, "from_entity_id": KND, "to_entity_id": KSC,
                                             "amount": 7_654_321, "status": "posted", "refs": [], "notes": "Rp 7.654.321 lunas", **t})
    jalur = {"/api/contra-bons/prepare?supplier_id=sup_g2d": ("7654321", "7.654.321"), "/api/po-variance-tasks": ("31417",),
             "/api/process-recipes": ("2750",), "/api/documents/trace/interco_settlement/ics_g2d/print?format=html": ("7.654.321", "7654321")}
    for alamat, angka in jalur.items():
        for peran in ("warehouse", "warehouse_admin"):
            r = await klien.get(alamat, headers=u[peran])
            assert r.status_code in (200, 403), (alamat, r.text[:200])
            assert not any(a in r.text for a in angka), (peran, alamat, r.text[:600])
        r = await klien.get(alamat, headers=u["admin"])
        assert r.status_code == 200 and any(a in r.text for a in angka), (alamat, r.text[:600])


# ─── 4. Pengaturan yang dibaca layar kasir dan formulir produk ──────────────────────────────────────────────────────
async def test_sorotan_kasir_hanya_pt_penugasan(klien, u, akun, sesi):
    h = await sesi(await akun("sales", entitas=(KSC,)))
    assert (await klien.get("/api/pos/highlights-config", headers=h)).status_code == 200
    r = await klien.get("/api/pos/highlights-config", params={"entity_id": KND}, headers=h)
    assert r.status_code == 403, r.text[:200]


async def test_nama_pemasok_baru_langsung_tertutup(klien, u, db):
    """Daftar nama yang disamarkan disimpan semenit; pemasok yang baru dibuat atau berganti nama tidak menunggu selama itu."""
    async def pesan(nama):
        await db.sales_orders.update_one({"id": "so_g2d"}, {"$set": {"refs.0.note": f"dibeli dari {nama}"}})
        return (await klien.get("/api/documents/refs/sales_order/so_g2d", headers=u["sales"])).text

    await nama_pemasok.pola()   # simpanan sudah terisi sebelum pemasoknya lahir
    r = await klien.post("/api/suppliers", headers=u["admin"], json={"name": "PT Benang Sembunyi", "entity_id": KSC})
    assert r.status_code == 200, r.text
    r2 = await klien.patch(f"/api/suppliers/{r.json()['id']}", headers=u["admin"], json={"data": {"name": "PT Benang Berganti"}})
    assert r2.status_code == 200, r2.text
    assert "Benang Berganti" not in await pesan("PT Benang Berganti")
    r = await klien.post("/api/suppliers", headers=u["admin"], json={"name": "PT Pewarna Sembunyi", "entity_id": KSC})
    assert r.status_code == 200, r.text
    assert "Pewarna Sembunyi" not in await pesan("PT Pewarna Sembunyi")
    await db.sales_orders.update_one({"id": "so_g2d"}, {"$set": {"refs.0.note": f"dibeli dari {PEMASOK}"}})
