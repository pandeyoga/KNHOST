"""G2-B T4 (11-D-15, D-16; keputusan pemilik M29 a) — barang yang diretur menjadi baris koreksi komisi di bulan retur
lewat saldo potongan yang ada (BTP-5); nota kredit retur bukan uang dibayar (T2); pesanan pengganti retur tukar tidak
berkomisi dan barang yang ditukar tidak dipotong (komisi barang tukar dibayar SEKALI).

Fixture (DISISIP langsung: pesanan, nota kredit retur `credit_notes` + `sales_returns`, catatan finalisasi): tarif
kategori `G2BT4` Rp 500/m tanpa batas margin. Pesanan 1.000 m @ 10.000 = 10.000.000 → komisi penuh 500.000.
Nota kredit retur 200 m = 2.000.000 (gross, tanpa PPN), 100 m = 1.000.000.

Hitung tangan:
  R1 lunas Okt (Okt FINAL, catatan 1 Nov), retur 200 m diselesaikan 15 Nov (nota jadi saldo kredit, pesanan tidak
     berubah) → Okt 500.000 (tetap); Nov mentah −(1.000 − 800) × 500 = −100.000, dibayar max(0, −100.000) = 0, saldo
     potongan dibawa −100.000. Mesin lama: Nov 0 tanpa koreksi (komisi 200 m tetap).
  R2 belum dibayar; retur 200 m 5 Nov (nota 2 jt dialokasikan ke pesanan: baris `nota_kredit`); kas 8 jt 20 Nov →
     dasar sesudah retur 800 m / 8 jt, fraksi 8/8 → 800 × 500 = 400.000. Mesin lama: (2 + 8)/10 → 500.000.
  R3 retur TUKAR (`return_type` penggantian) 100 m atas pesanan lunas Okt (final) + pesanan pengganti 100 m @ 10.000
     (`replacement_for_return`) dilunasi saldo kredit 1 jt Nov → Nov: asal tanpa koreksi, pengganti 0 → Σ = 500.000
     (1.000 m sekali). Mesin lama: pengganti berkomisi 50.000 lagi (100 m dibayar dua kali).
  R4 nego (diskon tanpa barang kembali) 1 jt atas pesanan lunas Okt (final) → tidak ada koreksi qty (Nov 0).
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

import pytest

pytestmark = pytest.mark.anyio

KSC = "ent_ksc"
GT = 1000 * 10_000
OKT, NOV = "2026-10-10T03:00:00+00:00", "2026-11-20T03:00:00+00:00"


def _items(qty: float = 1000) -> List[Dict[str, Any]]:
    return [{"product_id": "prd_g2bt4", "sku": "G2BT4", "product_name": "Kain G2BT4", "category": "G2BT4",
             "quantity": qty, "base_quantity": qty, "unit": "meter", "base_unit": "meter", "price": 10_000,
             "line_total": qty * 10_000, "discount_percent": 0, "unit_cost": 0}]


async def _pesanan(db, so_id: str, sales_id: str, bayar: List[Dict[str, Any]], *, qty: float = 1000,
                   dibuat: str = "2026-10-02T03:00:00+00:00", **lain) -> None:
    await db.sales_orders.insert_one({
        "id": so_id, "number": f"SO/G2BT4/{so_id[-4:].upper()}", "entity_id": KSC, "customer_id": f"cus_{so_id}",
        "status": "completed", "items": _items(qty), "subtotal": qty * 10_000, "grand_total": qty * 10_000,
        "payments": bayar, "created_at": dibuat,
        "sales_team": [{"sales_id": sales_id, "role": "pic", "split_pct": 100.0}],
        "sales_attribution": [{"sales_id": sales_id, "split": 1.0}], **lain})


async def _retur(db, so_id: str, qty: float, waktu: str, *, outcome: str = "store_credit", jenis: str = "",
                 settlement: str = "store_credit") -> str:
    rid = f"ret_{so_id}_{int(qty)}"
    status = {"store_credit": "credit_settled", "refund": "refund_settled", "nego": "nego_settled"}[outcome]
    await db.sales_returns.insert_one({"id": rid, "number": f"RT-{rid[-6:]}", "order_id": so_id, "entity_id": KSC,
                                       "status": status, "outcome": outcome, "return_type": jenis,
                                       "settled_at": waktu, "items": [{"product_id": "prd_g2bt4",
                                                                       "quantity_returned": qty}]})
    await db.credit_notes.insert_one({"id": f"cn_{rid}", "number": f"CN-{rid[-6:]}", "order_id": so_id, "return_id": rid,
                                      "entity_id": KSC, "status": "posted", "outcome": outcome, "settlement": settlement,
                                      "lines": [{"product_id": "prd_g2bt4", "quantity": qty, "line_total": qty * 10_000}],
                                      "net_amount": qty * 10_000, "gross_amount": qty * 10_000, "created_at": waktu})
    return rid


def _kas(jumlah: float, tgl: str, kind: str = "kas") -> Dict[str, Any]:
    return {"id": f"pay_{kind}_{int(jumlah)}_{tgl[:10]}", "kind": kind, "amount": jumlah, "date": tgl, "created_at": tgl}


async def _final(db, sid: str, bulan: str = "2026-10") -> None:
    await db.commission_carry_balances.insert_one({
        "id": f"cmsb_{sid}_{bulan}", "entity_id": KSC, "sales_id": sid, "period": bulan, "carry_out": 0.0,
        "total": 500_000.0, "journal_id": "", "finalized_at": "2026-11-01T02:00:00+00:00", "versi_aturan": 1})


@pytest.fixture(scope="module")
async def f(db, akun):
    u = {k: await akun("sales", entitas=(KSC,)) for k in ("r1", "r2", "r3", "r4")}
    await db.incentive_rates.insert_one({"id": "rate_g2bt4", "entity_id": KSC, "category": "G2BT4",
                                         "per_unit_amount": 500.0, "margin_cap_pct": 0.0, "status": "active"})
    # R1
    await _pesanan(db, "so_g2bt4_r1", u["r1"]["id"], [_kas(GT, OKT)])
    await _final(db, u["r1"]["id"])
    await _retur(db, "so_g2bt4_r1", 200, "2026-11-15T03:00:00+00:00")
    # R2
    await _pesanan(db, "so_g2bt4_r2", u["r2"]["id"],
                   [_kas(2_000_000, "2026-11-05T03:00:00+00:00", "nota_kredit"), _kas(8_000_000, NOV)],
                   dibuat="2026-11-01T03:00:00+00:00")
    await _retur(db, "so_g2bt4_r2", 200, "2026-11-05T03:00:00+00:00", settlement="ar")
    # R3
    await _pesanan(db, "so_g2bt4_r3", u["r3"]["id"], [_kas(GT, OKT)])
    await _final(db, u["r3"]["id"])
    rid = await _retur(db, "so_g2bt4_r3", 100, "2026-11-10T03:00:00+00:00", jenis="penggantian")
    await _pesanan(db, "so_g2bt4_r3b", u["r3"]["id"], [_kas(1_000_000, NOV, "saldo_kredit")], qty=100,
                   dibuat="2026-11-12T03:00:00+00:00", replacement_for_return={"return_id": rid})
    # R4
    await _pesanan(db, "so_g2bt4_r4", u["r4"]["id"], [_kas(GT, OKT)])
    await _final(db, u["r4"]["id"])
    await _retur(db, "so_g2bt4_r4", 1, "2026-11-10T03:00:00+00:00", outcome="nego", settlement="nego")
    return {"u": u}


async def _hitung(sid: str, period: str) -> Dict[str, Any]:
    from services import sales_force_service as sf
    return await sf.compute_commission(sid, period, KSC)


async def test_G2B_T4_R1_retur_sesudah_bulan_final_jadi_koreksi(f):
    sid = f["u"]["r1"]["id"]
    assert (await _hitung(sid, "2026-10"))["total_incentive"] == 500_000
    nov = await _hitung(sid, "2026-11")
    assert (nov["commission_raw"], nov["total_incentive"], nov["carry_out"]) == (-100_000, 0, -100_000)
    kor = [r for r in nov["breakdown"] if r.get("price_reason") == "koreksi_retur"]
    assert len(kor) == 1 and kor[0]["commission"] == -100_000 and "retur" in kor[0]["price_reason_label"]


async def test_G2B_T4_R2_retur_sebelum_bayar_dasar_bersih(f):
    assert (await _hitung(f["u"]["r2"]["id"], "2026-11"))["total_incentive"] == 400_000


async def test_G2B_T4_R3_retur_tukar_komisi_sekali(f):
    sid = f["u"]["r3"]["id"]
    assert (await _hitung(sid, "2026-10"))["total_incentive"] == 500_000
    nov = await _hitung(sid, "2026-11")
    assert (nov["commission_raw"], nov["total_incentive"]) == (0, 0)


async def test_G2B_T4_R4_nego_tanpa_koreksi_qty(f):
    nov = await _hitung(f["u"]["r4"]["id"], "2026-11")
    assert (nov["commission_raw"], nov["total_incentive"]) == (0, 0)


async def test_G2B_T4_R5_kartu_sales_mengenali_baris_koreksi_retur(f):
    from services.incentive_me import KODE_BARIS_KHUSUS
    assert "koreksi_retur" in KODE_BARIS_KHUSUS
