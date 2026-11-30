"""G6-A T7 (09-BR-05, 09-DP-05, laporan 14 §6) — butir daftar periksa tutup buku kas & hutang.

Butir baru (semua `warning`, tidak menghalangi tutup buku — aturan server `close_period` tidak berubah):
  * `kas_menunggu` — pengajuan kas keluar manual (PKK, B10), opname kas berselisih, dan pengeluaran kas kecil yang masih
    menunggu persetujuan, bertanggal sampai akhir periode;
  * `tunai_belum_disetor` — titipan tunai di tangan pencatat (TTP) yang belum disetor + setoran (STT) yang belum
    diterima kasir;
  * `reimbursement_belum_dibayar` — klaim reimbursement disetujui yang hutangnya belum dibayar (laporan 14);
  * `hutang_cocok` — saldo Hutang Usaha 2-1100 dan Hutang Biaya 2-1120 vs sisa tagihan per jenis (rumus yang sama dengan
    rekonsiliasi Hutang › Tagihan, keadaan hari ini).
`bank_cocok` menyebut berapa mutasi KELUAR yang belum dicocokkan (hitungannya tidak berubah).

Hitungan tangan `hutang_cocok`: tagihan usaha terposting Rp 1.000.000 (jurnal Cr 2-1100 1.000.000) → cocok; "data lama"
Cr 2-1100 Rp 10.000 tanpa dokumen → selisih usaha Rp 10.000 → warning; Hutang Biaya tanpa tagihan & saldo 0 → cocok.
Fixture disisipkan langsung (dicatat sebagai fixture).
"""
import pytest

from core_utils import now_iso
from pembantu import pt_uji

pytestmark = pytest.mark.anyio
CEKLIS = "/api/finance/closing/checklist"
S: dict = {}


@pytest.fixture(scope="module")
async def pt():
    if not S:
        S["eid"] = await pt_uji("G6AT7")
        S["lain"] = await pt_uji("G6AT7B")
    return S["eid"]


async def _butir(klien, h, eid, key, period_key="2026-10"):
    r = await klien.get(CEKLIS, headers=h, params={"period_type": "month", "period_key": period_key, "entity_id": eid})
    assert r.status_code == 200, r.text
    return next(x for x in r.json()["items"] if x["key"] == key)


async def test_G6A_T7_U0_kosong_beres(klien, kepala_admin, pt):
    for key in ("kas_menunggu", "tunai_belum_disetor", "reimbursement_belum_dibayar", "hutang_cocok"):
        it = await _butir(klien, kepala_admin, pt, key)
        assert it["status"] == "ok" and not it["value"], (key, it)


async def test_G6A_T7_U1_kas_menunggu(klien, kepala_admin, db, pt):
    await db.cash_out_requests.insert_many([
        {"id": "pkk_t7", "number": "PKK-T7-1", "entity_id": pt, "status": "menunggu_persetujuan", "amount": 2000000.0,
         "txn_date": "2026-10-10"},
        {"id": "pkk_t7_nov", "number": "PKK-T7-NOV", "entity_id": pt, "status": "menunggu_persetujuan",
         "amount": 1.0, "txn_date": "2026-11-05"},                                    # sesudah akhir periode
        {"id": "pkk_t7_lain", "number": "PKK-T7-LAIN", "entity_id": S["lain"], "status": "menunggu_persetujuan",
         "amount": 1.0, "txn_date": "2026-10-10"},                                    # PT lain
        {"id": "pkk_t7_ok", "number": "PKK-T7-OK", "entity_id": pt, "status": "disetujui", "amount": 1.0,
         "txn_date": "2026-10-10"}])
    await db.cash_counts.insert_one({"id": "opk_t7", "number": "OPK-T7-1", "entity_id": pt,
                                     "status": "menunggu_persetujuan", "tanggal": "2026-10-11"})
    await db.petty_expenses.insert_one({"id": "pks_t7", "number": "PKS-T7-1", "entity_id": pt,
                                        "status": "menunggu_persetujuan", "tanggal": "2026-10-12"})
    it = await _butir(klien, kepala_admin, pt, "kas_menunggu")
    assert it["status"] == "warning" and it["value"] == 3, it
    for nomor in ("PKK-T7-1", "OPK-T7-1", "PKS-T7-1"):
        assert nomor in it["detail"], it["detail"]
    for nomor in ("PKK-T7-NOV", "PKK-T7-LAIN", "PKK-T7-OK"):
        assert nomor not in it["detail"], it["detail"]
    assert it["link"]["view"] == "cash-management"


