"""G3-C T2 — redaktor nominal (fungsi murni): angka satu rantai harga jual tersamar, yang lain utuh (M36 a–d).

Contoh pesanan (hitungan tangan): 10 yard × Rp100.000 − diskon 5% = Rp950.000 (baris); DPP Rp950.000, PPN 11% =
Rp104.500, total Rp1.054.500, dibayar Rp500.000 (Sebagian). Pengguna tanpa `nominal.harga_jual` melihat "10 yard ·
Sebagian · diskon 5% · PPN 11%" — semua angka Rupiah (harga, nilai baris, DPP, PPN, total, bayar, nilai persetujuan,
plafon, teks alasan "Rp 1.054.500") menjadi "••••" / "Rp ••••".
"""
from __future__ import annotations

import copy
import json

import nominal_registry as nr
from services import nominal as nom

HJ = frozenset({"harga_jual"})


def _so():
    return {
        "id": "so1", "number": "SO-1", "status": "approved", "payment_status": "partial", "customer_name": "Toko A",
        "total_amount": 1000000.0, "items_discount_total": 50000.0, "discount_total": 50000.0, "net_subtotal": 950000.0,
        "dpp": 950000.0, "ppn_rate": 11, "effective_rate": 11, "ppn_amount": 104500.0, "grand_total": 1054500.0,
        "paid_total": 500000.0, "approval_amount": 1054500.0, "order_discount_percent": 0, "dp_percent": 30,
        "items": [{"product_name": "Kain A", "sku": "KA-01", "quantity": 10, "unit": "yard", "qty_rolls": 2,
                   "price": 100000.0, "discount_percent": 5, "discount_amount": 50000.0, "subtotal": 1000000.0,
                   "line_total": 950000.0, "list_price": 100000.0, "floor_price": 90000.0, "sell_factor": 1.0}],
        "pending_approvals": [{"type": "nilai", "status": "pending", "amount": 1054500.0,
                               "reason": "Nilai order Rp 1.054.500 memerlukan persetujuan."}],
        "credit_override_used": {"id": "co1", "amount": 1054500.0, "reason_label": "Pelanggan lama"},
        "credit_gate_at_order": {"plafon": 5000000.0, "exposure": 2000000.0, "days_overdue": 3, "raw_result": "lolos"},
        "payments": [{"amount": 500000.0, "method": "transfer", "at": "2026-11-20"}],
        "sales_team": [{"sales_id": "u1", "split_pct": 100}],
        "status_history": [{"status": "approved", "note": "Harga diubah Rp 110.000 → Rp 100.000"}],
    }


def test_G3C_T2_U1_rantai_harga_jual_tersamar():
    out = nom.samarkan(_so(), "dokumen_penjualan", HJ)
    teks = json.dumps(out, ensure_ascii=False)
    for angka in ("100000", "950000", "104500", "1054500", "500000", "5000000", "2000000", "1.054.500", "110.000"):
        assert angka not in teks, angka
    it = out["items"][0]
    assert it["price"] == it["line_total"] == it["discount_amount"] == it["floor_price"] == nr.MASK
    assert out["grand_total"] == out["dpp"] == out["ppn_amount"] == out["paid_total"] == nr.MASK
    assert out["approval_amount"] == out["credit_override_used"]["amount"] == nr.MASK
    assert out["pending_approvals"][0]["reason"] == "Nilai order Rp •••• memerlukan persetujuan."
    assert out["status_history"][0]["note"] == "Harga diubah Rp •••• → Rp ••••"
    assert out[nr.FLAG] == ["harga_jual"]


def test_G3C_T2_U2_qty_status_persen_tetap():
    out = nom.samarkan(_so(), "dokumen_penjualan", HJ)
    it = out["items"][0]
    assert (it["quantity"], it["unit"], it["qty_rolls"], it["discount_percent"], it["sell_factor"]) == (10, "yard", 2, 5, 1.0)
    assert (out["status"], out["payment_status"], out["customer_name"]) == ("approved", "partial", "Toko A")   # M36 a, d
    assert (out["ppn_rate"], out["effective_rate"], out["dp_percent"]) == (11, 11, 30)                       # M36 c
    assert out["credit_gate_at_order"]["days_overdue"] == 3 and out["sales_team"][0]["split_pct"] == 100


def test_G3C_T2_U3_tanpa_kelompok_tersembunyi_identik():
    so = _so()
    assert nom.samarkan(so, "dokumen_penjualan", frozenset()) is so
    assert nom.samarkan(so, "dokumen_penjualan", frozenset({"harga_pokok"})) is so   # kelompok lain tidak mengenai
    assert so == _so(), "objek asal tidak diubah"


def test_G3C_T2_U4_none_tetap_none_dan_daftar():
    out = nom.samarkan([{"grand_total": None, "number": "SO-2"}, {"grand_total": 5, "number": "SO-3"}],
                       "dokumen_penjualan", HJ)
    assert out[0]["grand_total"] is None and out[1]["grand_total"] == nr.MASK and out[1]["number"] == "SO-3"


def test_G3C_T2_U5_ringkasan_status_omzet():
    body = {"by_status": {"approved": {"count": 2, "total_amount": 9, "grand_total": 10}}, "total_orders": 5,
            "total_reserved_qty": 12.5, "expiring_soon_count": 1, "revenue": {"7d": {"count": 2, "grand_total": 10}},
            "periods": {"7d": {"orders": 3, "fulfilled_count": 2, "revenue": 10, "avg_order_value": 5,
                               "top_customers": [{"customer_id": "c", "name": "Toko", "count": 2, "revenue": 10}]}},
            "pending_count": 1}
    out = nom.samarkan(body, "dokumen_penjualan", HJ)
    assert out["by_status"]["approved"] == {"count": 2, "total_amount": nr.MASK, "grand_total": nr.MASK}
    assert out["revenue"]["7d"] == {"count": 2, "grand_total": nr.MASK}
    p = out["periods"]["7d"]
    assert (p["orders"], p["fulfilled_count"], p["revenue"], p["avg_order_value"]) == (3, 2, nr.MASK, nr.MASK)
    assert p["top_customers"][0]["count"] == 2 and p["top_customers"][0]["revenue"] == nr.MASK
    assert (out["total_orders"], out["total_reserved_qty"], out["pending_count"]) == (5, 12.5, 1)


