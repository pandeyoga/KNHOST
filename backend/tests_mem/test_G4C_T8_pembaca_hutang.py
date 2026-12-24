"""G4-C T8 (VB-2, rancangan vendor biaya §5.6–§5.7; keputusan M25, F7) — pembaca hutang per jenis (Hutang Usaha / Hutang
Biaya) + saringan izin tagihan biaya.

Fixture: satu tagihan pemasok produk lama disisipkan langsung (`vb_t8_usaha`, Rp 500.000, tanpa jurnal) supaya rekonsiliasi
usaha punya angka; satu tagihan biaya lewat API (DPP 700.000 + PPN 77.000 = Rp 777.000 ≤ batas → diposting pengaju:
Cr 2-1120 777.000), jatuh tempo hari ini (masuk meja "Hutang jatuh tempo"). "Hari ini" = tanggal buku WIB, sama dengan
yang dipakai umur hutang; tanggal UTC pukul 00.00–07.00 WIB masih kemarin sehingga tagihannya terhitung telat 1 hari.
Hitungan tangan:
  * rekonsiliasi usaha sebelum = sesudah tagihan biaya (Σ tagihan usaha 500.000; saldo akun hutang usaha 0);
  * rekonsiliasi biaya: tagihan 777.000 = saldo 2-1120 777.000 → selisih 0;
  * `by_ledger`: usaha 500.000 (1 tagihan), biaya 777.000 (1 tagihan).
"""
import importlib
import re
import sys
from pathlib import Path

import pytest

from core_utils import now_iso
from services import config_resolver as resolver
from services.book_date import tanggal_buku

KSC = "ent_ksc"
REPO = Path(__file__).resolve().parents[2]
BARIS = [{"description": "Kertas & tinta", "expense_account_code": "6-4100", "amount": 400000},
         {"description": "Kurir dokumen", "expense_account_code": "6-4500", "amount": 300000}]


@pytest.fixture(scope="module")
async def siap(klien, kepala_admin, akun, sesi, peran_tanpa_acuan, db):
    await resolver.set_value("tagihan_biaya.aktif", True, scope_type="entity", scope_id=KSC, reason="uji G4-C T8")
    vid = (await klien.post("/api/expense-vendors", headers=kepala_admin, json={"name": "Kurir T8"})).json()["id"]
    await db.suppliers.insert_one({"id": "sup_t8", "name": "Pemasok Kain T8", "entity_id": KSC, "status": "active"})
    await db.vendor_bills.insert_one({"id": "vb_t8_usaha", "bill_number": "VB-T8-U", "entity_id": KSC,
                                      "status": "posted", "supplier_id": "sup_t8", "supplier_name": "Pemasok Kain T8",
                                      "grand_total": 500000, "amount_paid": 0, "payments": [], "po_id": "",
                                      "bill_date": tanggal_buku(), "due_date": tanggal_buku(),
                                      "created_at": now_iso()})

    async def tagihan_biaya(inv):
        r = await klien.post("/api/expense-bills", headers=kepala_admin, json={
            "vendor_id": vid, "supplier_invoice_no": inv, "bill_date": tanggal_buku(), "due_date": tanggal_buku(),
            "lines": BARIS, "tax_mode": "ppn", "ppn_amount": 77000})
        assert r.status_code == 200, r.text
        r = await klien.post(f"/api/expense-bills/{r.json()['id']}/submit", headers=kepala_admin)
        assert r.status_code == 200 and r.json()["status"] == "posted", r.text
        return r.json()["id"]

    async def h(izin, label):
        return await sesi(await akun(await peran_tanpa_acuan(izin, label=label)))
    return {"vid": vid, "tagihan_biaya": tagihan_biaya, "h": h}


async def _ringkas(klien, h, **params):
    r = await klien.get("/api/vendor-bills/payables/summary", headers=h, params=params)
    assert r.status_code == 200, r.text
    return r.json()