async def test_G6A_T7_U2_tunai_belum_disetor(klien, kepala_admin, db, pt):
    await db.cash_holdings.insert_many([
        {"id": "ttp_t7", "number": "TTP-T7-1", "entity_id": pt, "status": "sebagian_disetor", "amount": 500000.0,
         "deposited_amount": 100000.0, "holder_name": "Sales A", "received_at": "2026-10-05T03:00:00+00:00"},
        {"id": "ttp_t7_lunas", "number": "TTP-T7-LUNAS", "entity_id": pt, "status": "disetor", "amount": 1.0,
         "deposited_amount": 1.0, "received_at": "2026-10-05T03:00:00+00:00"}])
    await db.cash_deposits.insert_one({"id": "stt_t7", "number": "STT-T7-1", "entity_id": pt, "status": "diajukan",
                                       "amount": 200000.0, "holder_name": "Sales B",
                                       "created_at": "2026-10-06T03:00:00+00:00"})
    it = await _butir(klien, kepala_admin, pt, "tunai_belum_disetor")
    # Sisa titipan = 500.000 − 100.000 = 400.000; setoran menunggu diterima kasir 200.000.
    assert it["status"] == "warning" and it["value"] == 2, it
    assert "TTP-T7-1" in it["detail"] and "STT-T7-1" in it["detail"] and "TTP-T7-LUNAS" not in it["detail"]
    assert "Rp 400.000" in it["detail"] and "Rp 200.000" in it["detail"], it["detail"]
    assert it["rincian"]["titipan"]["total"] == 400000.0 and it["rincian"]["setoran"]["total"] == 200000.0


async def test_G6A_T7_U3_reimbursement_belum_dibayar(klien, kepala_admin, db, pt):
    await db.reimbursement_claims.insert_many([
        {"id": "rmb_t7", "number": "RMB-T7-1", "entity_id": pt, "status": "disetujui", "total": 150000.0,
         "hutang": {"status": "open"}},
        {"id": "rmb_t7_bayar", "number": "RMB-T7-BAYAR", "entity_id": pt, "status": "disetujui", "total": 1.0,
         "hutang": {"status": "paid"}}])
    it = await _butir(klien, kepala_admin, pt, "reimbursement_belum_dibayar")
    assert it["status"] == "warning" and it["value"] == 1, it
    assert "RMB-T7-1" in it["detail"] and "RMB-T7-BAYAR" not in it["detail"]


async def test_G6A_T7_U4_hutang_cocok_per_jenis(klien, kepala_admin, db, pt):
    from services import gl_service as gl

    async def _je(baris, st, sid):
        await gl._insert_entry(lines=[{"account_code": a, "debit": d, "credit": k} for a, d, k in baris],
                               description=f"fixture G6-A T7 {sid}", date=now_iso(), source_type=st, source_id=sid,
                               entity_id=pt, created_by="uji")
    await db.vendor_bills.insert_one({"id": "vb_t7", "bill_number": "VB-T7-1", "entity_id": pt, "status": "posted",
                                      "supplier_id": "sup_t7", "supplier_name": "Pemasok T7", "grand_total": 1000000.0,
                                      "amount_paid": 0.0, "payment_status": "unpaid", "payments": [], "po_id": "",
                                      "bill_date": "2026-10-01", "posted_at": now_iso()})
    await _je([("2-1150", 1000000.0, 0), ("2-1100", 0, 1000000.0)], "vendor_bill", "vb_t7")
    it = await _butir(klien, kepala_admin, pt, "hutang_cocok")
    assert it["status"] == "ok" and it["value"] == 0, it
    await _je([("6-4000", 10000.0, 0), ("2-1100", 0, 10000.0)], "manual", "lama_t7")
    it = await _butir(klien, kepala_admin, pt, "hutang_cocok")
    assert it["status"] == "warning" and it["value"] == 1, it
    assert "Rp 10.000" in it["detail"] and "Hutang Usaha" in it["detail"], it["detail"]
    assert it["rincian"]["usaha"]["unexplained"] == 10000.0 and it["rincian"]["biaya"]["unexplained"] == 0.0


async def test_G6A_T7_U5_bank_cocok_menyebut_mutasi_keluar(klien, kepala_admin, db, pt):
    await db.bank_statement_lines.insert_many([
        {"id": "bsl_t7_k", "entity_id": pt, "status": "unmatched", "direction": "out", "amount": 50000.0,
         "stmt_date": "2026-10-20"},
        {"id": "bsl_t7_m", "entity_id": pt, "status": "unmatched", "direction": "in", "amount": 70000.0,
         "stmt_date": "2026-10-21"}])
    it = await _butir(klien, kepala_admin, pt, "bank_cocok")
    assert it["status"] == "warning" and it["value"] == 2, it          # hitungan lama tidak berubah
    assert it["rincian"]["keluar"] == 1 and "1 mutasi keluar" in it["detail"], it


async def test_G6A_T7_U6_bukti_tidak_berlaku_ump_sudah_di_uang_muka_cocok(klien, kepala_admin, db, pt):
    """c1 butir 12 (UMP belum dibayar & pemakaian uang muka gagal) sudah dimuat butir `uang_muka_cocok` sejak G5-B."""
    await db.supplier_prepayments.insert_one({"id": "ump_t7", "number": "UMP-T7-1", "entity_id": pt,
                                              "status": "approved"})
    it = await _butir(klien, kepala_admin, pt, "uang_muka_cocok")
    assert "UMP-T7-1" in it["rincian"]["uang_muka_pemasok_belum_dibayar"]["nomor"]
