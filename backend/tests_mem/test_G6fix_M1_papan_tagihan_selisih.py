"""Tinjauan akhir G6 kursi makloon M-1 (INV-HOME-01) — angka papan "Tagihan supplier menunggu ACC" = daftar layar
tujuannya. Antrean `vendor_bill` menghitung tagihan jasa makloon `awaiting_invoice` yang SELISIH fakturnya menunggu
persetujuan (G6-B T3-I3), tetapi tab "Menunggu Persetujuan" Tagihan Supplier (`GET /vendor-bills?status=pending_approval`)
dulu tidak memuatnya (probe PK5). Kini satu definisi (`approval_backlog_service.Q_TAGIHAN_MENUNGGU_ACC`) dipakai antrean,
daftar, dan hitungan tab; baris papan membuka layar dengan saringan itu (preset); baris tagihan berselisih menunggu
membawa tautan Order Makloon (keputusannya di sana)."""
from __future__ import annotations

import pytest

from test_G6B_T2_selisih_otomatis import KSC, spk

pytestmark = pytest.mark.anyio


async def test_M1_PK5_papan_vs_tab_menunggu_persetujuan(klien, kepala_admin, db):
    from services import approval_backlog_service as abs_
    mko, bill, *_ = await spk(db)
    r = await klien.post(f"/api/makloon-orders/{mko}/steps/1/service-invoice", headers=kepala_admin,
                         json={"supplier_invoice_no": "INV-M1", "net_amount": 2_100_000, "ppn_amount": 0,
                               "alasan": "obat celup naik sesuai kesepakatan"})
    assert r.status_code == 200, r.text
    papan = await abs_.queue_detail("vendor_bill", KSC, limit=200)
    assert bill in [x["id"] for x in papan["rows"]]
    r = await klien.get("/api/vendor-bills", headers=kepala_admin, params={"status": "pending_approval",
                                                                           "entity_id": KSC})
    assert r.status_code == 200, r.text
    tab = {b["id"]: b for b in r.json()}
    assert bill in tab, "baris papan tidak ada di daftar layar tujuan papan"
    assert tab[bill]["status"] == "awaiting_invoice"
    link = tab[bill]["makloon_order_link"]
    assert (link["view"], link["focus_id"]) == ("makloon-orders", mko)
    n_papan = await db.vendor_bills.count_documents({**abs_.Q_TAGIHAN_MENUNGGU_ACC, "entity_id": KSC})
    assert len(tab) == n_papan
    r = await klien.get("/api/vendor-bills/status-counts", headers=kepala_admin, params={"entity_id": KSC})
    hitung = r.json()
    assert hitung["pending_approval"] == len(tab)
    assert hitung["awaiting_invoice"] == await db.vendor_bills.count_documents({"entity_id": KSC,
                                                                                 "status": "awaiting_invoice"})
    baris = next(q for q in (await abs_.backlog(KSC))["all_items"] if q["key"] == "vendor_bill")
    assert baris["count"] >= 1 and baris.get("preset") == {"status": "pending_approval"}


async def test_M1_tagihan_menunggu_faktur_tanpa_pengajuan_tidak_ikut(klien, kepala_admin, db):
    mko, bill, *_ = await spk(db)
    r = await klien.get("/api/vendor-bills", headers=kepala_admin, params={"status": "pending_approval",
                                                                           "entity_id": KSC})
    assert bill not in [b["id"] for b in r.json()]
    r = await klien.get("/api/vendor-bills", headers=kepala_admin, params={"status": "awaiting_invoice",
                                                                           "entity_id": KSC})
    b = next(x for x in r.json() if x["id"] == bill)
    assert "makloon_order_link" not in b
