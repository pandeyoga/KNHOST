"""G6-D T10 (kartu pihak Bagian 4, E8; jalur G6-D: pihak = pelanggan/pemasok/mitra makloon/karyawan) — PIHAK KARYAWAN pada
akun pihak OPSIONAL (uang muka karyawan 1-1400, hutang reimburse 2-1650, piutang kekurangan kas 1-1290).

Pemeta karyawan (`party_resolver.sumber_karyawan`): klaim reimbursement (`reimbursement_claims.employee_id`) beserta kas
bayarnya; PD (`cash_advances.pemegang` berjenis karyawan) — kas cair `cash_advance`, LPJ `petty_cash_settlement`, kas
pengembalian sisa `cash_advance_return` dan bayar kelebihan LPJ `reimburse_payable` (rujukan LPJ → PD). Pemegang berjenis
pengguna (bukan karyawan HR) tidak dicap. Akun opsional tanpa pihak tetap tanpa bidang pihak (tidak dihitung "tanpa
pihak"); uang muka pemasok di 1-1400 tetap pemasok.

Persiapan = FIXTURE (dokumen minimal + jurnal lewat `gl_service._insert_entry`).

    python -m pytest backend/tests_mem/test_G6D_T10_pihak_karyawan.py -n 0 -q -p no:cacheprovider
"""
from __future__ import annotations

import uuid

import pytest

from core_utils import now_iso

pytestmark = pytest.mark.anyio
KSC = "ent_ksc"
EMP, SUP = "emp_g6d10", "sup_g6d10"


def _id(awal: str) -> str:
    return f"{awal}_g6d10_{uuid.uuid4().hex[:8]}"


async def _jurnal(st: str, sid: str, baris):
    from services import gl_service as gl
    return await gl._insert_entry(lines=[{"account_code": a, "debit": d, "credit": c} for a, d, c in baris],  # noqa: SLF001
                                  description="uji G6-D T10", date=now_iso(), source_type=st, source_id=sid,
                                  entity_id=KSC, created_by="uji")


def _b(je, kode):
    return next(ln for ln in je["lines"] if ln["account_code"] == kode)


@pytest.fixture(scope="module")
async def dok(db):
    d = {"pd": _id("ca"), "pd_user": _id("ca"), "stl": _id("stl"), "klaim": _id("rcl"), "kas_pd": _id("cash"),
         "kas_pd_user": _id("cash"), "kas_kembali": _id("cash"), "kas_klaim": _id("cash"), "kas_rb": _id("cash"),
         "bill": _id("vb"), "kas_adv": _id("cash")}
    await db.hr_employees.insert_one({"id": EMP, "name": "Karyawan G6D10", "status": "active"})
    await db.cash_advances.insert_many([
        {"id": d["pd"], "number": "PD-G6D10-1", "entity_id": KSC, "pemegang": {"jenis": "karyawan", "id": EMP}},
        {"id": d["pd_user"], "number": "PD-G6D10-2", "entity_id": KSC,
         "pemegang": {"jenis": "pengguna", "id": "usr_bukan_karyawan"}}])
    await db.cash_advance_settlements.insert_one({"id": d["stl"], "number": "LPJ-G6D10", "cash_advance_id": d["pd"],
                                                  "entity_id": KSC})
    await db.reimbursement_claims.insert_one({"id": d["klaim"], "number": "RCL-G6D10", "employee_id": EMP,
                                              "entity_id": KSC})
    await db.vendor_bills.insert_one({"id": d["bill"], "bill_number": "VB-G6D10", "supplier_id": SUP, "entity_id": KSC})
    for kas, rt, rid in ((d["kas_pd"], "cash_advance", d["pd"]), (d["kas_pd_user"], "cash_advance", d["pd_user"]),
                         (d["kas_kembali"], "cash_advance_return", d["stl"]),
                         (d["kas_klaim"], "reimbursement_claim", d["klaim"]),
                         (d["kas_rb"], "reimburse_payable", d["stl"]), (d["kas_adv"], "ap_advance", d["bill"])):
        await db.cash_transactions.insert_one({"id": kas, "ref_type": rt, "ref_id": rid, "entity_id": KSC})
    return d


