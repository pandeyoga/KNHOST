"""PP-28 di MongoDB ASLI — dua orang bersamaan: manajer menyetujui melawan sales membatalkan, lepas semua roll melawan lepas ke gudang dan ambil,
dan manajer memutus melawan batas 7 hari. Pesanannya tidak pernah separuh: rollnya dipegang tepat sebanyak yang tertulis, dan tidak ada tugas
gudang untuk pesanan yang belum disetujui atau sudah dilepas.

Uji HTTP terhadap server yang sedang berjalan (`REACT_APP_BACKEND_URL`) di database uji lokal (`MONGO_URL`/`DB_NAME`). Tidak untuk data nyata.
Titik mati tiap tulisan: `scripts/uji_mati/lepas_roll.py`.
"""
import time
from datetime import datetime, timedelta, timezone

import pytest
import requests

from tests.test_bp_C5_syarat_kirim_mongo import BASE, DB, _bersama, _kini, _lepas, _pesan, _post, _so, _tugas, _uid, u  # noqa: F401

JEDA = (-200, -60, -10, 0, 10, 60, 200)
ALASAN = "toko minta ditunda"


def _jam(n):
    return (datetime.now(timezone.utc) + timedelta(hours=n)).isoformat()


def _dipegang(oid):
    return round(sum(r["length_remaining"] for r in DB.inventory_rolls.find({"reserved_ref.id": oid}))
                 + sum(x["qty"] for r in DB.inventory_rolls.find({"length_reservations.ref.id": oid}) for x in r["length_reservations"] if x["ref"]["id"] == oid), 2)


def _utuh(oid, tanda=""):
    """Yang dipegang = yang tertulis; dipegang + ditunggu = yang dipesan (kecuali pesanannya mati); kuncinya lepas."""
    for _ in range(50):   # pembagian stok sesudah jawabannya terkirim (`pembagian`) memegang kunci sesaat; yang tertinggal tetap ketahuan
        so = _so(oid)
        if "saga_lock" not in so:
            break
        time.sleep(0.1)
    tulis = round(sum(a["quantity"] for a in so.get("allocations") or []), 2)
    tunggu = round(sum(b["backorder_qty"] for b in so.get("backorders") or [] if b.get("status") != "fulfilled"), 2)
    assert "saga_lock" not in so and _dipegang(oid) == (0 if so["status"] == "cancelled" else tulis), (tanda, so["status"], _dipegang(oid), tulis, so.get("saga_lock"))
    assert so["status"] in ("cancelled", "expired") or tulis + tunggu == 100, (tanda, so["status"], tulis, tunggu)
    if so["status"] not in ("confirmed", "partially_picked", "picked"):
        assert not _tugas(oid), (tanda, so["status"])
    return so


def _menunggu(u, jam=0.0, batas=72.0, diperiksa=True):
    _c, oid, gt = _pesan(u, "NET30")
    p = {"id": _uid("soappr"), "type": "nilai", "required_role": "manager", "status": "pending", "requested_at": _jam(-jam), "requested_by": "Sales", "amount": gt}
    DB.sales_orders.update_one({"id": oid}, {"$set": {
        "status": "waiting_approval", "pending_approvals": [p], "approval_required": True, "reservation_expires_at": _jam(batas),
        **({"release": {"requested": True, "by": "Admin Sales"}, "verification": {"status": "verified", "by": "Admin Sales"}} if diperiksa else {})}})
    return oid, p["id"]


def _setujui(u, oid, pid):
    return _post(u["mgr"], f"/sales-orders/{oid}/approvals/{pid}/decide", {"decision": "approve", "notes": "sudah dicek"})


def _lepas_semua(u, oid):
    return _post(u["adm"], f"/sales-orders/{oid}/items/semua/release-rolls", {"roll_ids": [], "reason": ALASAN})


def _pesan_ulang(u, oid):
    return _post(u["adm"], f"/sales-orders/{oid}/extend-reservation", {"pesan_ulang": True})


def _sapu(u):
    return requests.post(f"{BASE}/scheduler/jobs/reservation_expiry/run", headers=u["adm"], json={}, timeout=120)


def test_setujui_lawan_batal(u):  # noqa: F811
    hasil = set()
    for jeda in JEDA:
        oid, pid = _menunggu(u)
        a, b = _bersama(jeda, lambda: _setujui(u, oid, pid), lambda: _post(u["adm"], f"/sales-orders/{oid}/cancel", {"reason": "toko tidak jadi"}))
        assert a.status_code in (200, 409) and b.status_code in (200, 202, 400, 409), (jeda, a.text[:200], b.text[:200])
        so = _utuh(oid, jeda)
        if so["status"] == "cancelled":
            assert _dipegang(oid) == 0 and not _tugas(oid), jeda
        else:   # disetujui dan langsung turun; batalnya ditolak karena sedang diproses, atau menunggu persetujuan batal
            assert so["status"] == "confirmed" and len(_tugas(oid)) == 1, (jeda, so["status"], b.text[:200])
        hasil.add(so["status"])
    assert hasil <= {"cancelled", "confirmed"}, hasil


