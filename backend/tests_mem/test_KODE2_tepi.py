"""KODE Task 2 — tepi kode produk baru (spec `docs/superpowers/specs/2026-12-22-kode-produk-baru-design.md` §5.4–§5.7,
ruling R-9/R-10/R-12): persetujuan R&D wajib induk, peringatan pemasok beda di PO/GRN, dokumen pelanggan tersamar,
pencarian kode lama, dan impor dataset klien yang tidak boleh mengubah identitas kode induk.

* R-12 — ACC spesifikasi R&D tanpa induk → 400 `INDUK_WAJIB`; dengan induk berkode baru → varian berkode baru, dan SEMUA
  jejak (spesifikasi `product_sku`, timeline, sampel pemenang, log desain) memakai kode itu, bukan `RND-…`.
* R-9 — baris PO/GRN yang induknya ber-`supplier_id` lain dari pemasok dokumen → `peringatan` `PEMASOK_BEDA` (tidak memblokir).
* R-10 — dokumen untuk pelanggan (penawaran/SO/faktur/SJ…) mencetak kode format baru tersamar `{"origin","supplier","grade"}`
  siapa pun pencetaknya; dokumen internal (PO, label roll) mencetak kode lengkap; kode format lama tidak berubah.
* §5.7 — cari/lookup: `q` sama persis dengan salah satu `kode_lama` → produk itu, `ditemukan_lewat: "kode_lama"`.

Tiap uji berdiri sendiri: ruang nomor (PT, kategori) dipisah per uji lewat kategori uji ber-`kode2` berbeda.
"""
import uuid

import pytest
from fastapi import HTTPException

from core_utils import now_iso
from services.book_date import tanggal_buku

KANDA, KSC = "ent_kanda", "ent_ksc"
SUP_ABC, SUP_XYZ = "sup_k2_abc", "sup_k2_xyz"
YY = tanggal_buku()[2:4]
WH = "wh_k2"
TERSAMAR = "KF-WV26000001-•-•••-002"
LENGKAP = "KF-WV26000001-L-ABC-002"
LAMA = "KNWVN0012-L-NVYX-XA-XX-XX"
#: nama kategori → kode2 (satu ruang nomor per uji)
KATEGORI = {"K2 RnD": "RD", "K2 Beli": "BL", "K2 Cari": "CR", "K2 Vis": "VS", "K2 Dataset": "DS",
            "K2 Dataset Lain": "DL", "K2 RnD Lama": "RL", "K2 Cari Sales": "CQ"}
ALASAN_UJI = "Uji wajib menyusul — uji KODE Task 2"


@pytest.fixture(scope="module")
async def master(db):
    for i, (nama, kode) in enumerate(KATEGORI.items()):
        await db.product_categories.insert_one({"id": f"cat_k2_{i}", "code": nama.upper(), "name": nama, "kode2": kode,
                                                "base_unit": "meter", "status": "active", "sort_order": 90 + i})
    await db.suppliers.insert_many([
        {"id": SUP_ABC, "code": "SUP-K2001", "name": "Pemasok ABC K2", "kode_singkat": "ABC", "status": "active",
         "entity_id": KSC, "created_at": now_iso()},
        {"id": SUP_XYZ, "code": "SUP-K2002", "name": "Pemasok XYZ K2", "kode_singkat": "XYZ", "status": "active",
         "entity_id": KSC, "created_at": now_iso()},
    ])
    await db.warehouses.insert_one({"id": WH, "code": "WK2", "name": "Gudang Uji K2", "roles": ["storage"],
                                    "sharing_mode": "shared", "entity_ids": [], "entity_id": KSC, "active": True,
                                    "is_active": True, "zones": [], "created_at": now_iso()})
    pt = {e["id"]: e.get("kode_produk") async for e in db.business_entities.find({}, {"_id": 0})}
    assert pt[KANDA] == "KF", pt
    return pt


def _galat(r):
    d = r.json().get("detail")
    return d.get("code") if isinstance(d, dict) else d


def _pesan(r):
    d = r.json().get("detail")
    return d.get("message", "") if isinstance(d, dict) else str(d)


def _warna(*labels):
    return {"key": "color", "label": "Warna", "options": [{"label": x} for x in labels]}


async def _induk(klien, hdr, kategori, *, axes=None, supplier_id=SUP_ABC, generate=False, asal="lokal"):
    body = {"name": f"Kain {kategori}", "category": kategori, "fabric_type": "woven", "stage": "finished",
            "gramasi": 120, "lebar": 1.5, "base_unit": "meter", "base_price": 50000, "pt_pendaftar": KANDA,
            "asal": asal, "supplier_id": supplier_id, "axes": axes or [_warna("Merah")]}
    r = await klien.post("/api/product-templates", headers=hdr, json=body)
    assert r.status_code == 200, r.text
    tpl = r.json()
    if generate:
        r = await klien.post(f"/api/product-templates/{tpl['id']}/generate-variants", headers=hdr, json={})
        assert r.status_code == 200, r.text
    return tpl