def test_G3C_T2_U6_dasbor_hanya_orders():
    body = {"orders": [_so()], "products": [{"id": "p", "price": 100000.0}], "metrics": {"active_orders": 3}}
    out = nom.samarkan(body, "dasbor", HJ)
    assert out["orders"][0]["grand_total"] == nr.MASK
    assert out["products"][0]["price"] == 100000.0      # katalog menunggu M38
    assert out["metrics"] == {"active_orders": 3}


def test_G3C_T2_U7_antrean_meja():
    body = {"queues": [
        {"id": "perlu_verifikasi", "value_kind": "money", "total_value": 3000.0,
         "rows": [{"ref_type": "sales_order", "number": "SO-1", "title": "Toko", "subtitle": "2 item · Rp 3.000",
                   "value": 3000.0, "age_days": 2}]},
        {"id": "perlu_dipenuhi", "value_kind": "qty", "total_value": 20.0, "rows": [{"value": 20.0, "unit": "yard"}]},
        {"id": "antrean_baru_tak_terdaftar", "value_kind": "money", "total_value": 7.0, "rows": [{"value": 7.0}]}]}
    out = nom.samarkan_antrean(body, "sales_admin", HJ)
    q = out["queues"][0]
    assert q["total_value"] == nr.MASK and q["value_masked"] is True
    r = q["rows"][0]
    assert r["value"] == nr.MASK and r["subtitle"] == "2 item · Rp ••••" and r["age_days"] == 2 and r["number"] == "SO-1"
    assert out["queues"][1] == body["queues"][1]                       # qty utuh
    assert out["queues"][2]["rows"][0]["value"] == nr.MASK             # gagal-tertutup
    assert nom.samarkan_antrean(body, "sales_admin", frozenset()) is body


def test_G3C_T2_U8_antrean_campuran_per_ref():
    body = {"queues": [{"id": "retur_acc", "value_kind": "money", "total_value": None, "rows": [
        {"ref_type": "sales_return", "value": 10.0, "subtitle": "Rp 10"},
        {"ref_type": "purchase_return", "value": 20.0, "subtitle": "Rp 20"}]}]}
    out = nom.samarkan_antrean(body, "me", HJ)
    rows = out["queues"][0]["rows"]
    assert rows[0]["value"] == nr.MASK and rows[1]["value"] == 20.0    # retur beli = harga beli (kelompok rencana)
    assert out["queues"][0]["total_value"] is None and out["queues"][0]["value_masked"] is True


def test_G3C_T2_U9_cetak():
    ctx = {"title": "Konfirmasi Pesanan", "items": [{"no": 1, "qty": "10 yard", "price": "Rp 100.000", "disc": "5%",
                                                     "total": "Rp 950.000"}],
           "totals": [{"label": "DPP", "value": "Rp 950.000"}, {"label": "Total", "value": "Rp 1.054.500", "strong": True}],
           "terbilang": "Satu juta lima puluh empat ribu lima ratus rupiah", "_amount": 1054500.0,
           "meta": [{"label": "Status Bayar", "value": "partial"}], "notes": "Transfer Rp 500.000 diterima"}
    out = nom.samarkan_cetak(copy.deepcopy(ctx), "sales_order", HJ)
    it = out["items"][0]
    assert (it["price"], it["total"], it["qty"], it["disc"]) == ("Rp ••••", "Rp ••••", "10 yard", "5%")
    assert [t["value"] for t in out["totals"]] == ["Rp ••••", "Rp ••••"] and out["totals"][0]["label"] == "DPP"
    assert out["terbilang"] == "—" and out["_amount"] == nr.MASK and out["notes"] == "Transfer Rp •••• diterima"
    assert out["meta"][0]["value"] == "partial"
    assert nom.samarkan_cetak(ctx, "shipment", HJ) is ctx              # SJ tanpa nominal
    assert nom.samarkan_cetak(ctx, "interco_return", frozenset({"harga_pokok"})) is ctx   # ditunda M41 c


def test_G3C_T2_U10_penanda_dikirim_balik():
    assert nom.ada_penanda({"items": [{"price": "••••"}]}) and nom.ada_penanda({"x": "Rp ••••"})
    assert not nom.ada_penanda({"note": "kode ••••1234", "price": 5})
    assert nom.mungkin_ada_penanda(json.dumps({"p": "••••"}).encode())           # bentuk \\u2022
    assert nom.mungkin_ada_penanda(json.dumps({"p": "••••"}, ensure_ascii=False).encode())


def test_G3C_T2_U11_kunci_lama_dari_registri():
    from core_utils import COST_FIELDS
    from services import od_pricing_service as odp
    from services import party_card
    assert COST_FIELDS == set(nr.KUNCI_HPP_GLOBAL) and "unit_cost" in COST_FIELDS
    assert odp.COST_KEYS is nr.KUNCI_BIAYA_OD and odp.SO_LINE_KEYS is nr.KUNCI_BIAYA_BARIS_SO_OD
    assert party_card._NOMINAL_PELANGGAN is nr.KUNCI_KARTU_PELANGGAN   # noqa: SLF001
