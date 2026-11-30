"""Perbaikan tinjauan akhir G4 (kursi uang) I-1 — paket tutup buku Asisten Keuangan mencocokkan hutang PER JENIS.

Dulu baris "Hutang usaha (2-1100)" lembar Pencocokan memakai sisa SEMUA tagihan (usaha + biaya) sebagai buku pembantu dan
Hutang Biaya (2-1120) tidak dicocokkan sama sekali. Sekarang: 2-1100 ↔ sisa tagihan USAHA, 2-1120 ↔ sisa tagihan BIAYA
(`by_ledger` ringkasan hutang — satu definisi jenis `vendor_kind.ledger_tagihan`, M9-1); lembar Umur Hutang berlabel
jenis; jenis yang izin lihatnya tidak dipegang → "Buku pembantu tidak tersedia".

Fixture: bulan lalu (sudah berakhir). Tagihan pemasok produk `vb_i1_usaha` Rp 500.000 disisipkan langsung (tanpa jurnal);
tagihan biaya lewat API Rp 700.000 bertanggal tanggal 15 bulan lalu (≤ batas → diposting pengaju: Dr 6-4100 / Cr 2-1120).
Hitungan tangan (akhir bulan lalu):
  * Hutang usaha: buku besar 0, buku pembantu 500.000 (bukan 1.200.000), selisih −500.000 = selisih layar usaha
    (`reconciliation.unexplained` = 0 − 500.000).
  * Hutang biaya: buku besar 700.000, buku pembantu 700.000, selisih 0 = selisih layar biaya.
"""
import datetime

import pytest

from core_utils import now_iso
from services import config_resolver as resolver

KSC = "ent_ksc"
BARIS = [{"description": "Sewa ruang rapat", "expense_account_code": "6-4100", "amount": 700000}]
IZIN_FIN = {"ai": ["view"], "ai_finance": ["view"], "accounting": ["view"], "cash": ["view"],
            "interco_finance": ["view"], "gl_mapping": ["view"]}


def _bulan_lalu():
    awal_ini = datetime.date.today().replace(day=1)
    akhir_lalu = awal_ini - datetime.timedelta(days=1)
    return akhir_lalu.strftime("%Y-%m"), akhir_lalu.replace(day=15).isoformat()


@pytest.fixture(scope="module")
async def siap(klien, kepala_admin, akun, sesi, peran_tanpa_acuan, db):
    periode, tgl = _bulan_lalu()
    await resolver.set_value("tagihan_biaya.aktif", True, scope_type="entity", scope_id=KSC, reason="uji G4-fix I-1")
    await db.vendor_bills.delete_many({"entity_id": KSC})
    vid = (await klien.post("/api/expense-vendors", headers=kepala_admin, json={"name": "Sewa I1"})).json()["id"]
    await db.suppliers.insert_one({"id": "sup_i1", "name": "Pemasok Kain I1", "entity_id": KSC, "status": "active"})
    await db.vendor_bills.insert_one({"id": "vb_i1_usaha", "bill_number": "VB-I1-U", "entity_id": KSC,
                                      "status": "posted", "supplier_id": "sup_i1", "supplier_name": "Pemasok Kain I1",
                                      "grand_total": 500000, "amount_paid": 0, "payments": [], "po_id": "",
                                      "bill_date": tgl, "due_date": tgl, "created_at": now_iso()})
    r = await klien.post("/api/expense-bills", headers=kepala_admin, json={
        "vendor_id": vid, "supplier_invoice_no": "INV-I1-1", "bill_date": tgl, "lines": BARIS, "tax_mode": "non_ppn"})
    assert r.status_code == 200, r.text
    r = await klien.post(f"/api/expense-bills/{r.json()['id']}/submit", headers=kepala_admin)
    assert r.status_code == 200 and r.json()["status"] == "posted", r.text
    adm = await db.users.find_one({"email": "admin@kainnusantara.id"}, {"_id": 0})
    r = await klien.patch(f"/api/users/{adm['id']}", headers=kepala_admin, json={"data": {"ai_finance": {"enabled": True}}})
    assert r.status_code == 200, r.text

    async def h_peran(izin, label):
        u = await akun(await peran_tanpa_acuan(izin, label=label), entitas=(KSC,))
        r = await klien.patch(f"/api/users/{u['id']}", headers=kepala_admin,
                              json={"data": {"ai_finance": {"enabled": True}}})
        assert r.status_code == 200, r.text
        return {**(await sesi(u)), "X-Entity-Id": KSC}
    return {"periode": periode, "h": {**kepala_admin, "X-Entity-Id": KSC}, "h_peran": h_peran}


