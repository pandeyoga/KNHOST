"""C5 di MongoDB ASLI — dua orang bersamaan di pintu syarat bayar: uang masuk melawan "Periksa & lepas", izin kredit melawan pembatalan
pesanan, dua orang memberi izin, dan surat jalan melawan izin yang dicabut. Tugas gudangnya turun tepat sekali atau tidak sama sekali.

Uji HTTP terhadap server yang sedang berjalan (`REACT_APP_BACKEND_URL`), menyiapkan toko dan rollnya sendiri di database uji lokal
(`MONGO_URL`/`DB_NAME`). Tidak untuk database berisi data nyata. Titik mati tiap tulisan: `scripts/uji_mati/syarat_kirim.py`.
"""
import os
import re
import threading
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pymongo
import pytest
import requests

from tests.kirim_muatan import buat_truk, tekan_utama

BASE = os.environ.get("REACT_APP_BACKEND_URL", "http://localhost:8001").rstrip("/") + "/api"
DB = pymongo.MongoClient(os.environ["MONGO_URL"])[os.environ.get("DB_NAME", "test_database")]
ENT, W = "ent_ksc", "wh_jakarta"
#: jeda (ms) orang kedua terhadap orang pertama; negatif = orang kedua lebih dulu
JEDA = (-250, -120, -40, -10, 0, 10, 40, 120, 250)


def _kini():
    return datetime.now(timezone.utc).isoformat()


SANDI = re.search(r"admin@kainnusantara\.id` / `([^`]+)`", (Path(__file__).resolve().parents[2] / "AGENTS.md").read_text(encoding="utf-8")).group(1)


def _uid(a):
    return f"{a}_c5b_{uuid.uuid4().hex[:8]}"


@pytest.fixture(scope="module")
def u():
    out = {}
    for k, e in (("adm", "admin"), ("fin", "finance"), ("mgr", "manager")):
        r = requests.post(f"{BASE}/auth/login", json={"email": f"{e}@kainnusantara.id", "password": SANDI}, timeout=60)
        assert r.status_code == 200, r.text
        out[k] = {"Authorization": f"Bearer {r.json()['token']}", "X-Entity-Id": ENT}
    out["rek"] = DB.bank_accounts.find_one({"entity_id": ENT, "account_type": "bank", "is_active": {"$ne": False}, "purposes": "penerimaan_pelanggan"})["id"]
    return out


def _post(h, p, js=None):
    return requests.post(f"{BASE}{p}", json=js if js is not None else {}, headers={**h, "Idempotency-Key": uuid.uuid4().hex}, timeout=120)


def _barang(n=100.0):
    p = _uid("prd")
    DB.products.insert_one({"id": p, "sku": p.upper()[-12:], "name": f"Kain {p[-4:]}", "price": 10000, "base_unit": "meter", "status": "active", "grade": "A",
                            "lifecycle": "produksi", "category": "uji", "harga_pokok": 4000, "fabric_type": "woven", "line_code": "printing"})
    DB.inventory_rolls.insert_one({"id": _uid("roll"), "roll_no": _uid("C5B"), "product_id": p, "owner_entity_id": ENT, "ownership_type": "internal", "warehouse_id": W,
                                   "status": "available", "active_movement": None, "length_remaining": n, "length_initial": n, "unit": "meter", "lot": "L", "dye_lot": "L",
                                   "grade": "A", "stage": "finished", "unit_cost": 4000, "base_unit_cost": 4000, "reserved_ref": None, "created_at": _kini(), "updated_at": _kini(),
                                   "fabric_type": "woven", "line_code": "printing"})
    DB.inventory_balances.insert_one({"id": _uid("bal"), "product_id": p, "warehouse_id": W, "owner_entity_id": ENT, "available_qty": n, "on_hand_qty": n, "updated_at": _kini()})
    return p


def _pesan(u, term):
    c = _uid("cus")
    DB.customers.insert_one({"id": c, "name": f"Toko {c[-4:]}", "entity_id": ENT, "status": "active", "created_at": _kini(), "addresses": [{
        "id": f"adr_{c}", "label": "Utama", "city": "Jakarta", "address": "Jl. Uji 5", "recipient_name": "Bu Uji", "phone": "081200000005"}]})
    r = _post(u["adm"], "/sales-orders", {"customer_id": c, "shipping_address_id": f"adr_{c}", "entity_id": ENT, "payment_term_code": term,
                                          "items": [{"product_id": _barang(), "quantity": 100, "unit": "meter"}]})
    assert r.status_code == 200, r.text
    return c, r.json()["id"], r.json()["grand_total"]


def _lepas(u, oid):
    return _post(u["adm"], f"/sales-orders/{oid}/review-release", {"note": "uji C5"})


