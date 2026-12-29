"""G2-C1 T5 — Fase 0 backend: tuple/nama peran → izin (audit 06 S4, S5, F4, W2, H6, R3).

Prinsip pemilik 29 Nov: "stop asumsi ini role siapa" — wewenang hanya dari izin. Uji memakai peran **Tanpa Acuan**
(`02_STANDAR.md` §6) berizin → boleh, tanpa izin → tidak; peran bawaan tetap seperti hari ini.
Rencana: `docs/superpowers/plans/2026-11-29-g2-c1-putus-sendiri.md` Tugas 5.
Fixture: dokumen permintaan internal, roll, dan pengiriman disisipkan langsung (fixture); keputusan lewat API (alur).
"""
from __future__ import annotations

import uuid

import pytest

from core_utils import now_iso

pytestmark = pytest.mark.anyio


def _id(awal: str) -> str:
    return f"{awal}_g2c1_{uuid.uuid4().hex[:8]}"


# ── S4 Performa Saya: memilih sales lain = boleh melihat komisinya (`order.view_sales_kpi`) ──────────────────────
async def test_G2C1_T5_S4_pilih_sales_dari_izin(klien, akun, sesi, peran_tanpa_acuan, monkeypatch):
    import routers.home as home
    sales = await akun("sales")
    dilihat = []

    async def _palsu(target, eid, allowed, user, bagian=""):
        dilihat.append(target)
        return {"sales_id": target}
    monkeypatch.setattr(home.home_service, "sales_home", _palsu)
    rid = await peran_tanpa_acuan({"order": ["view", "view_sales_kpi"]}, label="Pengawas KPI G2C1")
    h = await sesi(await akun(rid))
    r = await klien.get("/api/home/sales", headers=h, params={"sales_id": sales["id"]})
    assert r.status_code == 200, r.text
    rid2 = await peran_tanpa_acuan({"order": ["view"]}, label="Tanpa KPI G2C1")
    u2 = await akun(rid2)
    r = await klien.get("/api/home/sales", headers=await sesi(u2), params={"sales_id": sales["id"]})
    assert r.status_code == 200, r.text
    lain = await akun("sales")
    r = await klien.get("/api/home/sales", headers=await sesi(lain), params={"sales_id": sales["id"]})
    assert r.status_code == 200, r.text
    # pemegang izin → sales yang diminta; tanpa izin dan Sales bawaan → dirinya sendiri (seperti hari ini)
    assert dilihat == [sales["id"], u2["id"], lain["id"]]


# ── S5 Permintaan internal: penindak = `internal_request.convert` ─────────────────────────────────────────────────
async def test_G2C1_T5_S5_penindak_permintaan_internal_dari_izin(klien, db, akun, sesi, peran_tanpa_acuan):
    pengaju = await akun("sales")
    doc = {"id": _id("pin"), "number": f"PIN-G2C1-{uuid.uuid4().hex[:12]}", "entity_id": "ent_ksc",
           "status": "submitted", "requested_by_id": pengaju["id"], "requested_by": pengaju["name"], "items": [],
           "est_value": 0, "created_at": now_iso(), "updated_at": now_iso()}
    await db.internal_requests.insert_one(dict(doc))
    rid = await peran_tanpa_acuan({"internal_request": ["view", "convert"]}, label="Penindak PIN G2C1")
    h = await sesi(await akun(rid))
    meta = (await klien.get("/api/internal-requests/meta", headers=h)).json()
    assert (meta["can_decide"], meta["can_pick_source"]) == (True, True)
    r = await klien.get("/api/internal-requests", headers=h)
    assert r.status_code == 200 and doc["id"] in {x["id"] for x in r.json()["items"]}, r.text
    r = await klien.get(f"/api/internal-requests/{doc['id']}", headers=h)
    assert r.status_code == 200, r.text
    rid2 = await peran_tanpa_acuan({"internal_request": ["view", "create"]}, label="Pengaju PIN G2C1")
    h2 = await sesi(await akun(rid2))
    meta = (await klien.get("/api/internal-requests/meta", headers=h2)).json()
    assert (meta["can_decide"], meta["can_pick_source"]) == (False, False)
    r = await klien.get("/api/internal-requests", headers=h2)
    assert doc["id"] not in {x["id"] for x in r.json()["items"]}
    r = await klien.get(f"/api/internal-requests/{doc['id']}", headers=h2)
    assert r.status_code == 403, r.text
    # peran bawaan: Admin Sales & Finance tetap penindak (memegang izinnya), Sales tidak
    for peran, harap in (("sales_admin", True), ("finance", True), ("sales", False)):
        m = (await klien.get("/api/internal-requests/meta", headers=await sesi(await akun(peran)))).json()
        assert m["can_decide"] is harap, peran


# ── F4 Koreksi grade tanpa inspeksi: `inventory.override_grade` ──────────────────────────────────────────────────
async def _roll(db):
    roll = {"id": _id("roll"), "roll_no": f"R-G2C1-{uuid.uuid4().hex[:12]}", "entity_id": "ent_ksc", "grade": "B",
            "grade_history": [], "status": "available", "created_at": now_iso()}
    await db.inventory_rolls.insert_one(dict(roll))
    return roll