async def _spec(db, **kw):
    sid = f"spec_k2_{uuid.uuid4().hex[:8]}"
    doc = {"id": sid, "number": f"KSC/SPEC-K2-{sid[-8:]}", "entity_id": KSC, "title": "Kain R&D K2", "status": "review",
           "lifecycle": "konsep", "category": "K2 RnD", "base_unit": "meter", "sku_hint": "RND-HINT-K2",
           "sample_type_hint": "labdip", "line_code": "",
           "target": {"stage": "finished", "fabric_type": "woven", "gramasi": 120, "lebar": 150, "grade": ""},
           "color_target": {"color_id": "", "code": "", "name": "", "hex": ""}, "design_id": "", "design_version": 0,
           "customer_id": "", "exclusive_customer_id": "", "so_id": "", "target_price": 0, "notes": "",
           "product_id": "", "sample_ids": [], "template_id": "", "target_product_id": "", "variant_attrs": {},
           "variant_options": {}, "new_axis_values": {}, "attachments": [], "refs": [], "timeline": [],
           "created_by": "Pengaju Uji K2", "submitted_by": "Pengaju Uji K2", "created_at": now_iso(),
           "updated_at": now_iso()}
    doc.update(kw)
    await db.md_specs.insert_one(dict(doc))
    return doc


async def _acc(klien, hdr, sid, **body):
    return await klien.post(f"/api/rnd/specs/{sid}/approve", headers=hdr,
                            json={"sku": "", "name": "", "price": 0, "note": "", "override_reason": ALASAN_UJI, **body})


# ─── R-12: persetujuan R&D wajib induk ────────────────────────────────────────────────────────────────────────────────

async def test_rnd_tanpa_induk_400(klien, kepala_admin, db, master):
    spec = await _spec(db)
    r = await _acc(klien, kepala_admin, spec["id"], sku="KETIKAN-K2")
    assert r.status_code == 400 and _galat(r) == "INDUK_WAJIB", r.text
    assert "induk artikel" in _pesan(r), _pesan(r)
    simpan = await db.md_specs.find_one({"id": spec["id"]}, {"_id": 0})
    assert simpan["status"] == "review" and not simpan.get("product_id") and "saga_lock" not in simpan, simpan
    assert await db.products.count_documents({"spec_id": spec["id"]}) == 0
    assert await db.products.count_documents({"sku": {"$in": ["KETIKAN-K2", "RND-HINT-K2"]}}) == 0


async def test_rnd_induk_lama_tanpa_sku_tidak_rnd(klien, kepala_admin, db, master):
    """Induk format lama (sebelum diganti kodenya): SKU wajib diketik — tidak lagi jatuh ke awalan `RND-` (R-12)."""
    await db.product_templates.insert_one({"id": "ptpl_k2_rnd_lama", "name": "Induk Lama K2", "sku_prefix": "KNWVN0098",
                                           "category": "K2 RnD Lama", "fabric_type": "woven", "stage": "finished",
                                           "base_unit": "meter", "status": "active", "axes": [], "created_at": now_iso()})
    spec = await _spec(db, template_id="ptpl_k2_rnd_lama", sku_hint="", category="K2 RnD Lama")
    r = await _acc(klien, kepala_admin, spec["id"])
    assert r.status_code == 400, r.text
    assert "Kode SKU" in _pesan(r), _pesan(r)
    assert await db.products.count_documents({"sku": {"$regex": "^RND-"}}) == 0
    assert (await db.md_specs.find_one({"id": spec["id"]}, {"_id": 0}))["status"] == "review"


async def test_rnd_dengan_induk_kode_baru(klien, kepala_admin, db, master):
    tpl = await _induk(klien, kepala_admin, "K2 RnD", axes=[_warna("Merah", "Biru")])
    biru = next(o["code"] for o in tpl["axes"][0]["options"] if o["label"] == "Biru")
    await db.design_gallery.insert_one({"id": "dsg_k2", "code": "DSG-K2", "title": "Motif K2", "status": "approved",
                                        "version": 1, "files": [], "timeline": [], "created_at": now_iso()})
    spec = await _spec(db, template_id=tpl["id"], variant_options={"color": biru}, variant_attrs={"color": "Biru"},
                       design_id="dsg_k2", design_version=1)
    await db.md_samples.insert_one({"id": "smp_k2_menang", "number": "KSC/SMP-K2", "spec_id": spec["id"],
                                    "entity_id": KSC, "status": "decided", "sample_types": ["labdip"], "rounds": [],
                                    "decision": {"supplier_id": SUP_ABC, "supplier_name": "Pemasok ABC K2",
                                                 "partner_kind": "makloon"}, "created_at": now_iso()})
    r = await _acc(klien, kepala_admin, spec["id"], sku="KETIKAN-DIABAIKAN")   # isian SKU layar lama diabaikan
    assert r.status_code == 200, r.text
    prod = r.json()["product"]
    kode = f"KF-RD{YY}000001-L-ABC-001-A"
    assert prod["sku"] == kode, prod["sku"]
    assert (prod["template_id"], prod["lifecycle"], prod["nomor_warna"]) == (tpl["id"], "disetujui", 1)
    assert prod["supplier_id"] == SUP_ABC and prod["origin"] == "lokal", "warisan induk"
    simpan = await db.md_specs.find_one({"id": spec["id"]}, {"_id": 0})
    assert simpan["status"] == "approved" and simpan["product_id"] == prod["id"]
    assert simpan["product_sku"] == kode, simpan["product_sku"]
    akhir = simpan["timeline"][-1]
    teks = " ".join(str(v) for v in akhir.values())
    assert kode in teks and "RND-" not in teks, akhir
    keputusan = (await db.md_samples.find_one({"id": "smp_k2_menang"}, {"_id": 0}))["decision"]
    assert keputusan["product_id"] == prod["id"] and keputusan["product_sku"] == kode, keputusan
    log = (await db.design_gallery.find_one({"id": "dsg_k2"}, {"_id": 0}))["timeline"]
    lahir = [e for e in log if e.get("event") == "master_product_created"]
    assert lahir and kode in str(lahir[-1]) and "RND-" not in str(lahir[-1]), log
    assert await db.products.count_documents({"sku": {"$in": ["KETIKAN-DIABAIKAN", "RND-HINT-K2"]}}) == 0
    assert await db.products.count_documents({"sku": {"$regex": "^RND-"}}) == 0