def _menunggak(c):
    """Satu tagihan lama Rp 1.000.000 yang telat 20 hari (batas bawaan 14), beserta jurnalnya."""
    tgl = (datetime.now(timezone.utc) + timedelta(hours=7) - timedelta(days=20)).date().isoformat()
    oid, sj = _uid("so"), _uid("sj")
    DB.sales_orders.insert_one({"id": oid, "number": oid, "customer_id": c, "entity_id": ENT, "status": "shipped", "payment_status": "unpaid", "items": [],
                                "grand_total": 1_000_000.0, "total_amount": 1_000_000.0, "payments": [], "payment_term_days": 0, "payment_term_code": "NET30",
                                "created_at": f"{tgl}T01:00:00+00:00", "updated_at": f"{tgl}T01:00:00+00:00"})
    DB.journal_entries.insert_one({"id": _uid("je"), "number": f"JE-{sj}", "date": tgl, "entity_id": ENT, "status": "posted", "source_type": "shipment_revenue",
                                   "source_id": sj, "ref": {"order_id": oid}, "total_debit": 1_000_000.0, "total_credit": 1_000_000.0, "lines": [
                                       {"account_code": "1-1200", "debit": 1_000_000.0, "credit": 0.0}, {"account_code": "4-1000", "debit": 0.0, "credit": 1_000_000.0}]})


def _ditahan_kredit(u):
    """Pesanan tempo yang sudah diminta lepas, pelanggannya menunggak sesudah pesanan dibuat, izinnya diajukan."""
    c, oid, gt = _pesan(u, "NET30")
    _menunggak(c)
    r = _lepas(u, oid)
    assert r.status_code == 409 and "ditahan kredit" in r.text, r.text
    r = _post(u["adm"], f"/customers/{c}/credit-override", {"amount": gt, "scope": "pesanan", "order_id": oid, "reason_code": "cr_jaminan"})
    assert r.status_code == 200, r.text
    return c, oid, r.json()["id"]


def _bersama(jeda, a, b):
    """Jalankan `a` dan `b`; `b` mulai `jeda` ms sesudah `a` (negatif = sebelumnya). → (jawaban a, jawaban b)."""
    hasil = [None, None]

    def jalan(i, fn, tunda):
        time.sleep(tunda)
        hasil[i] = fn()
    t = [threading.Thread(target=jalan, args=(0, a, max(0, -jeda) / 1000)), threading.Thread(target=jalan, args=(1, b, max(0, jeda) / 1000))]
    [x.start() for x in t]
    [x.join() for x in t]
    return hasil


def _so(oid):
    return DB.sales_orders.find_one({"id": oid}, {"_id": 0})


def _tugas(oid):
    return list(DB.wms_tasks.find({"order_id": oid, "flow_type": "outbound", "status": {"$ne": "cancelled"}}, {"_id": 0}))


def _truk(u, oid):
    """Buat pengiriman untuk barang pesanan ini yang sudah diambil. → tombol Berangkat yang tinggal ditekan."""
    tolak, p = buat_truk(BASE, u["adm"], oid, W, izin=u["mgr"])
    assert p, tolak.text[:300]
    return lambda: tekan_utama(BASE, u["adm"], p)


def test_bayar_lawan_lepas(u):
    for jeda in JEDA:
        c, oid, gt = _pesan(u, "CBD")
        a, b = _bersama(jeda, lambda: _post(u["fin"], "/ar-receipts", {
            "customer_id": c, "entity_id": ENT, "amount": gt, "method": "transfer", "account_id": u["rek"], "reference_no": _uid("trf"),
            "allocations": [{"order_id": oid, "amount": gt}]}), lambda: _lepas(u, oid))
        assert a.status_code == 200 and b.status_code in (200, 409), (jeda, a.text[:200], b.text[:200])
        if not _tugas(oid):      # lepasnya ditolak karena pesanannya sedang dikunci kwitansi: tekan sekali lagi
            assert b.status_code == 409, (jeda, b.text[:300], _so(oid)["status"])
            assert _lepas(u, oid).status_code == 200
        so = _so(oid)
        assert len(_tugas(oid)) == 1 and so["status"] == "confirmed" and "saga_lock" not in so and not so.get("pay_hold"), (jeda, so["status"])


