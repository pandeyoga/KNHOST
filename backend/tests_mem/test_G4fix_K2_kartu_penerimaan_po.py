"""Perbaikan tinjauan akhir G4 — Kartu I-2: kolom "PO" dan pencarian nomor PO di kartu pemasok › Penerimaan membaca bentuk
dokumen yang benar-benar ditulis aplikasi.

Penulis GRN (`goods_receipt_service.create_grn`, `POST /api/goods-receipts`) menaruh nomor PO di `dn.po_refs` (kepala SJ
pemasok; OCR menimpanya dengan teks tercetak) dan id PO di `source.po_ids`; baris yang dicocokkan ke tugas PO membawa
`lines[].target.po_number`. Akar `po_refs` tidak pernah ditulis (dulu kartu membacanya → kolom PO selalu "—", cari nomor
PO tidak menemukan apa pun; probe peninjau `probe-kartu/test_probe_kartu_penerimaan.py`).

Fixture: pemasok + gudang + dua PO + tugas inbound (prasyarat pintu GRN). Alur: GRN dibuat lewat API.
Hitung tangan:
  U1  GRN dibuka dari PO-G4K2-01 → po_numbers = ["PO-G4K2-01"]; cari "PO-G4K2-01" → 1.
  U2  GRN tanpa PO di kepala (dibuka dari daftar), satu baris dicocokkan ke tugas PO-G4K2-02 → ["PO-G4K2-02"]; cari
      "G4K2-02" → 1 (GRN U1 tidak ikut).
  U3  `dn.po_refs` hasil OCR berisi teks tercetak "PO 77/XI" + kepala dari PO-G4K2-01 → ["PO-G4K2-01", "PO 77/XI"];
      cari "77/XI" menemukannya; cari nomor PO dari `source.po_ids` walau `dn.po_refs` tidak memuatnya.
"""
import pytest

pytestmark = pytest.mark.anyio
SEKARANG = "2026-11-20T03:00:00+00:00"
SUP = "sup_g4k2"


@pytest.fixture(scope="module")
async def siap(db):
    await db.suppliers.insert_one({"id": SUP, "code": "G4K2", "name": "Pemasok G4 K2", "entity_id": "ent_ksc",
                                   "status": "active", "created_at": SEKARANG})
    await db.warehouses.insert_one({"id": "wh_g4k2", "code": "WG4K2", "name": "Gudang G4 K2", "active": True,
                                    "entity_id": "ent_ksc", "created_at": SEKARANG})
    for n in ("01", "02"):
        await db.purchase_orders.insert_one({"id": f"po_g4k2_{n}", "po_number": f"PO-G4K2-{n}", "entity_id": "ent_ksc",
                                             "supplier_id": SUP, "supplier_name": "Pemasok G4 K2",
                                             "status": "approved", "warehouse_id": "wh_g4k2", "items": [],
                                             "grand_total": 1000.0, "created_at": SEKARANG})
        await db.wms_tasks.insert_one({"id": f"tsk_g4k2_{n}", "po_id": f"po_g4k2_{n}", "po_number": f"PO-G4K2-{n}",
                                       "flow_type": "inbound", "status": "waiting_goods", "entity_id": "ent_ksc",
                                       "warehouse_id": "wh_g4k2", "created_at": SEKARANG})
    return {}


async def _grn(klien, h, db, **isi):
    r = await klien.post("/api/goods-receipts", headers=h, json={"partner_type": "supplier", "partner_id": SUP, **isi})
    assert r.status_code == 200, r.text
    return await db.goods_receipts.find_one({"id": r.json()["id"]}, {"_id": 0})


async def _kartu(klien, h, **params):
    r = await klien.get(f"/api/suppliers/{SUP}/card/penerimaan", headers=h, params=params)
    assert r.status_code == 200, r.text
    return r.json()


async def test_K2_U1_grn_dari_po_memuat_nomor_po(klien, kepala_admin, db, siap):
    grn = await _grn(klien, kepala_admin, db, po_ids=["po_g4k2_01"])
    # Bentuk dokumen penulis nyata: nomor PO di dn.po_refs, id PO di source.po_ids, TANPA akar po_refs.
    assert grn["dn"]["po_refs"] == ["PO-G4K2-01"] and grn["source"]["po_ids"] == ["po_g4k2_01"]
    assert "po_refs" not in grn
    siap["U1"] = grn["id"]
    row = next(x for x in (await _kartu(klien, kepala_admin))["items"] if x["id"] == grn["id"])
    assert row["po_numbers"] == ["PO-G4K2-01"], row
    cari = await _kartu(klien, kepala_admin, q="PO-G4K2-01")
    assert [x["id"] for x in cari["items"]] == [grn["id"]] and cari["total"] == 1, cari


async def test_K2_U2_baris_dicocokkan_ke_tugas_po(klien, kepala_admin, db, siap):
    grn = await _grn(klien, kepala_admin, db, warehouse_id="wh_g4k2")
    assert grn["source"]["po_ids"] == [] and grn["dn"]["po_refs"] == []
    await db.goods_receipts.update_one({"id": grn["id"]}, {"$set": {"lines": [{
        "id": "ln1", "target": {"type": "po_task", "task_id": "tsk_g4k2_02", "po_id": "po_g4k2_02",
                                "po_number": "PO-G4K2-02", "product_name": "Kain B", "unit": "yard"},
        "counted": {"qty": 10, "rolls": 1}}]}})   # bentuk `goods_receipt_service.resolve_target` (po_task)
    row = next(x for x in (await _kartu(klien, kepala_admin))["items"] if x["id"] == grn["id"])
    assert row["po_numbers"] == ["PO-G4K2-02"], row
    cari = await _kartu(klien, kepala_admin, q="G4K2-02")
    assert [x["id"] for x in cari["items"]] == [grn["id"]], cari


async def test_K2_U3_teks_ocr_dan_id_po_kepala(klien, kepala_admin, db, siap):
    await db.goods_receipts.update_one({"id": siap["U1"]}, {"$set": {"dn.po_refs": ["PO 77/XI"]}})   # OCR menimpa
    row = next(x for x in (await _kartu(klien, kepala_admin))["items"] if x["id"] == siap["U1"])
    assert row["po_numbers"] == ["PO-G4K2-01", "PO 77/XI"], row
    assert [x["id"] for x in (await _kartu(klien, kepala_admin, q="77/XI"))["items"]] == [siap["U1"]]
    # nomor PO dari `source.po_ids` tetap ditemukan walau kepala SJ tidak lagi memuatnya
    assert [x["id"] for x in (await _kartu(klien, kepala_admin, q="PO-G4K2-01"))["items"]] == [siap["U1"]]
