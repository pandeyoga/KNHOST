"""G3-D T4 — jurnal, Pindah Dana, rencana pembayaran terdaftar di registri cetak (Desainer PDF)."""
from __future__ import annotations

import pytest

pytestmark = pytest.mark.anyio

KSC = "ent_ksc"
T0 = "2026-11-20T00:00:00+00:00"
JENIS = (("journal_entry", "je_g3d_1"), ("fund_transfer", "pdn_g3d_1"), ("payment_plan", "ppl_g3d_1"))


async def _html(klien, h, jenis, sid):
    return await klien.get(f"/api/pdf/render/{jenis}/{sid}", headers=h, params={"format": "html"})


@pytest.fixture(scope="module")
async def data_keuangan(db):
    await db.journal_entries.insert_one({
        "id": "je_g3d_1", "entity_id": KSC, "number": "KSC/JE-G3D-00001", "date": "2026-11-20", "description": "Jurnal uji G3D",
        "source_type": "manual", "source_label": "Jurnal manual", "status": "posted", "total_debit": 500000.0,
        "total_credit": 500000.0, "created_by": "Admin Uji", "created_at": T0,
        "lines": [{"account_code": "1100", "account_name": "Kas Besar G3D", "debit": 500000.0, "credit": 0.0, "description": "setor"},
                  {"account_code": "4100", "account_name": "Penjualan G3D", "debit": 0.0, "credit": 500000.0, "description": ""}]})
    await db.fund_transfers.insert_one({
        "id": "pdn_g3d_1", "entity_id": KSC, "number": "KSC/PDN-G3D-00001", "status": "selesai",
        "rekening_asal_nama": "BCA Operasional G3D", "rekening_tujuan_nama": "Kas Besar G3D", "nominal": 2500000.0, "biaya": 6500.0,
        "tanggal_kirim": "2026-11-20", "tanggal_terima": "2026-11-21", "catatan": "isi kas", "created_by": "Admin Uji",
        "created_at": T0})
    await db.payment_plans.insert_one({
        "id": "ppl_g3d_1", "entity_id": KSC, "number": "KSC/RPB-G3D-00001", "doc_type": "sales_order", "doc_id": "so_g3d",
        "doc_number": "SO-G3D-1", "customer_name": "Toko Maju G3D", "mode": "dp_installment", "mode_label": "DP + cicilan",
        "total_amount": 3000000.0, "status": "active", "created_by": "Admin Uji", "created_at": T0,
        "lines": [{"seq": 1, "kind": "dp", "label": "Uang muka", "amount": 1000000.0, "due_date": "2026-11-25", "status": "open"},
                  {"seq": 2, "kind": "installment", "label": "Cicilan 1", "amount": 2000000.0, "due_date": "2026-12-25",
                   "status": "open"}]})
    return True


async def test_jenis_keuangan_terdaftar_dan_tercetak(klien, kepala_admin, data_keuangan):
    from services.pdf_resolvers import DOC_REGISTRY as R
    for j, _ in JENIS:
        assert j in R
    h = (await _html(klien, kepala_admin, "journal_entry", "je_g3d_1")).text
    for isi in ("Jurnal", "KSC/JE-G3D-00001", "Kas Besar G3D", "Penjualan G3D", "1100", "500.000"):
        assert isi in h, isi
    h = (await _html(klien, kepala_admin, "fund_transfer", "pdn_g3d_1")).text
    for isi in ("Pindah Dana", "KSC/PDN-G3D-00001", "BCA Operasional G3D", "2.500.000", "6.500"):
        assert isi in h, isi
    h = (await _html(klien, kepala_admin, "payment_plan", "ppl_g3d_1")).text
    for isi in ("Rencana Pembayaran", "KSC/RPB-G3D-00001", "Toko Maju G3D", "Uang muka", "Cicilan 1", "3.000.000"):
        assert isi in h, isi


async def test_jenis_keuangan_izin_modul(klien, sesi, akun, peran_tanpa_acuan, data_keuangan):
    h = await sesi(await akun(await peran_tanpa_acuan({"document": ["view", "print"]})))
    for j, sid in JENIS:
        assert (await _html(klien, h, j, sid)).status_code == 403, j
    h = await sesi(await akun(await peran_tanpa_acuan({"document": ["view", "print"], "accounting": ["view"], "cash": ["view"],
                                                       "payment_plan": ["view"]})))
    for j, sid in JENIS:
        assert (await _html(klien, h, j, sid)).status_code == 200, j


async def test_jenis_keuangan_internal_tidak_esign_dan_jejak_menawarkan_cetak():
    from services import doc_refs_service as refs
    from services.pdf_resolvers import DOC_REGISTRY as R
    assert not R["journal_entry"]["esignable"] and not R["fund_transfer"]["esignable"]
    for j, _ in JENIS:
        assert refs.pdf_type_of(j) == j


async def test_inventaris_memetakan_jenis_nomor_baru():
    from services import doc_print_inventory as inv
    assert [inv.KIND_PRINT[k] for k in ("je", "pdn", "rpb", "cn", "dn", "cn_retur", "denda")] == [
        "journal_entry", "fund_transfer", "payment_plan", "credit_note", "credit_note", "credit_note", "penalty"]
    assert inv.pelanggaran() == []
