"""P1-B RF1 — riwayat baca, laporan selisih, dan kesehatan alat baca mengikuti lokasi kerja, sama dengan daftar tetangganya."""
from __future__ import annotations

import pytest

from core_utils import now_iso
from tests_mem.pembantu_kirim import uid


@pytest.fixture
async def dunia(db, akun, sesi, monkeypatch):
    from services import location_scope

    async def nyala():
        return True
    monkeypatch.setattr(location_scope, "enforced", nyala)
    a, b = uid("wh"), uid("wh")
    for w in (a, b):
        await db.warehouses.insert_one({"id": w, "name": f"Gudang {w[-4:]}", "entity_id": "ent_ksc", "is_active": True, "created_at": now_iso()})
        alat = uid("dev")
        await db.rfid_devices.insert_one({"id": alat, "name": f"Gate {w[-4:]}", "type": "gate", "warehouse_id": w, "status": "online", "created_at": now_iso()})
        await db.rfid_reads.insert_one({"id": uid("rread"), "device_id": alat, "warehouse_id": w, "read_type": "gate_out", "result": "red", "owner_entity_id": "ent_ksc", "timestamp": now_iso()})
        await db.rfid_incidents.insert_one({"id": uid("inc"), "warehouse_id": w, "status": "open", "created_at": now_iso()})
        await db.rfid_cycle_counts.insert_one({"id": uid("cc"), "warehouse_id": w, "cc_number": f"CC-{w[-4:]}", "created_at": now_iso()})
    petugas = await akun("warehouse", entitas=("ent_ksc",))
    await db.users.update_one({"id": petugas["id"]}, {"$set": {"location_warehouse_ids": [a]}})
    return {"a": a, "b": b, "h": await sesi(petugas)}


async def test_daftar_alat_baca_ikut_lokasi_kerja(klien, db, dunia, kepala_admin):
    a, b, h = dunia["a"], dunia["b"], dunia["h"]
    ambil = {"/api/rfid/reads": lambda j: [r["warehouse_id"] for r in j["reads"]],
             "/api/rfid/device-health": lambda j: [r["warehouse_id"] for r in j["devices"]],
             "/api/rfid/shrinkage-report": lambda j: [r["warehouse_id"] for r in j["per_warehouse"]]}
    for url, gudang in ambil.items():
        r = await klien.get(url, headers=h)
        assert r.status_code == 200 and set(gudang(r.json())) == {a}, (url, r.text[:300])
        tolak = await klien.get(url, headers=h, params={"warehouse_id": b})
        assert tolak.status_code == 403, url
        semua = await klien.get(url, headers=kepala_admin)
        assert {a, b} <= set(gudang(semua.json())), url
        satu = await klien.get(url, headers=kepala_admin, params={"warehouse_id": b})
        assert set(gudang(satu.json())) == {b}, url
    lap = (await klien.get("/api/rfid/shrinkage-report", headers=h)).json()
    assert lap["totals"]["incidents_open"] == 1 and [c["warehouse_id"] for c in lap["recent_cycle_counts"]] == [a]


async def test_rentang_hari_dibatasi(klien, kepala_admin):
    for hari in (99999999, 0, -5):
        r = await klien.get("/api/rfid/shrinkage-report", headers=kepala_admin, params={"days": hari})
        assert r.status_code == 422, (hari, r.status_code)
    assert (await klien.get("/api/rfid/shrinkage-report", headers=kepala_admin, params={"days": 366})).status_code == 200


async def test_gate_dan_alat_lain_ikut_lokasi_kerja(klien, db, dunia):
    lain = await db.rfid_devices.find_one({"warehouse_id": dunia["b"]})
    sendiri = await db.rfid_devices.find_one({"warehouse_id": dunia["a"]})
    assert (await klien.get(f"/api/rfid/gate/{lain['id']}/status", headers=dunia["h"])).status_code == 403
    assert (await klien.get(f"/api/rfid/gate/{sendiri['id']}/status", headers=dunia["h"])).status_code == 200


#: Pintu baca RFID yang tidak menyaring gudang, dengan sebabnya. Yang lain wajib lewat pagar lokasi kerja.
BUKAN_DAFTAR_GUDANG = {
    "/rfid/lookup": "satu roll yang dipindai", "/rfid/rolls/{roll_id}/print-history": "satu roll", "/rfid/roll-scans/{roll_id}": "satu roll",
    "/rfid/device-jobs/pending": "dibaca perangkatnya sendiri dengan kuncinya"}


def test_semua_daftar_rfid_lewat_pagar_lokasi_kerja():
    import re
    from pathlib import Path
    isi = (Path(__file__).resolve().parents[1] / "routers" / "rfid.py").read_text(encoding="utf-8")
    pintu = {m.group(1): m.group(0) for m in re.finditer(r'@router\.get\("([^"]+)"\)(?:(?!\n@router\.).)*', isi, re.S)}
    assert len(pintu) > 15 and set(BUKAN_DAFTAR_GUDANG) <= set(pintu)
    tanpa = [u for u, x in pintu.items() if not re.search(r"_wh_filter\(|_assert_doc_wh\(|ctx\.warehouse_ids", x)]
    assert sorted(tanpa) == sorted(BUKAN_DAFTAR_GUDANG), "daftar RFID baru wajib memakai `_wh_filter`"