async def test_G4C_T8_U8_rekonsiliasi_per_jenis(klien, kepala_admin, siap):
    sebelum = await _ringkas(klien, kepala_admin)
    siap["b1"] = await siap["tagihan_biaya"]("INV-T8-1")
    sesudah = await _ringkas(klien, kepala_admin)
    # rekonsiliasi usaha (kunci lama `reconciliation`) tidak tersentuh tagihan biaya
    assert sesudah["reconciliation"] == sebelum["reconciliation"]
    assert sesudah["reconciliation"]["bills_outstanding"] == 500000
    rb = sesudah["reconciliation_by_ledger"]
    assert rb["usaha"] == sesudah["reconciliation"]
    assert (rb["biaya"]["bills_outstanding"], rb["biaya"]["gl_balance"], rb["biaya"]["unexplained"]) == \
        (777000, 777000, 0)
    kunci_umur = [x["key"] for x in sesudah["aging_labels"]]
    bl = sesudah["by_ledger"]
    assert (bl["usaha"]["total_outstanding"], bl["usaha"]["bill_count"]) == (500000, 1)
    assert (bl["biaya"]["total_outstanding"], bl["biaya"]["bill_count"]) == (777000, 1)
    assert list(bl["biaya"]["aging"]) == kunci_umur and bl["biaya"]["aging"]["not_due"] == 777000
    assert sesudah["total_outstanding"] == 1277000
    # ?ledger=biaya → hanya tagihan biaya; ?ledger=usaha → tanpa tagihan biaya; nilai lain → 400
    b = await _ringkas(klien, kepala_admin, ledger="biaya")
    assert [x["bill_id"] for x in b["bills"]] == [siap["b1"]] and b["total_outstanding"] == 777000
    assert b["bills"][0]["ap_ledger"] == "biaya"
    u = await _ringkas(klien, kepala_admin, ledger="usaha")
    assert [x["bill_id"] for x in u["bills"]] == ["vb_t8_usaha"] and u["total_outstanding"] == 500000
    r = await klien.get("/api/vendor-bills/payables/summary", headers=kepala_admin, params={"ledger": "lain"})
    assert r.status_code == 400, r.text
    # daftar Hutang per Pemasok: ?ledger + kolom jenis pemasok
    r = await klien.get("/api/vendor-bills/payables/by-supplier", headers=kepala_admin, params={"ledger": "biaya"})
    assert r.status_code == 200, r.text
    assert [(x["supplier_id"], x["vendor_kind"]) for x in r.json()["rows"]] == [(siap["vid"], "non_produk")]
    r = await klien.get("/api/vendor-bills/payables/by-supplier", headers=kepala_admin)
    assert {(x["supplier_id"], x["vendor_kind"]) for x in r.json()["rows"]} == \
        {(siap["vid"], "non_produk"), ("sup_t8", "produk")}
    # daftar tagihan: saring jenis
    r = await klien.get("/api/vendor-bills", headers=kepala_admin, params={"ledger": "biaya"})
    assert [x["id"] for x in r.json()] == [siap["b1"]]


async def test_G4C_T8_izin_lihat_tagihan_pemasok_saja(klien, siap):
    h = await siap["h"]({"vendor_bill": ["view"]}, "Lihat Tagihan Pemasok T8")
    r = await klien.get("/api/vendor-bills", headers=h)
    assert r.status_code == 200 and [x["id"] for x in r.json()] == ["vb_t8_usaha"], r.text
    r = await klien.get("/api/vendor-bills", headers=h, params={"page": 1, "page_size": 20})
    assert [x["id"] for x in r.json()["items"]] == ["vb_t8_usaha"], r.text
    r = await klien.get(f"/api/vendor-bills/{siap['b1']}", headers=h)
    assert r.status_code == 404, r.text
    r = await klien.get("/api/vendor-bills/status-counts", headers=h)
    assert r.json() == {"posted": 1, "all": 1}, r.text
    s = await _ringkas(klien, h)
    assert [x["bill_id"] for x in s["bills"]] == ["vb_t8_usaha"] and s["total_outstanding"] == 500000
    assert set(s["by_ledger"]) == {"usaha"} and set(s["reconciliation_by_ledger"]) == {"usaha"}
    assert (await _ringkas(klien, h, ledger="biaya"))["bills"] == []
    r = await klien.get("/api/vendor-bills/payables/by-supplier", headers=h)
    assert [x["supplier_id"] for x in r.json()["rows"]] == ["sup_t8"], r.text
    r = await klien.get(f"/api/vendor-bills/payables/by-supplier/{siap['vid']}", headers=h)
    assert r.status_code == 200 and r.json()["bills"] == [], r.text
    r = await klien.get("/api/finance/desk", headers=h)
    assert r.status_code == 200, r.text
    q = {x["id"]: x for x in r.json()["queues"]}
    assert [x["ref_id"] for x in q["hutang_jatuh_tempo"]["rows"]] == ["vb_t8_usaha"]