def test_diajukan_batal_lawan_disetujui(u):  # noqa: F811
    """Permintaan batalnya masuk bersamaan dengan persetujuan manajer: bila permintaannya lebih dulu, tidak ada tugas gudang yang lahir."""
    for jeda in JEDA:
        oid, pid = _menunggu(u)

        def ajukan():
            return DB.sales_orders.update_one({"id": oid, "status": {"$in": ["waiting_approval", "approved"]}}, {"$set": {"cancel_request": {
                "id": _uid("scr"), "status": "pending", "action": "cancel", "reason": "toko ragu", "requested_by": "Sales", "requested_at": _kini(), "amount": 1}}})
        a, b = _bersama(jeda, lambda: _setujui(u, oid, pid), ajukan)
        if a.status_code == 409:   # pesanannya baru saja berubah di bawah tangan manajer: tekan sekali lagi
            a = _setujui(u, oid, pid)
        assert a.status_code == 200, (jeda, a.text[:200])
        so = _so(oid)
        assert (so["status"], len(_tugas(oid))) in (("approved", 0), ("confirmed", 1)), (jeda, so["status"])
        if so["status"] == "approved":
            assert b.modified_count == 1
            r = _post(u["adm"], f"/sales-orders/{oid}/cancel-request/decision", {"decision": "reject", "note": "tetap dikirim"})
            assert r.status_code == 200 and len(_tugas(oid)) == 1, (jeda, r.text[:200])


def test_lepas_semua_lawan_ke_gudang(u):  # noqa: F811
    for jeda in JEDA:
        _c, oid, _gt = _pesan(u, "NET30")
        a, b = _bersama(jeda, lambda: _lepas(u, oid), lambda: _lepas_semua(u, oid))
        assert a.status_code in (200, 409) and b.status_code in (200, 409), (jeda, a.text[:200], b.text[:200])
        so = _utuh(oid, jeda)
        if so["status"] == "confirmed":
            assert len(_tugas(oid)) == 1 and _dipegang(oid) == 100, jeda
        elif not so["allocations"]:
            assert so["status"] in ("waiting_stock", "approved"), (jeda, so["status"])


def test_lepas_semua_lawan_ambil(u):  # noqa: F811
    """Sudah di gudang: rollnya tidak bisa dilepas dari pesanannya selagi diambil."""
    for jeda in (-60, 0, 60):
        _c, oid, _gt = _pesan(u, "NET30")
        assert _lepas(u, oid).json()["released"] is True
        (t,), roll = _tugas(oid), DB.inventory_rolls.find_one({"reserved_ref.id": oid})
        a, b = _bersama(jeda, lambda: requests.post(f"{BASE}/outbound/tasks/{t['id']}/scan-pick", params={"roll_id": roll["id"], "actual_qty": 100}, headers=u["adm"], timeout=60),
                        lambda: _lepas_semua(u, oid))
        assert a.status_code == 200 and b.status_code == 409 and _dipegang(oid) == 100, (jeda, a.text[:200], b.text[:200])


def test_pesan_ulang_dua_kali_bersamaan(u):  # noqa: F811
    for jeda in (-10, 0, 10):
        _c, oid, _gt = _pesan(u, "NET30")
        assert _lepas_semua(u, oid).status_code == 200
        a, b = _bersama(jeda, lambda: _pesan_ulang(u, oid), lambda: _pesan_ulang(u, oid))
        assert 200 in (a.status_code, b.status_code) and {a.status_code, b.status_code} <= {200, 409}, (a.text[:200], b.text[:200])
        assert _utuh(oid, jeda)["status"] == "reserved" and _dipegang(oid) == 100


def test_manajer_memutus_lawan_batas_tujuh_hari(u):  # noqa: F811
    """Batas menunggunya lewat tepat saat manajer menekan Setujui: rollnya tetap dipegang pesanan yang disetujui, atau lepas dan pesanannya
    disetujui sebagai Pending. Tidak pernah gugur, tidak pernah disetujui tanpa catatan ke mana rollnya."""
    for jeda in JEDA:
        oid, pid = _menunggu(u, jam=169, batas=-0.1)
        a, b = _bersama(jeda, lambda: _setujui(u, oid, pid), lambda: _sapu(u))
        assert b.status_code == 200, b.text[:200]
        if a.status_code != 200:   # sedang dilepas: tekan sekali lagi
            assert a.status_code == 409, (jeda, a.text[:200])
            assert _setujui(u, oid, pid).status_code == 200
        so = _utuh(oid, jeda)
        assert so["pending_approvals"][0]["status"] == "approved", jeda
        assert (so["status"], len(so["allocations"]), len(_tugas(oid))) in (("confirmed", 1, 1), ("approved", 0, 0)), (jeda, so["status"], so["allocations"])
        if so["status"] == "approved":
            assert _pesan_ulang(u, oid).status_code == 200
            assert _so(oid)["status"] == "confirmed" and len(_tugas(oid)) == 1, jeda


