"""G4-C putaran perbaikan 1 — T5 Important: PPN tagihan biaya mengikuti aturan pajak PT pada TANGGAL TAGIHAN lewat rumus
yang sama dengan tagihan ber-PO (`config_service.compute_tax` / `ppn_breakdown`, DPP nilai lain), dan tagihan menyimpan
`dpp`, `ppn_rate`, `ppn_mode`, `dpp_nilai_lain`, `is_pkp`, `tax_snapshot` (potret Faktur Masukan benar).

Diangkat dari probe peninjau P6 (`probe-c1`). Aturan bawaan: tarif 12 %, DPP nilai lain 11/12.
Hitungan tangan: harga 700.000 → DPP nilai lain 641.666,67 → PPN sah 12 % × 641.666,67 = 77.000 (efektif 11 %);
PPN 84.000 (12 % dari harga) → ditolak; batas atas = ⌈harga × tarif efektif⌉ = 77.000.
"""
import pytest

from services import config_resolver as resolver

KSC = "ent_ksc"
BARIS = [{"description": "Jasa servis", "expense_account_code": "6-4100", "amount": 700000}]


@pytest.fixture(scope="module")
async def vid(klien, kepala_admin):
    await resolver.set_value("tagihan_biaya.aktif", True, scope_type="entity", scope_id=KSC, reason="uji G4-C R1")
    return (await klien.post("/api/expense-vendors", headers=kepala_admin, json={"name": "Jasa R1 T5"})).json()["id"]


def _isi(vid, ppn, inv):
    return {"vendor_id": vid, "supplier_invoice_no": inv, "bill_date": "2026-11-10", "tax_mode": "ppn",
            "ppn_amount": ppn, "lines": BARIS}


async def test_G4C_R1_T5_ppn_mengikuti_dpp_nilai_lain(klien, kepala_admin, db, vid):
    from services.input_tax_service import snapshot_from_bill
    from services.tax_config_service import tax_settings
    ts = await tax_settings(KSC)
    assert (ts["ppn_rate"], ts["dpp_nilai_lain"]) == (12.0, True), ts   # aturan bawaan
    r = await klien.post("/api/expense-bills", headers=kepala_admin, json=_isi(vid, 84000, "INV-R1T5-1"))
    assert r.status_code == 400 and "Rp 77.000" in r.text, r.text            # 12 % dari harga = salah
    r = await klien.post("/api/expense-bills", headers=kepala_admin, json=_isi(vid, 77000, "INV-R1T5-2"))
    assert r.status_code == 200, r.text
    b = await db.vendor_bills.find_one({"id": r.json()["id"]}, {"_id": 0})
    assert (b["total_amount"], b["dpp"], b["ppn_amount"], b["grand_total"]) == (700000, 641666.67, 77000, 777000)
    assert (b["ppn_rate"], b["ppn_mode"], b["dpp_nilai_lain"], b["is_pkp"]) == (12.0, "excluded", True, True)
    assert b["tax_snapshot"]["ppn_rate"] == 12.0 and b["tax_snapshot"]["dpp_nilai_lain"] is True
    s = snapshot_from_bill(b)
    assert (s["dpp"], s["ppn_rate"], s["ppn_mode"]) == (641666.67, 12.0, "excluded"), s


async def test_G4C_R1_T5_tanpa_ppn_tetap_memotret_aturan(klien, kepala_admin, db, vid):
    r = await klien.post("/api/expense-bills", headers=kepala_admin, json={
        "vendor_id": vid, "supplier_invoice_no": "INV-R1T5-3", "bill_date": "2026-11-10", "tax_mode": "non_ppn",
        "lines": BARIS})
    assert r.status_code == 200, r.text
    b = await db.vendor_bills.find_one({"id": r.json()["id"]}, {"_id": 0})
    assert (b["dpp"], b["ppn_amount"], b["grand_total"], b["ppn_rate"]) == (700000, 0, 700000, 0.0)
    # R2 (C3-P4) — potret dinormalkan seperti tagihan ber-PO non_ppn (tarif 0, bukan PKP)
    assert (b["tax_snapshot"]["ppn_rate"], b["tax_snapshot"]["is_pkp"], b["is_pkp"]) == (0.0, False, False)


async def test_G4C_R1_T5_meta_tarif_efektif_untuk_layar(klien, kepala_admin, vid):
    m = (await klien.get("/api/expense-bills/meta", headers=kepala_admin)).json()
    assert (m["ppn_rate"], m["ppn_efektif"]) == (12.0, 11.0), m             # saran PPN layar = batas server
