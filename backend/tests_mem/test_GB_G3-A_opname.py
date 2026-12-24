"""G3-A — opname SATU KALI JALAN untuk semua PT di satu gudang.

Satu sesi memuat barang tiga PT; selisih, persetujuan, dan jurnalnya terpisah per PT pemilik barang. Finalisasi opname per
roll tunduk pada aturan persetujuan dan kontrol dua orang yang sama dengan opname per barang.
"""
from __future__ import annotations

import pytest

from core_utils import now_iso
from pembantu import pt_uji
from services import config_resolver as resolver

pytestmark = pytest.mark.anyio

KSC, KANDA, CST = "ent_ksc", "ent_kanda", "ent_uji_gopn"
PTS = (KSC, KANDA, CST)
WH, BIN = "wh_uji_opname", "b_opn_1"


def roll(ent: str, prod: str, n: int, panjang: float = 50.0) -> dict:
    return {"id": f"ro_{prod}_{ent}_{n}", "roll_no": f"RO-{prod[-3:]}-{ent[-4:]}-{n}", "product_id": prod, "lot": f"LOT-{ent}",
            "owner_entity_id": ent, "entity_id": ent, "warehouse_id": WH, "bin_id": BIN, "status": "available",
            "length_initial": panjang, "length_remaining": panjang, "length_reserved": 0.0, "unit": "meter",
            "unit_cost": 10000.0, "base_unit_cost": 10000.0, "created_at": now_iso(), "updated_at": now_iso()}


@pytest.fixture(scope="module")
async def opname(db, akun, sesi):
    await pt_uji("GOPN")
    await db.warehouses.insert_one({"id": WH, "name": "Gudang Opname", "code": "WH-OPN", "active": True, "sharing_mode": "shared",
                                    "entity_ids": [], "city": "Bandung", "zones": [{"id": "z_opn", "name": "Zona", "racks": [
                                        {"id": "r_opn", "name": "Rak", "levels": [{"id": "l_opn", "name": "1", "bins": [
                                            {"id": BIN, "code": "OPN-01"}]}]}]}]})
    from services.roll_service import rebuild_balance
    for prod in ("prod_brg", "prod_rol", "prod_atr"):
        await db.products.insert_one({"id": prod, "sku": prod.upper(), "name": f"Kain {prod}", "base_unit": "meter", "unit": "meter",
                                      "harga_pokok": 10000, "price": 25000, "active": True, "status": "active"})
        for e in PTS:
            await db.inventory_rolls.insert_one(roll(e, prod, 1))
            await rebuild_balance(prod, WH, e)
    hitung, putus = await akun("warehouse", entitas=(KSC,)), await akun("warehouse_admin", entitas=(KSC,))
    return {"petugas": await sesi(hitung), "kepala": await sesi(putus), "petugas_id": hitung["id"]}


async def _jurnal(db, ids) -> list:
    rows = await db.journal_entries.find({"id": {"$in": list(ids)}}, {"_id": 0}).to_list(None)
    for je in rows:
        debit = round(sum(float(x.get("debit") or 0) for x in je["lines"]), 2)
        kredit = round(sum(float(x.get("credit") or 0) for x in je["lines"]), 2)
        assert debit == kredit > 0, je
    return rows


async def _sesi_baru(klien, h) -> str:
    r = await klien.post("/api/cycle-count/sessions", headers=h, json={"warehouse_id": WH, "name": "Opname semua PT"})
    assert r.status_code == 200, r.text[:300]
    return r.json()["id"]


async def test_opname_per_barang_tiga_pt(klien, db, opname):
    """Satu perintah tambah barang → satu baris per PT pemilik; disetujui sekali → jurnal di tiga PT, masing-masing seimbang."""
    sid = await _sesi_baru(klien, opname["petugas"])
    r = await klien.post(f"/api/cycle-count/sessions/{sid}/items", headers=opname["petugas"], json={"product_id": "prod_brg"})
    assert r.status_code == 200, r.text[:300]
    baris = r.json()["items_added"]
    assert {b["owner_entity_id"] for b in baris} == set(PTS)
    fisik = {KSC: 48, KANDA: 53, CST: 45}
    for b in baris:
        r = await klien.patch(f"/api/cycle-count/sessions/{sid}/items/{b['id']}", headers=opname["petugas"],
                              json={"actual_qty": fisik[b["owner_entity_id"]]})
        assert r.status_code == 200, r.text[:300]
    r = await klien.post(f"/api/cycle-count/sessions/{sid}/submit", headers=opname["petugas"], json={})
    assert r.status_code == 200, r.text[:300]
    r = await klien.post(f"/api/cycle-count/sessions/{sid}/approve", headers=opname["kepala"], json={"reason": "Selisih opname bulanan"})
    assert r.status_code == 200, r.text[:400]
    per = {x["entity_id"]: x for x in r.json()["per_pt"]}
    assert set(per) == set(PTS)
    assert (per[KSC]["kurang"], per[KANDA]["lebih"], per[CST]["kurang"]) == (2, 3, 5)
    jurnal = await _jurnal(db, [j for x in per.values() for j in x["journal_ids"]])
    assert {j["entity_id"] for j in jurnal} == set(PTS)
    for e in PTS:
        sisa = sum([r["length_remaining"] async for r in db.inventory_rolls.find(
            {"product_id": "prod_brg", "owner_entity_id": e, "status": "available"}, {"_id": 0})])
        assert round(sisa, 2) == fisik[e]