# ─── R-9: pemasok dokumen pembelian ≠ pemasok artikel ─────────────────────────────────────────────────────────────────

async def _produk_beli(db):
    """Idempoten (dipakai beberapa uji): induk berkode baru ber-pemasok ABC + induk format lama tanpa supplier_id."""
    async def _isi(coll, doc):
        await db[coll].update_one({"id": doc["id"]}, {"$setOnInsert": doc}, upsert=True)
    await _isi("product_templates", {"id": "ptpl_k2_beli", "name": "Induk Beli K2", "category": "K2 Beli",
                                     "sku_prefix": f"KF-BL{YY}000001-L-ABC", "pt_pendaftar": KANDA,
                                     "supplier_id": SUP_ABC, "supplier": "Pemasok ABC K2", "origin": "lokal",
                                     "status": "active", "axes": [], "created_at": now_iso()})
    await _isi("product_templates", {"id": "ptpl_k2_beli_lama", "name": "Induk Beli Lama K2", "category": "K2 Beli",
                                     "sku_prefix": "KNWVN0097", "supplier": "Internal", "status": "active",
                                     "axes": [], "created_at": now_iso()})
    for pid, sku, tid in (("prod_k2_beli", f"KF-BL{YY}000001-L-ABC-001", "ptpl_k2_beli"),
                          ("prod_k2_beli_lama", "KNWVN0097-L-HTMX-XA-XX-XX", "ptpl_k2_beli_lama")):
        await _isi("products", {"id": pid, "sku": sku, "name": f"Kain {pid}", "template_id": tid,
                                "stage": "finished", "fabric_type": "woven", "base_unit": "meter", "grade": "A",
                                "status": "active", "lifecycle": "produksi", "price": 1000, "created_at": now_iso()})


def _po(supplier_id, *pids):
    return {"supplier_id": supplier_id, "entity_id": KSC, "warehouse_id": WH, "route_reason": "uji KODE2",
            "items": [{"product_id": p, "quantity": 10, "price": 20_000, "unit": "meter", "expected_grade": "A"}
                      for p in pids]}


async def test_po_pemasok_beda_peringatan(klien, kepala_admin, db, master):
    await _produk_beli(db)
    r = await klien.post("/api/purchase-orders", headers=kepala_admin, json=_po(SUP_XYZ, "prod_k2_beli", "prod_k2_beli_lama"))
    assert r.status_code == 200, r.text   # tidak memblokir
    po = r.json()
    ada = po["peringatan"]
    assert [(p["kode"], p["produk"], p["pemasok_artikel"]) for p in ada] == \
        [("PEMASOK_BEDA", f"KF-BL{YY}000001-L-ABC-001", "Pemasok ABC K2")], ada
    assert ada[0]["product_id"] == "prod_k2_beli" and ada[0]["pesan"], ada
    r = await klien.get(f"/api/purchase-orders/{po['id']}", headers=kepala_admin)
    assert r.status_code == 200 and [p["produk"] for p in r.json()["peringatan"]] == [f"KF-BL{YY}000001-L-ABC-001"], r.text
    # pemasok dokumen = pemasok artikel → tanpa peringatan; induk format lama (tanpa supplier_id) tidak diperiksa
    r = await klien.post("/api/purchase-orders", headers=kepala_admin, json=_po(SUP_ABC, "prod_k2_beli", "prod_k2_beli_lama"))
    assert r.status_code == 200 and r.json()["peringatan"] == [], r.text
    # GRN: mitra XYZ, baris ke tugas PO produk berinduk pemasok ABC → peringatan yang sama
    r = await klien.post("/api/goods-receipts", headers=kepala_admin,
                         json={"partner_type": "supplier", "partner_id": SUP_XYZ, "warehouse_id": WH})
    assert r.status_code == 200, r.text
    gid = r.json()["id"]
    assert r.json()["peringatan"] == []
    await db.goods_receipts.update_one({"id": gid}, {"$set": {"lines": [{
        "id": "ln_k2", "line_no": 1, "target": {"type": "po_task", "task_id": "tsk_k2", "po_id": po["id"],
                                                "po_number": po["po_number"], "product_id": "prod_k2_beli",
                                                "sku": f"KF-BL{YY}000001-L-ABC-001", "unit": "meter"}}]}})
    r = await klien.get(f"/api/goods-receipts/{gid}", headers=kepala_admin)
    assert r.status_code == 200, r.text
    assert [(p["kode"], p["pemasok_artikel"]) for p in r.json()["peringatan"]] == [("PEMASOK_BEDA", "Pemasok ABC K2")]


