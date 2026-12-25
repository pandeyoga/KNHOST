"""P1-E butir 3 (G-9) — barang datang kurang: laporannya sampai ke yang boleh memutus (Meja Gudang, Persetujuan, kabar) dan
putusannya sampai kembali ke pelapornya. Hitungan tangan: diminta 150, datang 99,75 → kurang 50,25 yard."""
from __future__ import annotations

import uuid

import pytest

from services import live_topics

pytestmark = pytest.mark.anyio
KSC = "ent_ksc"
WH = "wh_p1e_a"


@pytest.fixture(scope="module")
async def o(db, akun, sesi):
    d = {}
    await db.warehouses.insert_many([{"id": w, "name": f"Gudang {w[-1].upper()}", "site_id": f"site_{w}", "is_active": True} for w in (WH,)])
    for nama, peran in (("petugas", "warehouse"), ("admin", "warehouse_admin"), ("mgr", "manager"), ("sales", "sales")):
        d[nama] = await akun(peran, entitas=(KSC,))
        d[f"h_{nama}"] = await sesi(d[nama], entitas=KSC)
    for nama, wh in (("petugas", WH), ("admin", WH)):
        await db.users.update_one({"id": d[nama]["id"]}, {"$set": {"location_warehouse_ids": [wh]}})
    return d


@pytest.fixture
async def tugas(db):
    t = {"id": f"wt_p1e_{uuid.uuid4().hex[:8]}", "flow_type": "inbound", "source_type": "purchase_order", "entity_id": KSC, "warehouse_id": WH,
         "warehouse_name": "Gudang A", "status": "receiving", "po_number": "KSC/PO-P1E", "product_id": "p_x", "product_name": "FINE SUMMERCOTTON 3",
         "unit": "yard", "expected_qty": 150.0, "received_qty": 99.75, "quantity": 0.0, "created_at": "2026-12-20T03:00:00+00:00"}
    await db.wms_tasks.insert_one(dict(t))
    return t


async def _lapor(klien, o, t):
    r = await klien.post(f"/api/inbound/tasks/{t['id']}/escalate", headers=o["h_petugas"], json={"reason": "satu roll belum datang"})
    assert r.status_code == 200, r.text


def _baris(papan, kunci, tid):
    b = next((b for b in papan if b["key"] == kunci), None)
    return next((r for r in (b or {}).get("rows", []) if r["id"] == tid), None)


async def test_masuk_meja_gudang_dan_persetujuan(klien, o, tugas):
    await _lapor(klien, o, tugas)
    papan = (await klien.get("/api/home/warehouse", headers=o["h_admin"])).json()["waiting_boards"]
    r = _baris(papan, "wms_escalation", tugas["id"])
    assert r, papan
    assert r["title"] == "FINE SUMMERCOTTON 3" and r["number"] == "KSC/PO-P1E"
    assert "Kurang 50,25 yard" in r["note"] and "satu roll belum datang" in r["note"]
    assert r["tugas"]["task_type"] == "inbound" and r["tugas"]["received_qty"] == 99.75
    jumlah = (await klien.get("/api/approvals/backlog", headers=o["h_mgr"])).json()
    assert any(q["key"] == "wms_escalation" and q["count"] >= 1 for q in jumlah["items"])
    isi = (await klien.get("/api/approvals/queue-board/wms_escalation", headers=o["h_mgr"])).json()
    assert tugas["id"] in {x["id"] for x in isi["rows"]}


async def test_kabar_ke_yang_memutus_lalu_ke_pelapor(klien, db, o, tugas):
    await _lapor(klien, o, tugas)
    kabar = await db.notifications.find({"type": "inbound_escalation", "ref": {"$regex": tugas["id"]}}, {"_id": 0}).to_list(None)
    penerima = {k["recipient_user"] for k in kabar}
    assert o["admin"]["id"] in penerima and o["mgr"]["id"] in penerima
    assert not penerima & {o["petugas"]["id"], o["sales"]["id"]}
    assert "99,75 dari 150 yard" in kabar[0]["body"]
    r = await klien.post(f"/api/inbound/tasks/{tugas['id']}/resolve-escalation", headers=o["h_admin"],
                         params={"adjusted_qty": 99.75, "resolution_notes": "pemasok kurang kirim"})
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "qc_check" and r.json()["expected_qty"] == 99.75
    balik = await db.notifications.find({"type": "inbound_escalation_resolved", "ref": {"$regex": tugas["id"]}}, {"_id": 0}).to_list(None)
    assert [k["recipient_user"] for k in balik] == [o["petugas"]["id"]]
    papan = (await klien.get("/api/home/warehouse", headers=o["h_admin"])).json()["waiting_boards"]
    assert not _baris(papan, "wms_escalation", tugas["id"])


async def test_hanya_yang_berhak_memutus_dan_sekali_saja(klien, o, tugas):
    await _lapor(klien, o, tugas)
    jalur, isi = f"/api/inbound/tasks/{tugas['id']}/resolve-escalation", {"resolution_notes": "lanjutkan saja"}
    assert (await klien.post(jalur, headers=o["h_petugas"], params=isi)).status_code == 403
    assert (await klien.post(jalur, headers=o["h_mgr"], params=isi)).status_code == 200
    assert (await klien.post(jalur, headers=o["h_admin"], params=isi)).status_code == 409


async def test_aturan_persetujuan_ikut_berlaku(klien, o, tugas, monkeypatch):
    from fastapi import HTTPException
    from services import approval_policy_service as aps
    asli = aps.guard_door

    async def _tolak(kind, actor, **kw):
        if kind == "wms_escalation":
            raise HTTPException(status_code=403, detail="dibatasi aturan persetujuan")
        return await asli(kind, actor, **kw)
    monkeypatch.setattr(aps, "guard_door", _tolak)
    await _lapor(klien, o, tugas)
    r = await klien.post(f"/api/inbound/tasks/{tugas['id']}/resolve-escalation", headers=o["h_mgr"], params={"resolution_notes": "lanjutkan saja"})
    assert r.status_code == 403


def test_daftar_persetujuan_ikut_segar():
    for arah in ("inbound", "outbound"):
        for aksi in ("escalate", "resolve-escalation"):
            assert "approvals" in live_topics.topics_for(f"/api/{arah}/tasks/wt_1/{aksi}")
    assert "approvals" not in live_topics.topics_for("/api/inbound/tasks/wt_1/scan-label")
