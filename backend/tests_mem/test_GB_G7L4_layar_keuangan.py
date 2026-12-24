"""G7-L4 — angka yang ditambahkan server untuk layar keuangan (hanya bacaan, tidak ada hitungan uang baru).

* Posisi: tren, marjin, dan rasio dihitung sampai hari ini, sama dengan Laporan Keuangan. Dulu setahun penuh, sehingga
  jurnal bertanggal sesudah hari ini membuat marjin tidak cocok dengan laba di layar yang sama.
* Pantau: baris Pelacak SO membawa sisa tagihan (`outstanding`), bukan hanya nilai pesanan.
* Transaksi Kas: baris membawa nama rekening (`account_name`).
"""
from __future__ import annotations

import datetime as _dt
import uuid

import pytest

pytestmark = pytest.mark.anyio

KSC = "ent_ksc"


def _id(awal: str) -> str:
    return f"{awal}_g7l4_{uuid.uuid4().hex[:8]}"


async def test_posisi_marjin_sama_dengan_laporan_keuangan(aplikasi):
    from pembantu import jurnal
    from services import finance_bi_service, finance_tower_service, financial_statement_service
    from services.book_date import tanggal_buku
    hari = tanggal_buku()
    tahun = int(hari[:4])
    scope = {"entity_id": KSC}
    await jurnal(KSC, hari, [("1-1100", 10_000_000, 0), ("4-1000", 0, 10_000_000)], "uji pendapatan hari ini", _id("je"))
    akhir = f"{tahun}-12-31"
    if hari < akhir:   # beban yang sudah dicatat untuk akhir tahun (mis. penyusutan) belum boleh ikut
        await jurnal(KSC, akhir, [("6-4000", 7_000_000, 0), ("1-1100", 0, 7_000_000)], "uji beban akhir tahun", _id("je"))
    laporan = await financial_statement_service.income_statement(f"{tahun}-01-01", hari, scope)
    hasil = await finance_tower_service.finance_tower(scope, entity_id=KSC)
    assert hasil["as_of"] == hari
    assert hasil["pl"]["ytd"]["net_income"] == laporan["net_income"]
    assert hasil["ratios"]["net_margin"] == laporan["net_margin"]
    assert hasil["ratios"]["gross_margin"] == laporan["gross_margin"]
    assert round(sum(m["net_income"] for m in hasil["monthly"]), 2) == laporan["net_income"]
    # Tanpa batas tanggal (layar Analisis) tetap setahun penuh seperti semula.
    penuh = await finance_bi_service.finance_bi(tahun, scope, [KSC])
    setahun = await financial_statement_service.income_statement(f"{tahun}-01-01", akhir, scope)
    assert round(sum(m["net_income"] for m in penuh["monthly"]), 2) == setahun["net_income"]


async def test_bulan_yang_belum_tiba_kosong_bila_dibatasi(aplikasi):
    from services import finance_bi_service
    hasil = await finance_bi_service.finance_bi(2026, {"entity_id": KSC}, [], sampai="2026-03-10")
    assert len(hasil["monthly"]) == 12
    assert all(m["revenue"] == 0 and m["net_income"] == 0 for m in hasil["monthly"][3:])


async def test_pelacak_pesanan_membawa_sisa_tagihan(klien, db, kepala_admin):
    oid = _id("so")
    await db.sales_orders.insert_one({
        "id": oid, "order_number": oid.upper(), "entity_id": KSC, "status": "shipped", "customer_name": "Toko Uji",
        "grand_total": 1_000_000, "paid_total": 400_000, "extra_billing_lines": [{"gross": 50_000}],
        "created_at": _dt.datetime.now(_dt.timezone.utc).isoformat()})
    r = await klien.get("/api/desks/so-tracker", params={"desk": "finance", "entity_id": KSC}, headers=kepala_admin)
    assert r.status_code == 200, r.text
    baris = next(b for b in r.json()["rows"] if b["id"] == oid)
    assert baris["grand_total"] == 1_000_000 and baris["outstanding"] == 650_000


async def test_transaksi_kas_membawa_nama_rekening(klien, db, kepala_admin):
    rek, tx, tanpa = _id("rek"), _id("cash"), _id("cash")
    await db.bank_accounts.insert_one({"id": rek, "entity_id": KSC, "name": "Bank Uji Operasional", "is_active": True})
    dasar = {"entity_id": KSC, "type": "besar", "direction": "out", "amount": 125_000, "status": "posted",
             "txn_date": "2026-12-01", "created_at": "2026-12-01T03:00:00+00:00"}
    await db.cash_transactions.insert_many([{**dasar, "id": tx, "number": tx, "account_id": rek},
                                            {**dasar, "id": tanpa, "number": tanpa}])
    r = await klien.get("/api/cash-transactions", params={"entity_id": KSC, "page": 1, "page_size": 200}, headers=kepala_admin)
    assert r.status_code == 200, r.text
    baris = {b["id"]: b for b in r.json()["items"]}
    assert baris[tx]["account_name"] == "Bank Uji Operasional"
    assert baris[tanpa]["account_name"] == ""      # belum tertaut rekening: kosong, bukan galat