async def test_po_tanpa_supplier_id_tanpa_peringatan(klien, kepala_admin, db, master):
    """PO pemasok ketik bebas (tanpa `supplier_id`) tidak bisa dibandingkan → tanpa peringatan (dulu setiap baris)."""
    await _produk_beli(db)
    body = {**_po("", "prod_k2_beli", "prod_k2_beli_lama"), "supplier_name": "Toko Kain Bebas K2"}
    r = await klien.post("/api/purchase-orders", headers=kepala_admin, json=body)
    assert r.status_code == 200, r.text
    assert r.json()["supplier_id"] == "" and r.json()["peringatan"] == [], r.json()["peringatan"]
    r = await klien.get(f"/api/purchase-orders/{r.json()['id']}", headers=kepala_admin)
    assert r.status_code == 200 and r.json()["peringatan"] == [], r.text


async def test_peringatan_tanpa_nama_pemasok_untuk_peran_tanpa_visibilitas(klien, kepala_admin, akun, sesi, db, master,
                                                                          peran_tanpa_acuan):
    """Peran tanpa `field_visibility.supplier` tetap mendapat peringatan PEMASOK_BEDA, tetapi tanpa nama/id pemasok
    artikel (juga tidak di `pesan`) — di PO maupun GRN."""
    await _produk_beli(db)
    po_id, gid = await _po_dan_grn_beda(klien, kepala_admin, db)
    peran = await peran_tanpa_acuan({"purchase_order": ["view"], "goods_receipt": ["view"], "product": ["view"],
                                     "field_visibility": ["grade", "lot", "origin"]}, label="Uji K2 Beli Tanpa Pemasok")
    h = await sesi(await akun(peran))
    for jalur in (f"/api/purchase-orders/{po_id}", f"/api/goods-receipts/{gid}"):
        r = await klien.get(jalur, headers=h)
        assert r.status_code == 200, (jalur, r.text)
        assert "supplier" in r.headers.get("x-kn-fields-hidden", "").split(",")
        ada = r.json()["peringatan"]
        assert [p["kode"] for p in ada] == ["PEMASOK_BEDA"], (jalur, ada)
        assert not {"pemasok_artikel", "pemasok_artikel_id"} & set(ada[0]), (jalur, ada)
        assert "pemasok lain" in ada[0]["pesan"] and "Pemasok ABC K2" not in r.text and SUP_ABC not in r.text, jalur
    # admin tetap melihat nama pemasok artikel
    r = await klien.get(f"/api/purchase-orders/{po_id}", headers=kepala_admin)
    assert r.json()["peringatan"][0]["pemasok_artikel"] == "Pemasok ABC K2"


async def _po_dan_grn_beda(klien, kepala_admin, db):
    r = await klien.post("/api/purchase-orders", headers=kepala_admin, json=_po(SUP_XYZ, "prod_k2_beli"))
    assert r.status_code == 200, r.text
    po = r.json()
    r = await klien.post("/api/goods-receipts", headers=kepala_admin,
                         json={"partner_type": "supplier", "partner_id": SUP_XYZ, "warehouse_id": WH})
    assert r.status_code == 200, r.text
    gid = r.json()["id"]
    await db.goods_receipts.update_one({"id": gid}, {"$set": {"lines": [{
        "id": "ln_k2b", "line_no": 1, "target": {"type": "po_task", "task_id": "tsk_k2b", "po_id": po["id"],
                                                 "po_number": po["po_number"], "product_id": "prod_k2_beli",
                                                 "sku": f"KF-BL{YY}000001-L-ABC-001", "unit": "meter"}}]}})
    return po["id"], gid


# ─── R-10: dokumen pelanggan tersamar, dokumen internal lengkap ───────────────────────────────────────────────────────

async def _so_cetak(db, sales_id="", items=None):
    oid = f"so_k2_{uuid.uuid4().hex[:6]}"
    items = items or [{"product_id": "prod_k2_pdf", "sku": LENGKAP, "product_name": "Kain Cetak K2 Biru",
                       "quantity": 10, "unit": "meter", "price": 1000, "line_total": 10000},
                      {"product_id": "prod_k2_pdf_lama", "sku": LAMA, "product_name": "Kain Cetak Lama K2",
                       "quantity": 5, "unit": "meter", "price": 1000, "line_total": 5000}]
    await db.sales_orders.insert_one({"id": oid, "number": f"KSC/SO-K2-{oid[-8:]}", "entity_id": KSC,
                                      "customer_name": "Toko Cetak K2", "status": "approved", "sales_id": sales_id,
                                      "grand_total": 15000.0, "total_amount": 15000.0, "items": items,
                                      "created_at": now_iso()})
    return oid


async def _html(klien, hdr, jenis, sid):
    r = await klien.get(f"/api/pdf/render/{jenis}/{sid}?format=html", headers=hdr)
    assert r.status_code == 200, (jenis, r.text[:500])
    return r.text