async def test_G6D_T10_U1_pd_lpj_dan_pengembalian_berpihak_karyawan(dok):
    je = await _jurnal("cash_transaction", dok["kas_pd"], [("1-1400", 500_000, 0), ("1-1100", 0, 500_000)])
    b = _b(je, "1-1400")
    assert (b["party_type"], b["party_id"], b["party_src"], b["party_status"]) == ("karyawan", EMP, "dokumen", "ada")
    je = await _jurnal("petty_cash_settlement", dok["stl"], [("6-4000", 450_000, 0), ("1-1400", 0, 400_000),
                                                             ("2-1650", 0, 50_000)])
    assert (_b(je, "1-1400")["party_id"], _b(je, "2-1650")["party_id"]) == (EMP, EMP)
    je = await _jurnal("cash_transaction", dok["kas_kembali"], [("1-1100", 10_000, 0), ("1-1400", 0, 10_000)])
    assert _b(je, "1-1400")["party_id"] == EMP
    je = await _jurnal("cash_transaction", dok["kas_rb"], [("2-1650", 50_000, 0), ("1-1100", 0, 50_000)])
    assert _b(je, "2-1650")["party_id"] == EMP


async def test_G6D_T10_U2_klaim_reimbursement_dan_bayarnya(dok):
    je = await _jurnal("reimbursement_claim", dok["klaim"], [("6-4000", 80_000, 0), ("2-1650", 0, 80_000)])
    assert (_b(je, "2-1650")["party_type"], _b(je, "2-1650")["party_id"]) == ("karyawan", EMP)
    je = await _jurnal("cash_transaction", dok["kas_klaim"], [("2-1650", 80_000, 0), ("1-1100", 0, 80_000)])
    assert _b(je, "2-1650")["party_id"] == EMP


async def test_G6D_T10_U3_pemegang_pengguna_dan_uang_muka_pemasok(dok):
    je = await _jurnal("cash_transaction", dok["kas_pd_user"], [("1-1400", 30_000, 0), ("1-1100", 0, 30_000)])
    assert not any(k.startswith("party_") for k in _b(je, "1-1400"))         # opsional tanpa pihak: tidak dicap
    je = await _jurnal("cash_transaction", dok["kas_adv"], [("1-1400", 20_000, 0), ("1-1100", 0, 20_000)])
    assert (_b(je, "1-1400")["party_type"], _b(je, "1-1400")["party_id"]) == ("pemasok", SUP)



async def test_G6D_T10_U4_kekurangan_opname_berpihak_karyawan(db):
    """Tinjauan T10 I1 (probe P1): kas opname kurang (`ref_type="cash_count"`, perlakuan piutang karyawan) menyimpan
    karyawan di `karyawan_id` → baris 1-1290 Piutang Karyawan – Kekurangan Kas berpihak karyawan itu; kas opname lama
    tanpa `karyawan_id` → dokumen opname (`cash_counts.karyawan_id`). Pembaca `employee_id` lain tetap jalan."""
    emp2 = "emp_g6d10_kasir"
    cc, kas, kas_lama = _id("cc"), _id("cash"), _id("cash")
    await db.cash_counts.insert_one({"id": cc, "number": "OPN-G6D10", "entity_id": KSC, "karyawan_id": emp2})  # FIXTURE
    await db.cash_transactions.insert_many([
        {"id": kas, "ref_type": "cash_count", "ref_id": cc, "entity_id": KSC, "perlakuan": "piutang_karyawan",
         "karyawan_id": EMP},
        {"id": kas_lama, "ref_type": "cash_count", "ref_id": cc, "entity_id": KSC, "perlakuan": "piutang_karyawan"}])
    je = await _jurnal("cash_transaction", kas, [("1-1290", 5_000, 0), ("1-1100", 0, 5_000)])
    b = _b(je, "1-1290")
    assert (b["party_type"], b["party_id"], b["party_src"], b["party_status"]) == ("karyawan", EMP, "dokumen", "ada")
    je = await _jurnal("cash_transaction", kas_lama, [("1-1290", 3_000, 0), ("1-1100", 0, 3_000)])
    assert _b(je, "1-1290")["party_id"] == emp2
