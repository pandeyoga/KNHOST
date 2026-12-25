"""G5-D — arus kas: jurnal dijumlah di database, hasilnya sama dengan menggolongkan jurnal satu per satu."""
import pytest

from tests_mem.g5d_catat import catat

PT = "ent_g5d_kas"
AKUN = [("1-1100", "Bank", "asset"), ("1-1110", "Kas kecil", "asset"), ("1-1200", "Piutang", "asset"), ("1-2100", "Kendaraan", "asset"),
        ("1-2190", "Akumulasi susut", "asset"), ("2-1100", "Hutang usaha", "liability"), ("2-2100", "Hutang bank", "liability"),
        ("3-1000", "Modal", "equity"), ("4-1000", "Penjualan", "income"), ("6-4000", "Beban", "expense")]


def _je(n, tgl, st, baris, **k):
    return {"id": f"je_kas_{n}", "entity_id": PT, "date": tgl, "source_type": st, "source_id": k.pop("source_id", f"s{n}"), "status": k.pop("status", "posted"),
            "lines": [{"account_code": a, "debit": d, "credit": c} for a, d, c in baris], **k}


@pytest.fixture(scope="module")
async def buku(aplikasi, db):
    await db.gl_accounts.insert_many([{"id": f"a_{PT}_{c}", "code": c, "name": n, "type": t, "entity_id": PT} for c, n, t in AKUN])
    await db.cash_transactions.insert_one({"id": "kas_lepas", "entity_id": PT, "ref_type": "asset_disposal_receipt"})
    j = [_je(i, f"2026-0{1 + i % 6}-10T03:00:00+00:00", "cash_transaction", [("1-1100", 1000 + i, 0), ("1-1200", 0, 1000 + i)]) for i in range(120)]
    j += [_je(200 + i, f"2026-0{1 + i % 6}-11T03:00:00+00:00", "cash_transaction", [("2-1100", 300.25 + i, 0), ("1-1100", 0, 300.25 + i)]) for i in range(40)]
    j += [
        _je(301, "2026-02-01T03:00:00+00:00", "bank_opening_balance", [("1-1100", 50000, 0), ("3-1000", 0, 50000)]),
        _je(302, "2026-02-02T03:00:00+00:00", "cash_transaction", [("1-1100", 700, 0), ("1-1200", 0, 500), ("4-1000", 0, 200)]),
        _je(303, "2026-02-03T03:00:00+00:00", "asset_acquisition", [("1-2100", 9000, 0), ("1-1100", 0, 4000), ("2-1100", 0, 5000)]),
        _je(304, "2026-02-04T03:00:00+00:00", "depreciation", [("6-4000", 100, 0), ("1-2190", 0, 100)]),
        _je(305, "2026-02-05T03:00:00+00:00", "cash_transaction", [("1-1110", 250, 0), ("1-1100", 0, 250)]),
        _je(306, "2026-02-06T03:00:00+00:00", "manual", [("1-2100", 8000, 0), ("2-2100", 0, 8000)]),
        _je(307, "2026-02-07T03:00:00+00:00", "cash_transaction", [("1-1100", 640, 0), ("1-1200", 0, 640)], source_id="kas_lepas"),
        _je(308, "2026-02-08T03:00:00+00:00", "cash_transaction", [("1-1100", 999, 0), ("1-1200", 0, 999)], status="void"),
        _je(309, "2026-02-09T03:00:00+00:00", "closing", [("4-1000", 200, 0), ("3-1000", 0, 200)]),
        _je(310, "2026-02-10T03:00:00+00:00", "cash_transaction", [("1-1100", 100, 0), ("1-1200", 0, 90)]),
        _je(311, "2026-02-11T03:00:00+00:00", "cash_transaction", [("1-1100", 0, 0), ("2-2100", 0, 0)]),
        _je(312, "2026-02-12T03:00:00+00:00", "cash_transaction", [("1-1100", 5000, 0), ("2-2100", 0, 5000)]),
        _je(313, "2026-02-13T03:00:00+00:00", "cash_transaction", [("1-1200", 60, 0), ("1-1100", 0, 60)]),
    ]
    await db.journal_entries.insert_many(j)
    return j


async def _satu_per_satu(jurnal, start, end):
    """Penggolongan lama: tiap jurnal sendiri-sendiri, dari dokumennya langsung."""
    from services import cash_flow_service as cf, financial_statement_service as fs, report_basis as rb
    scope = {"entity_id": PT}
    amap, cash, inv = await fs._accounts_map(scope), await rb.kode_kas(scope), await rb.kas_investasi(scope)
    ember, nonkas, awal = {"pnl": {}, "operating": {}, "investing": {}, "financing": {}}, {}, 0.0
    for je in jurnal:
        if je["status"] == "void" or je["source_type"] == "closing" or (start and je["date"] < fs._day_start(start)) or (end and je["date"] > fs._day_end(end)):
            continue
        c = sum(x["debit"] - x["credit"] for x in je["lines"] if x["account_code"] in cash)
        gol = rb.golongan_arus_kas(je, cash, amap, inv) if abs(c) > cf.EPS else None
        if gol == "saldo_awal":
            awal += c
        elif gol:
            for k, v in cf._paksa_golongan(je["lines"], cash, gol, amap):
                ember[gol][k] = ember[gol].get(k, 0) + v
        else:
            for k, v, n in cf.split_journal_cash(je["lines"], cash):
                sec = cf._section(amap.get(k, {}).get("type", ""), k)
                ember[sec][k] = ember[sec].get(k, 0) + v
                if sec in ("investing", "financing"):
                    nonkas[k] = nonkas.get(k, 0) + n
    rapi = lambda d: {k: round(v, 2) for k, v in d.items() if abs(v) > cf.EPS}   # noqa: E731
    return {**{k: rapi(v) for k, v in ember.items()}, "nonkas": rapi(nonkas), "awal": round(awal, 2)}


async def test_arus_kas_sama_dengan_satu_per_satu(buku):
    from services import cash_flow_service as cf
    ambil = lambda baris: {x["code"]: x["amount"] for x in baris}   # noqa: E731
    for start, end in ((None, None), ("2026-02-01", "2026-02-28"), ("2026-03-01", None), (None, "2026-02-06")):
        r = await cf.cash_flow_statement(start, end, {"entity_id": PT})
        h = await _satu_per_satu(buku, start, end)
        assert ambil(r["operating"]["working_capital"]) == h["operating"], (start, end)
        assert ambil(r["investing"]["lines"]) == h["investing"] and ambil(r["financing"]["lines"]) == h["financing"], (start, end)
        assert r["operating"]["net_income"] == round(sum(h["pnl"].values()), 2)
        assert ambil(r["noncash_disclosure"]["lines"]) == h["nonkas"], (start, end)
        assert r["opening_balance_additions"] == h["awal"]


async def test_jurnal_tidak_dibaca_satu_per_satu(buku, db, monkeypatch):
    from services import cash_flow_service as cf
    with catat(monkeypatch, db) as c:
        await cf.cash_flow_statement(None, None, {"entity_id": PT})
    dibaca = sum(b.dokumen for b in c.baca("journal_entries") if b.cara == "find")
    assert dibaca < len(buku), f"{dibaca} jurnal dikirim ke aplikasi untuk satu laporan"