async def test_pdf_so_kode_tersamar(klien, kepala_admin, db, master):
    oid = await _so_cetak(db)
    for jenis in ("sales_order", "quotation", "invoice"):
        html = await _html(klien, kepala_admin, jenis, oid)
        assert TERSAMAR in html, jenis
        assert "-ABC-" not in html and LENGKAP not in html, jenis
        assert LAMA in html, f"{jenis}: kode format lama tidak berubah (admin melihat lengkap seperti sekarang)"
    # bentuk SJ/daftar kemasan & rekap: semua teks kode format baru tersamar
    from services import pdf_resolvers as pr
    assert {"quotation", "sales_order", "invoice", "tax_invoice", "shipment", "delivery_note"} <= pr.DOKUMEN_PELANGGAN
    assert not {"purchase_order", "goods_receipt", "po_receipt", "transfer", "picking_list", "put_away"} & pr.DOKUMEN_PELANGGAN
    sj = pr.samarkan_kode_pelanggan({"items": [{"kode": f"{LENGKAP}-B", "nama": "Kain"}],
                                     "appendix": [{"items": [{"kode": LENGKAP}, {"kode": LAMA}]}],
                                     "notes": f"Ganti {LENGKAP} bila habis", "number": "KSC/SJ-1"})
    assert sj["items"][0]["kode"] == f"{TERSAMAR}-••" and sj["appendix"][0]["items"][0]["kode"] == f"{TERSAMAR}-••"
    assert sj["appendix"][0]["items"][1]["kode"] == LAMA and sj["notes"] == f"Ganti {TERSAMAR}-•• bila habis"
    assert sj["number"] == "KSC/SJ-1"
    # dokumen internal: PO ke pemasok mencetak kode lengkap
    await db.purchase_orders.insert_one({"id": "po_k2_cetak", "po_number": "KSC/PO-K2-C", "entity_id": KSC,
                                         "supplier_id": SUP_ABC, "supplier_name": "Pemasok ABC K2", "status": "approved",
                                         "items": [{"product_id": "prod_k2_pdf", "sku": LENGKAP, "product_name": "Kain",
                                                    "quantity": 1, "unit": "meter", "price": 1, "line_total": 1}],
                                         "grand_total": 1.0, "created_at": now_iso()})
    assert LENGKAP in await _html(klien, kepala_admin, "purchase_order", "po_k2_cetak")


async def test_label_roll_kode_lengkap(db, master):
    """Label roll RFID 70×22 (tag & label teks) mencetak kode lengkap — gudang membedakan pemasok (R-10). Label QR 58×40
    tidak diuji di sini: baris kodenya memang dipotong 25 karakter sejak dulu (lihat laporan Task 2, kekhawatiran)."""
    from services import rfid_print_service as rps
    roll = {"id": "roll_k2_label", "roll_no": "RL-K2-LBL", "length_remaining": 50.0, "unit": "meter", "grade": "B",
            "lot": "LOT-1", "owner_entity_id": KSC}
    for sku in (LENGKAP, f"{LENGKAP}-BS"):
        prod = {"id": "prod_k2_pdf", "name": "Kain Cetak K2 Biru", "sku": sku, "color": "BIRU", "color_code": "8A",
                "origin": "lokal", "_template": {"name": "Kain Cetak K2", "origin": "lokal"}}
        for kind in ("rfid_tag", "rfid_label"):
            it = rps._new_item(kind, roll, tag={"id": "tag_k2", "epc": "E2" + "0" * 22}, product_name=prod["name"],
                               sku=sku, product=prod, pt_code="KSC")
            assert it["sku"] == sku and it["label"]["sku"] == sku, kind
            assert f"^FDKSC _C2_B7 {sku}^FS" in it["zpl"] and "•" not in it["zpl"], (kind, it["zpl"])


# ─── §5.7: pencarian & lookup mengenali kode lama ─────────────────────────────────────────────────────────────────────

async def _produk_cari(db):
    await db.products.insert_one({"id": "prod_k2_cari", "sku": f"KF-CR{YY}000001-L-ABC-001", "name": "Kain Cari K2",
                                  "kode_lama": [LAMA, "TMP-K2-0001"], "stage": "finished", "fabric_type": "woven",
                                  "base_unit": "meter", "grade": "A", "status": "active", "lifecycle": "produksi",
                                  "price": 1000, "category": "K2 Cari", "created_at": now_iso()})
    await db.products.insert_one({"id": "prod_k2_cari_lain", "sku": "KNWVN0012-L-NVYX-XA-XX-X2", "name": "Kain Lain K2",
                                  "stage": "finished", "fabric_type": "woven", "base_unit": "meter", "grade": "A",
                                  "status": "active", "lifecycle": "produksi", "price": 1000, "created_at": now_iso()})
    await db.inventory_rolls.insert_one({"id": "roll_k2_cari", "roll_no": "RL-K2-0001", "product_id": "prod_k2_cari",
                                         "owner_entity_id": KSC, "warehouse_id": WH, "status": "available",
                                         "length_remaining": 50.0, "length_initial": 50.0, "unit": "meter",
                                         "created_at": now_iso()})


