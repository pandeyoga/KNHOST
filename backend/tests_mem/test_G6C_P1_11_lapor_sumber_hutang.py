"""G6-C putaran perbaikan 1, butir 11 (O6-5) — keputusan pemilik: pilihan "Dibeli secara hutang" ditutup secara bawaan
dan tetap berlaku. Skrip mode lapor `scripts/cek_data_2026_11_30_g6c_aset_sumber_hutang.py` (dijalankan di VPS sebelum
rilis, H3) menghitung aset `funding_source="hutang"` per PT dan TIDAK menulis.

Fixture: PT A — 2 aset hutang (active 10 jt dibuat 2026-03-01, disposed 5 jt dibuat 2026-06-01) + 1 aset kas (bukan
temuan), memetakan `aset.sumber_hutang` 2-1900; PT B — 1 aset hutang 7,5 jt (active, tanpa pemetaan); PT C — memetakan
`aset.sumber_hutang` tanpa aset (tetap tercantum, jumlah 0). Hitungan tangan: 3 aset, PT A 15 jt, PT B 7,5 jt.
"""
import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SKRIP = ROOT / "scripts" / "cek_data_2026_11_30_g6c_aset_sumber_hutang.py"
A, B, C = "ent_p111_a", "ent_p111_b", "ent_p111_c"


def _skrip():
    spec = importlib.util.spec_from_file_location("cek_g6c_sumber_hutang", SKRIP)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


async def test_G6C_P1_11_lapor_aset_sumber_hutang_per_pt(db):
    await db.fin_fixed_assets.insert_many([
        {"id": "fa_p111_1", "number": "A/FA-1", "entity_id": A, "funding_source": "hutang", "status": "active",
         "acquisition_cost": 10e6, "acquisition_date": "2026-02-20", "created_at": "2026-03-01T01:00:00+00:00"},
        {"id": "fa_p111_2", "number": "A/FA-2", "entity_id": A, "funding_source": "hutang", "status": "disposed",
         "acquisition_cost": 5e6, "acquisition_date": "2026-05-30", "created_at": "2026-06-01T01:00:00+00:00"},
        {"id": "fa_p111_3", "number": "A/FA-3", "entity_id": A, "funding_source": "kas", "status": "active",
         "acquisition_cost": 99e6, "created_at": "2026-07-01T01:00:00+00:00"},
        {"id": "fa_p111_4", "number": "B/FA-1", "entity_id": B, "funding_source": "hutang", "status": "active",
         "acquisition_cost": 7.5e6, "acquisition_date": "2026-04-01", "created_at": "2026-04-02T01:00:00+00:00"}])
    await db.gl_account_mappings.insert_many([
        {"key": "aset.sumber_hutang", "entity_id": A, "account_code": "2-1900"},
        {"key": "aset.sumber_hutang", "entity_id": C, "account_code": "2-1900"}])
    sebelum = {c: await db[c].count_documents({}) for c in ("fin_fixed_assets", "gl_account_mappings")}
    mod = _skrip()
    rows = [r for r in await mod.cari(db) if r["entity_id"] in (A, B, C)]
    assert [r["nomor"] for r in rows] == ["A/FA-1", "A/FA-2", "B/FA-1"], rows
    per = mod.ringkas(rows, {k: v for k, v in (await mod.pemetaan(db)).items() if k in (A, B, C)})
    assert (per[A]["jumlah"], per[A]["nilai"], per[A]["per_status"], per[A]["dipetakan"]) == (
        2, 15e6, {"active": 1, "disposed": 1}, "2-1900")
    assert (per[A]["terbaru_dibuat"][:10], per[A]["terbaru_perolehan"]) == ("2026-06-01", "2026-05-30")
    assert (per[B]["jumlah"], per[B]["nilai"], per[B]["dipetakan"]) == (1, 7.5e6, "")
    assert (per[C]["jumlah"], per[C]["dipetakan"]) == (0, "2-1900")
    assert {c: await db[c].count_documents({}) for c in sebelum} == sebelum   # mode lapor: tidak menulis
    src = SKRIP.read_text(encoding="utf-8")
    assert not any(w in src for w in ("insert_one(", "insert_many(", "update_one(", "update_many(", "delete_",
                                      "replace_one(", "--apply"))
