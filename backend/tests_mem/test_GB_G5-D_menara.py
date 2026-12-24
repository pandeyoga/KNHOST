"""G5-D — tren dua belas bulan Menara Keuangan diambil dengan satu penjumlahan jurnal, dan angkanya sama dengan laba-rugi
yang dihitung per bulan (jurnal penutup dan jurnal batal tidak ikut; hari terakhir bulan ikut walau berjam)."""

PT = "ent_ksc"


def _jurnal(i, tgl, pendapatan, hpp, **lain):
    return {"id": f"je_g5d_{i}", "number": f"JE-G5D-{i}", "entity_id": PT, "date": tgl, "status": "posted", "source_type": "manual",
            "ref": {}, "lines": [{"account_code": "4-1100", "debit": 0, "credit": pendapatan},
                                 {"account_code": "1-1200", "debit": pendapatan, "credit": 0},
                                 {"account_code": "5-1000", "debit": hpp, "credit": 0},
                                 {"account_code": "1-1300", "debit": 0, "credit": hpp}], **lain}


async def test_tren_bulanan_satu_penjumlahan_dan_angkanya_sama(aplikasi, db, monkeypatch):
    from services import finance_bi_service as bi, financial_statement_service as fs, muat_data
    scope = {"entity_id": PT}
    await db.journal_entries.insert_many([
        _jurnal(1, "2025-01-01", 1000.10, 600.05), _jurnal(2, "2025-01-31T23:30:00", 250.25, 100.0), _jurnal(3, "2025-02-01", 400.0, 90.4),
        _jurnal(4, "2025-07-15", 70.7, 10.1), _jurnal(5, "2025-07-16", 999.0, 1.0, status="void"),
        _jurnal(6, "2025-12-31", 5000.0, 4000.0, source_type="closing"), _jurnal(7, "2025-12-31", 33.0, 11.0), _jurnal(8, "2026-01-01", 8.0, 2.0)])
    harap = []
    for b in range(1, 13):
        s, e = bi._month_bounds(2025, b)
        st = await fs.income_statement(start=s, end=e, scope=scope)
        harap.append((st["revenue_total"], st["cogs_total"], st["opex_total"], st["net_income"]))
    assert sum(h[0] for h in harap) > 0, "jurnal contoh harus terbaca sebagai pendapatan"

    n = []
    for nama in [x for x in dir(muat_data) if x.startswith("jumlah_per_akun")]:
        asli = getattr(muat_data, nama)

        async def hitung(*a, _asli=asli, **k):
            n.append(1)
            return await _asli(*a, **k)
        monkeypatch.setattr(muat_data, nama, hitung)
    d = await bi.finance_bi(2025, scope, [])
    assert [(m["revenue"], m["cogs"], m["opex"], m["net_income"]) for m in d["monthly"]] == harap
    assert len(n) <= 4, f"{len(n)} penjumlahan jurnal untuk satu layar"

    # dibatasi sampai tanggal tertentu: bulan yang sedang berjalan terpotong, bulan sesudahnya kosong
    p = await bi.finance_bi(2025, scope, [], sampai="2025-07-14")
    assert [m["revenue"] for m in p["monthly"]][:7] == [harap[0][0], harap[1][0], 0, 0, 0, 0, 0]
    assert all(m["revenue"] == m["net_income"] == 0 for m in p["monthly"][6:])