async def _paket(klien, h, periode):
    r = await klien.post("/api/ai/finance/closing-pack", headers=h, json={"period": periode})
    assert r.status_code == 200, r.text
    r = await klien.get(f"/api/ai/finance/closing-pack/{r.json()['id']}", headers=h)
    assert r.status_code == 200, r.text
    doc = r.json()
    return {s["key"]: doc["results"].get(s["result_id"]) for s in doc["sections"]}


def _baris(res, awalan):
    return next(r for r in res["pencocokan"]["rows"] if r["item"].startswith(awalan))


async def test_G4fix_I1_pencocokan_per_jenis_sama_dengan_layar(klien, siap):
    res = await _paket(klien, siap["h"], siap["periode"])
    layar = (await klien.get("/api/vendor-bills/payables/summary", headers=siap["h"])).json()
    usaha, biaya = _baris(res, "Hutang usaha"), _baris(res, "Hutang biaya")
    assert usaha["item"] == "Hutang usaha (2-1100)" and biaya["item"] == "Hutang biaya (2-1120)"
    # Usaha: 0 − 500.000 = −500.000 (dulu buku pembantu 1.200.000 → selisih −1.200.000).
    assert (usaha["gl"], usaha["sub"], usaha["difference"]) == (0, 500000, -500000)
    assert usaha["sub"] == layar["by_ledger"]["usaha"]["total_outstanding"]
    assert usaha["difference"] == layar["reconciliation_by_ledger"]["usaha"]["unexplained"]
    # Biaya: 700.000 − 700.000 = 0.
    assert (biaya["gl"], biaya["sub"], biaya["difference"]) == (700000, 700000, 0)
    assert biaya["sub"] == layar["by_ledger"]["biaya"]["total_outstanding"]
    assert biaya["difference"] == layar["reconciliation_by_ledger"]["biaya"]["unexplained"]
    # Umur Hutang berlabel jenis; total per jenis tersimpan (total gabungan tetap 1.200.000).
    umur = res["umur_hutang"]
    assert {r["bill_number"]: r["ledger"] for r in umur["rows"]}["VB-I1-U"] == "Hutang Usaha"
    assert sorted(r["ledger"] for r in umur["rows"]) == ["Hutang Biaya", "Hutang Usaha"]
    assert any(c["key"] == "ledger" and c["label"] == "Jenis hutang" for c in umur["columns"])
    t = umur["totals"]
    assert (t["total_outstanding"], t["outstanding_usaha"], t["outstanding_biaya"]) == (1200000, 500000, 700000)


async def test_G4fix_I1_jenis_tak_terlihat_buku_pembantu_tidak_tersedia(klien, siap):
    """Pemegang `vendor_bill.view` tanpa `expense_bill.view`: baris Hutang biaya tanpa buku pembantu (bukan 0 / bukan
    gabungan), baris usaha tetap = sisa tagihan usaha."""
    h = await siap["h_peran"]({**IZIN_FIN, "vendor_bill": ["view"]}, "I1 usaha saja")
    res = await _paket(klien, h, siap["periode"])
    usaha, biaya = _baris(res, "Hutang usaha"), _baris(res, "Hutang biaya")
    assert (usaha["sub"], usaha["difference"]) == (500000, -500000)
    assert biaya["gl"] == 700000 and biaya["sub"] is None and biaya["difference"] is None
    assert biaya["note"] == ("Buku pembantu tidak tersedia: Anda belum punya akses Pemasok Non-produk & Tagihan "
                            "Biaya.")   # label modul izin, sama dengan kalimat lembar yang dilewati
    assert all(r["ledger"] == "Hutang Usaha" for r in res["umur_hutang"]["rows"])
    assert "outstanding_biaya" not in res["umur_hutang"]["totals"]
