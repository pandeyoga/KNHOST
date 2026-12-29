"""U-17 (27 Des 2026) — "Lewat jatuh tempo" di Penagihan = hanya bagian yang jatuh temponya sudah lewat.

Satu pesanan dikirim dua kali: surat jalan pertama Rp 600.000 lewat jatuh tempo, surat jalan kedua Rp 400.000 belum.
Dulu daftar tagih hanya membawa tanda `overdue` per pesanan, jadi layarnya menjumlah SELURUH sisa pesanan (Rp 1.000.000)
sebagai lewat tempo, berbeda dari Umur Piutang (Rp 600.000).
"""
from __future__ import annotations

import uuid
from datetime import timedelta

import pytest

pytestmark = pytest.mark.anyio
KSC = "ent_ksc"


def _id(awal: str) -> str:
    return f"{awal}_ut17_{uuid.uuid4().hex[:8]}"


async def _kirim(db, so: dict, nilai: float, tanggal: str) -> None:
    from services import billing_schedule_service as bss
    from services import gl_service as gl
    shid, nomor = _id("shp"), f"SJ-{uuid.uuid4().hex[:6]}"
    jam = f"{tanggal}T03:00:00+00:00"
    await db.shipments.insert_one({"id": shid, "shipment_no": nomor, "order_id": so["id"], "entity_id": KSC,
                                   "status": "dispatched", "created_at": jam})
    await gl._insert_entry(lines=[{"account_code": "1-1200", "debit": nilai, "credit": 0.0},
                                  {"account_code": "4-1000", "debit": 0.0, "credit": nilai}],
                           description=f"Pengakuan penjualan {so['number']} · {nomor}", date=jam,
                           source_type="shipment_revenue", source_id=shid, entity_id=KSC, created_by="system",
                           source_label=nomor, ref={"order_id": so["id"], "order_number": so["number"]})
    await bss.on_shipment_posted(so["id"], nomor)


async def test_lewat_tempo_hanya_bagian_yang_lewat(db, akun):
    from services import billing_schedule_service as bss
    from services import report_basis as rb
    from services.book_date import tanggal_buku
    from services.customer_service import collection_worklist
    from datetime import date

    hari = date.fromisoformat(str(tanggal_buku())[:10])
    sales = await akun("sales", entitas=(KSC,))
    cid = _id("cus")
    await db.customers.insert_one({"id": cid, "name": "Toko Dua Kiriman", "entity_id": KSC, "status": "active",
                                   "payment_profile": {}, "deposit_balance": 0.0, "assigned_sales_id": sales["id"],
                                   "sales_team": [{"sales_id": sales["id"], "role": "pic", "split_pct": 100.0}]})
    buat = f"{hari - timedelta(days=60)}T03:00:00+00:00"
    so = {"id": _id("so"), "number": f"SO-UT17-{uuid.uuid4().hex[:12]}", "entity_id": KSC, "customer_id": cid,
          "customer_name": "Toko Dua Kiriman", "status": "shipped", "grand_total": 1_000_000.0,
          "total_amount": 1_000_000.0, "ppn_amount": 0.0, "payments": [], "paid_total": 0.0, "payment_status": "unpaid",
          "payment_term_code": "NET30", "payment_term_days": 30, "items": [], "sales_id": sales["id"],
          "sales_name": sales["name"], "sales_team": [{"sales_id": sales["id"], "role": "pic", "split_pct": 100.0}],
          "created_at": buat, "confirmed_at": buat}
    await db.sales_orders.insert_one(dict(so))
    await bss.on_order_confirmed(so["id"])
    await _kirim(db, so, 600_000.0, str(hari - timedelta(days=45)))   # jatuh tempo 15 hari lalu
    await _kirim(db, so, 400_000.0, str(hari - timedelta(days=5)))    # jatuh tempo 25 hari lagi

    baris = [r for r in await collection_worklist(sales, sales_id=sales["id"]) if r["order_id"] == so["id"]]
    assert len(baris) == 1
    b = baris[0]
    assert b["outstanding"] == 1_000_000.0 and b["overdue"] is True and b["days_late"] == 15
    assert b["overdue_amount"] == 600_000.0                          # dulu tidak ada: layar menjumlah 1.000.000
    # Sama dengan sumber Umur Piutang untuk pesanan yang sama.
    peta = await rb.baris_tagihan([so], {cid: await db.customers.find_one({"id": cid}, {"_id": 0})}, per=tanggal_buku())
    assert rb.ringkas_baris(peta[so["id"]])["overdue"] == b["overdue_amount"]


async def test_nilai_lewat_tempo_ikut_tersamar():
    """Nominal per pesanan tersamar bersama sisa tagihannya; angka baru tidak boleh menjadi celah."""
    from nominal_registry import KUNCI_PIUTANG_PESANAN
    assert "overdue_amount" in KUNCI_PIUTANG_PESANAN
