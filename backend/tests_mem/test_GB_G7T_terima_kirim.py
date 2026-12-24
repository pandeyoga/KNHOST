"""G7-T — terima dan kirim barang: roll yang sama tidak diterima dua kali; kunci macet menampilkan langkah yang sudah
jalan dan hanya yang terhenti yang bisa diambil alih. Titik matinya sendiri diuji di `scripts/uji_mati/`."""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi import HTTPException

from core_utils import now_iso

pytestmark = pytest.mark.anyio
KSC = "ent_ksc"


def _lalu(menit):
    return (datetime.now(timezone.utc) - timedelta(minutes=menit)).isoformat()


async def _tugas(db, **k):
    t = {"id": f"wms_{uuid.uuid4().hex[:8]}", "flow_type": "outbound", "entity_id": KSC, "status": "ready",
         "created_at": now_iso(), "updated_at": now_iso(), **k}
    await db.wms_tasks.insert_one(dict(t))
    return t


async def test_roll_sama_ditolak_di_pindai_kedua(klien, kepala_admin, db):
    p = await db.products.find_one({}, {"_id": 0})
    t = await _tugas(db, flow_type="inbound", status="waiting_goods", product_id=p["id"], expected_qty=100, received_qty=0,
                     unit=p.get("base_unit") or "meter", warehouse_id=(await db.warehouses.find_one({}))["id"], scan_log=[])
    isi = {"product_id": p["id"], "actual_qty": 40, "roll_id": "SUP-01"}
    r = await klien.post(f"/api/inbound/tasks/{t['id']}/scan-receive", json=isi, headers=kepala_admin)
    assert r.status_code == 200, r.text
    r = await klien.post(f"/api/inbound/tasks/{t['id']}/scan-receive", json={**isi, "roll_id": " sup-01 "}, headers=kepala_admin)
    assert r.status_code == 409 and "sudah diterima" in r.text
    r = await klien.post(f"/api/inbound/tasks/{t['id']}/scan-receive", json={**isi, "roll_id": "SUP-02"}, headers=kepala_admin)
    assert r.status_code == 200 and r.json()["received_qty"] == 80


async def test_UANG03_jawaban_hilang_lalu_ditekan_lagi_satu_penerimaan(klien, kepala_admin, db):
    """Tanpa nomor roll: hanya kunci kirim ulang yang membedakan "ditekan lagi" dari "roll berikutnya yang sama panjang"."""
    p = await db.products.find_one({}, {"_id": 0})
    t = await _tugas(db, flow_type="inbound", status="waiting_goods", product_id=p["id"], expected_qty=100, received_qty=0,
                     unit=p.get("base_unit") or "meter", warehouse_id=(await db.warehouses.find_one({}))["id"], scan_log=[])
    isi = {"product_id": p["id"], "actual_qty": 40}
    for kunci, harap in (("terima-1", 40), ("terima-1", 40), ("terima-2", 80)):
        r = await klien.post(f"/api/inbound/tasks/{t['id']}/scan-receive", json=isi, headers={**kepala_admin, "Idempotency-Key": kunci})
        assert r.status_code == 200 and (await db.wms_tasks.find_one({"id": t["id"]}))["received_qty"] == harap, r.text
    layar = (Path(__file__).resolve().parents[2] / "frontend/src/features/wms/InboundScanInterface.jsx").read_text(encoding="utf-8")
    assert "niatTerima.send(" in layar and '"Idempotency-Key": kunci' in layar


async def test_ambil_alih_hanya_kunci_terhenti_yang_menyimpan_niat(db):
    from services import atomic_claim as ac
    t = await _tugas(db)
    lk = await ac.claim("wms_tasks", t["id"], "dispatch", actor="Rina", niat={"qty": 5})
    assert await ac.ambil_alih("wms_tasks", t["id"], "dispatch") is None          # masih berjalan
    await ac.catat("wms_tasks", lk, shipment_no="SJ-1")
    await db.wms_tasks.update_one({"id": t["id"]}, {"$set": {"saga_lock.started_at": _lalu(11)}})
    assert await ac.ambil_alih("wms_tasks", t["id"], "inbound_complete") is None   # aksi lain
    a = await ac.ambil_alih("wms_tasks", t["id"], "dispatch")
    assert a["saga_lock"]["niat"] == {"qty": 5} and a["saga_lock"]["langkah"] == {"shipment_no": "SJ-1"}
    assert a["saga_lock"]["token"] != lk["saga_lock"]["token"]
    assert await ac.ambil_alih("wms_tasks", t["id"], "dispatch") is None           # tepat satu pemenang
    lama = await _tugas(db, saga_lock={"action": "dispatch", "started_at": _lalu(60), "token": "x"})
    assert await ac.ambil_alih("wms_tasks", lama["id"], "dispatch") is None        # kunci lama tanpa niat: periksa manual


async def test_kunci_macet_memperlihatkan_efek_yang_rujukannya_di_bidang_lain(klien, kepala_admin, db):
    """KB-09 — dulu "0 efek" bila roll/jurnalnya menunjuk dokumen lewat bidang yang tidak dikenal."""
    t = await _tugas(db, flow_type="inbound", status="qc_check", saga_lock={
        "action": "uji", "by": "Rina", "started_at": _lalu(30), "token": "tok", "niat": {}, "langkah": {"roll": 2}})
    await db.inventory_rolls.insert_one({"id": f"roll_{t['id']}", "roll_no": "R-UJI", "grn_task_id": t["id"],
                                         "status": "quarantine", "created_at": _lalu(29), "updated_at": _lalu(29)})
    r = await klien.get(f"/api/saga-locks/wms_tasks/{t['id']}/inspect", headers=kepala_admin)
    assert r.status_code == 200, r.text
    ef = {e["collection"]: e for e in r.json()["effects"]}
    assert ef["inventory_rolls"]["samples"] == ["R-UJI"] and "langkah" in ef
    assert r.json()["bisa_dilanjutkan"] is False   # aksi "uji" tidak punya pelanjut
    r = await klien.post(f"/api/saga-locks/wms_tasks/{t['id']}/resume", headers=kepala_admin)
    assert r.status_code == 409


