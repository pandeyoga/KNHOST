"""P1-G — tindakan atas satu roll atau satu job cetak memakai pemeriksaan gudang yang sama dari pintu mana pun.

Petugas gudang hanya menindak barang di lokasi kerjanya: memasang tag lewat layar penerimaan sama jawabannya dengan lewat layar
tag, dan label job cetak ditindaklanjuti di gudang job itu (`location_scope.assert_dokumen`). FIXTURE, bukan alur.
"""
from __future__ import annotations

import uuid

import pytest

from core_utils import now_iso

pytestmark = pytest.mark.anyio

KSC, SINI, SANA = "ent_ksc", "wh_p1g_sini", "wh_p1g_sana"


def _id(awal: str) -> str:
    return f"{awal}_p1g_{uuid.uuid4().hex[:8]}"


@pytest.fixture(scope="module")
async def petugas(db, akun, sesi, aplikasi):
    from services import location_scope
    from services.config_resolver import set_value
    await set_value("wms.location_scope_enforced", True, scope_type="global", actor="Uji", reason="uji pagar gudang")
    location_scope.invalidate()
    for w in (SINI, SANA):
        await db.warehouses.insert_one({"id": w, "name": w, "code": w.upper(), "status": "active", "created_at": now_iso()})

    async def orang(peran: str):
        a = await akun(peran)
        await db.users.update_one({"id": a["id"]}, {"$set": {"location_warehouse_ids": [SINI]}})
        return await sesi(a)
    yield {"petugas": await orang("warehouse"), "admin": await sesi(await akun("admin"))}
    await set_value("wms.location_scope_enforced", False, scope_type="global", actor="Uji", reason="uji selesai")
    location_scope.invalidate()


async def _roll(db, gudang: str) -> str:
    rid = _id("roll")
    await db.inventory_rolls.insert_one({
        "id": rid, "roll_no": rid.upper(), "owner_entity_id": KSC, "warehouse_id": gudang, "product_id": "p_p1g", "status": "receiving",
        "grn_task_id": _id("wms"), "length_initial": 50.0, "length_remaining": 50.0, "unit": "yard", "created_at": now_iso()})
    return rid


@pytest.mark.parametrize("pintu", ["penerimaan", "tag"])
async def test_pasang_tag_hanya_di_lokasi_kerja(klien, db, petugas, pintu):
    async def pasang(rid, siapa):
        if pintu == "penerimaan":
            return await klien.post(f"/api/inbound/rolls/{rid}/tag", json={}, headers=petugas[siapa])
        return await klien.post("/api/rfid/tags/encode", json={"roll_id": rid}, headers=petugas[siapa])

    sana = await _roll(db, SANA)
    r = await pasang(sana, "petugas")
    assert r.status_code == 403 and "di luar lokasi tugas Anda" in r.text, r.text
    assert await db.rfid_tags.count_documents({"roll_id": sana}) == 0
    assert (await pasang(await _roll(db, SINI), "petugas")).status_code == 200
    assert (await pasang(sana, "admin")).status_code == 200, "yang tidak dibatasi lokasi tetap boleh"


async def test_tindak_lanjut_label_hanya_di_gudang_jobnya(klien, db, petugas, kepala_admin, akun, sesi):
    """Petugas gudang yang boleh menyetujui: job gudangnya sendiri, atau yang dicetak di printer gudangnya."""
    r = await klien.post("/api/access/roles", headers=kepala_admin, json={
        "label": "Kepala Shift P1G", "base_role": "warehouse", "description": "peran uji", "permissions": {"wms": ["view", "scan", "approve"]}})
    assert r.status_code == 200, r.text
    a = await akun((r.json().get("role") or r.json())["id"])
    await db.users.update_one({"id": a["id"]}, {"$set": {"location_warehouse_ids": [SINI]}})
    h = await sesi(a)

    async def tutup(gudang: str, tujuan: str = ""):
        jid = _id("rpj")
        await db.rfid_print_jobs.insert_one({
            "id": jid, "job_number": jid.upper(), "owner_entity_id": KSC, "warehouse_id": gudang, "target_warehouse_id": tujuan, "kind": "qr_label",
            "status": "failed", "created_at": now_iso(), "items": [{"item_id": "it1", "roll_id": "x", "status": "failed"}]})
        r = await klien.post(f"/api/rfid/print-jobs/{jid}/items/it1/resolve", headers=h,
                             json={"action": "close", "note": "label sobek", "evidence_type": "other"})
        return r, (await db.rfid_print_jobs.find_one({"id": jid}))["items"][0]

    r, label = await tutup(SANA)
    assert r.status_code == 403 and "di luar lokasi tugas Anda" in r.text and len(label) == 3, (r.text, label)
    for gudang, tujuan in ((SINI, ""), (SANA, SINI)):
        r, label = await tutup(gudang, tujuan)
        assert r.status_code == 200 and len(label) > 3, (gudang, tujuan, r.text, label)