def test_izin_lawan_batal(u):
    for jeda in JEDA:
        _, oid, izin = _ditahan_kredit(u)
        a, b = _bersama(jeda, lambda: _post(u["mgr"], f"/credit-overrides/{izin}/decision", {"decision": "approve", "reason": "ada giro mundur"}),
                        lambda: _post(u["adm"], f"/sales-orders/{oid}/cancel", {"reason": "toko membatalkan"}))
        so, tugas = _so(oid), _tugas(oid)
        assert a.status_code in (200, 409) and b.status_code in (200, 400, 409), (jeda, a.text[:200], b.text[:200])
        assert "saga_lock" not in so and not so.get("lepas_lanjut"), (jeda, so["status"])
        if so["status"] == "cancelled":
            assert not tugas and not DB.inventory_rolls.count_documents({"reserved_ref.id": oid}), jeda
        else:
            assert so["status"] == "confirmed" and len(tugas) == 1, (jeda, so["status"], b.text[:300])


def test_dua_orang_memberi_izin(u):
    for jeda in (-10, 0, 10):
        _, oid, izin = _ditahan_kredit(u)
        badan = {"decision": "approve", "reason": "ada giro mundur"}
        a, b = _bersama(jeda, lambda: _post(u["mgr"], f"/credit-overrides/{izin}/decision", badan), lambda: _post(u["adm"], f"/credit-overrides/{izin}/decision", badan))
        assert sorted((a.status_code, b.status_code)) == [200, 409], (a.text[:200], b.text[:200])
        assert len(_tugas(oid)) == 1 and DB.credit_overrides.find_one({"id": izin})["remaining_amount"] == 0


def test_surat_jalan_lawan_izin_dicabut(u):
    """Izin "kirim tanpa lunas" dicabut saat barangnya dikirim: surat jalan terbit atas izin yang masih berlaku, atau ditolak."""
    for jeda in JEDA:
        _, oid, _ = _pesan(u, "CBD")
        assert _lepas(u, oid).json()["released"] is False
        jalur = f"/sales-orders/{oid}/dispatch-payment-release"
        assert _post(u["fin"], jalur, {"reason": "transfer sore ini"}).status_code == 200
        (t,) = _tugas(oid)
        roll = DB.inventory_rolls.find_one({"reserved_ref.id": oid})
        r = requests.post(f"{BASE}/outbound/tasks/{t['id']}/scan-pick", params={"roll_id": roll["id"], "actual_qty": 100}, headers=u["adm"], timeout=60)
        assert r.status_code == 200, r.text
        berangkat = _truk(u, oid)
        a, b = _bersama(jeda, berangkat, lambda: _post(u["fin"], f"{jalur}/revoke", {"reason": "transfernya batal"}))
        assert b.status_code == 200, b.text
        n = DB.shipments.count_documents({"order_id": oid})
        assert (a.status_code, n) in ((200, 1), (409, 0)), (jeda, a.status_code, a.text[:200], n)
        if n == 0:
            assert "belum dibayar" in a.text and berangkat().status_code == 409


def test_unduhan_untuk_gudang_tanpa_angka(u):
    """Semua dataset Pusat Export yang boleh diunduh orang gudang, dengan pesanan yang ditahan dan izinnya terlampaui: tidak satu pun angkanya terbaca."""
    _, oid, _ = _pesan(u, "CBD")
    _lepas(u, oid)
    assert _post(u["fin"], f"/sales-orders/{oid}/dispatch-payment-release", {"reason": "transfer sore ini"}).status_code == 200
    khas = [7_310_119, 7_350_132, 7_390_145, 7_430_158, 7_470_171]
    DB.sales_orders.update_one({"id": oid}, {"$set": {
        "grand_total": khas[0], "total_amount": khas[0], "dispatch_payment_release.shortfall_at_release": khas[1], "dispatch_payment_release.required_at_release": khas[2],
        "credit_hold": True, "credit_hold_info": {"checkpoint": "surat_jalan", "exposure": {"open_orders": khas[3], "total": khas[3]},
                                                  "reasons": [{"code": "TELAT", "hari": 20, "message": f"senilai Rp {khas[4]:,}".replace(",", ".")}]}}})
    r = requests.post(f"{BASE}/auth/login", json={"email": "warehouse@kainnusantara.id", "password": SANDI}, timeout=60)
    h = {"Authorization": f"Bearer {r.json()['token']}", "X-Entity-Id": ENT}
    r = requests.get(f"{BASE}/export-center/datasets", headers=h, timeout=60)
    unduh, bocor = 0, {}
    for ds in r.json()["datasets"] if r.status_code == 200 else []:
        r2 = requests.post(f"{BASE}/export-center/quick", headers=h, timeout=120,
                           json={"dataset": ds["id"], "columns": [c["key"] for c in ds["columns"]][:60], "format": "csv"})
        unduh += r2.status_code == 200
        ada = [n for n in khas if str(n) in r2.text or f"{n:,}".replace(",", ".") in r2.text]
        if ada:
            bocor[ds["id"]] = ada
    assert not bocor and (r.status_code == 403 or unduh >= 3), (r.status_code, unduh, bocor)

