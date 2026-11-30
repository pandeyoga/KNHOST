"""G4-C putaran perbaikan 2 — keputusan lead: `akun_hutang_rujukan` tetap jatuh ke 2-1100 untuk rujukan yatim (menolak =
menyusul). Skrip mode lapor `scripts/cek_data_2026_11_30_g4c_rujukan_hutang_yatim.py` menghitung rujukan yatim per PT
dari semua pemanggil (kas bayar tagihan/kontrabon, tutup sisa hutang, potongan kontrabon) dan TIDAK menulis.

Fixture PT `ent_r2_yatim`: kas → tagihan hilang 125.000 (dijurnal), kas → kontrabon id kosong 75.000, kas → tagihan
yang ADA (bukan temuan), tutup sisa hutang → tagihan hilang 5.000, jurnal potongan kontrabon hilang 20.000. Hitungan
tangan: 4 rujukan, Rp 225.000, 2 sudah dijurnal.
"""
import importlib.util
from pathlib import Path

from core_utils import now_iso

ROOT = Path(__file__).resolve().parents[2]
SKRIP = ROOT / "scripts" / "cek_data_2026_11_30_g4c_rujukan_hutang_yatim.py"
PT = "ent_r2_yatim"


def _skrip():
    spec = importlib.util.spec_from_file_location("cek_g4c_rujukan_yatim", SKRIP)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


async def test_G4C_R2_lapor_rujukan_hutang_yatim_per_pt(db):
    await db.vendor_bills.insert_one({"id": "vb_r2_yatim_ada", "entity_id": PT, "status": "posted",
                                      "created_at": now_iso()})
    await db.cash_transactions.insert_many([
        {"id": "ct_r2_y1", "number": "KK-R2-Y1", "entity_id": PT, "direction": "out", "amount": 125000,
         "status": "posted", "ref_type": "vendor_bill", "ref_id": "vb_r2_hilang"},
        {"id": "ct_r2_y2", "number": "KK-R2-Y2", "entity_id": "ent_lain", "owner_entity_id": PT, "direction": "out",
         "amount": 75000, "status": "draft", "ref_type": "contra_bon", "ref_id": ""},
        {"id": "ct_r2_y3", "number": "KK-R2-Y3", "entity_id": PT, "direction": "out", "amount": 999000,
         "status": "posted", "ref_type": "vendor_bill", "ref_id": "vb_r2_yatim_ada"}])
    await db.payment_variance_decisions.insert_one({"id": "pvd_r2_y", "entity_id": PT, "kind": "ap_writeoff",
                                                    "bill_id": "vb_r2_hilang2", "amount": 5000, "status": "applied"})
    await db.journal_entries.insert_many([
        {"id": "je_r2_y1", "number": "JE-R2-Y1", "entity_id": PT, "status": "posted",
         "source_type": "cash_transaction", "source_id": "ct_r2_y1", "lines": []},
        {"id": "je_r2_y2", "number": "JE-R2-Y2", "entity_id": PT, "status": "posted",
         "source_type": "contra_bon_deduction", "source_id": "cb_r2_hilang:ded1",
         "lines": [{"account_code": "2-1100", "debit": 20000, "credit": 0},
                   {"account_code": "4-9100", "debit": 0, "credit": 20000}]}])
    sebelum = {c: await db[c].count_documents({}) for c in ("cash_transactions", "journal_entries",
                                                           "payment_variance_decisions", "vendor_bills")}
    mod = _skrip()
    rows = [r for r in await mod.cari(db) if r["entity_id"] == PT]
    assert sorted((r["sumber"], r["doc_id"]) for r in rows) == [
        ("kas", "ct_r2_y1"), ("kas", "ct_r2_y2"), ("potongan_kontrabon", "cb_r2_hilang:ded1"),
        ("tutup_sisa_hutang", "pvd_r2_y")], rows
    p = mod.ringkas(rows)[PT]
    assert (p["jumlah"], p["nilai"], p["terjurnal"]) == (4, 225000.0, 2), p
    assert p["per_sumber"] == {"kas": 2, "tutup_sisa_hutang": 1, "potongan_kontrabon": 1}
    assert {c: await db[c].count_documents({}) for c in sebelum} == sebelum   # mode lapor: tidak menulis
    src = SKRIP.read_text(encoding="utf-8")
    assert not any(w in src for w in ("insert_one(", "insert_many(", "update_one(", "update_many(", "delete_",
                                      "replace_one(", "--apply"))