async def _hitung_roll(klien, db, h, prod: str, ukur: dict) -> str:
    """Satu sesi satu gudang: roll barang lain ikut dipindai apa adanya, `prod` memakai ukuran `ukur`."""
    sid = await _sesi_baru(klien, h)
    r = await klien.post(f"/api/cycle-count/sessions/{sid}/roll-scope", headers=h, json={"node_id": ""})
    assert r.status_code == 200, r.text[:300]
    ada = await db.inventory_rolls.find({"warehouse_id": WH, "status": "available", "length_remaining": {"$gt": 0}}, {"_id": 0}).to_list(None)
    for x in ada:
        r = await klien.post(f"/api/cycle-count/sessions/{sid}/roll-scans", headers=h, json={
            "code": x["roll_no"], "bin_id": BIN,
            "measured_qty": ukur[x["owner_entity_id"]] if x["product_id"] == prod else x["length_remaining"]})
        assert r.status_code == 200 and not r.json()["duplicate"], r.text[:300]
    return sid


async def test_opname_per_roll_tiga_pt(klien, db, opname):
    """Pindai sekali jalan, kirim, disetujui orang lain → koreksi roll dan jurnal masing-masing PT."""
    sid = await _hitung_roll(klien, db, opname["petugas"], "prod_rol", {KSC: 49, KANDA: 51, CST: 50})
    r = await klien.post(f"/api/cycle-count/sessions/{sid}/submit", headers=opname["petugas"], json={})
    assert r.status_code == 200, r.text[:300]
    r = await klien.post(f"/api/cycle-count/sessions/{sid}/roll-finalize", headers=opname["kepala"], json={"reason": "Hasil hitung ulang rak"})
    assert r.status_code == 200, r.text[:400]
    assert str(r.json()["status"]).startswith("approved")
    per = {x["entity_id"]: x for x in r.json()["per_pt"]}
    assert (per[KSC]["kurang"], per[KANDA]["lebih"], per[CST]["cocok"]) == (1, 1, 3)
    jurnal = await _jurnal(db, [j for x in per.values() for j in x["journal_ids"]])
    assert {j["entity_id"] for j in jurnal} == {KSC, KANDA}


async def test_finalisasi_roll_tunduk_kontrol_dua_orang(klien, db, opname):
    """Aturan dua orang yang menyala di SATU PT saja sudah mengikat sesi yang memuat barang PT itu."""
    sid = await _hitung_roll(klien, db, opname["kepala"], "prod_atr", {e: 50 for e in PTS})
    kunci = "kontrol.stok_opname.min_orang"
    await resolver.set_value(kunci, "2", scope_type="entity", scope_id=KANDA, reason="uji G3-A", actor="uji")
    try:
        for url in ("roll-finalize", "submit"):
            r = await klien.post(f"/api/cycle-count/sessions/{sid}/{url}", headers=opname["kepala"], json={"reason": "Semua cocok"})
            assert r.status_code == (403 if url == "roll-finalize" else 200), r.text[:300]
        r = await klien.post(f"/api/cycle-count/sessions/{sid}/approve", headers=opname["kepala"], json={"reason": "Semua cocok"})
        assert r.status_code == 403, r.text[:300]
        assert (await db.cycle_count_sessions.find_one({"id": sid}))["status"] == "submitted"
    finally:
        await resolver.clear_layer(kunci, scope_type="entity", scope_id=KANDA, actor="uji", reason="uji G3-A")


async def test_finalisasi_roll_tunduk_aturan_persetujuan(klien, db, opname, akun, sesi):
    """Petugas yang menurut Aturan Persetujuan tidak boleh memutus opname ditolak juga di pintu finalisasi per roll."""
    from services import approval_policy_service as aps
    s = await db.cycle_count_sessions.find_one({"status": "submitted", "roll_count.scans.0": {"$exists": True}}, {"_id": 0})
    dipanggil = []

    async def _tolak(kind, actor, *, doc=None, action="approve", **kw):
        dipanggil.append((kind, doc["entity_id"], action))
        if doc["entity_id"] == CST:
            from fastapi import HTTPException
            raise HTTPException(status_code=403, detail="Menurut Aturan Persetujuan, opname PT ini diputus orang lain.")
    asli, aps.guard_door = aps.guard_door, _tolak
    try:
        r = await klien.post(f"/api/cycle-count/sessions/{s['id']}/roll-finalize", headers=opname["kepala"], json={"reason": "Semua cocok"})
    finally:
        aps.guard_door = asli
    assert r.status_code == 403, r.text[:300]
    assert ("cycle_count", CST, "approve") in dipanggil
