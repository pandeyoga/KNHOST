"""G5-B putaran perbaikan 1 — butir 7 (tinjauan T10 I10-1): penahan ubah jenis pemasok (dan skrip F10 `terapkan`, yang
memakai penahan yang sama) membaca uang muka TERSEDIA dari pembaca kolam (`uang_muka_tersedia` per PT & jenis hutang),
bukan `suppliers.advance_balance` (angka keterangan yang dinaikkan saat UMP dibayar tetapi tidak pernah diturunkan
potongan) — dulu pemasok yang UMP-nya habis dipotong tertahan selamanya (probe P2).

Fixture disisipkan langsung: pemasok `sup_r17*`, rekening `rek_r17`, tagihan terposting `vb_r17`. UMP lewat API.
Hitungan tangan: UMP 500.000; tagihan 500.000 dibayar kas 0 → potongan 500.000; tersedia 0 → tanpa penahan uang muka
(walau `advance_balance` = 500.000). Pemasok dengan `advance_balance` 250.000 tanpa sumber uang muka → tanpa penahan.
"""
import csv
import importlib.util
from pathlib import Path

import pytest

from core_utils import now_iso

ROOT = Path(__file__).resolve().parents[2]
KSC = "ent_ksc"
REK = "rek_r17"


@pytest.fixture(scope="module")
async def siap(klien, kepala_admin, db):
    await db.bank_accounts.insert_one({"id": REK, "name": "Bank R17", "entity_id": KSC, "account_type": "bank",
                                       "cash_type": "kas_besar", "is_active": True, "opening_balance": 0})
    for sid, adv in (("sup_r17", 0.0), ("sup_r17_ket", 250_000.0)):
        await db.suppliers.insert_one({"id": sid, "code": sid.upper(), "name": f"Pemasok {sid}", "entity_id": KSC,
                                       "status": "active", "advance_balance": adv})
    r = await klien.post("/api/supplier-prepayments", headers=kepala_admin, json={
        "pihak_id": "sup_r17", "amount": 500_000, "alasan": "uji penahan ubah jenis"})
    uid = r.json()["id"]
    await klien.post(f"/api/supplier-prepayments/{uid}/submit", headers=kepala_admin)
    await klien.post(f"/api/supplier-prepayments/{uid}/approve", headers=kepala_admin)
    r = await klien.post(f"/api/supplier-prepayments/{uid}/pay", headers=kepala_admin,
                         json={"account_id": REK, "txn_date": now_iso()[:10]})
    assert r.status_code == 200, r.text
    await db.vendor_bills.insert_one({"id": "vb_r17", "bill_number": "VB-R17", "entity_id": KSC, "status": "posted",
                                      "supplier_id": "sup_r17", "supplier_name": "Pemasok sup_r17",
                                      "grand_total": 500_000, "amount_paid": 0, "payments": [], "po_id": "",
                                      "bill_date": now_iso()[:10], "bill_type": "", "created_at": now_iso()})
    return {"ump": uid}


async def _jenis_penahan(db, sid):
    from services import expense_vendor_service as evs
    from services import vendor_kind as vk
    sup = await db.suppliers.find_one({"id": sid}, {"_id": 0})
    return {p["jenis"] for p in await evs.penahan_ubah_jenis(sup, vk.NON_PRODUK)}


async def test_G5B_R1_7_U1_ump_habis_dipotong_tanpa_penahan(klien, kepala_admin, db, siap):
    from services import supplier_advance_service as sas
    assert "uang_muka" in await _jenis_penahan(db, "sup_r17")        # UMP 500.000 tersedia → menahan
    r = await klien.post("/api/vendor-bills/vb_r17/pay", headers={**kepala_admin, "Idempotency-Key": "r17"},
                         json={"amount": 0, "paid_at": now_iso()[:10], "bank_account_id": REK})
    assert r.status_code == 200, r.text
    assert (await sas.uang_muka_tersedia(KSC, "sup_r17", "usaha"))["tersedia"] == 0
    assert (await db.suppliers.find_one({"id": "sup_r17"}))["advance_balance"] == 500_000   # keterangan, tidak turun
    assert "uang_muka" not in await _jenis_penahan(db, "sup_r17")


async def test_G5B_R1_7_U2_advance_balance_saja_bukan_penahan_dan_skrip_terapkan_sama(db, siap, tmp_path):
    assert "uang_muka" not in await _jenis_penahan(db, "sup_r17_ket")
    spec = importlib.util.spec_from_file_location("g5b_r17_terapkan",
                                                  ROOT / "scripts" / "vendor_biaya" / "terapkan_jenis_vendor.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    berkas = tmp_path / "usulan.csv"
    with open(berkas, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["supplier_id", "jenis_baru"])
        w.writeheader()
        w.writerows([{"supplier_id": "sup_r17", "jenis_baru": "non_produk"},
                     {"supplier_id": "sup_r17_ket", "jenis_baru": "non_produk"}])
    hasil = {h["supplier_id"]: h["hasil"] for h in await mod.proses(mod.baca_csv(str(berkas)), apply=False, db=db)}
    assert hasil == {"sup_r17": "siap", "sup_r17_ket": "siap"}, hasil
