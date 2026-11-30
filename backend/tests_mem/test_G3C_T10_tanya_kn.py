"""G3-C T10 — Tanya KN untuk pengguna tersamar (keputusan pemilik M42 a: menjawab "nominal disembunyikan"; angka
disamarkan SEBELUM hasil alat masuk ke model, 07 §3.2-10).

Peran uji: kustom TANPA ACUAN `order.view` + `ai.view`, tanpa `nominal.harga_jual`. Pembanding: + `nominal.harga_jual`.
SO uji Rp2.000.000 (25 yard × Rp80.000) → dokumen alat: total "••••", qty 25 tetap; metrik penjualan bersih ditolak
"Nominal disembunyikan"; jumlah pesanan tetap terjawab.
"""
from __future__ import annotations

import uuid

import pytest

pytestmark = pytest.mark.anyio
KSC = "ent_ksc"


async def _ctx(user):
    from services.ai_schedules import ctx_for
    return await ctx_for(user, KSC, False)


async def _pengguna(peran_tanpa_acuan, akun, izin, label):
    rid = await peran_tanpa_acuan(izin, label=label)
    return await akun(rid, entitas=(KSC,))


async def test_G3C_T10_U1_dokumen_dan_metrik(db, peran_tanpa_acuan, akun):
    from services import ai_tools
    num = f"SO-G3C10-{uuid.uuid4().hex[:4]}"
    await db.sales_orders.insert_one({
        "id": f"so_g3c_t10_{uuid.uuid4().hex[:4]}", "number": num, "entity_id": KSC, "customer_id": "c10",
        "customer_name": "Toko Tanya", "status": "approved", "order_type": "regular", "grand_total": 2000000.0,
        "ppn_amount": 0.0, "paid_total": 0.0, "payment_status": "pending", "created_at": "2026-11-28T00:00:00+00:00",
        "items": [{"product_id": "p", "product_name": "Kain", "quantity": 25, "unit": "yard", "price": 80000.0,
                   "line_total": 2000000.0}]})
    samar = await _pengguna(peran_tanpa_acuan, akun, {"order": ["view"], "ai": ["view"]}, "Tanya Tanpa Harga Uji")
    jelas = await _pengguna(peran_tanpa_acuan, akun, {"order": ["view"], "ai": ["view"], "nominal": ["harga_jual"]},
                            "Tanya Berharga Uji")
    d = (await ai_tools.get_document({"doc_type": "sales_order", "number": num}, samar, await _ctx(samar)))["document"]
    assert d["grand_total"] == "••••" and d["items"][0]["price"] == "••••" and d["items"][0]["quantity"] == 25
    assert d["outstanding"] == "••••"                     # sisa tagihan ikut rantai (M36 d)
    d2 = (await ai_tools.get_document({"doc_type": "sales_order", "number": num}, jelas, await _ctx(jelas)))["document"]
    assert d2["grand_total"] == 2000000.0

    res = await ai_tools.execute("query_metrics", {"metrics": ["net_sales"]}, samar, await _ctx(samar))
    assert "Nominal disembunyikan" in str(res.get("error") or res), res
    res = await ai_tools.execute("query_metrics", {"metrics": ["orders_count", "net_sales"]}, samar, await _ctx(samar))
    assert "error" not in res, res
    assert any("ominal disembunyikan" in w for w in res.get("warnings") or []), res.get("warnings")
    assert "net_sales" in (res.get("denied") or [])
    res = await ai_tools.execute("query_metrics", {"metrics": ["net_sales"]}, jelas, await _ctx(jelas))
    assert "error" not in res, res


async def test_G3C_T10_U2_daftar_pesanan_dan_konteks_sesi(db, peran_tanpa_acuan, akun):
    from services import ai_chat_service as chat
    from services import nominal
    samar = await _pengguna(peran_tanpa_acuan, akun, {"order": ["view"], "ai": ["view"]}, "Tanya Daftar Uji")
    rows = [{"number": "SO-1", "net_sales": 5.0, "payment_status": "pending"}]
    cols = [{"key": "number", "unit": ""}, {"key": "net_sales", "unit": "idr"}]
    out = await nominal.samarkan_daftar_ai("sales_orders", rows, cols, samar)
    assert out[0]["net_sales"] == "••••" and out[0]["number"] == "SO-1"
    po = [{"type": "Purchase order", "value": 7.0}, {"type": "Pesanan penjualan", "value": 9.0}]
    out = await nominal.samarkan_daftar_ai("pending_approvals", po, [{"key": "value", "unit": "idr"}], samar)
    assert out[0]["value"] == 7.0 and out[1]["value"] == "••••"   # harga beli = kelompok rencana (G9-A)
    teks = await chat._nominal_context(samar)   # noqa: SLF001
    assert "Nominal disembunyikan" in teks and "harga jual" in teks
    assert await chat._nominal_context({"role": "admin"}) == ""   # noqa: SLF001