async def test_cari_kode_lama(klien, kepala_admin, db, master):
    await _produk_cari(db)
    baru = f"KF-CR{YY}000001-L-ABC-001"
    from services import kode_produk_service as kps   # satu aturan huruf: keduanya dibandingkan HURUF BESAR
    assert kps.kueri_kode_lama(" tmp-k2-0001 ") == {"kode_lama": "TMP-K2-0001"} and kps.kueri_kode_lama(" ") is None
    assert kps.cocok_kode_lama({"kode_lama": ["TMP-K2-0001"]}, "tmp-k2-0001 ")
    assert not kps.cocok_kode_lama({"kode_lama": ["TMP-K2-0001"]}, "TMP-K2-000")
    for q in (LAMA, "tmp-k2-0001", " TMP-K2-0001 "):
        r = await klien.get("/api/products", headers=kepala_admin, params={"q": q})
        assert r.status_code == 200, r.text
        assert [(p["id"], p["sku"], p.get("ditemukan_lewat")) for p in r.json()] == \
            [("prod_k2_cari", baru, "kode_lama")], (q, r.json())
    r = await klien.get("/api/products", headers=kepala_admin, params={"q": "KF-CR"})   # cari SKU biasa (sebagian)
    assert [(p["id"], p.get("ditemukan_lewat")) for p in r.json()] == [("prod_k2_cari", None)], r.json()
    r = await klien.get("/api/products", headers=kepala_admin, params={"q": "TMP-K2"})   # kode lama: cocok PERSIS saja
    assert r.json() == [], r.json()
    # daftar roll (array & berhalaman) + kelompok roll
    r = await klien.get("/api/inventory/rolls", headers=kepala_admin, params={"q": "TMP-K2-0001"})
    assert r.status_code == 200, r.text
    assert [(x["id"], x["sku"], x.get("ditemukan_lewat")) for x in r.json()] == [("roll_k2_cari", baru, "kode_lama")]
    r = await klien.get("/api/inventory/rolls", headers=kepala_admin, params={"q": LAMA, "page": 1, "page_size": 10})
    assert [(x["id"], x.get("ditemukan_lewat")) for x in r.json()["items"]] == [("roll_k2_cari", "kode_lama")], r.text
    r = await klien.get("/api/inventory/roll-groups", headers=kepala_admin, params={"q": LAMA})
    assert r.status_code == 200, r.text
    assert [(g["product_id"], g["sku"], g.get("ditemukan_lewat")) for g in r.json()["groups"]] == \
        [("prod_k2_cari", baru, "kode_lama")], r.json()
    # lookup HP gudang (C5): kode lama bukan roll → 404 yang menyebut produknya; nomor roll tetap jalan
    from services import handheld_tags as tags
    from services.handheld_core import HandheldCtx
    ctx = HandheldCtx({"id": "dev_k2", "code": "C5-K2"}, {"id": "u_k2", "name": "Operator K2"}, [KSC],
                      [{"id": WH, "name": "Gudang Uji K2"}], None)
    with pytest.raises(HTTPException) as e:
        await tags.lookup(ctx, "tmp-k2-0001")
    d = e.value.detail
    assert e.value.status_code == 404 and d["code"] == "ROLL_NOT_FOUND", d
    assert d["details"]["ditemukan_lewat"] == "kode_lama" and d["details"]["produk"]["sku"] == baru, d
    assert baru in d["message"] and "kode lama" in d["message"], d
    hasil = await tags.lookup(ctx, "RL-K2-0001")
    assert hasil["roll"]["id"] == "roll_k2_cari" and hasil["sku"] == baru
    # katalog Daftar Awal C5 (cache offline) & impor barang pemasok berbasis SKU
    from services import handheld_tasks as hts
    kat = await hts.catalog(ctx, q=LAMA)
    assert [(p["id"], p.get("ditemukan_lewat")) for p in kat["products"]] == [("prod_k2_cari", "kode_lama")], kat
    assert LAMA in next(p for p in (await hts.catalog(ctx))["products"] if p["id"] == "prod_k2_cari")["kode_lama"]
    from services import supplier_item_service as sis
    assert (await sis._resolve_product(sku="TMP-K2-0001"))["id"] == "prod_k2_cari"


# ─── sales tidak melihat pemasok/asal; admin sales melihat ────────────────────────────────────────────────────────────

async def test_sales_tidak_lihat_pemasok_di_daftar_dan_rincian(klien, kepala_admin, akun, sesi, db, master):
    tpl = await _induk(klien, kepala_admin, "K2 Vis", axes=[_warna("Hitam")], generate=True)
    prod = await db.products.find_one({"template_id": tpl["id"]}, {"_id": 0})
    kode, samar = f"KF-VS{YY}000001-L-ABC-001-A", f"KF-VS{YY}000001-•-•••-001-••"
    assert prod["sku"] == kode
    sales, sa = await akun("sales"), await akun("sales_admin")
    h_sales, h_sa = await sesi(sales), await sesi(sa)
    oid = await _so_cetak(db, sales_id=sales["id"], items=[{"product_id": prod["id"], "sku": kode,
                                                            "product_name": prod["name"], "quantity": 3, "unit": "meter",
                                                            "price": 1000, "line_total": 3000}])
    rahasia = {"supplier", "supplier_id", "supplier_name", "origin"}

    r = await klien.get("/api/products", headers=h_sales)
    assert r.status_code == 200, r.text
    baris = next(p for p in r.json() if p["id"] == prod["id"])
    assert baris["sku"] == samar and not rahasia & set(baris), baris
    assert "-ABC-" not in str(baris) and "Pemasok ABC" not in str(baris)
    r = await klien.get(f"/api/products/{prod['id']}", headers=h_sales)
    assert r.status_code == 200 and r.json()["sku"] == samar and not rahasia & set(r.json()), r.text
    assert "-ABC-" not in r.text and "Pemasok ABC" not in r.text
    r = await klien.get(f"/api/sales-orders/{oid}", headers=h_sales)
    assert r.status_code == 200, r.text
    assert r.json()["items"][0]["sku"] == samar and "-ABC-" not in r.text, r.text
    html = await _html(klien, h_sales, "sales_order", oid)
    assert samar in html and "-ABC-" not in html

    r = await klien.get(f"/api/products/{prod['id']}", headers=h_sa)
    assert r.status_code == 200, r.text
    assert (r.json()["sku"], r.json()["supplier_id"], r.json()["origin"]) == (kode, SUP_ABC, "lokal")
    baris = next(p for p in (await klien.get("/api/products", headers=h_sa)).json() if p["id"] == prod["id"])
    assert baris["sku"] == kode and baris["supplier"] == "Pemasok ABC K2"
    r = await klien.get(f"/api/sales-orders/{oid}", headers=h_sa)
    assert r.status_code == 200 and r.json()["items"][0]["sku"] == kode, r.text
    html = await _html(klien, h_sa, "sales_order", oid)   # dokumen pelanggan: tersamar walau admin sales
    assert samar in html and kode not in html