async def test_kirim_gagal_sesudah_sebagian_roll_berangkat_tidak_melepas_kunci(db, monkeypatch):
    from services import roll_service, shipment_service

    async def meledak(*a, **k):
        await db.inventory_rolls.insert_one({"id": f"r_{uuid.uuid4().hex[:6]}", "ship_ref": k["shipment_id"],
                                             "status": "in_transit_sales", "roll_no": uuid.uuid4().hex[:8]})
        raise RuntimeError("basis data putus")
    monkeypatch.setattr(shipment_service, "ship_order_rolls", meledak)
    assert roll_service
    t = await _tugas(db, order_id="so_x", product_id="p", warehouse_id="w", quantity=5, picked_qty=5, saga_lock={
        "action": "dispatch", "started_at": now_iso(), "token": "t1",
        "niat": {"qty": 5, "actor": "Rina", "shipment_id": "shp_uji", "shipment_no": "", "batch_id": "", "ship_to": {}, "waktu": now_iso()}})
    with pytest.raises(RuntimeError):
        await shipment_service._jalankan_kirim(t)
    lk = (await db.wms_tasks.find_one({"id": t["id"]}))["saga_lock"]
    assert lk["failed_at"] and "sebagian roll" in lk["error"]


async def test_dua_pelanjut_bersamaan_satu_yang_jalan(db):
    import asyncio

    from services import niat
    t = await _tugas(db, saga_lock={"action": "dispatch", "started_at": _lalu(20), "token": "t1", "niat": {"qty": 1}})
    hasil = await asyncio.gather(*[niat.ambil_kunci("wms_tasks", t, "dispatch") for _ in range(4)], return_exceptions=True)
    assert sum(isinstance(h, dict) for h in hasil) == 1
    assert all(isinstance(h, (dict, HTTPException)) for h in hasil)


async def test_retur_beli_mati_di_tengah_belah_roll_kainnya_tidak_hilang(aplikasi, db, monkeypatch):
    """Induk sudah dipendekkan, potongannya belum lahir: dulu 30 m hilang dari catatan."""
    from services import purchase_return_service as prs
    from services import roll_service
    p = await db.products.find_one({}, {"_id": 0})
    rid, unit = f"r_{uuid.uuid4().hex[:8]}", p.get("base_unit") or "meter"
    await db.inventory_rolls.insert_one({"id": rid, "roll_no": rid.upper(), "product_id": p["id"], "owner_entity_id": KSC, "warehouse_id": "wh_g7t",
                                         "status": "available", "length_initial": 100.0, "length_remaining": 100.0, "unit": unit, "created_at": now_iso()})

    async def mati(*a, **k):
        raise RuntimeError("proses mati")
    lahir = roll_service.insert_child_roll
    monkeypatch.setattr(roll_service, "insert_child_roll", mati)
    ret = {"id": f"pr_{rid}", "number": "RB-UJI", "supplier_name": "Uji"}
    with pytest.raises(RuntimeError):
        await prs._consume_return_rolls({"product_id": p["id"], "quantity": 30, "unit": unit, "roll_ids": [rid]}, "wh_g7t", KSC, ret)
    monkeypatch.setattr(roll_service, "insert_child_roll", lahir)
    b = (await db.inventory_rolls.find_one({"id": rid}))["belah_tertunda"][0]
    b = b.get("$literal", b)   # DB tiruan tidak menghitung `$literal` di dalam larik; MongoDB menghitungnya
    await db.inventory_rolls.update_one({"id": rid}, {"$set": {"belah_tertunda": [{**b, "at": _lalu(11)}]}})
    assert await roll_service.lanjutkan_belah() == 1 and await roll_service.lanjutkan_belah() == 0
    rs = await db.inventory_rolls.find({"product_id": p["id"], "warehouse_id": "wh_g7t"}, {"_id": 0}).to_list(None)
    assert sorted((r["status"], r["length_remaining"]) for r in rs) == [("available", 70.0), ("returned_supplier", 30.0)]
    assert not next(r for r in rs if r["id"] == rid).get("belah_tertunda")


async def test_kunci_hitung_cadangan_bahan_lepas_sendiri_bila_pemegangnya_mati(aplikasi, db):
    """Dulu satu kematian di sini membuat SPK dan cadangan PR bahan itu ditolak selamanya, tanpa layar untuk melepasnya."""
    from services import makloon_roll_lock as mrl
    from services import material_reservation_service as mres
    p, now = f"p_{uuid.uuid4().hex[:8]}", datetime.now(timezone.utc).timestamp()
    for i, kunci in enumerate(({"at": now_iso()}, {"at": now_iso(), "exp": now - 1})):
        await db.material_reservation_locks.insert_one({"_id": f"{p}:{KSC}", **kunci})
        d = await mres.reserve_for_mko({"id": f"mko_{p}_{i}", "mode": "process_only", "material_product_id": p, "material_qty": 5, "entity_id": KSC})
        assert d["shortage_qty"] == 5 and not await db.material_reservation_locks.find_one({"_id": f"{p}:{KSC}"})
    await db.material_reservation_locks.insert_one({"_id": f"{p}:{KSC}", "exp": now + 60})   # masih dipegang: tidak direbut
    with pytest.raises(RuntimeError):
        await mrl._acquire(f"{p}:{KSC}")
