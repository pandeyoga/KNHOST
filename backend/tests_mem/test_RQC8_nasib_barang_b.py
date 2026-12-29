"""RQC-T8 — regresi pemecahan roll cutloss: `return_cutloss_split_service.execute(..., good_to_stock=False)` (bawaan)
tetap perilaku lama untuk retur ALUR LAMA, dan pintu lama menolak retur qc2.

Cermin uji hidup `backend/tests/test_cut01_cutloss_split.py` (server + Mongo nyata, tidak jalan di kontainer uji) di
mongomock: retur lama `inspected`, roll karantina 120 yd biaya 30.000.

Hitung tangan:
  U10 cacat 45–60 BS → potongan baik 45 + 60 yd `hold` (kirim balik, grade A), BS 15 yd `available` grade BS bernilai
      15 × 30.000 = 450.000 (TANPA penurunan nilai — jalur lama); Surat Jalan potongan baik = 2 roll.
  U11 cacat 20 yd dibuang → potongan 20 yd `damaged` + jurnal 20 × 30.000 = 600.000.
  U12 retur qc2, roll 120 yd dijual grade A, QC: potong 10–20 BS, potongan baik grade B (harga daftar 50.000):
      baik 0–10 & 20–120: 50.000 × (100 − 70) % = 15.000/yd ≤ buku 30.000 → 10 × 15.000 = 150.000 dan
      100 × 15.000 = 1.500.000 (biaya 15.000); BS 10 yd: 45.000 > 30.000 → 30.000 × 10 = 300.000 (biaya 0).
"""
import uuid
from typing import Any, Dict, Tuple

from core_utils import now_iso

ADMIN = "admin@kainnusantara.id"
PINTU_LAMA = ("Retur pemeriksaan dua tahap: potong bagian cacat lewat Terapkan nasib di panel Nasib barang (potongan "
              "baik masuk stok).")
SUDAH_STOK = "Potongan baik retur ini sudah masuk stok — tidak dikirim balik ke pelanggan."


async def _seed(db, entri: Dict[str, Any], **ret_kw: Any) -> Tuple[str, Dict[str, Any]]:
    """Retur (bawaan: alur lama `inspected`) + roll karantina 120 yd biaya 30.000 + satu entri cutloss."""
    t = uuid.uuid4().hex[:6]
    pid = f"prd_rqc8b_{t}"
    await db.products.insert_one({"id": pid, "sku": f"RQC8B-{t}", "name": "Kain Uji RQC8b", "base_unit": "yard",
                                  "price": 50_000.0, "status": "active", "is_active": True, "created_at": now_iso()})
    roll = {"id": f"roll_rqc8b_{t}", "roll_no": f"RQC8B-{t}", "product_id": pid, "warehouse_id": f"wh_rqc8b_{t}",
            "owner_entity_id": "ent_ksc", "unit": "yard", "status": "quarantine", "grade": "A", "length": 120.0,
            "length_initial": 120.0, "length_remaining": 120.0, "unit_cost": 30_000.0, "base_unit_cost": 30_000.0,
            "weight_kg": 24.0, "rfid_tag_id": None, "created_at": now_iso()}
    await db.inventory_rolls.insert_one(dict(roll))
    rid = f"sret_rqc8b_{t}"
    await db.sales_returns.insert_one({
        "id": rid, "number": f"RJ/RQC8B/{t}", "status": "inspected", "entity_id": "ent_ksc", "order_id": "",
        "order_number": "SO-UJI-RQC8B", "customer_id": "", "customer_name": "Toko Uji", "created_at": now_iso(),
        "items": [{"product_id": pid, "product_name": "Kain Uji RQC8b", "quantity_returned": 120, "unit": "yard"}],
        "cutloss": [{"id": f"ctl_{t}", "product_id": pid, "roll_id": roll["id"], "qty_base": 15, **entri}], **ret_kw})
    return rid, {**roll, "ctl": f"ctl_{t}"}


