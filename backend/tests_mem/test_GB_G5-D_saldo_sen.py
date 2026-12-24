"""G5-D — saldo akun dalam sen dijumlah di database, hasilnya sama dengan membulatkan tiap nominal satu per satu."""
from core_utils import to_cents


async def test_saldo_akun_sen_sama_dengan_pembulatan_per_nominal(aplikasi, db, monkeypatch):
    from services import report_basis as rb
    from services.gl_mapping_service import known_codes
    akun = sorted(await known_codes("penjualan.piutang", "ent_ksc"))[0]
    nominal = [(1000.0, 0), (0, 250.25), (0.1, 0.2), (1.005, 0), (0, 2.675), (33.335, 0), (123456789012.34, 0), (7.004999, 0),
               (0, 19.99), (4.5, 1.115), (None, 3.3), (0.29, 0)] + [(round(i * 1.37, 2), 0) for i in range(1, 200)]
    await db.journal_entries.delete_many({})
    await db.journal_entries.insert_many([
        {"id": f"je_sen_{i}", "entity_id": "ent_ksc", "status": "posted", "date": "2026-03-01", "source_type": "manual",
         "lines": [{"account_code": akun, "debit": d, "credit": c}, {"account_code": "4-1000", "debit": c, "credit": d}]}
        for i, (d, c) in enumerate(nominal)] + [
        {"id": "je_sen_batal", "entity_id": "ent_ksc", "status": "void", "date": "2026-03-01", "lines": [{"account_code": akun, "debit": 5, "credit": 0}]},
        {"id": "je_sen_besok", "entity_id": "ent_ksc", "status": "posted", "date": "2026-03-02", "lines": [{"account_code": akun, "debit": 7, "credit": 0}]}])
    harap = sum(to_cents(d or 0) - to_cents(c or 0) for d, c in nominal)
    assert await rb.saldo_akun_sen("penjualan.piutang", ["ent_ksc"], "2026-03-01") == harap
    assert await rb.saldo_akun_sen("penjualan.piutang", ["ent_ksc"], "2026-03-01", kredit=True) == -harap
    assert await rb.saldo_akun_sen("penjualan.piutang", None) == harap + 700