# ─── impor dataset klien tidak mengubah identitas kode induk ──────────────────────────────────────────────────────────

async def test_dataset_klien_tidak_mengubah_identitas_kode(klien, kepala_admin, db, master):
    from services import client_dataset_service as cds
    tpl = await _induk(klien, kepala_admin, "K2 Dataset")
    rows = [{"kode_artikel": tpl["sku_prefix"], "kategori": "K2 Dataset Lain"},
            {"kode_artikel": tpl["sku_prefix"], "kategori": "k2 dataset", "tahap": "finished"}]
    rep = await cds.dry_run(rows)
    assert rep["rows"][0]["status"] == "error" and "terkunci" in " ".join(rep["rows"][0]["errors"]), rep["rows"][0]
    assert rep["rows"][1]["status"] != "error", rep["rows"][1]   # nilai sama (beda huruf besar) = bukan perubahan
    assert tpl["id"] not in rep["plan"]["templates"], rep["plan"]
    batch = await cds.save_batch(rows, rep, "uji-k2.csv", "Uji K2")
    out = await cds.commit(batch["id"], "Uji K2")
    assert out["summary"]["error"] == 1, out
    assert (await db.product_templates.find_one({"id": tpl["id"]}, {"_id": 0}))["category"] == "K2 Dataset"

    # induk lama berubah jadi kode baru (ganti kode Task 4) SESUDAH uji kering → terapkan menolak baris itu
    await db.product_templates.insert_one({"id": "ptpl_k2_ds_a", "name": "Induk Dataset A K2", "sku_prefix": "KNDSA0001",
                                           "category": "K2 Dataset", "stage": "grey", "fabric_type": "woven",
                                           "status": "active", "axes": [], "created_at": now_iso()})
    rows_a = [{"kode_artikel": "KNDSA0001", "kategori": "K2 Dataset Lain"}]
    rep = await cds.dry_run(rows_a)
    assert rep["plan"]["templates"] == {"ptpl_k2_ds_a": {"category": "K2 Dataset Lain"}}, rep["plan"]
    batch = await cds.save_batch(rows_a, rep, "uji-k2-a.csv", "Uji K2")
    await db.product_templates.update_one({"id": "ptpl_k2_ds_a"}, {"$set": {
        "sku_prefix": f"KF-DS{YY}000009-L-ABC", "kode_lama": ["KNDSA0001"], "pt_pendaftar": KANDA, "origin": "lokal",
        "supplier_id": SUP_ABC}})
    out = await cds.commit(batch["id"], "Uji K2")
    assert out["summary"]["error"] == 1, out
    assert (await db.product_templates.find_one({"id": "ptpl_k2_ds_a"}, {"_id": 0}))["category"] == "K2 Dataset"

    # batalkan impor lama SESUDAH induknya diganti kodenya → kategori (identitas kode) tidak ditulis ulang, tahap dipulihkan
    await db.product_templates.insert_one({"id": "ptpl_k2_ds_b", "name": "Induk Dataset B K2", "sku_prefix": "KNDSB0001",
                                           "category": "K2 Dataset", "stage": "grey", "fabric_type": "woven",
                                           "status": "active", "axes": [], "created_at": now_iso()})
    rows_b = [{"kode_artikel": "KNDSB0001", "kategori": "K2 Dataset Lain", "tahap": "finished"}]
    rep = await cds.dry_run(rows_b)
    batch = await cds.save_batch(rows_b, rep, "uji-k2-b.csv", "Uji K2")
    out = await cds.commit(batch["id"], "Uji K2")
    assert out["summary"]["ok"] == 1, out
    b = await db.product_templates.find_one({"id": "ptpl_k2_ds_b"}, {"_id": 0})
    assert (b["category"], b["stage"]) == ("K2 Dataset Lain", "finished")
    await db.product_templates.update_one({"id": "ptpl_k2_ds_b"}, {"$set": {
        "sku_prefix": f"KF-DL{YY}000007-L-ABC", "kode_lama": ["KNDSB0001"], "pt_pendaftar": KANDA, "origin": "lokal",
        "supplier_id": SUP_ABC}})
    hasil = await cds.rollback(batch["id"], "Uji K2")
    b = await db.product_templates.find_one({"id": "ptpl_k2_ds_b"}, {"_id": 0})
    assert (b["category"], b["stage"]) == ("K2 Dataset Lain", "grey"), b
    assert hasil["identitas_dilewati"] == [{"template_id": "ptpl_k2_ds_b", "kode": f"KF-DL{YY}000007-L-ABC",
                                            "fields": ["category"]}], hasil
    # file klien lama (kode artikel lama) tetap menemukan induk yang sudah diganti kodenya
    rep = await cds.dry_run([{"kode_artikel": "KNDSB0001", "tahap": "finished"}])
    assert rep["plan"]["templates"] == {"ptpl_k2_ds_b": {"stage": "finished"}}, rep["rows"]