# ═══ U10 — retur lama: potongan BS & potongan baik kirim balik persis seperti sebelum RQC-T8 ═══════════════════════
async def test_RQC8_U10_potong_alur_lama_tetap(klien, sesi, db):
    h = await sesi(ADMIN)
    rid, roll = await _seed(db, {"defect_from": 45, "defect_to": 60, "treatment": "bs"})
    url = f"/api/sales-returns/{rid}/cutloss/{roll['ctl']}"
    pv = (await klien.get(f"{url}/split-preview", headers=h)).json()
    assert [(p["kind"], p["qty"], p["label"]) for p in pv["pieces"]] == [
        ("good", 45, "Baik — kirim balik ke customer"), ("defect", 15, "Masuk stok BS"),
        ("good", 60, "Baik — kirim balik ke customer")], pv
    r = await klien.post(f"{url}/split", headers=h)
    assert r.status_code == 200, r.text
    sp = r.json()
    assert [(p["treatment"], p["status"], p["grade"], p["value"]) for p in sp["pieces"]] == [
        ("return_customer", "hold", "A", 1_350_000), ("bs", "available", "BS", 450_000),
        ("return_customer", "hold", "A", 1_800_000)], sp
    assert "good_to_stock" not in sp and "impairment_amount" not in sp["pieces"][1], sp
    bs = await db.inventory_rolls.find_one({"id": sp["pieces"][1]["roll_id"]}, {"_id": 0})
    assert (bs["unit_cost"], bs["length_remaining"]) == (30_000, 15), bs
    # PP-17 — mutu potongan ditulis pintu mutu: asal dan riwayatnya ikut tercatat (dulu kosong)
    assert (bs["grade_source"], bs["grade_history"][-1]["grade_after"]) == ("quarantine_release", "BS"), bs
    assert await db.inventory_rolls.find_one({"id": roll["id"]}, {"_id": 0, "length_remaining": 1}) == {
        "length_remaining": 45}
    assert not await db.return_grade_impairments.find_one({"return_id": rid})
    assert (await klien.post(f"{url}/split", headers=h)).status_code == 400   # sudah dipecah
    r = await klien.post(f"{url}/return-shipment", headers=h)
    assert r.status_code == 200 and len(r.json()["rolls"]) == 2, r.text


# ═══ U11 — retur lama: potongan dibuang tetap rusak + jurnal; retur qc2 lewat pintu lama ditolak ═══════════════════
async def test_RQC8_U11_dibuang_lama_dan_pintu_qc2(klien, sesi, db):
    h = await sesi(ADMIN)
    rid, roll = await _seed(db, {"defect_yard": 20, "treatment": "dispose"})
    r = await klien.post(f"/api/sales-returns/{rid}/cutloss/{roll['ctl']}/split", headers=h)
    assert r.status_code == 200, r.text
    [bad] = [p for p in r.json()["pieces"] if p["kind"] == "defect"]
    assert (bad["status"], bad["qty"], bad["value"]) == ("damaged", 20, 600_000) and bad["journal_entry_number"], bad
    # retur qc2: pecah lewat pintu lama → 400 (potong lewat Terapkan nasib); SJ potongan baik qc2 → 400
    rid2, roll2 = await _seed(db, {"defect_from": 10, "defect_to": 20, "treatment": "bs"}, flow="qc2",
                              status="credit_settled")
    r = await klien.post(f"/api/sales-returns/{rid2}/cutloss/{roll2['ctl']}/split", headers=h)
    assert r.status_code == 400 and r.json()["detail"] == PINTU_LAMA, r.text
    assert (await db.inventory_rolls.find_one({"id": roll2["id"]}, {"_id": 0}))["length_remaining"] == 120
    await db.sales_returns.update_one({"id": rid2, "cutloss.id": roll2["ctl"]}, {"$set": {"cutloss.$.split": {
        "status": "done", "good_to_stock": True, "pieces": [{"kind": "good", "roll_id": roll2["id"], "qty": 10}]}}})
    r = await klien.post(f"/api/sales-returns/{rid2}/cutloss/{roll2['ctl']}/return-shipment", headers=h)
    assert r.status_code == 400 and r.json()["detail"] == SUDAH_STOK, r.text


# ═══ U12 — retur qc2 (`good_to_stock=True`): semua potongan masuk stok, penurunan nilai per potongan dari grade jual ══
async def test_RQC8_U12_potong_qc2_potongan_baik_turun_grade(db):
    from services import return_cutloss_split_service as split
    rid, roll = await _seed(db, {"defect_from": 10, "defect_to": 20, "treatment": "bs", "source": "qc2",
                                 "good_grade": "B", "sold_grade": "A"}, flow="qc2", status="credit_settled")
    ret = await db.sales_returns.find_one({"id": rid}, {"_id": 0})
    admin = await db.users.find_one({"email": ADMIN}, {"_id": 0})
    sp = await split.execute(ret, roll["ctl"], admin, good_to_stock=True)
    assert (sp["good_to_stock"], sp["source"]) == (True, "qc2"), sp
    hasil = [(p["kind"], p["treatment"], p["status"], p["grade"], p["qty"], p["impairment_amount"])
             for p in sp["pieces"]]
    assert hasil == [("good", "stock", "available", "B", 10, 150_000), ("defect", "bs", "available", "BS", 10, 300_000),
                     ("good", "stock", "available", "B", 100, 1_500_000)], hasil
    for p, biaya in zip(sp["pieces"], (15_000, 0, 15_000)):
        r = await db.inventory_rolls.find_one({"id": p["roll_id"]}, {"_id": 0})
        assert (r["unit_cost"], r["grade_source"], r["qc_status"]) == (biaya, "quarantine_release", "released"), r
    assert await db.return_grade_impairments.count_documents({"return_id": rid}) == 3