async def test_G4C_T8_izin_lihat_tagihan_biaya_saja(klien, siap):
    h = await siap["h"]({"expense_bill": ["view"]}, "Lihat Tagihan Biaya T8")
    r = await klien.get("/api/vendor-bills", headers=h)
    assert r.status_code == 200 and [x["id"] for x in r.json()] == [siap["b1"]], r.text
    assert (await klien.get(f"/api/vendor-bills/{siap['b1']}", headers=h)).status_code == 200
    assert (await klien.get("/api/vendor-bills/vb_t8_usaha", headers=h)).status_code == 404
    assert (await klien.get("/api/vendor-bills/status-counts", headers=h)).json() == {"posted": 1, "all": 1}
    s = await _ringkas(klien, h)
    assert [x["bill_id"] for x in s["bills"]] == [siap["b1"]] and s["total_outstanding"] == 777000
    assert s["reconciliation"] is None and set(s["reconciliation_by_ledger"]) == {"biaya"}
    r = await klien.get("/api/vendor-bills/payables/by-supplier", headers=h)
    assert [(x["supplier_id"], x["vendor_kind"]) for x in r.json()["rows"]] == [(siap["vid"], "non_produk")]
    r = await klien.get("/api/vendor-bills/payables/by-supplier/sup_t8", headers=h)
    assert r.status_code == 200 and r.json()["bills"] == [], r.text


async def test_G4C_T8_meja_jatuh_tempo_pemegang_dua_izin(klien, kepala_admin, siap):
    r = await klien.get("/api/finance/desk", headers=kepala_admin)
    assert r.status_code == 200, r.text
    q = {x["id"]: x for x in r.json()["queues"]}
    assert {x["ref_id"] for x in q["hutang_jatuh_tempo"]["rows"]} >= {"vb_t8_usaha", siap["b1"]}


async def _unduh(klien, h, dataset):
    r = await klien.post("/api/export-center/preview", headers=h, json={
        "dataset": dataset, "columns": ["bill_number", "outstanding"], "entity_scope": "all", "limit": 200})
    return r


async def test_G4C_T8_unduhan_per_jenis_hutang(klien, kepala_admin, siap, db):
    no_biaya = (await db.vendor_bills.find_one({"id": siap["b1"]}))["bill_number"]
    r = await _unduh(klien, kepala_admin, "vendor_bills")
    assert r.status_code == 200, r.text
    assert [x["bill_number"] for x in r.json()["rows"]] == ["VB-T8-U"]
    r = await _unduh(klien, kepala_admin, "expense_bills")
    assert r.status_code == 200, r.text
    assert [(x["bill_number"], x["outstanding"]) for x in r.json()["rows"]] == [(no_biaya, 777000)]
    h = await siap["h"]({"vendor_bill": ["view"]}, "Unduh Tagihan Pemasok T8")
    assert (await _unduh(klien, h, "expense_bills")).status_code == 403


async def test_G4C_T8_invarian_integritas_biaya(db, capsys):
    sys.path.insert(0, str(REPO / "scripts"))
    vdi = importlib.import_module("verify_data_integrity")
    awal = dict(vdi.results)
    await vdi.layer_expense_bill_invariants(db)
    keluar = capsys.readouterr().out
    assert vdi.results["fail"] == awal["fail"], keluar
    assert re.search(r"PASS.*INV-VB-01", keluar) and re.search(r"PASS.*INV-VB-02", keluar), keluar
    # tagihan biaya tanpa potret jenis + tagihan biaya tanpa jurnal → merah
    await db.vendor_bills.insert_one({"id": "vb_t8_rusak", "bill_number": "VB-T8-X", "entity_id": KSC,
                                      "status": "posted", "bill_type": "expense", "supplier_id": "sup_t8",
                                      "grand_total": 1000, "amount_paid": 0, "created_at": now_iso()})
    try:
        awal = dict(vdi.results)
        await vdi.layer_expense_bill_invariants(db)
        keluar = capsys.readouterr().out
        assert vdi.results["fail"] == awal["fail"] + 2, keluar   # 01: tanpa potret & pemasok produk; 02: tanpa jurnal
        assert re.search(r"FAIL.*INV-VB-01", keluar) and "VB-T8-X" in keluar, keluar
        await db.vendor_bills.update_one({"id": "vb_t8_rusak"}, {"$set": {"ap_ledger": "biaya"}})
        await db.suppliers.update_one({"id": "sup_t8"}, {"$set": {"vendor_kind": "non_produk"}})
        awal = dict(vdi.results)
        await vdi.layer_expense_bill_invariants(db)
        keluar = capsys.readouterr().out
        assert vdi.results["fail"] == awal["fail"] + 1, keluar
        assert re.search(r"FAIL.*INV-VB-02", keluar), keluar
    finally:
        await db.vendor_bills.delete_one({"id": "vb_t8_rusak"})
        await db.suppliers.update_one({"id": "sup_t8"}, {"$unset": {"vendor_kind": ""}})