# ─── R-11: cari bebas sales tidak menjadi penyaring asal/pemasok/grade/lot ────────────────────────────────────────────

async def test_sales_cari_tidak_membocorkan_asal_pemasok(klien, kepala_admin, akun, sesi, db, master):
    """`q` sales dicocokkan pada kode TERSAMAR: `-I-` (asal impor) dan `-ABC-` (pemasok) tidak menemukan apa pun di daftar
    produk, daftar & kelompok roll, dan katalog C5; lot/grade roll juga tidak bisa dicari. Admin sales tetap menemukannya.
    Sales tetap bisa mencari dengan bagian kode yang terlihat, atau kode tersamar yang disalin dari layarnya."""
    impor = await _induk(klien, kepala_admin, "K2 Cari Sales", asal="impor", generate=True)
    await _induk(klien, kepala_admin, "K2 Cari Sales", supplier_id=SUP_XYZ, generate=True)
    p_impor = await db.products.find_one({"template_id": impor["id"]}, {"_id": 0})
    kode = f"KF-CQ{YY}000001-I-ABC-001-A"
    assert p_impor["sku"] == kode
    await db.inventory_rolls.insert_one({"id": "roll_k2_cq", "roll_no": "RL-K2-CQ1", "product_id": p_impor["id"],
                                         "owner_entity_id": KSC, "warehouse_id": WH, "status": "available",
                                         "length_remaining": 20.0, "length_initial": 20.0, "unit": "meter",
                                         "lot": "LOT-RAHASIA-K2", "grade": "B", "created_at": now_iso()})
    sales, sa = await akun("sales"), await akun("sales_admin")
    h_sales, h_sa = await sesi(sales), await sesi(sa)
    from services import handheld_tasks as hts
    from services.handheld_core import HandheldCtx

    def _ctx(user):
        return HandheldCtx({"id": "dev_k2", "code": "C5-K2"}, user, [KSC], [{"id": WH, "name": "Gudang Uji K2"}], None)

    async def _produk(h, q):
        r = await klien.get("/api/products", headers=h, params={"q": q})
        assert r.status_code == 200, r.text
        return [p["id"] for p in r.json()]

    async def _roll(h, q):
        r = await klien.get("/api/inventory/rolls", headers=h, params={"q": q})
        assert r.status_code == 200, r.text
        return [x["id"] for x in r.json()]

    async def _kelompok(h, q):
        r = await klien.get("/api/inventory/roll-groups", headers=h, params={"q": q})
        assert r.status_code == 200, r.text
        return [g["product_id"] for g in r.json()["groups"]]

    for q in ("-I-", "-ABC-", "I-ABC", "-i-abc-"):
        assert await _produk(h_sales, q) == [], q
        assert await _roll(h_sales, q) == [], q
        assert [p["id"] for p in (await hts.catalog(_ctx(sales), q=q))["products"]] == [], q
    assert (await klien.get("/api/inventory/roll-groups", headers=h_sales, params={"q": "K2"})).status_code == 403   # STOK-1 — per lot dan per rak: gudang
    for q in ("LOT-RAHASIA-K2", "rahasia-k2"):   # lot roll tersembunyi dari sales → bukan kunci cari
        assert await _roll(h_sales, q) == [], q
    # bagian kode yang terlihat & kode tersamar dari layar sales tetap menemukan produknya
    for q in (f"KF-CQ{YY}000001", f"KF-CQ{YY}000001-•-•••-001-••", "Kain K2 Cari Sales"):
        assert p_impor["id"] in await _produk(h_sales, q), q
        assert "roll_k2_cq" in await _roll(h_sales, q), q
    assert [p["id"] for p in (await hts.catalog(_ctx(sales), q=f"KF-CQ{YY}000001"))["products"]] == [p_impor["id"]]

    # admin sales (visibilitas asal & pemasok) tetap menemukannya lewat segmen itu
    for q in ("-I-", "-ABC-", "I-ABC"):
        assert p_impor["id"] in await _produk(h_sa, q), q
        assert "roll_k2_cq" in await _roll(h_sa, q), q
        assert p_impor["id"] in await _kelompok(h_sa, q), q
        assert p_impor["id"] in [p["id"] for p in (await hts.catalog(_ctx(sa), q=q))["products"]], q
    assert "roll_k2_cq" in await _roll(h_sa, "LOT-RAHASIA-K2")
    assert p_impor["id"] not in await _produk(h_sa, "-XYZ-")   # pemasok lain tidak ikut
