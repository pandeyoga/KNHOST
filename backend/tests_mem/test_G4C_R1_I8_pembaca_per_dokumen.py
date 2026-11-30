"""G4-C putaran perbaikan 1 — I8-2: pembaca per dokumen tidak membocorkan tagihan biaya ke pemegang `vendor_bill.view`
saja (dan pemegang `expense_bill.view` saja tetap membacanya): cetak `/api/pdf/render/vendor_bill/{id}` + daftar Pusat
Dokumen, Tanya KN (`vendor_bills_due`, `get_document`), Jejak Dokumen (nominal simpul), nominal kontrabon, analitik
total hutang/"Hutang jatuh tempo" (disaring per jenis).

Fixture: tagihan biaya Rp 777.000 (terposting) + tagihan pemasok produk Rp 300.000 (disisipkan) + kontrabon biaya.
"""
import pytest

from core_utils import now_iso
from services import config_resolver as resolver

KSC = "ent_ksc"
BARIS = [{"description": "Kertas & tinta", "expense_account_code": "6-4100", "amount": 400000},
         {"description": "Kurir dokumen", "expense_account_code": "6-4500", "amount": 300000}]


@pytest.fixture(scope="module")
async def siap(klien, kepala_admin, akun, sesi, peran_tanpa_acuan, db):
    await resolver.set_value("tagihan_biaya.aktif", True, scope_type="entity", scope_id=KSC, reason="uji G4-C R1")
    vid = (await klien.post("/api/expense-vendors", headers=kepala_admin, json={"name": "Kurir R1 I8"})).json()["id"]
    r = await klien.post("/api/expense-bills", headers=kepala_admin, json={
        "vendor_id": vid, "supplier_invoice_no": "INV-R1-I8", "bill_date": now_iso()[:10], "due_date": now_iso()[:10],
        "lines": BARIS, "tax_mode": "ppn", "ppn_amount": 77000})
    bid = r.json()["id"]
    b = (await klien.post(f"/api/expense-bills/{bid}/submit", headers=kepala_admin)).json()
    assert b["status"] == "posted", b
    await db.vendor_bills.insert_one({"id": "vb_r1i8_usaha", "bill_number": "VB-R1I8-U", "entity_id": KSC,
                                      "status": "posted", "supplier_id": "sup_r1i8", "supplier_name": "Pemasok Kain",
                                      "grand_total": 300000, "amount_paid": 0, "payments": [], "po_id": "",
                                      "bill_date": now_iso()[:10], "due_date": now_iso()[:10], "created_at": now_iso()})
    await db.contra_bons.insert_one({"id": "cb_r1i8", "number": "CB-R1I8", "entity_id": KSC, "status": "submitted",
                                     "ap_ledger": "biaya", "supplier_id": vid, "supplier_name": "Kurir R1 I8",
                                     "bills": [{"bill_id": bid, "amount": 777000}], "deductions": [],
                                     "totals": {"bills_total": 777000, "net_payable": 777000}, "created_at": now_iso()})

    u_usaha = await akun(await peran_tanpa_acuan({"vendor_bill": ["view"], "document": ["view", "print"],
                                                  "contra_bon": ["view"], "ai": ["view"]}, label="Pembaca Usaha R1"))
    u_biaya = await akun(await peran_tanpa_acuan({"expense_bill": ["view"], "document": ["view", "print"],
                                                  "contra_bon": ["view"], "ai": ["view"]}, label="Pembaca Biaya R1"))
    return {"bid": bid, "no": b["bill_number"], "u_usaha": u_usaha, "u_biaya": u_biaya,
            "h_usaha": await sesi(u_usaha), "h_biaya": await sesi(u_biaya)}


def _ctx(u):
    from entity_scope import EntityContext
    return EntityContext(user=u, active_entity_id=KSC, allowed_entity_ids=[KSC], view_all=False)


