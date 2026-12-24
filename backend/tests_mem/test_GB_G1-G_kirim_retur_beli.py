"""G1-G — "Kirim ke pemasok" pada retur beli mencatat cara kirim, kurir, nomor resi, dan tanggal; cetakannya memuat semuanya.

    python -m pytest "backend/tests_mem/test_GB_G1-G_kirim_retur_beli.py" -n 0 -q
"""
import uuid

import pytest

pytestmark = pytest.mark.anyio

PT = "ent_ksc"


async def _retur(db) -> str:
    t = uuid.uuid4().hex[:8]
    await db.suppliers.update_one({"id": "sup_krb"}, {"$set": {
        "id": "sup_krb", "code": "SUP-KRB", "name": "CV Pemasok KRB", "address": "Jl. Pabrik 5", "city": "Majalaya",
        "phone": "62222333", "status": "active", "entity_id": "all"}}, upsert=True)
    await db.inventory_rolls.insert_one({
        "id": f"roll_{t}", "roll_no": f"RL-{t}", "product_id": f"prod_{t}", "owner_entity_id": PT, "entity_id": PT,
        "warehouse_id": "wh_jakarta", "status": "quarantine", "length_initial": 20.0, "length_remaining": 20.0,
        "unit": "yard", "unit_cost": 1000.0, "created_at": "2026-12-01T03:00:00+00:00"})
    await db.purchase_returns.insert_one({
        "id": f"pret_{t}", "number": f"PRET-{t}", "supplier_id": "sup_krb", "supplier_name": "CV Pemasok KRB", "po_id": f"po_{t}",
        "po_number": f"PO-{t}", "warehouse_id": "wh_jakarta", "warehouse_name": "Gudang Jakarta", "entity_id": PT,
        "items": [{"product_id": f"prod_{t}", "sku": t, "product_name": "Katun KRB", "quantity": 20.0, "unit": "yard", "price": 1000.0,
                   "subtotal": 20000.0, "reason": "Belang", "roll_ids": [f"roll_{t}"], "qty_rolls": 1}],
        "total_amount": 20000.0, "grand_total": 20000.0, "reason": "Cacat produksi", "status": "approved", "supplier_flow": True,
        "supplier_status": "requested_supplier", "created_by": "Rina", "approved_by": "Dewi",
        "created_at": "2026-12-10T03:00:00+00:00", "approved_at": "2026-12-11T03:00:00+00:00"})
    return f"pret_{t}"


async def _kirim(klien, h, rid, isi):
    return await klien.post(f"/api/purchase-returns/{rid}/ship-to-supplier", headers=h, json=isi)


async def _html(klien, h, rid) -> str:
    r = await klien.get(f"/api/pdf/render/purchase_return/{rid}", headers=h, params={"format": "html"})
    assert r.status_code == 200, r.text
    return r.text


async def test_ekspedisi_tercatat_dan_tercetak(klien, db, kepala_admin):
    rid = await _retur(db)
    r = await _kirim(klien, kepala_admin, rid, {"ship_method": "expedition", "carrier": " Indah Cargo ", "tracking_no": "IC-998877",
                                                "ship_date": "2026-12-12", "notes": "Titip kernet"})
    assert r.status_code == 200, r.text
    d = await db.purchase_returns.find_one({"id": rid}, {"_id": 0})
    assert {k: d[k] for k in ("supplier_status", "ship_method", "carrier", "tracking_no", "ship_date", "ship_notes")} == {
        "supplier_status": "shipped_supplier", "ship_method": "expedition", "carrier": "Indah Cargo", "tracking_no": "IC-998877",
        "ship_date": "2026-12-12", "ship_notes": "Titip kernet"}
    h = await _html(klien, kepala_admin, rid)
    for isi in ("Ekspedisi", "Indah Cargo", "IC-998877", "12 Des 2026", "Titip kernet", "Jl. Pabrik 5, Majalaya"):
        assert isi in h, isi
    jejak = await db.audit_logs.find_one({"entity_id": rid, "action": "purchase_return_shipped_supplier"}, {"_id": 0})
    assert "Indah Cargo" in str(jejak) and "2026-12-12" in str(jejak), jejak   # jejak menyebut isian yang tersimpan


@pytest.mark.parametrize("cara,label", [("own_fleet", "Armada sendiri"), ("supplier_pickup", "Diambil pemasok")])
async def test_tanpa_ekspedisi_resi_tidak_disimpan(cara, label, klien, db, kepala_admin):
    rid = await _retur(db)
    r = await _kirim(klien, kepala_admin, rid, {"ship_method": cara, "carrier": "Pak Ujang", "tracking_no": "TIDAK-BERLAKU"})
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["ship_method"] == cara and d["carrier"] == "Pak Ujang" and d["tracking_no"] == "" and len(d["ship_date"]) == 10
    h = await _html(klien, kepala_admin, rid)
    assert label in h and "Pak Ujang" in h and "TIDAK-BERLAKU" not in h


@pytest.mark.parametrize("isi,kata", [
    ({"ship_method": "expedition"}, "nama ekspedisi"),
    ({"ship_method": "merpati"}, "Cara kirim tidak dikenal"),
    ({"ship_method": "own_fleet", "ship_date": "2999-01-01"}, "tanggal"),
    ({"ship_method": "own_fleet", "ship_date": "12/12/2026"}, "tanggal"),
])
async def test_isian_salah_ditolak_tanpa_mengubah_apa_pun(isi, kata, klien, db, kepala_admin):
    rid = await _retur(db)
    sebelum = await db.purchase_returns.find_one({"id": rid}, {"_id": 0})
    r = await _kirim(klien, kepala_admin, rid, isi)
    assert r.status_code == 400, r.text
    assert kata.lower() in str(r.json()["detail"]).lower(), r.text
    assert await db.purchase_returns.find_one({"id": rid}, {"_id": 0}) == sebelum


async def test_panggilan_lama_tanpa_isian_tetap_jalan(klien, db, kepala_admin):
    rid = await _retur(db)
    r = await _kirim(klien, kepala_admin, rid, {})
    assert r.status_code == 200, r.text
    assert r.json()["ship_method"] == "" and r.json()["supplier_status"] == "shipped_supplier"


async def test_retur_belum_dikirim_tidak_mencetak_kolom_kiriman(klien, db, kepala_admin):
    h = await _html(klien, kepala_admin, await _retur(db))
    assert "Cara Kirim" not in h and "No. Resi" not in h
