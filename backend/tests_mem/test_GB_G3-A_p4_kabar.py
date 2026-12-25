"""G3-A putaran 4 — lonceng, hitungan belum dibaca, dan dorongan HP petugas gudang memakai saringan yang sama dengan "Giliran
saya": pekerjaan yang barangnya hanya ada di gudang lain tidak ikut, walau PT-nya penugasannya.

Data gudang dan dokumennya memakai fixture putaran 3 (`p3_meja`): petugas bekerja di gudang A untuk KSC; kode `<pt>_<tempat>`.
"""
from __future__ import annotations

from importlib import import_module

import pytest

from core_utils import now_iso

p3 = import_module("test_GB_G3-A_p3_meja")
m, A, B, KSC, KANDA = p3.m, p3.A, p3.B, p3.KSC, p3.KANDA
pytestmark = pytest.mark.anyio


def _kabar(nid: str, tampil: bool, **isi) -> dict:
    return {"id": f"nk_{nid}", "type": "po_arrival", "title": f"Penerimaan selesai: {nid}", "body": "Simpan ke rak.", "read": False, "severity": "info",
            "recipient_role": "warehouse", "recipient_user": None, "entity_id": KSC, "link": "operations", "ref": "", "created_at": now_iso(),
            "_tampil": tampil, **isi}


def _isi(uid: str) -> list:
    giliran = {"type": "turn", "recipient_role": "", "recipient_user": uid}
    return [
        # gudangnya tertulis di kabarnya
        _kabar("gudang_sini", True, warehouse_id=A), _kabar("gudang_lain", False, warehouse_id=B),
        _kabar("pt_lain_gudang_sini", True, warehouse_id=A, entity_id=KANDA), _kabar("pt_lain_gudang_lain", False, warehouse_id=B, entity_id=KANDA),
        _kabar("genting_gudang_lain", False, warehouse_id=B, severity="critical", type="rfid_gate_alarm", link="cs-rfid-gate"),
        _kabar("sistem_gudang_lain", False, warehouse_id=B, entity_id=None, type="rfid_gate_alarm", link="cs-rfid-gate"),
        # kabar lama tanpa gudang: dinilai dari dokumennya
        _kabar("tugas_sini", True, ref="po_arrival_wh:tk_k_a", doc_type="grn", doc_id="tk_k_a"),
        _kabar("tugas_lain", False, ref="po_arrival_wh:tk_k_b", doc_type="grn", doc_id="tk_k_b"),
        _kabar("alarm_lain", False, ref="rinc_p4", type="rfid_gate_alarm", link="cs-rfid-gate"),
        # giliran yang dikirim menurut PT
        _kabar("giliran_sini", True, **giliran, ref=f"turn:sales_orders:so_k_a:confirmed#{uid}", action_id="sales_orders:so_k_a"),
        _kabar("giliran_lain", False, **giliran, ref=f"turn:sales_orders:so_k_b:confirmed#{uid}", action_id="sales_orders:so_k_b"),
        # dulu tugas orang ini di gudang lain, sekarang barangnya di gudangnya: yang dinilai keadaan sekarang
        _kabar("giliran_pindah", True, **giliran, warehouse_id=B, ref=f"turn:sales_orders:so_n_a:confirmed#{uid}", action_id="sales_orders:so_n_a"),
        # gudangnya belum diketahui, atau bukan tentang barang di gudang
        _kabar("belum_tahu", True, **giliran, ref=f"turn:sales_orders:so_k_x:confirmed#{uid}", action_id="sales_orders:so_k_x"),
        _kabar("tugas_pribadi", True, type="todo_assigned", link="todo-tasks", recipient_role="", recipient_user=uid, ref="tdo_1"),
    ]


@pytest.fixture
async def kabar(db, m):
    await db.notifications.delete_many({})
    await db.rfid_incidents.insert_one({"id": "rinc_p4", "warehouse_id": B, "status": "open", "last_at": now_iso()})
    isi = _isi(m["id"]["petugas"])
    await db.notifications.insert_many([{k: v for k, v in n.items() if k != "_tampil"} for n in isi])
    yield {n["id"]: n["_tampil"] for n in isi}
    await db.notifications.delete_many({})
    await db.rfid_incidents.delete_many({"id": "rinc_p4"})


async def _ok(r):
    assert r.status_code == 200, r.text[:400]
    return r.json()


@pytest.mark.parametrize("pt", [KSC, "all"])
async def test_lonceng_mengikuti_gudang(klien, m, kabar, pt):
    h = {**m["petugas"], "X-Entity-Id": pt}
    harus = {k for k, v in kabar.items() if v}
    semua = await _ok(await klien.get("/api/notifications", headers=h))
    assert {n["id"] for n in semua} == harus
    hal = await _ok(await klien.get("/api/notifications", headers=h, params={"page": 1, "page_size": 5}))
    assert hal["total"] == len(harus) and len(hal["items"]) == 5
    belum = await _ok(await klien.get("/api/notifications", headers=h, params={"unread_only": True}))
    assert {n["id"] for n in belum} == harus
    assert (await _ok(await klien.get("/api/notifications/unread-count", headers=h)))["count"] == len(harus), "lencana = isi daftarnya"


async def test_membaca_hanya_kabarnya_sendiri(klien, db, m, kabar):
    h = m["petugas"]
    assert (await klien.post("/api/notifications/nk_gudang_lain/read", headers=h)).status_code == 404
    assert (await klien.post("/api/notifications/nk_gudang_sini/read", headers=h)).status_code == 200
    assert (await _ok(await klien.post("/api/notifications/read-all", headers=h)))["updated"] == sum(kabar.values()) - 1
    assert (await _ok(await klien.get("/api/notifications/unread-count", headers=h)))["count"] == 0
    lain = await db.notifications.find_one({"id": "nk_gudang_lain"}, {"_id": 0})
    assert not lain.get("read") and m["id"]["petugas"] not in str(lain.get("read_by") or "")


async def test_dorongan_hp_sama_dengan_lonceng(db, m, kabar):
    from services.web_push_service import _user_may_see
    petugas = await db.users.find_one({"id": m["id"]["petugas"]}, {"_id": 0, "password_hash": 0})
    dapat = {n["id"]: await _user_may_see(petugas, n) for n in await db.notifications.find({}, {"_id": 0}).to_list(None)}
    assert dapat == kabar


async def test_ringkasan_dan_pesan_wa_sama_dengan_lonceng(db, m, kabar):
    from services import wa_alert_service as wa
    from services.digest_service import summarize_for
    uid = m["id"]["petugas"]
    await db.users.update_one({"id": uid}, {"$set": {"phone": "081234567890"}})
    assert (await summarize_for(uid, "warehouse", "2000-01-01", 1))["total"] == sum(kabar.values())
    dapat = {}
    for n in await db.notifications.find({}, {"_id": 0}).to_list(None):
        dapat[n["id"]] = "6281234567890" in {r["phone"].lstrip("+") for r in await wa.resolve_recipients(n, {"send_to_roles": True})}
    assert dapat == kabar


async def test_kepala_tidak_dibatasi(klien, db, m, kabar):
    """Pengawas semua gudang tetap menerima kabar semua gudang."""
    await db.notifications.update_many({}, {"$set": {"recipient_role": "warehouse_admin", "recipient_user": None}})
    semua = await _ok(await klien.get("/api/notifications", headers=m["kepala"]))
    assert {n["id"] for n in semua} == set(kabar)