async def test_G4C_R1_I8_cetak_dan_pusat_dokumen(klien, siap):
    url = f"/api/pdf/render/vendor_bill/{siap['bid']}?format=html"
    r = await klien.get(url, headers=siap["h_usaha"])
    assert r.status_code == 404, r.text[:300]                               # keberadaan tidak bocor (= rincian)
    r = await klien.get(url, headers=siap["h_biaya"])
    assert r.status_code == 200 and "Kertas &amp; tinta" in r.text, r.text[:300]
    r = await klien.get("/api/pdf/render/vendor_bill/vb_r1i8_usaha?format=html", headers=siap["h_biaya"])
    assert r.status_code == 404, r.text[:300]
    daftar = await klien.get("/api/pdf/documents/vendor_bill", headers=siap["h_usaha"])
    assert daftar.status_code == 200, daftar.text
    assert {d["source_id"] for d in daftar.json()["documents"]} == {"vb_r1i8_usaha"}, daftar.json()
    daftar = await klien.get("/api/pdf/documents/vendor_bill", headers=siap["h_biaya"])
    assert {d["source_id"] for d in daftar.json()["documents"]} == {siap["bid"]}, daftar.json()


async def test_G4C_R1_I8_tanya_kn(siap):
    from services import ai_tools
    from services import analytics_engine as engine
    u_usaha, u_biaya = siap["u_usaha"], siap["u_biaya"]
    hasil = await ai_tools.list_records({"record_type": "vendor_bills_due"}, u_usaha, _ctx(u_usaha))
    assert {r["number"] for r in hasil["rows"]} == {"VB-R1I8-U"}, hasil
    hasil = await ai_tools.list_records({"record_type": "vendor_bills_due"}, u_biaya, _ctx(u_biaya))
    assert {r["number"] for r in hasil["rows"]} == {siap["no"]}, hasil
    with pytest.raises(engine.AnalyticsError):
        await ai_tools.get_document({"doc_type": "vendor_bill", "number": siap["no"]}, u_usaha, _ctx(u_usaha))
    assert await ai_tools.get_document({"doc_type": "vendor_bill", "number": siap["no"]}, u_biaya, _ctx(u_biaya))


async def test_G4C_R1_I8_analitik_total_hutang_per_jenis(siap):
    from services import analytics_catalog as cat
    from services import analytics_engine as engine
    from services.analytics_time import period_from_args
    assert tuple(cat.AP_PERMS) == (("vendor_bill", "view"), ("expense_bill", "view"))
    assert cat.METRICS["ap_outstanding"]["label"] != "Hutang usaha"   # label tidak lagi menyebut satu jenis saja
    total = {}
    for nama in ("usaha", "biaya"):
        u = siap[f"u_{nama}"]
        sc = await engine.build_scope(u, _ctx(u))
        res = await engine._src_ap(["ap_outstanding", "ap_due"], [], None, period_from_args({}), [], sc, [], None)
        total[nama] = round(sum(r["ap_outstanding"] for r in res.values()), 2)
    assert total == {"usaha": 300000, "biaya": 777000}, total


async def test_G4C_R1_I8_jejak_dan_nominal_kontrabon(klien, siap):
    r = await klien.get("/api/contra-bons/cb_r1i8", headers=siap["h_usaha"])
    assert r.status_code == 200 and r.json().get("amount_hidden") is True, r.text
    r = await klien.get("/api/contra-bons/cb_r1i8", headers=siap["h_biaya"])
    assert r.status_code == 200 and not r.json().get("amount_hidden") and r.json()["totals"]["net_payable"] is not None
    from services import doc_refs_service as refs
    simpul = refs.node_of("vendor_bill", {"id": siap["bid"], "bill_type": "expense", "ap_ledger": "biaya",
                                          "grand_total": 777000, "entity_id": KSC})
    assert refs.redact_node(dict(simpul), {"vendor_bill": ["view"]})["amount_hidden"] is True
    assert refs.redact_node(dict(simpul), {"expense_bill": ["view"]}).get("amount_hidden") is not True
    usaha = refs.node_of("vendor_bill", {"id": "vb_r1i8_usaha", "grand_total": 300000, "entity_id": KSC})
    assert refs.redact_node(dict(usaha), {"vendor_bill": ["view"]}).get("amount_hidden") is not True
    assert refs.redact_node(dict(usaha), {"expense_bill": ["view"]})["amount_hidden"] is True