@pytest.mark.parametrize("ditolak", ["alasan kosong", "alamat lama"])
def test_cara_lama_ditolak(u, ditolak):  # noqa: F811
    _c, oid, _gt = _pesan(u, "NET30")
    r = _post(u["adm"], f"/sales-orders/{oid}/items/semua/release-rolls", {"roll_ids": [], "reason": ""}) if ditolak == "alasan kosong" else _post(
        u["adm"], f"/sales-orders/{oid}/release-reservation")
    assert r.status_code == (422 if ditolak == "alasan kosong" else 410) and _utuh(oid)["status"] == "reserved" and _dipegang(oid) == 100


def test_surat_jalan_lawan_giro_ditolak(u):  # noqa: F811
    """Manajer mengizinkan kirim karena ada giro, lalu gironya dibatalkan saat barangnya hendak berangkat: berangkat sebelum gironya batal, atau
    ditolak. Izinnya gugur dan pemberi izinnya dikabari tepat sekali."""
    DB.bank_accounts.update_one({"id": u["rek"]}, {"$addToSet": {"payment_method_codes": "giro"}})
    hasil = set()
    for jeda in JEDA:
        c, oid, gt = _pesan(u, "CBD")
        assert _lepas(u, oid).status_code == 200
        rc = _post(u["fin"], "/ar-receipts", {"customer_id": c, "entity_id": "ent_ksc", "amount": gt, "method": "giro", "account_id": u["rek"], "reference_no": _uid("BG"),
                                              "giro_due_date": "2027-01-10", "allocations": [{"order_id": oid, "amount": gt}]})
        assert rc.status_code == 200, rc.text
        assert _post(u["mgr"], f"/sales-orders/{oid}/dispatch-payment-release", {"reason": "giro bank besar"}).status_code == 200
        (t,), roll = _tugas(oid), DB.inventory_rolls.find_one({"reserved_ref.id": oid})
        assert requests.post(f"{BASE}/outbound/tasks/{t['id']}/scan-pick", params={"roll_id": roll["id"], "actual_qty": 100}, headers=u["adm"], timeout=60).status_code == 200
        assert _post(u["mgr"], f"/outbound/so/{oid}/loading-check/override", {"reason": "uji tanpa alat baca label"}).status_code == 200
        a, b = _bersama(jeda, lambda: _post(u["adm"], f"/outbound/tasks/{t['id']}/dispatch"), lambda: _post(u["adm"], f"/ar-receipts/{rc.json()['id']}/void", {}))
        assert b.status_code == 200 and a.status_code in (200, 409), (jeda, a.text[:300], b.text[:300])
        gerbang = requests.get(f"{BASE}/sales-orders/{oid}/dispatch-payment-gate", headers=u["adm"], timeout=60).json()
        assert gerbang["blocked"] and gerbang["release_exceeded"]["sebab"] == "giro", (jeda, gerbang)
        izin = _so(oid)["dispatch_payment_release"]
        assert DB.notifications.count_documents({"doc_id": oid, "type": "izin_giro_gugur", "recipient_user": izin["by_id"]}) == 1, jeda
        if a.status_code == 409:
            assert "gugur" in a.text and _post(u["adm"], f"/outbound/tasks/{t['id']}/dispatch").status_code == 409, a.text[:300]
        hasil.add(a.status_code)
    assert hasil == {200, 409}, hasil


def test_ganti_roll_lawan_pesan_ulang(u):  # noqa: F811
    """Rollnya dilepas semua, lalu dua orang menahannya lagi lewat dua pintu: rollnya dipegang sekali dan batas bayarnya berjalan."""
    for jeda in JEDA:
        _c, oid, _gt = _pesan(u, "CBD")
        assert _lepas(u, oid).status_code == 200 and _lepas_semua(u, oid).status_code == 200
        pid = _so(oid)["items"][0]["product_id"]
        roll = DB.inventory_rolls.find_one({"product_id": pid, "status": "available"})
        a, b = _bersama(jeda, lambda: _pesan_ulang(u, oid), lambda: _post(u["adm"], f"/sales-orders/{oid}/items/{pid}/reallocate", {
            "roll_lines": [{"roll_id": roll["id"], "take_qty": 100}]}))
        assert {a.status_code, b.status_code} <= {200, 409} and 200 in (a.status_code, b.status_code), (jeda, a.text[:200], b.text[:200])
        so = _utuh(oid, jeda)
        assert so["status"] == "approved" and _dipegang(oid) == 100 and so["pay_hold"]["due_at"] > _jam(70), (jeda, so.get("pay_hold"))