async def test_G2C1_T5_F4_koreksi_grade_dari_izin(klien, db, akun, sesi, peran_tanpa_acuan, peran_manajer_kosong):
    from permissions_config import DEFAULT_PERMISSIONS as D
    assert [r for r, m in D.items() if "override_grade" in (m.get("inventory") or [])] == ["admin", "manager", "finance"]
    body = {"grade": "A", "reason": "salah input saat terima"}
    rid = await peran_tanpa_acuan({"inventory": ["view", "override_grade"]}, label="Koreksi Grade G2C1")
    roll = await _roll(db)
    r = await klien.post(f"/api/inventory/rolls/{roll['id']}/grade-override", headers=await sesi(await akun(rid)),
                         json=body)
    assert r.status_code == 200, r.text
    assert (await db.inventory_rolls.find_one({"id": roll["id"]}))["grade"] == "A"
    # Manajer Kosong, Admin Gudang (wms.approve tanpa izin koreksi) → 403; Manajer & Finance bawaan → 200
    for peran, harap in ((await peran_manajer_kosong(), 403), ("warehouse_admin", 403), ("manager", 200),
                         ("finance", 200)):
        roll = await _roll(db)
        r = await klien.post(f"/api/inventory/rolls/{roll['id']}/grade-override",
                             headers=await sesi(await akun(peran)), json=body)
        assert r.status_code == harap, (peran, r.text)


# ── W2 Kode ambil sendiri: `logistics.view_pickup_code` ───────────────────────────────────────────────────────────
async def test_G2C1_T5_W2_kode_ambil_dari_izin(klien, db, akun, sesi, peran_tanpa_acuan):
    from services import logistics_service as lg
    doc = {"id": _id("dlv"), "number": f"DLV-G2C1-{uuid.uuid4().hex[:12]}", "entity_id": "ent_ksc",
           "mode": "self_pickup", "status": "prepared", "pickup_code": "ABCD2345", "shipment_ids": [],
           "shipment_nos": [], "positions": [], "photos": [], "timeline": [], "created_at": now_iso()}
    await db[lg.COLL].insert_one(dict(doc))
    url = f"/api/logistics/deliveries/{doc['id']}"
    rid = await peran_tanpa_acuan({"logistics": ["view", "view_pickup_code"]}, label="Kasir Ambil G2C1")
    r = await klien.get(url, headers=await sesi(await akun(rid)))
    assert r.status_code == 200 and r.json()["pickup_code"] == "ABCD2345", r.text
    rid2 = await peran_tanpa_acuan({"logistics": ["view"]}, label="Pemeriksa Ambil G2C1")
    r = await klien.get(url, headers=await sesi(await akun(rid2)))
    assert r.status_code == 200 and (r.json()["pickup_code"], r.json()["pickup_code_hidden"]) == ("", True), r.text
    # peran bawaan seperti hari ini: Gudang & Sopir tidak melihat; Sales, Admin Gudang melihat
    for peran, lihat in (("warehouse", False), ("driver", False), ("sales", True), ("warehouse_admin", True)):
        assert await lg.boleh_lihat_kode_ambil(await akun(peran)) is lihat, peran


# ── H6 PIC kampanye & pencari sales asisten: dari pemegang izin ─────────────────────────────────────────────────
async def test_G2C1_T5_H6_pic_kampanye_dari_izin(klien, akun, sesi, peran_tanpa_acuan):
    rid = await peran_tanpa_acuan({"marketing": ["view", "update"]}, label="Konten Marketing G2C1")
    u = await akun(rid)
    rid2 = await peran_tanpa_acuan({"marketing": ["view"]}, label="Lihat Marketing G2C1")
    u2 = await akun(rid2)
    r = await klien.get("/api/marketing/meta", headers=await sesi(u))
    assert r.status_code == 200, r.text
    ids = {x["id"] for x in r.json()["pic_options"]}
    assert u["id"] in ids and u2["id"] not in ids


async def test_G2C1_T5_H6_pencari_sales_asisten_dari_izin(klien, akun, kepala_admin, peran_tanpa_acuan):
    rid = await peran_tanpa_acuan({"order": ["view", "create"]}, label="Penjual Kustom G2C1")
    u = await akun(rid)
    rid2 = await peran_tanpa_acuan({"order": ["view"]}, label="Pengamat Pesanan G2C1")
    u2 = await akun(rid2)
    for orang, ada in ((u, True), (u2, False)):
        r = await klien.post("/api/ai/tools/find_entities", headers=kepala_admin,
                             json={"kind": "sales_person", "query": orang["name"]})
        assert r.status_code == 200, r.text
        assert (orang["id"] in {c["id"] for c in r.json()["candidates"]}) is ada, orang["name"]


# ── R3 Pratinjau ringkasan harian: peran dari registry ─────────────────────────────────────────────────────────
async def test_G2C1_T5_R3_pratinjau_ringkasan_peran_registry(klien, kepala_admin, peran_tanpa_acuan):
    rid = await peran_tanpa_acuan({"order": ["view"]}, label="Peran Ringkasan G2C1")
    for peran, harap in ((rid, 200), ("finance", 200), ("sales", 200), ("bukan_peran", 400)):
        r = await klien.get("/api/scheduler/digest-preview", headers=kepala_admin, params={"role": peran})
        assert r.status_code == harap, (peran, r.text)


def test_G2C1_T5_R3_websocket_tanpa_nama_peran():
    import inspect
    import server
    src = inspect.getsource(server.ws_track)
    assert "role_in(" not in src and '"hr", "view"' in src
